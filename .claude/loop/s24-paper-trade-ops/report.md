# report — s24-paper-trade-ops（ペーパートレードの当日運用の自動化、2026-12-23〜24、実行PC）

## 要判断

どちらも 12/24 の開始を止めるものではない（今の設定のまま回る）。

1. **`data/today/` のバックアップ先**（spec「当日の運用フロー」の「消さずにバックアップ」）：自動化していない（plan 仮決め 11。置き場は利用者が決めること）。
   - 選択肢：(a) 週 1 回、手で外付けドライブ等に `data\today\` を丸ごとコピー (b) autorun の最後に、決めたフォルダへ `bets_log`・`odds_t5`・`autorun` のログを毎日コピーする段を足す（別タスク） (c) OneDrive 等の同期フォルダへ同様にコピー
   - 本体の推奨：(a) で始め、置き場が決まったら (b)。取り直せないのは bets_log・odds_t5・保存ページ（`data/today/pages/`）
2. **タスクのログオンの種類**：既存のタスクと同じ Interactive（ログオン中だけ動く）で登録した（plan 仮決め 10）。Windows Update などで夜間に再起動し、ログオンしないままだと 05:40 に起動しない（ログオンすると StartWhenAvailable で起動する。締切 3 分前を過ぎたレースは「起動前に締切」として試行しない）。
   - 選択肢：(a) このまま。PC をログオンしたままにし、Windows Update のアクティブ時間を 5〜23 時にする (b) 「ログオンしているかどうかにかかわらず実行する」（S4U）で登録し直す（この環境では未検証。別タスクで確かめてから）
   - 本体の推奨：(a)

## 変更

### W1 `boatev/autorun.py`（新規）・`tests/test_autorun.py`（新規）— 1 日分の自動運用の本体（担当 implementer）

- `run_autorun`（外側）→ `run_day`（朝の段取り → レース → `today --status` → まとめ）。各段は `python -m boatev …` の**子プロセス**として 1 本ずつ実行し、autorun 自身は HTTP を出さない。ページを取るのは子の `today --race`（ロックを取った直後と最後の応答の後に 3 秒待つ既存の実装、`today._race_locked`）と朝の `odds`（RateLimiter で 3 秒間隔、page ロック）だけ
- **朝の段取り**（当日の `prepared.json` が無いとき）：前日 Y の `today --settle` →（Y の bets_log があれば）`odds --from Y --to Y` → `pageparse --from Y --to Y` → `today --settle --date Y` → `today --prepare`
  - 精算の最後の終了が 0 でなければ 10 分おきに `--settle --date Y` を再試行（精算の試行は合計 4 回まで。尽きたら `[異常]` を書いて進む）。prepare は 10 分おきに最大 12 回。諦めたらその日のレースは回さない
  - odds・pageparse の失敗は `[異常]` を書いて次へ。どの子でも終了 2（設定・role）はその日を打ち切る。タイムアウト・想定外の終了コードは終了 1 と同じ扱い
- **レース**：当日の processed の races を締切順に。初回は締切 7 分前（`FIRST_LEAD`）に `today --race <jcd> <R>`
  - 終了 0 で完了。終了 3（展示前）は 60 秒後（`RETRY_GAP`）に再試行し、開始が締切 3 分前（`LAST_START`）を過ぎる試行はしない（最大 5 回：−7〜−3 分）
  - 終了 1・タイムアウト・想定外の終了コードは 1 回だけ再試行（`MAX_ERROR_ATTEMPTS = 2`）
  - 試行の直前に当日の bets_log を読み、その race_id の行があれば実行しない（再起動・手動の `--race` の後でも二重に記録しない。`--race` を再実行すると行が置き換わるため）。bets_log が読めなければ実行しない
  - 5 レース続けて「失敗」か「展示前のまま」で終わったらその日のレースを打ち切る（`MAX_CONSECUTIVE_BAD_RACES`。サイトが 403/429 を返し続けるときに要求を出し続けない）
  - 起動時点で締切 3 分前を過ぎたレースは試行せず「起動前に締切」（`[異常]` 1 行にまとめる）。実行中に間に合わなかったものは「時間切れ」
  - 1 レースの試行中の想定外の例外はトレースバックを `[異常]` で書き、そのレースは「失敗」にして続ける
- **STOP**：`data/today/autorun/STOP` があれば、起動時はすぐ終わり、実行中は子の終了後か待ちの 30 秒以内に止まる（朝の段取りの子の後も）。消すまで毎朝すぐ終わる。終了 0
- **二重起動の防止**：`data/today/autorun/.lock`（`fetch._try_lock`、`betslog.log_lock` と同じ使い方）。取れなければ終了 4
- **ログ**：`data/today/autorun/<YYYYMMDD>.log`（UTF-8・追記・1 行ごとに書く。子の出力はインデント、異常は行頭 `[異常]`、最後に「まとめ」）と `<YYYYMMDD>.jsonl`（子 1 本ごとの行＋各レースの最後の結末 `race_outcome`）
- **終了コード**：0 異常なし / 1 異常あり / 2 子の終了 2 で打ち切り / 4 二重起動 / 5 内部エラー（トレースバックは day ログ、開けなければ `%TEMP%\boatev-autorun-crash-*.txt`）/ 130 中断
- 定数は 1 か所（`FIRST_LEAD` 7 分・`RETRY_GAP` 60 秒・`LAST_START` 3 分・精算 10 分おき 4 回・prepare 10 分おき 12 回・子のタイムアウト race 300 秒／prepare・odds 3600 秒／settle・pageparse 1800 秒／status 300 秒）

### W2 CLI・本物の子プロセス・`--plan`・spec・登録スクリプト（担当 implementer）

- `boatev/autorun.py` に追加：
  - `subprocess_runner`：`[python, -m, boatev, …, --config <絶対パス>]` を `subprocess.run` で 1 本ずつ起動して終わるまで待つ。`PYTHONIOENCODING=utf-8`・`stdin=DEVNULL`・標準出力と標準エラーをまとめて UTF-8（不正なバイトは置換）・Windows では `CREATE_NO_WINDOW`。タイムアウトで子を止める
  - `child_python`：pythonw.exe から起動されたら同じ場所の python.exe を子に使う
  - `run_plan`：`boatev autorun --plan` で当日の予定（レースごとの初回の時刻・締切、準備の有無、STOP の有無）を表示するだけ（子を起動しない・ファイルを書かない・HTTP なし、どの role でも可）
- `boatev/cli.py`：サブコマンド `autorun [--plan] [--config]`。実行は role=exec のときだけ（それ以外は何も書かず終了 2）
- `tests/test_cli.py`：コマンド一覧（完全一致）に `autorun`
- `docs/spec.md`：システム構成のコマンド表に `boatev autorun` の 1 行、当日の運用フローの最後に「実行PCでは手順1・2・4を `boatev autorun` が自動で回す（毎朝05:40にタスクスケジューラから起動し、各レースの初回を締切7分前、「展示前」は1分おきに締切3分前まで再試行。子のコマンドは1本ずつ実行する）」。brief に spec の変更の指示は無いが、基準 2 は「`--race` を実行する時刻」に依存する（変えたら測定期間からやり直し）ので、時刻の規則を spec に残した
- `ops/register_autorun_task.ps1`（新規）：タスク `BoatEvPaperTrade` を登録する。操作は `.venv\Scripts\pythonw.exe -m boatev autorun --config <repo>\config.yaml`（開始フォルダはリポジトリ）、毎日 05:40、ExecutionTimeLimit 20 時間・MultipleInstances IgnoreNew・StartWhenAvailable・電池でも開始/停止する設定なし、Interactive・Limited。`-StartDate` を省くと「次に来る 05:40」（plan では「翌日」としていた。評価の参考指摘で変えた）。初回が現在以前なら止まる（登録直後に起動して当日の本番記録ができるのを防ぐ）
- `boatev/today.py:922`：コメント 1 行（旧手順の引用「展示後、締切 10〜5 分前」→「展示の掲載後、締切 7〜5 分前が目安」。s23 の申し送り）

### W3 タスクの登録と起動の確認（担当 本体）

- 登録（17:58）：`powershell -NoProfile -ExecutionPolicy Bypass -File ops\register_autorun_task.ps1 -StartDate 2026-12-24`。**次回実行 2026-12-24 05:40**（`logs/task-registered.txt`、Export-ScheduledTask の XML を含む）
- `--plan`（17:59）：2026-12-23 は 14 場 168 R、初回 08:28（唐津 1R）〜22:43（若松 12R、締切 22:50）（`logs/plan-20261223.txt`）
- 一時フォルダでの起動経路の確認（18:04）：本番と同じ pythonw の操作の一時タスクで、一時フォルダの config（prepared.json あり・締切 01:00/02:00 の 2 レースだけ＝ネットワークなし）を指して実行。スケジューラ → pythonw → 子の python.exe → CLI の `today --status` が通り、ログ（UTF-8）・JSONL・LastTaskResult 1（起動前に締切の異常）が期待どおり。一時タスクと一時フォルダは削除（`logs/sandbox-check-20261223.txt`）
- 本番データでの実行モードの通し（W3-3、22:55:51 起動〜22:57:07 まとめ）：12/23 の全レースの最後の試行時刻（若松 12R の締切 22:50 − 3 分＝22:47）の後に、本番と同じ操作（`pythonw.exe -m boatev autorun --config <repo>\config.yaml`、開始フォルダはリポジトリ）の 1 回だけの一時タスク `BoatEvPaperTradeCheck` で実行した。結果はすべて期待どおり（`logs/check-run-20261223.txt`）：
  - `today --settle`（前日 12/22）：bets_log に無いので何も取らず終了 0（2 秒）。前日の bets_log が無いので `odds`・`pageparse` の段は飛んだ
  - `today --prepare`：終了 0（64 秒）。LZH は B・K の 12/22・12/23 の 4 件（エラー 0）、parse（12/23 の K は若松が「データ未登録の場」＝最終レースの直後で未掲載）、履歴 365 日、14 場 168 R の準備
  - レース：168 件すべて「起動前に締切」（`[異常]` 1 行にまとめて出る）。`today --race` は 1 本も起動していない（ページの取得 0）
  - `today --status`：bets_log 0 行・残り 10,000 円。まとめ「レース 168 件（起動前に締切 168）、異常 1 行」。LastTaskResult 1
  - 一時タスクは削除した
- 退避とクリーンの確認（W3-4、22:57）：W3-3 で作られた `data/today/`（`prepared/20261223/`・`autorun/` のログ・JSONL・.lock）を丸ごと `data/smoke/s24-20261223/today/` に移した（消していない。s21・s22 と同じ扱い）。移した後は `data/today/` が無く、`today --status` は bets_log 0 行・残り 10,000 円、`BoatEvPaperTrade` は Ready・次回 2026-12-24 05:40（`logs/status-before-start.txt`）。スモークは `data/smoke/s21-20261223/`・`s22-20261223/`・`s24-20261223/` にあり、本番の `data/today/` には入っていない（brief 方針 2）

### W4 スモークの答え合わせ（W4a ツール：implementer、W4b 実行：本体）

- `tools/smoke_settle_check.py`（タスクフォルダの使い捨て）：`data/smoke/s21-20261223/today/` の bets_log・odds_t5 を、processed の 12/23 の成績と確定オッズで `betslog.settle_rows`・`summarize_day` に通し、1 行 1 レースの表と集計を `data/smoke/s21-20261223/settle-check/` に JSON と TXT で書く。`data/today/` を読まない・書かない、スモークのファイルを書き換えない
- 取り込み（W4b、2026-12-24 00:05〜00:15、`logs/w4b-*.txt`）：`download`（12/23 の B・K、LZH 2 件、エラー 0）→ `parse`（results 1,008 行＝168 R 全部、データ未登録の場なし）→ `odds --from 2026-12-23 --to 2026-12-23`（168 リクエスト・保存 168・エラー 0、522.8 秒＝平均 3.1 秒間隔、直列）→ `pageparse`（odds_win 987 行、単勝 0.0 の艇 20、before_info は k_proxy 1,008）
- 答え合わせ（`logs/smoke-settle-check.txt`、出力は `data/smoke/s21-20261223/settle-check/`、終了 0＝未精算 0）：

  | レース | 判定 | 艇 | T-5 | 確定 | 変化率 | EV(T-5) | p\*×確定 | 着 | 推奨 → 払戻 |
  |---|---|---|---|---|---|---|---|---|---|
  | 戸田 6R | 買い | 2 | 18.0 | 3.5 | −80.6% | 2.686 | 0.522 | 3 着 | 200 → 0 円 |
  | 浜名湖 6R | 買い | 1 | 9.5 | 2.6 | −72.6% | 3.450 | 0.944 | 1 着 | 100 → 260 円 |
  | 児島 6R | 買い | 2 | 6.7 | 6.2 | −7.5% | 1.386 | 1.283 | 4 着 | 100 → 0 円 |
  | 津 7R | 買い | 5 | 33.7 | 4.4 | −86.9% | 5.649 | 0.738 | 3 着 | 100 → 0 円 |
  | 徳山 12R | 買い | 1 | 1.4 | 1.2 | −14.3% | 1.141 | 0.978 | 1 着 | 100 → 120 円 |
  | びわこ 6R | 見送り（100 円未満、候補） | 5 | 15.7 | 5.0 | −68.2% | 1.251 | 0.398 | 3 着 | — |
  | 津 6R | 見送り（100 円未満、候補） | 5 | 30.0 | 5.3 | −82.3% | 1.787 | 0.316 | 2 着 | — |
  | 徳山 10R | 見送り（100 円未満、候補） | 3 | 12.7 | 7.7 | −39.4% | 1.128 | 0.684 | 2 着 | — |

  （ほかの見送り 7 件は条件を満たす候補なし＝候補艇なし）
  - 買い 5 件：的中 2・外れ 3・返還 0。推奨額 600 円 → 払戻 380 円、収支 −220 円、回収率 63.3%（5 件なので回収率に意味は無い）
  - 買い目の T-5 → 確定の変化率の中央値 −72.6%、確定オッズで EV（p\*×確定）≥ 1.0 を保ったのは買い 1/5 件（20%）、候補艇 3 件（p\*×確定 0.398・0.316・0.684）を分母に入れると 1/8 件（12.5%。候補を基準 1 の分母に入れるかは評価のときに決める）。買い＋候補艇 8 件の変化率の中央値 −70.4%。T-5 を記録した全艇 69 艇の中央値 −14.3%
  - 実行後も `data/today/` は無く、`today --status` は 0 行・残り 10,000 円（`logs/status-after-w4b.txt`）。スモークのファイルは書き換えていない（増えたのは `settle-check/` の 2 ファイルだけ）

### W5 記録（担当 本体）

- ROADMAP：frontmatter、フェーズ表の s11 の行の末尾、s11 節の開始手順の見出しに自動運用の指し、s24 節、ループ外の「ペーパートレード」の行（開始 2026-12-24・自動運用）と「基準 2 の補正値」の行（`--race` の時刻の規則）
- このフォルダ：`state.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1〜2.md`・`review-code-W2-1〜2.md`・`review-code-W4a-*.md`・`review-code-all-*.md`・`report.md`（これ）・`vault-notes.md`・`logs/`・`tools/`

## 止め方・確認方法

- **毎朝の確認**（前日の分）：
  - `Get-ScheduledTaskInfo -TaskName BoatEvPaperTrade`：LastRunTime・LastTaskResult（0 異常なし／1 異常あり／2 設定・role・子の終了 2 で打ち切り／4 二重起動／5 内部エラー／130 中断／267009 実行中）・NextRunTime
  - `data\today\autorun\<YYYYMMDD>.log` の最後の「まとめ」（記録・記録済み・展示前のまま・失敗・時間切れ・起動前に締切・締切なし・未実施の件数と異常の行数）
  - 異常の行だけ：`Select-String -Path data\today\autorun\*.log -Pattern '\[異常\]' -Encoding UTF8`
  - 予算と判定：`.venv\Scripts\python.exe -m boatev today --status`（当月の推奨累計・残り・当日の損益・損切り・当月の過去日の未精算）
  - 今日の予定：`.venv\Scripts\python.exe -m boatev autorun --plan`（準備の有無・STOP の有無も出る）
  - 内部エラー（終了 5）でログが開けなかったとき：`%TEMP%\boatev-autorun-crash-*.txt`
  - 終了 2 でログに理由が無いとき（設定を読めずにログを開く前に終わった場合。pythonw なので画面にも出ない）：手で `.venv\Scripts\python.exe -m boatev autorun --plan` と `.venv\Scripts\python.exe -m boatev today --status` を実行して、出るエラーを見る
- **今日だけ止める・止め続ける**：`data\today\autorun\STOP` を作る（中身は空でよい）。実行中は子の終了後か 30 秒以内に止まる。**消すまで毎朝すぐ終わる**ので、再開するときは消す
- **すぐ止める**：`Stop-ScheduledTask -TaskName BoatEvPaperTrade`（実行中の子は最後まで走る。bets_log の書き込みは一時ファイル → 置き換えなので途中で壊れない）
- **翌日以降も起動しない**：`Disable-ScheduledTask -TaskName BoatEvPaperTrade`（戻すのは `Enable-ScheduledTask`）。登録の削除は `Unregister-ScheduledTask -TaskName BoatEvPaperTrade`。登録し直すのは `ops\register_autorun_task.ps1`
- **手動の操作を混ぜるとき**：まだ記録されていないレースなら手で `today --race` を実行してよい（記録済みのレースは autorun が飛ばす。同時に動くと page ロックで片方が終了 1 になり、autorun は 1 回だけ再試行する）。**記録済みのレース（`--status` やログで確かめる）は手で再実行しない**（`--race` の再実行は bets_log の行を置き換え、判定と締切 5 分前オッズが後の時刻のものになる＝基準 2 の測定が変わる）。手で `boatev odds` を長く動かすと、その間の `--race` は終了 1 になる
- **前々日以前の未精算**：autorun が精算するのは前日だけ。PC が止まっていて起動しなかった日があれば、`today --status` の「当月の過去日の未精算」を見て、手で `today --settle --date <その日>`（確定オッズも要るなら `odds` → `pageparse` → `--settle --date`）
- **再起動**：当日の `prepared.json` があれば朝の段取りを飛ばし、記録済みのレースも飛ばすので、日中に `Start-ScheduledTask` で起動し直してよい

## 検証

- ruff 2 本 exit 0、pytest **1,419 passed / 1 skipped**（開始時 1,349 から新規 70 件＝`tests/test_autorun.py` の 60 関数（パラメタ化を含めて 70 件）。`tests/test_cli.py` は一覧の更新だけ。skip は既存の `tests/test_precheck.py:530`）。コミット #1 の前（18:15）とコミット #2 の前に実行
- 保護ファイルの sha256：`models/blend.json`・`models/fundamental.json`・`models/fundamental.txt`・`reports/gate1_judgment.json`・`config.yaml` は開始時（12/23 17:00）と同じ。ゲート 1 は再実行していない。閾値・モデルは変えていない
- 実機：タスクの登録（`logs/task-registered.txt`）、一時フォルダでの起動経路（`logs/sandbox-check-20261223.txt`）、本番データでの実行モードの通し（`logs/check-run-20261223.txt`）、開始前のクリーンの確認（`logs/status-before-start.txt`・`logs/status-after-w4b.txt`）
- ページの取得はこのタスクで `odds --from 2026-12-23 --to 2026-12-23` の 168 件だけ（直列・平均 3.1 秒間隔・page ロック）。`today --race` は 1 回も起動していない。LZH は W3-3 の 4 件と W4b の 2 件（2 秒間隔は既存の実装）。投票・投票サイトへのアクセスはしていない
- 評価：plan 2 周（R1 MAJOR 3 → R2 APPROVE）、W1 2 周（R1 BLOCKER 1 → R2 APPROVE）、W2 2 周（R1 MAJOR 1 → R2 APPROVE）、W4a 2 周（R1 MAJOR 2 → R2 APPROVE）、全体差分 1 周 APPROVE（MINOR 4 は記録側で直した）＋ W3-3・W4b の結果の記録の確認（`review-code-all-2.md`）
- コミット：#1 `3da7f82`（12/23 18:20、コードと記録の下書き）、#2（12/24、W3-3・W4b の結果と記録の仕上げ）

## 発見

1. **スモークの答え合わせで、締切 9〜2 分前のオッズは確定までに大きく下がった**：買い 5 件の変化率の中央値 −72.6%、確定オッズで EV（p\*×確定）≥ 1.0 を保ったのは買い 1/5 件、候補艇を含めると 1/8 件（ゲート 2 基準 1 は 80% 以上）。買い＋候補艇 8 件でも中央値 −70.4%（T-5 を記録した全艇 69 艇では −14.3%）。EV が高く出た艇ほど T-5 のオッズが薄く、確定で大きく下がっている（津 7R 33.7 → 4.4、戸田 6R 18.0 → 3.5）
   - 5 件だけなので結論は出せない。2026-12-23 の決定（s21 要判断 1 の (a)：手順を変えずに始め、最初の 1〜2 週の `--settle` で T-5 → 確定の差を測る）のまま進める。測定期間の値は 14 日後に固定する（今は固定しない）
   - 本体の推奨：開始から 1 週ほどで、毎朝のログの `--settle --date` の出力（「買い目の艇の T-5 − 確定」と「確定オッズで EV ≥ 1.0 を保つ割合」。この割合は買いの行だけで数えるので、候補艇を含む基準 1 そのものではない）を見る。同じ傾向なら、s21 要判断 1 の (b) `--race` を締切に寄せる（autorun の `FIRST_LEAD` を変える）か (c) 薄いオッズのレースを見送る規則、を別タスクで比べる。どちらも基準 2 の測定期間はやり直しになる
2. **朝の段取りの所要時間の実測**：`prepare` 64 秒（LZH 4 件）、前日分の `odds` 1 日 168 ページ 522.8 秒（平均 3.1 秒、s23 の見積もり 8〜10 分どおり）、`pageparse` 35 秒。前日に記録がある日の朝は各段の和で約 10.5 分（settle 2 秒＋odds 523 秒＋pageparse 35 秒＋prepare 64 秒。autorun での実測ではない）、05:40 の起動なら 05:51 ごろに終わる見込み。最初のレースの初回は 08:28 前後（唐津・徳山・芦屋のモーニング）
3. **当日の K は最終レースの直後には未掲載**：22:55 の prepare で、12/23 の K は若松（最終 22:50）が「データ未登録の場」だった。0:05 には全場（results 1,008 行）そろっていた。05:40 の朝の段取りの時点では前日の K は全場ある見込み
4. **plan からの差分**（いずれも評価で確認済み）：精算の再試行の定数 `SETTLE_RETRY_GAP`・`SETTLE_MAX_ATTEMPTS` を足した。レースの結末に `unattempted`（STOP・打ち切りで試行しなかった）を足した。「時間切れ」は連続の打ち切りに数えない。STOP と子の終了 2 のときは最後の `today --status` を実行しない。`ops` スクリプトの `-StartDate` の既定を「次に来る 05:40」にし、初回が過去なら止まるようにした
5. **仮決めした解釈**（plan §3）：子プロセス方式、初回 7 分前・展示前は 1 分おきに 3 分前まで・終了 1 は 1 回再試行、精算は合計 4 回まで、再起動は `prepared.json` で朝を飛ばす、「展示前のまま」も異常、5 レース連続で打ち切り、ログは `data/today/autorun/`、pythonw でウィンドウを出さない、Interactive、バックアップは自動化しない、締切の変更には追従しない
6. **確かめていないこと**：`Stop-ScheduledTask` のとき実行中の子が最後まで走るか（読みでは走る。残った子はロックで守られる）、タイムアウトで子を止めたときの 7-Zip の孫プロセス、S4U での登録、当日の締切の変更への追従。12/24 05:40 の本番の初回は、このセッションの後に動く（翌朝のログで確かめる）。W3-3 で通ったのは「前日の記録なし」の分岐だけで、12/24 の朝も同じ（12/23 の本番記録は無い）。autorun が `--race` を実際に動かすのは 12/24 08:28 ごろが最初、確定オッズの段（odds → pageparse → `--settle --date`）を通すのは 12/25 05:40 が最初
7. **Vault に記録したもの**（`vault-notes.md`、転記待ち）：ADR 0046（自動運用の形）、ADR 0047（時刻の規則）、Gotcha 4 件（STOP が朝の段取りで効かない／pythonw で例外が消える／リダイレクトで cp932 の UnicodeEncodeError／記録の Windows のパスが制御文字になる）、session
8. **ループの実績**：plan 2 周、W1・W2・W4a 各 2 周、全体差分 1 周。flag によるモデルの切り替えは無かった。偽の runner と偽の時計のテストでは「1 本ずつ」が自明に通るので、本物の runner が子の終了まで待つテスト（W2）で担保した。評価役はそこと、朝の段取りの STOP、テストの無い受入基準（`CREATE_NO_WINDOW` など）を突いてきた
