---
task: s11-today
date: 2026-12-14
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 9dfcbb0）
---

# 完了報告 — s11-today（フェーズ 11：today と、ゲート 1 判定の月予算上限外し）

## プロンプト

`.claude/loop/s11-today/brief.md` に基づき、`autonomous-dev-loop` スキルでフェーズ 11（`today`、spec 実装順序 14・「当日の運用フロー」）と、ゲート 1 判定の月予算上限外し（2026-12-14 利用者決定）を実装する。

- 受入基準（brief 原文の要約）：
  1. ゲート 1 の判定（回収率 ≥ 1.05、ベット ≥ 1,000、95%CI 下限 ≥ 0.95）は月予算上限・日次損切りを外した仮想資金で行い、月 1 万円上限ありは参考値として併記する。`config.py` の `monthly_yen <= 10,000` は残し、バックテスト専用の口にする。`gate1_judgment.json` の一度だけ実行の仕組みは壊さない
  2. `boatev today --prepare`（朝）：番組表を取得し、直前情報以外の特徴量を計算しておく。既存の取得基盤を使う
  3. `boatev today --race <場> <R>`（締切 10〜5 分前）：直前情報とオッズを 1 回ずつ取得し、段階 1・段階 2（model_sha256 で照合）で p*・EV・賭け金を表示。買い目は `betting.decide_bet -> apply_bet -> settle_bet`。条件を満たす艇が無ければ「見送り」。締切 5 分前オッズを記録する
  4. bets_log の永続化（買い目候補・見送り・placed・実購入額）。自動投票はしない。月予算の消化状況が today 側で分かる
  5. 翌日の照合：成績ファイルから結果と払戻を照合し、日次収支と「締切 5 分前オッズ − 確定オッズ」の差を集計する。返還規則は `backtest.resolve_win_payout_yen` をそのまま使う
- 不変条件：main へマージしない／長期取得 BoatEvFetchLong が実行中のため、取得コマンド（download / odds / beforeinfo）を実行せず、`data/raw/` を読み書きせず、長期分の parse / pageparse / features を実行しない。today の実データ取得スモークも実行しない（「未実施」と明示）／テスト期間（2025-07〜2026-06）で学習・評価・バックテストをせず、テスト期間の odds_win・features も読まない（ゲート 1 は利用者が一度だけ）／モデル未学習のため実データの買い目確認はできない（期間をずらして実行しない）／pickle 不使用、昇格した端末で pytest 等を走らせない、自動投票を実装しない／判断が要る点は `state.md` の要判断に記録して続ける／完了時は ROADMAP・report.md・コミット・push・作業ツリーのクリーン
- 経緯：1 回目のセッション（2026-12-14 11:34 開始）が plan（評価 2 周で承認）・W1・W2（各 APPROVE）・W3 の実装と評価 R1 まで進め、R1 の修正中の 13:18 に Claude の使用量上限で停止した。2 回目のセッション（再開指示：未コミット変更を捨てず、`state.md` を読み、検証ゲートを再実行して状態を確かめてから W3 評価の修正 → W4 → W5 → W6 → 全体評価 → 記録・コミット・push。W1・W2 はやり直さない）が完了まで進めた。

## 変更

plan は評価 2 周（`review-plan-1.md` REVISE［BLOCKER 1：起動をまたぐページ 3 秒間隔 / MAJOR 2：仮想資金の既定値、全期間の再生の脆さ］→ `review-plan-2.md` APPROVE、付帯 4 点を §9 に取り込み revision 3）。W1 → W6 を直列で、各 work-item は implementer（Opus 5.5）→ 本体が検証ゲート再実行 → code-reviewer（Fable）。本体はコードを書いていない。

- **W1 ゲート 1 判定の上限外し**（`review-code-W1-1.md` REVISE［MAJOR 3］→ `W1-2` APPROVE）
  - `boatev/backtest.py`：戦略 `model_blend_uncapped`（`_simulate_uncapped_strategy`。同じ p*・`betting.select_candidate`・`compute_stake_yen(remaining_monthly_yen=None)`・同じ実払戻規則で、月予算上限と日次損切りだけを外す。仮想資金を払戻で増減）。`STRATEGY_GATE1 = model_blend_uncapped`、`STRATEGY_ORDER` の先頭。ゲート 1 記録 `boatev.gate1/2`（`judgment.strategy`・`budget_limits`・`metrics`・`reference_capped`・`config.virtual_bankroll_yen`）。`virtual_bankroll_yen` はテスト期間で必須、1 件も賭けられない額は拒否。`StrategyResult` に `skip_counts`・`last_bet_date`
  - `boatev/backtest_report.py`：ゲート 1 節に判定戦略と「上限ありは参考」、`summary.csv` の判定列を判定戦略の行に、`skip_*` 列と `last_bet_date`、出所に `virtual_bankroll_yen`
  - `boatev/cli.py`：`boatev backtest --virtual-bankroll INT`（`--period test` で無ければ設定も読まずに終了 2）
  - `docs/spec.md`：「1 点の上限額」を `[x]`、「検証」にゲート 1 の判定方法を追記
  - R1 の指摘（出力文言の変更で一度だけ実行の否定アサーションが空振り、上限なしの返還規則が未担保、1 件も賭けられない仮想資金でゲート 1 を消費）を直して R2 APPROVE。`betting.py`・`config.py` は無変更
- **W2 共通部品と `today --prepare`**（`W2-1` REVISE［MAJOR 1：窓の途中の K 欠けを黙って通す］→ `W2-2` APPROVE）
  - `boatev/features.py`：`history_view`・`day_inputs`（公開関数の追加だけ、出力は不変）。`boatev/pageparse.py`：`beforeinfo_rows` の切り出し（出力は不変）。`boatev/download.py`：`run_download(..., pace_edges=False)`（True で lzh ロックの直後と放す前に間隔を待つ。既定は従来どおり）
  - `boatev/today.py`：`FrozenHistoryView`（JSON の凍結ビュー）、`run_prepare`、`load_prepared`、窓の K 欠けの警告と `missing_ranges`
- **W3 bets_log・`--record`・`--status`**（`W3-1` REVISE［MAJOR 2：fsync なし、`--record` の黙った上書き］→ `W3-2` APPROVE）
  - `boatev/betslog.py`（新規）：`SCHEMAS`（bets_log・odds_t5）、`read_day`・`read_all`・`write_day`（検証 → 一時ファイル → fsync → `os.replace`）、`log_lock`、`upsert_decision`、`budget_state`（当月の行から、月初資金は実効月予算、未精算は損失、実購入の安全柵、過去の行は今のルールで検証し直さない）、`month_status`
  - `boatev/today.py`：`run_record`（前の記録を置き換えるときは前の値を表示、保存後の集計失敗は「記録は保存した」と分けて表示）、`run_status`
  - 1 回目のセッションの停止時に作業ツリーにあった R1 の修正は、2 回目のセッションで中身を確かめ（MAJOR 2 件と同時修正の所見 3 件がテスト付きで完結）、そのまま R2 に回した
- **W4 `today --race`**（`W4-1` REVISE［MAJOR 2：同日 2 レース目で 1 レース目の odds_t5 が消えても落ちない、やり直しの `exclude_race_id` が未固定。どちらもテストの穴］→ `W4-2` APPROVE）
  - `boatev/today.py`：`run_race`（取得前の検査 → page ロック → 直後に 3 秒待つ → 直前情報 → オッズを 1 回ずつ取得・保存・パース → `build_day`（凍結ビュー）→ p・q・p* → `log_lock` の中で `budget_state(exclude_race_id)` → `decide_bet` → `apply_bet` → odds_t5・bets_log → 表示 → 放す前に 3 秒待つ。失敗でも待ち、Ctrl-C のときだけ待たない）、`today_page_path`
  - R1 の修正と同時に、取得前に bets_log 全体を検査（異常なら要求 0 件で終了 1）、記録後の Ctrl-C の文言、Ctrl-C のテスト、時刻の起点を直した
  - `tests/today_helpers.py`：合成モデル・合成ページ・偽の時計・モックの session
- **W5 `today --settle`**（`W5-1` 1 周で APPROVE）
  - `boatev/betslog.py`：`race_outcomes`・`settle_rows`（`resolve_win_payout_yen` を推奨額と実購入額で 2 回、的中の行には必ず `win_payout_per100`、精算できない行は未精算の理由 4 種で残す）・`summarize_day`（買い目の艇の T-5 は `bets_log.odds_at_bet`）
  - `boatev/today.py`：`run_settle`
- **W6 CLI `boatev today` と通し確認**（`W6-1` 1 周で APPROVE）
  - `boatev/cli.py`：`today` の引数（5 モードの排他・必須、`--date` は `--record`・`--settle` だけ、JCD は `1`/`01`）、`_run_today`（関数の中で import）、`IMPLEMENTED_COMMANDS`
  - W3・W5 の評価からの申し送りを同時に：`run_record` の date の型、`--status` に当月の過去日の未精算、合成 B/K の parse → settle の通し、遅延 import の検査拡張（today・betslog・backtest・lightgbm）、settle の download・parse エラーで続ける分岐のテスト、betslog のコメント
  - 既存テストの置き換え：`tests/test_cli.py` の `IMPLEMENTED` に today、`test_stub_exit_code` → `test_all_commands_implemented`、`test_only_today_remains_stub` → `test_no_stub_commands_remain`
  - `tests/test_today_real.py`（新規）：実サンプル E2E
- **全体差分の評価**（`review-code-all-1.md` 1 周で APPROVE）：件数外で「今回のコミットに入れると安い」とされたテストだけの 2 点を W6 の implementer に追加させた（`tests/test_cli.py` の today の偽関数を本物の `run_*` のシグネチャに束縛、`tests/test_today.py::test_race_rows_settled_by_settle_synthetic_chain`）
- **記録**：`.claude/loop/ROADMAP.md`（フェーズ 11 を完了に、「s11-today で済んだこと」節：済み・検証・実データ実行の可否・ゲート 1 の実行手順の更新・ペーパートレードの開始手順・実行PCで最初に確かめること・要判断・申し送り、s10 節の手順 5 とループ外の項目を更新）、`state.md`、本 `report.md`、`vault-notes.md`

## 検証

### 1. 再開時の検証ゲート（2026-12-14、2 回目のセッション、非昇格端末 `IsInRole(Administrator)=False`）
- `ruff check .` → exit 0、`ruff format --check .` → exit 0（204 files）
- `pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s11` → **1076 passed, 1 skipped**（1 回目の W3 実装時の 1072 に、停止時に作業ツリーにあった R1 の修正のテスト 4 本を足した数）

### 2. 推移（本体が各 work-item の後に再実行）
- 開始ベースライン 963 passed / 1 skipped → W1 981 → W2 1038 → W3 1076 → W4 1114 → W5 1131 → W6 1157 → 全体評価の追加テスト後 **1158 passed / 1 skipped**（skip は既存の `tests/test_precheck.py:530`、実 B の LZH が無いもの）
- 最終：`ruff check .` exit 0、`ruff format --check .` exit 0、pytest 1158 passed / 1 skipped
- ruff format の件数が 191 → 211 に増えたのは、ruff 0.17.2 が `.claude/loop/` の Markdown も format の対象に数えるため

### 3. 受入基準ごとの担保（plan §1 の表のテストはすべて存在して緑。全体評価で確認）
- 1：`tests/test_backtest.py` の上限なし・ゲート 1 判定・仮想資金・skip_counts・上限外しが betting/config に漏れないことのテスト、既存の一度だけ実行のテスト（否定アサーションは弱めず 3 語に増やした）、`tests/test_backtest_report.py`、`tests/test_cli.py`
- 2：`tests/test_today.py` の prepare 系、`tests/test_download.py::test_pace_edges_keeps_interval_across_runs`、`tests/test_features.py`・`tests/test_pageparse.py` の回帰
- 3：`tests/test_today.py` の race 系（1 回ずつの取得と起動をまたぐ 3 秒間隔、backtest と同じ p*・EV・賭け金、見送り、T-5 の記録、欠場、月上限・日次損切り、取得前の失敗は要求 0 件、やり直し、Ctrl-C）
- 4：`tests/test_betslog.py`（保存・fsync・検証・ロック・予算の状態の逐次遷移との一致と性質テスト）、`tests/test_today.py` の record・status 系
- 5：`tests/test_betslog.py` の settle・summarize、`tests/test_today.py` の settle 系、合成 B/K の parse → settle の通し、`run_race` → `run_settle` の合成の通し、`tests/test_today_real.py`
- 評価役のミューテーション（Temp のコピー）：W3 R2・W4 R1・W4 R2・W5・W6 で計 157 種を入れ、生存は等価・数 ms の窓・偽の時計で観測できないものなどに限られた

### 4. 実データでの実行
- **today の実データ取得スモーク：未実施**。長期取得 BoatEvFetchLong（`boatev odds --from 2024-07-01 --to 2026-12-08`、2026-12-12 16:47 起動、2026-12-14 19 時時点で同じプロセスが実行中）と競合するため、ループでは取得コマンドを実行していない
- **実データで買い目候補が出ることの確認：未実施**（段階 1・2 のモデルが未学習のためデータ不足。期間をずらした実行はしていない）。ゲート 1 も未実行
- 実サンプル E2E（`tests/test_today_real.py`）：`tests/fixtures/real/`（2026-12-02・06・08 の LZH と 2026-12-08 の実ページ。テスト期間外）を `tmp_path` にコピーし、7-Zip で解凍、取得はモックで、合成モデルにより prepare → race 03 1R（買い 6 号艇 100 円）→ record → settle（外れ、オッズ差 0）を通した。`data/raw/` には触れていない
- 長期取得への影響：`cli.py` 以外の、次の段（`beforeinfo`）が読み込むモジュール（`__init__`・`config`・`fetch`・`pages`・`pagefetch`・`schedule`・`lzh`）は無変更。`cli.py` の既存コマンドの引数と help は不変（全体評価が 9dfcbb0 と比べて確認）。W6 の実装中に `cli.py` が数秒だけ import できない状態があったが、その間に次の段は起動していない（同じ `odds` プロセスのまま）
