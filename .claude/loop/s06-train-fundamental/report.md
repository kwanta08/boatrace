---
task: s06-train-fundamental
date: 2026-12-10
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 003b040）
---

# 完了報告 — s06-train-fundamental（ROADMAP フェーズ 7 `train-fundamental`、spec 実装順序 10・モデル段階 1）

## 要判断

1. **（確認事項）早期打ち切りの回数を検証期間の `binary_logloss` で決める（`plan.md` 仮決め 7）**
   - `train_booster` は `NUM_BOOST_ROUND = 2000`・`EARLY_STOPPING_ROUNDS = 100` で検証期間の `binary_logloss` を監視して最良の反復回数を決めている。
   - spec「閾値や特徴量をいじるのは検証期間までに限る」の範囲内と解釈した。ただし報告される検証期間の対数損失は、打ち切り回数と温度 T を同じ検証期間で決めた後の値になるため楽観側に偏る。回数を固定値にしたい場合は `boatev/model.py` の定数を変更する。
2. **継続中の要判断（s05-features から引き継ぎ、今回手を付けていない）**
   - `races.grade` の出典（`MODEL_FEATURES` からは除外済み、48 列）
   - 1 点の上限額（仮 1000 円）
   - Vault 転記先（この PC の Vault に `projects/boatrace/` が無いため `vault-notes.md` に下書き）
   - git の作成者設定（未設定のまま `git -c` で `kwanta08` を指定）
   - pytest の残骸の削除（判定は `--basetemp` 回避策コマンドで実施）
   - 欠場の表記確認（実ページ未取得）

## プロンプト

`.claude/loop/s06-train-fundamental/brief.md` および引き継ぎ指示に基づき、autonomous-dev-loop スキル・`CLAUDE.md`・`.claude/loop/ROADMAP.md`・`docs/spec.md` に従って ROADMAP フェーズ 7（`train-fundamental`、段階 1）を完了する。

- 既に承認・完了済みの plan（`rev 2.2`）および W1〜W3（APPROVE 済み）はやり直さず、引き継ぎ時点の W4 実装・テスト（616 passed / 4 skipped）を再検証したうえで W4 コード評価（別プロセス `agy -p --mode plan`）から再開する。
- フェーズ 6 の特徴量表と日付分割ユーティリティ（`split.DEFAULT_PERIODS`）を使い、学習期間で LightGBM 二値分類（1 着 = 1）を学習し、生スコアをレース内 softmax 化して温度 T を検証期間の対数損失最小で決める。
- モデルは LightGBM テキスト形式、T は JSON で `models/` に保存し、pickle は使わない。検証期間の対数損失と 10 区分の校正表を出す。
- 実データは検証期間の features が 0 日のため、スモークを 1 回実行してデータ不足なら「データ不足で未実施」と明記する（期間をずらさない）。
- 不変条件：取得コマンド不実行、`data/raw/` 不触、長期分の `parse`/`pageparse`/`features` 不実行、テスト期間（2025-07-01〜2026-06-30）で学習・評価しない、フェーズ 8 に進まない、pickle 不使用、main へマージしない、非昇格端末での実行。
- 検証ゲート通過・全体コード評価 APPROVE・ROADMAP 更新・報告作成のうえ、`feature/boatev` に `git -c`（作成者 `kwanta08`）でコミットして push する。

## 変更

plan は評価 2 周（`review-plan-1.md` REVISE → `review-plan-2.md` APPROVE）ののち rev 2.1・2.2 を反映して確定し、W1〜W4 の work-item ごとにコード評価を実施し、最後に全体差分の結合評価を 1 周実施した。

- **W1 依存の追加と計算部**（implementer opus、コード評価 2 周で `review-code-W1-2.md` APPROVE）
  - `requirements.txt`・`pyproject.toml`：`lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1` を固定で追加し、`.venv` へ導入（`test_pins_match_installed` で venv 配布物集合と完全一致）。
  - `boatev/model.py`（前半）：`race_groups`、`softmax_by_race`（対象外を NaN、レースごとに最大値を引いてオーバーフロー防止）、`race_targets`（同着は `1/勝者数`）、`race_log_loss`（`P_FLOOR = 1e-15` で下切りし対象レースの平均）、`fit_temperature`（`β = 1/T` の凸最小化、`T ∈ [0.05, 20.0]`、境界相対 `1e-3` 以内で警告フラグ、全艇同スコアなら `(1.0, False)`）、`calibration_table`（等幅 10 区分、NaN/対象外除外、空区分は `mean_p=None`・`win_rate=None`）。
  - `tests/test_model.py`（前半）：`test_softmax_*`、`test_race_log_loss_hand_computed`、`test_race_log_loss_ignores_races_without_targets`、`test_fit_temperature_*`、`test_calibration_table_hand_computed`、`test_dependencies_pinned`。
- **W2 LightGBM の学習・予測と保存・読み戻し**（implementer opus、コード評価 2 周で `review-code-W2-2.md` APPROVE）
  - `boatev/model.py`（後半）：`MODEL_FEATURES`（`FEATURE_COLUMNS` から `grade` を除いた 48 列）、`MODEL_CATEGORICAL = ("jcd", "wind_dir")`、`LGB_PARAMS`（`objective="binary"`、`metric="binary_logloss"`、`deterministic=True` 等）、`NUM_BOOST_ROUND = 2000`、`EARLY_STOPPING_ROUNDS = 100`、`feature_matrix`（float64、null → NaN、列欠け/型不正は `FundamentalModelError`）、`train_booster`（最良イテレーションまでのモデル文字列を返す）、`FundamentalModel`（`scores` は `raw_score=True`、`win_probs` はレース内 softmax）、`save_fundamental`（`fundamental.txt` を UTF-8・LF バイト列、`fundamental.json` を `format="boatev.fundamental/1"`・`model_sha256`・`allow_nan=False` でモデル → JSON の順に原子的置換）、`load_fundamental`（Python でバイト列を読み `lgb.Booster(model_str=...)` で復元し、format・sha256・features 並び・正の有限温度を照合）。pickle・joblib 不使用。
  - `tests/test_model.py`（後半）：`test_model_features`、`test_feature_matrix_nulls_to_nan`、`test_train_learns_signal`、`test_trained_model_is_binary_with_categorical`、`test_train_booster_wiring`、`test_training_deterministic`、`test_save_load_round_trip`、`test_load_rejects_mismatched_pair`、`test_load_rejects_missing_or_bad_json`、`test_save_keeps_old_pair_on_failure`、`test_no_pickle`。
- **W3 features の鮮度確認の公開関数**（implementer opus、コード評価 1 周＋補足反映で `review-code-W3-1.md` APPROVE）
  - `boatev/features.py`：`entry_dates(data_dir, start, end)`、`STALE_REASON`、`stale_days(data_dir, dates)`（`_plan_day(..., force=False)`）、`_KDays(data_dir, *, before=None)`（`before` 指定時は `before` より前の K の日のみ参照し、`before` 以降の日の results/races を開かない。既定 `None` で既存の `run_features` は不変）。
  - `tests/test_features.py`：`test_entry_dates_range`、`test_stale_days_fresh_after_run`、`test_stale_days_detects_changed_input`、`test_stale_days_missing_features`、`test_stale_days_error_day`、`test_stale_days_does_not_open_later_k_days`。
- **W4 `boatev train`（runner・ラベル付け・CLI）**（前回 Claude Code 実行で実装・テスト作成、引き継ぎ後に agy `code-reviewer` `gemini-4-neon-high` が 1 周で `review-code-W4-1.md` APPROVE）
  - `boatev/features.py`：`table_dates(data_dir, table, start, end)`（名前のみで範囲絞り）。
  - `boatev/train.py`（新規）：`EXCLUDE_REASONS`（`canceled` / `no_results` / `no_result_row` / `absent` / `no_winner`）、`label_rows`（純粋関数、F/L/S は対象・ラベル 0、同着両艇 1、results キー重複で `TrainDataError`）、`run_train`（`split.DEFAULT_PERIODS` の `train`・`valid` のみ使用 → 0 日なら「データ不足」終了 1 → `entries ∪ features` の日を `features.stale_days` で検証し古い日や `entries` 無しがあれば終了 1 → `parse.read_processed` で `features`・`results`・`races` のみ読み込み → `model.train_booster` → 文字列から読み戻した booster で `model.fit_temperature` → 対数損失 3 種と 10 区分校正表を標準出力と JSON に出力 → `model.save_fundamental`、終了コード 0/1/130。`model.*` はモジュール属性経由で呼び出し）。
  - `boatev/cli.py`：`_add_train_args`（`--config`）、`_run_train`（設定エラーは終了 2）、`main` の `implemented` に `"train"` を追加、docstring 更新。
  - `tests/test_cli.py`：`IMPLEMENTED` に `"train"` を追加。
  - `tests/test_train.py`（新規 22 本、すべて `tmp_path` 配下に差し替え）：`test_label_rows`、`test_label_rows_duplicate_and_empty`、`test_train_writes_model_and_json`、`test_trains_on_train_period_and_fits_t_on_valid`、`test_absent_and_canceled_excluded`、`test_repo_models_dir_untouched`、`test_test_period_never_opened`、`test_odds_and_payouts_not_read`、`test_stale_features_refused[before_info|entries|features]`、`test_data_shortage[no_valid_days|no_train_days|no_target_races]`、`test_existing_model_kept_on_failure[stale|after_training|unreadable]`、`test_interrupt_returns_130[stale_days|train_booster]`、`test_periods_must_have_train_and_valid`、`test_cli_train`、`test_cli_train_runs_on_empty_data_dir`。
- **全体結合と記録**（本体）
  - 全体差分のコード評価（`code-reviewer` `gemini-4-neon-xhigh`, `--effort xhigh`, `--mode plan`）が 1 周で `review-code-all-1.md` APPROVE（BLOCKER 0 / MAJOR 0 / 既存 0）。
  - `.claude/loop/ROADMAP.md`（フェーズ 7 完了と後続への申し送り）、`.claude/loop/s06-train-fundamental/vault-notes.md`（ADR 0016〜0018・Gotcha・session）、`state.md`、この `report.md` を作成・更新。

## 検証

- **検証ゲート（本体による最終実行、非昇格端末 `Medium Mandatory Level`）**
  - `.venv\Scripts\python.exe -m ruff check .` → `All checks passed!`（終了 0）
  - `.venv\Scripts\python.exe -m ruff format --check .` → 全ファイル整形済み（終了 0）
  - `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s06` → **616 passed, 4 skipped**（開始時 567 passed / 4 skipped から +49、引き継ぎ時ベースライン 616 passed / 4 skipped と一致、終了 0）。
  - skip 4 件は既存のもの（`tests/test_parse_pages_real.py::test_real_absent_boat_pages` 3 件と `tests/test_parse_real.py` の実ファイル受け口 1 件）。新規・変更テストに skip は無い。
  - なお引き継ぎ直後の初回 pytest 実行時に `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` で Temp 内 `os.replace` の一過性 `PermissionError: [WinError 5]` が 1 回発生したが、ACL 確認後の再実行および以降の全検証実行（本体・W4 レビュー・全体レビュー）では再現せず 616 passed / 4 skipped で通過している。
- **保存・読み戻し・計算・不変条件のテスト確認（完了条件）**
  - **テキスト形式＋T の JSON の保存・読み戻し、pickle 不使用**：`tests/test_model.py::test_save_load_round_trip`（`fundamental.txt` が UTF-8・LF・`tree` 開始、`fundamental.json` が `allow_nan=False`・`boatev.fundamental/1`・`model_sha256` 一致、読み戻し生スコアがビット一致、勝率 `p`・温度 T・特徴量並び一致）、`test_load_rejects_mismatched_pair`、`test_load_rejects_missing_or_bad_json`、`test_save_keeps_old_pair_on_failure`、`test_no_pickle`（`boatev/model.py`・`boatev/train.py` に `pickle` / `joblib` なし）、`tests/test_train.py::test_train_writes_model_and_json` で確認。
  - **softmax・対数損失・温度 T・校正表**：`tests/test_model.py::test_softmax_by_race_sums_to_one`・`test_softmax_matches_formula`・`test_softmax_stable_and_shift_invariant`・`test_race_log_loss_hand_computed`・`test_race_log_loss_ignores_races_without_targets`・`test_fit_temperature_recovers_true_t`・`test_fit_temperature_is_minimum`・`test_fit_temperature_flat_scores`・`test_fit_temperature_at_bound`・`test_calibration_table_hand_computed`、およびパイプラインの `tests/test_train.py::test_trains_on_train_period_and_fits_t_on_valid`・`test_absent_and_canceled_excluded`・`test_train_writes_model_and_json`（JSON の `valid.logloss`・`logloss_t1`・`logloss_uniform`・10 区分 `calibration` と標準出力の突合）で確認。
  - **リーク・不変条件**：`test_test_period_never_opened`（テスト期間の 7 テーブルを壊して置いても `pq.*` 記録に 0 件・終了 0、学習/検証の陽性対照あり）、`test_odds_and_payouts_not_read`（`odds_win`・`payouts` 不読、`features`・`results`・`races` の陽性対照あり）、`test_stale_features_refused`（`before_info` 改変・`entries` 欠損で `features` 残存・`features` 欠損の 3 通りで終了 1）、`test_repo_models_dir_untouched`（実行前後でリポジトリ直下に `models/`・`reports/` が作られない）で確認。
- **実データでのスモーク実行（本体、2026-12-10）**
  - コマンド：`.venv\Scripts\python.exe -m boatev train --config config.yaml`
  - 結果：**データ不足で未実施**（終了コード 1、出力：`データ不足：valid（2024-07-01〜2025-06-30） に features の対象日が無い。学習しない` / `C:\Users\81901\boatrace\models には何も書いていない（既存のファイルはそのまま）`）。`data/processed/features/` に存在する 10 日分は学習期間 1 日（`2023-12-09`）・検証期間 0 日・テスト期間 1 日（`2025-12-09`）・期間外 8 日（`2026-11-09`, `2026-12-02〜08`）であり、期間をずらさず仕様どおりデータ不足として終了した。リポジトリ直下の `models/`・`reports/` は未作成。

## コミット

- `fbe2659`「勝率モデルの段階 1（LightGBM 二値分類・softmax・温度 T）を学習する train を追加（spec ステップ 10）」（`feature/boatev`、作成者は `git -c` で `kwanta08`）。push 成功（`origin/feature/boatev = 003b040..fbe2659`）
- 続けてこの報告と `state.md` の追記コミットを積んで push する

## 発見

- **仮決めした解釈（`plan.md` 仮決め 1〜15）**：`lightgbm==4.6.0` 固定（4.7.0 は許可外の `narwhals` を要するため回避）、生スコア（`raw_score=True`）に対するレース内 softmax と `β = 1/T` 凸最小化（`T ∈ [0.05, 20.0]`）、等幅 10 区分の校正表、5 種除外（F/L/S は対象・ラベル 0、同着は目標 `1/勝者数`）、`EARLY_STOPPING_ROUNDS = 100`（検証期間の `binary_logloss` 使用）、`LGB_PARAMS` 定数管理、`grade` 除外の 48 列、`DEFAULT_PERIODS` の `train`・`valid` 固定、`entries ∪ features` に対する鮮度ゲート、`fundamental.txt`（LF バイト列）＋ `fundamental.json` の原子的置換、CLI `boatev train [--config PATH]`。
- **評価の周回と指摘の行き先**
  - plan：2 周（R1 `REVISE` MAJOR 2：テストの `models_dir` がリポジトリ直下を指す／期間別の学習と T 決定をパイプラインで未確認 → rev 2 で修正し R2 `APPROVE`、fable）。
  - W1：2 周（R1 `REVISE` MAJOR 1：`race_log_loss` の分母＝対象レース平均がテストで未固定 → `test_race_log_loss_ignores_races_without_targets` 追加し R2 `APPROVE`、fable）。
  - W2：2 周（R1 `REVISE` MAJOR 1：`train_booster` の二値分類・カテゴリ・LGB_PARAMS・学習/検証側の結線がテストで未固定 → `test_trained_model_is_binary_with_categorical`・`test_train_booster_wiring` 追加し R2 `APPROVE`、fable）。
  - W3：1 周（`APPROVE`、fable。補足 2 件の docstring 1 日ずれ・並べ替え assert を反映、確認できなかったこと「`entries` 欠損で `features` 残存日」を plan rev 2.2 → W4 `table_dates` へ反映）。
  - W4：1 周（`APPROVE`、agy `code-reviewer` `gemini-4-neon-high`。BLOCKER 0 / MAJOR 0 / 既存 0、補足 2 件：`table_dates` の下限 `start` 単体テスト・温度境界標準出力の直接 assert）。
  - 全体差分：1 周（`APPROVE`、agy `code-reviewer` `gemini-4-neon-xhigh`。BLOCKER 0 / MAJOR 0 / 既存 0）。
- **モデル別の呼び出しと引き継ぎ**：W1〜W3・plan は前回 Claude Code 実行（plan-reviewer / code-reviewer = fable、implementer = opus）。agy 引き継ぎ後は W4 code-reviewer = `gemini-4-neon-high`（`--effort high --mode plan`、1 回目の権限対象外 `python -c` による中断を除き R1 APPROVE）、全体 code-reviewer = `gemini-4-neon-xhigh`（`--effort xhigh --mode plan`、R1 APPROVE）。昇格・flag によるモデル切り替えなし。
- **確認できなかったこと**：実データ規模（学習 4.5 年・検証 1 年）での `stale_days` と学習の所要時間・メモリ使用量、実データ生スコアでの `fit_temperature`（下切り無し）と `race_log_loss`（`1e-15` 下切り）の差、macOS 開発 PC での cp314 wheel 有無と別環境での決定性、実プロセス並行実行時の TOCTOU。
- **Vault**：この PC の Vault に `projects/boatrace/` が無いため、ADR 0016〜0018・Gotcha 1 件・session ログの下書きを `.claude/loop/s06-train-fundamental/vault-notes.md` に記録した。
