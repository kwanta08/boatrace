---
task: s10-backtest
status: approved
revision: 3
spec: docs/spec.md「検証」「買い目決定と資金管理」「データ仕様」「システム構成」「実装順序」12・13
roadmap: .claude/loop/ROADMAP.md フェーズ 10 backtest
---

# plan: s10-backtest — バックテスト・比較対象・レポート出力・ゲート 1 一度だけ実行機構

## 1. 目的

段階 1（`model.load_fundamental`）・段階 2（`blend.load_blend`）とフェーズ 9（`betting.decide_bet -> apply_bet -> settle_bet`）を用い、過去レースを時系列順に処理して資金管理込みの単勝バックテストを実行する `boatev/backtest.py`、HTML/CSV レポートを出力する `boatev/backtest_report.py`、および CLI サブコマンド `boatev backtest`（`boatev/cli.py`）を実装する。
あわせて、テスト期間（`2025-07-01〜2026-06-30`）に対するゲート 1 判定（回収率 105% 以上・ベット 1,000 件以上・ブートストラップ 95%CI 下限 95% 以上）を「一度だけ」実行し、判定記録を残して再実行を拒否する仕組みを実装する。

spec の原文（「概要」「検証」「買い目決定と資金管理」「データ仕様」）：
- 成功の定義（ゲート 1）：`一度も調整に使っていないテスト期間12か月で、回収率105%以上・ベット数1,000件以上・回収率の95%信頼区間の下限95%以上`
- 評価指標：`回収率、ベット数、的中率、最大ドローダウン、月別の収支` / `回収率の95%信頼区間（レース単位のブートストラップ10,000回）` / `対数損失（モデル単体・合成後・市場の勝率だけ、の3つを比較）` / `オッズ帯別の回収率（低オッズ・中・高で偏っていないか）`
- 比較対象：`全艇を均等に買う（控除率25%なので回収率およそ75%になるはず）` / `1号艇だけを毎回買う` / `市場の勝率 q だけでEV判定する（理論上ほぼ買い目が出ない。出るなら計算ミスを疑う）`
- レポート：`boatev backtest` で `回収率レポート（HTMLとCSV）を出力`、`reports/` 配下
- ゲート 1 の保護：`テスト期間は最後に一度だけ使う。閾値や特徴量をいじるのは検証期間までに限る`

## 2. 受入基準と検証方法

すべてのテストは `tmp_path` 配下の合成データ・合成モデルのみで完結し、ネットワークに出ず、リポジトリ直下の `data/raw/`・`models/`・`reports/`・`config.yaml` に一切触れない。テスト期間（`2025-07-01〜2026-06-30`）の実データは一切読まない。

| ID | 受入基準 | work-item | 検証種別・テスト |
|---|---|---|---|
| AC-1 | 時系列バックテスト・実払戻・全指標・レポート：段階 1/2 モデルとフェーズ 9 ルールを `(date, close_time, race_id)` の時系列順に適用し、`payouts`（`bet_type="win"`）実払戻ベース（同着・欠場/F/L 返還・中止返還・S 外れ扱い・全勝者払戻整合検証を含む）で回収率・ベット数・的中率・最大 DD・月別収支・レース単位ブートストラップ 95%CI（シード固定 10,000 回・チャンク省メモリ）・オッズ帯別成績・対数損失比較を算出し、`reports/` 配下に単体完結する HTML と CSV（出所メタデータ付き）を出力する | W0・W1・W2 | 単体・性質・出力検証: `tests/test_backtest.py`, `tests/test_backtest_report.py` |
| AC-2 | 比較対象の公平計算：`model_blend` と同一の評価レース集合・同一実払戻規則のもとで、均等買い（`flat_all`、100 円全艇で控除 25% 時 ≈75%）・1 号艇買い（`boat1`）・市場勝率 q だけ（`market_q`、α=0/β=1 相当で同じ買い目決定と資金管理を通し通常控除下でほぼ 0 件）を算出し、資金管理適用有無と定義をレポートに明示する | W0・W1・W2 | 単体・性質: `tests/test_backtest.py::test_baselines_fair_comparison`, `test_flat_all_returns_around_75_percent`, `test_market_q_baseline_produces_no_bets_under_takeout`, `tests/test_backtest_report.py` |
| AC-3 | ゲート 1 の一度だけ実行機構：`--period test` 実行は `--confirm-gate1` 必須とし、`reports/gate1_judgment.json`（日時・期間・model sha256・設定・指標・合否）を原子的に 1 回だけ作成する。記録既存時はテストデータ読込前に拒否（`--out-dir` 変更や破損記録でも拒否）、基準（回収率 >= 105%、ベット >= 1000、95%CI 下限 >= 95%）を判定する。テスト期間と重複する `--from`/`--to` は拒否し、`valid` 等には回数制限を設けない | W0・W1・W3 | 単体・境界値・CLI: `tests/test_backtest.py::test_gate1_*`, `tests/test_cli.py::test_backtest_*` |
| AC-4 | CLI・データ分離・安全性：`boatev backtest` CLI の引数検証と終了コード（0/1/2/130）、`valid` 実行時に `test` 期間のファイルを開かない分離保証、データ不足/古い features/モデル不在時のクリーン失敗（終了 1・レポート/ゲート記録未作成）、`pickle`/`joblib` 非使用、安全な `valid` 実データスモーク | W0・W1・W3 | 単体・E2E・分離検証: `tests/test_backtest.py::test_valid_never_reads_test_period_files`, `test_no_pickle_in_backtest`, `tests/test_cli.py` |
| AC-ALL | 検証ゲート（`ruff check .` / `ruff format --check .` / `pytest` with basetemp）全通過、コード評価 APPROVE（W1・W2・W3・全体差分）、ROADMAP 更新、`report.md` 作成、`feature/boatev` コミット＆push・作業ツリークリーン | 全体 | 本体による検証ゲート再実行・別プロセス評価 APPROVE |

## 3. 前提（偵察で確かめた事実）

- [`boatev/backtest.py`](file:///C:/Users/81901/boatrace/boatev/backtest.py): L1 のみ（`"""boatev.backtest（未実装）。"""`）。
- [`boatev/betting.py`](file:///C:/Users/81901/boatrace/boatev/betting.py):
  - `BettingRules.from_config(cfg)`, `BudgetState.initial(rules, bankroll_yen=...)`, `decide_bet`, `apply_bet`, `settle_bet` が公開済み。
  - `advance_date` は日付逆行（`race_date < state.current_date`）で `ValueError` を送出するため、入力レースを時系列順に並べて渡す必要がある。
  - `apply_bet` は `should_bet=True` のとき月間購入累計を更新し、`settle_bet` は `payout_yen - stake_yen` で `bankroll_yen` と `daily_pnl_yen`・`daily_stopped` を更新する。
- [`boatev/model.py`](file:///C:/Users/81901/boatrace/boatev/model.py) / [`boatev/blend.py`](file:///C:/Users/81901/boatrace/boatev/blend.py):
  - `fm = model.load_fundamental(cfg.models_dir)` → `fm.win_probs(table, mask)`、`fm.meta["model_sha256"]`、`fm.temperature`。
  - `bm = blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)` → `q = blend.market_probs(odds, groups, mask)`、`p_star = bm.predict_probs(p, q, groups, mask)`、`blend.compare_log_loss(p, q, p_star, y, groups, mask)`。
- [`boatev/parse.py`](file:///C:/Users/81901/boatrace/boatev/parse.py) / [`boatev/parse_k.py`](file:///C:/Users/81901/boatrace/boatev/parse_k.py):
  - 読み出しは `parse.read_processed(data_dir, table, start=..., end=..., columns=...)` を使う。
  - `payouts` テーブル（`parse.SCHEMAS["payouts"]`）の列は `race_id`, `bet_type`, `combo`, `payout_yen`（100 円あたり払戻金。例: 150 円なら 1.5 倍）, `popularity`。`parse_k.py` L39 のとおり単勝の `bet_type` は `"win"`、`combo` は艇番文字列 `"1"`〜`"6"`。同着時は同じ `(race_id, "win", boat)` 形式で複数行が入りうる。
  - `races` テーブルの `close_time` は `pa.time32("ms")`（`dt.time | None`）、`canceled` は `bool | None`。
  - `results` テーブルの `status` は `"F"` / `"L"` / `"K"` / `"S"` / `None`（`boatev/parse_k.py` L66-75）。
- [`boatev/features.py`](file:///C:/Users/81901/boatrace/boatev/features.py) / [`boatev/train.py`](file:///C:/Users/81901/boatrace/boatev/train.py):
  - `features.entry_dates`, `features.table_dates`, `features.stale_days` で鮮度・欠損確認が可能。
  - `train.label_rows` で `canceled` / `no_results` / `no_result_row` / `absent` / `no_winner` の判定と除外集計が実装済み（`train.align_valid_odds` で `snapshot="final"` オッズ突合が実装済み）。
- [`boatev/split.py`](file:///C:/Users/81901/boatrace/boatev/split.py):
  - `DEFAULT_PERIODS` に `train`（2020-01-01〜2024-06-30）、`valid`（2024-07-01〜2025-06-30）、`test`（2025-07-01〜2026-06-30）が定義済み。
- [`boatev/cli.py`](file:///C:/Users/81901/boatrace/boatev/cli.py) / [`tests/test_cli.py`](file:///C:/Users/81901/boatrace/tests/test_cli.py):
  - `COMMANDS` に `"backtest": "回収率レポートを出力する"` が登録済みだが、`implemented` タプルには未登録。
- 実データの現状（2026-12-13 確認済み）：`models/` 未存在、実 `valid` 期間（`2024-07-01〜2025-06-30`）の `features` / `odds_win` / `entries` は 0 日。

## 4. 仮決めした解釈と設計根拠

### 4.1 評価対象レースと例外レース（同着・欠場・F/L/S・中止・払戻整合）の扱い
1. **評価対象レースの選定（`label_rows` + `snapshot="final"` オッズ突合 + `payouts` 整合検証）**:
   - `train.label_rows` と同じ基準で、中止レース（`races.canceled == True`）・`results` 無し・`results` 行無し・欠場艇（`results.status == "K"`）・対象艇に 1 着無しのレースを除外し、さらに `odds_win`（`snapshot="final"`）に欠損や一部欠け（`no_odds` / `incomplete_odds`）があるレースを除外した「有効レース・有効艇」を対象とする。
   - **重要（欠場 `K` と F/L/S の違い）**：
     - `K`（欠場）は締切前に判明するため、`train.label_rows` の段階で `mask=False` として除外し、残りの有効艇だけで `p`（softmax）・`q`（1/o 正規化）・`p*` を計算する。
     - `F`（フライング）・`L`（出遅れ）・`S`（スタート後失格）は締切後の事象であるため、`mask=True`（買い目候補）に残る。
   - **`payouts`（`bet_type="win"`）の厳格整合検証**：
     - `payouts` の `bet_type == "win"` 行から `(race_id, boat) -> payout_yen` を構築する。重複 `(race_id, boat)`、`combo` が `"1"`〜`"6"` 以外、`payout_yen` が `None`・`bool`・0 以下の場合は `BacktestDataError`。
     - 評価対象に残った全レースについて、**`won=True` である全艇（同着 1 着の複数艇すべてを含む）が `win_payouts_by_boat` に存在し `payout_yen > 0` であること**を検証する（1 艇でも欠けていれば `BacktestDataError`）。
2. **実払戻の計算関数 `resolve_win_payout_yen(stake_yen, boat, *, win_payouts_by_boat, race_canceled=False, boat_status=None) -> tuple[int, bool, bool]`**:
   - 返り値は `(payout_yen, is_hit, is_refund)` とする。
   - 対象外の無効呼び出しを防ぐため `stake_yen` は `0` 以上の整数、`boat` は `1..6` を検証する。
   - **返還条件**（`.claude/loop/ROADMAP.md` L93 およびボートレース公式ルール準拠）：`race_canceled is True`（中止レース）または `boat_status in ("K", "F", "L")`（欠場・フライング・出遅れ）の場合は **返還**：`payout_yen = stake_yen`, `is_hit = False`, `is_refund = True`。
     - 根拠：公式ルール上 F・L は返還欠場であり、`payouts` の 1 着払戻額は既に F/L 返還分を差し引いた再計算済み金額（`ROADMAP.md` L93 確認済み）であるため、F/L を 0 円外れにすると二重減額のバイアスが入る。
   - **的中条件**：`boat_status` が返還対象外で、かつ `boat in win_payouts_by_boat`（通常 1 着および **同着 1 着の複数艇**）のとき、`payout_yen = (stake_yen * win_payouts_by_boat[boat]) // 100`、`is_hit = True`, `is_refund = False`。
   - **外れ条件**：上記以外（2 着以下、またはスタート後失格 `boat_status == "S"`）：`payout_yen = 0`, `is_hit = False`, `is_refund = False`。
3. **返還ベットの集計規則**:
   - 返還となったベット（`is_refund=True`）は `BetRecord` に `is_refund=True, payout_yen=stake_yen, net_profit_yen=0` として記録し、`StrategyResult.refund_count` に件数を計上する。
   - 資金管理状態（`uses_budget_rules=True`）では `betting.apply_bet`（月購入累計への計上は戻さない既存仕様）と `betting.settle_bet(state, race_date, stake_yen, stake_yen, rules)`（`net_pnl = 0` で残高不変）を通す。
   - **回収率・的中率・ベット数の集計**：返還は不成立（引き分け返金）であるため、`bet_count`・`total_stake_yen`・`total_payout_yen`・`hit_rate`・`return_rate`・`MonthlyStats` の賭け金集計・`OddsBandStats`・ブートストラップ抽出対象からは返還ベットを除外し、確定勝敗（`not is_refund`）のベットのみで算出する（`net_profit_yen = total_payout_yen - total_stake_yen` は返還が損益 0 のため完全に一致し、返還による回収率の 100% 方向への歪みを防ぐ）。
4. **時系列順序（`sort_races_chronologically`）**:
   - ソートキーは `(race.date, race.close_time is None, race.close_time or dt.time.min, race.race_id)`。

### 4.2 指標と最大ドローダウン・省メモリブートストラップの定義
- **回収率（`return_rate`）**: `total_payout_yen / total_stake_yen`（小数比率。`total_stake_yen == 0` なら `None`）。
- **ベット数（`bet_count`）**: `not is_refund` の確定ベット数（`refund_count` は別フィールドに保持）。
- **的中率（`hit_rate`）**: `hit_count / bet_count`（`bet_count == 0` なら `None`）。
- **純利益（`net_profit_yen`）**: `total_payout_yen - total_stake_yen`。
- **資産推移と最大ドローダウン（`compute_max_drawdown`、レース決済単位に一本化）**:
  - 同一レース内の複数ベット（`flat_all` の最大 6 点など）でレース内擬似ドローダウンが発生するのを防ぐため、**全戦略とも「レース決済単位」**（そのレース内の全ベット `net_profit_yen` の合計 `race_net_pnl` で 1 ステップ更新）で資産系列を進める。1R1 点戦略（`model_blend`, `boat1`, `market_q`）ではベット単位と一致する。
  - 戦略内に確定ベットまたは返還ベットが 1 件も無い（`len(bet_races) == 0`）場合、`max_drawdown_yen = 0`、`max_drawdown_rate = 0.0`（`uses_budget_rules=True`）または `None`（`uses_budget_rules=False`）。
  - **`uses_budget_rules=True`（`model_blend`, `market_q`）**:
    - 初期値 `equity_0 = initial_bankroll_yen`。各レース決済後 `equity_r = max(0, equity_{r-1} + race_net_pnl)`（`betting.settle_bet` と一致）。`BetRecord.bankroll_after_yen` はそのレース決済後の残高（同レース内全ベット同一値）を入れる。
    - 各ステップで `peak_r = max(peak_{r-1}, equity_r)`, `dd_yen_r = peak_r - equity_r`, `dd_rate_r = (dd_yen_r / peak_r) if peak_r > 0 else 0.0`。最大値が `(max_drawdown_yen, max_drawdown_rate)`。
  - **`uses_budget_rules=False`（`flat_all`, `boat1`）**:
    - 月予算上限なし・定額投資であるため残高クランプや初期資金比の % 化は行わず、**非クランプ累積損益**（`equity_0 = 0`, `equity_r = equity_{r-1} + race_net_pnl`）で `peak_r = max(peak_{r-1}, equity_r)`, `dd_yen_r = peak_r - equity_r` の最大値 `max_drawdown_yen` を算出する。`max_drawdown_rate` は `None`、`BetRecord.bankroll_after_yen` も `None` とする（レポートでは `-` 表示）。
- **月別収支（`MonthlyStats`）**:
  - 評価対象レースが 1 件以上ある **すべてのカレンダー月 `(YYYY-MM)`** を時系列順に出力する（`bet_count == 0` の月も含む。`race_count` はその月の評価対象レース数）。
- **レース単位ブートストラップ 95% 信頼区間（`bootstrap_return_rate_ci`、チャンク省メモリ）**:
  - 対象：確定ベットが 1 件以上あるレース（返還のみのレースは除く）の `(race_stake_yen, race_payout_yen)` ペア配列（長さ `M`）。
  - `M == 0` のときは `BootstrapCI(lower=None, upper=None, ...)`、`M == 1` のときは `(payout / stake, payout / stake)`。
  - `M >= 2` のとき：`np.random.default_rng(seed)` を用い、メモリ爆発を防ぐため `BOOTSTRAP_CHUNK_TARGET_ELEMS = 2_000_000` に基づき `chunk_size = max(1, min(n_resamples, BOOTSTRAP_CHUNK_TARGET_ELEMS // m))` ずつチャンク分割して `idx = rng.integers(0, m, size=(cur, m))` を生成・集計する（1 チャンク約数十 MB 以内に収まり、年間約 5 万レース × 10,000 回でも個人 Windows PC で安定完走する）。
  - 集計配列（長さ `n_resamples`）から `np.percentile(..., [2.5, 97.5])` で `(lower, upper)` を算出する（`ci_level` に応じて `(1 - ci_level) / 2 * 100`, `(1 + ci_level) / 2 * 100`）。
- **オッズ帯別（`OddsBandStats`）**:
  - 既定帯：`[1.0, 2.0)` (`"1.0-2.0"`), `[2.0, 5.0)` (`"2.0-5.0"`), `[5.0, 10.0)` (`"5.0-10.0"`), `[10.0, 20.0)` (`"10.0-20.0"`), `[20.0, 50.0]` (`"20.0-50.0"` ※上限 `50.0` を含む閉区間), `(50.0, inf)` (`"50.0+"`)。
- **対数損失比較（`log_loss_comparison`）**:
  - `blend.compare_log_loss(p, q, p_star, y, groups)` の結果（`blend`, `model_only`, `market_only`, `uniform`, `blend_minus_market`, `model_minus_market`）を保持・出力する。

### 4.3 比較対象（Baselines）の定義と公平性
同一の評価対象レース集合（`len(ordered_races)` レース、`StrategyResult.race_count == len(ordered_races)` 共通）・同一時刻順・同一 `payouts` 実払戻規則で 4 戦略を計算し、資金管理適用有無を明示する：
1. **`model_blend`（提案手法）**：`p*` と `o` に `betting.decide_bet -> apply_bet -> settle_bet`（`uses_budget_rules=True`）。
2. **`flat_all`（均等買いベースライン）**：全有効艇に固定 `rules.unit_yen`（100 円）ずつ賭ける（`uses_budget_rules=False`）。25% 控除下で回収率 ≈75% となる検証基準。
3. **`boat1`（1 号艇買いベースライン）**：1 号艇が有効艇（欠場 `K` でない）のレースで 1 号艇に固定 `rules.unit_yen`（100 円）を賭ける（`uses_budget_rules=False`）。
4. **`market_q`（市場勝率 q のみベースライン）**：`p*` の代わりに `q` を `betting.decide_bet -> apply_bet -> settle_bet` に通す（`uses_budget_rules=True`）。通常控除下では `q_i * o_i < 1.0 < ev_min` のため買い目 0 件になる。

### 4.4 ゲート 1 の一度だけ実行機構と記録仕様
- **対象期間**：`--period test`（`2025-07-01〜2026-06-30`）。`--from`/`--to` で `test` 期間と 1 日でも重なる範囲を指定した場合は `TestPeriodOverlapError`（CLI 終了コード 2）で拒否する。`valid`・`train`・`test` と重ならないカスタム期間には回数制限なし。
- **確認フラグ**：`period_name == "test"` で `confirm_gate1=False` の場合、データ・記録を読む前に警告を `sys.stderr` に出し終了コード `2` で即終了する。
- **記録ファイルと事前拒否**：
  - パス：`gate1_record_path(cfg.reports_dir)` = `cfg.reports_dir / "gate1_judgment.json"`（`--out-dir` を変えても `cfg.reports_dir` 直下を使用）。
  - `period_name == "test"` の実行時は、テスト期間の `features` / `odds_win` / `results` を**一切開く前**に `record_path.exists()`（`load_gate1_record` 経由、破損 JSON でも `Gate1AlreadyExecutedError`）を確認し、既に存在すれば再実行を拒否して終了コード `1` を返す。
  - **判定基準**：`return_rate >= 1.05`, `bet_count >= 1000`, `bootstrap_ci.lower >= 0.95` の 3 条件すべてが `True` で `"PASS"`、それ以外は `"FAIL"`。記録完了時の終了コードは `0`。
  - **原子的排他作成（`write_gate1_record_once`）**：JSON バイト列（UTF-8 LF、`allow_nan=False`、`ensure_ascii=False`）を事前に生成してから `os.open(record_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o644)` で排他作成し `os.fsync` する。
  - **既知の制約（誤削除時の挙動）**：ファイル存在確認方式のため、`gate1_judgment.json` を手動削除するとシステム上再実行が可能になる。ROADMAP・計画書・実行時メッセージでバックアップと非削除を明記する。

### 4.5 レポート出力（`reports/`）と `boatev backtest` CLI
- **出力先**：既定 `cfg.reports_dir / f"{period_label}_{timestamp}"`（`--out-dir` で上書き可）。
- **出力ファイル（UTF-8 LF・原子的書き込み）**：`report.html`（単体完結、外部リソースなし、`html.escape` 適用）、`summary.csv`、`monthly.csv`、`odds_bands.csv`、`bets.csv`。各ファイルに期間・`model_sha256`・`temperature`・`alpha`・`beta`・主要設定値の出所情報を含める。
- **CLI（`boatev backtest`）**：
  - `--period`（`choices=("valid", "train", "test")`, `default=None`）
  - `--from YYYY-MM-DD` / `--to YYYY-MM-DD`（`--period` と併用不可。片側のみ指定も不可）
  - どちらも未指定のときは `--period valid` とみなす
  - `--confirm-gate1`（`--period test` のときのみ指定可。他期間で指定したら終了 2）
  - `--bankroll INT`（0 以上、`default=None`）、`--bootstrap-n INT`（1 以上、`default=10000`）、`--seed INT`（`default=42`）、`--out-dir PATH`、`--config PATH`（`default=DEFAULT_CONFIG`）

### 4.6 モジュール公開 API 契約と返却／送出規則

#### 例外・返却／終了コード契約表
| 関数 / 呼び出し | 正常時 | 引数不正 / 重複・未確認 | 実行時データ不足 / エラー / 既実行 |
|---|---|---|---|
| `check_test_period_overlap` | `None` | `start > end` → `ValueError`、重複 → `TestPeriodOverlapError` | — |
| `load_gate1_record` | 不在時 `None`、正常時 `dict` | — | 破損・非 dict・読込失敗 → `Gate1AlreadyExecutedError` |
| `write_gate1_record_once` | 書き込んだ `Path` | JSON 化不能 / NaN → `BacktestDataError` | 既存（`O_EXCL` 失敗）→ `Gate1AlreadyExecutedError` |
| `run_backtest` | `EXIT_OK (0)` | 直接呼び出し時の不正引数 (`start`/`end` 片側・併用・`start > end`・`bootstrap_resamples < 1`・負 `bankroll`) → `ValueError`、`test` 重複 → `TestPeriodOverlapError`、`period_name=="test"` で `confirm_gate1=False` → stderr 警告し `EXIT_USAGE (2)` | 既実行 (`Gate1AlreadyExecutedError`)・データ不足・stale・モデル不整合・`BacktestDataError`・`OSError`・`ArrowException` → stderr/stdout 表示し `EXIT_ERRORS (1)`、`KeyboardInterrupt` → `EXIT_INTERRUPTED (130)` |
| `cli.main(["backtest", ...])` | `0` | argparse エラー・`--period` と `--from`/`--to` 併用・片側欠け・`--confirm-gate1` 不正併用・設定エラー・`TestPeriodOverlapError`・`confirm_gate1` 無し → `2` | `run_backtest` の `1` → `1`、`130` → `130` |

#### `boatev/backtest.py`
- 定数：
  - `EXIT_OK = 0`, `EXIT_ERRORS = 1`, `EXIT_USAGE = 2`, `EXIT_INTERRUPTED = 130`
  - `FINAL_SNAPSHOT = "final"`, `WIN_BET_TYPE = "win"`
  - `GATE1_RECORD_FILE = "gate1_judgment.json"`, `GATE1_FORMAT = "boatev.gate1/1"`
  - `GATE1_MIN_RETURN_RATE = 1.05`, `GATE1_MIN_BET_COUNT = 1_000`, `GATE1_MIN_CI_LOWER = 0.95`
  - `DEFAULT_BOOTSTRAP_RESAMPLES = 10_000`, `DEFAULT_BOOTSTRAP_SEED = 42`, `DEFAULT_CI_LEVEL = 0.95`, `BOOTSTRAP_CHUNK_TARGET_ELEMS = 2_000_000`
  - `DEFAULT_ODDS_BANDS: tuple[tuple[str, float, float | None], ...] = (("1.0-2.0", 1.0, 2.0), ("2.0-5.0", 2.0, 5.0), ("5.0-10.0", 5.0, 10.0), ("10.0-20.0", 10.0, 20.0), ("20.0-50.0", 20.0, 50.0), ("50.0+", 50.0, None))`
  - `STRATEGY_MODEL_BLEND = "model_blend"`, `STRATEGY_FLAT_ALL = "flat_all"`, `STRATEGY_BOAT1 = "boat1"`, `STRATEGY_MARKET_Q = "market_q"`
  - `STRATEGY_ORDER = (STRATEGY_MODEL_BLEND, STRATEGY_FLAT_ALL, STRATEGY_BOAT1, STRATEGY_MARKET_Q)`
- 例外：`BacktestDataError(Exception)`, `Gate1AlreadyExecutedError(Exception)` (`.record_path`, `.existing`), `TestPeriodOverlapError(ValueError)`
- データクラス（すべて `frozen=True`）：
  - `RaceData(race_id: str, race_date: dt.date, close_time: dt.time | None, boats: tuple[int, ...], boat_status: tuple[str | None, ...], p_model: tuple[float, ...], q_market: tuple[float, ...], p_star: tuple[float, ...], odds: tuple[float, ...], won: tuple[bool, ...], win_payouts_by_boat: Mapping[int, int])`
  - `BetRecord(strategy: str, race_id: str, race_date: dt.date, close_time: dt.time | None, boat: int, p_model: float, q_market: float, p_star: float, odds: float, ev: float, kelly_f: float | None, stake_yen: int, payout_yen: int, net_profit_yen: int, is_hit: bool, is_refund: bool, bankroll_after_yen: int | None)`
  - `BootstrapCI(lower: float | None, upper: float | None, n_resamples: int, seed: int, ci_level: float, n_races_used: int)`
  - `MonthlyStats(month: str, race_count: int, bet_count: int, hit_count: int, refund_count: int, total_stake_yen: int, total_payout_yen: int, net_profit_yen: int, return_rate: float | None, hit_rate: float | None)`
  - `OddsBandStats(band: str, lower: float, upper: float | None, bet_count: int, hit_count: int, total_stake_yen: int, total_payout_yen: int, net_profit_yen: int, return_rate: float | None, hit_rate: float | None)`
  - `StrategyResult(name: str, label: str, description: str, uses_budget_rules: bool, race_count: int, bet_count: int, hit_count: int, refund_count: int, total_stake_yen: int, total_payout_yen: int, net_profit_yen: int, return_rate: float | None, hit_rate: float | None, max_drawdown_yen: int, max_drawdown_rate: float | None, bootstrap_ci: BootstrapCI, monthly: tuple[MonthlyStats, ...], odds_bands: tuple[OddsBandStats, ...], bets: tuple[BetRecord, ...])`
  - `Gate1Result(passed: bool, verdict: str, checks: Mapping[str, bool], thresholds: Mapping[str, float | int], actuals: Mapping[str, float | int | None])`
  - `BacktestResult(period_name: str, start_date: dt.date, end_date: dt.date, executed_at: str, initial_bankroll_yen: int, model_sha256: str, temperature: float, alpha: float, beta: float, rules: BettingRules, data_summary: Mapping[str, Any], log_loss: Mapping[str, float], strategies: Mapping[str, StrategyResult], gate1: Gate1Result | None)`
- 関数：
  - `resolve_win_payout_yen(stake_yen: int, boat: int, *, win_payouts_by_boat: Mapping[int, int], race_canceled: bool = False, boat_status: str | None = None) -> tuple[int, bool, bool]`
  - `sort_races_chronologically(races: Sequence[RaceData]) -> list[RaceData]`
  - `odds_band_label(odds: float) -> str`
  - `compute_max_drawdown(initial_bankroll_yen: int, race_net_pnls: Sequence[int], *, clamp_zero: bool = True) -> tuple[int, float | None]`（`clamp_zero=True` のとき `peak > 0` で率も返し、`clamp_zero=False` のとき初期 0 からの累積損益 DD 円のみ返し率は `None`）
  - `bootstrap_return_rate_ci(race_stake_payouts: Sequence[tuple[int, int]], *, n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES, seed: int = DEFAULT_BOOTSTRAP_SEED, ci_level: float = DEFAULT_CI_LEVEL) -> BootstrapCI`
  - `evaluate_gate1(strategy: StrategyResult) -> Gate1Result`
  - `simulate_backtest(...) -> BacktestResult`
  - `check_test_period_overlap(start: dt.date, end: dt.date, periods: Sequence[split.Period] = split.DEFAULT_PERIODS) -> None`
  - `gate1_record_path(reports_dir: Path) -> Path`
  - `load_gate1_record(reports_dir: Path) -> dict[str, Any] | None`
  - `write_gate1_record_once(reports_dir: Path, payload: Mapping[str, Any]) -> Path`
  - `run_backtest(cfg: Config, *, period_name: str | None = None, start: dt.date | None = None, end: dt.date | None = None, confirm_gate1: bool = False, initial_bankroll_yen: int | None = None, bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES, bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED, out_dir: Path | None = None, periods: Sequence[split.Period] = split.DEFAULT_PERIODS, report_writer: Callable[[BacktestResult, Path], Any] | None = None) -> int`
    - 備考：`period_name is None and start is None and end is None` なら `period_name = "valid"` とする。`report_writer is None` のとき `from boatev.backtest_report import write_reports` を遅延 import して呼び、`ReportPaths` を返した場合はそのパス辞書を、それ以外（`None` など）は `{}` を `gate1_judgment.json` の `reports` に記録する。

#### `boatev/backtest_report.py`
- `@dataclass(frozen=True) class ReportPaths`: `out_dir: Path`, `html: Path`, `summary_csv: Path`, `monthly_csv: Path`, `odds_bands_csv: Path`, `bets_csv: Path`
- `render_html(result: BacktestResult) -> str`
- `write_reports(result: BacktestResult, out_dir: Path) -> ReportPaths`

#### `boatev/cli.py`
- `_add_backtest_args(p: argparse.ArgumentParser) -> None`
- `_run_backtest(args: argparse.Namespace) -> int`
- `implemented` に `"backtest"` を追加。

## 5. 制約・不変条件

- `CLAUDE.md`・`brief.md`・`state.md` の不変条件すべて（取得コマンド不実行、`data/raw/` 読み書き禁止、長期 `parse`/`pageparse`/`features` 不実行、実データ `test` 期間での学習・評価・バックテスト・読込禁止、フェーズ 11 未着手、`pickle`/`joblib` 不使用、`main` マージ禁止、`config.yaml` 非変更、非昇格端末＋`--basetemp` 実行）。
- 新しい外部依存は追加しない。
- `boatev/betting.py`, `boatev/blend.py`, `boatev/model.py`, `boatev/train.py`, `boatev/features.py`, `boatev/parse*.py`, `boatev/page*.py`, `boatev/today.py` は変更しない（既存テストも壊さない）。

## 6. work-item

### W0: 先行受入テスト作成（RED 確認、`tests/test_backtest.py`, `tests/test_backtest_report.py`）
- W1/W2 の実装者とは**別プロセスの `implementer`** にテストだけを作成させ、本体が赤（`ModuleNotFoundError` / `AttributeError`）を確かめる。
- `tests/test_backtest.py`：時系列順・`close_time=None`末尾、実払戻（通常・同着・`F`/`L`返還・`S`外れ・欠場`K`返還・中止返還・同着片側払戻欠落エラー）、資金管理連携（日次損切り・月 1 万円上限・月替わり）、レース決済単位 DD と定額戦略 `max_drawdown_rate=None`、0 ベット月を含む月別集計、ブートストラップ 95%CI（シード再現性・1件/0件・チャンク境界跨ぎテスト）、オッズ帯境界（`50.0` vs `50.0+`）、対数損失比較、比較対象（`flat_all` ≈75%・`boat1`・`market_q` 0件）、ゲート 1 判定境界（`1.05`/`1000`/`0.95`）、ゲート 1 一度だけ実行（`confirm_gate1=False` で 2・既存/破損記録でテスト読込前拒否 1・`O_EXCL` 排他・カスタム期間重複 2・`valid` 回数無制限）、パイプライン統合（スタブ `report_writer`、データ不足/stale/モデル不在で終了 1・`valid` で `test` 期間ファイル不読）、`pickle`/`joblib` 非使用。
- `tests/test_backtest_report.py`：HTML 単体完結・エスケープ・全戦略・公平性注記・対数損失・月別・オッズ帯・ゲート 1 バナー・出所、CSV 4 本、デフォルト `report_writer` を使った `run_backtest` E2E。

### W1: バックテストエンジン・指標・比較対象・ゲート 1 機構（`boatev/backtest.py`）— risk: `mid`
- 4.1〜4.4・4.6 の設計どおり `boatev/backtest.py` を実装し、`tests/test_backtest.py` をすべて通過させる。

### W2: HTML / CSV レポート出力（`boatev/backtest_report.py`）— risk: `mid`
- 4.5・4.6 の設計どおり `boatev/backtest_report.py` を実装し、`tests/test_backtest_report.py` と全テストスイートを通過させる。

### W3: CLI 連携と E2E テスト（`boatev/cli.py`, `tests/test_cli.py`）— risk: `low`
- `boatev/cli.py` の `backtest` サブコマンド実装と `tests/test_cli.py`（`IMPLEMENTED` 更新・引数検証・`--period` 既定補完と併用拒否・`--confirm-gate1`・重複拒否・E2E テスト）を実装・通過させる。

## 7. 本体が行う最終処理

1. 全体差分評価（`code-reviewer`、`gemini-4-neon-xhigh` `--effort xhigh --mode plan`）。
2. 安全な実データ `valid` スモーク確認（`.venv/Scripts/python.exe -m boatev backtest --period valid --config config.yaml` のみ）と結果記録。
3. `.claude/loop/ROADMAP.md` 更新（フェーズ 10 完了、実データ実行可否、フェーズ 11 への申し送り、ゲート 1 実行手順と記録ファイル削除時の注意）。
4. `.claude/loop/s10-backtest/report.md` 作成、`state.md` を `phase: done` に更新。
5. 最終検証ゲート全通過、`agy usage` 確認、`feature/boatev` にコミット＆push、作業ツリークリーンを確認。

## 8. やらないこと

- フェーズ 11（`boatev/today.py`・`bets_log` 永続化）の実装。
- 実データを使ったテスト期間のバックテスト実行、実データの取得・長期 `parse`/`pageparse`/`features`・モデル学習。
- 既存モジュール（`betting`, `blend`, `model`, `train`, `features`, `parse*`, `page*`, `today`）の変更。
- 新パッケージ依存の追加、`pickle`/`joblib` の使用、`main` マージ、`config.yaml` 変更。

## 9. 全体差分評価 R1（`review-code-all-1.md`、REVISE MAJOR 2）への対応（2026-12-13 追記、W4）

4.4・4.5・4.6 のうち、以下の点はこの節が優先する。

### W4: ゲート 1 記録の作成順序とブートストラップ回数の固定（`boatev/backtest.py`, `boatev/cli.py`, `tests/test_backtest.py`, `tests/test_cli.py`）— risk: `mid`

**指摘 1（記録より先にレポートを出している）への対応 — 評価の選択肢 (b) を採り、「記録が確定するまで結果を一切外に出さない」を不変条件にする**
- `run_backtest` の `test` 期間では、シミュレーション後の順序を「出力先 `target_out_dir` の決定 → 判定記録の排他作成（`write_gate1_record_once`）→ レポート出力（`writer_fn`）→ 要約の標準出力」に入れ替える。記録の作成が成功するまで、`writer_fn` の呼び出し・要約の表示・ゲート 1 判定や指標の標準出力を一切行わない。
- 記録の作成に失敗した場合（`OSError`、`O_EXCL` 競合による `Gate1AlreadyExecutedError`、Ctrl-C）は、結果を出さずに終了する（`write_gate1_record_once` が自分の書きかけファイルを消す既存挙動は維持。結果が見えていないので再実行可能でよい）。`O_EXCL` 競合で負けた側は writer を呼ばない。
- 記録の作成に成功した後にレポート出力が失敗・中断しても、**記録は消さない**。終了コード 1（Ctrl-C による中断は既存の体系どおり 130。全体差分評価 R2 の注記を受けて文言を揃えた）で、「判定記録は保存済み（ゲート 1 は実行済みで再実行不可）。判定と指標は記録ファイルにある。レポート出力に失敗: …」の旨と記録のパスを stderr に出す。
- 記録の `reports` 欄は、レポート出力前に決まる予定パスにする。必ず `out_dir`（`target_out_dir` の文字列）を入れ、既定の writer（`backtest_report.write_reports`）のときは `ReportPaths` と同じキー（`html`・`summary_csv`・`monthly_csv`・`odds_bands_csv`・`bets_csv`）で予定パスも入れる（`backtest_report` のファイル名定数から組み立てる）。カスタム `report_writer` のときは `out_dir` だけでよい。
- 却下した案 (a)「テストデータを読む前に実行中の予約記録を作る」：データ不足・features が古い・LightGBM エラーなど、結果を見る前の失敗でもテスト期間を使い切った扱いになり、利用者に記録の手動削除を促すことになる（記録を消す操作を常態化させると、一度だけの担保そのものが弱まる）。「結果が外に出る前に記録が永続化されている」ことが一度だけの実質なので (b) で足りる。
- 追加するテスト（`tests/test_backtest.py`）：
  1. `write_gate1_record_once` が `PermissionError` を送出するようパッチ → 終了 1、writer は呼ばれない、記録も無い、標準出力にゲート 1 判定・回収率が出ていない。パッチを外した次の実行は通常どおり記録できる。
  2. writer が例外を送出 → 終了 1、記録は残る（中身は判定・指標を含む）、次の `confirm_gate1=True` 実行はデータを開く前に終了 1 で拒否される。
  3. 記録が `O_EXCL` 競合で作れない（存在確認の後に別プロセスが作った状況を、`write_gate1_record_once` の直前で記録ファイルを作るパッチで再現）→ writer は呼ばれず終了 1。
  4. 既定の writer で成功したとき、記録の `reports` 欄の予定パスが実際に出力されたファイルと一致する。

**指摘 2（ゲート 1 の CI をブートストラップ 10,000 回以外で確定できる）への対応 — 評価の選択肢 (a) を採る**
- spec「検証」の「レース単位のブートストラップ 10,000 回」に従い、`test` 期間では `bootstrap_resamples == DEFAULT_BOOTSTRAP_RESAMPLES`（10,000）以外を拒否する。
  - `run_backtest`：期間解決の直後、記録の確認・モデル・データの読込より前に `ValueError`（直接呼び出しの不正引数の既存契約どおり）。
  - CLI：`--period test` で `--bootstrap-n` が 10,000 以外なら、`load_config` より前に stderr へ理由を出して終了 2。
  - `valid`・`train`・カスタム期間は従来どおり 1 以上を受け付ける。シードは自由（記録に残る）。
- テスト：`tests/test_backtest.py` の `test` 期間実行（現 L1983 の `bootstrap_resamples=100` など）を既定値（10,000）に変え、`test` 期間で 10,000 以外が拒否されデータも記録も開かれないテストを足す。`tests/test_cli.py` に `--period test --confirm-gate1 --bootstrap-n 1` が終了 2 で設定も読まないテストを足す。既存テストが `test` 期間を 10,000 以外で実行していれば既定値に揃える。
- 却下した案 (b)「`evaluate_gate1` で回数を判定項目に加え、違えば FAIL」：誤指定で一度きりのテスト期間を FAIL として使い切ってしまう。

**壊しうる既存挙動**：`test_gate1_confirm_required_and_execute_once` の `doc["reports"] == {}`（スタブ writer）の期待は `{"out_dir": ...}` に変わる。valid・カスタム期間の挙動、レポートの中身、終了コードの体系（0/1/2/130）は変えない。

**検証ゲート**：ruff check / ruff format --check / pytest（basetemp 回避策コマンド）全通過。
