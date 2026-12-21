# review-code-W3-1（snap-W3-1 `7a701e0` に対する評価、基点 `cd53862`）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A8 / A1 実ページで 0.0 は zero_votes | test_parse_pages_real.py:107-133（ZERO_VOTES 5 件） | test_real_s13_zero_votes | 満たす（results の status・着順と突き合わせ：09_09 2 号艇 3 着、14_10 4 号艇 1 着、18_06 6 号艇 S、17_11 3 号艇 K） |
| A8 / A2 既定では ParseError | :136-139 | test_real_s13_zero_votes_rejected_by_default | 満たす（match="0.0" は旧文言にも当たるが、新文言は合成テストが確かめる） |
| A8 / A5 風向の画像が空 | :142-152（11_01） | test_real_s13_wind_blank | 満たす（展示タイム・進入は results と一致） |
| A8 / A5b スタート展示が空 | :155-167（24_01） | test_real_s13_start_exhibition_blank | 満たす（canceled=False、展示タイムは results と一致） |
| A8 / 中止レースは ParseError | :170-172（11_12、canceled=True） | test_real_s13_canceled_beforeinfo_still_error | 満たす |
| A8 / A6 pageparse は行を作らず艇数を表示 | :175-190 | test_real_s13_pageparse_zero_votes | 満たす |
| A8 / ファイルが無ければ skip | _page（:18-22） | 既存の仕組み | 満たす |

W1 より前のコードではこれらのテストは落ちる（TypeError・ParseError）。範囲は tests/test_parse_pages_real.py だけ。実ページ 8 ファイルは data/raw/pages/ とバイト一致、.gitignore:14 で無視、すべてテスト期間外。設定の作り方は test_pageparse.py:35-36 と同じ。test_parse_pages_real.py は 23 passed（skip 0）。

## 指摘

なし

## 確認できなかったこと

- 実ページがリポジトリに入らないことは .gitignore の判定だけ。コミット時に git status で確かめること
- pageparse のテストはページを read_text → write_text で書き戻すので Windows では CRLF に変わる。パーサーは改行に依存しないと判断（parse_pages.py:131-136）
