---
task: s24-paper-trade-ops
status: approved
revision: 3
---

> 2026-12-23 revision 3：review-plan-2（APPROVE、MINOR 5）を反映。朝の段のタイムアウト・想定外のコードは終了 1 と同じ扱い（A1）、1 レースの試行中の想定外の例外はそのレースの「失敗」にして続ける（A17）、A11 の担保欄を W3 の手順に合わせた、§7 に前々日以前の未精算の確認を足した、W4a のツールに自動テストが無いことを既知の妥協に。

> 2026-12-23 revision 2：review-plan-1（REVISE、MAJOR 3）を反映。MAJOR-1：内部エラーは外側で捕まえて day ログ（書けなければ %TEMP% の crash ファイル）にトレースバックを書き終了 5、二重起動は終了 4、bets_log・races が読めないときの扱いを決めた（A7・A8・A17）。MAJOR-2：本物の子プロセスで run_day を回す結合テスト（子は `today --status` だけ）と、autorun が作る全 argv を本物の CLI のパーサーに通すテストを足し（A10）、W3 で 12/23 の全レースの最後の試行時刻の後（22:55 以降）に本番と同じ操作の一時タスクで実行モードを 1 回通す（bets_log は作られない。終わったら `data/today/` を丸ごと `data/smoke/s24-20261223/` に移す）。MAJOR-3：朝の精算が終了 1 なら 10 分おきに再試行（精算の試行は合計 4 回まで）してからレースへ進む（A1・仮決め 4）。MINOR：test_cli の一覧は更新が前提、行番号、stdin=DEVNULL、spec の追記は report の変更で知らせる、締切変更への追従は report の発見に。

# plan — ペーパートレードの当日運用の自動化（2026-12-24 開始）

## 1. 背景と偵察の結果（plan の前提）

### 1-1. brief（`brief.md`）の要点（原文の要約）

- 背景：ゲート 1 PASS（2026-12-22）、準備①〜④と spec 差し替え（s19〜s23）完了。利用者は 2026-12-23 に「12/24 からペーパートレードを始める」と決定。ゲート 2 は 2 か月、最初の 14 日（50 件未満なら 50 件まで延長）が基準 2 の測定期間。投票はしない（買い目候補の記録だけ）
- 運用手順（spec に明記済み）：朝 5 時半以降、その日の最初の `--race` より前に、前日分の `--settle` → 確定オッズの取り込み（odds → pageparse → `--settle --date`）→ `--prepare`。`--race` は展示掲載後・締切 7〜5 分前が目安。「展示前」（終了 3）なら時間をおいて再実行。`data/today/` は消さずにバックアップ
- 方針 1：実行PC上で自動運用する仕組みを作る（形は偵察してから決めてよい。タスクスケジューラ＋スクリプト等）。朝の段取りを自動実行。その日の開催場・レース・締切を把握し、各レースの締切 7〜5 分前に `--race`。「展示前」なら締切前に再試行。ページ 3 秒に 1 件以上・並列取得禁止を厳守。失敗・異常はログに残し翌朝確認できる形に。無限リトライしない
- 方針 2：2026-12-24 朝から実際に回る状態にする。開始前に `--status` が 0 行・残り 10,000 円、スモーク記録 `data/smoke/s21-20261223/` が本番に混ざっていないことを確認
- 方針 3：s21 スモークの買い 5 件の答え合わせ（2026-12-24 以降に確定オッズを取り込んで照合）を、本番記録と混ざらない形で実施し、結果を report.md に書く
- 方針 4：テスト追加・ruff 緑・pytest 全通過（basetemp は boatev-pytest-base-s24）。コミット・push。運用の止め方・確認方法を report.md と ROADMAP に明記
- 受入基準：(B1) 2026-12-24 朝の段取りが自動で回る仕組みが登録され、確認方法が明記されている (B2) アクセス間隔と並列禁止が守られる設計である (B3) 本番記録がクリーンな状態から始まる
- やらないこと：ゲート 1 の再実行・判定記録への変更、テスト期間の再評価、投票・実購入、閾値・モデルの変更、main へのマージ、測定期間の値を今固定すること

### 1-2. spec の該当箇所（`docs/spec.md` 原文）

- 前提と制約 :21「アクセス頻度｜…並列化せず、LZHは2秒に1件、オッズ・直前情報ページは3秒に1件以上の間隔を空ける」、:24「投票｜自動投票はしない」、:35「電源｜実行PC｜長時間取得中とレース当日はスリープしない設定」
- システム構成 :209-218 のコマンド表（download・parse・odds・beforeinfo・features・train・backtest・today）
- 当日の運用フロー :231-241

  ```
  1. **朝（5時半以降、その日の最初の`--race`より前）**: 前日分の精算と確定オッズの取り込み（手順4）を済ませてから、`boatev today --prepare` …。未公開なら終了コード1で止まるので、時間をおいて再実行する
  2. **各レースの展示の掲載後、締切7〜5分前が目安**: `boatev today --race <場> <R>` … 展示がまだ載っていなければ「展示前」と出し、オッズを取らずbets_logにも締切5分前オッズにも記録しない（…終了コード3）ので、時間をおいて同じコマンドを再実行する（締切まで変わらなければ中止・展示なしのレースの可能性）
  3. **投票**: …
  4. **翌日の朝（手順1の`--prepare`の前）**: `boatev today --settle` … 続けて前日の確定オッズを `boatev odds --from <前日> --to <前日>` → `boatev pageparse --from <前日> --to <前日>` で取り込み、`boatev today --settle --date <前日>` を再実行 … 精算はその日の最初の`--race`より前に済ませる … `boatev odds` の取得中は `--race` がページを取れず終了コード1になるので、重ねない
  5. **月1回**: …
  ペーパートレード（ゲート2）も同じ手順で回す。投票はしない … `data/today/` … は取り直せないので、消さずにバックアップする（2026-12-23 決定）
  ```

- 検証 基準 2（s23 で差し替え）：測定期間に「`--race` を実行した締切までの分数の目安」を一緒に記録して固定。「`--race` の時刻を変えたら測定期間からやり直す」

### 1-3. 実在するコード（確かめた）

- `boatev/today.py`：
  - `run_prepare`（:545）：当日 D の B と K(D−1) を `download.run_download(..., pace_edges=True)` → `parse.run_parse` → `prepared.json`。B(D) が無ければ終了 1
  - `run_race`（:1142）：日付は常に当日。締切後は取得せず終了 1。締切 10 分より前は警告だけ。bets_log 全体を取得前に検査。`fetch.fetch_lock(data_dir, "page")` の中で `_race_locked`（:1300）が **ロックを取った直後に page_interval_sec 待ち**、直前情報 → オッズを 1 回ずつ、**最後の応答から page_interval_sec 待ってからロックを放す**（:1402-1405）。展示前は `_not_exhibited`（:1287）で終了 3（オッズを取らず記録しない）。ロックが取れなければ終了 1（:1273-1275）。**同じレースを再実行すると bets_log の行は置き換わる**（placed=True のときだけ拒否、:1247-1249、s21 の実測で確認済み）
  - `run_settle`（:1641）：既定は前日。その日の bets_log が無ければ何も取らず終了 0。未精算が残れば終了 1。ページは取らない
  - `prepared_json_path`（:115）、`today_dir`（:106）、`JST`（:65）、終了コード `EXIT_OK/ERRORS/USAGE/NOT_EXHIBITED/INTERRUPTED` = 0/1/2/3/130
  - `:922-923` のコメント「（spec：展示後、締切 10〜5 分前）」は旧手順の引用（s23 申し送り「次にコードを触るタスクで直す」）
- `boatev/fetch.py`：`fetch_lock(data_dir, channel)`（`data/raw/.locks/<channel>.lock`、取れなければ `FetchBusy`）、`_try_lock`/`_unlock`（`betslog.log_lock` も使っている）、`Fetcher` の `RateLimiter`
- `boatev/pagefetch.py`：`run_pagefetch`（`boatev odds`）は page ロックを取得の間ずっと持ち、Fetcher の RateLimiter で 3 秒間隔。ロックの両端では待たない。HTTP 403/429/5xx・通信例外が 5 件続くと打ち切り（終了 1）
- `boatev/betslog.py`：`read_day(data_dir, TABLE_BETS_LOG, date)`（ファイルが無ければ []、壊れていれば `BetsLogError`）、`day_path(data_dir, table, date)`（`<data_dir>/today/<table>/<YYYYMMDD>.parquet`）、`race_id_of(date, jcd, rno)`（`YYYYMMDD` + jcd + rno 2 桁）、`settle_rows`・`summarize_day`
- `boatev/parse.py`：`read_processed(data_dir, "races", start=D, end=D, columns=[...])`。races の列に `race_id`・`jcd`・`rno`・`close_time`（time）がある（実データ 2026-12-23：14 場 168 R、締切 08:35〜22:50、null 0）
- `boatev/cli.py`：`COMMANDS`・`IMPLEMENTED_COMMANDS`・サブコマンドごとの `_add_*_args`・`_run_*`、遅延 import の方針（:470-472 のコメント）。`main` は `_make_output_lossless` で stdout・stderr が None でも落ちない（getattr）。実装済みのコマンドは未知の引数を `parser.error`（終了 2）にする（:695-699）。`tests/test_cli.py:10-25・37-55` はコマンド一覧を完全一致で比べる
- `tests/today_helpers.py`：`make_cfg`・`log_row`・`write_log`・`place_tables`・`now_at`・`FakeClock`
- 実データの締切の分布（2026-12-15〜19・23 の races）：同じ分に締切が 2 レース以上ある分は 0、2 分の窓で最大 2、5 分の窓で最大 4。s21 の実測で 1 回の `--race` は 15〜18 秒
- このPC：AC 電源のスリープ・休止は「なし」（powercfg）。既存のタスク（BoatEvFetchLong など）は Principal が Interactive・Limited、スクリプトはリポジトリ外 `C:\Users\81901\boatev-loop\`。管理者権限なし
- 現在の本番記録：`data/today/` は存在しない。`today --status` は 0 行・残り 10,000 円（2026-12-23 17:00）

## 2. 受入基準と受入テスト

| # | 受入基準 | 担保 |
|---|---|---|
| A1 | 朝の段取り：前日 Y の `today --settle` →（Y の bets_log のファイル `betslog.day_path` があれば）`odds --from Y --to Y` → `pageparse --from Y --to Y` → `today --settle --date Y` → `today --prepare` の順に 1 本ずつ実行。精算（`--settle`・`--settle --date Y`）の最後の終了が 1 なら、prepare の前に 10 分おきに `today --settle --date Y` を再実行する（精算の試行は合計 4 回まで。それでも 1 なら `[異常]` を書いて進む）。prepare の終了 1 は 10 分おきに最大 12 回まで再実行し、諦めたらその日のレースは実行しない。朝の段（settle・odds・pageparse・prepare）のタイムアウトと想定外の終了コード（0・1・2 以外）は終了 1 と同じに扱う | `tests/test_autorun.py`：`test_morning_timeout_treated_as_failure`・`test_morning_order_with_yesterday_rows`・`test_morning_skips_final_odds_without_yesterday_rows`・`test_settle_failure_retried_before_prepare`・`test_settle_failure_gives_up_after_4_attempts`・`test_prepare_retried_every_10_min_at_most_12`・`test_prepare_gave_up_runs_no_race` |
| A2 | その日の全レース（processed の races）を締切順に、各レースの初回を締切 7 分前に `today --race <jcd> <R>` で実行。終了 0 で完了。終了 3（展示前）は 1 分後に再試行、開始が締切 3 分前を過ぎる試行はしない（最大 5 回：−7・−6・−5・−4・−3 分）。終了 1・タイムアウト・想定外の終了コードは 1 回だけ再試行（同じ締め切りの範囲内） | `test_first_attempt_at_close_minus_7`・`test_not_exhibited_retried_until_close_minus_3`・`test_error_retried_once`・`test_timeout_counts_as_error`・`test_races_processed_in_close_order` |
| A3 | 同じレースを 2 度記録しない：試行の直前に当日の bets_log を読み、その race_id の行があれば実行しない（再起動・手動実行の後でも）。bets_log が読めない（`BetsLogError`・`OSError`・pyarrow の例外）ときは確かめられないので実行せず、そのレースは「失敗」（`[異常]`。連続の打ち切り A4 に数える） | `test_skips_race_already_in_bets_log`・`test_row_appearing_after_not_exhibited_stops_retry`・`test_unreadable_bets_log_race_not_attempted` |
| A4 | アクセス間隔と並列禁止：子プロセスは常に 1 本ずつ（前の終了を待つ）。ページを取るのは `today --race` と `odds` の子だけで、autorun 自身は HTTP を出さない。1 レースあたりの試行回数に上限がある。5 レース続けて「失敗」か「展示前のまま」で終わったらその日のレースを打ち切る | `test_children_run_one_at_a_time`・`test_autorun_makes_no_http_request`・`test_attempts_per_race_bounded`・`test_consecutive_failed_races_stop_the_day` |
| A5 | 再起動・遅い起動：当日の `prepared.json` があれば朝の段取りを飛ばす。起動時点で最後の試行時刻（締切 3 分前）を過ぎたレースは試行せず「起動前に締切」としてまとめて 1 行の異常にする。実行中に遅れて最後の試行時刻を過ぎたレースは「時間切れ」 | `test_morning_skipped_when_prepared_exists`・`test_races_past_at_start_not_attempted`・`test_falling_behind_marks_missed` |
| A6 | 止め方：`data/today/autorun/STOP` があれば、起動時はすぐ終わり（子を 1 本も起動しない）、実行中は次の確認（待ちの間は 30 秒以内、子の実行中はその終了後）で止まる。ファイルを消すまで毎日止まる。終了コード 0 | `test_stop_file_at_start`・`test_stop_file_during_wait` |
| A7 | 二重起動の防止：`data/today/autorun/.lock` を取れなければ子を起動せず終了 4（ログに 1 行） | `test_second_instance_exits_4` |
| A8 | ログ：`data/today/autorun/<YYYYMMDD>.log`（UTF-8、追記）に各段の開始・子の出力・終了コード・所要時間、異常は行頭 `[異常]`、最後に件数のまとめ。`<YYYYMMDD>.jsonl` に 1 段・1 試行ごとの JSON 1 行。最後に `today --status` を実行してログに残す。終了コード：0 異常なし / 1 異常あり / 2 子の終了 2（設定・role）で打ち切り / 4 二重起動 / 5 内部エラー / 130 中断。当日の races が読めない（ファイルが無い・pyarrow の例外）ときは `[異常]` でレースを回さず終了 1 | `test_log_and_jsonl_written`・`test_exit_code_0_when_all_recorded`・`test_exit_code_1_when_anomaly`・`test_child_exit_2_stops_the_day`・`test_status_runs_at_end`・`test_unreadable_races_anomaly` |
| A17 | 内部エラー：1 レースの試行（bets_log の確認・子の起動・結果の記録）の中の想定外の例外（`Exception`）は捕まえてトレースバックを `[異常]` で書き、そのレースは「失敗」（連続の打ち切り A4 に数える）にして次のレースへ進む。それ以外の場所の想定外の例外は `run_day` の外側で捕まえ、`[異常] 内部エラー` とトレースバックを day ログに書いて終了 5。day ログを開けないときは `tempfile.gettempdir()/boatev-autorun-crash-<YYYYMMDD-HHMMSS>.txt` に書く（それも書けなければ黙って終了 5）。`KeyboardInterrupt` は終了 130 | `test_exception_in_one_race_does_not_stop_others`・`test_unexpected_exception_logged_exit_5`・`test_crash_file_when_log_dir_unwritable` |
| A9 | CLI `boatev autorun [--plan] [--config]`：実行は role=exec のときだけ（それ以外は何も書かず終了 2）。`--plan` は当日の予定（レースごとの初回の時刻・締切、準備の有無、STOP の有無）を表示するだけ（子を起動しない・ファイルを書かない・HTTP なし、どの role でも可） | `tests/test_autorun.py`：`test_cli_autorun_requires_exec`・`test_plan_prints_schedule_without_side_effects`。`tests/test_cli.py` の `NAMES`・`IMPLEMENTED`（完全一致）に `autorun` を足す（新しいコマンドを足したことによる更新） |
| A10 | 子プロセス：`sys.executable` が `pythonw.exe` なら同じ場所の `python.exe` を使う。`-m boatev … --config <絶対パス>`、環境変数 `PYTHONIOENCODING=utf-8`、`stdin=DEVNULL`、標準出力と標準エラーをまとめて UTF-8（不正なバイトは置換）で受け取る。Windows ではコンソールを開かない（`CREATE_NO_WINDOW`）。タイムアウト（race 300 秒・prepare 3600・settle 1800・odds 3600・pageparse 1800・status 300）で子を止めて「タイムアウト」。autorun が作る全種類の argv（settle・settle --date・odds・pageparse・prepare・race・status）を本物の CLI のパーサーが未知の引数なしで受け付ける。本物の子プロセスで `run_day` を最後まで通せる | `test_subprocess_runner_real_child_utf8`・`test_subprocess_runner_timeout`・`test_child_python_prefers_console_python`・`test_child_argvs_accepted_by_cli_parser`・`test_run_day_with_real_children`（tmp に config.yaml を書き、当日の prepared.json あり＝朝の段取りは飛ぶ、races の締切は全部過去＝`--race` は起動しない → 本物の子は `today --status` だけ、ネットワークなし。終了コード 1（起動前に締切）とログに status の出力があることを確かめる） |
| A11 | タスクの登録：`ops/register_autorun_task.ps1` で「BoatEvPaperTrade」を毎日 05:40（初回 2026-12-24）、操作は `.venv\Scripts\pythonw.exe -m boatev autorun --config <repo>\config.yaml`（開始フォルダはリポジトリ）、設定は ExecutionTimeLimit 20 時間・MultipleInstances IgnoreNew・StartWhenAvailable・電池でも開始/停止しない、Principal は既存タスクと同じ Interactive・Limited | W3-1：登録後の `Get-ScheduledTask`/`Get-ScheduledTaskInfo`/`Export-ScheduledTask` の出力を `logs/task-registered.txt` に保存。W3-3：本番と同じ操作（pythonw）の一時タスクで実行モードを全レースの締切後に 1 回通し、ログ・JSONL・LastTaskResult を `logs/check-run-*.txt` に保存、確認後に一時タスクを削除 |
| A12 | 本番記録がクリーン：開始前に `today --status` が 0 行・残り 10,000 円、`data/today/bets_log/` が無い、スモーク記録は `data/smoke/` にあり `data/today/` に無い | W3 と最終確認：出力を `logs/status-before-start*.txt` に保存 |
| A13 | スモークの答え合わせ（方針 3）：2026-12-24 0 時以降に 12/23 の K と確定オッズを取り込み、`data/smoke/s21-20261223/today/` の bets_log・odds_t5 を `betslog.settle_rows`・`summarize_day` で精算・集計する（`data/today/` を読まない・書かない）。結果は `data/smoke/s21-20261223/settle-check/` と report.md | W4：ツール `tools/smoke_settle_check.py` の実行ログ `logs/smoke-settle-check.txt`、実行後の `today --status` が 0 行のまま |
| A14 | spec と ROADMAP：spec のコマンド表に `boatev autorun`、当日の運用フローに自動運用の 1 文（時刻の規則を含む）。ROADMAP に s24 節・止め方・確認方法・ループ外の行の更新。report.md にも止め方・確認方法 | W2（spec）・W5（記録）。本体と全体差分の評価で確かめる |
| A15 | 検証ゲート：ruff check・ruff format --check・pytest 全通過（`--basetemp=…/boatev-pytest-base-s24`）。保護ファイルの sha256 が開始時と同じ | 全体のテスト |

## 3. 仮決めした解釈（仕様から読めず自分で決めた点）

1. **形**：Python のモジュール `boatev/autorun.py`（CLI `boatev autorun`）が 1 日分を 1 プロセスで回し、各段は `python -m boatev …` の**子プロセス**として 1 本ずつ実行する。タスクスケジューラは毎朝 1 回それを起動するだけ。
   - 子プロセスにする理由：各段の終了コードの意味が CLI で決まっている、1 本が落ちても autorun は続く、タイムアウトで止められる、`--race` の両端の 3 秒待ちとロックが既存の実装のまま効く
   - 却下：レースごとにタスクを登録する（毎日 150〜170 個の登録・削除が要り、壊れたときに追えない）／PowerShell のループ（テストできない）
   - 外れた場合：形だけの問題で、記録の中身（bets_log）は手動の `--race` と同じ
2. **時刻の規則**：初回は締切 7 分前、「展示前」は 1 分おき、開始が締切 3 分前を過ぎる試行はしない。spec の「7〜5 分前が目安」は初回の時刻で守り、展示前の再試行だけ −4・−3 分まで延ばす（締切前に再試行する、という brief 方針 1）。
   - 外れた場合の影響：基準 2 の「`--race` を実行した締切までの分数の目安」が変わる（bets_log の `decided_at` と `close_time` から分数は後で数えられる）。値は定数 1 か所で、変えたら spec の基準 2 のとおり測定期間からやり直しになる
3. **終了 1 の再試行は 1 回**：終了 1 には一時的なもの（ロック中・HTTP エラー）と恒久的なもの（パースエラー・締切後）が混ざり、終了コードだけでは分けられない。1 回だけ再試行（最大でもページ 2 件の追加）。無限リトライしない
4. **朝の段取りの失敗の扱い**：精算（spec :238「その日の最初の`--race`より前に済ませる」）は、最後の終了が 1 なら prepare の前に 10 分おきに再試行する（合計 4 回まで＝最大 30 分。05:40 の起動なら最初のレースの初回 08:28 より十分前に終わる）。それでも 1 なら `[異常]` を書いて進む（不成立など恒久的に精算できない行は再試行しても変わらず、損失のまま数えられる＝s11 申し送り。一時的な取得失敗はこの再試行で拾う）。odds・pageparse の終了 1 は `[異常]` を書いて次へ（確定オッズは基準 1・2 の集計用で、その日の判定には効かない。後から手で取り込める）。prepare は成功しないとレースを回せないので再試行する。どの子でも終了 2（設定・role の誤り）はその日を打ち切る
5. **再起動のとき**：当日の `prepared.json` があれば朝の段取りは済んだとみなして飛ばす（日中の再起動で `odds` が page ロックを 10 分持ち、レースを取り逃がすのを避ける。朝の段取りに失敗があってもログに残っており、手で再実行できる）。記録済みのレースは A3 で飛ばす
6. **「展示前のまま」も異常に数える**（中止のレースでも翌朝に目で見る。終了コード 1）
7. **連続の打ち切り**：5 レース続けて「失敗」か「展示前のまま」で終わったら、その日のレースを打ち切る（サイトが 403/429 を返し続けるときに 1 日中要求を出し続けない。`pagefetch.MAX_CONSECUTIVE_FAILURES = 5` と同じ数）。「記録済み」「起動前に締切」は数えない。記録できたら数え直す
8. **ログの置き場**：`data/today/autorun/`（`data/today/` は消さずにバックアップする場所なので、運用のログも一緒に残る。bets_log・odds_t5 の読み書きには影響しない）。子の出力は終わってからまとめてログに書く（実行中の逐次表示はしない。朝の `odds` の 9 分間はログが進まない）
9. **ウィンドウを出さない**：タスクの操作は `pythonw.exe`、子は `CREATE_NO_WINDOW`（16 時間開いたままのコンソールを誤って閉じて止まるのを避ける）。止めるのは STOP ファイルか `Stop-ScheduledTask`
10. **ログオン**：既存のタスクと同じ Interactive（ログオン中だけ動く。再起動の後はログオンするまで動かず、StartWhenAvailable でログオン後に始まる）。S4U（ログオフ中も動く）は環境が未検証なので今回は使わない（report の要判断に選択肢として書く）
11. **バックアップは自動化しない**：spec はバックアップを求めるが、置き場（外付けドライブ等）は利用者が決めること。report の要判断に書く
12. **締切の変更には追従しない**：autorun も `run_race` も朝の races の `close_time`（B）で動く。当日に締切が遅れると試行が実際の締切の 7 分前より早くなり、「展示前」が増えたり T-5 の時刻がずれたりしうる（s22 申し送り：直前情報ページに「締切予定時刻が変更されております」が出ることがある）。今回は扱わず、report の発見に書く
13. **スモークの答え合わせは 12/23 の全レースの確定オッズを取る**（s21 report「次の手順」3 のとおり `odds --from 2026-12-23 --to 2026-12-23`、168 R × 3 秒 ≈ 9 分。長期のデータとしても欠けなく残る）。0 時台（本番の 05:40 と重ならない時刻）にこのセッションで実行する

## 4. 制約

- spec「前提と制約」：並列化しない、ページは 3 秒に 1 件以上、自動投票しない。CLAUDE.md：取得は並列化しない・間隔はコードで強制しテストで確かめる、テストはネットワークに出ない、pathlib、pickle 不使用
- 既存の判断を壊さない：`run_race` の両端の待ちとロック（s11）、展示前は終了 3・記録しない（s22 ADR 0043）、settle はページを取らない、精算の前に `--race` しない順序（s23）
- 変えないもの：`betting.py`・`backtest.py`・`betslog.py`・`today.py` の挙動（:922 のコメント 1 行だけ直す）・`pagefetch.py`・`fetch.py`・閾値・モデル・`config.yaml`・`reports/gate1_judgment.json`
- 2026-12-23 中に本番の `--race` を動かさない（12/23 の本番記録を作らない）。`autorun` の実行モードは W3-3 の全レース締切後の通し 1 回だけ（`--race` は起動しない設計の時刻）で、作られたものは `data/smoke/s24-20261223/` に移す

## 5. work-item

### W1（implementer）`boatev/autorun.py` の本体と `tests/test_autorun.py`

- 変更：新規 `boatev/autorun.py`、新規 `tests/test_autorun.py`
- 中身：
  - 定数：`FIRST_LEAD = 7 分`、`RETRY_GAP = 60 秒`、`LAST_START = 3 分`（締切のこの時間より前までに始める）、`MAX_ERROR_ATTEMPTS = 2`、`PREPARE_RETRY_GAP = 10 分`、`PREPARE_MAX_ATTEMPTS = 12`、`STOP_POLL_SEC = 30`、`MAX_CONSECUTIVE_BAD_RACES = 5`、子のタイムアウト（A10）
  - `run_day(cfg, config_path, *, runner, now, sleep) -> int`：A1〜A8 の流れ。`runner(argv: list[str], timeout: float) -> ChildResult(exit_code: int | None（None はタイムアウト）, output: str)` と `now()`（JST の aware datetime）・`sleep(sec)` を注入できる
  - 朝の段取り（A1・A5）→ レースの表（`parse.read_processed` の races、当日分、締切順。締切 null は異常 1 行で対象外）→ レースのループ（A2・A3・A4・A5）→ 最後に `today --status` → まとめ
  - レースのループ：未完了のレースのうち次の試行時刻が最も早いもの（同じなら締切の早いもの）を選び、その時刻まで待つ（30 秒ごとに STOP を確認）。試行の直前に開始が締切 3 分前を過ぎていれば試行しない。bets_log にその race_id があれば「記録済み」
  - レースの結末：`recorded`・`existing`・`not_exhibited`・`failed`・`missed`・`before_start`・`no_close_time`。異常は `not_exhibited`・`failed`・`missed`・`before_start`（まとめて 1 行）・`no_close_time`
  - 子の argv は `[python, "-m", "boatev", <cmd...>, "--config", str(config_path)]`（python と cwd は W2 の runner が決める。W1 のテストは偽の runner）
  - 二重起動の防止（A7）：`fetch._try_lock`／`_unlock`（`betslog.log_lock` と同じ使い方）
  - ログ（A8）：1 行ごとに flush。`print` にも同じ行を出す（pythonw では何も出ない）
  - 内部エラー（A17）：`run_day` の外側の関数（W2 の CLI から呼ぶ入口）で `Exception` を捕まえてトレースバックを書く
- 満たす受入基準：A1〜A8、A17
- テスト：§2 の W1 の行のテスト（偽の runner・偽の時計で、ネットワーク・子プロセスなし。bets_log は `today_helpers.log_row`/`write_log` で本物のファイルを書く。races は processed の Parquet を `place_tables` で置く）。`test_autorun_makes_no_http_request` は `requests.Session.request` を例外にして `run_day` を通す
- 壊しうる既存挙動：無し（新規ファイルのみ）

### W2（implementer）CLI・子プロセス・`--plan`・spec・登録スクリプト・コメント

- 変更：`boatev/cli.py`（`autorun` を `COMMANDS`・`IMPLEMENTED_COMMANDS` に、`_add_autorun_args`・`_run_autorun`、遅延 import）、`boatev/autorun.py`（`subprocess_runner`・`child_python`・`run_plan`）、`tests/test_autorun.py`（A9・A10）、`docs/spec.md`（コマンド表に 1 行、当日の運用フローのリストの後に自動運用の 1 文）、新規 `ops/register_autorun_task.ps1`、`boatev/today.py:922` のコメント（「spec：展示の掲載後、締切 7〜5 分前が目安」に）
- `--plan` の表示：`boatev autorun --plan：<D>（<場数> 場 <R 数> R、準備 済み/未、STOP あり/なし）` の後に 1 レース 1 行「初回 HH:MM／締切 HH:MM　<jcd> <場名> <R>R」。races が無ければ「番組表が未取得（--prepare の前）」
- spec の 1 文（案）：「実行PCでは手順1・2・4を `boatev autorun` が自動で回す（毎朝05:40にタスクスケジューラから起動し、各レースの初回を締切7分前、『展示前』は1分おきに締切3分前まで再試行。子のコマンドは1本ずつ実行する）」。コマンド表：「`boatev autorun`｜当日運用（朝の段取りと各レースの `--race`）を 1 日分自動で回す（実行PCのタスクスケジューラから毎朝起動）」
- `ops/register_autorun_task.ps1`：引数 `-TaskName`（既定 BoatEvPaperTrade）・`-At`（既定 05:40）・`-StartDate`（既定 翌日）。リポジトリは `$PSScriptRoot` の親、`.venv\Scripts\pythonw.exe` と `config.yaml` の存在を確かめてから `Register-ScheduledTask -Force`（A11 の設定）
- 満たす受入基準：A9・A10（結合テストを含む）・A14（spec 部分）・A11（スクリプト）
- テスト：§2 の W2 の行。`test_subprocess_runner_real_child_utf8` は `sys.executable -c "print('展示前')"` を本当に起動する（ネットワークなし）。`test_subprocess_runner_timeout` は `time.sleep(5)` の子を timeout 0.5 秒で止める
- 壊しうる既存挙動：`tests/test_cli.py` のコマンド一覧・未実装の扱いのテスト（`autorun` を足すので期待値の更新が要るなら、それは「新しいコマンドを足した」ことによる正当な更新として報告する）

### W3（本体）タスクの登録と起動の確認

1. `powershell -NoProfile -ExecutionPolicy Bypass -File ops/register_autorun_task.ps1 -StartDate 2026-12-24` で登録。`Get-ScheduledTask`/`Get-ScheduledTaskInfo`/`Export-ScheduledTask` の出力を `logs/task-registered.txt` に（次回実行 2026-12-24 05:40 を確かめる）
2. `--plan` の確認（いつでも可。HTTP なし・ファイルを書かない）：`python -m boatev autorun --plan` の出力を `logs/plan-20261223.txt`
3. 実行モードの通し（MAJOR-2 (b)。2026-12-23 の全レースの最後の試行時刻 22:47 の後、22:55 以降）：本番と同じ操作（`pythonw.exe -m boatev autorun --config <repo>\config.yaml`、開始フォルダはリポジトリ）の 1 回だけの一時タスク `BoatEvPaperTradeCheck` を登録 → 実行 → 終了を待つ → `Unregister-ScheduledTask`。期待：前日 12/22 の bets_log が無いので精算は何も取らず終了 0・確定オッズの段は飛ぶ、prepare は LZH（B(12/23)・K(12/22)・前日/当日の再取得の 4 件まで）を取り終了 0、全レースが「起動前に締切」（`--race` は起動しない＝ページの取得 0）、最後に `today --status` が 0 行、autorun の終了コード 1（起動前に締切の異常）。ログ・JSONL・タスクの LastTaskResult を `logs/check-run-*.txt` に保存
4. 退避と確認（A12）：3 で作られた `data/today/`（prepared/20261223・autorun/）を丸ごと `data/smoke/s24-20261223/today/` に移す（消さない。s21・s22 と同じ扱い）。`data/today/` が無いこと、`today --status` が 0 行・残り 10,000 円、`data/smoke/` の一覧を `logs/status-before-start.txt` に
5. 3 の結果が期待と違えば、原因を直す（コードなら implementer に戻す）まで本番の登録は有効にしたままにせず `Disable-ScheduledTask` で止め、要判断に書く

### W4（W4a は implementer、W4b は本体）スモークの答え合わせ

- W4a（2026-12-23 中）：`.claude/loop/s24-paper-trade-ops/tools/smoke_settle_check.py`。引数 `--config`・`--smoke-dir`（既定 `data/smoke/s21-20261223`）・`--date`（既定 2026-12-23）・`--out`（既定 `<smoke-dir>/settle-check`）。`betslog.read_day(smoke_dir, …)` でスモークの bets_log・odds_t5 を読み、`today._read_outcomes(cfg.data_dir, D)`・`today._read_final_odds(cfg.data_dir, D)` で成績と確定オッズを読み、`betslog.settle_rows`・`summarize_day` で精算・集計して表示し、行ごとの表（レース・判定・艇（候補）・T-5 オッズ・確定オッズ・変化率・T-5 の EV・p\*×確定オッズ・着順の結果・払戻）と集計を `--out` に JSON と TXT で書く。`data/today/` は読まない・書かない（`cfg.data_dir/today` を引数に取る関数を呼ばない）。成績が無ければ「未精算」と出して終了 1
- W4b（2026-12-24 0 時以降、本体）：`boatev download --from 2026-12-23 --to 2026-12-23` → `boatev parse --from 2026-12-23 --to 2026-12-23` → `boatev odds --from 2026-12-23 --to 2026-12-23` → `boatev pageparse --from 2026-12-23 --to 2026-12-23` → ツール。出力を `logs/` に保存し、結果を report.md に書く。実行後に `today --status` が 0 行のまま・`data/today/bets_log/` が無いことを確かめる
- 満たす受入基準：A13

### W5（本体）記録・全体のテスト・全体差分の評価・コミット・push

- ROADMAP：frontmatter、フェーズ表の s11 の行の末尾、s11 節の開始手順に自動運用の指し、s24 節（済み・検証・決定・止め方・確認方法・要判断・申し送り）、ループ外の「ペーパートレード」の行（開始 2026-12-24・自動運用）
- report.md（要判断 / 変更 / 発見、止め方・確認方法、W3・W4 の結果）、vault-notes.md（ADR 案・Gotcha 候補・session）
- コミットは 2 回：(1) W1〜W3・W5 まで（2026-12-23 中、12/24 朝の運用の前に push）(2) W4b の結果の追記（2026-12-24 0 時以降）

## 6. スキーマ変更

なし（bets_log・odds_t5・processed のスキーマは変えない。新しいファイルは `data/today/autorun/` のログ・JSONL・STOP・.lock だけ）。

## 7. 止め方・確認方法（report と ROADMAP に書く内容）

- 確認：`Get-ScheduledTaskInfo -TaskName BoatEvPaperTrade`（LastRunTime・LastTaskResult＝0 異常なし／1 異常あり／2 設定・role・子の終了 2 で打ち切り／4 二重起動／5 内部エラー（トレースバックはログか %TEMP% の boatev-autorun-crash-*.txt）／130 中断／267009 実行中、NextRunTime）、`data\today\autorun\<YYYYMMDD>.log` の最後のまとめと `[異常]` の行（`Select-String '\[異常\]' data\today\autorun\*.log`）、`boatev today --status`、`boatev autorun --plan`
- 前々日以前の未精算：autorun が精算するのは前日だけ。PC が止まっていて起動しなかった日の翌々日以降は、`boatev today --status` の「当月の過去日の未精算」を見て、手で `boatev today --settle --date <その日>` を実行する（確定オッズも要るなら `odds` → `pageparse` → `--settle --date`）
- 今日だけ止める・止め続ける：`data\today\autorun\STOP` を作る（実行中は 30 秒以内か実行中の子の終了後に止まる。消すまで毎朝すぐ終わる）
- すぐ止める：`Stop-ScheduledTask -TaskName BoatEvPaperTrade`（実行中の子は最後まで走る。bets_log の書き込みは一時ファイル → 置き換え）
- 翌日以降も起動しない：`Disable-ScheduledTask -TaskName BoatEvPaperTrade`（戻すのは `Enable-ScheduledTask`）。登録の削除は `Unregister-ScheduledTask`
- 手動の `--race` を混ぜてよい（記録済みのレースは autorun が飛ばす。同時に動くと page ロックで片方が終了 1 になり、autorun は 1 回だけ再試行する）

## 8. 既知の妥協

- W4a の答え合わせツール（タスクフォルダの使い捨て）に自動テストは無い。照合は既存のテスト済みの関数（`betslog.settle_rows`・`summarize_day`・`today._read_outcomes`・`_read_final_odds`）を呼ぶだけにして、コード評価で見てもらう

## 9. やらないこと

- ゲート 1 の再実行・`reports/gate1_judgment.json` の変更、テスト期間の再評価、閾値・モデル・`config.yaml` の変更、main へのマージ
- 投票・実購入・投票サイトへのアクセス、`--record` の自動化
- 測定期間の値の固定（14 日後）、基準 1・2 の集計（評価のときの別タスク）
- `today.py`・`betslog.py`・`pagefetch.py`・`fetch.py` の挙動の変更（`--race` の再実行で行が置き換わる挙動も変えない。autorun 側で飛ばす）
- バックアップの自動化、S4U での登録、既存のタスク（BoatEvFetchLong など）の変更・削除
- 2026-12-23 中の本番の実行（`--race`。`autorun` の実行モードは W3-3 の全レース締切後の通しだけ）
