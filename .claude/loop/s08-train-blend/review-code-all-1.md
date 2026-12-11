VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-1a（`q = 正規化した 1/o`、欠場艇除外、元返し `1.0`・艇数減少レース対応） | `boatev/blend.py:100-125`（`market_probs`） | `tests/test_blend.py::test_market_probs_hand_computed`（L56-68）, `test_market_probs_absent_and_reduced_boats`（L71-136）, `test_market_probs_validation`（L139-160） | 満たす |
| AC-1b（`p* ∝ p^α · q^β` のレース内正規化、欠場艇 `NaN`、`p=0` 等の数値安定性） | `boatev/blend.py:128-169`（`blend_probs`、`model.P_FLOOR` 下限クリップ + レース内最大値シフト softmax） | `tests/test_blend.py::test_blend_probs_matches_formula`（L166-187）, `test_blend_probs_absent_and_stability`（L190-222） | 満たす |
| AC-1c（検証期間レースごとの条件付き最尤推定、同着 `1/勝者数`、真値復元・市場のみ `α ≈ 0`・ベースライン以下） | `boatev/blend.py:172-357`（`BlendFitResult`, `fit_blend`：解析勾配付き L-BFGS-B、参照点 `(0,1)`・`(1,0)`・`(0,0)` 比較、定数縮退の 1D/0D 分岐）、`boatev/train.py:528-533` | `tests/test_blend.py::test_fit_blend_recovers_true_weights`（L228-241）, `test_fit_blend_market_only_yields_near_zero_alpha`（L244-254）, `test_fit_blend_beats_or_equals_baselines`（L257-278）, `test_fit_blend_tie_and_degenerate_cases`（L281-328）、`tests/test_train.py::test_train_writes_model_and_json`（L659-663, L687-703） | 満たす |
| AC-2（合成後・モデル単体・市場だけ・一様・市場比差分の対数損失比較表を標準出力と JSON に出力、楽観バイアス明示） | `boatev/blend.py:360-403`（`compare_log_loss`）、`boatev/train.py:78-81`（`OPTIMISTIC_BIAS_NOTE`）, `boatev/train.py:478-496`（`_print_blend_comparison`）, `boatev/train.py:533-568`（`blend_meta["valid"]`） | `tests/test_blend.py::test_compare_log_loss_hand_computed`（L334-374）、`tests/test_train.py::test_train_writes_model_and_json`（L680-683, L698-712） | 満たす |
| AC-3（`blend.json` の原子的置換・`allow_nan=False`・pickle 不使用、`format="boatev.blend/1"`、`model_sha256` と `temperature` の組照合） | `boatev/blend.py:408-620`（`BLEND_FORMAT`, `BLEND_FILE`, `BlendModelError`, `BlendModel`, `_atomic_write`, `save_blend`, `load_blend`）、`boatev/train.py:506`, `boatev/train.py:537-575` | `tests/test_blend.py::test_save_load_blend_round_trip`（L451-516）, `test_load_blend_rejects_mismatched_fundamental`（L519-566）, `test_load_blend_rejects_missing_or_bad_json`（L569-644）, `test_save_blend_keeps_old_on_failure`（L647-699）, `test_no_pickle_in_blend_model_train`（L702-708）、`tests/test_train.py::test_train_writes_model_and_json`（L650-688） | 満たす |
| AC-4（`boatev train` 段階 1 → `model.load_fundamental` 読み戻し・検証 → 段階 2 統合、検証期間 `odds_win` `final` のみ読込、学習/テスト `odds_win`・`payouts`・テスト期間全ファイル不読、段階 2 データ不足/エラー時は段階 1 保持・`blend.json` 不書込で終了 1） | `boatev/train.py:71-81`, `boatev/train.py:365-475`（`AlignedBlendData`, `align_valid_odds`）, `boatev/train.py:499-578`（`_train_and_save_blend`）, `boatev/train.py:581-642`（`run_train`）、`boatev/cli.py:3`（CLI 配線は L186-190, L234-235, L339-348, L402, L418-419） | `tests/test_train.py::test_stage2_align_valid_odds`（L350-396）, `test_stage2_skips_non_final_and_incomplete_odds`（L399-439）, `test_train_writes_model_and_json`（L581-712）, `test_repo_models_dir_untouched`（L807-816）, `test_test_period_never_opened`（L859-870）, `test_odds_and_payouts_not_read`（L873-889）, `test_stage2_data_shortage_preserves_stage1`（L1004-1029）, `test_stage2_invalid_odds_preserves_stage1`（L1032-1062）, `test_cli_train`, `test_cli_train_runs_on_empty_data_dir`, `tests/test_cli.py` | 満たす |

## 指摘
なし。

### 全体結合・不変条件・範囲の確認まとめ
- **W1〜W3 の結合整合**:
  - `boatev/blend.py` は `boatev.model` の公開シンボル（`P_FLOOR`, `MODEL_FILE`, `META_FILE`, `race_log_loss`, `load_fundamental`, `FundamentalModel`, `FundamentalModelError`）のみを参照し、`boatev/model.py` の内部実装に依存しない。
  - `boatev/train.py` の `_train_and_save_blend`（L499-578）は `model.load_fundamental(cfg.models_dir)` で段階 1 保存物を読み戻して検証したうえで、`align_valid_odds` でレース単位の突合済み `AlignedBlendData` を作り、`fm.win_probs(aligned.table)`・`blend.market_probs(aligned.odds, aligned.groups)`・`model.race_targets(aligned.won, aligned.groups, None)`・`blend.fit_blend`・`blend.blend_probs`・`blend.compare_log_loss`・`blend.save_blend` へ一貫した行順・`groups` で渡している（`align_valid_odds` はレース単位でしか落とさないため、`fm.win_probs(aligned.table)` のレース内 `race_groups` と `aligned.groups`、および残存レースの勝者存在条件が常に整合する）。
  - 段階 1 保存後の段階 2 失敗（データ不足または `OSError` / `ArrowException` / `FundamentalModelError` / `BlendModelError` / `TrainDataError` / `ValueError`）では段階 1 の `fundamental.txt`・`fundamental.json` を保持したまま `blend.json` を書かず（既存ファイルも保持して）終了 1 を返す。万一古い `blend.json` が残っても、次回 `blend.load_blend` が `model_sha256`（および `temperature`）不一致で `BlendModelError` として拒否するため不整合な組が静かに使われることはない。
- **不変条件と既存テスト変更の妥当性**:
  - `parse.read_processed(cfg.data_dir, "odds_win", start=valid_p.start, end=valid_p.end, columns=ODDS_READ_COLUMNS)` は両端日付指定（`boatev/parse.py:404-407`）のため検証期間の日付パスのみを開き、学習期間・テスト期間の `odds_win`・全期間の `payouts`・テスト期間の全ファイルは一切開かない。
  - `tests/test_train.py` の既存テスト更新（`base` への検証期間オッズ追加、`test_train_writes_model_and_json` での `STAGE2_NOTE` アサーション置換と段階 2 検証追加、`recorded_run` / `test_odds_and_payouts_not_read` の検証期間 `odds_win` のみ許可・学習期間 `odds_win` と全期間 `payouts` 破損配置への強化）はいずれも `plan.md` 4 節 8・6 節 W3・AC-4 の仕様変更に沿うもので、検査の弱体化・削除・skip は無い。
  - `boatev/blend.py`・`boatev/train.py`・`boatev/cli.py`・`tests/test_blend.py`・`tests/test_train.py` のいずれにも `pickle` / `joblib`・ネットワークアクセス・`data/raw/` 読み書き・Python 3.14 非推奨 API・秘密情報は含まれない。
- **範囲外変更の有無と既存文書の整合**:
  - `git diff --stat b6d7e46 73fc79a9411c117b42d02e24b45e70afa06f08a5` のコード・テスト差分は `boatev/blend.py`, `boatev/cli.py`（L3 docstring のみ）, `boatev/train.py`, `tests/test_blend.py`, `tests/test_train.py` の 5 ファイルのみ。`STAGE2_NOTE` や「train（段階 1）」等の古い記述が他ファイルに残っていないことも `git grep` で確認した。

## チェックリスト
- 不変対象ファイル（`boatev/model.py`, `boatev/features.py`, `boatev/parse.py`, `boatev/pageparse.py`, `tests/test_features.py`）が未変更であること — 確かめた（`git diff --stat b6d7e46 73fc79a9411c117b42d02e24b45e70afa06f08a5` で対象 5 ファイルは一切含まれない）
- 変更・新設ファイルが `boatev/blend.py`, `boatev/train.py`, `boatev/cli.py`, `tests/test_blend.py`, `tests/test_train.py` の範囲に収まること — 確かめた（`git diff --stat` および作業ツリーとスナップショット `73fc79a9411c117b42d02e24b45e70afa06f08a5` のハッシュ一致を確認）

## 既存
- なし

## 確認できなかったこと
- `ruff check .`・`ruff format --check .`・`pytest` の本プロセス内での再実行 — `--mode plan`（読み取り専用評価）のためコマンド再実行は省略し、`C:/Users/81901/AppData/Local/Temp/boatev-s08-roles/all-brief.md` の検証ゲート結果（`ruff check` exit 0、`ruff format --check` 161 files formatted、`pytest` 775 passed, 1 skipped）を前提とした
- 実データに対する `boatev train` スモーク実行 — `plan.md` 7 節で本体が全体差分評価後に実施する項目であり、かつ実データに検証期間が存在しないため対象外
