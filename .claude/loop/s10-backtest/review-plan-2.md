VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1（時系列バックテスト・実払戻・全指標・HTML/CSV レポート） | W0・W1・W2 | `tests/test_backtest.py`, `tests/test_backtest_report.py` | 対応済み |
| AC-2（比較対象の公平計算: `flat_all` / `boat1` / `market_q`） | W0・W1・W2 | `tests/test_backtest.py`, `tests/test_backtest_report.py` | 対応済み |
| AC-3（ゲート 1 一度だけ実行機構・判定記録・重複拒否） | W0・W1・W3 | `tests/test_backtest.py`, `tests/test_cli.py` | 対応済み |
| AC-4（CLI・データ分離・安全性・非 pickle・`valid` スモーク） | W0・W1・W3 | `tests/test_backtest.py`, `tests/test_cli.py` + 本体 `valid` スモーク | 対応済み |
| AC-ALL（検証ゲート・レビュー・ROADMAP・`report.md`・commit/push） | 全体 | `ruff` / `pytest` / 別プロセス評価 | 対応済み |

## 指摘
なし（BLOCKER 0 / MAJOR 0）。

## 確認できなかったこと
- 実データの `data/processed/` および `models/` の実ファイル中身 — 不変条件（`data/raw/` 読み書き禁止、`test` 期間データ読込禁止）および本タスク前提（合成フィクスチャ検証）に従い、既存コード（`boatev/betting.py`, `boatev/model.py`, `boatev/blend.py`, `boatev/train.py`, `boatev/features.py`, `boatev/parse.py`, `boatev/parse_k.py`, `boatev/split.py`, `boatev/config.py`, `boatev/cli.py`, `tests/test_cli.py`）の契約と `state.md` の記載のみを確認した。
- 実データ 1 年分（約 5 万レース）規模での `boatev/backtest.py` 全体の所要時間・ピークメモリ — 実装前の計画評価段階のため実測は未実施（チャンク分割の試算では 1 チャンクあたり数十 MB 以内）。

## 前周指摘の解消状況
1. **[MAJOR] 最大ドローダウンと資産推移の定義が曖昧であり、`flat_all` でレース内擬似 DD と破綻した DD 率を生む** — **解消**
   - 4.2 節（L89-96）・4.6 節（L171）で全戦略の資産推移を「レース決済単位」（同レース内 `net_profit_yen` 合計で 1 ステップ更新）に一本化した。
   - `uses_budget_rules=True` は `betting.settle_bet` と一致する残高系列（`equity_0 = initial_bankroll_yen`, `max(0, ...)`, `peak_r == 0` は `dd_rate = 0.0`）、`uses_budget_rules=False` は非クランプ累積損益（`equity_0 = 0`, `max_drawdown_rate = None`, `BetRecord.bankroll_after_yen = None`）、ベット 0 件時の挙動まで一意に確定し、W0 のテスト項目にも組み込んだ。
2. **[MAJOR] F・L 艇を「通常外れ（0 円）」とする前提が ROADMAP の実データ確認結果と矛盾し、実払戻ベースで二重減額となる（同着払戻検証・返還集計規則も未確定）** — **解消**
   - 4.1 節（L62-80）・4.6 節（L159, L162, L168）で `RaceData.boat_status` を追加し、`race_canceled=True` および `boat_status in ("K", "F", "L")` を返還（`payout_yen = stake_yen`, `is_hit = False`, `is_refund = True`）、`boat_status == "S"` および 2 着以下を外れ（0 円）とする規則に改めた（`.claude/loop/ROADMAP.md` L93 および `boatev/parse_k.py` L66-75・`boatev/train.py` L165-169 と整合）。
   - 返還ベットの集計規則（`BetRecord`・`StrategyResult.refund_count`・`MonthlyStats.refund_count` に記録し、確定勝敗の `bet_count`・`total_stake_yen`・`total_payout_yen`・`return_rate`・`hit_rate`・オッズ帯・ブートストラップから除外、`betting.settle_bet` は `net_pnl = 0`）と、評価対象全レースの `won=True` 全艇（同着含む）が `win_payouts_by_boat` に存在し `payout_yen > 0`・重複キーなしを検証する規則（違反時は `BacktestDataError`）を明記した。
3. **[MAJOR] `run_backtest`・`load_gate1_record`・`cli.py`・`MonthlyStats` の公開契約が未確定で、別プロセス先行テスト（W0）と実装（W1/W3）の衝突が必至** — **解消**
   - 4.6 節（L138-145）に「例外・返却／終了コード契約表」を新設し、`check_test_period_overlap`・`load_gate1_record`（不在は `None`、破損・非 dict は `Gate1AlreadyExecutedError`）・`write_gate1_record_once`（事前シリアライズ + `O_CREAT | O_EXCL | O_WRONLY | O_BINARY` + `fsync`）・`run_backtest`（`EXIT_USAGE = 2` 追加、`confirm_gate1=False` は stderr 警告し 2、引数不正は `ValueError`、重複は `TestPeriodOverlapError`、既実行・データ不足・stale・モデル不整合・`BacktestDataError` 等は捕捉して 1）・`cli.main` の各契約を一意化した。
   - 4.5 節（L130-132）で CLI `--period` の `default=None` 化と未指定時の `"valid"` 補完、`--from`/`--to` 併用拒否の矛盾を解消した。
   - `MonthlyStats`（0 ベット月を含む全カレンダー月を出力）、`StrategyResult.race_count`（全戦略共通で `len(ordered_races)`）、`report_writer` 戻り値の扱い（`ReportPaths` のみパス辞書、それ以外は `{}`）も明記した。
4. **[MAJOR] ブートストラップ 10,000 回のメモリ設計が欠落しており、実データ 1 年分（約 5 万レース）でメモリ枯渇（約 12 GB）するリスクがある** — **解消**
   - 4.2 節（L99-103）・4.6 節（L153）で `BOOTSTRAP_CHUNK_TARGET_ELEMS = 2_000_000` に基づく動的チャンク分割（`chunk_size = max(1, min(n_resamples, BOOTSTRAP_CHUNK_TARGET_ELEMS // m))`）と `M == 0` / `M == 1` の境界規則を必須設計として明記し、W0（L202）にチャンク境界跨ぎテストを追加した。
