VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

対象：worktree C:/Users/81901/boatev-s26-wt `git diff d64569d fccc8ed`（boatev/snapshot.py 新規・boatev/cli.py・tests/test_snapshot_extra.py）。REVIEW.md は分岐元に無い（`git show d64569d:REVIEW.md` が fatal）ので rubric-code.md で評価。
実行した検証：指定の pytest（153 passed / 1 failed。落ちたのは W3 の範囲の `test_cli_autorun_enables_snapshots` だけ）、変更 3 ファイルの ruff check・format --check（緑）、保護テスト（`git diff --stat d5d41d0 fccc8ed -- tests/` は新規 2 ファイルだけ）、リポジトリ外の一時フォルダに置いた探針（偽の時計・偽の session・page ロックの spy で run_snapshot を 13 場面。下の「探針」）。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C4 取得して記録・欠測は理由つき（子の側） | snapshot.py 266–313（_run）、316–400（_fetch_locked）、154–205（行）、208–220（_record） | test_snapshot.py: ok_records_six_boats、failure_after_request_is_missing_and_waits（5 理由）、save_error、busy、no_race_and_no_close_time、missing_replaced_by_later_ok | 満たす |
| C5 締切前・T-10 < T-5 < T-2（違反は取らない／ok にしない） | 取得前 296–305、取得後 376–392、find_t5 81–113、t5_violation 116–125 | test_after_close_no_request、test_t10_after_t5_no_request、test_fetched_after_close_is_not_ok、test_t10_fetched_after_t5_written_meanwhile、test_t2_fetched_before_t5、test_snapshot_extra.py の 9 件（probs・bets_log からの T-5） | 満たす |
| C9 直列・ロックの両端で 3 秒 | 307（fetch.fetch_lock "page"＝本判定と同じ data/raw/.locks/page.lock）、334（直後の待ち）、339（get_page 1 回）、397–400（finally の待ち、Ctrl-C は待たない） | assert_released_after_interval を使う 10 件、test_consecutive_snapshots_keep_page_interval、test_ctrl_c_exits_130_without_waiting | 終了 0 の経路は満たす。終了 1 の経路はテスト無し（指摘 1） |
| 2.4 手順 1（引数・role） | 238–252、cli.py 430–434 | test_dev_role_exits_2、test_bad_args_exit_2、test_cli の snapshot 4 関数 | 満たす |
| 2.4 手順 2（races・ok 済みは取らない） | 274–293 | test_no_race_and_no_close_time、test_snapshot_ok_exists_makes_no_request | 満たす |
| 2.4 手順 3〜6 | 上の C4・C5・C9 と同じ | 同上 | 満たす |
| 2.4 終了コード（0 / 1 / 2 / 130） | 46–49、208–220、276–313、cli.py 443–451 | 0・2・130 はあり。**1 を確かめるテストが 1 件も無い** | 指摘 1 |
| 2.1・2.2 snapshots（置き場・列・書き方） | 167–205（ok の行）、shadow.missing_rows、353–356（shadow/pages/<YYYYMMDD>/<jcd>_<rno>_<T10\|T2>_<HHMMSS>.html）、212（record_snapshot） | ok_records_six_boats（列・状態・ページの場所）、test_snapshot_never_writes_main_records | 満たす |

観点ごとの結果（読んだコードと探針から）：
1. アクセス間隔：`today._race_locked`（today.py 1321–1404）と同じ形（ロック直後に `_wait_until(clock()+interval)`、`get_page` の finally で last_response、外側の finally で `last_response + interval` まで待つ、KeyboardInterrupt は interrupted を立てて待たない）。Fetcher は毎回作るので RateLimiter の初回は待たず、要求は 1 回。要求を出さない経路（引数・role・no_race・no_close_time・ok 済み・after_close・T-10 の after_t5・busy・races／snapshots／odds_t5 が読めない T-10）は探針で calls=0 を確かめた。食い違いなし
2. 本判定への影響：page ロックの中は「待ち 3 秒＋要求＋保存＋パース＋odds_t5・probs・bets_log の読み＋待ち」だけで、shadow への書き込みはロックの外（313）。探針 I で書いたファイルは `raw/.locks/page.lock`・`today/.locks/shadow.lock`・`today/shadow/pages/…`・`today/shadow/snapshots/…` だけ。page ロックが取れないと要求なしで busy の欠測・終了 0
3. 時刻の順序：締切ちょうどの開始は要求なしで after_close、応答が締切ちょうど（秒に切り捨てた後）は after_close、締切 1 秒前は ok、T-2 の応答が T-5 と同じ秒は before_t5（探針 C・C2・C3・F）。時計は `today.run_race` と同じく mono0 と now を同じ時点で取り `_RaceClock` で作る。T-5 は odds_t5 → probs → bets_log の順、分からない側は違反に倒す
4. 終了コード：終了 0 で (race, label) の行が無い経路は無い（`_record` が 0 を返すのは書いたか既に行があるとき、取得済みの 0 は ok の行があるとき）。終了 1 はどれも行を書かない（探針 A・A2・A3・D・E・H）。plan 2.5 規則 5 と合う
5. CLI：`mode` の決め方・`--race`・`--record`・`--status`・`--prepare`・`--settle` の分岐は同じ（`values = getattr(args, mode)` は前と同じ値）。変わったのは `--date` の誤りの文言の括弧の中だけで、この文言を固定しているテスト・文書は無い（`rg 常に当日`）

## 指摘
### [MAJOR] 1. 終了 1 の経路を確かめるテストが無い（要求を出した後の 3 経路の間隔を含む）
- ファイル:行：boatev/snapshot.py 213–215・276–278・285–287・301–303・311–312・381–383、tests/test_snapshot.py・tests/test_snapshot_extra.py（`rg "code == 1|EXIT_ERRORS" tests/test_snapshot*.py` が 0 件）
- 問題の種類：検証の欠落（終了コードの契約と、要求の後の経路の間隔）。同じ種類の全箇所：
  - 要求を出した後に終了 1 になる経路（3 つ）：(a) 取得の後に odds_t5・bets_log が読めない（381–383 → None → 311–312）、(b) ロックを放した後に `shadow.record_snapshot` が ShadowError／OSError（213–215。shadow ロックが取れないときを含む）、(c) 取得の後の予期しない例外（397–400 の finally を通ってトレースバックで終了 1。implementer の仮決め 5）
  - 要求を出さずに終了 1 になる経路（3 つ）：races が読めない（276–278）、snapshots の表が読めない（285–287）、T-10 の取得前に odds_t5・bets_log が読めない（301–303）
- 理由：plan 2.4 の終了コード「1 書けなかった」と、plan 2.5 規則 5（autorun は終了 0 以外のとき、行が無いときだけ欠測を書く）は「終了 1 ⇒ 子は行を書いていない」「終了 0 ⇒ 行がある」に依っているが、終了 1 を assert するテストが 1 件も無い。(a)(b)(c) は公式サイトへ要求を出した後の経路で、CLAUDE.md の「間隔はコードで強制し、テストで確かめる」と plan の W0「要求を出した後のすべての失敗の経路で最後の応答から間隔を待ってから page ロックを放す」の対象なのに、`assert_released_after_interval` を通るのは終了 0 の経路だけ。(a) と取得前の 3 つは W2 が plan に足した経路（報告の仮決め 2・5）で、受入テスト（W0）は知らない
- 失敗の示し方：今の実装は正しく動く（探針：(a) code 1・要求 1 回・行なし・release − 最後の応答 = 3.0、(b) 同じ、(c) RuntimeError が上がる前に release − 最後の応答 = 3.0、取得前の 3 つは code 1・要求 0・行なし）。ただし、たとえば 381–383 を `return ctx.missing(...)` に変える、311–312 の `rows is None` の分岐を消す、213 の except を外す、`_run` の読みの except を `_record(ctx, ctx.missing(...))` に変える、といった変更をしても今のテストは全部緑のままで、W3 の「終了 0 なら子を信じて書かない」の前提が黙って崩れる
- 取りうる選択肢：tests/test_snapshot_extra.py に足す（保護された test_snapshot.py は触らない）。(a) handler の中で odds_t5（または bets_log）の当日のファイルを壊す → code == 1・calls 1・snapshots に行なし・ページは保存済み・release − 最後の応答 ≥ 3.0。(b) `shadow.shadow_lock` を持ったまま（または `monkeypatch.setattr(shadow, "record_snapshot", …)` で ShadowError／OSError）→ code == 1・行なし・間隔。(c) `parse_pages.parse_odds_page` を RuntimeError に → 例外が上がる・release − 最後の応答 ≥ 3.0・その後 page ロックが取れる。取得前の 3 つは壊したファイルで code == 1・calls == []・行なし。lock_spy は test_snapshot.py の fixture と同じ形をこのファイルに置けばよい

## チェックリスト
（brief に信頼性チェックリストの項目は挙がっていない）

## 既存
- なし

## 確認できなかったこと
- T-2 を ok で書いた後に本判定の T-5 が遅れて取られた場合（展示前の再試行が締切 2 分前を過ぎたレース）：子は将来を知れないので ok のまま残り、T-5 < T-2 が崩れる。plan 2.4 手順 5・仮決め 3 の範囲では子の欠陥ではなく、`shadow.check_order`／`day_report` の違反の数に出るはず。autorun がその並びを作るかは W3（未実装）なので見ていない — snapshot.py 384、shadow.py 561–601
- 子の上限 35 秒との関係：本番の `fetch.timeout_sec` は 30（config.yaml 18 行、config.example.yaml 20 行）。ロック直後の 3 秒＋応答待ち最大 30 秒強＋後ろの 3 秒は 35 秒を超えうる。そのとき autorun に止められた子の page ロックがすぐ放れること、次の本判定がロック直後の 3 秒で間隔を保つことは W3 のテスト（本物の子）の範囲 — fetch.py 71–、autorun は未実装
- スナップショットの子と本判定の `--race`・`--record` が同時に動いたとき（手で実行した場合）の Windows の共有違反：子は bets_log・odds_t5 を log_lock なしで読む（T-10 の取得前は page ロックの外）。既存の `run_race` 1240 行・`run_status` 904 行も log_lock なしで読むので新しい種類ではなく、autorun は子を 1 本ずつ動かす前提。実機の同時実行は試していない — betslog.py 222–227・364–381、state.md「発見」
- T-2 で odds_t5・bets_log が最初から読めないとき、取得前の検査が無いので要求を 1 回出してから終了 1 になる（探針 A。ページは保存、行なし、間隔は保つ）。T-10 は要求なしで終了 1（探針 A2）。報告の仮決め 2「取得前に…読めないときは行を書かずに終了 1」は T-10 だけに当てはまる。bets_log が読めない日は本判定も止まるので止める理由にはしていないが、その日の T-2 は 1 レース 1 回ずつ要求を出して捨てる。W3・全体評価で扱うか判断がいる
- unlisted の状態（ページに艇の行が無い）は合成ページで作れず通していない（implementer の報告と同じ）— snapshot.py 183–184
- 本番の公式サイトのページ（T-10 時点の表示）では動かしていない（決まりどおり）

## 探針（リポジトリ外、C:/Users/81901/AppData/Local/Temp/s26-rv2-probe/probe.py。worktree のモジュールを読んでいることを `snapshot.__file__` で確認）
| 場面 | 終了 | 要求 | 行 | ロック（取得→解放）/ 最後の応答 |
|---|---|---|---|---|
| A T-2、odds_t5 が最初から壊れている | 1 | 1 | なし | 1000.0→1006.5 / 1003.5 |
| A2 T-10、同上 | 1 | 0 | なし | ロックなし |
| A3 T-10、取得の間に bets_log が壊れる | 1 | 1 | なし | 1000.0→1006.5 / 1003.5 |
| B パースで RuntimeError | 例外 | 1 | なし | 1000.0→1006.5 / 1003.5 |
| C 開始 = 締切ちょうど | 0 | 0 | after_close | ロックなし |
| C2 開始 = 締切 − 4 秒（応答は締切 − 1 秒） | 0 | 1 | ok（11:43:59） | 同上の間隔 |
| C3 応答 = 締切ちょうど | 0 | 1 | after_close | 同上の間隔 |
| D snapshots の表が壊れている | 1 | 0 | — | ロックなし |
| E 記録のとき shadow ロックが取れない | 1 | 1 | なし | 1000.0→1006.5 / 1003.5 |
| F T-2 の応答が T-5 と同じ秒 | 0 | 1 | before_t5 | 同上の間隔 |
| G races のファイルが無い | 0 | 0 | no_race | ロックなし |
| H races が壊れている | 1 | 0 | なし | ロックなし |
| J busy の欠測の後、締切後にもう一度 | 0 | 0 | busy のまま（書かない） | ロックなし |
