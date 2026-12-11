"""boatev.blend のテスト（合成データだけ。ネットワークに出ない）。"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pytest

from boatev import blend, model

ROOT = Path(__file__).resolve().parent.parent


def _simulate_blend(
    n_races: int,
    alpha_true: float,
    beta_true: float,
    seed: int,
    n_boats: int = 6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """独立なロジットから p, q を作り、p^α q^β の真の分布から勝者をサンプリングする。"""
    rng = np.random.default_rng(seed)
    s_model = rng.normal(scale=1.2, size=(n_races, n_boats))
    s_market = rng.normal(scale=1.2, size=(n_races, n_boats))

    s_model -= s_model.max(axis=1, keepdims=True)
    p = np.exp(s_model)
    p /= p.sum(axis=1, keepdims=True)

    s_market -= s_market.max(axis=1, keepdims=True)
    q = np.exp(s_market)
    q /= q.sum(axis=1, keepdims=True)

    z = alpha_true * np.log(p) + beta_true * np.log(q)
    z -= z.max(axis=1, keepdims=True)
    p_true = np.exp(z)
    p_true /= p_true.sum(axis=1, keepdims=True)

    u = rng.random(n_races)[:, None]
    winner = (p_true.cumsum(axis=1) < u).sum(axis=1)
    winner = np.minimum(winner, n_boats - 1)
    won = np.zeros((n_races, n_boats), dtype=bool)
    won[np.arange(n_races), winner] = True
    groups = np.repeat(np.arange(n_races), n_boats)
    return p.ravel(), q.ravel(), won.ravel(), groups


# ---------- market_probs (AC-1a) ----------


def test_market_probs_hand_computed() -> None:
    # レース 0: オッズ [2.0, 4.0, 4.0] -> 1/o = [0.5, 0.25, 0.25] -> q = [0.5, 0.25, 0.25]
    # レース 2 (連番でない): 控除込みオッズ [1.5, 3.0, 6.0] -> 1/o = [2/3, 1/3, 1/6] 合計 7/6
    #   -> q = [4/7, 2/7, 1/7]
    # レース 5: 元返し 1.0 を含む [1.0, 4.0] -> 1/o = [1.0, 0.25] 合計 1.25 -> q = [0.8, 0.2]
    odds = np.array([2.0, 4.0, 4.0, 1.5, 3.0, 6.0, 1.0, 4.0])
    groups = np.array([0, 0, 0, 2, 2, 2, 5, 5])
    q = blend.market_probs(odds, groups)
    assert q.dtype == np.float64
    expected = np.array([0.5, 0.25, 0.25, 4 / 7, 2 / 7, 1 / 7, 0.8, 0.2])
    np.testing.assert_allclose(q, expected, rtol=1e-12, atol=1e-12)
    for g in (0, 2, 5):
        assert q[groups == g].sum() == pytest.approx(1.0, abs=1e-12)


def test_market_probs_absent_and_reduced_boats() -> None:
    # レース 0: 6 艇中 2 艇欠場（残り 4 艇）、欠場行のオッズは NaN や 0.5（対象外なので無視）
    # レース 1: 1 艇のみ（残り全部欠場）かつ元返し 1.0 -> q = 1.0
    # レース 2: 5 艇（1 艇欠場）
    # レース 3: 全艇対象外 -> 全行 NaN
    # 空配列も検証
    odds = np.array(
        [
            2.0,
            np.nan,
            4.0,
            0.5,
            8.0,
            8.0,  # race 0: active [2, 4, 8, 8] -> 1/o = [0.5, 0.25, 0.125, 0.125] sum=1.0
            1.0,
            np.nan,  # race 1: active [1.0] -> q = [1.0, nan]
            2.0,
            5.0,
            5.0,
            10.0,
            np.nan,
            10.0,  # race 2: 5 boats, 1/o = [0.5, 0.2, 0.2, 0.1, 0.1] sum=1.1
            3.0,
            3.0,  # race 3: all masked out
        ]
    )
    groups = np.array([0, 0, 0, 0, 0, 0, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3])
    mask = np.array(
        [
            True,
            False,
            True,
            False,
            True,
            True,
            True,
            False,
            True,
            True,
            True,
            True,
            False,
            True,
            False,
            False,
        ]
    )
    q = blend.market_probs(odds, groups, mask)
    assert np.all(np.isnan(q[~mask]))
    assert np.all(np.isfinite(q[mask]))
    np.testing.assert_allclose(q[0:6][mask[0:6]], [0.5, 0.25, 0.125, 0.125], rtol=1e-12)
    assert q[6] == pytest.approx(1.0, abs=1e-12)
    assert math.isnan(q[7])
    np.testing.assert_allclose(
        q[8:14][mask[8:14]],
        np.array([0.5, 0.2, 0.2, 0.1, 0.1]) / 1.1,
        rtol=1e-12,
    )
    assert np.all(np.isnan(q[14:16]))

    for g in (0, 1, 2):
        sel = (groups == g) & mask
        assert q[sel].sum() == pytest.approx(1.0, abs=1e-12)

    q_empty = blend.market_probs([], [])
    assert q_empty.shape == (0,)


def test_market_probs_validation() -> None:
    # 1.0 未満
    with pytest.raises(ValueError, match="1.0 以上"):
        blend.market_probs([0.99, 2.0], [0, 0])
    with pytest.raises(ValueError, match="1.0 以上"):
        blend.market_probs([0.0, 2.0], [0, 0])
    with pytest.raises(ValueError, match="1.0 以上"):
        blend.market_probs([-2.0, 2.0], [0, 0])
    # NaN / inf（対象艇に含まれる場合）
    with pytest.raises(ValueError, match="NaN・inf"):
        blend.market_probs([float("nan"), 2.0], [0, 0])
    with pytest.raises(ValueError, match="NaN・inf"):
        blend.market_probs([float("inf"), 2.0], [0, 0])
    # 形状・groups 不正
    with pytest.raises(ValueError):
        blend.market_probs([[2.0, 3.0]], [0, 0])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        blend.market_probs([2.0, 3.0], [0])
    with pytest.raises(ValueError):
        blend.market_probs([2.0, 3.0], [-1, 0])
    with pytest.raises(ValueError):
        blend.market_probs([2.0, 3.0], [0, 0], [True])


# ---------- blend_probs (AC-1b) ----------


def test_blend_probs_matches_formula() -> None:
    p = np.array([0.5, 0.3, 0.2, 0.7, 0.3])
    q = np.array([0.2, 0.5, 0.3, 0.4, 0.6])
    groups = np.array([0, 0, 0, 1, 1])
    alpha, beta = 0.4, 0.8

    pb = blend.blend_probs(p, q, groups, alpha, beta)
    for g in (0, 1):
        sel = groups == g
        raw = (p[sel] ** alpha) * (q[sel] ** beta)
        expected = raw / raw.sum()
        np.testing.assert_allclose(pb[sel], expected, rtol=1e-12)
        assert pb[sel].sum() == pytest.approx(1.0, abs=1e-12)

    # (alpha=1, beta=0) -> p に一致、(alpha=0, beta=1) -> q に一致、(0, 0) -> 一様
    np.testing.assert_allclose(blend.blend_probs(p, q, groups, 1.0, 0.0), p, rtol=1e-12)
    np.testing.assert_allclose(blend.blend_probs(p, q, groups, 0.0, 1.0), q, rtol=1e-12)
    np.testing.assert_allclose(
        blend.blend_probs(p, q, groups, 0.0, 0.0),
        [1 / 3, 1 / 3, 1 / 3, 0.5, 0.5],
        rtol=1e-12,
    )


def test_blend_probs_absent_and_stability() -> None:
    # p=0.0（アンダーフロー想定）で alpha=0.0 のとき 0 * log(0) = NaN にならないこと
    # また大きな重み (alpha=20, beta=20) でもオーバーフローしないこと
    p = np.array([0.0, 1.0, 0.0, np.nan, 0.2, 0.8, 0.5, 0.5])
    q = np.array([0.3, 0.5, 0.2, -9.0, 0.0, 1.0, 0.5, 0.5])
    groups = np.array([0, 0, 0, 0, 1, 1, 2, 2])
    mask = np.array([True, True, True, False, True, True, False, False])

    # alpha=0, beta=1 -> p=0 があっても q の正規化と一致する
    pb_q = blend.blend_probs(p, q, groups, 0.0, 1.0, mask)
    assert math.isnan(pb_q[3])
    assert np.all(np.isnan(pb_q[6:8]))
    np.testing.assert_allclose(pb_q[0:3], [0.3, 0.5, 0.2], rtol=1e-12)
    # race 1: q = [0.0, 1.0] は P_FLOOR でクリップされるので [1e-15 / (1 + 1e-15), 1 / (1 + 1e-15)]
    assert pb_q[4] == pytest.approx(model.P_FLOOR, rel=1e-9)
    assert pb_q[5] == pytest.approx(1.0 - model.P_FLOOR, abs=1e-12)

    # 大きな重みでも有限かつ合計 1
    pb_big = blend.blend_probs(p, q, groups, 20.0, 20.0, mask)
    assert np.all(np.isfinite(pb_big[mask]))
    assert pb_big[0:3].sum() == pytest.approx(1.0, abs=1e-12)
    assert pb_big[4:6].sum() == pytest.approx(1.0, abs=1e-12)
    assert pb_big[1] == pytest.approx(1.0, abs=1e-12)

    # バリデーション
    with pytest.raises(ValueError):
        blend.blend_probs([1.2, -0.2], [0.5, 0.5], [0, 0], 0.5, 0.5)
    with pytest.raises(ValueError):
        blend.blend_probs([0.5, 0.5], [float("nan"), 0.5], [0, 0], 0.5, 0.5)
    with pytest.raises(ValueError):
        blend.blend_probs([0.5, 0.5], [0.5, 0.5], [0, 0], float("nan"), 0.5)
    with pytest.raises(ValueError):
        blend.blend_probs([0.5, 0.5], [0.5, 0.5], [0, 0], True, 0.5)


# ---------- fit_blend (AC-1c) ----------


def test_fit_blend_recovers_true_weights() -> None:
    alpha_true, beta_true = 0.35, 0.75
    p, q, won, groups = _simulate_blend(4000, alpha_true, beta_true, seed=20261211)
    y = model.race_targets(won, groups, None)

    res = blend.fit_blend(p, q, y, groups)
    assert res.success
    assert not res.alpha_near_zero
    assert not res.at_upper_bound
    assert abs(res.alpha - alpha_true) < 0.08
    assert abs(res.beta - beta_true) < 0.08
    # 推定点の loss は blend_probs の race_log_loss と一致する
    pb = blend.blend_probs(p, q, groups, res.alpha, res.beta)
    assert res.loss == pytest.approx(model.race_log_loss(pb, y, groups, None), rel=1e-10)


def test_fit_blend_market_only_yields_near_zero_alpha() -> None:
    # 真の勝率が市場 q のみ（alpha_true=0.0, beta_true=1.0）でモデル p は独立ノイズ
    p, q, won, groups = _simulate_blend(3000, 0.0, 1.0, seed=20261212)
    y = model.race_targets(won, groups, None)

    res = blend.fit_blend(p, q, y, groups)
    assert res.success
    assert res.alpha < blend.ALPHA_NEAR_ZERO
    assert res.alpha_near_zero is True
    assert not res.at_upper_bound
    assert abs(res.beta - 1.0) < 0.1


def test_fit_blend_beats_or_equals_baselines() -> None:
    p, q, won, groups = _simulate_blend(600, 0.4, 0.6, seed=42)
    mask = np.ones(p.size, dtype=bool)
    mask[::13] = False  # 一部欠場を混ぜる
    y0 = model.race_targets(won, groups, mask)
    has_win = np.bincount(groups, weights=y0) > 0
    mask &= has_win[groups]
    y = model.race_targets(won, groups, mask)

    res = blend.fit_blend(p, q, y, groups, mask)
    pb = blend.blend_probs(p, q, groups, res.alpha, res.beta, mask)
    comp = blend.compare_log_loss(p, q, pb, y, groups, mask)

    baseline_min = min(comp["model_only"], comp["market_only"], comp["uniform"])
    assert comp["blend"] <= baseline_min + 1e-12

    # グリッド上の任意の点より推定解の損失が小さい（凸最小性の確認）
    for a in (0.0, 0.2, 0.5, 1.0, 2.0):
        for b in (0.0, 0.2, 0.5, 1.0, 2.0):
            pg = blend.blend_probs(p, q, groups, a, b, mask)
            lg = model.race_log_loss(pg, y, groups, mask)
            assert comp["blend"] <= lg + 1e-9


def test_fit_blend_tie_and_degenerate_cases() -> None:
    # 1. 同着レースを含むケース
    groups = np.repeat(np.arange(4), 3)
    p = np.tile([0.6, 0.25, 0.15], 4)
    q = np.tile([0.5, 0.3, 0.2], 4)
    won = np.array(
        [
            True,
            True,
            False,  # race 0: 2 艇同着 (y = [0.5, 0.5, 0])
            True,
            False,
            False,
            False,
            True,
            False,
            True,
            False,
            False,
        ]
    )
    y = model.race_targets(won, groups, None)
    res_tie = blend.fit_blend(p, q, y, groups)
    assert math.isfinite(res_tie.alpha) and math.isfinite(res_tie.beta)
    assert 0.0 <= res_tie.alpha <= blend.ALPHA_MAX
    assert 0.0 <= res_tie.beta <= blend.BETA_MAX

    # 2. p がレース内で定数（一様）の縮退ケース -> alpha = 0.0 に固定され beta のみ推定
    p_flat = np.full_like(p, 1.0 / 3.0)
    res_p_flat = blend.fit_blend(p_flat, q, y, groups)
    assert res_p_flat.alpha == 0.0
    assert res_p_flat.alpha_near_zero is True

    # 3. q がレース内で定数の縮退ケース -> beta = 0.0 に固定
    q_flat = np.full_like(q, 1.0 / 3.0)
    res_q_flat = blend.fit_blend(p, q_flat, y, groups)
    assert res_q_flat.beta == 0.0

    # 4. p, q 両方が定数（または全レース 1 艇のみ） -> alpha=0.0, beta=0.0
    res_both_flat = blend.fit_blend(p_flat, q_flat, y, groups)
    assert (res_both_flat.alpha, res_both_flat.beta) == (0.0, 0.0)
    assert not res_both_flat.at_upper_bound

    # 5. 完全分離（常に最大確率の艇が勝つ） -> 上限張り付き at_upper_bound = True
    won_sep = np.array([True, False, False] * 4)
    y_sep = model.race_targets(won_sep, groups, None)
    res_sep = blend.fit_blend(p, q, y_sep, groups)
    assert res_sep.at_upper_bound is True


# ---------- compare_log_loss (AC-2) ----------


def test_compare_log_loss_hand_computed() -> None:
    # レース 0: 3 艇、艇 0 が勝ち
    # レース 1: 4 艇中 1 艇欠場（残り 3 艇 -> 一様は 1/3）、艇 1・2 が同着 (y = 0.5, 0.5)
    # レース 2: 2 艇（残り欠場 -> 一様は 1/2）、艇 0 が勝ち
    groups = np.array([0, 0, 0, 1, 1, 1, 1, 2, 2, 2])
    mask = np.array([True, True, True, False, True, True, True, True, True, False])
    won = np.array([True, False, False, True, True, True, False, True, False, False])
    y = model.race_targets(won, groups, mask)

    p = np.array([0.4, 0.3, 0.3, np.nan, 0.5, 0.3, 0.2, 0.6, 0.4, np.nan])
    q = np.array([0.5, 0.25, 0.25, np.nan, 0.4, 0.4, 0.2, 0.7, 0.3, np.nan])
    pb = blend.blend_probs(p, q, groups, 0.5, 0.5, mask)

    comp = blend.compare_log_loss(p, q, pb, y, groups, mask)
    expected_keys = {
        "blend",
        "model_only",
        "market_only",
        "uniform",
        "blend_minus_market",
        "model_minus_market",
    }
    assert set(comp.keys()) == expected_keys
    for val in comp.values():
        assert isinstance(val, float) and math.isfinite(val)

    exp_model = (
        -math.log(0.4) + -(0.5 * math.log(0.5) + 0.5 * math.log(0.3)) + -math.log(0.6)
    ) / 3.0
    exp_market = (
        -math.log(0.5) + -(0.5 * math.log(0.4) + 0.5 * math.log(0.4)) + -math.log(0.7)
    ) / 3.0
    exp_uniform = (math.log(3.0) + math.log(3.0) + math.log(2.0)) / 3.0
    exp_blend = model.race_log_loss(pb, y, groups, mask)

    assert comp["model_only"] == pytest.approx(exp_model, rel=1e-12)
    assert comp["market_only"] == pytest.approx(exp_market, rel=1e-12)
    assert comp["uniform"] == pytest.approx(exp_uniform, rel=1e-12)
    assert comp["blend"] == pytest.approx(exp_blend, rel=1e-12)
    assert comp["blend_minus_market"] == pytest.approx(exp_blend - exp_market, abs=1e-15)
    assert comp["model_minus_market"] == pytest.approx(exp_model - exp_market, abs=1e-15)


# ---------- save_blend / load_blend (AC-3) ----------


@pytest.fixture(scope="module")
def _stage1_texts() -> dict[str, str]:
    """save_fundamental / load_fundamental と組にできる軽量な LightGBM モデル文字列 2 種。"""
    rng = np.random.default_rng(202612)
    n_rows = 120
    n_cols = len(model.MODEL_FEATURES)
    x = rng.normal(size=(n_rows, n_cols))
    for col_name in model.MODEL_CATEGORICAL:
        idx = model.MODEL_FEATURES.index(col_name)
        x[:, idx] = rng.integers(1, 7, size=n_rows)
    y = (x[:, 0] + rng.normal(scale=0.5, size=n_rows) > 0.0).astype(np.float64)
    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(model.MODEL_FEATURES),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=3)
    return {
        "main": booster.model_to_string(num_iteration=3),
        "other": booster.model_to_string(num_iteration=1),
    }


def _fundamental_meta(temperature: float = 1.3) -> dict[str, object]:
    return {
        "temperature": temperature,
        "features": list(model.MODEL_FEATURES),
        "note": "段階1検証用",
    }


def _blend_meta(temperature: float = 1.3) -> dict[str, object]:
    return {
        "temperature": temperature,
        "alpha_near_zero": False,
        "alpha_near_zero_threshold": blend.ALPHA_NEAR_ZERO,
        "at_upper_bound": False,
        "bounds": {
            "alpha": [blend.ALPHA_MIN, blend.ALPHA_MAX],
            "beta": [blend.BETA_MIN, blend.BETA_MAX],
        },
        "init": list(blend.INIT_PARAMS),
        "method": "L-BFGS-B",
        "snapshot": "final",
        "periods": {"valid": ["2024-07-01", "2025-06-30"]},
        "data": {"valid": {"days": 5, "races": 60, "rows": 360, "excluded": {}}},
        "valid": {
            "tuned_on_valid": ["temperature", "alpha", "beta"],
            "optimistic_bias_note": "α・β を同じ検証期間で推定した後の値（楽観側に偏る）",
            "comparison": {
                "blend": 1.40,
                "model_only": 1.48,
                "market_only": 1.43,
                "uniform": 1.79,
                "blend_minus_market": -0.03,
                "model_minus_market": 0.05,
            },
            "races": 60,
            "rows": 360,
        },
        "created_at": "2026-12-11T18:40:00+09:00",
    }


def _snapshot(d: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in d.iterdir()}


def test_save_load_blend_round_trip(_stage1_texts: dict[str, str], tmp_path: Path) -> None:
    models_dir = tmp_path / "モデル" / "blend_sub"  # 未作成ディレクトリ・非 ASCII パス
    model.save_fundamental(models_dir, _stage1_texts["main"], _fundamental_meta(1.3))
    fm = model.load_fundamental(models_dir)
    sha = fm.meta["model_sha256"]
    assert sha == hashlib.sha256(_stage1_texts["main"].encode("utf-8")).hexdigest()

    meta = _blend_meta(1.3)
    meta_before = json.dumps(meta, sort_keys=True)
    blend_path = blend.save_blend(models_dir, 0.35, 0.85, sha, meta)
    assert json.dumps(meta, sort_keys=True) == meta_before  # 引数の meta は変更しない
    assert blend_path == models_dir / "blend.json"
    assert sorted(p.name for p in models_dir.iterdir()) == [
        "blend.json",
        "fundamental.json",
        "fundamental.txt",
    ]

    raw = blend_path.read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"\n")
    assert "楽観側に偏る".encode() in raw  # ensure_ascii=False

    def no_constant(name: str) -> object:
        raise ValueError(name)

    doc = json.loads(raw.decode("utf-8"), parse_constant=no_constant)
    assert doc["format"] == "boatev.blend/1"
    assert doc["fundamental_file"] == "fundamental.txt"
    assert doc["fundamental_meta_file"] == "fundamental.json"
    assert doc["model_sha256"] == sha
    assert doc["temperature"] == 1.3
    assert doc["alpha"] == 0.35
    assert doc["beta"] == 0.85
    assert doc["snapshot"] == "final"

    # meta に予約キーが紛れていても save_blend の引数が優先される
    noisy_meta = {**meta, "format": "wrong", "alpha": 9.9, "fundamental_file": "other.txt"}
    blend.save_blend(models_dir, 0.35, 0.85, sha, noisy_meta)

    loaded = blend.load_blend(models_dir)
    assert isinstance(loaded, blend.BlendModel)
    assert loaded.alpha == 0.35
    assert loaded.beta == 0.85
    assert loaded.meta["model_sha256"] == sha
    assert loaded.meta["temperature"] == 1.3
    assert loaded.meta["valid"]["comparison"]["blend_minus_market"] == -0.03

    # 既読の FundamentalModel を渡す経路、および verify_fundamental=False の経路
    loaded_with_fm = blend.load_blend(models_dir, fundamental=fm)
    assert (loaded_with_fm.alpha, loaded_with_fm.beta) == (0.35, 0.85)

    only_blend_dir = tmp_path / "only_blend"
    blend.save_blend(only_blend_dir, 0.0, 1.0, sha, {"note": "temperature 省略可"})
    loaded_no_verify = blend.load_blend(only_blend_dir, verify_fundamental=False)
    assert (loaded_no_verify.alpha, loaded_no_verify.beta) == (0.0, 1.0)

    # predict_probs が blend_probs と一致する
    p = np.array([0.5, 0.3, 0.2, np.nan, 0.7, 0.3])
    q = np.array([0.4, 0.4, 0.2, -1.0, 0.6, 0.4])
    groups = np.array([0, 0, 0, 0, 1, 1])
    mask = np.array([True, True, True, False, True, True])
    got = loaded.predict_probs(p, q, groups, mask)
    ref = blend.blend_probs(p, q, groups, 0.35, 0.85, mask)
    assert math.isnan(got[3])
    np.testing.assert_allclose(got[mask], ref[mask], rtol=1e-12, atol=1e-12)


def test_load_blend_rejects_mismatched_fundamental(
    _stage1_texts: dict[str, str], tmp_path: Path
) -> None:
    model.save_fundamental(tmp_path, _stage1_texts["main"], _fundamental_meta(1.3))
    fm = model.load_fundamental(tmp_path)
    sha = fm.meta["model_sha256"]
    blend.save_blend(tmp_path, 0.4, 0.7, sha, _blend_meta(1.3))
    assert blend.load_blend(tmp_path).alpha == 0.4

    # 1. 段階 1 モデルが別のモデル（sha256 不一致）に差し替わった場合
    assert _stage1_texts["other"] != _stage1_texts["main"]
    model.save_fundamental(tmp_path, _stage1_texts["other"], _fundamental_meta(1.3))
    fm_other = model.load_fundamental(tmp_path)
    with pytest.raises(blend.BlendModelError, match="model_sha256"):
        blend.load_blend(tmp_path)
    with pytest.raises(blend.BlendModelError, match="model_sha256"):
        blend.load_blend(tmp_path, fundamental=fm_other)
    # verify_fundamental=False なら blend.json 単体として読める
    assert blend.load_blend(tmp_path, verify_fundamental=False).alpha == 0.4

    # 2. モデル文字列（sha256）は同じだが段階 1 の temperature が変わった場合
    model.save_fundamental(tmp_path, _stage1_texts["main"], _fundamental_meta(1.8))
    fm_t18 = model.load_fundamental(tmp_path)
    with pytest.raises(blend.BlendModelError, match="temperature"):
        blend.load_blend(tmp_path)
    with pytest.raises(blend.BlendModelError, match="temperature"):
        blend.load_blend(tmp_path, fundamental=fm_t18)

    # 3. fundamental 引数に不正な型を渡した場合
    with pytest.raises(blend.BlendModelError, match="FundamentalModel"):
        blend.load_blend(tmp_path, fundamental="not-a-model")  # type: ignore[arg-type]

    # 4. 段階 1 ファイルの破損・欠損（FundamentalModelError が BlendModelError に変換されること）
    model.save_fundamental(tmp_path, _stage1_texts["main"], _fundamental_meta(1.3))
    assert blend.load_blend(tmp_path).beta == 0.7
    txt_path = tmp_path / "fundamental.txt"
    orig_txt = txt_path.read_bytes()
    txt_path.write_bytes(orig_txt + b"\n")  # fundamental.txt と fundamental.json の sha256 不一致
    with pytest.raises(blend.BlendModelError):
        blend.load_blend(tmp_path)

    txt_path.unlink()
    with pytest.raises(blend.BlendModelError):
        blend.load_blend(tmp_path)

    (tmp_path / "fundamental.json").unlink()
    with pytest.raises(blend.BlendModelError):
        blend.load_blend(tmp_path)


def test_load_blend_rejects_missing_or_bad_json(
    _stage1_texts: dict[str, str], tmp_path: Path
) -> None:
    with pytest.raises(blend.BlendModelError):
        blend.load_blend(tmp_path / "none")

    # True == 1.0 の型すり抜けを検証するため段階 1 の temperature は 1.0 にする
    model.save_fundamental(tmp_path, _stage1_texts["main"], _fundamental_meta(1.0))
    fm = model.load_fundamental(tmp_path)
    sha = fm.meta["model_sha256"]
    blend.save_blend(tmp_path, 0.5, 0.5, sha, _blend_meta(1.0))
    blend_path = tmp_path / "blend.json"
    good = json.loads(blend_path.read_text(encoding="utf-8"))

    def check(doc_text: str) -> None:
        blend_path.write_text(doc_text, encoding="utf-8")
        with pytest.raises(blend.BlendModelError):
            blend.load_blend(tmp_path)

    check("{")  # 壊れた JSON
    check("[]")  # オブジェクトでない
    check(json.dumps(good).replace('"alpha": 0.5', '"alpha": NaN'))
    check(json.dumps(good).replace('"beta": 0.5', '"beta": Infinity'))
    check(json.dumps(good).replace('"beta": 0.5', '"beta": -Infinity'))

    for key, value in [
        ("format", "boatev.blend/2"),
        ("fundamental_file", "../fundamental.txt"),
        ("fundamental_meta_file", "../fundamental.json"),
        ("model_sha256", None),
        ("model_sha256", ""),
        ("model_sha256", "0123abcd"),
        ("model_sha256", "z" * 64),
        ("model_sha256", sha.upper()),
        ("alpha", -0.01),
        ("alpha", "0.5"),
        ("alpha", True),
        ("alpha", False),
        ("alpha", None),
        ("beta", -1.0),
        ("beta", "0.5"),
        ("beta", True),
        ("beta", False),
        ("beta", None),
        ("temperature", 0.0),
        ("temperature", -1.0),
        ("temperature", "1.0"),
        ("temperature", True),
        ("temperature", False),
        ("temperature", None),
    ]:
        check(json.dumps({**good, key: value}))

    for key in (
        "format",
        "fundamental_file",
        "fundamental_meta_file",
        "model_sha256",
        "alpha",
        "beta",
    ):
        check(json.dumps({k: v for k, v in good.items() if k != key}))

    blend_path.write_bytes(b"\xff\xfe")
    with pytest.raises(blend.BlendModelError):
        blend.load_blend(tmp_path)

    # 正常な JSON（境界 alpha=0.0, beta=0.0 を含む）に戻せば読み戻せる
    blend_path.write_text(json.dumps({**good, "alpha": 0.0, "beta": 0.0}), encoding="utf-8")
    loaded = blend.load_blend(tmp_path)
    assert (loaded.alpha, loaded.beta) == (0.0, 0.0)
    assert loaded.meta["temperature"] == 1.0

    blend_path.unlink()
    with pytest.raises(blend.BlendModelError, match="blend.json"):
        blend.load_blend(tmp_path)


def test_save_blend_keeps_old_on_failure(
    _stage1_texts: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.save_fundamental(tmp_path, _stage1_texts["main"], _fundamental_meta(1.0))
    sha = model.load_fundamental(tmp_path).meta["model_sha256"]
    blend.save_blend(tmp_path, 0.2, 0.8, sha, _blend_meta(1.0))
    old = _snapshot(tmp_path)
    assert sorted(old) == ["blend.json", "fundamental.json", "fundamental.txt"]

    # バリデーション・JSON 化エラー時は既存ファイルを一切書き換えず、未作成ディレクトリも作らない
    uncreated = tmp_path / "never_created"
    for bad_alpha, bad_beta, bad_sha, bad_meta in [
        (-0.1, 0.8, sha, _blend_meta(1.0)),
        (float("nan"), 0.8, sha, _blend_meta(1.0)),
        (float("inf"), 0.8, sha, _blend_meta(1.0)),
        (True, 0.8, sha, _blend_meta(1.0)),
        (0.2, -0.1, sha, _blend_meta(1.0)),
        (0.2, False, sha, _blend_meta(1.0)),
        (0.2, 0.8, "not-a-sha", _blend_meta(1.0)),
        (0.2, 0.8, sha, {**_blend_meta(1.0), "nan_val": float("nan")}),
        (0.2, 0.8, sha, {**_blend_meta(1.0), "inf_val": float("inf")}),
        (0.2, 0.8, sha, {**_blend_meta(1.0), "temperature": True}),
        (0.2, 0.8, sha, {**_blend_meta(1.0), "temperature": 0.0}),
        (0.2, 0.8, sha, {**_blend_meta(1.0), "unserializable": object()}),
    ]:
        with pytest.raises(blend.BlendModelError):
            blend.save_blend(tmp_path, bad_alpha, bad_beta, bad_sha, bad_meta)  # type: ignore[arg-type]
        assert _snapshot(tmp_path) == old
        with pytest.raises(blend.BlendModelError):
            blend.save_blend(uncreated, bad_alpha, bad_beta, bad_sha, bad_meta)  # type: ignore[arg-type]
        assert not uncreated.exists()

    # os.replace 失敗時：古い blend.json がそのまま残り、一時ファイル（.blend.json.*.tmp）も消える
    real_replace = blend.os.replace

    def failing_replace(src: str | Path, dst: str | Path) -> None:
        if Path(dst).name == "blend.json":
            raise OSError("書き込み失敗（テスト）")
        real_replace(src, dst)

    monkeypatch.setattr(blend.os, "replace", failing_replace)
    with pytest.raises(OSError, match="書き込み失敗"):
        blend.save_blend(tmp_path, 0.6, 0.4, sha, _blend_meta(1.0))
    assert _snapshot(tmp_path) == old
    loaded_old = blend.load_blend(tmp_path)
    assert (loaded_old.alpha, loaded_old.beta) == (0.2, 0.8)

    # 失敗が解消されれば新しい値に置き換わる
    monkeypatch.setattr(blend.os, "replace", real_replace)
    blend.save_blend(tmp_path, 0.6, 0.4, sha, _blend_meta(1.0))
    assert sorted(_snapshot(tmp_path)) == ["blend.json", "fundamental.json", "fundamental.txt"]
    loaded_new = blend.load_blend(tmp_path)
    assert (loaded_new.alpha, loaded_new.beta) == (0.6, 0.4)


def test_no_pickle_in_blend_model_train() -> None:
    for name in ("blend.py", "model.py", "train.py"):
        path = ROOT / "boatev" / name
        assert path.exists(), name
        src = path.read_text(encoding="utf-8").lower()
        assert "pickle" not in src, name
        assert "joblib" not in src, name
