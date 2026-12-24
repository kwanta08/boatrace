"""boatev.weekly の純粋部分（入力の読み取り・週の確定・日の再生・損益）の単体・性質テスト。

ファイル・時計には触れない（`now` は引数で渡す）。本判定の行は `today_helpers.log_row` で作る。
2026-01-05・01-12 が月曜。
"""

from __future__ import annotations

import datetime as dt
import random
from decimal import Decimal

import pytest
from today_helpers import log_row, now_at

from boatev import betting, weekly
from boatev.betting import BettingRules

M1 = dt.date(2026, 1, 5)
M2 = dt.date(2026, 1, 12)
RULES = BettingRules(kelly=0.25, bet_cap_fraction=0.02, bet_cap_yen=1_000, unit_yen=100)


def day(n: int) -> dt.date:
    return M1 + dt.timedelta(days=n)


def now(d: dt.date = M1) -> dt.datetime:
    return now_at(d, 23, 30)


def cand(d: dt.date, rno: int, *, p=0.27, odds=4.0, boat=1, main="bet") -> dict:
    ev = round(p * odds, 6)
    if main == "bet":
        return log_row(d, "04", rno, decision="bet", boat=boat, p_final=p, odds_at_bet=odds, ev=ev)
    return log_row(
        d,
        "04",
        rno,
        decision="skip",
        skip_reason=main,
        candidate_boat=boat,
        p_final=p,
        odds_at_bet=odds,
        ev=ev,
    )


def nocand(d: dt.date, rno: int, reason=betting.SKIP_NO_QUALIFYING_CANDIDATE) -> dict:
    return log_row(d, "04", rno, decision="skip", skip_reason=reason)


def entries(text: str) -> list[weekly.BalanceEntry]:
    return weekly.parse_balance_text(text)


def first(text: str, today: dt.date, log_days=()) -> dict | None:
    return weekly.start_record(entries(text), log_days, today, RULES, now(today))


def week1(balance: int = 100_000, start_day: dt.date = M1) -> dict:
    w = weekly.start_record(
        [weekly.BalanceEntry(start_day, balance, 1)], [], start_day, RULES, now(start_day)
    )
    assert w is not None
    return w


def replay(d, rows, week, bankroll=None, spent=0) -> list[dict]:
    return weekly.replay_day(
        d,
        rows,
        week,
        bankroll_yen=week["start_balance_yen"] if bankroll is None else bankroll,
        week_spent_yen=spent,
        processed_at=now(d),
    )


def errors_of(text: str) -> list[tuple[int | None, str]]:
    with pytest.raises(weekly.BalanceInputError) as ei:
        weekly.parse_balance_text(text)
    return list(ei.value.errors)


# ---------------------------------------------------------------- 定数


def test_constants() -> None:
    assert weekly.WEEKLY_CAP_FRACTION == Decimal("0.10")
    assert weekly.WEEKLY_DAILY_STOP_FRACTION == Decimal("0.15")
    assert weekly.SKIP_NO_CANDIDATE == "no_candidate"
    assert weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED == "weekly_budget_exhausted"
    assert (weekly.BASIS_INPUT, weekly.BASIS_HELD, weekly.BASIS_LOWERED) == (
        "input",
        "held",
        "lowered",
    )


# ---------------------------------------------------------------- 入力の受理


def test_parse_accepts_documented_forms() -> None:
    text = (
        "﻿# ボートレース専用口座の残高（週次方式の並行記録）\n"
        "# 日付,残高（円）[,メモ]\n"
        "日付,残高,メモ\n"
        "Date,Balance\n"
        "\n"
        "   \n"
        "2026-12-28,50000,初期値\n"
        "2026/1/2,40000円,メモ,さらに,列\n"
        "２０２６－０１－０３，６００００，全角\n"
        "2026/1/3, ７００００ 円 ,訂正\n"
        "  2026-01-04 , 0 \r\n"
        "2026-01-20,100000000\n"
        "＃ 全角のシャープもコメント\n"
    )
    got = [(e.date, e.balance_yen, e.line_no) for e in entries(text)]
    assert got == [
        (dt.date(2026, 12, 28), 50_000, 7),
        (dt.date(2026, 1, 2), 40_000, 8),
        (dt.date(2026, 1, 3), 60_000, 9),
        (dt.date(2026, 1, 3), 70_000, 10),
        (dt.date(2026, 1, 4), 0, 11),
        (dt.date(2026, 1, 20), 100_000_000, 12),
    ]


def test_parse_empty_and_comment_only() -> None:
    assert entries("") == []
    assert entries("# 残高\n\n日付,残高\n") == []


def test_parse_memo_not_starting_with_digit_is_ok() -> None:
    (e,) = entries("2026-01-05,50000,初期値 1 月分\n")
    assert e.balance_yen == 50_000
    (e,) = entries("2026-01-05,50000,\n")  # 空のメモ
    assert e.balance_yen == 50_000


def test_decode_balance_bom_and_utf8_error() -> None:
    raw = "﻿2026-01-05,50000\n".encode()
    (e,) = weekly.parse_balance_bytes(raw)
    assert (e.date, e.balance_yen, e.line_no) == (M1, 50_000, 1)
    with pytest.raises(weekly.BalanceInputError) as ei:
        weekly.parse_balance_bytes("2026-01-05,50000,初期値\n".encode("cp932"))
    assert "UTF-8" in str(ei.value)


def test_usable_entries_last_line_wins_and_future_ignored() -> None:
    es = entries("2026-01-03,60000\n2026-01-02,40000\n2026-01-03,70000\n2026-01-20,90000\n")
    got = weekly.usable_entries(es, day(1))
    assert list(got) == [dt.date(2026, 1, 2), dt.date(2026, 1, 3)]
    assert got[dt.date(2026, 1, 3)].balance_yen == 70_000
    assert dt.date(2026, 1, 20) in weekly.usable_entries(es, dt.date(2026, 1, 20))


# ---------------------------------------------------------------- 入力の拒否


@pytest.mark.parametrize(
    "line",
    [
        "2026-01-05,50,000",
        "2026-01-05,50,000円",
        "２０２６－０１－０５，５０，０００円",
        "2026-01-05,50,000,初期値",
        "2026-01-05,1,234,567",
        "2026-01-05,50000, 1 月分",  # メモが数字で始まる（前後の空白の後）
        "2026-01-05,50000,１月分",  # 全角の数字も NFKC の後で数字
    ],
)
def test_parse_rejects_thousands_separator(line: str) -> None:
    errs = errors_of(f"# 残高\n{line}\n")
    assert len(errs) == 1
    n, msg = errs[0]
    assert n == 2
    assert "桁区切り" in msg


@pytest.mark.parametrize(
    "line",
    [
        "2026-01-09,abc",
        "2026-01-09,-5",
        "2026-01-09,+5",
        "2026-01-09,5.5",
        "2026-01-09,100000001",
        "2026-01-09,",
        "2026-01-09",
        "2026-13-01,1000",
        "2026-02-30,1000",
        "2026-01/09,1000",
        "26-01-09,1000",
        "20260109,1000",
        "残高,1000",
        "2026-01-09,円",
    ],
)
def test_parse_rejects_bad_lines_with_line_number(line: str) -> None:
    errs = errors_of(f"2026-01-05,50000\n\n{line}\n")
    assert [n for n, _ in errs] == [3]
    assert str(weekly.BalanceInputError(errs)).startswith("3 行目: ")


def test_parse_collects_all_errors() -> None:
    with pytest.raises(weekly.BalanceInputError) as ei:
        weekly.parse_balance_text("x,1\n2026-01-05,50000\n2026-01-05,1,000\n")
    assert [n for n, _ in ei.value.errors] == [1, 3]
    s = str(ei.value)
    assert "1 行目" in s and "3 行目" in s


def test_parse_range_bounds() -> None:
    assert entries("2026-01-05,0\n")[0].balance_yen == 0
    assert entries("2026-01-05,100000000円\n")[0].balance_yen == 100_000_000
    assert errors_of("2026-01-05,100000001円\n")[0][0] == 1


# ---------------------------------------------------------------- 日付と金額


def test_week_start_of() -> None:
    for n in range(7):
        assert weekly.week_start_of(day(n)) == M1
    assert weekly.week_start_of(M2) == M2
    assert weekly.week_start_of(dt.date(2026, 1, 4)) == dt.date(2025, 12, 29)
    with pytest.raises(ValueError):
        weekly.week_start_of(dt.datetime(2026, 1, 5, 1, 0))


@pytest.mark.parametrize(
    ("x", "unit", "want"),
    [
        (0, 100, 0),
        (99, 100, 0),
        (100, 100, 100),
        (4_999, 100, 4_900),
        (Decimal("5300.0"), 100, 5_300),
        (Decimal("5299.99"), 100, 5_200),
        (Decimal("123.4"), 10, 120),
        (Decimal("123.4"), 1, 123),
    ],
)
def test_floor100(x, unit: int, want: int) -> None:
    assert weekly.floor100(x, unit) == want


def test_floor100_rejects() -> None:
    for bad in (-1, Decimal("-0.5"), 1.5, True, Decimal("NaN")):
        with pytest.raises(ValueError):
            weekly.floor100(bad)
    with pytest.raises(ValueError):
        weekly.floor100(100, 0)


def test_cap_and_daily_stop() -> None:
    assert weekly.weekly_cap_yen(50_000, 100) == 5_000
    assert weekly.weekly_cap_yen(49_999, 100) == 4_900
    assert weekly.weekly_cap_yen(999, 100) == 0
    assert weekly.daily_stop_yen(5_000) == 750
    assert weekly.daily_stop_yen(4_900) == 735
    assert weekly.daily_stop_yen(3_500) == 525
    assert weekly.daily_stop_yen(4_910) == 737  # 736.5 → 切り上げ（損失は整数円）
    for cap in range(0, 20_000, 100):
        assert Decimal(weekly.daily_stop_yen(cap)) == Decimal(cap) * Decimal("0.15")


# ---------------------------------------------------------------- 記録の開始


def test_start_record_monday_or_before() -> None:
    w = first("2026-01-03,50000\n", day(2), [M1, day(1)])
    assert w is not None
    assert tuple(w) == weekly.WEEK_KEYS
    assert (w["week_start"], w["start_day"]) == (M1, M1)
    assert (w["anchor_date"], w["anchor_balance_yen"], w["start_balance_yen"]) == (
        dt.date(2026, 1, 3),
        50_000,
        50_000,
    )
    assert (w["cap_yen"], w["daily_stop_yen"], w["basis"], w["prev_cap_yen"]) == (
        5_000,
        750,
        weekly.BASIS_INPUT,
        None,
    )
    assert (w["week_cap_fraction"], w["daily_stop_fraction"]) == ("0.10", "0.15")
    assert (w["kelly"], w["bet_cap_fraction"], w["bet_cap_yen"], w["unit_yen"]) == (
        0.25,
        0.02,
        1_000,
        100,
    )
    assert (w["determined_on"], w["determined_at"]) == (day(2), now(day(2)))
    assert weekly.record_start([w]) == M1


def test_start_record_monday_dated_row_counts_for_that_week() -> None:
    w = first("2026-01-05,50000\n", M1)
    assert (w["week_start"], w["start_day"]) == (M1, M1)


def test_start_record_latest_before_monday_and_correction() -> None:
    w = first("2026-01-01,10000\n2026-01-03,60000\n2026-01-03,70000\n", day(1), [M1])
    assert (w["anchor_date"], w["anchor_balance_yen"], w["cap_yen"]) == (
        dt.date(2026, 1, 3),
        70_000,
        7_000,
    )


def test_start_record_midweek() -> None:
    # 水曜の日付と金曜の日付。最も早い水曜から
    w = first("2026-01-09,80000\n2026-01-07,50000\n", day(4), [M1, day(1), day(2), day(3)])
    assert (w["week_start"], w["start_day"], w["anchor_date"]) == (M1, day(2), day(2))
    assert (w["start_balance_yen"], w["cap_yen"]) == (50_000, 5_000)
    assert weekly.record_start([w]) == day(2)


def test_start_record_midweek_row_after_today_not_used() -> None:
    # 今日（火）より後の水曜の行は、その週の途中の開始にも使わない
    assert first("2026-01-07,50000\n", day(1), [M1]) is None


def test_start_record_oldest_week_with_logs_first() -> None:
    # bets_log が 2 週前からある。入力が 2 週前の月曜以前なら、その週から
    w = first("2026-01-01,30000\n", M2 + dt.timedelta(days=2), [M1, day(3), M2])
    assert w["week_start"] == M1
    # 入力が 1 週目の日曜なら、1 週目の途中（日曜）から
    w = first("2026-01-11,30000\n", M2 + dt.timedelta(days=2), [M1, day(3), M2])
    assert (w["week_start"], w["start_day"]) == (M1, day(6))
    # 入力が 2 週目の火曜なら、1 週目には無いので 2 週目の途中から
    w = first("2026-01-13,30000\n", M2 + dt.timedelta(days=2), [M1, day(3), M2])
    assert (w["week_start"], w["start_day"]) == (M2, M2 + dt.timedelta(days=1))
    # bets_log の無い週は候補にならない（today の週は候補）
    w = first("2026-01-01,30000\n", M2 + dt.timedelta(days=2), [])
    assert (w["week_start"], w["start_day"]) == (M2, M2)


def test_start_record_none() -> None:
    assert first("", day(2), [M1]) is None
    assert first("2026-01-20,50000\n", day(2), [M1]) is None  # 未来の行だけ
    # log_days の today 以降の日は候補の週を作らない
    assert weekly.start_record([], [day(3)], day(2), RULES, now(day(2))) is None


def test_start_record_zero_balance() -> None:
    w = first("2026-01-05,0\n", M1)
    assert (w["cap_yen"], w["daily_stop_yen"]) == (0, 0)


# ---------------------------------------------------------------- 2 週目以降の確定


def _bet(d: dt.date, stake: int, payout: int | None = None, rno: int = 1) -> dict:
    return {
        "race_id": f"{d:%Y%m%d}04{rno:02d}",
        "date": d,
        "decision": "bet",
        "stake": stake,
        "payout_yen": payout,
    }


def _skip(d: dt.date, rno: int = 9) -> dict:
    return {"race_id": f"{d:%Y%m%d}04{rno:02d}", "date": d, "decision": "skip", "stake": 0}


def det(text: str, weeks, rows, m=M2, today=None) -> dict:
    today = today or m + dt.timedelta(days=1)
    return weekly.determine_week(m, entries(text), weeks, rows, today, RULES, now(today))


def test_determine_held_when_balance_rose() -> None:
    w1 = week1(50_000)
    w2 = det("2026-01-05,50000\n", [w1], [_bet(M1, 1_000, 4_000)])
    assert tuple(w2) == weekly.WEEK_KEYS
    assert (w2["week_start"], w2["start_day"]) == (M2, M2)
    assert (w2["anchor_date"], w2["anchor_balance_yen"]) == (M1, 50_000)
    assert w2["start_balance_yen"] == 53_000
    assert (w2["cap_yen"], w2["basis"], w2["prev_cap_yen"], w2["daily_stop_yen"]) == (
        5_000,
        weekly.BASIS_HELD,
        5_000,
        750,
    )


def test_determine_lowered_when_balance_fell() -> None:
    w1 = week1(50_000)
    w2 = det("2026-01-05,50000\n", [w1], [_bet(M1, 1_000, 0), _skip(M1)])
    assert w2["start_balance_yen"] == 49_000
    assert (w2["cap_yen"], w2["basis"], w2["daily_stop_yen"]) == (4_900, weekly.BASIS_LOWERED, 735)


def test_determine_unsettled_counts_as_loss() -> None:
    w1 = week1(50_000)
    w2 = det("2026-01-05,50000\n", [w1], [_bet(M1, 1_000, None), _bet(day(6), 600, None)])
    assert w2["start_balance_yen"] == 48_400


def test_determine_new_input_resets_up_and_down() -> None:
    w1 = week1(50_000)
    rows = [_bet(M1, 1_000, 4_000), _bet(day(3), 1_000, None)]
    up = det("2026-01-05,50000\n2026-01-08,60000\n", [w1], rows)
    # 60,000 ＋ 木曜以降の損益（−1,000）。月曜の +3,000 はアンカーより前なので数えない
    assert (up["anchor_date"], up["anchor_balance_yen"], up["start_balance_yen"]) == (
        day(3),
        60_000,
        59_000,
    )
    assert (up["cap_yen"], up["basis"], up["prev_cap_yen"]) == (5_900, weekly.BASIS_INPUT, 5_000)
    down = det("2026-01-05,50000\n2026-01-12,20000\n", [w1], rows)  # 月曜の日付の行
    assert (down["anchor_date"], down["start_balance_yen"]) == (M2, 20_000)
    assert (down["cap_yen"], down["basis"]) == (2_000, weekly.BASIS_INPUT)


def test_determine_correction_of_same_anchor_date_is_new_input() -> None:
    w1 = week1(50_000)
    w2 = det("2026-01-05,50000\n2026-01-05,52000\n", [w1], [])
    assert (w2["anchor_date"], w2["anchor_balance_yen"], w2["basis"]) == (M1, 52_000, "input")
    assert w2["cap_yen"] == 5_200


def test_determine_anchor_older_than_prev_uses_prev() -> None:
    w1 = week1(50_000)
    # P のアンカー（1/5）の行を消し、より古い行だけが残った
    w2 = det("2026-01-01,90000\n", [w1], [_bet(M1, 1_000, 0)])
    assert (w2["anchor_date"], w2["anchor_balance_yen"]) == (M1, 50_000)
    assert (w2["start_balance_yen"], w2["basis"], w2["cap_yen"]) == (49_000, "lowered", 4_900)
    # 行が全部無くなっても P のアンカー
    w2b = det("", [w1], [_bet(M1, 1_000, 0)])
    assert w2b["anchor_date"] == M1 and w2b["basis"] == "lowered"


def test_determine_rows_after_monday_not_used() -> None:
    w1 = week1(50_000)
    w2 = det("2026-01-13,90000\n", [w1], [_bet(M2, 1_000, None)])
    # 火曜の日付の行と M2 以降の損益は使わない
    assert (w2["anchor_date"], w2["start_balance_yen"], w2["basis"]) == (M1, 50_000, "held")


def test_determine_negative_balance_is_zero() -> None:
    w1 = week1(1_000)
    w2 = det("", [w1], [_bet(M1, 5_000, None)])  # 実際には起きない額でも 0 で止める
    assert (w2["start_balance_yen"], w2["cap_yen"], w2["basis"]) == (0, 0, "lowered")


def test_determine_skipped_week_uses_latest_determined() -> None:
    w1 = week1(50_000)
    m3 = M2 + dt.timedelta(days=7)
    rows = [_bet(M1, 1_000, 0), _bet(M2, 700, 0)]  # 週 M2 は確定していない（行も来ない想定）
    w3 = det("", [w1], rows, m=m3)
    assert (w3["anchor_date"], w3["prev_cap_yen"]) == (M1, 5_000)
    assert w3["start_balance_yen"] == 48_300


def test_determine_midweek_first_week_anchor_carries() -> None:
    w1 = week1(50_000, start_day=day(2))
    assert (w1["start_day"], w1["anchor_date"]) == (day(2), day(2))
    w2 = det("2026-01-07,50000\n", [w1], [_bet(day(2), 1_000, 0), _bet(day(3), 900, None)])
    assert (w2["basis"], w2["start_balance_yen"], w2["cap_yen"]) == ("lowered", 48_100, 4_800)


def test_determine_order_and_arguments() -> None:
    w1 = week1(50_000)
    with pytest.raises(ValueError):
        det("", [w1], [], m=M1)  # 確定済みの週以前
    with pytest.raises(ValueError):
        det("", [], [])  # 最初の週は start_record
    with pytest.raises(ValueError):
        det("", [w1], [], m=day(8))  # 月曜でない
    with pytest.raises(ValueError):
        weekly.determine_week(M2, [], [w1], [], day(6), RULES, now(day(6)))  # 今日より後


def test_determine_lower_cap_never_above_prev_without_input() -> None:
    rng = random.Random(7)
    for _ in range(300):
        bal = rng.randrange(0, 300_000)
        w1 = week1(bal)
        pnl = rng.randrange(-bal, bal + 1) if bal else 0
        rows = [_bet(M1, 1_000, max(0, 1_000 + pnl))] if pnl >= -1_000 else [_bet(M1, -pnl, 0)]
        w2 = det(f"2026-01-05,{bal}\n", [w1], rows)
        assert w2["basis"] in (weekly.BASIS_HELD, weekly.BASIS_LOWERED)
        assert w2["cap_yen"] <= w1["cap_yen"]
        assert w2["cap_yen"] % 100 == 0
        assert w2["cap_yen"] == min(
            w1["cap_yen"], weekly.weekly_cap_yen(w2["start_balance_yen"], 100)
        )


def test_week_of() -> None:
    w1 = week1(50_000)
    w2 = det("", [w1], [])
    assert weekly.week_of([w1, w2], day(6)) is w1
    assert weekly.week_of([w1, w2], M2 + dt.timedelta(days=3)) is w2
    assert weekly.week_of([w1, w2], M2 + dt.timedelta(days=7)) is None
    assert weekly.record_start([]) is None


# ---------------------------------------------------------------- 損益


def test_pnl_and_spent() -> None:
    rows = [
        _bet(M1, 1_000, 4_000),
        _bet(M1, 600, 0, rno=2),
        _bet(day(1), 700, None),
        _skip(day(1)),
        _bet(M2, 500, 500),
    ]
    assert [weekly.row_pnl(r) for r in rows] == [3_000, -600, -700, 0, 0]
    assert weekly.pnl_between(rows, M1, M2) == 1_700
    assert weekly.pnl_between(rows, day(1), M2) == -700
    assert weekly.pnl_between(rows, M1, M1) == 0
    assert weekly.spent_between(rows, M1, M2) == 2_300
    assert weekly.spent_between(rows, M1, M2 + dt.timedelta(days=1)) == 2_800
    with pytest.raises(weekly.WeeklyDataError):
        weekly.row_pnl({"race_id": "x", "decision": "bet", "stake": -1, "date": M1})


def test_day_start_state() -> None:
    w1 = week1(50_000)
    rows = [_bet(M1, 1_000, 4_000), _bet(day(1), 900, None), _bet(day(-1), 500, None)]
    assert weekly.day_start_state(w1, rows, M1) == (50_000, 0)
    assert weekly.day_start_state(w1, rows, day(1)) == (53_000, 1_000)
    assert weekly.day_start_state(w1, rows, day(2)) == (52_100, 1_900)
    with pytest.raises(ValueError):
        weekly.day_start_state(w1, rows, M2)
    mid = week1(50_000, start_day=day(2))
    with pytest.raises(ValueError):
        weekly.day_start_state(mid, rows, day(1))  # 記録の開始より前


# ---------------------------------------------------------------- 日の再生（例）


def test_replay_columns_and_copied_fields() -> None:
    w = week1(100_000)
    main = [cand(M1, 1, boat=3), nocand(M1, 2)]
    out = replay(M1, main, w)
    assert [tuple(r) for r in out] == [weekly.ROW_COLUMNS] * 2
    a, b = out
    for c in ("race_id", "date", "jcd", "rno", "close_time", "decided_at"):
        assert a[c] == main[0][c]
    assert (a["main_decision"], a["main_skip_reason"], a["main_stake"]) == ("bet", None, 100)
    assert (a["candidate_boat"], a["p_final"], a["odds_at_bet"], a["ev"]) == (3, 0.27, 4.0, 1.08)
    assert (a["decision"], a["skip_reason"], a["boat"], a["stake"]) == ("bet", None, 3, 600)
    assert a["kelly_f"] == pytest.approx(0.25 * 0.08 / 3)
    assert (a["bankroll_yen"], a["week_start"], a["week_cap_yen"]) == (100_000, M1, 10_000)
    assert (a["week_spent_yen"], a["daily_loss_yen"]) == (0, 0)
    assert all(a[c] is None for c in weekly.SETTLEMENT_COLUMNS)
    assert a["processed_at"] == now(M1)
    assert (b["main_decision"], b["main_skip_reason"]) == ("skip", "no_qualifying_candidate")
    assert (b["decision"], b["skip_reason"], b["boat"], b["stake"]) == (
        "skip",
        weekly.SKIP_NO_CANDIDATE,
        None,
        0,
    )
    assert (b["candidate_boat"], b["p_final"], b["odds_at_bet"], b["ev"], b["kelly_f"]) == (
        None,
        None,
        None,
        None,
        None,
    )
    assert (b["bankroll_yen"], b["week_spent_yen"], b["daily_loss_yen"]) == (99_400, 600, 600)


def test_replay_candidates_from_main_rows() -> None:
    w = week1(100_000)
    main = [
        cand(M1, 1, boat=3),
        cand(M1, 2, boat=5, main=betting.SKIP_MONTHLY_BUDGET_EXHAUSTED),
        nocand(M1, 3),
        nocand(M1, 4, betting.SKIP_NO_VALID_RUNNERS),
        nocand(M1, 5, betting.SKIP_DAILY_STOP_LOSS),
        cand(M1, 6, boat=6, main=betting.SKIP_DAILY_STOP_LOSS),
        cand(M1, 7, boat=2, main=betting.SKIP_BELOW_MIN_UNIT),
    ]
    out = {r["rno"]: r for r in replay(M1, main, w)}
    # 閾値 1,500：600 × 3 で 1,800 になるまで買う
    assert [(out[n]["decision"], out[n]["boat"]) for n in (1, 2, 6)] == [
        ("bet", 3),
        ("bet", 5),
        ("bet", 6),
    ]
    assert out[2]["main_skip_reason"] == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED
    for n in (3, 4, 5):
        assert out[n]["skip_reason"] == weekly.SKIP_NO_CANDIDATE
    assert out[7]["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS


def test_replay_candidate_with_null_values_is_no_candidate() -> None:
    w = week1(100_000)
    r = cand(M1, 1)
    r["p_final"] = None
    r2 = cand(M1, 2)
    r2["odds_at_bet"] = float("nan")
    a, b = replay(M1, [r, r2], w)
    assert a["skip_reason"] == b["skip_reason"] == weekly.SKIP_NO_CANDIDATE
    assert a["candidate_boat"] is None and b["odds_at_bet"] is None


def test_replay_order_is_decided_at_then_race_id() -> None:
    w = week1(100_000)
    late = cand(M1, 1)
    late["decided_at"] = now_at(M1, 20, 0)
    early = cand(M1, 2)
    early["decided_at"] = now_at(M1, 10, 0)
    out = replay(M1, [late, early], w)
    assert [r["rno"] for r in out] == [2, 1]
    assert [r["bankroll_yen"] for r in out] == [100_000, 99_400]


def test_replay_stake_caps() -> None:
    w = week1(100_000)
    main = [
        cand(M1, 1, p=0.27, odds=4.0, boat=2),  # ケリー 666.6 → 600
        cand(M1, 2, p=0.202, odds=5.0, boat=3),  # ケリー 62 → 100 円未満
        cand(M1, 3, p=0.5, odds=4.0, boat=4),  # 1,000 円の上限
    ]
    out = replay(M1, main, w)
    assert [(r["decision"], r["stake"]) for r in out] == [("bet", 600), ("skip", 0), ("bet", 1000)]
    assert out[1]["skip_reason"] == betting.SKIP_BELOW_MIN_UNIT
    assert out[1]["kelly_f"] is not None
    w35 = week1(35_000)
    (r,) = replay(M1, [cand(M1, 1, p=0.5)], w35)
    assert r["stake"] == 700  # 資金の 2%


def test_replay_weekly_remaining_caps_stake_and_exhausts() -> None:
    w = week1(35_000)  # 週上限 3,500
    (r,) = replay(day(5), [cand(day(5), 1, p=0.5)], w, bankroll=32_400, spent=3_100)
    assert (r["decision"], r["stake"]) == ("bet", 400)
    (r,) = replay(day(6), [cand(day(6), 1, p=0.5)], w, bankroll=32_000, spent=3_450)
    assert (r["decision"], r["skip_reason"]) == ("skip", weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED)
    assert r["kelly_f"] is None


def test_replay_exhausted_checked_before_daily_stop() -> None:
    w = week1(100_000)  # 上限 10,000・閾値 1,500
    main = [cand(M1, n, p=0.5) for n in (1, 2, 3)]
    out = replay(M1, main, w, spent=8_000)
    assert [r["stake"] for r in out] == [1_000, 1_000, 0]
    assert out[2]["skip_reason"] == weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED  # 損失 2,000 ≥ 1,500 でも


def test_replay_daily_stop_at_threshold() -> None:
    w = week1(100_000)
    main = [cand(M1, n) for n in range(1, 6)]
    out = replay(M1, main, w)
    assert [r["stake"] for r in out] == [600, 600, 600, 0, 0]
    assert [r["daily_loss_yen"] for r in out] == [0, 600, 1_200, 1_800, 1_800]
    assert out[3]["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS


def test_replay_loss_exactly_at_threshold_stops() -> None:
    w = {**week1(100_000), "daily_stop_yen": 600}
    out = replay(M1, [cand(M1, 1), cand(M1, 2)], w)  # 1 件目 600 → 損失 600 ≥ 600
    assert [r["decision"] for r in out] == ["bet", "skip"]
    assert out[1]["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS


def test_replay_zero_cap_and_zero_bankroll() -> None:
    w = week1(0)
    (r,) = replay(M1, [cand(M1, 1)], w)
    assert r["skip_reason"] == weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED
    w = week1(100_000)
    (r,) = replay(M1, [cand(M1, 1)], w, bankroll=0)
    assert r["skip_reason"] == betting.SKIP_BELOW_MIN_UNIT


def test_replay_uses_week_rules() -> None:
    w = {**week1(100_000), "bet_cap_yen": 300, "kelly": 0.5}
    (r,) = replay(M1, [cand(M1, 1)], w)
    assert r["stake"] == 300


def test_replay_data_errors() -> None:
    w = week1(100_000)
    with pytest.raises(weekly.WeeklyDataError):
        replay(M1, [cand(day(1), 1)], w)  # 日付が違う
    bad = cand(M1, 1)
    bad["p_final"] = 1.5
    with pytest.raises(weekly.WeeklyDataError):
        replay(M1, [bad], w)
    bad = cand(M1, 1)
    bad["odds_at_bet"] = 0.5
    with pytest.raises(weekly.WeeklyDataError):
        replay(M1, [bad], w)
    with pytest.raises(ValueError):
        replay(M2, [], w)  # 週の外
    with pytest.raises(ValueError):
        replay(M1, [], week1(100_000, start_day=day(2)))  # 記録の開始より前


def test_replay_empty_day() -> None:
    assert replay(M1, [], week1(100_000)) == []


# ---------------------------------------------------------------- 日の再生（性質）


def _random_main_day(rng: random.Random, d: dt.date) -> list[dict]:
    rows = []
    for rno in range(1, rng.randrange(0, 13) + 1):
        k = rng.random()
        if k < 0.35:
            rows.append(nocand(d, rno, rng.choice(betting.SKIP_REASONS)))
            continue
        p = rng.choice([0.05, 0.12, 0.2, 0.27, 0.35, 0.5, 0.7])
        odds = rng.choice([1.0, 1.5, 2.0, 3.0, 4.0, 7.5, 12.0, 40.0])
        main = rng.choice(["bet", *betslog_candidate_reasons()])
        rows.append(cand(d, rno, p=p, odds=odds, boat=rng.randrange(1, 7), main=main))
    rng.shuffle(rows)
    return rows


def betslog_candidate_reasons() -> tuple[str, ...]:
    from boatev import betslog

    return betslog.CANDIDATE_SKIP_REASONS


def _simulate_week(rng: random.Random, balance: int) -> tuple[dict, list[list[dict]]]:
    w = week1(balance)
    rows: list[dict] = []
    days: list[list[dict]] = []
    for n in range(7):
        d = day(n)
        bankroll, spent = weekly.day_start_state(w, rows, d)
        out = replay(d, _random_main_day(rng, d), w, bankroll=bankroll, spent=spent)
        for r in out:  # ランダムに精算する（未精算も残す）
            if r["decision"] == "bet" and rng.random() < 0.6:
                r["payout_yen"] = rng.choice([0, 0, r["stake"], r["stake"] * 3])
        rows.extend(out)
        days.append(out)
    return w, days


@pytest.mark.parametrize("seed", range(40))
def test_replay_properties(seed: int) -> None:
    rng = random.Random(seed)
    balance = rng.choice([0, 5_000, 20_000, 35_000, 50_000, 100_000, 250_000, 1_000_000])
    w, days = _simulate_week(rng, balance)
    cap, stop = w["cap_yen"], w["daily_stop_yen"]
    all_rows = [r for d in days for r in d]
    assert sum(r["stake"] for r in all_rows) <= cap  # 週の stake の和 ≤ 上限
    for out in days:
        loss = 0
        stopped = False
        for r in out:
            assert r["daily_loss_yen"] == loss
            if stopped:
                assert r["decision"] == "skip"  # 閾値以上になった後は買いが無い
            if r["decision"] == "bet":
                s = r["stake"]
                assert s % 100 == 0 and 100 <= s <= 1_000
                assert Decimal(s) <= Decimal(r["bankroll_yen"]) * Decimal("0.02")
                assert s <= cap - r["week_spent_yen"]
                assert r["boat"] == r["candidate_boat"]
                assert r["skip_reason"] is None
                loss += s
            else:
                assert r["stake"] == 0 and r["boat"] is None
                assert r["skip_reason"] in weekly.WEEKLY_SKIP_REASONS
            if r["candidate_boat"] is None:
                assert r["skip_reason"] == weekly.SKIP_NO_CANDIDATE
            if loss >= stop:
                stopped = True
    # 本判定の 1 行につき 1 行、race_id は重ならない
    assert len({r["race_id"] for r in all_rows}) == len(all_rows)


@pytest.mark.parametrize("seed", range(10))
def test_replay_deterministic(seed: int) -> None:
    rng = random.Random(seed)
    d = day(rng.randrange(7))
    main = _random_main_day(rng, d)
    w = week1(rng.choice([35_000, 100_000]))
    a = replay(d, main, w, bankroll=w["start_balance_yen"], spent=0)
    b = replay(d, list(reversed(main)), w, bankroll=w["start_balance_yen"], spent=0)
    assert a == b


def test_replay_does_not_modify_inputs() -> None:
    w = week1(100_000)
    main = [cand(M1, 1), nocand(M1, 2)]
    snap_main = [dict(r) for r in main]
    snap_w = dict(w)
    replay(M1, main, w)
    assert main == snap_main and w == snap_w


def test_replay_matches_compute_stake_yen() -> None:
    rng = random.Random(3)
    rules = weekly.week_rules(week1(100_000))
    for _ in range(200):
        bankroll = rng.randrange(1_000, 500_000)
        w = week1(bankroll)
        p = rng.uniform(0.05, 0.9)
        odds = rng.uniform(1.1, 30.0)
        (r,) = replay(M1, [cand(M1, 1, p=p, odds=odds)], w)
        want, _ = betting.compute_stake_yen(p, odds, bankroll, rules)
        want = min(want, w["cap_yen"])
        if want >= 100:
            assert (r["decision"], r["stake"]) == ("bet", want)
        elif w["cap_yen"] < 100:
            assert r["skip_reason"] == weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED
        else:
            assert r["skip_reason"] == betting.SKIP_BELOW_MIN_UNIT
