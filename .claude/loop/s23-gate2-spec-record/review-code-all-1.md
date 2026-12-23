# review-code-all-1（全体差分、code-reviewer claude-fable-5-1、2026-12-23）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0（MINOR 2 件と、コミット前に済ませること 1 件）

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保（照合） | 判定 |
|---|---|---|---|
| A1 基準 1 | docs/spec.md:193 | plan W1 (1) と一字一句同じ。`判定時の合成勝率p` は :193 の 1 件。`summarize_day` の `p_final × final_odds >= EV_KEEP_THRESHOLD`（betslog.py:79, 884-886）と中身が合う | 満たす |
| A2 基準 2 | docs/spec.md:194-199 | plan W1 (2)、s22 の案 A・B、ADR 0044 と照合。旧文言 0 件。対象は `CANDIDATE_SKIP_REASONS`（betslog.py:83-88）と同じ | 満たす |
| A3 運用手順 | docs/spec.md:235-241 | 旧文言 0 件。終了 1 と 3（today.py:68,70）、FetchBusy で終了 1（:1273-1275）、`budget_state` が未精算を payout 0 として数える（betslog.py:533-562）、`--settle` は行 0 件なら K を取りに行かない（today.py:1683-1685） | 満たす |
| A4 ROADMAP 記録 | ROADMAP :1, :214, :234-237, :252, :482, :559, :564, :576-598, :607-608 | plan W2 の 10 項目がすべて差分にある | 満たす（MINOR 2 件） |
| A5 範囲外が不変 | — | `git diff --name-only HEAD` は spec.md と ROADMAP.md だけ。保護ファイル 5 つの sha256 の先頭が state.md の記録と一致 | 満たす |
| A6 検証ゲート | — | 渡された結果（緑）。`ruff format --check .` を読み取り専用で再実行し 370 files already formatted | 満たす |
| A7 コミット・push | — | 評価の後の手順 | 対象外 |

## 指摘

### [MINOR] s11 開始手順 3 に、spec で直した曖昧な言い方「何も記録していない」が残っている
- `.claude/loop/ROADMAP.md:237`。spec :236 は「bets_log にも締切5分前オッズにも記録しない（取得した直前情報のページは保存される）」。`_not_exhibited` はページを保存している（today.py:1290）。s23 節の :588 も「ページは保存」で、同じ ROADMAP の中で言い方が分かれる
- 直し方：「『展示前』（終了 3、bets_log・odds_t5 には記録しない。直前情報のページは保存）」

### [MINOR] s11 開始手順 2 で、同じ文の中の `D` が前日と当日の両方を指している
- `.claude/loop/ROADMAP.md:236`「手順 6 の確定オッズの取り込み（`odds` → `pageparse` → `--settle --date D`）→ 当日の準備 `boatev today --prepare`（B(D) と K(D−1)…）」。前半の D は前日、後半は当日
- D を当日と読むと `--settle --date <当日>` は終了 2（today.py:1669-1674）、`boatev odds --to <当日>` は ValueError（pagefetch.py:73-74）。データは壊れない
- 直し方：spec :238 に合わせて `<前日>` と書く

### [参考・コミット前] 全体差分の評価の欄がまだ空
- report.md の「全体差分の評価」、ROADMAP s23 節の「検証」、state.md。評価の結果を 3 か所に書き込む

## 結合レベルで食い違いが無かったもの
- 件数・日付・数値（14 日、50 件、日単位、第 1〜第 3 四分位、保留、05:11、1,349 passed / 1 skipped、sha256）が spec・ROADMAP・report・vault-notes で一致
- 過去の決定の言い換え（s22 要判断①②、s19 決定①への注記、s10・s11 要判断 4 の「未決」への決定の注記）は原文と承認済みの解釈どおり
- 識別子（`betslog.budget_state` :533、`CANDIDATE_SKIP_REASONS` :84、`EV_KEEP_THRESHOLD` :79、`summarize_day` の `ev_kept_share` :842・:923、`p_model` が 1 艇分 :112-114、`features_base.parquet` today.py:75）はコードと合う
- 行番号の参照（today.py:922、spec :193・:194-199・:235-241）は現物と一致
- コード・保護ファイル・閾値・モデル・`gate1_judgment.json` は不変。brief のやらないことに触れていない。概要 :12 とリスク表は plan §4-6 どおり不変
- 選手名・メールアドレス・トークンは無い。マシン名は s02 以降の記録と同じ扱い
- 「ruff format は Markdown も数える」は事実（.py 76 本に対し 370 files）

## 確認できなかったこと
- 05:11 は LZH の Last-Modified による観測で、最初の公開時刻そのものではない（spec は「観測で」と断っているので指摘にしない）
- A6 の pytest は再実行していない
- ADR 0045 の番号が Vault 側で空いているか（このPCに Vault は無い。転記のときに振り直すと書いてある）

## 対応（本体）
- MINOR 2 件は ROADMAP を直した。評価の欄 3 か所を埋めた
