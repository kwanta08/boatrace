"""boatev.weekly：週次残高連動上限の並行記録（s25 plan 2 節）。

本判定（月 1 万円上限）の bets_log の行を、週次方式の予算（週上限＝残高の 10%・日次損切り＝
週上限の 15%・仮想残高）で後から再生して、週次の行を作る。本判定の判定・記録・表示は変えない。

このファイルの前半は純粋部分（ファイル・時計・設定に触れない。W1a）：

- 手入力ファイル（`balance.csv`）の本文 → 行の一覧（`parse_balance_text`・`decode_balance`）
- 週の始まり（`week_start_of`）、単位の切り捨て（`floor100`）
- 記録の開始（`start_record`）と 2 週目以降の確定（`determine_week`）。週の記録は weeks.json に
  書く欄（plan 2.7 の `WEEK_KEYS`）と同じ名前の dict（日付は `datetime.date`、円は int）
- 1 日分の再生（`day_start_state` → `replay_day`）。週次の行は plan 2.7 の列名（`ROW_COLUMNS`）の
  dict
- 損益の和（`row_pnl`・`pnl_between`・`spent_between`）

金額の規則は Decimal で厳密に計算する。賭け金は本判定と同じ `betting.compute_stake_yen`。

後半は I/O（W1b）：パス・ロック・weeks.json と bets/ の読み書き・精算・`run_update`・
`run_status`。本判定の記録（bets_log・processed）は読むだけで、today は import しない。
"""

from __future__ import annotations

import contextlib
import datetime as dt
import itertools
import json
import math
import numbers
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from boatev import backtest, betslog, betting, fetch, pageparse, parse
from boatev.betting import BettingRules

# ---------------------------------------------------------------- 定数

WEEKLY_CAP_FRACTION: Decimal = Decimal("0.10")  # 週上限 = 週初めの残高 × 0.10
WEEKLY_DAILY_STOP_FRACTION: Decimal = Decimal("0.15")  # 日次損切りの閾値 = 週上限 × 0.15

SKIP_NO_CANDIDATE: str = "no_candidate"
SKIP_WEEKLY_BUDGET_EXHAUSTED: str = "weekly_budget_exhausted"
# 週次の見送りの理由（plan 2.2 の判定の順）。daily_stop_loss・below_min_unit は betting の定数
WEEKLY_SKIP_REASONS: tuple[str, ...] = (
    SKIP_NO_CANDIDATE,
    SKIP_WEEKLY_BUDGET_EXHAUSTED,
    betting.SKIP_DAILY_STOP_LOSS,
    betting.SKIP_BELOW_MIN_UNIT,
)

BASIS_INPUT: str = "input"  # 新しい入力の残高から決めた
BASIS_HELD: str = "held"  # 入力なし、前週の上限を据え置いた
BASIS_LOWERED: str = "lowered"  # 入力なし、仮想残高が減ったので下げた
BASES: tuple[str, ...] = (BASIS_INPUT, BASIS_HELD, BASIS_LOWERED)

BALANCE_MAX_YEN: int = 100_000_000

# weeks.json の 1 週の欄（plan 2.7、この順）
WEEK_KEYS: tuple[str, ...] = (
    "week_start",
    "start_day",
    "determined_on",
    "determined_at",
    "anchor_date",
    "anchor_balance_yen",
    "start_balance_yen",
    "cap_yen",
    "basis",
    "prev_cap_yen",
    "daily_stop_yen",
    "week_cap_fraction",
    "daily_stop_fraction",
    "kelly",
    "bet_cap_fraction",
    "bet_cap_yen",
    "unit_yen",
)

# 本判定の行から写す列
_MAIN_COPIED: tuple[str, ...] = ("race_id", "date", "jcd", "rno", "close_time", "decided_at")
# 精算の列（再生の時点では null。W1b の精算が埋める）
SETTLEMENT_COLUMNS: tuple[str, ...] = (
    "status",
    "race_canceled",
    "finish",
    "win_payout_per100",
    "result",
    "payout_yen",
    "final_odds",
    "settled_at",
    "unsettled_reason",
)
# bets/<YYYYMMDD>.parquet の列（plan 2.7、この順）
ROW_COLUMNS: tuple[str, ...] = (
    *_MAIN_COPIED,
    "main_decision",
    "main_skip_reason",
    "main_stake",
    "candidate_boat",
    "p_final",
    "odds_at_bet",
    "ev",
    "decision",
    "skip_reason",
    "boat",
    "stake",
    "kelly_f",
    "bankroll_yen",
    "week_start",
    "week_cap_yen",
    "week_spent_yen",
    "daily_loss_yen",
    *SETTLEMENT_COLUMNS,
    "processed_at",
)


# ---------------------------------------------------------------- 例外


class BalanceInputError(Exception):
    """手入力ファイルが読めない。errors は (行番号（不明なら None）, 理由) の一覧。

    文字列は 1 件 1 行で「N 行目: 理由」。
    """

    def __init__(self, errors: Sequence[tuple[int | None, str]]) -> None:
        self.errors: tuple[tuple[int | None, str], ...] = tuple(errors)
        super().__init__(
            "\n".join(msg if n is None else f"{n} 行目: {msg}" for n, msg in self.errors)
        )


class WeeklyDataError(Exception):
    """本判定の記録や週の記録の値が、再生の前提と合わない（データの誤り）。"""


# ---------------------------------------------------------------- 入力ファイル（plan 2.3）

MSG_THOUSANDS = "桁区切りのカンマは使わない。メモは数字以外で始める"
MSG_UTF8 = "UTF-8 で読めない。UTF-8 で保存する"

# 数字は ASCII だけ（NFKC で半角にならない他の文字体系の数字は形の誤り）
_DATE_RE = re.compile(r"^(\d{4})([-/])(\d{1,2})\2(\d{1,2})$", re.ASCII)
_AMOUNT_RE = re.compile(r"^(\d+)\s*円?$", re.ASCII)
# メモが数字で始まる＝桁区切りの疑い（plan 2.3。符号は見ない：`+5000 入金` は通る）。
# どの文字体系の数字も拾う（`50,٠٠٠` のような ASCII 以外の数字の桁区切りも通さない）
_MEMO_DIGIT_RE = re.compile(r"^\d")
_HEADER_FIRST = ("date", "日付")


@dataclass(frozen=True)
class BalanceEntry:
    """入力ファイルの 1 行（line_no は 1 始まりのファイルの行番号）。"""

    date: dt.date
    balance_yen: int
    line_no: int


def decode_balance(raw: bytes) -> str:
    """入力ファイルのバイト列を UTF-8（BOM 可）で文字列にする。読めなければ BalanceInputError。"""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise BalanceInputError([(None, MSG_UTF8)]) from e


def _parse_line(line_no: int, text: str) -> BalanceEntry | None | str:
    """1 行を読む。無視する行は None、誤りは理由の文字列。"""
    s = unicodedata.normalize("NFKC", text).strip()
    if s.startswith("﻿"):
        s = s[1:].strip()
    if not s or s.startswith("#"):
        return None
    cols = [c.strip() for c in s.split(",")]
    if cols[0].lower() in _HEADER_FIRST:
        return None
    m = _DATE_RE.match(cols[0])
    if m is None:
        return f"日付の形が違う（YYYY-MM-DD か YYYY/MM/DD）: {cols[0]!r}"
    try:
        date = dt.date(int(m.group(1)), int(m.group(3)), int(m.group(4)))
    except ValueError:
        return f"日付が実在しない: {cols[0]!r}"
    if len(cols) < 2 or not cols[1]:
        return "残高が無い（日付,残高[,メモ] の形で書く）"
    if len(cols) >= 3 and _MEMO_DIGIT_RE.match(cols[2]):
        return f"{MSG_THOUSANDS}: {s!r}"
    a = _AMOUNT_RE.match(cols[1])
    if a is None:
        return f"残高は 0 以上の整数の円で書く: {cols[1]!r}"
    digits = a.group(1).lstrip("0")
    if len(digits) > len(str(BALANCE_MAX_YEN)):  # int() の桁数の上限より先に範囲外にする
        return f"残高は 0 以上 {BALANCE_MAX_YEN:,} 以下: {len(digits)} 桁"
    yen = int(a.group(1))
    if yen > BALANCE_MAX_YEN:
        return f"残高は 0 以上 {BALANCE_MAX_YEN:,} 以下: {yen:,}"
    return BalanceEntry(date=date, balance_yen=yen, line_no=line_no)


def parse_balance_text(text: str) -> list[BalanceEntry]:
    """入力ファイルの本文 → 行の一覧（ファイルの順。同じ日付・未来の日付も残す）。

    空行・`#` で始まる行・見出し（1 列目が `date` か `日付`）は無視。全角は NFKC で半角に直す。
    読めない行（日付・金額の形、範囲外、桁区切り）が 1 つでもあれば、全部の行の誤りを集めて
    BalanceInputError（行番号つき）。
    """
    if not isinstance(text, str):
        raise TypeError(f"text は str: {type(text).__name__}")
    if text.startswith("﻿"):
        text = text[1:]
    entries: list[BalanceEntry] = []
    errors: list[tuple[int | None, str]] = []
    for i, line in enumerate(text.splitlines(), start=1):
        got = _parse_line(i, line)
        if isinstance(got, str):
            errors.append((i, got))
        elif got is not None:
            entries.append(got)
    if errors:
        raise BalanceInputError(errors)
    return entries


def parse_balance_bytes(raw: bytes) -> list[BalanceEntry]:
    """`decode_balance` → `parse_balance_text`。"""
    return parse_balance_text(decode_balance(raw))


def usable_entries(entries: Iterable[BalanceEntry], today: dt.date) -> dict[dt.date, BalanceEntry]:
    """today 以前の日付の行を、日付ごとに 1 件（同じ日付はファイルで後の行）。日付の昇順。"""
    _check_day(today, "today")
    by_date: dict[dt.date, BalanceEntry] = {}
    for e in sorted(entries, key=lambda e: e.line_no):
        if e.date <= today:
            by_date[e.date] = e
    return dict(sorted(by_date.items()))


# ---------------------------------------------------------------- 日付と金額


def _check_day(value: object, name: str) -> dt.date:
    if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
        raise ValueError(f"{name} は datetime.date: {value!r}")
    return value


def week_start_of(day: dt.date) -> dt.date:
    """day の週（月曜〜日曜）の月曜。"""
    _check_day(day, "day")
    return day - dt.timedelta(days=day.weekday())


def floor100(x: Decimal | int, unit_yen: int = 100) -> int:
    """x を unit_yen 単位で切り捨てた円（Decimal で厳密に。負の値は ValueError）。"""
    if isinstance(x, bool) or not isinstance(x, (int, Decimal)):
        raise ValueError(f"x は int か Decimal: {x!r}")
    if isinstance(unit_yen, bool) or not isinstance(unit_yen, int) or unit_yen < 1:
        raise ValueError(f"unit_yen は 1 以上の整数: {unit_yen!r}")
    d = Decimal(x)
    if not d.is_finite() or d < 0:
        raise ValueError(f"x は 0 以上の有限値: {x!r}")
    return int((d / unit_yen).to_integral_value(rounding=ROUND_FLOOR)) * unit_yen


def weekly_cap_yen(start_balance_yen: int, unit_yen: int) -> int:
    """週初めの残高 × 0.10 を単位で切り捨てた週上限。"""
    return floor100(Decimal(start_balance_yen) * WEEKLY_CAP_FRACTION, unit_yen)


def daily_stop_yen(cap_yen: int) -> int:
    """日次損切りの閾値（週上限 × 0.15）。

    週上限が 100 円単位なら整数円そのもの。端数が出る単位の設定では切り上げた整数円にする
    （当日の損失は整数円なので「損失 ≥ 閾値」の判定は Decimal の値と同じになる）。
    """
    return int((Decimal(cap_yen) * WEEKLY_DAILY_STOP_FRACTION).to_integral_value(ROUND_CEILING))


# ---------------------------------------------------------------- 損益（plan 2.2）


def _int_yen(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Integral) or int(value) < 0:
        raise WeeklyDataError(f"{what} が 0 以上の整数でない: {value!r}")
    return int(value)


def row_pnl(row: Mapping[str, Any]) -> int:
    """週次の 1 行の損益。見送りは 0、買いは精算済みなら payout_yen − stake、未精算は −stake。"""
    if row.get("decision") != betslog.DECISION_BET:
        return 0
    stake = _int_yen(row.get("stake"), f"{row.get('race_id')} の stake")
    payout = row.get("payout_yen")
    if payout is None:
        return -stake
    return _int_yen(payout, f"{row.get('race_id')} の payout_yen") - stake


def row_spent(row: Mapping[str, Any]) -> int:
    """週次の 1 行の購入額（見送りは 0）。"""
    if row.get("decision") != betslog.DECISION_BET:
        return 0
    return _int_yen(row.get("stake"), f"{row.get('race_id')} の stake")


def _rows_in(rows: Iterable[Mapping[str, Any]], start: dt.date, end: dt.date):
    for r in rows:
        d = r.get("date")
        if not isinstance(d, dt.date) or isinstance(d, dt.datetime):
            raise WeeklyDataError(f"週次の行 {r.get('race_id')!r} の date が日付でない: {d!r}")
        if start <= d < end:
            yield r


def pnl_between(rows: Iterable[Mapping[str, Any]], start: dt.date, end: dt.date) -> int:
    """週次の行のうち start 以上・end 未満の日の損益の和（未精算は −stake）。"""
    return sum(row_pnl(r) for r in _rows_in(rows, start, end))


def spent_between(rows: Iterable[Mapping[str, Any]], start: dt.date, end: dt.date) -> int:
    """週次の行のうち start 以上・end 未満の日の買いの stake の和。"""
    return sum(row_spent(r) for r in _rows_in(rows, start, end))


# ---------------------------------------------------------------- 週の確定（plan 2.4）


def week_rules(week: Mapping[str, Any]) -> BettingRules:
    """週の記録に写した賭け金の規則（ケリー k・1 点上限・単位）。閾値などは既定値のまま使わない。"""
    return BettingRules(
        kelly=week["kelly"],
        bet_cap_fraction=week["bet_cap_fraction"],
        bet_cap_yen=week["bet_cap_yen"],
        unit_yen=week["unit_yen"],
    )


def _week_record(
    *,
    week_start: dt.date,
    start_day: dt.date,
    now: dt.datetime,
    anchor_date: dt.date,
    anchor_balance_yen: int,
    start_balance_yen: int,
    cap_yen: int,
    basis: str,
    prev_cap_yen: int | None,
    rules: BettingRules,
) -> dict[str, Any]:
    rec = {
        "week_start": week_start,
        "start_day": start_day,
        "determined_on": now.date(),
        "determined_at": now,
        "anchor_date": anchor_date,
        "anchor_balance_yen": anchor_balance_yen,
        "start_balance_yen": start_balance_yen,
        "cap_yen": cap_yen,
        "basis": basis,
        "prev_cap_yen": prev_cap_yen,
        "daily_stop_yen": daily_stop_yen(cap_yen),
        "week_cap_fraction": str(WEEKLY_CAP_FRACTION),
        "daily_stop_fraction": str(WEEKLY_DAILY_STOP_FRACTION),
        "kelly": rules.kelly,
        "bet_cap_fraction": rules.bet_cap_fraction,
        "bet_cap_yen": rules.bet_cap_yen,
        "unit_yen": rules.unit_yen,
    }
    assert tuple(rec) == WEEK_KEYS
    return rec


def _check_now(now: object) -> dt.datetime:
    if not isinstance(now, dt.datetime) or now.tzinfo is None:
        raise ValueError(f"now はタイムゾーンつきの datetime: {now!r}")
    return now


def start_record(
    entries: Iterable[BalanceEntry],
    log_days: Iterable[dt.date],
    today: dt.date,
    rules: BettingRules,
    now: dt.datetime,
) -> dict[str, Any] | None:
    """記録の開始（weeks.json が空のとき）：最初の週の記録、どの週にも入力が無ければ None。

    候補の週は、log_days（本判定の bets_log がある日）のうち today より前の日の週を古い順に、
    最後に today の週。各週 M で、日付が M 以前の最新の行があれば start_day = M、無ければ
    M より後・min(today, M+6) 以下の最も早い日付の行で start_day = その日付。
    """
    _check_day(today, "today")
    _check_now(now)
    usable = usable_entries(entries, today)
    mondays = {week_start_of(_check_day(d, "log_days")) for d in log_days if d < today}
    mondays.add(week_start_of(today))
    for m in sorted(mondays):
        before = [d for d in usable if d <= m]
        if before:
            anchor = usable[before[-1]]
            start_day = m
        else:
            last = min(today, m + dt.timedelta(days=6))
            later = [d for d in usable if m < d <= last]
            if not later:
                continue
            anchor = usable[later[0]]
            start_day = anchor.date
        start = anchor.balance_yen
        return _week_record(
            week_start=m,
            start_day=start_day,
            now=now,
            anchor_date=anchor.date,
            anchor_balance_yen=anchor.balance_yen,
            start_balance_yen=start,
            cap_yen=weekly_cap_yen(start, rules.unit_yen),
            basis=BASIS_INPUT,
            prev_cap_yen=None,
            rules=rules,
        )
    return None


def determine_week(
    week_start: dt.date,
    entries: Iterable[BalanceEntry],
    weeks: Sequence[Mapping[str, Any]],
    weekly_rows: Iterable[Mapping[str, Any]],
    today: dt.date,
    rules: BettingRules,
    now: dt.datetime,
) -> dict[str, Any]:
    """2 週目以降の週（月曜 week_start）の記録。

    weeks は確定済みの週（古い順、空でない）、weekly_rows は保存済み（または再生した）週次の行
    （日をまたいでよい）。P は weeks の最後の週（week_start は P より後でなければ ValueError。
    週は古い順にしか確定しない）。アンカーは M 以前の最新の行（P のアンカーより古い・無いときは
    P のアンカー）。週初めの残高 = アンカーの残高 + アンカーの日付以上・M 未満の日の損益
    （0 未満は 0）。
    """
    _check_day(week_start, "week_start")
    _check_day(today, "today")
    _check_now(now)
    if week_start.weekday() != 0:
        raise ValueError(f"week_start は月曜: {week_start}")
    if week_start > today:
        raise ValueError(f"week_start {week_start} は today {today} より後")
    if not weeks:
        raise ValueError("確定済みの週が無い（最初の週は start_record で決める）")
    prev = weeks[-1]
    if week_start <= prev["week_start"]:
        raise ValueError(
            f"週は古い順にしか確定しない: {week_start} は確定済みの {prev['week_start']} 以前"
        )
    usable = usable_entries(entries, today)
    before = [d for d in usable if d <= week_start]
    prev_anchor = (prev["anchor_date"], prev["anchor_balance_yen"])
    if before and before[-1] >= prev["anchor_date"]:
        e = usable[before[-1]]
        anchor = (e.date, e.balance_yen)
    else:
        anchor = prev_anchor
    start = max(0, anchor[1] + pnl_between(weekly_rows, anchor[0], week_start))
    c = weekly_cap_yen(start, rules.unit_yen)
    prev_cap = prev["cap_yen"]
    if anchor != prev_anchor:
        cap, basis = c, BASIS_INPUT
    elif c < prev_cap:
        cap, basis = c, BASIS_LOWERED
    else:
        cap, basis = prev_cap, BASIS_HELD
    return _week_record(
        week_start=week_start,
        start_day=week_start,
        now=now,
        anchor_date=anchor[0],
        anchor_balance_yen=anchor[1],
        start_balance_yen=start,
        cap_yen=cap,
        basis=basis,
        prev_cap_yen=prev_cap,
        rules=rules,
    )


def record_start(weeks: Sequence[Mapping[str, Any]]) -> dt.date | None:
    """記録の開始日（最初の週の start_day）。未開始は None。"""
    return weeks[0]["start_day"] if weeks else None


def week_of(weeks: Iterable[Mapping[str, Any]], day: dt.date) -> Mapping[str, Any] | None:
    """day を含む確定済みの週（無ければ None）。"""
    m = week_start_of(day)
    for w in weeks:
        if w["week_start"] == m:
            return w
    return None


# ---------------------------------------------------------------- 日の再生（plan 2.2・2.5）


def _check_week_day(week: Mapping[str, Any], day: dt.date) -> None:
    _check_day(day, "day")
    if week_start_of(day) != week["week_start"]:
        raise ValueError(f"{day} は週 {week['week_start']} の日でない")
    if day < week["start_day"]:
        raise ValueError(f"{day} は週の記録の開始 {week['start_day']} より前")


def day_start_state(
    week: Mapping[str, Any], weekly_rows: Iterable[Mapping[str, Any]], day: dt.date
) -> tuple[int, int]:
    """日の始めの (仮想残高, 週の購入累計)。

    仮想残高 = 週初めの残高 + 週の中の day より前の日の損益の和、
    週の購入累計 = 同じ日の stake の和。
    """
    _check_week_day(week, day)
    rows = list(weekly_rows)
    m = week["week_start"]
    return (
        week["start_balance_yen"] + pnl_between(rows, m, day),
        spent_between(rows, m, day),
    )


def _missing(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, numbers.Real) and not isinstance(v, bool):
        return math.isnan(float(v))
    return False


def replay_day(
    day: dt.date,
    main_rows: Iterable[Mapping[str, Any]],
    week: Mapping[str, Any],
    *,
    bankroll_yen: int,
    week_spent_yen: int,
    processed_at: dt.datetime,
) -> list[dict[str, Any]]:
    """本判定の 1 日分の行 → 週次の行（本判定の 1 行につき 1 行、`betslog._order_key` の順）。

    bankroll_yen・week_spent_yen は日の始めの状態（`day_start_state`）。行ごとに、候補なし →
    週の残りが単位未満 → 当日の損失が閾値以上 → 賭け金（`compute_stake_yen` を週の残りで抑える、
    単位未満は below_min_unit）→ 買い、の順に判定する。行の date が day でない・本判定の値が
    賭け金の計算に通らないときは WeeklyDataError（その日の再生を止める）。
    精算の列は null（W1b の精算が埋める）。
    """
    _check_week_day(week, day)
    _check_now(processed_at)
    rules = week_rules(week)
    unit = rules.unit_yen
    cap = week["cap_yen"]
    stop = week["daily_stop_yen"]
    rows = list(main_rows)
    for r in rows:
        if r.get("date") != day:
            raise WeeklyDataError(
                f"本判定の行 {r.get('race_id')!r} の date {r.get('date')!r} が {day} でない"
            )
    rows.sort(key=betslog._order_key)

    bankroll = bankroll_yen
    spent = week_spent_yen
    loss = 0
    out: list[dict[str, Any]] = []
    for r in rows:
        boat = betslog.candidate_boat_of(r)
        p, odds, ev = r.get("p_final"), r.get("odds_at_bet"), r.get("ev")
        has_cand = boat is not None and not _missing(p) and not _missing(odds)
        rec: dict[str, Any] = {c: r.get(c) for c in _MAIN_COPIED}
        rec.update(
            main_decision=r.get("decision"),
            main_skip_reason=r.get("skip_reason"),
            main_stake=r.get("stake"),
            candidate_boat=boat if has_cand else None,
            p_final=p if has_cand else None,
            odds_at_bet=odds if has_cand else None,
            ev=(None if _missing(ev) else ev) if has_cand else None,
            decision=betslog.DECISION_SKIP,
            skip_reason=None,
            boat=None,
            stake=0,
            kelly_f=None,
            bankroll_yen=bankroll,
            week_start=week["week_start"],
            week_cap_yen=cap,
            week_spent_yen=spent,
            daily_loss_yen=loss,
        )
        rec.update(dict.fromkeys(SETTLEMENT_COLUMNS))
        rec["processed_at"] = processed_at

        remaining = cap - spent
        if not has_cand:
            rec["skip_reason"] = SKIP_NO_CANDIDATE
        elif remaining < unit:
            rec["skip_reason"] = SKIP_WEEKLY_BUDGET_EXHAUSTED
        elif loss >= stop:
            rec["skip_reason"] = betting.SKIP_DAILY_STOP_LOSS
        else:
            try:
                stake, kelly_f = betting.compute_stake_yen(
                    p, odds, max(0, bankroll), rules, remaining_monthly_yen=None
                )
            except ValueError as e:
                raise WeeklyDataError(
                    f"本判定の行 {r.get('race_id')!r} の候補の値で賭け金を計算できない: {e}"
                ) from e
            stake = min(stake, floor100(remaining, unit))
            rec["kelly_f"] = kelly_f
            if stake < unit:
                rec["skip_reason"] = betting.SKIP_BELOW_MIN_UNIT
            else:
                rec.update(decision=betslog.DECISION_BET, boat=boat, stake=stake)
                bankroll -= stake
                spent += stake
                loss += stake
        assert tuple(rec) == ROW_COLUMNS
        out.append(rec)
    return out


# ================================================================ I/O（W1b、plan 2.6〜2.8）
#
# ここから下はファイル・時計に触れる部分：パス・ロック・weeks.json と bets/ の読み書き・精算・
# `run_update`（2.6 の順序）・`run_status`（2.8、その場の再生・締切前の非表示）。
# 本判定の記録（bets_log・processed）は読むだけ。本判定の `bets_log.lock` は取らない。

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

JST = pageparse.JST

WEEKLY_SUBDIR = "weekly"
BETS_SUBDIR = "bets"
INPUT_NAME = "balance.csv"
STOP_NAME = "STOP"
WEEKS_NAME = "weeks.json"
WEEKS_FORMAT = "boatev.weekly_weeks/1"
LOCK_NAME = "weekly.lock"
# --status で当日のレースの艇・仮想の賭け金を出すのは、締切予定からこれだけたった後（plan 2.8）
STATUS_SHOW_AFTER_CLOSE = dt.timedelta(minutes=15)

_TS = betslog.TS_TYPE  # timestamp[ms, tz=+09:00]
# bets/<YYYYMMDD>.parquet のスキーマ（plan 2.7 の列、ROW_COLUMNS の順）
ROW_SCHEMA: pa.Schema = pa.schema(
    [
        ("race_id", pa.string()),
        ("date", pa.date32()),
        ("jcd", pa.string()),
        ("rno", pa.int32()),
        ("close_time", pa.time32("ms")),
        ("decided_at", _TS),
        ("main_decision", pa.string()),
        ("main_skip_reason", pa.string()),
        ("main_stake", pa.int64()),
        ("candidate_boat", pa.int32()),
        ("p_final", pa.float64()),
        ("odds_at_bet", pa.float64()),
        ("ev", pa.float64()),
        ("decision", pa.string()),
        ("skip_reason", pa.string()),
        ("boat", pa.int32()),
        ("stake", pa.int64()),
        ("kelly_f", pa.float64()),
        ("bankroll_yen", pa.int64()),
        ("week_start", pa.date32()),
        ("week_cap_yen", pa.int64()),
        ("week_spent_yen", pa.int64()),
        ("daily_loss_yen", pa.int64()),
        ("status", pa.string()),
        ("race_canceled", pa.bool_()),
        ("finish", pa.int32()),
        ("win_payout_per100", pa.int64()),
        ("result", pa.string()),
        ("payout_yen", pa.int64()),
        ("final_odds", pa.float64()),
        ("settled_at", _TS),
        ("unsettled_reason", pa.string()),
        ("processed_at", _TS),
    ]
)
assert tuple(ROW_SCHEMA.names) == ROW_COLUMNS

_BETS_FILE = re.compile(r"^(\d{8})\.parquet$", re.ASCII)

BASIS_LABELS: dict[str, str] = {
    BASIS_INPUT: "入力",
    BASIS_HELD: "据え置き",
    BASIS_LOWERED: "下げた",
}
SKIP_LABELS: dict[str, str] = {
    SKIP_NO_CANDIDATE: "候補なし",
    SKIP_WEEKLY_BUDGET_EXHAUSTED: "週上限",
    betting.SKIP_DAILY_STOP_LOSS: "日次損切り",
    betting.SKIP_BELOW_MIN_UNIT: "単位未満",
}

INPUT_EXAMPLE = (
    "# ボートレース専用口座の残高（週次方式の並行記録）\n"
    "# 日付,残高（円）[,メモ]\n"
    "2026-12-28,50000,初期値"
)


class WeeklyBusy(Exception):
    """週次のロック（`data/today/.locks/weekly.lock`）が取れない。"""


# ---------------------------------------------------------------- パス


def weekly_dir(data_dir: Path) -> Path:
    """週次の記録の置き場 `data/today/weekly/`（today を import しないので自分で組む）。"""
    return Path(data_dir) / betslog.TODAY_SUBDIR / WEEKLY_SUBDIR


def input_path(data_dir: Path) -> Path:
    """手入力ファイル `data/today/weekly/balance.csv`（システムは書かない）。"""
    return weekly_dir(data_dir) / INPUT_NAME


def stop_path(data_dir: Path) -> Path:
    """週次だけを止めるファイル `data/today/weekly/STOP`（autorun が見る。weekly 自身は見ない）。"""
    return weekly_dir(data_dir) / STOP_NAME


def weeks_path(data_dir: Path) -> Path:
    return weekly_dir(data_dir) / WEEKS_NAME


def bets_dir(data_dir: Path) -> Path:
    return weekly_dir(data_dir) / BETS_SUBDIR


def bets_path(data_dir: Path, date: dt.date) -> Path:
    return bets_dir(data_dir) / f"{date:%Y%m%d}.parquet"


def lock_path(data_dir: Path) -> Path:
    """`--update` の二重起動を防ぐロック `data/today/.locks/weekly.lock`。"""
    return Path(data_dir) / betslog.TODAY_SUBDIR / ".locks" / LOCK_NAME


@contextlib.contextmanager
def update_lock(data_dir: Path) -> Iterator[Path]:
    """週次の排他ロック（`fetch._try_lock` の形）。取れなければ WeeklyBusy。ファイルは消さない。"""
    path = lock_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")  # noqa: SIM115
    try:
        if not fetch._try_lock(f):
            raise WeeklyBusy(f"別の boatev weekly --update が動いている: ロックファイル {path}")
        try:
            yield path
        finally:
            with contextlib.suppress(OSError):
                fetch._unlock(f)
    finally:
        f.close()


def _jst(now: dt.datetime | None) -> dt.datetime:
    if now is None:
        return dt.datetime.now(JST)
    if now.tzinfo is None:
        return now.replace(tzinfo=JST)
    return now.astimezone(JST)


# ---------------------------------------------------------------- weeks.json

_WEEK_DATE_KEYS = ("week_start", "start_day", "determined_on", "anchor_date")
_WEEK_YEN_KEYS = (
    "anchor_balance_yen",
    "start_balance_yen",
    "cap_yen",
    "daily_stop_yen",
    "bet_cap_yen",
    "unit_yen",
)


def _week_to_json(w: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in WEEK_KEYS:
        v = w[k]
        if isinstance(v, (dt.date, dt.datetime)):
            v = v.isoformat()
        out[k] = v
    return out


def weeks_to_text(weeks: Sequence[Mapping[str, Any]]) -> str:
    """weeks.json の本文（`{"format": ..., "weeks": [...]}`、日付・時刻は ISO 文字列）。"""
    body = {"format": WEEKS_FORMAT, "weeks": [_week_to_json(w) for w in weeks]}
    return json.dumps(body, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _week_from_json(i: int, raw: Any) -> dict[str, Any]:
    where = f"weeks[{i}]"
    if not isinstance(raw, dict):
        raise WeeklyDataError(f"{where} がオブジェクトでない")
    if set(raw) != set(WEEK_KEYS):
        missing = sorted(set(WEEK_KEYS) - set(raw))
        extra = sorted(set(raw) - set(WEEK_KEYS))
        raise WeeklyDataError(f"{where} の欄が違う（無い {missing}・余分 {extra}）")
    w: dict[str, Any] = {}
    for k in WEEK_KEYS:
        v = raw[k]
        if k in _WEEK_DATE_KEYS:
            try:
                v = dt.date.fromisoformat(v)
            except (TypeError, ValueError) as e:
                raise WeeklyDataError(f"{where}.{k} が日付でない: {v!r}") from e
        elif k == "determined_at":
            try:
                v = dt.datetime.fromisoformat(v)
            except (TypeError, ValueError) as e:
                raise WeeklyDataError(f"{where}.{k} が時刻でない: {v!r}") from e
            if v.tzinfo is None:
                raise WeeklyDataError(f"{where}.{k} にタイムゾーンが無い: {raw[k]!r}")
        elif k in _WEEK_YEN_KEYS or (k == "prev_cap_yen" and v is not None):
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise WeeklyDataError(f"{where}.{k} が 0 以上の整数でない: {v!r}")
        elif k == "basis":
            if v not in BASES:
                raise WeeklyDataError(f"{where}.basis が {BASES} のどれでもない: {v!r}")
        elif k in ("week_cap_fraction", "daily_stop_fraction"):
            if not isinstance(v, str):
                raise WeeklyDataError(f"{where}.{k} が文字列でない: {v!r}")
        elif k in ("kelly", "bet_cap_fraction"):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise WeeklyDataError(f"{where}.{k} が数でない: {v!r}")
            v = float(v)
        w[k] = v
    if w["week_start"].weekday() != 0:
        raise WeeklyDataError(f"{where}.week_start が月曜でない: {w['week_start']}")
    if not w["week_start"] <= w["start_day"] < w["week_start"] + dt.timedelta(days=7):
        raise WeeklyDataError(f"{where}.start_day が週の中でない: {w['start_day']}")
    try:
        week_rules(w)
    except (TypeError, ValueError) as e:
        raise WeeklyDataError(f"{where} の賭け金の規則が不正: {e}") from e
    return w


def parse_weeks_text(text: str) -> list[dict[str, Any]]:
    """weeks.json の本文 → 週の記録（古い順。日付は date、determined_at は datetime、円は int）。

    形式・欄・型・週の順（月曜で古い順、重複なし）が違えば WeeklyDataError。
    """
    try:
        body = json.loads(text)
    except json.JSONDecodeError as e:
        raise WeeklyDataError(f"JSON として読めない: {e}") from e
    if not isinstance(body, dict) or body.get("format") != WEEKS_FORMAT:
        raise WeeklyDataError(f"format が {WEEKS_FORMAT!r} でない")
    raw_weeks = body.get("weeks")
    if not isinstance(raw_weeks, list):
        raise WeeklyDataError("weeks が配列でない")
    weeks = [_week_from_json(i, raw) for i, raw in enumerate(raw_weeks)]
    for a, b in itertools.pairwise(weeks):
        if b["week_start"] <= a["week_start"]:
            raise WeeklyDataError(
                f"週が古い順に並んでいない: {a['week_start']} の後に {b['week_start']}"
            )
    return weeks


def read_weeks(data_dir: Path) -> list[dict[str, Any]]:
    """確定した週（古い順）。ファイルが無ければ空。読めない・形が違えば WeeklyDataError。"""
    path = weeks_path(data_dir)
    if not path.is_file():
        return []
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise WeeklyDataError(f"{path} が読めない: {e}") from e
    try:
        return parse_weeks_text(text)
    except WeeklyDataError as e:
        raise WeeklyDataError(f"{path} が壊れている: {e}") from e


def _write_weeks(data_dir: Path, weeks: Sequence[Mapping[str, Any]]) -> None:
    data = weeks_to_text(weeks).encode("utf-8")
    betslog._replace_atomic(weeks_path(data_dir), lambda f: f.write(data))


# ---------------------------------------------------------------- bets/<YYYYMMDD>.parquet


def _check_day_rows(rows: Sequence[Mapping[str, Any]], date: dt.date, where: str) -> None:
    seen: set[Any] = set()
    for r in rows:
        if tuple(r) != ROW_COLUMNS:
            raise WeeklyDataError(f"{where} の行の列が ROW_COLUMNS と違う: {r.get('race_id')!r}")
        if r["date"] != date:
            raise WeeklyDataError(f"{where} の行 {r['race_id']!r} の date {r['date']} が {date}")
        if r["race_id"] is None or r["race_id"] in seen:
            raise WeeklyDataError(f"{where} の race_id が null か重複: {r['race_id']!r}")
        seen.add(r["race_id"])
        if r["decision"] not in betslog.DECISIONS:
            raise WeeklyDataError(f"{where} の行 {r['race_id']!r} の decision: {r['decision']!r}")


def _write_day(data_dir: Path, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> Path:
    _check_day_rows(rows, date, f"{date} の週次の行")
    try:
        t = pa.Table.from_pylist([dict(r) for r in rows], schema=ROW_SCHEMA)
    except (pa.ArrowException, TypeError, ValueError, OverflowError) as e:
        raise WeeklyDataError(f"{date} の週次の行をスキーマで表にできない: {e}") from e
    path = bets_path(data_dir, date)
    betslog._replace_atomic(path, lambda f: pq.write_table(t, f))
    return path


def read_day(data_dir: Path, date: dt.date) -> list[dict[str, Any]]:
    """週次の date の行（ROW_COLUMNS の順の dict）。ファイルが無ければ空。

    読めない・列や型が違う・行の日付がファイルの日付と違うなどは WeeklyDataError。
    """
    _check_day(date, "date")
    path = bets_path(data_dir, date)
    if not path.is_file():
        return []
    try:
        t = pq.read_table(path)
    except (OSError, pa.ArrowException) as e:
        raise WeeklyDataError(f"週次の記録が読めない: {path}（{e}）") from e
    names = set(t.column_names)
    if names != set(ROW_COLUMNS) or len(t.column_names) != len(ROW_COLUMNS):
        raise WeeklyDataError(
            f"週次の記録の列が違う: {path}（無い {sorted(set(ROW_COLUMNS) - names)}・"
            f"余分 {sorted(names - set(ROW_COLUMNS))}）"
        )
    try:
        t = t.select(list(ROW_COLUMNS)).cast(ROW_SCHEMA)
    except (pa.ArrowException, ValueError) as e:
        raise WeeklyDataError(f"週次の記録の型が違う: {path}（{e}）") from e
    rows = t.to_pylist()
    _check_day_rows(rows, date, str(path))
    return rows


def saved_days(data_dir: Path) -> list[dt.date]:
    """週次の記録を保存した日（古い順）。名前が `<YYYYMMDD>.parquet` でないファイルは無視。"""
    d = bets_dir(data_dir)
    if not d.is_dir():
        return []
    out: list[dt.date] = []
    for p in d.iterdir():
        m = _BETS_FILE.match(p.name)
        if not m or not p.is_file():
            continue
        try:
            out.append(dt.datetime.strptime(m.group(1), "%Y%m%d").date())
        except ValueError:
            continue
    return sorted(out)


# ---------------------------------------------------------------- 精算（plan 2.6）


def is_unsettled_bet(row: Mapping[str, Any]) -> bool:
    """週次の買いの行で、まだ精算していない（result が null）。"""
    return row.get("decision") == betslog.DECISION_BET and row.get("result") is None


def settle_day(
    rows: Sequence[Mapping[str, Any]],
    outcomes: Mapping[str, betslog.RaceOutcome],
    final_odds: Mapping[tuple[str, int], float],
    settled_at: dt.datetime,
) -> list[dict[str, Any]]:
    """週次の 1 日分の行のうち、未精算の買いの行だけを本判定と同じ規則で精算した新しい行。

    `betslog.settle_rows` に渡し、週次の行に無い `placed_payout_yen` は落とす。精算済みの行・
    見送りの行は変えない（写し）。成績が無いなどは `unsettled_reason` を書いて未精算のまま。
    """
    out = [dict(r) for r in rows]
    idx = [i for i, r in enumerate(rows) if is_unsettled_bet(r)]
    if not idx:
        return out
    try:
        settled = betslog.settle_rows([rows[i] for i in idx], outcomes, final_odds, settled_at)
    except (betslog.BetsLogError, backtest.BacktestDataError, ValueError) as e:
        raise WeeklyDataError(f"週次の行を精算できない: {e}") from e
    for i, s in zip(idx, settled, strict=True):
        out[i] = {c: s.get(c) for c in ROW_COLUMNS}
    return out


def _read_outcomes(data_dir: Path, date: dt.date) -> dict[str, betslog.RaceOutcome]:
    def rd(table: str, cols: tuple[str, ...]) -> pa.Table:
        return parse.read_processed(data_dir, table, start=date, end=date, columns=cols)

    return betslog.race_outcomes(
        rd("races", ("race_id", "canceled")),
        rd("results", ("race_id", "boat", "finish", "status")),
        rd("payouts", ("race_id", "bet_type", "combo", "payout_yen")),
    )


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


def _settle_from_disk(
    data_dir: Path, date: dt.date, rows: Sequence[Mapping[str, Any]], settled_at: dt.datetime
) -> list[dict[str, Any]]:
    """未精算の買いがあれば、その日の成績（processed）で精算する。読めなければ WeeklyDataError。"""
    if not any(is_unsettled_bet(r) for r in rows):
        return [dict(r) for r in rows]
    try:
        outcomes = _read_outcomes(data_dir, date)
        final_odds = _read_final_odds(data_dir, date)
    except (OSError, pa.ArrowException, ValueError) as e:
        raise WeeklyDataError(f"{date} の成績・確定オッズを読めない: {e}") from e
    except (betslog.BetsLogError, backtest.BacktestDataError) as e:
        raise WeeklyDataError(f"{date} の成績が不正: {e}") from e
    return settle_day(rows, outcomes, final_odds, settled_at)


# ---------------------------------------------------------------- 記録を進める（plan 2.6）


@dataclass
class _Progress:
    """`--update`（persist=True）と `--status`（persist=False、書かない）が共有する途中の状態。"""

    data_dir: Path
    now: dt.datetime
    rules: BettingRules
    persist: bool
    entries: list[BalanceEntry]
    input_error: BalanceInputError | None
    weeks: list[dict[str, Any]]
    rows: dict[dt.date, list[dict[str, Any]]]
    new_weeks: list[dict[str, Any]] = field(default_factory=list)
    replayed: list[dt.date] = field(default_factory=list)
    settled_count: int = 0
    errors: list[str] = field(default_factory=list)
    stopped: bool = False  # 途中で止まった（以後の日も T の週も進めない）
    blocked: bool = False  # 精算の読み取りの誤りなどで、新しい週を確定しない

    @property
    def today(self) -> dt.date:
        return self.now.date()

    def all_rows(self) -> list[dict[str, Any]]:
        return [r for d in sorted(self.rows) for r in self.rows[d]]

    def may_determine(self) -> bool:
        return self.input_error is None and not self.blocked and not self.stopped

    def add_week(self, week: dict[str, Any]) -> None:
        weeks = [*self.weeks, week]
        if self.persist:  # 書けたときだけ確定に数える（書けなければ OSError、前の版のまま）
            _write_weeks(self.data_dir, weeks)
        self.weeks = weeks
        self.new_weeks.append(week)

    def stop(self, reason: str) -> None:
        self.stopped = True
        self.errors.append(reason)


def _load(data_dir: Path, now: dt.datetime, rules: BettingRules, *, persist: bool) -> _Progress:
    """入力ファイル（誤りは覚えておく）・weeks.json・保存済みの週次の行を読む。

    weeks.json・週次の行が読めなければ WeeklyDataError（何も進めない）。
    """
    entries: list[BalanceEntry] = []
    input_error: BalanceInputError | None = None
    path = input_path(data_dir)
    raw: bytes | None = None
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        pass
    except OSError as e:
        input_error = BalanceInputError([(None, f"読めない: {e}")])
    if raw is not None:
        try:
            entries = parse_balance_bytes(raw)
        except BalanceInputError as e:
            input_error = e
    weeks = read_weeks(data_dir)
    rows = {d: read_day(data_dir, d) for d in saved_days(data_dir)}
    return _Progress(
        data_dir=Path(data_dir),
        now=now,
        rules=rules,
        persist=persist,
        entries=entries,
        input_error=input_error,
        weeks=weeks,
        rows=rows,
    )


def _main_log_days(data_dir: Path) -> list[dt.date]:
    try:
        return betslog.list_days(data_dir, betslog.TABLE_BETS_LOG)
    except OSError as e:
        raise WeeklyDataError(f"本判定の bets_log の一覧を読めない: {e}") from e


def _advance(p: _Progress, log_days: Sequence[dt.date], *, include_today: bool) -> None:
    """plan 2.6 の手順 2〜5。

    include_today=False（--update）：T より前の日だけを再生して保存し、T の週は T の週に本判定の
    bets_log があるときだけ確定する（bets_log の無い週は確定しない、plan 2.4）。
    include_today=True（--status）：T の日も再生し、T の週は見込みとして計算する（書かない）。
    """
    today = p.today
    at = p.now.replace(microsecond=0)

    # 2. 保存済みの日の未精算の行を精算する
    for d in sorted(p.rows):
        if d > today or (d == today and not include_today):
            continue
        old = p.rows[d]
        try:
            new = _settle_from_disk(p.data_dir, d, old, at)
        except WeeklyDataError as e:
            p.errors.append(f"{d} の精算（新しい週は確定しない）: {e}")
            p.blocked = True
            continue
        if new != old:
            if p.persist:
                _write_day(p.data_dir, d, new)
            p.settled_count += sum(
                1
                for a, b in zip(old, new, strict=True)
                if is_unsettled_bet(a) and not is_unsettled_bet(b)
            )
            p.rows[d] = new

    # 3. 記録の開始
    if not p.weeks:
        if not p.may_determine():
            return
        first = start_record(p.entries, log_days, today, p.rules, p.now)
        if first is None:
            return
        p.add_week(first)

    # 4. 未処理の日を古い順に
    start = record_start(p.weeks)
    assert start is not None
    todo = [
        d
        for d in log_days
        if start <= d and (d < today or (include_today and d == today)) and d not in p.rows
    ]
    for d in todo:
        week = week_of(p.weeks, d)
        if week is None:
            m = week_start_of(d)
            if p.input_error is not None:
                p.stop(f"入力ファイルの誤りで {m} の週を確定しない（{d} から先は進めない）")
                return
            if not p.may_determine():
                p.stop(f"精算の誤りで {m} の週を確定しない（{d} から先は進めない）")
                return
            try:
                week = determine_week(m, p.entries, p.weeks, p.all_rows(), today, p.rules, p.now)
            except (ValueError, WeeklyDataError) as e:
                p.stop(f"{m} の週を確定できない（{d} から先は進めない）: {e}")
                return
            p.add_week(week)
        try:
            main_rows = betslog.read_day(p.data_dir, betslog.TABLE_BETS_LOG, d)
        except (betslog.BetsLogError, OSError, pa.ArrowException) as e:
            p.stop(f"{d} の本判定の bets_log を読めない（{d} から先は進めない）: {e}")
            return
        try:
            bankroll, spent = day_start_state(week, p.all_rows(), d)
            rows = replay_day(
                d, main_rows, week, bankroll_yen=bankroll, week_spent_yen=spent, processed_at=at
            )
        except (WeeklyDataError, ValueError) as e:
            p.stop(f"{d} を再生できない（データの誤り、{d} から先は進めない）: {e}")
            return
        try:
            rows = _settle_from_disk(p.data_dir, d, rows, at)
        except WeeklyDataError as e:
            p.errors.append(f"{d} の精算（新しい週は確定しない）: {e}")
            p.blocked = True
        if p.persist:
            try:
                _write_day(p.data_dir, d, rows)
            except WeeklyDataError as e:
                p.stop(f"{d} の週次の行を保存できない: {e}")
                return
        p.rows[d] = rows
        p.replayed.append(d)

    # 5. T の週
    m = week_start_of(today)
    if week_of(p.weeks, today) is not None or not p.may_determine():
        return
    if p.weeks[-1]["week_start"] >= m:
        return
    if not include_today and not any(m <= d <= today for d in log_days):
        return
    try:
        week = determine_week(m, p.entries, p.weeks, p.all_rows(), today, p.rules, p.now)
    except (ValueError, WeeklyDataError) as e:
        p.stop(f"{m} の週を確定できない: {e}")
        return
    p.add_week(week)


# ---------------------------------------------------------------- 表示の部品


def _yen(n: int) -> str:
    return f"{n:,} 円"


def _signed(n: int) -> str:
    return f"{n:+,} 円"


def _latest_input_text(p: _Progress) -> str:
    usable = usable_entries(p.entries, p.today)
    if not usable:
        return "使える行なし"
    e = list(usable.values())[-1]
    return f"最新の行 {e.date.isoformat()} {_yen(e.balance_yen)}（{e.line_no} 行目）"


def _print_input_error(p: _Progress) -> None:
    assert p.input_error is not None
    print(f"入力ファイルに誤りがある（新しい週は確定しない）: {input_path(p.data_dir)}")
    for line in str(p.input_error).splitlines():
        print(f"  {line}")


def _first_future_entry(entries: Iterable[BalanceEntry], today: dt.date) -> BalanceEntry | None:
    """今日より後の日付の行のうち最も早い日付の行（同じ日付はファイルで後の行）。無ければ None。"""
    future = [e for e in entries if e.date > today]
    if not future:
        return None
    first = min(e.date for e in future)
    return max((e for e in future if e.date == first), key=lambda e: e.line_no)


def _print_not_started(p: _Progress) -> None:
    """未開始の案内。今日以前の行が無く未来の日付の行だけがあるときは、その日から始まると出す。"""
    path = input_path(p.data_dir)
    e = _first_future_entry(p.entries, p.today)
    if e is not None:
        print("週次（並行記録・仮想）：記録はまだ始まっていない（入力の行の日付がまだ来ていない）")
        print(f"  入力ファイル: {path}")
        print(
            f"  入力の行はあるが日付がまだ来ていない：最も早い行は {e.date.isoformat()}"
            f"（{_yen(e.balance_yen)}、{e.line_no} 行目）。{e.date.isoformat()} の autorun の"
            "一日の最後（最後のレースの判定の直後）の boatev weekly --update から記録が始まる"
        )
        return
    print("週次（並行記録・仮想）：記録はまだ始まっていない（残高の入力が無い）")
    print(f"  入力ファイル: {path}")
    print("  専用口座の残高（円）を 1 行 1 件で書く（UTF-8、桁区切りのカンマは使わない）。例：")
    for line in INPUT_EXAMPLE.splitlines():
        print(f"    {line}")
    print(
        "  書いた日の autorun の一日の最後（最後のレースの判定の直後）の "
        "boatev weekly --update から記録が始まる"
    )


def _week_label(w: Mapping[str, Any]) -> str:
    m = w["week_start"]
    return f"{m.isoformat()}〜{(m + dt.timedelta(days=6)).isoformat()}"


def _rules_or_none(cfg: Any) -> BettingRules | None:
    try:
        return BettingRules.from_config(cfg)
    except (TypeError, ValueError) as e:
        print(f"boatev weekly: 設定エラー: {e}")
        return None


# ---------------------------------------------------------------- run_update


def run_update(cfg: Any, *, now: dt.datetime | None = None) -> int:
    """`boatev weekly --update`：plan 2.6 の順序で週次の記録を進めて保存する。

    終了 0（未開始・何もしない日を含む）/ 1（入力ファイルの誤り・本判定の記録が読めない・
    データの誤り・ロック中。できたところまでは保存）/ 2（設定の誤り）/ 130（Ctrl-C）。
    HTTP は出さない。本判定の記録は読むだけ。時刻（processed_at・settled_at・determined_at）は now。
    """
    at = _jst(now)
    rules = _rules_or_none(cfg)
    if rules is None:
        return EXIT_USAGE
    data_dir = Path(cfg.data_dir)
    print(f"週次（並行記録・仮想）の更新：{at:%Y-%m-%d %H:%M}（本判定の判定・記録は変えない）")
    try:
        with update_lock(data_dir):
            try:
                p = _load(data_dir, at, rules, persist=True)
                log_days = _main_log_days(data_dir)
            except WeeklyDataError as e:
                print(f"週次の記録が読めない（何も進めていない）: {e}")
                print(
                    f"  {weekly_dir(data_dir)} の weeks.json と bets/ を退避すると "
                    "--update で作り直せる（本判定の bets_log が残っている限り）"
                )
                return EXIT_ERRORS
            try:
                _advance(p, log_days, include_today=False)
            except (OSError, WeeklyDataError) as e:
                p.stop(
                    f"週次の記録を書けない・計算できない（ここで止めた。書けなかったファイルは"
                    f"前の版のまま、次の --update で続きから進む）: {e}"
                )
    except WeeklyBusy as e:
        print(f"{e}。終わってから再実行する")
        return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した。boatev weekly --update を再実行する（保存したところから続く）")
        return EXIT_INTERRUPTED

    if p.input_error is not None:
        _print_input_error(p)
    if not p.weeks:
        if p.input_error is None and not p.errors:
            _print_not_started(p)
            return EXIT_OK
        for msg in p.errors:
            print(f"誤り：{msg}")
        return EXIT_ERRORS
    print(f"  入力ファイル: {input_path(data_dir)}（{_latest_input_text(p)}）")
    for w in p.new_weeks:
        print(
            f"  週 {_week_label(w)} を確定：週上限 {_yen(w['cap_yen'])}"
            f"（{BASIS_LABELS[w['basis']]}）・週初めの残高 {_yen(w['start_balance_yen'])}・"
            f"日次損切り {_yen(w['daily_stop_yen'])}"
        )
    if p.settled_count:
        print(f"  保存済みの日の精算：{p.settled_count} 件")
    for d in p.replayed:
        rows = p.rows[d]
        bets = [r for r in rows if r["decision"] == betslog.DECISION_BET]
        unsettled = sum(1 for r in bets if is_unsettled_bet(r))
        print(
            f"  {d.isoformat()} を再生して保存：{len(rows)} 行・仮想の買い {len(bets)} 件 "
            f"{_yen(sum(r['stake'] for r in bets))}（未精算 {unsettled} 件）"
        )
    if not p.replayed and not p.new_weeks and not p.settled_count:
        print("  進めるものは無かった")
    for msg in p.errors:
        print(f"誤り：{msg}")
    if p.input_error is not None or p.errors:
        return EXIT_ERRORS
    return EXIT_OK


# ---------------------------------------------------------------- run_status


def _is_shown(row: Mapping[str, Any], now: dt.datetime) -> bool:
    """当日の行を表示してよいか（締切予定から 15 分たった）。close_time の無い行は出さない。"""
    ct = row.get("close_time")
    if ct is None:
        return False
    close = dt.datetime.combine(row["date"], ct, tzinfo=JST)
    return now >= close + STATUS_SHOW_AFTER_CLOSE


def _week_rows(rows: Iterable[Mapping[str, Any]], w: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    m = w["week_start"]
    return list(_rows_in(rows, m, m + dt.timedelta(days=7)))


def run_status(cfg: Any, *, now: dt.datetime | None = None) -> int:
    """`boatev weekly --status`：週次の並行記録（仮想）を表示する。何も書かない（ロックも無し）。

    保存済みの日に加え、まだ保存していない日（記録の開始日以上・今日以前で本判定の bets_log が
    ある日）をその場で再生・精算し、未確定の週は見込みとして計算する。当日のレースは締切予定から
    15 分たったものだけ艇と仮想の賭け金を出す（それより前は件数だけで、合計にも入れない）。
    終了 0 / 1（入力ファイル・記録の誤り）/ 2（設定の誤り）/ 130（Ctrl-C）。
    """
    at = _jst(now)
    rules = _rules_or_none(cfg)
    if rules is None:
        return EXIT_USAGE
    data_dir = Path(cfg.data_dir)
    try:
        try:
            p = _load(data_dir, at, rules, persist=False)
            log_days = _main_log_days(data_dir)
        except WeeklyDataError as e:
            print("週次（並行記録・仮想）の状況")
            print(f"週次の記録が読めない: {e}")
            return EXIT_ERRORS
        try:
            _advance(p, log_days, include_today=True)
            lines = status_lines(p)
        except WeeklyDataError as e:
            print("週次（並行記録・仮想）の状況")
            print(f"週次の記録を計算できない（データの誤り）: {e}")
            return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した")
        return EXIT_INTERRUPTED

    if not p.weeks:
        if p.input_error is None and not p.errors:
            _print_not_started(p)
            return EXIT_OK
        print("週次（並行記録・仮想）の状況")
        if p.input_error is not None:
            _print_input_error(p)
        for msg in p.errors:
            print(f"誤り：{msg}")
        return EXIT_ERRORS
    for line in lines:
        print(line)
    if p.input_error is not None:
        _print_input_error(p)
    for msg in p.errors:
        print(f"誤り：{msg}")
    return EXIT_ERRORS if (p.input_error is not None or p.errors) else EXIT_OK


def status_lines(p: _Progress) -> list[str]:
    """`--status` の表示の行（`_advance` の後の状態から）。"""
    if not p.weeks:
        return []
    today = p.today
    now = p.now
    estimated = {w["week_start"] for w in p.new_weeks}
    today_rows = p.rows.get(today, [])
    hidden_ids = {r["race_id"] for r in today_rows if not _is_shown(r, now)}
    # 表示と合計に使う行（当日の締切前の行は入れない）
    rows = [r for r in p.all_rows() if not (r["date"] == today and r["race_id"] in hidden_ids)]

    out = [
        f"週次（並行記録・仮想）の状況：{now:%Y-%m-%d %H:%M}"
        "（仮想残高での並行記録。本判定の買い目ではない）",
        f"  入力ファイル: {input_path(p.data_dir)}（{_latest_input_text(p)}）",
    ]
    m = week_start_of(today)
    cur = week_of(p.weeks, today)
    if cur is None:
        out.append(f"  今週（{m.isoformat()}〜）の週上限：計算できない（下の誤りを参照）")
    else:
        state = "見込み・まだ確定していない" if m in estimated else f"{cur['determined_on']} に確定"
        wr = _week_rows(rows, cur)
        spent = sum(row_spent(r) for r in wr)
        remaining = cur["cap_yen"] - spent
        today_loss = sum(row_spent(r) for r in wr if r["date"] == today)
        stopped = today_loss >= cur["daily_stop_yen"] or remaining < cur["unit_yen"]
        before = sum(1 for r in rows if is_unsettled_bet(r) and r["date"] < m)
        note = f"（未精算 {before} 件を損失として数えている）" if before else ""
        out += [
            f"  今週（{_week_label(cur)}）の週上限（{state}）：{_yen(cur['cap_yen'])}"
            f"（根拠：{BASIS_LABELS[cur['basis']]}）",
            f"    週初めの残高 {_yen(cur['start_balance_yen'])} / 週の購入累計 {_yen(spent)} / "
            f"残り {_yen(remaining)}",
            f"    日次損切りの閾値 {_yen(cur['daily_stop_yen'])} / 今日の損失 {_yen(today_loss)} / "
            + ("停止中" if stopped else "停止していない"),
            f"  週初めの仮想残高（{m.isoformat()} の日付で balance.csv に書く値）："
            f"{_yen(cur['start_balance_yen'])}{note}",
            f"  今の仮想残高：{_yen(cur['start_balance_yen'] + sum(row_pnl(r) for r in wr))}",
        ]

    out.append("  週ごとの履歴（仮想）：")
    for w in p.weeks:
        bets = [r for r in _week_rows(rows, w) if r["decision"] == betslog.DECISION_BET]
        stake = sum(row_spent(r) for r in bets)
        payout = sum(r["payout_yen"] for r in bets if r.get("payout_yen") is not None)
        pnl = sum(row_pnl(r) for r in bets)
        mark = "（見込み）" if w["week_start"] in estimated else ""
        out.append(
            f"    {_week_label(w)}{mark}：上限 {_yen(w['cap_yen'])}"
            f"（{BASIS_LABELS[w['basis']]}）/ 買い {len(bets)} 件 / 賭け金 {_yen(stake)} / "
            f"払戻 {_yen(payout)} / 損益 {_signed(pnl)} / "
            f"週末の残高 {_yen(w['start_balance_yen'] + pnl)}"
        )

    if today_rows:
        out.append(
            f"  今日（{today.isoformat()}）の週次の仮想判定（締切予定から 15 分たったレースだけ）："
        )
        shown = sorted(
            (r for r in today_rows if r["race_id"] not in hidden_ids), key=betslog._order_key
        )
        skips: dict[str, int] = {}
        for r in shown:
            if r["decision"] == betslog.DECISION_BET:
                out.append(
                    f"    場 {r['jcd']} {r['rno']}R（締切予定 {r['close_time']:%H:%M}）："
                    f"仮想の賭け金 {_yen(r['stake'])}・{r['boat']} 号艇"
                )
            else:
                key = SKIP_LABELS.get(r["skip_reason"], str(r["skip_reason"]))
                skips[key] = skips.get(key, 0) + 1
        if skips:
            out.append("    仮想の見送り：" + "・".join(f"{k} {v} 件" for k, v in skips.items()))
        if hidden_ids:
            out.append(f"    締切前 {len(hidden_ids)} 件は締切の後に表示（合計にも入れていない）")
    unsettled = sum(1 for r in rows if is_unsettled_bet(r))
    out.append(f"  未精算の仮想の買い：{unsettled} 件（損失として数えている）")
    return out
