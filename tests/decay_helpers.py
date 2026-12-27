"""s28 オッズ減衰シャドー補正（`boatev.decay`）の受入テストの共有部品（合成データだけ）。

1 レースの場面（`Race`）から、本判定の記録（bets_log・odds_t5。betslog の書き方）、
s26 のシャドー記録（probs・snapshots。shadow の書き方）、processed の odds_win（final）・
races・results・payouts（parse・pageparse の表の形）を作る。
bets_log の役の艇は本判定と同じ `betting.select_candidate` で決める
（probs と bets_log が食い違わない＝実際の `today --race` と同じ）。

`write_day` はファイルに書き、`day_records` は同じ行から `decay.DayRecords` を直接作る（純粋な
関数のテスト用）。ネットワークには出ない。
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
from today_helpers import log_row, make_cfg, place_tables, snapshot_rows

from boatev import betslog, betting, pageparse, parse, shadow
from boatev.features import FEATURES_VERSION
from boatev.today import JST

__all__ = ["make_cfg"]

D1 = dt.date(2026, 1, 13)
D2 = dt.date(2026, 1, 14)
D3 = dt.date(2026, 1, 15)
D4 = dt.date(2026, 1, 16)
RULES = betting.BettingRules()

BOATS = (1, 2, 3, 4, 5, 6)
# 既定の場面：EV は 0.7・0.8・0.9・1.2・1.5・2.4。本判定（M0）の候補は 6 号艇（EV 2.4・オッズ 30）
P6 = {1: 0.35, 2: 0.20, 3: 0.15, 4: 0.12, 5: 0.10, 6: 0.08}
ODDS6 = {1: 2.0, 2: 4.0, 3: 6.0, 4: 10.0, 5: 15.0, 6: 30.0}
# 候補の無い場面（どの艇も EV 0.3）
P_LOW = {b: 0.1 for b in BOATS}
ODDS_LOW = {b: 3.0 for b in BOATS}

T5_LEAD = dt.timedelta(minutes=7)  # T-5 のオッズの取得は締切の 7 分前
DECIDED_LEAD = dt.timedelta(minutes=6, seconds=40)  # 判定は締切の 6 分 40 秒前


def at(date: dt.date, hour: int, minute: int = 0, second: int = 0) -> dt.datetime:
    return dt.datetime(date.year, date.month, date.day, hour, minute, second, tzinfo=JST)


def ev_of(p: float | None, odds: float | None) -> float | None:
    """本判定と同じ EV（Decimal(str(p)) * Decimal(str(odds)) を float に）。"""
    if p is None or odds is None:
        return None
    return float(Decimal(str(p)) * Decimal(str(odds)))


def rid_of(date: dt.date, jcd: str, rno: int) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


@dataclass
class Race:
    """1 レースの場面。

    odds は T-5 のオッズ（0.0 は票数 0、None は欠場、p にあって odds に無い艇はページに無い）。
    final は確定オッズ（None なら T-5 の priced の艇の半分。0.0 も書ける。{} なら無し）。
    winner・win_per100 は 1 着と単勝払戻、status は艇 → K/F/L（着なし）、outcome=False は成績の
    行を書かない、tokubarai は単勝特払い（払戻 70 の 1 行）、canceled は中止（results・払戻なし）。
    probs=False は s26 の probs を書かない（s26 の前の日）、stale_probs は前の判定の probs
    （decided_at が bets_log より 1 分前）。skip_reason が None なら候補を買い、値があれば
    その理由の候補つき見送り。
    snaps は "T-10"/"T-2" → 艇 → オッズ（status ok で書く）。
    """

    jcd: str = "04"
    rno: int = 1
    p: dict[int, float] = field(default_factory=lambda: dict(P6))
    odds: dict[int, float | None] = field(default_factory=lambda: dict(ODDS6))
    final: dict[int, float] | None = None
    winner: int | None = 1
    win_per100: int = 200
    canceled: bool = False
    tokubarai: bool = False
    status: dict[int, str] = field(default_factory=dict)
    outcome: bool = True
    probs: bool = True
    stale_probs: bool = False
    skip_reason: str | None = None
    rules: betting.BettingRules = RULES
    close: dt.time | None = None
    t5_lead: dt.timedelta = T5_LEAD
    decided_lead: dt.timedelta = DECIDED_LEAD
    snaps: dict[str, dict[int, float | None]] = field(default_factory=dict)

    def rid(self, date: dt.date) -> str:
        return rid_of(date, self.jcd, self.rno)

    @property
    def close_time(self) -> dt.time:
        if self.close is not None:
            return self.close
        minutes = 9 * 60 + 30 * self.rno
        return dt.time(minutes // 60, minutes % 60)

    def close_at(self, date: dt.date) -> dt.datetime:
        return dt.datetime.combine(date, self.close_time, tzinfo=JST)

    def odds_at(self, date: dt.date) -> dt.datetime:
        return self.close_at(date) - self.t5_lead

    def decided_at(self, date: dt.date) -> dt.datetime:
        return self.close_at(date) - self.decided_lead

    def priced(self) -> dict[int, float]:
        return {b: o for b, o in self.odds.items() if o is not None and o > 0.0}

    def final_odds(self) -> dict[int, float]:
        if self.final is not None:
            return dict(self.final)
        return {b: round(o * 0.5, 1) for b, o in self.priced().items()}


def candidate(race: Race) -> betting.CandidateBet | None:
    """本判定の候補（`betting.select_candidate`。0.0・欠場・ページに無い艇はオッズ無し）。"""
    boats = sorted(race.p)
    priced = race.priced()
    return betting.select_candidate(
        boats, [race.p[b] for b in boats], [priced.get(b) for b in boats], race.rules
    )


def role_boat(race: Race) -> int | None:
    c = candidate(race)
    return None if c is None else c.boat


def bets_row(date: dt.date, race: Race) -> dict[str, Any]:
    c = candidate(race)
    common: dict[str, Any] = {
        "decided_at": race.decided_at(date),
        "rules": race.rules,
        "close_time": race.close_time,
    }
    if c is None:
        return log_row(date, race.jcd, race.rno, decision="skip", **common)
    vals = {
        "p_model": c.p_star,
        "p_final": c.p_star,
        "q_market": 0.2,
        "odds_at_bet": c.odds,
        "ev": c.ev,
        "kelly_f": 0.01,
    }
    if race.skip_reason is None:
        return log_row(
            date, race.jcd, race.rno, decision="bet", boat=c.boat, stake=100, **common, **vals
        )
    return log_row(
        date,
        race.jcd,
        race.rno,
        decision="skip",
        skip_reason=race.skip_reason,
        candidate_boat=c.boat,
        **common,
        **vals,
    )


def t5_rows(date: dt.date, race: Race) -> list[dict[str, Any]]:
    """odds_t5 の行（today と同じく数値のオッズのある艇だけ）。"""
    return [
        {
            "race_id": race.rid(date),
            "boat": b,
            "snapshot": betslog.SNAPSHOT_T5,
            "odds": o,
            "fetched_at": race.odds_at(date),
        }
        for b, o in sorted(race.priced().items())
    ]


def probs_rows(date: dt.date, race: Race, log: dict[str, Any]) -> list[dict[str, Any]]:
    """s26 の probs の行（`shadow.probs_rows`。全艇）。"""
    boats = sorted(race.p)
    ps = [race.p[b] for b in boats]
    rows = shadow.probs_rows(
        log_row=log,
        boats=boats,
        p=ps,
        q=[0.15] * len(boats),
        ps=ps,
        odds=race.priced(),
        zero_votes=[b for b, o in race.odds.items() if o == 0.0],
        absent=[b for b, o in race.odds.items() if o is None],
        odds_at=race.odds_at(date),
        features_version=FEATURES_VERSION,
        odds_page=f"{race.jcd}_{race.rno:02d}_T5.html",
    )
    if race.stale_probs:
        for r in rows:
            r["decided_at"] = log["decided_at"] - dt.timedelta(minutes=1)
    return rows


def snap_rows(date: dt.date, race: Race) -> list[list[dict[str, Any]]]:
    """ラベルごとの snapshots の行（status ok、艇 1〜6）。"""
    out = []
    for label, odds in race.snaps.items():
        lead = shadow.SNAPSHOT_LEAD[label]
        fetched = race.close_at(date) - lead + dt.timedelta(seconds=10)
        vals: dict[int, float | None] = {b: race.priced().get(b) for b in BOATS}
        vals.update(odds)
        out.append(
            snapshot_rows(
                date=date,
                jcd=race.jcd,
                rno=race.rno,
                close=race.close_time,
                label=label,
                fetched_at=fetched,
                odds=vals,
            )
        )
    return out


def outcome_rows(date: dt.date, race: Race) -> tuple[list[dict], list[dict], list[dict]]:
    """processed の races・results・payouts の行。"""
    if not race.outcome:
        return [], [], []
    rid = race.rid(date)
    races = [
        {
            "race_id": rid,
            "date": date,
            "jcd": race.jcd,
            "rno": race.rno,
            "close_time": race.close_time,
            "canceled": race.canceled,
        }
    ]
    if race.canceled:
        return races, [], []
    results = []
    order = iter(range(2, 7))
    for b in sorted(race.p):
        if b in race.status:
            fin, st = None, race.status[b]
        elif b == race.winner:
            fin, st = 1, None
        else:
            fin, st = next(order), None
        results.append({"race_id": rid, "boat": b, "finish": fin, "status": st})
    payouts = []
    if race.winner is not None:
        per100 = 70 if race.tokubarai else race.win_per100
        payouts.append(
            {"race_id": rid, "bet_type": "win", "combo": str(race.winner), "payout_yen": per100}
        )
    return races, results, payouts


@dataclass
class DayTables:
    date: dt.date
    bets: list[dict[str, Any]]
    t5: list[dict[str, Any]]
    probs: list[dict[str, Any]]
    probs_by_race: dict[str, list[dict[str, Any]]]
    snaps: list[list[dict[str, Any]]]
    final_odds: dict[tuple[str, int], float]
    races: list[dict[str, Any]]
    results: list[dict[str, Any]]
    payouts: list[dict[str, Any]]

    @property
    def snap_flat(self) -> list[dict[str, Any]]:
        return [r for group in self.snaps for r in group]


def day_tables(date: dt.date, races: Sequence[Race]) -> DayTables:
    t = DayTables(date, [], [], [], {}, [], {}, [], [], [])
    for race in races:
        log = bets_row(date, race)
        t.bets.append(log)
        t.t5.extend(t5_rows(date, race))
        if race.probs:
            rows = probs_rows(date, race, log)
            t.probs.extend(rows)
            t.probs_by_race[race.rid(date)] = rows
        t.snaps.extend(snap_rows(date, race))
        for b, o in race.final_odds().items():
            t.final_odds[(race.rid(date), b)] = float(o)
        ra, re_, pa_ = outcome_rows(date, race)
        t.races.extend(ra)
        t.results.extend(re_)
        t.payouts.extend(pa_)
    return t


def write_settlement(cfg, date: dt.date, t: DayTables) -> None:
    """processed の odds_win（final）と races・results・payouts を書く（精算済みにする）。"""
    rows = [
        {
            "race_id": rid,
            "boat": b,
            "snapshot": betslog.SNAPSHOT_FINAL,
            "odds": o,
            "fetched_at": at(date, 23),
        }
        for (rid, b), o in sorted(t.final_odds.items())
    ]
    parse.write_tables(
        cfg.data_dir, date, {"odds_win": rows}, {}, {"odds_win": pageparse.SCHEMAS["odds_win"]}
    )
    place_tables(
        cfg,
        date,
        {"races": t.races, "entries": [], "results": t.results, "payouts": t.payouts},
    )


def write_day(cfg, date: dt.date, races: Sequence[Race], *, settled: bool = True) -> DayTables:
    """日 date の記録を書く（bets_log・odds_t5・probs・snapshots、settled なら processed も）。"""
    t = day_tables(date, races)
    betslog.write_day(cfg.data_dir, betslog.TABLE_BETS_LOG, date, t.bets)
    if t.t5:
        betslog.write_day(cfg.data_dir, betslog.TABLE_ODDS_T5, date, t.t5)
    for rid, rows in t.probs_by_race.items():
        shadow.write_probs(cfg.data_dir, date, rid, rows)
    for group in t.snaps:
        shadow.record_snapshot(cfg.data_dir, date, group)
    if settled:
        write_settlement(cfg, date, t)
    return t


def outcomes_of(t: DayTables) -> dict[str, betslog.RaceOutcome]:
    return betslog.race_outcomes(
        pa.Table.from_pylist(t.races, schema=parse.SCHEMAS["races"]),
        pa.Table.from_pylist(t.results, schema=parse.SCHEMAS["results"]),
        pa.Table.from_pylist(t.payouts, schema=parse.SCHEMAS["payouts"]),
    )


def day_records(decay, date: dt.date, races: Sequence[Race], *, settled: bool = True):
    """ファイルを介さずに `decay.DayRecords` を作る（未精算なら確定オッズ・成績は空）。"""
    t = day_tables(date, races)
    return decay.DayRecords(
        date=date,
        bets=t.bets,
        t5=t.t5,
        probs=t.probs,
        snaps=t.snap_flat,
        final_odds=dict(t.final_odds) if settled else {},
        outcomes=outcomes_of(t) if settled else {},
    )


def races_grid(jcds: Iterable[str], rnos: Iterable[int], **kw: Any) -> list[Race]:
    return [Race(jcd=j, rno=r, **kw) for j in jcds for r in rnos]


def files_under(root: Path, *, skip: Iterable[Path] = ()) -> dict[str, bytes]:
    """root の下の全ファイルの中身（skip の下は除く）。"""
    skips = [Path(s) for s in skip]
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or any(p == s or s in p.parents for s in skips):
            continue
        out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


def log_ratio(final: float, t5: float) -> float:
    return math.log(final / t5)
