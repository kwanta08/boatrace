"""s16：本学習の後の読み戻し検証と解析（解析用。製品コードではない）。

使い方（リポジトリ直下で）:
    .venv/Scripts/python.exe -I -X utf8 \
        .claude/loop/s16-train-valid/analyze_model.py \
        > .claude/loop/s16-train-valid/analyze_model.txt

読むのは models/（fundamental.txt・fundamental.json・blend.json）と、学習期間（train）の features
（3 だけ）、検証期間（valid）の features・results・races・odds_win（6・7）・payouts（7）。テスト期間
（2025-07-01〜2026-06-30）のファイルは開かない（``parse.read_processed`` に train / valid の
start・end を渡す）。

出すもの：
1. 読み戻し検証（load_fundamental：sha256・features・T、load_blend(verify_fundamental=True)、
   fundamental.txt の sha256 を自前で計算して JSON と照合、features が 44 列で除外 5 列を含まない）
2. fundamental.json・blend.json の主な値（期間ごとの日数・レース数・艇数・除外、T、
   valid の対数損失、校正表、α・β、合成後・モデル単体・市場だけ・一様の対数損失）
3. 除外 5 列の値のある行数（train / valid。値の分布は見ない）
4. 特徴量の重要度（split・gain、全列の順位、grade の順位）
5. 学習曲線（valid のみ。num_iteration=k の予測で、k ごとに T を推定した対数損失と T=1 の対数損失）
6. 市場 q の校正と α・β の解釈（valid のみ。市場 q を β だけで校正した対数損失、モデル p を α だけで
   校正した対数損失、保存の α・β の合成、Σ1/o の分布、q の 10 区分の校正表）
7. 1 着艇の確定オッズ×100 と単勝払戻の突き合わせ（valid のみ。差の区分ごとの件数と、F・L・K の艇の
   あるレースの数）と、均等買いの回収率の理論値の分解
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.compute as pc

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from boatev import blend, features, model, parse, split, train  # noqa: E402
from boatev.config import load_config  # noqa: E402

EXCLUDED = ("exhibition_course", "tilt", "parts_changed", "tilt_rank", "tilt_diff")
CURVE_K = (25, 50, 100, 150, 200, 250, 300, 350, 400, 450, 500)


def _period(name: str) -> split.Period:
    for p in split.DEFAULT_PERIODS:
        if p.name == name:
            assert p.name != split.TEST_NAME
            return p
    raise SystemExit(f"期間 {name} が無い")


def main() -> int:
    t0 = time.monotonic()
    cfg = load_config(REPO / "config.yaml")
    models_dir = cfg.models_dir
    print(f"models_dir: {models_dir}")

    # ---------- 1. 読み戻し検証 ----------
    print("\n## 1. 読み戻し検証")
    fm = model.load_fundamental(models_dir)
    bm = blend.load_blend(models_dir, verify_fundamental=True)
    txt = (models_dir / model.MODEL_FILE).read_bytes()
    meta = json.loads((models_dir / model.META_FILE).read_text(encoding="utf-8"))
    bmeta = json.loads((models_dir / blend.BLEND_FILE).read_text(encoding="utf-8"))
    sha = hashlib.sha256(txt).hexdigest()
    print(f"load_fundamental: OK（T = {fm.temperature!r}、features {len(fm.features)} 列）")
    print(f"load_blend(verify_fundamental=True): OK（α = {bm.alpha!r}、β = {bm.beta!r}）")
    print(f"fundamental.txt: {len(txt):,d} bytes、sha256 {sha}")
    print(f"fundamental.json model_sha256 一致: {sha == meta['model_sha256']}")
    print(f"blend.json model_sha256 一致: {sha == bmeta['model_sha256']}")
    print(f"blend.json temperature 一致: {bmeta.get('temperature') == fm.temperature}")
    same = fm.booster.feature_name() == list(fm.features)
    print(f"booster.feature_name() == JSON features: {same}")
    print(f"features == model.MODEL_FEATURES: {tuple(fm.features) == model.MODEL_FEATURES}")
    excl_const = getattr(model, "MODEL_EXCLUDED_FEATURES", None)
    print(f"model.MODEL_EXCLUDED_FEATURES: {excl_const}")
    print(f"除外 5 列が features に無い: {not (set(EXCLUDED) & set(fm.features))}")
    print(
        "features = FEATURE_COLUMNS − 除外 5 列（順序どおり）: "
        f"{list(fm.features) == [c for c in features.FEATURE_COLUMNS if c not in EXCLUDED]}"
    )
    print(f"features の列数: {len(fm.features)}（FEATURE_COLUMNS {len(features.FEATURE_COLUMNS)}）")
    print(f"categorical_features: {meta.get('categorical_features')}")
    print(f"features_version: {meta.get('features_version')}")
    print(f"lightgbm: {meta.get('lightgbm_version')}")
    print(
        f"num_boost_round {meta.get('num_boost_round')}、"
        f"best_iteration {meta.get('best_iteration')}、"
        f"early_stopping {meta.get('early_stopping')}、"
        f"booster.current_iteration() {fm.booster.current_iteration()}"
    )
    print(f"created_at: {meta.get('created_at')}（blend {bmeta.get('created_at')}）")

    # ---------- 2. JSON の主な値 ----------
    print("\n## 2. fundamental.json・blend.json の主な値")
    print(f"periods: {meta.get('periods')}")
    for name, d in meta["data"].items():
        print(f"data.{name}: {json.dumps(d, ensure_ascii=False)}")
    at_bound = meta.get("temperature_at_bound")
    print(f"temperature: {meta['temperature']!r}（境界張り付き {at_bound}）")
    v = meta["valid"]
    print(
        f"valid: tuned_on_valid {v.get('tuned_on_valid')}、"
        f"races {v.get('races')}、rows {v.get('rows')}"
    )
    print(
        f"valid logloss: 推定 T {v['logloss']!r} / T=1 {v['logloss_t1']!r} / "
        f"一様 {v['logloss_uniform']!r}"
    )
    print("校正表（lo, hi, n, mean_p, win_rate）:")
    for row in v["calibration"]:
        print(f"  {row}")
    keys = [k for k in bmeta if k not in ("created_at",)]
    print("blend.json の項目: " + ", ".join(keys))
    for k in keys:
        if k in ("format", "fundamental_file", "fundamental_meta_file", "model_sha256"):
            continue
        print(f"blend.{k}: {json.dumps(bmeta[k], ensure_ascii=False)}")

    # ---------- 3. 除外 5 列の値のある行数 ----------
    print("\n## 3. 除外 5 列の値のある行数（features、値の分布は見ない）")
    for name in ("train", "valid"):
        p = _period(name)
        t = parse.read_processed(
            cfg.data_dir,
            "features",
            start=p.start,
            end=p.end,
            columns=(*EXCLUDED, "before_source"),
        )
        n = t.num_rows
        parts = []
        for c in EXCLUDED:
            nn = n - t.column(c).null_count
            parts.append(f"{c} {nn:,d}（{nn / n:.2%}）")
        page = int(pc.sum(pc.equal(t.column("before_source"), "page")).as_py() or 0)
        print(f"{name}: 行 {n:,d} / before_source=page {page:,d} / " + " / ".join(parts))

    # ---------- 4. 特徴量の重要度 ----------
    print("\n## 4. 特徴量の重要度（保存した booster、全 500 回）")
    names = fm.booster.feature_name()
    split_imp = fm.booster.feature_importance("split")
    gain_imp = fm.booster.feature_importance("gain")
    total_gain = float(gain_imp.sum())
    order = np.argsort(-gain_imp, kind="stable")
    split_rank = {names[i]: r + 1 for r, i in enumerate(np.argsort(-split_imp, kind="stable"))}
    print("順位(gain) | 列 | gain の割合 | split 回数 | split 順位")
    for r, i in enumerate(order, start=1):
        print(
            f"{r:>2d} | {names[i]} | {gain_imp[i] / total_gain:.2%} | {int(split_imp[i]):,d} | "
            f"{split_rank[names[i]]}"
        )
    zero = [names[i] for i in range(len(names)) if split_imp[i] == 0]
    print(f"split 0 回の列: {zero}")

    # ---------- 5. 学習曲線（valid） ----------
    print("\n## 5. 学習曲線（valid のみ。学習はやり直さず num_iteration=k で予測）")
    vp = _period("valid")
    n_days = len(features.entry_dates(cfg.data_dir, vp.start, vp.end))
    va = train._load_period(cfg, vp, n_days)
    x = model.feature_matrix(va.table, fm.features)
    y = model.race_targets(va.won, va.groups, None)
    print(f"valid: {n_days} 日 / {va.races:,d} レース / {va.rows:,d} 艇")
    print("k | T(k で推定) | logloss(T 推定) | logloss(T=1) | logloss(保存の T)")
    for k in CURVE_K:
        s = np.asarray(fm.booster.predict(x, num_iteration=k, raw_score=True), dtype=np.float64)
        t_k, at_b = model.fit_temperature(s, y, va.groups, None)
        l_k = model.race_log_loss(model.softmax_by_race(s, va.groups, t_k), y, va.groups, None)
        l_1 = model.race_log_loss(model.softmax_by_race(s, va.groups, 1.0), y, va.groups, None)
        l_f = model.race_log_loss(
            model.softmax_by_race(s, va.groups, fm.temperature), y, va.groups, None
        )
        flag = "（境界）" if at_b else ""
        print(f"{k:>3d} | {t_k:.4f}{flag} | {l_k:.6f} | {l_1:.6f} | {l_f:.6f}")

    # ---------- 6. 市場 q の校正と α・β の解釈（valid のみ） ----------
    print("\n## 6. 市場 q の校正と α・β の解釈（valid の odds_win final だけ読む）")
    odds = parse.read_processed(
        cfg.data_dir, "odds_win", start=vp.start, end=vp.end, columns=train.ODDS_READ_COLUMNS
    )
    al = train.align_valid_odds(va, odds)
    g = al.groups
    yb = model.race_targets(al.won, g, None)
    p = fm.win_probs(al.table)
    q = blend.market_probs(al.odds, g)
    print(f"突合後: {al.races:,d} レース / {al.rows:,d} 艇 / 除外 {al.excluded}")
    # 控除の目安：レースごとの Σ1/o（控除率 25% なら 1/0.75 ≈ 1.333）
    inv = np.bincount(g, weights=1.0 / al.odds)
    print(
        f"レースごとの Σ1/o: 平均 {inv.mean():.4f} / 中央値 {np.median(inv):.4f} / "
        f"5% {np.quantile(inv, 0.05):.4f} / 95% {np.quantile(inv, 0.95):.4f}"
    )

    def loss(a: float, b: float) -> float:
        return model.race_log_loss(blend.blend_probs(p, q, g, a, b), yb, g, None)

    from scipy.optimize import minimize_scalar

    rb = minimize_scalar(lambda b: loss(0.0, b), bounds=(0.0, 20.0), method="bounded")
    ra = minimize_scalar(lambda a: loss(a, 0.0), bounds=(0.0, 20.0), method="bounded")
    print("対数損失（突合後のレース、レース単位の平均）:")
    print(f"  市場 q そのまま (α=0, β=1)           : {loss(0.0, 1.0):.6f}")
    print(f"  市場 q を β だけで校正 (α=0, β={rb.x:.4f}) : {rb.fun:.6f}")
    print(f"  モデル p そのまま (α=1, β=0)          : {loss(1.0, 0.0):.6f}")
    print(f"  モデル p を α だけで校正 (α={ra.x:.4f}, β=0) : {ra.fun:.6f}")
    a_s, b_s = bm.alpha, bm.beta
    print(f"  合成 (保存の α={a_s:.4f}, β={b_s:.4f})       : {loss(a_s, b_s):.6f}")
    print(f"  一様 (α=0, β=0)                       : {loss(0.0, 0.0):.6f}")

    # 市場 q の 10 区分の校正（大穴の過大評価＝favorite-longshot bias の確認）
    print("市場 q の校正表（10 区分。件数・q の平均・実績 1 着率）:")
    for row in model.calibration_table(q, al.won, None):
        print(f"  {row}")

    # ---------- 7. オッズと払戻の突き合わせ（valid のみ） ----------
    print("\n## 7. 1 着艇の確定オッズ × 100 と単勝払戻の突き合わせ（valid の突合後のレース）")
    pays = parse.read_processed(
        cfg.data_dir,
        "payouts",
        start=vp.start,
        end=vp.end,
        columns=("race_id", "bet_type", "combo", "payout_yen"),
    )
    win_pay: dict[tuple[str, int], int] = {}
    for r, bt, c, y in zip(
        pays.column("race_id").to_pylist(),
        pays.column("bet_type").to_pylist(),
        pays.column("combo").to_pylist(),
        pays.column("payout_yen").to_pylist(),
        strict=True,
    ):
        if bt == "win":
            win_pay[(r, int(c))] = int(y)
    # 返還の目印：そのレースに F・L・K の艇がいるか（results の全艇。突合で外れた欠場艇も含む）
    res = parse.read_processed(
        cfg.data_dir, "results", start=vp.start, end=vp.end, columns=("race_id", "status")
    )
    refund_status: dict[str, list[str]] = {}
    for r, s in zip(
        res.column("race_id").to_pylist(), res.column("status").to_pylist(), strict=True
    ):
        if s in ("F", "L", "K"):
            refund_status.setdefault(r, []).append(s)
    rids = al.table.column("race_id").to_pylist()
    boats = al.table.column("boat").to_pylist()
    win_rows = np.flatnonzero(al.won)
    diffs, ratios, races_w, pay_w = [], [], [], []
    no_pay = 0
    for i in win_rows:
        key = (rids[i], int(boats[i]))
        if key not in win_pay:
            no_pay += 1
            continue
        o100 = round(al.odds[i] * 100)
        diffs.append(win_pay[key] - o100)
        ratios.append(win_pay[key] / o100)
        races_w.append(rids[i])
        pay_w.append(win_pay[key])
    d = np.asarray(diffs)
    ratio = np.asarray(ratios)
    print(f"1 着艇 {len(win_rows):,d}（払戻の行なし {no_pay}）")
    print(
        "払戻 − オッズ×100 の区分 | 件数 | 払戻 < オッズ | 払戻 > オッズ | F・L・K の艇のあるレース"
    )
    classes = (
        ("一致（差 0）", d == 0),
        ("0 < |差| ≤ 10 円", (d != 0) & (np.abs(d) <= 10)),
        ("10 < |差| ≤ 100 円", (np.abs(d) > 10) & (np.abs(d) <= 100)),
        ("|差| > 100 円", np.abs(d) > 100),
    )
    for name, sel in classes:
        idx = np.flatnonzero(sel)
        with_refund = sum(1 for j in idx if races_w[j] in refund_status)
        print(
            f"  {name} | {idx.size:,d}（{idx.size / d.size:.4%}） | {int(np.sum(d[idx] < 0)):,d} | "
            f"{int(np.sum(d[idx] > 0)):,d} | {with_refund:,d}"
        )
    big = np.abs(d) > 100
    big_status: dict[str, int] = {}
    for j in np.flatnonzero(big):
        for s in refund_status.get(races_w[j], []):
            big_status[s] = big_status.get(s, 0) + 1
    print(
        f"|差| > 100 円の払戻 ÷ (オッズ×100)：最小 {ratio[big].min():.3f} / "
        f"中央値 {np.median(ratio[big]):.3f} / 最大 {ratio[big].max():.3f}、"
        f"F・L・K の艇数 {dict(sorted(big_status.items()))}"
    )
    small = (d != 0) & (np.abs(d) <= 100)
    print(
        f"0 < |差| ≤ 100 円の差（円）：最小 {int(d[small].min())} / 中央値 "
        f"{float(np.median(d[small])):.0f} / 最大 {int(d[small].max())}"
    )

    # 均等買いの理論値の分解（突合後の全艇に 100 円ずつ、返還の除外はしない近似）
    n_r = np.bincount(g)
    stake_units = float(n_r.sum())
    e1 = float(np.sum(n_r / inv)) / stake_units
    e2 = float(np.sum(al.odds[win_rows])) / stake_units
    e3 = float(np.sum(pay_w)) / 100.0 / stake_units
    print("均等買い（突合後の全艇に 100 円、返還の除外なしの近似）の回収率:")
    print(f"  市場 q が正しいと仮定した理論値 Σ_r n_r/Σ1/o ÷ Σ n_r : {e1:.4%}")
    print(f"  実際の 1 着艇の表示オッズで払った場合               : {e2:.4%}")
    print(f"  実際の単勝払戻で払った場合                          : {e3:.4%}")
    print(f"\n経過 {time.monotonic() - t0:.1f} 秒")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
