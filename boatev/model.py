"""boatev.model：勝率モデル（spec「モデル」段階 1）の計算部。

LightGBM を固定回数（``NUM_BOOST_ROUND``）で学習し（検証期間による早期打ち切りは行わない）、
生スコア s をレース内で softmax して勝率 p_i = exp(s_i/T) / Σ_j exp(s_j/T) にし、
温度 T のみを検証期間の対数損失が最小になる値に決める。

前半は NumPy だけで書ける純粋な計算（softmax・目標・対数損失・温度・校正表）、後半は
LightGBM の学習・予測と、モデル（LightGBM のテキスト形式）・メタ情報（JSON）の保存と読み戻し
（Python オブジェクトの直列化は使わない）。

配列の約束（前半の関数すべてに共通）：
- 1 行 = 1 艇。引数の配列はすべて同じ長さの 1 次元。
- ``groups`` はレース番号（0 始まりの非負の整数、int64 に変換する）。``race_groups`` の出力は
  0..G-1 の連番だが、連番でなくてもよく、並び順も問わない（同じ番号の行が同じレース）。
- ``mask`` は対象艇（True）を示す bool 配列。欠場艇・中止レースなどは False にして除く。
  None は全行 True。
- ``scores``・``p``・``y`` は float64 に変換する。``won`` は bool（1 着なら True、
  同着は両艇 True）。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import lightgbm as lgb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from scipy.optimize import minimize_scalar

from boatev.features import FEATURE_COLUMNS

P_FLOOR = 1e-15
"""対数損失で p の下を切る値。"""

T_MIN = 0.05
T_MAX = 20.0
_BOUND_RTOL = 1e-3
_SUM_TOL = 1e-9


def race_groups(race_ids: Sequence | np.ndarray) -> np.ndarray:
    """race_id の列を 0 始まりのレース番号（int64、0..G-1 の連番）にする。

    番号は race_id を並べ替えた順（``np.unique`` の順）。pyarrow の配列も ``np.asarray`` で渡せる。
    """
    arr = np.asarray(race_ids)
    if arr.ndim != 1:
        raise ValueError("race_ids は 1 次元にする")
    _, inv = np.unique(arr, return_inverse=True)
    return inv.astype(np.int64).reshape(-1)


def _prep(
    groups: np.ndarray | Sequence, mask: np.ndarray | Sequence | None, n: int
) -> tuple[np.ndarray, np.ndarray, int]:
    g = np.asarray(groups, dtype=np.int64)
    if g.shape != (n,):
        raise ValueError(f"groups の長さ {g.shape} が {n} と合わない")
    if n and g.min() < 0:
        raise ValueError("groups は非負の整数にする")
    if mask is None:
        m = np.ones(n, dtype=bool)
    else:
        m = np.asarray(mask, dtype=bool)
        if m.shape != (n,):
            raise ValueError(f"mask の長さ {m.shape} が {n} と合わない")
    n_groups = int(g.max()) + 1 if n else 0
    return g, m, n_groups


def _float1d(x: np.ndarray | Sequence, name: str) -> np.ndarray:
    a = np.asarray(x, dtype=np.float64)
    if a.ndim != 1:
        raise ValueError(f"{name} は 1 次元にする")
    return a


def softmax_by_race(
    scores: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    temperature: float,
    mask: np.ndarray | Sequence | None = None,
) -> np.ndarray:
    """レースごとの softmax（float64）。

    mask が False の艇は NaN。対象艇だけでレースごとに s/T の最大値を引いてから exp を取るので、
    スコアが大きくても溢れない。対象艇の無いレースの行は全部 NaN。対象艇のスコアは有限値に
    限る（NaN・inf は ValueError）。temperature は正の有限値。
    """
    s = _float1d(scores, "scores")
    g, m, n_groups = _prep(groups, mask, s.shape[0])
    t = float(temperature)
    if not (math.isfinite(t) and t > 0):
        raise ValueError(f"temperature は正の有限値にする: {temperature!r}")
    if not np.all(np.isfinite(s[m])):
        raise ValueError("対象艇のスコアに NaN・inf がある")
    out = np.full(s.shape[0], np.nan)
    if not m.any():
        return out
    z = s[m] / t
    gm = g[m]
    mx = np.full(n_groups, -np.inf)
    np.maximum.at(mx, gm, z)
    e = np.exp(z - mx[gm])
    sums = np.bincount(gm, weights=e, minlength=n_groups)
    out[m] = e / sums[gm]
    return out


def race_targets(
    won: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None,
) -> np.ndarray:
    """対数損失の目標 y（float64）：対象艇の勝ち / そのレースの対象艇の勝者数。

    同着で勝者が 2 艇なら両艇 0.5。対象外の艇と負けた艇は 0。対象艇に勝者の無いレースは
    全行 0 になる（そのレースは ``race_log_loss``・``fit_temperature`` に渡す前に mask で除く）。
    """
    w = np.asarray(won, dtype=bool)
    if w.ndim != 1:
        raise ValueError("won は 1 次元にする")
    g, m, n_groups = _prep(groups, mask, w.shape[0])
    wm = w & m
    n_win = np.bincount(g, weights=wm.astype(np.float64), minlength=n_groups)
    y = np.zeros(w.shape[0])
    y[wm] = 1.0 / n_win[g[wm]]
    return y


def _target_races(y: np.ndarray, g: np.ndarray, m: np.ndarray, n_groups: int) -> np.ndarray:
    """対象艇が 1 艇以上あるレースの番号。そのレースの対象艇の y の和が 1 でなければ ValueError。"""
    if not m.any():
        raise ValueError("対象艇が 1 艇も無い")
    ym = y[m]
    if not np.all(np.isfinite(ym)) or np.any(ym < 0):
        raise ValueError("対象艇の y は 0 以上の有限値にする")
    has = np.bincount(g[m], minlength=n_groups) > 0
    ysum = np.bincount(g[m], weights=ym, minlength=n_groups)
    races = np.flatnonzero(has)
    bad = races[np.abs(ysum[races] - 1.0) > _SUM_TOL]
    if bad.size:
        raise ValueError(f"対象艇の y の和が 1 でないレースがある（{bad.size} レース）")
    return races


def race_log_loss(
    p: np.ndarray | Sequence,
    y: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None,
) -> float:
    """レース単位の交差エントロピーの平均（自然対数）。

    レースごとに −Σ_i y_i log max(p_i, 1e-15) を対象艇で取り、対象艇が 1 艇以上あるレースで
    平均する。y は ``race_targets`` の出力（各対象レースで対象艇の和が 1。そうでなければ
    ValueError）。対象艇の p は有限値に限る。対象艇の無い入力は ValueError。
    """
    pa_ = _float1d(p, "p")
    ya = _float1d(y, "y")
    g, m, n_groups = _prep(groups, mask, pa_.shape[0])
    if ya.shape != pa_.shape:
        raise ValueError("p と y の長さが合わない")
    races = _target_races(ya, g, m, n_groups)
    pm = pa_[m]
    if not np.all(np.isfinite(pm)):
        raise ValueError("対象艇の p に NaN・inf がある")
    term = -ya[m] * np.log(np.maximum(pm, P_FLOOR))
    per_race = np.bincount(g[m], weights=term, minlength=n_groups)
    return float(per_race[races].mean())


def fit_temperature(
    scores: np.ndarray | Sequence,
    y: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None,
    *,
    t_min: float = T_MIN,
    t_max: float = T_MAX,
) -> tuple[float, bool]:
    """対数損失を最小にする温度 T と、T が探索範囲の境界に張り付いたかのフラグを返す。

    β = 1/T として、レース単位の損失 LSE_r(β s) − β Σ_i y_i s_i（Σ y_i = 1）を対象レースで
    平均したものは β について凸なので、``minimize_scalar(method="bounded")`` で
    β ∈ [1/t_max, 1/t_min] を探し、両端の値とも比べて小さい方を取る。最適の β が境界から
    相対 1e-3 以内ならフラグは True。目的関数は log-softmax を厳密に計算する（p の下を
    1e-15 で切らない）ので、p が 1e-15 を下回らない範囲では ``race_log_loss`` と一致する。

    対象レースのどれでもレース内の対象艇のスコア差が 0（全艇同じ・1 艇だけ）なら、T で損失が
    変わらないので (1.0, False)。y の約束は ``race_log_loss`` と同じ。
    """
    s = _float1d(scores, "scores")
    ya = _float1d(y, "y")
    g, m, n_groups = _prep(groups, mask, s.shape[0])
    if ya.shape != s.shape:
        raise ValueError("scores と y の長さが合わない")
    if not (0 < t_min < t_max and math.isfinite(t_max)):
        raise ValueError(f"0 < t_min < t_max（有限）にする: {t_min!r}, {t_max!r}")
    races = _target_races(ya, g, m, n_groups)
    sm = s[m]
    if not np.all(np.isfinite(sm)):
        raise ValueError("対象艇のスコアに NaN・inf がある")
    gm = g[m]
    ym = ya[m]

    mx = np.full(n_groups, -np.inf)
    np.maximum.at(mx, gm, sm)
    mn = np.full(n_groups, np.inf)
    np.minimum.at(mn, gm, sm)
    if np.all(mx[races] - mn[races] == 0):
        return 1.0, False

    # 最大値を引いたスコア（≤ 0）。レース内の定数のずれは損失を変えない。
    d = sm - mx[gm]
    yd = np.bincount(gm, weights=ym * d, minlength=n_groups)[races]

    def loss(beta: float) -> float:
        se = np.bincount(gm, weights=np.exp(beta * d), minlength=n_groups)[races]
        return float(np.mean(np.log(se) - beta * yd))

    b_lo = 1.0 / t_max
    b_hi = 1.0 / t_min
    res = minimize_scalar(loss, bounds=(b_lo, b_hi), method="bounded", options={"xatol": 1e-9})
    cands = [(float(res.fun), float(res.x)), (loss(b_lo), b_lo), (loss(b_hi), b_hi)]
    best_loss = min(c[0] for c in cands)
    beta = next(b for f, b in cands if f == best_loss)
    at_bound = abs(beta - b_lo) <= _BOUND_RTOL * b_lo or abs(beta - b_hi) <= _BOUND_RTOL * b_hi
    return 1.0 / beta, bool(at_bound)


def calibration_table(
    p: np.ndarray | Sequence,
    won: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None,
    bins: int = 10,
) -> list[dict]:
    """予測勝率の等幅区分ごとの校正表。

    区分は [0, 1/bins), [1/bins, 2/bins), …, [(bins−1)/bins, 1]（最後は 1.0 を含む）。境界は
    k/bins（10 区分なら 0.1 は 2 区分目）。各要素は ``lo``・``hi``・``n``（件数）・``mean_p``
    （予測の平均）・``win_rate``（won の割合。同着は両艇 1）。空の区分は n=0、mean_p・win_rate
    は None。mask が False の行と p が NaN の行は数えない。数えた p が [0, 1] の外なら ValueError。
    値は Python の int・float（JSON にそのまま書ける）。
    """
    pa_ = _float1d(p, "p")
    w = np.asarray(won, dtype=bool)
    if w.shape != pa_.shape:
        raise ValueError("p と won の長さが合わない")
    if mask is None:
        m = np.ones(pa_.shape[0], dtype=bool)
    else:
        m = np.asarray(mask, dtype=bool)
        if m.shape != pa_.shape:
            raise ValueError("mask の長さが合わない")
    if int(bins) < 1:
        raise ValueError("bins は 1 以上にする")
    bins = int(bins)
    sel = m & ~np.isnan(pa_)
    ps = pa_[sel]
    ws = w[sel]
    if np.any(ps < 0) or np.any(ps > 1):
        raise ValueError("p が [0, 1] の外にある")
    edges = np.arange(bins + 1, dtype=np.float64) / bins
    idx = np.searchsorted(edges, ps, side="right") - 1
    idx = np.minimum(idx, bins - 1)
    out: list[dict] = []
    for k in range(bins):
        in_bin = idx == k
        n = int(in_bin.sum())
        out.append(
            {
                "lo": float(edges[k]),
                "hi": float(edges[k + 1]),
                "n": n,
                "mean_p": float(ps[in_bin].mean()) if n else None,
                "win_rate": float(ws[in_bin].mean()) if n else None,
            }
        )
    return out


# ---------- LightGBM の学習・予測 ----------

MODEL_EXCLUDED_FEATURES: tuple[str, ...] = (
    "exhibition_course",
    "tilt",
    "parts_changed",
    "tilt_rank",
    "tilt_diff",
)
"""features には出すが勝率モデルの特徴量からは外す列（FEATURE_COLUMNS の順）。

展示進入・チルト（とその順位・差）・部品交換は直前情報ページ由来で、学習期間（2020-01〜2024-06）
で値があるのは 2023-12-09 の 4 レース 24 行だけ（残りは null）。一方 valid は 98% 前後に値がある。
学習期間にほとんど値が無い列を入れると、``min_data_in_leaf=20`` でも 24 行で分割を作りうるため
外す（2026-12-22 利用者決定）。

戻す条件：学習期間が直前情報ページの期間（2024-07-01 以降）にかかるようになったら（学習期間を
後ろにずらす・ウォークフォワードで再学習するなど）この定数を見直して戻す。戻すときは features の
再実行は要らず、再学習だけ（FEATURES_VERSION は変えない）。

FEATURE_COLUMNS に無い名前があればモジュールの読み込み時に RuntimeError（綴りの誤りで
「外したつもりで外れていない」を防ぐ）。
"""

_unknown_excluded = [c for c in MODEL_EXCLUDED_FEATURES if c not in FEATURE_COLUMNS]
if _unknown_excluded:
    raise RuntimeError(
        f"MODEL_EXCLUDED_FEATURES が FEATURE_COLUMNS に無い: {', '.join(_unknown_excluded)}"
    )

MODEL_FEATURES: tuple[str, ...] = tuple(
    c for c in FEATURE_COLUMNS if c not in MODEL_EXCLUDED_FEATURES
)
"""勝率モデルの特徴量（FEATURE_COLUMNS から MODEL_EXCLUDED_FEATURES を除いた 44 列、順序そのまま）。

grade は開催グレードの順序の符号（一般=0 … SG=4、int）で、推定不能な null は NaN になる。
除外の理由と戻す条件は MODEL_EXCLUDED_FEATURES の docstring。
オッズ・払戻は入れない（時点ルール 5）。
"""

MODEL_CATEGORICAL: tuple[str, ...] = ("jcd", "wind_dir")
"""LightGBM の categorical_feature にする列（MODEL_FEATURES の部分集合）。"""

LGB_PARAMS: Mapping[str, Any] = MappingProxyType(
    {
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
)
"""LightGBM のパラメータ（読み取り専用。JSON に書くときは ``dict(LGB_PARAMS)``）。"""

NUM_BOOST_ROUND = 500
"""LightGBM の学習回数（固定回数。検証期間による早期打ち切りは行わない）。"""

MODEL_FORMAT = "boatev.fundamental/1"
MODEL_FILE = "fundamental.txt"
META_FILE = "fundamental.json"


class FundamentalModelError(Exception):
    """勝率モデルの入力・保存物が想定と合わない（列の欠け、モデルと JSON の組の不一致など）。"""


def feature_matrix(table: pa.Table, columns: Sequence[str] = MODEL_FEATURES) -> np.ndarray:
    """特徴量表から学習・予測用の行列（行 = 表の行、列 = columns の順、float64）を作る。

    int 列も float64 にし、null は NaN にする。列が欠けているか数値に変換できなければ
    FundamentalModelError。表のほかの列（race_id など）は無視する。
    """
    names = list(columns)
    missing = [c for c in names if c not in table.column_names]
    if missing:
        raise FundamentalModelError(f"特徴量の列が無い: {', '.join(missing)}")
    out = np.empty((table.num_rows, len(names)), dtype=np.float64)
    for j, name in enumerate(names):
        try:
            col = pc.cast(table.column(name), pa.float64())
        except (pa.ArrowInvalid, pa.ArrowNotImplementedError) as e:
            raise FundamentalModelError(f"特徴量の列 {name} を数値にできない: {e}") from e
        out[:, j] = col.to_numpy(zero_copy_only=False)
    return out


def _check_xy(x: np.ndarray, y: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray]:
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    if xa.ndim != 2 or xa.shape[1] != len(MODEL_FEATURES):
        raise ValueError(f"x_{name} は (行数, {len(MODEL_FEATURES)}) にする: {xa.shape}")
    if ya.shape != (xa.shape[0],):
        raise ValueError(f"y_{name} の長さ {ya.shape} が x_{name} の行数と合わない")
    if xa.shape[0] == 0:
        raise ValueError(f"x_{name} が 0 行")
    if not np.all((ya == 0) | (ya == 1)):
        raise ValueError(f"y_{name} は 0 か 1 にする")
    return xa, ya


def train_booster(
    x_train: np.ndarray,
    y_train: np.ndarray,
) -> tuple[str, int]:
    """LightGBM の二値分類（1 着なら 1）を固定回数で学習し、(モデル文字列, 学習回数) を返す。

    x は ``feature_matrix`` の出力（列 = MODEL_FEATURES）、y は 0/1。検証期間による早期打ち切りは
    行わず、``NUM_BOOST_ROUND`` 回の固定回数で学習する（検証期間は温度 T の決定にのみ使う）。
    返す文字列は学習回数までのモデル（LightGBM のテキスト形式、``lgb.Booster(model_str=...)`` で
    読み戻せる）。パラメータは LGB_PARAMS（seed・deterministic 固定なので、同じ入力なら同じ文字列に
    なる）。
    """
    xt, yt = _check_xy(x_train, y_train, "train")
    params = dict(LGB_PARAMS)
    feature_name = list(MODEL_FEATURES)
    categorical = list(MODEL_CATEGORICAL)
    dtrain = lgb.Dataset(
        xt, label=yt, feature_name=feature_name, categorical_feature=categorical, params=params
    )
    booster = lgb.train(params, dtrain, num_boost_round=NUM_BOOST_ROUND)
    iters = int(booster.current_iteration())
    return booster.model_to_string(num_iteration=iters), iters


class FundamentalModel:
    """学習済みの勝率モデル（段階 1）：LightGBM の booster・温度 T・メタ情報。

    ``meta`` は fundamental.json の中身（dict）。特徴量の並びは ``meta["features"]``。
    """

    def __init__(self, booster: lgb.Booster, temperature: float, meta: Mapping[str, Any]):
        self.booster = booster
        self.temperature = float(temperature)
        self.meta = dict(meta)

    @property
    def features(self) -> tuple[str, ...]:
        return tuple(self.meta["features"])

    def scores(self, table: pa.Table) -> np.ndarray:
        """各行の生スコア（LightGBM の対数オッズ、``raw_score=True``。float64 の 1 次元）。"""
        x = feature_matrix(table, self.features)
        if x.shape[0] == 0:
            return np.empty(0, dtype=np.float64)
        return np.asarray(self.booster.predict(x, raw_score=True), dtype=np.float64)

    def win_probs(self, table: pa.Table, mask: np.ndarray | Sequence | None = None) -> np.ndarray:
        """勝率 p（race_id でレースを作り、温度 T でレース内 softmax）。

        mask が False の艇は NaN。
        """
        if "race_id" not in table.column_names:
            raise FundamentalModelError("race_id の列が無い")
        groups = race_groups(np.asarray(table.column("race_id").to_pylist(), dtype=object))
        return softmax_by_race(self.scores(table), groups, self.temperature, mask)


# ---------- 保存と読み戻し ----------


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_temperature(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FundamentalModelError(f"temperature が数値でない: {value!r}")
    t = float(value)
    if not (math.isfinite(t) and t > 0):
        raise FundamentalModelError(f"temperature は正の有限値にする: {value!r}")
    return t


def _check_features(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)) or not value:
        raise FundamentalModelError("features は文字列の空でないリストにする")
    if not all(isinstance(v, str) for v in value):
        raise FundamentalModelError("features は文字列の空でないリストにする")
    return list(value)


def _booster_from_text(text: str) -> lgb.Booster:
    try:
        return lgb.Booster(model_str=text)
    except lgb.basic.LightGBMError as e:
        raise FundamentalModelError(f"モデルを読めない: {e}") from e


def _atomic_write(path: Path, data: bytes) -> None:
    """同じディレクトリの ``.`` 始まりの一時ファイルに書いて ``os.replace``。

    失敗時は一時ファイルを消す。
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def save_fundamental(
    models_dir: Path, model_text: str, meta: Mapping[str, Any]
) -> tuple[Path, Path]:
    """モデル（fundamental.txt）とメタ情報（fundamental.json）を models_dir に書く。

    返すのは (モデルのパス, JSON のパス)。

    - model_text は ``train_booster`` が返した文字列。UTF-8 のバイト列にしてそのまま書く（改行は
      LF のまま）。sha256 はこのバイト列で取る
    - meta は呼び出し側（train）が組み立てる dict。必須は ``temperature``（正の有限値）と
      ``features``（モデルの特徴量名と同じ並びのリストかタプル。通常は MODEL_FEATURES）。
      ほかの項目（期間・件数・校正表など）は解釈せずそのまま書く。JSON にできる値に限り、
      NaN・inf は入れない（入れると FundamentalModelError）。
    - ``format``・``model_file``・``model_sha256`` はここで入れる（meta に同名の項目があれば
      上書き）。引数の meta は変更しない
    - どちらも ``.`` 始まりの一時ファイルに書いて ``os.replace``。順序はモデル → JSON。JSON の
      置き換えの前に止まると、新しいモデルと古い JSON の sha256 が合わず読み戻しがエラーになる
    - models_dir が無ければ作る。既存の 2 ファイルは置き換える
    """
    models_dir = Path(models_dir)
    if not isinstance(model_text, str):
        raise FundamentalModelError("model_text は文字列にする")
    temperature = _check_temperature(meta.get("temperature"))
    features = _check_features(meta.get("features"))
    booster = _booster_from_text(model_text)
    if booster.feature_name() != features:
        raise FundamentalModelError("meta の features がモデルの特徴量名と合わない")
    model_bytes = model_text.encode("utf-8")
    doc: dict[str, Any] = {
        "format": MODEL_FORMAT,
        "model_file": MODEL_FILE,
        "model_sha256": _sha256(model_bytes),
    }
    doc.update({k: v for k, v in meta.items() if k not in doc})
    doc["temperature"] = temperature
    doc["features"] = features
    try:
        json_bytes = (json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8"
        )
    except (TypeError, ValueError) as e:
        raise FundamentalModelError(f"meta を JSON にできない: {e}") from e
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / MODEL_FILE
    meta_path = models_dir / META_FILE
    _atomic_write(model_path, model_bytes)
    _atomic_write(meta_path, json_bytes)
    return model_path, meta_path


def _reject_constant(name: str) -> Any:
    raise FundamentalModelError(f"JSON に {name} がある")


def load_fundamental(models_dir: Path) -> FundamentalModel:
    """``save_fundamental`` が書いた組を読み戻す。

    確かめること（合わなければ FundamentalModelError）：JSON があって dict で読める（NaN・inf は
    不可）、format が ``boatev.fundamental/1``、model_file が ``fundamental.txt``、モデルファイルの
    バイト列の sha256 が JSON の model_sha256 と一致、モデルが LightGBM で読める、JSON の features
    と booster.feature_name() が一致、temperature が正の有限値。モデルは Python でバイト列を読み、
    ``lgb.Booster(model_str=...)`` で作る（LightGBM にパスを渡さない）。
    """
    models_dir = Path(models_dir)
    meta_path = models_dir / META_FILE
    try:
        raw = meta_path.read_bytes()
    except FileNotFoundError as e:
        raise FundamentalModelError(f"{meta_path} が無い") from e
    try:
        meta = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise FundamentalModelError(f"{meta_path} を JSON として読めない: {e}") from e
    if not isinstance(meta, dict):
        raise FundamentalModelError(f"{meta_path} の中身がオブジェクトでない")
    if meta.get("format") != MODEL_FORMAT:
        raise FundamentalModelError(f"format が {MODEL_FORMAT} でない: {meta.get('format')!r}")
    if meta.get("model_file") != MODEL_FILE:
        raise FundamentalModelError(
            f"model_file が {MODEL_FILE} でない: {meta.get('model_file')!r}"
        )
    temperature = _check_temperature(meta.get("temperature"))
    features = _check_features(meta.get("features"))
    model_path = models_dir / MODEL_FILE
    try:
        model_bytes = model_path.read_bytes()
    except FileNotFoundError as e:
        raise FundamentalModelError(f"{model_path} が無い") from e
    if _sha256(model_bytes) != meta.get("model_sha256"):
        raise FundamentalModelError(
            f"{model_path} の sha256 が {meta_path} と合わない（組が揃っていない）"
        )
    try:
        text = model_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        raise FundamentalModelError(f"{model_path} が UTF-8 でない") from e
    booster = _booster_from_text(text)
    if booster.feature_name() != features:
        raise FundamentalModelError("JSON の features がモデルの特徴量名と合わない")
    return FundamentalModel(booster, temperature, meta)
