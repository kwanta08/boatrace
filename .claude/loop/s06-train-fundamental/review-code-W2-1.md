---
task: s06-train-fundamental
review: code W2 R1
reviewer: code-reviewer（fable）
date: 2026-12-10
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

実装は plan の W2 どおりに動くが、`train_booster` の中身をテストが固定していない。目的関数を回帰に変えても、カテゴリ指定を外しても、学習側と検証側を入れ替えても、`tests/test_model.py` は 20 件すべて通る。

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 `MODEL_FEATURES`（FEATURE_COLUMNS − grade の 48 列、順序同じ）、`MODEL_CATEGORICAL`、定数（仮決め 7・8・9） | `boatev/model.py:293-320` | `test_model_features`（`tests/test_model.py:275-300`） | 満たす |
| A1 `feature_matrix`（MODEL_FEATURES の順、float64、null → NaN、列の欠けは `FundamentalModelError`） | `boatev/model.py:331-348` | `test_feature_matrix_nulls_to_nan`（`:303-332`） | 満たす |
| A1 学習（二値分類、カテゴリは jcd・wind_dir、学習側で学習し検証側で早期打ち切り、LGB_PARAMS） | `boatev/model.py:365-405` | `test_train_learns_signal`（`:412-427`）、`test_training_deterministic`（`:430-433`） | 部分的（実装は満たすが、テストが示していない。下の MAJOR） |
| 仮決め 2 スコアは生スコア（`raw_score=True`） | `boatev/model.py:423-428` | `test_save_load_round_trip`（`raw_score=False` の変異は落ちる） | 予測側は満たす。モデルが二値の対数オッズであることは MAJOR に含む |
| A3 保存形式（UTF-8・LF、JSON は `allow_nan=False`・`ensure_ascii=False`、sha256、モデル → JSON の順、一時ファイル＋`os.replace`） | `boatev/model.py:472-537` | `test_save_load_round_trip`、`test_save_keeps_old_pair_on_failure`（順序の入れ替え・非アトミック・一時ファイルを消さない・allow_nan・ensure_ascii の変異はすべて落ちる） | 満たす |
| A3 読み戻し（format・model_file・sha256・features と `feature_name()` の一致・T が正の有限値、同じ予測） | `boatev/model.py:544-589` | `test_save_load_round_trip`、`test_load_rejects_mismatched_pair`、`test_load_rejects_missing_or_bad_json`（各確認を外す変異はすべて落ちる） | 満たす |
| A3 pickle 不使用 | `boatev/model.py` 全体 | `test_no_pickle` | 満たす |
| A3 学習の決定性 | `LGB_PARAMS` の seed・deterministic | `test_training_deterministic`（seed を乱数にする変異は落ちる） | 満たす |
| A6 特徴量にオッズが入らない | `boatev/model.py:293` | `test_model_features`（`FORBIDDEN_INPUTS` の全列と `odds|payout|popularity`） | 満たす |
| fundamental.json の形（W2 の分） | `boatev/model.py:518-525` | `test_save_load_round_trip` | 満たす |

## 指摘

### [MAJOR] `train_booster` が二値分類・カテゴリ指定・LGB_PARAMS・学習側と検証側の役割を守っていることをテストが固定していない

- ファイル:行：`tests/test_model.py:412-433`（`test_train_learns_signal`・`test_training_deterministic`）。実装は `boatev/model.py:378-401`
- 理由：A1 は「学習期間の特徴量表で LightGBM 二値分類、カテゴリは jcd・wind_dir」、仮決め 2 は「スコアは対数オッズ」、仮決め 8 は LGB_PARAMS。今のテストが見ているのは定数の値・検証の対数損失 < log 6 − 0.1・1 号艇の平均勝率が最大・2 回の学習の文字列一致だけ。W4 の `test_trains_on_train_period_and_fits_t_on_valid` は `train_booster` を外から包む記録係なので関数の中の取り違えは見えず、固定できるのは W2 のテストだけ
- 失敗の示し方：一時コピーで次のように変えても 20 passed のまま

  | 変異（`boatev/model.py`） | 結果 | モデル文字列に出る違い |
  |---|---|---|
  | `:380` の後で `params["objective"] = "regression"`、`params["metric"] = "l2"` | 20 passed | ヘッダが `objective=regression`、`sigmoid(raw) == predict()` が成り立たない |
  | `:382` を `categorical = []` | 20 passed | `[categorical_feature: ]` が空、jcd の `feature_infos` が `[1:24]` |
  | `:378-379` で学習側と検証側を入れ替え | 20 passed | Tree=0 の `internal_count` の先頭が 720（検証の行数） |
  | `:380` の後で `learning_rate = 0.3`、`num_leaves = 7` | 20 passed | `[learning_rate: 0.3]` |
  | `:400` の `EARLY_STOPPING_ROUNDS` を `5` に | 20 passed | モデル文字列では見分けられない |

  今の実装のモデル文字列は `objective=binary sigmoid:1`、`[categorical_feature: 14,43]`、jcd の `feature_infos` が `-1:6:18:…`、`internal_count` の先頭が 1800、`[learning_rate: 0.05]`
- 取りうる選択肢：(a) `test_train_learns_signal` にモデル文字列への assert を足す（ヘッダの `objective=binary sigmoid:1` または `1/(1+exp(-raw))` と `predict()` の一致、`[categorical_feature: …]` が jcd・wind_dir の列番号、Tree=0 の `internal_count` の先頭が学習の行数、`[key: value]` 行と `LGB_PARAMS` の突き合わせ）(b) `lgb.train`・`lgb.Dataset`・`lgb.early_stopping` を記録係で包み、渡った params・categorical_feature・行数・打ち切り回数を確かめる（早期打ち切りの回数まで固定できるのはこちら）

## 確認できなかったこと

- W2 が W1 の前半をバイト単位で変えていないか：W1 時点は未コミットで差分を取れない。行番号は一律 16 行のずれ（docstring と import の追加分と整合）、W1 のテスト 12 件は通る。前半を読み直して不自然な点は無い
- スレッド数や PC が違うときの決定性（`num_threads` は未指定）。受入基準は同じ入力で 2 回なので指摘にしない
- 実データ規模（学習 4.5 年分）での時間・メモリ（`feature_matrix` は float64 の密行列）
- 並行して 2 つの保存が走った場合（コードを読んだだけ。一時ファイル名は `mkstemp`、組が混ざれば sha256 の不一致で読み戻しがエラー）
- 全体のゲート（自分で走らせたのは `tests/test_model.py` の 20 passed だけ）

境界（1〜2 レースの学習、ラベルが片方だけ、全列 NaN、空や壊れたモデル文字列の保存、numpy スカラーや NaN・inf を含む meta、models_dir がファイル、0 行の表、行の並べ替え、複数チャンクの表）は止める問題なし。作業ツリーは変更しておらず、`models/` も作られていない。
