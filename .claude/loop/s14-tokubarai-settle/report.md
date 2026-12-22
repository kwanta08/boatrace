---
task: s14-tokubarai-settle
date: 2026-12-22
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 018ee7f）
---

# 完了報告 — s14-tokubarai-settle（単勝特払いのレースは全艇 70 円で精算）

## プロンプト

`.claude/loop/s14-tokubarai-settle/brief.md` に基づき、`autonomous-dev-loop` スキルで、単勝特払いのレースを買った艇によらず 100 円あたり 70 円で精算するよう backtest と today の精算を直す（2026-12-21 利用者決定）。判別は payouts の win 行 `payout_yen == 70`、通常の最低 100 円と重ならないことをコードとテストで固定し、実サンプルを含むテストで両経路を確かめる。あわせて s13 要判断の決定（2026-12-22）を ROADMAP に記録し、`docs/spec.md:84` の欠場の判別の文言を実態に直す。features / train / backtest / today と取得コマンドは実行しない。テスト期間の odds_win の値は読まない。最後にコミットして feature/boatev へ push し、report.md と vault-notes.md を残す。

## 要判断

なし。

（参考）brief の方針 3「特払いレースのベットは返還ではなく通常の精算として数える」で問題は見つからなかった。ただし的中の扱いは brief に書かれていないので、仮決めした（「発見」の仮決め 1：1 着艇だけ的中、他艇は外れで払戻 70 円）。変えたい場合は `backtest.resolve_win_payout_yen` の 1 行と、today の `result` の扱いの変更になる。

## 変更

plan は 2 周で承認（`review-plan-1.md` REVISE BLOCKER 1 → `review-plan-2.md` APPROVE）。W1 → W2 → W3 を直列で、各 work-item は implementer → 本体が検証ゲートを再実行 → code-reviewer（すべて 1 周目で APPROVE）。W4 の文書は本体が書き、全体差分の評価（`review-code-all-1.md` APPROVE）で原文を確かめた。本体はプロダクトコードを書いていない（件数の偵察スクリプトはリポジトリ外 `C:/Users/81901/AppData/Local/Temp/s14/`）。

- **W1 backtest：特払いの判別と精算**（`boatev/backtest.py`・`tests/test_backtest.py`。`review-code-W1-1.md` APPROVE）
  - 定数 `WIN_TOKUBARAI_PER100 = 70`・`MIN_WIN_PAYOUT_PER100 = 100` と、公開 helper `is_win_tokubarai(win_payouts_by_boat)` を足した。win 払戻の辞書が 1 艇だけで値が 70 なら True、70 が無く全値 100 以上なら False を返す。70 と他艇の混在・70 以外の 1〜99・正の整数でない値は `BacktestDataError` にする
  - `resolve_win_payout_yen` は、返還（中止・K/F/L）の判定の後、特払いなら買った艇によらず `(stake * 70 // 100, 1 着艇なら True, False)` を返す。理由：backtest の 3 戦略はレースの辞書全体を渡しているので、ここだけ直せば backtest は全艇 70 円になる
  - `_extract_win_payouts`・`_validate_race_data` も同じ helper で検査する（race_id 付きのエラー）。理由：通常の最低 100 円と特払い 70 円が重ならないことを、データの入口と RaceData の両方で固定するため
  - テスト 4 件：全艇 70 円（賭け金 100・300・150・110・0、S の艇を含む）、返還が特払いより先、曖昧な払戻の拒否（resolve・`_extract_win_payouts`・`simulate_backtest` の 3 経路、100 は通常扱い）、集計（`flat_all` の 6 艇が bet_count に入り返還は増えない、`model_blend` で他艇を買うと資金が 70 円/100 戻る）
- **W2 today 経路：`--settle` と `--record` の再計算**（`boatev/betslog.py`・`boatev/today.py`（docstring だけ）・`tests/test_betslog.py`・`tests/test_today.py`。`review-code-W2-1.md` APPROVE）
  - `betslog.settle_rows` は `resolve_win_payout_yen` にレースの win 払戻の全体を渡す。前は買った艇の分だけに絞っていたので、他艇は 0 円になっていた。行の `win_payout_per100` は、特払いのレースなら艇によらず 70（返還の艇も。払戻は返還が先）。理由：`today._placed_payout`（`--record` で精算済みの行の実購入払戻を計算し直す）は行の per100 だけから計算するので、70 を残せば同じ helper で特払いと判別される
  - `_unsettled_reason` の古いコメント（「不成立の返還の表記は実データで未確認」、s12 の申し送り）を直した。スキーマの列コメントに特払いの 70 を書いた（列・型は不変）
  - テスト 2 件：`settle_rows`（1 着艇 hit・他艇 lose・S は lose・K と中止は refund、placed True / False / None、2 回呼んでも同じ）、合成の `run_settle` → `run_record` の通し（他艇 300 円 → 210 円、記録し直すと 200 円 → 140 円）
- **W3 実サンプルテスト**（`tests/test_tokubarai_real.py`、新規。`review-code-W3-1.md` APPROVE）
  - 既存の実サンプル `tests/fixtures/real/lzh/b200106.lzh`・`k200106.lzh`（git 管理外）の 2020-01-06 児島 1R（`202001061601`：1 着 4 号艇、単勝特払い 70）を使う
  - backtest 経路：実 LZH を `run_parse` した payouts が `{4: 70}`。艇 1〜6 を 100 円・300 円で精算すると、全艇 70 円・210 円になる。同じ日の 2R（通常の単勝）は従来どおり
  - today 経路（1 号艇・4 号艇）：download だけモックした `run_settle` → 300 円の買いが 210 円、実購入 500 円が 350 円、per100 70、1 号艇は lose・4 号艇は hit。続けて `run_record` で 200 円に記録し直すと 140 円。実ファイルが無ければ skip
- **W4 文書**（本体）
  - `docs/spec.md:84`：「欠場艇は odds_win が無いことで判別する」を実態に直した。過去データは results.status=K、当日はオッズページの「欠場」表記で判別する。odds_win の行が無いのは欠場艇と単勝 0.0（票数 0）の艇
  - 単勝特払いの精算規則を 1 行足した（`docs/spec.md:85`）
  - `.claude/loop/ROADMAP.md`：フェーズ表 10・11 の状態欄、「s14-tokubarai-settle で済んだこと」節、「ループ外」の特払い（実施済み）と s13 要判断 1〜3・退避データの決定（2026-12-22）を更新した

## 検証

- 開始時：ruff check exit 0、ruff format --check exit 0（251 files）、pytest **1,273 passed / 1 skipped**（brief と一致）
- 最終：ruff check exit 0、ruff format --check exit 0（コミット時 262 files。ruff は .md も数える）、pytest **1,282 passed / 1 skipped**（`--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s14`）。新しい実サンプルテスト 3 件はこのPCで skip されずに通る
- 実データの件数（`data/processed/payouts/` 全 2,535 日。テスト期間は件数だけ数え、値は見ていない）：単勝特払い（win 70）は 282 レース（2024-07-01 前 214・検証期間 28・テスト期間 28・2026-07 以降 12。2024-07-01 以降 68 で brief と一致）。70 の win 行と他の win 行が同じレースにある例 0、70 以外の 100 円未満 0、null 0、テスト期間以外の 70 以外の最小は 100 → 新しい検査で既存データは止まらない
- 実データの CLI（features / train / backtest / today / 取得）は実行していない。テスト期間の odds_win は読んでいない

## 発見

- **valid / test のバックテストの数値は、この修正では変わらない見込み**：2024-07-01 以降の特払い 68 レースはすべて 1 着艇の単勝が 0.0（odds_win の行なし）なので、backtest では `incomplete_odds` でレースごと除外される（s13 要判断 1 の決定で現状維持）。today も T-5 の 0.0 は「読めない」で記録しない。この修正が実際に効くのは、s13 要判断 2 の別タスク（0.0 の艇を候補から外して判定）の後に、特払いになるレースで他艇を買ったとき（その精算は `tests/test_today.py::test_settle_and_record_tokubarai_other_boat_pays_70` で固定した）
- **仮決めした解釈**（plan §3）：
  1. 的中（`is_hit`、today の `result`）は 1 着艇だけ。他艇は外れで払戻 70 円。集計はどこも払戻額と返還の有無から出していて、的中から払戻を出していない。そのため、外れの行の 70 円も集計に入る（全体差分の評価で確認）
  2. 判別は「win 払戻が 1 艇だけで 70」。混在・70 以外の 100 円未満は推測で精算しない（`BacktestDataError`、today の `--settle` は「成績が不正」で終了 1）
  3. 返還（中止・K/F/L）が特払いより先
  4. bets_log の `win_payout_per100` は、特払いのレースなら返還の艇も含めて 70
- **評価の主な指摘**：plan 1 周目の BLOCKER 1 件だけ。brief の受入基準「コミット・push・vault-notes.md」に対応する行が plan に無かったので、A11・W5 を足した。コード評価の指摘は 0 件。どの reviewer も、変更を外したコードで新テストが落ちることを一時コピーで確かめていた。全体差分の評価では、3 つの経路（backtest の精算、today の `--settle`、`--record` の再計算）に同じ入力を与え、結果が一致することを確かめた
- **評価の周回数**：plan 2 周、コード W1・W2・W3 各 1 周、全体差分 1 周。implementer は sonnet、評価は opus（プロジェクトの `.claude/agents/` の定義）。flag によるモデル切り替えは無かった
- **既知の不安定なテスト**：`tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が、W1 の implementer の全体実行で 1 回だけ `os.replace` の PermissionError で落ちた。再実行で通過し、lzh.py は変えていない。s11・s12 に続き 3 回目
- **実サンプルテストと 7-Zip**：実サンプルテストは、7-Zip の場所を `config.yaml`（無ければ `config.example.yaml`）の `tools.sevenzip` から探し、見つからなければ skip する（既存の実サンプルテストと同じ）
- **Vault に記録したもの**（`vault-notes.md`。このPCの Vault には `projects/` が無いので下書き、開発PCで転記）：
  - ADR 0033「単勝特払いは全艇 70 円、的中は 1 着艇だけ」
  - ADR 0034「判別は 1 艇だけで 70、曖昧な払戻は推測で精算しない」
  - Gotcha「単勝特払いのレースで、1 着艇以外を買った単勝の払戻が 0 円になる」
  - session 2026-12-22
- **次に実行するもの（利用者）**：`boatev features`（版が変わった before_info を読むので全日が作り直し）→ `boatev train` → valid のバックテスト（ROADMAP の s10・s11 節の手順）
