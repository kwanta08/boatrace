"""boatev.betting の受入・境界値・性質テスト（合成データのみ。ネットワークに出ない）。"""

from __future__ import annotations

import dataclasses
import datetime as dt
import itertools
import random
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

import boatev.betting as betting
from boatev.config import load_config

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = ROOT / "config.example.yaml"


# ---------- AC-1a: 買い目選別（閾値境界・元返し・最大 EV 1 点・タイブレーク・欠場/欠損） ----------


def test_ev_boundary() -> None:
    rules = betting.BettingRules()  # ev_min=1.10, p_min=0.05, odds_max=50.0
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    # 0.275 * 4.0 == 1.1（IEEE 754 倍精度で厳密に 1.10 と一致）→ 採用
    cand_exact = betting.select_candidate([1, 2], [0.275, 0.20], [4.0, 4.0], rules)
    assert cand_exact is not None
    assert cand_exact.boat == 1
    assert cand_exact.ev == pytest.approx(1.10, abs=1e-12)

    dec_exact = betting.decide_bet(
        [1, 2],
        [0.275, 0.20],
        [4.0, 4.0],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_exact.should_bet is True
    assert dec_exact.boat == 1
    assert dec_exact.stake_yen >= rules.unit_yen
    assert dec_exact.reason is None

    # EV = 1.10 - 1e-9 → 見送り
    p_below = (1.10 - 1e-9) / 2.0
    assert betting.select_candidate([1], [p_below], [2.0], rules) is None

    dec_below = betting.decide_bet(
        [1],
        [p_below],
        [2.0],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_below.should_bet is False
    assert dec_below.boat is None
    assert dec_below.stake_yen == 0
    assert dec_below.reason == betting.SKIP_NO_QUALIFYING_CANDIDATE


def test_p_min_boundary() -> None:
    rules = betting.BettingRules()  # p_min=0.05
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    # p* ちょうど 0.05（odds=25.0 -> EV=1.25 >= 1.10）→ 採用
    cand_exact = betting.select_candidate([3], [0.05], [25.0], rules)
    assert cand_exact is not None
    assert cand_exact.boat == 3
    assert cand_exact.p_star == pytest.approx(0.05, abs=1e-12)
    assert cand_exact.ev == pytest.approx(1.25, abs=1e-12)

    dec_exact = betting.decide_bet(
        [3],
        [0.05],
        [25.0],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_exact.should_bet is True
    assert dec_exact.boat == 3
    assert dec_exact.stake_yen == 100

    # p* = 0.0499999（odds=40.0 -> EV=1.999996 と高 EV でも最低勝率未満で見送り）
    assert betting.select_candidate([3], [0.0499999], [40.0], rules) is None

    dec_below = betting.decide_bet(
        [3],
        [0.0499999],
        [40.0],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_below.should_bet is False
    assert dec_below.boat is None
    assert dec_below.stake_yen == 0
    assert dec_below.reason == betting.SKIP_NO_QUALIFYING_CANDIDATE


def test_odds_max_boundary() -> None:
    rules = betting.BettingRules()  # odds_max=50.0
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    # odds ちょうど 50.0（p*=0.05 -> EV=2.50）→ 採用
    cand_exact = betting.select_candidate([6], [0.05], [50.0], rules)
    assert cand_exact is not None
    assert cand_exact.boat == 6
    assert cand_exact.odds == pytest.approx(50.0, abs=1e-12)
    assert cand_exact.ev == pytest.approx(2.50, abs=1e-12)

    dec_exact = betting.decide_bet(
        [6],
        [0.05],
        [50.0],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_exact.should_bet is True
    assert dec_exact.boat == 6
    assert dec_exact.stake_yen == 300

    # odds = 50.1 および 50.000001（高 EV でもオッズ上限超えで見送り）
    for over_odds in (50.000001, 50.1):
        assert betting.select_candidate([6], [0.06], [over_odds], rules) is None
        dec_over = betting.decide_bet(
            [6],
            [0.06],
            [over_odds],
            rules=rules,
            state=state,
            race_date=d,
        )
        assert dec_over.should_bet is False
        assert dec_over.reason == betting.SKIP_NO_QUALIFYING_CANDIDATE


def test_odds_equal_one_refund_safe() -> None:
    # ev_min=1.0 の緩い設定でも odds == 1.0（元返し）はゼロ除算せず必ず見送る
    rules_ev1 = betting.BettingRules(ev_min=1.0)
    state = betting.BudgetState.initial(rules_ev1, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    assert betting.kelly_fraction(1.0, 1.0, 0.25) == 0.0
    assert betting.kelly_fraction(0.8, 1.0, 0.25) == 0.0
    assert betting.compute_stake_yen(1.0, 1.0, 50_000, rules_ev1) == (0, 0.0)
    assert betting.select_candidate([1, 2], [1.0, 0.0], [1.0, 10.0], rules_ev1) is None

    dec = betting.decide_bet(
        [1, 2],
        [1.0, 0.0],
        [1.0, 10.0],
        rules=rules_ev1,
        state=state,
        race_date=d,
    )
    assert dec.should_bet is False
    assert dec.boat is None
    assert dec.stake_yen == 0
    assert dec.reason == betting.SKIP_NO_QUALIFYING_CANDIDATE


def test_select_highest_ev_single_bet() -> None:
    rules = betting.BettingRules()
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    # 1号艇: EV=1.20（適格）
    # 2号艇: p*=0.04, odds=45.0 -> EV=1.80（p_min 未満で除外）
    # 3号艇: p*=0.06, odds=55.0 -> EV=3.30（odds_max 超過で除外）
    # 4号艇: p*=0.25, odds=5.6  -> EV=1.40（適格・最大 EV）
    # 5号艇: p*=0.20, odds=5.0  -> EV=1.00（ev_min 未満で除外）
    # 6号艇: p*=0.09, odds=15.0 -> EV=1.35（適格だが 4 号艇より低 EV）
    boats = [1, 2, 3, 4, 5, 6]
    p_star = [0.40, 0.04, 0.06, 0.25, 0.20, 0.09]
    odds = [3.0, 45.0, 55.0, 5.6, 5.0, 15.0]

    cand = betting.select_candidate(boats, p_star, odds, rules)
    assert cand is not None
    assert cand.boat == 4
    assert cand.ev == pytest.approx(1.40, abs=1e-12)

    dec = betting.decide_bet(
        boats,
        p_star,
        odds,
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec.should_bet is True
    assert dec.boat == 4
    assert dec.ev == pytest.approx(1.40, abs=1e-12)


def test_tie_break_is_deterministic() -> None:
    rules = betting.BettingRules()

    # 1) 同 EV (1.20) で p* が異なる場合: 勝率が高い方を優先（艇番が大きくても勝率優先）
    for order in itertools.permutations(range(3)):
        b_src = [1, 3, 5]
        p_src = [0.20, 0.25, 0.30]
        o_src = [6.0, 4.8, 4.0]
        cand = betting.select_candidate(
            [b_src[i] for i in order],
            [p_src[i] for i in order],
            [o_src[i] for i in order],
            rules,
        )
        assert cand is not None
        assert cand.boat == 5

    # 2) 同 EV (1.25) かつ同 p* (0.25) の場合: 艇番が若い方を優先（全順列で不変）
    for order in itertools.permutations(range(4)):
        b_src = [2, 3, 5, 6]
        p_src = [0.25, 0.25, 0.25, 0.10]
        o_src = [5.0, 5.0, 5.0, 11.5]
        cand = betting.select_candidate(
            [b_src[i] for i in order],
            [p_src[i] for i in order],
            [o_src[i] for i in order],
            rules,
        )
        assert cand is not None
        assert cand.boat == 2


def test_absent_and_missing_values() -> None:
    rules = betting.BettingRules()
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 4, 1)

    # mask=False の行（NaN や範囲外ダミー値を含む）・odds=None/NaN・p*=None/NaN は安全に除外し、
    # 残った有効艇（5号艇: p*=0.30, odds=5.0 -> EV=1.50）を選ぶ
    boats = [1, 2, 3, 4, 5, 6]
    p_star = [float("nan"), None, 0.40, 0.40, 0.30, -9.0]
    odds = [3.0, 3.0, None, float("nan"), 5.0, 0.0]
    mask = [True, True, True, True, True, False]

    cand = betting.select_candidate(boats, p_star, odds, rules, mask=mask)
    assert cand is not None
    assert cand.boat == 5
    assert cand.ev == pytest.approx(1.50, abs=1e-12)

    dec = betting.decide_bet(
        boats,
        p_star,
        odds,
        rules=rules,
        state=state,
        race_date=d,
        mask=mask,
    )
    assert dec.should_bet is True
    assert dec.boat == 5

    # 全艇欠場（mask 全 False）→ SKIP_NO_VALID_RUNNERS
    dec_all_masked = betting.decide_bet(
        [1, 2, 3],
        [0.4, 0.3, 0.3],
        [4.0, 4.0, 4.0],
        rules=rules,
        state=state,
        race_date=d,
        mask=[False, False, False],
    )
    assert dec_all_masked.should_bet is False
    assert dec_all_masked.reason == betting.SKIP_NO_VALID_RUNNERS

    # 全艇オッズまたは p* 欠損（None / NaN）→ SKIP_NO_VALID_RUNNERS
    dec_all_nan = betting.decide_bet(
        [1, 2],
        [float("nan"), 0.5],
        [3.0, None],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_all_nan.should_bet is False
    assert dec_all_nan.reason == betting.SKIP_NO_VALID_RUNNERS

    # 空配列 → SKIP_NO_VALID_RUNNERS
    assert betting.select_candidate([], [], [], rules) is None
    dec_empty = betting.decide_bet(
        [],
        [],
        [],
        rules=rules,
        state=state,
        race_date=d,
    )
    assert dec_empty.should_bet is False
    assert dec_empty.reason == betting.SKIP_NO_VALID_RUNNERS


# ---------- AC-1b: ケリー式・上限（資金 2% / 1,000 円）・100 円単位切り捨て ----------


def test_kelly_formula_and_caps() -> None:
    rules = betting.BettingRules()  # kelly=0.25, bet_cap_fraction=0.02, bet_cap_yen=1000

    # EV <= 1.0 は 0.0
    assert betting.kelly_fraction(0.25, 4.0, 0.25) == 0.0
    assert betting.kelly_fraction(0.20, 4.0, 0.25) == 0.0

    # p*=0.24, odds=5.0 -> EV=1.20, f = 0.25 * (1.20 - 1) / (5 - 1) = 0.0125 (< 0.02)
    f_uncapped = betting.kelly_fraction(0.24, 5.0, 0.25)
    assert f_uncapped == pytest.approx(0.0125, abs=1e-15)
    # 資金 40,000 円: raw=500, 2%上限=800, 1000円上限=1000 -> ケリー額そのまま 500 円
    stake_500, f_ret = betting.compute_stake_yen(0.24, 5.0, 40_000, rules)
    assert stake_500 == 500
    assert f_ret == pytest.approx(0.0125, abs=1e-15)

    # p*=0.50, odds=3.0 -> EV=1.50, f = 0.25 * 0.5 / 2.0 = 0.0625 (> 0.02)
    f_high = betting.kelly_fraction(0.50, 3.0, 0.25)
    assert f_high == pytest.approx(0.0625, abs=1e-15)

    # 1) 資金 10,000 円 -> raw=625, 2%上限=200, 上限額=1000 -> 200 円張り付き
    assert betting.compute_stake_yen(0.50, 3.0, 10_000, rules)[0] == 200
    # 2) 資金 50,000 円（両上限の交点） -> raw=3125, 2%上限=1000, 上限額=1000 -> 1,000 円
    assert betting.compute_stake_yen(0.50, 3.0, 50_000, rules)[0] == 1_000
    # 3) 資金 100,000 円 -> raw=6250, 2%上限=2000, 上限額=1000 -> 1,000 円張り付き
    assert betting.compute_stake_yen(0.50, 3.0, 100_000, rules)[0] == 1_000


def test_unit_rounding_and_below_min_unit_skip() -> None:
    rules = betting.BettingRules()
    d = dt.date(2025, 4, 1)

    # p*=0.24, odds=5.0 -> f = 0.0125（2% 上限より小さいため raw_kelly = bankroll * 0.0125 が効く）
    # 7992 * 0.0125 = 99.9 -> 0（見送り、診断情報は保持）
    # 8000 * 0.0125 = 100.0 -> 100
    # 15992 * 0.0125 = 199.9 -> 100
    # 16000 * 0.0125 = 200.0 -> 200
    assert betting.compute_stake_yen(0.24, 5.0, 7_992, rules)[0] == 0
    assert betting.compute_stake_yen(0.24, 5.0, 8_000, rules)[0] == 100
    assert betting.compute_stake_yen(0.24, 5.0, 15_992, rules)[0] == 100
    assert betting.compute_stake_yen(0.24, 5.0, 16_000, rules)[0] == 200

    state_99 = betting.BudgetState.initial(rules, bankroll_yen=7_992)
    dec_99 = betting.decide_bet(
        [2],
        [0.24],
        [5.0],
        rules=rules,
        state=state_99,
        race_date=d,
    )
    assert dec_99.should_bet is False
    assert dec_99.boat is None
    assert dec_99.stake_yen == 0
    assert dec_99.reason == betting.SKIP_BELOW_MIN_UNIT
    assert dec_99.p_star == pytest.approx(0.24, abs=1e-12)
    assert dec_99.odds == pytest.approx(5.0, abs=1e-12)
    assert dec_99.ev == pytest.approx(1.20, abs=1e-12)
    assert dec_99.kelly_f == pytest.approx(0.0125, abs=1e-15)

    # 2% 上限側で 100 円未満になるケース: 資金 0 円・4,900 円（2%=98 円）→ 見送り、5,000 円 → 100 円
    for low_bankroll in (0, 4_900):
        st_low = betting.BudgetState.initial(rules, bankroll_yen=low_bankroll)
        dec_low = betting.decide_bet(
            [1],
            [0.50],
            [3.0],
            rules=rules,
            state=st_low,
            race_date=d,
        )
        assert dec_low.should_bet is False
        assert dec_low.stake_yen == 0
        assert dec_low.reason == betting.SKIP_BELOW_MIN_UNIT

    st_5000 = betting.BudgetState.initial(rules, bankroll_yen=5_000)
    dec_5000 = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=st_5000,
        race_date=d,
    )
    assert dec_5000.should_bet is True
    assert dec_5000.stake_yen == 100


# ---------- AC-2a: 月予算上限（10,000 円強制・残額切り下げ・返還非減算・月替わり） ----------


def test_monthly_budget_cap_and_clamping() -> None:
    rules = betting.BettingRules()
    d = dt.date(2025, 4, 15)

    # 希望賭け金 500 円（p*=0.24, odds=5.0, bankroll=40_000 -> 500 円）に対し、
    # 累計 9,800 円なら残予算 200 円へ切り下げられる
    st_9800 = betting.BudgetState(
        bankroll_yen=40_000,
        current_date=d,
        monthly_spent_yen=9_800,
    )
    assert betting.remaining_monthly_yen(st_9800, rules) == 200
    dec_clamped = betting.decide_bet(
        [1],
        [0.24],
        [5.0],
        rules=rules,
        state=st_9800,
        race_date=d,
    )
    assert dec_clamped.should_bet is True
    assert dec_clamped.stake_yen == 200

    # 累計 9,750 円（残予算 250 円）なら 250 -> 100 円単位切り捨てで 200 円
    st_9750 = betting.BudgetState(
        bankroll_yen=40_000,
        current_date=d,
        monthly_spent_yen=9_750,
    )
    dec_250 = betting.decide_bet(
        [1],
        [0.24],
        [5.0],
        rules=rules,
        state=st_9750,
        race_date=d,
    )
    assert dec_250.should_bet is True
    assert dec_250.stake_yen == 200

    # 累計 9,950 円（残 50 円 < 100 円）→ SKIP_MONTHLY_BUDGET_EXHAUSTED
    st_9950 = betting.BudgetState(
        bankroll_yen=40_000,
        current_date=d,
        monthly_spent_yen=9_950,
    )
    dec_9950 = betting.decide_bet(
        [1],
        [0.24],
        [5.0],
        rules=rules,
        state=st_9950,
        race_date=d,
    )
    assert dec_9950.should_bet is False
    assert dec_9950.stake_yen == 0
    assert dec_9950.reason == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED

    # 累計 10,000 円ちょうど → SKIP_MONTHLY_BUDGET_EXHAUSTED
    st_10000 = betting.apply_bet(st_9800, d, dec_clamped, rules)
    assert st_10000.monthly_spent_yen == 10_000
    assert betting.remaining_monthly_yen(st_10000, rules) == 0
    dec_10000 = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=st_10000,
        race_date=d,
    )
    assert dec_10000.should_bet is False
    assert dec_10000.reason == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED

    # 返還（payout == stake）でも一度購入した monthly_spent_yen は戻さない
    st_after_refund = betting.settle_bet(st_10000, d, stake_yen=200, payout_yen=200, rules=rules)
    assert st_after_refund.monthly_spent_yen == 10_000
    assert st_after_refund.bankroll_yen == 40_000
    assert st_after_refund.daily_pnl_yen == 0


def test_monthly_budget_hard_cap_enforced() -> None:
    assert betting.MONTHLY_BUDGET_HARD_CAP_YEN == 10_000

    # BettingRules 生成時に 10,000 円超は ValueError
    with pytest.raises(ValueError):
        betting.BettingRules(monthly_yen=10_001)
    with pytest.raises(ValueError):
        betting.BettingRules(monthly_yen=20_000)

    # 仮に object.__setattr__ で frozen を迂回しても effective_monthly_yen は 10,000 円を超えない
    rules = betting.BettingRules(monthly_yen=10_000)
    assert rules.effective_monthly_yen == 10_000
    bypassed = betting.BettingRules(monthly_yen=10_000)
    object.__setattr__(bypassed, "monthly_yen", 50_000)
    assert bypassed.effective_monthly_yen == 10_000

    # apply_bet でも月累計 10,000 円超・単位違反・上限違反は ValueError で拒否
    d = dt.date(2025, 4, 20)
    st_9900 = betting.BudgetState(
        bankroll_yen=50_000,
        current_date=d,
        monthly_spent_yen=9_900,
    )
    forged_over_month = betting.BetDecision(should_bet=True, boat=1, stake_yen=200)
    with pytest.raises(ValueError):
        betting.apply_bet(st_9900, d, forged_over_month, rules)

    st_fresh = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    for bad_stake in (0, -100, 150, 1_100):
        forged_bad = betting.BetDecision(should_bet=True, boat=1, stake_yen=bad_stake)
        with pytest.raises(ValueError):
            betting.apply_bet(st_fresh, d, forged_bad, rules)


def test_month_rollover_resets_spent() -> None:
    rules = betting.BettingRules()
    jan31 = dt.date(2025, 1, 31)
    feb01 = dt.date(2025, 2, 1)

    exhausted_and_stopped = betting.BudgetState(
        bankroll_yen=30_000,
        current_date=jan31,
        monthly_spent_yen=10_000,
        daily_pnl_yen=-1_200,
        daily_stopped=True,
    )

    rolled = betting.advance_date(exhausted_and_stopped, feb01, rules)
    assert rolled.current_date == feb01
    assert rolled.bankroll_yen == 30_000
    assert rolled.monthly_spent_yen == 0
    assert rolled.daily_pnl_yen == 0
    assert rolled.daily_stopped is False

    dec = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=exhausted_and_stopped,
        race_date=feb01,
    )
    assert dec.should_bet is True
    assert dec.stake_yen == 600

    # 年跨ぎ（同じ月番号 2025-02 -> 2026-02 でも別年月なのでリセット）
    next_year_same_month = betting.advance_date(
        betting.BudgetState(
            bankroll_yen=30_000,
            current_date=feb01,
            monthly_spent_yen=5_000,
            daily_pnl_yen=-1_000,
            daily_stopped=True,
        ),
        dt.date(2026, 2, 1),
        rules,
    )
    assert next_year_same_month.monthly_spent_yen == 0
    assert next_year_same_month.daily_pnl_yen == 0
    assert next_year_same_month.daily_stopped is False


# ---------- AC-2b: 日次損切り（10% 境界・ラッチ・Decimal 精度・日替わり・逆行拒否） ----------


def test_daily_stop_loss_boundary_and_latch() -> None:
    rules = betting.BettingRules()  # monthly_yen=10000, daily_stop_fraction=0.10 -> 1000 円
    assert rules.daily_stop_loss_yen == Decimal("1000.00")
    d = dt.date(2025, 5, 1)

    st0 = betting.BudgetState.initial(rules, bankroll_yen=50_000)

    # 1) 損失 900 円 -> 未到達、継続して買える
    st_loss_900 = betting.settle_bet(st0, d, stake_yen=900, payout_yen=0, rules=rules)
    assert st_loss_900.daily_pnl_yen == -900
    assert st_loss_900.daily_stopped is False
    assert betting.is_daily_stopped(st_loss_900, rules) is False

    dec_ok = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=st_loss_900,
        race_date=d,
    )
    assert dec_ok.should_bet is True

    # 2) さらに 100 円負けて累計損失ちょうど 1,000 円 -> 停止ラッチ
    st_loss_1000 = betting.settle_bet(st_loss_900, d, stake_yen=100, payout_yen=0, rules=rules)
    assert st_loss_1000.daily_pnl_yen == -1_000
    assert st_loss_1000.daily_stopped is True
    assert betting.is_daily_stopped(st_loss_1000, rules) is True

    dec_stopped = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=st_loss_1000,
        race_date=d,
    )
    assert dec_stopped.should_bet is False
    assert dec_stopped.stake_yen == 0
    assert dec_stopped.reason == betting.SKIP_DAILY_STOP_LOSS

    # 停止状態で強制的に apply_bet しようとしても ValueError
    with pytest.raises(ValueError):
        betting.apply_bet(
            st_loss_1000,
            d,
            betting.BetDecision(should_bet=True, boat=1, stake_yen=100),
            rules,
        )

    # 3) 損失 1,200 円でも同様に停止
    st_loss_1200 = betting.settle_bet(st0, d, stake_yen=1_200, payout_yen=0, rules=rules)
    assert st_loss_1200.daily_stopped is True
    assert (
        betting.decide_bet(
            [1],
            [0.50],
            [3.0],
            rules=rules,
            state=st_loss_1200,
            race_date=d,
        ).reason
        == betting.SKIP_DAILY_STOP_LOSS
    )

    # 4) 同日中に別チケット的中精算で日次損益が +1,500 円に戻っても停止ラッチは解除しない
    st_recovered_same_day = betting.settle_bet(
        st_loss_1000,
        d,
        stake_yen=200,
        payout_yen=2_700,
        rules=rules,
    )
    assert st_recovered_same_day.daily_pnl_yen == 1_500
    assert st_recovered_same_day.daily_stopped is True
    dec_still_latched = betting.decide_bet(
        [1],
        [0.50],
        [3.0],
        rules=rules,
        state=st_recovered_same_day,
        race_date=d,
    )
    assert dec_still_latched.should_bet is False
    assert dec_still_latched.reason == betting.SKIP_DAILY_STOP_LOSS


def test_daily_stop_decimal_precision() -> None:
    # float では 10000 * 0.07 == 700.0000000000001 となり 700 >= threshold が偽になる罠を防ぐ
    rules = betting.BettingRules(monthly_yen=10_000, daily_stop_fraction=0.07)
    assert rules.daily_stop_loss_yen == Decimal("700")
    d = dt.date(2025, 5, 2)
    st0 = betting.BudgetState.initial(rules, bankroll_yen=50_000)

    st_699 = betting.settle_bet(st0, d, stake_yen=699, payout_yen=0, rules=rules)
    assert st_699.daily_stopped is False
    assert betting.is_daily_stopped(st_699, rules) is False

    st_700 = betting.settle_bet(st0, d, stake_yen=700, payout_yen=0, rules=rules)
    assert st_700.daily_stopped is True
    assert betting.is_daily_stopped(st_700, rules) is True
    dec = betting.decide_bet([1], [0.50], [3.0], rules=rules, state=st_700, race_date=d)
    assert dec.should_bet is False
    assert dec.reason == betting.SKIP_DAILY_STOP_LOSS


def test_day_rollover_resets_daily_only() -> None:
    rules = betting.BettingRules()
    d1 = dt.date(2025, 5, 10)
    d2 = dt.date(2025, 5, 11)

    st_day1 = betting.BudgetState(
        bankroll_yen=42_000,
        current_date=d1,
        monthly_spent_yen=3_400,
        daily_pnl_yen=-1_100,
        daily_stopped=True,
    )

    st_day2 = betting.advance_date(st_day1, d2, rules)
    assert st_day2.current_date == d2
    assert st_day2.bankroll_yen == 42_000
    assert st_day2.monthly_spent_yen == 3_400
    assert st_day2.daily_pnl_yen == 0
    assert st_day2.daily_stopped is False

    dec = betting.decide_bet([1], [0.50], [3.0], rules=rules, state=st_day1, race_date=d2)
    assert dec.should_bet is True
    assert dec.stake_yen == 800


def test_backwards_date_rejected() -> None:
    rules = betting.BettingRules()
    cur = dt.date(2025, 5, 10)
    st = betting.BudgetState(bankroll_yen=20_000, current_date=cur, monthly_spent_yen=400)

    for past in (dt.date(2025, 5, 9), dt.date(2025, 4, 30), dt.date(2024, 12, 31)):
        with pytest.raises(ValueError):
            betting.advance_date(st, past, rules)
        with pytest.raises(ValueError):
            betting.decide_bet([1], [0.50], [3.0], rules=rules, state=st, race_date=past)
        with pytest.raises(ValueError):
            betting.apply_bet(
                st,
                past,
                betting.BetDecision(should_bet=False, boat=None, stake_yen=0),
                rules,
            )
        with pytest.raises(ValueError):
            betting.settle_bet(st, past, stake_yen=100, payout_yen=0, rules=rules)


# ---------- AC-3: 入力検証・numpy 対応・純粋状態遷移・合成レース列・pickle 不使用 ----------


def test_input_validation_errors() -> None:
    rules = betting.BettingRules()
    d = dt.date(2025, 6, 1)
    st = betting.BudgetState.initial(rules, bankroll_yen=20_000)

    # BettingRules 不正値・bool・非有限値
    for bad_kwargs in (
        {"ev_min": 0.99},
        {"ev_min": float("nan")},
        {"ev_min": True},
        {"p_min": -0.01},
        {"p_min": 1.01},
        {"p_min": False},
        {"odds_max": 1.0},
        {"odds_max": float("inf")},
        {"kelly": 0.0},
        {"kelly": 1.01},
        {"kelly": True},
        {"bet_cap_fraction": 0.0},
        {"bet_cap_fraction": 1.01},
        {"bet_cap_yen": 0},
        {"bet_cap_yen": True},
        {"unit_yen": 0},
        {"unit_yen": False},
        {"monthly_yen": 0},
        {"monthly_yen": 10_001},
        {"monthly_yen": True},
        {"daily_stop_fraction": 0.0},
        {"daily_stop_fraction": 1.01},
        {"daily_stop_fraction": float("nan")},
    ):
        with pytest.raises(ValueError):
            betting.BettingRules(**bad_kwargs)  # type: ignore[arg-type]

    # BudgetState 不正値（bool・datetime・負数・current_date=None 時の非初期カウンタ）
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=-1)
    with pytest.raises(ValueError):
        betting.BudgetState(
            bankroll_yen=10_000,
            current_date=dt.datetime(2025, 6, 1, 10, 0),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=10_000, current_date=None, monthly_spent_yen=100)
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=10_000, current_date=None, daily_pnl_yen=-100)
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=10_000, current_date=None, daily_stopped=True)
    with pytest.raises(ValueError):
        betting.BudgetState(bankroll_yen=10_000, current_date=d, daily_stopped=1)  # type: ignore[arg-type]

    # kelly_fraction / compute_stake_yen 不正値
    for bad_p in (-0.01, 1.01, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            betting.kelly_fraction(bad_p, 3.0, 0.25)  # type: ignore[arg-type]
    for bad_o in (0.99, 0.0, -2.0, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            betting.kelly_fraction(0.4, bad_o, 0.25)  # type: ignore[arg-type]
    for bad_k in (0.0, -0.1, 1.01, float("nan"), True):
        with pytest.raises(ValueError):
            betting.kelly_fraction(0.4, 3.0, bad_k)  # type: ignore[arg-type]
    for bad_bankroll in (-1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            betting.compute_stake_yen(0.4, 3.0, bad_bankroll, rules)  # type: ignore[arg-type]
    for bad_rem in (-1, True):
        with pytest.raises(ValueError):
            betting.compute_stake_yen(0.4, 3.0, 10_000, rules, remaining_monthly_yen=bad_rem)

    # select_candidate / decide_bet: 長さ不一致・重複/不正艇番・オッズ < 1 / inf・確率範囲外 / inf
    with pytest.raises(ValueError):
        betting.select_candidate([1, 2], [0.5], [3.0, 3.0], rules)
    with pytest.raises(ValueError):
        betting.select_candidate([1, 2], [0.5, 0.5], [3.0, 3.0], rules, mask=[True])
    with pytest.raises(ValueError):
        betting.select_candidate([1, 1], [0.4, 0.4], [3.0, 4.0], rules)
    for bad_boat in (0, 7, -1, 1.5, True, False):
        with pytest.raises(ValueError):
            betting.select_candidate([bad_boat], [0.4], [3.0], rules)  # type: ignore[list-item]
    for bad_runner_odds in (0.99, 0.0, -1.0, float("inf"), float("-inf"), True):
        with pytest.raises(ValueError):
            betting.select_candidate([1], [0.4], [bad_runner_odds], rules)  # type: ignore[list-item]
        with pytest.raises(ValueError):
            betting.decide_bet(
                [1],
                [0.4],
                [bad_runner_odds],  # type: ignore[list-item]
                rules=rules,
                state=st,
                race_date=d,
            )
    for bad_runner_p in (-0.01, 1.01, float("inf"), float("-inf"), True):
        with pytest.raises(ValueError):
            betting.select_candidate([1], [bad_runner_p], [3.0], rules)  # type: ignore[list-item]

    # settle_bet 負数・bool
    for bad_amt in (-100, True):
        with pytest.raises(ValueError):
            betting.settle_bet(st, d, stake_yen=bad_amt, payout_yen=0, rules=rules)
        with pytest.raises(ValueError):
            betting.settle_bet(st, d, stake_yen=100, payout_yen=bad_amt, rules=rules)


def test_numpy_inputs_supported() -> None:
    rules = betting.BettingRules()
    state = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    d = dt.date(2025, 6, 1)

    boats = np.array([1, 2, 3, 4, 5, 6], dtype=np.int32)
    p_star = np.array([0.15, np.nan, 0.35, 0.20, 0.20, 0.10], dtype=np.float64)
    odds = np.array([6.0, 2.0, 4.0, 5.0, 5.0, 9.0], dtype=np.float64)
    mask = np.array([True, False, True, True, True, True], dtype=np.bool_)

    cand = betting.select_candidate(boats, p_star, odds, rules, mask=mask)
    assert cand is not None
    assert isinstance(cand.boat, int) and not isinstance(cand.boat, bool)
    assert cand.boat == 3
    assert cand.ev == pytest.approx(1.40, abs=1e-12)

    dec = betting.decide_bet(
        boats,
        p_star,
        odds,
        rules=rules,
        state=state,
        race_date=d,
        mask=mask,
        bankroll_yen=np.int64(50_000),  # type: ignore[arg-type]
    )
    assert dec.should_bet is True
    assert dec.boat == 3
    assert dec.stake_yen == 1_000

    # numpy スカラー入力
    f = betting.kelly_fraction(np.float64(0.50), np.float64(3.0), np.float64(0.25))  # type: ignore[arg-type]
    assert f == pytest.approx(0.0625, abs=1e-15)

    # np.bool_ を艇番や確率に渡した場合は bool と同様に ValueError で拒否
    with pytest.raises(ValueError):
        betting.select_candidate(
            np.array([True, False], dtype=np.bool_),
            np.array([0.5, 0.5]),
            np.array([3.0, 3.0]),
            rules,
        )


def test_pure_state_transitions_multi_day_month() -> None:
    cfg = load_config(EXAMPLE_CONFIG)
    rules = betting.BettingRules.from_config(cfg)
    assert rules == betting.BettingRules()
    assert set(betting.SKIP_REASONS) == {
        betting.SKIP_DAILY_STOP_LOSS,
        betting.SKIP_MONTHLY_BUDGET_EXHAUSTED,
        betting.SKIP_NO_VALID_RUNNERS,
        betting.SKIP_NO_QUALIFYING_CANDIDATE,
        betting.SKIP_BELOW_MIN_UNIT,
    }
    assert betting.VALID_BOATS == (1, 2, 3, 4, 5, 6)

    # frozen dataclass の非破壊確認
    st0 = betting.BudgetState.initial(rules)
    assert st0.bankroll_yen == 10_000
    assert st0.current_date is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        st0.bankroll_yen = 0  # type: ignore[misc]

    d1 = dt.date(2025, 4, 30)
    d2 = dt.date(2025, 5, 1)

    # Day 1 (4/30) Race 1: p*=0.50, odds=3.0 -> 200 円購入 -> 外れ (-200)
    st0_snapshot = dataclasses.replace(st0)
    dec1 = betting.decide_bet(
        [1, 2], [0.50, 0.50], [3.0, 1.8], rules=rules, state=st0, race_date=d1
    )
    assert st0 == st0_snapshot  # decide_bet は元 state を破壊しない
    assert dec1.should_bet is True
    assert dec1.boat == 1
    assert dec1.stake_yen == 200

    st1_applied = betting.apply_bet(st0, d1, dec1, rules)
    assert st0 == st0_snapshot  # apply_bet も元 state を破壊しない
    assert st1_applied.monthly_spent_yen == 200
    assert st1_applied.bankroll_yen == 10_000

    st1_settled = betting.settle_bet(
        st1_applied,
        d1,
        stake_yen=dec1.stake_yen,
        payout_yen=0,
        rules=rules,
    )
    assert st1_applied.bankroll_yen == 10_000  # settle_bet も元 state を破壊しない
    assert st1_settled.bankroll_yen == 9_800
    assert st1_settled.daily_pnl_yen == -200
    assert st1_settled.monthly_spent_yen == 200

    # Day 2 (5/1, 月跨ぎ): bankroll_yen=9,800 は維持し、月累計・日次損益は 0 にリセット
    # bankroll_yen 引数上書き（50,000 円）の動作確認も兼ねる
    dec2 = betting.decide_bet(
        [1, 2],
        [0.50, 0.50],
        [3.0, 1.8],
        rules=rules,
        state=st1_settled,
        race_date=d2,
        bankroll_yen=50_000,
    )
    assert dec2.should_bet is True
    assert dec2.stake_yen == 1_000

    st2_applied = betting.apply_bet(st1_settled, d2, dec2, rules)
    assert st2_applied.current_date == d2
    assert st2_applied.monthly_spent_yen == 1_000
    assert st2_applied.daily_pnl_yen == 0
    assert st2_applied.bankroll_yen == 9_800

    st2_won = betting.settle_bet(
        st2_applied,
        d2,
        stake_yen=1_000,
        payout_yen=3_000,
        rules=rules,
    )
    assert st2_won.bankroll_yen == 11_800
    assert st2_won.daily_pnl_yen == 2_000
    assert st2_won.monthly_spent_yen == 1_000


def test_synthetic_stream_invariants() -> None:
    """固定シードの合成レース列（3 か月・欠場・的中・外れ・返還混在）で不変条件を一括検証する。"""
    rng = random.Random(42)
    rules = betting.BettingRules()
    state = betting.BudgetState.initial(rules, bankroll_yen=60_000)

    month_totals: dict[tuple[int, int], int] = {}
    dates = (
        [dt.date(2025, 1, day) for day in range(25, 32)]
        + [dt.date(2025, 2, day) for day in range(1, 10)]
        + [dt.date(2025, 3, day) for day in range(1, 8)]
    )

    for race_date in dates:
        stopped_observed_today = False
        ym = (race_date.year, race_date.month)
        month_totals.setdefault(ym, 0)

        for _race_no in range(12):
            boats = [1, 2, 3, 4, 5, 6]
            raw_w = [rng.uniform(0.01, 1.0) for _ in boats]
            total_w = sum(raw_w)
            probs = [w / total_w for w in raw_w]
            odds: list[float | None] = [round(rng.uniform(1.0, 65.0), 1) for _ in boats]
            mask = [rng.random() > 0.12 for _ in boats]
            if rng.random() < 0.15:
                odds[rng.randrange(6)] = None

            if betting.is_daily_stopped(betting.advance_date(state, race_date, rules), rules):
                stopped_observed_today = True

            dec = betting.decide_bet(
                boats,
                probs,
                odds,
                rules=rules,
                state=state,
                race_date=race_date,
                mask=mask,
            )

            # 入力艇順を逆順にしても買い目決定が完全に一致すること
            rev_idx = list(reversed(range(6)))
            dec_rev = betting.decide_bet(
                [boats[i] for i in rev_idx],
                [probs[i] for i in rev_idx],
                [odds[i] for i in rev_idx],
                rules=rules,
                state=state,
                race_date=race_date,
                mask=[mask[i] for i in rev_idx],
            )
            assert dec == dec_rev

            # 日次損切り到達後は当日中の買い目が必ず 0
            if stopped_observed_today:
                assert dec.should_bet is False
                assert dec.stake_yen == 0
                assert dec.reason == betting.SKIP_DAILY_STOP_LOSS

            state = betting.apply_bet(state, race_date, dec, rules)

            if dec.should_bet:
                assert dec.boat in betting.VALID_BOATS
                assert dec.stake_yen >= rules.unit_yen
                assert dec.stake_yen % rules.unit_yen == 0
                assert dec.stake_yen <= rules.bet_cap_yen
                cap_2pct = int(Decimal(state.bankroll_yen) * Decimal(str(rules.bet_cap_fraction)))
                assert dec.stake_yen <= cap_2pct

                month_totals[ym] += dec.stake_yen
                assert month_totals[ym] == state.monthly_spent_yen
                assert state.monthly_spent_yen <= betting.MONTHLY_BUDGET_HARD_CAP_YEN

                # 返還 (10%) / 的中 / 外れ をランダムに発生させて精算
                roll = rng.random()
                if roll < 0.10:
                    payout = dec.stake_yen  # 返還
                elif roll < 0.10 + 0.90 * (dec.p_star or 0.0):
                    payout = int(round(dec.stake_yen * (dec.odds or 1.0)))
                else:
                    payout = 0
                state = betting.settle_bet(
                    state,
                    race_date,
                    stake_yen=dec.stake_yen,
                    payout_yen=payout,
                    rules=rules,
                )
            else:
                assert dec.boat is None
                assert dec.stake_yen == 0
                assert dec.reason in betting.SKIP_REASONS

    assert all(spent <= 10_000 for spent in month_totals.values())
    assert any(spent > 0 for spent in month_totals.values())


def test_no_pickle_in_betting() -> None:
    path = ROOT / "boatev" / "betting.py"
    assert path.exists(), "boatev/betting.py が未作成です"
    src = path.read_text(encoding="utf-8").lower()
    assert "pickle" not in src
    assert "joblib" not in src


def test_supplementary_state_and_validation_edges() -> None:
    """手動構築 BudgetState の損切り引き継ぎ・残予算非負・早期検証・apply_bet 検証の補足。"""
    rules = betting.BettingRules()
    d = dt.date(2025, 6, 15)

    # 1) 手動構築 BudgetState (daily_pnl_yen=-1000, daily_stopped=False) も停止判定し、
    #    同日中に勝ち精算しても停止ラッチが引き継がれること
    manual_loss = betting.BudgetState(
        bankroll_yen=50_000,
        current_date=d,
        daily_pnl_yen=-1_000,
        daily_stopped=False,
    )
    assert betting.is_daily_stopped(manual_loss, rules) is True
    dec_manual = betting.decide_bet([1], [0.50], [3.0], rules=rules, state=manual_loss, race_date=d)
    assert dec_manual.should_bet is False
    assert dec_manual.reason == betting.SKIP_DAILY_STOP_LOSS

    settled_after_manual = betting.settle_bet(
        manual_loss, d, stake_yen=200, payout_yen=2_000, rules=rules
    )
    assert settled_after_manual.daily_pnl_yen == 800
    assert settled_after_manual.daily_stopped is True
    assert betting.is_daily_stopped(settled_after_manual, rules) is True

    # 2) rules.monthly_yen を下げて既に超過している状態でも remaining_monthly_yen は 0（非負）
    lower_rules = betting.BettingRules(monthly_yen=5_000)
    st_spent_6000 = betting.BudgetState(
        bankroll_yen=50_000,
        current_date=d,
        monthly_spent_yen=6_000,
    )
    assert betting.remaining_monthly_yen(st_spent_6000, lower_rules) == 0
    dec_over_lower = betting.decide_bet(
        [1], [0.50], [3.0], rules=lower_rules, state=st_spent_6000, race_date=d
    )
    assert dec_over_lower.should_bet is False
    assert dec_over_lower.reason == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED

    # 3) decide_bet の明示 bankroll_yen は損切り停止中（早期リターン前）でも不正値を拒否すること
    stopped_state = betting.BudgetState(
        bankroll_yen=50_000,
        current_date=d,
        daily_pnl_yen=-1_000,
        daily_stopped=True,
    )
    for bad_br in (True, False, -1, -0.5, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            betting.decide_bet(
                [1],
                [0.50],
                [3.0],
                rules=rules,
                state=stopped_state,
                race_date=d,
                bankroll_yen=bad_br,  # type: ignore[arg-type]
            )

    # 4) apply_bet で should_bet=True のとき不正な boat や bool stake_yen を拒否すること
    fresh = betting.BudgetState.initial(rules, bankroll_yen=50_000)
    for bad_boat in (None, 0, 7, True):
        with pytest.raises(ValueError):
            betting.apply_bet(
                fresh,
                d,
                betting.BetDecision(should_bet=True, boat=bad_boat, stake_yen=100),  # type: ignore[arg-type]
                rules,
            )
    with pytest.raises(ValueError):
        betting.apply_bet(
            fresh,
            d,
            betting.BetDecision(should_bet=True, boat=1, stake_yen=True),  # type: ignore[arg-type]
            rules,
        )

    # 5) compute_stake_yen に numpy 浮動小数・整数スカラーを渡した場合の正規化確認
    stake_np, f_np = betting.compute_stake_yen(
        np.float64(0.50),  # type: ignore[arg-type]
        np.float64(3.0),  # type: ignore[arg-type]
        np.float64(50_000.0),  # type: ignore[arg-type]
        rules,
        remaining_monthly_yen=np.int64(400),  # type: ignore[arg-type]
    )
    assert stake_np == 400
    assert isinstance(stake_np, int) and not isinstance(stake_np, bool)
    assert isinstance(f_np, float)
