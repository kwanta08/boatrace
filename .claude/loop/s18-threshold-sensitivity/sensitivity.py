"""s18 W1：valid 期間で閾値を 1 つずつ振り、バックテストの結果を比べる（本番は変えない）。

使い方（リポジトリのルートで）:
    sensitivity.py [repo] [--sweeps ev,pmin,odds,kelly|none] [--selftest] > sensitivity.txt

- 標準出力が報告本文（markdown）。同じ入力なら毎回バイト単位で同じ。経過時間は標準エラー
- 集計値だけを sensitivity.json（このフォルダ）に書く。race_id・個々のオッズ・払戻は入れない
- 閾値を振る公開の口が無い（``run_backtest`` は rules を設定からしか作らず、ゲート 1 の
  記録やレポートの経路に入る）ため、``backtest._load_races_for_range`` と
  ``backtest.simulate_backtest`` を直接呼ぶ。``run_backtest`` は呼ばない
- pyarrow の parquet 読み出し（read_table・read_schema）を包み、2025-07-01 以降の日の
  ファイルを開こうとしたら ``TestPeriodAccess`` で止める（捕まえない）
- モデル・T・α・β・設定は変えない。開始前後に sha256 を照合する
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import re
import statistics
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

import pyarrow.parquet as pq

from boatev import backtest, betting, blend, config, model, split

HERE = Path(__file__).resolve().parent
JSON_PATH = HERE / "sensitivity.json"
TEST_START = dt.date(2025, 7, 1)
VALID_START = dt.date(2024, 7, 1)
VALID_END = dt.date(2025, 6, 30)

ODDS_MAX_NONE = 1e9  # 「上限なし」の表現（BettingRules は有限値を要求する）
VIRTUAL_BANKROLL_YEN = 50_000
BOOT_N = 10_000
BOOT_SEED = 42
BOOT_LEVEL = 0.95
C_MIN_COUNT = 2_000  # C(v)：件数の確保（ゲート 1 の基準の 2 倍）
ABS_TOL = 1e-12

EXPECTED_SHA = {
    "models/fundamental.txt": "2ac39f5561066fa30eae1dc494662bf7d429c08cc9509ac9fa7f7f47b57ab2dc",
    "models/fundamental.json": "f3ff1439fa7636b1f82c23955738b895da1b83899dc77b91e51a5654b9afb9bf",
    "models/blend.json": "a3f5ef5627df6f735141642f515510f3d5be95c2c024ce63dcd82e19997c9875",
    "config.yaml": "7697d558e8a7071de1ebf8a1f9e36ab11b6aa361af070dead6f5427c49b96baa",
}

DEFAULT_RULES = {
    "ev_min": 1.10,
    "p_min": 0.05,
    "odds_max": 50.0,
    "kelly": 0.25,
    "bet_cap_fraction": 0.02,
    "bet_cap_yen": 1000,
    "unit_yen": 100,
    "monthly_yen": 10000,
    "daily_stop_fraction": 0.10,
}

# 掃引名 -> (BettingRules の項目, 値の並び)
SWEEPS: dict[str, tuple[str, tuple[float, ...]]] = {
    "ev": ("ev_min", (1.00, 1.05, 1.10, 1.15, 1.20, 1.30)),
    "pmin": ("p_min", (0.00, 0.03, 0.05, 0.08, 0.10)),
    "odds": ("odds_max", (20.0, 30.0, 50.0, 100.0, ODDS_MAX_NONE)),
    "kelly": ("kelly", (0.10, 0.25, 0.50)),
}
SWEEP_TITLE = {
    "ev": "EV 閾値（ev_min）",
    "pmin": "p* 下限（p_min）",
    "odds": "オッズ上限（odds_max）",
    "kelly": "ケリー係数（kelly）",
}

BANDS: tuple[tuple[float, float | None], ...] = (
    (1.10, 1.20),
    (1.20, 1.50),
    (1.50, 2.00),
    (2.00, None),
)
EXPECTED_MONTHS = [f"2024-{m:02d}" for m in range(7, 13)] + [f"2025-{m:02d}" for m in range(1, 7)]

# s16 の参照値（reports/valid_20261222_170049/summary.csv）
REF_UNC: dict[str, Any] = {
    "race_count": 52378,
    "bet_count": 17687,
    "hit_count": 5065,
    "refund_count": 82,
    "total_stake_yen": 17576200,
    "total_payout_yen": 24621670,
    "net_profit_yen": 7045470,
    "return_rate": 1.4008528578418544,
    "hit_rate": 0.2863685192514276,
    "max_drawdown_yen": 55700,
    "max_drawdown_rate": 0.2789213668176204,
    "ci_lower": 1.346913982588205,
    "ci_upper": 1.4549909428329473,
    "skip_no_valid_runners": 0,
    "skip_no_qualifying_candidate": 34609,
    "skip_below_min_unit": 0,
    "last_bet_date": "2025-06-30",
}
REF_CAP: dict[str, Any] = {
    "bet_count": 292,
    "hit_count": 83,
    "refund_count": 1,
    "total_stake_yen": 119600,
    "total_payout_yen": 177410,
    "net_profit_yen": 57810,
    "return_rate": 1.483361204013378,
    "hit_rate": 0.2842465753424658,
    "max_drawdown_yen": 11090,
    "max_drawdown_rate": 0.18144633507853403,
    "ci_lower": 1.1121251178937923,
    "ci_upper": 1.8955857800690976,
    "skip_daily_stop_loss": 1980,
    "skip_monthly_budget_exhausted": 49430,
    "skip_no_valid_runners": 0,
    "skip_no_qualifying_candidate": 623,
    "skip_below_min_unit": 52,
}
REF_STAGE: dict[str, float] = {
    "temperature": 1.3617393769882413,
    "alpha": 0.756281365554796,
    "beta": 0.2999007063137518,
    "log_loss_blend": 1.1935058992589398,
    "log_loss_model_only": 1.200849681241218,
    "log_loss_market_only": 1.2601578399851328,
}
REF_OTHER: dict[str, Any] = {
    "flat_all.bet_count": 312232,
    "flat_all.return_rate": 0.6917436393451024,
    "boat1.bet_count": 51921,
    "boat1.return_rate": 0.9136206929758672,
    "market_q.bet_count": 0,
}

# ---------------------------------------------------------------- 日付の番人


class TestPeriodAccess(BaseException):
    """テスト期間の日のファイルを開こうとした（Exception を継承しない＝握りつぶされない）。"""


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


def guard_summary() -> dict[str, Any]:
    mx: dict[str, dt.date] = {}
    for t, d in OPENED:
        if t not in mx or d > mx[t]:
            mx[t] = d
    allmax = max(mx.values()) if mx else None
    return {
        "read_table": OPEN_COUNT["read_table"],
        "read_schema": OPEN_COUNT["read_schema"],
        "max_by_table": {t: mx[t].isoformat() for t in sorted(mx)},
        "max_all": allmax.isoformat() if allmax else None,
    }


# ---------------------------------------------------------------- 検査の記録

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    CHECKS.append((name, bool(ok), detail))
    return bool(ok)


# ---------------------------------------------------------------- 純粋な集計


class LB(NamedTuple):
    """上限なし戦略の軽いベット明細（確定・返還）。"""

    race_id: str
    boat: int
    stake: int
    payout: int
    is_hit: bool
    is_refund: bool
    ev: float
    odds: float
    p_star: float


def light_bets(st: backtest.StrategyResult) -> list[LB]:
    return [
        LB(
            b.race_id,
            b.boat,
            b.stake_yen,
            b.payout_yen,
            b.is_hit,
            b.is_refund,
            b.ev,
            b.odds,
            b.p_star,
        )
        for b in st.bets
    ]


def gate_ok(n: int, ret: float | None, lo: float | None) -> bool:
    """ゲート 1 の 3 条件（evaluate_gate1 と同じ）。"""
    return bool(
        ret is not None
        and ret >= backtest.GATE1_MIN_RETURN_RATE
        and n >= backtest.GATE1_MIN_BET_COUNT
        and lo is not None
        and lo >= backtest.GATE1_MIN_CI_LOWER
    )


def set_stats(bets: Sequence[LB]) -> dict[str, Any]:
    """確定ベットの集合の集計（返還は呼び出し側で除く）。"""
    n = len(bets)
    hits = sum(1 for b in bets if b.is_hit)
    stake = sum(b.stake for b in bets)
    payout = sum(b.payout for b in bets)
    return {
        "count": n,
        "hits": hits,
        "hit_rate": hits / n if n else None,
        "stake": stake,
        "payout": payout,
        "ret": payout / stake if stake else None,
        "flat": sum(b.payout / b.stake for b in bets) / n if n else None,
    }


def band_index(ev: float) -> int:
    """EV 帯の番号。下端を含み上端を含まない。1.10 未満は -1。"""
    if ev < BANDS[0][0]:
        return -1
    for i, (lo, hi) in enumerate(BANDS):
        if ev >= lo and (hi is None or ev < hi):
            return i
    raise AssertionError(ev)


def band_label(i: int) -> str:
    lo, hi = BANDS[i]
    return f"{lo:.2f}-{hi:.2f}" if hi is not None else f"{lo:.2f}+"


def _ci(bets: Sequence[LB]) -> tuple[float | None, float | None]:
    ci = backtest.bootstrap_return_rate_ci(
        [(b.stake, b.payout) for b in bets],
        n_resamples=BOOT_N,
        seed=BOOT_SEED,
        ci_level=BOOT_LEVEL,
    )
    return ci.lower, ci.upper


def band_table(bets: Sequence[LB], *, with_ci: bool = True) -> dict[str, Any]:
    """既定のベット集合を EV 帯に振り分ける。返還は件数だけ数える。"""
    groups: list[list[LB]] = [[] for _ in BANDS]
    refunds = [0] * len(BANDS)
    below_confirmed = 0
    below_refund = 0
    for b in bets:
        i = band_index(b.ev)
        if i < 0:
            if b.is_refund:
                below_refund += 1
            else:
                below_confirmed += 1
        elif b.is_refund:
            refunds[i] += 1
        else:
            groups[i].append(b)
    all_in = [b for g in groups for b in g]
    tot = set_stats(all_in)

    def row(label: str, g: Sequence[LB], rf: int) -> dict[str, Any]:
        s = set_stats(g)
        s["label"] = label
        s["mean_odds"] = sum(b.odds for b in g) / len(g) if g else None
        s["mean_p"] = sum(b.p_star for b in g) / len(g) if g else None
        s["refunds"] = rf
        s["stake_share"] = s["stake"] / tot["stake"] if tot["stake"] else None
        net = s["payout"] - s["stake"]
        tot_net = tot["payout"] - tot["stake"]
        s["net"] = net
        s["net_share"] = net / tot_net if tot_net else None
        s["ci_lower"], s["ci_upper"] = _ci(g) if with_ci else (None, None)
        return s

    rows = [row(band_label(i), groups[i], refunds[i]) for i in range(len(BANDS))]
    total = row("合計", all_in, sum(refunds))
    return {
        "rows": rows,
        "total": total,
        "below_confirmed": below_confirmed,
        "below_refund": below_refund,
    }


def diff_bets(default: Sequence[LB], cond: Sequence[LB]) -> dict[str, Any]:
    """既定との差分ベット。キーは (race_id, boat)。確定ベットだけを数え、返還は別に数える。"""
    dconf = {(b.race_id, b.boat): b for b in default if not b.is_refund}
    cconf = {(b.race_id, b.boat): b for b in cond if not b.is_refund}
    added = [b for k, b in cconf.items() if k not in dconf]
    removed = [b for k, b in dconf.items() if k not in cconf]
    common = sum(1 for k in cconf if k in dconf)
    dboat = {b.race_id: b.boat for b in default}
    cboat = {b.race_id: b.boat for b in cond}
    swapped = sum(1 for r, bt in cboat.items() if r in dboat and dboat[r] != bt)
    return {
        "added": set_stats(added),
        "removed": set_stats(removed),
        "common": common,
        "swapped_races": swapped,
        "default_refunds": sum(1 for b in default if b.is_refund),
        "cond_refunds": sum(1 for b in cond if b.is_refund),
    }


def monthly_summary(rates: Sequence[tuple[str, float | None]]) -> dict[str, Any]:
    """月別回収率の要約。件数 0 の月（回収率なし）は除く。"""
    valid = [(m, r) for m, r in rates if r is not None]
    vals = [r for _, r in valid]
    out: dict[str, Any] = {
        "months": len(rates),
        "used": len(valid),
        "excluded": len(rates) - len(valid),
    }
    out["mean"] = statistics.fmean(vals) if vals else None
    out["stdev"] = statistics.stdev(vals) if len(vals) >= 2 else None
    out["min"], out["min_month"] = (None, None)
    out["max"], out["max_month"] = (None, None)
    if valid:
        mn = min(valid, key=lambda x: x[1])
        mx = max(valid, key=lambda x: x[1])
        out["min"], out["min_month"] = mn[1], mn[0]
        out["max"], out["max_month"] = mx[1], mx[0]
    out["below_105"] = sum(1 for v in vals if v < 1.05)
    out["below_100"] = sum(1 for v in vals if v < 1.00)
    return out


def judge_sweep(rows: Sequence[dict[str, Any]], default_idx: int) -> dict[str, Any]:
    """plan §3 の判定。rows は並び順の {n, ret, lo, hi}（率は 1.0 = 100%）。"""
    k = len(rows)
    g = [gate_ok(r["n"], r["ret"], r["lo"]) for r in rows]
    items: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        nb = [j for j in (i - 1, i + 1) if 0 <= j < k]
        edge = len(nb) < 2
        c = r["n"] >= C_MIN_COUNT
        n1 = all(g[j] for j in nb)
        h = (r["hi"] - r["lo"]) / 2.0 if r["hi"] is not None and r["lo"] is not None else None
        deltas = {}
        for j in nb:
            ok_pair = r["ret"] is not None and rows[j]["ret"] is not None
            deltas[j] = abs(rows[j]["ret"] - r["ret"]) if ok_pair else None
        n2 = h is not None and all(d is not None and d <= h for d in deltas.values())
        stable = g[i] and c and n1 and n2
        items.append(
            {
                "edge": edge,
                "half_width": h,
                "G": g[i],
                "C": c,
                "neighbors": nb,
                "deltas": deltas,
                "N1": n1,
                "N2": n2,
                "stable": stable,
                "candidate": stable and not edge,
            }
        )
    cands = [i for i, it in enumerate(items) if it["candidate"]]
    default_stable = items[default_idx]["stable"]
    recommend: list[int] = []
    if not default_stable and cands:
        dmin = min(abs(i - default_idx) for i in cands)
        recommend = [i for i in cands if abs(i - default_idx) == dmin]
    return {
        "items": items,
        "default_stable": default_stable,
        "candidates": cands,
        "recommend": recommend,
        "no_candidate": (not default_stable) and not cands,
        "edge_stable": [i for i, it in enumerate(items) if it["stable"] and it["edge"]],
    }


# ---------------------------------------------------------------- 表示の部品


def pc(x: float | None, nd: int = 2) -> str:
    return "-" if x is None else f"{x * 100:.{nd}f}"


def yen(x: int | float | None) -> str:
    return "-" if x is None else f"{int(x):,}"


def yen_round(x: int | float | None) -> str:
    """平均賭け金など、切り捨てると誤解を招く円の表示（四捨五入）。"""
    return "-" if x is None else f"{int(x + 0.5):,}"


def num(x: float | None, nd: int = 2) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def mark(b: bool) -> str:
    return "○" if b else "×"


def value_label(param: str, v: float) -> str:
    if param == "odds_max":
        return "上限なし" if v >= ODDS_MAX_NONE else f"{v:g}"
    return f"{v:.2f}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    print("| " + " | ".join(header) + " |")
    print("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        print("| " + " | ".join(r) + " |")
    print()


# ---------------------------------------------------------------- 自己テスト


def selftest() -> int:
    results: list[tuple[str, bool]] = []

    def expect(name: str, ok: bool) -> None:
        results.append((name, bool(ok)))

    def near(a: float | None, b: float, tol: float = 1e-9) -> bool:
        return a is not None and abs(a - b) <= tol

    def lb(
        rid: str,
        boat: int,
        stake: int,
        payout: int,
        *,
        hit: bool = False,
        refund: bool = False,
        ev: float = 1.15,
        odds: float = 10.0,
        p: float = 0.1,
    ) -> LB:
        return LB(rid, boat, stake, payout, hit, refund, ev, odds, p)

    # S1：EV 帯
    expect("S1 境界 1.10", band_index(1.10) == 0)
    expect("S1 境界 1.20", band_index(1.20) == 1 and band_index(1.1999999) == 0)
    expect("S1 境界 1.50", band_index(1.50) == 2 and band_index(1.4999999) == 1)
    expect("S1 境界 2.00", band_index(2.00) == 3 and band_index(1.9999999) == 2)
    expect("S1 1.10 未満", band_index(1.0999999) == -1)
    expect("S1 大きい値", band_index(37.0) == 3)
    bets = [
        lb("a", 1, 100, 0, ev=1.10, odds=10.0, p=0.12),
        lb("b", 2, 300, 900, hit=True, ev=1.19, odds=20.0, p=0.06),
        lb("c", 3, 200, 0, ev=1.20, odds=4.0, p=0.3),
        lb("d", 4, 100, 4000, hit=True, ev=2.50, odds=40.0, p=0.0625),
        lb("e", 5, 100, 100, refund=True, ev=1.15),
        lb("f", 6, 100, 0, ev=1.05),
    ]
    bt = band_table(bets, with_ci=False)
    r0, r1, r2, r3 = bt["rows"]
    tot = bt["total"]
    expect("S1 帯0 件数・的中", r0["count"] == 2 and r0["hits"] == 1)
    expect("S1 帯0 賭け金・払戻", r0["stake"] == 400 and r0["payout"] == 900)
    expect("S1 帯0 加重回収率", near(r0["ret"], 2.25))
    expect("S1 帯0 定額換算", near(r0["flat"], 1.5))
    expect("S1 帯0 返還は件数外", r0["refunds"] == 1 and r0["count"] == 2)
    expect("S1 帯0 平均オッズ・p*", near(r0["mean_odds"], 15.0) and near(r0["mean_p"], 0.09))
    expect("S1 帯1", r1["count"] == 1 and r1["hits"] == 0 and near(r1["ret"], 0.0))
    expect("S1 帯2 空", r2["count"] == 0 and r2["ret"] is None and r2["hit_rate"] is None)
    expect("S1 帯3", r3["count"] == 1 and near(r3["ret"], 40.0) and near(r3["hit_rate"], 1.0))
    expect("S1 合計", tot["count"] == 4 and tot["stake"] == 700 and tot["payout"] == 4900)
    expect("S1 賭け金の割合", near(r0["stake_share"], 400 / 700))
    expect(
        "S1 純利益の割合", near(r0["net_share"], 500 / 4200) and near(r3["net_share"], 3900 / 4200)
    )
    expect("S1 1.10 未満の確定", bt["below_confirmed"] == 1 and bt["below_refund"] == 0)

    # S2：差分ベット
    default = [
        lb("R1", 1, 100, 0),
        lb("R2", 2, 200, 600, hit=True),
        lb("R3", 3, 100, 0),
        lb("R4", 4, 100, 100, refund=True),
    ]
    cond = [
        lb("R1", 1, 100, 0),
        lb("R2", 5, 200, 0),
        lb("R5", 1, 300, 0),
        lb("R6", 2, 100, 250, hit=True),
        lb("R4", 4, 100, 100, refund=True),
    ]
    d = diff_bets(default, cond)
    expect("S2 共通", d["common"] == 1)
    expect("S2 追加の件数", d["added"]["count"] == 3 and d["added"]["hits"] == 1)
    expect("S2 追加の賭け金・払戻", d["added"]["stake"] == 600 and d["added"]["payout"] == 250)
    expect("S2 追加の回収率", near(d["added"]["ret"], 250 / 600))
    expect("S2 追加の定額換算", near(d["added"]["flat"], 2.5 / 3))
    expect("S2 消失の件数", d["removed"]["count"] == 2 and d["removed"]["hits"] == 1)
    expect("S2 消失の回収率", near(d["removed"]["ret"], 2.0) and near(d["removed"]["flat"], 1.5))
    expect("S2 艇が替わったレース", d["swapped_races"] == 1)
    expect("S2 返還は別", d["default_refunds"] == 1 and d["cond_refunds"] == 1)
    expect("S2 共通+追加", d["common"] + d["added"]["count"] == 4)
    expect("S2 共通+消失", d["common"] + d["removed"]["count"] == 3)
    d0 = diff_bets(default, default)
    expect("S2 同一なら差なし", d0["added"]["count"] == 0 and d0["removed"]["count"] == 0)
    expect("S2 同一の共通", d0["common"] == 3 and d0["swapped_races"] == 0)

    # S3：月別の要約
    ms = monthly_summary(
        [("2024-07", 1.2), ("2024-08", 0.9), ("2024-09", None), ("2024-10", 1.05), ("2024-11", 1.0)]
    )
    expect("S3 平均", near(ms["mean"], 1.0375))
    expect("S3 標本標準偏差", near(ms["stdev"], 0.125))
    expect("S3 最小・最大", ms["min_month"] == "2024-08" and ms["max_month"] == "2024-07")
    expect("S3 最小・最大の値", near(ms["min"], 0.9) and near(ms["max"], 1.2))
    expect("S3 105% 未満・100% 未満", ms["below_105"] == 2 and ms["below_100"] == 1)
    expect("S3 件数 0 の月の除外", ms["excluded"] == 1 and ms["used"] == 4)
    ms1 = monthly_summary([("m", 1.1)])
    expect("S3 1 か月は標準偏差なし", ms1["stdev"] is None and near(ms1["mean"], 1.1))
    ms0 = monthly_summary([("m", None)])
    expect("S3 全部なし", ms0["mean"] is None and ms0["min"] is None)

    # S4：判定
    def mk(n: int, ret: float, lo: float, hi: float) -> dict[str, Any]:
        return {"n": n, "ret": ret, "lo": lo, "hi": hi}

    rows = [
        mk(3000, 1.30, 1.20, 1.40),
        mk(3000, 1.35, 1.30, 1.42),
        mk(3000, 1.40, 1.34, 1.46),
        mk(3000, 1.43, 1.30, 1.56),
        mk(3000, 1.55, 1.50, 1.60),
    ]
    j = judge_sweep(rows, 2)
    its = j["items"]
    expect("S4 端の隣は 1 つ", its[0]["neighbors"] == [1] and its[4]["neighbors"] == [3])
    expect("S4 端フラグ", its[0]["edge"] and its[4]["edge"] and not its[2]["edge"])
    expect("S4 半幅", near(its[2]["half_width"], 0.06) and near(its[3]["half_width"], 0.13))
    expect("S4 N2 は自身の半幅", its[3]["N2"] and not its[4]["N2"])
    expect("S4 安定", [i["stable"] for i in its] == [True, True, True, True, False])
    expect("S4 候補は端を除く", j["candidates"] == [1, 2, 3])
    expect("S4 既定が安定なら推奨なし", j["default_stable"] and j["recommend"] == [])
    # 等距離：既定（idx 3）の G が落ち、idx 1 と 5 が候補
    rows2 = [mk(3000, 1.30, 1.20, 1.40) for _ in range(7)]
    rows2[3] = mk(3000, 1.04, 0.96, 1.12)
    j2 = judge_sweep(rows2, 3)
    expect("S4 既定が不安定", not j2["default_stable"] and not j2["items"][3]["G"])
    expect(
        "S4 隣が G でなければ N1 が落ちる", not j2["items"][2]["N1"] and not j2["items"][4]["N1"]
    )
    expect("S4 候補", j2["candidates"] == [1, 5])
    expect("S4 等距離は両方", j2["recommend"] == [1, 5] and not j2["no_candidate"])
    # 件数が足りない（C が落ちる）
    rows3 = [mk(3000, 1.30, 1.20, 1.40) for _ in range(5)]
    rows3[2] = mk(1500, 1.30, 1.20, 1.40)
    j3 = judge_sweep(rows3, 2)
    expect("S4 C が落ちる", not j3["items"][2]["C"] and not j3["items"][2]["stable"])
    expect("S4 近い候補", j3["recommend"] == [1, 3])
    # 安定した値が無い
    rows4 = [mk(3000, 1.00, 0.90, 1.10) for _ in range(5)]
    j4 = judge_sweep(rows4, 2)
    expect(
        "S4 候補が無い",
        j4["no_candidate"] and j4["candidates"] == [] and j4["edge_stable"] == [],
    )
    # 端の値だけが安定（既定は不安定）：候補にはならないが端の安定値として残る
    rows6 = [mk(3000, 1.00, 0.90, 1.10) for _ in range(5)]
    rows6[0] = mk(3000, 1.30, 1.20, 1.40)
    rows6[1] = mk(3000, 1.30, 1.20, 1.40)
    j6 = judge_sweep(rows6, 2)
    expect(
        "S4 端の値だけ安定",
        j6["items"][0]["stable"]
        and j6["candidates"] == []
        and j6["no_candidate"]
        and j6["edge_stable"] == [0]
        and j6["recommend"] == [],
    )
    expect("S4 平均賭け金は四捨五入", yen_round(993.75) == "994" and yen(993.75) == "993")
    # 隣の回収率が急変する
    rows5 = [mk(3000, 1.40, 1.35, 1.45) for _ in range(5)]
    rows5[3] = mk(3000, 1.60, 1.55, 1.65)
    j5 = judge_sweep(rows5, 2)
    expect("S4 急変は N2 が落ちる", not j5["items"][2]["N2"] and not j5["default_stable"])
    expect("S4 ゲート 1 と同じ G", gate_ok(1000, 1.05, 0.95) and not gate_ok(999, 1.05, 0.95))
    expect("S4 G の境界", not gate_ok(1000, 1.0499, 0.95) and not gate_ok(1000, 1.05, 0.9499))

    bad = [n for n, ok in results if not ok]
    for n, ok in results:
        print(f"{'成立' if ok else '不成立'}: {n}")
    print(f"selftest: {len(results) - len(bad)}/{len(results)} 成立")
    return 0 if not bad else 1


# ---------------------------------------------------------------- 本番を守る


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def prod_shas(repo: Path) -> dict[str, str]:
    return {k: sha256_file(repo / k) for k in EXPECTED_SHA}


# ---------------------------------------------------------------- 1 条件の実行


def summarize(st: backtest.StrategyResult, *, cap_yen: int | None = None) -> dict[str, Any]:
    confirmed = [b for b in st.bets if not b.is_refund]
    out: dict[str, Any] = {
        "race_count": st.race_count,
        "bet_count": st.bet_count,
        "hit_count": st.hit_count,
        "refund_count": st.refund_count,
        "total_stake_yen": st.total_stake_yen,
        "total_payout_yen": st.total_payout_yen,
        "net_profit_yen": st.net_profit_yen,
        "return_rate": st.return_rate,
        "hit_rate": st.hit_rate,
        "max_drawdown_yen": st.max_drawdown_yen,
        "max_drawdown_rate": st.max_drawdown_rate,
        "ci_lower": st.bootstrap_ci.lower,
        "ci_upper": st.bootstrap_ci.upper,
        "skips": dict(st.skip_counts),
        "last_bet_date": st.last_bet_date.isoformat() if st.last_bet_date else None,
        "avg_stake_yen": st.total_stake_yen / st.bet_count if st.bet_count else None,
        "cap_share": (
            sum(1 for b in confirmed if b.stake_yen == cap_yen) / len(confirmed)
            if cap_yen is not None and confirmed
            else None
        ),
        "monthly": [
            {
                "month": m.month,
                "bet_count": m.bet_count,
                "hit_count": m.hit_count,
                "refund_count": m.refund_count,
                "total_stake_yen": m.total_stake_yen,
                "total_payout_yen": m.total_payout_yen,
                "net_profit_yen": m.net_profit_yen,
                "return_rate": m.return_rate,
            }
            for m in st.monthly
        ],
    }
    return out


class Ctx(NamedTuple):
    races: list[backtest.RaceData]
    data_summary: dict[str, Any]
    model_sha: str
    temperature: float
    alpha: float
    beta: float


def run_condition(ctx: Ctx, rules: betting.BettingRules) -> backtest.BacktestResult:
    return backtest.simulate_backtest(
        ctx.races,
        rules=rules,
        virtual_bankroll_yen=VIRTUAL_BANKROLL_YEN,
        period_name="valid",
        start_date=VALID_START,
        end_date=VALID_END,
        executed_at="s18",
        model_sha256=ctx.model_sha,
        temperature=ctx.temperature,
        alpha=ctx.alpha,
        beta=ctx.beta,
        data_summary=ctx.data_summary,
        bootstrap_resamples=BOOT_N,
        bootstrap_seed=BOOT_SEED,
        include_gate1=False,
    )


def condition_record(
    result: backtest.BacktestResult, rules: betting.BettingRules
) -> tuple[dict[str, Any], list[LB]]:
    """表に要る集計値と上限なしの軽い明細だけ取り出す（結果本体は呼び出し側で捨てる）。"""
    unc_st = result.strategies[backtest.STRATEGY_MODEL_BLEND_UNCAPPED]
    cap_st = result.strategies[backtest.STRATEGY_MODEL_BLEND]
    g = backtest.evaluate_gate1(unc_st)
    rec = {
        "unc": summarize(unc_st, cap_yen=rules.bet_cap_yen),
        "cap": summarize(cap_st),
        "gate_passed": g.passed,
        "gate_checks": dict(g.checks),
    }
    return rec, light_bets(unc_st)


def repro_items(result: backtest.BacktestResult, rec: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    """§1 の照合項目 (ラベル, 今回, s16)。"""
    items: list[tuple[str, Any, Any]] = []
    unc, cap = rec["unc"], rec["cap"]
    for k, ref in REF_UNC.items():
        if k.startswith("skip_"):
            now = unc["skips"].get(k[5:])
        else:
            now = unc[k]
        items.append((f"上限なし {k}", now, ref))
    for k, ref in REF_CAP.items():
        now = cap["skips"].get(k[5:]) if k.startswith("skip_") else cap[k]
        items.append((f"上限あり {k}", now, ref))
    now_stage: dict[str, Any] = {
        "temperature": result.temperature,
        "alpha": result.alpha,
        "beta": result.beta,
        "log_loss_blend": result.log_loss["blend"],
        "log_loss_model_only": result.log_loss["model_only"],
        "log_loss_market_only": result.log_loss["market_only"],
    }
    for k, ref in REF_STAGE.items():
        items.append((f"段階 {k}", now_stage[k], ref))
    for k, ref in REF_OTHER.items():
        name, field = k.split(".")
        st = result.strategies[name]
        items.append((f"{name} {field}", getattr(st, field), ref))
    return items


def values_match(now: Any, ref: Any) -> bool:
    if now is None:
        return False
    if isinstance(ref, float):
        return abs(float(now) - ref) <= ABS_TOL
    return bool(now == ref)


# ---------------------------------------------------------------- 本体


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".", help="リポジトリのパス（既定 .）")
    ap.add_argument("--sweeps", default="ev,pmin,odds,kelly", help="カンマ区切り、または none")
    ap.add_argument("--selftest", action="store_true", help="合成入力で集計と判定を確かめる")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]

    if args.selftest:
        return selftest()

    if args.sweeps.strip() == "none":
        selected: list[str] = []
    else:
        selected = [s.strip() for s in args.sweeps.split(",") if s.strip()]
        unknown = [s for s in selected if s not in SWEEPS]
        if unknown:
            print(f"未知の掃引: {unknown}（{list(SWEEPS)} または none）", file=sys.stderr)
            return 2
        selected = [s for s in SWEEPS if s in selected]  # 並びは SWEEPS の順に固定

    repo = Path(args.repo).resolve()
    t_start = time.monotonic()
    assert JSON_PATH.resolve().parent == HERE

    # --- 番人（boatev の何かを呼ぶ前）と本番の確認（前）
    install_guard()
    sha_before = prod_shas(repo)
    sha_before_ok = sha_before == EXPECTED_SHA
    if not sha_before_ok:
        print("!! 開始前の sha256 が期待と違う。何も読まずに終了")
        for k, v in sha_before.items():
            print(f"  {k}: {v} {'一致' if v == EXPECTED_SHA[k] else '不一致'}")
        return 1

    # --- 設定
    cfg = config.load_config(repo / "config.yaml")
    base = betting.BettingRules.from_config(cfg)
    rules_diff = {
        k: (getattr(base, k), v) for k, v in DEFAULT_RULES.items() if getattr(base, k) != v
    }
    if rules_diff:
        print(f"!! 設定の閾値が §5 の既定と違う: {rules_diff}")
        return 1
    for name, (param, values) in SWEEPS.items():
        assert getattr(base, param) in values, (name, param)

    # --- 期間
    valid_p = next(p for p in split.DEFAULT_PERIODS if p.name == "valid")
    assert (valid_p.start, valid_p.end) == (VALID_START, VALID_END), valid_p
    assert valid_p.end < TEST_START

    # --- モデル
    fm = model.load_fundamental(cfg.models_dir)
    bm = blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)
    model_sha = str(fm.meta["model_sha256"])
    if model_sha != EXPECTED_SHA["models/fundamental.txt"]:
        print(f"!! model_sha256 が fundamental.txt の sha256 と違う: {model_sha}")
        return 1

    # --- データ（1 回だけ）
    print("loading valid races ...", file=sys.stderr)
    races, data_summary = backtest._load_races_for_range(
        cfg, period_label="valid", start_date=VALID_START, end_date=VALID_END, fm=fm, bm=bm
    )
    odds_all = [o for r in races for o in r.odds if o is not None and o == o]
    odds_max_seen = max(odds_all)
    odds_ok = odds_max_seen < ODDS_MAX_NONE
    print(f"loaded {len(races)} races ({time.monotonic() - t_start:.0f}s)", file=sys.stderr)
    ctx = Ctx(races, dict(data_summary), model_sha, fm.temperature, bm.alpha, bm.beta)

    # --- 既定の条件
    result = run_condition(ctx, base)
    base_rec, base_bets = condition_record(result, base)
    repro = repro_items(result, base_rec)
    del result
    print(f"default done ({time.monotonic() - t_start:.0f}s)", file=sys.stderr)

    # --- 掃引の条件
    sweep_rows: dict[str, list[dict[str, Any]]] = {}
    for name in selected:
        param, values = SWEEPS[name]
        rows: list[dict[str, Any]] = []
        for v in values:
            is_default = v == getattr(base, param)
            if is_default:
                rec, diff = base_rec, None
            else:
                rules = dataclasses.replace(base, **{param: v})
                res = run_condition(ctx, rules)
                rec, bets = condition_record(res, rules)
                del res
                diff = diff_bets(base_bets, bets)
                del bets
                print(f"  {name}={v} done ({time.monotonic() - t_start:.0f}s)", file=sys.stderr)
            rows.append({"value": v, "is_default": is_default, "rec": rec, "diff": diff})
        sweep_rows[name] = rows

    # --- 判定
    judged: dict[str, dict[str, Any]] = {}
    for name in selected:
        rows = sweep_rows[name]
        di = next(i for i, r in enumerate(rows) if r["is_default"])
        judged[name] = judge_sweep(
            [
                {
                    "n": r["rec"]["unc"]["bet_count"],
                    "ret": r["rec"]["unc"]["return_rate"],
                    "lo": r["rec"]["unc"]["ci_lower"],
                    "hi": r["rec"]["unc"]["ci_upper"],
                }
                for r in rows
            ],
            di,
        )
        judged[name]["default_idx"] = di

    # --- EV 帯別・月別（既定）
    bands = band_table(base_bets)
    unc0, cap0 = base_rec["unc"], base_rec["cap"]
    monthly_unc = unc0["monthly"]
    monthly_cap = cap0["monthly"]
    mon_summary = monthly_summary([(m["month"], m["return_rate"]) for m in monthly_unc])

    # --- 自己検査 I1〜I5
    btot = bands["total"]
    i1_detail = (
        f"帯の和 件数 {btot['count']}/{unc0['bet_count']}、"
        f"的中 {btot['hits']}/{unc0['hit_count']}、"
        f"返還 {btot['refunds']}/{unc0['refund_count']}、賭け金 {btot['stake']}/"
        f"{unc0['total_stake_yen']}、払戻 {btot['payout']}/{unc0['total_payout_yen']}、"
        f"EV<1.10 の確定ベット {bands['below_confirmed']}"
    )
    i1 = (
        btot["count"] == unc0["bet_count"]
        and btot["hits"] == unc0["hit_count"]
        and btot["refunds"] == unc0["refund_count"]
        and btot["stake"] == unc0["total_stake_yen"]
        and btot["payout"] == unc0["total_payout_yen"]
        and bands["below_confirmed"] == 0
        and bands["below_refund"] == 0
    )
    check("I1 EV 帯の和が全体と一致・EV<1.10 なし", i1, i1_detail)

    def mon_ok(mon: list[dict[str, Any]], s: dict[str, Any]) -> bool:
        return (
            sum(m["bet_count"] for m in mon) == s["bet_count"]
            and sum(m["total_stake_yen"] for m in mon) == s["total_stake_yen"]
            and sum(m["total_payout_yen"] for m in mon) == s["total_payout_yen"]
        )

    months_unc = [m["month"] for m in monthly_unc]
    months_cap = [m["month"] for m in monthly_cap]
    i2 = (
        mon_ok(monthly_unc, unc0)
        and mon_ok(monthly_cap, cap0)
        and months_unc == EXPECTED_MONTHS
        and months_cap == EXPECTED_MONTHS
    )
    check("I2 月別の和が全体と一致・12 か月そろう", i2, f"月 {months_unc[0]}..{months_unc[-1]}")

    i3_bad: list[str] = []
    i3_n = 0
    for name in selected:
        for r in sweep_rows[name]:
            if r["diff"] is None:
                continue
            d, u = r["diff"], r["rec"]["unc"]
            i3_n += 1
            ok = (
                d["common"] + d["added"]["count"] == u["bet_count"]
                and d["common"] + d["removed"]["count"] == unc0["bet_count"]
            )
            if not ok:
                i3_bad.append(f"{name}={r['value']}")
    check("I3 差分の共通+追加/消失が件数と一致", not i3_bad, f"{i3_n} 条件、不一致 {i3_bad}")

    i4_bad: list[str] = []
    i4_n = 0
    if "ev" in sweep_rows:
        for r in sweep_rows["ev"]:
            if r["diff"] is None:
                continue
            d, v, u = r["diff"], r["value"], r["rec"]["unc"]
            i4_n += 1
            if d["swapped_races"] != 0:
                i4_bad.append(f"ev={v} 艇が替わったレース {d['swapped_races']}")
            if v < base.ev_min:
                lim = u["skips"].get(betting.SKIP_BELOW_MIN_UNIT, 0)
                if d["removed"]["count"] > lim:
                    i4_bad.append(f"ev={v} 消失 {d['removed']['count']} > 100円未満見送り {lim}")
            else:
                lim = unc0["skips"].get(betting.SKIP_BELOW_MIN_UNIT, 0)
                if d["added"]["count"] > lim:
                    i4_bad.append(f"ev={v} 追加 {d['added']['count']} > 既定の見送り {lim}")
        check("I4 ev_min だけの差分の性質", not i4_bad, f"{i4_n} 条件、{i4_bad}")
    else:
        check("I4 ev_min だけの差分の性質", True, "ev 掃引を実行していないので対象なし")

    i5_bad: list[str] = []
    i5_n = 0
    for name in selected:
        param = SWEEPS[name][0]
        for i, r in enumerate(sweep_rows[name]):
            mine = judged[name]["items"][i]["G"]
            i5_n += 1
            if mine != r["rec"]["gate_passed"]:
                i5_bad.append(f"{name}={r['value']} G と evaluate_gate1 が不一致")
        defaults = [r for r in sweep_rows[name] if r["is_default"]]
        if len(defaults) != 1:
            i5_bad.append(f"{name} の既定の行が {len(defaults)} 行")
        else:
            if defaults[0]["value"] != getattr(base, param):
                i5_bad.append(f"{name} の既定の行の値が {param} の既定と違う")
            if defaults[0]["rec"] is not base_rec:
                i5_bad.append(f"{name} の既定の行が既定の結果と同一オブジェクトでない")
    check(
        "I5 G が evaluate_gate1 と一致・既定の行は既定の結果を使い回す（同一オブジェクト）",
        not i5_bad,
        f"{i5_n} 行、既定の行は各掃引で 1 行・値が既定と等しい・既定の結果と同一、{i5_bad}",
    )

    # --- §1 再現
    repro_rows = [(lab, now, ref, values_match(now, ref)) for lab, now, ref in repro]
    n_mismatch = sum(1 for r in repro_rows if not r[3])
    check("§1 s16 の再現", n_mismatch == 0, f"{len(repro_rows)} 項目中 不一致 {n_mismatch}")
    check("オッズの最大値 < 上限なしの表現", odds_ok, f"{odds_max_seen}")

    # === 出力 ===
    print("# s18 閾値感度分析（valid のみ・モデルと T・α・β は固定）")
    print()
    print("## §0 実行条件")
    print()
    print(f"- 期間: valid {VALID_START} 〜 {VALID_END}（テスト開始 {TEST_START} より前）")
    print(f"- model_sha256: {model_sha}")
    print(f"- T = {ctx.temperature!r} / α = {ctx.alpha!r} / β = {ctx.beta!r}")
    ds = ctx.data_summary
    print(f"- days {ds.get('days')} / races {ds.get('races')} / rows {ds.get('rows')}")
    print(f"- 除外（ラベル・艇数）: {json.dumps(ds.get('excluded_label'), sort_keys=True)}")
    print(f"- 除外（オッズ突合・艇数）: {json.dumps(ds.get('excluded_odds'), sort_keys=True)}")
    print("- 既定の閾値: " + ", ".join(f"{k}={getattr(base, k)}" for k in DEFAULT_RULES))
    print(
        f"- 上限なしの仮想資金 {VIRTUAL_BANKROLL_YEN:,} 円 / 上限ありの初期資金 "
        f"{base.effective_monthly_yen:,} 円"
    )
    print(f"- ブートストラップ {BOOT_N:,} 回・seed {BOOT_SEED}・{BOOT_LEVEL * 100:.0f}%")
    print(
        f"- valid のオッズの最大値 {odds_max_seen} / 上限なしの表現 odds_max = {ODDS_MAX_NONE:g}"
        f" -> {'最大値の方が小さい' if odds_ok else '!! 最大値が上限なしの表現以上'}"
    )
    print(f"- 掃引: {', '.join(selected) if selected else 'なし（既定の条件だけ）'}")
    print("- 開始時の sha256 照合: 全て一致")
    for k, v in sha_before.items():
        print(f"  - {k}: {v}")
    print()

    print("## §1 再現（既定の閾値 vs s16）")
    print()
    table(
        ["項目", "今回", "s16", "一致"],
        [
            [lab, "-" if now is None else repr(now), repr(ref), "一致" if ok else "不一致"]
            for lab, now, ref, ok in repro_rows
        ],
    )
    print(f"不一致 {n_mismatch} 項目 / {len(repro_rows)} 項目")
    print()

    print("## §2 感度表（上限なし 50,000 円 / 上限あり 初期 10,000 円・月予算 10,000 円）")
    print()
    if not selected:
        print("掃引なし。")
        print()
    for name in selected:
        param, _ = SWEEPS[name]
        rows = sweep_rows[name]
        print(f"### {SWEEP_TITLE[name]}（* が既定）")
        print()
        print("上限なし（ゲート 1 と同じ形）")
        print()
        table(
            [
                "値",
                "件数",
                "回収率%",
                "CI下限%",
                "CI上限%",
                "的中率%",
                "純利益円",
                "最大DD円",
                "DD率%",
                "返還",
                "平均賭け金円",
                "上限ちょうど%",
                "見送り(候補なし/100円未満)",
            ],
            [
                [
                    value_label(param, r["value"]) + (" *" if r["is_default"] else ""),
                    yen(u["bet_count"]),
                    pc(u["return_rate"]),
                    pc(u["ci_lower"]),
                    pc(u["ci_upper"]),
                    pc(u["hit_rate"]),
                    yen(u["net_profit_yen"]),
                    yen(u["max_drawdown_yen"]),
                    pc(u["max_drawdown_rate"]),
                    yen(u["refund_count"]),
                    yen_round(u["avg_stake_yen"]),
                    pc(u["cap_share"]),
                    f"{u['skips'].get(betting.SKIP_NO_QUALIFYING_CANDIDATE, 0):,}"
                    f" / {u['skips'].get(betting.SKIP_BELOW_MIN_UNIT, 0):,}",
                ]
                for r in rows
                for u in [r["rec"]["unc"]]
            ],
        )
        print("ゲート 1 の余裕（上限なし）")
        print()
        table(
            ["値", "回収率-105(pt)", "件数/1,000(倍)", "CI下限-95(pt)", "判定"],
            [
                [
                    value_label(param, r["value"]) + (" *" if r["is_default"] else ""),
                    "-"
                    if u["return_rate"] is None
                    else f"{(u['return_rate'] - backtest.GATE1_MIN_RETURN_RATE) * 100:+.2f}",
                    f"{u['bet_count'] / backtest.GATE1_MIN_BET_COUNT:.2f}",
                    "-"
                    if u["ci_lower"] is None
                    else f"{(u['ci_lower'] - backtest.GATE1_MIN_CI_LOWER) * 100:+.2f}",
                    "PASS" if r["rec"]["gate_passed"] else "FAIL",
                ]
                for r in rows
                for u in [r["rec"]["unc"]]
            ],
        )
        print("上限あり（月 1 万円・日次損切りあり）")
        print()
        table(
            [
                "値",
                "件数",
                "回収率%",
                "CI下限%",
                "CI上限%",
                "純利益円",
                "見送り(月予算切れ/日次損切り)",
            ],
            [
                [
                    value_label(param, r["value"]) + (" *" if r["is_default"] else ""),
                    yen(c["bet_count"]),
                    pc(c["return_rate"]),
                    pc(c["ci_lower"]),
                    pc(c["ci_upper"]),
                    yen(c["net_profit_yen"]),
                    f"{c['skips'].get(betting.SKIP_MONTHLY_BUDGET_EXHAUSTED, 0):,}"
                    f" / {c['skips'].get(betting.SKIP_DAILY_STOP_LOSS, 0):,}",
                ]
                for r in rows
                for c in [r["rec"]["cap"]]
            ],
        )

    print("## §3 既定との差分ベット（上限なし・確定ベットのみ。キーは race_id と艇番）")
    print()
    if not selected:
        print("掃引なし。")
        print()
    for name in selected:
        param, _ = SWEEPS[name]
        print(f"### {SWEEP_TITLE[name]}")
        print()
        rows_d = [r for r in sweep_rows[name] if r["diff"] is not None]
        table(
            [
                "値",
                "追加 件数",
                "追加 的中率%",
                "追加 回収率%",
                "追加 定額換算%",
                "消失 件数",
                "消失 的中率%",
                "消失 回収率%",
                "消失 定額換算%",
                "共通",
                "艇が替わったレース",
                "返還(既定/条件)",
            ],
            [
                [
                    value_label(param, r["value"]),
                    yen(d["added"]["count"]),
                    pc(d["added"]["hit_rate"]),
                    pc(d["added"]["ret"]),
                    pc(d["added"]["flat"]),
                    yen(d["removed"]["count"]),
                    pc(d["removed"]["hit_rate"]),
                    pc(d["removed"]["ret"]),
                    pc(d["removed"]["flat"]),
                    yen(d["common"]),
                    yen(d["swapped_races"]),
                    f"{d['default_refunds']} / {d['cond_refunds']}",
                ]
                for r in rows_d
                for d in [r["diff"]]
            ],
        )

    print("## §4 EV 帯別（既定の閾値・上限なし）")
    print()
    table(
        [
            "EV帯",
            "件数",
            "的中数",
            "的中率%",
            "平均オッズ",
            "平均p*",
            "賭け金合計",
            "払戻合計",
            "回収率%",
            "定額換算%",
            "CI下限%",
            "CI上限%",
            "賭け金の割合%",
            "純利益の割合%",
            "返還",
        ],
        [
            [
                b["label"],
                yen(b["count"]),
                yen(b["hits"]),
                pc(b["hit_rate"]),
                num(b["mean_odds"]),
                num(b["mean_p"], 4),
                yen(b["stake"]),
                yen(b["payout"]),
                pc(b["ret"]),
                pc(b["flat"]),
                pc(b["ci_lower"]),
                pc(b["ci_upper"]),
                pc(b["stake_share"]),
                pc(b["net_share"]),
                yen(b["refunds"]),
            ]
            for b in [*bands["rows"], bands["total"]]
        ],
    )
    print(f"EV < 1.10 の確定ベット {bands['below_confirmed']} 件 / 返還 {bands['below_refund']} 件")
    print()

    print("## §5 月別（既定の閾値）")
    print()
    table(
        ["月", "上限なし 件数", "回収率%", "純利益円", "上限あり 件数", "回収率%"],
        [
            [
                mu["month"],
                yen(mu["bet_count"]),
                pc(mu["return_rate"]),
                yen(mu["net_profit_yen"]),
                yen(mc["bet_count"]),
                pc(mc["return_rate"]),
            ]
            for mu, mc in zip(monthly_unc, monthly_cap, strict=True)
        ],
    )
    ms = mon_summary
    print("上限なしの月別回収率の要約（件数 0 の月は除く）")
    print()
    print(f"- 使った月 {ms['used']} / 除外した月 {ms['excluded']}")
    print(f"- 平均 {pc(ms['mean'])}% / 標本標準偏差 {pc(ms['stdev'])}pt")
    print(
        f"- 最小 {pc(ms['min'])}%（{ms['min_month']}） / 最大 {pc(ms['max'])}%（{ms['max_month']}）"
    )
    print(f"- 105% 未満の月 {ms['below_105']} / 100% 未満の月 {ms['below_100']}")
    print()

    print("## §6 判定（plan §3 の規則を全値に適用。上限なしの数）")
    print()
    if not selected:
        print("掃引なし。")
        print()
    for name in selected:
        param, _ = SWEEPS[name]
        rows = sweep_rows[name]
        j = judged[name]
        print(f"### {SWEEP_TITLE[name]}")
        print()
        trs = []
        for i, (r, it) in enumerate(zip(rows, j["items"], strict=True)):
            u = r["rec"]["unc"]
            dl = []
            for nb in it["neighbors"]:
                d = it["deltas"][nb]
                dl.append(f"{'前' if nb < i else '後'} {'-' if d is None else f'{d * 100:.2f}'}")
            trs.append(
                [
                    value_label(param, r["value"]) + (" *" if r["is_default"] else ""),
                    mark(it["edge"]),
                    yen(u["bet_count"]),
                    pc(u["return_rate"]),
                    pc(it["half_width"]),
                    mark(it["G"]),
                    mark(it["C"]),
                    " / ".join(dl),
                    mark(it["N1"]),
                    mark(it["N2"]),
                    mark(it["stable"]),
                    mark(it["candidate"]),
                ]
            )
        table(
            [
                "値",
                "端",
                "件数",
                "回収率%",
                "h(pt)",
                "G",
                "C",
                "隣との回収率の差の絶対値(pt)",
                "N1",
                "N2",
                "安定",
                "候補",
            ],
            trs,
        )
        lab = [value_label(param, rows[i]["value"]) for i in range(len(rows))]
        if j["default_stable"]:
            print(f"- 結論: 既定（{lab[j['default_idx']]}）は安定")
        elif j["recommend"]:
            rec_l = "・".join(lab[i] for i in j["recommend"])
            print(f"- 結論: 既定（{lab[j['default_idx']]}）は安定でない。推奨候補 {rec_l}")
        else:
            edge_l = "・".join(lab[i] for i in j["edge_stable"])
            tail = f"（端の安定値: {edge_l}）" if j["edge_stable"] else ""
            print(
                f"- 結論: 既定（{lab[j['default_idx']]}）は安定でなく、"
                f"候補になれる値（端を除く安定値）が無い{tail}"
            )
        print()
    if len(selected) == len(SWEEPS):
        cliff_ok = all(judged[n]["default_stable"] for n in selected)
        print(f"崖の縁でない: {'はい' if cliff_ok else 'いいえ'}")
        print(f"推奨: {'既定のまま' if cliff_ok else '要判断（上の掃引ごとの結論を参照）'}")
    else:
        print(f"崖の縁でない: 未判定（実行した掃引 {', '.join(selected) or 'なし'} のみ）")
    print()

    # §8 の材料は §7 の前に確定させる（出力の順は §7、§8）
    sha_after = prod_shas(repo)
    sha_after_ok = sha_after == EXPECTED_SHA and sha_after == sha_before
    gs = guard_summary()
    max_ok = gs["max_all"] is not None and dt.date.fromisoformat(gs["max_all"]) < TEST_START
    check("§8 日付の最大が 2025-06-30 以下", max_ok, f"{gs['max_all']}")
    check("§8 sha256 が前後で一致", sha_after_ok, "")

    print("## §7 自己検査")
    print()
    for name, ok, detail in CHECKS:
        if name.startswith("I"):
            print(f"- {name}: {'成立' if ok else '不成立'}（{detail}）")
    print()

    print("## §8 番人と本番の確認（後）")
    print()
    print(f"- read_table {gs['read_table']} 回 / read_schema {gs['read_schema']} 回")
    for t, d in gs["max_by_table"].items():
        print(f"  - {t}: 日付の最大 {d}")
    print(f"- 全体の最大: {gs['max_all']}（テスト開始 {TEST_START}）")
    print(f"- 終了後の sha256: {'前後で一致' if sha_after_ok else '!! 不一致'}")
    for k, v in sha_after.items():
        print(f"  - {k}: {v}")
    print()
    failed = [n for n, ok, _ in CHECKS if not ok]
    print(f"## 終了判定: {'全て成立' if not failed else '不成立あり ' + ', '.join(failed)}")

    # --- json（集計値のみ）
    doc: dict[str, Any] = {
        "run": {
            "period": [VALID_START.isoformat(), VALID_END.isoformat()],
            "model_sha256": model_sha,
            "temperature": ctx.temperature,
            "alpha": ctx.alpha,
            "beta": ctx.beta,
            "data_summary": ctx.data_summary,
            "odds_max_seen": odds_max_seen,
            "odds_max_none": ODDS_MAX_NONE,
            "rules": {k: getattr(base, k) for k in DEFAULT_RULES},
            "virtual_bankroll_yen": VIRTUAL_BANKROLL_YEN,
            "bootstrap": {"n": BOOT_N, "seed": BOOT_SEED, "level": BOOT_LEVEL},
            "sweeps": selected,
        },
        "reproduction": [
            {"item": lab, "now": now, "s16": ref, "match": ok} for lab, now, ref, ok in repro_rows
        ],
        "sweeps": {
            name: {
                "param": SWEEPS[name][0],
                "rows": [
                    {
                        "value": r["value"],
                        "is_default": r["is_default"],
                        "unc": {k: v for k, v in r["rec"]["unc"].items() if k != "monthly"},
                        "cap": {k: v for k, v in r["rec"]["cap"].items() if k != "monthly"},
                        "gate_passed": r["rec"]["gate_passed"],
                        "gate_checks": r["rec"]["gate_checks"],
                        "diff": r["diff"],
                        "judge": {
                            k: v for k, v in judged[name]["items"][i].items() if k != "deltas"
                        }
                        | {
                            "deltas": {
                                str(j): d for j, d in judged[name]["items"][i]["deltas"].items()
                            }
                        },
                    }
                    for i, r in enumerate(sweep_rows[name])
                ],
                "conclusion": {
                    k: judged[name][k]
                    for k in (
                        "default_idx",
                        "default_stable",
                        "candidates",
                        "recommend",
                        "no_candidate",
                        "edge_stable",
                    )
                },
            }
            for name in selected
        },
        "bands": bands,
        "monthly": {"unc": monthly_unc, "cap": monthly_cap, "summary": mon_summary},
        "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in CHECKS],
        "guard": gs,
        "sha256": {"before": sha_before, "after": sha_after},
    }
    assert JSON_PATH.resolve().parent == HERE
    with JSON_PATH.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, default=str)
        f.write("\n")
    print(f"done ({time.monotonic() - t_start:.0f}s)", file=sys.stderr)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
