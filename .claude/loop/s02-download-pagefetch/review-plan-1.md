---
round: 1
reviewer: plan-reviewer (opus/high)
verdict: REVISE
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| ROADMAP 2-① 日付範囲・2 秒・直列・保存・飛ばし・再開・当日前日の再取得 | W2（D1〜D5） | test_download.py の各テスト | 可 |
| ROADMAP 2-② 7z を config のパスで呼ぶ、無ければ明示エラー | W2（D1・D7） | `test_missing_sevenzip_exit_2_before_any_request` | 可 |
| ROADMAP 2-③ 2 秒間隔をモックで確かめる、合成 B/K | W2（D2） | `test_lzh_intervals_at_least_2_sec_across_dates` | 可（合成 B/K は brief が「済み扱い」） |
| D9 解凍した TXT が継承 ACL を持つ | W1 | `test_extracted_file_inherits_acl` / `test_extract_does_not_use_tempfile_dirs` | 不十分（指摘 1） |
| D10 経路ごとの排他ロック | W1・W2・W4・W3（precheck） | `test_fetch_lock_*`、`test_download_exits_1_when_locked` | 一部のみ（指摘 2） |
| ROADMAP 3-① 場・日付・R の指定、3 秒、生 HTML の保存、再開 | W3・W4（P1〜P5、P8） | test_pagefetch.py / test_pages.py / test_schedule.py | 可 |
| ROADMAP 3-② 事前確認スクリプト | s01 で済み | 既存の test_precheck.py | 可 |
| ROADMAP 3-③ 取得時間の実測 | W4（P6） | `test_summary_reports_counts_and_timing` と実サイト確認 | 可 |
| brief：page_url / page_path の共通化、保存名の決定と移行、PageFetchForbidden 維持 | W3（P9・P10）、W4（P7） | `test_page_url_and_path`、`test_migrate_*`、`test_dev_role_exits_2_without_requests`、`test_page_fetch_refused_on_dev` | 可 |

## 指摘

### [MAJOR-1] D9 の ACL テストは修正前のコードでも緑になる
- 該当：D9 の `test_extracted_file_inherits_acl`（解凍後のファイルを icacls で見て継承 ACE `(I)` があること）
- 理由：pytest 9.1.1 は基準ディレクトリを mode=0o700 で作る（`_pytest/tmpdir.py`）。Python 3.14 の Windows ではそこに保護 DACL が付くので、`tmp_path` の下では修正前の `tempfile.TemporaryDirectory` 経由のファイルにも `(I)` が付く
- 示し方：`icacls %LOCALAPPDATA%\Temp\pytest-of-81901` は SYSTEM / Administrators / OWNER RIGHTS の (OI)(CI)(F) のみ（保護）。0o700 の親の下で修正前・修正後の手順を試すと icacls の結果が同一。親が普通のディレクトリのときだけ差が出る。`test_extract_does_not_use_tempfile_dirs` は見分けられるが、`os.mkdir(mode=0o700)` で書けばすり抜ける
- 選択肢：(a) out_dir に目印 ACE（`icacls <out> /grant *S-1-5-32-545:(OI)(CI)(R)`）を付け、解凍後のファイルにそれが `(I)` で入ることを見る (b) out_dir を pytest の基準ディレクトリの外に作る

### [MAJOR-2] odds / beforeinfo / precheck がロックを使うことを確かめるテストが無い
- 該当：D10、W4「D10（page 側）」、W3 の precheck「ロック lzh・page」
- 理由：D10 のテストはロック自体と download 側だけ。`run_pagefetch` や precheck がロックを取り忘れても全テストが緑
- 選択肢：test_pagefetch.py に odds・beforeinfo の両方で「page ロック保持中は終了 1・リクエスト 0・保存も移行もしない」、test_precheck.py に「lzh か page が取られていれば終了 1・リクエスト 0」。W4 の処理順（role → ロック → 移行）もテストで確かめる

## 確認できなかったこと
- 所有者が Administrators の読めない TXT を通常権限の `os.replace` で上書きできるか（一時ディレクトリの自分所有ファイルでは成功。実ファイルは未確認。失敗時の代わりの手順が plan に無い）
- B の実ファイルのレース見出し行（実 TXT は読めず、fixtures/real も無い）。実ファイルテストの「全場 1〜12R」前提は 12R 未満の場で落ちうる
- ページの title（保存済み 2 件で確認済み。存在しないレースのページが同じ title かは不明、仮決め 6 で受け入れ済み）
- `msvcrt.locking` が同一プロセスの 2 つ目のハンドルも締め出すこと（一時ディレクトリで確認済み、Errno 13）。`fcntl.flock` 側は未確認
- 既存 ADR 0001・0002 はこのPCから読めない

## 本体の確認（2026-12-09）
- MAJOR-1：`icacls ...\Temp\pytest-of-81901` が保護 DACL（継承なし、SYSTEM/BA/OW）であること、`_pytest/tmpdir.py` の mkdir(mode=0o700) を確認。根拠は事実 → plan の D9 を修正
- MAJOR-2：plan の D10・W3・W4 にページ側のロックのテストが無いことを確認 → D10 に追加
