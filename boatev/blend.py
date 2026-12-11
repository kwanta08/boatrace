"""boatev.blend：オッズ合成（spec「モデル」段階 2）の計算・最尤推定・保存読み戻し。

単勝オッズから市場の勝率 q を出し（欠場艇を除き、残りの艇の 1/o をレース内で合計 1 に正規化）、
段階 1 の勝率 p と Benter 方式で対数重み付け合成する：
    q_i = (1 / o_i) / Σ_j (1 / o_j)
    p*_i = exp(α log p_i + β log q_i) / Σ_j exp(α log p_j + β log q_j)
重み α, β は検証期間で条件付き最尤推定（レース単位の交差エントロピー最小化）し、
合成後・モデル単体・市場だけの対数損失を比較する。

配列の約束（このモジュールの計算関数すべてに共通、``boatev.model`` と同じ）：
- 1 行 = 1 艇。引数の配列はすべて同じ長さの 1 次元。
- ``groups`` はレース番号（0 始まりの非負の整数、int64 に変換する）。連番や並び順は問わない。
- ``mask`` は対象艇（True）を示す bool 配列。欠場艇・中止レースなどは False にして除く。
  None は全行 True。対象外の行の入力値（NaN 等）は見ない。
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize, minimize_scalar

from boatev import model

ALPHA_MIN = 0.0
ALPHA_MAX = 20.0
BETA_MIN = 0.0
BETA_MAX = 20.0
INIT_PARAMS: tuple[float, float] = (0.5, 0.5)
ALPHA_NEAR_ZERO = 0.05

_BOUND_RTOL = 1e-3
_SUM_TOL = 1e-9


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


def _check_prob_array(x: np.ndarray, m: np.ndarray, name: str) -> np.ndarray:
    xm = x[m]
    if not np.all(np.isfinite(xm)):
        raise ValueError(f"対象艇の {name} に NaN・inf がある")
    if np.any(xm < 0.0) or np.any(xm > 1.0):
        raise ValueError(f"対象艇の {name} が [0, 1] の外にある")
    return xm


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


def _is_at_upper_bound(val: float, hi: float) -> bool:
    if hi > 0:
        return abs(val - hi) <= _BOUND_RTOL * hi
    return abs(val - hi) <= 1e-12


def market_probs(
    odds: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None = None,
) -> np.ndarray:
    """単勝オッズから市場の勝率 q（float64）を計算する。

    欠場艇（mask が False）を除き、残りの対象艇の ``1 / odds`` をレース内で合計 1 に正規化する。
    対象外の艇と対象艇の無いレースの行は NaN。対象艇の odds は 1.0 以上の有限値に限る
    （1.0 の元返しも正常に扱い、NaN・inf・1.0 未満は ValueError）。
    """
    o = _float1d(odds, "odds")
    g, m, n_groups = _prep(groups, mask, o.shape[0])
    om = o[m]
    if not np.all(np.isfinite(om)):
        raise ValueError("対象艇の odds に NaN・inf がある")
    if np.any(om < 1.0):
        raise ValueError("対象艇の odds は 1.0 以上にする")
    out = np.full(o.shape[0], np.nan)
    if not m.any():
        return out
    gm = g[m]
    inv = 1.0 / om
    sums = np.bincount(gm, weights=inv, minlength=n_groups)
    out[m] = inv / sums[gm]
    return out


def blend_probs(
    p: np.ndarray | Sequence,
    q: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    alpha: float,
    beta: float,
    mask: np.ndarray | Sequence | None = None,
) -> np.ndarray:
    """勝率 p と市場勝率 q の対数重み付け合成 p*（float64）を計算する。

    ``z_i = alpha * log(max(p_i, P_FLOOR)) + beta * log(max(q_i, P_FLOOR))`` とし、
    対象艇だけでレース内の最大値を引いて softmax を取る。mask が False の艇と対象艇の無い
    レースの行は NaN。対象艇の p・q は [0, 1] の有限値、alpha・beta は有限値に限る。
    """
    pa_ = _float1d(p, "p")
    qa = _float1d(q, "q")
    if qa.shape != pa_.shape:
        raise ValueError("p と q の長さが合わない")
    g, m, n_groups = _prep(groups, mask, pa_.shape[0])
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise ValueError(f"alpha が数値でない: {alpha!r}")
    if isinstance(beta, bool) or not isinstance(beta, (int, float)):
        raise ValueError(f"beta が数値でない: {beta!r}")
    a = float(alpha)
    b = float(beta)
    if not (math.isfinite(a) and math.isfinite(b)):
        raise ValueError(f"alpha・beta は有限値にする: {alpha!r}, {beta!r}")
    pm = _check_prob_array(pa_, m, "p")
    qm = _check_prob_array(qa, m, "q")
    out = np.full(pa_.shape[0], np.nan)
    if not m.any():
        return out
    gm = g[m]
    u = np.log(np.maximum(pm, model.P_FLOOR))
    v = np.log(np.maximum(qm, model.P_FLOOR))
    z = a * u + b * v
    mx = np.full(n_groups, -np.inf)
    np.maximum.at(mx, gm, z)
    e = np.exp(z - mx[gm])
    sums = np.bincount(gm, weights=e, minlength=n_groups)
    out[m] = e / sums[gm]
    return out


@dataclass(frozen=True)
class BlendFitResult:
    """``fit_blend`` の推定結果。"""

    alpha: float
    beta: float
    alpha_near_zero: bool
    at_upper_bound: bool
    loss: float
    nit: int
    success: bool


def _check_bounds(bounds: Sequence[float], name: str) -> tuple[float, float]:
    if len(bounds) != 2:
        raise ValueError(f"{name} は長さ 2 の (min, max) にする")
    lo_raw, hi_raw = bounds[0], bounds[1]
    if isinstance(lo_raw, bool) or isinstance(hi_raw, bool):
        raise ValueError(f"{name} に bool は使えない")
    lo = float(lo_raw)
    hi = float(hi_raw)
    if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
        raise ValueError(f"{name} は有限かつ min <= max にする: {bounds!r}")
    return lo, hi


def _is_race_constant(x: np.ndarray, gm: np.ndarray, races: np.ndarray, n_groups: int) -> bool:
    mx = np.full(n_groups, -np.inf)
    np.maximum.at(mx, gm, x)
    mn = np.full(n_groups, np.inf)
    np.minimum.at(mn, gm, x)
    return bool(np.all(mx[races] - mn[races] == 0.0))


def fit_blend(
    p: np.ndarray | Sequence,
    q: np.ndarray | Sequence,
    y: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None = None,
    *,
    alpha_bounds: tuple[float, float] = (ALPHA_MIN, ALPHA_MAX),
    beta_bounds: tuple[float, float] = (BETA_MIN, BETA_MAX),
    init: tuple[float, float] = INIT_PARAMS,
) -> BlendFitResult:
    """レース単位の負の対数尤度（交差エントロピー）を最小化する重み α, β を推定する。

    ``u = log(max(p, P_FLOOR))``、``v = log(max(q, P_FLOOR))`` に対する解析的勾配付きの
    L-BFGS-B で探索し、探索範囲内に入る参照点 ``(0, 1)``・``(1, 0)``・``(0, 0)`` とも比べて
    損失が最小の点を選ぶ。レース内で ``u``（または ``v``）の差が全対象レースで 0 の縮退ケースは
    対応する重みを ``clip(0.0, bounds)`` に固定して 1 次元（両方定数なら 0 次元）で解く。
    """
    pa_ = _float1d(p, "p")
    qa = _float1d(q, "q")
    ya = _float1d(y, "y")
    n = pa_.shape[0]
    if qa.shape != (n,) or ya.shape != (n,):
        raise ValueError("p・q・y の長さが合わない")
    g, m, n_groups = _prep(groups, mask, n)
    a_lo, a_hi = _check_bounds(alpha_bounds, "alpha_bounds")
    b_lo, b_hi = _check_bounds(beta_bounds, "beta_bounds")
    if len(init) != 2 or isinstance(init[0], bool) or isinstance(init[1], bool):
        raise ValueError(f"init は長さ 2 の数値タプルにする: {init!r}")
    init_a = float(init[0])
    init_b = float(init[1])
    if not (math.isfinite(init_a) and math.isfinite(init_b)):
        raise ValueError(f"init は有限値にする: {init!r}")

    races = _target_races(ya, g, m, n_groups)
    pm = _check_prob_array(pa_, m, "p")
    qm = _check_prob_array(qa, m, "q")
    gm = g[m]
    ym = ya[m]
    n_races = float(races.size)

    u = np.log(np.maximum(pm, model.P_FLOOR))
    v = np.log(np.maximum(qm, model.P_FLOOR))

    def eval_loss_and_grad(a: float, b: float) -> tuple[float, np.ndarray]:
        z = a * u + b * v
        mx = np.full(n_groups, -np.inf)
        np.maximum.at(mx, gm, z)
        z_shift = z - mx[gm]
        e = np.exp(z_shift)
        sums = np.bincount(gm, weights=e, minlength=n_groups)
        lse = mx[races] + np.log(sums[races])
        yz = np.bincount(gm, weights=ym * z, minlength=n_groups)[races]
        loss_val = float(np.sum(lse - yz) / n_races)

        p_star = e / sums[gm]
        diff = p_star - ym
        grad_a = float(np.dot(diff, u) / n_races)
        grad_b = float(np.dot(diff, v) / n_races)
        return loss_val, np.array([grad_a, grad_b], dtype=np.float64)

    def eval_loss(a: float, b: float) -> float:
        z = a * u + b * v
        mx = np.full(n_groups, -np.inf)
        np.maximum.at(mx, gm, z)
        e = np.exp(z - mx[gm])
        sums = np.bincount(gm, weights=e, minlength=n_groups)
        lse = mx[races] + np.log(sums[races])
        yz = np.bincount(gm, weights=ym * z, minlength=n_groups)[races]
        return float(np.sum(lse - yz) / n_races)

    u_const = _is_race_constant(u, gm, races, n_groups)
    v_const = _is_race_constant(v, gm, races, n_groups)

    cands: list[tuple[float, float, float]] = []  # (loss, alpha, beta)
    nit = 0
    success = True

    if u_const and v_const:
        a_fix = float(np.clip(0.0, a_lo, a_hi))
        b_fix = float(np.clip(0.0, b_lo, b_hi))
        cands.append((eval_loss(a_fix, b_fix), a_fix, b_fix))
    elif u_const:
        a_fix = float(np.clip(0.0, a_lo, a_hi))
        if b_lo == b_hi:
            cands.append((eval_loss(a_fix, b_lo), a_fix, b_lo))
        else:
            res1 = minimize_scalar(
                lambda b: eval_loss(a_fix, float(b)),
                bounds=(b_lo, b_hi),
                method="bounded",
                options={"xatol": 1e-10},
            )
            nit = int(getattr(res1, "nit", getattr(res1, "nfev", 0)))
            success = bool(getattr(res1, "success", True))
            b_opt = float(np.clip(float(res1.x), b_lo, b_hi))
            cands.append((eval_loss(a_fix, b_opt), a_fix, b_opt))
            for b_ref in (0.0, 1.0, b_lo, b_hi):
                if b_lo <= b_ref <= b_hi:
                    cands.append((eval_loss(a_fix, b_ref), a_fix, float(b_ref)))
    elif v_const:
        b_fix = float(np.clip(0.0, b_lo, b_hi))
        if a_lo == a_hi:
            cands.append((eval_loss(a_lo, b_fix), a_lo, b_fix))
        else:
            res1 = minimize_scalar(
                lambda a: eval_loss(float(a), b_fix),
                bounds=(a_lo, a_hi),
                method="bounded",
                options={"xatol": 1e-10},
            )
            nit = int(getattr(res1, "nit", getattr(res1, "nfev", 0)))
            success = bool(getattr(res1, "success", True))
            a_opt = float(np.clip(float(res1.x), a_lo, a_hi))
            cands.append((eval_loss(a_opt, b_fix), a_opt, b_fix))
            for a_ref in (0.0, 1.0, a_lo, a_hi):
                if a_lo <= a_ref <= a_hi:
                    cands.append((eval_loss(a_ref, b_fix), float(a_ref), b_fix))
    else:
        x0 = np.array(
            [np.clip(init_a, a_lo, a_hi), np.clip(init_b, b_lo, b_hi)],
            dtype=np.float64,
        )
        res = minimize(
            lambda x: eval_loss_and_grad(float(x[0]), float(x[1])),
            x0,
            method="L-BFGS-B",
            jac=True,
            bounds=[(a_lo, a_hi), (b_lo, b_hi)],
            options={"ftol": 1e-12, "gtol": 1e-10},
        )
        nit = int(getattr(res, "nit", 0))
        success = bool(res.success)
        a_opt = float(np.clip(float(res.x[0]), a_lo, a_hi))
        b_opt = float(np.clip(float(res.x[1]), b_lo, b_hi))
        cands.append((eval_loss(a_opt, b_opt), a_opt, b_opt))
        for a_ref, b_ref in ((0.0, 1.0), (1.0, 0.0), (0.0, 0.0)):
            if a_lo <= a_ref <= a_hi and b_lo <= b_ref <= b_hi:
                cands.append((eval_loss(a_ref, b_ref), a_ref, b_ref))

    best_loss, best_a, best_b = min(cands, key=lambda c: c[0])
    alpha_near_zero = bool(best_a < ALPHA_NEAR_ZERO)
    at_upper_bound = bool(_is_at_upper_bound(best_a, a_hi) or _is_at_upper_bound(best_b, b_hi))
    return BlendFitResult(
        alpha=best_a,
        beta=best_b,
        alpha_near_zero=alpha_near_zero,
        at_upper_bound=at_upper_bound,
        loss=best_loss,
        nit=nit,
        success=success,
    )


def compare_log_loss(
    p: np.ndarray | Sequence,
    q: np.ndarray | Sequence,
    p_blend: np.ndarray | Sequence,
    y: np.ndarray | Sequence,
    groups: np.ndarray | Sequence,
    mask: np.ndarray | Sequence | None = None,
) -> dict[str, float]:
    """合成後・モデル単体・市場だけ・一様のレース単位対数損失と市場比の差を返す。

    すべて ``model.race_log_loss`` で計算する。``uniform`` は各対象レースの対象艇数 ``n_r`` に
    対する一様分布 ``1 / n_r`` の対数損失。
    """
    pa_ = _float1d(p, "p")
    qa = _float1d(q, "q")
    pb = _float1d(p_blend, "p_blend")
    ya = _float1d(y, "y")
    n = pa_.shape[0]
    if qa.shape != (n,) or pb.shape != (n,) or ya.shape != (n,):
        raise ValueError("p・q・p_blend・y の長さが合わない")
    g, m, n_groups = _prep(groups, mask, n)
    _check_prob_array(pa_, m, "p")
    _check_prob_array(qa, m, "q")
    _check_prob_array(pb, m, "p_blend")
    _target_races(ya, g, m, n_groups)

    gm = g[m]
    counts = np.bincount(gm, minlength=n_groups)
    p_uniform = np.full(n, np.nan)
    p_uniform[m] = 1.0 / counts[gm]

    loss_blend = model.race_log_loss(pb, ya, g, m)
    loss_model = model.race_log_loss(pa_, ya, g, m)
    loss_market = model.race_log_loss(qa, ya, g, m)
    loss_uniform = model.race_log_loss(p_uniform, ya, g, m)

    return {
        "blend": loss_blend,
        "model_only": loss_model,
        "market_only": loss_market,
        "uniform": loss_uniform,
        "blend_minus_market": loss_blend - loss_market,
        "model_minus_market": loss_model - loss_market,
    }


# ---------- 保存と読み戻し（AC-3） ----------

BLEND_FORMAT = "boatev.blend/1"
BLEND_FILE = "blend.json"

_HEX_LOWER = frozenset("0123456789abcdef")


class BlendModelError(Exception):
    """オッズ合成モデル（段階 2）の入力・保存物が想定と合わない（JSON 不正・段階 1 不一致等）。"""


def _check_weight(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BlendModelError(f"{name} が数値でない: {value!r}")
    w = float(value)
    if not (math.isfinite(w) and w >= 0.0):
        raise BlendModelError(f"{name} は 0 以上の有限値にする: {value!r}")
    return w


def _check_temperature(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BlendModelError(f"temperature が数値でない: {value!r}")
    t = float(value)
    if not (math.isfinite(t) and t > 0.0):
        raise BlendModelError(f"temperature は正の有限値にする: {value!r}")
    return t


def _check_sha256(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 64 or not set(value).issubset(_HEX_LOWER):
        raise BlendModelError(f"model_sha256 が 64 桁の小文字 16 進文字列でない: {value!r}")
    return value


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


def _reject_constant(name: str) -> Any:
    raise BlendModelError(f"JSON に {name} がある")


@dataclass
class BlendModel:
    """学習済みのオッズ合成モデル（段階 2）：重み α・β とメタ情報。

    ``meta`` は ``blend.json`` の中身（dict）。
    """

    alpha: float
    beta: float
    meta: dict[str, Any]

    def __post_init__(self) -> None:
        self.alpha = _check_weight(self.alpha, "alpha")
        self.beta = _check_weight(self.beta, "beta")
        if not isinstance(self.meta, Mapping):
            raise BlendModelError("meta はマッピングにする")
        self.meta = dict(self.meta)

    def predict_probs(
        self,
        p: np.ndarray | Sequence,
        q: np.ndarray | Sequence,
        groups: np.ndarray | Sequence,
        mask: np.ndarray | Sequence | None = None,
    ) -> np.ndarray:
        """段階 1 の勝率 p と市場勝率 q から合成勝率 p* を計算する。"""
        return blend_probs(p, q, groups, self.alpha, self.beta, mask)


def save_blend(
    models_dir: Path,
    alpha: float,
    beta: float,
    model_sha256: str,
    meta: Mapping[str, Any],
) -> Path:
    """オッズ合成パラメータとメタ情報（``blend.json``）を ``models_dir`` に原子的に保存する。

    - ``alpha``・``beta`` は 0 以上の有限値（``bool`` 不可）、``model_sha256`` は 64 桁小文字 hex。
    - ``meta`` に ``temperature`` が含まれる場合は正の有限値（``bool`` 不可）であることを検証する。
    - ``format``・``fundamental_file``・``fundamental_meta_file``・``model_sha256``・``alpha``・
      ``beta`` はここで設定する（``meta`` に同名項目があれば上書き。引数の ``meta`` は変えない）。
    - JSON にできない値や NaN・inf があれば ``BlendModelError``（既存ファイルは壊さない）。
    - ``.`` 始まりの一時ファイルに UTF-8（LF）で書いて ``fsync`` + ``os.replace`` する。
    """
    models_dir = Path(models_dir)
    a = _check_weight(alpha, "alpha")
    b = _check_weight(beta, "beta")
    sha = _check_sha256(model_sha256)
    if not isinstance(meta, Mapping):
        raise BlendModelError("meta はマッピングにする")
    if not all(isinstance(k, str) for k in meta):
        raise BlendModelError("meta のキーは文字列にする")
    temperature: float | None = None
    if "temperature" in meta:
        temperature = _check_temperature(meta["temperature"])

    doc: dict[str, Any] = {
        "format": BLEND_FORMAT,
        "fundamental_file": model.MODEL_FILE,
        "fundamental_meta_file": model.META_FILE,
        "model_sha256": sha,
    }
    if temperature is not None:
        doc["temperature"] = temperature
    doc["alpha"] = a
    doc["beta"] = b
    for k, v in meta.items():
        if k not in doc:
            doc[k] = v

    try:
        json_bytes = (json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8"
        )
    except (TypeError, ValueError) as e:
        raise BlendModelError(f"meta を JSON にできない: {e}") from e

    models_dir.mkdir(parents=True, exist_ok=True)
    blend_path = models_dir / BLEND_FILE
    _atomic_write(blend_path, json_bytes)
    return blend_path


def load_blend(
    models_dir: Path,
    *,
    fundamental: model.FundamentalModel | None = None,
    verify_fundamental: bool = True,
) -> BlendModel:
    """``save_blend`` が書いた ``blend.json`` を読み戻す。

    確かめること（合わなければ ``BlendModelError``）：
    - ``blend.json`` が存在し UTF-8 の JSON オブジェクトとして読める（NaN・inf は不可）
    - ``format`` が ``boatev.blend/1``、``fundamental_file`` が ``fundamental.txt``、
      ``fundamental_meta_file`` が ``fundamental.json``
    - ``model_sha256`` が 64 桁小文字 hex、``alpha``・``beta`` が 0 以上の有限値（``bool`` 不可）
    - ``temperature`` が含まれる場合は正の有限値（``bool`` 不可）
    - ``verify_fundamental=True``（既定）のとき、``fundamental``（未指定なら
      ``model.load_fundamental(models_dir)`` で読み戻し、``FundamentalModelError`` も
      ``BlendModelError`` として送出）と ``model_sha256``（および ``temperature`` が JSON にあれば
      ``fundamental.temperature``）が一致すること
    """
    models_dir = Path(models_dir)
    blend_path = models_dir / BLEND_FILE
    try:
        raw = blend_path.read_bytes()
    except FileNotFoundError as e:
        raise BlendModelError(f"{blend_path} が無い") from e
    try:
        meta = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BlendModelError(f"{blend_path} を JSON として読めない: {e}") from e
    if not isinstance(meta, dict):
        raise BlendModelError(f"{blend_path} の中身がオブジェクトでない")
    if meta.get("format") != BLEND_FORMAT:
        raise BlendModelError(f"format が {BLEND_FORMAT} でない: {meta.get('format')!r}")
    if meta.get("fundamental_file") != model.MODEL_FILE:
        raise BlendModelError(
            f"fundamental_file が {model.MODEL_FILE} でない: {meta.get('fundamental_file')!r}"
        )
    if meta.get("fundamental_meta_file") != model.META_FILE:
        raise BlendModelError(
            f"fundamental_meta_file が {model.META_FILE} でない:"
            f" {meta.get('fundamental_meta_file')!r}"
        )
    sha = _check_sha256(meta.get("model_sha256"))
    alpha = _check_weight(meta.get("alpha"), "alpha")
    beta = _check_weight(meta.get("beta"), "beta")
    temperature: float | None = None
    if "temperature" in meta:
        temperature = _check_temperature(meta["temperature"])
        meta["temperature"] = temperature
    meta["alpha"] = alpha
    meta["beta"] = beta

    if verify_fundamental:
        if fundamental is None:
            try:
                fm = model.load_fundamental(models_dir)
            except model.FundamentalModelError as e:
                raise BlendModelError(f"段階 1 モデルを読み込めない: {e}") from e
        else:
            if not isinstance(fundamental, model.FundamentalModel):
                raise BlendModelError("fundamental は FundamentalModel にする")
            fm = fundamental
        if fm.meta.get("model_sha256") != sha:
            raise BlendModelError(
                f"{blend_path} の model_sha256 が段階 1 と合わない（組が揃っていない）"
            )
        if temperature is not None and temperature != fm.temperature:
            raise BlendModelError(
                f"{blend_path} の temperature ({temperature}) が段階 1 ({fm.temperature})"
                " と合わない"
            )

    return BlendModel(alpha=alpha, beta=beta, meta=meta)
