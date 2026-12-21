# review-code-W1-2（snap-W1-2 `d8af240` に対する評価、基点 `dcdcda2`）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 | parse_pages.py:194・241-244・257 | test_odds_zero_votes_accepted | 満たす |
| A2 | parse_pages.py:242-243（today.py 不変） | test_odds_zero_votes_rejected_by_default・test_rejects_unknown_value・test_race_parse_error[_zero_odds] | 満たす |
| A3 | parse_pages.py:236-252 | test_odds_zero_votes_only_exact_0_0 | 満たす |
| A4 | parse_pages.py:255-256 | test_odds_all_zero_is_error | 満たす |
| A5 | parse_pages.py:355-375 | test_beforeinfo_wind_image_blank（376-384 行に境界を追加） | 満たす（実ページ 11_01 で None、24_01 で通常の風向） |
| A5b | parse_pages.py:416-421 | test_beforeinfo_start_exhibition_blank | 満たす（実ページ 24_01 は全艇 None、11_12 は ParseError） |

## 指摘

なし。is-wind0・is-wind99 は範囲外、is-wind9999・is-windfoo・番号の無い is-wind は個数の検査で ParseError、is-wind17 は無風。空のときも is-direction を 1〜16 で検査。追加した 3 件（is-wind0・is-wind9999・is-direction99）は前周の実装では落ちるので、修正を確かめる力がある。補足：365-367 行のメッセージで d_blank が None になる分岐は実際には通らない（指摘ではない）。

## 確認できなかったこと

- 全体の pytest は再実行していない（test_parse_pages.py 30 passed）
- 実ページは指定の 3 ページだけ。差分は W1 の 3 ファイルに収まり、秘密情報なし

## 前周指摘の解消状況

| 前周指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 風速が空のとき未知の画像番号を見逃す | 解消 | (a)(b) を両方取り入れ（parse_pages.py:356-367）。再現入力 3 つがテストに入り ParseError を確認 |
