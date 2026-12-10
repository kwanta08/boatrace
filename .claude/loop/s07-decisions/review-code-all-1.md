VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 2

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-1a: `boatev/model.py` から検証期間による早期打ち切り（`EARLY_STOPPING_ROUNDS`, `valid_sets`, `lgb.early_stopping`）を取り除き、`NUM_BOOST_ROUND = 500` の固定回数で学習する | `boatev/model.py:3-5, 320-321, 366-387`（`NUM_BOOST_ROUND = 500`、`EARLY_STOPPING_ROUNDS` 削除、`train_booster(x_train, y_train)` から `x_valid`/`y_valid`/`valid_sets`/`callbacks` を除去し `current_iteration()` を返却） | `tests/test_model.py::test_model_features`, `test_train_booster_wiring`（`stopping_rounds == []`, `valid_sets is None`, `valid_names`/`callbacks` 非渡し、4 引数で `TypeError`）, `test_train_learns_signal`（`best == NUM_BOOST_ROUND`, `fit_temperature` 後の対数損失 `< log(6) - 0.1` と 1 号艇勝率最大）, `test_trained_model_is_binary_with_categorical`, `test_training_deterministic` | 充足 |
| AC-1b: `boatev/train.py` の出力メタデータ（`fundamental.json`）と標準出力が固定回数学習（`best_iteration == NUM_BOOST_ROUND`, `early_stopping: False`）および「検証対数損失は温度 T のみ検証期間で決めた値」であることを明示する | `boatev/train.py:12-14, 283, 312-314, 319-321, 331-337`（`train_booster(x_train, y_train)` 呼び出し、`num_boost_round`, `early_stopping: False`, `early_stopping_rounds` 削除、`best_iteration`, `valid.tuned_on_valid: ["temperature"]`, 標準出力文言更新） | `tests/test_train.py::test_train_writes_model_and_json`, `test_trains_on_train_period_and_fits_t_on_valid`（位置引数 2 個・学習期間のみ）, `test_absent_and_canceled_excluded` | 充足 |
| AC-2a: `boatev/parse_b.py` に `event_name` から `grade`（`SG` / `G1` / `G2` / `G3` / `一般`、不明時は `None`）を推定する規則を実装し、`parse_b` が `races.grade` を埋める | `boatev/parse_b.py:40-146, 276, 321`（`GRADES` 定数、`plan.md` 3.2 節の規則 1〜8 に一致する正規表現群と NFKC 正規化付き `infer_grade`、`_parse_block` からの設定） | `tests/test_parse_b.py::test_infer_grade_examples`（131 ケース：明示表記・NFKC・英数字境界・併催優先・固定大会名・周年記念 50 年閾値と場外/附帯施設語除外の大小文字無視/境界・紛らわしい非該当・企業冠 `None`）, `test_parse_b_infers_grade_from_event_name`（6 場 × 2R で全種検証）, `test_event_name_and_null_grade` | 充足 |
| AC-2b: `boatev/parse.py` の `PARSE_VERSION` を `"2"` に上げ、既存実データ 10 日分の再実行をエラー 0 で完了し、grade 分布（件数・null 割合）を `report.md` に記録する | `boatev/parse.py:39, 55, 119, 245, 259, 326`（`PARSE_VERSION = "2"`、`SCHEMAS["races"]` コメント更新、`_combine` の B 由来引き継ぎ・K のみ `None` 維持、メタデータ出力） | `tests/test_parse.py::test_fingerprint_in_metadata`（`PARSE_VERSION == "2"`, `b"2"` 固定）, `test_run_parse_writes_inferred_grade_and_k_only_null`, `test_reparse_when_version_changes`、統括役による 10 日分 `parse` 再実行（エラー 0、1,476 レース：G1 168 [11.38%] / G3 96 [6.50%] / 一般 216 [14.63%] / null 996 [67.48%]、`data/processed/races/` の 10 ファイル更新日時および `.claude/loop/s07-decisions/state.md:100` 記録を確認。`report.md` は全体評価後の最終工程で作成予定） | 充足 |
| AC-3a: `boatev` の取得コマンドを使わず欠場レース 3 件（6 ページ）を 3 秒以上の間隔で直接取得・`looks_like_page` 検査して `tests/fixtures/real/pages/` に保存する | `tests/fixtures/real/pages/{odds,beforeinfo}/{20231209/21_10,20231209/19_08,20261109/02_07}.html`（6 ファイル実在・`.gitignore:14` により git 管理外を `git status` で確認） | 保存済み 6 HTML の実表記（odds: `td.oddsPoint.is-miss.is-fColor1`「欠場」、beforeinfo: `tbody.is-fs12.is-miss`・展示タイム/チルト `&nbsp;`・`ul.labelGroup1` 空・スタート展示除外）を直接確認、`tests/test_pages.py::test_real_pages_pass_shape_check`（全実ページに `looks_like_page` 検査）および統括役の直接取得記録 | 充足 |
| AC-3b: `tests/test_parse_pages_real.py::test_real_absent_boat_pages`（3 件）が通過する。実表記が仮定と異なればテストを弱めず `boatev/parse_pages.py` を修正する | `boatev/parse_pages.py:196-247, 354-411` は既存実装で実 HTML の欠場表記を正確に処理するため変更不要（`boatev/pageparse.py:38` `PAGEPARSE_VERSION` も変更不要）。`tests/test_parse_pages_real.py:80-99` コメント更新・検証強化、`tests/test_parse_pages.py:54-69, 124-160` 実 HTML 欠場表記の合成テスト追加 | `tests/test_parse_pages_real.py::test_real_absent_boat_pages`（3/3 通過・計 9/9 通過）、`tests/test_parse_pages.py::test_odds_absent_boat`, `test_beforeinfo_absent_boat` | 充足 |
| AC-ALL: 全体検証ゲート（`ruff check .`, `ruff format --check .`, `pytest`）が緑になり、skip が 4 件から 1 件に減る | W1〜W3 全体（`boatev/` 4 ファイル、`tests/` 6 ファイル、スナップショット `9e35e44f1d97bee6663428b20e9dce9fe3cb531d` と作業ツリーの一致を確認） | 統括役による最終スナップショット検証結果：`ruff check .` exit 0、`ruff format --check .` exit 0（150 files）、`pytest` 752 passed / 1 skipped（開始時 616 passed / 4 skipped から +136 passed・skip 3 件解消。残り 1 件の skip は `b261001.lzh` 不在による `tests/test_precheck.py::test_real_b_file_venue_detection` であることを確認） | 充足 |

## 指摘
なし。

結合観点の確認結果：
- **W1 × W2 契約整合（`PARSE_VERSION = "2"`・`races.grade` 非 null 化 → `pageparse` → `features` → `train` / `model`）**:
  - `boatev/pageparse.py:225-236`（`_kproxy_src`）および `boatev/features.py:542-573`（`_inputs_sha`, `_check_kproxy`）は `parse.PARSE_VERSION` を動的に参照しており、`PARSE_VERSION = "2"` への更新で旧版出力の鮮度検知・`train.py` の `features.stale_days` ゲートが一貫して連動する。`tests/test_pageparse.py`, `tests/test_features.py`, `tests/test_train.py` もすべて `parse.PARSE_VERSION` を動的参照しており整合している。
  - `races.grade` に文字列値（`"SG"` / `"G1"` / `"G2"` / `"G3"` / `"一般"`）が入っても、`boatev/features.py:377, 402` は `pa.string()` 列として素通しし、`boatev/train.py:56-58`（`FEATURE_READ_COLUMNS`）および `boatev/model.py:294, 332-349`（`MODEL_FEATURES`, `feature_matrix`）は `grade` を読み出し・変換対象外としているため、非 null 文字列の `grade` が含まれても型エラーや破壊は起きない。
- **W1 呼び出し元の網羅とメタデータ契約**:
  - `git grep` でリポジトリ全体の `train_booster` / `EARLY_STOPPING` / `NUM_BOOST_ROUND` / `early_stopping` / `best_iteration` を検索し、取り残された呼び出し元や定数参照が無いことを確認した（`boatev/train.py:283`, `tests/test_model.py`, `tests/test_train.py:349, 723` のみ）。`save_fundamental` / `load_fundamental`（`boatev/model.py:472-571`）の必須キー契約（`temperature`, `features`, `format`, `model_file`, `model_sha256`）は破壊されていない。
- **W3 × 下流パイプライン整合（欠場艇の扱い）**:
  - 実 HTML の欠場表記は odds で `odds` 辞書除外・`absent` タプル収録、beforeinfo で `exhibition_time=None`, `exhibition_course=None`, `tilt=None`, `parts_changed=""` となる。`boatev/features.py:69-81, 251-270` では `parts_changed` は `REL_METRICS` 対象外かつ `exhibition_time`/`tilt` の `None` は相対計算から除外され、`boatev/train.py:146-148` で `results.status == "K"` が学習・softmax 正規化から除外されるため整合している。
- **テスト・規約・スコープ・不変条件**:
  - 既存テストの修正（`tests/test_model.py`, `tests/test_train.py`, `tests/test_parse.py`, `tests/test_parse_pages.py`, `tests/test_parse_pages_real.py`）はいずれも `plan.md` 記載の仕様変更に沿う更新・検証強化であり、削除・skip 化・弱体化はない。`pyproject.toml`・lint/pytest 設定の変更もない。
  - `git diff --stat e36bae2 9e35e44f1d97bee6663428b20e9dce9fe3cb531d` の変更ファイルは W1〜W3 の対象 10 ファイル（`boatev/` 4、`tests/` 6）と `.claude/loop/s07-decisions/` 配下の管理ファイル 8 件のみでスコープ逸脱はない。`boatev/features.py`・`boatev/parse_pages.py`・`boatev/pageparse.py` は計画どおり無変更。
  - 不変条件（ブランチ `feature/boatev`、pickle 不使用、テスト期間未使用、フェーズ 8 未着手、`tests/fixtures/real/` 未追跡、秘密情報混入なし、Python 3.14 非推奨/削除 API 未使用、`CLAUDE.md`・`docs/spec.md` との矛盾なし）をすべて確認した。

## チェックリスト
（`brief.md` および各 work-item brief 記載の不変条件・規約項目を確認）
- ブランチ `feature/boatev`、main へ未マージ — 確かめた（`git status`）
- pickle 不使用（LightGBM テキスト形式 + JSON 保存） — 確かめた（`git grep -n "pickle" boatev/ tests/`、`boatev/model.py`）
- 特徴量（`boatev/features.py`）・`MODEL_FEATURES` を変更しない — 確かめた（`git diff --stat`、`boatev/model.py:294`）
- フェーズ 8（`train-blend`）へ進まない・テスト期間のデータを使わない — 確かめた（`git diff --stat`、`boatev/train.py`、`tests/test_train.py:587-611`）
- `tests/fixtures/real/` は `.gitignore` 対象で git 管理外 — 確かめた（`.gitignore:14`、`git status`）
- W2 既存実データ 10 日分のみ `parse` 再実行（長期分未実行） — 確かめた（`data/processed/races/` 配下 10 ファイルの日付・更新日時）

## 既存
- `boatev/features.py:123` — コメント `# races.grade のまま（いまは常に null。出典は要判断）` が、W2 による `races.grade` 推定実装後の実態とずれている（`brief.md`・`plan.md` で `features` 変更はスコープ外と明示されており、`ROADMAP.md` への申し送り・次回 `grade` 特徴量化時の更新対象）。
- `boatev/model.py:297` — `MODEL_FEATURES` の docstring `grade は string で全行 null のため入れない（plan 仮決め 9）。` が同上（`plan.md` 6 節で `MODEL_FEATURES` への `grade` 追加は対象外のためコード不変、`state.md:107` 記録済み）。

## 確認できなかったこと
- `ruff check .` / `ruff format --check .` / `pytest` の自プロセス再実行、実データ 10 日分 Parquet の直接集計、および W3 欠場 6 ページ直接取得時の実行時ログ（3.5 秒間隔・`boatev` 取得コマンドおよび `data/raw/` 未使用） — `--mode plan` の読み取り専用環境により Python 実行権限が無いため、統括役による最終スナップショット（`9e35e44f1d97bee6663428b20e9dce9fe3cb531d`）上の検証結果および `.claude/loop/s07-decisions/state.md` を前提とし、全体差分・関連ソース・保存済み実 HTML 6 ファイル・`data/processed/races/` の静的精査を行った。
- AC-2b の `.claude/loop/s07-decisions/report.md` 記録および `.claude/loop/ROADMAP.md` 更新 — `state.md:75, 78` により全体差分評価後の最終工程で作成・更新されるため、本評価時点では未作成・未更新（grade 分布数値は `state.md:100` に記録済み）。
- `AGENTS.md` / `REVIEW.md` の規約照合 — リポジトリおよび分岐元 `e36bae2` に両ファイルが存在しないことを確認し、代わりに `CLAUDE.md`・`docs/spec.md`・`pyproject.toml`・`.gitignore` と照合した。
