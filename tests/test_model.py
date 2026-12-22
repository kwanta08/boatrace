"""boatev.model のテスト（合成データだけ。ネットワークに出ない）。"""

import hashlib
import json
import math
import re
import tomllib
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pyarrow as pa
import pytest

from boatev import features, model

ROOT = Path(__file__).resolve().parent.parent


# ---------- softmax ----------


def test_softmax_by_race_sums_to_one():
    rng = np.random.default_rng(1)
    race_ids = np.repeat(np.array(["r3", "r1", "r2", "r4"]), 6)
    groups = model.race_groups(race_ids)
    assert groups.dtype == np.int64
    assert sorted(set(groups.tolist())) == [0, 1, 2, 3]
    scores = rng.normal(size=race_ids.size)
    mask = np.ones(race_ids.size, dtype=bool)
    mask[[0, 7, 8]] = False  # r3 の 1 艇、r1 の 2 艇を除く
    mask[18:24] = False  # r4 は対象艇なし
    p = model.softmax_by_race(scores, groups, 1.3, mask)
    assert np.all(np.isnan(p[~mask]))
    assert np.all(np.isfinite(p[mask]))
    assert np.all(p[mask] > 0)
    for g in range(3):
        sel = (groups == groups[g * 6]) & mask
        assert p[sel].sum() == pytest.approx(1.0, abs=1e-12)
    assert np.all(np.isnan(p[18:24]))
    # mask 省略は全艇
    p_all = model.softmax_by_race(scores, groups, 1.0)
    for g in range(4):
        assert p_all[groups == g].sum() == pytest.approx(1.0, abs=1e-12)


def test_softmax_matches_formula():
    s1, s2 = 0.7, -0.4
    for t in (0.5, 1.0, 2.0):
        p = model.softmax_by_race([s1, s2], [0, 0], t)
        assert p[0] == pytest.approx(1.0 / (1.0 + math.exp(-(s1 - s2) / t)), rel=1e-12)
        assert p[1] == pytest.approx(1.0 - p[0], rel=1e-12)
    # 3 艇の手計算
    s = np.array([1.0, 2.0, 3.0])
    p = model.softmax_by_race(s, [0, 0, 0], 2.0)
    e = np.exp(s / 2.0)
    np.testing.assert_allclose(p, e / e.sum(), rtol=1e-12)
    # T を大きくすると一様に近づく
    gaps = [np.abs(model.softmax_by_race(s, [0, 0, 0], t) - 1 / 3).max() for t in (1, 10, 100, 1e4)]
    assert gaps == sorted(gaps, reverse=True)
    assert gaps[-1] < 1e-3


def test_softmax_stable_and_shift_invariant():
    groups = np.array([0, 0, 0, 1, 1, 1])
    scores = np.array([1000.0, 999.0, -1000.0, -1000.0, -1001.0, 1000.0])
    p = model.softmax_by_race(scores, groups, 1.0)
    assert np.all(np.isfinite(p))
    assert p[0] == pytest.approx(1 / (1 + math.exp(-1)), rel=1e-12)
    assert p[2] == 0.0
    assert p[5] == pytest.approx(1.0)
    rng = np.random.default_rng(2)
    s = rng.normal(size=12)
    g = np.repeat(np.arange(2), 6)
    shifted = s + np.where(g == 0, 500.0, -37.5)
    for t in (0.3, 1.0, 4.0):
        np.testing.assert_allclose(
            model.softmax_by_race(s, g, t), model.softmax_by_race(shifted, g, t), rtol=1e-10
        )
    with pytest.raises(ValueError):
        model.softmax_by_race([1.0, 2.0], [0, 0], 0.0)
    with pytest.raises(ValueError):
        model.softmax_by_race([1.0, float("nan")], [0, 0], 1.0)
    # 対象外の NaN スコアは許す
    p = model.softmax_by_race([1.0, float("nan")], [0, 0], 1.0, [True, False])
    assert p[0] == 1.0 and math.isnan(p[1])


# ---------- 目標と対数損失 ----------


def test_race_log_loss_hand_computed():
    # レース 0：3 艇、1 号艇が勝ち。
    # レース 1：4 艇のうち 1 艇は対象外（欠場）、残り 3 艇のうち 2 艇が同着
    groups = np.array([0, 0, 0, 1, 1, 1, 1])
    p = np.array([0.5, 0.3, 0.2, np.nan, 0.6, 0.3, 0.1])
    won = np.array([True, False, False, True, True, True, False])  # 対象外の艇の won は無視される
    mask = np.array([True, True, True, False, True, True, True])
    y = model.race_targets(won, groups, mask)
    np.testing.assert_allclose(y, [1.0, 0, 0, 0, 0.5, 0.5, 0])
    loss = model.race_log_loss(p, y, groups, mask)
    expected = (-math.log(0.5) + -(0.5 * math.log(0.6) + 0.5 * math.log(0.3))) / 2
    assert loss == pytest.approx(expected, rel=1e-12)
    # p = 0 は 1e-15 で下を切る
    loss0 = model.race_log_loss([0.0, 1.0], [1.0, 0.0], [0, 0], None)
    assert loss0 == pytest.approx(-math.log(1e-15), rel=1e-12)
    # 対象艇の y の和が 1 でないレース（勝者なし）は受け付けない
    y_bad = model.race_targets([False, False], [0, 0], None)
    assert y_bad.tolist() == [0.0, 0.0]
    with pytest.raises(ValueError):
        model.race_log_loss([0.5, 0.5], y_bad, [0, 0], None)


def test_race_log_loss_ignores_races_without_targets():
    # レース番号は連番でない（0・5・9）。レース 9 は対象艇が無い（中止レースなど）ので平均に入れない
    groups = np.array([0, 0, 0, 5, 5, 5, 5, 9, 9])
    p = np.array([0.5, 0.3, 0.2, np.nan, 0.6, 0.3, 0.1, np.nan, np.nan])
    won = np.array([True, False, False, True, True, True, False, True, False])
    mask = np.array([True, True, True, False, True, True, True, False, False])
    y = model.race_targets(won, groups, mask)
    np.testing.assert_allclose(y, [1.0, 0, 0, 0, 0.5, 0.5, 0, 0, 0])
    loss = model.race_log_loss(p, y, groups, mask)
    expected = (-math.log(0.5) + -(0.5 * math.log(0.6) + 0.5 * math.log(0.3))) / 2
    assert loss == pytest.approx(expected, rel=1e-12)
    assert loss == pytest.approx(0.7752731973, rel=1e-9)


# ---------- 温度 ----------


def _simulate(n_races: int, t0: float, seed: int, n_boats: int = 6):
    rng = np.random.default_rng(seed)
    scores = rng.normal(scale=2.0, size=(n_races, n_boats))
    z = scores / t0
    p = np.exp(z - z.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    u = rng.random(n_races)[:, None]
    winner = (p.cumsum(axis=1) < u).sum(axis=1)
    winner = np.minimum(winner, n_boats - 1)
    won = np.zeros((n_races, n_boats), dtype=bool)
    won[np.arange(n_races), winner] = True
    groups = np.repeat(np.arange(n_races), n_boats)
    return scores.ravel(), won.ravel(), groups


def test_fit_temperature_recovers_true_t():
    scores, won, groups = _simulate(5000, 2.0, seed=20261210)
    mask = np.ones(scores.size, dtype=bool)
    y = model.race_targets(won, groups, mask)
    t_hat, at_bound = model.fit_temperature(scores, y, groups, mask)
    assert not at_bound
    assert abs(t_hat - 2.0) / 2.0 < 0.1


def test_fit_temperature_is_minimum():
    scores, won, groups = _simulate(800, 1.5, seed=7)
    mask = np.ones(scores.size, dtype=bool)
    mask[::11] = False  # 一部の艇を除く（勝者が除かれたレースは下で丸ごと除く）
    y0 = model.race_targets(won, groups, mask)
    has_win = np.bincount(groups, weights=y0) > 0
    mask &= has_win[groups]
    y = model.race_targets(won, groups, mask)
    t_hat, at_bound = model.fit_temperature(scores, y, groups, mask)
    assert not at_bound

    def loss(t):
        return model.race_log_loss(model.softmax_by_race(scores, groups, t, mask), y, groups, mask)

    best = loss(t_hat)
    grid = np.concatenate([np.linspace(0.1, 10.0, 100), np.geomspace(0.1, 10.0, 101)])
    for t in grid:
        assert best <= loss(t) + 1e-9, t


def test_fit_temperature_flat_scores():
    groups = np.repeat(np.arange(3), 4)
    scores = np.repeat([0.3, -2.0, 5.0], 4)  # レース間では違うが、レース内は同じ
    won = np.zeros(12, dtype=bool)
    won[[1, 6, 8]] = True
    mask = np.ones(12, dtype=bool)
    mask[[2, 3]] = False
    scores = scores.copy()
    scores[[2, 3]] = 99.0  # 対象外の艇のスコアは見ない
    y = model.race_targets(won, groups, mask)
    assert model.fit_temperature(scores, y, groups, mask) == (1.0, False)


def test_fit_temperature_at_bound():
    scores, _, groups = _simulate(300, 1.0, seed=3)
    s2 = scores.reshape(-1, 6)
    n = s2.shape[0]
    # 逆相関：いつも最もスコアの低い艇が勝つ → T は上限
    won_low = np.zeros_like(s2, dtype=bool)
    won_low[np.arange(n), s2.argmin(axis=1)] = True
    y = model.race_targets(won_low.ravel(), groups, None)
    t_hat, at_bound = model.fit_temperature(scores, y, groups, None)
    assert at_bound
    assert t_hat == pytest.approx(20.0, rel=1e-3)  # 仮決め 3 の探索範囲の上限（既定）
    # 完全な順相関：いつも最もスコアの高い艇が勝つ → T は下限
    won_high = np.zeros_like(s2, dtype=bool)
    won_high[np.arange(n), s2.argmax(axis=1)] = True
    y = model.race_targets(won_high.ravel(), groups, None)
    t_hat, at_bound = model.fit_temperature(scores, y, groups, None, t_min=0.5, t_max=5.0)
    assert at_bound
    assert t_hat == pytest.approx(0.5, rel=1e-3)
    # 既定の探索範囲では下限 0.05
    t_hat, at_bound = model.fit_temperature(scores, y, groups, None)
    assert at_bound
    assert t_hat == pytest.approx(0.05, rel=1e-3)
    assert (model.T_MIN, model.T_MAX) == (0.05, 20.0)


# ---------- 校正表 ----------


def test_calibration_table_hand_computed():
    p = np.array([0.0, 0.05, 0.1, 0.15, 0.55, 0.999, 1.0, np.nan, 0.35, 0.3])
    won = np.array([False, True, False, True, True, True, True, True, True, False])
    mask = np.array([True, True, True, True, True, True, True, True, False, True])
    table = model.calibration_table(p, won, mask)
    assert len(table) == 10
    for k, row in enumerate(table):
        assert row["lo"] == pytest.approx(k / 10)
        assert row["hi"] == pytest.approx((k + 1) / 10)
    assert table[0]["lo"] == 0.0 and table[-1]["hi"] == 1.0
    counts = [row["n"] for row in table]
    assert counts == [2, 2, 0, 1, 0, 1, 0, 0, 0, 2]
    assert sum(counts) == 8  # NaN の行と mask 外の行は数えない
    assert table[0]["mean_p"] == pytest.approx(0.025)
    assert table[0]["win_rate"] == pytest.approx(0.5)
    assert table[1]["mean_p"] == pytest.approx(0.125)  # 0.1 は 2 区分目
    assert table[1]["win_rate"] == pytest.approx(0.5)
    assert table[3]["mean_p"] == pytest.approx(0.3)  # 0.3 は 4 区分目
    assert table[3]["win_rate"] == 0.0
    assert table[9]["mean_p"] == pytest.approx(0.9995)  # 0.999 と 1.0 は 10 区分目
    assert table[9]["win_rate"] == 1.0
    for k in (2, 4, 6, 7, 8):
        assert table[k]["n"] == 0
        assert table[k]["mean_p"] is None and table[k]["win_rate"] is None
    assert all(type(row["n"]) is int for row in table)
    # 区分の境界 k/10 はすべて上の区分に入る
    edges = np.arange(10) / 10
    t2 = model.calibration_table(edges, np.zeros(10, dtype=bool), None)
    assert [row["n"] for row in t2] == [1] * 10
    with pytest.raises(ValueError):
        model.calibration_table([1.5], [True], None)


# ---------- 依存 ----------


def test_dependencies_pinned():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pins = {}
    for line in lines:
        m = re.fullmatch(r"\s*([A-Za-z0-9_.\-]+)==(\S+)\s*", line)
        if m:
            pins[m.group(1).lower()] = m.group(2)
    assert pins["lightgbm"] == "4.6.0"
    assert pins["numpy"] == "2.5.5"
    assert pins["scipy"] == "1.18.1"
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = {
        re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0].lower() for d in data["project"]["dependencies"]
    }
    assert {"lightgbm", "numpy", "scipy"} <= deps
    import lightgbm

    assert lightgbm.__version__ == pins["lightgbm"]


# ---------- LightGBM の学習・予測（W2） ----------


def test_model_features():
    assert model.MODEL_EXCLUDED_FEATURES == (
        "exhibition_course",
        "tilt",
        "parts_changed",
        "tilt_rank",
        "tilt_diff",
    )
    assert set(model.MODEL_EXCLUDED_FEATURES) <= set(features.FEATURE_COLUMNS)
    assert model.MODEL_FEATURES == tuple(
        c for c in features.FEATURE_COLUMNS if c not in model.MODEL_EXCLUDED_FEATURES
    )
    assert len(model.MODEL_FEATURES) == 44
    assert len(set(model.MODEL_FEATURES)) == 44
    assert not set(model.MODEL_EXCLUDED_FEATURES) & set(model.MODEL_FEATURES)
    for c in ("grade", "exhibition_time", "exhibition_time_rank", "exhibition_time_diff"):
        assert c in model.MODEL_FEATURES, c
    schema = features.SCHEMAS["features"]
    for c in model.MODEL_FEATURES:
        t = schema.field(c).type
        assert pa.types.is_integer(t) or pa.types.is_floating(t), c
    cols = set(model.MODEL_FEATURES)
    # boat は KEY_COLUMNS にもあるが枠番として特徴量に入る。race_id・date は入らない
    assert not (cols & (set(features.KEY_COLUMNS) - {"boat"}))
    assert not (cols & set(features.META_COLUMNS))
    for table, names in features.FORBIDDEN_INPUTS.items():
        assert not (cols & set(names)), table
    assert not any(re.search(r"odds|payout|popularity", c) for c in cols)
    assert model.MODEL_CATEGORICAL == ("jcd", "wind_dir")
    assert set(model.MODEL_CATEGORICAL) <= cols
    assert dict(model.LGB_PARAMS) == {
        "objective": "binary",
        "metric": "binary_logloss",
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_data_in_leaf": 20,
        "feature_fraction": 0.9,
        "seed": 0,
        "deterministic": True,
        "force_row_wise": True,
        "verbose": -1,
    }
    assert model.NUM_BOOST_ROUND == 500
    assert not hasattr(model, "EARLY_STOPPING_ROUNDS")


def test_feature_matrix_nulls_to_nan():
    n = 3
    arrays = {}
    for name, typ in zip(
        features.SCHEMAS["features"].names, features.SCHEMAS["features"].types, strict=True
    ):
        if name in model.MODEL_FEATURES:
            arrays[name] = pa.array([None] * n, type=typ)
    arrays["boat"] = pa.array([1, None, 3], type=pa.int32())
    arrays["nat_win"] = pa.array([5.5, 6.25, None], type=pa.float64())
    arrays["jcd"] = pa.array([None, 24, 1], type=pa.int32())
    # 列の並びを逆にし、特徴量でない列も混ぜる
    names = ["race_id", *reversed(model.MODEL_FEATURES)]
    cols = [pa.array(["a", "a", "b"])]
    cols += [arrays[c] for c in reversed(model.MODEL_FEATURES)]
    table = pa.table(cols, names=names)
    x = model.feature_matrix(table)
    assert x.dtype == np.float64
    assert x.shape == (3, 44)
    idx = {c: j for j, c in enumerate(model.MODEL_FEATURES)}
    np.testing.assert_array_equal(x[:, idx["boat"]], [1.0, np.nan, 3.0])
    np.testing.assert_array_equal(x[:, idx["nat_win"]], [5.5, 6.25, np.nan])
    np.testing.assert_array_equal(x[:, idx["jcd"]], [np.nan, 24.0, 1.0])
    assert np.isnan(x[:, idx["exhibition_time"]]).all()
    assert model.feature_matrix(table.slice(0, 0)).shape == (0, 44)
    with pytest.raises(model.FundamentalModelError, match="wind_dir"):
        model.feature_matrix(table.drop_columns(["wind_dir"]))
    bad = table.set_column(
        table.column_names.index("exhibition_time"), "exhibition_time", pa.array(["x", "y", "z"])
    )
    with pytest.raises(model.FundamentalModelError, match="exhibition_time"):
        model.feature_matrix(bad)


def _replace_columns(table: pa.Table, values: dict[str, pa.Array]) -> pa.Table:
    for name, arr in values.items():
        table = table.set_column(table.column_names.index(name), name, arr)
    return table


def test_feature_matrix_ignores_excluded_columns():
    table, _ = synth_features(4, seed=5, prefix="x")
    assert list(table.column_names) == list(features.SCHEMAS["features"].names)
    base = model.feature_matrix(table)
    assert base.shape == (24, 44)
    n = table.num_rows
    schema = features.SCHEMAS["features"]
    nulls = {c: pa.nulls(n, type=schema.field(c).type) for c in model.MODEL_EXCLUDED_FEATURES}
    nums = {c: pa.array(np.arange(n) + 7.5, type=pa.float64()) for c in nulls}
    strs = {c: pa.array(["abc"] * n) for c in nulls}
    for repl in (nulls, nums, strs):
        np.testing.assert_array_equal(model.feature_matrix(_replace_columns(table, repl)), base)
    dropped = table.drop_columns(list(model.MODEL_EXCLUDED_FEATURES))
    np.testing.assert_array_equal(model.feature_matrix(dropped), base)


def test_feature_matrix_encodes_grade_from_build_day():
    import datetime as dt

    from boatev.history import History

    d = dt.date(2024, 3, 10)
    races_rows = []
    entries_rows = []
    for rno, grade in ((1, "一般"), (2, "SG"), (3, None)):
        rid = f"20240310{5:02d}{rno:02d}"
        races_rows.append(
            {
                "race_id": rid,
                "rno": rno,
                "close_time": dt.time(15, 0),
                "wind_dir": "北",
                "wind_speed": 3,
                "wave": 2,
                "grade": grade,
            }
        )
        for b in range(1, 7):
            entries_rows.append(
                {
                    "race_id": rid,
                    "boat": b,
                    "racer_id": 4000 + b,
                    "age": 20 + b,
                    "weight": 50 + b,
                    "class": "B1",
                    "nat_win": 5.0,
                    "nat_2r": 30.0,
                    "loc_win": 4.0,
                    "loc_2r": 20.0,
                    "motor_2r": 35.0,
                    "boat_2r": 25.0,
                }
            )
    rows = features.build_day(d, entries_rows, races_rows, [], History().snapshot(d))
    table = pa.Table.from_pylist(rows, schema=features.SCHEMAS["features"])
    x = model.feature_matrix(table)
    j = list(model.MODEL_FEATURES).index("grade")
    np.testing.assert_array_equal(x[:, j], [0.0] * 6 + [4.0] * 6 + [np.nan] * 6)


# 1 号艇ほど勝ちやすく、nat_win が高いほど勝ちやすい合成データ
_BOAT_LOGIT = np.array([1.6, 0.5, 0.2, 0.0, -0.3, -0.6])


def synth_features(n_races: int, seed: int, prefix: str) -> tuple[pa.Table, np.ndarray]:
    """features の形の合成表（1 行 = 1 艇）と勝ち（bool）を返す。"""
    rng = np.random.default_rng(seed)
    n = n_races * 6
    boat = np.tile(np.arange(1, 7), n_races)
    nat_win = rng.normal(5.5, 1.0, size=n)
    logit = _BOAT_LOGIT[boat - 1] + 0.8 * (nat_win - 5.5)
    p = np.exp(logit.reshape(n_races, 6))
    p /= p.sum(axis=1, keepdims=True)
    u = rng.random(n_races)[:, None]
    winner = np.minimum((p.cumsum(axis=1) < u).sum(axis=1), 5)
    won = np.zeros((n_races, 6), dtype=bool)
    won[np.arange(n_races), winner] = True
    cols: dict[str, pa.Array] = {}
    schema = features.SCHEMAS["features"]
    for field in schema:
        name, typ = field.name, field.type
        if name == "race_id":
            cols[name] = pa.array(np.repeat([f"{prefix}{i:05d}" for i in range(n_races)], 6))
        elif name == "boat":
            cols[name] = pa.array(boat, type=typ)
        elif name == "nat_win":
            cols[name] = pa.array(nat_win, type=typ)
        elif name == "jcd":
            cols[name] = pa.array(np.repeat(rng.integers(1, 25, n_races), 6), type=typ)
        elif name == "wind_dir":
            cols[name] = pa.array(np.repeat(rng.integers(0, 9, n_races), 6), type=typ)
        elif typ == pa.int32():
            vals = rng.integers(0, 10, n).tolist()
            cols[name] = pa.array([None if rng.random() < 0.1 else v for v in vals], type=typ)
        elif typ == pa.float64():
            vals = rng.normal(size=n).tolist()
            cols[name] = pa.array([None if rng.random() < 0.1 else v for v in vals], type=typ)
        else:
            cols[name] = pa.nulls(n, type=typ)
    return pa.table(cols, schema=schema), won.ravel()


@pytest.fixture(scope="module")
def trained():
    train_t, train_won = synth_features(300, seed=11, prefix="t")
    valid_t, valid_won = synth_features(120, seed=12, prefix="v")
    xt = model.feature_matrix(train_t)
    xv = model.feature_matrix(valid_t)
    yt = train_won.astype(np.float64)
    yv = valid_won.astype(np.float64)
    text, best = model.train_booster(xt, yt)
    return {
        "text": text,
        "best": best,
        "xt": xt,
        "yt": yt,
        "xv": xv,
        "yv": yv,
        "valid": valid_t,
        "valid_won": valid_won,
    }


def _meta(best: int, temperature: float = 1.3) -> dict:
    return {
        "temperature": temperature,
        "temperature_at_bound": False,
        "score": "raw",
        "features": list(model.MODEL_FEATURES),
        "categorical_features": list(model.MODEL_CATEGORICAL),
        "params": dict(model.LGB_PARAMS),
        "best_iteration": best,
        "note": "検証用",
        "calibration": [{"lo": 0.0, "hi": 0.1, "n": 0, "mean_p": None, "win_rate": None}],
    }


def test_win_probs_ignore_excluded_columns(trained):
    fm = model.FundamentalModel(lgb.Booster(model_str=trained["text"]), 1.3, _meta(trained["best"]))
    assert not set(fm.features) & set(model.MODEL_EXCLUDED_FEATURES)
    valid = trained["valid"]
    base = fm.win_probs(valid)
    n = valid.num_rows
    schema = features.SCHEMAS["features"]
    changed = valid
    for k, c in enumerate(model.MODEL_EXCLUDED_FEATURES):
        typ = schema.field(c).type
        arr = pa.array(np.full(n, 3 + k), type=typ)
        changed = changed.set_column(changed.column_names.index(c), c, arr)
    np.testing.assert_array_equal(fm.win_probs(changed), base)
    np.testing.assert_array_equal(
        fm.win_probs(changed.drop_columns(list(model.MODEL_EXCLUDED_FEATURES))), base
    )


def test_train_learns_signal(trained):
    assert trained["best"] == model.NUM_BOOST_ROUND
    booster = lgb.Booster(model_str=trained["text"])
    assert booster.feature_name() == list(model.MODEL_FEATURES)
    assert booster.current_iteration() == trained["best"]
    valid = trained["valid"]
    s = booster.predict(trained["xv"], raw_score=True)
    groups = model.race_groups(np.asarray(valid.column("race_id").to_pylist(), dtype=object))
    y = model.race_targets(trained["valid_won"], groups, None)
    t_hat, _ = model.fit_temperature(s, y, groups, None)
    p = model.softmax_by_race(s, groups, t_hat)
    loss = model.race_log_loss(p, y, groups, None)
    assert loss < math.log(6) - 0.1
    # 1 号艇の平均の勝率がいちばん高い
    boat = np.asarray(valid.column("boat").to_pylist())
    mean_p = [p[boat == b].mean() for b in range(1, 7)]
    assert int(np.argmax(mean_p)) == 0


def _model_params(text: str) -> dict[str, str]:
    """モデル文字列の parameters 節（``[key: value]`` の行）を dict にする。"""
    return dict(re.findall(r"^\[([a-z_]+): (.*)\]$", text, flags=re.MULTILINE))


def test_trained_model_is_binary_with_categorical(trained):
    # 二値分類（スコアは対数オッズ）・カテゴリ・LGB_PARAMS・学習側で学習したことを
    # モデル文字列で固定する
    text = trained["text"]
    lines = text.splitlines()
    assert "objective=binary sigmoid:1" in lines
    params = _model_params(text)
    assert params["objective"] == "binary"
    assert params["metric"] == "binary_logloss"
    assert float(params["learning_rate"]) == model.LGB_PARAMS["learning_rate"]
    assert int(params["num_leaves"]) == model.LGB_PARAMS["num_leaves"]
    assert int(params["min_data_in_leaf"]) == model.LGB_PARAMS["min_data_in_leaf"]
    assert float(params["feature_fraction"]) == model.LGB_PARAMS["feature_fraction"]
    assert int(params["seed"]) == 0
    assert params["deterministic"] == "1"
    assert params["force_row_wise"] == "1"
    assert int(params["num_iterations"]) == model.NUM_BOOST_ROUND
    cat_idx = sorted(model.MODEL_FEATURES.index(c) for c in model.MODEL_CATEGORICAL)
    assert params["categorical_feature"] == ",".join(map(str, cat_idx))
    # 最初の木の根の件数 = 学習側の行数（検証側で学習していない）
    i = lines.index("Tree=0")
    internal = next(line for line in lines[i:] if line.startswith("internal_count="))
    assert int(internal.split("=")[1].split()[0]) == trained["xt"].shape[0]
    assert trained["xt"].shape[0] != trained["xv"].shape[0]
    # 生スコアは対数オッズ：sigmoid(raw) が予測確率と一致
    booster = lgb.Booster(model_str=text)
    raw = booster.predict(trained["xv"], raw_score=True)
    prob = booster.predict(trained["xv"])
    np.testing.assert_allclose(1.0 / (1.0 + np.exp(-raw)), prob, rtol=1e-12, atol=1e-15)


def test_train_booster_wiring(trained, monkeypatch):
    # lgb.train に渡る引数を記録して、学習側のみ・固定回数・早期打ち切り無しを固定する
    calls: dict = {"stopping_rounds": []}
    real_train = lgb.train
    real_stop = lgb.early_stopping

    def early_stopping(stopping_rounds, *args, **kwargs):
        calls["stopping_rounds"].append(stopping_rounds)
        return real_stop(stopping_rounds, *args, **kwargs)

    def train(params, train_set, num_boost_round=100, valid_sets=None, **kwargs):
        calls["params"] = dict(params)
        calls["num_boost_round"] = num_boost_round
        calls["train_label"] = np.asarray(train_set.label, dtype=np.float64).copy()
        calls["train_rows"] = np.asarray(train_set.data).shape[0]
        calls["train_cat"] = list(train_set.categorical_feature)
        calls["train_names"] = list(train_set.feature_name)
        calls["valid_sets"] = valid_sets
        calls["kwargs"] = dict(kwargs)
        return real_train(
            params, train_set, num_boost_round=num_boost_round, valid_sets=valid_sets, **kwargs
        )

    monkeypatch.setattr(lgb, "train", train)
    monkeypatch.setattr(lgb, "early_stopping", early_stopping)
    text, best = model.train_booster(trained["xt"], trained["yt"])
    assert (text, best) == (trained["text"], trained["best"])
    assert calls["stopping_rounds"] == []
    assert calls["valid_sets"] is None
    assert "valid_names" not in calls["kwargs"]
    assert "callbacks" not in calls["kwargs"]
    assert calls["num_boost_round"] == model.NUM_BOOST_ROUND
    assert calls["params"] == dict(model.LGB_PARAMS)
    assert calls["train_rows"] == trained["xt"].shape[0]
    np.testing.assert_array_equal(calls["train_label"], trained["yt"])
    assert calls["train_cat"] == list(model.MODEL_CATEGORICAL)
    assert calls["train_names"] == list(model.MODEL_FEATURES)
    with pytest.raises(TypeError):
        model.train_booster(trained["xt"], trained["yt"], trained["xv"], trained["yv"])  # type: ignore[call-arg]


def test_training_deterministic(trained):
    text, best = model.train_booster(trained["xt"], trained["yt"])
    assert best == trained["best"] == model.NUM_BOOST_ROUND
    assert text == trained["text"]


def test_save_load_round_trip(trained, tmp_path):
    models_dir = tmp_path / "モデル" / "sub"  # 無いディレクトリ・非 ASCII のパス
    meta = _meta(trained["best"])
    meta_before = json.dumps(meta, sort_keys=True)
    model_path, meta_path = model.save_fundamental(models_dir, trained["text"], meta)
    assert json.dumps(meta, sort_keys=True) == meta_before  # 引数は変えない
    assert model_path == models_dir / "fundamental.txt"
    assert meta_path == models_dir / "fundamental.json"
    assert sorted(p.name for p in models_dir.iterdir()) == ["fundamental.json", "fundamental.txt"]

    raw = model_path.read_bytes()
    text = raw.decode("utf-8")
    assert text.startswith("tree")
    assert b"\r" not in raw
    assert raw == trained["text"].encode("utf-8")

    def no_constant(name):
        raise ValueError(name)

    doc = json.loads(meta_path.read_bytes().decode("utf-8"), parse_constant=no_constant)
    assert doc["format"] == "boatev.fundamental/1"
    assert doc["model_file"] == "fundamental.txt"
    assert doc["model_sha256"] == hashlib.sha256(raw).hexdigest()
    assert doc["note"] == "検証用"
    assert "検証用".encode() in meta_path.read_bytes()  # ensure_ascii=False
    assert doc["calibration"][0]["mean_p"] is None

    loaded = model.load_fundamental(models_dir)
    assert isinstance(loaded, model.FundamentalModel)
    assert loaded.temperature == 1.3
    assert list(loaded.features) == list(model.MODEL_FEATURES)
    assert loaded.booster.feature_name() == list(model.MODEL_FEATURES)
    assert loaded.meta["best_iteration"] == trained["best"]

    valid = trained["valid"]
    ref = lgb.Booster(model_str=trained["text"]).predict(trained["xv"], raw_score=True)
    got = loaded.scores(valid)
    assert got.dtype == np.float64
    assert np.array_equal(got, ref)  # ビット一致
    groups = model.race_groups(np.asarray(valid.column("race_id").to_pylist(), dtype=object))
    np.testing.assert_array_equal(loaded.win_probs(valid), model.softmax_by_race(ref, groups, 1.3))
    mask = np.ones(valid.num_rows, dtype=bool)
    mask[[0, 7]] = False
    p = loaded.win_probs(valid, mask)
    assert np.isnan(p[[0, 7]]).all()
    assert p[:6][mask[:6]].sum() == pytest.approx(1.0, abs=1e-12)
    np.testing.assert_array_equal(p, model.softmax_by_race(ref, groups, 1.3, mask))


def test_load_rejects_mismatched_pair(trained, tmp_path):
    model.save_fundamental(tmp_path, trained["text"], _meta(trained["best"]))
    assert model.load_fundamental(tmp_path).temperature == 1.3
    model_path = tmp_path / "fundamental.txt"
    original = model_path.read_bytes()
    # モデルだけ別のもの（回数の少ないモデル）に差し替える
    other = lgb.Booster(model_str=trained["text"]).model_to_string(num_iteration=1)
    assert other.encode("utf-8") != original
    model_path.write_bytes(other.encode("utf-8"))
    with pytest.raises(model.FundamentalModelError, match="sha256"):
        model.load_fundamental(tmp_path)
    # 1 バイトの書き換えでも気づく
    model_path.write_bytes(original + b"\n")
    with pytest.raises(model.FundamentalModelError, match="sha256"):
        model.load_fundamental(tmp_path)
    # JSON の features の並びがモデルと合わない
    model_path.write_bytes(original)
    meta_path = tmp_path / "fundamental.json"
    doc = json.loads(meta_path.read_text(encoding="utf-8"))
    doc["features"][0], doc["features"][1] = doc["features"][1], doc["features"][0]
    meta_path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(model.FundamentalModelError, match="features"):
        model.load_fundamental(tmp_path)
    # 保存の時点でも features とモデルの不一致は受け付けない
    bad = _meta(trained["best"])
    bad["features"] = list(reversed(model.MODEL_FEATURES))
    with pytest.raises(model.FundamentalModelError, match="features"):
        model.save_fundamental(tmp_path / "new", trained["text"], bad)
    assert not (tmp_path / "new").exists()


def test_load_rejects_missing_or_bad_json(trained, tmp_path):
    with pytest.raises(model.FundamentalModelError):
        model.load_fundamental(tmp_path / "none")
    model.save_fundamental(tmp_path, trained["text"], _meta(trained["best"]))
    meta_path = tmp_path / "fundamental.json"
    good = json.loads(meta_path.read_text(encoding="utf-8"))

    def write(doc_text: str) -> None:
        meta_path.write_text(doc_text, encoding="utf-8")

    def check(doc_text: str) -> None:
        write(doc_text)
        with pytest.raises(model.FundamentalModelError):
            model.load_fundamental(tmp_path)

    check("{")  # 壊れた JSON
    check("[]")
    check(json.dumps(good).replace('"temperature": 1.3', '"temperature": NaN'))
    for key, value in [
        ("format", "boatev.fundamental/2"),
        ("model_file", "../fundamental.txt"),
        ("temperature", 0.0),
        ("temperature", -1.0),
        ("temperature", "1.3"),
        ("temperature", True),
        ("temperature", None),
        ("features", []),
        ("features", None),
        ("model_sha256", None),
    ]:
        check(json.dumps({**good, key: value}))
    for key in ("format", "temperature", "features", "model_sha256"):
        check(json.dumps({k: v for k, v in good.items() if k != key}))
    meta_path.write_bytes(b"\xff\xfe")
    with pytest.raises(model.FundamentalModelError):
        model.load_fundamental(tmp_path)
    # 正しい JSON に戻すと読める。JSON が無い・モデルが無いはエラー
    write(json.dumps(good))
    assert model.load_fundamental(tmp_path).temperature == 1.3
    (tmp_path / "fundamental.txt").unlink()
    with pytest.raises(model.FundamentalModelError, match="fundamental.txt"):
        model.load_fundamental(tmp_path)
    meta_path.unlink()
    with pytest.raises(model.FundamentalModelError, match="fundamental.json"):
        model.load_fundamental(tmp_path)


def _snapshot(d: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in d.iterdir()}


def test_save_keeps_old_pair_on_failure(trained, tmp_path, monkeypatch):
    model.save_fundamental(tmp_path, trained["text"], _meta(trained["best"], 1.0))
    old = _snapshot(tmp_path)
    assert sorted(old) == ["fundamental.json", "fundamental.txt"]

    # JSON にできない meta（NaN）→ 何も書かない
    bad = _meta(trained["best"], 2.0)
    bad["valid"] = {"logloss": float("nan")}
    with pytest.raises(model.FundamentalModelError):
        model.save_fundamental(tmp_path, trained["text"], bad)
    assert _snapshot(tmp_path) == old
    for t in (0.0, float("inf"), None):
        with pytest.raises(model.FundamentalModelError):
            model.save_fundamental(tmp_path, trained["text"], _meta(trained["best"], t))
        assert _snapshot(tmp_path) == old

    real_replace = model.os.replace
    other = lgb.Booster(model_str=trained["text"]).model_to_string(num_iteration=1)

    def failing_on(name):
        def replace(src, dst):
            if Path(dst).name == name:
                raise OSError("書き込み失敗（テスト）")
            return real_replace(src, dst)

        return replace

    # モデルの置き換えで失敗 → 2 ファイルとも元のまま、一時ファイルも残らない
    monkeypatch.setattr(model.os, "replace", failing_on("fundamental.txt"))
    with pytest.raises(OSError):
        model.save_fundamental(tmp_path, other, _meta(trained["best"], 2.0))
    assert _snapshot(tmp_path) == old
    assert model.load_fundamental(tmp_path).temperature == 1.0

    # JSON の置き換えで失敗 → 既存の JSON はそのまま、一時ファイルが残らない。
    # モデルは新しくなるので組の sha256 が合わず、読み戻しはエラー（古い JSON を黙って使わない）
    monkeypatch.setattr(model.os, "replace", failing_on("fundamental.json"))
    with pytest.raises(OSError):
        model.save_fundamental(tmp_path, other, _meta(trained["best"], 2.0))
    now = _snapshot(tmp_path)
    assert sorted(now) == ["fundamental.json", "fundamental.txt"]
    assert now["fundamental.json"] == old["fundamental.json"]
    assert now["fundamental.txt"] == other.encode("utf-8")
    with pytest.raises(model.FundamentalModelError, match="sha256"):
        model.load_fundamental(tmp_path)

    # 失敗が無ければ新しい組になる
    monkeypatch.setattr(model.os, "replace", real_replace)
    model.save_fundamental(tmp_path, other, _meta(1, 2.0))
    assert sorted(_snapshot(tmp_path)) == ["fundamental.json", "fundamental.txt"]
    assert model.load_fundamental(tmp_path).temperature == 2.0


def test_no_pickle():
    checked = 0
    for name in ("model.py", "train.py"):
        path = ROOT / "boatev" / name
        if not path.exists():
            continue
        src = path.read_text(encoding="utf-8").lower()
        assert "pickle" not in src, name
        assert "joblib" not in src, name
        checked += 1
    assert checked >= 1
