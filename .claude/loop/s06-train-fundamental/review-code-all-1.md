---
task: s06-train-fundamental
review: code all R1
reviewer: code-reviewer (gemini-4-neon-xhigh)
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

W1〜W4 の全体差分（`git diff 003b040 69a88975277eab4894ae96759414030ac820fde8 -- boatev tests pyproject.toml requirements.txt`、作業ツリーと全 10 ファイルの blob ハッシュ完全一致を確認）について、モジュール間の契約一致・受入基準 A1〜A12・A9b・不変条件・依存固定・既存機能への影響を評価した。マージを止める問題は無い。

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 学習期間の特徴量表で LightGBM 二値分類（1 着 = 1、48 列 `MODEL_FEATURES`、カテゴリ `jcd`・`wind_dir`、検証期間で早期打ち切り） | `boatev/model.py:293-320,331-405`、`boatev/train.py:56-58,236-254,280-285` | `tests/test_model.py::test_model_features`・`test_feature_matrix_nulls_to_nan`・`test_train_learns_signal`・`test_trained_model_is_binary_with_categorical`・`test_train_booster_wiring`、`tests/test_train.py::test_train_writes_model_and_json`・`test_trains_on_train_period_and_fits_t_on_valid` | 満たす |
| A2 生スコア（対数オッズ）をレース内 softmax（欠場艇・中止レース除外して正規化）、温度 T は検証期間の対数損失最小値 | `boatev/model.py:49-237,423-438`、`boatev/train.py:95-162,287-299` | `tests/test_model.py::test_softmax_by_race_sums_to_one`・`test_softmax_matches_formula`・`test_softmax_stable_and_shift_invariant`・`test_race_log_loss_hand_computed`・`test_race_log_loss_ignores_races_without_targets`・`test_fit_temperature_recovers_true_t`・`test_fit_temperature_is_minimum`・`test_fit_temperature_flat_scores`・`test_fit_temperature_at_bound`、`tests/test_train.py::test_absent_and_canceled_excluded`・`test_trains_on_train_period_and_fits_t_on_valid` | 満たす |
| A3 モデルは LightGBM テキスト形式（UTF-8・LF）、T は JSON（`allow_nan=False`）で `cfg.models_dir` に保存（pickle 不使用）。読み戻し同一予測・sha256 照合・決定性 | `boatev/model.py:322-328,408-589`、`boatev/train.py:305-341` | `tests/test_model.py::test_save_load_round_trip`・`test_load_rejects_mismatched_pair`・`test_load_rejects_missing_or_bad_json`・`test_save_keeps_old_pair_on_failure`・`test_no_pickle`・`test_training_deterministic`、`tests/test_train.py::test_train_writes_model_and_json` | 満たす |
| A4 検証期間の対数損失（推定 T・T=1・一様）と 10 区分校正表を標準出力と JSON に出力 | `boatev/model.py:240-288`、`boatev/train.py:265-278,297-344` | `tests/test_model.py::test_calibration_table_hand_computed`、`tests/test_train.py::test_train_writes_model_and_json` | 満たす |
| A5 テスト期間（`DEFAULT_PERIODS` の test）で学習・評価せず、ファイルを開かない | `boatev/features.py:487-494,609-657`、`boatev/train.py:199-246` | `tests/test_features.py::test_stale_days_does_not_open_later_k_days`、`tests/test_train.py::test_test_period_never_opened` | 満たす |
| A6 時点ルール 5：オッズを勝率モデルの特徴量に入れず、`odds_win`・`payouts` を読まない | `boatev/model.py:293`、`boatev/train.py:56-60,238-246` | `tests/test_model.py::test_model_features`、`tests/test_train.py::test_odds_and_payouts_not_read` | 満たす |
| A7 ラベル（`finish == 1`）と 5 種除外（中止・results 無し・行無し・欠場 K・1 着無し）、F/L/S 残し、同着両艇 1・目標 `1/勝者数` | `boatev/model.py:118-178`、`boatev/train.py:44-53,95-162,282,284,294` | `tests/test_model.py::test_race_log_loss_hand_computed`・`test_race_log_loss_ignores_races_without_targets`、`tests/test_train.py::test_label_rows`・`test_label_rows_duplicate_and_empty`・`test_absent_and_canceled_excluded` | 満たす |
| A8 鮮度未達日（エラー日・欠損日・entries 欠損で features 残存日を含む）があれば学習せず終了 1 で日と理由を出力 | `boatev/features.py:609-657`、`boatev/train.py:208-233` | `tests/test_features.py::test_entry_dates_range`・`test_stale_days_fresh_after_run`・`test_stale_days_detects_changed_input`・`test_stale_days_missing_features`・`test_stale_days_error_day`、`tests/test_train.py::test_stale_features_refused[before_info\|entries\|features]` | 満たす |
| A9 学習・検証の対象日または対象レースが 0 なら「データ不足」で終了 1、何も書かず既存モデルを残す | `boatev/train.py:214-217,359-380` | `tests/test_train.py::test_data_shortage[no_valid_days\|no_train_days\|no_target_races]`・`test_existing_model_kept_on_failure[stale\|after_training\|unreadable]` | 満たす |
| A9b テストはリポジトリ直下の `models/`・`reports/` に書かない | `tests/test_train.py:53-65,749-759` | `tests/test_train.py::test_repo_models_dir_untouched`（pytest 全体実行後もリポジトリ直下に `models/`・`reports/` が未作成であることを確認） | 満たす |
| A10 CLI `boatev train [--config PATH]`、終了 0 / 1 / 2 / 130、未知引数エラー | `boatev/cli.py:3-4,186-189,234-235,339-348,396-420`、`boatev/train.py:37-39,368-385` | `tests/test_cli.py`（`IMPLEMENTED` に `train` 追加）、`tests/test_train.py::test_cli_train`・`test_cli_train_runs_on_empty_data_dir`・`test_interrupt_returns_130[stale_days\|train_booster]` | 満たす |
| A11 依存固定（`lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1`）と venv 完全一致 | `requirements.txt:4-5,9`、`pyproject.toml:14-16` | `tests/test_model.py::test_dependencies_pinned`、`tests/test_scaffold.py::test_requirements_pinned`・`test_pins_match_installed` | 満たす |
| A12 検証ゲート全通過（567 passed / 4 skipped 以上） | 全体差分 | `.venv/Scripts/python.exe -m ruff check .`（終了 0）、`-m ruff format --check .`（終了 0、140 files）、`-m pytest`（終了 0、616 passed / 4 skipped、警告 0） | 満たす |
| A13 実データスモーク（本体担当） | 本体が実施済み（`state.md:58`：終了 1・valid 0 日でデータ不足、`models/`・`reports/` 未作成） | 記録とリポジトリ直下の未作成を確認 | 本体実施済み |
| A14 記録（ROADMAP・report.md・state.md・vault-notes.md、本体担当） | 全体評価後に本体が実施予定 | 対象外（実施予定） | 本体実施予定 |

### 結合観点の確認結果

- **W1〜W4 の境界と契約**：
  - `features.FEATURE_COLUMNS`（49 列）→ `model.MODEL_FEATURES`（`grade` を除く 48 列）→ `train.FEATURE_READ_COLUMNS`（`race_id`＋48 列、`boat` 重複除去）→ `parse.read_processed` → `model.feature_matrix` → `model.train_booster` → `lgb.Booster(model_str=...)` → `FundamentalModel.scores` → `model.fit_temperature` / `softmax_by_race` / `race_log_loss` / `calibration_table` → `model.save_fundamental` → `model.load_fundamental` の全経路で引数・型・列順・例外（`FundamentalModelError`・`TrainDataError`・`OSError`・`pa.ArrowException`・`lgb.basic.LightGBMError`）が一致している。
  - `train.py` は `from boatev import features, model, parse, split` でモジュール属性経由の呼び出しを徹底している（plan rev 2.1）。
  - `fundamental.json` のキー構造・型は `plan.md` の仕様と一致し、NaN/inf を拒否して保存・読み戻しされる。
  - `features.entry_dates`・`table_dates`・`stale_days`（`_KDays(before=days[-1])`）と `train._check_fresh` の接続により、`entries ∪ features` の全対象日で鮮度を検証しつつ `max(dates)` より後（テスト期間を含む）のファイルを開かない。
- **不変条件・規約・既存機能への影響**：
  - `git grep -ni "pickle\|joblib" -- boatev` で一致 0 件（pickle・joblib 不使用）。
  - 既存の `features.run_features`・`features._KDays(data_dir)` 既定挙動・`FEATURES_VERSION`・`parse.read_processed`・`split.py`・`config.py`・`requirements-dev.txt`・`pyproject.toml` の lint/test 設定・既存テストの期待値は無変更（`tests/test_cli.py` の `IMPLEMENTED` に `train` 追加のみ）。
  - Python 3.14 非推奨 API の新規使用はなく、`pytest` は警告ゼロで 616 passed / 4 skipped（開始時 567 passed / 4 skipped から +49）。
  - リポジトリに `AGENTS.md`・`REVIEW.md` は無く、`CLAUDE.md` の記述に本差分で古くなった行も無い。リポジトリ直下に `models/`・`reports/` は作成されていない。

## 指摘

なし。

## 既存

なし

## 確認できなかったこと

- 実データ規模（学習 4.5 年・検証 1 年）での学習・鮮度確認の所要時間とメモリ使用量、および実データの生スコア分布における `fit_temperature`（下切り無し）と `race_log_loss`（`1e-15` 下切り）の差 — テストは合成データ（学習 20 日・検証 10 日）のみ、実データは検証期間 0 日のため（`tests/test_train.py`、`state.md`）
- 異なる PC（macOS 開発 PC）での `lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1` の cp314 wheel 有無およびスレッド数・環境違いでの学習決定性 — 実行 PC（Windows / Python 3.14.6）の同一環境のみ確認（`requirements.txt`、`tests/test_model.py`）
- 一時コピーによる動的変異テスト — headless `--mode plan` の権限制約（一時コピー作成・`python -c` 禁止）のため全体結合では未実施（W1〜W3 の動的変異は各班評価で確認済み、W4 と全体結合は全対象ファイルの静的読解および `ruff` 2 本・全体 `pytest` 616 passed / 4 skipped で確認）
- `boatev parse` / `features` の書き込みと `boatev train` の並行実行（TOCTOU） — 鮮度確認後に破損する模擬ケース（`test_existing_model_kept_on_failure[unreadable]`）は確認したが、実プロセス並行実行は未試行（`boatev/train.py`、`tests/test_train.py`）
