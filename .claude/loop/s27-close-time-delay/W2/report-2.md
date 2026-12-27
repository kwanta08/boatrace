STATUS: DONE（W2 implementer 2 周目。返事を本体が写した。コミット 3246449）

## 変更
- boatev/shadow.py（record_snapshot、346 行）：置き換えは新しい行の close_time が None でなく既存の行と違うときだけ（None の欠測 no_race・no_close_time は s26 の規則のまま）。docstring も
- boatev/today.py（_race_locked、1541〜1553 行）：締切が変更された経路（close_time != programmed）だけ、オッズの取得時刻 ≥ 変更後の締切なら終了 1 で記録しない（締切時オッズの検査の直後）。変更の無いレースは通らない。1245・1489・1505 行の分岐は変えていない
- tests/test_today_close_change_extra.py（新規 6 本）：番組表に戻った場面の取得が番組表の締切以後 → 終了 1・要求 1・記録なし／前 → 番組表の締切 11:44 で記録、変更後の締切 12:04 の直前でオッズの取得 12:04:02 → 終了 1・要求 2・記録なし、12:03:50 → 記録し odds_t5 の fetched_at・decided_at とも 12:04 より前、close_time None の欠測が ok を置き換えない、ok の後に races からレースが消えても run_snapshot は要求なしで ok が残る
- boatev/snapshot.py：変更不要（328 行は ok と None でない今の締切の比較）。autorun.py は触っていない

## 検証
- ruff 2 本 緑（457 files）。7 ファイル＋新しいテスト 270 passed。全体 1,890 passed / 36 skipped（59618ff の前）
- 本体の再実行（3246449）：5 failed / 1,885 passed / 36 skipped。赤は revision 4 で書き直した autorun の受入テスト 5 件だけ（logs/w2r2-tests.txt）

## 指摘への応答
| 指摘 | 応答 | 根拠 |
|---|---|---|
| MAJOR 1 close_time の無い欠測が ok を置き換える | 修正 | 旧 shadow.py:344 の all(...== new_close) が None で偽 → 置き換えに進んでいた。shadow.py:346 の `new_close is None or ...`。test_missing_without_close_does_not_replace_ok・test_snapshot_child_no_race_after_ok_keeps_ok |
| MAJOR 2 変更後の締切の後にオッズを取得して記録しうる | 修正 | today.py:1541〜1553（変更ありの経路だけ）。test_odds_fetched_after_new_close_not_recorded・test_odds_fetched_before_new_close_recorded |
| MAJOR 3 _check_reverted_close のテストなし | 修正 | test_reverted_close_after_programmed_exits_1・test_reverted_close_before_programmed_records_with_programmed |
| 既存 変更なしの経路でもオッズの取得時刻を締切と比べない | 意図どおり（範囲外） | 本体の指示。変更前のコードも同じ |

## 仮決めした点
- 1 周目の仮決めは変えていない。指摘 2 はオッズの取得時刻で判断（decided_at は計算の数ミリ秒だけ遅れる）

## 確認できなかったこと
- 番組表に戻った場面でもオッズの取得が番組表の締切以後になる穴が残る（評価の「既存」と同じ種類、触っていない）
- 新しいテストが修正前のコードで落ちることは自分では回していない（worktree を共有のため）
