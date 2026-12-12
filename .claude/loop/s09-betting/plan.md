---
task: s09-betting
status: approved
revision: 1
spec: docs/spec.md「買い目決定と資金管理」「前提と制約」「検証」「実装順序」12
roadmap: .claude/loop/ROADMAP.md フェーズ 9 betting
---

# plan: s09-betting — 買い目決定と資金管理（`boatev.betting`・設定検証・境界値テスト）

## 1. 目的

フェーズ 8（`s08-train-blend`）で得られる合成勝率 $p^*$ と単勝オッズ $o$ から、期待値が閾値を超える艇だけを買いつつ月予算および日次損切りを守る純粋計算モジュール `boatev/betting.py` を実装し、併せて `config.example.yaml` の確定コメント反映と `boatev/config.py` の `betting` / `budget` 設定検証を追加する。
フェーズ 10（`backtest`）およびフェーズ 11（`today`）の双方から同じルール・同じ状態遷移として呼べる設計とし、永続化（`bets_log` 等）はフェーズ 11 の範囲として含めない。

spec の原文（「買い目決定と資金管理」「前提と制約」）:
- `EV_i = p*_i * o_i`、`f_i = k * (p*_i * o_i - 1) / (o_i - 1)`
- 期待値の閾値: `EV >= 1.10`
- 最低勝率: `p* >= 0.05`
- オッズ上限: `50倍以下`
- 1 レースの点数: `最大1点（EVが最大の艇）`
- ケリー係数 `k`: `0.25`
- 1 点の上限: `資金の2%、かつ設定した上限額`（2026-12-10 利用者決定により `1000` 円で確定）
- 最小単位: `100円単位で切り捨て、100円未満なら見送り`
- 月の上限: `月1万円を上限とし、超えたら買い目を出さない`（`CLAUDE.md`：「月の賭け金上限 10,000 円を超える買い目を出さない」、`ROADMAP.md` s01 申し送り：「config は `budget.monthly_yen` が 10,000 を超えても受け付ける → 月 1 万円の上限はコード側でも強制する」）
- 日次の損切り: `当日の損失が月予算の10%に達したら停止`

## 2. 受入基準と検証方法

すべてのテストは合成入力・合成フィクスチャ（設定テストは `tmp_path` 配下）で完結し、ネットワークに出ず、`data/raw/`・`models/`・`reports/`・`config.yaml` に一切触れない。

| ID | 受入基準 | work-item | 検証種別・テスト |
|---|---|---|---|
| AC-1a | 買い目選別：対象艇（欠場・オッズ欠損・p*欠損を除く）から `EV = p* * o >= ev_min (1.10)`、`p* >= p_min (0.05)`、`o <= odds_max (50.0)`、`o > 1.0` を満たす艇のみを残し、1 レース最大 1 点（EV 最大の艇、同値時は決定論的タイブレーク）を選ぶ | W0・W2 | 単体・境界値・性質: `tests/test_betting.py::test_ev_boundary`, `test_p_min_boundary`, `test_odds_max_boundary`, `test_odds_equal_one_refund_safe`, `test_select_highest_ev_single_bet`, `test_tie_break_is_deterministic`, `test_absent_and_missing_values` |
| AC-1b | 賭け金計算と設定検証：`f = kelly * (p*o - 1) / (o - 1)`（k=0.25）に資金を掛け、資金の 2%（`bet_cap_fraction`）と上限額（`bet_cap_yen=1000`）の小さい方で抑え、100 円単位（`unit_yen`）に切り捨て、100 円未満なら見送りとする。`config.example.yaml` の「仮置き」コメントを確定に直し、`config.py` で `betting` / `budget` の範囲・有限値を検証する | W1・W0・W2 | 単体・境界値: `tests/test_config.py`, `tests/test_betting.py::test_kelly_formula_and_caps`, `test_unit_rounding_and_below_min_unit_skip` |
| AC-2a | 月予算上限：月 1 万円（`MONTHLY_BUDGET_HARD_CAP_YEN = 10_000`）を超える買い目を出さない。`config.py` と `BettingRules` の双方で `monthly_yen <= 10_000` を強制し、当月残予算が希望額より少なければ残予算まで切り下げ、残予算が `unit_yen`（100 円）未満なら見送る。月が替われば月間購入額をリセットする | W1・W0・W2 | 単体・境界値・性質: `tests/test_config.py`, `tests/test_betting.py::test_monthly_budget_cap_and_clamping`, `test_monthly_budget_hard_cap_enforced`, `test_month_rollover_resets_spent` |
| AC-2b | 日次損切り：当日の実現損失（`-daily_pnl_yen`）が月予算の 10%（`daily_stop_fraction`、既定 1,000 円）に達した（`>=`）ら以後の当日買い目を停止する（同日中に後続精算で勝っても停止状態をラッチ）。日付が進めば日次損益・停止フラグをリセットし、日付逆行は拒否する | W0・W2 | 単体・境界値・性質: `tests/test_betting.py::test_daily_stop_loss_boundary_and_latch`, `test_daily_stop_decimal_precision`, `test_day_rollover_resets_daily_only`, `test_backwards_date_rejected` |
| AC-3 | 純粋計算・契約・堅牢性：状態オブジェクト非破壊、`decide_bet -> apply_bet -> settle_bet` の複数レース・複数日・月跨ぎ一連遷移、numpy 配列/スカラー入力対応、異常入力（bool 混入・確率範囲外・オッズ `< 1.0`・重複/範囲外艇番・長さ不一致）で `ValueError`、`pickle` / `joblib` 非使用 | W0・W2 | 単体・性質: `tests/test_betting.py::test_input_validation_errors`, `test_numpy_inputs_supported`, `test_pure_state_transitions_multi_day_month`, `test_no_pickle_in_betting` |
| AC-ALL | 検証ゲート（`ruff check .` / `ruff format --check .` / `pytest` with basetemp）全通過、コード評価 APPROVE（W1・W2・全体差分）、ROADMAP 更新、`report.md` 作成、`feature/boatev` コミット＆push・作業ツリークリーン | 全体 | 本体による検証ゲート再実行・別プロセス評価 APPROVE |

## 3. 前提（偵察で確かめた事実）

- [`config.example.yaml`](file:///C:/Users/81901/boatrace/config.example.yaml) L27-38:
  - `betting`: `ev_min: 1.10`, `p_min: 0.05`, `odds_max: 50`, `kelly: 0.25`, `bet_cap_fraction: 0.02`, `bet_cap_yen: 1000  # 仮置き（spec「決めること」）`, `unit_yen: 100`。
  - `budget`: `monthly_yen: 10000`, `daily_stop_fraction: 0.10`。
- [`boatev/config.py`](file:///C:/Users/81901/boatrace/boatev/config.py):
  - `Config` dataclass は L38-46 に `ev_min`〜`daily_stop_fraction` をすでに持つが、`load_config`（L127-135）は型チェックのみで値域（有限・正・`monthly_yen <= 10000` 等）を検証していない。
- [`ROADMAP.md`](file:///C:/Users/81901/boatrace/.claude/loop/ROADMAP.md):
  - L47（s01 申し送り）: 「config は `budget.monthly_yen` が 10,000 を超えても受け付ける → 月 1 万円の上限はコード側でも強制する」。
  - L145（s07 決定 3）: 「`config.example.yaml` の `betting.bet_cap_yen: 1000` は変更なしで確定。」
  - L163（s08 申し送り）: 推論時は `p_star = bm.predict_probs(p, q, groups, mask)`（対象外は `NaN`）で合成勝率 $p^*$ を得る。
- [`boatev/backtest.py`](file:///C:/Users/81901/boatrace/boatev/backtest.py) および [`boatev/today.py`](file:///C:/Users/81901/boatrace/boatev/today.py): どちらも 1 行のスタブ（未実装）。
- [`boatev/cli.py`](file:///C:/Users/81901/boatrace/boatev/cli.py): `backtest`・`today` サブコマンドは `COMMANDS` 登録済み・未実装スタブ（本フェーズの対象外）。

## 4. 仮決めした解釈と設計根拠

1. **「資金 (`bankroll_yen`)」の定義**:
   - 分数ケリーの掛け目 $f \times \text{資金}$ および 1 点上限「資金の 2%（`bet_cap_fraction`）」における「資金」は、現在の運用資金残高 `bankroll_yen: int`（非負整数円）と定義する。
   - `BudgetState.initial(rules, *, bankroll_yen=None)` で `bankroll_yen` を省略したときの既定値は `rules.effective_monthly_yen`（10,000 円）とする。フェーズ 10（`backtest`）で初期資金を固定または別額にする場合、あるいはフェーズ 11（`today`）で当月予算・残高を渡す場合は、`bankroll_yen` 引数（`BudgetState.initial` または `decide_bet(..., bankroll_yen=...)`）で上書きできる。
   - 補足（既定値 10,000 円での数値感）: `bankroll_yen = 10_000` のとき 2% 上限は `200` 円、`bankroll_yen = 50_000` で 2% 上限 = `1,000` 円（`bet_cap_yen` と一致）、それ以上では `bet_cap_yen = 1,000` 円が効く。

2. **「月 1 万円の上限 (`monthly_yen`)」の数え方と二重強制**:
   - 数え方は **カレンダー月 `(YYYY, MM)` ごとの購入総額（`monthly_spent_yen`: 実際に賭けた金額の累計）が `monthly_yen`（最大 10,000 円）を超えないこと** と定義する（損失ではなく購入総額ベース）。
   - 根拠: `docs/spec.md`「賭け金: 月1万円を上限とし、超えたら買い目を出さない」「月1万円・100円単位の実弾（3か月で約300ベット）」および `CLAUDE.md`「月の賭け金上限 10,000 円を超える買い目を出さない」。
   - 返還（`payout_yen == stake_yen`、損益 0）のレースでも既に買い目として発行・購入した金額 `monthly_spent_yen` は戻さない（安全側）。
   - 残予算 `remaining = effective_monthly_yen - monthly_spent_yen` が希望賭け金（ケリー額・上限適用後）未満の場合は、`min(capped, remaining)` に切り下げてから `unit_yen` で切り捨てる。`remaining < unit_yen` のときは買い目を出さず `SKIP_MONTHLY_BUDGET_EXHAUSTED` で見送りとする。
   - 二重強制: `boatev/config.py` の `MONTHLY_YEN_MAX = 10_000` で `config.yaml` 読み込み時に `ConfigError` として拒否するほか、`boatev/betting.py` 側でも `MONTHLY_BUDGET_HARD_CAP_YEN = 10_000` として `BettingRules.__post_init__` で `ValueError` 拒否し、さらに `effective_monthly_yen = min(self.monthly_yen, MONTHLY_BUDGET_HARD_CAP_YEN)` を通じて直接生成でも絶対に 10,000 円を超えないことを保証する。

3. **「日次損切り (`daily_stop_fraction`)」と状態遷移・日付/月替わり**:
   - 停止閾値は `Decimal(effective_monthly_yen) * Decimal(str(daily_stop_fraction))` で厳密計算する（float 乗算 `10000 * 0.07 == 700.0000000000001` による 1 円ズレ回避）。既定値 `10,000 * 0.10 = 1,000` 円。
   - 当日の実現損益 `daily_pnl_yen`（精算時の `payout_yen - stake_yen` の累計）に対し、当日の損失 `-daily_pnl_yen >= threshold`（すなわち `daily_pnl_yen <= -1000`）に達した時点で `daily_stopped = True` にラッチする。
   - 一度 `daily_stopped = True` になったら、同日中は以後のレースで買い目を出さない（同日の後続レース精算で勝ちが増えて損失が閾値未満に戻っても、その日の停止は解除しない）。
   - 状態の受け渡しは不変 dataclass `BudgetState` と純粋関数 `advance_date` / `decide_bet` / `apply_bet` / `settle_bet` で行う。
     - `advance_date(state, race_date, rules)`:
       - `race_date < state.current_date` は `ValueError`（時系列逆転を禁止）。
       - `state.current_date is None` または同日: 日次・月次カウンタは維持（`current_date=race_date` に更新）。
       - 同じ年月で別の日（`race_date > state.current_date`）: `daily_pnl_yen=0`, `daily_stopped=False` にリセットし、`monthly_spent_yen` は引き継ぐ。
       - 異なる年月（月跨ぎ）: `monthly_spent_yen=0`, `daily_pnl_yen=0`, `daily_stopped=False` をすべてリセットする。
   - 永続化（`bets_log` Parquet 読み書き等）はフェーズ 11 のスコープであり、本フェーズでは扱わない。

4. **`boatev/betting.py` の公開 API 設計**:
   - 定数:
     - `MONTHLY_BUDGET_HARD_CAP_YEN = 10_000`
     - `VALID_BOATS = (1, 2, 3, 4, 5, 6)`
     - 見送り理由定数: `SKIP_DAILY_STOP_LOSS = "daily_stop_loss"`, `SKIP_MONTHLY_BUDGET_EXHAUSTED = "monthly_budget_exhausted"`, `SKIP_NO_VALID_RUNNERS = "no_valid_runners"`, `SKIP_NO_QUALIFYING_CANDIDATE = "no_qualifying_candidate"`, `SKIP_BELOW_MIN_UNIT = "below_min_unit"`, `SKIP_REASONS = (...)`
   - データクラス（すべて `frozen=True`）:
     - `BettingRules(ev_min=1.10, p_min=0.05, odds_max=50.0, kelly=0.25, bet_cap_fraction=0.02, bet_cap_yen=1000, unit_yen=100, monthly_yen=10000, daily_stop_fraction=0.10)`:
       - `__post_init__` で型（`bool` 拒否）・有限値・範囲（`ev_min >= 1.0`, `0.0 <= p_min <= 1.0`, `odds_max > 1.0`, `0.0 < kelly <= 1.0`, `0.0 < bet_cap_fraction <= 1.0`, `bet_cap_yen >= 1`, `unit_yen >= 1`, `1 <= monthly_yen <= MONTHLY_BUDGET_HARD_CAP_YEN`, `0.0 < daily_stop_fraction <= 1.0`）を検証し不正なら `ValueError`。
       - プロパティ `effective_monthly_yen -> int`, `daily_stop_loss_yen -> Decimal`, クラスメソッド `from_config(cfg: Config) -> BettingRules`。
     - `CandidateBet(boat: int, p_star: float, odds: float, ev: float)`
     - `BudgetState(bankroll_yen: int, current_date: dt.date | None = None, monthly_spent_yen: int = 0, daily_pnl_yen: int = 0, daily_stopped: bool = False)`:
       - `__post_init__` で `bool` 拒否、`dt.datetime` 拒否、`bankroll_yen >= 0`、`monthly_spent_yen >= 0`、`current_date is None` のときは `monthly_spent_yen == 0 and daily_pnl_yen == 0 and not daily_stopped` を検証。
       - クラスメソッド `initial(rules: BettingRules, *, bankroll_yen: int | None = None) -> BudgetState`。
     - `BetDecision(should_bet: bool, boat: int | None, stake_yen: int, p_star: float | None = None, odds: float | None = None, ev: float | None = None, kelly_f: float | None = None, reason: str | None = None)`
   - 計算・決定・状態遷移関数:
     - `kelly_fraction(p_star: float, odds: float, kelly: float) -> float`:
       - 検証（`bool` 拒否、有限、`0.0 <= p_star <= 1.0`、`odds >= 1.0`、`0.0 < kelly <= 1.0`）。
       - `odds <= 1.0` または `p_star * odds <= 1.0` なら `0.0`。それ以外は `kelly * (p_star * odds - 1.0) / (odds - 1.0)`。
     - `select_candidate(boats, p_star, odds, rules, *, mask=None) -> CandidateBet | None`:
       - `boats`, `p_star`, `odds`（および指定時 `mask`）の要素数が一致しなければ `ValueError`。
       - 有効判定: `mask` ありなら `bool(mask[i])` が True で、かつ `p_star[i]` と `odds[i]` が `None` でなく `NaN` でもない行を有効とする（欠場艇・未取得オッズを安全に除外）。
       - 有効行については厳格検証: `boat` が `1..6` の整数（`bool`/`np.bool_` や小数は `ValueError`）で同一レース内重複なし、`p_star` が有限かつ `[0.0, 1.0]`、`odds` が有限かつ `>= 1.0`（`inf` や `< 1.0` は例外で検出しサイレントに握りつぶさない）。
       - 候補条件: `p_star >= rules.p_min` かつ `odds <= rules.odds_max` かつ `odds > 1.0` かつ `ev = p_star * odds >= rules.ev_min`。
       - 最大 EV の 1 艇を返す。同値時の決定論的タイブレークは `(ev, p_star, -boat)`（EV 最大 → 勝率高い方 → 艇番若い方）。候補 0 件なら `None`。
     - `compute_stake_yen(p_star, odds, bankroll_yen, rules, *, remaining_monthly_yen=None) -> tuple[int, float]`:
       - `bankroll_yen`（非負有限数、`bool` 拒否）と `remaining_monthly_yen`（指定時は非負整数、`bool` 拒否）を検証。
       - `f = kelly_fraction(p_star, odds, rules.kelly)`。
       - `raw_kelly = float(bankroll_yen) * f`、`cap_frac = float(Decimal(str(bankroll_yen)) * Decimal(str(rules.bet_cap_fraction)))`。
       - `capped = min(raw_kelly, cap_frac, float(rules.bet_cap_yen))`。
       - `remaining_monthly_yen` が与えられたら `capped = min(capped, float(min(remaining_monthly_yen, MONTHLY_BUDGET_HARD_CAP_YEN)))`。
       - `stake_yen = (math.floor(capped) // rules.unit_yen) * rules.unit_yen`（`capped <= 0` なら `0`）。`(stake_yen, f)` を返す。
     - `advance_date(state: BudgetState, race_date: dt.date, rules: BettingRules) -> BudgetState`
     - `is_daily_stopped(state: BudgetState, rules: BettingRules) -> bool`
     - `remaining_monthly_yen(state: BudgetState, rules: BettingRules) -> int`
     - `decide_bet(boats, p_star, odds, *, rules: BettingRules, state: BudgetState, race_date: dt.date, mask=None, bankroll_yen: int | None = None) -> BetDecision`:
       - 入力 `state` は変更しない。最初に `advanced = advance_date(state, race_date, rules)` を評価し、以下の順で判定する:
         1. `is_daily_stopped(advanced, rules)` → 見送り（`SKIP_DAILY_STOP_LOSS`）
         2. `remaining_monthly_yen(advanced, rules) < rules.unit_yen` → 見送り（`SKIP_MONTHLY_BUDGET_EXHAUSTED`）
         3. ランナー正規化・検証の結果、有効艇が 0 艇なら見送り（`SKIP_NO_VALID_RUNNERS`）
         4. `select_candidate(...)` が `None` なら見送り（`SKIP_NO_QUALIFYING_CANDIDATE`）
         5. `compute_stake_yen(...)` で `stake_yen < rules.unit_yen` なら見送り（`SKIP_BELOW_MIN_UNIT`、このとき候補の `p_star`/`odds`/`ev`/`kelly_f` は診断情報として保持し、`boat=None, stake_yen=0`）
         6. `BetDecision(should_bet=True, boat=cand.boat, stake_yen=stake_yen, p_star=cand.p_star, odds=cand.odds, ev=cand.ev, kelly_f=kelly_f, reason=None)`
     - `apply_bet(state: BudgetState, race_date: dt.date, decision: BetDecision, rules: BettingRules) -> BudgetState`:
       - `advanced = advance_date(state, race_date, rules)`。`not decision.should_bet` なら `advanced` をそのまま返す。
       - `decision.should_bet` のとき: `is_daily_stopped` なら `ValueError`、`decision.stake_yen` が `unit_yen` の正の整数倍かつ `<= rules.bet_cap_yen` かつ `advanced.monthly_spent_yen + decision.stake_yen <= rules.effective_monthly_yen` でなければ `ValueError`。`monthly_spent_yen` を加算した新しい `BudgetState` を返す。
     - `settle_bet(state: BudgetState, race_date: dt.date, stake_yen: int, payout_yen: int, rules: BettingRules) -> BudgetState`:
       - `stake_yen >= 0`・`payout_yen >= 0`（`int`、ただし `bool` 拒否）を検証し、`advanced = advance_date(state, race_date, rules)`。
       - `net_pnl = payout_yen - stake_yen`、`new_bankroll = max(0, advanced.bankroll_yen + net_pnl)`、`new_daily_pnl = advanced.daily_pnl_yen + net_pnl`。
       - `stopped = advanced.daily_stopped or (Decimal(-new_daily_pnl) >= rules.daily_stop_loss_yen)` として新しい `BudgetState` を返す。

5. **`boatev/config.py` と `config.example.yaml` の更新**:
   - `config.example.yaml` L33 の `# 仮置き（spec「決めること」）` を `# 2026-12-10 確定（spec「決めること」）` に直す。
   - `boatev/config.py` に `MONTHLY_YEN_MAX = 10_000` を追加し、`load_config` で `betting.*`・`budget.*` の全 9 項目について有限値・値域（`monthly_yen` は `1 <= monthly_yen <= 10000` 等）を検証して違反時に `ConfigError` を送出する。既存の `tests/test_config.py` はすべて合格する見込み（`config.example.yaml` の値が範囲内のため）。

## 5. 制約・不変条件

- spec・CLAUDE.md・ブリーフの不変条件: `pathlib` 使用、テストはネットワークに出ない、pickle/joblib 不使用、取得コマンド不実行、`data/raw/` 読み書き禁止、長期 `parse` / `pageparse` / `features` 不実行、テスト期間（2025-07〜2026-06）での学習・評価・バックテスト禁止、フェーズ 10（`backtest`）およびフェーズ 11（`today`）未着手、main マージ禁止、`config.yaml` 非変更、非昇格端末＋`--basetemp` 実行。
- 新しい外部依存は追加しない（Python 標準ライブラリ `math`, `decimal`, `datetime`, `dataclasses` のみ使用、加えてテストでは既存の `numpy` も入力互換性確認に使う）。
- `boatev/blend.py`, `boatev/model.py`, `boatev/train.py`, `boatev/features.py`, `boatev/parse*.py`, `boatev/page*.py`, `boatev/backtest.py`, `boatev/today.py`, `boatev/cli.py` は変更しない。

## 6. work-item

### W1: 設定値の確定コメントと `config.py` の `betting` / `budget` 検証補強（`config.example.yaml`, `boatev/config.py`, `tests/test_config.py`）— risk: `low`
- `config.example.yaml`: L33 の `bet_cap_yen: 1000` のコメントから `仮置き` を外し、`# 2026-12-10 確定（spec「決めること」）` に変更。
- `boatev/config.py`: `MONTHLY_YEN_MAX = 10_000` を追加し、`load_config` 内で `betting.ev_min`（有限 `>= 1.0`）、`p_min`（有限 `0.0..1.0`）、`odds_max`（有限 `> 1.0`）、`kelly`（有限 `0.0 < x <= 1.0`）、`bet_cap_fraction`（有限 `0.0 < x <= 1.0`）、`bet_cap_yen`（`>= 1`）、`unit_yen`（`>= 1`）、`budget.monthly_yen`（`1 <= x <= MONTHLY_YEN_MAX`）、`daily_stop_fraction`（有限 `0.0 < x <= 1.0`）を検証し、違反は `ConfigError` を送出する。
- `tests/test_config.py`: 正常境界値・不正値（`monthly_yen=10001`, `0`, 負数、NaN/inf、範囲外確率等）および `config.example.yaml` の確定コメント検証を追加。
- 壊しうる既存挙動: `load_config` を使う既存テスト（`tests/test_config.py` 等）。`config.example.yaml` の既定値はすべて新検証を満たすため既存テストは維持される。

### W0: 受入テスト・境界値テスト先行作成（RED 確認、`tests/test_betting.py`）
- W1 の承認後、W2 の実装とは**別プロセスの `implementer`** により `tests/test_betting.py` のみを作成し（`boatev/betting.py` は作らない）、統括役が `pytest tests/test_betting.py` を実行して赤（FAIL / `ModuleNotFoundError`）を確かめる。
- カバーするテスト項目（AC-1a・AC-1b・AC-2a・AC-2b・AC-3）:
  - `test_ev_boundary`: EV ちょうど `1.10`（採用）vs `1.10 - 1e-9`（見送り）
  - `test_p_min_boundary`: `p*` ちょうど `0.05`（採用）vs `0.0499999`（高 EV でも見送り）
  - `test_odds_max_boundary`: `odds` ちょうど `50.0`（採用）vs `50.1`（高 EV でも見送り）
  - `test_odds_equal_one_refund_safe`: `odds == 1.0`（元返し）でゼロ除算せず見送り
  - `test_select_highest_ev_single_bet`: 条件を満たす中で EV 最大の 1 艇のみ選択、条件外の高 EV 艇を無視
  - `test_tie_break_is_deterministic`: 同 EV・同確率時の決定論的選択（入力順非依存）
  - `test_absent_and_missing_values`: `mask=False`・`odds=None/NaN`・`p*=None/NaN` 除外、全欠場・空配列で `no_valid_runners`
  - `test_kelly_formula_and_caps`: ケリー式厳密一致、資金 2% 上限張り付き（資金 10,000 円→200 円）、1,000 円上限張り付き（資金 100,000 円→1,000 円）、両上限交点（資金 50,000 円→1,000 円）
  - `test_unit_rounding_and_below_min_unit_skip`: 99.9→見送り（`below_min_unit`、診断値保持）、100.0→100、199.9→100、200.0→200、資金 0/4900→見送り
  - `test_monthly_budget_cap_and_clamping`: 累計 9,800 円＋希望 500 円→残額 200 円へ切り下げ、累計 9,950 円→残 50 円 `< 100` 円で見送り（`monthly_budget_exhausted`）、累計 10,000 円ちょうど停止、返還（`payout == stake`）は購入額を戻さない
  - `test_monthly_budget_hard_cap_enforced`: `BettingRules(monthly_yen=10001)` 拒否、`apply_bet` 超過拒否
  - `test_month_rollover_resets_spent`: 月替わりで `monthly_spent_yen` / `daily_pnl_yen` / `daily_stopped` リセット
  - `test_daily_stop_loss_boundary_and_latch`: 損失 900 円（継続）、損失ちょうど 1,000 円（停止 `daily_stop_loss`）、損失 1,200 円（停止）、同日中の後続勝ち精算後も停止ラッチ維持
  - `test_daily_stop_decimal_precision`: `monthly_yen=10000, daily_stop_fraction=0.07` で損失 700 円ちょうどで停止（浮動小数誤差なし）
  - `test_day_rollover_resets_daily_only`: 翌日同月で `daily_pnl_yen`/`daily_stopped` リセット・`monthly_spent_yen` 維持
  - `test_backwards_date_rejected`: 過去日付への遷移で `ValueError`
  - `test_input_validation_errors`: `bool`・確率範囲外・オッズ `< 1.0`・`inf`・重複/範囲外艇番・長さ不一致で `ValueError`
  - `test_numpy_inputs_supported`: `np.int32` / `np.float64` / `np.bool_` 配列入力の動作確認
  - `test_pure_state_transitions_multi_day_month`: `decide_bet -> apply_bet -> settle_bet` の複数日・月跨ぎ一連実行と元 `BudgetState` 非破壊、`BettingRules.from_config` 連携
  - `test_no_pickle_in_betting`: `boatev/betting.py` に `pickle` / `joblib` が含まれないこと

### W2: `boatev/betting.py` の実装と境界値テスト緑化（`boatev/betting.py`, `tests/test_betting.py` 補足可）— risk: `mid`
- 4 節の設計どおり `boatev/betting.py` を実装し、W0 で作成した受入・境界値テストをすべて通過させる（W0 の受入アサーションは弱めない・改変しない）。
- 壊しうる既存挙動: なし（新規モジュール）。

## 7. 本体が行う最終処理

1. 全体差分評価（`code-reviewer`, `gemini-4-neon-xhigh`, `--mode plan`）。
2. `.claude/loop/ROADMAP.md` 更新（フェーズ 9 完了、資金・月 1 万円上限・日次損切りの定義、フェーズ 10・11 への申し送り）。
3. `.claude/loop/s09-betting/report.md` 作成（「プロンプト / 変更 / 検証」の 3 部構成）、`state.md` を `phase: done` に更新。
4. 最終検証ゲート（`ruff check .`、`ruff format --check .`、`pytest` with basetemp）全通過および `agy usage` 確認。
5. `feature/boatev` にコミット＆push、作業ツリークリーンを確認。

## 8. やらないこと

- フェーズ 10（`boatev/backtest.py`・`boatev backtest` CLI）およびフェーズ 11（`boatev/today.py`・`boatev today` CLI・`bets_log` 永続化）の実装。
- `boatev/cli.py`, `boatev/blend.py`, `boatev/model.py`, `boatev/train.py`, `boatev/features.py`, `boatev/parse*.py`, `boatev/page*.py` の変更。
- 実データを使った買い目生成、取得コマンド実行、`data/raw/` の読み書き、テスト期間の実行。
- `pickle` / `joblib` の使用、`main` へのマージ、`config.yaml` の変更。
