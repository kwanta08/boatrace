# review-code-W1-1（W1 日付分割、code-reviewer opus/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 受入基準の対応
- ③ 日付単位の分割：`split_by_date`（行の日付だけで期間を決める。date 列、無ければ race_id の先頭 8 桁）／`test_same_date_never_in_two_periods`（2019-12-01〜2026-07-31 の全日、date 列ありとなし）→ 充足
- spec「検証」の仮置きの期間と仮決め 13：`DEFAULT_PERIODS`／`test_default_periods_match_spec`・`test_boundaries`（8 点）→ 充足
- 仮決め 14（テスト期間を既定で返さない）：`include_test=False`・`TEST_NAME`／`test_include_test_default_false` → 充足
- 不正な期間・date 列優先・スキーマ同じ・空の表 → 充足
- 境界を `<` にする、include_test の既定を反転、date 列を無視する改変はどれもいずれかのテストで落ちる

## 所見（止める理由にならない）
- date 列が文字列型だと TypeError（parse.SCHEMAS の date は date32 なので今の呼び出し元では起きない）
- 日付が取れない行は黙って捨てる（plan どおり。race_id は parse_b で必ず日付 8 桁）。この経路と timestamp 型の date 列はテストで通っていない（手で試して期待どおり）

## 確認できなかったこと
- 全期間（約 230 万行）での所要時間（行ごとの Python ループ。数秒〜十数秒の見込み）
