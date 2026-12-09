---
task: s02-download-pagefetch
status: approved
risk: mid
---

# plan — s02-download-pagefetch（ROADMAP フェーズ 2 `download` ＋ フェーズ 3 `pagefetch`、spec「実装順序」3・4）

仕様の正は `docs/spec.md`。該当節：「前提と制約」（アクセス頻度、開発・実行環境）、「データソース」、「データ仕様」（race_id、同じ日の再取得は上書き）、「システム構成」（コマンド表）、「実装順序」3・4・5。リポジトリ規約は `CLAUDE.md`、フェーズの受入基準と s01 の申し送りは `.claude/loop/ROADMAP.md`、今回の依頼は `.claude/loop/s02-download-pagefetch/brief.md`。

このPCは実行PC（`config.yaml` は role: exec）。テストはネットワークに出ない（`requests.Session` を偽物に差し替える）。

## 既存コードの前提（実在を確認済み）

- `boatev/fetch.py`：`RateLimiter`（開始時刻から間隔を測る、初回は待たない、clock/sleep 注入可）、`Fetcher`（`get_lzh` / `get_page`、種別ごとの limiter、`get_page` は role≠exec で `PageFetchForbidden`、`from_config(cfg, session, clock, sleep)`）
- `boatev/lzh.py`：`lzh_url` / `lzh_path` / `download_lzh(fetcher, base, data_dir, kind, date, force)`（取得済みスキップ、`-lh?-` 確認、一時ファイル＋`os.replace`、失敗は `DownloadError(status_code)`）/ `extract_lzh(sevenzip, lzh, out_dir)`（`tempfile.TemporaryDirectory(dir=out_dir, prefix=".extract-")` に 7z で解凍してから out_dir へ移す）/ `find_sevenzip`
- `boatev/precheck.py`：`page_url` / `page_path`（`<jcd>_<rno>.html`）/ `venues_from_b_text` / `_fetch_page`（`dest.write_bytes` で直接書く）
- `boatev/cli.py`：`precheck` だけ実装。`download` `odds` `beforeinfo` は「未実装」で終了 2（`tests/test_cli.py::test_stub_exit_code` が確かめている）

## 偵察で見つけた既存の不具合（今回直す）

precheck が解凍した `data/raw/{B,K}/*/[BK]*.TXT` 8 件が、通常権限のプロセスから `PermissionError` で読めない。`extract_lzh` の作業ディレクトリが `tempfile.TemporaryDirectory` で、Python 3.13 以降の Windows は `mkdtemp`（mode 0o700）に保護 DACL（OWNER RIGHTS・SYSTEM・Administrators だけ、継承なし）を付ける。中で作られたファイルは `os.replace` で out_dir に移してもその DACL を持ったまま。precheck を昇格プロセスで走らせたため所有者が Administrators になり、通常権限の同じ利用者が読めない。素の `mkdir` の作業ディレクトリなら継承 ACL になることを確認した。spec ステップ 6 `parse` は TXT を読むので、download の解凍としてここで直す。

## 受入基準と受入テスト

### フェーズ 2 `download`

| # | 受入基準 | 受入テスト |
|---|---|---|
| D1 | `boatev download --from YYYY-MM-DD --to YYYY-MM-DD` が日付範囲（両端含む、古い日付から）の B・K の LZH を直列で取得して `data/raw/{B,K}/YYYYMM/` に保存し、7-Zip（config のパス）で同じフォルダに解凍する | `tests/test_download.py::test_range_downloads_and_extracts_b_and_k`（3 日 × 2 種 = 6 リクエスト、URL の順序、保存先、解凍関数が各 LZH で呼ばれる） |
| D2 | LZH のリクエスト開始間隔が 2 秒以上（日付をまたいでも）。1 回の実行で Fetcher は 1 つだけ作る | `test_lzh_intervals_at_least_2_sec_across_dates`（偽の時計で全リクエストの開始時刻の差 ≥ 2.0、初回は待たない）／`test_single_fetcher_per_run`（`Fetcher.from_config` の呼び出しが 1 回） |
| D3 | 取得済みは飛ばす：LZH があり、解凍した TXT（`B<YYMMDD>.TXT` / `K<YYMMDD>.TXT`、大文字小文字を区別しない）が読めるなら、リクエストも解凍もしない | `test_rerun_skips_completed_days`（2 回目の実行のリクエスト 0 件・解凍 0 回） |
| D4 | 中断後の再開：(a) LZH はあるが TXT が無い・読めない日は、取得せず解凍だけやり直す (b) Ctrl-C（KeyboardInterrupt）では途中の LZH を残さず、それまでの件数と「同じコマンドを再実行すると続きから」を出して終了コード 130 (c) 再実行で残りだけ取得する | `test_lzh_without_txt_is_extracted_without_request`／`test_unreadable_txt_is_reextracted`（読めない TXT を open の差し替えで再現）／`test_keyboard_interrupt_then_resume`（N 件目のリクエストで KeyboardInterrupt → 130、`.part` が残らない → 再実行で未取得分だけリクエスト） |
| D5 | 当日・前日分（実行時の `today` と `today-1`）は取得済みでも取り直して上書きし、解凍し直す。取り直しに失敗したら既存ファイルはそのまま | `test_today_and_yesterday_are_refetched`（today-2 は飛ばす）／`test_refetch_failure_keeps_existing_lzh` |
| D6 | HTTP 404：当日・前日なら「未公開」として数えるがエラーにしない。それより前の日付はエラー。どちらも次へ進む | `test_404_today_is_not_published_not_error`／`test_404_past_is_error_and_continues`（終了コード 1、後続の日付も取得） |
| D7 | 失敗時の扱い：取得・解凍の失敗は記録して次へ進み、最後にエラー一覧を出して終了コード 1。通信例外・HTTP 403/429/5xx が 5 件連続したら打ち切る（終了コード 1、再実行で続きから）。7z が無ければ最初のリクエストの前に終了コード 2 | `test_errors_listed_exit_1`／`test_abort_after_5_consecutive_server_failures`（6 件目のリクエストが出ない）／`test_success_resets_failure_streak`／`test_missing_sevenzip_exit_2_before_any_request` |
| D8 | 日付の検証：`--from` > `--to`、`--to` が今日より後、形式違いは終了コード 2（リクエスト 0 件） | `tests/test_cli.py::test_download_rejects_bad_ranges`（parametrize） |
| D9 | 解凍した TXT が、作業ディレクトリ由来の保護 DACL を持たず out_dir から ACL を継承する（Windows のみ） | `tests/test_lzh.py::test_extracted_file_inherits_marker_ace`：out_dir に目印の継承 ACE を付け（`icacls <out_dir> /grant *S-1-5-32-545:(OI)(CI)(R)`、BUILTIN\Users の読み取り）、subprocess.run を差し替えて `-o` の作業ディレクトリにファイルを作らせて解凍し、解凍後のファイルの SDDL（PowerShell `(Get-Acl).Sddl` か同等）に SID `BU` の **継承フラグ `ID` 付き** ACE があり、DACL が保護（`D:P`）でないこと。pytest の `tmp_path` は基準ディレクトリが mode 0o700（保護 DACL）なので、目印 ACE が無いと修正前のコードでも `(I)` が付いて見分けられない。修正前のコードではこのテストが落ちることを implementer が一度確かめる。Windows 以外は skip／`test_extract_does_not_use_tempfile_dirs`（`tempfile.TemporaryDirectory` と `tempfile.mkdtemp` を例外に差し替えても解凍できる）／既存の `test_extract_*` が全部緑のまま |
| D10 | 並列化しない（プロセスをまたいで）：取得系のコマンド（`download`・`odds`・`beforeinfo`・`precheck`）は経路ごとの排他ロック（`lzh` = LZH、`page` = オッズ・直前情報ページ）を取り、取れなければリクエスト・保存・移行をせずに終了コード 1 と理由を出す。ロックは OS のファイルロックで、プロセス終了で外れる | `tests/test_fetch.py::test_fetch_lock_excludes_second_holder`（同一プロセスで 2 つ目は `FetchBusy`）／`test_fetch_lock_excludes_other_process`（子プロセスが保持中は取れない、子の終了後は取れる）／`test_fetch_lock_channels_independent`／`tests/test_download.py::test_download_exits_1_when_locked`（`lzh` を保持した状態でリクエスト 0 件）／`tests/test_pagefetch.py::test_exits_1_when_page_locked`（odds と beforeinfo の両方で parametrize。`page` を保持した状態で終了コード 1、リクエスト 0 件、保存 0 件、旧名の移行もしない）／`tests/test_precheck.py::test_precheck_exits_1_when_locked`（`lzh` と `page` のそれぞれで parametrize。リクエスト 0 件） |

### フェーズ 3 `pagefetch`

| # | 受入基準 | 受入テスト |
|---|---|---|
| P1 | `boatev odds --from --to [--jcd 01,02] [--rno 1,12] [--force]`、`boatev beforeinfo` も同じ。対象レースはその日の B（解凍済み TXT）から決める。場 = 行頭の `NNBBGN`。レース = 場ブロック（`NNBBGN` から `NNBEND` または次の `BBGN` まで）の中で、**NFKC 正規化した行の先頭の空白（0 個以上）に続く `\d{1,2}R` の後に空白**、つまり `^\s*(\d{1,2})R\s`。実 B は 1R〜9R の見出しが全角スペース＋全角数字（生バイト `　１Ｒ`、NFKC 後 ` 1R`）、10R〜12R は行頭から `10R`（全角なら `１０Ｒ`）。`--jcd` / `--rno` は B の中からの絞り込み。日付は新しい順（spec ステップ 5「新しい日付から過去へ」）、日付内は場・R の昇順 | `tests/test_pagefetch.py::test_targets_from_b_and_filters`／`test_dates_newest_first`／`tests/test_schedule.py::test_races_from_b_text_fullwidth_headers`（合成 B に `　１Ｒ` 〜 `　９Ｒ` と `１０Ｒ` 〜 `１２Ｒ` を入れ、各場 `[1..12]` が返る。選手行 `1 3944...` や `12月` のような行はレースとして拾わない）／`test_races_from_b_text_fewer_races`（8R までの場は `[1..8]`）／実ファイルの `test_real_b_races_consecutive_from_1`（W3、skip 付き） |
| P2 | 単勝オッズ（`oddstf`）・直前情報（`beforeinfo`）ページの生バイトを `data/raw/pages/<kind>/YYYYMMDD/<jcd>_<rno 2 桁>.html` に保存。一時ファイル＋`os.replace` で書き、途中で落ちても半端なファイルを残さない | `test_saves_raw_bytes_to_padded_path`／`tests/test_pages.py::test_save_atomic_leaves_nothing_on_failure` |
| P3 | ページのリクエスト開始間隔が 3 秒以上（日付・場をまたいでも）、1 回の実行で Fetcher は 1 つ | `test_page_intervals_at_least_3_sec`／`test_single_fetcher_per_run` |
| P4 | 中断後の再開：保存済みのページは飛ばす（`--force` で取り直す）。KeyboardInterrupt で終了コード 130、再実行で残りだけ取る | `test_rerun_skips_saved_pages`／`test_force_refetches`／`test_keyboard_interrupt_then_resume` |
| P5 | 保存してよいのは HTTP 200 かつ形が合うもの（UTF-8 で読んだ本文の `<title>` に単勝は「オッズ」、直前情報は「直前情報」を含む）。それ以外は保存せずエラーに数え、次へ進む（次回の実行で取り直される） | `test_non_200_not_saved`／`test_unexpected_title_not_saved`（メンテナンス画面風の 200）／`tests/test_pages.py::test_real_pages_pass_shape_check`（`tests/fixtures/real/pages/` があれば実ページで、無ければ skip） |
| P6 | 失敗時の扱い：B が無い日・B があるが読めない日（`OSError`、`PermissionError` を含む）はエラー（`boatev download` を先に実行する案内）にして次の日へ。通信例外・HTTP 403/429/5xx が 5 件連続したら打ち切る。最後に件数（リクエスト・保存・飛ばし・エラー）と経過時間・1 リクエストあたりの平均秒を出す（取得時間の実測用） | `test_missing_b_is_error_and_next_date_continues`／`test_unreadable_b_is_error_and_next_date_continues`／`test_abort_after_5_consecutive_server_failures`／`test_summary_reports_counts_and_timing` |
| P7 | role が exec 以外なら、リクエスト・ロック・ファイル操作をせずに終了コード 2 と理由を出す。`Fetcher.get_page` の `PageFetchForbidden` も残す | `test_dev_role_exits_2_without_requests`（`requests.Session.get` を例外に差し替えても呼ばれない）／既存 `tests/test_fetch.py::test_page_fetch_refused_on_dev` |
| P8 | 日付の検証：`--to` は今日より前（今日のページは確定オッズでないので保存しない）、`--from` ≤ `--to`。違反は終了コード 2 | `tests/test_cli.py::test_pages_reject_bad_ranges`（parametrize、odds と beforeinfo の両方） |
| P9 | `page_url` / `page_path` を共通モジュール `boatev/pages.py` に移し、precheck も同じものを使う。precheck のページ保存も一時ファイル＋置換にする | `tests/test_pages.py::test_page_url_and_path`／`tests/test_precheck.py` が `boatev.pages` から import して緑（期待する保存名を 2 桁に更新） |
| P10 | 保存名を `<jcd>_<rno 2 桁>.html` に変え、既存の `<jcd>_<rno>.html`（rno 1〜9）を移行する：`odds` / `beforeinfo` / `precheck` の開始時に `data/raw/pages/{odds,beforeinfo}/<8 桁>/` の旧名を新名へ改名する。新名が既にあれば旧名は触らず衝突として表示する。何度実行しても同じ結果 | `tests/test_pages.py::test_migrate_renames_legacy_names`／`test_migrate_keeps_both_on_conflict`／`test_migrate_is_idempotent`／`test_migrate_ignores_other_files`（`01_12.html`、`.part`、8 桁でないディレクトリ） |

### 実サイトでの動作確認（本体が実行、ブリーフの上限内。テストではない）

- download：LZH は最大 1 週間分（2026-12-02〜2026-12-08、12-08 は前日なので取り直し）。解凍した TXT が通常権限で読めることを確かめる。precheck 由来の読めない TXT（2023-12-09 / 2025-12-09 / 2026-11-09）は、その日の `download` で解凍だけやり直す（リクエスト 0 件）。所有者が Administrators の読めないファイルへの上書き（`os.replace`）が通常権限で失敗した場合は、その日をエラーとして残し、昇格した端末で該当 TXT を消してから `download` を再実行する手順を state.md の要判断に積む（本体は昇格しない・ACL を書き換えない）
- pagefetch：1 日分・2 場・R 1 と 12 のみ。まず 2026-12-08 の 03,05 / R1,12（precheck 保存分、移行後に全部飛ばされリクエスト 0 件）、次に 2026-12-07 の B から 2 場 / R1,12 を `odds` と `beforeinfo` で実行し、**それぞれちょうど 4 リクエスト・4 保存（R1 と R12 の両方）であること**を合否とする。再実行でリクエスト 0 件
- 3 秒・2 秒の間隔、直列を守る。実測した 1 リクエストあたりの秒数を報告する

## 仮決めした解釈

1. **保存名は `<jcd>_<rno 2 桁>.html`（例 `03_01.html`）に揃える**：race_id（日付 8 桁＋jcd 2 桁＋rno 2 桁）の下 4 桁と同じ並びになり、`ls` の順がレース順になる。race_id = ディレクトリ名＋ファイル名の数字。却下した案：(a) 現行維持（移行は不要だが、長期取得で 10 万件規模になってから変えると移行が重い）(b) `<race_id>.html`（日付がディレクトリ名と二重）。既存 32 件のうち rno 1 の 16 件だけが改名対象。移行は改名だけで中身を変えず、逆向きの改名で戻せる（ロールバック）。外れた場合は `page_path` と移行関数の 2 か所
2. **当日・前日の再取得は LZH だけ**：spec「同じ日のデータを再取得したら上書き（当日・前日分は確定前の可能性）」。ページは今日を受け付けない（P8）ので、保存済みの過去ページは確定後のもの。今日のオッズの記録はフェーズ 11 `today` の担当
3. **download の日付範囲は古い順、ページは新しい順**：LZH は 1 年 25 分で順序は効かない。ページは spec ステップ 5 の「新しい日付から過去へ」
4. **`download` は 2 種（B・K）とも取得して解凍まで行う**：spec 実装順序 3「`download`（LZHの取得と解凍）」。`--to` は今日まで（今日の B はある、K は未公開なら D6）
5. **対象レースは B から**：`--jcd` / `--rno` は絞り込み。B に無い場・R は取らない（開催の無いページへのリクエストを出さない）。B が無い日はエラーにして、取得は `download` に任せる（ページのコマンドは LZH を取りに行かない）
6. **ページの形の確認は title だけ**：パーサーはフェーズ 5。title が想定外（メンテナンス画面など）のものを保存すると「保存済み」で飛ばされ続けて穴になるので、保存前に弾く。中身（オッズがあるか）は見ない。precheck は確認が目的なので従来どおり 200 なら保存する（形は見ない、毎回上書き）
7. **連続失敗での打ち切り**：通信例外と HTTP 403/429/5xx を「相手側の不調」とみなし 5 件連続で打ち切る。404 と形違いは個別の問題として数えない。リトライはしない（失敗分は保存しないので再実行で取り直される）
8. **プロセスをまたぐ排他ロック**：`odds` と `beforeinfo` を別の端末で同時に走らせると同じホストに 3 秒あたり 2 件になる。間隔の強制はプロセス内だけ（s01 申し送り）なので、経路ごとのロックで同時実行そのものを止める。ロックファイルは `data/raw/.locks/<lzh|page>.lock`、Windows は `msvcrt.locking`、それ以外は `fcntl.flock`（プロセス終了で外れるので古いロックの掃除は不要、ファイルは消さない）。precheck は両方を取る
9. **終了コード**：0 全部成功 / 1 エラーあり・打ち切り・ロック中 / 2 使い方・設定のエラー（日付、config、7z 不在、role） / 130 Ctrl-C
10. **開催場とレースの読み取りは `boatev/schedule.py`**：番組表の本格的なパースはフェーズ 4。ここでは B の場マーカーとレース見出し行だけを読む。`venues_from_b_text` は precheck からここへ移す（precheck は import して使う）

## 制約

- CLAUDE.md：取得は並列化しない、LZH 2 秒・ページ 3 秒以上をコードで強制しテストで確かめる、テストはネットワークに出ない、パスは pathlib、pickle 不使用、`data/` 等は gitignore
- s01 の申し送り：間隔の強制はプロセス内だけ → 再開を「コマンドを繰り返し呼ぶ」形にしない（1 プロセスで Fetcher を 1 つ）。lzh.py の取得・解凍は再実装しない
- role≠exec でのページ取得禁止（`PageFetchForbidden`）を維持
- 既存 ADR（開発PC の Vault、s01）：0001・0002 の中身はこのPCから読めない。s01 の plan.md の仮決め（lhafile 不採用、role で開発PC判定）に従う

## work-item

### W1 基盤：解凍の ACL 修正と取得ロック（risk: mid）
- 変更対象：`boatev/lzh.py`（`extract_lzh` の作業ディレクトリを out_dir 内に素の `mkdir` で作り、終わったら消す。`tempfile.TemporaryDirectory` / `mkdtemp` を使わない。`extracted_txt(data_dir, kind, date) -> Path | None`：`data/raw/<kind>/YYYYMM/` から `<KIND><YYMMDD>.TXT` を大文字小文字を区別せず探す）、`boatev/fetch.py`（`fetch_lock(data_dir, channel)` コンテキストマネージャと `FetchBusy`、channel は `"lzh"` / `"page"`）、`tests/test_lzh.py`、`tests/test_fetch.py`
- 満たす受入基準：D9、D10 の前半（ロック自体）
- 担保するテスト：`test_extracted_file_inherits_marker_ace`、`test_extract_does_not_use_tempfile_dirs`、`test_extracted_txt_*`、`test_fetch_lock_*`
- 壊しうる既存挙動：`extract_lzh` の戻り値・上書き・失敗時に何も置かない挙動（既存の `test_extract_*` で担保）。作業ディレクトリの消し忘れ（失敗時も `.extract-*` が残らないことをテスト）

### W2 `boatev download`（risk: mid）
- 変更対象：`boatev/download.py`（`run_download(cfg, start, end, *, force=False, today=None, session=None, clock=None, sleep=None) -> int`）、`boatev/cli.py`（`download` サブコマンド：`--from` `--to` `--force` `--config`、日付の検証）、`tests/test_download.py`、`tests/test_cli.py`（`download` をスタブの parametrize から外す）
- 1 日ごとの処理（B → K）：取り直し対象（`force` または日付 ≥ today−1）なら `download_lzh(force=True)` → 解凍。そうでなければ、LZH あり＋TXT が読める → 飛ばす、LZH あり＋TXT 無し/読めない → 解凍だけ、LZH 無し → 取得 → 解凍。1 日 1 行の進捗と、最後に件数（取得・解凍のみ・飛ばし・未公開・エラー）と経過時間を出す
- 7z の存在は最初に `find_sevenzip` で確かめる。ロック `lzh` を取ってから Fetcher を 1 つ作る
- 満たす受入基準：D1〜D8、D10（download 側）
- 壊しうる既存挙動：`tests/test_cli.py::test_stub_exit_code`（download が外れる）

### W3 ページの共通化と保存名の移行（risk: mid）
- 変更対象：`boatev/pages.py`（新規：`PAGE_KINDS = ("odds", "beforeinfo")`、`PAGE_PATHS`、`page_url`、`page_path`（2 桁）、`save_atomic(dest, body)`、`looks_like_page(kind, body) -> bool`、`migrate_legacy_names(data_dir) -> MigrationResult(renamed, conflicts)`）、`boatev/schedule.py`（新規：`venues_from_b_text`（precheck から移す）、`races_from_b_text(text) -> dict[str, list[int]]`、`read_b_races(data_dir, date) -> dict[str, list[int]] | None`（W1 の `extracted_txt` で B を探し、cp932→NFKC で読む。無ければ None。読めないときの `OSError` は呼び出し側（W4）が日付単位のエラーにする））、`boatev/precheck.py`（pages / schedule から import、ページ保存を `save_atomic` に、開始時に移行とロック `lzh`・`page`）、`tests/test_pages.py`、`tests/test_schedule.py`、`tests/test_precheck.py`（import 元と期待する保存名の更新）
- 実ファイルのテスト（skip 付き）`test_real_b_races_consecutive_from_1`：`tests/fixtures/real/lzh/b*.lzh` があれば解凍して、`races_from_b_text` の場の集合が `venues_from_b_text` と一致し、各場のレース番号が `list(range(1, n + 1))`（1 から連続、n ≤ 12）。12R 未満の場があっても通り、R1〜R9 の取りこぼし（`[10, 11, 12]`）は落ちる。`tests/fixtures/real/pages/{odds,beforeinfo}/**.html` があれば `looks_like_page` がその種別で真、もう一方の種別では偽
- precheck のロック：**最初のリクエストと旧名の移行より前に** `lzh` と `page` の両方を取る（role に関わらず。取れなければ終了コード 1、リクエスト 0 件）。担保テストは D10 の `test_precheck_exits_1_when_locked`
- 満たす受入基準：P2（保存関数）、P5（形の判定関数）、P9、P10、P1（B の読み取り部分）、D10（precheck 側）
- 壊しうる既存挙動：precheck の保存名（`<jcd>_<rno>` → 2 桁）、`precheck.page_url` 等の import 先（呼び出し元は tests/test_precheck.py だけ。`rg page_path|page_url|venues_from_b_text` で確認済み）

### W4 `boatev odds` / `boatev beforeinfo`（risk: mid）
- 変更対象：`boatev/pagefetch.py`（新規：`run_pagefetch(cfg, kind, start, end, *, jcds=None, rnos=None, force=False, today=None, session=None, clock=None, sleep=None) -> int`）、`boatev/cli.py`（`odds` / `beforeinfo`：`--from` `--to` `--jcd` `--rno` `--force` `--config`、日付の検証）、`tests/test_pagefetch.py`、`tests/test_cli.py`
- 処理：role 確認（exec 以外は終了 2）→ ロック `page` → 旧名の移行 → Fetcher 1 つ → 日付の新しい順に B から対象レース → 保存済みは飛ばす → 取得 → 200 かつ形が合えば `save_atomic`。1 日 1 行の進捗、最後に件数・経過時間・平均秒。この順序は `test_dev_role_exits_2_without_requests`（ロックファイル・移行が起きない）と `test_exits_1_when_page_locked`（移行が起きない）で確かめる
- 満たす受入基準：P1〜P8、D10（page 側）
- 壊しうる既存挙動：`tests/test_cli.py::test_stub_exit_code`（odds・beforeinfo が外れる）。`boatev/odds.py` のスタブは触らない（パーサーはフェーズ 5）

## 順序

W1 → W2 → 本体が download の実動作確認（1 週間分＋読めない TXT の解凍し直し）→ 本体が実 LZH（B・K 各 1 日）と precheck の保存ページ数件を `tests/fixtures/real/` にコピー（git 管理外）→ W3 → W4 → 本体が pagefetch の実動作確認 → 全体テスト・全体差分の評価。

## 指摘への対応（review-plan-1）

- MAJOR-1（D9 のテストが修正前でも緑）：目印の継承 ACE を out_dir に付けて、解凍後のファイルにそれが `ID` 付きで入ること・DACL が保護でないことを見る形に変えた。修正前のコードで落ちることを implementer が確かめる
- MAJOR-2（page 側のロックのテストが無い）：`test_exits_1_when_page_locked`（odds・beforeinfo）と `test_precheck_exits_1_when_locked`（lzh・page）を D10 に追加。W4 の処理順（role → ロック → 移行）もテストで確かめる
- 確認できなかったことへの対応：実 B のテストは「各場 1〜12 の範囲で昇順・空でない」に緩めた。読めない TXT の上書きに失敗した場合の扱いを実動作確認の節に追記

## 指摘への対応（review-plan-2）

- BLOCKER-1（レース見出しの読み取りが実データと合わず R1〜R9 が抜ける、緩めた実ファイルテストで検出できない）：P1 に正規表現 `^\s*(\d{1,2})R\s`（NFKC 後）と実データの見出しの形（`　１Ｒ` / `１０Ｒ`）を明記。合成テストに全角スペース付きの見出しを入れ、実ファイルテストを「1 から連続」に強めた。実サイト確認の合否に「各 4 リクエスト・4 保存」を明記
- 補足（precheck のロックの時点）：最初のリクエストと移行より前に両方のロックを取ると明記
- 軽微（W1 のテスト名の食い違い）：`test_extracted_file_inherits_marker_ace` に揃えた

## 指摘への対応（review-plan-3、APPROVE）

- 注意（B があるが読めない日の扱いが P6 に無い）：P6 に「読めない B も日付単位のエラー」とテスト `test_unreadable_b_is_error_and_next_date_continues` を追記

## スキーマ変更

Parquet のテーブルは無し。ファイル配置の変更はページの保存名だけ（P10 の移行、ロールバックは逆の改名）。

## やらないこと

- フェーズ 4（parse）以降、ページのパーサー、番組表の本格的なパース
- 長期取得（spec ステップ 5）の開始、学習期間の決定（ステップ 8）
- リトライ・バックオフ、プロセスをまたいだ「最後のリクエスト時刻」の引き継ぎ（ロックで同時実行を止めるだけ）
- 今日のオッズ・直前情報の取得（フェーズ 11 `today`）
- config.yaml の role / sevenzip の変更、main への merge
