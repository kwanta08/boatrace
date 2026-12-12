"""boatev.betting：買い目決定と資金管理（spec「買い目決定と資金管理」）。

合成勝率 p* と単勝オッズ o から期待値が閾値を超える艇を最大 1 点選別し、
分数ケリー・1 点上限（資金比および上限額）・最小購入単位切り捨て・
月間購入総額上限（10,000 円ハードキャップ）・日次損切りを
不変データクラスと純粋関数として計算する。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
import numbers
import operator
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from boatev.config import Config

MONTHLY_BUDGET_HARD_CAP_YEN: int = 10_000
VALID_BOATS: tuple[int, ...] = (1, 2, 3, 4, 5, 6)

SKIP_DAILY_STOP_LOSS: str = "daily_stop_loss"
SKIP_MONTHLY_BUDGET_EXHAUSTED: str = "monthly_budget_exhausted"
SKIP_NO_VALID_RUNNERS: str = "no_valid_runners"
SKIP_NO_QUALIFYING_CANDIDATE: str = "no_qualifying_candidate"
SKIP_BELOW_MIN_UNIT: str = "below_min_unit"
SKIP_REASONS: tuple[str, ...] = (
    SKIP_DAILY_STOP_LOSS,
    SKIP_MONTHLY_BUDGET_EXHAUSTED,
    SKIP_NO_VALID_RUNNERS,
    SKIP_NO_QUALIFYING_CANDIDATE,
    SKIP_BELOW_MIN_UNIT,
)


def _is_bool(value: object) -> bool:
    if isinstance(value, bool):
        return True
    cls = type(value)
    return cls.__module__.startswith("numpy") and cls.__name__ in ("bool", "bool_")


def _as_exact_int(value: object, name: str) -> int:
    if _is_bool(value) or not isinstance(value, numbers.Integral):
        raise ValueError(f"{name} は整数である必要があります: {value!r}")
    try:
        return operator.index(value)
    except TypeError as e:
        raise ValueError(f"{name} は整数である必要があります: {value!r}") from e


def _as_nonneg_int(value: object, name: str) -> int:
    iv = _as_exact_int(value, name)
    if iv < 0:
        raise ValueError(f"{name} は 0 以上の整数である必要があります: {iv}")
    return iv


def _as_finite_float(value: object, name: str) -> float:
    if _is_bool(value) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} は実数である必要があります: {value!r}")
    fv = float(value)
    if not math.isfinite(fv):
        raise ValueError(f"{name} は有限値である必要があります: {value!r}")
    return fv


def _as_nonneg_bankroll_decimal(value: object, name: str = "bankroll_yen") -> Decimal:
    if _is_bool(value) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} は 0 以上の有限数である必要があります: {value!r}")
    if isinstance(value, numbers.Integral):
        iv = _as_exact_int(value, name)
        if iv < 0:
            raise ValueError(f"{name} は 0 以上である必要があります: {iv}")
        return Decimal(iv)
    fv = float(value)
    if not math.isfinite(fv) or fv < 0.0:
        raise ValueError(f"{name} は 0 以上の有限数である必要があります: {value!r}")
    return Decimal(str(fv))


def _check_date(value: object, name: str = "race_date") -> dt.date:
    if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
        raise ValueError(f"{name} は datetime.date である必要があります: {value!r}")
    return value


def _check_rules(rules: object) -> BettingRules:
    if not isinstance(rules, BettingRules):
        raise ValueError(f"rules は BettingRules である必要があります: {rules!r}")
    return rules


def _check_state(state: object) -> BudgetState:
    if not isinstance(state, BudgetState):
        raise ValueError(f"state は BudgetState である必要があります: {state!r}")
    return state


def _to_1d_list(values: object, name: str) -> list[Any]:
    if isinstance(values, (str, bytes, bytearray, Mapping, AbstractSet)):
        raise ValueError(f"{name} は 1 次元の列である必要があります")
    ndim = getattr(values, "ndim", None)
    if ndim is not None and ndim != 1:
        raise ValueError(f"{name} は 1 次元である必要があります (ndim={ndim})")
    if not isinstance(values, Iterable):
        raise ValueError(f"{name} は反復可能な 1 次元の列である必要があります")
    return list(values)


def _is_missing_number(value: object) -> bool:
    if value is None:
        return True
    if _is_bool(value):
        return False
    if isinstance(value, numbers.Real):
        return math.isnan(float(value))
    return False


@dataclass(frozen=True)
class BettingRules:
    """買い目選別・賭け金計算・予算管理のルール設定。"""

    ev_min: float = 1.10
    p_min: float = 0.05
    odds_max: float = 50.0
    kelly: float = 0.25
    bet_cap_fraction: float = 0.02
    bet_cap_yen: int = 1_000
    unit_yen: int = 100
    monthly_yen: int = 10_000
    daily_stop_fraction: float = 0.10

    def __post_init__(self) -> None:
        ev_min = _as_finite_float(self.ev_min, "ev_min")
        if ev_min < 1.0:
            raise ValueError(f"ev_min は 1.0 以上である必要があります: {ev_min}")

        p_min = _as_finite_float(self.p_min, "p_min")
        if not (0.0 <= p_min <= 1.0):
            raise ValueError(f"p_min は 0.0 以上 1.0 以下である必要があります: {p_min}")

        odds_max = _as_finite_float(self.odds_max, "odds_max")
        if odds_max <= 1.0:
            raise ValueError(f"odds_max は 1.0 より大きい必要があります: {odds_max}")

        kelly = _as_finite_float(self.kelly, "kelly")
        if not (0.0 < kelly <= 1.0):
            raise ValueError(f"kelly は 0.0 より大きく 1.0 以下である必要があります: {kelly}")

        bet_cap_fraction = _as_finite_float(self.bet_cap_fraction, "bet_cap_fraction")
        if not (0.0 < bet_cap_fraction <= 1.0):
            raise ValueError(
                "bet_cap_fraction は 0.0 より大きく 1.0 以下である必要があります: "
                f"{bet_cap_fraction}"
            )

        bet_cap_yen = _as_exact_int(self.bet_cap_yen, "bet_cap_yen")
        if bet_cap_yen < 1:
            raise ValueError(f"bet_cap_yen は 1 以上の整数である必要があります: {bet_cap_yen}")

        unit_yen = _as_exact_int(self.unit_yen, "unit_yen")
        if unit_yen < 1:
            raise ValueError(f"unit_yen は 1 以上の整数である必要があります: {unit_yen}")

        monthly_yen = _as_exact_int(self.monthly_yen, "monthly_yen")
        if not (1 <= monthly_yen <= MONTHLY_BUDGET_HARD_CAP_YEN):
            raise ValueError(
                f"monthly_yen は 1 以上 {MONTHLY_BUDGET_HARD_CAP_YEN} 以下である必要があります: "
                f"{monthly_yen}"
            )

        daily_stop_fraction = _as_finite_float(self.daily_stop_fraction, "daily_stop_fraction")
        if not (0.0 < daily_stop_fraction <= 1.0):
            raise ValueError(
                "daily_stop_fraction は 0.0 より大きく 1.0 以下である必要があります: "
                f"{daily_stop_fraction}"
            )

        object.__setattr__(self, "ev_min", ev_min)
        object.__setattr__(self, "p_min", p_min)
        object.__setattr__(self, "odds_max", odds_max)
        object.__setattr__(self, "kelly", kelly)
        object.__setattr__(self, "bet_cap_fraction", bet_cap_fraction)
        object.__setattr__(self, "bet_cap_yen", bet_cap_yen)
        object.__setattr__(self, "unit_yen", unit_yen)
        object.__setattr__(self, "monthly_yen", monthly_yen)
        object.__setattr__(self, "daily_stop_fraction", daily_stop_fraction)

    @property
    def effective_monthly_yen(self) -> int:
        """ハードキャップ 10,000 円でクランプした実効月予算（円）。"""
        return max(0, min(int(self.monthly_yen), MONTHLY_BUDGET_HARD_CAP_YEN))

    @property
    def daily_stop_loss_yen(self) -> Decimal:
        """日次損切り閾値（円、Decimal 厳密値）。"""
        return Decimal(self.effective_monthly_yen) * Decimal(str(self.daily_stop_fraction))

    @classmethod
    def from_config(cls, cfg: Config) -> BettingRules:
        """Config から BettingRules を生成する。"""
        if not isinstance(cfg, Config):
            raise ValueError(f"cfg は Config である必要があります: {cfg!r}")
        return cls(
            ev_min=cfg.ev_min,
            p_min=cfg.p_min,
            odds_max=cfg.odds_max,
            kelly=cfg.kelly,
            bet_cap_fraction=cfg.bet_cap_fraction,
            bet_cap_yen=cfg.bet_cap_yen,
            unit_yen=cfg.unit_yen,
            monthly_yen=cfg.monthly_yen,
            daily_stop_fraction=cfg.daily_stop_fraction,
        )


@dataclass(frozen=True)
class CandidateBet:
    """選別条件を通過した最有力候補艇。"""

    boat: int
    p_star: float
    odds: float
    ev: float

    def __post_init__(self) -> None:
        boat = _as_exact_int(self.boat, "boat")
        if boat not in VALID_BOATS:
            raise ValueError(f"boat は {VALID_BOATS} のいずれかである必要があります: {boat}")
        p_star = _as_finite_float(self.p_star, "p_star")
        if not (0.0 <= p_star <= 1.0):
            raise ValueError(f"p_star は 0.0 以上 1.0 以下である必要があります: {p_star}")
        odds = _as_finite_float(self.odds, "odds")
        if odds < 1.0:
            raise ValueError(f"odds は 1.0 以上である必要があります: {odds}")
        ev = _as_finite_float(self.ev, "ev")
        if ev < 0.0:
            raise ValueError(f"ev は 0.0 以上である必要があります: {ev}")

        object.__setattr__(self, "boat", boat)
        object.__setattr__(self, "p_star", p_star)
        object.__setattr__(self, "odds", odds)
        object.__setattr__(self, "ev", ev)


@dataclass(frozen=True)
class BudgetState:
    """資金残高・月間購入累計・日次損益と停止ラッチの不変状態。"""

    bankroll_yen: int
    current_date: dt.date | None = None
    monthly_spent_yen: int = 0
    daily_pnl_yen: int = 0
    daily_stopped: bool = False

    def __post_init__(self) -> None:
        bankroll_yen = _as_nonneg_int(self.bankroll_yen, "bankroll_yen")
        if self.current_date is not None:
            _check_date(self.current_date, "current_date")
        monthly_spent_yen = _as_nonneg_int(self.monthly_spent_yen, "monthly_spent_yen")
        daily_pnl_yen = _as_exact_int(self.daily_pnl_yen, "daily_pnl_yen")
        if not isinstance(self.daily_stopped, bool):
            raise ValueError(f"daily_stopped は bool である必要があります: {self.daily_stopped!r}")
        if self.current_date is None and (
            monthly_spent_yen != 0 or daily_pnl_yen != 0 or self.daily_stopped
        ):
            raise ValueError(
                "current_date が None の初期状態では monthly_spent_yen=0, "
                "daily_pnl_yen=0, daily_stopped=False である必要があります"
            )

        object.__setattr__(self, "bankroll_yen", bankroll_yen)
        object.__setattr__(self, "monthly_spent_yen", monthly_spent_yen)
        object.__setattr__(self, "daily_pnl_yen", daily_pnl_yen)

    @classmethod
    def initial(cls, rules: BettingRules, *, bankroll_yen: int | None = None) -> BudgetState:
        """初期の BudgetState を生成する（bankroll_yen 省略時は実効月予算）。"""
        _check_rules(rules)
        init_bankroll = (
            rules.effective_monthly_yen
            if bankroll_yen is None
            else _as_nonneg_int(bankroll_yen, "bankroll_yen")
        )
        return cls(bankroll_yen=init_bankroll)


@dataclass(frozen=True)
class BetDecision:
    """1 レースに対する買い目決定結果（見送り時は should_bet=False と reason を持つ）。"""

    should_bet: bool
    boat: int | None
    stake_yen: int
    p_star: float | None = None
    odds: float | None = None
    ev: float | None = None
    kelly_f: float | None = None
    reason: str | None = None


def _kelly_fraction_decimal(p_star: object, odds: object, kelly: object) -> Decimal:
    p = _as_finite_float(p_star, "p_star")
    if not (0.0 <= p <= 1.0):
        raise ValueError(f"p_star は 0.0 以上 1.0 以下である必要があります: {p}")

    o = _as_finite_float(odds, "odds")
    if o < 1.0:
        raise ValueError(f"odds は 1.0 以上である必要があります: {o}")

    k = _as_finite_float(kelly, "kelly")
    if not (0.0 < k <= 1.0):
        raise ValueError(f"kelly は 0.0 より大きく 1.0 以下である必要があります: {k}")

    p_dec = Decimal(str(p))
    o_dec = Decimal(str(o))
    ev_dec = p_dec * o_dec
    if o_dec <= Decimal(1) or ev_dec <= Decimal(1):
        return Decimal(0)

    k_dec = Decimal(str(k))
    return (k_dec * (ev_dec - Decimal(1))) / (o_dec - Decimal(1))


def kelly_fraction(p_star: float, odds: float, kelly: float) -> float:
    """分数ケリー比率 f = k * (p* * o - 1) / (o - 1) を返す（元返し・EV <= 1 は 0.0）。"""
    return float(_kelly_fraction_decimal(p_star, odds, kelly))


def _extract_valid_runners(
    boats: Sequence[int] | Any,
    p_star: Sequence[float | None] | Any,
    odds: Sequence[float | None] | Any,
    mask: Sequence[bool] | Any | None = None,
) -> list[tuple[int, float, float, Decimal, Decimal]]:
    boats_list = _to_1d_list(boats, "boats")
    p_list = _to_1d_list(p_star, "p_star")
    odds_list = _to_1d_list(odds, "odds")

    n = len(boats_list)
    if len(p_list) != n or len(odds_list) != n:
        raise ValueError(
            f"boats ({n}), p_star ({len(p_list)}), odds ({len(odds_list)}) の長さが一致しません"
        )

    mask_list: list[Any] | None = None
    if mask is not None:
        mask_list = _to_1d_list(mask, "mask")
        if len(mask_list) != n:
            raise ValueError(f"mask ({len(mask_list)}) の長さが boats ({n}) と一致しません")

    valid_runners: list[tuple[int, float, float, Decimal, Decimal]] = []
    seen_boats: set[int] = set()

    for i in range(n):
        if mask_list is not None:
            m_val = mask_list[i]
            if not _is_bool(m_val):
                raise ValueError(f"mask[{i}] は bool である必要があります: {m_val!r}")
            if not bool(m_val):
                continue

        p_raw = p_list[i]
        o_raw = odds_list[i]
        if _is_missing_number(p_raw) or _is_missing_number(o_raw):
            continue

        boat = _as_exact_int(boats_list[i], f"boats[{i}]")
        if boat not in VALID_BOATS:
            raise ValueError(f"boats[{i}] は {VALID_BOATS} のいずれかである必要があります: {boat}")
        if boat in seen_boats:
            raise ValueError(f"同一レース内で艇番が重複しています: {boat}")
        seen_boats.add(boat)

        p_val = _as_finite_float(p_raw, f"p_star[{i}]")
        if not (0.0 <= p_val <= 1.0):
            raise ValueError(f"p_star[{i}] は 0.0 以上 1.0 以下である必要があります: {p_val}")

        o_val = _as_finite_float(o_raw, f"odds[{i}]")
        if o_val < 1.0:
            raise ValueError(f"odds[{i}] は 1.0 以上である必要があります: {o_val}")

        p_dec = Decimal(str(p_val))
        ev_dec = p_dec * Decimal(str(o_val))
        valid_runners.append((boat, p_val, o_val, p_dec, ev_dec))

    return valid_runners


def _select_from_valid_runners(
    valid_runners: list[tuple[int, float, float, Decimal, Decimal]],
    rules: BettingRules,
) -> CandidateBet | None:
    p_min_dec = Decimal(str(rules.p_min))
    odds_max_dec = Decimal(str(rules.odds_max))
    ev_min_dec = Decimal(str(rules.ev_min))

    best_key: tuple[Decimal, Decimal, int] | None = None
    best_cand: CandidateBet | None = None

    for boat, p_val, o_val, p_dec, ev_dec in valid_runners:
        o_dec = Decimal(str(o_val))
        if p_dec < p_min_dec or o_dec > odds_max_dec or o_dec <= Decimal(1) or ev_dec < ev_min_dec:
            continue

        key = (ev_dec, p_dec, -boat)
        if best_key is None or key > best_key:
            best_key = key
            best_cand = CandidateBet(boat=boat, p_star=p_val, odds=o_val, ev=float(ev_dec))

    return best_cand


def select_candidate(
    boats: Sequence[int] | Any,
    p_star: Sequence[float | None] | Any,
    odds: Sequence[float | None] | Any,
    rules: BettingRules,
    *,
    mask: Sequence[bool] | Any | None = None,
) -> CandidateBet | None:
    """有効艇から条件を満たす最大 EV の 1 艇を選ぶ（候補なしは None）。"""
    _check_rules(rules)
    valid_runners = _extract_valid_runners(boats, p_star, odds, mask=mask)
    return _select_from_valid_runners(valid_runners, rules)


def compute_stake_yen(
    p_star: float,
    odds: float,
    bankroll_yen: int | float,
    rules: BettingRules,
    *,
    remaining_monthly_yen: int | None = None,
) -> tuple[int, float]:
    """ケリー額に各上限と単位切り捨てを適用し (stake_yen, kelly_f) を返す。"""
    _check_rules(rules)
    bankroll_dec = _as_nonneg_bankroll_decimal(bankroll_yen, "bankroll_yen")
    rem_int: int | None = None
    if remaining_monthly_yen is not None:
        rem_int = _as_nonneg_int(remaining_monthly_yen, "remaining_monthly_yen")

    f_dec = _kelly_fraction_decimal(p_star, odds, rules.kelly)
    f_float = float(f_dec)
    if f_dec <= 0 or bankroll_dec <= 0:
        return 0, f_float

    p_dec = Decimal(str(float(p_star)))
    o_dec = Decimal(str(float(odds)))
    k_dec = Decimal(str(rules.kelly))
    raw_kelly_dec = (bankroll_dec * k_dec * (p_dec * o_dec - Decimal(1))) / (o_dec - Decimal(1))
    cap_frac_dec = bankroll_dec * Decimal(str(rules.bet_cap_fraction))
    cap_yen_dec = Decimal(rules.bet_cap_yen)

    capped_dec = min(raw_kelly_dec, cap_frac_dec, cap_yen_dec)
    if rem_int is not None:
        capped_dec = min(capped_dec, Decimal(min(rem_int, MONTHLY_BUDGET_HARD_CAP_YEN)))

    if capped_dec <= 0:
        return 0, f_float

    stake_yen = (int(capped_dec) // rules.unit_yen) * rules.unit_yen
    return stake_yen, f_float


def is_daily_stopped(state: BudgetState, rules: BettingRules) -> bool:
    """当日損切り停止状態（ラッチ済み、または当日の実現損失が閾値以上）かを返す。"""
    _check_state(state)
    _check_rules(rules)
    return bool(state.daily_stopped or (Decimal(-state.daily_pnl_yen) >= rules.daily_stop_loss_yen))


def remaining_monthly_yen(state: BudgetState, rules: BettingRules) -> int:
    """当月の残り購入可能枠（円、非負）を返す。"""
    _check_state(state)
    _check_rules(rules)
    return max(0, rules.effective_monthly_yen - state.monthly_spent_yen)


def advance_date(state: BudgetState, race_date: dt.date, rules: BettingRules) -> BudgetState:
    """race_date まで日付を進め、日替わり・月替わりに応じてカウンタをリセットした状態を返す。"""
    _check_state(state)
    _check_date(race_date, "race_date")
    _check_rules(rules)

    if state.current_date is None:
        return dataclasses.replace(state, current_date=race_date)

    if race_date < state.current_date:
        raise ValueError(
            f"race_date ({race_date}) が state.current_date ({state.current_date}) より過去です"
        )

    if race_date == state.current_date:
        return state

    if (race_date.year, race_date.month) == (state.current_date.year, state.current_date.month):
        return BudgetState(
            bankroll_yen=state.bankroll_yen,
            current_date=race_date,
            monthly_spent_yen=state.monthly_spent_yen,
            daily_pnl_yen=0,
            daily_stopped=False,
        )

    return BudgetState(
        bankroll_yen=state.bankroll_yen,
        current_date=race_date,
        monthly_spent_yen=0,
        daily_pnl_yen=0,
        daily_stopped=False,
    )


def decide_bet(
    boats: Sequence[int] | Any,
    p_star: Sequence[float | None] | Any,
    odds: Sequence[float | None] | Any,
    *,
    rules: BettingRules,
    state: BudgetState,
    race_date: dt.date,
    mask: Sequence[bool] | Any | None = None,
    bankroll_yen: int | None = None,
) -> BetDecision:
    """1 レースの買い目と賭け金を決定する（入力 state は変更しない）。"""
    _check_rules(rules)
    _check_state(state)
    _check_date(race_date, "race_date")
    if bankroll_yen is not None:
        _as_nonneg_bankroll_decimal(bankroll_yen, "bankroll_yen")

    advanced = advance_date(state, race_date, rules)
    valid_runners = _extract_valid_runners(boats, p_star, odds, mask=mask)

    if is_daily_stopped(advanced, rules):
        return BetDecision(
            should_bet=False,
            boat=None,
            stake_yen=0,
            reason=SKIP_DAILY_STOP_LOSS,
        )

    rem_monthly = remaining_monthly_yen(advanced, rules)
    if rem_monthly < rules.unit_yen:
        return BetDecision(
            should_bet=False,
            boat=None,
            stake_yen=0,
            reason=SKIP_MONTHLY_BUDGET_EXHAUSTED,
        )

    if not valid_runners:
        return BetDecision(
            should_bet=False,
            boat=None,
            stake_yen=0,
            reason=SKIP_NO_VALID_RUNNERS,
        )

    cand = _select_from_valid_runners(valid_runners, rules)
    if cand is None:
        return BetDecision(
            should_bet=False,
            boat=None,
            stake_yen=0,
            reason=SKIP_NO_QUALIFYING_CANDIDATE,
        )

    effective_bankroll: int | float = (
        advanced.bankroll_yen if bankroll_yen is None else bankroll_yen
    )
    stake_yen, kelly_f = compute_stake_yen(
        cand.p_star,
        cand.odds,
        effective_bankroll,
        rules,
        remaining_monthly_yen=rem_monthly,
    )
    if stake_yen < rules.unit_yen:
        return BetDecision(
            should_bet=False,
            boat=None,
            stake_yen=0,
            p_star=cand.p_star,
            odds=cand.odds,
            ev=cand.ev,
            kelly_f=kelly_f,
            reason=SKIP_BELOW_MIN_UNIT,
        )

    return BetDecision(
        should_bet=True,
        boat=cand.boat,
        stake_yen=stake_yen,
        p_star=cand.p_star,
        odds=cand.odds,
        ev=cand.ev,
        kelly_f=kelly_f,
        reason=None,
    )


def apply_bet(
    state: BudgetState,
    race_date: dt.date,
    decision: BetDecision,
    rules: BettingRules,
) -> BudgetState:
    """買い目決定を購入累計に反映した新しい BudgetState を返す。"""
    _check_state(state)
    _check_date(race_date, "race_date")
    if not isinstance(decision, BetDecision):
        raise ValueError(f"decision は BetDecision である必要があります: {decision!r}")
    if not isinstance(decision.should_bet, bool):
        raise ValueError(
            f"decision.should_bet は bool である必要があります: {decision.should_bet!r}"
        )
    _check_rules(rules)

    advanced = advance_date(state, race_date, rules)
    if not decision.should_bet:
        stake_skip = _as_exact_int(decision.stake_yen, "decision.stake_yen")
        if stake_skip != 0 or decision.boat is not None:
            raise ValueError(
                "should_bet=False のときは boat=None かつ stake_yen=0 である必要があります"
            )
        return advanced

    if is_daily_stopped(advanced, rules):
        raise ValueError("日次損切り停止中は買い目を適用できません")

    boat = _as_exact_int(decision.boat, "decision.boat")
    if boat not in VALID_BOATS:
        raise ValueError(f"decision.boat は {VALID_BOATS} のいずれかである必要があります: {boat}")

    stake = _as_exact_int(decision.stake_yen, "decision.stake_yen")
    if stake < rules.unit_yen or stake % rules.unit_yen != 0:
        raise ValueError(
            f"decision.stake_yen ({stake}) は unit_yen ({rules.unit_yen}) の"
            "正の整数倍である必要があります"
        )
    if stake > rules.bet_cap_yen:
        raise ValueError(
            f"decision.stake_yen ({stake}) が bet_cap_yen ({rules.bet_cap_yen}) を超えています"
        )

    new_monthly_spent = advanced.monthly_spent_yen + stake
    if new_monthly_spent > rules.effective_monthly_yen:
        raise ValueError(
            f"月間購入累計 ({new_monthly_spent}) が上限 ({rules.effective_monthly_yen}) を超えます"
        )

    return dataclasses.replace(advanced, monthly_spent_yen=new_monthly_spent)


def settle_bet(
    state: BudgetState,
    race_date: dt.date,
    stake_yen: int,
    payout_yen: int,
    rules: BettingRules,
) -> BudgetState:
    """レース結果（払戻・返還・外れ）を精算し、残高・日次損益・損切りラッチを更新した状態を返す。"""
    _check_state(state)
    _check_date(race_date, "race_date")
    _check_rules(rules)
    stake = _as_nonneg_int(stake_yen, "stake_yen")
    payout = _as_nonneg_int(payout_yen, "payout_yen")

    advanced = advance_date(state, race_date, rules)
    was_stopped = is_daily_stopped(advanced, rules)

    net_pnl = payout - stake
    new_bankroll = max(0, advanced.bankroll_yen + net_pnl)
    new_daily_pnl = advanced.daily_pnl_yen + net_pnl
    stopped = bool(was_stopped or (Decimal(-new_daily_pnl) >= rules.daily_stop_loss_yen))

    return dataclasses.replace(
        advanced,
        bankroll_yen=new_bankroll,
        daily_pnl_yen=new_daily_pnl,
        daily_stopped=stopped,
    )
