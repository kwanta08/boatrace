"""`boatev train`：勝率モデルの段階 1・段階 2（spec「モデル」）を学習・推定し、保存する。

流れ（plan s06-train-fundamental の W4・s08-train-blend の W3）：

1. 期間は ``split.DEFAULT_PERIODS`` の train・valid（名前で引く）。test の期間のデータは読まない
2. 期間ごとに features の対象日（entries のある日）を数え、どちらかが 0 日ならデータ不足
3. 両期間の「entries のある日 ∪ features のファイルがある日」の features が今の入力・版で
   作られているかを ``features.stale_days``（run_features の飛ばし判定と同じ規則）で確かめる。
   1 日でも古ければ学習しない
4. 期間ごとに ``parse.read_processed`` で features・results・races を必要な列だけ読み、
   ``label_rows`` でラベル（1 着なら 1）と対象の艇を決める。対象レースが 0 ならデータ不足
5. 学習期間のみで LightGBM を固定回数（``model.NUM_BOOST_ROUND``、早期打ち切りなし）で学習し、
   保存するモデル文字列から読み戻した booster の検証期間の生スコアで温度 T のみを決める。検証期間の
   対数損失（推定 T・T=1・一様）と 10 区分の校正表を出す
6. ``model.save_fundamental`` で ``cfg.models_dir`` に fundamental.txt・fundamental.json を書く
7. 段階 2：``model.load_fundamental`` で保存済みの段階 1 モデルを読み戻し、検証期間のみ
   ``parse.read_processed`` で ``odds_win``（``snapshot="final"``）を読んで対象艇に突合する。
   Benter 方式の重み α・β を条件付き最尤推定し、合成後・モデル単体・市場だけの対数損失の比較表
   （同じ検証期間で推定した後の値で楽観側に偏る旨を明示）を出して ``blend.save_blend`` で
   ``cfg.models_dir`` に blend.json を書く。``blend.json`` の ``data.valid.excluded`` は
   段階 1 と同じく除外理由（``no_odds``・``incomplete_odds``）ごとの除外艇数とし、
   ``data.valid.days`` は ``va.days`` とする

payouts は読まない。odds_win を読むのは検証期間のみ（学習期間・テスト期間の odds_win は読まない）。
段階 1 で失敗したときは models_dir に何も書かない（既存のファイルは残す）。段階 2 のデータ不足または
エラー時は、保存済みの段階 1（fundamental.txt・fundamental.json）は壊さず保持し、blend.json は
書かない（既存の blend.json も残す）。終了コード：0 段階 1・2 ともに成功 / 1 エラー・データ不足 /
130 Ctrl-C。
"""

from __future__ import annotations

import datetime as dt
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow as pa

from boatev import blend, features, model, parse, split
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
ODDS_READ_COLUMNS: tuple[str, ...] = ("race_id", "boat", "snapshot", "odds")

FINAL_SNAPSHOT = "final"
BLEND_EXCLUDE_REASONS: tuple[str, ...] = (
    "no_odds",  # レースに指定 snapshot のオッズ行が 1 行も無い
    "incomplete_odds",  # レースの対象艇の一部だけオッズ行が欠けている
)
OPTIMISTIC_BIAS_NOTE = (
    "温度 T および重み α・β を同じ検証期間で推定した後の値であるため、楽観側に偏る"
    "（真の汎化性能の判定はテスト期間で行う）"
)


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
    model_text, best_iter = model.train_booster(x_train, y_train)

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
        "early_stopping": False,
        "best_iteration": int(best_iter),
        "periods": {
            d.period.name: [d.period.start.isoformat(), d.period.end.isoformat()] for d in (tr, va)
        },
        "data": {d.period.name: d.summary() for d in (tr, va)},
        "valid": {
            "tuned_on_valid": ["temperature"],
            "logloss": loss,
            "logloss_t1": loss_t1,
            "logloss_uniform": loss_uni,
            "races": va.races,
            "rows": va.rows,
            "calibration": calibration,
        },
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    print(f"学習回数（固定）: {best_iter}")
    warn = "（警告：探索範囲の境界に張り付いた）" if at_bound else ""
    print(f"温度 T: {temperature:.4f}{warn}")
    print(
        f"検証期間の対数損失（レース単位の平均、温度 T のみ検証期間で決定）: 推定 T {loss:.4f}"
        f" / T=1 {loss_t1:.4f} / 一様 {loss_uni:.4f}"
    )
    _print_calibration(calibration)

    model_path, meta_path = model.save_fundamental(cfg.models_dir, model_text, meta)
    print(f"保存: {model_path}")
    print(f"保存: {meta_path}")
    print(f"経過 {time.monotonic() - t0:.1f} 秒")


@dataclass
class AlignedBlendData:
    """段階 2（オッズ合成）のために検証期間の対象艇と ``odds_win`` を突合した結果。

    ``table``・``won``・``groups``・``odds`` は突合で残ったレースの対象艇のみ（同長・同順）。
    ``excluded`` は ``BLEND_EXCLUDE_REASONS``（``no_odds``・``incomplete_odds``）ごとの除外艇数。
    """

    table: pa.Table
    won: np.ndarray
    groups: np.ndarray
    odds: np.ndarray
    excluded: dict[str, int] = field(default_factory=dict)

    @property
    def rows(self) -> int:
        return self.table.num_rows

    @property
    def races(self) -> int:
        return int(np.unique(self.groups).size) if self.groups.size else 0


def align_valid_odds(
    va: _PeriodData,
    odds_table: pa.Table,
    *,
    snapshot: str = FINAL_SNAPSHOT,
) -> AlignedBlendData:
    """検証期間の対象艇（``va``）に ``odds_table`` の単勝オッズをレース単位で突合する（純粋関数）。

    - ``odds_table`` から ``snapshot`` が一致する行だけを抽出する。
    - 抽出した行に ``(race_id, boat)`` の重複があれば ``TrainDataError``。
    - 対象艇ごとに突合し、レース内に該当 ``snapshot`` のオッズ行が 1 行も無ければ ``no_odds``、
      一部だけ欠けていれば（残存艇だけで正規化するとオッズ比率が歪むため）レースごと
      ``incomplete_odds`` として除外する（``excluded`` はいずれも除外艇数を数える）。
    - 対象艇の ``odds`` が ``None``・非有限・``1.0`` 未満（``bool`` 含む）なら ``TrainDataError``。
    - ``va`` から除外済みの欠場艇などのオッズ行が ``odds_table`` に余分に残っていても無視する。
    """
    odds_by_key: dict[tuple[str, int], Any] = {}
    races_with_odds: set[str] = set()
    for r, b, snap, o in zip(
        odds_table.column("race_id").to_pylist(),
        odds_table.column("boat").to_pylist(),
        odds_table.column("snapshot").to_pylist(),
        odds_table.column("odds").to_pylist(),
        strict=True,
    ):
        if snap != snapshot:
            continue
        key = (r, b)
        if key in odds_by_key:
            raise TrainDataError(
                f"odds_win ({snapshot}) のキー (race_id, boat) が重複している: {key}"
            )
        odds_by_key[key] = o
        races_with_odds.add(r)

    va_rids = va.table.column("race_id").to_pylist()
    va_boats = va.table.column("boat").to_pylist()
    n = len(va_rids)

    by_race: dict[str, list[int]] = {}
    for i, r in enumerate(va_rids):
        by_race.setdefault(r, []).append(i)

    # 先に対象艇のオッズ値の妥当性をすべて検証する（不正値があれば incomplete_odds にも隠さない）
    checked_odds: dict[tuple[str, int], float] = {}
    for r, b in zip(va_rids, va_boats, strict=True):
        key = (r, b)
        if key not in odds_by_key:
            continue
        raw_o = odds_by_key[key]
        if raw_o is None or isinstance(raw_o, bool) or not isinstance(raw_o, (int, float)):
            raise TrainDataError(f"odds_win の odds が数値でない ({key}): {raw_o!r}")
        val = float(raw_o)
        if not (math.isfinite(val) and val >= 1.0):
            raise TrainDataError(f"odds_win の odds は 1.0 以上の有限値にする ({key}): {raw_o!r}")
        checked_odds[key] = val

    keep = np.zeros(n, dtype=bool)
    odds_arr = np.full(n, np.nan, dtype=np.float64)
    excluded = dict.fromkeys(BLEND_EXCLUDE_REASONS, 0)

    for r, idxs in by_race.items():
        if r not in races_with_odds:
            excluded["no_odds"] += len(idxs)
            continue
        if any((r, va_boats[i]) not in checked_odds for i in idxs):
            excluded["incomplete_odds"] += len(idxs)
            continue
        for i in idxs:
            keep[i] = True
            odds_arr[i] = checked_odds[(r, va_boats[i])]

    sub_table = va.table.filter(pa.array(keep, type=pa.bool_()))
    sub_won = va.won[keep]
    sub_odds = odds_arr[keep]
    if sub_table.num_rows:
        sub_groups = model.race_groups(
            np.asarray(sub_table.column("race_id").to_pylist(), dtype=object)
        )
    else:
        sub_groups = np.zeros(0, dtype=np.int64)
    return AlignedBlendData(
        table=sub_table,
        won=sub_won,
        groups=sub_groups,
        odds=sub_odds,
        excluded=excluded,
    )


def _print_blend_comparison(comparison: Mapping[str, float], res: blend.BlendFitResult) -> None:
    warn_bound = "（警告：探索範囲の上限に張り付いた）" if res.at_upper_bound else ""
    print(f"段階 2 重み: α = {res.alpha:.4f}, β = {res.beta:.4f}{warn_bound}")
    if res.alpha_near_zero:
        print(
            f"注記: α がほぼ 0（< {blend.ALPHA_NEAR_ZERO}）："
            "モデルは市場に何も付け加えていない可能性"
        )
    print(f"検証期間の対数損失の比較表（レース単位の平均。注意：{OPTIMISTIC_BIAS_NOTE}）:")
    print(
        f"  合成後 (blend)       : {comparison['blend']:.4f}"
        f"  （市場比 {comparison['blend_minus_market']:+.4f}）"
    )
    print(
        f"  モデル単体 (model)   : {comparison['model_only']:.4f}"
        f"  （市場比 {comparison['model_minus_market']:+.4f}）"
    )
    print(f"  市場だけ (market)    : {comparison['market_only']:.4f}")
    print(f"  一様 (uniform)       : {comparison['uniform']:.4f}")


def _train_and_save_blend(cfg: Config, va: _PeriodData, valid_p: split.Period, t0: float) -> bool:
    """保存済みの段階 1 モデルと検証期間の ``odds_win`` から α・β を推定し保存する。

    ``blend.json`` の ``data.valid.excluded`` は段階 1 と同じく除外理由（``no_odds``・
    ``incomplete_odds``）ごとの除外艇数とし、``data.valid.days`` は ``va.days`` とする。
    突合後の対象レースが 0 のときは段階 1 を保持したまま ``blend.json`` を書かず ``False`` を返す。
    """
    fm = model.load_fundamental(cfg.models_dir)
    odds_table = parse.read_processed(
        cfg.data_dir,
        "odds_win",
        start=valid_p.start,
        end=valid_p.end,
        columns=ODDS_READ_COLUMNS,
    )
    aligned = align_valid_odds(va, odds_table, snapshot=FINAL_SNAPSHOT)
    ex = " / ".join(f"{k} {v}" for k, v in aligned.excluded.items())
    print(
        f"段階 2 検証オッズ ({FINAL_SNAPSHOT}) {_span(valid_p)}: {va.days} 日 /"
        f" 対象 {aligned.races} レース / 対象 {aligned.rows} 艇（除外の艇数: {ex}）"
    )
    if aligned.races == 0:
        blend_file = cfg.models_dir / blend.BLEND_FILE
        print(
            f"データ不足：{_span(valid_p)} に段階 2（{FINAL_SNAPSHOT} オッズ）の対象レースが無い。"
            f"段階 1 は保存済みだが、段階 2 は未実施（{blend_file} は書かない）"
        )
        return False

    p = fm.win_probs(aligned.table)
    q = blend.market_probs(aligned.odds, aligned.groups)
    y = model.race_targets(aligned.won, aligned.groups, None)
    res = blend.fit_blend(p, q, y, aligned.groups)
    p_blend = blend.blend_probs(p, q, aligned.groups, res.alpha, res.beta)
    comparison = blend.compare_log_loss(p, q, p_blend, y, aligned.groups)

    _print_blend_comparison(comparison, res)

    blend_meta: dict[str, Any] = {
        "temperature": float(fm.temperature),
        "alpha_near_zero": bool(res.alpha_near_zero),
        "alpha_near_zero_threshold": blend.ALPHA_NEAR_ZERO,
        "at_upper_bound": bool(res.at_upper_bound),
        "bounds": {
            "alpha": [blend.ALPHA_MIN, blend.ALPHA_MAX],
            "beta": [blend.BETA_MIN, blend.BETA_MAX],
        },
        "init": list(blend.INIT_PARAMS),
        "method": "L-BFGS-B",
        "snapshot": FINAL_SNAPSHOT,
        "periods": {
            valid_p.name: [valid_p.start.isoformat(), valid_p.end.isoformat()],
        },
        "data": {
            valid_p.name: {
                "days": va.days,
                "races": aligned.races,
                "rows": aligned.rows,
                "excluded": dict(aligned.excluded),
            }
        },
        "valid": {
            "tuned_on_valid": ["temperature", "alpha", "beta"],
            "optimistic_bias_note": OPTIMISTIC_BIAS_NOTE,
            "comparison": comparison,
            "races": aligned.races,
            "rows": aligned.rows,
        },
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    blend_path = blend.save_blend(
        cfg.models_dir,
        res.alpha,
        res.beta,
        fm.meta["model_sha256"],
        blend_meta,
    )
    print(f"保存: {blend_path}")
    print(f"経過 {time.monotonic() - t0:.1f} 秒")
    return True


def run_train(cfg: Config, *, periods: Sequence[split.Period] = split.DEFAULT_PERIODS) -> int:
    """段階 1（ファンダメンタル + 温度 T）と段階 2（オッズ合成 α・β）を学習・推定して
    ``cfg.models_dir`` に保存し、終了コードを返す。

    periods はテスト用（既定 ``split.DEFAULT_PERIODS``）。``validate_periods`` を通し、名前
    train・valid の期間だけを使う（無ければ ValueError）。ほかの期間（test）のデータは読まない。
    ``odds_win`` を読むのは検証期間（``valid``、``snapshot="final"``）のみ。``blend.json`` の
    ``data.valid.excluded`` は段階 1 と同じく除外艇数とし、``data.valid.days`` は ``va.days``
    とする。段階 2 がデータ不足またはエラーで失敗した場合は、保存済みの段階 1 成果物を保持したまま
    ``blend.json`` を書かずに（既存の ``blend.json`` も保持して）終了 1 を返す。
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

        try:
            ok = _train_and_save_blend(cfg, va, valid_p, t0)
        except (
            OSError,
            pa.ArrowException,
            model.FundamentalModelError,
            blend.BlendModelError,
            TrainDataError,
            ValueError,
        ) as e:
            print(f"段階 2 エラー: {e}")
            print(
                "段階 1 は保存済みだが、段階 2 を中止した"
                f"（{cfg.models_dir / blend.BLEND_FILE} は書かない）"
            )
            return EXIT_ERRORS
        if not ok:
            return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した")
        return EXIT_INTERRUPTED
    return EXIT_OK
