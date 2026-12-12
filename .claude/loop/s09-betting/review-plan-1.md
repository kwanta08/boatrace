VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1a: 買い目選別（欠場・欠損除外、`EV >= 1.10`、`p* >= 0.05`、`1.0 < o <= 50.0`、1 レース最大 1 点・EV 最大・決定論的タイブレーク） | W0・W2 | `tests/test_betting.py::test_ev_boundary`, `test_p_min_boundary`, `test_odds_max_boundary`, `test_odds_equal_one_refund_safe`, `test_select_highest_ev_single_bet`, `test_tie_break_is_deterministic`, `test_absent_and_missing_values`（単体・境界値・性質） | OK |
| AC-1b: 賭け金計算と設定検証（ケリー `k=0.25`、資金 2% と 1,000 円上限、100 円単位切り捨て・100 円未満見送り、`config.example.yaml` 確定コメント、`config.py` 値域・有限値検証） | W1・W0・W2 | `tests/test_config.py`, `tests/test_betting.py::test_kelly_formula_and_caps`, `test_unit_rounding_and_below_min_unit_skip`（単体・境界値） | OK |
| AC-2a: 月予算上限（月 1 万円ハードキャップを `config.py`・`betting.py` 双方で強制、残予算切り下げ・残予算 `< 100` 円見送り、月跨ぎリセット） | W1・W0・W2 | `tests/test_config.py`, `tests/test_betting.py::test_monthly_budget_cap_and_clamping`, `test_monthly_budget_hard_cap_enforced`, `test_month_rollover_resets_spent`（単体・境界値・性質） | OK |
| AC-2b: 日次損切り（当日実現損失が月予算の 10% 到達で当日停止ラッチ、同日後続勝ち精算でも維持、日付進みでリセット、日付逆行拒否） | W0・W2 | `tests/test_betting.py::test_daily_stop_loss_boundary_and_latch`, `test_daily_stop_decimal_precision`, `test_day_rollover_resets_daily_only`, `test_backwards_date_rejected`（単体・境界値・性質） | OK |
| AC-3: 純粋計算・契約・堅牢性（状態非破壊、`decide_bet -> apply_bet -> settle_bet` 複数日・月跨ぎ遷移、numpy 入力対応、異常入力 `ValueError`、`pickle`/`joblib` 非使用） | W0・W2 | `tests/test_betting.py::test_input_validation_errors`, `test_numpy_inputs_supported`, `test_pure_state_transitions_multi_day_month`, `test_no_pickle_in_betting`（単体・性質） | OK |
| AC-ALL: 検証ゲート全通過、コード評価・全体差分評価 APPROVE、ROADMAP 更新、`report.md` 作成、`feature/boatev` コミット＆push・作業ツリークリーン | 全体（第 7 節） | `ruff check .` / `ruff format --check .` / `pytest`（`--basetemp` 分離）、別プロセス評価 APPROVE | OK |

## 指摘

（なし。BLOCKER・MAJOR ともに 0 件）

### 確認した事項の補足（実装着手を止めない確認記録）

- **仕様・数式・仮決めの整合**: `docs/spec.md`「買い目決定と資金管理」（L134-153）・「前提と制約」（L25, L27）・「検証」（L179, L183）、`CLAUDE.md`（L28-32）、`ROADMAP.md`（L35, L47, L145, L163）とすべて整合している。「資金（`bankroll_yen`、既定 `effective_monthly_yen`、引数上書き可）」「月 1 万円上限（カレンダー月ごとの購入総額ベース・返還は戻さない安全側・`config.py` と `betting.py` の二重強制）」「日次損切り（`Decimal` 厳密計算・同日ラッチ・日付逆行拒否）」の解釈はいずれも仕様原文と矛盾せず、フェーズ 10（`backtest`：必要に応じ `select_candidate` / `compute_stake_yen` 単体利用も可）とフェーズ 11（`today`：状態遷移＋永続化）の両方から流用できる粒度になっている。
- **実在する前提と既存コードへの影響**:
  - `config.example.yaml` L27-38（L33 `bet_cap_yen: 1000  # 仮置き（spec「決めること」）` を含む）、`boatev/config.py` L38-46・L127-135、`tests/test_config.py`、`boatev/blend.py`（`mask=False` が `NaN` の `float64` 1 次元配列出力）、`boatev/cli.py`（`backtest` / `today` スタブ）、`boatev/backtest.py`・`boatev/today.py`（1 行スタブ）をすべて実ファイルで確認し、plan 第 3 節の記述と齟齬なし。
  - `git grep` で `tests/` 全体の `load_config` 呼び出しを確認し、全テストが `config.example.yaml` 基準（`betting` / `budget` に範囲外値を設定するテストなし）であるため、W1 の `load_config` 値域検証追加で既存テストを壊さないことを確認した。
- **不変条件とスコープ**: `state.md`・`brief.md` の不変条件（取得コマンド不実行、`data/raw/` 非接触、長期処理不実行、テスト期間不実行、フェーズ 10・11 未着手、`pickle` 非使用、`main` 非マージ、`config.yaml` 非変更、非昇格端末＋`--basetemp`）が第 5・7・8 節および `test_no_pickle_in_betting` に反映されている。W1 → W0（別プロセス RED 確認）→ W2（GREEN）の分割順序も妥当。
- **W0・W2 実装時の小留意点（手戻り防止の参考、MAJOR 未満）**:
  - `is_daily_stopped(state, rules)` は `state.daily_stopped or (Decimal(-state.daily_pnl_yen) >= rules.daily_stop_loss_yen)` とし、`settle_bet` でも `is_daily_stopped(advanced, rules)` を引き継ぐと、手動構築した `BudgetState` でも停止判定が一貫する。
  - `remaining_monthly_yen(state, rules)` は `max(0, rules.effective_monthly_yen - state.monthly_spent_yen)` として非負を保証しておくと、月途中に `rules.monthly_yen` を下げたケースでも安全。
  - `decide_bet` の明示 `bankroll_yen` 引数の検証（`bool`・負数・非有限の拒否）を早期リターン前に行うか、`apply_bet` で `decision.should_bet=True` 時の `decision.boat in VALID_BOATS` と `stake_yen` の `bool` 拒否も入れておくと堅牢。
  - `compute_stake_yen` で `numpy` スカラー（`np.integer` / `np.floating`）を受ける場合、`int`/`float` へ正規化してから `Decimal(str(...))` に渡すと型差による挙動ブレを防げる。
  - W0/W2 に、固定シードのランダムレース列（複数月・複数日・欠場・払戻・返還混在）で「月累計購入額 ≤ 10,000 円」「1 点上限・100 円単位」「日次損切り後の買い目 0」「入力順不変」を一括検証するテストを 1 本足しておくと、性質テストとしての網羅性がさらに高まる。

## 確認できなかったこと

- リポジトリ外／git 管理外の `config.yaml` の実値 — 不変条件（`config.yaml` 非変更）およびテスト分離方針に従い `config.example.yaml` と `boatev/config.py` のみ確認した（手元 `config.yaml` に範囲外値があれば W1 後に `ConfigError` となるが、仕様どおりの挙動）。
- `data/raw/`・`data/processed/`・`models/` の実データ状態 — 不変条件（長期取得 `BoatEvFetchLong` 実行中につき `data/raw/` 読み書き禁止、テスト期間不読、段階 1・2 未学習のため実データでの買い目生成なし）に従い参照していない。
