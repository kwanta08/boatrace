"""boatev.backtest：時系列単勝バックテスト・指標集計・比較対象・ゲート 1 一度だけ実行機構。

段階 1（``model.load_fundamental``）・段階 2（``blend.load_blend``）の勝率予測と
フェーズ 9（``betting.decide_bet -> apply_bet -> settle_bet``）の買い目決定・資金管理を、
``(race_date, close_time, race_id)`` の時系列順に適用し、``payouts``（``bet_type="win"``）の
実払戻ベースで 5 戦略（ゲート 1 判定用の上限なし ``model_blend_uncapped``・
月 1 万円上限ありの提案手法 ``model_blend``（参考）・均等買い ``flat_all``・1 号艇買い ``boat1``・
市場勝率のみ ``market_q``）を同一評価レース集合で公平比較する。

``model_blend_uncapped`` は ``model_blend`` と同じ p*・買い目選別・賭け金計算・実払戻規則で、
月予算上限と日次損切りだけを外した仮想資金の評価（2026-12-14 決定）。上限外しはこのモジュールの
中だけにあり、``betting``・``config`` の上限（月 1 万円・日次損切り）は変えない。

あわせてテスト期間（``--period test``）のゲート 1 判定を ``model_blend_uncapped`` で一度だけ実行し、
``gate1_judgment.json`` を排他作成（``O_CREAT | O_EXCL``）して再実行を事前拒否する。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import math
import numbers
import operator
import os
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow as pa

from boatev import betting, blend, features, model, parse, split, train
from boatev.config import Config

EXIT_OK: int = 0
EXIT_ERRORS: int = 1
EXIT_USAGE: int = 2
EXIT_INTERRUPTED: int = 130

FINAL_SNAPSHOT: str = "final"
WIN_BET_TYPE: str = "win"

GATE1_RECORD_FILE: str = "gate1_judgment.json"
GATE1_FORMAT: str = "boatev.gate1/2"
GATE1_MIN_RETURN_RATE: float = 1.05
GATE1_MIN_BET_COUNT: int = 1_000
GATE1_MIN_CI_LOWER: float = 0.95

DEFAULT_BOOTSTRAP_RESAMPLES: int = 10_000
DEFAULT_BOOTSTRAP_SEED: int = 42
DEFAULT_CI_LEVEL: float = 0.95
BOOTSTRAP_CHUNK_TARGET_ELEMS: int = 2_000_000

DEFAULT_ODDS_BANDS: tuple[tuple[str, float, float | None], ...] = (
    ("1.0-2.0", 1.0, 2.0),
    ("2.0-5.0", 2.0, 5.0),
    ("5.0-10.0", 5.0, 10.0),
    ("10.0-20.0", 10.0, 20.0),
    ("20.0-50.0", 20.0, 50.0),
    ("50.0+", 50.0, None),
)

STRATEGY_MODEL_BLEND_UNCAPPED: str = "model_blend_uncapped"
STRATEGY_MODEL_BLEND: str = "model_blend"
STRATEGY_FLAT_ALL: str = "flat_all"
STRATEGY_BOAT1: str = "boat1"
STRATEGY_MARKET_Q: str = "market_q"
# ゲート 1 を判定する戦略（月予算上限・日次損切りなしの仮想資金）。model_blend は参考。
STRATEGY_GATE1: str = STRATEGY_MODEL_BLEND_UNCAPPED
STRATEGY_ORDER: tuple[str, ...] = (
    STRATEGY_MODEL_BLEND_UNCAPPED,
    STRATEGY_MODEL_BLEND,
    STRATEGY_FLAT_ALL,
    STRATEGY_BOAT1,
    STRATEGY_MARKET_Q,
)

_STRATEGY_META: dict[str, tuple[str, str, bool]] = {
    STRATEGY_MODEL_BLEND_UNCAPPED: (
        "提案手法・上限なし（ゲート1判定用）",
        "model_blend と同じ p*・EV 選別・分数ケリー・1 点上限で、月予算上限・日次損切りなしの"
        "仮想資金（払戻で増減）。ゲート 1 の判定に使う",
        False,
    ),
    STRATEGY_MODEL_BLEND: (
        "提案手法（段階1+2合成）",
        "段階1勝率 p と市場勝率 q の対数重み付け合成 p* に EV 選別と分数ケリー・予算管理を適用"
        "（参考：月 1 万円上限・日次損切りあり。ゲート 1 の判定には使わない）",
        True,
    ),
    STRATEGY_FLAT_ALL: (
        "均等買い（全有効艇）",
        "全有効艇（欠場除外後）に毎回固定単位額を賭ける比較基準（資金管理・EV 選別なし）",
        False,
    ),
    STRATEGY_BOAT1: (
        "1号艇買い（毎回定額）",
        "1号艇が有効艇の全レースで1号艇に固定単位額を賭ける比較基準（資金管理・EV 選別なし）",
        False,
    ),
    STRATEGY_MARKET_Q: (
        "市場勝率 q のみ（EV判定）",
        "市場勝率 q のみ（α=0, β=1 相当）を提案手法と同一の買い目決定・資金管理ルールに適用",
        True,
    ),
}

# 資金（残高）を持つ戦略。最大ドローダウンを残高ベース（0 でクランプ、率あり）で出す。
_BANKROLL_STRATEGIES: frozenset[str] = frozenset(
    {STRATEGY_MODEL_BLEND_UNCAPPED, STRATEGY_MODEL_BLEND, STRATEGY_MARKET_Q}
)
# 上限なし戦略で起こりうる見送り理由（月予算・日次損切りは見ないので含めない）。
_UNCAPPED_SKIP_REASONS: tuple[str, ...] = (
    betting.SKIP_NO_VALID_RUNNERS,
    betting.SKIP_NO_QUALIFYING_CANDIDATE,
    betting.SKIP_BELOW_MIN_UNIT,
)

# 単勝特払い：払戻が 100 円あたり 70 円（通常の単勝の最低は 100 円）。2026-12-21 決定。
WIN_TOKUBARAI_PER100: int = 70
MIN_WIN_PAYOUT_PER100: int = 100

_REFUND_STATUSES: frozenset[str] = frozenset({"K", "F", "L"})
_ALLOWED_STATUSES: frozenset[str | None] = frozenset({None, "K", "F", "L", "S"})
_WIN_COMBO_TO_BOAT: dict[str, int] = {str(b): b for b in betting.VALID_BOATS}

_RESULT_READ_COLUMNS: tuple[str, ...] = ("race_id", "boat", "finish", "status")
_RACE_READ_COLUMNS: tuple[str, ...] = ("race_id", "date", "close_time", "canceled")
_ODDS_READ_COLUMNS: tuple[str, ...] = ("race_id", "boat", "snapshot", "odds")
_PAYOUT_READ_COLUMNS: tuple[str, ...] = ("race_id", "bet_type", "combo", "payout_yen")


class BacktestDataError(Exception):
    """バックテスト入力データの不整合・払戻欠落・JSON 変換不能などのデータ異常。"""


class Gate1AlreadyExecutedError(Exception):
    """テスト期間（ゲート 1）の判定記録が既に存在するため再実行を拒否する例外。"""

    def __init__(
        self,
        record_path: Path,
        existing: Mapping[str, Any] | None = None,
        message: str | None = None,
    ) -> None:
        self.record_path: Path = Path(record_path)
        self.existing: dict[str, Any] | None = (
            dict(existing) if isinstance(existing, Mapping) else None
        )
        msg = (
            message or f"ゲート 1 の判定記録が既に存在するため再実行できません: {self.record_path}"
        )
        super().__init__(msg)


class TestPeriodOverlapError(ValueError):
    """カスタム期間（--from / --to）がテスト期間と 1 日でも重複している場合の例外。"""


@dataclass(frozen=True)
class RaceData:
    """1 レース分の評価対象データ（欠場 K 除外後の有効艇のみを保持）。"""

    race_id: str
    race_date: dt.date
    close_time: dt.time | None
    boats: tuple[int, ...]
    boat_status: tuple[str | None, ...]
    p_model: tuple[float, ...]
    q_market: tuple[float, ...]
    p_star: tuple[float, ...]
    odds: tuple[float, ...]
    won: tuple[bool, ...]
    win_payouts_by_boat: Mapping[int, int]


@dataclass(frozen=True)
class BetRecord:
    """1 投票分の明細レコード（確定ベットおよび返還ベット）。"""

    strategy: str
    race_id: str
    race_date: dt.date
    close_time: dt.time | None
    boat: int
    p_model: float
    q_market: float
    p_star: float
    odds: float
    ev: float
    kelly_f: float | None
    stake_yen: int
    payout_yen: int
    net_profit_yen: int
    is_hit: bool
    is_refund: bool
    bankroll_after_yen: int | None


@dataclass(frozen=True)
class BootstrapCI:
    """レース単位ブートストラップによる回収率の信頼区間。"""

    lower: float | None
    upper: float | None
    n_resamples: int
    seed: int
    ci_level: float
    n_races_used: int


@dataclass(frozen=True)
class MonthlyStats:
    """カレンダー月（YYYY-MM）ごとの成績集計。"""

    month: str
    race_count: int
    bet_count: int
    hit_count: int
    refund_count: int
    total_stake_yen: int
    total_payout_yen: int
    net_profit_yen: int
    return_rate: float | None
    hit_rate: float | None


@dataclass(frozen=True)
class OddsBandStats:
    """単勝オッズ帯ごとの確定ベット成績集計。"""

    band: str
    lower: float
    upper: float | None
    bet_count: int
    hit_count: int
    total_stake_yen: int
    total_payout_yen: int
    net_profit_yen: int
    return_rate: float | None
    hit_rate: float | None


@dataclass(frozen=True)
class StrategyResult:
    """1 戦略分のバックテスト集計結果。"""

    name: str
    label: str
    description: str
    uses_budget_rules: bool
    race_count: int
    bet_count: int
    hit_count: int
    refund_count: int
    total_stake_yen: int
    total_payout_yen: int
    net_profit_yen: int
    return_rate: float | None
    hit_rate: float | None
    max_drawdown_yen: int
    max_drawdown_rate: float | None
    bootstrap_ci: BootstrapCI
    monthly: tuple[MonthlyStats, ...]
    odds_bands: tuple[OddsBandStats, ...]
    bets: tuple[BetRecord, ...]
    # 見送り理由（betting.SKIP_* の値）→ 件数。買い目選別を通さない定額戦略は空。
    skip_counts: Mapping[str, int] = dataclasses.field(default_factory=dict)
    # 最後に賭けた（返還を含む）レースの日。賭けが 0 件なら None。
    last_bet_date: dt.date | None = None


@dataclass(frozen=True)
class Gate1Result:
    """ゲート 1（テスト期間 12 か月）の合否判定結果。``strategy`` は判定した戦略名。"""

    strategy: str
    passed: bool
    verdict: str
    checks: Mapping[str, bool]
    thresholds: Mapping[str, float | int]
    actuals: Mapping[str, float | int | None]


@dataclass(frozen=True)
class BacktestResult:
    """バックテスト全体の実行結果・出所情報・全戦略成績・ゲート 1 判定。"""

    period_name: str
    start_date: dt.date
    end_date: dt.date
    executed_at: str
    initial_bankroll_yen: int
    virtual_bankroll_yen: int
    model_sha256: str
    temperature: float
    alpha: float
    beta: float
    rules: betting.BettingRules
    data_summary: Mapping[str, Any]
    log_loss: Mapping[str, float]
    strategies: Mapping[str, StrategyResult]
    gate1: Gate1Result | None


# ---------------------------------------------------------------- 入力検証ヘルパー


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


def _check_date(value: object, name: str) -> dt.date:
    if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
        raise ValueError(f"{name} は datetime.date である必要があります: {value!r}")
    return value


# ---------------------------------------------------------------- 純粋計算関数


def is_win_tokubarai(win_payouts_by_boat: Mapping[int, int]) -> bool:
    """単勝特払いのレースか判定する（辞書が 1 艇だけで値が 70 なら True）。

    70 が無く全値が 100 以上なら False。70 と他の艇の混在・70 以外の 1〜99・正の整数でない値は
    ``BacktestDataError``（推測で精算しない）。
    """
    if not isinstance(win_payouts_by_boat, Mapping):
        raise BacktestDataError("win_payouts_by_boat はマッピングである必要があります")
    values: list[int] = []
    for boat, raw in win_payouts_by_boat.items():
        if _is_bool(raw) or not isinstance(raw, numbers.Integral) or int(raw) <= 0:
            raise BacktestDataError(f"艇 {boat} の単勝払戻額が不正です: {raw!r}")
        values.append(int(raw))
    if WIN_TOKUBARAI_PER100 in values:
        if len(values) != 1:
            raise BacktestDataError(
                f"単勝特払い（{WIN_TOKUBARAI_PER100} 円）が他の艇の払戻と混在しています: "
                f"{dict(win_payouts_by_boat)!r}"
            )
        return True
    if any(v < MIN_WIN_PAYOUT_PER100 for v in values):
        raise BacktestDataError(
            f"単勝払戻額が {MIN_WIN_PAYOUT_PER100} 円未満（特払い "
            f"{WIN_TOKUBARAI_PER100} 円以外）です: "
            f"{dict(win_payouts_by_boat)!r}"
        )
    return False


def resolve_win_payout_yen(
    stake_yen: int,
    boat: int,
    *,
    win_payouts_by_boat: Mapping[int, int],
    race_canceled: bool = False,
    boat_status: str | None = None,
) -> tuple[int, bool, bool]:
    """単勝 1 投票の実払戻額を解決し ``(payout_yen, is_hit, is_refund)`` を返す。

    - 中止（``race_canceled=True``）または返還欠場（``boat_status in ("K", "F", "L")``）は返還。
    - 返還対象外かつ単勝特払いのレース（``is_win_tokubarai``）は、買った艇によらず
      ``stake * 70 // 100`` を払い戻す（返還ではなく通常の精算）。
      ``is_hit`` は 1 着艇（辞書にある艇）だけ True。
    - 返還対象外かつ ``boat in win_payouts_by_boat``（同着複数 1 着を含む）は的中。
    - それ以外（2 着以下・スタート後失格 ``"S"``）は外れ（0 円）。
    """
    stake = _as_nonneg_int(stake_yen, "stake_yen")
    b = _as_exact_int(boat, "boat")
    if b not in betting.VALID_BOATS:
        raise ValueError(f"boat は {betting.VALID_BOATS} のいずれかである必要があります: {b}")
    if not isinstance(race_canceled, bool):
        raise ValueError(f"race_canceled は bool である必要があります: {race_canceled!r}")
    if boat_status not in _ALLOWED_STATUSES:
        raise ValueError(f"未知の boat_status です: {boat_status!r}")
    if not isinstance(win_payouts_by_boat, Mapping):
        raise ValueError("win_payouts_by_boat はマッピングである必要があります")

    if race_canceled or boat_status in _REFUND_STATUSES:
        return stake, False, True

    if is_win_tokubarai(win_payouts_by_boat):
        return (stake * WIN_TOKUBARAI_PER100) // 100, b in win_payouts_by_boat, False

    if b in win_payouts_by_boat:
        raw_pay = win_payouts_by_boat[b]
        if _is_bool(raw_pay) or not isinstance(raw_pay, numbers.Integral) or int(raw_pay) <= 0:
            raise BacktestDataError(f"艇 {b} の単勝払戻額が不正です: {raw_pay!r}")
        payout_yen = (stake * int(raw_pay)) // 100
        return payout_yen, True, False

    return 0, False, False


def sort_races_chronologically(races: Sequence[RaceData]) -> list[RaceData]:
    """``(race_date, close_time is None, close_time, race_id)`` 昇順の新しいリストを返す。"""
    return sorted(
        races,
        key=lambda r: (
            r.race_date,
            r.close_time is None,
            r.close_time if r.close_time is not None else dt.time.min,
            r.race_id,
        ),
    )


def odds_band_label(odds: float) -> str:
    """単勝オッズ（1.0 以上の有限値）を ``DEFAULT_ODDS_BANDS`` の区分名に分類する。

    ``"20.0-50.0"`` は上限 ``50.0`` を含む閉区間 ``[20.0, 50.0]`` とし、
    ``50.0`` 超のみ ``"50.0+"`` に分類する。
    """
    o = _as_finite_float(odds, "odds")
    if o < 1.0:
        raise ValueError(f"odds は 1.0 以上である必要があります: {o}")
    if o < 2.0:
        return "1.0-2.0"
    if o < 5.0:
        return "2.0-5.0"
    if o < 10.0:
        return "5.0-10.0"
    if o < 20.0:
        return "10.0-20.0"
    if o <= 50.0:
        return "20.0-50.0"
    return "50.0+"


def compute_max_drawdown(
    initial_bankroll_yen: int,
    race_net_pnls: Sequence[int],
    *,
    clamp_zero: bool = True,
) -> tuple[int, float | None]:
    """レース決済単位の損益列から最大ドローダウン ``(max_drawdown_yen, max_drawdown_rate)`` を返す。

    - ``clamp_zero=True``（資金管理あり戦略）：初期残高 ``initial_bankroll_yen`` から開始し、
      各レース後に ``max(0, equity + pnl)`` で更新して円額とピーク比の両方を返す。
    - ``clamp_zero=False``（定額ベースライン）：初期値 0 からの非クランプ累積損益で DD 円額のみを
      算出し、率は ``None`` を返す。
    """
    init_bankroll = _as_nonneg_int(initial_bankroll_yen, "initial_bankroll_yen")
    if not isinstance(clamp_zero, bool):
        raise ValueError(f"clamp_zero は bool である必要があります: {clamp_zero!r}")
    pnls = [_as_exact_int(v, "race_net_pnl") for v in race_net_pnls]

    if not pnls:
        return (0, 0.0) if clamp_zero else (0, None)

    if clamp_zero:
        equity = init_bankroll
        peak = equity
        max_dd_yen = 0
        max_dd_rate = 0.0
        for pnl in pnls:
            equity = max(0, equity + pnl)
            if equity > peak:
                peak = equity
            dd_yen = peak - equity
            if dd_yen > max_dd_yen:
                max_dd_yen = dd_yen
            dd_rate = (dd_yen / peak) if peak > 0 else 0.0
            if dd_rate > max_dd_rate:
                max_dd_rate = dd_rate
        return max_dd_yen, float(max_dd_rate)

    equity = 0
    peak = 0
    max_dd_yen = 0
    for pnl in pnls:
        equity += pnl
        if equity > peak:
            peak = equity
        dd_yen = peak - equity
        if dd_yen > max_dd_yen:
            max_dd_yen = dd_yen
    return max_dd_yen, None


def bootstrap_return_rate_ci(
    race_stake_payouts: Sequence[tuple[int, int]],
    *,
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    ci_level: float = DEFAULT_CI_LEVEL,
) -> BootstrapCI:
    """確定ベットがあるレースの ``(stake_yen, payout_yen)`` 列から回収率の信頼区間を算出する。

    ``BOOTSTRAP_CHUNK_TARGET_ELEMS`` に基づきリサンプルをチャンク分割して集計するため、
    数万レース × 10,000 回でも省メモリかつシード決定的に動作する。
    """
    n_res = _as_exact_int(n_resamples, "n_resamples")
    if n_res < 1:
        raise ValueError(f"n_resamples は 1 以上である必要があります: {n_res}")
    seed_int = _as_exact_int(seed, "seed")
    level = _as_finite_float(ci_level, "ci_level")
    if not (0.0 < level < 1.0):
        raise ValueError(f"ci_level は (0, 1) の範囲である必要があります: {level}")

    checked_pairs: list[tuple[int, int]] = []
    for i, pair in enumerate(race_stake_payouts):
        if len(pair) != 2:
            raise ValueError(f"race_stake_payouts[{i}] は長さ 2 のタプルである必要があります")
        s = _as_exact_int(pair[0], f"stake[{i}]")
        p = _as_nonneg_int(pair[1], f"payout[{i}]")
        if s <= 0:
            raise ValueError(f"stake[{i}] は正の整数である必要があります: {s}")
        checked_pairs.append((s, p))

    m = len(checked_pairs)
    if m == 0:
        return BootstrapCI(
            lower=None,
            upper=None,
            n_resamples=n_res,
            seed=seed_int,
            ci_level=level,
            n_races_used=0,
        )
    if m == 1:
        s0, p0 = checked_pairs[0]
        ratio = float(p0) / float(s0)
        return BootstrapCI(
            lower=ratio,
            upper=ratio,
            n_resamples=n_res,
            seed=seed_int,
            ci_level=level,
            n_races_used=1,
        )

    stakes = np.asarray([s for s, _ in checked_pairs], dtype=np.float64)
    payouts = np.asarray([p for _, p in checked_pairs], dtype=np.float64)
    rng = np.random.default_rng(seed_int)
    target_elems = max(1, int(BOOTSTRAP_CHUNK_TARGET_ELEMS))
    chunk_size = max(1, min(n_res, target_elems // m))
    ratios = np.empty(n_res, dtype=np.float64)
    done = 0
    while done < n_res:
        cur = min(chunk_size, n_res - done)
        idx = rng.integers(0, m, size=(cur, m))
        ratios[done : done + cur] = payouts[idx].sum(axis=1) / stakes[idx].sum(axis=1)
        done += cur

    alpha_pct = ((1.0 - level) / 2.0) * 100.0
    lo, hi = np.percentile(ratios, [alpha_pct, 100.0 - alpha_pct])
    return BootstrapCI(
        lower=float(lo),
        upper=float(hi),
        n_resamples=n_res,
        seed=seed_int,
        ci_level=level,
        n_races_used=m,
    )


def evaluate_gate1(strategy: StrategyResult) -> Gate1Result:
    """渡された戦略の ``StrategyResult`` がゲート 1 の 3 基準をすべて満たすか判定する。

    ``simulate_backtest`` は ``STRATEGY_GATE1``（上限なしの ``model_blend_uncapped``）を渡す。
    """
    if not isinstance(strategy, StrategyResult):
        raise ValueError(f"strategy は StrategyResult である必要があります: {strategy!r}")

    rr = strategy.return_rate
    bc = strategy.bet_count
    ci_lo = strategy.bootstrap_ci.lower

    checks: dict[str, bool] = {
        "return_rate": bool(rr is not None and rr >= GATE1_MIN_RETURN_RATE),
        "bet_count": bool(bc >= GATE1_MIN_BET_COUNT),
        "ci_lower": bool(ci_lo is not None and ci_lo >= GATE1_MIN_CI_LOWER),
    }
    thresholds: dict[str, float | int] = {
        "return_rate": GATE1_MIN_RETURN_RATE,
        "bet_count": GATE1_MIN_BET_COUNT,
        "ci_lower": GATE1_MIN_CI_LOWER,
    }
    actuals: dict[str, float | int | None] = {
        "return_rate": rr,
        "bet_count": bc,
        "ci_lower": ci_lo,
    }
    passed = all(checks.values())
    return Gate1Result(
        strategy=strategy.name,
        passed=passed,
        verdict="PASS" if passed else "FAIL",
        checks=checks,
        thresholds=thresholds,
        actuals=actuals,
    )


# ---------------------------------------------------------------- シミュレーション本体


def _validate_race_data(race: RaceData) -> None:
    if not isinstance(race.race_id, str) or not race.race_id:
        raise BacktestDataError(f"race_id が不正です: {race.race_id!r}")
    _check_date(race.race_date, f"RaceData({race.race_id}).race_date")
    if race.close_time is not None and not isinstance(race.close_time, dt.time):
        raise BacktestDataError(
            f"RaceData({race.race_id}).close_time が不正です: {race.close_time!r}"
        )

    n = len(race.boats)
    if n == 0:
        raise BacktestDataError(f"レース {race.race_id} の有効艇が 0 艇です")
    for field_name, seq in (
        ("boat_status", race.boat_status),
        ("p_model", race.p_model),
        ("q_market", race.q_market),
        ("p_star", race.p_star),
        ("odds", race.odds),
        ("won", race.won),
    ):
        if len(seq) != n:
            raise BacktestDataError(
                f"レース {race.race_id} の {field_name} 長 ({len(seq)}) が boats ({n}) と不一致です"
            )

    seen_boats: set[int] = set()
    for b in race.boats:
        if _is_bool(b) or not isinstance(b, numbers.Integral) or int(b) not in betting.VALID_BOATS:
            raise BacktestDataError(f"レース {race.race_id} の艇番が不正です: {b!r}")
        ib = int(b)
        if ib in seen_boats:
            raise BacktestDataError(f"レース {race.race_id} 内で艇番が重複しています: {ib}")
        seen_boats.add(ib)

    for st in race.boat_status:
        if st not in _ALLOWED_STATUSES:
            raise BacktestDataError(f"レース {race.race_id} の boat_status が不正です: {st!r}")

    if not isinstance(race.win_payouts_by_boat, Mapping):
        raise BacktestDataError(
            f"レース {race.race_id} の win_payouts_by_boat がマッピングではありません"
        )
    for k_boat, pay in race.win_payouts_by_boat.items():
        if (
            _is_bool(k_boat)
            or not isinstance(k_boat, numbers.Integral)
            or int(k_boat) not in betting.VALID_BOATS
        ):
            raise BacktestDataError(
                f"レース {race.race_id} の単勝払戻キーの艇番が不正です: {k_boat!r}"
            )
        if _is_bool(pay) or not isinstance(pay, numbers.Integral) or int(pay) <= 0:
            raise BacktestDataError(
                f"レース {race.race_id} 艇 {k_boat} の単勝払戻額が正の整数ではありません: {pay!r}"
            )
    try:
        is_win_tokubarai(race.win_payouts_by_boat)
    except BacktestDataError as e:
        raise BacktestDataError(f"レース {race.race_id} の単勝払戻が不正です: {e}") from e

    for w in race.won:
        if not _is_bool(w):
            raise BacktestDataError(
                f"レース {race.race_id} の won 要素が bool ではありません: {w!r}"
            )

    winners = [int(b) for b, w in zip(race.boats, race.won, strict=True) if bool(w)]
    if not winners:
        raise BacktestDataError(f"レース {race.race_id} に 1 着艇が存在しません")
    for w_boat in winners:
        if w_boat not in race.win_payouts_by_boat:
            raise BacktestDataError(
                f"レース {race.race_id} の 1 着艇 {w_boat} の単勝払戻が欠落しています"
            )


def _aggregate_strategy(
    *,
    name: str,
    ordered_races: Sequence[RaceData],
    months_in_order: Sequence[str],
    month_race_counts: Mapping[str, int],
    bets_by_race: Sequence[Sequence[BetRecord]],
    initial_bankroll_yen: int,
    bootstrap_resamples: int,
    bootstrap_seed: int,
    ci_level: float,
    skip_counts: Mapping[str, int] | None = None,
) -> StrategyResult:
    label, description, uses_budget_rules = _STRATEGY_META[name]

    all_bets: list[BetRecord] = []
    race_net_pnls: list[int] = []
    race_stake_payouts: list[tuple[int, int]] = []
    bets_by_month: dict[str, list[BetRecord]] = defaultdict(list)

    for race, r_bets in zip(ordered_races, bets_by_race, strict=True):
        if not r_bets:
            continue
        m_key = f"{race.race_date:%Y-%m}"
        race_pnl = 0
        conf_stake = 0
        conf_payout = 0
        for b in r_bets:
            all_bets.append(b)
            bets_by_month[m_key].append(b)
            race_pnl += b.net_profit_yen
            if not b.is_refund:
                conf_stake += b.stake_yen
                conf_payout += b.payout_yen
        race_net_pnls.append(race_pnl)
        if conf_stake > 0:
            race_stake_payouts.append((conf_stake, conf_payout))

    confirmed = [b for b in all_bets if not b.is_refund]
    refund_count = len(all_bets) - len(confirmed)
    bet_count = len(confirmed)
    hit_count = sum(1 for b in confirmed if b.is_hit)
    total_stake_yen = sum(b.stake_yen for b in confirmed)
    total_payout_yen = sum(b.payout_yen for b in confirmed)
    net_profit_yen = total_payout_yen - total_stake_yen
    return_rate = (total_payout_yen / total_stake_yen) if total_stake_yen > 0 else None
    hit_rate = (hit_count / bet_count) if bet_count > 0 else None

    max_dd_yen, max_dd_rate = compute_max_drawdown(
        initial_bankroll_yen,
        race_net_pnls,
        clamp_zero=name in _BANKROLL_STRATEGIES,
    )
    ci = bootstrap_return_rate_ci(
        race_stake_payouts,
        n_resamples=bootstrap_resamples,
        seed=bootstrap_seed,
        ci_level=ci_level,
    )

    monthly_list: list[MonthlyStats] = []
    for m_key in months_in_order:
        m_bets = bets_by_month.get(m_key, ())
        m_conf = [b for b in m_bets if not b.is_refund]
        m_ref = len(m_bets) - len(m_conf)
        m_bc = len(m_conf)
        m_hc = sum(1 for b in m_conf if b.is_hit)
        m_stake = sum(b.stake_yen for b in m_conf)
        m_payout = sum(b.payout_yen for b in m_conf)
        m_net = m_payout - m_stake
        monthly_list.append(
            MonthlyStats(
                month=m_key,
                race_count=month_race_counts[m_key],
                bet_count=m_bc,
                hit_count=m_hc,
                refund_count=m_ref,
                total_stake_yen=m_stake,
                total_payout_yen=m_payout,
                net_profit_yen=m_net,
                return_rate=(m_payout / m_stake) if m_stake > 0 else None,
                hit_rate=(m_hc / m_bc) if m_bc > 0 else None,
            )
        )

    band_buckets: dict[str, list[BetRecord]] = {b_name: [] for b_name, _, _ in DEFAULT_ODDS_BANDS}
    for b in confirmed:
        band_buckets[odds_band_label(b.odds)].append(b)

    odds_band_list: list[OddsBandStats] = []
    for b_name, b_lo, b_hi in DEFAULT_ODDS_BANDS:
        b_bets = band_buckets[b_name]
        b_bc = len(b_bets)
        b_hc = sum(1 for b in b_bets if b.is_hit)
        b_stake = sum(b.stake_yen for b in b_bets)
        b_payout = sum(b.payout_yen for b in b_bets)
        b_net = b_payout - b_stake
        odds_band_list.append(
            OddsBandStats(
                band=b_name,
                lower=b_lo,
                upper=b_hi,
                bet_count=b_bc,
                hit_count=b_hc,
                total_stake_yen=b_stake,
                total_payout_yen=b_payout,
                net_profit_yen=b_net,
                return_rate=(b_payout / b_stake) if b_stake > 0 else None,
                hit_rate=(b_hc / b_bc) if b_bc > 0 else None,
            )
        )

    return StrategyResult(
        name=name,
        label=label,
        description=description,
        uses_budget_rules=uses_budget_rules,
        race_count=len(ordered_races),
        bet_count=bet_count,
        hit_count=hit_count,
        refund_count=refund_count,
        total_stake_yen=total_stake_yen,
        total_payout_yen=total_payout_yen,
        net_profit_yen=net_profit_yen,
        return_rate=return_rate,
        hit_rate=hit_rate,
        max_drawdown_yen=max_dd_yen,
        max_drawdown_rate=max_dd_rate,
        bootstrap_ci=ci,
        monthly=tuple(monthly_list),
        odds_bands=tuple(odds_band_list),
        bets=tuple(all_bets),
        skip_counts={} if skip_counts is None else dict(skip_counts),
        last_bet_date=all_bets[-1].race_date if all_bets else None,
    )


def _simulate_budget_strategy(
    strategy_name: str,
    ordered_races: Sequence[RaceData],
    *,
    use_market_q: bool,
    rules: betting.BettingRules,
    initial_bankroll_yen: int,
) -> tuple[list[list[BetRecord]], dict[str, int]]:
    state = betting.BudgetState.initial(rules, bankroll_yen=initial_bankroll_yen)
    bets_by_race: list[list[BetRecord]] = []
    skip_counts: dict[str, int] = dict.fromkeys(betting.SKIP_REASONS, 0)

    for race in ordered_races:
        probs = race.q_market if use_market_q else race.p_star
        decision = betting.decide_bet(
            race.boats,
            probs,
            race.odds,
            rules=rules,
            state=state,
            race_date=race.race_date,
        )
        state = betting.apply_bet(state, race.race_date, decision, rules)
        if not decision.should_bet or decision.boat is None:
            reason = str(decision.reason)
            skip_counts[reason] = skip_counts.get(reason, 0) + 1
            bets_by_race.append([])
            continue

        idx = race.boats.index(decision.boat)
        payout_yen, is_hit, is_refund = resolve_win_payout_yen(
            decision.stake_yen,
            decision.boat,
            win_payouts_by_boat=race.win_payouts_by_boat,
            race_canceled=False,
            boat_status=race.boat_status[idx],
        )
        state = betting.settle_bet(state, race.race_date, decision.stake_yen, payout_yen, rules)
        used_p_star = float(probs[idx])
        ev_val = float(decision.ev) if decision.ev is not None else used_p_star * race.odds[idx]
        rec = BetRecord(
            strategy=strategy_name,
            race_id=race.race_id,
            race_date=race.race_date,
            close_time=race.close_time,
            boat=decision.boat,
            p_model=float(race.p_model[idx]),
            q_market=float(race.q_market[idx]),
            p_star=used_p_star,
            odds=float(race.odds[idx]),
            ev=ev_val,
            kelly_f=decision.kelly_f,
            stake_yen=decision.stake_yen,
            payout_yen=payout_yen,
            net_profit_yen=payout_yen - decision.stake_yen,
            is_hit=is_hit,
            is_refund=is_refund,
            bankroll_after_yen=state.bankroll_yen,
        )
        bets_by_race.append([rec])

    return bets_by_race, skip_counts


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, numbers.Real) and not _is_bool(value):
        return math.isnan(float(value))
    return False


def _simulate_uncapped_strategy(
    strategy_name: str,
    ordered_races: Sequence[RaceData],
    *,
    rules: betting.BettingRules,
    initial_bankroll_yen: int,
) -> tuple[list[list[BetRecord]], dict[str, int]]:
    """月予算上限・日次損切りを外した仮想資金で ``model_blend`` と同じ買い目を評価する。

    レースごとに ``betting.select_candidate`` → ``betting.compute_stake_yen``
    （``remaining_monthly_yen`` を渡さない＝月予算で削らない。
    資金の 2%・上限額・単位切り捨ては同じ）
    → 単位未満は見送り → ``resolve_win_payout_yen`` → 仮想資金を ``max(0, 資金 + 払戻 − 賭け金)``
    で更新する。ゲート 1 判定専用で、``betting`` の上限・損切りは変えない。
    """
    bankroll = initial_bankroll_yen
    bets_by_race: list[list[BetRecord]] = []
    skip_counts: dict[str, int] = dict.fromkeys(_UNCAPPED_SKIP_REASONS, 0)

    for race in ordered_races:
        probs = race.p_star
        has_runner = any(
            not (_is_missing(p) or _is_missing(o)) for p, o in zip(probs, race.odds, strict=True)
        )
        if not has_runner:
            skip_counts[betting.SKIP_NO_VALID_RUNNERS] += 1
            bets_by_race.append([])
            continue

        cand = betting.select_candidate(race.boats, probs, race.odds, rules)
        if cand is None:
            skip_counts[betting.SKIP_NO_QUALIFYING_CANDIDATE] += 1
            bets_by_race.append([])
            continue

        stake_yen, kelly_f = betting.compute_stake_yen(cand.p_star, cand.odds, bankroll, rules)
        if stake_yen < rules.unit_yen:
            skip_counts[betting.SKIP_BELOW_MIN_UNIT] += 1
            bets_by_race.append([])
            continue

        idx = race.boats.index(cand.boat)
        payout_yen, is_hit, is_refund = resolve_win_payout_yen(
            stake_yen,
            cand.boat,
            win_payouts_by_boat=race.win_payouts_by_boat,
            race_canceled=False,
            boat_status=race.boat_status[idx],
        )
        bankroll = max(0, bankroll + payout_yen - stake_yen)
        rec = BetRecord(
            strategy=strategy_name,
            race_id=race.race_id,
            race_date=race.race_date,
            close_time=race.close_time,
            boat=cand.boat,
            p_model=float(race.p_model[idx]),
            q_market=float(race.q_market[idx]),
            p_star=float(probs[idx]),
            odds=float(race.odds[idx]),
            ev=float(cand.ev),
            kelly_f=kelly_f,
            stake_yen=stake_yen,
            payout_yen=payout_yen,
            net_profit_yen=payout_yen - stake_yen,
            is_hit=is_hit,
            is_refund=is_refund,
            bankroll_after_yen=bankroll,
        )
        bets_by_race.append([rec])

    return bets_by_race, skip_counts


def _simulate_fixed_strategy(
    strategy_name: str,
    ordered_races: Sequence[RaceData],
    *,
    only_boat1: bool,
    unit_yen: int,
) -> list[list[BetRecord]]:
    bets_by_race: list[list[BetRecord]] = []
    for race in ordered_races:
        r_bets: list[BetRecord] = []
        for idx, boat in enumerate(race.boats):
            if only_boat1 and boat != 1:
                continue
            payout_yen, is_hit, is_refund = resolve_win_payout_yen(
                unit_yen,
                boat,
                win_payouts_by_boat=race.win_payouts_by_boat,
                race_canceled=False,
                boat_status=race.boat_status[idx],
            )
            p_st = float(race.p_star[idx])
            o_val = float(race.odds[idx])
            r_bets.append(
                BetRecord(
                    strategy=strategy_name,
                    race_id=race.race_id,
                    race_date=race.race_date,
                    close_time=race.close_time,
                    boat=int(boat),
                    p_model=float(race.p_model[idx]),
                    q_market=float(race.q_market[idx]),
                    p_star=p_st,
                    odds=o_val,
                    ev=p_st * o_val,
                    kelly_f=None,
                    stake_yen=unit_yen,
                    payout_yen=payout_yen,
                    net_profit_yen=payout_yen - unit_yen,
                    is_hit=is_hit,
                    is_refund=is_refund,
                    bankroll_after_yen=None,
                )
            )
        bets_by_race.append(r_bets)
    return bets_by_race


def simulate_backtest(
    races: Sequence[RaceData],
    *,
    rules: betting.BettingRules,
    initial_bankroll_yen: int | None = None,
    period_name: str = "valid",
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    executed_at: str | None = None,
    model_sha256: str = "",
    temperature: float = 1.0,
    alpha: float = 1.0,
    beta: float = 0.0,
    data_summary: Mapping[str, Any] | None = None,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    ci_level: float = DEFAULT_CI_LEVEL,
    include_gate1: bool | None = None,
    virtual_bankroll_yen: int | None = None,
) -> BacktestResult:
    """``RaceData`` 列を時系列順にシミュレーションし、全 5 戦略と対数損失・ゲート 1 を返す。

    ``virtual_bankroll_yen`` は上限なし戦略（``model_blend_uncapped``、ゲート 1 判定用）の
    初期の仮想資金。``None`` なら ``initial_bankroll_yen``（の実効値）と同じ。
    """
    if not isinstance(rules, betting.BettingRules):
        raise ValueError(f"rules は BettingRules である必要があります: {rules!r}")
    eff_bankroll = (
        rules.effective_monthly_yen
        if initial_bankroll_yen is None
        else _as_nonneg_int(initial_bankroll_yen, "initial_bankroll_yen")
    )
    eff_virtual = (
        eff_bankroll
        if virtual_bankroll_yen is None
        else _as_nonneg_int(virtual_bankroll_yen, "virtual_bankroll_yen")
    )
    n_res = _as_exact_int(bootstrap_resamples, "bootstrap_resamples")
    if n_res < 1:
        raise ValueError(f"bootstrap_resamples は 1 以上である必要があります: {n_res}")
    seed_int = _as_exact_int(bootstrap_seed, "bootstrap_seed")
    level = _as_finite_float(ci_level, "ci_level")
    if not (0.0 < level < 1.0):
        raise ValueError(f"ci_level は (0, 1) の範囲である必要があります: {level}")
    temp_f = _as_finite_float(temperature, "temperature")
    if temp_f <= 0.0:
        raise ValueError(f"temperature は正の有限値である必要があります: {temp_f}")
    alpha_f = _as_finite_float(alpha, "alpha")
    beta_f = _as_finite_float(beta, "beta")

    if not races:
        raise BacktestDataError("評価対象レースが 0 件です")

    ordered_races = sort_races_chronologically(races)
    for r in ordered_races:
        _validate_race_data(r)

    s_date = ordered_races[0].race_date if start_date is None else _check_date(start_date, "start")
    e_date = ordered_races[-1].race_date if end_date is None else _check_date(end_date, "end")
    if s_date > e_date:
        raise ValueError(f"start_date が end_date より後です: {s_date} > {e_date}")

    exec_ts = (
        dt.datetime.now().astimezone().isoformat(timespec="seconds")
        if executed_at is None
        else str(executed_at)
    )

    month_race_counts: dict[str, int] = {}
    for r in ordered_races:
        m_key = f"{r.race_date:%Y-%m}"
        month_race_counts[m_key] = month_race_counts.get(m_key, 0) + 1
    months_in_order = tuple(month_race_counts.keys())

    raw_bets: dict[str, tuple[list[list[BetRecord]], dict[str, int] | None]] = {
        STRATEGY_MODEL_BLEND_UNCAPPED: _simulate_uncapped_strategy(
            STRATEGY_MODEL_BLEND_UNCAPPED,
            ordered_races,
            rules=rules,
            initial_bankroll_yen=eff_virtual,
        ),
        STRATEGY_MODEL_BLEND: _simulate_budget_strategy(
            STRATEGY_MODEL_BLEND,
            ordered_races,
            use_market_q=False,
            rules=rules,
            initial_bankroll_yen=eff_bankroll,
        ),
        STRATEGY_FLAT_ALL: (
            _simulate_fixed_strategy(
                STRATEGY_FLAT_ALL,
                ordered_races,
                only_boat1=False,
                unit_yen=rules.unit_yen,
            ),
            None,
        ),
        STRATEGY_BOAT1: (
            _simulate_fixed_strategy(
                STRATEGY_BOAT1,
                ordered_races,
                only_boat1=True,
                unit_yen=rules.unit_yen,
            ),
            None,
        ),
        STRATEGY_MARKET_Q: _simulate_budget_strategy(
            STRATEGY_MARKET_Q,
            ordered_races,
            use_market_q=True,
            rules=rules,
            initial_bankroll_yen=eff_bankroll,
        ),
    }

    strategies: dict[str, StrategyResult] = {}
    for s_name in STRATEGY_ORDER:
        s_bets, s_skips = raw_bets[s_name]
        strategies[s_name] = _aggregate_strategy(
            name=s_name,
            ordered_races=ordered_races,
            months_in_order=months_in_order,
            month_race_counts=month_race_counts,
            bets_by_race=s_bets,
            initial_bankroll_yen=(
                eff_virtual if s_name == STRATEGY_MODEL_BLEND_UNCAPPED else eff_bankroll
            ),
            bootstrap_resamples=n_res,
            bootstrap_seed=seed_int,
            ci_level=level,
            skip_counts=s_skips,
        )

    p_all = np.concatenate([np.asarray(r.p_model, dtype=np.float64) for r in ordered_races])
    q_all = np.concatenate([np.asarray(r.q_market, dtype=np.float64) for r in ordered_races])
    ps_all = np.concatenate([np.asarray(r.p_star, dtype=np.float64) for r in ordered_races])
    won_all = np.concatenate([np.asarray(r.won, dtype=bool) for r in ordered_races])
    groups = np.concatenate(
        [np.full(len(r.boats), idx, dtype=np.int64) for idx, r in enumerate(ordered_races)]
    )
    y_all = model.race_targets(won_all, groups, None)
    log_loss = blend.compare_log_loss(p_all, q_all, ps_all, y_all, groups)

    do_gate1 = (period_name == split.TEST_NAME) if include_gate1 is None else bool(include_gate1)
    gate1 = evaluate_gate1(strategies[STRATEGY_GATE1]) if do_gate1 else None

    summary_dict: dict[str, Any] = (
        {"races": len(ordered_races)} if data_summary is None else dict(data_summary)
    )

    return BacktestResult(
        period_name=str(period_name),
        start_date=s_date,
        end_date=e_date,
        executed_at=exec_ts,
        initial_bankroll_yen=eff_bankroll,
        virtual_bankroll_yen=eff_virtual,
        model_sha256=str(model_sha256),
        temperature=temp_f,
        alpha=alpha_f,
        beta=beta_f,
        rules=rules,
        data_summary=summary_dict,
        log_loss=log_loss,
        strategies=strategies,
        gate1=gate1,
    )


# ---------------------------------------------------------------- ゲート 1 保護・記録 I/O


def check_test_period_overlap(
    start: dt.date,
    end: dt.date,
    periods: Sequence[split.Period] = split.DEFAULT_PERIODS,
) -> None:
    """``[start, end]`` が ``test`` 期間と 1 日でも重複していれば ``TestPeriodOverlapError``。"""
    s = _check_date(start, "start")
    e = _check_date(end, "end")
    if s > e:
        raise ValueError(f"開始日が終了日より後です: {s} > {e}")
    split.validate_periods(list(periods))
    test_periods = [p for p in periods if p.name == split.TEST_NAME]
    if not test_periods:
        raise ValueError("periods に test 期間が定義されていません")
    tp = test_periods[0]
    if s <= tp.end and tp.start <= e:
        raise TestPeriodOverlapError(
            f"指定期間 ({s.isoformat()}〜{e.isoformat()}) がテスト期間 "
            f"({tp.start.isoformat()}〜{tp.end.isoformat()}) と重複しています。"
            "テスト期間は --period test --confirm-gate1 で一度だけ実行できます"
        )


def gate1_record_path(reports_dir: Path) -> Path:
    """ゲート 1 判定記録ファイル（``reports_dir / "gate1_judgment.json"``）のパスを返す。"""
    return Path(reports_dir) / GATE1_RECORD_FILE


def _reject_json_constant(name: str) -> Any:
    raise ValueError(f"JSON に非有限定数 {name} が含まれています")


def load_gate1_record(reports_dir: Path) -> dict[str, Any] | None:
    """``gate1_judgment.json`` を読み込む。不在時は ``None``、破損・非 dict は拒否例外を送出。"""
    rec_path = gate1_record_path(reports_dir)
    if not rec_path.exists():
        return None
    try:
        raw = rec_path.read_bytes()
        doc = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
        raise Gate1AlreadyExecutedError(
            rec_path,
            None,
            f"ゲート 1 判定記録ファイルが存在し破損または読込不能のため再実行を拒否します: "
            f"{rec_path} ({e})",
        ) from e
    if not isinstance(doc, dict):
        raise Gate1AlreadyExecutedError(
            rec_path,
            None,
            f"ゲート 1 判定記録ファイルの中身が JSON オブジェクトではありません: {rec_path}",
        )
    return doc


def write_gate1_record_once(reports_dir: Path, payload: Mapping[str, Any]) -> Path:
    """``gate1_judgment.json`` を UTF-8 LF で排他作成（``O_CREAT | O_EXCL``）する。

    シリアライズ検証を先に行い、不正値（NaN・inf・非 JSON 型）ではファイルを作成せず
    ``BacktestDataError`` を送出する。既存ファイルがあれば ``Gate1AlreadyExecutedError``。
    """
    if not isinstance(payload, Mapping):
        raise BacktestDataError("ゲート 1 記録の payload はマッピングである必要があります")
    rec_path = gate1_record_path(reports_dir)
    try:
        text = json.dumps(dict(payload), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        data = text.encode("utf-8")
    except (TypeError, ValueError) as e:
        raise BacktestDataError(f"ゲート 1 記録を JSON に変換できません: {e}") from e

    rec_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(rec_path, flags, 0o644)
    except FileExistsError as e:
        existing: dict[str, Any] | None = None
        with contextlib.suppress(Gate1AlreadyExecutedError):
            existing = load_gate1_record(reports_dir)
        raise Gate1AlreadyExecutedError(rec_path, existing) from e

    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            rec_path.unlink()
        raise
    return rec_path


# ---------------------------------------------------------------- Parquet 読込・突合・パイプライン


def _extract_win_payouts(payouts_table: pa.Table) -> dict[str, dict[int, int]]:
    """``payouts`` 表から ``bet_type == "win"`` の単勝払戻辞書を構築する。"""
    by_race: dict[str, dict[int, int]] = defaultdict(dict)
    for r_id, b_type, combo, pay in zip(
        payouts_table.column("race_id").to_pylist(),
        payouts_table.column("bet_type").to_pylist(),
        payouts_table.column("combo").to_pylist(),
        payouts_table.column("payout_yen").to_pylist(),
        strict=True,
    ):
        if b_type != WIN_BET_TYPE:
            continue
        if not isinstance(r_id, str) or not r_id:
            raise BacktestDataError(f"payouts (win) の race_id が不正です: {r_id!r}")
        if not isinstance(combo, str) or combo not in _WIN_COMBO_TO_BOAT:
            raise BacktestDataError(
                f"payouts (win) の combo が '1'〜'6' ではありません ({r_id}): {combo!r}"
            )
        boat = _WIN_COMBO_TO_BOAT[combo]
        if pay is None or _is_bool(pay) or not isinstance(pay, numbers.Integral) or int(pay) <= 0:
            raise BacktestDataError(
                f"payouts (win) の payout_yen が正の整数ではありません ({r_id}, 艇 {boat}): {pay!r}"
            )
        race_map = by_race[r_id]
        if boat in race_map:
            raise BacktestDataError(
                f"payouts (win) のキー (race_id, boat) が重複しています: {(r_id, boat)}"
            )
        race_map[boat] = int(pay)
    for r_id, race_map in by_race.items():
        try:
            is_win_tokubarai(race_map)
        except BacktestDataError as e:
            raise BacktestDataError(f"payouts (win) ({r_id}): {e}") from e
    return dict(by_race)


def _load_races_for_range(
    cfg: Config,
    *,
    period_label: str,
    start_date: dt.date,
    end_date: dt.date,
    fm: model.FundamentalModel,
    bm: blend.BlendModel,
) -> tuple[list[RaceData], dict[str, Any]]:
    data_dir = cfg.data_dir
    edays = features.entry_dates(data_dir, start_date, end_date)
    if not edays:
        raise BacktestDataError(
            f"データ不足: {period_label}（{start_date.isoformat()}〜{end_date.isoformat()}）に "
            "entries の対象日がありません"
        )

    check_dates = set(edays) | set(features.table_dates(data_dir, "features", start_date, end_date))
    stale = features.stale_days(data_dir, sorted(check_dates))
    if stale:
        head = ", ".join(f"{d.isoformat()}: {reason}" for d, reason in stale[:3])
        raise BacktestDataError(
            f"features が今の入力・版で作られていない日があります（{len(stale)} 日: {head}）。"
            f"boatev features --from {stale[0][0].isoformat()} --to {stale[-1][0].isoformat()} "
            "を実行してから再実行してください"
        )

    feat_cols = tuple(dict.fromkeys(("race_id", "date", "boat", *fm.features)))
    ft = parse.read_processed(
        data_dir, "features", start=start_date, end=end_date, columns=feat_cols
    )
    rs = parse.read_processed(
        data_dir, "results", start=start_date, end=end_date, columns=_RESULT_READ_COLUMNS
    )
    rc = parse.read_processed(
        data_dir, "races", start=start_date, end=end_date, columns=_RACE_READ_COLUMNS
    )
    ot = parse.read_processed(
        data_dir, "odds_win", start=start_date, end=end_date, columns=_ODDS_READ_COLUMNS
    )
    pt = parse.read_processed(
        data_dir, "payouts", start=start_date, end=end_date, columns=_PAYOUT_READ_COLUMNS
    )

    lab = train.label_rows(ft, rs, rc)
    if lab.races == 0:
        raise BacktestDataError(
            f"データ不足: {period_label}（{start_date.isoformat()}〜{end_date.isoformat()}）に "
            "有効な評価対象レースがありません"
        )

    sub_ft = ft.filter(pa.array(lab.mask, type=pa.bool_()))
    sub_won = lab.won[lab.mask]
    sub_groups = model.race_groups(np.asarray(sub_ft.column("race_id").to_pylist(), dtype=object))
    period_stub = train._PeriodData(
        period=split.Period(period_label, start_date, end_date),
        days=len(edays),
        table=sub_ft,
        won=sub_won,
        groups=sub_groups,
        excluded=lab.excluded,
    )
    aligned = train.align_valid_odds(period_stub, ot, snapshot=FINAL_SNAPSHOT)
    if aligned.races == 0:
        raise BacktestDataError(
            f"データ不足: {period_label}（{start_date.isoformat()}〜{end_date.isoformat()}）に "
            f"{FINAL_SNAPSHOT} オッズ突合後の対象レースがありません"
        )

    win_payouts_by_race = _extract_win_payouts(pt)

    race_meta: dict[str, tuple[dt.date, dt.time | None]] = {}
    for r_id, r_date, close_t in zip(
        rc.column("race_id").to_pylist(),
        rc.column("date").to_pylist(),
        rc.column("close_time").to_pylist(),
        strict=True,
    ):
        if r_id in race_meta:
            raise BacktestDataError(f"races の race_id が重複しています: {r_id!r}")
        if isinstance(r_date, dt.datetime):
            r_date = r_date.date()
        if not isinstance(r_date, dt.date):
            raise BacktestDataError(f"races ({r_id}) の date が不正です: {r_date!r}")
        if close_t is not None and not isinstance(close_t, dt.time):
            raise BacktestDataError(f"races ({r_id}) の close_time が不正です: {close_t!r}")
        race_meta[r_id] = (r_date, close_t)

    status_by_key: dict[tuple[str, int], str | None] = {}
    for r_id, b, st in zip(
        rs.column("race_id").to_pylist(),
        rs.column("boat").to_pylist(),
        rs.column("status").to_pylist(),
        strict=True,
    ):
        if st not in _ALLOWED_STATUSES:
            raise BacktestDataError(f"results ({r_id}, {b}) の status が未知の値です: {st!r}")
        status_by_key[(r_id, int(b))] = st

    p_arr = fm.win_probs(aligned.table)
    q_arr = blend.market_probs(aligned.odds, aligned.groups)
    ps_arr = bm.predict_probs(p_arr, q_arr, aligned.groups)

    rids = aligned.table.column("race_id").to_pylist()
    boats_col = aligned.table.column("boat").to_pylist()
    idxs_by_race: dict[str, list[int]] = defaultdict(list)
    for idx, r_id in enumerate(rids):
        idxs_by_race[r_id].append(idx)

    race_list: list[RaceData] = []
    for r_id, idxs in idxs_by_race.items():
        if r_id not in race_meta:
            raise BacktestDataError(f"races に race_id {r_id!r} の行が存在しません")
        r_date, close_t = race_meta[r_id]
        sorted_idxs = sorted(idxs, key=lambda i: int(boats_col[i]))
        b_tup = tuple(int(boats_col[i]) for i in sorted_idxs)
        st_tup = tuple(status_by_key.get((r_id, int(boats_col[i]))) for i in sorted_idxs)
        pm_tup = tuple(float(p_arr[i]) for i in sorted_idxs)
        qm_tup = tuple(float(q_arr[i]) for i in sorted_idxs)
        ps_tup = tuple(float(ps_arr[i]) for i in sorted_idxs)
        o_tup = tuple(float(aligned.odds[i]) for i in sorted_idxs)
        w_tup = tuple(bool(aligned.won[i]) for i in sorted_idxs)
        pay_map = dict(win_payouts_by_race.get(r_id, {}))
        race_list.append(
            RaceData(
                race_id=r_id,
                race_date=r_date,
                close_time=close_t,
                boats=b_tup,
                boat_status=st_tup,
                p_model=pm_tup,
                q_market=qm_tup,
                p_star=ps_tup,
                odds=o_tup,
                won=w_tup,
                win_payouts_by_boat=pay_map,
            )
        )

    data_summary: dict[str, Any] = {
        "days": len(edays),
        "races": aligned.races,
        "rows": aligned.rows,
        "excluded_label": dict(lab.excluded),
        "excluded_odds": dict(aligned.excluded),
    }
    return race_list, data_summary


def _normalize_report_paths(report_ret: Any) -> dict[str, str]:
    if dataclasses.is_dataclass(report_ret) and not isinstance(report_ret, type):
        out: dict[str, str] = {}
        for f in dataclasses.fields(report_ret):
            val = getattr(report_ret, f.name)
            if isinstance(val, (Path, str)):
                out[f.name] = str(val)
        return out
    if isinstance(report_ret, Mapping):
        return {str(k): str(v) for k, v in report_ret.items() if isinstance(v, (Path, str))}
    return {}


def _planned_report_paths(target_out_dir: Path, *, default_writer: bool) -> dict[str, str]:
    """レポート出力前に決まる予定パス（記録の ``reports`` 欄）。カスタム writer は out_dir のみ。"""
    planned = {"out_dir": str(target_out_dir)}
    if default_writer:
        from boatev import backtest_report as br

        planned.update(
            {
                "html": str(target_out_dir / br.REPORT_HTML_FILE),
                "summary_csv": str(target_out_dir / br.SUMMARY_CSV_FILE),
                "monthly_csv": str(target_out_dir / br.MONTHLY_CSV_FILE),
                "odds_bands_csv": str(target_out_dir / br.ODDS_BANDS_CSV_FILE),
                "bets_csv": str(target_out_dir / br.BETS_CSV_FILE),
            }
        )
    return planned


def _strategy_metrics(st: StrategyResult) -> dict[str, Any]:
    """ゲート 1 記録に載せる 1 戦略分の指標（JSON 化できる値だけ）。"""
    return {
        "strategy": st.name,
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
        "bootstrap_ci": dataclasses.asdict(st.bootstrap_ci),
        "skip_counts": {str(k): int(v) for k, v in st.skip_counts.items()},
        "last_bet_date": None if st.last_bet_date is None else st.last_bet_date.isoformat(),
    }


def _build_gate1_payload(
    result: BacktestResult,
    reports_dict: Mapping[str, str],
) -> dict[str, Any]:
    assert result.gate1 is not None
    g1 = result.gate1
    judged = result.strategies[g1.strategy]
    capped = result.strategies[STRATEGY_MODEL_BLEND]
    metrics = _strategy_metrics(judged)
    metrics["log_loss"] = dict(result.log_loss)
    reference = _strategy_metrics(capped)
    reference["used_for_judgment"] = False
    reference["budget_limits"] = {"monthly_cap": True, "daily_stop_loss": True}
    return {
        "format": GATE1_FORMAT,
        "executed_at": result.executed_at,
        "period": {
            "name": result.period_name,
            "start_date": result.start_date.isoformat(),
            "end_date": result.end_date.isoformat(),
        },
        "model": {
            "model_sha256": result.model_sha256,
            "temperature": result.temperature,
            "alpha": result.alpha,
            "beta": result.beta,
        },
        "config": {
            "initial_bankroll_yen": result.initial_bankroll_yen,
            "virtual_bankroll_yen": result.virtual_bankroll_yen,
            "bootstrap_resamples": judged.bootstrap_ci.n_resamples,
            "bootstrap_seed": judged.bootstrap_ci.seed,
            "ci_level": judged.bootstrap_ci.ci_level,
            "rules": dataclasses.asdict(result.rules),
        },
        "judgment": {
            "strategy": g1.strategy,
            "passed": g1.passed,
            "verdict": g1.verdict,
            "checks": dict(g1.checks),
            "thresholds": dict(g1.thresholds),
            "actuals": dict(g1.actuals),
        },
        "budget_limits": {"monthly_cap": False, "daily_stop_loss": False},
        "metrics": metrics,
        "reference_capped": reference,
        "data_summary": dict(result.data_summary),
        "reports": dict(reports_dict),
        "note": (
            "テスト期間（ゲート 1）の一度だけ実行の判定記録です。"
            f"判定は月予算上限・日次損切りなしの仮想資金（{g1.strategy}、"
            f"初期 {result.virtual_bankroll_yen} 円）で行い、"
            f"月 1 万円上限ありの {STRATEGY_MODEL_BLEND} は参考"
            "（reference_capped、判定に使わない）です。"
            "このファイルを削除すると再実行防止が失われるため、削除せずバックアップしてください。"
        ),
    }


def _summary_line(title: str, st: StrategyResult) -> str:
    rr_text = "-" if st.return_rate is None else f"{st.return_rate * 100:.2f}%"
    hr_text = "-" if st.hit_rate is None else f"{st.hit_rate * 100:.2f}%"
    ci_text = (
        "-"
        if st.bootstrap_ci.lower is None or st.bootstrap_ci.upper is None
        else f"[{st.bootstrap_ci.lower * 100:.2f}%, {st.bootstrap_ci.upper * 100:.2f}%]"
    )
    last_text = "-" if st.last_bet_date is None else st.last_bet_date.isoformat()
    return (
        f"  {title} ({st.name}): "
        f"ベット {st.bet_count} 件（返還 {st.refund_count} 件）"
        f" / 回収率 {rr_text} / 的中率 {hr_text} / 純利益 {st.net_profit_yen:+,d} 円"
        f" / 95%CI {ci_text} / 最後の賭け {last_text}"
    )


def _print_summary(result: BacktestResult, out_dir: Path, elapsed_sec: float) -> None:
    judged = result.strategies[STRATEGY_GATE1]
    capped = result.strategies[STRATEGY_MODEL_BLEND]
    print(
        f"バックテスト完了: 期間 {result.period_name} "
        f"({result.start_date.isoformat()}〜{result.end_date.isoformat()}) / "
        f"対象 {judged.race_count} レース"
    )
    print(
        _summary_line(
            f"判定用・上限なし（仮想資金 {result.virtual_bankroll_yen:,d} 円から）", judged
        )
    )
    print(_summary_line("参考・月 1 万円上限あり", capped))
    if result.gate1 is not None:
        print(f"  ゲート 1 判定（{result.gate1.strategy}）: {result.gate1.verdict}")
    print(f"  レポート出力先: {out_dir}（経過 {elapsed_sec:.1f} 秒）")


def _max_stake_yen(bankroll_yen: int, rules: betting.BettingRules) -> int:
    """資金 ``bankroll_yen`` で 1 件に賭けられる最大額（円）。

    ``betting.compute_stake_yen`` と同じく ``min(資金 × bet_cap_fraction, bet_cap_yen)`` を
    ``Decimal`` で計算し、``unit_yen`` の倍数に切り捨てる（ケリー額はこれ以下にしかならない）。
    """
    bankroll = _as_nonneg_int(bankroll_yen, "bankroll_yen")
    cap_frac_dec = Decimal(bankroll) * Decimal(str(rules.bet_cap_fraction))
    capped_dec = min(cap_frac_dec, Decimal(rules.bet_cap_yen))
    return (int(capped_dec) // rules.unit_yen) * rules.unit_yen


def _min_bettable_bankroll_yen(rules: betting.BettingRules) -> int | None:
    """``_max_stake_yen`` が ``unit_yen`` 以上になる最小の資金（円）。

    1 点上限額が単位未満なら ``None``。
    """
    if rules.bet_cap_yen < rules.unit_yen:
        return None
    need = (Decimal(rules.unit_yen) / Decimal(str(rules.bet_cap_fraction))).to_integral_value(
        rounding=ROUND_CEILING
    )
    return int(need)


def _check_gate1_virtual_bankroll(virtual_bankroll_yen: int, rules: betting.BettingRules) -> None:
    """テスト期間で 1 件も賭けられない仮想資金なら、記録を作る前に ``ValueError`` で止める。"""
    if _max_stake_yen(virtual_bankroll_yen, rules) >= rules.unit_yen:
        return
    need = _min_bettable_bankroll_yen(rules)
    hint = (
        f"仮想資金は {need:,d} 円以上が必要です"
        f"（資金の {rules.bet_cap_fraction:g} 倍が購入単位 {rules.unit_yen:,d} 円以上）"
        if need is not None
        else f"1 点上限 bet_cap_yen ({rules.bet_cap_yen:,d} 円) が購入単位 "
        f"({rules.unit_yen:,d} 円) 未満のため、どの仮想資金でも賭けられません"
    )
    raise ValueError(
        f"virtual_bankroll_yen={virtual_bankroll_yen:,d} 円は 1 件も賭けられない仮想資金です"
        f"（1 件の最大賭け金 {_max_stake_yen(virtual_bankroll_yen, rules):,d} 円 < "
        f"購入単位 {rules.unit_yen:,d} 円）。{hint}。"
        "テスト期間（ゲート 1）は一度しか実行できないため、実行前に拒否します"
    )


def run_backtest(
    cfg: Config,
    *,
    period_name: str | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
    confirm_gate1: bool = False,
    initial_bankroll_yen: int | None = None,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    out_dir: Path | None = None,
    periods: Sequence[split.Period] = split.DEFAULT_PERIODS,
    report_writer: Callable[[BacktestResult, Path], Any] | None = None,
    virtual_bankroll_yen: int | None = None,
) -> int:
    """設定と期間に従いバックテスト・レポート出力・ゲート 1 記録を実行し終了コードを返す。

    ``virtual_bankroll_yen`` は上限なし戦略（ゲート 1 判定用）の初期の仮想資金。
    テスト期間では必須（無ければ記録もモデルも読まずに ``ValueError``）。
    それ以外で省略すると ``initial_bankroll_yen``（の実効値）と同じ。
    """
    if not isinstance(cfg, Config):
        raise ValueError(f"cfg は Config である必要があります: {cfg!r}")
    if not isinstance(confirm_gate1, bool):
        raise ValueError(f"confirm_gate1 は bool である必要があります: {confirm_gate1!r}")
    n_res = _as_exact_int(bootstrap_resamples, "bootstrap_resamples")
    if n_res < 1:
        raise ValueError(f"bootstrap_resamples は 1 以上である必要があります: {n_res}")
    seed_int = _as_exact_int(bootstrap_seed, "bootstrap_seed")
    if initial_bankroll_yen is not None:
        _as_nonneg_int(initial_bankroll_yen, "initial_bankroll_yen")
    if virtual_bankroll_yen is not None:
        _as_nonneg_int(virtual_bankroll_yen, "virtual_bankroll_yen")
    if report_writer is not None and not callable(report_writer):
        raise ValueError(f"report_writer は呼び出し可能である必要があります: {report_writer!r}")

    split.validate_periods(list(periods))
    periods_by_name = {p.name: p for p in periods}

    if period_name is None and start is None and end is None:
        eff_period_name = "valid"
    elif period_name is not None:
        if start is not None or end is not None:
            raise ValueError("period_name と start / end は同時に指定できません")
        if period_name not in periods_by_name:
            raise ValueError(f"未知の period_name です: {period_name!r}")
        eff_period_name = period_name
    else:
        if start is None or end is None:
            raise ValueError("start と end は両方同時に指定する必要があります")
        _check_date(start, "start")
        _check_date(end, "end")
        check_test_period_overlap(start, end, periods)
        eff_period_name = "custom"

    if confirm_gate1 and eff_period_name != split.TEST_NAME:
        raise ValueError("--confirm-gate1 は test 期間でのみ指定できます")
    if eff_period_name == split.TEST_NAME and n_res != DEFAULT_BOOTSTRAP_RESAMPLES:
        raise ValueError(
            "テスト期間（ゲート 1）のブートストラップ回数は "
            f"{DEFAULT_BOOTSTRAP_RESAMPLES} 回に固定です（指定: {n_res}）"
        )

    if eff_period_name != "custom":
        p_obj = periods_by_name[eff_period_name]
        start_date, end_date = p_obj.start, p_obj.end
    else:
        assert start is not None and end is not None
        start_date, end_date = start, end

    if eff_period_name == split.TEST_NAME and not confirm_gate1:
        print(
            "エラー: テスト期間（ゲート 1）のバックテストは最後に一度だけ実行できます。"
            "実行する場合は --confirm-gate1 を明示的に指定してください。",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if eff_period_name == split.TEST_NAME and virtual_bankroll_yen is None:
        # 一度きりの判定で既定値が黙って使われないよう、仮想資金は明示を必須にする。
        raise ValueError(
            "テスト期間（ゲート 1）では上限なし戦略の初期の仮想資金 "
            "virtual_bankroll_yen（--virtual-bankroll）の指定が必須です"
        )

    rules = betting.BettingRules.from_config(cfg)
    if eff_period_name == split.TEST_NAME:
        assert virtual_bankroll_yen is not None
        # 取り消せない一度きりの判定なので、記録・モデル・データを読む前に止める。
        _check_gate1_virtual_bankroll(int(virtual_bankroll_yen), rules)
    eff_bankroll = (
        rules.effective_monthly_yen if initial_bankroll_yen is None else int(initial_bankroll_yen)
    )
    eff_virtual = eff_bankroll if virtual_bankroll_yen is None else int(virtual_bankroll_yen)

    t0 = time.monotonic()
    try:
        try:
            if eff_period_name == split.TEST_NAME:
                rec_path = gate1_record_path(cfg.reports_dir)
                existing = load_gate1_record(cfg.reports_dir)
                if existing is not None:
                    raise Gate1AlreadyExecutedError(rec_path, existing)

            if report_writer is None:
                from boatev.backtest_report import write_reports

                writer_fn: Callable[[BacktestResult, Path], Any] = write_reports
            else:
                writer_fn = report_writer

            fm = model.load_fundamental(cfg.models_dir)
            bm = blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)

            races, data_summary = _load_races_for_range(
                cfg,
                period_label=eff_period_name,
                start_date=start_date,
                end_date=end_date,
                fm=fm,
                bm=bm,
            )

            now = dt.datetime.now().astimezone()
            executed_at = now.isoformat(timespec="seconds")
            # 出力先はシミュレーション前でも決まる（now のみに依存）。
            if out_dir is not None:
                target_out_dir = Path(out_dir)
            else:
                dir_prefix = (
                    f"custom_{start_date:%Y%m%d}_{end_date:%Y%m%d}"
                    if eff_period_name == "custom"
                    else eff_period_name
                )
                target_out_dir = cfg.reports_dir / f"{dir_prefix}_{now:%Y%m%d_%H%M%S}"
            result = simulate_backtest(
                races,
                rules=rules,
                initial_bankroll_yen=eff_bankroll,
                virtual_bankroll_yen=eff_virtual,
                period_name=eff_period_name,
                start_date=start_date,
                end_date=end_date,
                executed_at=executed_at,
                model_sha256=str(fm.meta["model_sha256"]),
                temperature=fm.temperature,
                alpha=bm.alpha,
                beta=bm.beta,
                data_summary=data_summary,
                bootstrap_resamples=n_res,
                bootstrap_seed=seed_int,
                include_gate1=(eff_period_name == split.TEST_NAME),
            )

            # 不変条件: ゲート 1 の記録が確定するまで、結果（レポート・判定・指標）を外に出さない。
            saved_rec: Path | None = None
            if eff_period_name == split.TEST_NAME:
                payload = _build_gate1_payload(
                    result,
                    _planned_report_paths(target_out_dir, default_writer=report_writer is None),
                )
                saved_rec = write_gate1_record_once(cfg.reports_dir, payload)
                print(f"ゲート 1 判定記録を保存しました（削除禁止・バックアップ推奨）: {saved_rec}")

            try:
                writer_fn(result, target_out_dir)
            except (Exception, KeyboardInterrupt) as e:
                if saved_rec is None:
                    raise
                interrupted = isinstance(e, KeyboardInterrupt)
                print(
                    "エラー: 判定記録は保存済み（ゲート 1 は実行済みで再実行不可）。"
                    f"判定と指標は記録ファイルにある: {saved_rec}。"
                    f"レポート出力に{'中断' if interrupted else '失敗'}: "
                    f"{e if not interrupted else 'Ctrl-C'}",
                    file=sys.stderr,
                )
                return EXIT_INTERRUPTED if interrupted else EXIT_ERRORS

            _print_summary(result, target_out_dir, time.monotonic() - t0)
        except (
            Gate1AlreadyExecutedError,
            BacktestDataError,
            train.TrainDataError,
            model.FundamentalModelError,
            blend.BlendModelError,
            features.FeatureError,
            lgb.basic.LightGBMError,
            pa.ArrowException,
            OSError,
            ValueError,
        ) as e:
            print(f"エラー: {e}", file=sys.stderr)
            return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した", file=sys.stderr)
        return EXIT_INTERRUPTED

    return EXIT_OK
