"""boatev.backtest の受入・境界値・性質・パイプライン統合テスト。

すべてのテストデータ・モデルは tmp_path 配下の合成フィクスチャのみで完結し、
ネットワークに出ず、リポジトリ直下の data/・models/・reports/・config.yaml には一切触れない。
report_writer にはテスト内軽量スタブを渡し、W1（boatev/backtest.py）単体で閉じるようにする。
"""

from __future__ import annotations

import contextlib
import csv
import dataclasses
import datetime as dt
import io
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import boatev.backtest as backtest
import boatev.betting as betting
from boatev import blend, features, model, pageparse, parse, split
from boatev.config import Config, load_config

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = ROOT / "config.example.yaml"
JCD = "01"
CLASSES = ("A1", "A2", "B1", "B2", "B1", "A2")
WINDS = tuple(features.WIND_CODES.keys())

VALID_P = next(p for p in split.DEFAULT_PERIODS if p.name == "valid")
TEST_P = next(p for p in split.DEFAULT_PERIODS if p.name == "test")
TRAIN_P = next(p for p in split.DEFAULT_PERIODS if p.name == "train")

SYNTH_VALID_DAYS: tuple[dt.date, ...] = (
    dt.date(2024, 7, 1),
    dt.date(2024, 7, 2),
    dt.date(2024, 8, 1),
)
SYNTH_TEST_DAYS: tuple[dt.date, ...] = (
    dt.date(2025, 7, 1),
    dt.date(2025, 7, 2),
)
# テスト期間の実行で必須の上限なし戦略（ゲート 1 判定用）の初期の仮想資金
VIRTUAL_BANKROLL: int = 100_000

# 25% 控除が厳密に成り立つ 1 小数位オッズ組: Σ (1 / o_i) = 2/3 + 1/5 + 1/6 + 3/10 = 4/3 = 1 / 0.75
EXACT_25PCT_ODDS: tuple[float, ...] = (1.5, 5.0, 6.0, 10.0, 10.0, 10.0)
EXACT_25PCT_Q: tuple[float, ...] = (0.50, 0.15, 0.125, 0.075, 0.075, 0.075)
EXACT_25PCT_PAYOUTS: dict[int, int] = {
    1: 150,
    2: 500,
    3: 600,
    4: 1000,
    5: 1000,
    6: 1000,
}


# ---------------------------------------------------------------- 共通ヘルパー


def make_cfg(base: Path) -> Config:
    """data_dir・models_dir・reports_dir をすべて base 配下に差し替えた設定を返す。"""
    cfg = load_config(EXAMPLE_CONFIG)
    cfg = dataclasses.replace(
        cfg,
        role="exec",
        data_dir=base / "data",
        models_dir=base / "models",
        reports_dir=base / "reports",
    )
    for p in (cfg.data_dir, cfg.models_dir, cfg.reports_dir):
        assert p.resolve().is_relative_to(base.resolve()), p
    return cfg


def tree_state(path: Path) -> tuple[tuple[str, int, int], ...] | None:
    """ディレクトリの有無と配下ファイルの相対パス・mtime・サイズ一覧を返す。"""
    if not path.exists():
        return None
    return tuple(
        sorted(
            (str(p.relative_to(path)), p.stat().st_mtime_ns, p.stat().st_size)
            for p in path.rglob("*")
        )
    )


def rid(date: dt.date, rno: int, jcd: str = JCD) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def make_race(
    race_id: str,
    race_date: dt.date,
    *,
    close_time: dt.time | None = dt.time(12, 0),
    boats: Sequence[int] = (1, 2, 3, 4, 5, 6),
    boat_status: Sequence[str | None] | None = None,
    p_model: Sequence[float] | None = None,
    q_market: Sequence[float] | None = None,
    p_star: Sequence[float] | None = None,
    odds: Sequence[float] = EXACT_25PCT_ODDS,
    winners: Sequence[int] = (1,),
    win_payouts_by_boat: Mapping[int, int] | None = None,
) -> Any:
    """単体テスト用の RaceData を簡潔に組み立てる。"""
    b_tup = tuple(boats)
    n = len(b_tup)
    o_tup = tuple(float(o) for o in odds)
    assert len(o_tup) == n

    if q_market is None:
        inv = [1.0 / o for o in o_tup]
        inv_sum = sum(inv)
        q_tup = tuple(v / inv_sum for v in inv)
    else:
        q_tup = tuple(float(x) for x in q_market)

    p_mod_tup = q_tup if p_model is None else tuple(float(x) for x in p_model)
    p_st_tup = p_mod_tup if p_star is None else tuple(float(x) for x in p_star)
    st_tup = (None,) * n if boat_status is None else tuple(boat_status)
    win_set = set(winners)
    won_tup = tuple(b in win_set for b in b_tup)

    if win_payouts_by_boat is None:
        idx_map = {b: i for i, b in enumerate(b_tup)}
        payouts_map = {w: round(o_tup[idx_map[w]] * 100) for w in winners if w in idx_map}
    else:
        payouts_map = dict(win_payouts_by_boat)

    return backtest.RaceData(
        race_id=race_id,
        race_date=race_date,
        close_time=close_time,
        boats=b_tup,
        boat_status=st_tup,
        p_model=p_mod_tup,
        q_market=q_tup,
        p_star=p_st_tup,
        odds=o_tup,
        won=won_tup,
        win_payouts_by_boat=payouts_map,
    )


def run_sim(
    races: Sequence[Any],
    *,
    rules: betting.BettingRules | None = None,
    initial_bankroll_yen: int = 50_000,
    period_name: str = "valid",
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    model_sha256: str = "a" * 64,
    temperature: float = 1.2,
    alpha: float = 0.6,
    beta: float = 0.5,
    data_summary: Mapping[str, Any] | None = None,
    bootstrap_resamples: int = 200,
    bootstrap_seed: int = 42,
) -> Any:
    """simulate_backtest を標準パラメータ付きで呼び出す。"""
    eff_rules = betting.BettingRules() if rules is None else rules
    dates = [r.race_date for r in races]
    s_date = (min(dates) if dates else dt.date(2024, 7, 1)) if start_date is None else start_date
    e_date = (max(dates) if dates else dt.date(2024, 7, 31)) if end_date is None else end_date
    summary = {"races": len(races)} if data_summary is None else data_summary
    return backtest.simulate_backtest(
        races,
        rules=eff_rules,
        initial_bankroll_yen=initial_bankroll_yen,
        period_name=period_name,
        start_date=s_date,
        end_date=e_date,
        model_sha256=model_sha256,
        temperature=temperature,
        alpha=alpha,
        beta=beta,
        data_summary=summary,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
    )


def _record_opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """pyarrow.parquet の読み出し関数に渡されたファイルパスをすべて記録する。"""
    opened: list[Path] = []

    def note(source: Any) -> None:
        if isinstance(source, (str, Path)):
            opened.append(Path(source).resolve())

    def wrap(orig: Any) -> Any:
        def f(source: Any, *a: Any, **k: Any) -> Any:
            note(source)
            return orig(source, *a, **k)

        return f

    for name in ("read_schema", "read_table", "read_metadata"):
        monkeypatch.setattr(pq, name, wrap(getattr(pq, name)))

    orig_pf = pq.ParquetFile

    class RecordingParquetFile(orig_pf):  # type: ignore[valid-type, misc]
        def __init__(self, source: Any, *a: Any, **k: Any) -> None:
            note(source)
            super().__init__(source, *a, **k)

    monkeypatch.setattr(pq, "ParquetFile", RecordingParquetFile)
    return opened


# -------------------------------- 1. 公開定数・例外・不変データクラス


def test_public_constants_and_frozen_dataclasses(tmp_path: Path) -> None:
    assert backtest.EXIT_OK == 0
    assert backtest.EXIT_ERRORS == 1
    assert backtest.EXIT_USAGE == 2
    assert backtest.EXIT_INTERRUPTED == 130

    assert backtest.FINAL_SNAPSHOT == "final"
    assert backtest.WIN_BET_TYPE == "win"
    assert backtest.GATE1_RECORD_FILE == "gate1_judgment.json"
    assert backtest.GATE1_FORMAT == "boatev.gate1/2"
    assert backtest.GATE1_MIN_RETURN_RATE == 1.05
    assert backtest.GATE1_MIN_BET_COUNT == 1_000
    assert backtest.GATE1_MIN_CI_LOWER == 0.95

    assert backtest.DEFAULT_BOOTSTRAP_RESAMPLES == 10_000
    assert backtest.DEFAULT_BOOTSTRAP_SEED == 42
    assert backtest.DEFAULT_CI_LEVEL == 0.95
    assert backtest.BOOTSTRAP_CHUNK_TARGET_ELEMS == 2_000_000

    assert backtest.DEFAULT_ODDS_BANDS == (
        ("1.0-2.0", 1.0, 2.0),
        ("2.0-5.0", 2.0, 5.0),
        ("5.0-10.0", 5.0, 10.0),
        ("10.0-20.0", 10.0, 20.0),
        ("20.0-50.0", 20.0, 50.0),
        ("50.0+", 50.0, None),
    )

    assert backtest.STRATEGY_MODEL_BLEND_UNCAPPED == "model_blend_uncapped"
    assert backtest.STRATEGY_GATE1 == "model_blend_uncapped"
    assert backtest.STRATEGY_MODEL_BLEND == "model_blend"
    assert backtest.STRATEGY_FLAT_ALL == "flat_all"
    assert backtest.STRATEGY_BOAT1 == "boat1"
    assert backtest.STRATEGY_MARKET_Q == "market_q"
    assert backtest.STRATEGY_ORDER == (
        "model_blend_uncapped",
        "model_blend",
        "flat_all",
        "boat1",
        "market_q",
    )

    assert issubclass(backtest.BacktestDataError, Exception)
    assert issubclass(backtest.Gate1AlreadyExecutedError, Exception)
    assert issubclass(backtest.TestPeriodOverlapError, ValueError)

    rec_path = tmp_path / "gate1_judgment.json"
    err = backtest.Gate1AlreadyExecutedError(rec_path, {"format": "boatev.gate1/1"})
    assert err.record_path == rec_path
    assert err.existing == {"format": "boatev.gate1/1"}

    r = make_race("202407010101", dt.date(2024, 7, 1))
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.race_id = "other"  # type: ignore[misc]

    ci = backtest.BootstrapCI(
        lower=0.9,
        upper=1.1,
        n_resamples=100,
        seed=42,
        ci_level=0.95,
        n_races_used=10,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        ci.lower = 0.5  # type: ignore[misc]

    for cls, expected_fields in [
        (
            backtest.RaceData,
            (
                "race_id",
                "race_date",
                "close_time",
                "boats",
                "boat_status",
                "p_model",
                "q_market",
                "p_star",
                "odds",
                "won",
                "win_payouts_by_boat",
            ),
        ),
        (
            backtest.BetRecord,
            (
                "strategy",
                "race_id",
                "race_date",
                "close_time",
                "boat",
                "p_model",
                "q_market",
                "p_star",
                "odds",
                "ev",
                "kelly_f",
                "stake_yen",
                "payout_yen",
                "net_profit_yen",
                "is_hit",
                "is_refund",
                "bankroll_after_yen",
            ),
        ),
        (
            backtest.BootstrapCI,
            ("lower", "upper", "n_resamples", "seed", "ci_level", "n_races_used"),
        ),
        (
            backtest.MonthlyStats,
            (
                "month",
                "race_count",
                "bet_count",
                "hit_count",
                "refund_count",
                "total_stake_yen",
                "total_payout_yen",
                "net_profit_yen",
                "return_rate",
                "hit_rate",
            ),
        ),
        (
            backtest.OddsBandStats,
            (
                "band",
                "lower",
                "upper",
                "bet_count",
                "hit_count",
                "total_stake_yen",
                "total_payout_yen",
                "net_profit_yen",
                "return_rate",
                "hit_rate",
            ),
        ),
        (
            backtest.StrategyResult,
            (
                "name",
                "label",
                "description",
                "uses_budget_rules",
                "race_count",
                "bet_count",
                "hit_count",
                "refund_count",
                "total_stake_yen",
                "total_payout_yen",
                "net_profit_yen",
                "return_rate",
                "hit_rate",
                "max_drawdown_yen",
                "max_drawdown_rate",
                "bootstrap_ci",
                "monthly",
                "odds_bands",
                "bets",
                "skip_counts",
                "last_bet_date",
            ),
        ),
        (
            backtest.Gate1Result,
            ("strategy", "passed", "verdict", "checks", "thresholds", "actuals"),
        ),
        (
            backtest.BacktestResult,
            (
                "period_name",
                "start_date",
                "end_date",
                "executed_at",
                "initial_bankroll_yen",
                "virtual_bankroll_yen",
                "model_sha256",
                "temperature",
                "alpha",
                "beta",
                "rules",
                "data_summary",
                "log_loss",
                "strategies",
                "gate1",
            ),
        ),
    ]:
        assert dataclasses.is_dataclass(cls)
        assert tuple(f.name for f in dataclasses.fields(cls)) == expected_fields


# -------------------------------- 2. 時系列ソート・close_time=None 末尾


def test_sort_races_chronologically() -> None:
    d1 = dt.date(2024, 7, 1)
    d2 = dt.date(2024, 7, 2)

    r_d2_early = make_race("202407020101", d2, close_time=dt.time(8, 30))
    r_d1_none_b = make_race("202407010212", d1, close_time=None)
    r_d1_none_a = make_race("202407010101", d1, close_time=None)
    r_d1_night = make_race("202407012412", d1, close_time=dt.time(20, 45))
    r_d1_noon_b = make_race("202407010305", d1, close_time=dt.time(12, 30))
    r_d1_noon_a = make_race("202407010105", d1, close_time=dt.time(12, 30))
    r_d1_morn = make_race("202407010201", d1, close_time=dt.time(10, 0))

    shuffled = [
        r_d2_early,
        r_d1_none_b,
        r_d1_night,
        r_d1_noon_b,
        r_d1_none_a,
        r_d1_morn,
        r_d1_noon_a,
    ]
    before_copy = list(shuffled)
    ordered = backtest.sort_races_chronologically(shuffled)

    assert shuffled == before_copy  # 入力列を破壊しない
    assert [r.race_id for r in ordered] == [
        "202407010201",  # d1 10:00
        "202407010105",  # d1 12:30 (race_id 昇順)
        "202407010305",  # d1 12:30
        "202407012412",  # d1 20:45
        "202407010101",  # d1 close_time=None は同日時刻ありの末尾 (race_id 昇順)
        "202407010212",  # d1 close_time=None
        "202407020101",  # d2 08:30
    ]
    assert backtest.sort_races_chronologically([]) == []

    # simulate_backtest に逆順で渡しても内部で時系列ソートされ advance_date の逆行エラーにならない
    p_hit = (0.50, 0.15, 0.125, 0.075, 0.075, 0.075)
    o_val = (3.0, 5.0, 6.0, 10.0, 10.0, 10.0)
    r_late = make_race(
        "202407020101",
        d2,
        close_time=dt.time(11, 0),
        p_star=p_hit,
        odds=o_val,
        winners=(2,),
        win_payouts_by_boat={2: 500},
    )
    r_early = make_race(
        "202407010101",
        d1,
        close_time=dt.time(11, 0),
        p_star=p_hit,
        odds=o_val,
        winners=(1,),
        win_payouts_by_boat={1: 300},
    )
    res = run_sim([r_late, r_early], initial_bankroll_yen=50_000)
    mb = res.strategies["model_blend"]
    assert [b.race_id for b in mb.bets] == ["202407010101", "202407020101"]
    assert mb.bets[0].bankroll_after_yen == 52_000  # +2,000 円が先に反映される
    assert mb.bets[1].bankroll_after_yen == 51_000


# ---------------------------------------------------------------- 3. 実払戻計算


def test_resolve_win_payout_yen_cases() -> None:
    # 通常的中（100 円あたり払戻の整数切り捨て計算も含む）
    assert backtest.resolve_win_payout_yen(100, 1, win_payouts_by_boat={1: 150}) == (
        150,
        True,
        False,
    )
    assert backtest.resolve_win_payout_yen(300, 2, win_payouts_by_boat={2: 235}) == (
        705,
        True,
        False,
    )
    assert backtest.resolve_win_payout_yen(0, 1, win_payouts_by_boat={1: 150}) == (
        0,
        True,
        False,
    )

    # 通常外れ（2 着以下）
    assert backtest.resolve_win_payout_yen(200, 3, win_payouts_by_boat={1: 150}) == (
        0,
        False,
        False,
    )

    # 同着 1 着（複数勝者それぞれに別個の払戻額）
    tie_payouts = {1: 120, 4: 310}
    assert backtest.resolve_win_payout_yen(200, 1, win_payouts_by_boat=tie_payouts) == (
        240,
        True,
        False,
    )
    assert backtest.resolve_win_payout_yen(200, 4, win_payouts_by_boat=tie_payouts) == (
        620,
        True,
        False,
    )
    assert backtest.resolve_win_payout_yen(200, 2, win_payouts_by_boat=tie_payouts) == (
        0,
        False,
        False,
    )

    # F（フライング）・L（出遅れ）・K（欠場）はすべて返還（is_refund=True, is_hit=False）
    for refund_status in ("F", "L", "K"):
        assert backtest.resolve_win_payout_yen(
            400,
            6,
            win_payouts_by_boat={1: 150},
            boat_status=refund_status,
        ) == (400, False, True)

    # S（スタート後失格）は返還ではなく外れ（0 円）
    assert backtest.resolve_win_payout_yen(
        400,
        5,
        win_payouts_by_boat={1: 150},
        boat_status="S",
    ) == (0, False, False)

    # 中止レースは全艇返還（仮に win_payouts_by_boat に値があっても返還優先）
    assert backtest.resolve_win_payout_yen(
        500,
        1,
        win_payouts_by_boat={1: 200},
        race_canceled=True,
    ) == (500, False, True)

    # 不正引数検証
    for bad_stake in (-100, -1, True, False, 100.5, "100"):
        with pytest.raises(ValueError):
            backtest.resolve_win_payout_yen(
                bad_stake,  # type: ignore[arg-type]
                1,
                win_payouts_by_boat={1: 150},
            )
    for bad_boat in (0, 7, -1, True, False, "1", 1.0):
        with pytest.raises(ValueError):
            backtest.resolve_win_payout_yen(
                100,
                bad_boat,  # type: ignore[arg-type]
                win_payouts_by_boat={1: 150},
            )


def test_payout_integrity_errors() -> None:
    d = dt.date(2024, 7, 1)

    # 同着 1 着（1・2 号艇が won=True）なのに 2 号艇の単勝払戻が欠落 → BacktestDataError
    r_tie_missing = make_race(
        "202407010101",
        d,
        winners=(1, 2),
        win_payouts_by_boat={1: 130},
    )
    with pytest.raises(backtest.BacktestDataError):
        run_sim([r_tie_missing])

    # 単勝勝者の払戻が不在 → BacktestDataError
    r_no_win_payout = make_race(
        "202407010102",
        d,
        winners=(1,),
        win_payouts_by_boat={},
    )
    with pytest.raises(backtest.BacktestDataError):
        run_sim([r_no_win_payout])

    # 払戻額が 0 以下または bool → BacktestDataError
    for bad_pay in (0, -100, True):
        r_bad_pay = make_race(
            "202407010103",
            d,
            winners=(1,),
            win_payouts_by_boat={1: bad_pay},  # type: ignore[dict-item]
        )
        with pytest.raises(backtest.BacktestDataError):
            run_sim([r_bad_pay])


# -------------------------------- 4. 返還ベットの集計除外と BudgetState 整合


def test_refund_exclusion_and_budget_state_consistency() -> None:
    d1 = dt.date(2024, 7, 1)
    d2 = dt.date(2024, 7, 2)
    d3 = dt.date(2024, 7, 3)
    # 2 号艇のみ高 EV: p_star[1]=0.40, odds[1]=4.0 -> EV=1.60, f=0.25*0.6/3=0.05 (>2%上限)
    # bankroll=50,000 で 1 点 1,000 円
    p_star = (0.30, 0.40, 0.10, 0.08, 0.07, 0.05)
    odds = (2.0, 4.0, 8.0, 10.0, 12.0, 15.0)

    races = [
        # R1: 2 号艇が F → 返還（1,000 円投票 → 1,000 円返還、損益 0）
        make_race(
            "202407010101",
            d1,
            close_time=dt.time(10, 0),
            boat_status=(None, "F", None, None, None, None),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 160},
        ),
        # R2: 2 号艇が 1 着 → 的中（1,000 円投票 → 4,000 円払戻、損益 +3,000）
        make_race(
            "202407010102",
            d1,
            close_time=dt.time(11, 0),
            p_star=p_star,
            odds=odds,
            winners=(2,),
            win_payouts_by_boat={2: 400},
        ),
        # R3 (2 日目): 2 号艇が S（スタート後失格）→ 外れ
        # （1,000 円投票 → 0 円、損益 -1,000 で当日損切り到達）
        make_race(
            "202407020101",
            d2,
            close_time=dt.time(10, 0),
            boat_status=(None, "S", None, None, None, None),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 200},
        ),
        # R4 (3 日目): 2 号艇が L（出遅れ）→ 返還（1,000 円投票 → 1,000 円返還、損益 0）
        make_race(
            "202407030101",
            d3,
            close_time=dt.time(11, 0),
            boat_status=(None, "L", None, None, None, None),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 170},
        ),
    ]

    res = run_sim(races, initial_bankroll_yen=50_000)
    mb = res.strategies["model_blend"]

    assert len(mb.bets) == 4
    assert [b.is_refund for b in mb.bets] == [True, False, False, True]
    assert [b.is_hit for b in mb.bets] == [False, True, False, False]
    assert [b.net_profit_yen for b in mb.bets] == [0, 3_000, -1_000, 0]
    assert [b.bankroll_after_yen for b in mb.bets] == [50_000, 53_000, 52_000, 52_000]

    # 返還ベット（2 件）は refund_count に計上し、確定勝敗集計からは除外する
    assert mb.refund_count == 2
    assert mb.bet_count == 2
    assert mb.hit_count == 1
    assert mb.total_stake_yen == 2_000
    assert mb.total_payout_yen == 4_000
    assert mb.net_profit_yen == 2_000
    assert mb.return_rate == pytest.approx(2.0, abs=1e-12)  # (4000+2000)/(2000+2000)=1.5 に歪まない
    assert mb.hit_rate == pytest.approx(0.5, abs=1e-12)

    # 月別・オッズ帯・ブートストラップでも返還ベットが除外されていること
    assert len(mb.monthly) == 1
    m0 = mb.monthly[0]
    assert m0.month == "2024-07"
    assert m0.race_count == 4
    assert m0.bet_count == 2
    assert m0.hit_count == 1
    assert m0.refund_count == 2
    assert m0.total_stake_yen == 2_000
    assert m0.total_payout_yen == 4_000
    assert m0.return_rate == pytest.approx(2.0, abs=1e-12)

    band_2_5 = next(b for b in mb.odds_bands if b.band == "2.0-5.0")
    assert band_2_5.bet_count == 2
    assert band_2_5.total_stake_yen == 2_000
    assert band_2_5.total_payout_yen == 4_000

    assert mb.bootstrap_ci.n_races_used == 2

    # 月購入累計は返還でも戻らない既存仕様:
    # monthly_yen=1,500 で R1 返還 1,000 → R2 は残り 500 にクランプ → R3 見送り
    tight_rules = betting.BettingRules(monthly_yen=1_500, daily_stop_fraction=1.0)
    res_tight = run_sim(races[:3], rules=tight_rules, initial_bankroll_yen=50_000)
    mb_tight = res_tight.strategies["model_blend"]
    assert [(b.race_id, b.stake_yen, b.is_refund) for b in mb_tight.bets] == [
        ("202407010101", 1_000, True),
        ("202407010102", 500, False),
    ]

    # 返還のみ発生（確定ベット 0 件）のときは return_rate=None, hit_rate=None, CI=(None, None)
    res_only_refund = run_sim(races[:1], initial_bankroll_yen=50_000)
    mb_ref = res_only_refund.strategies["model_blend"]
    assert mb_ref.bet_count == 0
    assert mb_ref.refund_count == 1
    assert mb_ref.total_stake_yen == 0
    assert mb_ref.total_payout_yen == 0
    assert mb_ref.net_profit_yen == 0
    assert mb_ref.return_rate is None
    assert mb_ref.hit_rate is None
    assert mb_ref.bootstrap_ci.lower is None
    assert mb_ref.bootstrap_ci.upper is None
    assert mb_ref.bootstrap_ci.n_races_used == 0


# -------------------------------- 5. 資金管理連携（日次損切り・月上限・月替わり）


def test_budget_rules_daily_stop_monthly_cap_and_rollover() -> None:
    p_star = (0.50, 0.15, 0.125, 0.075, 0.075, 0.075)
    odds = (3.0, 5.0, 6.0, 10.0, 10.0, 10.0)  # 1 号艇 EV=1.50, stake=1,000 (bankroll >= 50,000)

    # --- A. 日次損切り（既定 monthly_yen=10,000 * 0.10 = 1,000 円損失で当日停止、翌日再開） ---
    d1 = dt.date(2024, 7, 10)
    d2 = dt.date(2024, 7, 11)
    daily_races = [
        # D1 1R: 1,000 円外れ → daily_pnl = -1,000 で日次損切り到達
        make_race(
            rid(d1, 1),
            d1,
            close_time=dt.time(10, 0),
            p_star=p_star,
            odds=odds,
            winners=(2,),
            win_payouts_by_boat={2: 500},
        ),
        # D1 2R・3R: 高 EV だが当日停止中のため model_blend は見送り
        make_race(
            rid(d1, 2),
            d1,
            close_time=dt.time(11, 0),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        ),
        make_race(
            rid(d1, 3),
            d1,
            close_time=dt.time(12, 0),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        ),
        # D2 1R: 日替わりで解除され再ベット
        make_race(
            rid(d2, 1),
            d2,
            close_time=dt.time(10, 0),
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        ),
    ]
    res_daily = run_sim(daily_races, initial_bankroll_yen=50_000)
    mb_daily = res_daily.strategies["model_blend"]
    assert [b.race_id for b in mb_daily.bets] == [rid(d1, 1), rid(d2, 1)]
    # 定額ベースライン（uses_budget_rules=False）は日次損切りを受けず全 4 レース購入する
    assert res_daily.strategies["boat1"].bet_count == 4
    assert res_daily.strategies["flat_all"].bet_count == 24

    # --- B. 月 10,000 円ハードキャップ・端数クランプ・月替わりリセット ---
    # 日次損切りに掛からないよう別日に分散:
    # 7 月に 9×1,000 円 + 1×600 円 + 残り 400 円クランプ + 枯渇見送り、
    # 8 月 1 日に月枠が 0 にリセットされて再び賭けられることを確認する
    p_600 = (0.24, 0.26, 0.15, 0.15, 0.10, 0.10)
    o_600 = (
        5.0,
        2.5,
        6.0,
        6.0,
        10.0,
        10.0,
    )  # 1 号艇 EV=1.20, f=0.0125 -> bankroll=49,000 で 612.5→600 円

    monthly_races = []
    # 7 月 1〜9 日: 毎日 1R ずつ残高 >= 50,000 円で 1,000 円ベット
    # （初期 52,000 円から 2 勝 +4,000・7 敗 -7,000 → 9 日終了時 49,000 円・累計 9,000 円）
    for day_idx in range(1, 10):
        d = dt.date(2024, 7, day_idx)
        win_boat = 1 if day_idx <= 2 else 2
        pay = {1: 300} if win_boat == 1 else {2: 500}
        monthly_races.append(
            make_race(
                rid(d, 1),
                d,
                p_star=p_star,
                odds=odds,
                winners=(win_boat,),
                win_payouts_by_boat=pay,
            )
        )
    # 7 月 10 日: 残高 49,000 円 × f=0.0125 = 612.5 → 600 円ベット
    # （累計 9,600 円、外れで残高 48,400 円）
    d_jul10 = dt.date(2024, 7, 10)
    monthly_races.append(
        make_race(
            rid(d_jul10, 1),
            d_jul10,
            p_star=p_600,
            odds=o_600,
            winners=(2,),
            win_payouts_by_boat={2: 250},
        )
    )
    # 7 月 11 日: 本来 900 円（48,400*2%=968→900）だが月残枠 400 円にクランプされ累計 10,000 円到達
    d_jul11 = dt.date(2024, 7, 11)
    monthly_races.append(
        make_race(
            rid(d_jul11, 1),
            d_jul11,
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        )
    )
    # 7 月 12 日: 月上限 10,000 円使い切りで見送り
    d_jul12 = dt.date(2024, 7, 12)
    monthly_races.append(
        make_race(
            rid(d_jul12, 1),
            d_jul12,
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        )
    )
    # 8 月 1 日: 月替わりで月購入枠リセット
    # （7 月末残高 48,400 + 800 = 49,200 円を引き継ぎ、2% 上限 984 → 900 円ベット）
    d_aug1 = dt.date(2024, 8, 1)
    monthly_races.append(
        make_race(
            rid(d_aug1, 1),
            d_aug1,
            p_star=p_star,
            odds=odds,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        )
    )

    res_month = run_sim(monthly_races, initial_bankroll_yen=52_000)
    mb_month = res_month.strategies["model_blend"]

    jul_bets = [b for b in mb_month.bets if b.race_date.month == 7]
    aug_bets = [b for b in mb_month.bets if b.race_date.month == 8]
    assert sum(b.stake_yen for b in jul_bets) == 10_000
    assert jul_bets[-2].stake_yen == 600
    assert jul_bets[-1].race_id == rid(d_jul11, 1)
    assert jul_bets[-1].stake_yen == 400
    assert all(b.race_id != rid(d_jul12, 1) for b in mb_month.bets)
    assert len(aug_bets) == 1
    assert aug_bets[0].race_id == rid(d_aug1, 1)
    assert aug_bets[0].stake_yen == 900


# -------------------------------- 6. 最大ドローダウン（レース決済単位・定額 rate=None）


def test_compute_max_drawdown_and_race_level_settlement() -> None:
    # 0 件境界
    assert backtest.compute_max_drawdown(10_000, [], clamp_zero=True) == (0, 0.0)
    assert backtest.compute_max_drawdown(10_000, [], clamp_zero=False) == (0, None)

    # initial_bankroll_yen == 0 で peak == 0 のゼロ除算安全
    assert backtest.compute_max_drawdown(0, [0, -100, 0], clamp_zero=True) == (0, 0.0)

    # clamp_zero=True（資金管理あり）: 10,000 -> 12,000 -> 9,000 -> 9,500 -> 5,000 -> 11,000
    dd_yen, dd_rate = backtest.compute_max_drawdown(
        10_000,
        [2_000, -3_000, 500, -4_500, 6_000],
        clamp_zero=True,
    )
    assert dd_yen == 7_000
    assert dd_rate == pytest.approx(7_000 / 12_000, abs=1e-12)

    # clamp_zero=True で残高 0 クランプ: 1,000 -> 0
    assert backtest.compute_max_drawdown(1_000, [-1_500], clamp_zero=True) == (1_000, 1.0)

    # clamp_zero=False（定額ベースライン）:
    # 非クランプ累積損益なので初期資金 10,000 円を超える DD も正確に測り rate=None
    dd_unclamped_yen, dd_unclamped_rate = backtest.compute_max_drawdown(
        10_000,
        [-150] * 100,
        clamp_zero=False,
    )
    assert dd_unclamped_yen == 15_000
    assert dd_unclamped_rate is None

    # レース決済単位の一本化検証（review-plan 反例 1）:
    # 1 レース 6 艇に各 100 円（計 600 円）賭け、6 号艇（または 1 号艇）が 1,000 円的中（+400 円）。
    # ベット単位だと途中で -500 円の擬似 DD が出るが、レース決済単位なら DD は 0 円になる。
    d = dt.date(2024, 7, 1)
    for win_boat in (6, 1):
        r_single = make_race(
            f"20240701010{win_boat}",
            d,
            odds=(3.0, 5.0, 6.0, 8.0, 9.0, 10.0),
            winners=(win_boat,),
            win_payouts_by_boat={win_boat: 1_000},
        )
        res = run_sim([r_single], initial_bankroll_yen=10_000)
        fa = res.strategies["flat_all"]
        assert fa.uses_budget_rules is False
        assert fa.net_profit_yen == 400
        assert fa.max_drawdown_yen == 0
        assert fa.max_drawdown_rate is None
        assert all(b.bankroll_after_yen is None for b in fa.bets)
        assert all(b.kelly_f is None for b in fa.bets)

        b1 = res.strategies["boat1"]
        assert b1.uses_budget_rules is False
        assert b1.max_drawdown_rate is None
        assert all(b.bankroll_after_yen is None for b in b1.bets)

        # market_q は通常控除下で 0 ベット → uses_budget_rules=True のため DD=(0, 0.0)
        mq = res.strategies["market_q"]
        assert mq.uses_budget_rules is True
        assert mq.bet_count == 0
        assert mq.max_drawdown_yen == 0
        assert mq.max_drawdown_rate == 0.0


# ---------------------------------------------------------------- 7. 月別集計（0 ベット月を含む）


def test_monthly_stats_includes_zero_bet_months() -> None:
    p_bet = (0.50, 0.15, 0.125, 0.075, 0.075, 0.075)
    o_bet = (3.0, 5.0, 6.0, 10.0, 10.0, 10.0)  # 1 号艇 EV=1.50（買い目あり）

    # 2024-07: 買い目あり / 2024-08: レースはあるが全艇 EV<1.10 で model_blend 0 ベット /
    # 2024-09: 評価対象レース 0 件（出力しない） / 2024-10: 買い目あり
    races = [
        make_race(
            "202407150101",
            dt.date(2024, 7, 15),
            p_star=p_bet,
            odds=o_bet,
            winners=(1,),
            win_payouts_by_boat={1: 300},
        ),
        make_race(
            "202408100101",
            dt.date(2024, 8, 10),
            p_star=EXACT_25PCT_Q,
            odds=EXACT_25PCT_ODDS,
            winners=(1,),
            win_payouts_by_boat={1: 150},
        ),
        make_race(
            "202408200101",
            dt.date(2024, 8, 20),
            p_star=EXACT_25PCT_Q,
            odds=EXACT_25PCT_ODDS,
            winners=(2,),
            win_payouts_by_boat={2: 500},
        ),
        make_race(
            "202410050101",
            dt.date(2024, 10, 5),
            p_star=p_bet,
            odds=o_bet,
            winners=(2,),
            win_payouts_by_boat={2: 500},
        ),
    ]
    res = run_sim(races, initial_bankroll_yen=50_000)

    for s_name in backtest.STRATEGY_ORDER:
        st = res.strategies[s_name]
        assert [m.month for m in st.monthly] == ["2024-07", "2024-08", "2024-10"]
        assert [m.race_count for m in st.monthly] == [1, 2, 1]
        assert sum(m.bet_count for m in st.monthly) == st.bet_count
        assert sum(m.net_profit_yen for m in st.monthly) == st.net_profit_yen

    aug_mb = res.strategies["model_blend"].monthly[1]
    assert aug_mb.month == "2024-08"
    assert aug_mb.race_count == 2
    assert aug_mb.bet_count == 0
    assert aug_mb.hit_count == 0
    assert aug_mb.refund_count == 0
    assert aug_mb.total_stake_yen == 0
    assert aug_mb.total_payout_yen == 0
    assert aug_mb.net_profit_yen == 0
    assert aug_mb.return_rate is None
    assert aug_mb.hit_rate is None


# -------------------------------- 8. ブートストラップ 95%CI（再現性・境界・チャンク跨ぎ）


def _reference_chunked_bootstrap(
    pairs: Sequence[tuple[int, int]],
    *,
    n_resamples: int,
    seed: int,
    ci_level: float,
    target_elems: int,
) -> tuple[float, float]:
    stakes = np.asarray([s for s, _ in pairs], dtype=np.float64)
    payouts = np.asarray([p for _, p in pairs], dtype=np.float64)
    m = stakes.shape[0]
    rng = np.random.default_rng(seed)
    chunk_size = max(1, min(n_resamples, target_elems // m))
    ratios = np.empty(n_resamples, dtype=np.float64)
    done = 0
    while done < n_resamples:
        cur = min(chunk_size, n_resamples - done)
        idx = rng.integers(0, m, size=(cur, m))
        ratios[done : done + cur] = payouts[idx].sum(axis=1) / stakes[idx].sum(axis=1)
        done += cur
    alpha_pct = ((1.0 - ci_level) / 2.0) * 100.0
    lo, hi = np.percentile(ratios, [alpha_pct, 100.0 - alpha_pct])
    return float(lo), float(hi)


def test_bootstrap_return_rate_ci_boundaries_and_chunking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # M == 0 境界
    ci0 = backtest.bootstrap_return_rate_ci([], n_resamples=500, seed=42)
    assert ci0 == backtest.BootstrapCI(
        lower=None,
        upper=None,
        n_resamples=500,
        seed=42,
        ci_level=0.95,
        n_races_used=0,
    )

    # M == 1 境界
    ci1 = backtest.bootstrap_return_rate_ci([(200, 450)], n_resamples=500, seed=42)
    assert ci1.n_races_used == 1
    assert ci1.lower == pytest.approx(2.25, abs=1e-12)
    assert ci1.upper == pytest.approx(2.25, abs=1e-12)

    # 定数回収率のレース列では常に点推定値に一致
    ci_const = backtest.bootstrap_return_rate_ci(
        [(100, 120), (200, 240), (500, 600)],
        n_resamples=300,
        seed=7,
    )
    assert ci_const.lower == pytest.approx(1.20, abs=1e-12)
    assert ci_const.upper == pytest.approx(1.20, abs=1e-12)

    # シード再現性と信頼水準の単調性
    rng = np.random.default_rng(99)
    pairs = [(100, int(p)) for p in rng.choice([0, 0, 0, 250, 500], size=80)]
    ci_a = backtest.bootstrap_return_rate_ci(pairs, n_resamples=1_000, seed=42)
    ci_b = backtest.bootstrap_return_rate_ci(pairs, n_resamples=1_000, seed=42)
    assert ci_a == ci_b
    point = sum(p for _, p in pairs) / sum(s for s, _ in pairs)
    assert ci_a.lower is not None and ci_a.upper is not None
    assert 0.0 <= ci_a.lower < point < ci_a.upper

    ci_90 = backtest.bootstrap_return_rate_ci(pairs, n_resamples=1_000, seed=42, ci_level=0.90)
    ci_99 = backtest.bootstrap_return_rate_ci(pairs, n_resamples=1_000, seed=42, ci_level=0.99)
    assert ci_90.lower is not None and ci_90.upper is not None
    assert ci_99.lower is not None and ci_99.upper is not None
    assert ci_99.lower <= ci_90.lower and ci_90.upper <= ci_99.upper

    # 1) 実 BOOTSTRAP_CHUNK_TARGET_ELEMS (2,000,000) を跨ぐケース: M=2,500 * N=1,000 > 2,000,000
    large_pairs = [(100, 300 if i % 4 == 0 else 0) for i in range(2_500)]
    assert len(large_pairs) * 1_000 > backtest.BOOTSTRAP_CHUNK_TARGET_ELEMS
    ci_large = backtest.bootstrap_return_rate_ci(large_pairs, n_resamples=1_000, seed=123)
    exp_lo, exp_hi = _reference_chunked_bootstrap(
        large_pairs,
        n_resamples=1_000,
        seed=123,
        ci_level=0.95,
        target_elems=backtest.BOOTSTRAP_CHUNK_TARGET_ELEMS,
    )
    assert ci_large.n_races_used == 2_500
    assert ci_large.lower == pytest.approx(exp_lo, rel=1e-12, abs=1e-12)
    assert ci_large.upper == pytest.approx(exp_hi, rel=1e-12, abs=1e-12)

    # 2) 小さい BOOTSTRAP_CHUNK_TARGET_ELEMS で端数チャンクが多数発生するケース (23 回 → 8 チャンク)
    monkeypatch.setattr(backtest, "BOOTSTRAP_CHUNK_TARGET_ELEMS", 50)
    small_pairs = pairs[:15]
    ci_multi = backtest.bootstrap_return_rate_ci(small_pairs, n_resamples=23, seed=55)
    exp_lo2, exp_hi2 = _reference_chunked_bootstrap(
        small_pairs,
        n_resamples=23,
        seed=55,
        ci_level=0.95,
        target_elems=50,
    )
    assert ci_multi.lower == pytest.approx(exp_lo2, rel=1e-12, abs=1e-12)
    assert ci_multi.upper == pytest.approx(exp_hi2, rel=1e-12, abs=1e-12)

    # 3) M > BOOTSTRAP_CHUNK_TARGET_ELEMS（整数除算が 0 になり max(1, ...) が効く境界）
    monkeypatch.setattr(backtest, "BOOTSTRAP_CHUNK_TARGET_ELEMS", 10)
    ci_min_chunk = backtest.bootstrap_return_rate_ci(pairs[:25], n_resamples=5, seed=77)
    assert ci_min_chunk.n_races_used == 25
    assert ci_min_chunk.lower is not None and ci_min_chunk.upper is not None


# ---------------------------------------------------------------- 9. オッズ帯境界（50.0 vs 50.0+）


def test_odds_band_boundaries() -> None:
    assert backtest.odds_band_label(1.0) == "1.0-2.0"
    assert backtest.odds_band_label(1.9999) == "1.0-2.0"
    assert backtest.odds_band_label(2.0) == "2.0-5.0"
    assert backtest.odds_band_label(4.9999) == "2.0-5.0"
    assert backtest.odds_band_label(5.0) == "5.0-10.0"
    assert backtest.odds_band_label(9.9999) == "5.0-10.0"
    assert backtest.odds_band_label(10.0) == "10.0-20.0"
    assert backtest.odds_band_label(19.9999) == "10.0-20.0"
    assert backtest.odds_band_label(20.0) == "20.0-50.0"
    # 上限 50.0 は閉区間 "20.0-50.0" に含まれ、50.0 超のみ "50.0+" に入る
    assert backtest.odds_band_label(50.0) == "20.0-50.0"
    assert backtest.odds_band_label(50.0001) == "50.0+"
    assert backtest.odds_band_label(50.1) == "50.0+"
    assert backtest.odds_band_label(180.0) == "50.0+"

    for bad_odds in (0.99, 0.0, -3.0, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            backtest.odds_band_label(bad_odds)  # type: ignore[arg-type]

    # シミュレーション集計でも odds=50.0 は "20.0-50.0"（model_blend 購入対象）、
    # odds=50.1 は "50.0+"（model_blend 対象外・flat_all で計上）に分かれること
    d = dt.date(2024, 7, 1)
    r_boundary = make_race(
        "202407010101",
        d,
        p_star=(0.50, 0.20, 0.15, 0.05, 0.05, 0.05),
        odds=(1.8, 4.0, 8.0, 15.0, 50.0, 50.1),
        winners=(5,),
        win_payouts_by_boat={5: 5_000},
    )
    res = run_sim([r_boundary], initial_bankroll_yen=50_000)
    mb = res.strategies["model_blend"]
    # 5 号艇 (p*=0.05, odds=50.0 -> EV=2.50) は採用、6 号艇 (odds=50.1 > 50.0) は除外
    assert len(mb.bets) == 1
    assert mb.bets[0].boat == 5
    mb_bands = {b.band: b for b in mb.odds_bands}
    assert tuple(mb_bands.keys()) == tuple(b[0] for b in backtest.DEFAULT_ODDS_BANDS)
    assert mb_bands["20.0-50.0"].bet_count == 1
    assert mb_bands["20.0-50.0"].hit_count == 1
    assert mb_bands["50.0+"].bet_count == 0
    assert mb_bands["50.0+"].return_rate is None

    fa_bands = {b.band: b for b in res.strategies["flat_all"].odds_bands}
    assert [fa_bands[name].bet_count for name, _, _ in backtest.DEFAULT_ODDS_BANDS] == [
        1,
        1,
        1,
        1,
        1,
        1,
    ]


# ---------------------------------------------------------------- 10. 対数損失比較


def test_log_loss_comparison_matches_blend() -> None:
    d = dt.date(2024, 7, 1)
    # 通常 6 艇レース + 欠場除外済み 5 艇レース + 同着 1 着レース
    r1 = make_race(
        "202407010101",
        d,
        p_model=(0.45, 0.20, 0.15, 0.10, 0.06, 0.04),
        q_market=EXACT_25PCT_Q,
        p_star=(0.48, 0.17, 0.14, 0.08, 0.07, 0.06),
        odds=EXACT_25PCT_ODDS,
        winners=(1,),
        win_payouts_by_boat={1: 150},
    )
    r2 = make_race(
        "202407010102",
        d,
        boats=(1, 2, 3, 4, 5),
        p_model=(0.35, 0.25, 0.20, 0.12, 0.08),
        q_market=(0.40, 0.25, 0.15, 0.10, 0.10),
        p_star=(0.38, 0.25, 0.17, 0.11, 0.09),
        odds=(1.9, 3.0, 5.0, 7.5, 7.5),
        winners=(2,),
        win_payouts_by_boat={2: 300},
    )
    r3 = make_race(
        "202407010103",
        d,
        p_model=(0.30, 0.30, 0.15, 0.10, 0.10, 0.05),
        q_market=EXACT_25PCT_Q,
        p_star=(0.40, 0.22, 0.14, 0.09, 0.08, 0.07),
        odds=EXACT_25PCT_ODDS,
        winners=(1, 2),
        win_payouts_by_boat={1: 110, 2: 260},
    )

    races = [r1, r2, r3]
    res = run_sim(races)

    p_all = np.concatenate([np.asarray(r.p_model) for r in races])
    q_all = np.concatenate([np.asarray(r.q_market) for r in races])
    ps_all = np.concatenate([np.asarray(r.p_star) for r in races])
    won_all = np.concatenate([np.asarray(r.won, dtype=bool) for r in races])
    groups = np.concatenate(
        [np.full(len(r.boats), idx, dtype=np.int64) for idx, r in enumerate(races)]
    )
    y_all = model.race_targets(won_all, groups, None)
    expected = blend.compare_log_loss(p_all, q_all, ps_all, y_all, groups)

    assert set(res.log_loss.keys()) == {
        "blend",
        "model_only",
        "market_only",
        "uniform",
        "blend_minus_market",
        "model_minus_market",
    }
    for k, val in expected.items():
        assert res.log_loss[k] == pytest.approx(val, rel=1e-12, abs=1e-12), k


# -------------------------------- 11. 比較対象（flat_all ≈75%・boat1・market_q 0 件）


def test_baselines_fair_comparison() -> None:
    d = dt.date(2024, 7, 1)
    # R1: 6 艇すべて有効、1 号艇勝ち
    r1 = make_race(
        "202407010101",
        d,
        close_time=dt.time(10, 0),
        p_star=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
        odds=(3.0, 5.0, 6.0, 10.0, 10.0, 10.0),
        winners=(1,),
        win_payouts_by_boat={1: 300},
    )
    # R2: 1 号艇が欠場（K のため RaceData.boats から除外済みの 5 艇レース）、2 号艇勝ち
    r2 = make_race(
        "202407010102",
        d,
        close_time=dt.time(11, 0),
        boats=(2, 3, 4, 5, 6),
        p_star=(0.45, 0.25, 0.15, 0.10, 0.05),
        odds=(2.0, 3.0, 5.0, 7.5, 15.0),
        winners=(2,),
        win_payouts_by_boat={2: 200},
    )
    # R3: 1 号艇が F（締切後事象なので boats に残り返還扱い）、3 号艇勝ち
    r3 = make_race(
        "202407010103",
        d,
        close_time=dt.time(12, 0),
        boat_status=("F", None, None, None, None, None),
        p_star=EXACT_25PCT_Q,
        odds=EXACT_25PCT_ODDS,
        winners=(3,),
        win_payouts_by_boat={3: 450},
    )

    res = run_sim([r1, r2, r3], initial_bankroll_yen=50_000)
    assert tuple(res.strategies.keys()) == backtest.STRATEGY_ORDER

    # 全 4 戦略で評価対象レース総数（race_count）が一致すること
    for name in backtest.STRATEGY_ORDER:
        assert res.strategies[name].race_count == 3

    assert res.strategies["model_blend"].uses_budget_rules is True
    assert res.strategies["flat_all"].uses_budget_rules is False
    assert res.strategies["boat1"].uses_budget_rules is False
    assert res.strategies["market_q"].uses_budget_rules is True

    # boat1: R1 は 1 号艇的中 (100→300)、R2 は 1 号艇欠場で投票なし、R3 は 1 号艇 F で返還
    b1 = res.strategies["boat1"]
    assert len(b1.bets) == 2
    assert b1.bet_count == 1
    assert b1.refund_count == 1
    assert b1.hit_count == 1
    assert b1.total_stake_yen == 100
    assert b1.total_payout_yen == 300
    assert b1.return_rate == pytest.approx(3.0, abs=1e-12)

    # flat_all: R1(6 艇) + R2(5 艇) + R3(6 艇うち 1 艇 F 返還) → 総投票行 17、確定 16、返還 1
    fa = res.strategies["flat_all"]
    assert len(fa.bets) == 17
    assert fa.bet_count == 16
    assert fa.refund_count == 1
    assert fa.hit_count == 3
    assert fa.total_stake_yen == 1_600
    assert fa.total_payout_yen == 300 + 200 + 450


def test_flat_all_returns_around_75_percent() -> None:
    d0 = dt.date(2024, 7, 1)

    # 1) 決定的比例サイクル（40 レース: 勝者数が EXACT_25PCT_Q = (20, 6, 5, 3, 3, 3)/40 に完全一致）
    winners_cycle = [1] * 20 + [2] * 6 + [3] * 5 + [4] * 3 + [5] * 3 + [6] * 3
    exact_races = [
        make_race(
            f"{d0 + dt.timedelta(days=i // 12):%Y%m%d}01{(i % 12) + 1:02d}",
            d0 + dt.timedelta(days=i // 12),
            close_time=dt.time(10 + (i % 12), 0),
            odds=EXACT_25PCT_ODDS,
            winners=(w,),
            win_payouts_by_boat={w: EXACT_25PCT_PAYOUTS[w]},
        )
        for i, w in enumerate(winners_cycle)
    ]
    res_exact = run_sim(exact_races, bootstrap_resamples=100)
    fa_exact = res_exact.strategies["flat_all"]
    assert fa_exact.bet_count == 40 * 6
    assert fa_exact.total_stake_yen == 24_000
    assert fa_exact.total_payout_yen == 18_000
    assert fa_exact.return_rate == pytest.approx(0.75, abs=1e-12)

    # 2) 乱数サンプリングによる 25% 控除合成ワールド（800 レース）でも回収率が約 75% に収束する
    rng = np.random.default_rng(20261213)
    probs = np.asarray(EXACT_25PCT_Q)
    sampled_winners = rng.choice(np.arange(1, 7), size=800, p=probs)
    mc_races = [
        make_race(
            f"{d0 + dt.timedelta(days=i // 12):%Y%m%d}01{(i % 12) + 1:02d}",
            d0 + dt.timedelta(days=i // 12),
            close_time=dt.time(10 + (i % 12), 0),
            odds=EXACT_25PCT_ODDS,
            winners=(int(w),),
            win_payouts_by_boat={int(w): EXACT_25PCT_PAYOUTS[int(w)]},
        )
        for i, w in enumerate(sampled_winners)
    ]
    res_mc = run_sim(mc_races, bootstrap_resamples=200)
    fa_mc = res_mc.strategies["flat_all"]
    assert fa_mc.bet_count == 800 * 6
    assert fa_mc.return_rate == pytest.approx(0.75, abs=0.035)


def test_market_q_baseline_produces_no_bets_under_takeout() -> None:
    d0 = dt.date(2024, 7, 1)
    # 通常の控除率（Σ 1/o_i > 1）では全艇で q_i * o_i = 1 / Σ(1/o_j) < 1.0 < ev_min=1.10 のため 0 件
    races = [
        make_race(
            rid(d0, rno),
            d0,
            close_time=dt.time(9 + rno, 0),
            p_star=(0.55, 0.15, 0.10, 0.08, 0.07, 0.05),  # model_blend は買い目が出る
            odds=(2.2, 5.0, 6.5, 9.0, 11.0, 14.0),  # Σ 1/o ≈ 1.132 > 1 → q*o ≈ 0.883
            winners=(1,),
            win_payouts_by_boat={1: 220},
        )
        for rno in range(1, 11)
    ]
    res = run_sim(races, initial_bankroll_yen=50_000)
    assert res.strategies["model_blend"].bet_count > 0
    mq = res.strategies["market_q"]
    assert mq.bet_count == 0
    assert mq.bets == ()
    assert mq.total_stake_yen == 0
    assert mq.total_payout_yen == 0
    assert mq.return_rate is None
    assert mq.hit_rate is None

    # 陽性対照: Σ(1/o_j) < 1/1.10 の異常逆控除オッズがあれば market_q も decide_bet 経由で購入する
    r_arb = make_race(
        rid(d0, 12),
        d0,
        close_time=dt.time(21, 0),
        odds=(10.0, 10.0, 10.0, 10.0, 10.0, 10.0),  # q_i = 1/6, q_i * o_i = 1.666... >= 1.10
        winners=(1,),
        win_payouts_by_boat={1: 1_000},
    )
    res_arb = run_sim([r_arb], initial_bankroll_yen=50_000)
    assert res_arb.strategies["market_q"].bet_count == 1


# -------------------------------- 12. ゲート 1 判定境界と一度だけ実行機構


def _dummy_strategy_for_gate1(
    *,
    return_rate: float | None,
    bet_count: int,
    ci_lower: float | None,
) -> Any:
    stake = bet_count * 100
    payout = 0 if return_rate is None else round(stake * return_rate)
    return backtest.StrategyResult(
        name="model_blend",
        label="提案手法",
        description="段階1+2",
        uses_budget_rules=True,
        race_count=max(bet_count, 1),
        bet_count=bet_count,
        hit_count=bet_count // 4,
        refund_count=0,
        total_stake_yen=stake,
        total_payout_yen=payout,
        net_profit_yen=payout - stake,
        return_rate=return_rate,
        hit_rate=(0.25 if bet_count > 0 else None),
        max_drawdown_yen=0,
        max_drawdown_rate=0.0,
        bootstrap_ci=backtest.BootstrapCI(
            lower=ci_lower,
            upper=(None if ci_lower is None else ci_lower + 0.20),
            n_resamples=10_000,
            seed=42,
            ci_level=0.95,
            n_races_used=bet_count,
        ),
        monthly=(),
        odds_bands=(),
        bets=(),
    )


def test_gate1_evaluation_boundaries() -> None:
    # 3 条件すべてちょうど閾値（1.05 / 1000 / 0.95）→ PASS
    g_pass = backtest.evaluate_gate1(
        _dummy_strategy_for_gate1(return_rate=1.05, bet_count=1_000, ci_lower=0.95)
    )
    assert g_pass.passed is True
    assert g_pass.verdict == "PASS"
    assert len(g_pass.checks) == 3
    assert all(g_pass.checks.values())
    assert set(g_pass.checks.keys()) == set(g_pass.thresholds.keys()) == set(g_pass.actuals.keys())

    # 各 1 条件のみ閾値をわずかに下回る → FAIL
    for rr, bc, cil in [
        (1.049999, 1_000, 0.95),
        (1.05, 999, 0.95),
        (1.05, 1_000, 0.949999),
        (None, 0, None),
    ]:
        g_fail = backtest.evaluate_gate1(
            _dummy_strategy_for_gate1(return_rate=rr, bet_count=bc, ci_lower=cil)
        )
        assert g_fail.passed is False
        assert g_fail.verdict == "FAIL"
        assert not all(g_fail.checks.values())


def test_gate1_overlap_detection() -> None:
    # 非重複（train / valid / test 終了翌日以降）は正常通過
    assert backtest.check_test_period_overlap(dt.date(2020, 1, 1), dt.date(2025, 6, 30)) is None
    assert backtest.check_test_period_overlap(dt.date(2024, 7, 1), dt.date(2025, 6, 30)) is None
    assert backtest.check_test_period_overlap(dt.date(2026, 7, 1), dt.date(2026, 12, 31)) is None

    # start > end は重複ではなく通常の ValueError（TestPeriodOverlapError ではない）
    with pytest.raises(ValueError) as exc_info:
        backtest.check_test_period_overlap(dt.date(2024, 8, 1), dt.date(2024, 7, 1))
    assert not isinstance(exc_info.value, backtest.TestPeriodOverlapError)

    # test 期間（2025-07-01〜2026-06-30）と 1 日でも重なれば TestPeriodOverlapError
    for s, e in [
        (dt.date(2025, 6, 30), dt.date(2025, 7, 1)),  # 先頭 1 日重複
        (dt.date(2026, 6, 30), dt.date(2026, 7, 1)),  # 末尾 1 日重複
        (dt.date(2025, 10, 1), dt.date(2025, 10, 1)),  # 内部 1 日
        (dt.date(2025, 7, 1), dt.date(2026, 6, 30)),  # 完全一致
        (dt.date(2024, 7, 1), dt.date(2026, 12, 31)),  # 包含
    ]:
        with pytest.raises(backtest.TestPeriodOverlapError):
            backtest.check_test_period_overlap(s, e)


def test_gate1_record_io_and_o_excl(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    rec_path = backtest.gate1_record_path(reports_dir)
    assert rec_path == reports_dir / "gate1_judgment.json"

    # 不在時は None
    assert backtest.load_gate1_record(reports_dir) is None

    # シリアライズ不能値や NaN/inf はファイルを作る前に BacktestDataError とし、空ファイルを残さない
    for bad_payload in [
        {"nan": float("nan")},
        {"inf": float("inf")},
        {"obj": object()},
    ]:
        with pytest.raises(backtest.BacktestDataError):
            backtest.write_gate1_record_once(reports_dir, bad_payload)
        assert not rec_path.exists()

    # 初回書き込み: UTF-8 LF、ensure_ascii=False
    payload = {
        "format": backtest.GATE1_FORMAT,
        "verdict": "FAIL",
        "note": "一度だけ実行の記録",
    }
    written = backtest.write_gate1_record_once(reports_dir, payload)
    assert written == rec_path
    raw = rec_path.read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"\n")
    assert "一度だけ実行の記録".encode() in raw

    loaded = backtest.load_gate1_record(reports_dir)
    assert loaded == payload

    # 2 回目の書き込みは O_EXCL により Gate1AlreadyExecutedError となり、既存内容を一切書き換えない
    with pytest.raises(backtest.Gate1AlreadyExecutedError) as exc_dup:
        backtest.write_gate1_record_once(
            reports_dir, {"format": backtest.GATE1_FORMAT, "verdict": "PASS"}
        )
    assert exc_dup.value.record_path == rec_path
    assert rec_path.read_bytes() == raw

    # 破損 JSON・空ファイル・非 dict・NaN 定数・不正 UTF-8 もすべて Gate1AlreadyExecutedError で拒否
    for broken_bytes in [
        b"",
        b"{broken json",
        b"[]",
        b"123",
        b'{"format": "boatev.gate1/1", "x": NaN}',
        b"\xff\xfe",
    ]:
        rec_path.write_bytes(broken_bytes)
        with pytest.raises(backtest.Gate1AlreadyExecutedError) as exc_corrupt:
            backtest.load_gate1_record(reports_dir)
        assert exc_corrupt.value.record_path == rec_path


# -------------------------------- 13. パイプライン統合用合成 Parquet & モデル


def _entry_row(race_id: str, boat: int, racer_id: int) -> dict[str, Any]:
    return {
        "race_id": race_id,
        "boat": boat,
        "racer_id": racer_id,
        "name": f"選手{boat}",
        "age": 25 + boat,
        "branch": "東京",
        "weight": 51 + boat,
        "class": CLASSES[boat - 1],
        "nat_win": 7.2 - 0.35 * (boat - 1),
        "nat_2r": 48.0 - 3.0 * (boat - 1),
        "loc_win": 7.0 - 0.30 * (boat - 1),
        "loc_2r": 45.0 - 2.5 * (boat - 1),
        "motor_no": 10 + boat,
        "motor_2r": 38.0 + boat,
        "boat_no": 60 + boat,
        "boat_2r": 34.0 + boat,
    }


def _synth_day_tables(date: dt.date) -> dict[str, list[dict[str, Any]]]:
    """1 日 5R の合成 parse テーブル（通常・欠場 K・中止・同着・F/S 網羅、bet_type='win'）。"""
    races, entries, results, payouts = [], [], [], []
    for rno in range(1, 6):
        r = rid(date, rno)
        k = date.toordinal() + rno
        canceled = rno == 3
        close_t = None if rno == 5 else dt.time(10 + rno, 30)
        races.append(
            {
                "race_id": r,
                "date": date,
                "jcd": JCD,
                "venue": "桐生",
                "rno": rno,
                "race_name": "一般",
                "grade": None,
                "event_name": "合成開催",
                "distance": 1800,
                "close_time": close_t,
                "entry_fixed": False,
                "weather": "晴",
                "wind_dir": WINDS[k % len(WINDS)],
                "wind_speed": k % 5,
                "wave": k % 4,
                "canceled": canceled,
            }
        )
        for b in range(1, 7):
            entries.append(_entry_row(r, b, racer_id=5100 + (b + rno) % 6))
        if canceled:
            continue

        # 1R: 通常（1 号艇 1 着、6 号艇 S）
        # 2R: 6 号艇欠場 K（5 艇レース、1 号艇 1 着）
        # 4R: 1・2 号艇同着 1 着
        # 5R: close_time=None、1 号艇 F（返還）、2 号艇 1 着
        if rno == 4:
            finish_of: dict[int, int | None] = {1: 1, 2: 1, 3: 3, 4: 4, 5: 5, 6: 6}
        elif rno == 5:
            finish_of = {1: None, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5}
        else:
            finish_of = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6}

        for b in range(1, 7):
            st: str | None = None
            course: int | None = b
            exh: float | None = 6.70 + b * 0.02
            st_time: float | None = 0.12 + b * 0.01
            fin = finish_of[b]
            rtime: float | None = None if fin is None else 110.0 + fin
            if rno == 1 and b == 6:
                fin, st, rtime = None, "S", None
            elif rno == 2 and b == 6:
                course, exh, st_time, fin, st, rtime = None, None, None, None, "K", None
            elif rno == 5 and b == 1:
                fin, st, rtime = None, "F", None

            results.append(
                {
                    "race_id": r,
                    "boat": b,
                    "racer_id": 5100 + (b + rno) % 6,
                    "course": course,
                    "exhibition_time": exh,
                    "st": st_time,
                    "finish": fin,
                    "status": st,
                    "status_code": st,
                    "race_time": rtime,
                }
            )
            if fin == 1:
                pay_yen = 130 if (rno == 4 and b == 1) else (240 if rno == 4 else 220)
                payouts.append(
                    {
                        "race_id": r,
                        "bet_type": "win",
                        "combo": str(b),
                        "payout_yen": pay_yen,
                        "popularity": 1 if b == 1 else 2,
                    }
                )
        # 他券種（3連単）行が混在していても単勝 ("win") のみを正しく抽出することを確認
        payouts.append(
            {
                "race_id": r,
                "bet_type": "trifecta",
                "combo": "1-2-3",
                "payout_yen": 1250,
                "popularity": 3,
            }
        )
    return {"races": races, "entries": entries, "results": results, "payouts": payouts}


def _synth_odds_rows(
    date: dt.date, tables: Mapping[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    canceled = {r["race_id"] for r in tables["races"] if r["canceled"]}
    res_map = {(r["race_id"], r["boat"]): r for r in tables["results"]}
    fetched = dt.datetime(date.year, date.month, date.day, 17, 0, tzinfo=pageparse.JST)
    base_odds = {1: 2.2, 2: 4.5, 3: 6.5, 4: 11.0, 5: 15.0, 6: 22.0}
    rows: list[dict[str, Any]] = []
    for e in tables["entries"]:
        r_id, b = e["race_id"], e["boat"]
        if r_id in canceled:
            continue
        got = res_map.get((r_id, b))
        if got is None:
            continue
        if got["status"] == "K":
            # 欠場艇に余分な 0.0 行が残っていても無視されること
            rows.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "snapshot": "final",
                    "odds": 0.0,
                    "fetched_at": fetched,
                }
            )
            continue
        rows.append(
            {
                "race_id": r_id,
                "boat": b,
                "snapshot": "final",
                "odds": base_odds[b],
                "fetched_at": fetched,
            }
        )
        # T-5 スナップショットが混在していても final のみ使われること
        if b == 1:
            rows.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "snapshot": "T-5",
                    "odds": 1.1,
                    "fetched_at": fetched,
                }
            )
    return rows


def place_synth_day(
    cfg: Config,
    date: dt.date,
    tables: Mapping[str, list[dict[str, Any]]],
    *,
    odds_rows: list[dict[str, Any]] | None = None,
    k_sha: str = "k1",
    b_sha: str = "b1",
    pages_sha: str = "p1",
) -> None:
    meta = {parse._META_B: b_sha, parse._META_K: k_sha, parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(cfg.data_dir, date, dict(tables), meta, parse.SCHEMAS)

    races_by_id = {r["race_id"]: r for r in tables["races"]}
    before_rows = sorted(
        pageparse.k_proxy_rows(list(tables["results"]), races_by_id),
        key=lambda r: (r["race_id"], r["boat"]),
    )
    p_meta = {
        pageparse._META_PAGES: pages_sha,
        pageparse._META_KPROXY: pageparse._kproxy_src(cfg.data_dir, date),
        pageparse._META_VERSION: pageparse.PAGEPARSE_VERSION,
    }
    o_rows = _synth_odds_rows(date, tables) if odds_rows is None else odds_rows
    parse.write_tables(
        cfg.data_dir,
        date,
        {"odds_win": o_rows, "before_info": before_rows},
        p_meta,
        pageparse.SCHEMAS,
    )


def save_synth_models(
    models_dir: Path,
    *,
    temperature: float = 0.8,
    alpha: float = 0.9,
    beta: float = 0.2,
    seed: int = 202612,
) -> tuple[str, str]:
    """1 号艇選好の軽量な段階 1・2 モデルを models_dir に保存し (sha256, model_text) を返す。"""
    rng = np.random.default_rng(seed)
    n_rows = 180
    n_cols = len(model.MODEL_FEATURES)
    x = rng.normal(size=(n_rows, n_cols))
    boat_col = model.MODEL_FEATURES.index("boat")
    nat_col = model.MODEL_FEATURES.index("nat_win")
    boats = np.tile(np.arange(1, 7), n_rows // 6)
    x[:, boat_col] = boats
    x[:, nat_col] = 7.5 - 0.5 * boats
    for col_name in model.MODEL_CATEGORICAL:
        idx = model.MODEL_FEATURES.index(col_name)
        x[:, idx] = rng.integers(1, 5, size=n_rows)
    y = (boats == 1).astype(np.float64)

    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(model.MODEL_FEATURES),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=5)
    model_text = booster.model_to_string(num_iteration=5)
    model.save_fundamental(
        models_dir,
        model_text,
        {"temperature": temperature, "features": list(model.MODEL_FEATURES)},
    )
    fm = model.load_fundamental(models_dir)
    sha = fm.meta["model_sha256"]
    blend.save_blend(models_dir, alpha, beta, sha, {"temperature": temperature})
    return sha, model_text


@pytest.fixture(scope="module")
def synth_pipeline_base(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """合成 Parquet（valid 3 日 + test 2 日）+ run_features + 段階 1/2 モデル一式のベース。"""
    root = tmp_path_factory.mktemp("backtest-base")
    cfg = make_cfg(root)
    world: dict[dt.date, dict[str, list[dict[str, Any]]]] = {}
    for d in (*SYNTH_VALID_DAYS, *SYNTH_TEST_DAYS):
        world[d] = _synth_day_tables(d)
        place_synth_day(cfg, d, world[d])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert features.run_features(cfg) == 0, buf.getvalue()
    sha, model_text = save_synth_models(cfg.models_dir)
    return {"root": root, "world": world, "sha": sha, "model_text": model_text}


@pytest.fixture
def bt_env(synth_pipeline_base: dict[str, Any], tmp_path: Path) -> tuple[Config, dict[str, Any]]:
    """各テスト専用に tmp_path へ data/ と models/ を複製した独立環境。"""
    src_root: Path = synth_pipeline_base["root"]
    shutil.copytree(src_root / "data", tmp_path / "data")
    shutil.copytree(src_root / "models", tmp_path / "models")
    cfg = make_cfg(tmp_path)
    return cfg, synth_pipeline_base


# -------------------------------- 14. run_backtest 統合・分離・ゲート 1・異常系


def test_run_backtest_pipeline_integration(
    bt_env: tuple[Config, dict[str, Any]],
    tmp_path: Path,
) -> None:
    cfg, meta = bt_env
    repo_before = {n: tree_state(ROOT / n) for n in ("models", "reports")}

    captured: list[tuple[Any, Path]] = []

    def stub_writer(result: Any, out_dir: Path) -> None:
        captured.append((result, out_dir))
        return None

    custom_out = tmp_path / "out_valid"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = backtest.run_backtest(
            cfg,
            period_name="valid",
            initial_bankroll_yen=50_000,
            bootstrap_resamples=150,
            bootstrap_seed=7,
            out_dir=custom_out,
            report_writer=stub_writer,
        )
    assert code == backtest.EXIT_OK
    assert len(captured) == 1
    result, out_path = captured[0]
    assert out_path == custom_out

    # 1 日 5R のうち 3R は中止なので有効レースは 1 日 4R × 3 日 = 12 レース
    assert result.period_name == "valid"
    assert result.start_date == VALID_P.start
    assert result.end_date == VALID_P.end
    assert result.initial_bankroll_yen == 50_000
    assert result.model_sha256 == meta["sha"]
    assert result.temperature == pytest.approx(0.8)
    assert result.alpha == pytest.approx(0.9)
    assert result.beta == pytest.approx(0.2)
    assert result.gate1 is None
    assert tuple(result.strategies.keys()) == backtest.STRATEGY_ORDER
    for st in result.strategies.values():
        assert st.race_count == 12
        assert [m.month for m in st.monthly] == ["2024-07", "2024-08"]

    # 2R の欠場 K（6 号艇）は除外されているため flat_all の総投票行は (6+5+6+6)*3 = 69 行、
    # 5R の 1 号艇 F（3 日分）は返還になるため確定 66 件・返還 3 件
    fa = result.strategies["flat_all"]
    assert len(fa.bets) == 69
    assert fa.refund_count == 3
    assert fa.bet_count == 66

    # period_name / start / end 省略時は "valid" とみなし、何回でも実行でき gate1 記録は作らない
    for _ in range(2):
        with contextlib.redirect_stdout(io.StringIO()):
            assert (
                backtest.run_backtest(cfg, bootstrap_resamples=50, report_writer=stub_writer)
                == backtest.EXIT_OK
            )
    assert len(captured) == 3
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()

    # カスタム期間（test と重ならない範囲）も実行可能
    with contextlib.redirect_stdout(io.StringIO()):
        assert (
            backtest.run_backtest(
                cfg,
                start=dt.date(2024, 7, 1),
                end=dt.date(2024, 7, 31),
                bootstrap_resamples=50,
                report_writer=stub_writer,
            )
            == backtest.EXIT_OK
        )
    assert captured[-1][0].strategies["flat_all"].race_count == 8  # 7 月の 2 日 × 4R

    repo_after = {n: tree_state(ROOT / n) for n in ("models", "reports")}
    assert repo_before == repo_after


def test_valid_never_reads_test_period_files(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg, _ = bt_env
    tables = ("entries", "races", "results", "payouts", "before_info", "odds_win", "features")
    planted: set[Path] = set()
    for d in SYNTH_TEST_DAYS:
        for t in tables:
            p = parse._dest(cfg.data_dir, t, d)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"corrupted non-parquet test file")
            planted.add(p.resolve())

    opened = _record_opened(monkeypatch)
    with contextlib.redirect_stdout(io.StringIO()):
        code = backtest.run_backtest(
            cfg,
            period_name="valid",
            bootstrap_resamples=50,
            report_writer=lambda res, out: None,
        )
    assert code == backtest.EXIT_OK
    assert planted.isdisjoint(opened)
    for p in opened:
        m = re.fullmatch(r"(\d{8})\.parquet", p.name)
        if m:
            d = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
            assert not (TEST_P.start <= d <= TEST_P.end), p

    # 陽性対照: valid 期間の必須 5 テーブルは開かれていること
    for t in ("features", "results", "races", "odds_win", "payouts"):
        assert parse._dest(cfg.data_dir, t, SYNTH_VALID_DAYS[0]).resolve() in opened, t


def test_gate1_confirm_required_and_execute_once(
    bt_env: tuple[Config, dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, meta = bt_env
    rec_path = backtest.gate1_record_path(cfg.reports_dir)

    # 1) confirm_gate1=False で period_name="test" → データ読込前に stderr 警告し EXIT_USAGE (2)
    opened_no_confirm = _record_opened(monkeypatch)
    code_no_confirm = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=False,
        report_writer=lambda res, out: None,
    )
    captured_io = capsys.readouterr()
    assert code_no_confirm == backtest.EXIT_USAGE
    assert captured_io.err.strip() != ""
    assert opened_no_confirm == []
    assert not rec_path.exists()

    # 2) カスタム期間が test 期間と重複 → TestPeriodOverlapError 送出
    with pytest.raises(backtest.TestPeriodOverlapError):
        backtest.run_backtest(
            cfg,
            start=dt.date(2025, 6, 30),
            end=dt.date(2025, 7, 1),
            report_writer=lambda res, out: None,
        )
    assert not rec_path.exists()

    # 3) 直接呼び出しの不正引数は ValueError
    for bad_kwargs in [
        {"start": dt.date(2024, 7, 1)},
        {"end": dt.date(2024, 7, 31)},
        {"period_name": "valid", "start": dt.date(2024, 7, 1), "end": dt.date(2024, 7, 31)},
        {"start": dt.date(2024, 8, 1), "end": dt.date(2024, 7, 1)},
        {"period_name": "valid", "bootstrap_resamples": 0},
        {"period_name": "valid", "initial_bankroll_yen": -100},
    ]:
        with pytest.raises(ValueError):
            backtest.run_backtest(cfg, report_writer=lambda res, out: None, **bad_kwargs)  # type: ignore[arg-type]

    # 4) 初回 confirm_gate1=True 実行（out_dir を別ディレクトリにしても記録は cfg.reports_dir 直下）
    results_seen: list[Any] = []
    alt_out = tmp_path / "custom_gate1_out"
    code_first = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        out_dir=alt_out,
        bootstrap_seed=42,
        report_writer=lambda res, out: results_seen.append(res),
    )
    capsys.readouterr()
    assert code_first == backtest.EXIT_OK
    assert len(results_seen) == 1
    assert results_seen[0].gate1 is not None
    assert rec_path.is_file()
    first_bytes = rec_path.read_bytes()

    doc = backtest.load_gate1_record(cfg.reports_dir)
    assert doc is not None
    assert doc["format"] == backtest.GATE1_FORMAT
    # カスタム report_writer では予定パスは out_dir だけ
    assert doc["reports"] == {"out_dir": str(alt_out)}
    raw_json = json.dumps(doc, ensure_ascii=False)
    assert meta["sha"] in raw_json
    assert TEST_P.start.isoformat() in raw_json
    assert TEST_P.end.isoformat() in raw_json
    assert results_seen[0].gate1.verdict in raw_json

    # 5) 2 回目: test 期間の Parquet を壊し、一切開く前に EXIT_ERRORS (1) で拒否されることを証明
    for d in SYNTH_TEST_DAYS:
        for t in ("features", "odds_win", "results", "races", "payouts"):
            parse._dest(cfg.data_dir, t, d).write_bytes(b"must not be opened")

    opened_second = _record_opened(monkeypatch)
    code_second = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        out_dir=tmp_path / "another_out",
        report_writer=lambda res, out: results_seen.append(res),
    )
    capsys.readouterr()
    assert code_second == backtest.EXIT_ERRORS
    assert opened_second == []
    assert len(results_seen) == 1
    assert rec_path.read_bytes() == first_bytes


@pytest.mark.parametrize("n", [1, 100, 9_999, 10_001])
def test_gate1_rejects_non_default_bootstrap_resamples(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    n: int,
) -> None:
    cfg, _ = bt_env
    opened = _record_opened(monkeypatch)
    called = False

    def writer(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    with pytest.raises(ValueError, match="10000"):
        backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=VIRTUAL_BANKROLL,
            bootstrap_resamples=n,
            report_writer=writer,
        )
    assert opened == []
    assert called is False
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()


def test_gate1_record_failure_emits_no_result(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    rec_path = backtest.gate1_record_path(cfg.reports_dir)
    calls: list[Any] = []

    def writer(res: Any, out: Path) -> None:
        calls.append(res)

    def deny(*a: Any, **k: Any) -> Any:
        raise PermissionError("denied")

    with monkeypatch.context() as mp:
        mp.setattr(backtest, "write_gate1_record_once", deny)
        code = backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=VIRTUAL_BANKROLL,
            report_writer=writer,
        )
    captured = capsys.readouterr()
    assert code == backtest.EXIT_ERRORS
    assert calls == []
    assert not rec_path.exists()
    assert "ゲート 1 判定" not in captured.out
    assert "回収率" not in captured.out

    # パッチを外した次の実行は通常どおり記録できる
    code2 = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=writer,
    )
    capsys.readouterr()
    assert code2 == backtest.EXIT_OK
    assert len(calls) == 1
    assert rec_path.is_file()


def test_gate1_writer_failure_keeps_record_and_blocks_rerun(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    rec_path = backtest.gate1_record_path(cfg.reports_dir)

    def boom(res: Any, out: Path) -> None:
        raise RuntimeError("writer exploded")

    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=boom,
    )
    captured = capsys.readouterr()
    assert code == backtest.EXIT_ERRORS
    assert "判定記録は保存済み" in captured.err
    assert str(rec_path) in captured.err
    assert "writer exploded" in captured.err
    # 記録保存の行（「ゲート 1 判定記録を保存しました」）だけが出て、判定行・サマリ・指標は出ない
    assert "ゲート 1 判定記録を保存しました" in captured.out
    assert "ゲート 1 判定（" not in captured.out
    assert "回収率" not in captured.out
    assert "バックテスト完了" not in captured.out
    doc = backtest.load_gate1_record(cfg.reports_dir)
    assert doc is not None
    assert doc["judgment"]["verdict"]
    assert "return_rate" in doc["metrics"]
    first_bytes = rec_path.read_bytes()

    for d in SYNTH_TEST_DAYS:
        parse._dest(cfg.data_dir, "features", d).write_bytes(b"must not be opened")
    opened = _record_opened(monkeypatch)
    called = False

    def writer(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    code2 = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=writer,
    )
    capsys.readouterr()
    assert code2 == backtest.EXIT_ERRORS
    assert opened == []
    assert called is False
    assert rec_path.read_bytes() == first_bytes


def test_gate1_o_excl_race_loss_does_not_call_writer(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    rec_path = backtest.gate1_record_path(cfg.reports_dir)
    orig = backtest.write_gate1_record_once
    called = False

    def racing(reports_dir: Path, payload: Any) -> Path:
        # 存在確認の後に別プロセスが先に作った状況を再現する
        reports_dir.mkdir(parents=True, exist_ok=True)
        rec_path.write_text('{"other": "process"}', encoding="utf-8")
        return orig(reports_dir, payload)

    def writer(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(backtest, "write_gate1_record_once", racing)
    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=writer,
    )
    captured = capsys.readouterr()
    assert code == backtest.EXIT_ERRORS
    assert called is False
    # 記録を作れなかったので、判定・サマリ・指標はどれも出ない（記録保存の行も出ない）
    assert "ゲート 1 判定" not in captured.out
    assert "回収率" not in captured.out
    assert "バックテスト完了" not in captured.out
    assert json.loads(rec_path.read_text(encoding="utf-8")) == {"other": "process"}


def test_gate1_record_reports_match_default_writer_output(
    bt_env: tuple[Config, dict[str, Any]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    out = tmp_path / "gate1_default_out"
    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        out_dir=out,
    )
    capsys.readouterr()
    assert code == backtest.EXIT_OK
    doc = backtest.load_gate1_record(cfg.reports_dir)
    assert doc is not None
    reports = doc["reports"]
    assert set(reports) == {
        "out_dir",
        "html",
        "summary_csv",
        "monthly_csv",
        "odds_bands_csv",
        "bets_csv",
    }
    assert reports["out_dir"] == str(out)
    for key, p in reports.items():
        if key != "out_dir":
            assert Path(p).is_file(), key
    actual = {p.name for p in out.iterdir()}
    assert actual == {Path(p).name for k, p in reports.items() if k != "out_dir"}


def test_gate1_corrupted_record_blocks_before_reading_test_data(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    rec_path = backtest.gate1_record_path(cfg.reports_dir)
    rec_path.parent.mkdir(parents=True, exist_ok=True)
    rec_path.write_bytes(b"{corrupted gate1 record")

    for d in SYNTH_TEST_DAYS:
        parse._dest(cfg.data_dir, "features", d).write_bytes(b"must not be opened")

    opened = _record_opened(monkeypatch)
    called = False

    def should_not_run(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=should_not_run,
    )
    capsys.readouterr()
    assert code == backtest.EXIT_ERRORS
    assert opened == []
    assert called is False
    assert rec_path.read_bytes() == b"{corrupted gate1 record"


@pytest.mark.parametrize(
    "failure_mode",
    [
        "no_data_days",
        "stale_features",
        "no_final_odds",
        "missing_models",
        "mismatched_blend_sha",
        "missing_tie_payout",
        "duplicate_win_payout",
        "bad_win_combo",
    ],
)
def test_run_backtest_clean_failures(
    bt_env: tuple[Config, dict[str, Any]],
    failure_mode: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, meta = bt_env
    d0 = SYNTH_TEST_DAYS[0]

    if failure_mode == "no_data_days":
        for d in SYNTH_TEST_DAYS:
            for t in ("entries", "features"):
                parse._dest(cfg.data_dir, t, d).unlink()
    elif failure_mode == "stale_features":
        # features 生成後に before_info の指紋だけ変わり stale になるケース
        place_synth_day(cfg, d0, meta["world"][d0], pages_sha="changed_sha")
    elif failure_mode == "no_final_odds":
        for d in SYNTH_TEST_DAYS:
            place_synth_day(cfg, d, meta["world"][d], odds_rows=[])
        with contextlib.redirect_stdout(io.StringIO()):
            assert features.run_features(cfg) == 0
    elif failure_mode == "missing_models":
        shutil.rmtree(cfg.models_dir)
    elif failure_mode == "mismatched_blend_sha":
        blend.save_blend(cfg.models_dir, 0.5, 0.5, "f" * 64, {"temperature": 0.8})
    elif failure_mode == "missing_tie_payout":
        # 4R（1・2 号艇同着）から 2 号艇の単勝払戻だけ欠落させる
        tables = {k: [dict(r) for r in rows] for k, rows in meta["world"][d0].items()}
        tables["payouts"] = [
            p
            for p in tables["payouts"]
            if not (p["race_id"] == rid(d0, 4) and p["bet_type"] == "win" and p["combo"] == "2")
        ]
        place_synth_day(cfg, d0, tables)
        with contextlib.redirect_stdout(io.StringIO()):
            assert features.run_features(cfg) == 0
    elif failure_mode == "duplicate_win_payout":
        # write_tables の一意検査をバイパスして重複 win 行を持つ Parquet を直接置く
        p_path = parse._dest(cfg.data_dir, "payouts", d0)
        tbl = pq.read_table(p_path)
        rows = tbl.to_pylist()
        win_row = next(r for r in rows if r["bet_type"] == "win")
        rows.append(dict(win_row))
        pq.write_table(pa.Table.from_pylist(rows, schema=tbl.schema), p_path)
    elif failure_mode == "bad_win_combo":
        p_path = parse._dest(cfg.data_dir, "payouts", d0)
        tbl = pq.read_table(p_path)
        rows = tbl.to_pylist()
        for r in rows:
            if r["bet_type"] == "win":
                r["combo"] = "7"
                break
        pq.write_table(pa.Table.from_pylist(rows, schema=tbl.schema), p_path)

    writer_called = False

    def fail_writer(res: Any, out: Path) -> None:
        nonlocal writer_called
        writer_called = True

    # period_name="test", confirm_gate1=True の失敗時も gate1_judgment.json が作られないことを検証
    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=fail_writer,
    )
    capsys.readouterr()
    assert code == backtest.EXIT_ERRORS
    assert writer_called is False
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()


def test_run_backtest_keyboard_interrupt_returns_130(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env

    def raise_interrupt(*a: Any, **k: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(features, "stale_days", raise_interrupt)
    code = backtest.run_backtest(
        cfg,
        period_name="valid",
        report_writer=lambda res, out: None,
    )
    capsys.readouterr()
    assert code == backtest.EXIT_INTERRUPTED
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()


def test_no_pickle_in_backtest() -> None:
    # 未実装スタブのまま緑にならないよう公開関数の存在もあわせて確認する
    assert callable(backtest.run_backtest)
    assert callable(backtest.simulate_backtest)

    path = ROOT / "boatev" / "backtest.py"
    assert path.is_file()
    src = path.read_text(encoding="utf-8").lower()
    assert "pickle" not in src
    assert "joblib" not in src


# -------------------------------- 15. ゲート 1 判定の上限外し（s11 W1）


def _uncapped_race(
    race_date: dt.date,
    rno: int,
    *,
    win: bool,
    hour: int | None = None,
) -> Any:
    """1 号艇 p*=0.50・オッズ 3.0（EV 1.5）で買い目が出るレース。win=False は 2 号艇が勝つ。"""
    return make_race(
        rid(race_date, rno),
        race_date,
        close_time=dt.time(8 + (rno if hour is None else hour) % 14, 0),
        p_star=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
        odds=(3.0, 5.0, 6.0, 10.0, 10.0, 10.0),
        winners=(1,) if win else (2,),
        win_payouts_by_boat={1: 300} if win else {2: 500},
    )


def _sim(races: Sequence[Any], **kwargs: Any) -> Any:
    params: dict[str, Any] = {
        "rules": betting.BettingRules(),
        "initial_bankroll_yen": 50_000,
        "bootstrap_resamples": 200,
        "bootstrap_seed": 42,
    }
    params.update(kwargs)
    return backtest.simulate_backtest(races, **params)


def test_uncapped_strategy_ignores_monthly_cap_and_daily_stop() -> None:
    # 2024-07 の 20 日 × 10R = 200 レース。初日（7/1）は全敗（日次損切りに当たる連敗日）、他は全勝。
    races = []
    for day in range(20):
        d = dt.date(2024, 7, 1) + dt.timedelta(days=day)
        for rno in range(1, 11):
            races.append(_uncapped_race(d, rno, win=(day != 0)))
    res = _sim(races)
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]

    # 上限ありは月 10,000 円で止まる（100 円以上の賭けなので件数 ≤ 100）。日次損切りも効く
    assert mb.total_stake_yen <= 10_000
    assert len(mb.bets) <= 100
    assert mb.skip_counts[betting.SKIP_MONTHLY_BUDGET_EXHAUSTED] > 0
    assert mb.skip_counts[betting.SKIP_DAILY_STOP_LOSS] == 9  # 初日 1 件目の負けで停止
    assert sum(1 for b in mb.bets if b.race_date == dt.date(2024, 7, 1)) == 1

    # 上限なしは全 200 件を買い、連敗日（7/1）も 10 件すべて買い続ける
    assert len(unc.bets) == 200
    assert unc.bet_count == 200
    assert sum(1 for b in unc.bets if b.race_date == dt.date(2024, 7, 1)) == 10
    assert all(b.stake_yen >= 100 for b in unc.bets)
    assert unc.total_stake_yen > 10_000
    assert dict(unc.skip_counts) == {
        betting.SKIP_NO_VALID_RUNNERS: 0,
        betting.SKIP_NO_QUALIFYING_CANDIDATE: 0,
        betting.SKIP_BELOW_MIN_UNIT: 0,
    }
    # 同じ資金・同じ買い目選別・同じ賭け金計算なので、最初の 1 件は上限ありと同一
    assert unc.bets[0].boat == mb.bets[0].boat == 1
    assert unc.bets[0].stake_yen == mb.bets[0].stake_yen == 1_000
    assert unc.bets[0].kelly_f == mb.bets[0].kelly_f
    # 仮想資金は払戻で増減し、BetRecord に決済後残高が入る
    bank = 50_000
    for b in unc.bets:
        bank = max(0, bank + b.payout_yen - b.stake_yen)
        assert b.bankroll_after_yen == bank
    # 最大ドローダウンは仮想資金ベース（0 でクランプ、率あり）。初日の連敗分が DD になる
    exp_dd = backtest.compute_max_drawdown(
        50_000, [b.net_profit_yen for b in unc.bets], clamp_zero=True
    )
    assert (unc.max_drawdown_yen, unc.max_drawdown_rate) == exp_dd
    assert unc.max_drawdown_yen == 50_000 - unc.bets[9].bankroll_after_yen
    assert unc.max_drawdown_rate is not None and unc.max_drawdown_rate > 0


def test_gate1_judged_on_uncapped_strategy() -> None:
    races = []
    for day in range(20):
        d = dt.date(2024, 7, 1) + dt.timedelta(days=day)
        for rno in range(1, 11):
            races.append(_uncapped_race(d, rno, win=(rno % 2 == 0)))
    res = _sim(races, include_gate1=True)
    assert res.gate1 is not None
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]
    assert unc.bet_count != mb.bet_count  # 判定元を取り違えたら検出できる入力
    assert res.gate1.strategy == "model_blend_uncapped"
    assert dict(res.gate1.actuals) == {
        "return_rate": unc.return_rate,
        "bet_count": unc.bet_count,
        "ci_lower": unc.bootstrap_ci.lower,
    }
    assert res.gate1 == backtest.evaluate_gate1(unc)
    # valid（include_gate1 既定）は判定しない
    assert _sim(races).gate1 is None


def test_gate1_passes_when_only_capped_lacks_bets() -> None:
    # 2024-07-01 から 100 日 × 12R = 1,200 レース、偶数 R だけ的中（回収率 1.5 倍前後）
    races = []
    for day in range(100):
        d = dt.date(2024, 7, 1) + dt.timedelta(days=day)
        for rno in range(1, 13):
            races.append(_uncapped_race(d, rno, win=(rno % 2 == 0)))
    res = _sim(races, include_gate1=True, period_name="test")
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]

    assert mb.bet_count < backtest.GATE1_MIN_BET_COUNT
    assert backtest.evaluate_gate1(mb).passed is False  # 上限ありで判定すると件数不足で FAIL
    assert unc.bet_count >= backtest.GATE1_MIN_BET_COUNT
    assert unc.return_rate is not None and unc.return_rate >= backtest.GATE1_MIN_RETURN_RATE
    assert unc.bootstrap_ci.lower is not None
    assert unc.bootstrap_ci.lower >= backtest.GATE1_MIN_CI_LOWER
    assert res.gate1 is not None
    assert res.gate1.strategy == "model_blend_uncapped"
    assert res.gate1.passed is True
    assert res.gate1.verdict == "PASS"


def test_virtual_bankroll_sets_uncapped_initial_bankroll() -> None:
    d = dt.date(2024, 7, 1)
    races = [_uncapped_race(d, 1, win=True), _uncapped_race(d, 2, win=False)]

    res = _sim(races, initial_bankroll_yen=10_000, virtual_bankroll_yen=100_000)
    assert res.initial_bankroll_yen == 10_000
    assert res.virtual_bankroll_yen == 100_000
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]
    # 上限なし: 資金 100,000 円の 2% = 2,000 円、ケリー 6,250 円 → 1 点上限 1,000 円
    assert unc.bets[0].stake_yen == 1_000
    assert unc.bets[0].bankroll_after_yen == 100_000 - 1_000 + 3_000
    # 上限あり: initial_bankroll_yen=10,000 円のまま（2% = 200 円）
    assert mb.bets[0].stake_yen == 200
    assert mb.bets[0].bankroll_after_yen == 10_000 - 200 + 600

    # 省略時は initial_bankroll_yen と同じ
    res_default = _sim(races, initial_bankroll_yen=10_000)
    assert res_default.virtual_bankroll_yen == 10_000
    assert res_default.strategies["model_blend_uncapped"].bets[0].stake_yen == 200

    with pytest.raises(ValueError):
        _sim(races, virtual_bankroll_yen=-1)


def test_gate1_record_has_reference_capped_metrics(
    bt_env: tuple[Config, dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    seen: list[Any] = []
    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        initial_bankroll_yen=10_000,
        virtual_bankroll_yen=VIRTUAL_BANKROLL,
        report_writer=lambda res, out: seen.append(res),
    )
    out = capsys.readouterr().out
    assert code == backtest.EXIT_OK
    (result,) = seen
    assert result.virtual_bankroll_yen == VIRTUAL_BANKROLL
    assert result.initial_bankroll_yen == 10_000
    assert "model_blend_uncapped" in out and "参考" in out

    doc = backtest.load_gate1_record(cfg.reports_dir)
    assert doc is not None
    assert doc["format"] == "boatev.gate1/2"
    assert doc["judgment"]["strategy"] == "model_blend_uncapped"
    assert doc["budget_limits"] == {"monthly_cap": False, "daily_stop_loss": False}
    assert doc["config"]["virtual_bankroll_yen"] == VIRTUAL_BANKROLL
    assert doc["config"]["initial_bankroll_yen"] == 10_000
    assert doc["config"]["bootstrap_resamples"] == backtest.DEFAULT_BOOTSTRAP_RESAMPLES

    unc = result.strategies["model_blend_uncapped"]
    mb = result.strategies["model_blend"]
    for key, st in (("metrics", unc), ("reference_capped", mb)):
        part = doc[key]
        assert part["strategy"] == st.name
        assert part["race_count"] == st.race_count
        assert part["bet_count"] == st.bet_count
        assert part["refund_count"] == st.refund_count
        assert part["total_stake_yen"] == st.total_stake_yen
        assert part["total_payout_yen"] == st.total_payout_yen
        assert part["return_rate"] == st.return_rate
        assert part["max_drawdown_yen"] == st.max_drawdown_yen
        assert part["bootstrap_ci"] == dataclasses.asdict(st.bootstrap_ci)
        assert part["skip_counts"] == dict(st.skip_counts)
        expected_last = None if st.last_bet_date is None else st.last_bet_date.isoformat()
        assert part["last_bet_date"] == expected_last
    assert doc["reference_capped"]["used_for_judgment"] is False
    assert doc["reference_capped"]["budget_limits"] == {
        "monthly_cap": True,
        "daily_stop_loss": True,
    }
    assert "log_loss" in doc["metrics"]
    # 判定値は上限なし戦略の指標そのもの
    assert doc["judgment"]["actuals"] == {
        "return_rate": unc.return_rate,
        "bet_count": unc.bet_count,
        "ci_lower": unc.bootstrap_ci.lower,
    }
    assert "参考" in doc["note"] and "model_blend_uncapped" in doc["note"]


def test_test_period_requires_virtual_bankroll(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg, _ = bt_env

    def forbid(*a: Any, **k: Any) -> Any:
        raise AssertionError("仮想資金なしの拒否時は記録・モデル・データを読んではいけない")

    monkeypatch.setattr(backtest, "load_gate1_record", forbid)
    monkeypatch.setattr(model, "load_fundamental", forbid)
    monkeypatch.setattr(blend, "load_blend", forbid)
    opened = _record_opened(monkeypatch)
    called = False

    def writer(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    with pytest.raises(ValueError, match="virtual_bankroll_yen"):
        backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=None,
            report_writer=writer,
        )
    assert opened == []
    assert called is False
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()

    # 負数も記録・モデルを読む前に ValueError
    with pytest.raises(ValueError, match="virtual_bankroll_yen"):
        backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=-1,
            report_writer=writer,
        )
    assert opened == []
    assert called is False
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()


def test_skip_counts_and_last_bet_date_reported(tmp_path: Path) -> None:
    from boatev import backtest_report

    # 仮想資金 5,000 円: 2% = 100 円で 1 件目を賭けて外れ → 4,900 円（2% = 98 円）。
    # 以後は 100 円未満で見送りが続き、件数が止まる
    races = []
    for day in range(5):
        d = dt.date(2024, 7, 1) + dt.timedelta(days=day)
        for rno in range(1, 4):
            races.append(_uncapped_race(d, rno, win=False))
    res = _sim(
        races,
        initial_bankroll_yen=50_000,
        virtual_bankroll_yen=5_000,
        include_gate1=True,
        period_name="test",
    )
    unc = res.strategies["model_blend_uncapped"]
    assert unc.bet_count == 1
    assert unc.bets[0].stake_yen == 100
    assert unc.skip_counts[betting.SKIP_BELOW_MIN_UNIT] == len(races) - 1
    assert unc.last_bet_date == dt.date(2024, 7, 1)
    assert set(unc.skip_counts) == {
        betting.SKIP_NO_VALID_RUNNERS,
        betting.SKIP_NO_QUALIFYING_CANDIDATE,
        betting.SKIP_BELOW_MIN_UNIT,
    }
    # 上限ありは全理由を数える。定額戦略は買い目選別を通さないので空
    mb = res.strategies["model_blend"]
    assert set(mb.skip_counts) == set(betting.SKIP_REASONS)
    assert sum(mb.skip_counts.values()) + len(mb.bets) == len(races)
    assert res.strategies["flat_all"].skip_counts == {}
    assert res.strategies["flat_all"].last_bet_date == dt.date(2024, 7, 5)

    # summary.csv
    paths = backtest_report.write_reports(res, tmp_path / "out")
    with paths.summary_csv.open("r", encoding="utf-8", newline="") as f:
        rows = {r["strategy"]: r for r in csv.DictReader(f)}
    row = rows["model_blend_uncapped"]
    assert row["skip_below_min_unit"] == str(len(races) - 1)
    assert row["skip_no_qualifying_candidate"] == "0"
    assert row["skip_daily_stop_loss"] == ""  # 上限なしでは起こらない理由は空欄
    assert row["last_bet_date"] == "2024-07-01"
    assert row["strategy_initial_bankroll_yen"] == "5000"
    assert row["virtual_bankroll_yen"] == "5000"
    assert rows["flat_all"]["skip_below_min_unit"] == ""
    assert rows["model_blend"]["strategy_initial_bankroll_yen"] == "50000"

    # ゲート 1 記録（判定戦略と参考の両方）
    payload = backtest._build_gate1_payload(res, {"out_dir": str(tmp_path / "out")})
    rec = backtest.write_gate1_record_once(tmp_path / "reports", payload)
    doc = json.loads(rec.read_text(encoding="utf-8"))
    assert doc["metrics"]["skip_counts"][betting.SKIP_BELOW_MIN_UNIT] == len(races) - 1
    assert doc["metrics"]["last_bet_date"] == "2024-07-01"
    assert doc["reference_capped"]["skip_counts"] == dict(mb.skip_counts)
    assert doc["config"]["virtual_bankroll_yen"] == 5_000


def test_uncapped_path_not_exposed_by_betting_or_config(tmp_path: Path) -> None:
    import inspect

    from boatev.config import ConfigError

    # betting の月 1 万円上限は残る
    with pytest.raises(ValueError):
        betting.BettingRules(monthly_yen=10_001)
    assert betting.MONTHLY_BUDGET_HARD_CAP_YEN == 10_000

    # 設定の月 1 万円上限も残る
    text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
    bad_text, n = re.subn(r"(?m)^(\s*monthly_yen:).*$", r"\1 10001", text)
    assert n == 1
    bad_cfg = tmp_path / "config.yaml"
    bad_cfg.write_text(bad_text, encoding="utf-8")
    with pytest.raises(ConfigError, match="monthly_yen"):
        load_config(bad_cfg)

    # betting に上限外しの引数・関数が無い（シグネチャは s09 のまま）
    assert tuple(inspect.signature(betting.decide_bet).parameters) == (
        "boats",
        "p_star",
        "odds",
        "rules",
        "state",
        "race_date",
        "mask",
        "bankroll_yen",
    )
    assert tuple(inspect.signature(betting.apply_bet).parameters) == (
        "state",
        "race_date",
        "decision",
        "rules",
    )
    assert tuple(inspect.signature(betting.settle_bet).parameters) == (
        "state",
        "race_date",
        "stake_yen",
        "payout_yen",
        "rules",
    )
    names = [n.lower() for n in dir(betting)]
    assert not any("uncap" in n or "no_cap" in n or "nocap" in n for n in names)
    src = (ROOT / "boatev" / "betting.py").read_text(encoding="utf-8").lower()
    assert "uncapped" not in src
    # 上限外しの戦略は backtest の中だけにある
    assert backtest.STRATEGY_GATE1 == backtest.STRATEGY_MODEL_BLEND_UNCAPPED


def _status_races() -> list[Any]:
    """1 号艇が買い目になる 1 日 1 レースの列。返還（F・L・K）・外れ（S）・同着・通常の的中と外れ。

    1 日 1 件・月 7 件で、上限ありでも月 10,000 円と日次損切りが効かない（1 件 1,000 円）。
    """
    p_bet = (0.50, 0.15, 0.125, 0.075, 0.075, 0.075)
    o_bet = (3.0, 5.0, 6.0, 10.0, 10.0, 10.0)
    specs: list[tuple[tuple[str | None, ...], tuple[int, ...], dict[int, int]]] = [
        (("F", None, None, None, None, None), (2,), {2: 500}),  # 1 号艇 F → 返還
        ((None, None, None, None, None, None), (1, 2), {1: 280, 2: 450}),  # 同着 → 的中
        (("L", None, None, None, None, None), (3,), {3: 600}),  # 1 号艇 L → 返還
        (("S", None, None, None, None, None), (2,), {2: 500}),  # 1 号艇 S → 外れ
        (("K", None, None, None, None, None), (2,), {2: 500}),  # 1 号艇 K → 返還
        ((None, None, None, None, None, None), (1,), {1: 300}),  # 通常の的中
        ((None, None, None, None, None, None), (4,), {4: 1000}),  # 通常の外れ
    ]
    races = []
    for i, (status, winners, pays) in enumerate(specs):
        d = dt.date(2024, 7, 1) + dt.timedelta(days=i)
        races.append(
            make_race(
                rid(d, 1),
                d,
                boat_status=status,
                p_star=p_bet,
                odds=o_bet,
                winners=winners,
                win_payouts_by_boat=pays,
            )
        )
    return races


def test_uncapped_matches_capped_refund_rules_when_caps_do_not_bind() -> None:
    races = _status_races()
    res = _sim(races, initial_bankroll_yen=50_000, virtual_bankroll_yen=50_000)
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]

    # 上限が効かない入力であること（上限ありの見送りは 0 件）
    assert sum(mb.skip_counts.values()) == 0
    assert len(mb.bets) == len(races) == 7

    fields = (
        "race_id",
        "boat",
        "stake_yen",
        "payout_yen",
        "net_profit_yen",
        "is_hit",
        "is_refund",
        "bankroll_after_yen",
        "kelly_f",
    )
    assert [tuple(getattr(b, f) for f in fields) for b in unc.bets] == [
        tuple(getattr(b, f) for f in fields) for b in mb.bets
    ]
    for key in ("bet_count", "refund_count", "hit_count", "total_stake_yen", "total_payout_yen"):
        assert getattr(unc, key) == getattr(mb, key), key
    assert unc.return_rate == mb.return_rate
    assert (unc.max_drawdown_yen, unc.max_drawdown_rate) == (
        mb.max_drawdown_yen,
        mb.max_drawdown_rate,
    )

    # 返還規則の中身（F・L・K は返還、S は外れ、同着は 1 号艇の払戻で的中）
    by_race = {b.race_id[:8]: b for b in unc.bets}
    for day in ("20240701", "20240703", "20240705"):
        assert by_race[day].is_refund is True
        assert by_race[day].payout_yen == by_race[day].stake_yen
    assert by_race["20240704"].is_refund is False and by_race["20240704"].is_hit is False
    assert by_race["20240704"].payout_yen == 0
    tie = by_race["20240702"]
    assert tie.is_hit is True and tie.payout_yen == tie.stake_yen * 280 // 100
    assert unc.refund_count == 3
    assert unc.bet_count == 4
    assert unc.hit_count == 2


def test_uncapped_drawdown_uses_virtual_bankroll() -> None:
    races = _status_races()
    res = _sim(races, initial_bankroll_yen=10_000, virtual_bankroll_yen=50_000)
    unc = res.strategies["model_blend_uncapped"]
    mb = res.strategies["model_blend"]
    assert unc.bets[0].stake_yen == 1_000  # 仮想資金 50,000 円の 2%
    assert mb.bets[0].stake_yen == 200  # 初期資金 10,000 円の 2%

    unc_pnls = [b.net_profit_yen for b in unc.bets]  # 1 日 1 レース 1 件なのでレース損益と同じ
    expected = backtest.compute_max_drawdown(50_000, unc_pnls, clamp_zero=True)
    wrong = backtest.compute_max_drawdown(10_000, unc_pnls, clamp_zero=True)
    assert expected != wrong  # 初期資金を取り違えたら検出できる入力
    assert unc.max_drawdown_yen > 0
    assert (unc.max_drawdown_yen, unc.max_drawdown_rate) == expected
    assert (mb.max_drawdown_yen, mb.max_drawdown_rate) == backtest.compute_max_drawdown(
        10_000, [b.net_profit_yen for b in mb.bets], clamp_zero=True
    )


@pytest.mark.parametrize("virtual", [0, 4_900, 4_999])
def test_test_period_rejects_unbettable_virtual_bankroll(
    bt_env: tuple[Config, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    virtual: int,
) -> None:
    cfg, _ = bt_env

    def forbid(*a: Any, **k: Any) -> Any:
        raise AssertionError("賭けられない仮想資金の拒否時は記録・モデル・データを読んではいけない")

    monkeypatch.setattr(backtest, "load_gate1_record", forbid)
    monkeypatch.setattr(model, "load_fundamental", forbid)
    monkeypatch.setattr(blend, "load_blend", forbid)
    opened = _record_opened(monkeypatch)
    called = False

    def writer(res: Any, out: Path) -> None:
        nonlocal called
        called = True

    with pytest.raises(ValueError, match="1 件も賭けられない仮想資金") as exc_info:
        backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=virtual,
            report_writer=writer,
        )
    assert "5,000 円以上" in str(exc_info.value)  # 既定ルール（2%・100 円単位）の下限の目安
    assert opened == []
    assert called is False
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()


def test_test_period_accepts_minimum_bettable_virtual_bankroll(
    bt_env: tuple[Config, dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg, _ = bt_env
    rules = betting.BettingRules.from_config(cfg)
    # 境界は betting.compute_stake_yen の 2% 上限と一致する
    assert betting.compute_stake_yen(0.9, 3.0, 5_000, rules)[0] == 100
    assert betting.compute_stake_yen(0.9, 3.0, 4_999, rules)[0] == 0

    # valid では 0 を許したまま（記録は作らない）
    assert (
        backtest.run_backtest(
            cfg,
            period_name="valid",
            virtual_bankroll_yen=0,
            bootstrap_resamples=50,
            report_writer=lambda res, out: None,
        )
        == backtest.EXIT_OK
    )
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()

    seen: list[Any] = []
    code = backtest.run_backtest(
        cfg,
        period_name="test",
        confirm_gate1=True,
        virtual_bankroll_yen=5_000,
        report_writer=lambda res, out: seen.append(res),
    )
    capsys.readouterr()
    assert code == backtest.EXIT_OK
    assert len(seen) == 1
    assert seen[0].virtual_bankroll_yen == 5_000
    assert backtest.gate1_record_path(cfg.reports_dir).is_file()


# -------------------------------- 16. 単勝特払い（s14 W1）


def test_resolve_win_payout_tokubarai_pays_70_for_every_boat() -> None:
    tok = {4: 70}
    for stake, expected in ((100, 70), (300, 210), (150, 105), (110, 77), (0, 0)):
        for boat in range(1, 7):
            # 1 着艇（辞書にある艇）だけ is_hit。他艇・失格 S の艇も 70 円/100 で払い戻す
            status = "S" if boat == 2 else None
            got = backtest.resolve_win_payout_yen(
                stake, boat, win_payouts_by_boat=tok, boat_status=status
            )
            assert got == (expected, boat == 4, False), (stake, boat)
    assert backtest.WIN_TOKUBARAI_PER100 == 70
    assert backtest.MIN_WIN_PAYOUT_PER100 == 100
    assert backtest.is_win_tokubarai(tok) is True
    assert backtest.is_win_tokubarai({1: 100}) is False
    assert backtest.is_win_tokubarai({1: 120, 4: 310}) is False


def test_resolve_win_payout_tokubarai_refund_precedence() -> None:
    tok = {4: 70}
    assert backtest.resolve_win_payout_yen(300, 1, win_payouts_by_boat=tok, race_canceled=True) == (
        300,
        False,
        True,
    )
    for st in ("K", "F", "L"):
        for boat in (1, 4):
            assert backtest.resolve_win_payout_yen(
                300, boat, win_payouts_by_boat=tok, boat_status=st
            ) == (300, False, True)


def _payouts_table(rows: Sequence[tuple[str, str, int]]) -> pa.Table:
    return pa.table(
        {
            "race_id": [r[0] for r in rows],
            "bet_type": ["win"] * len(rows),
            "combo": [r[1] for r in rows],
            "payout_yen": [r[2] for r in rows],
        }
    )


def test_win_tokubarai_detection_rejects_ambiguous_payouts() -> None:
    d = dt.date(2024, 7, 1)
    race_id = rid(d, 1)
    bad_cases: list[dict[int, int]] = [
        {1: 70, 2: 150},
        {1: 70, 2: 70},
        {1: 99},
        {1: 69},
        {1: 71},
    ]
    for bad in bad_cases:
        # resolve
        with pytest.raises(backtest.BacktestDataError):
            backtest.resolve_win_payout_yen(100, 1, win_payouts_by_boat=bad)
        # _extract_win_payouts（payouts の表から）
        table = _payouts_table([(race_id, str(b), p) for b, p in bad.items()])
        with pytest.raises(backtest.BacktestDataError, match=race_id):
            backtest._extract_win_payouts(table)
        # simulate_backtest（_validate_race_data 経由）
        winner = next(iter(bad))
        race = make_race(race_id, d, winners=(winner,), win_payouts_by_boat=bad)
        with pytest.raises(backtest.BacktestDataError, match=race_id):
            run_sim([race])

    # 100 は通常の払戻
    assert backtest.resolve_win_payout_yen(100, 1, win_payouts_by_boat={1: 100}) == (
        100,
        True,
        False,
    )
    assert backtest.resolve_win_payout_yen(100, 2, win_payouts_by_boat={1: 100}) == (
        0,
        False,
        False,
    )
    # 特払い 1 行は通る
    assert backtest._extract_win_payouts(_payouts_table([(race_id, "4", 70)])) == {race_id: {4: 70}}
    race_ok = make_race(race_id, d, winners=(4,), win_payouts_by_boat={4: 70})
    run_sim([race_ok])


def test_simulate_backtest_tokubarai_race_counts_as_settled() -> None:
    d = dt.date(2024, 7, 1)
    race = make_race(
        rid(d, 1),
        d,
        p_star=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
        odds=(3.0, 5.0, 6.0, 10.0, 10.0, 10.0),
        winners=(4,),
        win_payouts_by_boat={4: 70},
    )
    res = run_sim([race])

    flat = res.strategies["flat_all"]
    assert flat.bet_count == 6
    assert flat.refund_count == 0
    assert len(flat.bets) == 6
    for b in flat.bets:
        assert b.payout_yen == b.stake_yen * 70 // 100
        assert b.is_refund is False
        assert b.is_hit is (b.boat == 4)
    assert flat.total_payout_yen == sum(b.stake_yen * 70 // 100 for b in flat.bets)
    assert flat.total_payout_yen == 6 * flat.bets[0].stake_yen * 70 // 100

    mb = res.strategies["model_blend"]
    assert len(mb.bets) == 1
    bet = mb.bets[0]
    assert bet.boat == 1 and bet.is_hit is False and bet.is_refund is False
    assert bet.payout_yen == bet.stake_yen * 70 // 100
    assert bet.bankroll_after_yen == 50_000 + bet.payout_yen - bet.stake_yen
    assert mb.refund_count == 0
    assert mb.bet_count == 1
