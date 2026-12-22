VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

（code-reviewer、W1 の 2 周目。差分は作業ツリー（基点 HEAD `c605772`）。`git diff` は `C:/Users/81901/AppData/Local/Temp/s16/W1-2.diff` と一致。W1-1.diff と比べて変わったのは `tests/test_today.py` だけで、残りの 4 ファイルは前周と同じ。2026-12-22）

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1：44 列、順序は FEATURE_COLUMNS のまま。除外リストの値を固定。部分集合かを読み込み時に検査。grade・exhibition_time 系は残す。CATEGORICAL ⊂ MODEL_FEATURES | `boatev/model.py`（`MODEL_EXCLUDED_FEATURES`・`_unknown_excluded` の検査・`MODEL_FEATURES`） | `tests/test_model.py::test_model_features` | 満たす |
| A2：`feature_matrix` は既定で 44 列。除外列の値や型が何でも、列ごと無くても同じ行列 | 本体の変更なし | `test_feature_matrix_nulls_to_nan`、`test_feature_matrix_ignores_excluded_columns` | 満たす |
| A3：train は 44 列で学習し、除外列を読まない | 本体の変更なし（`train.FEATURE_READ_COLUMNS`・meta の `features`） | `test_feature_read_columns_exclude_model_excluded`、`test_train_writes_model_and_json` の assert | 満たす |
| A4（model 側）：`win_probs` は除外列の値に左右されない | `FundamentalModel.features` / `scores` | `test_model.py::test_win_probs_ignore_excluded_columns` | 満たす |
| A4（today 側）：today が読むモデルの features は MODEL_FEATURES。`run_race` の p は除外列を null にした表で計算した p と一致 | today.py は変更なし（`today.py:1346`） | `tests/test_today.py::test_race_model_features_exclude_exhibition_columns`（:1414 から） | 満たす（今周で解消） |
| A5：理由と戻す条件をコードと spec に書く | `model.py` の 2 つの docstring、`docs/spec.md` 時点ルール 3 の後ろ | レビューで確認（valid は「98% 前後」にとどめている） | 満たす |
| A6：検証ゲート | — | 本体の再実行（ruff 2 本 exit 0、1302 passed / 1 skipped）。手元でも当該テスト・test_model・test_train を走らせ 57 passed | 満たす |

## 指摘
なし。

## 確認できなかったこと
- `fm.features == MODEL_FEATURES` はテスト自身が MODEL_FEATURES で保存したモデルについての検査で、自分で入れた値を確かめているに近い（学習済みの実モデルは無く plan の想定どおり）。このテストの中身は「today の経路がモデルの features に従い除外列を無視する」の部分
- :1426 の `all(null_count < num_rows)` は合成の直前情報ページ（`tests/fixtures/pages/beforeinfo.html` 由来）の 5 列すべてに値があることに頼っている。フィクスチャが変わるとここが落ちて気づける
- `_shift_columns` の型：exhibition_course・parts_changed・tilt_rank は int32、tilt・tilt_diff は double。float64 からの cast は 11〜26 の整数値なので値を失わない
- 既存の `test_race_computes_pstar_ev_stake_like_backtest` の p の比較の弱さ（rw の世界で一様）は範囲外
- 前周から持ち越し：読み込み時の `RuntimeError` の分岐が未実行、`_unknown_excluded` がモジュールに残る — 変更なしで前周の判断のまま

## 前周指摘の解消状況
- [BLOCKER] today のテストの p の比較が自己比較 → **解消**
  1. `run_race` の直後に `p_today = np.array(prob_spy["p"])`・`table`・`mask` を取り出している。後の `fm.win_probs` で spy が上書きされても比べる相手は写し
  2. `_save_signal_models` で nat_win が信号のモデルに差し替え、`np.ptp(p_today) > 0.01` で一様でないことを assert
  3. 除外列を null にした表と別の値に替えた表の 2 通りで完全一致を確認
  4. 対照：除外列を含む 49 列のモデル（tilt が信号）では null にすると p が変わることを assert
  5. 検出力の確認（リポジトリ外の使い捨てテストで変異）：`rw.models_dir` を 49 列の tilt モデルに差し替えて `run_race` を走らせると、today の p と null 化・値替えの表の p は 2 通りとも一致しなかった。使い捨てテストは削除済み
