---
task: s18-threshold-sensitivity
review: plan
round: 1
target: plan.md revision 1
reviewer: plan-reviewer（.claude/agents/plan-reviewer.md、model opus）
date: 2026-12-22
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2（ほかに参考の MINOR が 7 件）

plan が前提にしている関数・引数・値域・参照値は、すべてコードと実ファイルで確かめ、実在しました。止める理由になるのは次の 2 点です。新しく計算する数値（差分・EV 帯・月別・判定）に検査が無いこと。既定値を変える場合の推奨ルールが、そのままでは当てはめられないこと。

## 受入基準の対応
| 受入基準（brief.md:46-51） | work-item | テスト | 判定 |
|---|---|---|---|
| ① 4 種の感度表と EV 帯別・月別の数値が report.md にある | W1（§2・§4・§5）→ W2 で転記 | スクリプトが exit 0 で走ること、code-reviewer による転記の照合 | 部分的。表の値は既存の `StrategyResult` から取るのでよい。EV 帯・月別の要約・差分ベット・N1/N2 判定はスクリプトが新しく計算するが、その正しさを確かめる手段が無い（MAJOR-1） |
| ② 既定値で s16 を再現（17,687 件・140.09%） | W1 §1 | 項目ごとに照合し、不一致なら exit 1 | 対応あり。plan §5 の値は `reports/valid_20261222_170049/summary.csv` と全桁一致。valid 範囲の processed と models/ の更新時刻は、すべて s16 の実行（17:00:49）より前なので再現は見込める |
| ③ 既存テストが壊れていない | 全体（A11） | ruff 2 本、pytest 1 回（basetemp s18） | 対応あり |

## 指摘

### [MAJOR-1] 新しく計算する数値（A3〜A7）を確かめる手段が無い
- 該当：plan.md:49-52（A4〜A7）、:121-124（§3〜§6）、:128-131（W1 の検証）
- 理由：W1 の検証は ruff、`--sweeps none` が exit 0 で走ること、§1 の再現・番人・sha256 の 3 つだけ。差分ベット、EV 帯の集計とブートストラップ、月別の平均と標本標準偏差、N1/N2 と「崖の縁でない」の判定は、すべてスクリプトの新しいコード。`--sweeps none` では §3 と §6 がほぼ空になり、一度も検証されない。§6 の判定は report の推奨（A10）を直接決めるので、誤りがあれば結論が反転する。ルーブリックの「「動作確認する」は検証ではない」に当たる
- 取りうる選択肢：次の不変条件をスクリプトの自己検査に加え、外れたら exit 1
  - EV 帯 4 つの件数・賭け金・払戻の合計が、既定の `model_blend_uncapped` の `bet_count`・`total_stake_yen`・`total_payout_yen` と一致
  - 月別の合計が全体と一致し、12 か月がそろっている
  - 差分は「共通 + 追加 = その条件の bet_count」かつ「共通 + 消失 = 既定の bet_count」
  - ev_min だけを振った条件では「艇が替わったレース数 = 0」（`betting.py:408-416` から導ける性質）
  - N1 の結果が `evaluate_gate1(...).passed` と一致
  - 加えて、判定関数を小さな合成入力で確かめる `--selftest`（`tests/` を変えずに済む）

### [MAJOR-2] 既定値が崖の縁だったときの推奨ルールが当てはめられず、§6 も必要な値を出さない
- 該当：plan.md:67、:62（N2 の定義）、:124（§6 は既定の両隣だけを出す）
- 理由：(a) 掃引の端の値には隣が 1 つしかなく「両隣」を満たせるかが決まらない (b) 候補の値をその隣と比べるときに、差の基準と半幅をどちらの値で取るかが無い (c) §6 の出力は既定の両隣に限られ、候補の判定に要る値はスクリプトに無い
- 例：オッズ上限 100 で回収率が ±5.40pt を超えて動くと、候補は 30 か 20。20 は端なので (a) で判定できず、30 は (b) が未定
- 取りうる選択肢：一般化（各値 v について、v の隣（端なら 1 つ）との差 ≤ v 自身の CI 半幅を N2 とし、§6 で全値に当てはめる。端の値の扱いを明記）か、単純化（崖の縁なら候補を機械的に選ばず要判断に積む）

## MINOR（参考）
- plan.md:62「5.41pt」は計算すると 5.403848pt で 5.40pt。スクリプトは CI から計算すれば済む
- plan.md:26 の `from_config` の行番号 `:1765` は実際には `boatev/backtest.py:1772`
- plan.md:47・:126・:137：§1 が一致しないと exit 1 だが、W2 は「exit 0 と全一致」しか想定していない。brief.md:47-48 は「再現しない場合は理由を明記」。不一致のときに何を調べ、report に何を書くかの分岐を W2 に足す
- plan.md:116：`flat_all` は約 31 万件の `BetRecord` を持つ（`backtest.py:1130-1138`）。16 条件分の `BacktestResult` を保持すると GB 単位のメモリになりうる。条件ごとに要約と上限なしの明細だけを残し結果は捨てる
- plan.md:115：オッズの最大値は NaN を除いてから取る（`backtest.py:942-944` は欠損を前提）
- plan.md:108・:139：`sensitivity.json` にベット単位の明細を入れるか不明。W2 にコミット対象を決める手順が無い（brief.md:41-42、CLAUDE.md の「公式データはリポジトリに入れない」）。json は集計値に限るか、コミットから外す
- plan.md:64 と :124：「件数の確保」が §3 は既定の件数だけ、§6 は既定と両隣。そろえる

## 確かめた前提（すべて plan の記述どおり）
- `_load_races_for_range`（`backtest.py:1347-1355`）、`simulate_backtest` とその既定値（`:1042-1061`）。`initial_bankroll_yen` を省くと上限ありの初期資金は 10,000 円（`:1069-1078`）
- `BettingRules` の値域（`betting.py:140-155`）から、`odds_max=1e9`、`p_min=0.0`、`ev_min=1.00`、`kelly=0.10/0.50` はすべて有効。「ev_min だけを変えても選ぶ艇は変わらない」は `betting.py:408-416` から正しい
- models/ の 3 ファイルと config.yaml の sha256 は plan §5 と一致。config.yaml の betting・budget は既定値
- 番人は s17 の方式（`audit_ablation.py:86-119`）で足りる。boatev の parquet 読み出しは `pq.read_table`・`pq.read_schema` のみ。`stale_days` と `_KDays(before=valid の最終日)` が開くのは valid の最終日以前のメタデータだけ（`features.py:500-520, 690-710`）。boatev の except 節は `BaseException` を捕まえない

## 確認できなかったこと
- 全条件のメモリと実行時間（実行していない。根拠は `backtest.py:1116-1173`・`:570-581`）
- valid のオッズの最大値が 1e9 未満であること（値は開いていない）
