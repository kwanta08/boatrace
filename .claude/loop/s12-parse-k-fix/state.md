---
task: s12-parse-k-fix
updated: 2026-12-21（完了）
---

# s12-parse-k-fix（K パーサー未対応表記の修正：不成立・特払い・着 L/K/00・レース不成立・データ未登録の場）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準 1〜6（全期間 `boatev parse` を 2,535 日エラー 0・exit 0、PARSE_VERSION "3"、実サンプルの fixture テスト、修正前 1,656 日との差分要約、ruff・pytest 緑、コミット・push・ROADMAP・vault-notes）
- 不変条件（brief.md「不変条件」の要約）:
  - pageparse / features / train / backtest / today を実行しない。取得コマンド（download / odds / beforeinfo / precheck）も実行しない
  - テスト期間（2025-07〜2026-06）で学習・評価・バックテストをしない（parse で processed を作るのは予定どおり）
  - main へマージしない。データ・モデルを公開しない。pickle を使わない
  - 修正後に未知の表記が残れば分類し、同じ意味の系統なら追加対応。意味の決めが要る新しい表記は要判断に積む
  - 取得・解凍・pytest を昇格した端末で走らせない（本体は IsInRole(Administrator)=False を確認済み 2026-12-21）。`.venv` を再作成しない。config.yaml の sevenzip を変えない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `bd6bbee`）/ このPC: DESKTOP-76T1CQK（実行PC、data/raw に全期間の B/K）
- WORK: `.claude/loop/s12-parse-k-fix/`（brief.md / state.md / plan.md / review-plan-N.md / review-code-*.md / report.md / vault-notes.md）
- ROADMAP: `.claude/loop/ROADMAP.md`
- 仕様: `docs/spec.md`（データ仕様）。s03 の申し送り（ROADMAP「s03-parse で済んだこと」）
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer,plan-reviewer,code-reviewer}.md`（プロジェクト定義が優先。implementer=sonnet/medium、reviewer=opus/high）。`CLAUDE_CODE_SUBAGENT_MODEL` は未設定を確認
- VAULT: このPCでは ClaudeVault を使わず、`vault-notes.md` に転記用の記録を書く（s02〜s11 と同じ）
- 偵察のスクリプトと出力（リポジトリ外・一時）：`C:/Users/81901/AppData/Local/Temp/s12/`（errcat / scan / scan2 / scan3 / scan4 / locate の .py と .txt）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14）。非昇格端末
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s12
```
- basetemp の分離：本体 `boatev-pytest-base-s12`、implementer は `boatev-pytest-impl-s12-<W>`
- 開始時点ベースライン（2026-12-21 確認、brief と一致）：HEAD `bd6bbee`、作業ツリーは未追跡 `.claude/loop/s12-parse-k-fix/` のみ。ruff check exit 0 / ruff format --check exit 0（214 files）/ pytest **1158 passed, 1 skipped**（86 s）
- ruff format は `.claude/loop/` の Markdown も数える（評価ファイルを書くたびに件数が増える）。Markdown も `ruff format --check` に通る形で書く

## 進捗

- [x] ベースライン確認（一致）
- [x] 偵察（brief・ROADMAP・parse.py・parse_k.py・parse_b.py・history/pageparse/pagecheck/train/backtest/betslog の該当箇所、parse-long.log、全 K・B の表記の棚卸し）
- [x] plan → plan.md（revision 1）
- [x] plan 評価 3 周 → **APPROVE**（1 周目 REVISE MAJOR 1：未登録の場を要判断に回していない・today への影響 → (a) 過去データは仮決めで飛ばし、当日運用は要判断・pin テスト。2 周目 REVISE MAJOR 1：警告は書き出した回だけ → (a) 明記と 2 回目の prepare の pin。3 周目 APPROVE、付帯 1 点を追記して revision 4・approved）。根拠はすべて本体がコードで確認（事実どおり）
- [x] W1 要約表と払戻（不成立・特払い・単勝の同着 1 行）（基点 tree = HEAD `bd6bbee`）— 実装 DONE（snap-1 `486f0d9`、本体再実行 1181 passed / 1 skipped）→ R1 REVISE（MAJOR 1：不成立・特払いの行の後の同じ券種の払戻行を通す。根拠確認済み、(a)）→ 修正（snap-2 `0386726`、本体再実行 ruff 2 本 exit 0・**1185 passed / 1 skipped**）→ **R2 APPROVE**（`review-code-W1-2.md`。全 K で修正前と退行 0、通るのは 2,315 ファイル、残りは W2・W3 の表記）
  - implementer の仮決め：同じ券種の行が 2 回（不成立・特払いの重複、通常の後に特払い）は ParseError／要約表の継続行でも不成立・特払いを受ける（同じ券種の重複は ParseError）／突き合わせは要約表の 4 券種だけ／W2 で「レース不成立なら 4 券種とも不成立と見なす」を足す必要がある
- [x] V1 の準備：修正前の出力を `data/backup/s12-before/processed/{races,entries,results,payouts}/`（各 1,656 ファイル、123 MB、全部 parse_version "2"）に退避。差分スクリプト `diff_processed.py` を書き、退避と現在の出力で 1,656 日 × 4 テーブルすべて一致を確認（ruff 2 本を通す）
- [x] W2 結果行（着 L・K・00）とレース不成立（基点 tree `0386726`）— 実装 DONE（snap-1 `2d7bd10`、本体再実行 ruff 2 本 exit 0・**1201 passed / 1 skipped**。1 回目の全スイートで `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が WinError 5 で落ち、単体 5/5 通過・2 回目の全スイート緑。lzh.py は無変更）→ **R1 APPROVE**（`review-code-W2-1.md`。全 K で退行 0、残るのは未登録の場 61 ファイルだけ、件数は棚卸しと一致）。軽微な所見 3 点は W3 で同時に入れる（plan §5 W3 に追記）
  - implementer の仮決め：レース不成立のレースは着 01〜06 が 1 艇でもあれば ParseError、着 00 や F の艇数は縛らない（S だけ・00＋S の 3 レースを通すため）
- [x] W3 データ未登録の場・run_parse の表示・PARSE_VERSION "3"・実サンプルのテスト（基点 tree `2d7bd10`）— 実装 DONE（snap-1 `252ae74`、本体再実行 ruff 2 本 exit 0・**1231 passed / 1 skipped**（skip は既存の test_precheck.py:530）。実 LZH 28 本を `tests/fixtures/real/lzh/` にコピー（計 36 本）、`test_real_s12_*` 14 本が skip されずに通過）→ **R1 APPROVE**（`review-code-W3-1.md`。全 B・K を直接読んで ParseError 0、未登録 B 63・K 64）
  - 計画外の変更：`tests/test_schedule.py::test_real_b_races_consecutive_from_1` の 3 行（plan どおりに `b200803.lzh` を置くと、`b*.lzh` を全部読むこのテストが宮島 0 レースで落ちるため、文言を確かめて続ける形に）。評価は範囲内と判定（任意の改善：`parse_b(...).unpublished_venues` で確かめる方が厳密）
  - implementer の仮決め：未登録判定は空白をすべて除いて場名を比べる／文言が B・K で逆・場名違い・他の行が混じるブロックは通常のブロックとして読み従来どおり ParseError／today の pin テストの合成 K(D−1) は K260115.TXT の日付行を `2026/ 1/14` にして末尾に未登録ブロックを足す
- [x] 全体のテストと全体差分の評価 — 全体 ruff 2 本 exit 0・1231 passed / 1 skipped（W3 後の本体再実行）。全体差分 `bd6bbee..252ae74` → **APPROVE**（`review-code-all-1.md`。合成 K を下流に通して確認。所見：history の 1 着率の分母、betslog.py:628-631 のコメントが古い、ROADMAP 75 行目が古い → ROADMAP に注記・申し送り）
- [x] V1 全期間 parse（退避 `data/backup/s12-before/processed/` → 2026-12-21 16:28〜16:30 実行 → **exit 0、対象 2535 / 書き出し 2535 / エラー 0、未登録 64 場日**、ログ `data/backup/s12-parse.log`）→ 差分 `diff_processed.py`（出力 `data/backup/s12-diff.txt`）：修正前 1,656 日は 4 テーブルとも完全一致、新しい 879 日の新表記の件数は棚卸しと全項目一致
- [x] ROADMAP・report.md・vault-notes.md（ROADMAP：フェーズ表の parse の行、s03・s11 節の注記、s12 節、ループ外 3 項目）
- [x] コミット・push（このファイルを含めて 1 コミットで feature/boatev に push。コミット後にこのファイルは書き換えない）

## 次にやること

- コミット・push の後は無し（s12 完了）。次はループ外：要判断 2 件（未登録の場の当日運用、特払いの下流）と、全期間の pageparse → features → train → valid のバックテスト（利用者）
- スナップショットの取り方（s11 と同じ）：一時 index（`GIT_INDEX_FILE` を一時パスにして `.git/index` をコピー → `git add -A` → `git write-tree`）で現在の作業ツリーを tree にする。本物の index・作業ツリーは変えない。code-reviewer には `git diff <基点 tree> <snap tree>` を渡す

## 要判断（report に載せる候補）

1. データ未登録の場の当日運用での扱い（plan 仮決め 1 の選択肢 (1)〜(3)）。過去データの parse は仮決めで「その場の行を作らず警告」
2. 特払いの下流（backtest・today）の扱い（plan 仮決め 4）：単勝特払い 282 レースで、1 着以外の艇への単勝の払戻（一般的な規則では 70 円）が backtest では 0 円になる
3. 退避データ `data/backup/s12-before/`（123 MB）の削除可否（このタスクでは消さない）

## 既知の妥協

（なし。plan §1・仮決め 1 の「全 LZH は 2026-12-09 の取得」は正確には 2026-12-09〜10（report・ROADMAP は訂正済み、承認済み plan は書き換えない））

## 発見（完了報告と session ログに転記する）

- ブリーフの数の訂正：parse-long.log の最終行は「対象 2535 日 / 書き出し 1646 / 飛ばし 10 / エラー 879」。ブリーフの「889 日がエラー」は 2535 − 1646 で、飛ばし 10 日（以前の実行で書き出し済み）を含む。出力のある日は 1,656 日で一致
- エラーの内訳（ログ、日の最初のエラーだけ）：要約表の行の形 326 / 払戻行の形 229 / レース見出しの形（要約表の「NR 不成立…」）176 / 着 L と進入 81 / **B の開催名が無い 60** / 着 K と展示タイム 4 / 単勝の払戻行の形 2 / 場に要約表が無い 1
- ブリーフに無かった表記（棚卸しで判明）：
  - **データ未登録の場**：B「この場のデータ更新は、いましばらくお待ちください。」63 場日、K「データは、この場の全レース終了後に登録されます。」64 場日。B の 63 場日はすべて K も未登録。K だけ未登録は 2026-05-16 尼崎の 1 場日（B はある）
  - **単勝の 1 着同着が 1 行に 2 艇**（`単勝 1 110 2 100`）3 件
- 要約表の券種の帯：既存の帯（文字位置 24/41/57）は NFKC 後の文字位置で決めている。「不成立」「特払い」は全角 3 文字（cp932 で 6 バイト）なので、後ろのトークンが 1 つにつき 3 文字左にずれる。**表示幅（全角 = 2）で数えると、全 2,535 ファイルで要約表の 不成立・特払い と詳細の券種ごとの表記が 1 件も食い違わない**（scan4）。特払いは 2連単の帯 2・2連複の帯 16 だけ
- 特払いの実例（2024-07-10 丸亀 1R）：1 着 6 号艇・2 着 5 号艇で 2連単・2連複とも特払い、複勝の行は 5 号艇だけ。特払い＝その勝式の的中者なし、と読める（下流の扱いは要判断候補。plan「仮決め」）
