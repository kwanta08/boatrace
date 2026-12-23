---
task: s20-paper-prep-odds-zero
review: code
work-item: W1
round: 1
target: git diff -- boatev/parse_pages.py tests/test_parse_pages.py（HEAD a17389a）
reviewer: code-reviewer（agentId a2800f26d1ca6569f）
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W1 の差分は plan の §2-3 どおりです。A11 と A12 のうち parser・pageparse の部分は、実装とテストの両方で満たされています。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A11：両フラグ True で全艇 0.0 のとき `odds == {}`・`zero_votes == (1..6)` | `boatev/parse_pages.py:288`（`and not accept_all_zero_votes` を追加） | `tests/test_parse_pages.py:380` `test_odds_all_zero_accepted_when_allowed` の前半。`absent == ()` も確かめている | 充足 |
| A11：両フラグ True で 0.0 と欠場だけのとき、0.0 の艇と欠場艇に分かれる | 同上 | 同テストの後半（`zero_votes == (1, 4)`・`absent == (2, 3, 5, 6)`） | 充足 |
| A11：`accept_all_zero_votes=True` だけだと ValueError | `boatev/parse_pages.py:226-227`（ページを解析する前に検査する） | `tests/test_parse_pages.py:389` `test_odds_all_zero_flag_requires_accept_zero_votes` | 充足 |
| A11 と A12：既定の呼び方と `accept_zero_votes=True` だけの呼び方では、全艇 0.0 が従来どおり ParseError | `boatev/parse_pages.py:288`（新フラグが False なら条件は以前と同じ） | 既存の `tests/test_parse_pages.py:367` `test_odds_all_zero_is_error` と `tests/test_pageparse.py:202` `test_zero_votes_only_page_is_day_error`。どちらも変更なし | 充足 |
| A12（pageparse）：呼び方を変えない | `boatev/pageparse.py:269` は `accept_zero_votes=True` だけのまま。差分なし | 既存の pageparse テスト | 充足 |

## 指摘
なし。

- **テストが空振りしないか**：`ParseError` は `Exception` の直接のサブクラスで、ValueError ではない（`boatev/textnorm.py:8`）。ValueError の検査（`:226-227`）を消すと、`accept_zero_votes=False` の全艇 0.0 ページは `:271` で ParseError になり、`pytest.raises(ValueError)` のテストは落ちる。`:288` の追加条件を消すと、受け入れ側のテストが ParseError で落ちる
- **既存への影響**：新しい引数はキーワード専用で既定値は False。既存の呼び出し元（`pageparse.py:269`、`today.py:1319`、`tests/test_parse_pages_real.py:121`）の動きは変わらない
- **範囲**：差分は 2 ファイルだけ。既存のテストは書き換えておらず追加だけ
- `tests/test_parse_pages.py` と `tests/test_pageparse.py` を手元で流し、80 件すべて通った

マージを止めない軽微な点：ValueError のテストは `match=` を付けていないので、ほかの ValueError が出ても通る。ただ、ページを解析する前に投げる ValueError はこの検査しかないので実害はない。

## 確認できなかったこと
- **W2 との結合**：評価の時点で `boatev/today.py:1319` はまだ既定の呼び方（W2 の変更前）。A7・A8 は W2 の評価で見る
- **実データのフィクスチャ**：全艇 0.0 のページは s13 の集計で全期間 0 件。合成フィクスチャでしか確かめられない

## 本体の対応

- 軽微な点（`match=` なし）は W2 の修正の機会に implementer に足させる（任意）。APPROVE のまま
