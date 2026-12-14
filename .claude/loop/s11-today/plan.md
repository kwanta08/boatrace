---
task: s11-today
status: approved
revision: 3
updated: 2026-12-14
---

# plan — s11-today（ROADMAP フェーズ 11 `today`、spec 実装順序 14・「当日の運用フロー」・ゲート 1 の上限外し）

仕様の正は `docs/spec.md`。ブリーフは `.claude/loop/s11-today/brief.md`。申し送りは `.claude/loop/ROADMAP.md` の「s10-backtest で済んだこと」節（ゲート 1 前に決めること＝2026-12-14 利用者決定を含む）。

## 1. 受入基準（brief.md の 5 項目）と受入テスト

| # | 受入基準（brief 原文の要約） | work-item | 担保するテスト（ファイル::関数） |
|---|---|---|---|
| 1a | ゲート 1 の判定（回収率 ≥ 1.05・ベット ≥ 1,000・95%CI 下限 ≥ 0.95）は月予算上限・日次損切りを外した仮想資金での評価で行う | W1 | `tests/test_backtest.py::test_uncapped_strategy_ignores_monthly_cap_and_daily_stop`、`::test_gate1_judged_on_uncapped_strategy`、`::test_gate1_passes_when_only_capped_lacks_bets`、`::test_virtual_bankroll_sets_uncapped_initial_bankroll`、`::test_test_period_requires_virtual_bankroll`、`::test_skip_counts_and_last_bet_date_reported`、`tests/test_cli.py::test_backtest_test_period_requires_virtual_bankroll` |
| 1b | 月 1 万円上限ありのシミュレーションは参考値としてレポートに併記（判定には使わない） | W1 | `tests/test_backtest.py::test_gate1_record_has_reference_capped_metrics`、`tests/test_backtest_report.py::test_report_marks_judged_and_reference_strategies` |
| 1c | `config.py` の `monthly_yen <= 10,000` 強制は残し、バックテスト専用の口にする。判定経路以外で上限外しが誤って使われない | W1・W4 | 既存 `tests/test_config.py`（monthly_yen 10,001 拒否）・`tests/test_betting.py`（BettingRules の上限）が無変更で緑、`tests/test_backtest.py::test_uncapped_path_not_exposed_by_betting_or_config`、`tests/test_today.py::test_race_respects_monthly_cap`・`::test_race_respects_daily_stop_loss` |
| 1d | `gate1_judgment.json` の一度だけ実行の仕組み（排他作成、記録確定まで結果を出さない等）は s10 のまま | W1 | 既存 `tests/test_backtest.py::test_gate1_confirm_required_and_execute_once`・`::test_gate1_record_failure_emits_no_result`・`::test_gate1_writer_failure_keeps_record_and_blocks_rerun`・`::test_gate1_o_excl_race_loss_does_not_call_writer`・`::test_gate1_record_reports_match_default_writer_output`・`::test_gate1_corrupted_record_blocks_before_reading_test_data`・`::test_gate1_rejects_non_default_bootstrap_resamples` が緑（期待値の strategy 名・format だけ W1 の決定に合わせて更新し、一度だけの検査は弱めない） |
| 2 | `today --prepare`：当日の番組表を取得し、直前情報以外の特徴量を計算しておく。取得は既存の取得基盤（間隔・保存先・再開）を使い、新しい取得経路を作らない | W2・W6 | `tests/test_today.py::test_prepare_uses_download_and_parse_for_yesterday_and_today`、`tests/test_download.py::test_pace_edges_keeps_interval_across_runs`、`::test_prepare_writes_prepared_and_base_features`、`::test_prepare_base_features_match_build_day`、`::test_frozen_view_matches_history_view`、`::test_history_view_parity_with_run_features`、`::test_prepare_fails_without_b`・`::test_prepare_fails_without_history`、`tests/test_cli.py::test_today_prepare_dispatch` |
| 3 | `today --race <場> <R>`：直前情報とオッズを 1 回ずつ取得し、段階 1 `model.load_fundamental`・段階 2 α・β（model_sha256 で組を照合）で p*・EV・賭け金を表示。買い目は `betting.decide_bet -> apply_bet -> settle_bet`。条件を満たす艇がなければ「見送り」。締切 5 分前オッズを記録（確定オッズとの差を後で集計できる形） | W4・W6 | `tests/test_today.py::test_race_fetches_each_page_once_with_interval`、`::test_consecutive_races_keep_page_interval`、`::test_race_after_other_page_fetcher_keeps_interval`、`::test_race_computes_pstar_ev_stake_like_backtest`、`::test_race_skip_prints_miokuri_and_logs`、`::test_race_records_t5_odds`、`::test_race_absent_boat_masked`、`::test_race_rejects_mismatched_blend`、`::test_race_*`（§5 W4 の一覧）、`tests/test_cli.py::test_today_race_dispatch_and_validation` |
| 4 | bets_log の永続化：買い目候補・見送り・`placed`・実際の購入額を追記できる（自動投票はしない）。月予算の消化状況（当月の購入累計・残り）が today 側で分かる | W3・W4・W6 | `tests/test_betslog.py::*`（§5 W3 の一覧）、`tests/test_today.py::test_record_*`・`::test_status_shows_month_budget`、`tests/test_cli.py::test_today_record_and_status_dispatch` |
| 5 | 翌日の照合：成績ファイルから結果と払戻を照合し、日次収支と「締切 5 分前オッズ − 確定オッズ」の差を集計できる。返還規則は `backtest.resolve_win_payout_yen` をそのまま使う | W5・W6 | `tests/test_today.py::test_settle_*`（§5 W5 の一覧）、`tests/test_betslog.py::test_summarize_day_odds_diff`、`tests/test_cli.py::test_today_settle_dispatch`、実サンプル E2E `tests/test_today_real.py::test_real_sample_prepare_race_record_settle`（実サンプルが無ければ skip） |

完了の定義：上表のテストと全スイートが緑、ruff 2 本が緑、コード評価が APPROVE。実データでの today の実行（実スモーク）はこのループでは行わない（brief 不変条件。「未実施」と report に明記）。

## 2. 仮決めした解釈（仕様から読めず決めた点と、外れた場合の影響）

1. **ゲート 1 の上限外しは「新しい評価戦略」として backtest.py の中だけに置く。** 既存の `model_blend`（フェーズ 9 の資金管理込み＝月 1 万円上限・日次損切りあり）は意味も名前もそのまま残して「参考（上限あり）」とし、新しく `model_blend_uncapped`（同じ p*・同じ買い目選別 `betting.select_candidate`・同じ賭け金計算 `betting.compute_stake_yen(..., remaining_monthly_yen=None)`・同じ実払戻規則で、月予算上限と日次損切りだけを外す。資金は仮想資金を払戻で増減させる）を足し、ゲート 1 はこれで判定する。`betting.py`・`config.py` は変えない（`BettingRules` の `monthly_yen <= 10,000`、`decide_bet`/`apply_bet` の上限・損切りはそのまま）ので、today など運用側からは上限外しに到達できない。外れた場合（利用者が「model_blend 自体を上限なしにする」意図だった）：戦略名とレポートの並びの変更だけで、計算は同じ。
2. **上限外しの戦略は valid・custom のバックテストでも計算・表示する。** ゲート 1 の判定値の出し方（件数・回収率）を利用者が検証期間で事前に確かめられるようにするため。判定（`gate1`）を作るのは従来どおりテスト期間だけ。brief の「テスト期間の判定経路以外で上限外しが誤って使われない」は「運用（today・設定）に漏れない」と読む。外れた場合：valid で上限なしの数値を出さないよう戦略の計算をテスト期間に限るだけ。
3. **仮想資金の初期額は新しい `--virtual-bankroll`。テスト期間（`--period test`）では必須**（無ければ `--confirm-gate1` 無しと同じく、設定もデータも読まずに終了 2。`run_backtest` を直接呼んでも `ValueError`）。valid・custom では省略可で、省略時は `--bankroll` と同じ（それも省略なら実効月予算 10,000 円）。上限ありの参考（`model_blend`）は現実の資金（`--bankroll`）のまま比べられるように分けた。仮想資金は払戻で増減させる（複利）。初期額が小さいと 1 点上限（資金の 2%）が 100 円を割って見送りが増え、連敗で件数が止まりうる（判定に資金の仕組みの偏りが入る）ので、**一度きりの実行で既定値が黙って使われないよう必須にし、値は利用者がゲート 1 の前に検証期間の結果を見て決める → state.md 要判断に記載。** 件数が止まったことを見えるようにするため、買い目選別を通す戦略（`model_blend_uncapped`・`model_blend`・`market_q`）に見送り理由ごとの件数 `skip_counts`（`betting.SKIP_*` の値 → 件数）と最後に賭けた日 `last_bet_date` を持たせ、レポート（HTML・`summary.csv`）とゲート 1 記録に出す。
4. **ゲート 1 記録の形式を `boatev.gate1/2` に上げる。** `judgment.strategy`（`model_blend_uncapped`）、`budget_limits`（月予算上限・日次損切りとも false）、`metrics`（判定した上限なし戦略の指標）、`reference_capped`（`model_blend` の同じ指標、判定に使わない）、`config.virtual_bankroll_yen` を持つ。既存の記録の有無による拒否（形式を問わない）は変えない。
5. **当日の運用データは `data/today/` にまとめる（取り直せない記録なのでバックアップ対象を 1 か所に）。**
   - 朝の準備：`data/today/prepared/<YYYYMMDD>/prepared.json`（凍結した履歴の値、JSON。pickle 不使用）と `features_base.parquet`（直前情報なしで作った特徴量、`features.SCHEMAS["features"]`）
   - 締切前に取ったページ：`data/today/pages/{beforeinfo,odds}/<YYYYMMDD>/<jcd>_<rno 2 桁>_<HHMMSS>.html`。長期取得の保存先 `data/raw/pages/{odds,beforeinfo}/`（`pages.page_path`）には置かない：置くと `boatev odds` が「保存済み」として確定オッズのページを取らなくなり、`pageparse` は締切時オッズでないページをその日のエラーにするため
   - bets_log：`data/today/bets_log/<YYYYMMDD>.parquet`（1 日 1 ファイル、1 行 = 1 レースの判定）
   - 締切前オッズ：`data/today/odds_t5/<YYYYMMDD>.parquet`（`pageparse.SCHEMAS["odds_win"]` と同じ列、`snapshot="T-5"`）。spec「データ仕様」の odds_win（snapshot は final または T-5）を別ファイルにしたのは、`pageparse` が `data/processed/odds_win/<日>.parquet` を日単位で上書きして T-5 の行を消すため
   - bets_log 書き込みの排他：`data/today/.locks/bets_log.lock`（`betslog.log_lock`。OS ファイルロックは `fetch` の既存の `_try_lock`・`_unlock` をそのまま呼ぶ。`fetch.py` 自体は変えない＝§3 の「実行中の長期取得が次に読み込むモジュール」）
   外れた場合：パスの定数を変えるだけ。
6. **朝の準備（`--prepare`）は既存の `download.run_download(cfg, 当日−1, 当日, pace_edges=True)` と `parse.run_parse(cfg, 当日−1, 当日)` を呼ぶ**（LZH 2 秒間隔・lzh ロック・取得済みの扱い・当日と前日の取り直し・Ctrl-C は既存のまま）。`pace_edges` は `run_download` に足すキーワード（既定 False＝従来の挙動のまま）で、True のときは lzh ロックを取った直後に `lzh_interval_sec` 待ってから最初の要求を出し、最後の要求の後も `lzh_interval_sec` 待ってからロックを放す。RateLimiter はプロセス内だけなので、これで「別の起動（長期の download、直前の today --settle など）の最後の要求」と「この起動の最初の要求」、「この起動の最後の要求」と「次の起動の最初の要求」の間も 2 秒以上になる（ロックの保持者は必ず 1 つなので、両端で待てば起動をまたいでも間隔が保たれる）。待ちは注入された `sleep` を使う。前日分も取るのは前日の成績 K を履歴に入れるため。K(当日) は 404 で「未公開」（エラーでない）。B(当日) が無い（未公開）なら終了 1。履歴は `features` の窓の規則（当日−365〜当日−1 の parse 済み K）で作る。前日の K がまだ無いときは警告して前々日までで作る（学習時の「前日まで」より 1 日短くなりうる。影響は 1 日分の履歴）。
7. **「直前情報以外の特徴量」を朝に計算しておく形：** 履歴・場の特性は朝に `History` から凍結し（出走表の全選手 (racer_id, boat) の `RacerStats`、当日の全場 × 1〜6 号艇 × 風向 10 値（9 方位＋None）の `VenueStats`）、`prepared.json` に保存する。締切前（`--race`）はそれを `HistoryView` と同じ `asof`・`racer()`・`venue()` を持つ凍結ビューとして読み、**`features.build_day` をそのまま**（直前情報ページの行を before_rows に渡して）呼ぶ。学習時と同じ関数で特徴量を作るので、相対値・気象の選び方（page → k_prev → k_self）・場×風向の 1 着率が学習と食い違わない。`features_base.parquet` は直前情報なし（before_rows=[]）で同じ関数を呼んだ結果で、確認用（`--race` は使わない）。
8. **締切前のページの扱い：** `--race` は直前情報 → オッズの順に 1 回ずつ取る（オッズを判断の直前に）。取得は既存の `fetch.Fetcher.get_page`（role=exec 以外は例外、同じ Fetcher の中は RateLimiter で 3 秒間隔）・`pages.page_url`・`pages.looks_like_page`・`pages.save_atomic`・`fetch.fetch_lock(data_dir, "page")` を使う（長期の `odds`/`beforeinfo` と同時には走らない＝並列化しない）。**起動をまたぐ間隔：** page ロックを取った直後に `page_interval_sec` 待ってから最初の要求を出し、最後の要求の応答の後も `page_interval_sec` 待ってからロックを放す（結果の表示と記録はその待ちの前に済ませる）。前の保持者（長期の `odds`・`beforeinfo`・`precheck`、別の `today --race`）の最後の要求はロックを放す前に始まっているので、取った直後に待てば間隔が保たれ、放す前に待てば次の保持者（待たずに始める長期の取得を含む）との間隔も保たれる。待ちは注入された `sleep`（既定 `time.sleep`）と `clock` で行い、テストで偽の時計を共有して確かめる。1 回の `--race` は待ちを含めて約 9 秒＋応答時間。パースは既存の `parse_pages.parse_beforeinfo_page`・`parse_odds_page`。オッズのページが「締切時オッズ」（final）なら締切後として終了 1（記録しない）。HTTP 200 以外・title 違い・パースエラーは終了 1（記録しない。時間があれば再実行できる）。
9. **締切時刻の扱い：** 時刻は日本時間（`pageparse.JST`）。`now >= close_time` なら取得せずに終了 1。`now < close_time − 10 分` は「展示前の可能性」と警告して続ける。close_time が null のレースは警告して続ける。
10. **bets_log の 1 行 = 1 レースの判定（買い・見送りとも）。** spec の bets_log の列名を使う（`p_model`・`p_final`（= p*）・`odds_at_bet`・`ev`・`stake`（システムの推奨額）・`placed`・`finish`・`payout_yen`（推奨額での払戻））。足す列：`date`・`jcd`・`rno`・`close_time`・`decided_at`・`decision`（`bet`/`skip`）・`skip_reason`（betting の SKIP_* の値）・`boat`（見送りは null）・`q_market`・`kelly_f`・`placed_stake_yen`（実購入額）・`placed_at`・`status`・`race_canceled`・`win_payout_per100`（その艇の単勝払戻、無ければ null）・`result`（`hit`/`lose`/`refund`）・`placed_payout_yen`（実購入額での払戻）・`final_odds`・`settled_at`・`unsettled_reason`（精算できなかった理由、精算済みは null）・`model_sha256`・`temperature`・`alpha`・`beta`・判定時の資金 `bankroll_yen` と判定時の買い目ルール `rules_json`（`dataclasses.asdict(BettingRules)` の JSON 文字列。設定が後で変わっても、その行がどのルールで出たか分かる）。同じレースで `--race` をやり直したときは、`placed=True` の行があれば拒否（終了 1、行は残す）、それ以外は前の判定と T-5 オッズを置き換える。
11. **予算の状態は bets_log の当月の行から作る（過去の行は検証し直さない）。** `betslog.budget_state(rows, rules, today, *, exclude_race_id=None)` は、当月（today と同じ年月）の行を (date, decided_at) の順に、`betting.advance_date`（日替わりで当日の損益と停止を戻す）→ 月の推奨累計に `stake` を足す（`dataclasses.replace`。過去の行は判定したときのルールで `decide_bet`・`apply_bet` を通っているので、今のルールで `apply_bet` に再び通さない）→ 買いの行は `betting.settle_bet`（精算済みなら `payout_yen`、未精算なら 0 ＝損失とみなす）と進め、最後に today へ `advance_date` する。今の判定には `decide_bet`、記録の前に `apply_bet` を今のルールで通す（上限・単位・停止の検査は判定時だけ掛ける）。**設定（`bet_cap_yen`・`monthly_yen` など）を途中で変えても today は止まらない。**
   - **資金（`bankroll_yen`）は月ごとに実効月予算から始める**（`BudgetState(bankroll_yen=rules.effective_monthly_yen)` から当月の行を進める）。spec「賭け金：月1万円を上限」の運用では毎月 1 万円を用意すると読み、前月までの損益は持ち越さない（通算で 5,000 円以上負けても翌月は 1 点上限 200 円に戻る）。backtest の `model_blend`（資金を期間通しで持ち越す）とは違うので、ROADMAP と report に書き、**要判断に記載**（持ち越す形に変えるなら `budget_state` の初期資金だけを変える）。
   - 未精算を損失とみなすのは、当日の結果はシステムが翌日まで知らないので、日次損切り（当日の損失が月予算の 10% に達したら停止）を安全側に効かせるため（当日の推奨額の合計が 1,000 円に達すると止まる。精算済みの払戻は損益に入る）。**ペーパートレードでの日次損切りの効き方（安全側に倒した分だけバックテストより件数が減りうる）は要判断に記載。**
   - 実購入の安全柵：当月の実購入累計（`placed=True` の `placed_stake_yen` の和）が当月の推奨累計を超えていれば、判定前に `monthly_spent_yen` を実購入累計に置き換える（推奨より多く買っても月 1 万円の枠を超えて買い目を出さない）。
   - 前月以前の行は状態に効かない（月替わりで月の累計・当日の損益・資金が戻るため）。未精算の前月の行は `--status` で件数を出す。
12. **`--record <場> <R> <購入額>`（既定は当日、`--date` で過去日）** は `placed`（購入額 > 0 なら True、0 なら False）・`placed_stake_yen`・`placed_at` を書く。購入額は 0 以上の `unit_yen` の倍数（違えば終了 2）。見送りの行に 0 より大きい額は拒否（終了 1）。推奨額より多い、または当月の実購入累計が実効月予算を超える場合は警告を出して記録する（すでに買った事実なので記録は残す。終了 0）。精算済みの行なら `placed_payout_yen` を `resolve_win_payout_yen` で計算し直す。
13. **`--status`** は当月の推奨（仮想）累計・実購入累計・残り（`betting.remaining_monthly_yen` に 11 の安全柵を入れた値）・当日の判定一覧・当日の損益（未精算は損失扱い）と損切り停止の有無を表示する（書き込まない）。`--race` と `--record` の最後にも同じ予算の行を出す。
14. **`--settle`（既定は前日、`--date` で指定。当日以降は終了 2）** は `download.run_download(cfg, D, D)` と `parse.run_parse(cfg, D, D)` で成績 K を取り込み（既存の取得基盤）、`results`・`races`・`payouts` を `parse.read_processed` で読む。買いの行ごとに `backtest.resolve_win_payout_yen`（推奨額と実購入額の 2 回、`race_canceled=races.canceled is True`、`boat_status=results.status`、単勝払戻は payouts の win）で払戻を出す。K にそのレースの結果が無い（中止でもない）行と、結果はあるが 1 着の艇が 1 つも無い（不成立など、中止でもない。backtest は `train.label_rows` の `no_winner` として評価から外している形）行は、未精算のまま `unsettled_reason`（`no_results`・`no_winner`）を書いて残し終了 1（再実行で精算できる。不成立の返還の表記は実データで未確認なので推測で精算しない）。確定オッズは `data/processed/odds_win/<D>.parquet` の `snapshot="final"` があれば使う（長期の `boatev odds` → `boatev pageparse` の出力。settle はページを取りに行かない）。無ければ `final_odds` を null にして、取るためのコマンドを表示する（終了 0）。集計：日次の買い件数・見送り件数・推奨額ベースと実購入ベースそれぞれの賭け金・払戻・収支・回収率・的中・返還、買い目の艇の「T-5 − 確定」の平均と中央値・変化率（確定 ÷ T-5 − 1）の中央値・確定オッズで計算し直した EV（p_final × 確定オッズ）が 1.0 以上を保つ割合、全艇（odds_t5 × 確定）の変化率の中央値。`--settle` は何度でもやり直せる。
15. **CLI：`boatev today` は `--prepare` / `--race JCD R` / `--record JCD R YEN` / `--status` / `--settle` のどれか 1 つ（排他、必須）。** `--date YYYY-MM-DD` は `--record`・`--settle` だけ。`--prepare`・`--race` の日付は常に当日（過去日で動かす口を作らない）。JCD は 1〜24（`1` も `01` も可）、R は 1〜12。終了コード：0 成功（買い・見送りとも）/ 1 エラー（データ不足・モデル無し・締切後・取得失敗・ロック中・未精算あり）/ 2 使い方・設定・role（`--race` を role≠exec で）/ 130 Ctrl-C。

## 3. 制約（縛られる既存の決定・規約）

- CLAUDE.md：取得は並列化しない（`fetch_lock`）、LZH 2 秒・ページ 3 秒以上（`Fetcher` の RateLimiter）、テストはネットワークに出ない（HTTP はモック）、開発PCからページを取らない（`Fetcher.get_page` の role 検査、`--race` は role≠exec で取得前に終了 2）、pickle 不使用（JSON と Parquet）、パスは pathlib、自動投票・投票サイトへのアクセスを実装しない、月 1 万円を超える買い目を出さない
- s09：`betting.decide_bet -> apply_bet -> settle_bet` を共通で使う。`MONTHLY_BUDGET_HARD_CAP_YEN`・`config.MONTHLY_YEN_MAX` の二重強制を変えない
- s10：ゲート 1 の一度だけ実行（`--confirm-gate1` 必須、記録の有無で拒否、`O_CREAT|O_EXCL`、記録確定までレポート・判定・指標を出さない、確定後は消さない、テスト期間のブートストラップ 10,000 回固定、テスト期間と重なる `--from/--to` の拒否）を壊さない
- s05：特徴量は `features.build_day` で作る（時点ルール）。`FEATURES_VERSION`・`PARSE_VERSION`・`PAGEPARSE_VERSION` は変えない（出力を変えない）
- s04：`pageparse` の保存先・走査対象（`data/raw/pages/{odds,beforeinfo}/<日>/`）に today のページを混ぜない
- s06/s08：推論は `fm = model.load_fundamental(models_dir)`、`bm = blend.load_blend(models_dir, fundamental=fm, verify_fundamental=True)`、`p = fm.win_probs(table, mask)`、`q = blend.market_probs(odds, groups, mask)`、`p* = bm.predict_probs(p, q, groups, mask)`
- テスト期間（2025-07-01〜2026-06-30）の実データを読まない。合成フィクスチャ `tests/fixtures/parse/B260115.TXT` 等は架空のデータ（架空杯）で実データではない。実サンプル（`tests/fixtures/real/`、git 管理外）は 2023-12-09・2026-11-09・2026-12-02〜08 だけでテスト期間外
- pytest は basetemp 回避策コマンド（state.md）。昇格した端末で走らせない
- **実行中の長期取得が次に読み込むモジュールを変えない：** タスクスケジューラ `BoatEvFetchLong` はこのリポジトリの venv で `boatev odds --from 2024-07-01 --to 2026-12-08` を実行中（2026-12-12 開始）。次の段 `boatev beforeinfo` は新しいプロセスで `boatev/__init__.py`・`cli.py`・`config.py`・`fetch.py`・`pages.py`・`pagefetch.py`・`schedule.py`・`lzh.py` を読み込む。このうち `cli.py` 以外はこのフェーズで変えない（`cli.py` は today の入口に必要。変更はテストで緑にした状態で入れる）。`download.py`・`parse.py`・`pageparse.py`・`features.py`・`backtest*.py` は beforeinfo の段では読み込まれない

## 4. スキーマ変更（新規のみ、既存データの移行なし）

- 新規：`data/today/bets_log/<日>.parquet`（§2-10 の列。スキーマは `boatev.betslog.SCHEMAS["bets_log"]`）、`data/today/odds_t5/<日>.parquet`（`pageparse.SCHEMAS["odds_win"]` と同じ列）、`data/today/prepared/<日>/prepared.json`（`format: "boatev.today_prepared/1"`）・`features_base.parquet`
- 変更：`reports/gate1_judgment.json` の形式 `boatev.gate1/1` → `/2`（新しく書く記録だけ。既存の記録は読まずに有無だけで拒否するので後方互換の問題は無い。実データの記録はまだ存在しない＝ゲート 1 未実行）
- 書き込みはすべて同じディレクトリの一時ファイル → `os.replace`（途中で落ちても前の版が残る）。ロールバック：新規ファイルは消せば元どおり（ただし bets_log は取り直せない記録なので消さないよう ROADMAP に書く）
- `data/processed/` の既存テーブル・`data/raw/` の既存の置き場は変えない

## 5. work-item

全 work-item 共通：lint 2 本と全スイートが緑で返す。テストはネットワークに出ない（`requests` のセッションはモック、`download.run_download`・`parse.run_parse` は必要に応じて monkeypatch か fake extract）。時刻・日付は関数の引数（`now`・`today`）か `boatev.today._now()` の monkeypatch で固定する。

### W1 ゲート 1 判定の月予算上限外し（受入基準 1a〜1d）

- 変更：`boatev/backtest.py`、`boatev/backtest_report.py`、`boatev/cli.py`（`backtest` に `--virtual-bankroll` を足すだけ）、`docs/spec.md`（「検証」にゲート 1 の判定方法の決定を 1〜2 文追記、「決めること」の 1 点の上限額を `[x]`＝1,000 円・2026-12-10 決定に更新）、テスト `tests/test_backtest.py`・`tests/test_backtest_report.py`・`tests/test_cli.py`
- 内容：
  - 定数 `STRATEGY_MODEL_BLEND_UNCAPPED = "model_blend_uncapped"`、`STRATEGY_GATE1 = STRATEGY_MODEL_BLEND_UNCAPPED`。`STRATEGY_ORDER = (model_blend_uncapped, model_blend, flat_all, boat1, market_q)`（判定する戦略を先頭＝レポートの明細プレビューの対象）
  - `_simulate_uncapped_strategy(...)`（非公開）：レースを時系列順に、`betting.select_candidate(boats, p_star, odds, rules)` → `betting.compute_stake_yen(p*, o, bankroll, rules)`（`remaining_monthly_yen` を渡さない）→ 100 円未満なら見送り → `resolve_win_payout_yen` → 仮想資金 `max(0, bankroll + 払戻 − 賭け金)`。`BetRecord.bankroll_after_yen` を入れる。月予算・日次損切りは見ない
  - `_STRATEGY_META` に上限なしの説明（「月予算上限・日次損切りなしの仮想資金、ゲート 1 判定用」）。最大 DD は資金ベース（率あり）。レポートの「資金管理」欄で上限なしと分かる表示にする（上限ありの `model_blend` は「参考：月 1 万円上限・日次損切りあり」）
  - `simulate_backtest(..., virtual_bankroll_yen=None)`・`run_backtest(..., virtual_bankroll_yen=None)`：上限なし戦略の初期資金（None は `initial_bankroll_yen` と同じ）。`BacktestResult` に `virtual_bankroll_yen` を足す
  - `Gate1Result` に `strategy: str` を足し、`evaluate_gate1` は渡された戦略の名前を入れる。`simulate_backtest` は `strategies[STRATEGY_GATE1]` で判定する
  - `_build_gate1_payload`：形式 `boatev.gate1/2`、`judgment.strategy`、`budget_limits: {"monthly_cap": false, "daily_stop_loss": false}`、`metrics`＝判定戦略、`reference_capped`＝`model_blend` の同じ指標、`config.virtual_bankroll_yen`、`note` に「判定は上限なし、上限ありは参考」を足す
  - `_print_summary`：判定用（上限なし）と参考（上限あり）の 2 行を出す
  - `backtest_report`：ゲート 1 節に判定対象の戦略名と「月 1 万円上限ありの `model_blend` は参考（判定に使わない）」と参考の指標を表示。`summary.csv` の `gate1_verdict`・`gate1_passed` は判定した戦略の行に付ける（従来は `model_blend` の行）。出所の欄に `virtual_bankroll_yen`
  - CLI：`boatev backtest --virtual-bankroll INT`（0 以上の整数。help に「上限なし戦略（ゲート 1 判定用）の初期の仮想資金。--period test では必須。それ以外で省略時は --bankroll と同じ」）。`--period test` で無ければ設定も読まずに終了 2（`--confirm-gate1` の検査と同じ位置）
  - `StrategyResult` に `skip_counts: Mapping[str, int]`（既定は空）と `last_bet_date: dt.date | None` を足す。`_simulate_budget_strategy`・`_simulate_uncapped_strategy` は見送りの理由を数える（上限なしは `no_valid_runners`・`no_qualifying_candidate`・`below_min_unit`）。HTML の戦略の表・`summary.csv`（`skip_*` の列と `last_bet_date`）・ゲート 1 記録の `metrics` と `reference_capped` に出す
- 既存テストの更新（仕様決定による期待値の変更だけ。一度だけ実行の検査は弱めない）：`STRATEGY_ORDER` の値、戦略数 4 → 5 の集計（`test_backtest_report.py` の行数 4 → 5、オッズ帯の行数 24 → 30 など）、ゲート 1 記録の `format`・`metrics` の出どころ（`model_blend` → `model_blend_uncapped`）。どのテストのどの行を変えたかを報告に列挙する
- 新規テスト（`tests/test_backtest.py`）：
  - `test_uncapped_strategy_ignores_monthly_cap_and_daily_stop`：1 か月に 100 円以上の買い目が 200 件ある合成 `RaceData` で、`model_blend` は月 10,000 円で止まり（件数 ≤ 100）、`model_blend_uncapped` は全件買う。日次損切りに当たる連敗日でも上限なしは買い続ける
  - `test_gate1_judged_on_uncapped_strategy`：`simulate_backtest(..., include_gate1=True)` の `gate1.strategy == "model_blend_uncapped"` で `actuals` が上限なし戦略の値と一致
  - `test_gate1_passes_when_only_capped_lacks_bets`：上限ありは 1,000 件未満・上限なしは 1,000 件以上かつ回収率・CI 下限を満たす合成データで PASS
  - `test_virtual_bankroll_sets_uncapped_initial_bankroll`：`virtual_bankroll_yen=100_000` で上限なしの賭け金が 1 点上限 1,000 円まで上がり、上限ありの賭け金は `initial_bankroll_yen` のまま
  - `test_gate1_record_has_reference_capped_metrics`：テスト期間の合成パイプライン（既存 `synth_pipeline_base`）で記録の `format == "boatev.gate1/2"`、`judgment.strategy`、`budget_limits`、`metrics`＝上限なし、`reference_capped`＝上限ありの指標、`config.virtual_bankroll_yen`
  - `test_test_period_requires_virtual_bankroll`：`run_backtest(period_name="test", confirm_gate1=True, virtual_bankroll_yen=None)` は `ValueError` で、記録もモデルも読まない
  - `test_skip_counts_and_last_bet_date_reported`：資金が 100 円未満の賭けしかできなくなる合成データで、上限なしの `skip_counts["below_min_unit"]` が増え `last_bet_date` が途中の日になる。`summary.csv` とゲート 1 記録に出る
  - `tests/test_cli.py::test_backtest_test_period_requires_virtual_bankroll`：`--period test --confirm-gate1` だけでは終了 2（設定を読まない）
  - `test_uncapped_path_not_exposed_by_betting_or_config`：`BettingRules(monthly_yen=10_001)` が ValueError、`load_config` が `budget.monthly_yen: 10001` を拒否、`betting` に上限外しの引数・関数が無い（`decide_bet`・`apply_bet` のシグネチャが s09 のまま）
  - `tests/test_backtest_report.py::test_report_marks_judged_and_reference_strategies`：HTML のゲート 1 節に判定戦略名と「参考」の文言、`summary.csv` の `gate1_verdict` が `model_blend_uncapped` の行だけに付く
  - `tests/test_cli.py::test_backtest_virtual_bankroll_option`：`--virtual-bankroll` が `run_backtest` に渡る、負数は終了 2
- 壊しうる既存挙動：レポートの戦略の並び・行数、`gate1_judgment.json` の中身、`_print_summary` の出力。`model_blend`（上限あり）の計算そのものは変えない

### W2 共通部品と `today --prepare`（受入基準 2）

- 変更：`boatev/features.py`（公開関数を足すだけ。既存関数の挙動・出力は変えない）、`boatev/pageparse.py`（直前情報ページ → before_info の行の変換を公開関数 `beforeinfo_rows(bp, ...)` に切り出し、`_parse_page` はそれを呼ぶ。出力は不変）、`boatev/download.py`（`run_download` にキーワード `pace_edges: bool = False` を足すだけ。§2-6）、`boatev/today.py`（新規本体）、テスト `tests/test_today.py`（新規）・既存 `tests/test_download.py`・`tests/test_pageparse.py`・`tests/test_features.py` に回帰テストを足す。`fetch.py` は変えない（§3）
- 内容：
  - `features.history_view(data_dir, date) -> tuple[HistoryView, list[dt.date]]`：`_KDays(data_dir, before=date)` の窓の日を `History(days=HISTORY_DAYS)` に古い順に足して `snapshot(date)` を返す（窓の日の読めない・片方だけは `FeatureError`）。`features.day_inputs(data_dir, date) -> tuple[list[dict], list[dict]]`：その日の entries（全列）と races（`_RACES_DAY_COLUMNS`）の行（ファイルが無ければ `FileNotFoundError`）
  - `today.FrozenHistoryView`：`asof`・`racer(racer_id, boat)`・`venue(jcd, boat, wind_dir)` を持ち、凍結した値を返す（登録の無いキーは `TodayError`「prepare をやり直す」）。`to_json()`／`from_json()`（`allow_nan=False`、UTF-8 LF）
  - `today.run_prepare(cfg, *, now=None, session=None, clock=None, sleep=None) -> int`：(1) `download.run_download(cfg, D−1, D, today=D, pace_edges=True, ...)`（130・2 はそのまま返す、1 は警告して続ける）(2) B(D) の TXT が無ければ終了 1 (3) `parse.run_parse(cfg, D−1, D)`（130 はそのまま、その他の非 0 は当日の entries が読めなければ終了 1）(4) `features.history_view(data_dir, D)`（窓の K が 0 日なら終了 1、前日の K が無ければ警告）(5) 凍結ビューを作る (6) `features.build_day(D, entries, races, [], frozen)` を `features_base.parquet` に書く (7) `prepared.json` を書く（`format`・`date`・`created_at`・`features_version`・`history`（日数・最初と最後の日）・`racers`・`venues`）(8) 場数・レース数・締切の範囲・履歴の窓・次の手順を表示。書き込みは一時ファイル → `os.replace`
  - `today.load_prepared(cfg, date) -> FrozenHistoryView`：無い・壊れた・形式違い・日付違いは `TodayError`
- テスト（`tests/test_today.py`）：
  - `test_prepare_uses_download_and_parse_for_yesterday_and_today`：`run_download`・`run_parse` が (D−1, D) で 1 回ずつ呼ばれる。ページ取得（`Fetcher.get_page`）は呼ばれない
  - `test_prepare_writes_prepared_and_base_features`：合成 B（`tests/fixtures/parse/B260115.TXT` を当日の B として置く）と合成の過去 K（parse 済みの results・races を数日分）で、`prepared.json` に全出走選手の racer と全場 × 6 艇 × 風向 10 値の venue があり、`features_base.parquet` の行数 = entries の行数
  - `test_prepare_base_features_match_build_day`：`features_base.parquet` の行 = `build_day(D, entries, races, [], history_view(D))` の行
  - `test_frozen_view_matches_history_view`：凍結ビューと元の `HistoryView` の `racer`・`venue` が全キーで一致し、page の気象（複数の風向）と展示を入れた before_rows で `build_day` の出力も一致
  - `test_history_view_parity_with_run_features`：before_info のある合成の日 D について、`run_features` が書いた D の features と `build_day(D, *day_inputs(D), before_info(D), history_view(D)[0])` が一致（当日の経路と学習の経路が同じ特徴量を作る）
  - `test_prepare_fails_without_b`（B が無い／未公開 → 終了 1、prepared を書かない）、`test_prepare_fails_without_history`（窓の K が 0 日 → 終了 1）、`test_prepare_propagates_download_exit`（2・130）
  - `test_load_prepared_rejects_bad_json`（壊れた JSON・形式違い・日付違い・NaN）
  - `tests/test_download.py::test_pace_edges_keeps_interval_across_runs`：偽の時計と sleep を共有して `run_download(..., pace_edges=True)` を 2 回続けて呼び、全要求の開始時刻の差が 2.0 秒以上（`pace_edges=False` の既存テストは無変更で緑）
  - 回帰：`tests/test_pageparse.py::test_beforeinfo_rows_matches_pageparse_output`
- 壊しうる既存挙動：`download.run_download`（既定 `pace_edges=False` で従来どおり）、`pageparse._parse_page`。どちらも既存テストが無変更で緑であること

### W3 bets_log の永続化と予算の状態・`--record`・`--status`（受入基準 4）

- 変更：`boatev/betslog.py`（新規。保存・読み出し・再生・集計の純粋部分）、`boatev/today.py`（`run_record`・`run_status`）、テスト `tests/test_betslog.py`（新規）・`tests/test_today.py`
- 内容：
  - `SCHEMAS = {"bets_log": ..., "odds_t5": pageparse.SCHEMAS["odds_win"]}`、`read_day(data_dir, table, date)`・`read_all(data_dir, table)`・`write_day(data_dir, table, date, rows)`（スキーマで検証、(race_id) または (race_id, boat) の重複は `BetsLogError`、一時ファイル → `os.replace`）、`log_lock(data_dir)`（`data/today/.locks/bets_log.lock`、`fetch._try_lock`・`_unlock` を呼ぶ。取れなければ `BetsLogError`）
  - `upsert_decision(rows, new_row)`：同じ race_id の行を置き換える。既存行が `placed=True` なら `BetsLogError`
  - `budget_state(rows, rules, today, *, exclude_race_id=None) -> BudgetState`：§2-11（当月の行だけ、月初の資金は実効月予算、`advance_date` → 推奨累計の加算 → `settle_bet`（未精算は払戻 0）、最後に today へ `advance_date`、実購入累計の安全柵。過去の行を今のルールで検証し直さない）
  - `month_status(rows, rules, today)`：当月の推奨累計・実購入累計・未記録件数・残り・当日の損益・損切り停止の有無
  - `today.run_record(cfg, jcd, rno, yen, *, date=None, now=None) -> int`、`today.run_status(cfg, *, now=None) -> int`（§2-12・13）
- テスト（`tests/test_betslog.py`）：
  - `test_write_read_roundtrip_and_schema`、`test_write_rejects_duplicate_keys`、`test_write_is_atomic_on_failure`（`os.replace` 失敗で既存ファイルが残る）
  - `test_upsert_replaces_unplaced_and_rejects_placed`
  - `test_budget_state_matches_sequential_transitions`：同じルールで逐次に `decide_bet`/`apply_bet`/`settle_bet` した状態と一致（同日・同月の日替わり）
  - `test_budget_state_counts_unsettled_as_loss`：未精算の推奨額の合計 1,000 円で `is_daily_stopped` が True、精算で払戻が入れば戻る（別の日として）
  - `test_budget_state_actual_purchase_guard`：実購入累計 > 推奨累計なら `monthly_spent_yen` が実購入累計
  - `test_budget_state_survives_config_change`：月の途中で `bet_cap_yen`・`monthly_yen`・`unit_yen` を下げた設定でも例外にならず、月の推奨累計・当日の損益は記録どおり、次の判定は新しいルールで出る
  - `test_budget_state_resets_bankroll_monthly`：前月までの通算損失 5,100 円の記録があっても、当月の資金は実効月予算から始まり、次の判定が `below_min_unit` にならない
  - `test_budget_state_ignores_previous_month_unsettled`：前月の未精算の行は当月の推奨累計・損益・資金に効かない（`month_status` は未精算の件数を出す）
  - `test_budget_state_equals_sequential_decisions_property`：乱数で作った 1 か月分の判定列（同じルール）を `decide_bet` → 記録 → `budget_state` で作った状態が、逐次に `decide_bet`/`apply_bet`/`settle_bet` した状態と一致（性質テスト、固定シード）
  - `test_month_status_numbers`
- テスト（`tests/test_today.py`）：`test_record_sets_placed_and_amount`、`test_record_zero_means_not_placed`、`test_record_rejects_unknown_race`（終了 1）、`test_record_rejects_stake_on_skip`（終了 1）、`test_record_rejects_bad_amount`（負・単位の倍数でない → 終了 2）、`test_record_warns_over_recommended_and_monthly_cap`、`test_record_recomputes_payout_when_settled`、`test_status_shows_month_budget`（当月の推奨・実購入・残り・当日の損益が表示に出る）、`test_status_without_log`
- 壊しうる既存挙動：なし（新規）

### W4 `today --race`（受入基準 3、1c の運用側）

- 変更：`boatev/today.py`（`run_race`）、テスト `tests/test_today.py`
- 内容（§2-7〜11）：role 検査（exec 以外は取得前に終了 2）→ モデル読み込み（`load_fundamental`・`load_blend(verify_fundamental=True)`、失敗は取得前に終了 1）→ `load_prepared(D)`（無ければ終了 1）→ 当日の races・entries にそのレース（無ければ終了 1）・締切の検査 → `fetch_lock(data_dir, "page")`（取れなければ終了 1）→ `Fetcher.from_config` 1 つで直前情報 → オッズを 1 回ずつ取得・検査・保存・パース → `pageparse.beforeinfo_rows` → `features.build_day(D, そのレースの entries, 当日の races, before_rows, 凍結ビュー)` → mask（オッズのある艇＝欠場でない艇）→ p・q・p* → `log_lock` の中で `betslog.budget_state(..., exclude_race_id=当レース)` → `betting.decide_bet(boats, p*, odds, rules=..., state=..., race_date=D, mask=...)` → `betting.apply_bet` → bets_log・odds_t5 に書く → 艇ごとの表（艇・選手名・p・q・p*・オッズ・EV・欠場）と「買い：N 号艇 X 円（EV・p*・オッズ）」または「見送り（理由）」、予算の行、「投票したら boatev today --record <場> <R> <購入額>」を表示
- テスト（`tests/test_today.py`。モデルは `tests/test_backtest.py::save_synth_models` と同じ作り方の小さい合成モデル。共通の作り方は `tests/today_helpers.py` に置いてよい）：
  - `test_race_fetches_each_page_once_with_interval`：リクエストは直前情報 → オッズの 2 回、URL は `pages.page_url`、偽の時計で開始時刻の差 ≥ 3.0 秒、ロックを取ってから最初の要求まで ≥ 3.0 秒、最後の応答からロックを放すまで ≥ 3.0 秒
  - `test_consecutive_races_keep_page_interval`：偽の時計と sleep を共有して `run_race(01, 5)` の直後に `run_race(12, 3)` を呼び、4 件の要求の開始時刻の差がすべて 3.0 秒以上
  - `test_race_after_other_page_fetcher_keeps_interval`：同じ偽の時計で `pagefetch.run_pagefetch`（長期の取得の代わり、1 件）→ 直後に `run_race` を呼び、要求の開始時刻の差が 3.0 秒以上（逆順も）
  - `test_race_saves_pages_outside_longterm_store`：ページは `data/today/pages/...` にあり、`pages.page_path(...)`（長期の保存先）には無い
  - `test_race_computes_pstar_ev_stake_like_backtest`：表示と bets_log の p_model・p_final・ev・stake が、同じ特徴量表で `fm.win_probs`・`blend.market_probs`・`bm.predict_probs`・`betting.decide_bet`（再生した状態）を直接呼んだ値と一致
  - `test_race_skip_prints_miokuri_and_logs`：条件を満たす艇が無い → 「見送り」と理由を表示、bets_log に `decision="skip"`・`skip_reason`・`stake=0`、終了 0
  - `test_race_records_t5_odds`：odds_t5 に欠場以外の艇の行、`snapshot="T-5"`、`fetched_at` が取得時刻（JST）
  - `test_race_absent_boat_masked`：欠場艇は p・q・p* が NaN、買い目にならない、odds_t5 に行が無い
  - `test_race_respects_monthly_cap`：当月の bets_log の推奨累計が 10,000 円 → `monthly_budget_exhausted` で見送り（上限外しが運用に漏れていない）
  - `test_race_respects_daily_stop_loss`：当日の未精算の推奨累計 1,000 円 → `daily_stop_loss` で見送り
  - `test_race_rejects_non_exec_role`（終了 2、リクエスト 0）、`test_race_requires_models`・`test_race_rejects_mismatched_blend`（終了 1、リクエスト 0）、`test_race_requires_prepare`（終了 1、リクエスト 0）、`test_race_unknown_race`（終了 1）、`test_race_after_close_time`（終了 1、リクエスト 0）、`test_race_warns_before_exhibition_window`、`test_race_lock_busy`（終了 1、リクエスト 0）
  - `test_race_final_odds_page_is_rejected`（締切時オッズ → 終了 1、bets_log に行なし）、`test_race_http_or_title_error`・`test_race_parse_error`（終了 1、bets_log に行なし）
  - `test_race_rerun_replaces_unplaced_and_keeps_placed`
  - `test_race_uses_page_weather_and_exhibition_in_features`：特徴量の行の exhibition_time・wind_dir・weather_src が直前情報ページ由来
- 壊しうる既存挙動：なし（新規）。`fetch_lock(data_dir, "page")` を取るので長期の `odds`/`beforeinfo` と同時には走らない（意図どおり）

### W5 `today --settle`（受入基準 5）

- 変更：`boatev/today.py`（`run_settle`。`download.run_download(cfg, D, D, pace_edges=True)`）、`boatev/betslog.py`（精算と集計の純粋関数 `settle_rows`・`summarize_day`）、テスト `tests/test_today.py`・`tests/test_betslog.py`
- 内容：§2-14
- テスト：
  - `tests/test_betslog.py::test_settle_rows_uses_resolve_win_payout`：的中・外れ・同着（両艇に払戻）・欠場 K / F / L は返還・S は外れ・中止は返還が、推奨額と実購入額の両方で `backtest.resolve_win_payout_yen` の値と一致
  - `tests/test_betslog.py::test_summarize_day_odds_diff`：手計算した平均・中央値・変化率の中央値・EV ≥ 1.0 を保つ割合・全艇の変化率の中央値と一致。確定オッズの無い行は数から除き件数を出す
  - `tests/test_today.py::test_settle_downloads_and_parses_target_day`（`run_download`・`run_parse` が (D, D)）、`test_settle_updates_log_and_prints_summary`、`test_settle_missing_results_keeps_unsettled_exit_1_then_rerun`、`test_settle_no_winner_keeps_unsettled`（結果はあるが 1 着が無い → `unsettled_reason="no_winner"`・終了 1）、`test_settle_without_final_odds_prints_commands`（終了 0、final_odds null）、`test_settle_rejects_today_or_future`（終了 2）、`test_settle_does_not_touch_other_days`、`test_settle_propagates_download_interrupt`（130）
- 壊しうる既存挙動：なし（`backtest.resolve_win_payout_yen` は読むだけ）

### W6 CLI `boatev today` と実サンプルの通し確認（受入基準 2〜5 の入口）

- 変更：`boatev/cli.py`（`today` の引数、実装済みの一覧に入れる、`_run_today`）、テスト `tests/test_cli.py`・`tests/test_today_real.py`（新規、実サンプルが無ければ skip）
- 内容：§2-15
- テスト：
  - `tests/test_cli.py::test_today_help_lists_modes`、`test_today_requires_exactly_one_mode`（無し・2 つ → 終了 2）、`test_today_prepare_dispatch`、`test_today_race_dispatch_and_validation`（JCD 0・25・`x`、R 0・13 → 終了 2、`1` と `01` が同じ `"01"` で渡る）、`test_today_record_and_status_dispatch`（YEN 負 → 終了 2、`--date` 指定）、`test_today_settle_dispatch`（既定は前日、`--date`）、`test_today_date_only_with_record_or_settle`（`--race` と `--date` → 終了 2）、`test_today_config_error_exit_2`、`test_today_unknown_args_rejected`
  - `tests/test_today_real.py::test_real_sample_prepare_race_record_settle`：`tests/fixtures/real/lzh/`（b261208・k261202・k261206・k261208）と `tests/fixtures/real/pages/{beforeinfo,odds}/20261208/03_01.html` を `tmp_path` に置き（`data/raw/` には触れない）、取得はモック（`run_download` は no-op、ページは実サンプルのバイト列。オッズは「締切時オッズ」の文字だけ締切前の表記に置き換えて締切前ページとして渡す）、合成モデルで `prepare` → `race 03 1` → `record` → `settle --date 2026-12-08`（K は実サンプル、確定オッズは同じ実ページを `pageparse` に通した odds_win）を通し、bets_log の精算・オッズ差 0 を確かめる。7-Zip が無ければ skip（`conftest.sevenzip_exe`）
- 壊しうる既存挙動：`boatev today` はこれまで「未実装」で終了 2。既存の `tests/test_cli.py::IMPLEMENTED`（today を足す）、`::test_stub_exit_code`（スタブが無くなるので「全コマンド実装済み」を確かめる形に置き換える。空のパラメータで skip にしない）、`::test_only_today_remains_stub`（`test_no_stub_commands_remain` に置き換え）を更新し、報告に列挙する。`cli.py` の `EXIT_NOT_IMPLEMENTED` の分岐は残してよい

## 6. やらないこと

- 実データでの today の実行（実スモーク）・取得コマンドの実行・`data/raw/` の読み書き・長期分の parse / pageparse / features（brief 不変条件）。ゲート 1 の実行、テスト期間のデータの読み込み
- 自動投票、投票サイトへのアクセス・ログイン
- ゲート 2 の判定・期間集計コマンド（日次の照合と、後で集計できる記録までが範囲）。ゲート 2 基準 2 の「補正値」の定義と backtest への補正の組み込み（ROADMAP の申し送りのまま）
- `--settle` からの確定オッズのページ取得（長期の `boatev odds` → `pageparse` の出力を読むだけ）
- 当日中の結果の取り込み（結果ページの取得はしない。未精算は損失とみなす）
- `NUM_BOOST_ROUND` の見直し、grade 特徴量の追加、ウォークフォワード（範囲外）
- `market_q`・`flat_all`・`boat1` の上限なし版
- `--prepare`・`--race` の過去日実行の口
- `--settle`（前日）と `--prepare`（当日）を続けたときの B/K(前日) の重複取得（2 件）の削減（間隔は守る）
- `fetch.py`・`pages.py`・`pagefetch.py`・`config.py` などの変更（§3。ロックの汎用化や設定項目の追加は長期取得の後に）

## 7. 実装順と依存

W1（独立）→ W2 → W3 → W4 → W5 → W6。各 work-item は implementer → 本体が検証ゲートを再実行 → code-reviewer。全 work-item の後に全スイート 1 回と全体差分の評価 1 周（結合レベル）。

## 8. review-plan-1 への対応（revision 2）

- BLOCKER（起動をまたぐ 3 秒間隔）：§2-8 に「page ロックを取った直後と放す前に `page_interval_sec` 待つ」を足し、W4 に `test_consecutive_races_keep_page_interval`・`test_race_after_other_page_fetcher_keeps_interval` を足した（選択肢 (a) の両端版）。付記の LZH も §2-6 の `run_download(..., pace_edges=True)`（W2 で `download.py` に足す、既定は従来どおり）で両端を待ち、`tests/test_download.py::test_pace_edges_keeps_interval_across_runs` で確かめる。`--settle`（前日）→ `--prepare` で B/K(D−1) を 2 回取るのは、間隔を守ったうえでの重複（2 件）なので残す（§6）
- MAJOR 1（仮想資金が黙って 10,000 円）：§2-3 で `--period test` では `--virtual-bankroll` を必須にし（設定も読まずに終了 2）、`skip_counts`・`last_bet_date` をレポートとゲート 1 記録に出す。W1 にテスト 3 本を足した。値は要判断
- MAJOR 2（全期間の再生で設定変更に弱い・資金が戻らない）：§2-11 を書き換え、当月の行だけを検証し直さずに集計（`advance_date`・`settle_bet` は使う、上限は判定時だけ）、資金は月ごとに実効月予算から始める。行に判定時の `bankroll_yen` と `rules_json` を残す（§2-10）。W3 のテストを差し替え・追加した。資金を月ごとに戻すことは要判断
- 確認できなかったこと：1 着なしのレースは §2-14 で未精算（`no_winner`）にした。締切前オッズページの形・当日の気象の時点表記・K(D−1) の公開時刻は実データでしか確かめられない（実スモーク未実施）ので、report と ROADMAP の「実行PCで最初に確かめること」に書く。backtest_report の行数の影響は W1 の既存テスト更新の列挙で扱う
- 追加の制約（本体が確認）：実行中の長期取得が次に読み込むモジュールを変えない（§3）。そのため W2 の `fetch.file_lock` の切り出しをやめ、bets_log のロックは `fetch` の既存の関数を呼ぶ形にした

## 9. review-plan-2（APPROVE）の付帯を取り込んだ点（revision 3）

1. **放す前の待ちは失敗の終了にも掛ける。** `--race` は page ロックの中で要求を 1 件でも出したら、成功・HTTP エラー・title 違い・パースエラー・その他の例外のどれで終わるときも、`finally` で最後の要求の応答から `page_interval_sec` 待ってからロックを放す（Ctrl-C のときだけは待たずに放してよい）。`run_download(..., pace_edges=True)` も、要求を 1 件でも出したら成功・失敗・打ち切りのどれでも最後に `lzh_interval_sec` 待つ。テスト：`test_race_http_or_title_error`・`test_race_parse_error`・`test_race_final_odds_page_is_rejected` にも「最後の応答からロックを放すまで ≥ 3.0 秒」を足す。`tests/test_download.py::test_pace_edges_keeps_interval_across_runs` に失敗（HTTP 500）で終わる回を含める
2. **`pace_edges=True` を渡していることを固定する。** `test_prepare_uses_download_and_parse_for_yesterday_and_today` と `test_settle_downloads_and_parses_target_day` で `run_download` の呼び出し引数に `pace_edges=True` があることを確かめる
3. **既存のテスト期間のテストの入力も変わる。** `--virtual-bankroll` の必須化により、`tests/test_backtest.py` の `confirm_gate1=True` の呼び出しと、`tests/test_cli.py` の `--period test --confirm-gate1` を通すテストに仮想資金の引数を足す（一度だけ実行の検査は弱めない）。W1 の報告で更新した箇所を列挙する
4. **`cli.py` の `_run_today` は他のコマンドと同じく関数の中で `from boatev import today` する**（モジュールの先頭で読まない＝§3 の「beforeinfo の段が読み込むモジュールを増やさない」）。W6 のテスト `test_cli_does_not_import_today_at_module_load`（新しいプロセスで `import boatev.cli` した後に `boatev.today` が `sys.modules` に無い）で固定する
