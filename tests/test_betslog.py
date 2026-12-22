"""boatev.betslog（W3：bets_log・odds_t5 の保存と、bets_log からの予算の状態）のテスト。

ネットワークに出ない。データは tmp_path の中だけ。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import random
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from today_helpers import log_row, now_at

from boatev import betslog, betting, pageparse, today
from boatev.betslog import BetsLogError, budget_state, month_status, upsert_decision, write_day
from boatev.betting import BettingRules, BudgetState

D = dt.date(2026, 1, 15)
RULES = BettingRules()

SPEC_COLUMNS = (
    "race_id",
    "boat",
    "p_model",
    "p_final",
    "odds_at_bet",
    "ev",
    "stake",
    "placed",
    "finish",
    "payout_yen",
)


def t5_row(date: dt.date, jcd: str, rno: int, boat: int, odds: float) -> dict:
    return {
        "race_id": f"{date:%Y%m%d}{jcd}{rno:02d}",
        "boat": boat,
        "snapshot": "T-5",
        "odds": odds,
        "fetched_at": now_at(date, 10, 25),
    }


def files_in(d: Path) -> list[str]:
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


# ---------------------------------------------------------------- 保存


def test_paths_are_under_today_dir(tmp_path):
    data = tmp_path / "data"
    base = today.today_dir(data)
    assert betslog.day_path(data, "bets_log", D) == base / "bets_log" / "20260115.parquet"
    assert betslog.day_path(data, "odds_t5", D) == base / "odds_t5" / "20260115.parquet"
    assert betslog.lock_path(data) == base / ".locks" / "bets_log.lock"


def test_write_read_roundtrip_and_schema(tmp_path):
    data = tmp_path / "data"
    schema = betslog.SCHEMAS["bets_log"]
    for c in SPEC_COLUMNS:
        assert c in schema.names
    assert schema.field("date").type == "date32[day]"
    assert schema.field("close_time").type == "time32[ms]"
    for c in ("decided_at", "placed_at", "settled_at"):
        assert schema.field(c).type == pageparse.FETCHED_AT_TYPE
    for c in ("stake", "bankroll_yen", "placed_stake_yen", "payout_yen", "placed_payout_yen"):
        assert schema.field(c).type == "int64"
    for c in ("rno", "boat", "finish"):
        assert schema.field(c).type == "int32"
    assert betslog.SCHEMAS["odds_t5"].equals(pageparse.SCHEMAS["odds_win"])

    settled = log_row(
        D,
        "04",
        3,
        boat=2,
        stake=200,
        placed=True,
        placed_stake_yen=300,
        placed_at=now_at(D, 11, 5),
        status=None,
        race_canceled=False,
        finish=1,
        win_payout_per100=350,
        result="hit",
        payout_yen=700,
        placed_payout_yen=1050,
        final_odds=3.4,
        settled_at=now_at(D + dt.timedelta(days=1), 9),
    )
    rows = [log_row(D, "20", 1, decision="skip"), settled, log_row(D, "04", 1)]
    path = write_day(data, "bets_log", D, rows)
    assert path == betslog.day_path(data, "bets_log", D)
    assert pq.read_schema(path).remove_metadata().equals(schema)
    back = betslog.read_day(data, "bets_log", D)
    assert [r["race_id"] for r in back] == sorted(r["race_id"] for r in rows)
    assert back == sorted(rows, key=lambda r: r["race_id"])
    assert json.loads(back[0]["rules_json"]) == dataclasses.asdict(RULES)

    t5 = [t5_row(D, "04", 1, b, 1.5 + b) for b in (3, 1, 2)]
    t5_path = write_day(data, "odds_t5", D, t5)
    assert pq.read_schema(t5_path).remove_metadata().equals(pageparse.SCHEMAS["odds_win"])
    assert [r["boat"] for r in betslog.read_day(data, "odds_t5", D)] == [1, 2, 3]

    other = D + dt.timedelta(days=1)
    write_day(data, "bets_log", other, [log_row(other, "04", 1)])
    assert betslog.list_days(data, "bets_log") == [D, other]
    assert [r["date"] for r in betslog.read_all(data, "bets_log")] == [D, D, D, other]
    assert betslog.read_day(data, "bets_log", D - dt.timedelta(days=1)) == []
    assert betslog.read_all(tmp_path / "nothing", "bets_log") == []


def test_write_rejects_duplicate_keys(tmp_path):
    data = tmp_path / "data"
    with pytest.raises(BetsLogError, match="重複"):
        write_day(data, "bets_log", D, [log_row(D, "04", 1), log_row(D, "04", 1, stake=200)])
    with pytest.raises(BetsLogError, match="重複"):
        write_day(data, "odds_t5", D, [t5_row(D, "04", 1, 1, 2.0), t5_row(D, "04", 1, 1, 3.0)])
    # 同じレースの別の艇は重複でない
    write_day(data, "odds_t5", D, [t5_row(D, "04", 1, 1, 2.0), t5_row(D, "04", 1, 2, 3.0)])

    other = D + dt.timedelta(days=1)
    bad_cases = [
        [log_row(other, "04", 1)],  # race_id・date が別の日
        [{**log_row(D, "04", 1), "date": other}],  # date 列だけ別の日
        [log_row(D, "04", 1, race_id="2026011504")],  # race_id の形
        [log_row(D, "04", 1, decision="maybe")],
        [{**log_row(D, "04", 1), "extra": 1}],
        [log_row(D, "04", 1, stake="100")],  # スキーマで表にできない
        [log_row(D, "04", 1, stake=100.0)],  # 円の列に float（pyarrow は黙って切り捨てる）
        [log_row(D, "04", 1, boat=True)],
    ]
    for rows in bad_cases:
        with pytest.raises(BetsLogError):
            write_day(data, "bets_log", D, rows)
    with pytest.raises(BetsLogError, match="T-5"):
        write_day(data, "odds_t5", D, [{**t5_row(D, "04", 1, 1, 2.0), "snapshot": "final"}])
    with pytest.raises(BetsLogError):
        write_day(data, "odds_t5", D, [t5_row(other, "04", 1, 1, 2.0)])
    assert files_in(betslog.table_dir(data, "bets_log")) == []


def test_write_is_atomic_on_failure(tmp_path, monkeypatch):
    data = tmp_path / "data"
    first = [log_row(D, "04", 1)]
    path = write_day(data, "bets_log", D, first)
    before = path.read_bytes()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(betslog.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        write_day(data, "bets_log", D, [*first, log_row(D, "04", 2)])
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert files_in(path.parent) == [path.name]  # 一時ファイルは残らない

    with pytest.raises(BetsLogError):
        write_day(data, "bets_log", D, [log_row(D, "04", 2, stake=1.5)])
    assert path.read_bytes() == before
    assert files_in(path.parent) == [path.name]


def test_write_fsyncs_temp_before_replace(tmp_path, monkeypatch):
    data = tmp_path / "data"
    dest = betslog.day_path(data, "bets_log", D)
    real_fsync, real_replace = betslog.os.fsync, betslog.os.replace
    calls: list[tuple] = []

    def spy_fsync(fd):
        st = betslog.os.fstat(fd)
        calls.append(("fsync", st.st_size, st.st_ino))
        real_fsync(fd)

    def spy_replace(src, dst):
        st = betslog.os.stat(src)
        calls.append(("replace", Path(src), Path(dst), st.st_size, st.st_ino))
        real_replace(src, dst)

    monkeypatch.setattr(betslog.os, "fsync", spy_fsync)
    monkeypatch.setattr(betslog.os, "replace", spy_replace)
    write_day(data, "bets_log", D, [log_row(D, "04", 1)])

    assert [c[0] for c in calls] == ["fsync", "replace"]
    _, size, ino = calls[0]
    _, src, dst, src_size, src_ino = calls[1]
    assert dst == dest
    assert src.parent == dest.parent and src != dest  # 同じディレクトリの一時ファイル
    assert size == src_size > 0  # fsync したのは置き換える一時ファイル（書き終えた後）
    assert ino == src_ino
    assert src_size == dest.stat().st_size
    assert files_in(dest.parent) == [dest.name]


def test_write_rejects_rows_budget_state_would_reject(tmp_path):
    data = tmp_path / "data"
    bad = {
        "買いで stake 0": log_row(D, "04", 1, stake=0),
        "買いで stake 負": log_row(D, "04", 1, stake=-100),
        "買いで stake null": log_row(D, "04", 1, stake=None),
        "買いで boat null": log_row(D, "04", 1, boat=None),
        "買いで boat 7": log_row(D, "04", 1, boat=7),
        "見送りで stake": log_row(D, "04", 1, decision="skip") | {"stake": 100},
        "見送りで stake null": log_row(D, "04", 1, decision="skip") | {"stake": None},
        "見送りで boat": log_row(D, "04", 1, decision="skip") | {"boat": 1},
        "jcd が race_id と違う": log_row(D, "04", 1) | {"jcd": "05"},
        "rno が race_id と違う": log_row(D, "04", 1) | {"rno": 2},
        "placed_stake_yen 負": log_row(D, "04", 1, placed=True, placed_stake_yen=-100),
        "payout_yen 負": log_row(D, "04", 1, result="lose", payout_yen=-1),
        "placed_payout_yen 負": log_row(D, "04", 1, placed_payout_yen=-1),
    }
    for name, row in bad.items():
        with pytest.raises(BetsLogError):
            write_day(data, "bets_log", D, [row])
            pytest.fail(f"受け付けた: {name}")
    assert files_in(betslog.table_dir(data, "bets_log")) == []
    # 入口で止めないと、読む側（budget_state）がその月ごと読めなくなる形
    for name in ("買いで stake 0", "買いで stake 負", "見送りで stake"):
        with pytest.raises(BetsLogError):
            budget_state([bad[name]], RULES, D)

    # 買いの stake は unit_yen に関係なく 1 以上ならよい（ルールは判定時に掛かる）
    write_day(data, "bets_log", D, [log_row(D, "04", 1, stake=50)])
    assert betslog.read_day(data, "bets_log", D)[0]["stake"] == 50


def test_log_lock_is_exclusive(tmp_path):
    data = tmp_path / "data"
    with betslog.log_lock(data) as p:
        assert p == betslog.lock_path(data)
        with pytest.raises(BetsLogError, match="別の boatev today"), betslog.log_lock(data):
            pass
    with betslog.log_lock(data):
        pass


def test_upsert_replaces_unplaced_and_rejects_placed():
    a = log_row(D, "04", 1)
    b = log_row(D, "04", 2, placed=False, placed_stake_yen=0)
    c = log_row(D, "04", 3, placed=True, placed_stake_yen=100)
    rows = [a, b, c]

    new_a = log_row(D, "04", 1, decision="skip")
    out = upsert_decision(rows, new_a)
    assert [r["race_id"] for r in out] == [a["race_id"], b["race_id"], c["race_id"]]
    assert out[0]["decision"] == "skip"
    assert rows[0]["decision"] == "bet"  # 入力は変えない

    out = upsert_decision(rows, log_row(D, "04", 2, stake=300))  # placed=False は置き換える
    assert out[1]["stake"] == 300

    out = upsert_decision(rows, log_row(D, "04", 4))
    assert len(out) == 4 and out[-1]["race_id"].endswith("0404")

    with pytest.raises(BetsLogError, match="投票済み"):
        upsert_decision(rows, log_row(D, "04", 3, decision="skip"))


# ---------------------------------------------------------------- 予算の状態


def _payout(stake: int, outcome: str | None, per100: int) -> int | None:
    if outcome is None:
        return None
    return {"hit": stake * per100 // 100, "lose": 0, "refund": stake}[outcome]


def _row_from_decision(
    date: dt.date, jcd: str, rno: int, dec: betting.BetDecision, at: dt.datetime, rules
) -> dict:
    if dec.should_bet:
        return log_row(
            date,
            jcd,
            rno,
            boat=dec.boat,
            stake=dec.stake_yen,
            decided_at=at,
            rules=rules,
            p_final=dec.p_star,
            odds_at_bet=dec.odds,
            ev=dec.ev,
            kelly_f=dec.kelly_f,
        )
    return log_row(
        date, jcd, rno, decision="skip", decided_at=at, rules=rules, skip_reason=dec.reason
    )


def run_sequence(rules, races):
    """races の各 (date, p, odds, outcome, per100) を逐次 decide → apply → settle し、
    判定ごとに bets_log の行を作る。判定の前に毎回 budget_state（記録からの再生）が
    逐次の状態（advance_date 済み）と一致することを確かめ、再生した状態で判定する。
    """
    state = BudgetState.initial(rules)
    rows: list[dict] = []
    boats = [1, 2, 3, 4, 5, 6]
    for i, (date, p, odds, outcome, per100) in enumerate(races):
        replay = budget_state(rows, rules, date)
        assert replay == betting.advance_date(state, date, rules), i
        dec = betting.decide_bet(boats, p, odds, rules=rules, state=replay, race_date=date)
        state = betting.apply_bet(state, date, dec, rules)
        at = now_at(date, 9) + dt.timedelta(minutes=i)
        row = _row_from_decision(date, f"{i % 24 + 1:02d}", i // 24 % 12 + 1, dec, at, rules)
        if dec.should_bet:
            pay = _payout(dec.stake_yen, outcome, per100)
            row["payout_yen"] = pay
            row["result"] = outcome
            state = betting.settle_bet(state, date, dec.stake_yen, pay or 0, rules)
        rows.append(row)
    return state, rows


STRONG = ([0.5, 0.1, 0.1, 0.1, 0.1, 0.1], [3.0, 8.0, 8.0, 8.0, 8.0, 8.0])
WEAK = ([0.2, 0.2, 0.2, 0.2, 0.1, 0.1], [4.0, 4.0, 4.0, 4.0, 8.0, 8.0])


def test_budget_state_matches_sequential_transitions():
    d1, d2 = dt.date(2026, 1, 5), dt.date(2026, 1, 6)
    races = [
        (d1, *STRONG, "hit", 300),
        (d1, *WEAK, None, 0),  # 見送り
        (d1, *STRONG, "lose", 0),
        (d1, *STRONG, "refund", 0),
        (d2, *STRONG, "lose", 0),
        (d2, *STRONG, None, 0),  # 未精算
        (d2, *STRONG, "hit", 280),
    ]
    state, rows = run_sequence(RULES, races)
    assert [r["decision"] for r in rows] == ["bet", "skip", "bet", "bet", "bet", "bet", "bet"]
    assert budget_state(rows, RULES, d2) == state
    d3 = dt.date(2026, 1, 7)
    assert budget_state(rows, RULES, d3) == betting.advance_date(state, d3, RULES)
    # 行の並びに依らない（(date, decided_at) の順に並べ直す）
    assert budget_state(list(reversed(rows)), RULES, d2) == state
    # exclude_race_id の行は数えない
    last = rows[-1]
    without = budget_state(rows, RULES, d2, exclude_race_id=last["race_id"])
    assert without == budget_state(rows[:-1], RULES, d2)


def test_budget_state_counts_unsettled_as_loss():
    rows = [log_row(D, "04", 1, stake=500), log_row(D, "04", 2, stake=500)]
    st = budget_state(rows, RULES, D)
    assert st.daily_pnl_yen == -1000
    assert st.monthly_spent_yen == 1000
    assert betting.is_daily_stopped(st, RULES)
    dec = betting.decide_bet([1, 2, 3, 4, 5, 6], *STRONG, rules=RULES, state=st, race_date=D)
    assert dec.reason == betting.SKIP_DAILY_STOP_LOSS

    # 精算で払戻が入れば損益に入り、止まらない
    settled = [
        {**rows[0], "result": "hit", "payout_yen": 1500},
        {**rows[1], "result": "lose", "payout_yen": 0},
    ]
    st2 = budget_state(settled, RULES, D)
    assert st2.daily_pnl_yen == 500
    assert not betting.is_daily_stopped(st2, RULES)

    # 別の日には当日の損益と停止が戻る（月の累計は残る）
    nxt = D + dt.timedelta(days=1)
    st3 = budget_state(rows, RULES, nxt)
    assert st3.daily_pnl_yen == 0 and not betting.is_daily_stopped(st3, RULES)
    assert st3.monthly_spent_yen == 1000
    assert st3.bankroll_yen == RULES.effective_monthly_yen - 1000


def test_budget_state_rejects_rows_after_today():
    rows = [log_row(D + dt.timedelta(days=1), "04", 1)]
    with pytest.raises(BetsLogError, match="より後"):
        budget_state(rows, RULES, D)
    with pytest.raises(BetsLogError, match="より後"):
        month_status(rows, RULES, D)


def test_budget_state_actual_purchase_guard():
    rows = [
        log_row(D - dt.timedelta(days=1), "04", 1, stake=100, placed=True, placed_stake_yen=900),
        log_row(D, "04", 2, stake=200, placed=True, placed_stake_yen=600),
    ]
    st = budget_state(rows, RULES, D)
    assert st.monthly_spent_yen == 1500  # 推奨累計 300 より実購入累計が多い
    assert betting.remaining_monthly_yen(st, RULES) == 8500

    under = [log_row(D, "04", 2, stake=500, placed=True, placed_stake_yen=200)]
    assert budget_state(under, RULES, D).monthly_spent_yen == 500

    # placed=False（買わなかった）の額は数えない
    not_placed = [log_row(D, "04", 2, stake=500, placed=False, placed_stake_yen=0)]
    assert budget_state(not_placed, RULES, D).monthly_spent_yen == 500

    # 月 1 万円の枠を超えて買っていれば、次の判定は予算切れで見送り
    over = [log_row(D, "04", 3, stake=100, placed=True, placed_stake_yen=10_000)]
    st_over = budget_state(over, RULES, D)
    dec = betting.decide_bet([1, 2, 3, 4, 5, 6], *STRONG, rules=RULES, state=st_over, race_date=D)
    assert dec.reason == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED


def test_budget_state_survives_config_change():
    d1, d2, d3 = dt.date(2026, 1, 5), dt.date(2026, 1, 6), dt.date(2026, 1, 7)
    rows = [
        log_row(d1, "04", 1, stake=1000, result="hit", payout_yen=6000),
        log_row(d1, "04", 2, stake=1000, result="hit", payout_yen=2000),
        log_row(d1, "04", 3, stake=1000, result="refund", payout_yen=1000),
        log_row(d2, "04", 1, stake=1000),  # 未精算
    ]
    new = BettingRules(bet_cap_yen=500, monthly_yen=5000, unit_yen=200)

    st2 = budget_state(rows, new, d2)  # 例外にならない
    assert st2.monthly_spent_yen == 4000
    assert st2.daily_pnl_yen == -1000
    ms = month_status(rows, new, d2)
    assert ms.recommended_yen == 4000
    assert ms.today_pnl_yen == -1000
    assert ms.monthly_budget_yen == 5000

    st3 = budget_state(rows, new, d3)
    assert st3.bankroll_yen == 5000 + 6000 - 1000
    assert st3.daily_pnl_yen == 0
    dec = betting.decide_bet([1, 2, 3, 4, 5, 6], *STRONG, rules=new, state=st3, race_date=d3)
    assert dec.should_bet
    assert dec.stake_yen == 200  # 新しいルール（200 円単位、資金の 2% = 200）
    after = betting.apply_bet(st3, d3, dec, new)
    assert after.monthly_spent_yen == 4200


def test_budget_state_resets_bankroll_monthly():
    dec_day = dt.date(2025, 12, 20)
    prev = [log_row(dec_day, "04", r, stake=1000, result="lose", payout_yen=0) for r in (1, 2, 3)]
    prev += [
        log_row(dec_day + dt.timedelta(days=1), "04", r, stake=1000, result="lose", payout_yen=0)
        for r in (1, 2)
    ]
    prev.append(
        log_row(dec_day + dt.timedelta(days=2), "04", 1, stake=100, result="lose", payout_yen=0)
    )
    assert sum(r["stake"] for r in prev) == 5100

    st = budget_state(prev, RULES, D)
    assert st == BudgetState(bankroll_yen=RULES.effective_monthly_yen, current_date=D)
    dec = betting.decide_bet([1, 2, 3, 4, 5, 6], *STRONG, rules=RULES, state=st, race_date=D)
    assert dec.should_bet and dec.reason != betting.SKIP_BELOW_MIN_UNIT
    assert dec.stake_yen == 200
    # 持ち越していれば（資金 4,900 円）1 点上限が 100 円を割って見送りになる
    carried = dataclasses.replace(st, bankroll_yen=4900)
    dec2 = betting.decide_bet([1, 2, 3, 4, 5, 6], *STRONG, rules=RULES, state=carried, race_date=D)
    assert dec2.reason == betting.SKIP_BELOW_MIN_UNIT


def test_budget_state_ignores_previous_month_unsettled():
    prev = [
        log_row(dt.date(2025, 12, 31), "04", 1, stake=1000),
        log_row(dt.date(2025, 12, 31), "04", 2, stake=500, result="lose", payout_yen=0),
        log_row(dt.date(2025, 12, 30), "04", 1, decision="skip"),
    ]
    st = budget_state(prev, RULES, D)
    assert st == BudgetState(bankroll_yen=RULES.effective_monthly_yen, current_date=D)
    ms = month_status(prev, RULES, D)
    assert ms.recommended_yen == 0
    assert ms.today_pnl_yen == 0
    assert ms.remaining_yen == RULES.effective_monthly_yen
    assert ms.previous_unsettled_bets == 1


def test_budget_state_equals_sequential_decisions_property():
    rng = random.Random(20261214)
    for trial in range(5):
        days = sorted(dt.date(2026, 3, rng.randint(1, 31)) for _ in range(rng.randint(30, 80)))
        races = []
        for day in days:
            w = [rng.random() + 0.05 for _ in range(6)]
            p = [x / sum(w) for x in w]
            odds = []
            for x in p:
                if rng.random() < 0.08:
                    odds.append(None)  # 欠場
                else:
                    odds.append(round(min(60.0, max(1.0, (1 / x) * rng.uniform(0.7, 1.6))), 1))
            outcome = rng.choice(["hit", "lose", "lose", "refund", None])
            races.append((day, p, odds, outcome, rng.randint(110, 2000)))
        state, rows = run_sequence(RULES, races)
        assert budget_state(rows, RULES, days[-1]) == state, trial
        assert any(r["decision"] == "bet" for r in rows), trial
        assert any(r["decision"] == "skip" for r in rows), trial


def test_month_status_numbers():
    d10, d12 = dt.date(2026, 1, 10), dt.date(2026, 1, 12)
    rows = [
        log_row(
            d10,
            "04",
            1,
            stake=500,
            placed=True,
            placed_stake_yen=500,
            result="hit",
            payout_yen=1500,
        ),
        log_row(
            d10, "04", 2, stake=300, placed=False, placed_stake_yen=0, result="lose", payout_yen=0
        ),
        log_row(d10, "04", 3, decision="skip"),
        log_row(d12, "04", 1, stake=200),  # 未記録・未精算
        log_row(
            d12, "04", 2, stake=100, placed=True, placed_stake_yen=200, result="lose", payout_yen=0
        ),
        log_row(d12, "04", 3, decision="skip", placed=False, placed_stake_yen=0),
        log_row(d12, "04", 4, decision="skip"),
        log_row(dt.date(2025, 12, 28), "20", 1, stake=400),  # 前月の未精算
    ]
    ms = month_status(rows, RULES, d12)
    assert ms == betslog.MonthStatus(
        today=d12,
        monthly_budget_yen=10_000,
        recommended_yen=1100,
        placed_yen=700,
        unrecorded_bets=1,
        remaining_yen=8900,
        bankroll_yen=10_000 + 1000 - 300 - 200 - 100,
        today_pnl_yen=-300,
        today_unsettled_bets=1,
        daily_stopped=False,
        today_bets=2,
        today_skips=2,
        previous_unsettled_bets=1,
        past_unsettled_bets=0,  # d10 の買いは精算済み（d12 の未精算は当日の分）
        past_unsettled_dates=(),
    )
    empty = month_status([], RULES, d12)
    assert (empty.recommended_yen, empty.placed_yen, empty.remaining_yen) == (0, 0, 10_000)


# ---------------------------------------------------------------- 精算と日次の集計（W5）


def outcome_tables(date: dt.date, spec: dict[tuple[str, int], dict]):
    """(jcd, rno) → {"canceled", "results": {艇: (finish, status)}, "win": {艇: 払戻}} から
    parse の races・results・payouts の表を作る。"""
    import pyarrow as pa

    from boatev import parse

    races, results, payouts = [], [], []
    for (jcd, rno), s in spec.items():
        rid = f"{date:%Y%m%d}{jcd}{rno:02d}"
        races.append({"race_id": rid, "canceled": s.get("canceled", False)})
        for b, (fin, st) in s.get("results", {}).items():
            results.append({"race_id": rid, "boat": b, "finish": fin, "status": st})
        for b, pay in s.get("win", {}).items():
            payouts.append({"race_id": rid, "bet_type": "win", "combo": str(b), "payout_yen": pay})
        # 単勝以外の払戻は読まない
        payouts.append({"race_id": rid, "bet_type": "exacta", "combo": "1-2", "payout_yen": 990})

    def table(name, rows):
        schema = parse.SCHEMAS[name]
        return pa.Table.from_pylist([{c: r.get(c) for c in schema.names} for r in rows], schema)

    return table("races", races), table("results", results), table("payouts", payouts)


def six(winner_boats=(1,), **status) -> dict[int, tuple]:
    """6 艇の結果。winner_boats が 1 着（同着は複数）、status で艇ごとに K/F/L/S を入れる。"""
    out: dict[int, tuple] = {}
    place = len(winner_boats) + 1
    for b in range(1, 7):
        st = status.get(f"b{b}")
        if st is not None:
            out[b] = (None, st)
        elif b in winner_boats:
            out[b] = (1, None)
        else:
            out[b] = (place, None)
            place += 1
    return out


def test_settle_rows_uses_resolve_win_payout(tmp_path):
    from boatev import backtest

    # (jcd, rno) → (買った艇, 成績, 期待する result)
    cases = {
        ("04", 1): (2, {"results": six((2,)), "win": {2: 350}}, "hit"),
        ("04", 2): (3, {"results": six((1,)), "win": {1: 150}}, "lose"),
        ("04", 3): (2, {"results": six((1, 2)), "win": {1: 210, 2: 180}}, "hit"),  # 同着
        ("04", 4): (1, {"results": six((1, 2)), "win": {1: 210, 2: 180}}, "hit"),  # 同着
        ("04", 5): (4, {"results": six((1,), b4="K"), "win": {1: 150}}, "refund"),
        ("04", 6): (4, {"results": six((1,), b4="F"), "win": {1: 150}}, "refund"),
        ("04", 7): (4, {"results": six((1,), b4="L"), "win": {1: 150}}, "refund"),
        ("04", 8): (4, {"results": six((1,), b4="S"), "win": {1: 150}}, "lose"),
        ("04", 9): (1, {"canceled": True}, "refund"),  # 中止（成績なし）
        ("04", 10): (1, {"canceled": True, "results": six((1,)), "win": {1: 150}}, "refund"),
    }
    spec = {k: v[1] for k, v in cases.items()}
    outcomes = betslog.race_outcomes(*outcome_tables(D, spec))
    settled_at = now_at(D + dt.timedelta(days=1), 9)
    for placed, placed_yen in ((True, 300), (False, 0), (None, None)):
        rows = [
            log_row(
                D,
                jcd,
                rno,
                boat=boat,
                stake=200,
                placed=placed,
                placed_stake_yen=placed_yen,
                placed_at=None if placed is None else now_at(D, 12),
            )
            for (jcd, rno), (boat, _, _) in cases.items()
        ]
        rows.append(log_row(D, "20", 1, decision="skip"))
        before = [dict(r) for r in rows]
        out = betslog.settle_rows(rows, outcomes, {}, settled_at)
        assert rows == before  # 入力は変えない
        by_id = {r["race_id"]: r for r in out}
        for (jcd, rno), (boat, s, want) in cases.items():
            r = by_id[f"{D:%Y%m%d}{jcd}{rno:02d}"]
            o = outcomes[r["race_id"]]
            status = o.results.get(boat, (None, None))[1]

            def resolve(yen, o=o, boat=boat, status=status):
                return backtest.resolve_win_payout_yen(
                    yen,
                    boat,
                    win_payouts_by_boat=o.win_payouts,
                    race_canceled=o.canceled,
                    boat_status=status,
                )

            pay, hit, refund = resolve(200)
            assert r["result"] == want, (jcd, rno)
            assert (want == "hit", want == "refund") == (hit, refund)
            assert r["payout_yen"] == pay, (jcd, rno)
            if placed is True:
                assert r["placed_payout_yen"] == resolve(300)[0], (jcd, rno)
            elif placed is False:
                assert r["placed_payout_yen"] == 0
            else:
                assert r["placed_payout_yen"] is None
            assert r["status"] == status
            assert r["race_canceled"] is bool(s.get("canceled", False))
            assert r["settled_at"] == settled_at and r["unsettled_reason"] is None
            if want == "hit":
                # --record の払戻の計算（_placed_payout）は行の win_payout_per100 だけを見る
                assert r["win_payout_per100"] == s["win"][boat]
                assert r["finish"] == 1
        # 具体値（手計算）：的中 350 円 × 2、同着 180・210、返還は賭け金、S は外れ
        assert by_id["2026011504" + "01"]["payout_yen"] == 700
        assert by_id["2026011504" + "03"]["payout_yen"] == 360
        assert by_id["2026011504" + "04"]["payout_yen"] == 420
        assert by_id["2026011504" + "05"]["payout_yen"] == 200
        assert by_id["2026011504" + "08"]["payout_yen"] == 0
        assert by_id["2026011520" + "01"] == before[-1]  # 見送りは変えない
        # 精算した行はスキーマと write_day の検査に通り、読み戻しても同じ
        write_day(tmp_path, "bets_log", D, out)
        back = {r["race_id"]: r for r in betslog.read_day(tmp_path, "bets_log", D)}
        assert back == by_id


def test_settle_rows_tokubarai_pays_70_for_every_boat():
    spec = {
        # 単勝特払い：4 号艇 1 着、2 号艇 S、5 号艇 K
        ("04", 1): {"results": six((4,), b2="S", b5="K"), "win": {4: 70}},
        ("04", 2): {"canceled": True},  # 中止
    }
    outcomes = betslog.race_outcomes(*outcome_tables(D, spec))
    settled_at = now_at(D + dt.timedelta(days=1), 9)
    # (jcd, rno, 艇) → (result, per100)
    cases = {
        ("04", 1, 4): ("hit", 70),
        ("04", 1, 1): ("lose", 70),
        ("04", 1, 2): ("lose", 70),  # S は外れ
        ("04", 1, 5): ("refund", 70),  # K は返還
        ("04", 2, 1): ("refund", None),
    }
    for placed, placed_yen in ((True, 500), (False, 0), (None, None)):
        rows = [
            log_row(
                D,
                jcd,
                rno,
                boat=boat,
                stake=300,
                placed=placed,
                placed_stake_yen=placed_yen,
                placed_at=None if placed is None else now_at(D, 12),
            )
            for (jcd, rno, boat) in cases
        ]
        out = betslog.settle_rows(rows, outcomes, {}, settled_at)
        assert betslog.settle_rows(rows, outcomes, {}, settled_at) == out  # 冪等
        for r, ((jcd, rno, boat), (want, per100)) in zip(out, cases.items(), strict=True):
            key = (jcd, rno, boat)
            assert r["result"] == want, key
            assert r["unsettled_reason"] is None, key
            assert r["win_payout_per100"] == per100, key
            if want == "refund":
                assert r["payout_yen"] == 300, key
                want_placed = 500
            else:
                # 特払いのレースは 1 着艇も他艇（S を含む）も 70 円/100（result は hit / lose）
                assert r["payout_yen"] == 210, key
                want_placed = 350
            if placed is True:
                assert r["placed_payout_yen"] == want_placed, key
            elif placed is False:
                assert r["placed_payout_yen"] == 0, key
            else:
                assert r["placed_payout_yen"] is None, key


def test_settle_rows_unsettled_reasons_and_rerun():
    spec = {
        ("04", 1): {"results": {b: (None, None) for b in range(1, 7)}},  # 1 着なし（不成立など）
        ("04", 2): {"results": {b: (b, None) for b in range(1, 6)}, "win": {1: 150}},  # 6 の行なし
        ("04", 3): {"results": six((3,))},  # 1 着なのに単勝払戻が無い
        ("04", 4): {},  # races だけ（K がまだ）
    }
    outcomes = betslog.race_outcomes(*outcome_tables(D, spec))
    rows = [
        log_row(D, "04", 1, boat=1),
        log_row(D, "04", 2, boat=6),
        log_row(D, "04", 3, boat=3),
        log_row(D, "04", 4, boat=1),
        log_row(D, "04", 5, boat=1),  # races にも無い
    ]
    # 前の精算の値が残っていても未精算に戻す（再実行で成績が変わった場合）
    rows[0].update(result="lose", payout_yen=0, settled_at=now_at(D, 23), finish=2)
    out = betslog.settle_rows(rows, outcomes, {}, now_at(D + dt.timedelta(days=1), 9))
    reasons = [r["unsettled_reason"] for r in out]
    assert reasons == ["no_winner", "no_result_row", "no_payout", "no_results", "no_results"]
    for r in out:
        assert r["result"] is None and r["payout_yen"] is None and r["settled_at"] is None
        assert r["finish"] is None and r["win_payout_per100"] is None
    assert set(reasons) <= set(betslog.UNSETTLED_REASONS)
    assert betslog.UNSETTLED_NO_RESULTS == "no_results"
    assert betslog.UNSETTLED_NO_WINNER == "no_winner"


def test_race_outcomes_rejects_duplicate_results():
    spec = {("04", 1): {"results": six((1,)), "win": {1: 150}}}
    races, results, payouts = outcome_tables(D, spec)
    import pyarrow as pa

    dup = pa.concat_tables([results, results.slice(0, 1)])
    with pytest.raises(BetsLogError, match="重複"):
        betslog.race_outcomes(races, dup, payouts)


def test_summarize_day_odds_diff():
    def bet(rno, t5, final, p, **kw):
        return log_row(D, "04", rno, boat=1, odds_at_bet=t5, final_odds=final, p_final=p, **kw)

    rows = [
        bet(
            1,
            4.0,
            5.0,
            0.30,
            stake=200,
            result="hit",
            payout_yen=1000,
            placed=True,
            placed_stake_yen=200,
            placed_payout_yen=1000,
        ),
        bet(
            2,
            5.0,
            4.0,
            0.22,
            result="lose",
            payout_yen=0,
            placed=False,
            placed_stake_yen=0,
            placed_payout_yen=0,
        ),
        bet(
            3,
            10.0,
            8.0,
            0.15,
            result="refund",
            payout_yen=100,
            placed=True,
            placed_stake_yen=300,
            placed_payout_yen=300,
        ),
        bet(4, 3.0, None, 0.40),  # 未精算・確定オッズなし・未記録
        log_row(D, "20", 1, decision="skip"),
        log_row(D, "20", 2, decision="skip"),
    ]
    rid1, rid2 = "202601150401", "202601150402"
    t5 = [
        {"race_id": rid1, "boat": 1, "odds": 4.0},
        {"race_id": rid1, "boat": 2, "odds": 2.0},
        {"race_id": rid1, "boat": 3, "odds": 8.0},
        {"race_id": rid2, "boat": 1, "odds": 5.0},
    ]
    final = {(rid1, 1): 5.0, (rid1, 2): 2.5, (rid2, 1): 4.0}
    s = betslog.summarize_day(rows, t5, final)
    assert (s.bets, s.skips, s.settled_bets, s.unsettled_bets) == (4, 2, 3, 1)
    assert (s.hits, s.loses, s.refunds) == (1, 1, 1)
    assert (s.stake_yen, s.payout_yen, s.pnl_yen) == (400, 1100, 700)
    assert s.roi == pytest.approx(2.75)
    assert (s.placed_bets, s.placed_stake_yen, s.placed_payout_yen, s.placed_pnl_yen) == (
        2,
        500,
        1300,
        800,
    )
    assert s.placed_roi == pytest.approx(2.6)
    assert s.unrecorded_bets == 1
    # T-5 − 確定：-1.0, 1.0, 2.0（4 は確定オッズなしで除く）
    assert (s.odds_compared, s.odds_missing_final) == (3, 1)
    assert s.odds_diff_mean == pytest.approx(2.0 / 3.0)
    assert s.odds_diff_median == pytest.approx(1.0)
    # 確定 ÷ T-5 − 1：0.25, -0.2, -0.2
    assert s.odds_change_median == pytest.approx(-0.2)
    # p × 確定：1.5, 0.88, 1.2 → 2/3
    assert s.ev_kept_share == pytest.approx(2.0 / 3.0)
    # 全艇：0.25, 0.25, (3 号艇は確定なし), -0.2
    assert (s.all_compared, s.all_missing_final) == (3, 1)
    assert s.all_change_median == pytest.approx(0.25)


def test_summarize_day_empty():
    s = betslog.summarize_day([log_row(D, "04", 1, decision="skip")], [], {})
    assert (s.bets, s.skips, s.roi, s.placed_roi) == (0, 1, None, None)
    assert (s.odds_diff_mean, s.odds_diff_median, s.odds_change_median) == (None, None, None)
    assert (s.ev_kept_share, s.all_change_median) == (None, None)


# ---------------------------------------------------------------- candidate_boat（s19）


def cand_skip(
    date: dt.date, jcd: str, rno: int, reason: str = "monthly_budget_exhausted", boat: int = 3, **kw
) -> dict:
    """候補つきの見送りの行（p・オッズ・EV は候補艇の値）。"""
    fields = {
        "skip_reason": reason,
        "candidate_boat": boat,
        "p_model": 0.2,
        "p_final": 0.3,
        "q_market": 0.25,
        "odds_at_bet": 4.0,
        "ev": 1.2,
        "kelly_f": 0.0166,
    }
    return log_row(date, jcd, rno, decision="skip", **(fields | kw))


def write_old_format(data: Path, date: dt.date, rows: list[dict], *, drop=("candidate_boat",)):
    """candidate_boat（など drop の列）の無い旧形式の bets_log のファイルを書く。"""
    import pyarrow as pa

    schema = betslog.SCHEMAS["bets_log"]
    old = pa.schema([f for f in schema if f.name not in drop])
    t = pa.Table.from_pylist([{c: r[c] for c in old.names} for r in rows], schema=old)
    path = betslog.day_path(data, "bets_log", date)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, path)
    return path


def test_read_old_format_without_candidate_boat(tmp_path):
    data = tmp_path / "data"
    schema = betslog.SCHEMAS["bets_log"]
    assert schema.names.index("candidate_boat") == schema.names.index("boat") + 1
    assert schema.field("candidate_boat").type == "int32"
    bought = log_row(D, "04", 1, boat=2, stake=200)
    below_unit = log_row(  # 旧形式の 100 円未満（p_final などあり・艇なし）
        D,
        "04",
        2,
        decision="skip",
        skip_reason="below_min_unit",
        p_final=0.3,
        odds_at_bet=4.0,
        ev=1.2,
        kelly_f=0.0166,
    )
    no_cand = log_row(D, "04", 3, decision="skip")
    rows = [bought, below_unit, no_cand]
    path = write_old_format(data, D, rows)
    assert "candidate_boat" not in pq.read_schema(path).names

    back = betslog.read_day(data, "bets_log", D)
    assert back == rows  # candidate_boat は None、ほかは不変
    assert all(r["candidate_boat"] is None for r in back)
    assert [betslog.candidate_boat_of(r) for r in back] == [2, None, None]

    # 書き直すと今のスキーマ、値は同じ
    write_day(data, "bets_log", D, back)
    assert pq.read_schema(path).remove_metadata().equals(schema)
    assert betslog.read_day(data, "bets_log", D) == rows

    # 旧形式の日と今の形式の日が混ざる
    old_day, new_day = D + dt.timedelta(days=1), D + dt.timedelta(days=2)
    old_rows = [log_row(old_day, "04", 1)]
    write_old_format(data, old_day, old_rows)
    new_rows = [cand_skip(new_day, "04", 1)]
    write_day(data, "bets_log", new_day, new_rows)
    mixed = betslog.read_all(data, "bets_log")
    assert mixed == [*sorted(rows, key=lambda r: r["race_id"]), *old_rows, *new_rows]


def test_read_rejects_missing_other_columns(tmp_path):
    data = tmp_path / "data"
    write_old_format(data, D, [log_row(D, "04", 1)], drop=("candidate_boat", "stake"))
    with pytest.raises(BetsLogError, match=r"列が無い.*'stake'"):
        betslog.read_day(data, "bets_log", D)

    # odds_t5 は全列必須
    t5_schema = betslog.SCHEMAS["odds_t5"]
    path = write_day(data, "odds_t5", D, [t5_row(D, "04", 1, 1, 2.0)])
    t = pq.read_table(path).drop_columns(["odds"])
    assert "odds" not in t.column_names
    pq.write_table(t, path)
    assert "odds" in t5_schema.names
    with pytest.raises(BetsLogError, match=r"列が無い.*'odds'"):
        betslog.read_day(data, "odds_t5", D)


def test_write_validates_candidate_boat(tmp_path):
    data = tmp_path / "data"
    assert betslog.CANDIDATE_SKIP_REASONS == (
        "below_min_unit",
        "daily_stop_loss",
        "monthly_budget_exhausted",
    )
    # 受け入れ：3 つの理由それぞれ
    ok = [
        cand_skip(D, "04", i + 1, reason) for i, reason in enumerate(betslog.CANDIDATE_SKIP_REASONS)
    ]
    path = write_day(data, "bets_log", D, ok)
    assert [r["candidate_boat"] for r in betslog.read_day(data, "bets_log", D)] == [3, 3, 3]
    before = path.read_bytes()

    bad = {
        "candidate_boat 0": cand_skip(D, "05", 1, boat=0),
        "candidate_boat 7": cand_skip(D, "05", 1, boat=7),
        "candidate_boat float": cand_skip(D, "05", 1, boat=2.0),
        "買いの行に candidate_boat": log_row(D, "05", 1, boat=3, candidate_boat=4),
        "買いの行に candidate_boat（boat と同じ）": log_row(D, "05", 1, boat=3, candidate_boat=3),
        "理由が no_qualifying_candidate": cand_skip(D, "05", 1, "no_qualifying_candidate"),
        "理由が no_valid_runners": cand_skip(D, "05", 1, "no_valid_runners"),
        "理由が None": cand_skip(D, "05", 1, None),
        "p_final null": cand_skip(D, "05", 1, p_final=None),
        "odds_at_bet null": cand_skip(D, "05", 1, odds_at_bet=None),
        "ev null": cand_skip(D, "05", 1, ev=None),
    }
    for name, row in bad.items():
        with pytest.raises(BetsLogError):
            write_day(data, "bets_log", D, [*ok, row])
            pytest.fail(f"受け付けた: {name}")
        assert path.read_bytes() == before, name
        assert files_in(path.parent) == [path.name], name

    # candidate_boat が null の見送りは p_final などの有無を問わない（s11 からの 100 円未満の行）
    plain = log_row(
        D, "06", 1, decision="skip", skip_reason="below_min_unit", p_final=0.3, odds_at_bet=4.0
    )
    write_day(data, "bets_log", D, [*ok, plain])
    assert len(betslog.read_day(data, "bets_log", D)) == 4


def test_candidate_fields_do_not_change_budget_or_settle():
    d1, d2 = dt.date(2026, 1, 14), D
    cand_cols = (
        "candidate_boat",
        "p_final",
        "odds_at_bet",
        "ev",
        "kelly_f",
        "p_model",
        "q_market",
    )

    def month() -> list[dict]:
        return [
            log_row(d1, "04", 1, stake=500, result="lose", payout_yen=0),
            cand_skip(d1, "04", 2, "daily_stop_loss"),
            log_row(d2, "04", 1, stake=300, placed=True, placed_stake_yen=300),
            cand_skip(d2, "04", 2, "below_min_unit"),
            cand_skip(d2, "04", 3, "monthly_budget_exhausted", boat=5),
            log_row(d2, "04", 4, decision="skip"),
        ]

    with_cand = month()
    plain = [{**r, **dict.fromkeys(cand_cols)} if r["decision"] == "skip" else r for r in month()]
    assert any(r["candidate_boat"] is not None for r in with_cand)
    assert all(r["candidate_boat"] is None for r in plain)

    assert budget_state(with_cand, RULES, d2) == budget_state(plain, RULES, d2)
    assert month_status(with_cand, RULES, d2) == month_status(plain, RULES, d2)
    day_with = [r for r in with_cand if r["date"] == d2]
    day_plain = [r for r in plain if r["date"] == d2]

    # settle（確定オッズの経路）を通した後の日次の集計も、候補の列に影響されない
    outcomes = betslog.race_outcomes(
        *outcome_tables(d2, {("04", 1): {"results": six((1,)), "win": {1: 400}}})
    )
    final = {(day_with[0]["race_id"], 1): 4.0}
    final |= {(r["race_id"], r["candidate_boat"]): 3.5 for r in day_with if r["candidate_boat"]}
    t5 = [t5_row(d2, "04", 1, 1, 4.0)] + [
        t5_row(d2, "04", int(r["race_id"][-2:]), r["candidate_boat"], 4.0)
        for r in day_with
        if r["candidate_boat"]
    ]
    at = now_at(d2 + dt.timedelta(days=1), 9)
    before = [dict(r) for r in day_with]
    out_with = betslog.settle_rows(day_with, outcomes, final, at)
    out_plain = betslog.settle_rows(day_plain, outcomes, final, at)
    assert day_with == before
    s_with = betslog.summarize_day(out_with, t5, final)
    assert s_with == betslog.summarize_day(out_plain, t5, final)
    assert s_with.odds_compared == 1 and s_with.ev_kept_share is not None  # 買いの行の経路
    assert s_with.all_compared == 3

    # settle は候補つき見送りの行をそのまま返す（final_odds も null のまま）
    for src, got in zip(day_with, out_with, strict=True):
        if src["decision"] == "skip":
            assert got == src
            assert got["final_odds"] is None


def test_candidate_boat_of():
    assert betslog.candidate_boat_of(log_row(D, "04", 1, boat=4)) == 4
    assert betslog.candidate_boat_of(cand_skip(D, "04", 2, boat=5)) == 5
    assert betslog.candidate_boat_of(log_row(D, "04", 3, decision="skip")) is None
    # キーの無い旧形式の dict
    assert betslog.candidate_boat_of({"decision": "bet", "boat": 2}) == 2
    assert betslog.candidate_boat_of({"decision": "skip", "boat": None}) is None
    assert betslog.candidate_boat_of({"decision": "skip"}) is None
