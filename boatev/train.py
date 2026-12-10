"""`boatev train`：勝率モデルの段階 1（spec「モデル」）を学習し、モデルと温度 T を保存する。

流れ（plan s06-train-fundamental の W4）：

1. 期間は ``split.DEFAULT_PERIODS`` の train・valid（名前で引く）。test の期間のデータは読まない
2. 期間ごとに features の対象日（entries のある日）を数え、どちらかが 0 日ならデータ不足
3. 両期間の「entries のある日 ∪ features のファイルがある日」の features が今の入力・版で
   作られているかを ``features.stale_days``（run_features の飛ばし判定と同じ規則）で確かめる。
   1 日でも古ければ学習しない
4. 期間ごとに ``parse.read_processed`` で features・results・races を必要な列だけ読み、
   ``label_rows`` でラベル（1 着なら 1）と対象の艇を決める。対象レースが 0 ならデータ不足
5. 学習期間で LightGBM を学習し（早期打ち切りは検証期間）、保存するモデル文字列から読み戻した
   booster の検証期間の生スコアで温度 T を決める。検証期間の対数損失（推定 T・T=1・一様）と
   10 区分の校正表を出す
6. ``model.save_fundamental`` で ``cfg.models_dir`` に fundamental.txt・fundamental.json を書く

odds_win・payouts は読まない（時点ルール 5）。失敗したときは models_dir に何も書かない
（既存のファイルは残す）。終了コード：0 成功 / 1 エラー（データ不足・features が古い・読めない）/
130 Ctrl-C。
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow as pa

from boatev import features, model, parse, split
from boatev.config import Config

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_INTERRUPTED = 130

TRAIN_NAME = "train"
VALID_NAME = "valid"

ABSENT_STATUS = "K"

# 除外の理由（判定の順。1 艇は最初に当てはまった理由で数える）
EXCLUDE_REASONS: tuple[str, ...] = (
    "canceled",  # 中止レース（races.canceled が True）
    "no_results",  # results が 1 行も無いレース
    "no_result_row",  # results にその艇の行が無い
    "absent",  # 欠場艇（results.status が K）
    "no_winner",  # 対象艇に 1 着の無いレース（不成立など）
)

# MODEL_FEATURES は boat を含むので重複を除く
FEATURE_READ_COLUMNS: tuple[str, ...] = tuple(
    dict.fromkeys(("race_id", "boat", *model.MODEL_FEATURES))
)
RESULT_READ_COLUMNS: tuple[str, ...] = ("race_id", "boat", "finish", "status")
RACE_READ_COLUMNS: tuple[str, ...] = ("race_id", "canceled")

STAGE2_NOTE = "段階 2（α・β）は未実装（フェーズ 8）"


class TrainDataError(Exception):
    """入力の表が想定と合わない（results のキーの重複など）。"""


@dataclass
class Labeled:
    """features の各行のラベル付け（配列の長さ = features の行数、並びも同じ）。

    - mask：学習・評価の対象の艇（True）
    - won：対象の艇のうち 1 着（finish = 1。同着は両艇 True）。対象外は False
    - groups：race_id のレース番号（``model.race_groups``）
    - excluded：除外の理由（EXCLUDE_REASONS）ごとの艇数
    """

    mask: np.ndarray
    won: np.ndarray
    groups: np.ndarray
    excluded: dict[str, int] = field(default_factory=dict)

    @property
    def rows(self) -> int:
        """対象の艇数。"""
        return int(self.mask.sum())

    @property
    def races(self) -> int:
        """対象の艇が 1 艇以上あるレースの数。"""
        return int(np.unique(self.groups[self.mask]).size)


def label_rows(features_table: pa.Table, results_table: pa.Table, races_table: pa.Table) -> Labeled:
    """features の行に、results・races からラベルと対象かどうかを付ける（純粋関数）。

    各表は少なくとも features：race_id・boat、results：race_id・boat・finish・status、
    races：race_id・canceled の列を持つ。除外（plan 仮決め 6）は EXCLUDE_REASONS の順に判定する：
    中止レース、results が 1 行も無いレース、results の行が無い艇、欠場艇（status K）、
    残った対象艇に 1 着の無いレース。F・L・S の艇は対象に残し、finish が 1 でなければラベル 0。
    results の (race_id, boat) が重複していれば TrainDataError。
    """
    race_ids = features_table.column("race_id").to_pylist()
    boats = features_table.column("boat").to_pylist()
    n = len(race_ids)

    canceled = {
        r
        for r, c in zip(
            races_table.column("race_id").to_pylist(),
            races_table.column("canceled").to_pylist(),
            strict=True,
        )
        if c is True
    }
    res: dict[tuple[str, int], tuple[Any, Any]] = {}
    for r, b, fin, st in zip(
        results_table.column("race_id").to_pylist(),
        results_table.column("boat").to_pylist(),
        results_table.column("finish").to_pylist(),
        results_table.column("status").to_pylist(),
        strict=True,
    ):
        key = (r, b)
        if key in res:
            raise TrainDataError(f"results のキー (race_id, boat) が重複している: {key}")
        res[key] = (fin, st)
    races_with_results = {r for r, _ in res}

    mask = np.zeros(n, dtype=bool)
    won = np.zeros(n, dtype=bool)
    excluded = dict.fromkeys(EXCLUDE_REASONS, 0)
    for i, (r, b) in enumerate(zip(race_ids, boats, strict=True)):
        if r in canceled:
            excluded["canceled"] += 1
            continue
        if r not in races_with_results:
            excluded["no_results"] += 1
            continue
        got = res.get((r, b))
        if got is None:
            excluded["no_result_row"] += 1
            continue
        fin, st = got
        if st == ABSENT_STATUS:
            excluded["absent"] += 1
            continue
        mask[i] = True
        won[i] = fin == 1

    has_winner = {race_ids[i] for i in np.flatnonzero(won)}
    for i in np.flatnonzero(mask):
        if race_ids[i] not in has_winner:
            mask[i] = False
            excluded["no_winner"] += 1

    if n:
        groups = model.race_groups(np.asarray(race_ids, dtype=object))
    else:
        groups = np.zeros(0, dtype=np.int64)
    return Labeled(mask=mask, won=won, groups=groups, excluded=excluded)


class _Stop(Exception):
    """学習しないで終了 1 にする理由（データ不足・features が古い）。メッセージは表示済み。"""


@dataclass
class _PeriodData:
    period: split.Period
    days: int
    table: pa.Table  # 対象の艇の features の行（race_id・boat・MODEL_FEATURES）
    won: np.ndarray  # 対象の艇の 1 着（bool）
    groups: np.ndarray  # 対象の艇のレース番号（0..G-1）
    excluded: dict[str, int]

    @property
    def rows(self) -> int:
        return self.table.num_rows

    @property
    def races(self) -> int:
        return int(np.unique(self.groups).size)

    def summary(self) -> dict[str, Any]:
        return {
            "days": self.days,
            "races": self.races,
            "rows": self.rows,
            "excluded": dict(self.excluded),
        }


def _span(p: split.Period) -> str:
    return f"{p.name}（{p.start.isoformat()}〜{p.end.isoformat()}）"


def _pick_periods(periods: Sequence[split.Period]) -> tuple[split.Period, split.Period]:
    split.validate_periods(periods)
    by_name = {p.name: p for p in periods}
    missing = [n for n in (TRAIN_NAME, VALID_NAME) if n not in by_name]
    if missing:
        raise ValueError(f"periods に {', '.join(missing)} の期間が無い")
    return by_name[TRAIN_NAME], by_name[VALID_NAME]


def _check_fresh(cfg: Config, periods: Sequence[split.Period]) -> dict[str, list[dt.date]]:
    """期間ごとの entries の日を返す。データ不足・features が古い日があれば表示して _Stop。"""
    data_dir = cfg.data_dir
    days: dict[str, list[dt.date]] = {}
    for p in periods:
        days[p.name] = features.entry_dates(data_dir, p.start, p.end)
    for p in periods:
        if not days[p.name]:
            print(f"データ不足：{_span(p)} に features の対象日が無い。学習しない")
            raise _Stop
    check: set[dt.date] = set()
    for p in periods:
        check.update(days[p.name])
        check.update(features.table_dates(data_dir, "features", p.start, p.end))
    stale = features.stale_days(data_dir, sorted(check))
    if stale:
        print(f"features が今の入力・版で作られていない日がある（{len(stale)} 日）。学習しない:")
        for d, reason in stale:
            print(f"  {d.isoformat()}: {reason}")
        lo, hi = stale[0][0], stale[-1][0]
        print(
            f"boatev features --from {lo.isoformat()} --to {hi.isoformat()} を終了 0 で"
            "通してから再実行する（entries が無い日は parse・pageparse からやり直す）"
        )
        raise _Stop
    return days


def _load_period(cfg: Config, p: split.Period, n_days: int) -> _PeriodData:
    data_dir = cfg.data_dir
    ft = parse.read_processed(
        data_dir, "features", start=p.start, end=p.end, columns=FEATURE_READ_COLUMNS
    )
    rs = parse.read_processed(
        data_dir, "results", start=p.start, end=p.end, columns=RESULT_READ_COLUMNS
    )
    rc = parse.read_processed(
        data_dir, "races", start=p.start, end=p.end, columns=RACE_READ_COLUMNS
    )
    lab = label_rows(ft, rs, rc)
    table = ft.filter(pa.array(lab.mask, type=pa.bool_()))
    won = lab.won[lab.mask]
    if table.num_rows:
        groups = model.race_groups(np.asarray(table.column("race_id").to_pylist(), dtype=object))
    else:
        groups = np.zeros(0, dtype=np.int64)
    return _PeriodData(p, n_days, table, won, groups, lab.excluded)


def _print_period(label: str, d: _PeriodData) -> None:
    ex = " / ".join(f"{k} {v}" for k, v in d.excluded.items())
    print(
        f"{label} {_span(d.period)}: {d.days} 日 / 対象 {d.races} レース / 対象 {d.rows} 艇"
        f"（除外の艇数: {ex}）"
    )


def _fmt(v: float | None) -> str:
    return "-" if v is None else f"{v:.4f}"


def _print_calibration(table: list[dict[str, Any]]) -> None:
    print("校正表（検証期間、予測勝率の 10 区分。件数・予測の平均・実績 1 着率）:")
    last = len(table) - 1
    for k, row in enumerate(table):
        close = "]" if k == last else ")"
        print(
            f"  [{row['lo']:.1f}, {row['hi']:.1f}{close} {row['n']:>7d}"
            f"  {_fmt(row['mean_p'])}  {_fmt(row['win_rate'])}"
        )


def _train_and_save(cfg: Config, tr: _PeriodData, va: _PeriodData, t0: float) -> None:
    x_train = model.feature_matrix(tr.table)
    y_train = tr.won.astype(np.float64)
    x_valid = model.feature_matrix(va.table)
    y_valid = va.won.astype(np.float64)
    model_text, best_iter = model.train_booster(x_train, y_train, x_valid, y_valid)

    # 保存する文字列から読み戻した booster で検証期間のスコアを出す（保存物 = 評価したもの）
    try:
        booster = lgb.Booster(model_str=model_text)
    except lgb.basic.LightGBMError as e:
        raise model.FundamentalModelError(f"学習したモデルを読み戻せない: {e}") from e
    reread = model.FundamentalModel(booster, 1.0, {"features": list(model.MODEL_FEATURES)})
    s_valid = reread.scores(va.table)
    y_target = model.race_targets(va.won, va.groups, None)
    temperature, at_bound = model.fit_temperature(s_valid, y_target, va.groups, None)

    p_hat = model.softmax_by_race(s_valid, va.groups, temperature)
    p_t1 = model.softmax_by_race(s_valid, va.groups, 1.0)
    p_uni = model.softmax_by_race(np.zeros_like(s_valid), va.groups, 1.0)
    loss = model.race_log_loss(p_hat, y_target, va.groups, None)
    loss_t1 = model.race_log_loss(p_t1, y_target, va.groups, None)
    loss_uni = model.race_log_loss(p_uni, y_target, va.groups, None)
    calibration = model.calibration_table(p_hat, va.won, None)

    meta: dict[str, Any] = {
        "temperature": float(temperature),
        "temperature_at_bound": bool(at_bound),
        "score": "raw",
        "features": list(model.MODEL_FEATURES),
        "categorical_features": list(model.MODEL_CATEGORICAL),
        "features_version": features.FEATURES_VERSION,
        "lightgbm_version": lgb.__version__,
        "params": dict(model.LGB_PARAMS),
        "num_boost_round": model.NUM_BOOST_ROUND,
        "early_stopping_rounds": model.EARLY_STOPPING_ROUNDS,
        "best_iteration": int(best_iter),
        "periods": {
            d.period.name: [d.period.start.isoformat(), d.period.end.isoformat()] for d in (tr, va)
        },
        "data": {d.period.name: d.summary() for d in (tr, va)},
        "valid": {
            "logloss": loss,
            "logloss_t1": loss_t1,
            "logloss_uniform": loss_uni,
            "races": va.races,
            "rows": va.rows,
            "calibration": calibration,
        },
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    print(f"最良の回数: {best_iter}")
    warn = "（警告：探索範囲の境界に張り付いた）" if at_bound else ""
    print(f"温度 T: {temperature:.4f}{warn}")
    print(
        f"検証期間の対数損失（レース単位の平均）: 推定 T {loss:.4f} / T=1 {loss_t1:.4f}"
        f" / 一様 {loss_uni:.4f}"
    )
    _print_calibration(calibration)

    model_path, meta_path = model.save_fundamental(cfg.models_dir, model_text, meta)
    print(f"保存: {model_path}")
    print(f"保存: {meta_path}")
    print(f"経過 {time.monotonic() - t0:.1f} 秒")


def run_train(cfg: Config, *, periods: Sequence[split.Period] = split.DEFAULT_PERIODS) -> int:
    """段階 1 を学習して ``cfg.models_dir`` に保存し、終了コードを返す。

    periods はテスト用（既定 ``split.DEFAULT_PERIODS``）。``validate_periods`` を通し、名前
    train・valid の期間だけを使う（無ければ ValueError）。ほかの期間（test）のデータは読まない。
    """
    train_p, valid_p = _pick_periods(periods)
    t0 = time.monotonic()
    try:
        try:
            days = _check_fresh(cfg, (train_p, valid_p))
            loaded = [_load_period(cfg, p, len(days[p.name])) for p in (train_p, valid_p)]
            for d in loaded:
                if d.races == 0:
                    print(f"データ不足：{_span(d.period)} に対象レースが無い。学習しない")
                    _print_period("内訳", d)
                    raise _Stop
            tr, va = loaded
            _print_period("学習期間", tr)
            _print_period("検証期間", va)
            _train_and_save(cfg, tr, va, t0)
        except _Stop:
            print(f"{cfg.models_dir} には何も書いていない（既存のファイルはそのまま）")
            return EXIT_ERRORS
        except (
            OSError,
            pa.ArrowException,
            model.FundamentalModelError,
            TrainDataError,
            lgb.basic.LightGBMError,
        ) as e:
            print(f"エラー: {e}")
            print("学習を中止した")
            return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した")
        return EXIT_INTERRUPTED
    print(STAGE2_NOTE)
    return EXIT_OK
