# review-code-W2-1（snap-W2-1 `cd53862` に対する評価、基点 `d8af240`）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A6 0.0 の艇の行を作らず、他の艇の行は作って書き出す | pageparse.py:268（accept_zero_votes=True）・272-285 | test_zero_votes_boat_has_no_odds_row | 満たす |
| A6 日の行と集計に 0.0 の艇数 | pageparse.py:336・352・383・409・431-438・449 | test_zero_votes_count_printed | 満たす |
| A6 補強：0.0 だけのページはその日のエラー | W1 の parse_odds_page → _process_day の ParseError 経路 | test_zero_votes_only_page_is_day_error | 満たす |
| A7 PAGEPARSE_VERSION == "2" | pageparse.py:43 | test_pageparse_version_is_2（既存の test_rerun_when_version_changes も通る） | 満たす |
| 仮決め 1 absent_boats の docstring | pageparse.py:153-157 | 文書だけ（挙動は test_absent_boat_has_no_odds_row で不変） | 満たす |
| 仮決め 5 pagecheck (d) の文言だけ変える | pagecheck.py:491 | 文言を照合する既存テストは無い。数え方は test_pagecheck.py:325-356 で不変 | 満たす |

本体を壊すと落ちることを確認：accept_zero_votes を外す → test_zero_votes_boat_has_no_odds_row が終了 1 で落ちる。件数を足し忘れる → test_zero_votes_count_printed が落ちる。定数を "1" に戻す → test_pageparse_version_is_2 が落ちる。合成ページの置き換え文字列は単勝の表に 1 か所ずつ。

## 指摘

なし。記録：集計の「単勝 0.0 の艇 N」は書き出した日だけを数える（既存の「中止レースのページ N 件」と同じ）。W4 で偵察の件数と照合するときは日ごとの行で行うのが安全（途中で止めて再実行したログの集計行だけを足すと少なく出る）。

## 確認できなかったこと

- dryrun.py が _parse_page の 3 要素の戻り値に合っているか（リポジトリ外、指示どおり読んでいない）
- _parse_page の呼び出し元は _process_day だけ（grep で確認）。today・cli・betslog は使っていない
- test_pageparse.py・test_pagecheck.py だけを実行（53 passed）。作業ツリーと cd53862 は一致
