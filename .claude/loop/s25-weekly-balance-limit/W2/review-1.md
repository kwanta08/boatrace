VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

対象：`git -C C:/Users/81901/boatev-s25-wt diff c095088 72bb895 -- boatev/autorun.py tests/test_autorun.py`（W2、1 周目）
基準：plan.md rev 3 の W2・2.9・A16〜A18・A20、state.md の不変条件、W0/report.md の仮決め 7〜9、rubric-code.md（REVIEW.md は分岐元 9c99c53 に無い）

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 2.9 子の種類 2 つ・引数・タイムアウト 600/300 | autorun.py:56-57, 65-66, 151-154 | test_weekly_steps_at_end_of_day（child_args と timeout の assert） | 充足 |
| A16 一日の最後、`today --status` の後に `weekly --update` → `weekly --status`。朝には何も足さない。本判定の子の順序は従来どおり | autorun.py:604-606（`day.status()` の直後、status と同じ条件の中）、539-553 | test_weekly_steps_at_end_of_day（`runner.calls` 全体の完全一致、1 本ずつ、「まとめ」より前） | 充足 |
| A17 終了 1・2・タイムアウトで `[異常]` 1 行、打ち切らない、本判定の時刻・順序は成功時と同じ、`--update` 失敗でも `--status` は動く、終了 1 | autorun.py:545-553（`_usage_abort` を通さない、ループで両方回す）、run_day:614 | test_weekly_failure_does_not_touch_main_steps[exit-1/exit-2/timeout] | 充足 |
| A18 `weekly/STOP` で 2 段を飛ばし 1 行、`[異常]` なし、終了 0 | autorun.py:177-178, 541-544 | test_weekly_stop_file_skips_weekly_only | 充足 |
| 2.9 STOP・打ち切りのときは週次を動かさない | autorun.py:604（status と同じ条件） | test_weekly_not_run_when_day_aborted（打ち切り）、既存 test_stop_file_during_wait（`calls == []`、STOP） | 充足 |
| A20 本物の子で週次の 2 段が終了 0 | autorun 側は上と同じ（子の引数・段の位置） | test_run_day_with_real_children（W0 で追加、W2 は変更なし） | W2 側は充足。テストは W1b の `boatev weekly` CLI 待ちで赤（下記） |
| W2：既存テストの本判定の子の並び・時刻の期待値を変えない | tests/test_autorun.py:100-108（`main_calls`・`cmds` の絞り込み）、469, 647-648, 698-699 | 既存 70 本 | 充足（下の「既存テストの書き換え」） |

A20 の赤の中身を本体と同じコマンドで確かめた（75 passed / 1 failed）。失敗は `boatev: error: argument <command>: invalid choice: 'weekly'` による子の終了 2 で、W2 の範囲では直せない。同じログで、週次の子が終了 2 を返してもその日を打ち切らず（`[異常]` 2 行、`まとめ` は出る）、本物の子でも A17 の振る舞いになっていることが見える。A20 が緑になることは W1b の後に確かめる必要がある。

## 指摘
なし。

確かめたこと（特に見てほしいと言われた点）：
- **本判定の段に効く経路**：`day.weekly()` を呼ぶのは run_day:606 の 1 か所だけで、`day.status()` の後、`summary` の前、`abort_code is None and not stopped` の中にある。朝の段取り（morning/_settle/_prepare）とレースのループ（run_races/_attempt）には差分が無い。週次の結果が `abort_code`・`stopped`・`races` を書き換える経路は無い（`check_stop=False`、`_usage_abort` を呼ばない）。なので、週次の子が終了 1・2・130・タイムアウトのどれを返しても、本判定の子の実行・順序・時刻は変わらない。変わりうるのは「まとめ」の時刻（最大 600+300 秒遅れる。plan W2 の「壊しうる既存挙動」に書いてある）と、`[異常]` による終了 1 だけ
- **終了コード**：週次の失敗は `log.anomalies` を増やすだけなので 1。終了 2 は `_usage_abort` を通らないので打ち切りの 2 にはならない。4（ロック）・130（Ctrl-C）・5（内部エラー）は run_autorun が外側で受ける。週次の子の実行中の Ctrl-C と内部エラーは、`today --status` の実行中と同じ扱い（130/5、まとめは書かれない）で、その時点で本判定の段はすべて終わっている
- **タスクの時間上限**：ops/register_autorun_task.ps1:50 は `ExecutionTimeLimit` 20 時間（05:40 起動で 01:40 まで）。最終レース 22:50＋status 300 秒＋週次 900 秒でも収まる
- **既存テストの書き換えが担保を弱めていないか**：`main_calls()` は `argv[0] != "weekly"` で除くだけなので、本判定の子の並び・回数の assert（cmds() を使う 20 か所あまり）の強さは前と同じ。書き換えた 3 本（test_autorun_makes_no_http_request の 7 本、test_status_runs_at_end、test_log_and_jsonl_written）も、本判定の子の数・最後の子・最後の JSONL の kind は前と同じ値を見ている。弱まったのは「その子の後には何も起動しない」の形の assert（test_stop_file_during_morning_child:606-607、test_child_exit_2_stops_the_day:686-691）が週次の子を見なくなった点だが、補われていることを変異で確かめた（git archive した一時コピーの autorun.py を書き換え、A20 を除いて test_autorun.py を実行。作業ツリーは変えていない）：
  - 週次を `stopped` に関係なく動かす → test_stop_file_during_wait が落ちる
  - 週次を `abort_code` に関係なく動かす → test_weekly_not_run_when_day_aborted が落ちる
  - 週次を status の前に置く／朝の prepare の前に置く → test_weekly_steps_at_end_of_day と test_weekly_failure_does_not_touch_main_steps[timeout] が落ちる
  - 週次の終了 2 を `_usage_abort` に通す → test_weekly_failure_does_not_touch_main_steps[exit-2] が落ちる
  - `--update` の失敗で `--status` を飛ばす → A17 の 3 本が落ちる
  - `check_stop=False` を外す → どれも落ちない（STOP が週次の子の実行中に置かれたときだけ、終了 1 が「STOP で止めた」の 0 になる差。status と同じ扱いにした実装は plan 2.9 どおりで、指摘にはしない）
- **`weekly/STOP`**：`weekly_stop_path` = `today.today_dir(data_dir) / "weekly" / "STOP"`。A18 のテストはこのパスをそのまま書いて固定し、test_weekly.py:232 は `weekly.stop_path == input_path.parent / "STOP"` を固定しているので、2 か所の定義がずれれば両方のテストのどちらかが落ちる。チェックは週次の段の直前にある（実行中の autorun でも一日の最後の段の前に効く、plan 2.10）。ログは `週次は止めてある: <パス>` で `[異常]` ではない（仮決め 9 に合う）
- 参考（数えない）：autorun の `STOP` が `today --status` の実行中（check_stop=False）に置かれた場合、週次の 2 段は動く。plan 2.9 は「`today --status` と同じ条件」と決めており、本判定にも影響しないので指摘にしない
- 不変条件：today.py・betting.py・betslog.py・backtest.py・config.py・config.example.yaml は差分に無い。autorun は HTTP を出さない（週次の子も偽の runner。test_autorun_makes_no_http_request はそのまま通る）
- protect：tests/test_autorun.py の W0 追加分（A16〜A18・A20）は 8096f13→72bb895 で変わっていない（8096f13..c095088 は差分なし、c095088..72bb895 の差分はファイル末尾への追加と FakeRunner だけ）
- lint：変更した 2 ファイルで ruff check・format --check とも緑。autorun の `run_day`・`_Day`・`child_args`・`CHILD_TIMEOUT_SEC` を test_autorun.py 以外から呼んでいる箇所は無い（rg）
- 文書：autorun.py の module docstring と run_day の docstring を更新している。spec.md:284-285（W3）の記述（一日の最後・失敗は `[異常]` で終了 1・打ち切らない・`weekly/STOP`）と実装は合っている。CLAUDE.md で古くなった行は無い

## 既存
- なし

## 確認できなかったこと
- A20 の緑 — W1b の `boatev weekly` CLI が無いので、worktree で test_run_day_with_real_children が赤（`invalid choice: 'weekly'`）。W1b の後に、本体で test_autorun.py 全体を再実行して確かめる必要がある
- 本物の子での週次のタイムアウト（600 秒）での kill — subprocess_runner は変わっておらず、偽の runner のタイムアウト（A17 timeout）だけを見た
- worktree には未追跡の boatev/weekly.py（W1a の作業中）がある。W2 の評価には 72bb895 のコミット済みの内容を使い、weekly.py は見ていない
