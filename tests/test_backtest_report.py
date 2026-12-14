"""boatev.backtest_report（HTML / CSV レポート出力）の単体テストおよび run_backtest E2E テスト。

すべてのテストデータ・モデル・出力先は tmp_path 配下のみで完結し、
リポジトリ直下の data/・models/・reports/・config.yaml には一切触れない。
"""

from __future__ import annotations

import contextlib
import csv
import dataclasses
import datetime as dt
import io
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pytest

from boatev import (
    backtest,
    backtest_report,
    betting,
    blend,
    features,
    model,
    pageparse,
    parse,
    split,
)
from boatev.config import Config, load_config

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = ROOT / "config.example.yaml"
JCD = "01"
CLASSES = ("A1", "A2", "B1", "B2", "B1", "A2")
WINDS = tuple(features.WIND_CODES.keys())

VALID_P = next(p for p in split.DEFAULT_PERIODS if p.name == "valid")
TEST_P = next(p for p in split.DEFAULT_PERIODS if p.name == "test")


def _make_cfg(base: Path) -> Config:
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


def _tree_state(path: Path) -> tuple[tuple[str, int, int], ...] | None:
    if not path.exists():
        return None
    return tuple(
        sorted(
            (str(p.relative_to(path)), p.stat().st_mtime_ns, p.stat().st_size)
            for p in path.rglob("*")
        )
    )


def _as_bool(raw: str) -> bool:
    low = raw.strip().lower()
    assert low in ("true", "false"), f"bool 文字列でない: {raw!r}"
    return low == "true"


def _sample_backtest_result(*, gate1: Any = None) -> Any:
    """全 4 戦略（確定・返還・0 ベット月・定額 DD rate=None・0 ベット）を含む BacktestResult。"""
    rules = betting.BettingRules(
        ev_min=1.10,
        p_min=0.05,
        odds_max=50.0,
        kelly=0.25,
        bet_cap_fraction=0.02,
        bet_cap_yen=1_000,
        unit_yen=100,
        monthly_yen=10_000,
        daily_stop_fraction=0.10,
    )
    d_jul = dt.date(2024, 7, 10)
    d_aug = dt.date(2024, 8, 5)

    races = [
        # 7 月 R1: model_blend が 1 号艇に 1,000 円賭けて的中（3.0 倍 → 3,000 円）
        backtest.RaceData(
            race_id="202407100101",
            race_date=d_jul,
            close_time=dt.time(11, 30),
            boats=(1, 2, 3, 4, 5, 6),
            boat_status=(None, None, None, None, None, None),
            p_model=(0.48, 0.16, 0.13, 0.09, 0.08, 0.06),
            q_market=(0.35, 0.21, 0.14, 0.12, 0.10, 0.08),
            p_star=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
            odds=(3.0, 5.0, 6.0, 10.0, 10.0, 10.0),
            won=(True, False, False, False, False, False),
            win_payouts_by_boat={1: 300},
        ),
        # 7 月 R2: close_time=None、2 号艇が F（model_blend が 2 号艇に賭けて返還）
        backtest.RaceData(
            race_id="202407100102",
            race_date=d_jul,
            close_time=None,
            boats=(1, 2, 3, 4, 5, 6),
            boat_status=(None, "F", None, None, None, None),
            p_model=(0.25, 0.42, 0.12, 0.08, 0.07, 0.06),
            q_market=(0.40, 0.20, 0.15, 0.10, 0.08, 0.07),
            p_star=(0.28, 0.40, 0.11, 0.08, 0.07, 0.06),
            odds=(2.0, 4.0, 6.0, 9.0, 12.0, 15.0),
            won=(True, False, False, False, False, False),
            win_payouts_by_boat={1: 160},
        ),
        # 8 月 R1: 25% 控除オッズと一致し model_blend は買い目 0 件（0 ベット月の検証用）
        backtest.RaceData(
            race_id="202408050101",
            race_date=d_aug,
            close_time=dt.time(14, 0),
            boats=(1, 2, 3, 4, 5, 6),
            boat_status=(None, None, None, None, None, None),
            p_model=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
            q_market=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
            p_star=(0.50, 0.15, 0.125, 0.075, 0.075, 0.075),
            odds=(1.5, 5.0, 6.0, 10.0, 10.0, 55.0),
            won=(False, True, False, False, False, False),
            win_payouts_by_boat={2: 500},
        ),
    ]

    sha = "0123456789abcdef" * 4
    res = backtest.simulate_backtest(
        races,
        rules=rules,
        initial_bankroll_yen=50_000,
        period_name="valid" if gate1 is None else "test",
        start_date=dt.date(2024, 7, 1),
        end_date=dt.date(2024, 8, 31),
        model_sha256=sha,
        temperature=1.25,
        alpha=0.65,
        beta=0.45,
        data_summary={"days": 2, "races": 3, "rows": 18},
        bootstrap_resamples=200,
        bootstrap_seed=42,
    )
    if gate1 is not None:
        res = dataclasses.replace(res, gate1=gate1)
    return res


# ---------------------------------------------------------------- 1. ReportPaths と非 pickle


def test_report_paths_frozen_and_no_pickle(tmp_path: Path) -> None:
    assert dataclasses.is_dataclass(backtest_report.ReportPaths)
    field_names = tuple(f.name for f in dataclasses.fields(backtest_report.ReportPaths))
    assert field_names == (
        "out_dir",
        "html",
        "summary_csv",
        "monthly_csv",
        "odds_bands_csv",
        "bets_csv",
    )
    rp = backtest_report.ReportPaths(
        out_dir=tmp_path,
        html=tmp_path / "report.html",
        summary_csv=tmp_path / "summary.csv",
        monthly_csv=tmp_path / "monthly.csv",
        odds_bands_csv=tmp_path / "odds_bands.csv",
        bets_csv=tmp_path / "bets.csv",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        rp.html = tmp_path / "other.html"  # type: ignore[misc]

    report_mod_path = ROOT / "boatev" / "backtest_report.py"
    assert report_mod_path.is_file()
    src = report_mod_path.read_text(encoding="utf-8").lower()
    assert "pickle" not in src
    assert "joblib" not in src


# ---------------------------------------------------------------- 2. render_html 単体テスト


def test_render_html_self_contained_japanese_and_all_sections() -> None:
    res = _sample_backtest_result(gate1=None)
    html_text = backtest_report.render_html(res)

    # 単体完結 HTML（インライン <style> を持ち、外部 CSS/JS/フォント/画像 URL を一切参照しない）
    assert "<!doctype html>" in html_text.lower()
    assert "<html" in html_text.lower()
    assert "<style" in html_text.lower()
    assert "</html>" in html_text.lower()
    assert "http://" not in html_text.lower()
    assert "https://" not in html_text.lower()
    assert not re.search(r"<link\b[^>]*rel=", html_text, flags=re.I)
    assert not re.search(r"<script\b[^>]*src=", html_text, flags=re.I)

    # 日本語表記の主要セクション
    for word in ("回収率", "ベット", "的中率", "ドローダウン", "対数損失", "月別", "オッズ"):
        assert word in html_text, word

    # 全 4 戦略の表示と公平性注記（資金管理適用有無・None の '-' 表示）
    for s_name in backtest.STRATEGY_ORDER:
        st = res.strategies[s_name]
        assert s_name in html_text
        assert st.label in html_text
    assert "-" in html_text  # 定額戦略の DD 率 None や 0 ベット回収率 None のハイフン表記

    # 対数損失比較・月別（0 ベット月 2024-08 を含む）・オッズ帯全 6 区分
    assert f"{res.log_loss['blend']:.4f}" in html_text
    assert f"{res.log_loss['model_only']:.4f}" in html_text
    assert f"{res.log_loss['market_only']:.4f}" in html_text
    assert "2024-07" in html_text
    assert "2024-08" in html_text
    for band_label, _, _ in backtest.DEFAULT_ODDS_BANDS:
        assert band_label in html_text

    # 出所メタデータ（期間・モデル sha256・T・α・β・初期資金・主要設定値）
    assert res.period_name in html_text
    assert res.start_date.isoformat() in html_text
    assert res.end_date.isoformat() in html_text
    assert res.model_sha256 in html_text
    assert "1.25" in html_text  # temperature
    assert "0.65" in html_text  # alpha
    assert "0.45" in html_text  # beta
    assert "1.1" in html_text  # ev_min
    assert "50,000" in html_text or "50000" in html_text


def test_render_html_escapes_xss_and_handles_gate1_variants() -> None:
    base = _sample_backtest_result(gate1=None)

    # Gate 1 バナー: PASS と FAIL の両方を描画確認
    g_pass = backtest.Gate1Result(
        strategy=backtest.STRATEGY_GATE1,
        passed=True,
        verdict="PASS",
        checks={"return_rate": True, "bet_count": True, "ci_lower": True},
        thresholds={"return_rate": 1.05, "bet_count": 1_000, "ci_lower": 0.95},
        actuals={"return_rate": 1.12, "bet_count": 1_250, "ci_lower": 0.98},
    )
    html_pass = backtest_report.render_html(_sample_backtest_result(gate1=g_pass))
    assert "PASS" in html_pass
    assert "105" in html_pass or "1.05" in html_pass
    assert "1,000" in html_pass or "1000" in html_pass

    g_fail = backtest.Gate1Result(
        strategy=backtest.STRATEGY_GATE1,
        passed=False,
        verdict="FAIL",
        checks={"return_rate": False, "bet_count": False, "ci_lower": False},
        thresholds={"return_rate": 1.05, "bet_count": 1_000, "ci_lower": 0.95},
        actuals={"return_rate": 0.92, "bet_count": 120, "ci_lower": 0.81},
    )
    html_fail = backtest_report.render_html(_sample_backtest_result(gate1=g_fail))
    assert "FAIL" in html_fail

    # XSS 防御（html.escape）: 動的な文字列フィールドにタグ・引用符を入れても生タグが出ないこと
    xss_script = '<script>alert("xss")</script>'
    xss_img = '<img src=x onerror="alert(1)">'
    mb = base.strategies["model_blend"]
    poisoned_bet = dataclasses.replace(mb.bets[0], race_id=f"R{xss_img}")
    poisoned_mb = dataclasses.replace(
        mb,
        label=f"提案{xss_script}",
        description=f'説明"quoted"&{xss_img}',
        bets=(poisoned_bet, *mb.bets[1:]),
    )
    poisoned_strategies = dict(base.strategies)
    poisoned_strategies["model_blend"] = poisoned_mb
    poisoned_gate1 = dataclasses.replace(g_fail, verdict=f"FAIL{xss_script}")
    poisoned_res = dataclasses.replace(
        base,
        period_name=f"custom{xss_script}",
        executed_at=f"2026-12-13T12:00:00+09:00{xss_img}",
        model_sha256=f"sha{xss_script}",
        strategies=poisoned_strategies,
        gate1=poisoned_gate1,
    )

    escaped_html = backtest_report.render_html(poisoned_res)
    assert xss_script not in escaped_html
    assert "<img src=x" not in escaped_html
    assert "&lt;script&gt;" in escaped_html
    assert "&quot;" in escaped_html


# -------------------------------- 3. write_reports と CSV 4 本の厳密検証


def test_write_reports_csv_schemas_values_provenance_and_utf8_lf(tmp_path: Path) -> None:
    res = _sample_backtest_result(gate1=None)
    out_dir = tmp_path / "レポート出力" / "valid_20261213"

    paths = backtest_report.write_reports(res, out_dir)
    assert isinstance(paths, backtest_report.ReportPaths)
    assert paths == backtest_report.ReportPaths(
        out_dir=out_dir,
        html=out_dir / "report.html",
        summary_csv=out_dir / "summary.csv",
        monthly_csv=out_dir / "monthly.csv",
        odds_bands_csv=out_dir / "odds_bands.csv",
        bets_csv=out_dir / "bets.csv",
    )

    # 全 5 ファイルが存在し、UTF-8 LF 改行のみで、一時ファイル（.*.tmp）が残っていないこと
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "bets.csv",
        "monthly.csv",
        "odds_bands.csv",
        "report.html",
        "summary.csv",
    ]
    for p in (
        paths.html,
        paths.summary_csv,
        paths.monthly_csv,
        paths.odds_bands_csv,
        paths.bets_csv,
    ):
        raw = p.read_bytes()
        assert len(raw) > 0
        assert b"\r" not in raw, p.name
        assert raw.endswith(b"\n"), p.name
        raw.decode("utf-8")

    provenance_cols = {
        "period_name",
        "start_date",
        "end_date",
        "model_sha256",
        "temperature",
        "alpha",
        "beta",
    }

    def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames is not None
            return list(reader.fieldnames), list(reader)

    # --- 1) summary.csv ---
    sum_cols, sum_rows = read_csv(paths.summary_csv)
    assert provenance_cols <= set(sum_cols)
    assert {
        "strategy",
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
        "ci_lower",
        "ci_upper",
        "initial_bankroll_yen",
        "ev_min",
        "p_min",
        "odds_max",
        "kelly",
        "monthly_yen",
        "daily_stop_fraction",
    } <= set(sum_cols)
    assert len(sum_rows) == 5
    assert [r["strategy"] for r in sum_rows] == list(backtest.STRATEGY_ORDER)

    for row in sum_rows:
        st = res.strategies[row["strategy"]]
        assert row["period_name"] == res.period_name
        assert row["start_date"] == res.start_date.isoformat()
        assert row["end_date"] == res.end_date.isoformat()
        assert row["model_sha256"] == res.model_sha256
        assert float(row["temperature"]) == pytest.approx(res.temperature)
        assert float(row["alpha"]) == pytest.approx(res.alpha)
        assert float(row["beta"]) == pytest.approx(res.beta)
        assert int(row["initial_bankroll_yen"]) == res.initial_bankroll_yen
        assert _as_bool(row["uses_budget_rules"]) == st.uses_budget_rules
        assert int(row["race_count"]) == st.race_count
        assert int(row["bet_count"]) == st.bet_count
        assert int(row["hit_count"]) == st.hit_count
        assert int(row["refund_count"]) == st.refund_count
        assert int(row["total_stake_yen"]) == st.total_stake_yen
        assert int(row["total_payout_yen"]) == st.total_payout_yen
        assert int(row["net_profit_yen"]) == st.net_profit_yen
        assert int(row["max_drawdown_yen"]) == st.max_drawdown_yen
        if st.return_rate is None:
            assert row["return_rate"] == ""
        else:
            assert float(row["return_rate"]) == pytest.approx(st.return_rate, rel=1e-6)
        if st.max_drawdown_rate is None:
            assert row["max_drawdown_rate"] == ""
        else:
            assert float(row["max_drawdown_rate"]) == pytest.approx(st.max_drawdown_rate, rel=1e-6)

    # --- 2) monthly.csv ---
    mon_cols, mon_rows = read_csv(paths.monthly_csv)
    assert provenance_cols <= set(mon_cols)
    assert {
        "strategy",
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
    } <= set(mon_cols)
    expected_monthly_count = sum(len(res.strategies[s].monthly) for s in backtest.STRATEGY_ORDER)
    assert len(mon_rows) == expected_monthly_count == 10  # 5 戦略 × 2 か月 (2024-07, 2024-08)
    aug_mb_row = next(
        r for r in mon_rows if r["strategy"] == "model_blend" and r["month"] == "2024-08"
    )
    assert int(aug_mb_row["race_count"]) == 1
    assert int(aug_mb_row["bet_count"]) == 0
    assert aug_mb_row["return_rate"] == ""
    assert aug_mb_row["model_sha256"] == res.model_sha256

    # --- 3) odds_bands.csv ---
    ob_cols, ob_rows = read_csv(paths.odds_bands_csv)
    assert provenance_cols <= set(ob_cols)
    assert {
        "strategy",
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
    } <= set(ob_cols)
    assert len(ob_rows) == 5 * len(backtest.DEFAULT_ODDS_BANDS) == 30
    plus_row = next(r for r in ob_rows if r["strategy"] == "flat_all" and r["band"] == "50.0+")
    assert float(plus_row["lower"]) == pytest.approx(50.0)
    assert plus_row["upper"] == ""
    assert int(plus_row["bet_count"]) == 1

    # --- 4) bets.csv ---
    bet_cols, bet_rows = read_csv(paths.bets_csv)
    assert provenance_cols <= set(bet_cols)
    assert {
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
    } <= set(bet_cols)
    expected_bets = [b for s_name in backtest.STRATEGY_ORDER for b in res.strategies[s_name].bets]
    assert len(bet_rows) == len(expected_bets)
    for row, exp in zip(bet_rows, expected_bets, strict=True):
        assert row["strategy"] == exp.strategy
        assert row["race_id"] == exp.race_id
        assert row["race_date"] == exp.race_date.isoformat()
        if exp.close_time is None:
            assert row["close_time"] == ""
        else:
            assert row["close_time"].startswith(exp.close_time.strftime("%H:%M"))
        assert int(row["boat"]) == exp.boat
        assert int(row["stake_yen"]) == exp.stake_yen
        assert int(row["payout_yen"]) == exp.payout_yen
        assert int(row["net_profit_yen"]) == exp.net_profit_yen
        assert _as_bool(row["is_hit"]) == exp.is_hit
        assert _as_bool(row["is_refund"]) == exp.is_refund
        if exp.bankroll_after_yen is None:
            assert row["bankroll_after_yen"] == ""
        else:
            assert int(row["bankroll_after_yen"]) == exp.bankroll_after_yen
        assert row["model_sha256"] == res.model_sha256


# -------------------------------- 4. run_backtest 既定 report_writer E2E


def _place_e2e_day(cfg: Config, date: dt.date) -> None:
    races, entries, results, payouts, odds_rows = [], [], [], [], []
    fetched = dt.datetime(date.year, date.month, date.day, 16, 0, tzinfo=pageparse.JST)
    for rno in range(1, 3):
        r_id = f"{date:%Y%m%d}{JCD}{rno:02d}"
        races.append(
            {
                "race_id": r_id,
                "date": date,
                "jcd": JCD,
                "venue": "桐生",
                "rno": rno,
                "race_name": "一般",
                "grade": None,
                "event_name": "E2E開催",
                "distance": 1800,
                "close_time": dt.time(11 + rno, 0),
                "entry_fixed": False,
                "weather": "晴",
                "wind_dir": WINDS[(date.day + rno) % len(WINDS)],
                "wind_speed": 2,
                "wave": 1,
                "canceled": False,
            }
        )
        base_odds = {1: 2.4, 2: 4.5, 3: 6.5, 4: 10.0, 5: 14.0, 6: 20.0}
        for b in range(1, 7):
            entries.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "racer_id": 5200 + b,
                    "name": f"選手{b}",
                    "age": 26 + b,
                    "branch": "東京",
                    "weight": 52,
                    "class": CLASSES[b - 1],
                    "nat_win": 7.4 - 0.4 * (b - 1),
                    "nat_2r": 50.0 - 3.0 * (b - 1),
                    "loc_win": 7.1 - 0.3 * (b - 1),
                    "loc_2r": 46.0 - 2.5 * (b - 1),
                    "motor_no": 20 + b,
                    "motor_2r": 40.0,
                    "boat_no": 70 + b,
                    "boat_2r": 36.0,
                }
            )
            results.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "racer_id": 5200 + b,
                    "course": b,
                    "exhibition_time": 6.72 + b * 0.01,
                    "st": 0.14,
                    "finish": b,
                    "status": None,
                    "status_code": None,
                    "race_time": 110.0 + b,
                }
            )
            odds_rows.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "snapshot": "final",
                    "odds": base_odds[b],
                    "fetched_at": fetched,
                }
            )
        payouts.append(
            {
                "race_id": r_id,
                "bet_type": "win",
                "combo": "1",
                "payout_yen": 240,
                "popularity": 1,
            }
        )

    tables: Mapping[str, list[dict[str, Any]]] = {
        "races": races,
        "entries": entries,
        "results": results,
        "payouts": payouts,
    }
    meta = {parse._META_B: "b1", parse._META_K: "k1", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(cfg.data_dir, date, dict(tables), meta, parse.SCHEMAS)

    races_by_id = {r["race_id"]: r for r in races}
    before_rows = sorted(
        pageparse.k_proxy_rows(results, races_by_id),
        key=lambda r: (r["race_id"], r["boat"]),
    )
    p_meta = {
        pageparse._META_PAGES: "p1",
        pageparse._META_KPROXY: pageparse._kproxy_src(cfg.data_dir, date),
        pageparse._META_VERSION: pageparse.PAGEPARSE_VERSION,
    }
    parse.write_tables(
        cfg.data_dir,
        date,
        {"odds_win": odds_rows, "before_info": before_rows},
        p_meta,
        pageparse.SCHEMAS,
    )


def _save_e2e_models(models_dir: Path) -> str:
    rng = np.random.default_rng(77)
    n_rows = 120
    x = rng.normal(size=(n_rows, len(model.MODEL_FEATURES)))
    boats = np.tile(np.arange(1, 7), n_rows // 6)
    x[:, model.MODEL_FEATURES.index("boat")] = boats
    for col_name in model.MODEL_CATEGORICAL:
        x[:, model.MODEL_FEATURES.index(col_name)] = rng.integers(1, 4, size=n_rows)
    y = (boats == 1).astype(np.float64)
    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(model.MODEL_FEATURES),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=4)
    model.save_fundamental(
        models_dir,
        booster.model_to_string(num_iteration=4),
        {"temperature": 0.9, "features": list(model.MODEL_FEATURES)},
    )
    sha = model.load_fundamental(models_dir).meta["model_sha256"]
    blend.save_blend(models_dir, 0.8, 0.3, sha, {"temperature": 0.9})
    return sha


def test_run_backtest_e2e_generates_html_and_csv_reports(tmp_path: Path) -> None:
    repo_before = {n: _tree_state(ROOT / n) for n in ("models", "reports")}
    cfg = _make_cfg(tmp_path)

    for d in (dt.date(2024, 7, 1), dt.date(2024, 7, 2), dt.date(2025, 7, 1)):
        _place_e2e_day(cfg, d)
    with contextlib.redirect_stdout(io.StringIO()):
        assert features.run_features(cfg) == 0
    sha = _save_e2e_models(cfg.models_dir)

    # 1) valid 期間・out_dir 省略・report_writer 省略（既定 write_reports が遅延 import で呼ばれる）
    with contextlib.redirect_stdout(io.StringIO()):
        code_valid = backtest.run_backtest(
            cfg,
            period_name="valid",
            bootstrap_resamples=80,
            bootstrap_seed=42,
        )
    assert code_valid == backtest.EXIT_OK
    assert not backtest.gate1_record_path(cfg.reports_dir).exists()

    subdirs = [p for p in cfg.reports_dir.iterdir() if p.is_dir()]
    assert len(subdirs) == 1
    valid_dir = subdirs[0]
    assert valid_dir.name.startswith("valid_")
    assert sorted(p.name for p in valid_dir.iterdir()) == [
        "bets.csv",
        "monthly.csv",
        "odds_bands.csv",
        "report.html",
        "summary.csv",
    ]
    assert sha in (valid_dir / "report.html").read_text(encoding="utf-8")

    # 2) test 期間・confirm_gate1=True・既定 report_writer
    # → ReportPaths が gate1_judgment.json["reports"] に記録される
    test_out = tmp_path / "gate1_report_out"
    with contextlib.redirect_stdout(io.StringIO()):
        code_test = backtest.run_backtest(
            cfg,
            period_name="test",
            confirm_gate1=True,
            virtual_bankroll_yen=100_000,
            out_dir=test_out,
            bootstrap_seed=42,
        )
    assert code_test == backtest.EXIT_OK
    assert sorted(p.name for p in test_out.iterdir()) == [
        "bets.csv",
        "monthly.csv",
        "odds_bands.csv",
        "report.html",
        "summary.csv",
    ]
    rec_path = backtest.gate1_record_path(cfg.reports_dir)
    assert rec_path.is_file()
    gate1_doc = json.loads(rec_path.read_text(encoding="utf-8"))
    assert gate1_doc["format"] == backtest.GATE1_FORMAT
    assert isinstance(gate1_doc["reports"], dict) and len(gate1_doc["reports"]) >= 5
    recorded_paths = {
        Path(v).resolve() for v in gate1_doc["reports"].values() if isinstance(v, str)
    }
    for fname in ("report.html", "summary.csv", "monthly.csv", "odds_bands.csv", "bets.csv"):
        assert (test_out / fname).resolve() in recorded_paths

    repo_after = {n: _tree_state(ROOT / n) for n in ("models", "reports")}
    assert repo_before == repo_after


def test_render_html_odds_band_intervals_consistent_with_boundary() -> None:
    assert backtest.odds_band_label(50.0) == "20.0-50.0"
    assert backtest.odds_band_label(50.1) == "50.0+"

    html_text = backtest_report.render_html(_sample_backtest_result(gate1=None))
    assert "50.0 以上" not in html_text

    expected_rows = (
        ("1.0-2.0", "[1.0, 2.0)"),
        ("2.0-5.0", "[2.0, 5.0)"),
        ("5.0-10.0", "[5.0, 10.0)"),
        ("10.0-20.0", "[10.0, 20.0)"),
        ("20.0-50.0", "[20.0, 50.0]"),
        ("50.0+", "(50.0, ∞)"),
    )
    for band, interval in expected_rows:
        assert f"<td><code>{band}</code></td><td>{interval}</td>" in html_text


def test_report_marks_judged_and_reference_strategies(tmp_path: Path) -> None:
    base = _sample_backtest_result(gate1=None)
    judged = base.strategies["model_blend_uncapped"]
    g1 = backtest.evaluate_gate1(judged)
    assert g1.strategy == "model_blend_uncapped"
    res = dataclasses.replace(base, gate1=g1, period_name="test")

    html_text = backtest_report.render_html(res)
    # ゲート 1 節（バナー）に判定戦略名と「参考」の文言・参考の指標がある
    m = re.search(r'<section class="gate-banner[^"]*">(.*?)</section>', html_text, flags=re.S)
    assert m is not None
    gate_html = m.group(1)
    assert "判定した戦略" in gate_html
    assert "<code>model_blend_uncapped</code>" in gate_html
    assert "<code>model_blend</code> は参考（判定に使わない）" in gate_html
    assert "月 1 万円上限あり" in gate_html
    mb = res.strategies["model_blend"]
    assert f'<td class="num">{mb.bet_count:,d}</td>' in gate_html
    assert backtest_report._fmt_pct(mb.return_rate) in gate_html
    # 戦略の表で上限なしと分かる
    assert "上限なし（EV選別・ケリー・仮想資金" in html_text
    assert "参考：月 1 万円上限・日次損切りあり" in html_text
    # 明細プレビューは判定戦略
    assert "投票明細（" in html_text and "<code>model_blend_uncapped</code>）</h2>" in html_text

    paths = backtest_report.write_reports(res, tmp_path / "out")
    with paths.summary_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["strategy"] for r in rows] == list(backtest.STRATEGY_ORDER)
    verdict_rows = [r["strategy"] for r in rows if r["gate1_verdict"] != ""]
    passed_rows = [r["strategy"] for r in rows if r["gate1_passed"] != ""]
    assert verdict_rows == passed_rows == ["model_blend_uncapped"]
    row = rows[0]
    assert row["gate1_verdict"] == g1.verdict
    assert _as_bool(row["gate1_passed"]) is g1.passed
    assert _as_bool(row["uses_budget_rules"]) is False
    assert _as_bool(rows[1]["uses_budget_rules"]) is True  # model_blend（参考、上限あり）
