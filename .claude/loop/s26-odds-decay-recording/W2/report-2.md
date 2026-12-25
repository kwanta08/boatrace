STATUS: DONE（W2 implementer 2 周目。返事の全文から本体が写した。コミット f308ddc）

## 変更
- tests/test_snapshot_extra.py に終了 1 の経路のテスト 12 件（boatev/snapshot.py は変えていない）。lock_spy は test_snapshot.py の fixture と同じ形
  - (a) 取得の後に odds_t5・bets_log が読めない（4 件：T-2 で最初から壊れている odds_t5／bets_log、T-10 で取得の間に壊れる odds_t5／bets_log）：終了 1・要求 1・行なし・ページは保存・ロック直後と最後の応答の後に 3 秒以上
  - (b) ロックを放した後の record_snapshot の失敗（3 件：shadow ロックを持ったまま・ShadowError・OSError）：終了 1・要求 1・行なし・間隔
  - (c) 取得の後の予期しない例外（parse_odds_page が RuntimeError）：例外が上がる・要求 1・行なし・間隔・その後 page ロックが取れる
  - 取得前に読めない（4 件：races・snapshots の表・T-10 の odds_t5・bets_log）：終了 1・要求 0・ページなし・行なし（snapshots の表は書き換えない）・page ロックのファイルも作らない

## 検証
- 変異で確かめた（snapshot.py を一時的に変えて戻した）：取得後に読めないとき欠測を返す → 4 件落ちる／_record の失敗で 0 → 3 件／finally の待ちを消す → 8 件／races が読めないとき欠測 → 1 件
- pytest 1706 passed, 65 skipped（W3 の途中の作業込み）。本体の再実行：test_snapshot.py＋extra 46 passed

## 指摘への応答
| 指摘 | 応答 | 根拠 |
|---|---|---|
| MAJOR 1 終了 1 の経路のテストが無い | 修正 | fccc8ed の snapshot.py 213–215・276–278・285–287・301–303・311–312・381–383 を確認。test_order_unreadable_after_request_exits_1_and_waits・test_record_failure_exits_1_and_waits・test_unexpected_error_after_request_waits_and_releases・test_unreadable_before_request_exits_1_without_request |

## 確認できなかったこと
- T-2 で odds_t5・bets_log が最初から読めないときは要求を 1 回出してから終了 1（今の挙動のまま固定）。取得前に止めるかは全体評価の判断に残す
