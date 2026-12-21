# review-plan-3（plan revision 3 に対する評価）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準（brief） | work-item | テスト・確認 | 判定 |
|---|---|---|---|
| ruff 2 本・pytest 全通過 | W1〜W3 | 検証ゲート（A9） | 対応あり |
| 全期間 pageparse がエラー 0 日、2,535 日分 | W4（関門 A10a → A10） | dryrun.py で全ページを読む。ログ・ファイル数・メタデータ "2" | 対応あり |
| 0.0 の艇と results.status の突き合わせ件数を report.md に | W4 | A11 | 対応あり |
| コミット・push、ROADMAP、vault-notes | 本体 | A12 | 対応あり |
| 方針 1 | W1・W2 | A1〜A4・A6 | 対応あり |
| 方針 2 | W4・§8 | A11、要判断 1・2 | 対応あり |
| 方針 3 | W1（A5・A5b）・W4（A10a） | 各テスト・dry-run | 対応あり |
| 方針 4 | W2 | test_pageparse_version_is_2 | 対応あり |
| 方針 5 | W3 | A8 の 6 テスト | 対応あり |

## 指摘

なし。前提はコードと実物（テスト期間外）で確認：parse_pages.py の値の検査 232〜243 行・スタート展示 403 行・風向 344〜347 行。既存テスト（test_rejects_unknown_value・test_hostile_input_is_parse_error・test_canceled_race_bad_page_is_skipped・test_race_parse_error）は W1 の条件で手を入れずに通る見込み。fixture 候補 8 ファイルの表示を grep で確認。下流（train.py:449-455、backtest.py:1361、today.py:1264、features.py:229-240・362）は plan §1 の記述どおり。

## 確認できなかったこと

- 残り約 816 日の表記：関門 A10a に任せる設計。dryrun.py は `_scan_pages`・`_parse_page` を全ページに当て、中止レースの判定も `_process_day` と同じ
- dry-run は `_kproxy_src`（results と races のメタデータの食い違い）とキーの重複の _DayError を真似ていない。キーの重複は起きないことをコードで確認。`_kproxy_src` は W4 の本番で表示されるので黙って通らない
- W4 の件数の照合は全日が書き出されたとき（飛ばしが無いとき）だけ成り立つ
- 参考（重大度なし）：pagecheck の (a) 単勝払戻の照合（pagecheck.py:213）で、単勝特払いのレースは 1 着艇が 0.0 で行が無くなり unexplained に数えられるようになる。要判断 1 の材料として report に一言
- pytest は走らせていない

## 前周指摘の解消状況

| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 関門 A10a が単勝の値の異常を拾えない | 解消 | 関門が W2 後の全ページの dry-run に変わった（dryrun.py 37〜54 行） |
| 風向の画像が空の件数の食い違い | 解消 | §1 を 76 日分の 12 件に更新 |
| 0.0 のあるレースの割合の食い違い | 解消 | §1 6.2%、§8 約 6% |
