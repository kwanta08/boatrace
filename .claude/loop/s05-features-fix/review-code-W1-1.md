# review-code-W1-1（code-reviewer / fable / effort high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 キーワード専用の start / end / columns（既定 None）、既定の呼び出しは不変 | parse.py:362-369（シグネチャ）、:408-411・:422-427（引数なしの経路） | 既存 test_read_processed_empty・test_read_processed_ignores_leftovers（無変更）、test_read_processed_date_range の `every.num_rows == 72 + 2` | 満たす |
| A2 ファイル名の日付で範囲に絞る、start > end は ValueError | parse.py:348-359（_name_date）、:394-395、:404-407（両端）、:411-422（片方だけ） | test_read_processed_date_range、test_read_processed_bad_range | 満たす（参考 1） |
| A3 columns | parse.py:396-401、:423-426 | test_read_processed_columns、test_read_processed_missing_column_in_file | 満たす |
| A4 両端ありは走査しない | parse.py:404-407 | test_read_processed_bounded_does_not_scan | 満たす |
| 仮決め 2〜4 | 上と同じ | 上と同じ | plan どおり |
| A7 の W1 分 | — | test_parse・test_pageparse・test_pagecheck・test_features・test_features_leak を実行し 154 passed | 満たす |

リポジトリ外の一時コピーで実装を 13 通り壊し、すべて新設テストが赤になることを確認（列の検証を外す、両端ありを glob に変える、extra.parquet を読む、無効な日付を通す、端を含めない、引数なしで日付名だけに絞る、start > end の検査を外す、0 行の表で列を絞らない、columns を read_table に渡さない、列欠けの例外の型を変える 等）。
列の検証を見分けているのはファイル無しのケースだけ（ファイルありは pyarrow の ArrowInvalid＝ValueError の子でも通る）。
引数なしの経路は変更前と同じファイル集合・同じ順序（フィルタの順序が「. 始まり → sort → is_file」に変わっただけ）。

## 指摘

BLOCKER・MAJOR なし。

### 参考（マージを止めない）
1. 片方だけ指定の「古い順」を直接確かめる assert が無い（test_parse.py:219-223 は set と行数だけ。parse.py:421 を `kept[::-1]` にしても通る）
2. 拡張子が大文字のファイルで経路ごとに結果が違う（Windows）：`20260201.PARQUET` は引数なし・両端ありで読み、片方だけでは読まない（_PROCESSED_NAME が大文字小文字を区別）。_dest は常に小文字なので実運用では起きない
3. 日付名の規則が 3 か所（parse._name_date、features._DAY_NAME＋_list_table_dates、pagecheck._file_date）。YYYYMMDD.parquet に対する結果は一致。統合は plan の「やらないこと」

## 確認できなかったこと
- 全 563 件の再実行（5 ファイル 154 passed と一時コピーの test_parse 40 passed だけ。_real 系は制約に合わせて未実行）
- 2,600 ファイル規模の走査時間（未計測。合成 3 ファイルで、ファイル無しの両端指定 0.11 ms/回、start == end の読み 1.04 ms＝直接の read_table 1.05 ms と同等、8 年幅の両端指定 0.065 秒）
- W2 との組み合わせ（対象外。列の定数 3 つが SCHEMAS にあること、start=end の to_pylist が直接読みと一致することだけ確認）
- Mac での挙動

## 本体の対応（2026-12-10）
- 参考 1 と、本体が見つけた test_read_processed_date_range の `[:48]`（extra.parquet・20261340.parquet の行も date が D1 で race_id も D1 始まりのため比較元から外れておらず、切り詰めで一致させている）を、小修正として W1 の implementer に戻す
- 参考 2・3 は直さない（実運用で起きない／plan の「やらないこと」）。report の「発見」に載せる
