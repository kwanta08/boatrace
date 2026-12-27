VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

対象：worktree C:/Users/81901/boatev-s27-wt の `git diff 18d8663 3246449 -- boatev/today.py boatev/shadow.py tests/test_today_close_change_extra.py`（snapshot.py はこの間に変更なし）。作業ツリーのこの 4 ファイルは 3246449 と同じ（未コミットの変更は W3 の autorun.py だけ）。保護された受入テスト 3 本（test_closesched・test_today_close_change・test_snapshot_close_change）は 24c8ac3 から無変更。
自分で回したもの：today・shadow・snapshot のテスト 8 ファイル（新しい test_today_close_change_extra.py を含む）が 270 passed、変更 3 ファイルの ruff check・format --check 緑。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C3 | today.py `_known_close`・`_page_close`、snapshot.py `_current_close`・`_page_close` | test_closesched.py、C4・C7 のテスト | 満たす（前周から変更なし） |
| C4 | today.py:1242〜1260・1488〜1517・1541〜1553 | test_today_close_change.py の C4 の 6 本、extra の 4 本（戻った 2 場面・オッズの取得が締切の前後） | 満たす |
| C5 | today.py:1245・1489・1505・1541 の条件がどれも偽で変更前の行を通る | test_unchanged_worlds_same_as_before（4 場面 × 5 世界） | 満たす。新しい 1541 行の検査も `close_time != programmed` のときだけ |
| C6 | today.py:1402 の return と finally | test_too_early_keeps_page_interval_around_lock | 満たす（1541〜1553 の終了 1 も同じ try の中で、finally の間隔を通る） |
| C7 | snapshot.py:317〜332・415〜423、shadow.py:340〜348 | test_snapshot_close_change.py、extra の 2 本（close_time の無い欠測） | 満たす |

## 指摘
なし。

## チェックリスト
- brief.md に信頼性チェックリストの項目は挙がっていない — 当てはまらない

## 既存
前周に書いた 1 件（変更なしの経路でオッズの取得時刻を締切と比べない）は出し直さない。

## 確認できなかったこと
- 実装役の「指摘への応答」（W2/report-2.md）— 指定のパスにファイルが無い（W2/ にあるのは report.md・review-1.md だけ）。応答は読まず、差分とテストだけで判定した。`誤り`・`意図どおり`・`影響なし` の応答があったかは分からない。3 件とも差分で直っているので、判定は変わらない見込み
- 全体のテストの再実行 — していない（本体の 5 failed / 1,885 passed を前提にし、赤 5 件が autorun の受入テストだけであることは自分では確かめていない）。W2 の 8 ファイルは緑
- extra の 6 本が修正前のコードで落ちること — 修正前に戻しては回していない。オッズの検査の 1 本と close_time の無い欠測の 2 本は、前周の自分の探り（同じ場面）が 18d8663 で落ちたことから赤だったと判断した。戻った場面の 2 本と「締切の前なら記録」の 1 本は修正前でも緑のはずの、分岐を固定するためのテスト
- 実サイトのオッズページが締切の何秒後に「締切時オッズ」に変わるか — 前周と同じ。今回の検査で、変更ありの経路はページの表示に頼らなくなった

## 前周指摘の解消状況
1. [MAJOR] close_time の無い欠測が ok を置き換える — 解消。shadow.py:346 が `new_close is None` のとき s26 の規則に入る。新しい行の close_time があり既存と違う場合の置き換え（受入テストの 8 通り）は変わらない。test_missing_without_close_does_not_replace_ok（no_race・no_close_time とも False、ok 6 行が残る）と test_snapshot_child_no_race_after_ok_keeps_ok（子の経路で要求 0・「既に行があるので書かない」）が表す。既存の行が close_time なしの欠測で新しい行に締切がある場合は置き換わるが、これは plan の規則どおり
2. [MAJOR] オッズの取得と記録が変更後の締切の後になる — 解消。today.py:1541〜1553 が、変更ありの経路（`close_time != programmed`）でオッズの取得時刻 ≥ 今の締切なら終了 1・記録なし（オッズのページは保存済み）。test_odds_fetched_after_new_close_not_recorded（12:03:55 開始 → 終了 1、要求 2 件、記録なし）と test_odds_fetched_before_new_close_recorded（decided_at・odds_t5 の fetched_at が締切より前）が表す。「番組表に戻った」経路は `close_time == programmed` なのでこの検査を通らず、変更なしの経路と同じ扱い（前周の「既存」と同じ穴で、新しい欠陥ではない）。記録（decided_at）はオッズの取得の後の計算の分だけ遅れるが、取得時刻で切る形は snapshot.py:425 と同じ
3. [MAJOR] `_check_reverted_close` のテストが無い — 解消。test_reverted_close_after_programmed_exits_1（終了 1・直前情報だけ・記録なし）と test_reverted_close_before_programmed_records_with_programmed（番組表の締切で記録）
