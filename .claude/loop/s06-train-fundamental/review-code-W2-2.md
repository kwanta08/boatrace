---
task: s06-train-fundamental
review: code W2 R2
reviewer: code-reviewer（fable）
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR は解消。前周に生き残った `train_booster` の変異は、追加された 2 本のテストですべて落ちる。新しい指摘は無い。

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 `MODEL_FEATURES`・`MODEL_CATEGORICAL`・定数 | `boatev/model.py:293-320` | `test_model_features` | 満たす |
| A1 `feature_matrix` | `boatev/model.py:331-348` | `test_feature_matrix_nulls_to_nan` | 満たす |
| A1 学習（二値分類、カテゴリ jcd・wind_dir、学習側で学習し検証側で早期打ち切り、LGB_PARAMS） | `boatev/model.py:365-405` | `test_train_learns_signal`、`test_trained_model_is_binary_with_categorical`（新規）、`test_train_booster_wiring`（新規） | 満たす（前周の欠落は解消） |
| 仮決め 2 スコアは生スコア（対数オッズ） | `boatev/model.py:423-428`、`LGB_PARAMS` の objective | `test_save_load_round_trip`、`test_trained_model_is_binary_with_categorical`（`sigmoid(raw)` と `predict()` の一致、`objective=binary sigmoid:1`） | 満たす |
| A3 保存形式（仮決め 13・14） | `boatev/model.py:472-537` | `test_save_load_round_trip`、`test_save_keeps_old_pair_on_failure` | 満たす |
| A3 読み戻し | `boatev/model.py:544-589` | `test_save_load_round_trip`、`test_load_rejects_mismatched_pair`、`test_load_rejects_missing_or_bad_json` | 満たす |
| A3 pickle 不使用 | `boatev/model.py` 全体 | `test_no_pickle` | 満たす |
| A3 学習の決定性 | `LGB_PARAMS` の seed・deterministic | `test_training_deterministic` | 満たす |
| A6 特徴量にオッズが入らない | `boatev/model.py:293` | `test_model_features` | 満たす |
| fundamental.json の形（W2 の分） | `boatev/model.py:518-525` | `test_save_load_round_trip` | 満たす |

## 指摘

なし。

## 確認できなかったこと

- `boatev/model.py` が前周とバイト単位で同じか：更新時刻 14:07:08（implementer が変異を試して戻したため）。行数 589・全関数の開始行が前周と同じ、後半を読み直して一致、前周の置換元の文字列 22 個がすべて 1 回ずつ一致。`git hash-object`：model.py `056e7c90`、test_model.py `746566e5`
- スレッド数や PC が違うときの決定性（同一プロセスの 2 回だけ）
- 実データ規模での時間・メモリ（合成の 300 レースと 120 レースだけ）
- 並行して 2 つの保存が走った場合（コードを読んだだけ）
- 全体のゲート（自分で走らせたのは `tests/test_model.py` 22 passed、`-W error` でも警告なし、この 2 ファイルへの ruff 2 本）

## 前周指摘の解消状況

| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] `train_booster` の二値分類・カテゴリ・LGB_PARAMS・学習側と検証側の役割をテストが固定していない | 解消 | `test_trained_model_is_binary_with_categorical`（モデル文字列）と `test_train_booster_wiring`（`lgb.train`・`lgb.early_stopping` の記録係。実物を呼び、結果が fixture と一致することも確かめる） |

変異の結果：前周に生き残った 5 個（regression・categorical 空・学習側と検証側の入れ替え・learning_rate と num_leaves・打ち切り 5 回）と追加の 7 個（カテゴリを jcd だけ・metric auc・min_data_in_leaf 5・feature_fraction 1.0・別の params・num_boost_round 500・検証ラベル全 0）はすべて落ちる。前周に落ちていた変異も引き続き落ちる。追加の 2 本は tmp_path の外に書かず、ネットワークに出ず、`lgb` の差し替えは monkeypatch で戻る。
