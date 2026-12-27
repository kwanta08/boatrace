"""s28 オッズ減衰シャドー補正：M1（全体補正）・M2（EV 帯 × オッズ帯の帯別補正）の並行採点。

本判定（ゲート 2）は変えない。判定時点の記録（bets_log の判定の列・odds_t5・s26 の probs・
snapshots）から、M0（今の判定の規則）・M1・M2 の選別を作り、確定オッズ・成績が入った後に採点して
集計する。確定オッズ・成績は採点（後の結合）にだけ使う。

置き場は `data/today/shadow/decay/`：

- `params/v<N>.json`：補正の版（版数・状態・推定期間・件数・M1・M2）。一度書いた版は変えない
- `select/<YYYYMMDD>.parquet`：選別（キー (race_id, model, param_version)。書いた行は変えない）
- `scored/<YYYYMMDD>.parquet`：採点（select の艇のある行に確定オッズ・成績を結合。毎回作り直す）
- `summary.json`・`summary.txt`：集計、`STOP`：あれば `--update` は何も書かない

排他は `data/today/.locks/decay.lock`。書き込みは一時ファイル → fsync → `os.replace`
（`betslog._replace_atomic`）、版は一時ファイル → 既存なら書かない排他の作成。HTTP は出さない。
pickle は使わない。定義は `.claude/loop/s28-odds-decay-shadow/plan.md`（revision 2.1）。
"""

from __future__ import annotations

import bisect
import contextlib
import datetime as dt
import hashlib
import json
import math
import numbers
import os
import re
import secrets
import statistics
import sys
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

# 本判定のモジュールは変えない。読むための関数と、原子的な置き換え・OS ファイルロックの既存の
# 非公開関数を呼ぶ（shadow.py と同じ扱い）
from boatev import backtest, betslog, fetch, pageparse, parse, shadow

JST = pageparse.JST

DECAY_SUBDIR = "decay"
PARAMS_SUBDIR = "params"
SELECT_SUBDIR = "select"
SCORED_SUBDIR = "scored"
SUMMARY_JSON = "summary.json"
SUMMARY_TXT = "summary.txt"
STOP_NAME = "STOP"
LOCK_NAME = "decay.lock"

MODEL_M0, MODEL_M1, MODEL_M2 = "M0", "M1", "M2"
MODELS: tuple[str, ...] = (MODEL_M0, MODEL_M1, MODEL_M2)
STATUS_PROVISIONAL, STATUS_OFFICIAL = "provisional", "official"
STATUSES: tuple[str, ...] = (STATUS_PROVISIONAL, STATUS_OFFICIAL)

M2_EV_EDGES: tuple[float, ...] = (1.5, 2.0)
M2_ODDS_EDGES: tuple[float, ...] = (5.0, 10.0, 20.0)
SHRINK_K = 20
KEEP_EV = 1.0

OFFICIAL_FROM = dt.date(2026, 12, 24)
OFFICIAL_DAYS = 14
OFFICIAL_MIN_N = 50
FREEZE_MAX_FINAL_MISSING_RATE = 0.01

DECISION_COLUMNS: tuple[str, ...] = (
    "race_id",
    "date",
    "jcd",
    "rno",
    "close_time",
    "decided_at",
    "decision",
    "skip_reason",
    "boat",
    "candidate_boat",
    "p_model",
    "p_final",
    "q_market",
    "odds_at_bet",
    "ev",
    "rules_json",
)

REPORT_ODDS_EDGES: tuple[float, ...] = (2.0, 5.0, 10.0, 20.0, 50.0)
REPORT_EV_EDGES: tuple[float, ...] = (1.0, 1.1, 1.5, 2.0, 3.0)
REPORT_P_EDGES: tuple[float, ...] = (0.05, 0.1, 0.2, 0.4)
_ODDS_KEYS = ("1-2", "2-5", "5-10", "10-20", "20-50", "50-")
_EV_KEYS = ("-1.0", "1.0-1.1", "1.1-1.5", "1.5-2.0", "2.0-3.0", "3.0-")
_P_KEYS = ("-0.05", "0.05-0.1", "0.1-0.2", "0.2-0.4", "0.4-")
NO_P = "no_p"

PROMO_MIN_EV_FINAL = 1.05
PROMO_MIN_N = 100
PROMO_MIN_SHARE_OF_M0 = 0.30
PROMO_CALIBRATION = (0.90, 1.10)
PROMO_MAX_MISSING = 0.02

EXCL_CANCELED = "canceled"
EXCL_NO_OUTCOME = "no_outcome"
EXCL_TOKUBARAI = "tokubarai"
EXCL_T5_ZERO = "t5_zero"
EXCL_T5_ABSENT = "t5_absent"
EXCL_T5_UNLISTED = "t5_unlisted"
EXCL_T5_MISSING = "t5_missing"
EXCL_ABSENT = "absent"
EXCL_FINAL_MISSING = "final_missing"

UNIVERSE_ALL = "all"
UNIVERSE_CANDIDATE = "candidate"
SEL_LATE = "late"
SEL_NO_CLOSE_TIME = "no_close_time"
SEL_NO_RULES = "no_rules"

SCORE_OK = "scored"
SCORE_STALE = "stale"
SCORE_CANCELED = "canceled"
SCORE_NO_OUTCOME = "no_outcome"
SCORE_TOKUBARAI = "tokubarai"
SCORE_ABSENT = "absent"
SCORE_FINAL_MISSING = "final_missing"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130

PARAMS_FORMAT = "boatev-decay-params"
PARAMS_FORMAT_VERSION = 1

T5_MISSING = "missing"  # 役の艇で T-5 オッズ（odds_at_bet）が無い
_T5_EXCL = {
    shadow.ODDS_ZERO: EXCL_T5_ZERO,
    shadow.ODDS_ABSENT: EXCL_T5_ABSENT,
    shadow.ODDS_UNLISTED: EXCL_T5_UNLISTED,
    T5_MISSING: EXCL_T5_MISSING,
}
_ROLES = (shadow.ROLE_BET, shadow.ROLE_CANDIDATE)

_TS = betslog.TS_TYPE  # timestamp[ms, tz=+09:00]
_STR = pa.string()
_I32 = pa.int32()
_F64 = pa.float64()

SELECT_SCHEMA = pa.schema(
    [
        ("race_id", _STR),
        ("date", pa.date32()),
        ("model", _STR),
        ("param_version", _I32),
        ("boat", _I32),
        ("universe", _STR),
        ("excluded", _STR),
        ("p_star", _F64),
        ("odds_t5", _F64),
        ("ev_t5", _F64),
        ("l_hat", _F64),
        ("ev_hat", _F64),
        ("cell", _STR),
        ("n_eligible", _I32),
        ("decided_at", _TS),
        ("odds_at", _TS),
        ("close_time", pa.time32("ms")),
        ("selected_at", _TS),
    ]
)
_SCORED_FROM_SELECT = (
    "race_id",
    "date",
    "model",
    "param_version",
    "boat",
    "p_star",
    "odds_t5",
    "ev_t5",
    "l_hat",
    "ev_hat",
)
SCORED_SCHEMA = pa.schema(
    [SELECT_SCHEMA.field(c) for c in _SCORED_FROM_SELECT]
    + [
        ("final_odds", _F64),
        ("ev_final", _F64),
        ("r", _F64),
        ("l", _F64),
        ("keep", pa.bool_()),
        ("result", _STR),
        ("payout_per100", _I32),
        ("score_state", _STR),
        ("scored_at", _TS),
    ]
)
_SELECT_KEY = ("race_id", "model", "param_version")

_PARAMS_NAME = re.compile(r"^v(\d+)\.json$")
_DAY_FILE = re.compile(r"^(\d{8})\.parquet$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DecayError(Exception):
    """シャドー補正の入力が読めない・形が違う・版が書けない・ロックが取れない。"""


class DecayBusy(DecayError):
    """`data/today/.locks/decay.lock` が取れない。"""


# ---------------------------------------------------------------- 日の記録（入力）


@dataclass(frozen=True)
class DayRecords:
    date: dt.date
    bets: list[dict]
    t5: list[dict]
    probs: list[dict]
    snaps: list[dict]
    final_odds: dict[tuple[str, int], float]
    outcomes: dict[str, betslog.RaceOutcome]

    @property
    def settled(self) -> bool:
        """processed の odds_win に確定オッズの行が 1 件以上ある（精算済み）。"""
        return len(self.final_odds) > 0


def race_has_outcome(outcome: betslog.RaceOutcome | None) -> bool:
    """成績のあるレース：中止、または results があり 1 着がある（`betslog._unsettled_reason` の
    no_results・no_winner でない）。"""
    if outcome is None:
        return False
    if outcome.canceled:
        return True
    return bool(outcome.results) and any(fin == 1 for fin, _ in outcome.results.values())


def _race_ids(bets: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted({r["race_id"] for r in bets})


def day_coverage(rec: DayRecords) -> dict[str, Any]:
    """その日の網羅（レース数・中止・成績あり・確定オッズあり）と完全な日か（plan 2.1）。"""
    rids = _race_ids(rec.bets)
    with_final_races = {rid for (rid, _), o in rec.final_odds.items() if o is not None and o > 0}
    canceled = 0
    with_outcome = 0
    with_final = 0
    for rid in rids:
        oc = rec.outcomes.get(rid)
        if oc is not None and oc.canceled:
            canceled += 1
            continue
        if race_has_outcome(oc):
            with_outcome += 1
        if rid in with_final_races:
            with_final += 1
    live = len(rids) - canceled
    complete = (
        rec.settled
        and with_outcome == live
        and (live - with_final) <= FREEZE_MAX_FINAL_MISSING_RATE * live
    )
    return {
        "races": len(rids),
        "canceled": canceled,
        "with_outcome": with_outcome,
        "with_final": with_final,
        "complete": bool(complete),
    }


def coverage_problem(rec: DayRecords, cov: Mapping[str, Any]) -> str | None:
    """完全な日でない理由（完全なら None）。"""
    if cov["complete"]:
        return None
    if not rec.settled:
        return "未精算（確定オッズが無い）"
    live = cov["races"] - cov["canceled"]
    parts = []
    if cov["with_outcome"] < live:
        parts.append(f"成績の無いレース {live - cov['with_outcome']}/{live}")
    if live - cov["with_final"] > 0:
        parts.append(f"確定オッズの無いレース {live - cov['with_final']}/{live}")
    return "・".join(parts) or "完全でない"


def _read_final_odds(data_dir: Path, date: dt.date) -> dict[tuple[str, int], float]:
    """確定オッズ（odds_win の snapshot="final"）。today の `_read_final_odds` と同じ読み方。"""
    t = parse.read_processed(
        data_dir,
        "odds_win",
        start=date,
        end=date,
        columns=("race_id", "boat", "snapshot", "odds"),
    )
    out: dict[tuple[str, int], float] = {}
    for rid, b, snap, o in zip(
        t.column("race_id").to_pylist(),
        t.column("boat").to_pylist(),
        t.column("snapshot").to_pylist(),
        t.column("odds").to_pylist(),
        strict=True,
    ):
        if snap == betslog.SNAPSHOT_FINAL and o is not None:
            out[(rid, b)] = float(o)
    return out


def _read_outcomes(data_dir: Path, date: dt.date) -> dict[str, betslog.RaceOutcome]:
    def rd(table: str, cols: tuple[str, ...]) -> pa.Table:
        return parse.read_processed(data_dir, table, start=date, end=date, columns=cols)

    return betslog.race_outcomes(
        rd("races", ("race_id", "canceled")),
        rd("results", ("race_id", "boat", "finish", "status")),
        rd("payouts", ("race_id", "bet_type", "combo", "payout_yen")),
    )


_READ_ERRORS = (
    betslog.BetsLogError,
    shadow.ShadowError,
    backtest.BacktestDataError,
    OSError,
    pa.ArrowException,
    ValueError,
    KeyError,
)


def load_day(data_dir: Path, date: dt.date) -> DayRecords:
    """日 date の記録（ファイルが無い表は空。読めなければ DecayError）。"""
    try:
        return DayRecords(
            date=date,
            bets=betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, date),
            t5=betslog.read_day(data_dir, betslog.TABLE_ODDS_T5, date),
            probs=shadow.read_day(data_dir, shadow.TABLE_PROBS, date),
            snaps=shadow.read_day(data_dir, shadow.TABLE_SNAPSHOTS, date),
            final_odds=_read_final_odds(data_dir, date),
            outcomes=_read_outcomes(data_dir, date),
        )
    except _READ_ERRORS as e:
        raise DecayError(f"{date.isoformat()} の記録が読めない（{e}）") from e


def _day_settled(data_dir: Path, date: dt.date) -> bool:
    try:
        return bool(_read_final_odds(data_dir, date))
    except _READ_ERRORS as e:
        raise DecayError(f"{date.isoformat()} の確定オッズが読めない（{e}）") from e


# ---------------------------------------------------------------- 共通の小物（純粋）


def _opt_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except TypeError, ValueError:
        return None
    return f if math.isfinite(f) else None


def _dec(v: float) -> Decimal:
    return Decimal(str(v))


def _ev(p: float | None, odds: float | None) -> float | None:
    """本判定と同じ EV（Decimal(str(p)) * Decimal(str(odds)) を float に）。"""
    return shadow.ev_of(p, odds)


def _decision_row(r: Mapping[str, Any]) -> dict[str, Any]:
    """bets_log の行を判定時点の列だけに絞る（精算の列は読まない）。"""
    return {c: r.get(c) for c in DECISION_COLUMNS}


def _current_probs(
    bets_row: Mapping[str, Any], probs_by_race: Mapping[str, list[Mapping[str, Any]]]
) -> list[Mapping[str, Any]] | None:
    """そのレースの今の判定の probs（`shadow.final_rows` と同じ条件。無ければ None）。"""
    rows = probs_by_race.get(bets_row["race_id"])
    if not rows:
        return None
    decided = bets_row.get("decided_at")
    for pr in rows:
        if pr.get("decided_at") is None or (decided is not None and pr["decided_at"] < decided):
            return None
    return sorted(rows, key=lambda r: r["boat"])


def _group(rows: Sequence[Mapping[str, Any]], key: str = "race_id") -> dict[Any, list]:
    out: dict[Any, list] = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def band_of(x: float, edges: Sequence[float]) -> int:
    """下端を含む帯の番号（edges[i-1] <= x < edges[i] → i）。"""
    return bisect.bisect_right(list(edges), x)


def m2_cell(ev_t5: float, odds_t5: float) -> tuple[int, int]:
    """M2 のセル（EV 帯, オッズ帯）。EV < 1.1 の艇も EV 帯 0（外挿）。"""
    return band_of(ev_t5, M2_EV_EDGES), band_of(odds_t5, M2_ODDS_EDGES)


# ---------------------------------------------------------------- 観測（plan 2.1・2.2）


@dataclass(frozen=True)
class Obs:
    date: dt.date
    race_id: str
    boat: int
    role: str | None
    p_star: float | None
    odds_t5: float | None
    t5_state: str
    ev_t5: float | None
    final_odds: float | None
    excluded: str | None
    r: float | None
    l: float | None  # noqa: E741
    ev_final: float | None
    odds_t10: float | None
    odds_t2: float | None


def _exclusion(
    outcome: betslog.RaceOutcome | None, boat: int, t5_state: str, final: float | None
) -> str | None:
    if outcome is not None and outcome.canceled:
        return EXCL_CANCELED
    if not race_has_outcome(outcome):
        return EXCL_NO_OUTCOME
    assert outcome is not None
    if backtest.is_win_tokubarai(outcome.win_payouts):
        return EXCL_TOKUBARAI
    if t5_state != shadow.ODDS_PRICED:
        return _T5_EXCL.get(t5_state, EXCL_T5_MISSING)
    if final is None:
        _, status = outcome.results.get(boat, (None, None))
        if status in backtest._REFUND_STATUSES:
            return EXCL_ABSENT
        return EXCL_FINAL_MISSING
    return None


def observations(rec: DayRecords) -> list[Obs]:
    """日の記録の観測（レース × 艇）。役の艇は bets_log、ほかの艇は今の判定の probs（無ければ
    odds_t5 の priced の行、p* なし）。除外は plan 2.2 の順で最初に当たったもの。"""
    probs_by_race = _group(rec.probs)
    t5_by_race = _group(rec.t5)
    snap: dict[tuple[str, str, int], float] = {}
    for r in rec.snaps:
        o = _opt_float(r.get("odds"))
        if r.get("status") == shadow.STATUS_OK and o is not None and o > 0:
            snap[(r["race_id"], r["label"], r["boat"])] = o
    out: list[Obs] = []
    try:
        for raw in sorted(rec.bets, key=lambda r: r["race_id"]):
            row = _decision_row(raw)
            rid = row["race_id"]
            roles = shadow.role_boats(row)
            cur = _current_probs(row, probs_by_race)
            # 艇 → (p*, T-5 オッズ, 状態)
            boats: dict[int, tuple[float | None, float | None, str]] = {}
            if cur is not None:
                for pr in cur:
                    state = pr.get("odds_state") or shadow.ODDS_UNLISTED
                    o = _opt_float(pr.get("odds_t5")) if state == shadow.ODDS_PRICED else None
                    if state == shadow.ODDS_PRICED and o is None:
                        state = T5_MISSING
                    boats[int(pr["boat"])] = (_opt_float(pr.get("p_final")), o, state)
            else:
                for tr in t5_by_race.get(rid, []):
                    o = _opt_float(tr.get("odds"))
                    if o is not None and o > 0:
                        boats[int(tr["boat"])] = (None, o, shadow.ODDS_PRICED)
            for b in roles:
                o = _opt_float(row.get("odds_at_bet"))
                boats[b] = (
                    _opt_float(row.get("p_final")),
                    o,
                    shadow.ODDS_PRICED if o is not None else T5_MISSING,
                )
            outcome = rec.outcomes.get(rid)
            for b in sorted(boats):
                p, o, state = boats[b]
                if state != shadow.ODDS_PRICED:
                    o = None
                fo = _opt_float(rec.final_odds.get((rid, b)))
                if fo is not None and fo <= 0.0:
                    fo = None
                ex = _exclusion(outcome, b, state, fo)
                ok = ex is None and o is not None and fo is not None
                out.append(
                    Obs(
                        date=rec.date,
                        race_id=rid,
                        boat=b,
                        role=roles.get(b),
                        p_star=p,
                        odds_t5=o,
                        t5_state=state,
                        ev_t5=_ev(p, o),
                        final_odds=fo,
                        excluded=ex,
                        r=fo / o - 1 if ok else None,
                        l=math.log(fo / o) if ok else None,
                        ev_final=_ev(p, fo) if ok else None,
                        odds_t10=snap.get((rid, shadow.LABEL_T10, b)),
                        odds_t2=snap.get((rid, shadow.LABEL_T2, b)),
                    )
                )
    except backtest.BacktestDataError as e:
        raise DecayError(f"{rec.date.isoformat()} の成績が不正（{e}）") from e
    return out


# ---------------------------------------------------------------- 分布（plan 2.3）


def _median(xs: Sequence[float]) -> float | None:
    return statistics.median(xs) if xs else None


def _mean(xs: Sequence[float]) -> float | None:
    return statistics.fmean(xs) if xs else None


def _quartiles(xs: Sequence[float]) -> tuple[float | None, float | None]:
    if not xs:
        return None, None
    if len(xs) == 1:
        return xs[0], xs[0]
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], q[2]


def _stats(obs: Sequence[Obs]) -> dict[str, Any]:
    """除外でない観測の STATS（api 2.3）。"""
    rs = [o.r for o in obs if o.r is not None]
    ls = [o.l for o in obs if o.l is not None]
    q1, q3 = _quartiles(rs)
    base = [o for o in obs if o.ev_t5 is not None and o.ev_t5 >= KEEP_EV]
    keep = [o for o in base if o.ev_final is not None and o.ev_final >= KEEP_EV]
    t10 = [o.final_odds / o.odds_t10 - 1 for o in obs if o.odds_t10 and o.final_odds]
    t2 = [o.final_odds / o.odds_t2 - 1 for o in obs if o.odds_t2 and o.final_odds]
    return {
        "n": len(obs),
        "r_median": _median(rs),
        "r_q1": q1,
        "r_q3": q3,
        "l_median": _median(ls),
        "l_mean": _mean(ls),
        "ev_t5_median": _median([o.ev_t5 for o in obs if o.ev_t5 is not None]),
        "ev_final_median": _median([o.ev_final for o in obs if o.ev_final is not None]),
        "keep_n": len(keep),
        "keep_base": len(base),
        "keep_rate": len(keep) / len(base) if base else None,
        "t10_n": len(t10),
        "t10_r_median": _median(t10),
        "t2_n": len(t2),
        "t2_r_median": _median(t2),
    }


def _odds_key(o: Obs) -> str:
    return _ODDS_KEYS[band_of(o.odds_t5 or 0.0, REPORT_ODDS_EDGES)]


def _ev_key(o: Obs) -> str:
    return NO_P if o.ev_t5 is None else _EV_KEYS[band_of(o.ev_t5, REPORT_EV_EDGES)]


def _p_key(o: Obs) -> str:
    return NO_P if o.p_star is None else _P_KEYS[band_of(o.p_star, REPORT_P_EDGES)]


def _banded(obs: Sequence[Obs], keyf, keys: Sequence[str]) -> dict[str, dict]:
    groups: dict[str, list[Obs]] = {}
    for o in obs:
        groups.setdefault(keyf(o), []).append(o)
    return {k: _stats(groups[k]) for k in keys if k in groups}


def _population(obs: Sequence[Obs], days: Sequence[dt.date]) -> dict[str, Any]:
    excluded = Counter(o.excluded for o in obs if o.excluded is not None)
    ok = [o for o in obs if o.excluded is None]
    by_day = {d.isoformat(): _stats([o for o in ok if o.date == d]) for d in days}
    return {
        "excluded": dict(sorted(excluded.items())),
        "overall": _stats(ok),
        "by_day": by_day,
        "by_odds": _banded(ok, _odds_key, _ODDS_KEYS),
        "by_ev": _banded(ok, _ev_key, (*_EV_KEYS, NO_P)),
        "by_p": _banded(ok, _p_key, (*_P_KEYS, NO_P)),
    }


def distribution(
    obs: Sequence[Obs], *, days: Sequence[dt.date], unsettled: Sequence[dt.date]
) -> dict[str, Any]:
    """全艇・候補（買い＋候補つき見送り）・買いの 3 母集団の減衰の分布（JSON にできる dict）。"""
    days = sorted(days)
    return {
        "days": [d.isoformat() for d in days],
        "unsettled": [d.isoformat() for d in sorted(unsettled)],
        "populations": {
            "all": _population(obs, days),
            "candidates": _population([o for o in obs if o.role in _ROLES], days),
            "bets": _population([o for o in obs if o.role == shadow.ROLE_BET], days),
        },
    }


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:+.1f}%"


def _num(v: float | None, fmt: str = ".2f") -> str:
    return "-" if v is None else format(v, fmt)


def _stats_line(label: str, s: Mapping[str, Any]) -> str:
    keep = f"{s['keep_n']}/{s['keep_base']}" + (
        f"（{s['keep_rate'] * 100:.1f}%）" if s["keep_rate"] is not None else ""
    )
    line = (
        f"  {label:<12} n={s['n']:>4}  r 中央 {_pct(s['r_median'])}"
        f"（Q1 {_pct(s['r_q1'])}・Q3 {_pct(s['r_q3'])}）  l 中央 {_num(s['l_median'], '.3f')}"
        f"・平均 {_num(s['l_mean'], '.3f')}"
        f"  EV {_num(s['ev_t5_median'])}→{_num(s['ev_final_median'])}"
        f"  保持 {keep}"
    )
    if s["t10_n"]:
        line += f"  T-10→確定 {_pct(s['t10_r_median'])}（{s['t10_n']}）"
    if s["t2_n"]:
        line += f"  T-2→確定 {_pct(s['t2_r_median'])}（{s['t2_n']}）"
    return line


_POP_NAMES = {"all": "全艇", "candidates": "候補（買い＋候補つき見送り）", "bets": "買い"}


def report_text(dist: Mapping[str, Any]) -> str:
    """分布レポートの人が読むテキスト。"""
    lines = [
        "オッズ減衰の分布（r = 確定 ÷ T-5 − 1、l = ln(確定 ÷ T-5)、保持 = 確定 EV ≥ 1.0）",
        "対象の日: " + ("・".join(dist["days"]) or "なし"),
    ]
    if dist["unsettled"]:
        lines.append("未精算で外した日: " + "・".join(dist["unsettled"]))
    lines.append("注: probs の無い日は 0.0・欠場の艇を数えられない（全艇の母集団）")
    for key, pop in dist["populations"].items():
        lines.append("")
        lines.append(f"[{_POP_NAMES.get(key, key)}]")
        ex = pop["excluded"]
        lines.append(
            "  除外: " + ("・".join(f"{k} {v}" for k, v in sorted(ex.items()) if v) or "なし")
        )
        lines.append(_stats_line("全体", pop["overall"]))
        for title, part in (
            ("日別", "by_day"),
            ("オッズ帯", "by_odds"),
            ("EV 帯", "by_ev"),
            ("p* 帯", "by_p"),
        ):
            lines.append(f"  - {title}")
            for k, s in pop[part].items():
                lines.append(_stats_line(k, s))
    return "\n".join(lines)


# ---------------------------------------------------------------- 推定（plan 2.4）


def _usable_candidates(obs: Sequence[Obs], est_from: dt.date, est_to: dt.date) -> list[Obs]:
    return [
        o
        for o in obs
        if o.role in _ROLES
        and est_from <= o.date <= est_to
        and o.excluded is None
        and o.l is not None
    ]


def estimate(
    obs: Sequence[Obs],
    *,
    version: int,
    status: str,
    est_from: dt.date,
    est_to: dt.date,
    created_at: dt.datetime,
) -> dict[str, Any]:
    """候補（除外なし）の l から M1・M2 を推定した版（coverage・last_settled_at_creation は
    書く側が足す）。使える候補が無ければ DecayError。"""
    if status not in STATUSES:
        raise DecayError(f"status は {STATUSES} のどれか: {status!r}")
    if est_from > est_to:
        raise DecayError(f"推定期間の始まりが終わりより後: {est_from} > {est_to}")
    role_obs = [o for o in obs if o.role in _ROLES and est_from <= o.date <= est_to]
    use = _usable_candidates(obs, est_from, est_to)
    if not use:
        raise DecayError(f"{est_from}〜{est_to} に使える候補が無い（推定しない）")
    ls = [o.l for o in use]
    m = statistics.median(ls)
    by_cell: dict[tuple[int, int], list[float]] = {}
    for o in use:
        by_cell.setdefault(m2_cell(o.ev_t5, o.odds_t5), []).append(o.l)
    cells = []
    for e in range(len(M2_EV_EDGES) + 1):
        for ob in range(len(M2_ODDS_EDGES) + 1):
            vals = by_cell.get((e, ob), [])
            n_c = len(vals)
            m_c = statistics.median(vals) if vals else None
            lh = m if not vals else (n_c * m_c + SHRINK_K * m) / (n_c + SHRINK_K)
            cells.append({"ev_band": e, "odds_band": ob, "n": n_c, "median_l": m_c, "l_hat": lh})
    n_by_day = Counter(o.date.isoformat() for o in use)
    for o in role_obs:
        n_by_day.setdefault(o.date.isoformat(), 0)
    keyed = sorted((o.race_id, o.boat, repr(o.l)) for o in use)
    sha = hashlib.sha256(json.dumps(keyed, ensure_ascii=False).encode("utf-8")).hexdigest()
    return {
        "format": PARAMS_FORMAT,
        "format_version": PARAMS_FORMAT_VERSION,
        "version": version,
        "status": status,
        "est_from": est_from.isoformat(),
        "est_to": est_to.isoformat(),
        "created_at": created_at.isoformat(),
        "population": "candidates",
        "n": len(use),
        "n_by_day": dict(sorted(n_by_day.items())),
        "excluded": dict(sorted(Counter(o.excluded for o in role_obs if o.excluded).items())),
        "inputs_sha256": sha,
        "m1": {"l_hat": m, "factor": math.exp(m)},
        "m2": {
            "ev_edges": list(M2_EV_EDGES),
            "odds_edges": list(M2_ODDS_EDGES),
            "shrink_k": SHRINK_K,
            "cells": cells,
        },
    }


def _is_int(v: Any) -> bool:
    return isinstance(v, numbers.Integral) and not isinstance(v, bool)


def _is_finite(v: Any) -> bool:
    return isinstance(v, numbers.Real) and not isinstance(v, bool) and math.isfinite(float(v))


def _iso_date(v: Any, what: str) -> dt.date:
    if not isinstance(v, str) or not _ISO_DATE.match(v):
        raise DecayError(f"版の {what} が YYYY-MM-DD でない: {v!r}")
    try:
        return dt.date.fromisoformat(v)
    except ValueError as e:
        raise DecayError(f"版の {what} が日付でない: {v!r}") from e


def _edges(v: Any, what: str) -> list[float]:
    if not isinstance(v, list) or not v or not all(_is_finite(x) for x in v):
        raise DecayError(f"版の m2.{what} が数の並びでない: {v!r}")
    if any(a >= b for a, b in zip(v, v[1:], strict=False)):
        raise DecayError(f"版の m2.{what} が増えていない: {v!r}")
    return [float(x) for x in v]


def validate_params(d: Mapping, *, version: int | None = None) -> dict:
    """版の中身を検査して dict で返す（形が違えば DecayError）。"""
    if not isinstance(d, Mapping):
        raise DecayError("版が JSON のオブジェクトでない")
    if d.get("format") != PARAMS_FORMAT:
        raise DecayError(f"版の format が {PARAMS_FORMAT} でない: {d.get('format')!r}")
    if d.get("format_version") != PARAMS_FORMAT_VERSION or not _is_int(d.get("format_version")):
        raise DecayError(f"版の format_version が {PARAMS_FORMAT_VERSION} でない")
    v = d.get("version")
    if not _is_int(v) or v < 1:
        raise DecayError(f"版の version が 1 以上の整数でない: {v!r}")
    if version is not None and v != version:
        raise DecayError(f"版のファイル名の版数 {version} と中身の version {v} が違う")
    if d.get("status") not in STATUSES:
        raise DecayError(f"版の status が {STATUSES} のどれでもない: {d.get('status')!r}")
    a = _iso_date(d.get("est_from"), "est_from")
    b = _iso_date(d.get("est_to"), "est_to")
    if a > b:
        raise DecayError(f"版の推定期間の始まりが終わりより後: {a} > {b}")
    _iso_date(d.get("last_settled_at_creation"), "last_settled_at_creation")
    cov = d.get("coverage")
    if not isinstance(cov, Mapping):
        raise DecayError("版に coverage（日ごとの網羅）が無い")
    for k, c in cov.items():
        _iso_date(k, "coverage の日")
        if not isinstance(c, Mapping) or not isinstance(c.get("complete"), bool):
            raise DecayError(f"版の coverage の {k} の形が違う")
    if not isinstance(d.get("created_at"), str):
        raise DecayError("版に created_at が無い")
    n = d.get("n")
    if not _is_int(n) or n < 1:
        raise DecayError(f"版の n が 1 以上の整数でない: {n!r}")
    m1 = d.get("m1")
    if not isinstance(m1, Mapping) or not _is_finite(m1.get("l_hat")):
        raise DecayError("版の m1.l_hat が有限の数でない")
    m2 = d.get("m2")
    if not isinstance(m2, Mapping):
        raise DecayError("版に m2 が無い")
    ev_edges = _edges(m2.get("ev_edges"), "ev_edges")
    odds_edges = _edges(m2.get("odds_edges"), "odds_edges")
    if not _is_int(m2.get("shrink_k")) or m2["shrink_k"] < 0:
        raise DecayError(f"版の m2.shrink_k が 0 以上の整数でない: {m2.get('shrink_k')!r}")
    cells = m2.get("cells")
    want = [(e, o) for e in range(len(ev_edges) + 1) for o in range(len(odds_edges) + 1)]
    if not isinstance(cells, list) or len(cells) != len(want):
        raise DecayError(f"版の m2.cells が {len(want)} 個でない")
    got = []
    for c in cells:
        if not isinstance(c, Mapping):
            raise DecayError("版の m2.cells の要素がオブジェクトでない")
        if not _is_finite(c.get("l_hat")):
            raise DecayError(f"版の m2 のセルの l_hat が有限の数でない: {c.get('l_hat')!r}")
        if not _is_int(c.get("n")) or c["n"] < 0:
            raise DecayError("版の m2 のセルの n が 0 以上の整数でない")
        if c.get("median_l") is not None and not _is_finite(c.get("median_l")):
            raise DecayError("版の m2 のセルの median_l が有限の数でない")
        got.append((c.get("ev_band"), c.get("odds_band")))
    if got != want:
        raise DecayError("版の m2.cells の帯の組が揃っていない")
    return json.loads(json.dumps(d, allow_nan=False))


def _cell_of(params: Mapping, ev_t5: float, odds_t5: float) -> tuple[int, int]:
    m2 = params["m2"]
    return band_of(ev_t5, m2["ev_edges"]), band_of(odds_t5, m2["odds_edges"])


def l_hat(params: Mapping, model: str, ev_t5: float, odds_t5: float) -> float:
    """版の l̂（M1 は全体、M2 は (EV_T5, T-5) のセル）。"""
    if model == MODEL_M1:
        return float(params["m1"]["l_hat"])
    if model == MODEL_M2:
        e, o = _cell_of(params, ev_t5, odds_t5)
        for c in params["m2"]["cells"]:
            if c["ev_band"] == e and c["odds_band"] == o:
                return float(c["l_hat"])
        raise DecayError(f"版 v{params.get('version')} に M2 のセル ({e}, {o}) が無い")
    raise ValueError(f"model は M1 / M2: {model!r}")


# ---------------------------------------------------------------- 選別（plan 2.7）


def _rules_of(row: Mapping[str, Any]) -> tuple[Decimal, Decimal, Decimal, float] | None:
    """rules_json の (ev_min, p_min, odds_max, ev_min の float)。読めなければ None。"""
    text = row.get("rules_json")
    if not isinstance(text, str):
        return None
    try:
        d = json.loads(text)
        vals = [d["ev_min"], d["p_min"], d["odds_max"]]
    except ValueError, TypeError, KeyError:
        return None
    if not all(_is_finite(v) for v in vals):
        return None
    try:
        ev_min, p_min, odds_max = (_dec(float(v)) for v in vals)
    except InvalidOperation:
        return None
    return ev_min, p_min, odds_max, float(vals[0])


def _empty_pick() -> dict[str, Any]:
    return {
        "boat": None,
        "p_star": None,
        "odds_t5": None,
        "ev_t5": None,
        "l_hat": None,
        "ev_hat": None,
        "cell": None,
    }


def select_day(
    date: dt.date,
    bets: Sequence[Mapping],
    t5: Sequence[Mapping],
    probs: Sequence[Mapping],
    params_list: Sequence[Mapping],
    *,
    selected_at: dt.datetime,
) -> list[dict]:
    """全レース × (M0, 版ごとの M1・M2) の選別の行。確定オッズ・成績は引数に無い。"""
    probs_by_race = _group(probs)
    t5_by_race = _group(t5)
    versions = sorted(params_list, key=lambda p: p["version"])
    out: list[dict] = []
    for raw in sorted(bets, key=lambda r: r["race_id"]):
        row = _decision_row(raw)
        rid = row["race_id"]
        roles = shadow.role_boats(row)
        cur = _current_probs(row, probs_by_race)
        universe = UNIVERSE_ALL if cur is not None else UNIVERSE_CANDIDATE
        decided = row.get("decided_at")
        close_time = row.get("close_time")
        # T-5 の取得時刻
        odds_at = None
        if cur is not None:
            odds_at = next((pr["odds_at"] for pr in cur if pr.get("odds_at") is not None), None)
        if odds_at is None:
            fetched = [r["fetched_at"] for r in t5_by_race.get(rid, []) if r.get("fetched_at")]
            odds_at = max(fetched) if fetched else decided
        rules = _rules_of(row)
        excluded: str | None = None
        if close_time is None:
            excluded = SEL_NO_CLOSE_TIME
        elif rules is None:
            excluded = SEL_NO_RULES
        else:
            close_at = dt.datetime.combine(row.get("date") or date, close_time, tzinfo=JST)
            if decided is None or odds_at is None or odds_at >= close_at or decided >= close_at:
                excluded = SEL_LATE
        # 艇 → (p*, T-5)
        runners: dict[int, tuple[float, float]] = {}
        if cur is not None:
            for pr in cur:
                if pr.get("odds_state") != shadow.ODDS_PRICED:
                    continue
                p, o = _opt_float(pr.get("p_final")), _opt_float(pr.get("odds_t5"))
                if p is not None and o is not None:
                    runners[int(pr["boat"])] = (p, o)
        for b in roles:
            runners.pop(b, None)
            p, o = _opt_float(row.get("p_final")), _opt_float(row.get("odds_at_bet"))
            if p is not None and o is not None:
                runners[b] = (p, o)
        eligible: list[tuple[int, float, float, Decimal]] = []
        if rules is not None:
            ev_min_d, p_min_d, odds_max_d, _ = rules
            for b in sorted(runners):
                p, o = runners[b]
                o_d = _dec(o)
                if _dec(p) < p_min_d or o_d <= Decimal(1) or o_d > odds_max_d:
                    continue
                eligible.append((b, p, o, _dec(p) * o_d))

        base = {
            "race_id": rid,
            "date": row.get("date") or date,
            "universe": universe,
            "excluded": excluded,
            "n_eligible": len(eligible) if excluded is None else None,
            "decided_at": decided,
            "odds_at": odds_at,
            "close_time": close_time,
            "selected_at": selected_at,
        }

        def emit(model: str, version: int, pick: Mapping[str, Any], base=base) -> None:
            out.append({**base, "model": model, "param_version": version, **pick})

        # M0：EV_T5 ≥ ev_min の中で (EV_T5, p*, −艇) が最大
        pick = _empty_pick()
        if excluded is None and rules is not None:
            ev_min_d = rules[0]
            best = None
            for b, p, o, ev_d in eligible:
                if ev_d < ev_min_d:
                    continue
                key = (ev_d, _dec(p), -b)
                if best is None or key > best[0]:
                    best = (key, b, p, o, float(ev_d))
            if best is not None:
                _, b, p, o, ev = best
                pick = {**pick, "boat": b, "p_star": p, "odds_t5": o, "ev_t5": ev, "ev_hat": ev}
        emit(MODEL_M0, 0, pick)
        for params in versions:
            for model in (MODEL_M1, MODEL_M2):
                pick = _empty_pick()
                if excluded is None and rules is not None:
                    ev_min = rules[3]
                    best = None
                    for b, p, o, ev_d in eligible:
                        ev = float(ev_d)
                        lh = l_hat(params, model, ev, o)
                        ev_hat = ev * math.exp(lh)
                        if ev_hat < ev_min:
                            continue
                        key = (ev_hat, p, -b)
                        if best is None or key > best[0]:
                            best = (key, b, p, o, ev, lh, ev_hat)
                    if best is not None:
                        _, b, p, o, ev, lh, ev_hat = best
                        cell = None
                        if model == MODEL_M2:
                            e, ob = _cell_of(params, ev, o)
                            cell = f"e{e}o{ob}"
                        pick = {
                            "boat": b,
                            "p_star": p,
                            "odds_t5": o,
                            "ev_t5": ev,
                            "l_hat": lh,
                            "ev_hat": ev_hat,
                            "cell": cell,
                        }
                emit(model, int(params["version"]), pick)
    return out


# ---------------------------------------------------------------- 採点（plan 2.8）


def score_day(
    rec: DayRecords, select_rows: Sequence[Mapping], *, scored_at: dt.datetime
) -> list[dict]:
    """select の艇のある行に確定オッズ・成績を結合した行（状態は plan 2.8 の順）。"""
    decided = {r["race_id"]: r.get("decided_at") for r in rec.bets}
    out: list[dict] = []
    for s in sorted(select_rows, key=lambda r: tuple(r[k] for k in _SELECT_KEY)):
        if s.get("boat") is None:
            continue
        rid, boat = s["race_id"], int(s["boat"])
        outcome = rec.outcomes.get(rid)
        fo = _opt_float(rec.final_odds.get((rid, boat)))
        if fo is not None and fo <= 0.0:
            fo = None
        status = None
        if outcome is not None:
            _, status = outcome.results.get(boat, (None, None))
        try:
            if rid not in decided or s.get("decided_at") != decided[rid]:
                state = SCORE_STALE
            elif outcome is not None and outcome.canceled:
                state = SCORE_CANCELED
            elif not race_has_outcome(outcome):
                state = SCORE_NO_OUTCOME
            elif backtest.is_win_tokubarai(outcome.win_payouts):
                state = SCORE_TOKUBARAI
            elif fo is None and status in backtest._REFUND_STATUSES:
                state = SCORE_ABSENT
            elif fo is None:
                state = SCORE_FINAL_MISSING
            else:
                state = SCORE_OK
            result = payout = None
            if state not in (SCORE_STALE, SCORE_NO_OUTCOME):
                assert outcome is not None
                payout, hit, refund = backtest.resolve_win_payout_yen(
                    100,
                    boat,
                    win_payouts_by_boat=outcome.win_payouts,
                    race_canceled=outcome.canceled,
                    boat_status=status,
                )
                result = (
                    betslog.RESULT_REFUND
                    if refund
                    else (betslog.RESULT_HIT if hit else betslog.RESULT_LOSE)
                )
        except (backtest.BacktestDataError, ValueError) as e:
            raise DecayError(f"{rid} の成績が不正（{e}）") from e
        row = {c: s.get(c) for c in _SCORED_FROM_SELECT}
        ok = state == SCORE_OK and s.get("odds_t5")
        ev_final = _ev(s.get("p_star"), fo) if ok else None
        row.update(
            final_odds=fo,
            ev_final=ev_final,
            r=fo / s["odds_t5"] - 1 if ok else None,
            l=math.log(fo / s["odds_t5"]) if ok else None,
            keep=(ev_final >= KEEP_EV) if ev_final is not None else None,
            result=result,
            payout_per100=payout,
            score_state=state,
            scored_at=scored_at,
        )
        out.append(row)
    return out


# ---------------------------------------------------------------- 集計（plan 2.9・2.10）


def _role_boat(row: Mapping[str, Any]) -> int | None:
    roles = shadow.role_boats(row)
    return next(iter(roles), None)


def _metrics(
    days: Sequence[dt.date],
    select_by_day: Mapping[dt.date, Sequence[Mapping]],
    scored_by_day: Mapping[dt.date, Sequence[Mapping]],
    bets_by_day: Mapping[dt.date, Sequence[Mapping]],
    model: str,
    version: int,
) -> dict[str, Any]:
    races = 0
    input_missing = 0
    selected = 0
    sc: list[Mapping] = []
    for d in days:
        rids = {r["race_id"] for r in bets_by_day.get(d, [])}
        races += len(rids)
        sel = {
            r["race_id"]: r
            for r in select_by_day.get(d, [])
            if r["model"] == model and r["param_version"] == version
        }
        for rid in rids:
            s = sel.get(rid)
            if (
                s is None
                or s.get("excluded") is not None
                or (model != MODEL_M0 and s.get("universe") == UNIVERSE_CANDIDATE)
            ):
                input_missing += 1
        selected += sum(1 for rid, s in sel.items() if rid in rids and s.get("boat") is not None)
        sc.extend(
            r
            for r in scored_by_day.get(d, [])
            if r["model"] == model and r["param_version"] == version and r["race_id"] in rids
        )
    ok = [r for r in sc if r["score_state"] == SCORE_OK]
    res = [r for r in sc if r.get("result") is not None]
    final_missing = sum(1 for r in sc if r["score_state"] == SCORE_FINAL_MISSING)
    stale = sum(1 for r in sc if r["score_state"] == SCORE_STALE)
    mean_ev_hat = _mean([r["ev_hat"] for r in ok if r.get("ev_hat") is not None])
    mean_ev_final = _mean([r["ev_final"] for r in ok if r.get("ev_final") is not None])
    if model == MODEL_M0:
        resid = [r["l"] for r in ok if r.get("l") is not None]
    else:
        resid = [
            r["l"] - r["l_hat"] for r in ok if r.get("l") is not None and r.get("l_hat") is not None
        ]
    if races == 0:
        missing_rate = None
    else:
        rates = [input_missing / races]
        if selected:
            rates.append((final_missing + stale) / selected)
        missing_rate = max(rates)
    return {
        "races": races,
        "selected": selected,
        "scored": len(ok),
        "mean_ev_t5": _mean([r["ev_t5"] for r in ok if r.get("ev_t5") is not None]),
        "mean_ev_hat": mean_ev_hat,
        "mean_ev_final": mean_ev_final,
        "median_ev_final": _median([r["ev_final"] for r in ok if r.get("ev_final") is not None]),
        "keep_rate": (sum(1 for r in ok if r.get("keep")) / len(ok)) if ok else None,
        "median_r": _median([r["r"] for r in ok if r.get("r") is not None]),
        "roi": (sum(int(r["payout_per100"] or 0) for r in res) / (100 * len(res))) if res else None,
        "hits": sum(1 for r in res if r["result"] == betslog.RESULT_HIT),
        "calibration": (
            mean_ev_final / mean_ev_hat if mean_ev_final is not None and mean_ev_hat else None
        ),
        "median_l_resid": _median(resid),
        "input_missing": input_missing,
        "final_missing": final_missing,
        "stale": stale,
        "missing_rate": missing_rate,
    }


def _promotion(period: Mapping[str, Any], model: str, provisional: bool) -> dict[str, bool]:
    m0, m = period[MODEL_M0], period[model]
    ef, ef0 = m["mean_ev_final"], m0["mean_ev_final"]
    cal = m["calibration"]
    lo, hi = PROMO_CALIBRATION
    out = {
        "provisional": provisional,
        "ev_final_gt_m0": ef is not None and ef0 is not None and ef > ef0,
        "ev_final_ge_min": ef is not None and ef >= PROMO_MIN_EV_FINAL,
        "n_ge_min": m["selected"] >= PROMO_MIN_N,
        "calibration_ok": cal is not None and lo <= cal <= hi,
        "share_ge_min": m0["selected"] > 0
        and m["selected"] >= PROMO_MIN_SHARE_OF_M0 * m0["selected"],
        "missing_ok": m["missing_rate"] is not None and m["missing_rate"] < PROMO_MAX_MISSING,
    }
    out["all"] = all(v for k, v in out.items() if k != "provisional")
    return out


def _primary(params_list: Sequence[Mapping]) -> tuple[int | None, int | None]:
    """(主の版, 最新の正式版)。"""
    vs = sorted(params_list, key=lambda p: p["version"])
    off = [p["version"] for p in vs if p["status"] == STATUS_OFFICIAL]
    official = off[-1] if off else None
    if official is not None:
        return official, official
    return (vs[-1]["version"] if vs else None), None


def summarize(
    select_by_day: Mapping[dt.date, Sequence[Mapping]],
    scored_by_day: Mapping[dt.date, Sequence[Mapping]],
    bets_by_day: Mapping[dt.date, Sequence[Mapping]],
    params_list: Sequence[Mapping],
    *,
    settled_days: Sequence[dt.date],
    generated_at: dt.datetime,
    official_note: str | None,
) -> dict:
    """版ごとに推定期間内・後で M0・M1・M2 を同じ日の集合で集計した dict（JSON にできる）。"""
    settled = sorted(set(settled_days))
    vs = sorted(params_list, key=lambda p: p["version"])
    primary, official = _primary(vs)
    # 整合：probs のあるレースの M0 と bets_log の役の艇
    checked = 0
    mismatch: list[str] = []
    for d in sorted(select_by_day):
        logs = {r["race_id"]: r for r in bets_by_day.get(d, [])}
        for s in select_by_day[d]:
            if s["model"] != MODEL_M0 or s.get("universe") != UNIVERSE_ALL:
                continue
            if s.get("excluded") is not None:
                continue
            log = logs.get(s["race_id"])
            if log is None or log.get("decided_at") != s.get("decided_at"):
                continue  # 後で判定し直したレース（stale）は比べない
            checked += 1
            if s.get("boat") != _role_boat(log):
                mismatch.append(s["race_id"])
    by_version: dict[str, Any] = {}
    for p in vs:
        v = int(p["version"])
        a, b = dt.date.fromisoformat(p["est_from"]), dt.date.fromisoformat(p["est_to"])
        last = dt.date.fromisoformat(p["last_settled_at_creation"])
        after = max(b, last)
        in_days = [d for d in settled if d in bets_by_day and a <= d <= b]
        out_days = [d for d in settled if d in bets_by_day and d > after]
        periods = {}
        for name, days in (("in_sample", in_days), ("out_of_sample", out_days)):
            periods[name] = {
                "days": [d.isoformat() for d in days],
                **{
                    m: _metrics(
                        days,
                        select_by_day,
                        scored_by_day,
                        bets_by_day,
                        m,
                        0 if m == MODEL_M0 else v,
                    )
                    for m in MODELS
                },
            }
        prov = p["status"] != STATUS_OFFICIAL
        periods["promotion"] = {
            m: _promotion(periods["out_of_sample"], m, prov) for m in (MODEL_M1, MODEL_M2)
        }
        by_version[str(v)] = periods
    return {
        "generated_at": generated_at.isoformat(),
        "selected_days": [d.isoformat() for d in sorted(select_by_day)],
        "settled_days": [d.isoformat() for d in settled],
        "versions": [
            {
                "version": int(p["version"]),
                "status": p["status"],
                "est_from": p["est_from"],
                "est_to": p["est_to"],
                "n": p["n"],
                "m1_l_hat": p["m1"]["l_hat"],
            }
            for p in vs
        ],
        "primary_version": primary,
        "official": {"version": official, "note": official_note},
        "consistency": {
            "races_checked": checked,
            "m0_mismatch": len(mismatch),
            "mismatch_races": mismatch,
        },
        "by_version": by_version,
    }


def _metrics_line(model: str, m: Mapping[str, Any]) -> str:
    return (
        f"    {model:<3} レース {m['races']}・選別 {m['selected']}・採点 {m['scored']}"
        f"  平均 EV T-5 {_num(m['mean_ev_t5'])}・補正 {_num(m['mean_ev_hat'])}"
        f"・確定 {_num(m['mean_ev_final'])}（中央 {_num(m['median_ev_final'])}）"
        f"  保持 {_pct(m['keep_rate']).lstrip('+')}  r 中央 {_pct(m['median_r'])}"
        f"  キャリブレーション {_num(m['calibration'])}  回収率（参考） {_num(m['roi'])}"
        f"  的中 {m['hits']}  欠測率 {_pct(m['missing_rate']).lstrip('+')}"
        f"（入力 {m['input_missing']}・確定なし {m['final_missing']}・stale {m['stale']}）"
    )


def summary_text(summary: Mapping) -> str:
    """集計の人が読むテキスト（先頭に正式版を待っている理由）。"""
    lines: list[str] = []
    note = summary["official"].get("note")
    if note:
        lines.append(note)
    pv = summary["primary_version"]
    lines.append(
        f"シャドー採点の集計（{summary['generated_at']}）: 主の版 "
        + (f"v{pv}" if pv is not None else "なし（M0 だけ）")
        + f"・選別 {len(summary['selected_days'])} 日・採点 {len(summary['settled_days'])} 日"
    )
    c = summary["consistency"]
    lines.append(
        f"整合（M0 と本判定の候補）: 確かめた {c['races_checked']} レース・"
        f"不一致 {c['m0_mismatch']}"
        + (f"（{'・'.join(c['mismatch_races'][:10])}）" if c["mismatch_races"] else "")
    )
    for v in summary["versions"]:
        tag = "正式版" if v["status"] == STATUS_OFFICIAL else "暫定版（参考）"
        lines.append("")
        lines.append(
            f"v{v['version']} {tag}: 推定 {v['est_from']}〜{v['est_to']}・候補 {v['n']} 件・"
            f"M1 l̂ {v['m1_l_hat']:.3f}（× {math.exp(v['m1_l_hat']):.2f}）"
        )
        bv = summary["by_version"][str(v["version"])]
        for name, title in (("in_sample", "推定期間内"), ("out_of_sample", "推定期間後")):
            per = bv[name]
            lines.append(f"  {title}: " + ("・".join(per["days"]) or "日なし"))
            for m in MODELS:
                lines.append(_metrics_line(m, per[m]))
        for m in (MODEL_M1, MODEL_M2):
            pr = bv["promotion"][m]
            flags = "・".join(f"{k}={'○' if val else '×'}" for k, val in pr.items() if k != "all")
            lines.append(
                f"  昇格条件（案）{m}: {'満たす' if pr['all'] else '満たさない'}（{flags}）"
                + ("（暫定版なので参考）" if pr["provisional"] else "")
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- パス・ロック


def decay_dir(data_dir: Path) -> Path:
    return shadow.shadow_dir(data_dir) / DECAY_SUBDIR


def params_path(data_dir: Path, version: int) -> Path:
    return decay_dir(data_dir) / PARAMS_SUBDIR / f"v{version}.json"


def select_path(data_dir: Path, date: dt.date) -> Path:
    return decay_dir(data_dir) / SELECT_SUBDIR / f"{date:%Y%m%d}.parquet"


def scored_path(data_dir: Path, date: dt.date) -> Path:
    return decay_dir(data_dir) / SCORED_SUBDIR / f"{date:%Y%m%d}.parquet"


def stop_path(data_dir: Path) -> Path:
    return decay_dir(data_dir) / STOP_NAME


def lock_path(data_dir: Path) -> Path:
    return Path(data_dir) / betslog.TODAY_SUBDIR / ".locks" / LOCK_NAME


@contextlib.contextmanager
def decay_lock(data_dir: Path) -> Iterator[Path]:
    """decay の書き込みの排他（shadow_lock と同じ作り）。取れなければ DecayBusy。"""
    path = lock_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")  # noqa: SIM115
    try:
        if not fetch._try_lock(f):
            raise DecayBusy(f"別の boatev decay が動いている: ロックファイル {path}")
        try:
            yield path
        finally:
            with contextlib.suppress(OSError):
                fetch._unlock(f)
    finally:
        f.close()


def record_days(data_dir: Path) -> list[dt.date]:
    """bets_log のある日（昇順）。"""
    return betslog.list_days(data_dir, betslog.TABLE_BETS_LOG)


def _jst(now: dt.datetime | None) -> dt.datetime:
    if now is None:
        return dt.datetime.now(JST)
    if now.tzinfo is None:
        return now.replace(tzinfo=JST)
    return now.astimezone(JST)


# ---------------------------------------------------------------- 版の読み書き


def _params_files(data_dir: Path) -> list[tuple[int, Path]]:
    d = decay_dir(data_dir) / PARAMS_SUBDIR
    if not d.is_dir():
        return []
    out = []
    for p in d.iterdir():
        m = _PARAMS_NAME.match(p.name)
        if m and p.is_file():
            out.append((int(m.group(1)), p))
    return sorted(out)


def load_params(data_dir: Path) -> tuple[list[dict], list[str]]:
    """(検査を通った版（版数順）, 使えない版の説明)。"""
    good: list[dict] = []
    problems: list[str] = []
    for v, p in _params_files(data_dir):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            good.append(validate_params(d, version=v))
        except (OSError, ValueError, DecayError) as e:
            problems.append(f"{p.name} は使わない（{e}）")
    return good, problems


def _day_files(d: Path) -> list[tuple[dt.date, Path]]:
    if not d.is_dir():
        return []
    out = []
    for p in d.iterdir():
        m = _DAY_FILE.match(p.name)
        if not m or not p.is_file():
            continue
        try:
            out.append((dt.datetime.strptime(m.group(1), "%Y%m%d").date(), p))
        except ValueError:
            continue
    return sorted(out)


def _read_table(path: Path, schema: pa.Schema) -> list[dict]:
    if not path.is_file():
        return []
    try:
        t = pq.read_table(path)
        return t.select(schema.names).cast(schema).to_pylist()
    except (OSError, pa.ArrowException, ValueError, KeyError) as e:
        raise DecayError(f"読めない: {path}（{e}）") from e


def read_select(data_dir: Path, date: dt.date) -> list[dict]:
    return _read_table(select_path(data_dir, date), SELECT_SCHEMA)


def _used_versions(data_dir: Path) -> set[int]:
    """params の v<N>.json の名前（検査に落ちたものも）と select に出た param_version。"""
    used = {v for v, _ in _params_files(data_dir)}
    for _, p in _day_files(decay_dir(data_dir) / SELECT_SUBDIR):
        try:
            col = pq.read_table(p, columns=["param_version"]).column("param_version")
        except (OSError, pa.ArrowException, KeyError) as e:
            raise DecayError(f"select が読めない（版数を数えられない）: {p}（{e}）") from e
        used.update(int(v) for v in col.to_pylist() if v is not None)
    return used


def next_version(data_dir: Path) -> int:
    return max(_used_versions(data_dir), default=0) + 1


def write_params(data_dir: Path, params: Mapping) -> Path:
    """版を書く（同じ版のファイルがあれば DecayError で書かない。一時ファイル → 排他の作成）。"""
    p = validate_params(params)
    dest = params_path(data_dir, p["version"])
    if dest.exists():
        raise DecayError(f"版 v{p['version']} はもうある（書き換えない）: {dest}")
    text = json.dumps(p, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    tmp = dest.parent / f".{dest.name}.{secrets.token_hex(4)}.tmp"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, dest)  # 既存なら FileExistsError（上書きしない）
    except FileExistsError as e:
        raise DecayError(f"版 v{p['version']} はもうある（書き換えない）: {dest}") from e
    except OSError as e:
        raise DecayError(f"版 v{p['version']} を書けない: {dest}（{e}）") from e
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()
    return dest


def _write_parquet(path: Path, rows: Sequence[Mapping], schema: pa.Schema) -> None:
    try:
        t = pa.Table.from_pylist([dict(r) for r in rows], schema=schema)
    except (pa.ArrowException, TypeError, ValueError, OverflowError) as e:
        raise DecayError(f"行を表にできない: {path}（{e}）") from e
    try:
        betslog._replace_atomic(path, lambda f: pq.write_table(t, f))
    except (OSError, pa.ArrowException) as e:
        # Windows では読み手がファイルを開いていると os.replace が PermissionError
        raise DecayError(f"書けない: {path}（{e}）") from e


def _write_text(path: Path, text: str) -> None:
    data = text.encode("utf-8")
    try:
        betslog._replace_atomic(path, lambda f: f.write(data))
    except OSError as e:
        raise DecayError(f"書けない: {path}（{e}）") from e


# ---------------------------------------------------------------- コマンド


def _p(msg: str) -> None:
    print(msg, flush=True)


def _err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def run_report(
    cfg: Any,
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    json_path: Path | None = None,
    now: dt.datetime | None = None,
) -> int:
    """分布レポート（読むだけ。今日の記録は開かない）。"""
    today = _jst(now).date()
    data_dir = Path(cfg.data_dir)
    days = record_days(data_dir)
    yesterday = today - dt.timedelta(days=1)
    end = yesterday if end is None or end >= today else end
    if start is None:
        start = days[0] if days else end
    target = [d for d in days if start <= d <= end]
    if not target:
        _p(f"boatev decay --report: 対象の日が無い（{start}〜{end}）")
        return EXIT_OK
    obs: list[Obs] = []
    settled: list[dt.date] = []
    unsettled: list[dt.date] = []
    try:
        for d in target:
            rec = load_day(data_dir, d)
            if not rec.settled:
                unsettled.append(d)
                continue
            settled.append(d)
            obs.extend(observations(rec))
    except DecayError as e:
        _err(f"boatev decay --report: {e}")
        return EXIT_ERROR
    dist = distribution(obs, days=settled, unsettled=unsettled)
    _p(report_text(dist))
    if json_path is not None:
        path = Path(json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(dist, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        _p(f"JSON: {path}")
    return EXIT_OK


def _last_settled(
    data_dir: Path, days: Sequence[dt.date], today: dt.date, known: Mapping[dt.date, bool]
) -> dt.date | None:
    """作成時点の最後の精算済みの日（今日より前の記録の日だけを見る）。"""
    for d in sorted((d for d in days if d < today), reverse=True):
        ok = known[d] if d in known else _day_settled(data_dir, d)
        if ok:
            return d
    return None


def _build_params(
    data_dir: Path,
    recs: Mapping[dt.date, DayRecords],
    *,
    start: dt.date,
    end: dt.date,
    status: str,
    now: dt.datetime,
    all_days: Sequence[dt.date],
) -> dict:
    obs: list[Obs] = []
    cov: dict[str, Any] = {}
    for d in sorted(recs):
        obs.extend(observations(recs[d]))
        cov[d.isoformat()] = day_coverage(recs[d])
    p = estimate(
        obs,
        version=next_version(data_dir),
        status=status,
        est_from=start,
        est_to=end,
        created_at=now,
    )
    p["coverage"] = cov
    known = {d: r.settled for d, r in recs.items()}
    last = _last_settled(data_dir, all_days, now.date(), known)
    p["last_settled_at_creation"] = (last or end).isoformat()
    return p


def _params_brief(p: Mapping[str, Any]) -> str:
    tag = "正式版" if p["status"] == STATUS_OFFICIAL else "暫定版"
    return (
        f"v{p['version']}（{tag}、{p['est_from']}〜{p['est_to']}、候補 {p['n']} 件、"
        f"M1 l̂ {p['m1']['l_hat']:.3f} × {p['m1']['factor']:.2f}）"
    )


def run_estimate(
    cfg: Any,
    *,
    start: dt.date,
    end: dt.date,
    official: bool = False,
    allow_incomplete: bool = False,
    now: dt.datetime | None = None,
) -> int:
    """期間の候補から次の版数の版を推定して書く（既存の版は変えない）。"""
    now = _jst(now)
    today = now.date()
    data_dir = Path(cfg.data_dir)
    name = "boatev decay --estimate"
    if end >= today:
        _err(f"{name}: 期間の終わり {end} が今日 {today} 以後（精算済みの日だけで推定する）")
        return EXIT_ERROR
    if start > end:
        _err(f"{name}: --from {start} が --to {end} より後")
        return EXIT_ERROR
    try:
        with decay_lock(data_dir):
            all_days = record_days(data_dir)
            days = [d for d in all_days if start <= d <= end]
            if not days:
                _err(f"{name}: {start}〜{end} に記録の日が無い")
                return EXIT_ERROR
            recs = {d: load_day(data_dir, d) for d in days}
            bad = []
            for d, rec in recs.items():
                why = coverage_problem(rec, day_coverage(rec))
                if why is not None:
                    bad.append(f"{d.isoformat()}: {why}")
            if bad and not allow_incomplete:
                _err(
                    f"{name}: 完全でない日があるので推定しない"
                    "（--allow-incomplete で承知のうえ書ける）"
                )
                for line in bad:
                    _err(f"  {line}")
                return EXIT_ERROR
            status = STATUS_OFFICIAL if official else STATUS_PROVISIONAL
            p = _build_params(
                data_dir, recs, start=start, end=end, status=status, now=now, all_days=all_days
            )
            if official and p["n"] < OFFICIAL_MIN_N:
                _err(
                    f"{name}: 使える候補 {p['n']} 件が {OFFICIAL_MIN_N} 件に満たない"
                    "（正式版にしない）"
                )
                return EXIT_ERROR
            path = write_params(data_dir, p)
    except (DecayError, OSError) as e:
        _err(f"{name}: {e}")
        return EXIT_ERROR
    _p(f"{name}: {_params_brief(p)} を書いた: {path}")
    if bad:
        _p("  完全でない日を含む（coverage に complete:false）: " + " / ".join(bad))
    return EXIT_OK


def _official_step(
    data_dir: Path,
    params: Sequence[Mapping],
    all_days: Sequence[dt.date],
    load,
    now: dt.datetime,
    problems: Sequence[str] = (),
) -> tuple[dict | None, str | None]:
    """正式版の自動作成（plan 2.5）。(作った版, 待っている理由)。

    期間の終わりの前は (None, None)。params/ に読めない・検査を通らない v<N>.json が 1 つでも
    あれば作らない（それが正式版かもしれない。一時的に読めないだけで正式版を増やさない）。
    """
    if any(p["status"] == STATUS_OFFICIAL for p in params):
        return None, None
    today = now.date()
    start = OFFICIAL_FROM
    end = OFFICIAL_FROM + dt.timedelta(days=OFFICIAL_DAYS - 1)
    if today <= end:
        return None, None
    if problems:
        return None, (
            "正式版の自動作成を見送った（params に使えない版がある。正式版かもしれないので"
            "増やさない）: "
            + " / ".join(problems)
            + "。直すか、承知のうえ decay --estimate --official で作る"
        )
    while True:
        days = [d for d in all_days if start <= d <= end]
        bad = []
        recs: dict[dt.date, DayRecords] = {}
        for d in days:
            rec = load(d)
            recs[d] = rec
            why = coverage_problem(rec, day_coverage(rec))
            if why is not None:
                bad.append(f"{d.isoformat()}: {why}")
        if bad:
            return None, (
                f"正式版を待っている（{start}〜{end} に完全でない日がある）: "
                + " / ".join(bad)
                + "。直せない欠けなら decay --estimate --official --allow-incomplete で作る"
            )
        obs = [o for d in sorted(recs) for o in observations(recs[d])]
        n = len(_usable_candidates(obs, start, end))
        if days and n >= OFFICIAL_MIN_N:
            p = _build_params(
                data_dir,
                recs,
                start=start,
                end=end,
                status=STATUS_OFFICIAL,
                now=now,
                all_days=all_days,
            )
            write_params(data_dir, p)
            return p, None
        nxt = end + dt.timedelta(days=1)
        if nxt >= today:
            return None, (
                f"正式版を待っている（{start}〜{end} の使える候補 {n} 件 < {OFFICIAL_MIN_N}。"
                "日単位で延ばして待つ）"
            )
        end = nxt


def run_update(cfg: Any, *, now: dt.datetime | None = None) -> int:
    """正式版の自動作成 → 全記録日の select の書き足し → 精算済みの日の scored の作り直し →
    summary の書き直し。STOP があれば何も書かずに 0。"""
    now = _jst(now)
    today = now.date()
    data_dir = Path(cfg.data_dir)
    head = f"シャドー採点 {today.isoformat()}: "
    stop = stop_path(data_dir)
    if stop.exists():
        _p(f"{head}止めてある: {stop}")
        return EXIT_OK
    errors: list[str] = []
    notes: list[str] = []
    try:
        with decay_lock(data_dir):
            all_days = record_days(data_dir)
            cache: dict[dt.date, DayRecords] = {}

            def load(d: dt.date) -> DayRecords:
                if d not in cache:
                    cache[d] = load_day(data_dir, d)
                return cache[d]

            params, problems = load_params(data_dir)
            notes.extend(problems)
            official_note = None
            try:
                made, official_note = _official_step(
                    data_dir, params, all_days, load, now, problems
                )
            except (DecayError, OSError) as e:
                made = None
                errors.append(f"正式版の自動作成: {e}")
            if made is not None:
                notes.append(f"正式版を作った: {_params_brief(made)}")
                params, _ = load_params(data_dir)
            select_by_day: dict[dt.date, list[dict]] = {}
            scored_by_day: dict[dt.date, list[dict]] = {}
            bets_by_day: dict[dt.date, list[dict]] = {}
            settled_days: list[dt.date] = []
            # 途中の日の失敗（読めない・書けない）は続けて最後に 1（書けたものは残す）
            for d in all_days:
                try:
                    rec = load(d)
                    old = read_select(data_dir, d)
                    have = {tuple(r[k] for k in _SELECT_KEY) for r in old}
                    new = select_day(d, rec.bets, rec.t5, rec.probs, params, selected_at=now)
                    add = [r for r in new if tuple(r[k] for k in _SELECT_KEY) not in have]
                    rows = old + add
                    if add:
                        rows = sorted(rows, key=lambda r: tuple(r[k] for k in _SELECT_KEY))
                        _write_parquet(select_path(data_dir, d), rows, SELECT_SCHEMA)
                        rows = read_select(data_dir, d)
                except (DecayError, OSError) as e:
                    errors.append(f"{d.isoformat()} の選別: {e}")
                    continue
                select_by_day[d] = rows
                bets_by_day[d] = [_decision_row(r) for r in rec.bets]
                if not rec.settled:
                    continue
                try:
                    sc = score_day(rec, rows, scored_at=now)
                    _write_parquet(scored_path(data_dir, d), sc, SCORED_SCHEMA)
                except (DecayError, OSError) as e:
                    errors.append(f"{d.isoformat()} の採点: {e}")
                    continue
                scored_by_day[d] = sc
                settled_days.append(d)
            summary = summarize(
                select_by_day,
                scored_by_day,
                bets_by_day,
                params,
                settled_days=settled_days,
                generated_at=now,
                official_note=official_note,
            )
            text = summary_text(summary)
            ddir = decay_dir(data_dir)
            try:
                _write_text(
                    ddir / SUMMARY_JSON,
                    json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                )
                _write_text(ddir / SUMMARY_TXT, text)
            except DecayError as e:
                errors.append(f"集計: {e}")
    except DecayBusy as e:
        _err(f"{head}{e}")
        return EXIT_ERROR
    except (DecayError, OSError) as e:
        _err(f"{head}失敗（{e}）")
        return EXIT_ERROR
    pv = summary["primary_version"]
    line = (
        f"{head}選別 {len(select_by_day)} 日・採点 {len(settled_days)} 日・"
        f"版 {len(params)}（主 {'v' + str(pv) if pv is not None else 'なし'}）"
    )
    if pv is not None:
        out = summary["by_version"][str(pv)]["out_of_sample"]
        line += "・推定期間後 " + "・".join(
            f"{m} {out[m]['selected']} 件 EV 確定 {_num(out[m]['mean_ev_final'])}" for m in MODELS
        )
    c = summary["consistency"]
    line += f"・整合の不一致 {c['m0_mismatch']}/{c['races_checked']}"
    if errors:
        line += f"・失敗 {len(errors)}"
    _p(line)
    if official_note:
        _p(f"  {official_note}")
    for n in notes:
        _p(f"  {n}")
    for e in errors:
        _err(f"  失敗: {e}")
    return EXIT_ERROR if errors else EXIT_OK


def run_status(cfg: Any) -> int:
    """summary.txt を出すだけ（書かない・記録を読まない）。"""
    path = decay_dir(Path(cfg.data_dir)) / SUMMARY_TXT
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        _p(f"シャドー採点の集計はまだ無い（{path}）。boatev decay --update で作る")
        return EXIT_OK
    except OSError as e:
        _err(f"boatev decay --status: 読めない: {path}（{e}）")
        return EXIT_ERROR
    _p(text.rstrip("\n"))
    return EXIT_OK
