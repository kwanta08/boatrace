"""s17 W4：列群を外して再学習し、valid を再評価する（本番の保存物には触れない）。

使い方: audit_ablation.py [--variants A0,A1,...]（既定は A0〜A6）

- 外す列は「学習・検証の両方で全行 null にする」ことで表す（コード変更なしで列を外した扱い）
- Config は models_dir・reports_dir を Temp/s17/ablation/<variant>/ に替えた複製を使う
- pyarrow の parquet 読み出しを包み、2025-07-01 以降の日のファイルを開こうとしたら止める
- 開始前後の本番の保存物の sha256 を比べる（不一致なら exit 1）
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import sys
import time
from pathlib import Path
from types import MappingProxyType
from typing import Any

import lightgbm as lgb
import pyarrow as pa
import pyarrow.parquet as pq

from boatev import backtest, config, features, model, split, train

REPO = Path("C:/Users/81901/boatrace")
TEMP = Path("C:/Users/81901/AppData/Local/Temp/s17")
ABL_ROOT = TEMP / "ablation"
BACKUP = TEMP / "prod_backup"
EXPECTED_SHA_FILE = TEMP / "prod_sha256_before.txt"
TEST_START = dt.date(2025, 7, 1)
PROD_FILES = ("fundamental.txt", "fundamental.json", "blend.json")
PROD_FUNDAMENTAL_SHA = "2ac39f5561066fa30eae1dc494662bf7d429c08cc9509ac9fa7f7f47b57ab2dc"

# 参照値（s16 の本番）
S16 = {
    "T": 1.3617,
    "ll": 1.1986,
    "ll_t1": 1.2457,
    "ll_uni": 1.7893,
    "alpha": 0.7563,
    "beta": 0.2999,
    "blend": 1.1935,
    "model": 1.2008,
    "market": 1.2602,
    "unc_n": 17687,
    "unc_ret": 140.09,
    "unc_ci": (134.69, 145.50),
    "cap_n": 292,
    "cap_ret": 148.34,
}

G_BAND = ("exhibition_time", "exhibition_time_rank", "exhibition_time_diff")
G_WEATHER = ("wind_dir", "wind_speed", "wave", "venue_wind_boat_win_rate_1y")
G_HISTORY = (
    "racer_avg_finish_10",
    "racer_avg_st_10",
    "racer_f_count_1y",
    "racer_boat_win_rate_1y",
    "venue_boat_win_rate_1y",
)

# variant 名 -> (外す列, LightGBM の seed)。W2・W3 の疑い列の variant はここに足す
VARIANTS: dict[str, tuple[tuple[str, ...], int]] = {
    "A0": ((), 0),
    "A1": (G_BAND, 0),
    "A2": (G_WEATHER, 0),
    "A3": (G_HISTORY, 0),
    "A4": (G_BAND + G_WEATHER + G_HISTORY, 0),
    "A5": ((), 1),
    "A6": ((), 2),
}


# ---------------------------------------------------------------- 日付の番人


class TestPeriodAccess(BaseException):  # noqa: N818 - Exception を継承しない（握りつぶし防止）
    """テスト期間の日のファイルを開こうとした。"""


_DATE_RE = re.compile(r"^(\d{8})\.parquet$")
OPENED: list[tuple[str, dt.date]] = []  # (表名, 日付)
OPEN_COUNT = {"read_table": 0, "read_schema": 0}


def _guard(kind: str, path: Any) -> None:
    OPEN_COUNT[kind] += 1
    p = Path(str(path))
    m = _DATE_RE.match(p.name)
    if not m:
        return
    d = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    OPENED.append((p.parent.name, d))
    if d >= TEST_START:
        raise TestPeriodAccess(f"テスト期間のファイルを開こうとした: {p}")


def install_guard() -> None:
    orig_table, orig_schema = pq.read_table, pq.read_schema

    def read_table(path: Any, *a: Any, **kw: Any) -> Any:
        _guard("read_table", path)
        return orig_table(path, *a, **kw)

    def read_schema(path: Any, *a: Any, **kw: Any) -> Any:
        _guard("read_schema", path)
        return orig_schema(path, *a, **kw)

    pq.read_table = read_table
    pq.read_schema = read_schema


def print_guard_summary() -> None:
    print("== 開いた parquet（番人の記録）==")
    print(f"read_table {OPEN_COUNT['read_table']} 回 / read_schema {OPEN_COUNT['read_schema']} 回")
    mx: dict[str, dt.date] = {}
    for t, d in OPENED:
        if t not in mx or d > mx[t]:
            mx[t] = d
    for t in sorted(mx):
        print(f"  {t}: 日付の最大 {mx[t].isoformat()}")
    allmax = max(mx.values()) if mx else None
    print(f"全体の最大: {allmax.isoformat() if allmax else '-'}（テスト開始 {TEST_START}）")


# ---------------------------------------------------------------- 本番を守る


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def prod_shas() -> dict[str, str]:
    out = {f"models/{f}": sha256_file(REPO / "models" / f) for f in PROD_FILES}
    out["config.yaml"] = sha256_file(REPO / "config.yaml")
    return out


def read_expected_shas() -> dict[str, str]:
    """prod_sha256_before.txt（sha256sum 形式 `<hash> *<path>`）を読む。"""
    out: dict[str, str] = {}
    for line in EXPECTED_SHA_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            h, _, path = line.partition(" ")
            out[path.lstrip("*").strip()] = h
    return out


def backup_prod() -> None:
    """控えが無ければ作る。既にあれば上書きせず、中身が本番と同じことだけ確かめる。"""
    BACKUP.mkdir(parents=True, exist_ok=True)
    for f in PROD_FILES:
        dst = BACKUP / f
        if dst.exists():
            if sha256_file(dst) != sha256_file(REPO / "models" / f):
                raise SystemExit(f"控え {dst} が本番の {f} と違う。上書きせず止める")
        else:
            shutil.copy2(REPO / "models" / f, dst)


def assert_tmp_cfg(cfg_tmp: config.Config) -> None:
    root = ABL_ROOT.resolve()
    for d in (cfg_tmp.models_dir, cfg_tmp.reports_dir):
        r = Path(d).resolve()
        if not r.is_relative_to(root):
            raise SystemExit(f"Temp/s17/ablation の下ではない: {r}")
    if cfg_tmp.models_dir.resolve() == (REPO / "models").resolve():
        raise SystemExit("models_dir が本番と同じ")
    if cfg_tmp.reports_dir.resolve() == (REPO / "reports").resolve():
        raise SystemExit("reports_dir が本番と同じ")


# ---------------------------------------------------------------- 1 variant


def null_columns(pd: train._PeriodData, cols: tuple[str, ...]) -> train._PeriodData:
    table = pd.table
    for c in cols:
        idx = table.schema.get_field_index(c)
        assert idx >= 0, f"列が無い: {c}"
        typ = table.schema.field(idx).type
        table = table.set_column(idx, c, pa.nulls(table.num_rows, type=typ))
    return dataclasses.replace(pd, table=table)


def fmt(v: float | None, nd: int = 4) -> str:
    return "-" if v is None else f"{v:.{nd}f}"


def pct(v: float | None) -> float | None:
    return None if v is None else v * 100.0


def run_variant(
    name: str,
    cfg0: config.Config,
    tr0: train._PeriodData,
    va0: train._PeriodData,
    valid_p: split.Period,
) -> dict[str, Any]:
    drop, seed = VARIANTS[name]
    vdir = ABL_ROOT / name
    cfg_tmp = dataclasses.replace(cfg0, models_dir=vdir / "models", reports_dir=vdir / "reports")
    assert_tmp_cfg(cfg_tmp)
    if vdir.exists():
        shutil.rmtree(vdir)
    cfg_tmp.models_dir.mkdir(parents=True)
    cfg_tmp.reports_dir.mkdir(parents=True)

    tr = null_columns(tr0, drop)
    va = null_columns(va0, drop)

    captured: list[backtest.BacktestResult] = []

    def writer(result: backtest.BacktestResult, out: Path) -> Any:
        captured.append(result)
        from boatev.backtest_report import write_reports

        return write_reports(result, out)

    orig_params = model.LGB_PARAMS
    buf = io.StringIO()
    ebuf = io.StringIO()
    t0 = time.monotonic()
    try:
        model.LGB_PARAMS = MappingProxyType({**orig_params, "seed": seed})
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(ebuf):
            train._train_and_save(cfg_tmp, tr, va, t0)
            ok = train._train_and_save_blend(cfg_tmp, va, valid_p, t0)
            if ok is not True:
                raise RuntimeError("_train_and_save_blend が True を返さなかった")
            rc = backtest.run_backtest(
                cfg_tmp,
                period_name="valid",
                virtual_bankroll_yen=50000,
                out_dir=cfg_tmp.reports_dir / "valid",
                report_writer=writer,
            )
            if rc != 0:
                raise RuntimeError(f"run_backtest が {rc} を返した")
    except BaseException:
        print(f"!! variant {name} が失敗。boatev の出力の末尾（stdout）:")
        print(buf.getvalue()[-3000:])
        print("boatev の出力の末尾（stderr）:")
        print(ebuf.getvalue()[-3000:])
        raise
    finally:
        model.LGB_PARAMS = orig_params
    if len(captured) != 1:
        raise RuntimeError("BacktestResult を控えられなかった")
    res = captured[0]

    fj = json.loads((cfg_tmp.models_dir / "fundamental.json").read_text(encoding="utf-8"))
    bj = json.loads((cfg_tmp.models_dir / "blend.json").read_text(encoding="utf-8"))
    booster = lgb.Booster(model_file=str(cfg_tmp.models_dir / "fundamental.txt"))
    imp = dict(zip(booster.feature_name(), booster.feature_importance("split"), strict=True))
    splits0 = {c: int(imp[c]) for c in drop}
    splits_groups = {c: int(imp[c]) for c in G_BAND + G_WEATHER + G_HISTORY}
    sha = sha256_file(cfg_tmp.models_dir / "fundamental.txt")
    cmp_ = bj["valid"]["comparison"]
    unc = res.strategies[backtest.STRATEGY_MODEL_BLEND_UNCAPPED]
    cap = res.strategies[backtest.STRATEGY_MODEL_BLEND]
    out = {
        "name": name,
        "drop": drop,
        "seed_json": fj["params"]["seed"],
        "seed": seed,
        "splits0": splits0,
        "splits_groups": splits_groups,
        "splits_ok": all(v == 0 for v in splits0.values()),
        "T": fj["temperature"],
        "ll": fj["valid"]["logloss"],
        "ll_t1": fj["valid"]["logloss_t1"],
        "ll_uni": fj["valid"]["logloss_uniform"],
        "alpha": bj["alpha"],
        "beta": bj["beta"],
        "blend": cmp_["blend"],
        "model": cmp_["model_only"],
        "market": cmp_["market_only"],
        "unc_n": unc.bet_count,
        "unc_ret": pct(unc.return_rate),
        "unc_hit": pct(unc.hit_rate),
        "unc_ci": (pct(unc.bootstrap_ci.lower), pct(unc.bootstrap_ci.upper)),
        "cap_n": cap.bet_count,
        "cap_ret": pct(cap.return_rate),
        "sha": sha,
        "sec": time.monotonic() - t0,
    }
    print_variant(out)
    return out


def print_variant(r: dict[str, Any]) -> None:
    print(f"-- variant {r['name']}（{r['sec']:.0f} 秒）")
    print(f"  外した列: {', '.join(r['drop']) if r['drop'] else '(なし)'}")
    print(f"  fundamental.json params.seed = {r['seed_json']}（期待 {r['seed']}）")
    if r["drop"]:
        print(
            f"  外した列の分割回数: {r['splits0']} -> {'全て 0' if r['splits_ok'] else '0 でない'}"
        )
    print(f"  列群の分割回数（検出の確認）: {r['splits_groups']}")
    print(f"  一時 fundamental.txt sha256: {r['sha']}")
    print(f"  T = {fmt(r['T'])}")
    print(
        f"  valid 対数損失: 推定 T {fmt(r['ll'])} / T=1 {fmt(r['ll_t1'])} / 一様 {fmt(r['ll_uni'])}"
    )
    print(f"  α = {fmt(r['alpha'])} / β = {fmt(r['beta'])}")
    print(
        f"  合成 {fmt(r['blend'])} / モデル {fmt(r['model'])} / 市場 {fmt(r['market'])}（対数損失）"
    )
    lo, hi = r["unc_ci"]
    print(
        f"  上限なし(50,000円): {r['unc_n']} 件 / 回収率 {fmt(r['unc_ret'], 2)}%"
        f" / CI [{fmt(lo, 2)}, {fmt(hi, 2)}] / 的中率 {fmt(r['unc_hit'], 2)}%"
    )
    print(f"  上限あり: {r['cap_n']} 件 / 回収率 {fmt(r['cap_ret'], 2)}%")


def print_a0_check(r: dict[str, Any]) -> int:
    """A0 と s16 を照合し、崩れた項目の数（sha256 の不一致を含む）を返す。"""
    print("== A0 と s16 の照合 ==")
    bad = 0

    def row(label: str, got: float | None, ref: float, nd: int) -> None:
        nonlocal bad
        ok = got is not None and round(got, nd) == round(ref, nd)
        if not ok:
            bad += 1
        if got is None:
            print(f"  {label}: なし / s16 {ref:.{nd}f} -> 不一致")
            return
        print(f"  {label}: {got:.{nd}f} / s16 {ref:.{nd}f} -> {'一致' if ok else '不一致'}")

    row("T", r["T"], S16["T"], 4)
    row("対数損失 推定T", r["ll"], S16["ll"], 4)
    row("対数損失 T=1", r["ll_t1"], S16["ll_t1"], 4)
    row("対数損失 一様", r["ll_uni"], S16["ll_uni"], 4)
    row("α", r["alpha"], S16["alpha"], 4)
    row("β", r["beta"], S16["beta"], 4)
    row("合成", r["blend"], S16["blend"], 4)
    row("モデル", r["model"], S16["model"], 4)
    row("市場", r["market"], S16["market"], 4)
    row("上限なし 件数", float(r["unc_n"]), float(S16["unc_n"]), 0)
    row("上限なし 回収率", r["unc_ret"], S16["unc_ret"], 2)
    row("CI 下限", r["unc_ci"][0], S16["unc_ci"][0], 2)
    row("CI 上限", r["unc_ci"][1], S16["unc_ci"][1], 2)
    row("上限あり 件数", float(r["cap_n"]), float(S16["cap_n"]), 0)
    row("上限あり 回収率", r["cap_ret"], S16["cap_ret"], 2)
    same = r["sha"] == PROD_FUNDAMENTAL_SHA
    print(f"  fundamental.txt sha256 が本番と一致: {'はい' if same else 'いいえ'}")
    if not same:
        bad += 1
    return bad


def print_table(rows: list[dict[str, Any]]) -> None:
    print("== variant 一覧 ==")
    print(
        "var  drop  seed    T      ll     ll_T1  alpha  beta   blend  | 上限なし 件数  回収率%"
        "  CI下限  CI上限 | 上限あり 件数  回収率%"
    )
    for r in rows:
        lo, hi = r["unc_ci"]
        print(
            f"{r['name']:<4} {len(r['drop']):>4} {r['seed']:>5} {fmt(r['T'])} {fmt(r['ll'])}"
            f" {fmt(r['ll_t1'])} {fmt(r['alpha'])} {fmt(r['beta'])} {fmt(r['blend'])}"
            f" | {r['unc_n']:>13} {fmt(r['unc_ret'], 2):>8} {fmt(lo, 2):>7} {fmt(hi, 2):>7}"
            f" | {r['cap_n']:>8} {fmt(r['cap_ret'], 2):>8}"
        )
    by = {r["name"]: r for r in rows}
    a0 = by.get("A0")
    seeds = [by[n] for n in ("A0", "A5", "A6") if n in by]
    if len(seeds) >= 2:
        print(f"== 乱数の揺れの幅（{'・'.join(r['name'] for r in seeds)} の最大−最小）==")
        for label, key, nd in (
            ("valid 対数損失(推定T)", "ll", 4),
            ("合成の対数損失", "blend", 4),
            ("上限なし 回収率%", "unc_ret", 2),
        ):
            vals = [r[key] for r in seeds]
            print(f"  {label}: {max(vals) - min(vals):.{nd}f}")
        los = [r["unc_ci"][0] for r in seeds]
        print(f"  CI 下限%: {max(los) - min(los):.2f}")
    if a0:
        others = [by[n] for n in ("A1", "A2", "A3", "A4") if n in by]
        if others:
            print("== A1〜A4 の A0 との差（variant − A0）==")
            for r in others:
                print(
                    f"  {r['name']}: Δ対数損失(推定T) {r['ll'] - a0['ll']:+.4f}"
                    f" / Δ合成 {r['blend'] - a0['blend']:+.4f}"
                    f" / Δ回収率(上限なし) {r['unc_ret'] - a0['unc_ret']:+.2f}pt"
                    f" / Δ件数 {r['unc_n'] - a0['unc_n']:+d}"
                )


# ---------------------------------------------------------------- main


def main() -> int:
    global REPO
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".", help="リポジトリのパス（既定 .）")
    ap.add_argument("--variants", default=",".join(VARIANTS), help="カンマ区切り（既定は全部）")
    args = ap.parse_args()
    REPO = Path(args.repo).resolve()
    names = [v.strip() for v in args.variants.split(",") if v.strip()]
    unknown = [n for n in names if n not in VARIANTS]
    if unknown:
        print(f"未知の variant: {unknown}（{list(VARIANTS)}）")
        return 2
    if names:  # 再現の確認のため A0 を必ず最初に回す
        names = ["A0"] + [n for n in names if n != "A0"]

    install_guard()
    before = prod_shas()
    print("== 本番の sha256（開始前）==")
    for k, v in before.items():
        print(f"  {k}: {v}")
    if before != read_expected_shas():
        print(f"!! 開始前の sha256 が {EXPECTED_SHA_FILE} と違う。何もせず終了")
        return 1
    backup_prod()
    print(f"控え: {BACKUP}")

    rc = 0
    rows: list[dict[str, Any]] = []
    try:
        cfg0 = config.load_config(REPO / "config.yaml")
        train_p, valid_p = train._pick_periods(split.DEFAULT_PERIODS)
        assert (train_p.name, valid_p.name) == ("train", "valid")
        days = train._check_fresh(cfg0, (train_p, valid_p))
        tr0 = train._load_period(cfg0, train_p, len(days[train_p.name]))
        va0 = train._load_period(cfg0, valid_p, len(days[valid_p.name]))
        assert len(features.entry_dates(cfg0.data_dir, valid_p.start, valid_p.end)) == va0.days
        train._print_period("学習期間", tr0)
        train._print_period("検証期間", va0)
        for name in names:
            r = run_variant(name, cfg0, tr0, va0, valid_p)
            rows.append(r)
            if r["seed_json"] != r["seed"] or not r["splits_ok"]:
                print(f"!! {name}: seed または分割回数の確認が期待と違う")
                rc = 1
            if name == "A0":
                bad = print_a0_check(r)
                if bad:
                    print(f"!! A0 が s16 を再現しない（{bad} 項目）。残りの variant を打ち切る")
                    rc = 1
                    break
            elif name in ("A5", "A6") and r["sha"] == rows[0]["sha"]:
                print(f"!! {name}: fundamental.txt が A0 と同じ。seed がモデルに効いていない")
                rc = 1
        print_table(rows)
    except TestPeriodAccess as e:
        print(f"!! 番人が止めた: {e}")
        rc = 1
    finally:
        print_guard_summary()
        after = prod_shas()
        print("== 本番の sha256（終了後）==")
        for k, v in after.items():
            print(f"  {k}: {v}")
        if after == before:
            print("本番の保存物と config.yaml は開始前と一致")
        else:
            print("!! 本番の保存物が変わった")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
