---
task: s06-train-fundamental
review: plan R2（plan.md rev 2）
reviewer: plan-reviewer（fable）
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

rev 2 は前周の MAJOR 2 件をどちらも解消しており、新しい指摘（仕様違反・データ破壊・修正が持ち込んだ欠陥）は無い。今周は plan.md rev 2・review-plan-1.md・state.md を読んだだけで、コードは変わっていないため前周の照合結果をそのまま使った。pytest は再実行していない。

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| A1 学習期間で LightGBM 二値分類、MODEL_FEATURES 48 列 | W2・W4 | `test_model_features`、`test_feature_matrix_nulls_to_nan`、`test_train_learns_signal`、`test_train_writes_model_and_json`、`test_trains_on_train_period_and_fits_t_on_valid` | 対応あり |
| A2 レース内 softmax、欠場除外、T は検証期間の対数損失最小 | W1・W4 | `test_softmax_*`、`test_race_log_loss_hand_computed`、`test_fit_temperature_*`、`test_absent_and_canceled_excluded`、`test_trains_on_train_period_and_fits_t_on_valid` | 対応あり |
| A3 テキスト形式＋JSON、pickle 不使用、読み戻し一致 | W2 | `test_save_load_round_trip`、`test_load_rejects_*`、`test_save_keeps_old_pair_on_failure`、`test_no_pickle`、`test_training_deterministic` | 対応あり |
| A4 検証期間の対数損失と 10 区分の校正表 | W1・W4 | `test_calibration_table_hand_computed`、`test_train_writes_model_and_json` | 対応あり |
| A5 テスト期間のファイルを開かない | W3・W4 | `test_test_period_never_opened`、`test_stale_days_does_not_open_later_k_days` | 対応あり |
| A6 オッズ・払戻を読まない | W2・W4 | `test_model_features`、`test_odds_and_payouts_not_read` | 対応あり |
| A7 ラベルと除外、同着 | W4 | `test_label_rows`、`test_absent_and_canceled_excluded`、`test_race_log_loss_hand_computed` | 対応あり |
| A8 features が古い日があれば終了 1 | W3・W4 | `test_stale_days_*`、`test_stale_features_refused` | 対応あり |
| A9 データ不足は終了 1、既存モデルを残す | W4 | `test_data_shortage`、`test_existing_model_kept_on_failure` | 対応あり |
| A9b テストがリポジトリ直下の `models/`・`reports/` に書かない | W4 | 設定部品の assert、`test_repo_models_dir_untouched` | 対応あり |
| A10 CLI と終了コード | W4 | `tests/test_cli.py` の IMPLEMENTED、`test_cli_train`、`test_interrupt_returns_130` | 対応あり |
| A11 依存の固定 | W1 | `test_dependencies_pinned`、既存 `test_pins_match_installed` | 対応あり |
| A12 検証ゲート | 全体 | 最終実行 | 対応あり |
| A13 実データのスモーク | 本体 | 手順のみ（スモークの性質上、許容） | 対応あり |
| A14 記録 | 本体 | 差分 | 対応あり |

## 指摘

なし。

## 確認できなかったこと

- LightGBM 4.6.0 が Python 3.14.6＋numpy 2.5.5＋scipy 1.18.1 で実際に動くか（未導入）。動かない場合の扱いは rev 2 で「導入せず BLOCKED・要判断」になり、ブリーフと整合する
- `deterministic=True`＋`force_row_wise` でスレッド数を固定せずにモデル文字列が一致するか（未実行）。W2 で落ちたらスレッド数の固定を検討する箇所
- 記録係の差し込み先：`test_trains_on_train_period_and_fits_t_on_valid` は train.py が `model.train_booster`・`model.fit_temperature` をモジュール属性経由で呼ぶ前提で成り立つ。`from boatev.model import …` で束縛すると記録係が効かない。plan は呼び方を指定していないので、コード評価で見る点
- 全期間（約 5.5 年）での `stale_days` と学習の所要時間・メモリ（見積もりのみ）
- 実データ：今周は `models/` が無いことだけ確かめた

## 前周指摘の解消状況

| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] テスト用の設定の `models_dir` が実リポジトリの `models/` を指す | 解消 | 前書きと W4 の設定部品が data_dir・models_dir・reports_dir を tmp_path 配下にして assert。A9b と `test_repo_models_dir_untouched` が加わった |
| [MAJOR] どの期間で学習し、どの期間で T を決めたかを確かめていない | 解消 | `test_trains_on_train_period_and_fits_t_on_valid`（train_booster の行数・勝ち数を独立に数えた値と照合、fit_temperature のスコアを読み戻したモデルの検証期間のスコアと照合、T が格子で最小）。期間ごとにレース数を変えるので前周の反例は落ちる。合成データに信号を持たせる変更も入った |

前周の「確認できなかったこと」への対応（仮決め 1 の退避策、仮決め 13 の LF のバイト列、仮決め 7 を要判断へ、A11 に `test_pins_match_installed`）も確認した。
