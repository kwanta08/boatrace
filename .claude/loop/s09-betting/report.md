---
task: s09-betting
date: 2026-12-12
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 759853b）
---

# 完了報告 — s09-betting（フェーズ 9：買い目決定と資金管理）

## プロンプト

`.claude/loop/s09-betting/brief.md` および再開指示に基づき、`autonomous-dev-loop` スキル（通常コース、plan 評価・実装・コード評価を別プロセス `agy -p`、評価役 `--mode plan` で実行）に従って以下を完了する。

- 事前・再開確認：`.venv/Scripts/python.exe` で `ruff check .`、`ruff format --check .`、`pytest`（`--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s09`）を実行し、開始ベースライン（`775 passed, 1 skipped`）→ W1 承認後（`858 passed, 1 skipped`）→ 再開時の W0 受入テスト RED 状態（`tests/test_betting.py` 未実装エラー `ModuleNotFoundError: No module named 'boatev.betting'`、`--ignore=tests/test_betting.py` で `858 passed, 1 skipped`）を確認してから W2 へ進む。
- フェーズ 9（`betting`、spec「買い目決定と資金管理」「前提と制約」・実装順序 12）：
  1. 合成勝率 $p^*$ とオッズ $o$ から、`EV = p* × o >= 1.10`、`p* >= 0.05`、`o <= 50`、1 レース最大 1 点（EV 最大の艇）で買い目を選別する。
  2. ケリー係数 $k = 0.25$（$f = k (p^* o - 1) / (o - 1)$）、1 点上限（資金の 2% かつ 1,000 円）、100 円単位切り捨て・100 円未満見送りを実装する。
  3. 月 1 万円の上限（カレンダー月の購入総額が 10,000 円を超えない。`config.py` と `betting.py` の双方で強制）および日次損切り（当日の実現損失が月予算の 10% に達したら当日停止ラッチ）を純粋計算と不変状態の受け渡しとして実装する。
  4. `config.example.yaml` の `bet_cap_yen: 1000` の「仮置き」コメントを確定表記へ更新し、`boatev/config.py` に `betting` / `budget` 設定の値域・有限値検証を追加する。
  5. 境界値テストを網羅する（実データでの買い目生成は段階 1・2 モデル未学習のため行わず、合成フィクスチャで検証する）。
- 不変条件：`boatev` 取得コマンド不実行、`data/raw/` 読み書き禁止、長期分の `parse`/`pageparse`/`features` 不実行、テスト期間（2025-07-01〜2026-06-30）での学習・評価・バックテスト禁止、フェーズ 10・11 未着手、`pickle` / `joblib` 不使用、main マージ禁止、`config.yaml` 非変更、非昇格端末＋`--basetemp` 実行。
- 完了条件：受入基準達成、検証ゲート全通過、コード評価（W1・W2・全体差分）APPROVE、`.claude/loop/ROADMAP.md` 更新、本レポート作成、`feature/boatev` へのコミット＆push（作業ツリークリーン）。

## 変更

plan は評価 1 周（[`review-plan-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-plan-1.md) APPROVE［BLOCKER 0 / MAJOR 0］）を経て承認し、W1 → W0（別プロセスによる受入テスト先行作成・RED 確認）→ W2（`boatev/betting.py` 実装・GREEN 確認）を直列で実施したあと、全体差分の結合評価（[`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-all-1.md) APPROVE）を通した。

- **W1: 設定確定コメントと `config.py` の `betting` / `budget` 検証補強**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で [`review-code-W1-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-W1-1.md) APPROVE［BLOCKER 0 / MAJOR 0 / 既存 1］）
  - [`config.example.yaml`](file:///C:/Users/81901/boatrace/config.example.yaml)：`betting.bet_cap_yen: 1000` のコメントを `# 2026-12-10 確定（spec「決めること」）` へ更新。
  - [`boatev/config.py`](file:///C:/Users/81901/boatrace/boatev/config.py)：`MONTHLY_YEN_MAX = 10_000` を追加し、`load_config` で `betting.*`・`budget.*` 全 9 項目の有限値・整数・`bool` 拒否・値域（`1 <= monthly_yen <= MONTHLY_YEN_MAX` 等）を検証して違反時に `ConfigError` を送出。
  - [`tests/test_config.py`](file:///C:/Users/81901/boatrace/tests/test_config.py)：確定コメント検証・正常境界・範囲外・非有限・型不正のテスト 83 ケースを追加（既存テスト無改変）。

- **W0: 受入・境界値・性質テストの先行作成（RED 確認）**（implementer `gemini-4-carbon-medium`、2026-12-11 クォータ停止前に作成完了・2026-12-12 再開時に本体で RED 確認）
  - [`tests/test_betting.py`](file:///C:/Users/81901/boatrace/tests/test_betting.py)（L1-1051、21 本）：EV / $p^*$ / オッズ上限境界、元返し安全、最大 EV 1 点選別、決定論的タイブレーク、欠場・欠損処理、ケリー式と 2% / 1,000 円上限、100 円単位切り捨てと診断値保持、月 1 万円上限・残予算切り下げ・返還非減算・ハードキャップ強制・月替わりリセット、日次損切り 10% 境界・同日ラッチ・`Decimal` 精度・日替わり・日付逆行拒否、異常入力拒否、numpy 配列/スカラー対応、非破壊状態遷移、`random.Random(42)` 合成レース列不変条件、`pickle` / `joblib` 非使用を先行定義。

- **W2: `boatev/betting.py` 実装と境界値テスト緑化**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で [`review-code-W2-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-W2-1.md) APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］）
  - [`boatev/betting.py`](file:///C:/Users/81901/boatrace/boatev/betting.py)（新規 691 行、標準ライブラリ＋`boatev.config.Config` のみ、`pickle` / `joblib` 不使用）：
    - 定数：`MONTHLY_BUDGET_HARD_CAP_YEN = 10_000`、`VALID_BOATS = (1, 2, 3, 4, 5, 6)`、見送り理由定数 `SKIP_REASONS`（5 種）。
    - 不変 dataclass（`frozen=True`）：`BettingRules`（`effective_monthly_yen`, `daily_stop_loss_yen`, `from_config`）、`CandidateBet`、`BudgetState`（`initial`）、`BetDecision`。
    - 純粋計算・状態遷移関数：`kelly_fraction`（`Decimal` 演算）、`select_candidate`（`Decimal` による EV 比較と `(ev_dec, p_dec, -boat)` タイブレーク）、`compute_stake_yen`（`Decimal` 乗算・各上限と残予算クランプ・`unit_yen` 切り捨て）、`advance_date`・`is_daily_stopped`・`remaining_monthly_yen`・`decide_bet`・`apply_bet`・`settle_bet`。
  - [`tests/test_betting.py`](file:///C:/Users/81901/boatrace/tests/test_betting.py)（L1054-1140）：W0 の 21 本を 1 行も改変せず、末尾に `test_supplementary_state_and_validation_edges`（手動構築状態のラッチ引き継ぎ・残予算非負・早期 `bankroll_yen` 検証・`apply_bet` 検証・numpy スカラー正規化）1 本を追加して計 22 本とし全緑化。

- **全体記録・申し送り**：[`ROADMAP.md`](file:///C:/Users/81901/boatrace/.claude/loop/ROADMAP.md)・[`state.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/state.md) を更新し、全体差分評価（`gemini-4-neon-xhigh`、[`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-all-1.md)）で `APPROVE` を取得。

## 検証

### 1. ベースライン・再開時 RED 確認
- **開始時点（2026-12-11）**: `ruff check .` exit 0 / `ruff format --check .` 165 files formatted exit 0 / `pytest` **`775 passed, 1 skipped in 54.17s`**
- **W1 後（2026-12-11）**: `pytest` **`858 passed, 1 skipped`**
- **再開時確認（2026-12-12、W0 完了・W2 未実装状態）**:
  - `ruff check .` → exit 1（未作成 `boatev.betting` に伴う `tests/test_betting.py:3:1` の `I001` 1 件のみ）
  - `ruff format --check .` → `170 files already formatted`（exit 0）
  - `pytest`（全体）→ exit 2（`tests/test_betting.py` の `ModuleNotFoundError: No module named 'boatev.betting'` のみ）
  - `pytest --ignore=tests/test_betting.py` → **`858 passed, 1 skipped in 70.64s`**（exit 0、`state.md` と完全一致）

### 2. W2 後・全体コード検証ゲート
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `171 files already formatted`（exit 0）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s09` → **`880 passed, 1 skipped in 56.74s`**（exit 0、`tests/test_betting.py` 22 passed。1 skipped は既存の `tests/test_precheck.py` の `b261001.lzh` 不在）

### 3. 別プロセス評価結果
- [`review-plan-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-plan-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0）
- [`review-code-W1-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-W1-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 1）
- [`review-code-W2-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-W2-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 0）
- [`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s09-betting/review-code-all-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 1）

### 4. 最終検証ゲート（ドキュメント・ROADMAP 更新後）
- 最終コミット直前に `.venv/Scripts/python.exe -m ruff check .`・`ruff format --check .`・`pytest`（`boatev-pytest-base-s09`）を再実行して全通過を確認し、`feature/boatev` へコミット＆push、作業ツリークリーンを確認。
