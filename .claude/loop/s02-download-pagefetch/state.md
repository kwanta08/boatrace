---
task: s02-download-pagefetch
plan: max
updated: 2026-12-09
---

# s02-download-pagefetch（ROADMAP フェーズ 2 download ＋ フェーズ 3 pagefetch）

このファイルだけで再開できるように保つ。項目が終わるたびと、サブエージェントを呼ぶ直前に更新する。

## パス
- REPO: C:/Users/81901/boatrace（このPC = 実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev
- WORK: .claude/loop/s02-download-pagefetch（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md）
- ROADMAP: .claude/loop/ROADMAP.md、偵察の共通要点: .claude/loop/context.md（開発PC 前提の値は読み替える）
- 仕様: docs/spec.md「前提と制約」「データソース」「データ仕様」「システム構成」「実装順序」3・4
- ルーブリック: C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md / rubric-code.md
- VAULT: このPCの C:/Users/81901/ClaudeVault/ClaudeVault には boatrace プロジェクトが無い（s01 の ADR/Gotcha は開発PC の Vault）。リポジトリ外なので書かず、記録の下書きを WORK/vault-notes.md に置く

## 検証コマンドと前提
- PY: .venv/Scripts/python.exe（3.14.6、作成済み。再作成しない）。config.yaml は作成済み（role: exec、sevenzip: C:/Users/81901/AppData/Local/boatev/full/7z.exe）。role と sevenzip は変更しない
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short
```
- 開始時点: ruff 2 本クリア、pytest 149 passed / 2 skipped（tests/fixtures/real 不在分）
- **pytest の回避策（2026-12-09 判明）**: 素の `-m pytest` は全テスト通過後の終了処理で PermissionError（終了コード 1）。13:09 の昇格実行が残した `%TEMP%/pytest-of-81901/pytest-current`（unlink 不可）と `REPO/.pytest_cache`（読めない）が原因で、解凍 TXT と同じ「昇格プロセス＋tempfile の保護 DACL」。削除には昇格が要る → 要判断。ループ内の判定は次で行う（テスト内容は同じ）:
  `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base`

## 進捗
- [x] 偵察（下の「偵察で分かったこと」）
- [x] plan → plan.md（status: approved）
- [x] plan 評価（3/3 周、R1 REVISE MAJOR 2 → R2 REVISE BLOCKER 1 → R3 APPROVE）
- [x] W1 基盤（解凍の ACL 修正・取得ロック）— 実装 DONE（160 passed / 2 skipped）/ コード評価 1/3 周 APPROVE
- [x] W2 download — 実装 DONE（183 passed）/ コード評価 2/3 周（R1 REVISE BLOCKER 1 MAJOR 2 → R2 APPROVE）
- [x] 実サイトで download（2026-12-02〜08）：14 リクエスト・エラー 0・33.6 秒・終了 0。12-08 の読めない TXT も通常権限で上書きできた。2023-12-09 / 2025-12-09 / 2026-11-09 は解凍のみ（リクエスト 0）で 6 件とも読めるように。12-02〜07 の再実行は 12 件飛ばし・リクエスト 0
- [x] 実サンプルを tests/fixtures/real/ にコピー（lzh: b231209・b261208・k261208、pages: odds/beforeinfo の 20261208/03_01・03_12、20231209/01_01。名前は 2 桁）→ 実ファイルのテスト 3 件が skip されずに緑（残る skip 1 件は s01 の既存テストが開発PC 固有の b261001.lzh を名指し）
- [x] W3 ページ共通化と保存名（pages.py / schedule.py / precheck 移行）— 実装 DONE / コード評価 2/3 周（R1 REVISE MAJOR 1 → R2 APPROVE）
- [x] W4 odds / beforeinfo — 実装 DONE（260 passed）＋移行エラーを終了コードに反映する小修正（262 passed）/ R1 REVISE（MAJOR 1：連続失敗の分類のテスト）→ implementer 修正＋本体判断（移行中の Ctrl-C も 130、見出し 0 件・開催場なしの B はエラー）、download 側の同種テストも強化（275 passed / 1 skipped）/ R2 APPROVE
- [x] 実サイトでページ取得：
  - 2026-12-08 odds・beforeinfo（--jcd 03,05 --rno 1,12）：旧名の移行 改名 16・衝突 0・エラー 0（32 件のまま、旧名 0）、4 件とも飛ばし・リクエスト 0
  - 2026-12-07 odds（--jcd 03,07 --rno 1,12）：ちょうど 4 リクエスト・4 保存・14.4 秒（平均 3.6 秒）、beforeinfo：4 リクエスト・4 保存・16.4 秒（平均 4.1 秒）→ 合格。12-07 と 12-08 の 03 R1 はサイズが同じだったが md5 とオッズ値が異なり別ページ（テンプレート共通の偶然）
  - **上限超過（本体の操作ミス）**：再実行の確認で範囲を `--from 2026-12-07 --to 2026-12-08 --jcd 03,07` にしてしまい、12-08 の未保存だった場 07 の R1・R12 を odds・beforeinfo 各 2 件（計 4 リクエスト）余分に取得。ページの実取得は合計 12 リクエスト（ブリーフ上限「1 日分・2 場」を超過）。間隔 3 秒以上・直列は守られている（平均 4.7〜5.2 秒）。以後、実サイトへのリクエストは出していない
  - 同じ範囲（12-07 のみ）の再実行は odds・beforeinfo ともリクエスト 0・飛ばし 4
- [x] 全体のテスト（ruff 2 本クリア、275 passed / 1 skipped、回避策付き。素の pytest は全件通過後に終了処理で終了コード 1）と全体差分の評価（1 周 APPROVE。補足の ROADMAP の記述ずれを修正）
- [x] ROADMAP 更新（フェーズ 2・3 完了、s02 申し送り）、記録（vault-notes.md）、report.md
- [x] コミット f1bbdb4（feature/boatev）、push 成功（origin/feature/boatev = f1bbdb4）。このPCは git の user.name / user.email が未設定だったので、設定は変えず `git -c` で既存コミットと同じ作成者（kwanta08）を指定した

## 偵察で分かったこと（2026-12-09）
- 既存: fetch.py（RateLimiter・Fetcher、get_page は role≠exec で PageFetchForbidden）、lzh.py（download_lzh / extract_lzh）、precheck.py（page_url / page_path / venues_from_b_text を持つ）、cli.py（precheck のみ実装、他は「未実装」で終了 2）
- **解凍ファイルが読めない**: precheck が作った data/raw/{B,K}/*/[BK]*.TXT 8 件が、このセッション（Medium・非昇格）から PermissionError。原因: extract_lzh が `tempfile.TemporaryDirectory` を作業ディレクトリに使い、Python 3.13+ の Windows は mkdtemp(0o700) に保護 DACL `D:P(A;;FA;;;OW)(A;;FA;;;SY)(A;;FA;;;BA)` を付ける。中のファイルは os.replace 後もその DACL のまま。precheck を昇格プロセスで実行したため所有者が BUILTIN\Administrators になり、OWNER RIGHTS が利用者に効かない（ディレクトリ 202612 の所有者も BA）。素の mkdir の作業ディレクトリなら継承 ACL になることを一時フォルダで確認済み → W1 で修正、実データも download で解凍し直して解消
- B ファイル: NFKC 後、`NNBBGN` ブロック内の行頭 ` 1R  ...  H1800m  電話投票締切予定10:47` でレース番号が拾える（1R〜9R は生で全角スペース＋全角数字）
- 保存済みページ: UTF-8。title は単勝が「オッズ（単勝・複勝）｜BOAT RACE オフィシャルウェブサイト」、直前情報が「直前情報｜BOAT RACE オフィシャルウェブサイト」。precheck 分 32 件、名前は `<jcd>_<rno>.html`（rno 0 埋めなし）→ 2 桁へ移行する

## 次にやること
- なし（タスク完了。フェーズ 4・長期取得には進まない）。利用者は要判断を確認する

## 要判断
- 1 点の上限額（spec「決めること」、s01 から継続）。config.example.yaml の betting.bet_cap_yen は仮置き 1000
- Vault 記録の転記先（このPCの Vault に boatrace プロジェクトが無い）。下書きは vault-notes.md
- このPCの git に user.name / user.email が未設定（コミットは `git -c` で既存コミットと同じ作成者を指定した）。恒久的に設定するか
- 昇格した端末で `%TEMP%\pytest-of-81901` と `C:\Users\81901\boatrace\.pytest_cache` を削除する（13:09 の昇格実行の残骸。消すまで素の pytest は終了処理で終了コード 1）

## 既知の妥協
- tests/test_cli.py の日付境界のテスト 3 本はテスト側と CLI 側で別々に `dt.date.today()` を呼ぶので、0 時をまたぐ瞬間に落ちうる（W2 R2 の参考）

## モデル割り当て
- plan plan-reviewer opus/high R1 REVISE（MAJOR 2）/ R2 REVISE（BLOCKER 1）/ R3 APPROVE
- W1 implementer sonnet/medium → DONE。code-reviewer opus/high R1 APPROVE（修正前に落ちることを再現）
- W2 implementer sonnet/medium → DONE → R1 REVISE（D8 のテストが config 不在で 2 になっているだけ / Ctrl-C の .part の assert が空振り / CLI 配線のテストなし）→ implementer 修正 → R2 APPROVE（変異で検出を確認）
- W3 implementer sonnet/medium → DONE → R1 REVISE（ロック中に移行しないことのテストなし）→ implementer 修正（＋移行の OSError を結果に集める）→ R2 APPROVE
- W4 implementer sonnet/medium → DONE → 本体判断の小修正（移行エラーを終了コードに）→ R1 REVISE（連続失敗の分類のテスト）→ implementer 修正＋本体判断 2 点 → R2 APPROVE（変異 13 件すべて検出）
- 全体 code-reviewer opus/high R1 APPROVE
- サブエージェントの並行：W1 評価 ∥ W2 実装、W2 評価 ∥ W3 実装、W3 評価 ∥ download 実地確認、W3 R2 評価 ∥ W4 実装

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan.md 参照（保存名 2 桁、ページは今日不可、download は古い順・ページは新しい順、B から対象レース、title だけの形チェック、連続 5 件で打ち切り、経路ごとのプロセス間ロック、終了コード 0/1/2/130）
- 評価の主な指摘: plan R1 — pytest の tmp_path は基準ディレクトリが 0o700（保護 DACL）なので ACL テストが修正前でも緑になる / page 側のロックのテストが無い。R2 — B の 1R〜9R 見出しは全角スペース始まりで「行頭 NR」だと抜ける、緩めた実ファイルテストで検出できない。W2 R1 — テストの検出力（config 不在で 2、書き込み前の中断、CLI 配線）。W3 R1 — ロック中に移行しないことのテスト
- 2 周以上かかった失敗（Gotcha 候補）: 解凍した TXT が別の権限レベルから読めない（tempfile の保護 DACL）。pytest の .pytest_cache・basetemp も同じ原因で昇格実行の残骸が通常権限から触れない
- flag によるモデル切り替え: なし
