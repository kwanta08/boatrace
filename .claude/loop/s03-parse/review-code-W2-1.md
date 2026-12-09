# review-code-W2-1（code-reviewer、opus/high）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

実 K 10 日分をエラーなしで読め、全日で要約表の 4 券種がすべて詳細の払戻に含まれる（不一致 0）。同じ日の B とレースの集合が一致し、中止でない 1463 レースでレース名・距離・進入固定も一致。追加の構造検査 13 ケースは意図した箇所で ParseError。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1（K 側） | parse_k.py:148-150 | test_fullwidth_payout_labels、test_cp932_specific_characters、test_synthetic_k_values | 充足 |
| A3 気象・results・payouts | parse_k.py:105-138、318-379 | test_synthetic_k_values、test_synthetic_payouts | 充足 |
| A5 F・L・K・S・同着・中止 | parse_k.py:65-75、105-126、383-408 | test_status_codes、test_dead_heat、test_canceled_race、test_canceled_whole_venue | 充足 |
| A6（合成側） | parse_k.py:206-219、289-315 | test_synthetic_payouts、test_summary_continuation_row | 充足 |
| 仮決め 10（要約表のレースは詳細ありか中止） | parse_k.py:383-389 | test_summary_race_without_detail_raises | 部分的（中止なのに詳細ありの分岐を通っていない） |
| 仮決め 12 | parse_k.py 全体 | test_unknown_finish_code_raises、test_malformed_payout_raises、test_duplicate_payout_key_raises、test_date_mismatch_raises | 充足 |
| 追加要件（構造検査） | parse_k.py:155-196、383-384 | test_empty_file_and_structure_errors | 充足 |
| 追加要件（cp932 固有文字） | K260115.TXT 34 行目 `髙`、181 行目 `～` | test_cp932_specific_characters、test_synthetic_k_values | 充足 |

## 指摘

### [MAJOR] 「要約表では中止なのに詳細ブロックがある」の ParseError をテストが通っていない
- parse_k.py:386-387、tests/test_parse_k.py:405-407
- テストは `"          9R  1-2-3   14000"` を `"          9R  中 止\r\n    x"` に置き換えるので、元の行の残りが `"    x    1-2-3    2900 ..."` という行になり、要約表を読む途中（parse_k.py:313-314）で ParseError になる。386-387 には届かない。386-387 を消しても 20 件すべて通る
- 選択肢：(a) 9R の要約表の行を丸ごと中止の行に替え、メッセージと行番号を assert (b) `match="中止だが詳細ブロック"` で落ちた理由まで確かめる

## 確認できなかったこと
- 全体の pytest は 2 failed / 323 passed（pins は既知、もう 1 件 tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it は単独で再実行すると通る。並行作業との干渉と見る）
- 緩さ 1：要約表の R 番号の範囲（1〜12）を調べていない（`13R 中 止` で rno 13 の races 行ができる）。詳細の見出しの範囲検査（324-325）と揃っていない
- 緩さ 2：詳細ブロックがあるのに要約表に行が無いレースが通る
- 緩さ 3：FINALK が 2 行あっても通る
- 要約表と詳細の金額の突き合わせは parse_k の中では行わない（W3 の実ファイルテストに置かれている）
- test_empty_file_and_structure_errors は ParseError が出ることしか確かめていない（各ケースが意図した箇所で落ちることは評価役が別に確認）
- 10 日分より外の形、W3 との結合

## 本体の確認と判断（2026-12-09）
- MAJOR：test_parse_k.py:405-407 と parse_k.py:385-389 を読んで確認。差し戻す
- 緩さ 1・2 はデータの整合（存在しないレース番号の行、要約表との食い違いの見逃し）にかかわり、直すのが安いので同じ周で直す：要約表の R 番号が 1〜12 でなければ ParseError、詳細ブロックがあるのに要約表に行が無ければ ParseError。緩さ 3 は FINALK の後に行があれば ParseError の既存検査で 2 行目の FINALK も捕まえる形にする
- test_empty_file_and_structure_errors の各ケースに `match=` を付け、落ちた理由まで確かめる形にする
- test_lzh の 1 件は W3 の完了後に本体の再実行で確かめる
