# review-code-W2-2（code-reviewer、opus/high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 1 件と、同じ周で直すよう指示された 3 項目（緩さ 1〜3）・構造テストの `match=` はどれも解消。ruff 2 本クリア、pytest 378 passed / 1 skipped（評価役専用の basetemp）。実 K 10 日分も全日エラーなし：要約表の 4 券種で詳細に無いもの 0 件、同じ日の B とレース集合が一致、中止は K261202 が 12・K261206 が 1、FINALK はどのファイルも 1 行だけ。テストの検出力は repo 外の写しから検査を 1 つずつ消して確認した（repo のファイルは変えていない）。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1（K 側） | parse_k.py:148-150 | test_fullwidth_payout_labels、test_cp932_specific_characters | 充足 |
| A3 | parse_k.py:105-138、326-388 | test_synthetic_k_values、test_synthetic_payouts | 充足 |
| A5 | parse_k.py:65-75、105-126、391-419 | test_status_codes、test_dead_heat、test_canceled_race、test_canceled_whole_venue | 充足 |
| A6（合成側） | parse_k.py:208-221、293-323 | test_synthetic_payouts、test_summary_continuation_row | 充足 |
| 仮決め 3・6・7・8・9・10・11・12 | parse_k.py 各所 | 各テスト | 充足 |
| 追加要件（構造検査） | parse_k.py:155-197 | test_empty_file_and_structure_errors（14 ケースに match=） | 充足 |
| 要約表の R 番号は 1〜12 | parse_k.py:298-299、307-308 | test_summary_detail_consistency_raises（中止の行の側） | 充足 |
| 詳細はあるのに要約表に行が無い | parse_k.py:398-400 | test_summary_detail_consistency_raises | 充足 |
| FINALK が 2 行 | parse_k.py:167-174 | test_empty_file_and_structure_errors "FINALK twice" | 充足 |

## 指摘
なし

## 確認できなかったこと
- 数字の入った要約表の行で R 番号が範囲外（parse_k.py:307-308）を通るテストが無い。ただし `13R  1-2-3 ...` は検査が無くても 396-397（要約表にあるが詳細も中止も無い）で ParseError になり、13R の詳細ブロックも 332-333 で止まるので、黙って通ることはない
- test_malformed_payout_raises と test_date_mismatch_raises は `match=` が無い（前周の指示は構造テストだけが対象）
- FINALK 2 行は専用の検査（「FINALK が 2 回以上ある」）で実装。本体の判断の形と違うが同じ扱い
- 10 日分の外の形と W3 との結合

## 前周指摘の解消状況
| 前周の指摘 | 判定 |
|---|---|
| MAJOR：中止なのに詳細ありの検査をテストが通っていない | 解消（parse_k.py:394-395 を消すと test_parse_k.py:409 で落ちる） |
| 緩さ 1：R 番号の範囲 | 解消（数字の行の側はテストなし） |
| 緩さ 2：詳細あり要約表なし | 解消 |
| 緩さ 3：FINALK 2 行 | 解消 |
| 構造テストに match= | 解消 |
