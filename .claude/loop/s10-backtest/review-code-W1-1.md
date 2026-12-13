VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-1（W1 範囲: 時系列順・実払戻・例外レース・返還除外・全指標・レース決済単位 DD・チャンク省メモリ 95%CI・月別・オッズ帯・対数損失） | `boatev/backtest.py:321-391` (`resolve_win_payout_yen`, `sort_races_chronologically`, `odds_band_label`), `boatev/backtest.py:394-519` (`compute_max_drawdown`, `bootstrap_return_rate_ci`), `boatev/backtest.py:559-1012` (`_validate_race_data`, `_aggregate_strategy`, `simulate_backtest`), `boatev/backtest.py:1114-1292` (`_extract_win_payouts`, `_load_races_for_range`) | `tests/test_backtest.py::test_public_constants_and_frozen_dataclasses`, `test_sort_races_chronologically`, `test_resolve_win_payout_yen_cases`, `test_payout_integrity_errors`, `test_refund_exclusion_and_budget_state_consistency`, `test_budget_rules_daily_stop_monthly_cap_and_rollover`, `test_compute_max_drawdown_and_race_level_settlement`, `test_monthly_stats_includes_zero_bet_months`, `test_bootstrap_return_rate_ci_boundaries_and_chunking`, `test_odds_band_boundaries`, `test_log_loss_comparison_matches_blend`, `test_run_backtest_pipeline_integration` | 充足（レポート出力本体は W2 範囲） |
| AC-2（W1 範囲: 4 戦略の同一評価レース集合・同一実払戻規則による公平計算、資金管理適用有無メタ情報） | `boatev/backtest.py:66-98` (`STRATEGY_*`, `_STRATEGY_META`), `boatev/backtest.py:765-870` (`_simulate_budget_strategy`, `_simulate_fixed_strategy`), `boatev/backtest.py:937-978` (`simulate_backtest`) | `tests/test_backtest.py::test_baselines_fair_comparison`, `test_flat_all_returns_around_75_percent`, `test_market_q_baseline_produces_no_bets_under_takeout`, `test_compute_max_drawdown_and_race_level_settlement` | 充足（レポート上の明示は W2 範囲） |
| AC-3（W1 範囲: ゲート 1 判定境界・`--confirm-gate1` 必須・`gate1_judgment.json` 事前拒否・`O_EXCL` 原子的排他作成・テスト期間重複拒否・`valid` 回数無制限） | `boatev/backtest.py:522-553` (`evaluate_gate1`), `boatev/backtest.py:1018-1108` (`check_test_period_overlap`, `gate1_record_path`, `load_gate1_record`, `write_gate1_record_once`), `boatev/backtest.py:1308-1364` (`_build_gate1_payload`), `boatev/backtest.py:1392-1547` (`run_backtest`) | `tests/test_backtest.py::test_gate1_evaluation_boundaries`, `test_gate1_overlap_detection`, `test_gate1_record_io_and_o_excl`, `test_gate1_confirm_required_and_execute_once`, `test_gate1_corrupted_record_blocks_before_reading_test_data`, `test_run_backtest_pipeline_integration` | 充足（CLI 接続は W3 範囲） |
| AC-4（W1 範囲: `valid` で `test` 期間ファイル不読・データ不足/stale/モデル不整合/払戻異常でのクリーン失敗・`KeyboardInterrupt` 終了 130・`pickle`/`joblib` 非使用・遅延 import） | `boatev/backtest.py:1146-1292` (`_load_races_for_range`), `boatev/backtest.py:1392-1547` (`run_backtest`: 遅延 import `L1471-1474`, 例外捕捉 `L1529-1545`) | `tests/test_backtest.py::test_valid_never_reads_test_period_files`, `test_run_backtest_clean_failures`, `test_run_backtest_keyboard_interrupt_returns_130`, `test_no_pickle_in_backtest` | 充足（CLI・実データスモークは W3・最終処理範囲） |

## 指摘
なし。

### 補足確認（`tests/test_backtest.py` の 2 件のセットアップ修正）
`git diff 33b8c3755fd572bc3b051c72491bdb751b15709a 325b1a9acecaa5cf52897d8e04e6387ce2a3d9a6 -- tests/test_backtest.py` を精査し、いずれの修正も W0 テストセットアップの計算矛盾のみを正したものであり、アサーション・期待値の弱化は一切ないことを確認した。

1. `tests/test_backtest.py::test_refund_exclusion_and_budget_state_consistency`（`L605-659`）:
   - 修正前は R3（`d2=2024-07-02`）で `-1,000` 円損失となり、既定 `BettingRules` の日次損切り閾値（`monthly_yen=10,000 * 0.10 = 1,000` 円）に到達するため同日 R4 が `betting.decide_bet` により正当に見送りとなっていた。
   - 修正では R4 を `d3=2024-07-03` に分離したのみで、`L664-721` の全アサーション（4 ベット・返還 2 件除外・`return_rate == 2.0`・月別/オッズ帯/CI 除外・`races[:3]` の月上限クランプ・返還のみ時 `None`）は完全維持されている。
2. `tests/test_backtest.py::test_budget_rules_daily_stop_monthly_cap_and_rollover`（`L782-865`）:
   - 修正前は `initial_bankroll_yen=48_000` で 2% 上限が `960 -> 900` 円となり、7 月 1〜9 日に毎日 1,000 円投資する前提自体が `betting.compute_stake_yen` と矛盾していた。
   - 修正では `initial_bankroll_yen=52_000`・`day_idx <= 2` 勝ちに調整され、7 月 1〜9 日は全日で残高 `>= 50,000` 円（各 1,000 円・9 日終了時 49,000 円・累計 9,000 円）、7/10 は `49,000 * 0.0125 = 612.5 -> 600` 円（残高 48,400 円・累計 9,600 円）、7/11 は月残枠 400 円クランプ（的中 `+800` で 49,200 円・累計 10,000 円）、7/12 見送り、8/1 は `49,200 * 0.02 = 984 -> 900` 円となり、`L867-876` の全アサーションが一切弱化せず厳密に維持されている。

## チェックリスト
- 不変条件（`data/raw/` 非参照・ネットワーク非アクセス・`test` 期間実データ不読・`pickle`/`joblib` 非使用・既存モジュール非変更・`config.yaml` 非変更） — 確かめた（`git diff --stat`、`Select-String`、`boatev/backtest.py`・`tests/test_backtest.py` 全読で確認）
- フェーズ 9 状態遷移（`decide_bet -> apply_bet -> settle_bet`）の共通利用と月 10,000 円ハードキャップ・日次損切り整合 — 確かめた（`boatev/backtest.py:765-823` と `boatev/betting.py` 突合）
- 段階 1（`model.load_fundamental`）・段階 2（`blend.load_blend(..., verify_fundamental=True)`）の組照合と利用 — 確かめた（`boatev/backtest.py:1478-1479`）
- 実払戻ベース・同着・欠場 `K`・`F`/`L` 返還・`S` 外れ・中止返還・全勝者払戻整合検証 — 確かめた（`boatev/backtest.py:321-356`, `559-629`, `1114-1143`）
- 4 戦略（`model_blend`・`flat_all`・`boat1`・`market_q`）の同一評価レース集合比較と `uses_budget_rules` 区分・レース決済単位 DD — 確かめた（`boatev/backtest.py:394-442`, `631-978`）
- ゲート 1 一度だけ実行機構（事前拒否・破損ファイル拒否・`O_CREAT | O_EXCL` 排他作成・`--out-dir` 独立の記録パス・重複期間拒否） — 確かめた（`boatev/backtest.py:1018-1108`, `1436-1470`, `1522-1526`）
- W1 範囲収束（`boatev/backtest.py` と承認済み `tests/test_backtest.py` セットアップ修正のみ、W2/W3・既存モジュール無変更） — 確かめた（`git diff --stat`・`git status --short`）
- Python 3.14 互換・`CLAUDE.md` 規約遵守（`pathlib.Path` 使用、非推奨 API なし） — 確かめた（`boatev/backtest.py` 全読）

## 既存
- なし

## 確認できなかったこと
- `ruff check .`・`ruff format --check .`・`pytest` の本プロセス内での再実行 — 権限・役割制約により未実行（統括役が `ruff check .` exit 0、`ruff format --check .` exit 0、`pytest --ignore=tests/test_backtest_report.py` 911 passed / 1 skipped を再実行済みと通知、および `W1-impl-1.md` を確認）。
- `boatev/backtest.py:1472` の遅延 import 先 `boatev.backtest_report.write_reports` との実結合 — W2 未実装のため `tests/test_backtest_report.py` の期待契約（`ReportPaths` と `gate1_judgment.json["reports"]`）との静的整合のみ確認（`boatev/backtest.py:1295-1305`・`tests/test_backtest_report.py:163-184`, `642-708`）。
