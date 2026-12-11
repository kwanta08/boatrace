---
task: s08-train-blend
date: 2026-12-11
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 b6d7e46）
---

# 完了報告 — s08-train-blend（フェーズ 8：Benter 方式オッズ合成）

## プロンプト

`.claude/loop/s08-train-blend/brief.md` および起動指示に基づき、`autonomous-dev-loop` スキル（通常コース、plan 評価・実装・コード評価を別プロセス `agy -p`、評価役 `--mode plan` で実行）に従って以下を完了する。

- 事前確認：`.venv/Scripts/python.exe` で `ruff check .`、`ruff format --check .`、`pytest`（`--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s08`）を再実行し、開始ベースライン `752 passed / 1 skipped` を確認してから着手する。
- フェーズ 8（`train-blend`、spec「モデル」段階 2・実装順序 11）：
  1. 段階 1 勝率 $p$ と単勝オッズから出す市場勝率 $q$（欠場艇を除いて `1/o` を合計 1 に正規化）を対数重み付け合成する（$p^* \propto p^\alpha \cdot q^\beta$ をレース内で正規化）。検証期間で条件付き最尤推定により $\alpha, \beta$ を推定する。
  2. 合成後・モデル単体・市場だけの対数損失を比較表（標準出力および JSON）に出力する（同じ検証期間で推定した後の値であり楽観側に偏る旨を明示）。
  3. $\alpha, \beta$ を JSON 保存する（pickle 不使用、段階 1 の `model_sha256` と紐付け）。
  4. 既存の `boatev train` コマンドに段階 2 を統合する（検証期間の `odds_win` のみ読み込み、データ不足時は段階 1 の成果物を壊さず明示して終わる）。
- データの現実：実データの検証期間オッズおよび段階 1 モデルは未生成のため、実装と合成フィクスチャでのテストを主目的とし、実データでの段階 2 推定はデータ不足時に「データ不足で未実施」と明記する（期間をずらさない）。
- 不変条件：`boatev` 取得コマンド不実行、`data/raw/` 読み書き禁止、長期分の `parse`/`pageparse`/`features` 不実行、`odds_win` は検証期間のみ読込（テスト期間不読）、テスト期間での学習・評価禁止、フェーズ 9 未着手、pickle 不使用、非昇格端末での実行、main マージ禁止。
- 完了条件：受入基準達成、検証ゲート全通過、コード評価 APPROVE、`.claude/loop/ROADMAP.md` 更新、本レポート作成、`feature/boatev` へのコミット＆push（作業ツリークリーン）。

## 変更

plan は評価 1 周（[`review-plan-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-plan-1.md) APPROVE［BLOCKER 0 / MAJOR 0］）を経て承認し、W1〜W3 を直列で実装・検証・評価したあと、全体差分の結合評価（[`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-all-1.md) APPROVE）を通した。

- **W1: オッズ合成の計算・条件付き最尤推定・比較表**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で [`review-code-W1-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W1-1.md) APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］）
  - [`boatev/blend.py`](file:///C:/Users/81901/boatrace/boatev/blend.py)（前半 L1-404）：
    - 定数：`ALPHA_MIN = 0.0`, `ALPHA_MAX = 20.0`, `BETA_MIN = 0.0`, `BETA_MAX = 20.0`, `INIT_PARAMS = (0.5, 0.5)`, `ALPHA_NEAR_ZERO = 0.05`。
    - `market_probs(odds, groups, mask=None)`：対象艇（`mask=True`）について有限かつ `>= 1.0` のオッズから `1/o` をレース内合計 1 に正規化（`mask=False` の欠場艇は `NaN`、元返し `1.0` や 1〜5 艇への減少レースを正規化）。
    - `blend_probs(p, q, groups, alpha, beta, mask=None)`：`model.P_FLOOR` (`1e-15`) で下限クリップして $z_i = \alpha \log p_i + \beta \log q_i$ を計算し、レース内最大値シフト付き softmax で正規化（`mask=False` は `NaN`）。
    - `fit_blend(p, q, y, groups, mask=None, ...)`：解析勾配付き L-BFGS-B でレース単位平均の負の対数尤度（同着は `1/勝者数`）を最小化。参照点 `(0,1)`・`(1,0)`・`(0,0)` との比較および定数特徴時の 1 次元／0 次元縮退処理によりベースライン悪化を防止し、`BlendFitResult`（`alpha_near_zero`, `at_upper_bound` 等）を返す。
    - `compare_log_loss(p, q, p_blend, y, groups, mask=None)`：`blend`, `model_only`, `market_only`, `uniform`, `blend_minus_market`, `model_minus_market` を `model.race_log_loss` で算出。
  - [`tests/test_blend.py`](file:///C:/Users/81901/boatrace/tests/test_blend.py)（前半 10 本）：手計算照合、欠場・元返し・1〜5 艇正規化、既知重み $(\alpha_0, \beta_0)$ の復元、市場のみ真データでの $\alpha \approx 0$、ベースライン以下保証、同着・縮退ケース、比較表計算を検証。

- **W2: `blend.json` 保存・読み戻し・`model_sha256` 照合**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で [`review-code-W2-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W2-1.md) APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］）
  - [`boatev/blend.py`](file:///C:/Users/81901/boatrace/boatev/blend.py)（後半 L406-620）：
    - `BLEND_FORMAT = "boatev.blend/1"`, `BLEND_FILE = "blend.json"`, `BlendModelError`, `BlendModel`（`predict_probs` メソッド付き）。
    - `save_blend(models_dir, alpha, beta, model_sha256, meta)`：`alpha`/`beta`（非負有限、`bool` 不可）・`model_sha256`（64 桁小文字 hex）・`temperature`（含まれる場合、正の有限・`bool` 不可）を検証し、`allow_nan=False`, `ensure_ascii=False`, UTF-8 LF で `.` 始まり一時ファイル + `fsync` + `os.replace` により原子的保存。
    - `load_blend(models_dir, *, fundamental=None, verify_fundamental=True)`：JSON 構文・NaN/inf・スキーマを検証し、`verify_fundamental=True` 時は `model.load_fundamental`（`FundamentalModelError` も `BlendModelError` へ変換）との `model_sha256`・`temperature` 一致を照合。
  - [`tests/test_blend.py`](file:///C:/Users/81901/boatrace/tests/test_blend.py)（後半 5 本、計 15 本）：保存読み戻し往復、段階 1 sha256／temperature 不一致拒否、JSON 不正／欠落拒否、書込失敗時の旧ファイル保持・一時ファイル非残留、`blend.py` / `model.py` / `train.py` の `pickle` / `joblib` 非使用を検証。

- **W3: `boatev train` への段階 2 統合とテスト**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で [`review-code-W3-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W3-1.md) APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］）
  - [`boatev/train.py`](file:///C:/Users/81901/boatrace/boatev/train.py)：
    - `ODDS_READ_COLUMNS`, `BLEND_EXCLUDE_REASONS = ("no_odds", "incomplete_odds")`, `OPTIMISTIC_BIAS_NOTE`, `AlignedBlendData`, `align_valid_odds`, `_print_blend_comparison`, `_train_and_save_blend` を追加し、`STAGE2_NOTE` を削除。
    - `run_train` は段階 1 保存後に `model.load_fundamental(cfg.models_dir)` で段階 1 を読み戻し検証し、検証期間のみ `parse.read_processed(..., "odds_win", start=valid_p.start, end=valid_p.end, columns=ODDS_READ_COLUMNS)` を読み込み、`snapshot="final"` でレース単位突合して段階 2 を実行・`blend.json` を保存する。
    - 段階 2 のデータ不足（対象 0 レース）または段階 2 固有エラー時は、保存済みの段階 1 成果物（`fundamental.txt`・`fundamental.json`）を保持したまま `blend.json` を書かずに（既存の `blend.json` も保持して）終了コード `1` を返す。
  - [`boatev/cli.py`](file:///C:/Users/81901/boatrace/boatev/cli.py)：L3 docstring の `train（段階 1）` を `train` に更新。
  - [`tests/test_train.py`](file:///C:/Users/81901/boatrace/tests/test_train.py)：フェーズ 8 仕様に伴い `base` フィクスチャへの検証期間 `odds_win` 追加、`test_train_writes_model_and_json` の段階 2 `blend.json`・比較表・`model_sha256` 一致・楽観バイアス注記検証への更新、`recorded_run` / `test_odds_and_payouts_not_read` の「検証期間 `odds_win` のみ読込・学習/テスト期間 `odds_win` と `payouts` とテスト期間全ファイルは不読」検証への更新、および `test_stage2_align_valid_odds`, `test_stage2_skips_non_final_and_incomplete_odds`, `test_stage2_data_shortage_preserves_stage1`, `test_stage2_invalid_odds_preserves_stage1` を追加。

- **全体記録**：[`ROADMAP.md`](file:///C:/Users/81901/boatrace/.claude/loop/ROADMAP.md)・[`state.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/state.md) を更新し、全体差分評価（`gemini-4-neon-xhigh`、[`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-all-1.md)）で `APPROVE` を取得。

## 検証

### 1. ベースライン確認（変更前）
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `154 files already formatted`（exit 0）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s08` → `752 passed, 1 skipped in 48.34s`（exit 0、ブリーフ記載のベースラインと一致）

### 2. work-item 別・最終検証ゲート
- **W1 後**: `ruff check .` exit 0 / `ruff format --check .` 159 files formatted exit 0 / `pytest` **`762 passed, 1 skipped in 42.59s`**（exit 0）
- **W2 後**: `ruff check .` exit 0 / `ruff format --check .` 160 files formatted exit 0 / `pytest` **`767 passed, 1 skipped in 38.79s`**（exit 0）
- **W3 後（コード最終）**: `ruff check .` exit 0 / `ruff format --check .` 161 files formatted exit 0 / `pytest` **`775 passed, 1 skipped in 51.55s`**（exit 0。新規テスト +23 本＝`tests/test_blend.py` 15 本 + `tests/test_train.py` +8 本。残り 1 件の skip は既存の `tests/test_precheck.py` の `b261001.lzh` 不在）
- **コード評価**：
  - [`review-plan-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-plan-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0）
  - [`review-code-W1-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W1-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 0）
  - [`review-code-W2-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W2-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 0）
  - [`review-code-W3-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-W3-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 0）
  - [`review-code-all-1.md`](file:///C:/Users/81901/boatrace/.claude/loop/s08-train-blend/review-code-all-1.md): `APPROVE`（BLOCKER 0 / MAJOR 0 / 既存 0）

### 3. 実データスモーク実行
- `.venv/Scripts/python.exe -m boatev train --config config.yaml` を 1 回実行：
  - 出力：`データ不足：valid（2024-07-01〜2025-06-30） に features の対象日が無い。学習しない` / `C:\Users\81901\boatrace\models には何も書いていない（既存のファイルはそのまま）`
  - 終了コード：`1`、`models/` ディレクトリ未作成（`MODELS_EXISTS=False`）。
  - 結論：実データでの段階 1・段階 2（α・β）推定は、検証期間のオッズ・特徴量が揃っていないため「**データ不足で未実施**」。

### 4. 最終検証ゲート（ドキュメント・ROADMAP 更新後）
- 最終コミット直前に `.venv/Scripts/python.exe -m ruff check .`・`ruff format --check .`・`pytest`（`boatev-pytest-base-s08`）を再実行し全通過を確認。
