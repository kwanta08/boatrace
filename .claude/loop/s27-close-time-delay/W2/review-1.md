VERDICT: REVISE
BLOCKER: 0 / MAJOR: 3 / 既存: 1

対象：worktree C:/Users/81901/boatev-s27-wt の `git diff bc62ec7 18d8663`（boatev/today.py・snapshot.py・shadow.py）。行番号は HEAD 6532b9e（この 3 ファイルは 18d8663 と同じ）。
REVIEW.md は分岐元（bc62ec7）に無い。保護された受入テスト 4 本は 24c8ac3 から無変更（`git diff --stat 24c8ac3 HEAD -- tests/` は W1 の test_closesched_unit.py の追加だけ）。
自分で回したもの：tests/test_today_close_change.py・test_snapshot_close_change.py・test_closesched.py が 90 passed、ruff check 緑、作業ツリー外の探り 7 本（C:/Users/81901/AppData/Local/Temp/s27-rv2-probe/test_probe.py。下の指摘の再現はこれ）。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C3 同じ関数で今の締切を決める | today.py:1339 `_known_close`・1352 `_page_close`、snapshot.py:76 `_current_close`・89 `_page_close`（どれも `closesched.close_of`） | test_closesched.py（close_of）、下の C4・C7 | 満たす |
| C4 `--race` 変更あり | today.py:1242〜1260（取得前）、1488〜1504（取得後）、`_check_changed_close` 1373 | test_delayed_race_recorded_with_new_close・test_pre_fetch_check_uses_known_close・test_too_early_for_new_close_exits_4・test_too_early_boundary・test_after_new_close_on_fetched_page_exits_1・test_not_exhibited_message_has_new_close | 基準の文は満たす。不変条件「締切後の記録を作らない」は指摘 2 |
| C5 `--race` 変更なしは変更前と同じ | today.py:1245 の `elif known_close != close_time`・1489 の `if close_now != programmed`・1505 の `elif known_close != programmed`（変更なしはどれも通らず、else 以下は変更前のコード） | test_unchanged_worlds_same_as_before（4 場面 × 5 世界） | 満たす（コードも読んで確かめた。増えるのは保存ページの読み取りと表のパースだけで、出力・要求・偽の時計は動かない） |
| C6 終了 4 でもロックの両端で待つ | today.py:1402 の return は `_race_locked` の try の中、finally 1567〜1570 | test_too_early_keeps_page_interval_around_lock | 満たす |
| C7 `--snapshot` と書き方の規則 | snapshot.py:317〜332・415〜423、shadow.py:340〜346 | test_snapshot_close_change.py（今の締切で取る・close_changed 3 場面・取り直しと置き換え・同じ close_time は要求なし・record_snapshot 8 通り・変更なし 3 場面 × 3 世界） | close_time が両方ある場合は満たす。close_time の無い欠測は指摘 1 |
| 2.2・2.3 の定数・名前（api.md） | today.py:76・932、shadow.py:94 | test_constants・test_reason_constant | 満たす |

plan から外れた 3 点の判定：
- ① `_check_reverted_close`（today.py:1408、呼び出し 1505〜1517）— 妥当。plan のままだと「保存ページでは 12:04、取得したページでは番組表の 11:44、取得 11:50」で番組表の締切後に記録できてしまう。探りで終了 1・要求 1 件・記録なしを確かめた。取得が番組表の締切より前（11:40）なら番組表の締切 11:44 で記録する（これも確かめた）。ただしリポジトリにテストが無い（指摘 3）
- ② 判定に進むときの案内 1 行（today.py:1404）— 妥当。変更ありの経路だけ（1489 の中）。autorun は子の標準出力を解釈しない（autorun.py は終了コードだけを見る。`rg "splitlines|stdout" boatev/autorun.py` はログへの写しだけ）
- ③ 「1 つでも違えば置き換え」（shadow.py:344）— 行は 6 艇を同じ ctx から一括で書くので実質「全部違う」と同じ。妥当。ただし None の扱いは指摘 1

## 指摘
### [MAJOR] 1. close_time の無い欠測（no_race・no_close_time）が、取れていた ok の行を置き換える
- ファイル:行：boatev/shadow.py:340〜346（`new_close = rows[0].get("close_time")`、`all(r.get("close_time") == new_close ...)`）。書く側は boatev/snapshot.py:313〜316（`ctx.missing(REASON_NO_RACE)`・`ctx.missing(REASON_NO_CLOSE_TIME)`、どちらも close_time=None の行）
- 問題の種類：「close_time が違う = 締切が変わった」とみなす判定が、締切が分からない（None）場合を区別していない。同じ種類の箇所：差分の中では shadow.py:344 だけ（snapshot.py:328 は ok の行と None でない ctx.close_time の比較なので当たらない。`rg -n "close_time\"?\]? ?[!=]=" boatev/shadow.py boatev/snapshot.py boatev/today.py` で確認）。autorun.py:965・1001 に同じ形の比較があるが W3 の範囲で、そちらは `slot.close.time()` で None にならない
- 理由：変更前は「既存の行があり、新しい行が欠測 → 書かない」だった。変更後は、締切の変更が無いレースでも、ok の行（close_time 11:44）に対して close_time=None の欠測が来ると置き換える。s26 の性質「ok は上書きしない」と、不変条件「締切の変更が無いレースでは記録・標準出力が変更前と同じ」（変更前の出力は「既に行があるので書かない」、変更後は「欠測（no_race）。記録した」）が、入力の読み取りが崩れた場面で破れる。起きる条件は「ok を書いた後に、当日の processed の races からそのレースが見えなくなる（ファイルが無い・行が無い）か close_time が null になる」で、通常の運用では起きにくいが、起きたときに失うのは取れていたオッズの行
- 失敗の示し方：(a) `record_snapshot(ok 行 close=11:44)` の後に `record_snapshot(missing_rows(close_time=None, reason=no_race))` → 変更前は False、今は True で ok が消える。(b) ok の T-10 がある状態で races を 04 4R だけにして `run_snapshot(cfg, "04", 3, "T-10")` → 行が `missing / no_race / None` になる。どちらも探りで再現した（test_none_close_missing_replaces_ok・test_snapshot_child_no_race_after_ok が落ちる）
- 取りうる選択肢：置き換えの規則を「新しい行の close_time が None でなく、既存の行の close_time と違う」に限る（新しい行が None のときは s26 の規則のまま）。テストを 1 つ足す

### [MAJOR] 2. 締切が変更されたレースで、オッズの取得と記録が変更後の締切の後になる経路が残っている
- ファイル:行：boatev/today.py:1488〜1504（締切の検査は直前情報の取得時刻だけ）、1519〜1527・1538〜1563（オッズの取得後は `op.final` だけを見て `_decide_and_record` に進む）
- 問題の種類：取得後の時刻の検査の欠落。同じ種類の箇所：変更ありの経路ではここだけ（snapshot.py:425 はオッズの取得時刻 ≥ 締切を自分で検査している）。変更なしの経路の同じ穴は「既存」に書いた
- 理由：直前情報の取得時刻 < 今の締切なら通るが、オッズはその 3 秒以上後（page_interval_sec + 応答時間。応答が遅ければもっと後）に取る。取得が今の締切の 3〜4 秒前だと、オッズの取得時刻と decided_at が今の締切を過ぎ、ページがまだ「締切時オッズ」になっていなければ記録される。変更前のコードは遅れたレースを番組表の締切で止めていたので、遅れたレースで実締切の後に記録することは無かった。この差分で初めて起きうる。state.md の不変条件「締切後の判定・記録を作らない（変更後の締切で）」に当たる。BLOCKER でなく MAJOR にした根拠：plan の C4 は直前情報の取得時刻の検査だけを求めていて実装はそのとおり、窓は数秒、autorun の通常の試行は締切 3 分前まで（W3 の「縮んだ締切ですぐ試行」と手動実行では当たりうる）。本体が不変条件どおり BLOCKER と読むなら上げてよい
- 失敗の示し方：保存ページ・取得ページとも 3R 12:04（番組表 11:44）、`now = 12:03:55` で `run_race` → 終了 0、bets_log の close_time 12:04・decided_at 12:04:01、odds_t5 の fetched_at 12:04:01（探り test_late_fetch_just_before_new_close の出力）。「変更後の締切の直前に取得したら、記録の decided_at・odds の fetched_at が締切より前」を表すテストを書けば今は落ちる
- 取りうる選択肢：`close_time != programmed`（変更あり）の経路に限り、オッズの取得時刻 ≥ 今の締切なら終了 1 で記録しない（変更なしの経路は触らないので C5 は保てる）。または plan の仮決めとして「直前情報の取得時刻で判断する」と明記して利用者の要判断に出す

### [MAJOR] 3. plan に無い終了経路 `_check_reverted_close` を表すテストがリポジトリに無い
- ファイル:行：boatev/today.py:1408〜1424、呼び出し 1505〜1517
- 問題の種類：稼働中の本判定の経路に足した分岐のテストの欠落。同じ種類の箇所：today.py の新しい分岐のうち、受入テストが通らないのはここだけ（`_check_changed_close` の 3 つの出口・取得前の 2 つの出口は test_today_close_change.py が通る。W2/report.md も「作業ツリー外の一時テストで確認」と書いている）
- 理由：締切後の記録を防ぐための分岐で、後の変更で条件（`known_close != programmed`）や比較の向きが崩れても全体のテストは緑のままになる
- 失敗の示し方：`today._check_reverted_close` に呼び出しを数える包みをかぶせて today・shadow・snapshot のテスト 7 ファイル（264 passed）を回すと、呼び出しは 0 回（C:/Users/81901/AppData/Local/Temp/s27-rv2-probe/run_patched.py）。受入テストに「保存ページ = 遅れ、取得ページ = 番組表」の場面が無いので、この分岐を消しても緑のまま
- 取りうる選択肢：新しいテストファイル（保護対象の外）に 2 場面を足す：取得が番組表の締切以後 → 終了 1・要求 1 件・記録なし／番組表の締切より前 → 番組表の締切で記録。指摘 1・2 のテストと同じファイルでよい

## チェックリスト
- brief.md に信頼性チェックリストの項目は挙がっていない — 当てはまらない

依頼の「特に見てほしい点」の結果：
- 変更の無いレースの経路 — 確かめた。today は 1245・1489・1505 の 3 つの条件がどれも偽で、変更前の行をそのまま通る。`close_time is None`（番組表に締切なし）も `_known_close`・`_page_close` が None を返して同じ。snapshot は `_current_close` が番組表の締切を返し、328 行の追加条件は既存の ok の close_time と同じ、417 行は同じ値で通過。例外は 4 つの補助関数がすべて `except Exception` で番組表（または使った締切）に戻す。要求の数・時刻は偽の時計のテストで一致
- 締切後の記録 — 取得前の締切と取得したページの食い違いは 4 通り（さらに遅れ・縮んで過ぎた・番組表に戻った・表なし）を読んで、縮んだ場合と戻った場合は探りでも確かめた。残るのは指摘 2（オッズまでの時間）
- 終了 4 のロックと間隔 — 確かめた（C6）
- 例外が外に出る経路 — 見つからない。`_check_changed_close`・`_check_reverted_close` は書式化と比較だけ
- snapshot の規則 — 同じ close_time の中では s26 の規則のまま（shadow.py:344〜346、8 通りのテスト）。None は指摘 1
- bets_log の close_time を変更後にする影響 — weekly.py:88 は写すだけ・1410 は表示を変更後の締切 + 15 分にする、today.py:706・730 は表示と並び順、shadow.py:434 の probs は同じ log_row から、day_report（shadow.py:680〜684）は bets_log の行を先に見るので記録済みのレースは変更後の締切で check_order にかかる。列の型は同じ。食い違いは見つからない。記録の無いレースで T-10 と T-2 の行の close_time が違うまま残ると day_report は先に見つけた方を使うが、そこを揃えるのは W3（autorun の no_slot での置き換え）の範囲

## 既存
- boatev/today.py:1262〜1265・1538〜1541 — 変更なしの経路でも、取得前の検査（開始時刻 < 締切）の後はオッズの取得時刻を締切と比べず、`op.final` だけで止める。探りで、番組表の締切 11:44 のレースを 11:43:58 に実行すると decided_at・odds の fetched_at が 11:44:04 の行が書かれた。変更前のコードも同じ

## 確認できなかったこと
- 実サイトのオッズページが締切の何秒後に「締切時オッズ」に変わるか（指摘 2 の窓が実際に開くか）— 保存ページからは決められない。コードと合成ページだけで判断した
- 旧コードと新コードのリプレイのバイト一致（C14 後半）— 本体のツールの範囲で、回していない。変更なしの一致はコードの読みと C5・C7 の性質テストで判断した
- 全体のテストの再実行 — していない（本体の 1,884 passed をそのまま前提にし、自分では W2 の受入テスト 3 本と探りだけ回した）
- autorun 側の扱い（終了 4・close_changed・置き換えの後の予定）— W3 の評価の範囲。autorun.py は子の標準出力を解釈しないことと、`record_snapshot` に渡す close_time が None にならないことだけ見た
- 当日 20261227 のファイル・bets_log・odds_t5 は開いていない。過去日の保存ページも今回は開いていない（合成ページで足りた）
