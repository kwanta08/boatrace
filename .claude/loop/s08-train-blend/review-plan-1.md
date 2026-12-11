VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1a: `q = 正規化した 1/o`（欠場艇除外、元返し `1.0`・艇数減少レース対応） | W1 | `tests/test_blend.py::test_market_probs_hand_computed`, `test_market_probs_absent_and_reduced_boats`, `test_market_probs_validation`（単体・性質） | OK |
| AC-1b: `p* ∝ p^α · q^β` レース内正規化（欠場艇 `NaN`、数値安定性） | W1 | `tests/test_blend.py::test_blend_probs_matches_formula`, `test_blend_probs_absent_and_stability`（単体・性質） | OK |
| AC-1c: 検証期間での条件付き最尤推定（同着 `1/勝者数`、既知 $(\alpha_0, \beta_0)$ 復元、市場のみ真で $\alpha \approx 0$、ベースライン以下） | W1・W3 | `tests/test_blend.py::test_fit_blend_recovers_true_weights`, `test_fit_blend_market_only_yields_near_zero_alpha`, `test_fit_blend_beats_or_equals_baselines`, `test_fit_blend_tie_and_degenerate_cases`（性質・単体） | OK |
| AC-2: 合成後・モデル単体・市場だけの対数損失比較表（標準出力・JSON、楽観バイアス明示） | W1・W3 | `tests/test_blend.py::test_compare_log_loss_hand_computed`, `tests/test_train.py::test_train_writes_model_and_json`（単体・統合） | OK |
| AC-3: α・β・メタ・比較表の JSON 保存（原子的置換・`allow_nan=False`・pickle 不使用・段階 1 `model_sha256` 照合） | W2・W3 | `tests/test_blend.py::test_save_load_blend_round_trip`, `test_load_blend_rejects_mismatched_fundamental`, `test_load_blend_rejects_missing_or_bad_json`, `test_save_blend_keeps_old_on_failure`, `test_no_pickle_in_blend_model_train`（単体） | OK |
| AC-4: `boatev train` 段階 2 統合（検証期間 `odds_win` `final` のみ読込、学習・テスト期間 `odds_win`/`payouts`/テスト期間全表不読、段階 2 データ不足・不正時は段階 1 保持・`blend.json` 未書込で終了 1） | W3 | `tests/test_train.py::test_train_writes_model_and_json`, `test_align_valid_odds`（AC 表では `test_stage2_align_valid_odds` / `test_stage2_skips_non_final_and_incomplete_odds`）, `test_stage2_data_shortage_preserves_stage1`, `test_stage2_invalid_odds_preserves_stage1`, `test_odds_and_payouts_not_read`, `test_test_period_never_opened`, `tests/test_cli.py`（統合・E2E・不変条件） | OK |
| AC-ALL: 検証ゲート全通過、実データスモーク記録、ROADMAP 更新、`report.md` 作成、`feature/boatev` へコミット＆push | 全体（第 7 節） | `ruff check .` / `ruff format --check .` / `pytest`（basetemp 分離）、`boatev train --config config.yaml` スモーク | OK |

## 指摘

（なし。BLOCKER・MAJOR ともに 0 件）

### 確認した事項の補足（実装着手を止めない確認記録）
- **仕様・数式の整合**: `docs/spec.md`「モデル」段階 2（L122-133）の $q_i$, $p^*_i$、欠場艇除外、市場勝率 $q$ との対数損失比較、pickle 不使用（L42）とすべて整合している。目的関数 $L(\alpha, \beta)$ の凸性・解析勾配、非負制約 $[0, 20]$ の根拠、定数特徴時の縮退処理、参照点比較による下界保証も妥当。
- **実在する前提の確認**: `boatev/model.py`（`P_FLOOR`, `T_MIN`, `T_MAX`, `race_groups`, `softmax_by_race`, `race_targets`, `race_log_loss`, `FundamentalModel`, `FundamentalModelError`, `load_fundamental`, `MODEL_FILE`, `META_FILE`）、`boatev/train.py`（`run_train`, `_PeriodData`, `_load_period`, `STAGE2_NOTE`, `EXIT_OK/EXIT_ERRORS/EXIT_INTERRUPTED`）、`boatev/pageparse.py`（`SCHEMAS["odds_win"]`）、`boatev/parse.py`（`read_processed` の `start`/`end`/`columns` とディレクトリ非走査）、`boatev/cli.py`（L3 docstring・`implemented`）、`tests/test_train.py`（`base`/`trained`/`recorded_run` と `place_day` の 0 行 `odds_win`、L452 `STAGE2_NOTE`、L601 `test_odds_and_payouts_not_read`）をすべて実ファイルで確認し、齟齬なし。
- **既存テスト改変の根拠**: `tests/test_train.py` の `test_train_writes_model_and_json` および `test_odds_and_payouts_not_read` の期待値変更は、spec 実装順序 11（段階 2 統合）に伴う仕様進展として plan 第 4.8 節に明示されている。また `tests/test_train.py:670`（`test_data_shortage` の `"段階 2" not in out`）や `tests/test_train.py:693`（`test_existing_model_kept_on_failure`）等の段階 1 失敗系テストとも衝突しない。
- **実装時の小留意点（手戻り防止の参考、MAJOR 未満）**:
  - AC-4 表のテスト関数名（`test_stage2_align_valid_odds` / `test_stage2_skips_non_final_and_incomplete_odds`）と W3 節の関数名（`test_align_valid_odds`）の粒度がわずかに異なるため、W3 実装時にカバー範囲を落とさず揃えるとよい。
  - `load_blend` で `verify_fundamental=True` 時に `model.load_fundamental` が `FundamentalModelError` を送出した場合の扱い（`BlendModelError` へラップするかそのまま通すか）、および `blend.json` の `temperature` 型検証（`bool` 除外：`True == 1.0` 対策）、`data.valid.excluded` のカウント単位（レース数か艇数か）と `data.valid.days`（`va.days` かオッズ突合後日数か）を docstring で明記しておくとフェーズ 9〜10 で迷わない。
  - `run_train` の段階 2 例外捕捉に `model.FundamentalModelError`（`model.load_fundamental` 失敗時）を含めておくと安全。

## 確認できなかったこと

- 実データ（`data/processed/odds_win/`, `data/processed/features/`）の Parquet 内容および `data/raw/` の状態 — 不変条件（長期取得中につき `data/raw/` 読み書き禁止、テスト期間ファイル不読）に従い `data/processed/{odds_win,features}/` のファイル名一覧（10 日分、検証期間 0 日）と `models/` 不存在のみ確認した。
- 本番規模（検証 1 年・約 5 万レース）での `fit_blend`（L-BFGS-B）の実行時間・メモリ — 未実装かつ検証期間データ未到達のため未実測（解析勾配付きの 2 変数凸最適化のため計算量は軽微と見込まれる）。
