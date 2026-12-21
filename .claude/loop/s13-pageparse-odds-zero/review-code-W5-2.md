# review-code-W5-2（snap-W5-2 `eea88ee` に対する評価、基点 `7a701e0`）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A5c 4 桁以上の整数を float で odds に | parse_pages.py:27・250-254（前周から不変） | test_odds_four_digit_integer・test_real_s13_four_digit_odds | 満たす |
| A5d 後ろにまとまった空きの行だけ読み飛ばす | parse_pages.py:431-439（`can_skip = last_filled >= 0 and len(slots) <= 6`） | test_beforeinfo_start_exhibition_empty_slot（7 ケース） | 満たす |

## 指摘

なし。修正は読み飛ばす条件を狭めただけで、前周に受けていた形（後ろに空き 1〜2 行で計 6 行）はそのまま受ける。span 0 個の形（A5b）はループに入らず従来どおり。差分は plan W5 の 3 ファイルだけ。

## 確認できなかったこと

- テスト期間の 4 桁表記が _ODDS_INT に合うか（W4 で分かる）
- 23_04.html は新しい条件で実行していない（コードを読んで len(slots)=6・last_filled=4 で受けると判断。本体の確認では通る）
- 全体の ruff・pytest は再実行していない（対象 3 テストは通過）。新しい 2 つの assert が条件を外すと落ちることはコードを読んで判断（sub は置き換え前の文字列が無いと落ちるので素通りしない）

## 前周指摘の解消状況

| 前周指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 空きの行の条件が広く、全行が空き・7 個が通る | 解消 | `last_filled >= 0` と `len(slots) <= 6` を足した（parse_pages.py:434）。全行が空きは「未知の値: ''」、7 個も ParseError。テスト 2 ケース（test_parse_pages.py:450-462） |
