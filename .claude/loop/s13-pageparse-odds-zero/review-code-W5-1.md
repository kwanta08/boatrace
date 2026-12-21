# review-code-W5-1（snap-W5-1 `6f9fe1b` に対する評価、基点 `7a701e0`）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A5c 4 桁以上の整数を float で odds に（span 可）、35・0123・1,035 はエラー | parse_pages.py:27（_ODDS_INT）・250-254（inf はエラー） | test_odds_four_digit_integer・test_real_s13_four_digit_odds | 満たす |
| A5d 空きの行は後ろにまとまっているときだけ読み飛ばす | parse_pages.py:427-438 | test_beforeinfo_start_exhibition_empty_slot | 書かれた条件は満たすが、空きの行の数の上限と下限が無い（指摘） |

## 指摘

### [MAJOR] 空きの行を読み飛ばす条件が見つかった形より広く、見ていない形 2 つが黙って通る

- 場所：boatev/parse_pages.py:432-435（`last_filled = max(...)`、`if not t and not typed and i > last_filled: continue`）
- 理由：実例は 23_04.html の 1 件（艇番入り 5 行＋空き 1 行＝6 行）。今の条件は空きの行の数を数えないので、(1) 全行が空き（last_filled=-1 で全部読み飛ばし、展示タイムがあれば A5b の分岐で全艇 None。W5 前は「未知の値: ''」の ParseError。A5b は span 0 個の形）(2) 艇番入り 6 行の後ろに空きの行（7 行）も通る。brief 方針 1・3 と plan §3-8 の「見ていない形はエラー」に反し、W4 の全期間 pageparse で未観測の形が出てこなくなる
- 失敗の示し方：合成 beforeinfo で 6 個の span をすべて空にすると [None]*6、is-type6 の後ろに空の span を足して 7 個にすると [2,1,3,5,4,6] を返し、エラーにならない
- 選択肢：(a) 読み飛ばす条件に「艇番入りの行が 1 つ以上（last_filled >= 0）」と「span が 6 個以下」（または空きの行の数 = 6 − 並びの艇数）を足し、全行が空き・7 個でエラーになるテストを足す (b) 受けると決めるなら plan の A5d・仮決め 8 に書き、受けるテストを足す

## 確認できなかったこと

- テスト期間の 4 桁表記が _ODDS_INT に合うか（読まない約束）。W4 で分かる
- 全体の ruff・pytest は再実行していない（W5 の新規 3 件と既存 2 件は通過）

## 確認して問題が無かったこと

- 差分は plan の 3 ファイルだけ。fixture 15_10.html は元と sha256 一致・テスト期間外。23_04.html は 1 号艇 None・2〜6 号艇に 1〜5
- オッズの境界：1000 は受け 999 はエラー、全角の１０３５は NFKC で受ける、アラビア文字の数字はエラー、"9"*400 は inf のエラー（判定を消すとテストが落ちる）
- 呼び出し元：pageparse.py:268・286、341-347（canceled で判定、文言に依存しない）、today.py:1262-1264・1336-1345（plan で受け入れ済み）
