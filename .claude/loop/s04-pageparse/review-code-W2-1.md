# review-code-W2-1（code-reviewer opus、W2 pageparse の組み立て・k_proxy・書き出し・CLI）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A3（W2 分） | pageparse.py:263-272 | test_absent_boat_has_no_odds_row | 満たす |
| A4（W2 分） | pageparse.py:293-335、390-400、260-261 | test_bad_page_fails_day_and_keeps_existing（既存ファイルのバイト一致と翌日の書き出し）、test_canceled_race_bad_page_is_skipped、test_canceled_race_good_page_is_kept、test_odds_not_final_is_error、test_undecodable_page_is_day_error | 満たす |
| A5 | pageparse.py:42、49-58、251-252 | test_writes_odds_win、test_fetched_at_is_file_mtime（750ms の切り捨て、+9h） | 満たす |
| A6 | pageparse.py:59-75、273-290 | test_before_info_page_rows | 満たす |
| A7 | pageparse.py:117-144、337-338 | test_k_proxy_rows、test_k_proxy_absent_boat、test_page_wins_over_k_proxy、test_page_only_when_k_not_parsed、test_k_proxy_rows_written、test_kproxy_src_mismatch_is_error | 満たす |
| A8 | pageparse.py:147-161 | test_absent_boats_helper | 満たす |
| A9 | pageparse.py:178-211 | test_scan_ignores_part_files、test_legacy_name_is_error（4 通り）、test_list_page_dates | 満たす |
| A10 | pageparse.py:214-236、297-303、parse.py:206-220 | test_skip_when_up_to_date ほか 6 本 | 満たす |
| A11 | parse.py:348-369（遅延 import） | test_read_processed_page_tables、test_read_processed_schema_roundtrip（0 件、書いた日、0 行のファイル）、既存 tests/test_parse.py | 満たす |
| A12 | cli.py:131-151、256-270、318-328 | test_cli.py の NAMES・IMPLEMENTED と pageparse 6 件、test_run_pageparse_exit_codes、test_keyboard_interrupt_while_writing_leaves_nothing | 満たす |

評価役が確かめたこと：
- ゲート緑（441 passed / 4 skipped）
- parse.py は `_up_to_date` → `tables_up_to_date(..., SCHEMAS)`、`_write_day` → `write_tables(..., SCHEMAS)` の改名と引数追加だけ。`boatev parse` の出力・指紋・飛ばしは同じ。tests/test_parse.py・test_parse_real.py は HEAD から無変更
- 実データのコピー（リポジトリ外）で実行：1 回目 10 日書き出し・終了 0、2 回目 10 日飛ばし・終了 0。odds_win 132 行、before_info page 132＋k_proxy 8,646＝8,778（results の行数と一致）。スキーマは equals。展示タイム 132/132。status=K の 15 艇は k_proxy で展示 null。canceled 13 レースは results・before_info とも行なし。absent_boats は空
- W1 の RecursionError は解消（_walk・_raw_text が非再帰、`<div>`×20000 で落ちない）

## 指摘
なし

## 確認できなかったこと
- ParseError 以外の例外で実行全体が止まる経路：parse_pages.py:165 の `str(int(got[0])) if got[0].isdigit()` は `"²"` で ValueError。racelist リンクを `rno=%C2%B2...` にすると再現。run_pageparse はトレースバックで終了し残りの日を処理しない（データは壊れない）。公式ページでは起こらないので MAJOR にしない。直すなら `isascii()` を条件に足すか `_process_day` で ValueError も日のエラーに
- 欠場表記・中止レース・締切前オッズの実ページは無い（仮決め 4・19、受け口テストと --check で扱う）
- fetched_at はコピーした時刻になる（仮決め 3 の挙動）
- cli.py:1 の docstring から「ほかはスタブ」が消えたが features 以降はまだスタブ

## 本体の対応
- ValueError の経路と docstring は同じ implementer に修正を依頼（任意の小修正。W3・全体差分の評価で確認）
