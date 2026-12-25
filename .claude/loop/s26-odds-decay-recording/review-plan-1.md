VERDICT: REVISE
BLOCKER: 0 / MAJOR: 4

対象：plan.md revision 1。コードは worktree `C:/Users/81901/boatev-s26-wt`（aeb72c0）を読んだ。テスト・ツールは実行していない（読んだだけ）。

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| C1 全艇の記録＋版数 | W1 | test_shadow（run_race の各場面） | 可 |
| C2 買い・候補艇の値が bets_log と一致 | W1 | test_shadow、replay_check `--expect-shadow` | 可（ev は betting.py 390–391 と同じ Decimal の式、decided_at は `row` から取れる） |
| C3 確定オッズの全艇結合 | W1 | test_shadow（精算の結合） | 可 |
| C4 T-10・T-2 の取得と理由つき欠測 | W2・W3 | test_snapshot、test_autorun 追加 | 可 |
| C5 時刻の順序と検査 | W1・W2 | test_snapshot、`check_order` | 可 |
| C6 on/off で本判定が同じ | W3 | test_autorun（on/off の比較、乱数の台本） | 部分：STOP の場面が無い（指摘 1） |
| C7 失敗の注入 | W1・W3 | test_shadow、test_autorun | 部分：autorun 側の読み・予定・まとめの例外が無い（指摘 2） |
| C8 リプレイ一致 | W1 | 合成のリプレイ、replay_check（旧・新） | 部分：表示（標準出力）を比べていない（指摘 3） |
| C9 直列・3 秒 | W2・W3 | test_snapshot（偽の時計）、test_autorun（重ならない） | 可 |
| C10 既存の記録・models・config を変えない | 反映の手順 | sha256・差分 | 可 |

## 指摘

### [MAJOR] 1. 一日の最後のスナップショットの段で STOP を拾うと、終了コードと最後の行が変わる
- 該当：plan 2.5「一日の流れ」（status → 週次 → 残りのスナップショット → まとめ）と規則 6。`boatev/autorun.py` 284–292（`wait_until` は毎回 `stop_requested()` を呼ぶ）、296–325（`run_child` の `check_stop` の既定は True）、532–553（status・weekly は `check_stop=False`）、604–614（`day.stopped` なら `まとめ` の後に `STOP で止めた` を書いて終了 0）。
- 理由：今のコードは、最後のレースの子が終わった後に置かれた STOP を拾わない（status・weekly が `check_stop=False`、その後に待ちが無い）。plan は最後の段に数分の待ち（最後のレースの締切 2 分前まで）とスナップショットの子を足すが、その待ちと子が STOP をどう扱うかを書いていない。既存の `wait_until`・`run_child` をそのまま使うと `day.stopped` が立つ。
- 示し方（反例）：その日に `[異常]` が 1 行以上ある日に、最後のレースの判定の後・最後の T-2 の前に `data/today/autorun/STOP` を置く（翌朝を止めるために夜に置くのは s24 の運用どおり。ROADMAP 614 行）。off：終了 1、最後の行は `まとめ:`。on：終了 0、`まとめ:` の後に `STOP で止めた` の行。不変条件「autorun の終了コード・`まとめ:` の行が最後」と C6 に反する。W0 の on/off の場面（密な締切・展示前の再試行・失敗・本判定のタイムアウト・乱数）に STOP を置く場面が無いので、テストでは見つからない。
- 取りうる選択肢：(a) 最後の段は `day.stopped` を変えない専用の待ちと `check_stop=False` の子にし、STOP があれば残りのスナップショットをやめるだけにする（まとめ・終了コードは off と同じ）。(b) レースの途中のスナップショットの子も `check_stop=False` にして、STOP を拾う場所を今と同じ（本判定の待ちと本判定の子の後）に保つ。どちらでも、on/off の比較に「最後のレースの後に STOP」「レースの途中のスナップショット中に STOP」「終了 2 の打ち切り」「5 連続の打ち切り」「遅い起動」「本判定の子が 600 秒（時間切れ）」を足し、終了コード・ログの最後の行・status と weekly の開始時刻も比べる。

### [MAJOR] 2. autorun の中のスナップショットの処理に例外の囲いが決まっておらず、失敗の注入も無い
- 該当：plan 2.5 規則 5（「行が無いときだけ」欠測を書く＝autorun が snapshots の表を読む）・規則 7（囲うと書いてあるのは「欠測を書けない」ときだけ）・「一日の流れ」の `shadow.day_report`。`boatev/autorun.py` 461–487（例外を受けているのは `_attempt` だけ、469–473）、767–776（外へ出た例外は終了 5）。
- 理由：スナップショットの予定・読み・書き・jsonl の記録・まとめのどこかで例外が出て `run_races` の外へ出ると、残りのレースの本判定が動かず、終了 5、`まとめ:` も出ない。不変条件「拡張記録の失敗は autorun の本判定の段を変えない」に反する。
- 示し方（反例）：`data/today/shadow/snapshots/<日>.parquet` が壊れている（または規則 5 の読みで OSError）状態で、スナップショットの子がタイムアウトする → 規則 5 の読みが例外 → 今の構造では `run_races` を抜ける。同じく、スナップショットの子の runner が例外を出す場面（既存の `test_exception_in_one_race_does_not_stop_others` の本判定版に当たるもの）、`day_report` が例外を出す場面。W0 の一覧（plan 120 行）は子の終了コード・タイムアウト・`no_slot`・STOP だけで、これらが無い。
- 取りうる選択肢：スナップショットの 1 回分（予定の判断・`shadow/STOP` の確認・子・欠測の読み書き・jsonl）と、最後のまとめの 1 行を、それぞれ `except Exception` で囲って普通の行（`[異常]` にしない）で残すと plan に書く。W0 に、(a) snapshots の表が壊れている、(b) スナップショットの runner が例外、(c) `shadow.record_snapshot`・`day_report` が例外、の 3 場面で本判定の子の並び・時刻・終了コード・`まとめ:` が off と同じ、を足す。

### [MAJOR] 3. 「表示を変えない」を確かめる検証が無い
- 該当：plan 2.3、C7・C8、4 節の replay_check。`tools/replay_check.py` 27–49（比べるのは bets_log の列）、190–202（終了コードと `[記録拡張]` の有無だけを見る）。`boatev/today.py` 1532–1561（記録の後の表・判定・予算の表示）、1741–1766（精算の表示）。
- 理由：不変条件は「本判定の判定・記録・表示を変えない」。差し込みは表示の直前（1520 行の後、1533 行の前）で、`p`・`q`・`ps`・`odds`・`decision`・`all_after` を渡す。受入テストとリプレイは bets_log・odds_t5 の行と終了コードは比べるが、成功時の標準出力が拡張前と同じかを比べる検証が無い（既存の today のテストが出力の全文を見ているかは確認していない）。
- 示し方：`shadow.probs_rows` が渡された配列（`ps`・`odds`）を書き換える実装でも、bets_log は書き込み済みなので C2・C7・C8 はすべて通り、表の p\*・EV の表示だけが変わる。
- 取りうる選択肢：replay_check で旧コードと新コードの標準出力（レースごと）を保存して全文を比べる。合成のリプレイ（C8）でも shadow あり／毎回失敗の 2 つの世界の標準出力を、`[記録拡張]` の行を除いて比べる。`--settle` も同じ（結合あり／結合が例外で、標準出力の差が `[記録拡張]` の 1 行だけ）。

### [MAJOR] 4. W2 の risk が mid
- 該当：plan 3 節の表（W2 mid、implementer sonnet/medium）。
- 理由：W2 は本番で公式サイトへ新しい要求を出す唯一の新しいコードで、page ロック（`boatev/fetch.py` 70–90。取れなければ即 `FetchBusy`）と shadow ロックを取り、3 秒の規則の両端の待ちを自分で実装する。page ロックは本判定の `--race` が要るもの（`today.py` 1252、取れなければ終了 1）なので、ロックの持ち方の誤りは本判定の失敗になる。ルーブリック「並行処理に触れるのに low や mid なら MAJOR」に当たる。
- 示し方：子が最後の待ちを `finally` の外に置く、または取得後の検査（plan 2.4 の 5）をロックの外で odds_t5 を読んで行う実装は、test_snapshot の ok の経路だけでは区別できない。評価の深さは risk で決まる。
- 取りうる選択肢：W2 を high にして W1・W3 と同じ担当・評価の深さにする。test_snapshot に、失敗の各経路（HTTP 例外・title 違い・保存失敗・パース失敗・`closed`）でも最後の応答から 3 秒待ってからロックを放すこと、Ctrl-C では待たないこと、を足す（`_race_locked` 1398–1404 と同じ規則）。

## 重点 4 点への答え（指摘にしなかったもの）
1. 重なりの規則：本判定の開始時刻は、(a) スナップショットが pending の状態（`next_time`・`attempts`・`bad`）に触れない、(b) 次の `next_time` まで 40 秒以上のときだけ始め 35 秒で止める、(c) その後に必ず `wait_until(next_time)` を通る、の 3 つが守られれば今と同じになる。`last_start` の時間切れ（465 行）・展示前の再試行（517–523）・5 連続（481–487）は `_attempt` の中と後の計算で、スナップショットは入らない。本判定の待ちの間に置かれた STOP は、on でも off でも `wait_until` の最後の確認（287 行）で本判定の子の前に拾うので、本判定の子の並びは同じ。違いが出るのは一日の最後だけ（指摘 1）。status・週次の位置と時刻は変わらない。`まとめ:` は最後のレースの締切の 1〜2 分前まで遅れる（仮決め 4 に書いてある）。
2. today.py：差し込みの位置（1520 行の後）は記録の後で、`except Exception` は KeyboardInterrupt を通すので既存の「中断した（記録済み）」の経路は同じ。page ロックの中だが待ちは無い（shadow ロックは `log_lock` と同じく取れなければ即例外。`betslog.py` 409–430）。足りないのは表示の比較（指摘 3）。
3. スナップショットの子：取得の前後の検査と page ロックの両端の待ちで、間隔と順序は守れる。子がタイムアウトで止められても、次の保持者（本判定の子）がロックの直後に 3 秒待つ（1327 行）ので間隔は保たれる。`config.example.yaml` の `timeout_sec` は 30 で、子の上限 35 秒に近い：応答が来ない回は子が `http_error` を書く前に autorun に止められ、理由は `timeout` になる（規則は破らない）。
4. C6 と既存の期待値：`World` に `snapshots=False` を既定で渡せば、`test_autorun.py` の既存の期待値は変わらない。`World` を通らない `run_day` の直接の呼び出しが 2 つある（773 行 `test_child_config_path_is_absolute`、1050 行の本物の子）。前者は既定の on でスナップショットの子が呼ばれるが、確かめているのは `--config` の絶対パスだけなので通る見込み。後者は遅い時刻なので窓が過ぎている。FakeRunner の `code_for` は cmd ごとの台本なので、スナップショットの子が入っても本判定の子の返す値はずれない。

## 確認できなかったこと
- タイムアウトで止めた子（venv の `python.exe` 経由）が page ロックを 5 秒以内に放すこと — `autorun.py` 646–671 と `test_autorun.py` 960–970（5 秒眠る子を 0.5 秒で止めて 4 秒以内に戻る。ベースラインで通っているので孫も止まっていると読める）を見た。ロックを持った子で確かめるテストは無い。足すなら `subprocess_runner` で `fetch_lock` を取って眠る子を止め、戻った直後に `fetch_lock` が取れることを見る
- replay_check が 12/24・12/25 を旧コードで一致させられるか（`load_prepared` が写した `prepared/<日>` と processed の当日分だけで通るか、直前情報のページの選び方が本番の取得と同じか） — `tools/replay_check.py` を読んだだけ。旧コードで不一致が出たら、新コードの一致は証明にならない
- 締切 10 分前・2 分前のオッズページが T-5 と同じ形で `parse_odds_page` に通ること — 保存済みのページは見ていない。通らない回は `parse_error` の欠測になるだけで本判定には影響しない
- s25 の `test_main_records_unchanged`（`data/` の下の週次以外の全ファイルのバイト列を比べる。ROADMAP 644 行）が、`shadow/` が増えても通るか — テスト本体は読んでいない
- 試算（40 秒のガードで T-10・T-2 が全件）— `tools/sim_coverage.py` を読んだだけで再実行していない。展示前の再試行を入れていないと plan に書いてある
- 票数が単勝オッズページに無いこと（仮決め 6） — 保存ページは見ていない
- 12/24・12/25 の実測値（子の所要、レース数） — context.md の記述のまま
