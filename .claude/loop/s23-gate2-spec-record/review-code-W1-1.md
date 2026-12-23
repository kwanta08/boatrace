# review-code-W1-1（W1 spec の差し替え、code-reviewer claude-fable-5-1、2026-12-23）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

`docs/spec.md` の差分は plan §3 W1 の文言と一字一句同じ（差分の追加行を W1 のコードブロックと機械的に比較、違いは文脈行の手順 3・5 だけ）。運用フローに書かれた手順・終了コード・ロック・資金計算は `boatev/today.py`・`betslog.py`・`pagefetch.py` の動きと合っている。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保 | 判定 |
|---|---|---|---|
| A1 基準 1 | docs/spec.md:193 | 文言の照合。`判定時の合成勝率p` は :193 に 1 件 | 満たす |
| A2 基準 2 | docs/spec.md:194-199 | 文言の照合。旧文言 0 件、`測定期間` は :194-199 | 満たす |
| A3 運用手順 | docs/spec.md:235-241 | 文言の照合。旧文言「締切10〜5分前」0 件。手順の事実はコードで確認 | 満たす |
| A5 範囲外が不変 | `git diff --stat` は docs/spec.md だけ（+12/−5） | :12・:87・:157・:168・:200-201・:252 は不変 | 満たす |
| A6 検証ゲート | — | 渡された結果。`grep -rn "spec.md" boatev tests` は 0 件 | 満たす（再実行なし） |

### 手順の事実とコードの照合
- 手順 1：`run_prepare` は B(D)・K(D−1) を取得、B(D) の TXT が無ければ「未公開の可能性…再実行」で `EXIT_ERRORS=1`（today.py:569-589, 67-68）。05:11 は ROADMAP :244・:541（s21 の観測）と一致
- 手順 2：展示前は `_not_exhibited` が `EXIT_NOT_EXHIBITED=3`（today.py:1287-1297, 70）。10 分より前の警告もある（:1232-1236）
- 手順 4：`--settle` は既定で前日、K を取得して照合、ページは取りに行かない、確定オッズが無ければ `odds → pageparse → --settle --date` を表示（today.py:1641-1751）。`boatev odds` は page ロック（pagefetch.py:84）、`--race` は `FetchBusy` で終了 1（today.py:1273-1275）。前日は `end >= today` の制限に当たらない（pagefetch.py:73）
- 精算を先に済ませる理由：`budget_state` は未精算の買いを payout 0（損失）として進める（betslog.py:544, 556-558）
- 基準 2 の対象は `CANDIDATE_SKIP_REASONS`（betslog.py:84-88）と spec :87 に一致
- `data/today/` 配下のパスは実装と一致（bets_log・odds_t5 betslog.py:172-178、prepared today.py:106-120、pages today.py:931-942）
- 基準 2 は s22 の案 A・B、共通の運用の決まり、「前提」の全艇の併記を落とさず含む

## 指摘（MINOR のみ）

### [MINOR] コードのコメントに旧手順「締切10〜5分前」が残っている
- boatev/today.py:922。10 分の警告の閾値は新しい手順と矛盾しない。plan revision 3 で「直さず report の発見に書く」と決まっている。記録が残ることを確かめる

### [MINOR] 手順 2 の「何も記録しない」が、保存したページを含むのか読み分けにくい
- docs/spec.md:236。展示前でも直前情報のページは `data/today/pages/beforeinfo/` に保存される（today.py:1295「保存した {path}」）。記録しないのは bets_log と odds_t5。:241 のバックアップ対象には「保存したページ」が入っている
- 直し方の例：「bets\_logには何も記録しない」と書く。任意

### [MINOR] 概要 :12「バックテストの想定内」と基準 2 の新しい根拠が少し食い違う
- plan §4 仮決め 6 で「変えない」と承認済み。範囲を守ったので指摘には上げない

## 確認できなかったこと
- A4（ROADMAP）と W2 は対象外
- A6 は再実行していない（docs だけでコード・テストは spec を参照しない）
- 朝の取り込みの所要時間（1 日 150〜200 ページで 8〜10 分の見積もり、実測なし）
- 前日の bets_log が 0 行のとき `--settle` は K を取りに行かない（today.py:1685-1687）。その日に `odds → pageparse` を手順 1 より前に回すと K(D−1) が未取り込みの可能性。bets_log が空なら基準 1・2 に使うものが無いので実害なしと判断
