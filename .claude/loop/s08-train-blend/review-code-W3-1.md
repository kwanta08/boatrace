VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-1c（検証期間での α・β 最尤推定・ベースライン以下） | `boatev/train.py:528-533`（`fm.win_probs`・`blend.market_probs`・`model.race_targets`・`blend.fit_blend`・`blend.blend_probs`） | `tests/test_train.py::test_train_writes_model_and_json`（L659-660, L687-703 で再計算一致と `blend <= min(model_only, market_only, uniform)` を確認。真値復元・市場のみ・同着・縮退の単体性質は W1 `tests/test_blend.py`） | 満たす |
| AC-2（比較表の標準出力・JSON 出力、楽観バイアス明示） | `boatev/train.py:78-81`, `boatev/train.py:478-496`（`_print_blend_comparison`）, `boatev/train.py:533-567`（`blend_meta["valid"]`） | `tests/test_train.py::test_train_writes_model_and_json`（L680-683, L699-711 で JSON の `comparison` / `optimistic_bias_note` / `tuned_on_valid` と標準出力の比較表・楽観バイアス文言・重み表示を確認） | 満たす |
| AC-3（`blend.json` の原子的保存・`model_sha256` と `temperature` 照合・pickle 不使用） | `boatev/train.py:506`, `boatev/train.py:537-575`（`blend.save_blend` へ `fm.meta["model_sha256"]`・`fm.temperature`・全メタ項目を渡し保存。`pickle` 不使用） | `tests/test_train.py::test_train_writes_model_and_json`（L651-688 で `blend.json` 全キー・`model_sha256` / `temperature` 一致・`blend.load_blend` 読み戻し確認）、`tests/test_blend.py::test_no_pickle_in_blend_model_train`・`tests/test_model.py::test_no_pickle` | 満たす |
| AC-4（`boatev train` 段階 1→読み戻し→段階 2 統合、検証期間 `final` オッズのみ読込、学習/テスト `odds_win`・`payouts`・テスト期間不読、段階 2 データ不足/エラー時に段階 1 保持・`blend.json` 不書込で終了 1） | `boatev/train.py:71-81`, `boatev/train.py:365-475`（`AlignedBlendData`, `align_valid_odds`）, `boatev/train.py:499-578`（`_train_and_save_blend`）, `boatev/train.py:581-642`（`run_train`）, `boatev/cli.py:3` | `tests/test_train.py::test_stage2_align_valid_odds`, `test_stage2_skips_non_final_and_incomplete_odds`, `test_train_writes_model_and_json`, `test_repo_models_dir_untouched`, `test_test_period_never_opened`, `test_odds_and_payouts_not_read`, `test_stage2_data_shortage_preserves_stage1`, `test_stage2_invalid_odds_preserves_stage1`, `test_cli_train`, `test_cli_train_runs_on_empty_data_dir`, `tests/test_cli.py` | 満たす |

## 指摘
なし。

補足（確認した主要点）:
- **既存テストの更新の妥当性**: `tests/test_train.py` の `base` フィクスチャ・`test_train_writes_model_and_json`・`recorded_run`・`test_odds_and_payouts_not_read` の変更は、いずれも `plan.md` 4 節 8・6 節 W3 に明記されたフェーズ 8 の仕様変更（`STAGE2_NOTE` 削除・段階 2 統合・検証期間のみ `odds_win` 読込）に対応しており、`recorded_run` では学習期間 `odds_win` と全期間 `payouts` にも破損ファイルを配置して不読保証をむしろ強化している。
- **不変条件の遵守**: `parse.read_processed(cfg.data_dir, "odds_win", start=valid_p.start, end=valid_p.end, columns=ODDS_READ_COLUMNS)` は両端日付指定により検証期間の日付パスのみを直接開き、学習期間・テスト期間の `odds_win` および全期間の `payouts`・テスト期間全ファイルを開かない。
- **突合・境界・失敗の扱い**: `align_valid_odds` は `snapshot == "final"` のみ抽出し、同一 `snapshot` 内の `(race_id, boat)` 重複と対象艇の不正オッズ（`None` / `bool` / 非数値 / 非有限 / `< 1.0`）を `incomplete_odds` に隠さず先に `TrainDataError` で弾く。欠場艇等の余分なオッズ行は無視し、オッズ未揃いレースはレース単位で `incomplete_odds` 除外する。段階 2 のデータ不足（0 レース）や例外（`OSError`, `pa.ArrowException`, `model.FundamentalModelError`, `blend.BlendModelError`, `TrainDataError`, `ValueError`）時は段階 1 の `fundamental.txt`・`fundamental.json` を保持し、`blend.json` を書かず（既存も残して）終了 1 を返す。
- **work-item の範囲と規約**: 変更は `boatev/train.py`・`boatev/cli.py`（L3 docstring のみ）・`tests/test_train.py` のみに収まり、`boatev/model.py`・`boatev/features.py`・`boatev/parse.py`・`boatev/pageparse.py`・`tests/test_features.py` は未変更。`boatev/train.py` は `from boatev import blend, features, model, parse, split` でモジュール属性経由の呼び出しを徹底しており、`data.valid.excluded`（除外艇数）と `data.valid.days`（`va.days`）の定義も docstring に明記されている。

## チェックリスト
- `boatev/model.py`, `boatev/features.py`, `boatev/parse.py`, `boatev/pageparse.py`, `tests/test_features.py` は変更しない — 確かめた（`git diff --stat` で変更は `boatev/cli.py`, `boatev/train.py`, `tests/test_train.py` および管理用 `.claude/loop/s08-train-blend/state.md` のみ）
- `boatev/train.py` から `blend`・`model` は `from boatev import blend, model` のモジュール属性経由で呼ぶ — 確かめた（`boatev/train.py:44` および全呼び出し箇所 `464, 483, 506, 521, 529-533, 540-546, 569, 626-627, 634`）
- テスト設定の `data_dir`・`models_dir`・`reports_dir` はすべて `tmp_path` 配下に差し替える — 確かめた（`tests/test_train.py` の `make_cfg`・`base`・`env`・`trained`・`recorded_run`・`test_repo_models_dir_untouched`）
- テストは `odds_win` の読み込みが検証期間のみ（学習・テスト期間は不読）、`payouts` 不読、テスト期間ファイル不読を検証する — 確かめた（`tests/test_train.py:822-890` の `recorded_run`・`test_test_period_never_opened`・`test_odds_and_payouts_not_read`）

## 既存
- なし

## 確認できなかったこと
- `ruff check .`・`ruff format --check .`・`pytest` の本プロセス内での再実行 — `--mode plan` のコード評価ロールのため実行を省略し、`.claude/loop/s08-train-blend/state.md` の W3 implementer 検証ゲート記録（775 passed, 1 skipped）を前提とした
