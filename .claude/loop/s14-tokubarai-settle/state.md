---
task: s14-tokubarai-settle
updated: 2026-12-22 10:00（完了）
---

# s14-tokubarai-settle（単勝特払いのレースは全艇 70 円で精算）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準（ruff 2 本・pytest 緑（開始時 1,273 passed / 1 skipped）、特払いのレースで 1 着艇・他艇とも 100 円あたり 70 円で精算されることを backtest / today の両経路でテスト（実サンプル含む）、通常レースの精算は不変、コミット・push・ROADMAP s14 節と s13 要判断の決定・report.md・vault-notes.md）
- 不変条件：
  - features / train / backtest / today / 取得コマンド（download / odds / beforeinfo / precheck）を実行しない（pytest の中で tmp_path に対して関数を呼ぶのは可）
  - テスト期間（2025-07-01〜2026-06-30）の odds_win の値を読まない（件数・エラー有無は可）。payouts もテスト期間は件数だけ
  - today T-5 の 0.0 対応・PAGEPARSE_VERSION の変更・pageparse の再実行はしない。退避データは消さない。main へマージしない
  - `.venv` を再作成しない。config.yaml を変えない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `018ee7f`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s14-tokubarai-settle/`（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md）
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer,plan-reviewer,code-reviewer}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s13 と同じ）
- 偵察のスクリプトと出力（リポジトリ外・一時）：`C:/Users/81901/AppData/Local/Temp/s14/`（check_pay.py・check_pay.txt）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14.6）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s14
```
- basetemp の分離：本体 `boatev-pytest-base-s14`、implementer は `boatev-pytest-impl-s14-<W>`
- 開始時点：HEAD `018ee7f`、作業ツリーは未追跡 `.claude/loop/s14-tokubarai-settle/` のみ。ruff check exit 0 / ruff format --check exit 0（251 files）/ pytest **1273 passed, 1 skipped**（75 s。brief と一致）

## 偵察の要点

- 精算の経路：backtest は `backtest.resolve_win_payout_yen`（レースの win 払戻の全体 `RaceData.win_payouts_by_boat` を渡す。3 戦略とも）。today は `betslog.settle_rows`（買った艇の払戻だけ `{boat: per100}` を渡す、`win_payout_per100` に per100 を保存）と `today._placed_payout`（`--record` で精算済みの行の実購入払戻を行の `win_payout_per100` から再計算）。どちらも `backtest._extract_win_payouts` で payouts を読む
- 実データの件数（`check_pay.txt`、テスト期間は件数だけ）：単勝特払い（win 70）282 レース（train 214・valid 28・test 28・post 12）、70 と他の win 行の混在 0、70 以外の 100 円未満 0、null 0、70 以外の最小は 100（テスト期間以外）
- 2024-07-01 以降の 68 レースは 1 着艇の単勝が 0.0（odds_win の行なし）→ backtest では `incomplete_odds` で除外（s13 要判断 1 の決定で現状維持）。today は T-5 の 0.0 で「読めない」。よって valid / test の数値は本修正で変わらない見込み
- 実サンプル：`tests/fixtures/real/lzh/k200106.lzh`（2020-01-06 児島 1R `202001061601`、1 着 4 号艇・2 着 1 号艇、全艇 status なし、単勝特払い 70）。`test_parse_real.py::test_real_s12_tokubarai_win` で parse は確認済み
- 既存テストの win 払戻はすべて 100 以上（70 や 1〜99 を使うものは無い）
- このPCに bets_log（`data/today/`）は無い

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 1、draft）
- [ ] plan 評価（1 周目 REVISE：BLOCKER 1＝brief の受入基準「コミット・push・vault-notes.md」に対応する行と work-item が無い。plan を grep して事実どおり → revision 2（A11・W5 を追加、spec.md:84 の文言に当日の「欠場」表記を追加）。2 周目 **APPROVE**（`review-plan-2.md`）。plan approved・revision 2）
- [x] W1 backtest（判別・resolve・検査・合成テスト）（基点 = HEAD `018ee7f`）— 実装 DONE（snap-W1-1 `b64a1aa`、本体再実行 ruff 2 本 exit 0・**1277 passed / 1 skipped**）→ **R1 APPROVE**（`review-code-W1-1.md`。新テスト 3 件は元のコードで落ちることを reviewer が確認）
- [x] W2 today 経路（基点 tree = snap-W1-1 `b64a1aa`）— 実装 DONE（snap-W2-1 `b64d01d`、本体再実行 ruff 2 本 exit 0・**1279 passed / 1 skipped**）→ **R1 APPROVE**（`review-code-W2-1.md`。変更を 1 つずつ戻すと新テスト 2 本が落ちることを reviewer が確認）
- [x] W3 実サンプルテスト（基点 tree = snap-W2-1 `b64d01d`）— 実装 DONE（snap-W3-1 `045c20d`、本体再実行 ruff 2 本 exit 0・**1282 passed / 1 skipped**、`tests/test_tokubarai_real.py` 3 件 skip なし）→ **R1 APPROVE**（`review-code-W3-1.md`。018ee7f や特払いの分岐を外したコードで落ちることを reviewer が確認。注意：実サンプルテストは config.yaml の tools.sevenzip 頼み）
- [x] W4 文書（本体）：`docs/spec.md:84-85`（欠場の判別の訂正＋単勝特払いの精算規則）、ROADMAP（フェーズ 10・11 の状態欄、s14 節、ループ外の特払い・s13 要判断 1〜3・退避データ）
- [x] 全体差分 W1〜W4（`018ee7f..6bd715b`＝snap-all-1、ROADMAP を含む）→ **R1 APPROVE**（`review-code-all-1.md`。3 経路（backtest の resolve・settle_rows・_placed_payout）に同じ入力を与えて一致、W4 の文書の数字・関数名も確認）
- [x] 最終の検証ゲート：ruff check exit 0、ruff format --check exit 0（コミット時 262 files。.md も数える）、pytest **1282 passed / 1 skipped**
  - implementer の仮決め：`_cfg` で models_dir・reports_dir も tmp に。2R の通常レースの確認は単勝辞書の最初の要素を 1 着艇とみなす（同着なしの前提、払戻の実値は固定しない）
  - implementer の仮決め：中止のレースは win_payouts が空なので特払いにならず per100 null・refund（従来どおり）。A7 は 1 レース 1 行の前提に合わせて特払いの 2 レース（他艇・1 着艇）に分けた
  - implementer の仮決め：resolve は辞書全体を検査（買っていない艇の不正値も BacktestDataError）。`_extract_win_payouts`・`_validate_race_data` は helper の例外を race_id 付きで包み直す
  - implementer の 1 回目の全体実行で `test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が os.replace の PermissionError で落ち、再実行で通過（s11・s12 に続く既知のまれな失敗、lzh.py は無変更）
  - スナップショットの作り方：`GIT_INDEX_FILE=<tmp> git add -A`（data/ などは .gitignore）→ `git write-tree` → `git commit-tree -p HEAD` で作業ツリーを変えずにコミットオブジェクトを作り、評価に渡す差分の基点にする
- [x] ROADMAP・report.md・vault-notes.md
- [x] コミット・push（このファイルを含めて 1 コミットで feature/boatev に push。コミット後にこのファイルは書き換えない）

## 次にやること

なし（完了）。

## 要判断

なし

## 既知の妥協

なし

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §3 の 1〜6（is_hit は 1 着艇だけ、判別は 1 艇だけで 70、返還が先、per100 は返還の艇も 70、settle_rows は辞書全体、通常の精算として数える）
- 評価の主な指摘: plan 1 周目 BLOCKER 1（brief の受入基準「コミット・push・vault-notes.md」の行が無い）。コード評価は指摘 0
- 2 周以上かかった失敗（Gotcha 候補）: なし。Gotcha は「特払いで他艇の払戻が 0 円」を vault-notes に
- flag によるモデル切り替え: なし
- valid / test の数値は変わらない見込み（2024-07 以降の特払い 68 レースは 1 着艇 0.0 で incomplete_odds 除外）
