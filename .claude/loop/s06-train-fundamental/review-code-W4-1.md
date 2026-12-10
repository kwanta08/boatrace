---
task: s06-train-fundamental
review: code W4 R1
reviewer: code-reviewer (gemini-4-neon-high)
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 学習期間の特徴量表で LightGBM 二値分類（1 着 = 1、48 列 `MODEL_FEATURES`、カテゴリ jcd・wind_dir）を学習 | `boatev/train.py:56-58`（`FEATURE_READ_COLUMNS`）、`:236-254`（`_load_period`）、`:280-285`（`_train_and_save`） | `tests/test_train.py::test_train_writes_model_and_json`、`test_trains_on_train_period_and_fits_t_on_valid`（学習・検証のレース数を変えて独立集計と行数・勝ち数・学習行列を突合）、`tests/test_model.py::test_model_features`・`test_train_learns_signal` | 満たす |
| A2 生スコアをレース内 softmax（欠場艇・中止レースを除外）、T は読み戻しモデルの検証期間対数損失最小値 | `boatev/train.py:95-162`（`label_rows`）、`:287-297`（`lgb.Booster(model_str=model_text)` → `reread.scores` → `fit_temperature`） | `tests/test_train.py::test_absent_and_canceled_excluded`、`test_trains_on_train_period_and_fits_t_on_valid`（読み戻しモデルとの生スコアビット一致、検証レース数一致、T 格子 0.1〜10 での最小性） | 満たす |
| A3 テキスト形式＋JSON で `cfg.models_dir` に保存（pickle 不使用）、読み戻し一致 | `boatev/train.py:305-341`（`meta` 組み立てと `model.save_fundamental`） | `tests/test_train.py::test_train_writes_model_and_json`（`b"tree"` 開始、NaN 拒否 JSON、`load_fundamental` の T・対数損失一致）、`tests/test_model.py::test_no_pickle`（`boatev/train.py` も検査） | 満たす |
| A4 検証期間の対数損失（推定 T・T=1・一様）と 10 区分の校正表を標準出力と JSON に出力 | `boatev/train.py:265-278`（`_print_calibration`）、`:297-344`（対数損失 3 種・校正表・JSON・標準出力） | `tests/test_train.py::test_train_writes_model_and_json`（JSON の `valid.logloss` / `logloss_t1` / `logloss_uniform` / `calibration` を再計算と突合、件数合計 = 検証対象艇数、標準出力の 10 行・T・最良回数・保存先・段階 2 注記） | 満たす |
| A5 テスト期間（`DEFAULT_PERIODS` の test）で学習・評価しない。ファイルを開かない | `boatev/train.py:199-205`（`_pick_periods` で train・valid のみ抽出）、`:208-222`（両期間の日だけで `stale_days`）、`:236-246`（両端あり `read_processed`）、`boatev/features.py:620-631`（`table_dates` は名前のみ・範囲絞り） | `tests/test_train.py::test_test_period_never_opened`（テスト期間に 7 テーブルの壊れたファイルを配置し `pq.*` の記録に 0 件・終了 0、学習・検証期間の陽性対照あり） | 満たす |
| A6 時点ルール 5：オッズを特徴量に入れず、`odds_win`・`payouts` を読まない | `boatev/train.py:56-60`・`:238-246`（読むのは `features`・`results`・`races` のみ） | `tests/test_train.py::test_odds_and_payouts_not_read`（`odds_win`・`payouts` を置いた状態で記録 0 件、`features`・`results`・`races` の陽性対照あり） | 満たす |
| A7 ラベル（`finish == 1`）と 5 種の除外（中止・results 無し・行無し・欠場 `K`・1 着無し）、F/L/S 残し、同着両艇 1・目標 `1/勝者数` | `boatev/train.py:44-53`、`95-162`（`label_rows`）、`:282,284`（二値ラベル）・`:294`（`race_targets`） | `tests/test_train.py::test_label_rows`、`test_label_rows_duplicate_and_empty`、`test_absent_and_canceled_excluded` | 満たす |
| A8 鮮度未達日（エラー日・欠損日・entries 欠損で features 残存日を含む）があれば学習せず終了 1 で日と理由を表示（rev 2.2） | `boatev/train.py:218-232`（entries ∪ features の日を `features.stale_days` で確認）、`boatev/features.py:620-631`（`table_dates`） | `tests/test_train.py::test_stale_features_refused[before_info|entries|features]`（日・理由・再実行案内・`models_dir` 未作成を確認） | 満たす |
| A9 学習・検証の対象日または対象レースが 0 なら「データ不足」で終了 1、何も書かず既存モデルを残す | `boatev/train.py:214-217`（0 日）、`:359-363`（0 レース）、`:368-380`（`_Stop`・読取/モデル例外で終了 1） | `tests/test_train.py::test_data_shortage[no_valid_days|no_train_days|no_target_races]`、`test_existing_model_kept_on_failure[stale|after_training|unreadable]` | 満たす |
| A9b テストはリポジトリ直下の `models/`・`reports/` に書かない | `tests/test_train.py:53-65`（`make_cfg` で 3 パスを `tmp_path` 配下にして assert）、`:749-759`（`train_config`） | `tests/test_train.py::test_repo_models_dir_untouched`（実行前後でリポジトリ直下の `models/`・`reports/` が不変）、検証後にリポジトリ直下に両ディレクトリが存在しないことを確認 | 満たす |
| A10 CLI `boatev train [--config PATH]`、終了 0 / 1 / 2 / 130、未知引数エラー | `boatev/cli.py:3-4,186-189,234-235,339-348,396-420`、`boatev/train.py:381-383`（`KeyboardInterrupt` → 130） | `tests/test_cli.py:37-46`（`IMPLEMENTED` に `train` 追加）、`tests/test_train.py::test_cli_train`、`test_cli_train_runs_on_empty_data_dir`、`test_interrupt_returns_130[stale_days|train_booster]` | 満たす |
| rev 2.1 `train.py` は `model` の関数をモジュール属性経由で呼ぶ | `boatev/train.py:34`（`from boatev import features, model, parse, split`）および全呼び出し箇所 | `tests/test_train.py::trained`、`test_existing_model_kept_on_failure[after_training]`、`test_interrupt_returns_130[train_booster]`（`monkeypatch.setattr(model, ...)` が効いている） | 満たす |
| 制約・範囲：既存 `entry_dates` / `run_features` / `read_processed` 無変更、`test_cli.py` は `IMPLEMENTED` 追加のみ、Python 3.14 適合 | `git diff 003b040 82b7281257ed822b60d920678727e98248e1fc4c -- boatev/cli.py boatev/features.py tests/test_cli.py` で確認 | `ruff check .` クリア、`ruff format --check .`（139 files already formatted）、`pytest` 616 passed / 4 skipped | 満たす |

確認のために実行したこと：
- スナップショット一致確認：`git hash-object` と `git diff 003b040 82b7281257ed822b60d920678727e98248e1fc4c --raw` で対象 5 ファイルのハッシュが作業ツリーと完全一致することを確認
- `.venv/Scripts/python.exe -m ruff check .`（終了 0、`All checks passed!`）
- `.venv/Scripts/python.exe -m ruff format --check .`（終了 0、`139 files already formatted`）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-rev-s06-W4`（終了 0、`616 passed, 4 skipped in 31.84s`）
- `git grep` で `table_dates`・`entry_dates`・`_add_train_args`・`_run_train`・`run_train` の呼び出し元と参照箇所を確認
- リポジトリ直下に `models/`・`reports/` が作成されていないこと、`AGENTS.md`・`REVIEW.md` が存在しないことを確認

## 指摘

なし。

### 補足（マージを止めない）

1. `boatev/features.py:620-631` の `table_dates` は `test_stale_features_refused[entries]` と `test_test_period_never_opened` で `end` 側の上限と features 残存日の検出は担保されているが、`start` 側の下限（`train.start` より前の `features` ファイルを拾わないこと）や `start=None` / `end=None` の単体テストは無い。実装は W3 で検証済みの `entry_dates` と同構造（4 行）であり、誤りはない
2. `boatev/train.py:333` の温度境界張り付き時の標準出力警告（`（警告：探索範囲の境界に張り付いた）`）は、`tests/test_train.py` では直接 assert していない（`fit_temperature` の境界フラグ自体は `tests/test_model.py::test_fit_temperature_at_bound` で担保済み）

## 既存

なし

## 確認できなかったこと

- 一時コピーによる動的変異テスト：headless `--mode plan` の権限制約（一時コピー作成・`python -c` 禁止）のため未実施。`boatev/train.py`・`boatev/cli.py`・`boatev/features.py`・`tests/test_train.py` の全行を静的読解して受入基準とテストの突合を確認した
- 実データ・実規模（学習 4.5 年分・検証 1 年分）での所要時間とメモリ使用量：合成データ（学習 20 日・検証 10 日）のテストのみ確認（実データスモークは本体側の次ステップ）
- `boatev features` / `parse` の書き込みと `boatev train` の同時実行（TOCTOU）：`_check_fresh` 後にファイルが壊れるケースは `test_existing_model_kept_on_failure[unreadable]` で終了 1・既存モデル保持を確認したが、実際の並行実行は未試行
