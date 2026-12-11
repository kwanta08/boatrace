---
task: s08-train-blend
status: approved
revision: 1.1（rev 1 を review-plan-1 が APPROVE。1.1 は review-plan-1 の小留意点 3 件を W2・W3 の記述に反映した明確化で再評価なし）
spec: docs/spec.md「モデル」段階 2、「検証」（評価指標）、「前提と制約」（モデルの受け渡し）、「実装順序」11
roadmap: .claude/loop/ROADMAP.md フェーズ 8 train-blend
---

# plan: s08-train-blend — `boatev train` 段階 2（Benter 方式オッズ合成・α/β 推定・比較表・JSON 保存）

## 1. 目的

フェーズ 7（`s06-train-fundamental` / `s07-decisions`）で構築した段階 1 ファンダメンタル勝率モデル（`fundamental.txt` + `fundamental.json`）の勝率 $p$ と、単勝オッズから導出する市場勝率 $q$ を Benter 方式で対数重み付け合成し、検証期間のデータで重み $\alpha, \beta$ を条件付き最尤推定して JSON（`blend.json`）に保存し、合成後・モデル単体・市場だけの検証期間対数損失を比較表として出力する機能を `boatev train` に統合する。

spec の原文（「モデル」段階 2）:
- 「単勝オッズから市場の勝率 q を出し（控除分を除くため合計1に正規化）、モデルの勝率と対数で重み付け合成する。重み α と β は検証期間で条件付き最尤推定する。α がほぼ0なら、モデルは市場に何も付け加えていないと判断する。」
- $q_i = \frac{1/o_i}{\sum_j 1/o_j}, \qquad p^*_i = \frac{\exp(\alpha \log p_i + \beta \log q_i)}{\sum_j \exp(\alpha \log p_j + \beta \log q_j)}$
- 「欠場艇は除いて残りの艇で正規化し直す」
- 「評価は対数損失を「市場の勝率 q だけ」と比べ、q に勝てているかを第一に見る」

## 2. 受入基準と検証方法

すべてのテストは合成データ（`tmp_path` 配下）で完結し、ネットワークに出ず、リポジトリ直下の `models/`・`reports/` に一切書かない。

| ID | 受入基準 | work-item | 検証種別・テスト |
|---|---|---|---|
| AC-1a | `q = 正規化した 1/o`：欠場艇（mask=False）を除き、残りの艇の `1/o` をレース内で合計 1 に正規化する。オッズ `1.0`（元返し）および欠場等で艇数が減ったレース（1〜5 艇）を明示的に扱う | W1 | 単体・性質: `tests/test_blend.py::test_market_probs_hand_computed`, `test_market_probs_absent_and_reduced_boats`, `test_market_probs_validation` |
| AC-1b | `p* ∝ p^α · q^β` をレース内で正規化し、欠場艇（mask=False）は `NaN` として除く。極端な確率（`p=0` 等）でも `NaN`/`inf` を出さず数値安定に計算する | W1 | 単体・性質: `tests/test_blend.py::test_blend_probs_matches_formula`, `test_blend_probs_absent_and_stability` |
| AC-1c | 検証期間のレースごとに勝者（同着は目標 `1/勝者数`）に対する条件付き対数尤度を最大化する（対数損失を最小化する）$\alpha, \beta$ を推定する。既知の $(\alpha_0, \beta_0)$ から生成した合成データで真値を復元でき、市場だけが真の確率である合成データで $\alpha \approx 0$ になり、推定された損失がモデル単体・市場単体・一様を上回らない（`blend <= min(model, market, uniform)`） | W1 | 性質・単体: `tests/test_blend.py::test_fit_blend_recovers_true_weights`, `test_fit_blend_market_only_yields_near_zero_alpha`, `test_fit_blend_beats_or_equals_baselines`, `test_fit_blend_tie_and_degenerate_cases` |
| AC-2 | 合成後（blend）・モデル単体（model_only）・市場だけ（market_only）（および参考として一様・市場比差分）の検証期間対数損失を比較表として標準出力と JSON に出す。$\alpha, \beta$ を同じ検証期間で推定した後の値（楽観側に偏る）である旨を明示する | W1・W3 | 単体・統合: `tests/test_blend.py::test_compare_log_loss_hand_computed`, `tests/test_train.py::test_train_writes_model_and_json` |
| AC-3 | $\alpha, \beta$ およびメタ情報・比較表を JSON（`cfg.models_dir/blend.json`, format `boatev.blend/1`）で原子的置換・`allow_nan=False`・pickle 不使用で保存し、段階 1 の `model_sha256`（および `temperature`）を含めて組を照合できる | W2・W3 | 単体: `tests/test_blend.py::test_save_load_blend_round_trip`, `test_load_blend_rejects_mismatched_fundamental`, `test_load_blend_rejects_missing_or_bad_json`, `test_save_blend_keeps_old_on_failure`, `test_no_pickle_in_blend_model_train` |
| AC-4 | `boatev train [--config PATH]` が段階 1 学習 → 温度 T 決定 → `model.load_fundamental` による段階 1 読み戻し・検証 → 段階 2（検証期間の `odds_win` `snapshot="final"` のみ読み取り、$\alpha, \beta$ 推定・比較表出力・`blend.json` 保存）を実行する。学習期間・テスト期間の `odds_win`、`payouts`、およびテスト期間の全ファイルは一切開かない。段階 2 のデータ不足時（検証期間の `odds_win` が 0 レースなど）は段階 1 の成果物を壊さず、`blend.json` を書かずに（既存ファイルも保持して）その旨を明示し終了 1 を返す | W3 | 統合・E2E・不変条件: `tests/test_train.py::test_train_writes_model_and_json`, `test_stage2_align_valid_odds`, `test_stage2_skips_non_final_and_incomplete_odds`, `test_stage2_data_shortage_preserves_stage1`, `test_stage2_invalid_odds_preserves_stage1`, `test_odds_and_payouts_not_read`, `test_test_period_never_opened`, `tests/test_cli.py` |
| AC-ALL | 検証ゲート（`ruff check .` / `ruff format --check .` / `pytest` with basetemp）全通過、実データスモーク実行結果の記録（検証期間 0 日のためデータ不足で未実施）、ROADMAP 更新、`report.md` 作成、`feature/boatev` へコミット＆push | 全体 | 本体による検証ゲート再実行・実データスモーク・コード評価 APPROVE |

## 3. 前提（偵察で確かめた事実）

- [`boatev/model.py`](boatev/model.py):
  - `P_FLOOR = 1e-15`、`T_MIN = 0.05`、`T_MAX = 20.0`、`_BOUND_RTOL = 1e-3`、`_SUM_TOL = 1e-9`。
  - 公開関数: `race_groups`, `softmax_by_race`, `race_targets`, `race_log_loss`, `fit_temperature`, `calibration_table`, `FundamentalModel`（`scores(table)`, `win_probs(table, mask=None)`, `temperature`, `meta`）, `FundamentalModelError`, `save_fundamental`, `load_fundamental`。
  - ヘルパー `_atomic_write(path, data)`, `_reject_constant(name)` が `model.py` に実装済み。
- [`boatev/train.py`](boatev/train.py):
  - `run_train(cfg, *, periods=split.DEFAULT_PERIODS) -> int` が現在段階 1 実行後に `STAGE2_NOTE = "段階 2（α・β）は未実装（フェーズ 8）"` を出力して `EXIT_OK (0)` を返す。
  - `_PeriodData` は `period`, `days`, `table`, `won`, `groups`, `excluded` を保持し、`_load_period` は `label_rows` の `mask` でフィルタ済みの対象艇のみ（`canceled` / `no_results` / `no_result_row` / `absent` (`status="K"`) / `no_winner` 除外済み）を返す。
- [`boatev/pageparse.py`](boatev/pageparse.py):
  - `SCHEMAS["odds_win"]`: `race_id` (string), `boat` (int32), `snapshot` (string; 現状 `"final"`), `odds` (float64), `fetched_at` (timestamp ms +09:00)。
  - `parse.read_processed(data_dir, "odds_win", start=..., end=..., columns=...)` で期間・列を絞って読める（両端日付ありならディレクトリ走査せず日付パスのみ開く）。
- [`boatev/cli.py`](boatev/cli.py):
  - `boatev train [--config PATH]` は既に `cli.py` に登録済み（`implemented` に含まれる）。docstring 3 行目に `train（段階 1）` とある。
- [`tests/test_train.py`](tests/test_train.py):
  - 既存の `base` / `trained` / `recorded_run` フィクスチャは `place_day` を用いており、`place_day` は `odds_win` を **0 行** で書いている（`tests/test_features.py:794`）。
  - 既存の `test_train_writes_model_and_json`（452 行目）は `"段階 2（α・β）は未実装（フェーズ 8）"` を assert している。
  - 既存の `test_odds_and_payouts_not_read`（601 行目）は `"odds_win" not in tables` を assert している。
- 実データ: `data/processed/odds_win/` および `data/processed/features/` は 10 日分のみで検証期間（`2024-07-01〜2025-06-30`）は 0 日、`models/` は未作成。

## 4. 仮決めした解釈と設計根拠

1. **モジュール分割（`boatev/blend.py` 新設、`boatev/model.py` 不変）**:
   - `model.py` は既に 571 行あり段階 1 として完結しているため、段階 2 の計算・推定・保存・読み戻しは専用モジュール `boatev/blend.py` に置く。
   - `blend.py` は `boatev.model` の公開 API（`P_FLOOR`, `race_groups`, `race_targets`, `race_log_loss`, `load_fundamental`, `FundamentalModel`, `FundamentalModelError`, `META_FILE`, `MODEL_FILE`）のみを使う。内部の小さな共通処理（`_atomic_write` 等）は `blend.py` 内に簡潔に持つか `model` の挙動と揃える（`model.py` 自体は変更しない）。
   - 外れた場合: 呼び出し側を修正するだけ。

2. **`market_probs`（市場勝率 $q$）の計算と境界値**:
   - 入力: `odds`（1 次元 float64 配列）、`groups`（レース番号）、`mask`（対象艇 True / 欠場等 False。None なら全行 True）。
   - 検証: 対象艇（`mask == True`）の `odds` はすべて有限値かつ `>= 1.0` であること（違反は `ValueError`。`parse_pages.py` でも 1.0 未満は弾いている）。
   - `odds == 1.0`（元返し）: `1 / 1.0 = 1.0` として正常に扱う（1 艇のみなら $q=1.0$、他艇もオッズがあれば $1/o_i$ の比で正規化される）。
   - 欠場艇・対象外艇（`mask == False`）: 出力は `np.nan` とし、その行の `odds` 値は見ない（NaN や None を float 配列にしたものを許容）。
   - 艇数が減ったレース（1〜5 艇）: 残った対象艇だけで $w_i = 1 / o_i$、$q_i = w_i / \sum_{j \in \text{race}, \text{mask}} w_j$ とする。したがって対象艇の和は常に `1.0` になる。対象艇の無いレースは全行 `NaN`。

3. **`blend_probs`（対数重み付け合成 $p^*$）と数値安定性**:
   - 式: $z_i = \alpha \log(\max(p_i, \mathrm{P\_FLOOR})) + \beta \log(\max(q_i, \mathrm{P\_FLOOR}))$、$p^*_i = \frac{\exp(z_i - \max_j z_j)}{\sum_j \exp(z_j - \max_j z_j)}$（ただし `mask` 内の対象艇のみ、対象外は `np.nan`）。
   - $\mathrm{P\_FLOOR} = \mathrm{model.P\_FLOOR} = 10^{-15}$ で下を切る理由: `model.softmax_by_race` はスコア差が大きいとき極小確率が `0.0` にアンダーフローする場合があり（`tests/test_model.py:70`）、`alpha = 0` のときに `0 * log(0) = 0 * (-inf) = NaN` になるのを防ぐ。
   - 入力検証: `mask` 内の `p`, `q` は有限値かつ `[0, 1]` に含まれること、`alpha`, `beta` は有限値であること（違反は `ValueError`）。

4. **$\alpha, \beta$ の推定（`fit_blend`）**:
   - **目的関数（条件付き負の対数尤度 = レース単位平均交差エントロピー）**:
     $$L(\alpha, \beta) = \frac{1}{G} \sum_{r=1}^{G} \left( \log \sum_{i \in r} \exp(\alpha u_{r,i} + \beta v_{r,i}) - \sum_{i \in r} y_{r,i} (\alpha u_{r,i} + \beta v_{r,i}) \right)$$
     ここで $u_{r,i} = \log(\max(p_{r,i}, \mathrm{P\_FLOOR}))$、$v_{r,i} = \log(\max(q_{r,i}, \mathrm{P\_FLOOR}))$、$y_{r,i} = \text{勝ち} / \text{勝者数}$（同着は両艇 $0.5$、`model.race_targets` と同じ流儀）。
     $L(\alpha, \beta)$ は $(\alpha, \beta)$ について凸関数であり、解析的勾配は
     $$\frac{\partial L}{\partial \alpha} = \frac{1}{G} \sum_{r, i \in r} (p^*_{r,i} - y_{r,i}) u_{r,i}, \qquad \frac{\partial L}{\partial \beta} = \frac{1}{G} \sum_{r, i \in r} (p^*_{r,i} - y_{r,i}) v_{r,i}$$
     と厳密に書ける（各レース内で最大値シフト $\max_{i \in r} z_{r,i}$ を行ってオーバーフローを防止）。
   - **最適化手法**: `scipy.optimize.minimize(..., method="L-BFGS-B", jac=True, bounds=[(ALPHA_MIN, ALPHA_MAX), (BETA_MIN, BETA_MAX)], options={"ftol": 1e-12, "gtol": 1e-10})`。
   - **境界と初期値**:
     - `ALPHA_MIN = 0.0`, `ALPHA_MAX = 20.0`
     - `BETA_MIN = 0.0`, `BETA_MAX = 20.0`
     - `INIT_PARAMS = (0.5, 0.5)`（$(1, 0)$ と $(0, 1)$ の中点である内点）
     - 根拠:
       - 下限 `0.0`: モデルの勝率 $p$ と市場の勝率 $q$ は強く相関する（多重共線性）ため、負の重みを許すと市場確率の反転（$-|\alpha| \log p$ 等）による過適合を招きやすい。非負制約 $\alpha \ge 0, \beta \ge 0$ により、モデルが市場に何も付け加えていない場合に $\alpha \approx 0$ となる（spec の「$\alpha$ がほぼ 0 なら…」とも整合）。
       - 上限 `20.0`: 段階 1 の温度探索上限 $1 / T_{\min} = 20.0$ と同じスケール。完全分離データでの発散を防ぎつつ、現実的な値（$\alpha + \beta \approx 1$ 前後）を拘束しない。
   - **参照点との比較・縮退ケースの扱い**:
     - 参照点 `(0.0, 1.0)`（市場のみ）、`(1.0, 0.0)`（モデルのみ）、`(0.0, 0.0)`（一様）のうち指定境界に入るものも評価し、L-BFGS-B の解と目的関数値が最小のものを採用する。これにより探索の数値誤差で市場単体・モデル単体より悪化することを防ぐ。
     - レース内の `u`（$\log p$）の差が全レースで 0（定数・1 艇のみ）のときは $\alpha = \text{clip}(0.0, \text{alpha\_bounds})$ に固定し $\beta$ のみ 1 次元探索（`v` も定数なら $\beta = \text{clip}(0.0, \text{beta\_bounds})$）。逆に `v`（$\log q$）が定数のときも対称に扱う。
   - **境界・ほぼ 0 フラグ**:
     - `ALPHA_NEAR_ZERO = 0.05`（$\alpha < 0.05$ のとき `alpha_near_zero = True` とし、spec どおり「$\alpha$ がほぼ 0：モデルは市場に何も付け加えていない可能性」と表示する）。
     - `at_upper_bound`: $\alpha$ または $\beta$ が上限から相対 $10^{-3}$ 以内（`abs(val - hi) <= 1e-3 * hi`）なら `True` として警告を出す（下限 `0.0` への張り付きは「市場のみ / モデルのみ」の正常な解であるため警告フラグには含めない）。

5. **比較表と楽観バイアスの明示（`compare_log_loss`）**:
   - 算出項目（すべて検証期間の対象レースについて `model.race_log_loss` でレース単位の平均自然対数損失を算出）:
     - `blend`: `p*`（推定 $\alpha, \beta$）
     - `model_only`: `p`（モデル単体、温度 $T$ 適用済み）
     - `market_only`: `q`（市場勝率単体）
     - `uniform`: 各レース対象艇数 $n_r$ の一様分布 $1/n_r$
     - `blend_minus_market`: `blend - market_only`（負なら市場に勝っている）
     - `model_minus_market`: `model_only - market_only`
   - 標準出力と JSON（`blend.json` の `valid.optimistic_bias_note`）に、「$\alpha, \beta$（および温度 $T$）を同じ検証期間で推定した後の値であるため、楽観側に偏る（真の汎化性能の判定はテスト期間で行う）」旨を明記する。

6. **JSON 保存形式と `model_sha256` 照合（`blend.json`）**:
   - ファイル名: `cfg.models_dir / "blend.json"`（`BLEND_FILE = "blend.json"`, `BLEND_FORMAT = "boatev.blend/1"`）。
   - 主なキー:
     - `"format"`: `"boatev.blend/1"`
     - `"fundamental_file"`: `"fundamental.txt"`
     - `"fundamental_meta_file"`: `"fundamental.json"`
     - `"model_sha256"`: 段階 1 の `fundamental.json["model_sha256"]`
     - `"temperature"`: 段階 1 の `fundamental.temperature`
     - `"alpha"`, `"beta"`, `"alpha_near_zero"`, `"alpha_near_zero_threshold"`, `"at_upper_bound"`
     - `"bounds"`: `{"alpha": [alpha_min, alpha_max], "beta": [beta_min, beta_max]}`
     - `"init"`: `[init_alpha, init_beta]`
     - `"method"`: `"L-BFGS-B"`
     - `"snapshot"`: `"final"`
     - `"periods"`: `{"valid": [start, end]}`
     - `"data"`: `{"valid": {"days": ..., "races": ..., "rows": ..., "excluded": {...}}}`
     - `"valid"`: `{"tuned_on_valid": ["temperature", "alpha", "beta"], "optimistic_bias_note": ..., "comparison": {...}, "races": ..., "rows": ...}`
     - `"created_at"`: ISO 8601（タイムゾーン付き秒精度）
   - 原子的書き込み（`.` 始まり一時ファイル + `fsync` + `os.replace`）、`allow_nan=False`、`ensure_ascii=False`、UTF-8、LF。
   - 読み戻し `load_blend(models_dir, *, fundamental=None, verify_fundamental=True) -> BlendModel`:
     - JSON 構造・型・`format`・`alpha`/`beta`（有限かつ非負）・`model_sha256`（空でない hex 文字列等）を検証し、不正なら `BlendModelError`。
     - `verify_fundamental=True`（既定）のとき、引数の `fundamental` または `model.load_fundamental(models_dir)` を取得し、`meta["model_sha256"]` が `blend.json` の `model_sha256` と一致するか（および `temperature` が JSON にあれば `fundamental.temperature` と一致するか）を検証する。不一致は `BlendModelError`。
     - `BlendModel.predict_probs(p, q, groups, mask=None)`（あるいは `blend_probs(p, q, groups, self.alpha, self.beta, mask)`）を提供し、フェーズ 9（`betting`）がそのまま使える形にする。

7. **検証期間 `odds_win` の読み込みと欠損・欠場・スナップショットの扱い（`boatev/train.py`）**:
   - 段階 1 完了後、`model.load_fundamental(cfg.models_dir)` で保存済み段階 1 モデルを読み戻し・検証する（s06 申し送りどおり）。
   - 検証期間（`valid_p`）のみに対し `parse.read_processed(cfg.data_dir, "odds_win", start=valid_p.start, end=valid_p.end, columns=ODDS_READ_COLUMNS)` を呼ぶ（`ODDS_READ_COLUMNS = ("race_id", "boat", "snapshot", "odds")`）。学習期間・テスト期間の `odds_win` は読まない。
   - `align_valid_odds(va: _PeriodData, odds_table: pa.Table, *, snapshot: str = "final") -> AlignedBlendData`:
     - `odds_table` から `snapshot == "final"` の行のみを抽出する（将来 `T-5` 等が混在しても安全）。
     - `(race_id, boat)` が重複していれば `TrainDataError`。
     - 検証期間の対象艇（`va.table`、すなわち既に `canceled` / `no_results` / `no_result_row` / `status="K"` 欠場 / `no_winner` を除外済みの艇）に対してレース単位で突合する:
       - レースに `final` オッズ行が 1 行も無い → レースごと除外（除外理由 `"no_odds"`）。
       - レースに `final` オッズ行があるが、対象艇（非欠場・結果ありの艇）の一部が欠けている → 残存艇だけで正規化するとオッズ割合が歪むためレースごと除外（除外理由 `"incomplete_odds"`）。
       - 対象艇に `odds` が `None`・非有限・`1.0` 未満のものがある → `TrainDataError`（`pageparse` の契約違反・データ破損）。
       - 欠場艇（`va` から既に除外済みの艇）の行が `odds_win` に余分に残っていた場合は無視し、対象艇のオッズのみを使う（`pagecheck` (d) で記録されている既知状況に対応）。
   - 突合後の対象レース数 `aligned.races == 0` の場合は「データ不足」とする。

8. **`boatev train` の流れと終了コードの意味（段階 1 成功・段階 2 データ不足時）**:
   - 全体の流れ:
     1. 段階 1（鮮度確認・`train`/`valid` の `features`/`results`/`races` 読み込み → `NUM_BOOST_ROUND=500` 学習 → 温度 $T$ 決定 → `fundamental.txt`・`fundamental.json` 保存）。段階 1 が失敗・データ不足なら従来どおり何も書かず終了 `1`。
     2. 段階 2（`model.load_fundamental(cfg.models_dir)` → 検証期間の `odds_win` 読み込み → `align_valid_odds` → `fit_blend` → 比較表出力 → `blend.json` 保存）。
   - **終了コード仕様**:
     - `0` (`EXIT_OK`): 段階 1・段階 2 ともに成功し、`fundamental.txt`・`fundamental.json`・`blend.json` が揃って保存された。
     - `1` (`EXIT_ERRORS`): エラーまたはデータ不足。**段階 2 がデータ不足（`aligned.races == 0`）または段階 2 固有のデータ/I/O エラーで失敗した場合、段階 1 の成果物（`fundamental.txt`・`fundamental.json`）は既に保存済みなので削除せずそのまま保持し、`blend.json` は書かず（既存の `blend.json` も残す）、「段階 1 は保存済みだが、段階 2 は検証期間のオッズ不足（またはエラー）のため未実施」と明示して終了 `1` を返す**。
     - `2` (`EXIT_USAGE`): CLI 引数・設定ファイルエラー。
     - `130` (`EXIT_INTERRUPTED`): Ctrl-C 中断。
   - **既存テストの意図的な更新（`tests/test_train.py`）**:
     - `base` / `trained` フィクスチャには検証期間の `odds_win`（`snapshot="final"`、合成確率にノイズを加えた妥当なオッズ）を含めるよう拡張し、`test_train_writes_model_and_json` は古い `STAGE2_NOTE` アサーションの代わりに `blend.json` の内容・比較表・`model_sha256` 照合・標準出力を検証する。
     - `test_odds_and_payouts_not_read` は、フェーズ 8 に合わせて「`payouts` は一度も読まれない」「`odds_win` は検証期間の日のみ読まれ、学習期間・テスト期間の `odds_win` は一度も読まれない」アサーションへ更新する。
     - `STAGE2_NOTE` 定数は削除する。

## 5. 制約・不変条件

- spec・CLAUDE.md・ブリーフ: `pathlib` 使用、テストはネットワークに出ない、pickle/joblib 不使用、テスト期間のファイルを開かない・学習評価しない、`odds_win` は検証期間（`snapshot="final"`）のみ読む、取得コマンド不実行、`data/raw/` 読み書き禁止、長期 `parse`/`pageparse`/`features` 不実行、フェーズ 9 に進まない、main マージ禁止。
- 新しい外部依存は追加しない（既存の `numpy`, `scipy`, `pyarrow`, `lightgbm` のみ使用）。
- `boatev/model.py`, `boatev/features.py`, `boatev/parse.py`, `boatev/pageparse.py` は変更しない。

## 6. work-item

### W1: オッズ合成の計算・条件付き最尤推定・比較表（`boatev/blend.py` 前半、`tests/test_blend.py` 前半）— AC-1a・AC-1b・AC-1c・AC-2
- `boatev/blend.py`（新規）前半に以下を実装:
  - 定数: `ALPHA_MIN = 0.0`, `ALPHA_MAX = 20.0`, `BETA_MIN = 0.0`, `BETA_MAX = 20.0`, `INIT_PARAMS = (0.5, 0.5)`, `ALPHA_NEAR_ZERO = 0.05`
  - `market_probs(odds, groups, mask=None) -> np.ndarray`: `1/o` のレース内正規化（欠場 `mask=False` は `NaN`、対象艇の `odds` は有限 `>= 1.0`、元返し `1.0`・艇数減少レース対応）
  - `blend_probs(p, q, groups, alpha, beta, mask=None) -> np.ndarray`: $p^*_i \propto p_i^\alpha q_i^\beta$ のレース内対数最大値シフト softmax（`P_FLOOR = model.P_FLOOR` で下限クリップ、欠場 `mask=False` は `NaN`）
  - `BlendFitResult` dataclass（`alpha`, `beta`, `alpha_near_zero`, `at_upper_bound`, `loss`, `nit`, `success`）
  - `fit_blend(p, q, y, groups, mask=None, *, alpha_bounds=..., beta_bounds=..., init=...) -> BlendFitResult`: 解析勾配付き L-BFGS-B でレース単位負の対数尤度を最小化。縮退（定数特徴）と参照点比較を内包
  - `compare_log_loss(p, q, p_blend, y, groups, mask=None) -> dict[str, float]`: `blend`, `model_only`, `market_only`, `uniform`, `blend_minus_market`, `model_minus_market` を返す
- テスト `tests/test_blend.py`:
  - `test_market_probs_hand_computed`, `test_market_probs_absent_and_reduced_boats`, `test_market_probs_validation`
  - `test_blend_probs_matches_formula`, `test_blend_probs_absent_and_stability`
  - `test_fit_blend_recovers_true_weights`, `test_fit_blend_market_only_yields_near_zero_alpha`, `test_fit_blend_beats_or_equals_baselines`, `test_fit_blend_tie_and_degenerate_cases`
  - `test_compare_log_loss_hand_computed`
- 壊しうる既存挙動: なし（新規ファイル）。

### W2: `blend.json` 保存・読み戻し・`model_sha256` 照合（`boatev/blend.py` 後半、`tests/test_blend.py` 後半）— AC-3
- `boatev/blend.py` 後半に以下を実装:
  - 定数: `BLEND_FORMAT = "boatev.blend/1"`, `BLEND_FILE = "blend.json"`
  - `BlendModelError(Exception)`
  - `BlendModel` dataclass / クラス（`alpha: float`, `beta: float`, `meta: dict[str, Any]`、メソッド `predict_probs(p, q, groups, mask=None) -> np.ndarray`）
  - `save_blend(models_dir: Path, alpha: float, beta: float, model_sha256: str, meta: Mapping[str, Any]) -> Path`: 入力検証、`format`, `fundamental_file`, `fundamental_meta_file`, `model_sha256`, `alpha`, `beta` を設定し `allow_nan=False`, `ensure_ascii=False`, UTF-8 LF で原子的書き込み（`.` 始まり一時ファイル + `fsync` + `os.replace`）
  - `load_blend(models_dir: Path, *, fundamental: model.FundamentalModel | None = None, verify_fundamental: bool = True) -> BlendModel`: JSON 構文・NaN/inf 拒否・`format`・`alpha`/`beta`（非負有限、`bool` 除外）・`temperature`（`bool` 除外、正の有限値）・`model_sha256` 検証、`verify_fundamental=True` 時は `model.load_fundamental` の `FundamentalModelError` も `BlendModelError` として送出し、段階 1 の `model_sha256`（および `temperature` 一致）を照合し不一致は `BlendModelError`
- テスト `tests/test_blend.py` に追加:
  - `test_save_load_blend_round_trip`
  - `test_load_blend_rejects_mismatched_fundamental`
  - `test_load_blend_rejects_missing_or_bad_json`
  - `test_save_blend_keeps_old_on_failure`
  - `test_no_pickle_in_blend_model_train`
- 壊しうる既存挙動: なし（新規ファイルの追加）。

### W3: `boatev train` への段階 2 統合とテスト（`boatev/train.py`, `boatev/cli.py`, `tests/test_train.py`）— AC-1c・AC-2・AC-3・AC-4
- `boatev/train.py`:
  - `ODDS_READ_COLUMNS = ("race_id", "boat", "snapshot", "odds")`、`BLEND_EXCLUDE_REASONS = ("no_odds", "incomplete_odds")`
  - `AlignedBlendData` dataclass と `align_valid_odds(va: _PeriodData, odds_table: pa.Table, *, snapshot: str = "final") -> AlignedBlendData`（純粋関数）
  - `_print_blend_comparison(comparison: Mapping[str, float], res: blend.BlendFitResult) -> None`
  - `_train_and_save_blend(cfg: Config, va: _PeriodData, valid_p: split.Period, t0: float) -> bool`: `model.load_fundamental(cfg.models_dir)` で段階 1 読み込み → 検証期間のみ `parse.read_processed(..., "odds_win", start=valid_p.start, end=valid_p.end, columns=ODDS_READ_COLUMNS)` → `align_valid_odds` → 0 レースなら段階 1 保持・`blend.json` 不書込で警告出力し `False` 返却 → `fm.win_probs`・`blend.market_probs`・`blend.fit_blend`・`blend.compare_log_loss` → 比較表と楽観バイアス注意書き・`alpha_near_zero` / `at_upper_bound` 表示 → `blend.save_blend` → `True`
  - `run_train`: 段階 1 成功後に `_train_and_save_blend` を呼び、`False`（段階 2 データ不足）または段階 2 固有エラー（`BlendModelError`, `model.FundamentalModelError`, `TrainDataError`, `OSError`, `pa.ArrowException`）なら段階 1 保存済みのまま終了 1。`data.valid.excluded` は段階 1 と同じく除外艇数とし、`data.valid.days` は `va.days` として docstring に明記する。`STAGE2_NOTE` は削除。`from boatev import blend` のモジュール属性経由で呼ぶ
- `boatev/cli.py`:
  - docstring の `train（段階 1）` を `train` に更新
- `tests/test_train.py`:
  - `signal_day` / `make_world` / `place_day` と協調して検証期間の `odds_win`（`snapshot="final"`）を書き出すヘルパーを追加（学習期間は `odds_win` 0 行のまま）
  - `test_train_writes_model_and_json` を段階 1 + 段階 2（`blend.json` 検証、比較表、`alpha`・`beta`、`model_sha256` 一致、楽観バイアス注意文言）に更新
  - `test_odds_and_payouts_not_read` を「`payouts` 不読、学習・テスト期間の `odds_win` 不読、検証期間の `odds_win` のみ読込」に更新
  - 新規テスト追加:
    - `test_stage2_align_valid_odds`（正常突合、欠場艇の余分なオッズ無視、重複・不正オッズで `TrainDataError`）
    - `test_stage2_skips_non_final_and_incomplete_odds`（`final` のみ抽出、未揃いレース `incomplete_odds` 除外、オッズなし `no_odds` 除外）
    - `test_stage2_data_shortage_preserves_stage1`（検証期間の `odds_win` 0 行または不完全レースのみ → 終了 1、`fundamental.txt` / `fundamental.json` は正常読込可のまま、`blend.json` 未作成・既存 `blend.json` 保持）
    - `test_stage2_invalid_odds_preserves_stage1`（検証期間対象艇のオッズ `< 1.0` 等 → 終了 1、段階 1 保持・`blend.json` 未作成）
- 壊しうる既存挙動: `boatev train` の段階 1 挙動と終了コード、`test_cli.py`。

## 7. 本体が行う実データスモークと最終処理（W3 の後）

1. 全体差分評価（`code-reviewer`, `gemini-4-neon-xhigh`, `--mode plan`）。
2. 実データスモークを 1 回だけ実行: `.venv/Scripts/python.exe -m boatev train --config config.yaml`
   - 検証期間の features が 0 日のため「データ不足」で終了 1、`models/` が作られないことを確認し、「データ不足で未実施」として記録する（期間をずらさない）。
3. `.claude/loop/ROADMAP.md` 更新（フェーズ 8 完了・実データ推定未実施の記録・フェーズ 9 への申し送り）。
4. `.claude/loop/s08-train-blend/report.md` 作成（「プロンプト / 変更 / 検証」の 3 部構成）、`state.md` を `phase: done` に更新。
5. 最終検証ゲート（`ruff check .`、`ruff format --check .`、`pytest`）実行後、`feature/boatev` にコミット＆push、作業ツリークリーンを確認。

## 8. やらないこと

- フェーズ 9（`betting`：EV 閾値、ケリー基準、日次損切り、月 1 万円上限）の実装。
- `boatev/model.py`・`boatev/features.py`・`boatev/parse.py`・`boatev/pageparse.py` の変更。
- 取得コマンドの実行、`data/raw/` の読み書き、長期分の `parse` / `pageparse` / `features` の実行。
- テスト期間（2025-07-01〜2026-06-30）のデータ読み込み・学習・評価。
- `T-5` スナップショットの段階 2 推定（spec どおり過去オッズは確定 `final` で推定し、`T-5` はフェーズ 11 `today` で扱う）。
- `pickle` / `joblib` の使用、`main` へのマージ。
