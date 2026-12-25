VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 1

対象：worktree C:/Users/81901/boatev-s26-wt の `git diff f308ddc e942880`（boatev/autorun.py・boatev/cli.py・tests/test_autorun_snapshot_plan.py）。W3 評価 1 周目。
REVIEW.md は分岐元（f308ddc）に無い。ルーブリックは rubric-code.md。

実行した検証
- 指定の 3 ファイル（test_autorun.py・test_autorun_snapshot_plan.py・test_cli.py）：4 回のうち 3 回 256 passed、1 回 1 failed（既存 1 を参照。スナップショットと無関係の既存テスト）
- ruff check / format --check（差分の 3 ファイル）：緑
- 保護テスト：`git diff d5d41d0 e942880 -- tests/test_autorun.py tests/test_cli.py tests/test_shadow.py tests/test_snapshot.py` は空（変えていない）
- 使い捨ての検査（worktree の外）：C:/Users/81901/AppData/Local/Temp/s26-rv3-probe/test_probe.py・kill_overhead.py。worktree は変更していない（`git status --short` 空）

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C4 T-10・T-2 を autorun が取る／取れない回は理由つきの欠測 | autorun.py `_snap_take` 693–719、`_snap_write_missing` 721–741 | test_snapshot_children_around_main_judgement、test_autorun_writes_missing_only_when_child_left_no_rows、test_no_slot_when_window_is_taken_by_main_judgement | 満たす |
| C6 本判定の子・status/weekly の時刻・異常の行・終了コード・最後の行が off と同じ | `run_races` 534–565 の 3 か所、`_snap_until` 650–672、`run_day` 845–849 | test_on_off_same_main_fixed_scenes（12 場面）、test_on_off_same_main_random_scripts（30）。自分でも密な乱数 400 場面（子の所要 34.9・35 秒、STOP 35%、本判定 300 秒のタイムアウトを含む）を回して一致 | 部分的（指摘 1：偽の時計では見えない経路で本判定の開始が後ろにずれる） |
| C7 スナップショットの失敗・例外を入れても本判定を続ける | `snap_plan` 624–634、`snap_until` 636–646、`snap_report` 747–767、`_snap_give_up` 615–622 | test_snapshot_exceptions_do_not_touch_main（7 場面） | 満たす |
| C9 直列・子は 1 本ずつ | 子は `run_child`（同期）だけで起動。スナップショットの子は 705–709 | assert_snapshot_rules（overlaps == 0、b.start >= a.end）、test_real_child_killed_on_timeout_releases_page_lock | 満たす |
| 2.5 規則 1・2（本判定が先、GUARD 以上あるときだけ） | 662–664、669–671 | assert_snapshot_rules（次の本判定まで 40 秒以上） | 部分的（指摘 1） |
| 2.5 規則 3・4（窓の終わり順に 1 本、1 回だけ、no_slot） | `_slot_order` 283、655–667 | test_plan_windows_and_order、test_no_slot_…、assert_snapshot_rules（重複なし・窓の中） | 満たす |
| 2.5 規則 5（終了 0 以外・タイムアウトで行が無いときだけ欠測） | 710–719 | test_autorun_writes_missing_only_when_child_left_no_rows | 満たす |
| 2.5 規則 6（打ち切り・STOP の後はしない、shadow/STOP） | 564、`_snap_stop` 647–648、652、`run_day` 845–848、695–704 | test_no_snapshot_rows_after_abort_or_stop、test_shadow_stop_file_skips_snapshot_children_only、fixed の child-exit-2・five-bad | 満たす |
| 2.5 規則 7（[異常] にしない） | スナップショットの経路は `log.line` と `log.output`（行頭 4 空白）だけ | on/off の anomaly_lines 一致、test_autorun_writes_missing…（anomaly_lines == []） | 満たす |
| 2.5 規則 8（STOP の拾い方） | 子は `check_stop=False`（709）、`_snap_wait` 674–680 と `_snap_stop` は読むだけ | fixed の stop-during-snapshot-child・stop-during-wait・stop-after-last-race。一日の最後の待ちの間の STOP は自分で確認（test_e6：day.stopped を立てず最後の行は `まとめ:`、終了コードは off と同じ、残りの T-2 は子も行も無し） | 満たす |
| 2.5 規則 9（例外の囲い） | 上の C7 と同じ | 同上 | 満たす |
| 一日の流れ（status → 週次 → 残りの T-2 → スナップショットの 1 行 → まとめ） | `run_day` 845–854 | test_snapshot_children_around_main_judgement（並びと lines[-2]・[-1]） | 満たす |
| 起動時に窓が過ぎたものは予定に入れない | `plan_snapshots` 287–304 | test_plan_skips_passed_windows_and_settled_races、fixed の late-start | 満たす |
| jsonl（kind snapshot／snapshot_skip） | `run_child` 385–396、`_snap_skip_record` 682–691 | test_snapshot_children_around_main_judgement、test_autorun_writes_missing…、test_no_slot_… | 満たす |
| cli は snapshots を有効にして呼ぶ | cli.py 502–507 | test_cli_autorun_enables_snapshots | 満たす |

## 指摘
### [MAJOR] 1. 時刻の来た本判定の前に no_slot の書き込みをし、GUARD の判定も書き込みの前に読んだ時刻でしている
- ファイル:行：boatev/autorun.py 654–664（`_snap_until`）。呼び出しは 539（`self.snap_until(r.next_time)` が `wait_until` の前）
- 問題の種類：「本判定の開始を遅らせない」（state.md の不変条件、plan 2.5 規則 1・2）を、時間のかかる処理の前後で時刻を確かめずに済ませている箇所。同じ種類の全箇所：
  - 654–658：`now = self.now()` の後、窓の過ぎた予定を件数の上限なしに `_snap_write_missing`（shadow ロック → parquet の読み → 書き → fsync → `os.replace` と、ログ 1 行・jsonl 1 行）で書く。deadline（次の本判定の試行）を見るのは 663 で、書き込みの後。deadline がもう過ぎている（本判定が待たずに始まるはずの）ときも先に書く
  - 663：`deadline - now < SNAPSHOT_GUARD` の `now` は 654 で読んだ値。658 の書き込みにかかった分だけ古い。書き込みの後に始めた子は、次の本判定まで 40 秒を切っていても始まる
  - 669–671 の待ちの判定と 710–719（子の失敗の後の読み書き）は、子の上限 35 秒と GUARD 40 秒の差の 5 秒の中に収まる前提で、これは plan どおり（指摘に数えない）
- 理由：規則 1 は「時刻の来た本判定があればスナップショットより先に動かす」。off では `wait_until` がすぐ返って本判定が始まる場面で、on は欠測の書き込み（件数 × 1 回の所要）の分だけ遅れる。C6 の受入テストの偽の時計は子と sleep でしか進まないので、この経路は on/off の比較に現れない（緑のまま）。例外は規則 9 で囲ってあるが、遅いだけの書き込みは囲いでは止まらない
- 実際の大きさ（この PC で実測）：`shadow.record_snapshot` 1 回は中央値 12.9 ms・p95 29.5 ms・最大 39.9 ms（1,152 行までの日のファイル、360 回）。本判定が 300 秒のタイムアウトまで長引いた後は、その間に窓の過ぎた予定（密な時間帯で数件〜十数件）をまとめて書くので、遅れは通常 0.1〜0.5 秒程度の見込み。ディスクやウイルス対策の走査で書き込みが詰まったときの上限はコードに無い。`now > r.last_start`（542）の境界にちょうど当たらない限り結末は変わらず、普段の影響は開始時刻の 1 秒未満のずれ
- 失敗の示し方（C:/Users/81901/AppData/Local/Temp/s26-rv3-probe/test_probe.py::test_e1_io_cost_before_overdue_main）：レース 04 1（締切 10:00）・04 2（締切 10:04）、`today --race 04 1` の 1 回目を 300 秒のタイムアウトにし、on の世界だけ `shadow.record_snapshot` が偽の時計を 1 秒進めてから元の関数を呼ぶようにする。`assert_main_unchanged` が落ちる：
  - off：`today --race 04 2` 09:58:00 開始、`[異常] 09:58:00 202601150401 は最後の試行時刻…`、status 09:58:10
  - on：`today --race 04 2` 09:58:01 開始、`[異常] 09:58:01 …`、status 09:58:11（04 2 の T-10 の no_slot を先に書いている。書き込みに時間がかからない同じ場面 test_e1b は一致し、ログでも no_slot の行が 09:58:00 の異常の行より前に出る）
- 取りうる選択肢：
  - (a) `_snap_until` の先頭で、deadline があり `deadline - self.now() < SNAPSHOT_GUARD` なら何も書かずに戻る（no_slot は次の空きか一日の最後の段で書く。打ち切り・STOP の日は未実施のまま残る＝規則 6 と同じ扱い）
  - (b) 658 の書き込みの後に `now` を読み直してから 659 以降（ready・GUARD）を判定する。(a) と併用するのが素直
  - (c) 受入テストは変えずに、書き込みが時計を進める場面（上の test_e1 と同じ形）を W3 のテストに足す

## チェックリスト
brief に信頼性チェックリストの項目は挙がっていない。起動の指示の観点 1〜5 の結果を書く。
- 観点 1 本判定の不変（C6） — 問題あり（指摘 1）。それ以外は確かめた：deadline は 537 の `min(pending, key=(next_time, close))` の `next_time` で、毎周取り直すので展示前・失敗の再試行の直後も新しい値／GUARD は「40 秒以上で始める」（663 `<` で戻る）、子は上限 35 秒で deadline の 5 秒前までに返る／MISSED の判定（542）・5 連続（560–565）・子の終了 2（551）はスナップショットが触らない状態だけで決まる／STOP は `wait_until` の最初と最後の確認で拾うので、スナップショットの子（35 秒以下、deadline の前に終わる）の最中に置かれても同じ試行の前に止まる／遅い起動は予定から外すだけ。密な乱数 400 場面で on/off 一致、スナップショットの子の開始から次の本判定まで 40 秒以上
- 観点 2 例外の囲い（規則 9） — 確かめた。入口は `snap_plan`・`snap_until`（`snap_final` も同じ）・`snap_report` の 3 つで、どれも `except Exception`。`_snap_give_up` のログは suppress。564 の代入と 846–849 の呼び出しのほかに囲いの外の処理は無い。KeyboardInterrupt は off と同じく外へ出て 130
- 観点 3 欠測の記録（規則 4〜6） — 確かめた。no_slot は窓の終わりを過ぎた予定だけ（655 `window_end < now`）、timeout / child_error は行が無いときだけ（713–719、`record_snapshot` 側でも既存の行は置き換えない）、STOP・打ち切りの後は 652 と 845 で書かない、shadow/STOP は子を起動せず jsonl に `shadow_stop`（行なし）。shadow/STOP の間も、GUARD で始められずに窓が過ぎた予定には no_slot の行を書く（plan 2.1 は「子を起動しない」だけなので指摘にしない）
- 観点 4 一日の最後 — 確かめた。status・週次は `run_races` が返った直後のまま（845–847）、残りの T-2 はその後（848）。最後の段の待ちは `_snap_wait`（STOP を見るだけ、`day.stopped` を書かない）。`まとめ:` は `snap_report` の後で最後の行（STOP の日は `STOP で止めた`）
- 観点 5 アクセス間隔 — 確かめた。子は `run_child` → runner の同期呼び出しだけで 1 本ずつ。タイムアウトで止めた本物の子の後始末はこの PC で 0.03〜0.04 秒（kill_overhead.py、4 回）で、5 秒の余裕に収まる

## 既存
- tests/test_autorun.py::test_morning_order_with_yesterday_rows — 4 回のうち 1 回、boatev/betslog.py:378 の `os.replace` が PermissionError で落ちた（単独の再実行と残り 3 回は通過）。スナップショットを切った既存のテストで、差分の行は通らない。state.md の発見（WinError 32）と同じ現象と思われる

## 確認できなかったこと
- 本物の `today --snapshot` の子が 35 秒の上限に当たったとき（HTTP のタイムアウト 30 秒＋ロックの両端の 3 秒の待ち）に、止めてから次の本判定までの 5 秒で欠測の書き込みまで終わるか — runner の後始末（上の 0.04 秒）と `record_snapshot` の所要（最大 40 ms）は測ったが、本番のページ取得を伴う子は開発からは動かせない。implementer の報告の「確認できなかったこと」と同じ
- 規則 9 のとおり、autorun 側の欠測の読み書きが 1 回でも例外になるとその日の残りの予定は全部やめる（行は書かれず未実施）。上の既存 1 のとおりこの PC では `os.replace` の PermissionError がときどき出るので、本番でどのくらいの日に起きるかは分からない — plan で決めた動作なので指摘にはしない。見たのは 615–646 と今回の 1 回の失敗だけ
- plan 2.5 の「起動時に窓が過ぎていたスナップショット（起動前に締切・記録済みのレースを含む）は予定に入れない」に対し、実装は起動時に結末の決まったレース（締切 3 分前を過ぎて起動）を、T-2 の窓がまだ先でもレースごと外す（`plan_snapshots` 296、報告の仮決め 2）。plan の文はどちらにも読める。行は書かれず未実施に数えるだけなので指摘にしない
- docs/spec.md 273–275 と autorun.py の先頭の説明は実装と食い違わないことだけ見た。spec 全体の評価は W4・全体評価の範囲
