---
task: s15-grade-features
updated: 2026-12-22（完了）
---

# s15-grade-features（grade を数値符号化して特徴量に追加し、features を全期間実行）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準（ruff 2 本・pytest 緑（開始時 1,282 passed / 1 skipped）、grade の順序符号化を features・MODEL_FEATURES に追加し FEATURES_VERSION "2"、today も同じ符号化、features 全期間 2,535 日（features_version すべて "2"、エラー 0 目標）、report.md に検証の数値、コミット・push・ROADMAP s15 節・vault-notes.md）
- 不変条件：
  - train / backtest / today / 取得コマンド（download / odds / beforeinfo / precheck）を実行しない。parse / pageparse を再実行しない（pytest の中で tmp_path に対して関数を呼ぶのは可）
  - 実データで実行してよい CLI は `boatev features`（全期間）だけ
  - テスト期間（2025-07-01〜2026-06-30）の odds_win の値・features の値の分布を見ない（件数・エラー有無・メタデータの版は可）。races.grade もテスト期間は分布を見ない
  - 退避データ（data/backup/）を消さない。main へマージしない。`.venv` を再作成しない。config.yaml を変えない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `6fff3d8`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s15-grade-features/`（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md）
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer,plan-reviewer,code-reviewer}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s14 と同じ）
- 偵察・検証のスクリプトと出力（リポジトリ外・一時）：`C:/Users/81901/AppData/Local/Temp/s15/`

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14.6）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s15
```
- basetemp の分離：本体 `boatev-pytest-base-s15`、implementer は `boatev-pytest-impl-s15-<W>`
- 重い読み込み（features 全期間）と pytest を同時に走らせない（s13 の申し送り：Defender）

## 偵察の要点

- 開始時点：HEAD `6fff3d8`、作業ツリーは未追跡 `.claude/loop/s15-grade-features/` のみ。ruff check exit 0 / ruff format --check exit 0（264 files）/ pytest **1282 passed, 1 skipped**（84 s。brief と一致）
- races.grade（`C:/Users/81901/AppData/Local/Temp/s15/grade_recon.txt`）：値は GRADES ∪ null のみ（テスト期間も GRADES 以外 0 件、分布は見ていない）。train null 80.76%・一般 7.70%、valid null 75.64%・一般 13.23%。「一般」は `_IPPAN_RE`（ルーキー・ヴィーナス・ミッドナイト等）に当たる名前だけ、スポンサー杯の普通の一般戦は null
- today は `features.day_inputs` → `build_day` を通るので build_day で符号化すれば today も同じ
- features 全期間の並行は正しさの点では安全（日ごとに独立、History は各プロセスで窓から作る）。単一プロセスで実行する（plan §3-7）
- 既存 features は版 "1" の 10 日分 → `data/backup/s15-before/features/` に写してから実行。models/・reports/・data/today/ は無い

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 2、approved）
- [x] plan 評価（1 周目 REVISE：MAJOR 1＝「一般=0」は `_IPPAN_RE` のシリーズだけで普通の一般戦は null、が spec・記録に残らない → revision 2。2 周目 **APPROVE**（`review-plan-2.md`）。参考の ROADMAP 4 か所を A13 に追加）
- [x] W1 grade の符号化・MODEL_FEATURES・文書（implementer、基点 HEAD `6fff3d8`）— 実装 DONE（snap-W1-1 `ff1eec9`、本体再実行 ruff 2 本 exit 0（267 files）・**1298 passed / 1 skipped**）→ **R1 APPROVE**（`review-code-W1-1.md`。entries なしの未知グレードのテストは検査を外すと落ちることを reviewer が確認）
  - implementer の仮決め：`test_feature_matrix_encodes_grade_from_build_day` は `History().snapshot(d)` と最小の合成行で build_day を直接呼ぶ。today のテストは合成 B の開催名を置換（04 → G1 で 3、20 → ルーキーシリーズで 0）
  - スナップショットの作り方：`GIT_INDEX_FILE=<tmp> git read-tree HEAD; git add -A -- boatev docs tests; git write-tree; git commit-tree -p HEAD`
- [x] W2 features 全期間の実行と検証（本体）
  - [x] 版 "1" の 10 日分を `data/backup/s15-before/features/` に退避（sha256 一致 10/10）
  - [x] `boatev features --config config.yaml`（2026-12-22 14:06:00〜14:11:20、単一プロセス）→ **対象 2535 日 / 書き出し 2535 / 飛ばし 0 / エラー 0、318.9 秒、exit 0**。ログ `data/backup/s15-features.log`
  - [x] `verify_features.py` → `verify_features.txt`：2,535 ファイル全部版 "2"・スキーマ一致・行数＝entries、grade の突き合わせ不一致 0（train・valid）→ report.md
  - 発見：train に before_source=page が 24 行（2023-12-09 の 4 レース、s02 事前確認のページ）。展示進入・チルト・部品交換は train でこの 24 行だけ値がある → report・ROADMAP の要判断 1（推奨 (b) 学習で外す）
  - 実行後の全体：ruff 2 本 exit 0（270 files）、pytest **1298 passed / 1 skipped**
- [x] W3（一部）ROADMAP（フェーズ 6 状態欄・s15 節・ループ外・古い記述への注記）・report.md・vault-notes.md（ADR 0035・Gotcha・session）
- [x] 全体差分の評価（3 周）
  - R1（snap-all-1 `388ab8a`）**REVISE** MAJOR 2：report の null 0 の相対値の列数の誤記（20 → 18）、vault-notes に session が無い → 直した（あわせて feature_pre_filter の未確認を要判断 1 に追記）
  - R2（snap-all-2 `4a90207`）**REVISE** MAJOR 1：足した session 節の「見積もりが外れた原因」（parquet と HTML の差）が plan の前提（parquet 57 ファイル/秒）と食い違う → 本当の原因（s13 の Defender の冷えた読み込みの速さを当てはめて多めに置いた）に直し、report の「見込みとの違い」も同じに
  - R3（snap-all-3 `27979ff`）**APPROVE**（`review-code-all-3.md`）。コミット前に report の「偵察の速さに近かった」を「同じかそれ以上（毎秒 90 前後）」に精度だけ修正
- [x] 最終の検証ゲート：ruff check exit 0、ruff format --check exit 0（274 files）、pytest 1 回目 1 failed（`tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it`、既知の os.replace のまれな失敗。s11・s12・s14 に続き 4 回目、lzh.py は無変更。エラー文は取り損ねた）→ 単体 48 passed、全体の再実行 **1298 passed / 1 skipped**
- [x] コミット・push（このファイルを含めて 1 コミットで feature/boatev に push。コミット後にこのファイルは書き換えない）

## 次にやること

なし（完了）。次は利用者が要判断 1 を決めて `boatev train`

## 要判断

1. 学習期間に直前情報ページ由来の行が 2023-12-09 の 4 レース 24 行だけある（s02 の事前確認のページ）。展示進入・チルト・部品交換は train でこの 24 行にしか値が無い。選択肢 (a) 今のまま (b) 推奨：学習で外す (c) 2024-07 より前の page を使わない（features 再実行）。本タスクの範囲では何も変えない（次の train の前に利用者が決める）

## 既知の妥協

なし

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §3 の 1〜9（符号 一般=0〜SG=4、null は null のまま、未知はその日のエラー、grade は数値でカテゴリにしない、MODEL_FEATURES＝FEATURE_COLUMNS、today は build_day の符号、並行しない、版 "1" を退避、テスト期間はメタデータだけ）
- 評価の主な指摘: plan R1 MAJOR（「一般=0」の意味）、全体差分 R1 MAJOR 2（列数の誤記・session 欠落）、R2 MAJOR 1（見積もりの原因の取り違え）
- 2 周以上かかった失敗（Gotcha 候補）: 全体差分の記録の誤り（数の手書き転記、原因の取り違え）。Gotcha は「grade=0 が少なく一般戦の大半が null」を vault-notes に
- flag によるモデル切り替え: なし
- features 全期間は 318.9 秒（plan の見込み 1 時間程度）
