---
task: s06-train-fundamental
review: plan R1（plan.md rev 1）
reviewer: plan-reviewer（fable）
date: 2026-12-10
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| A1 学習期間で LightGBM 二値分類、MODEL_FEATURES 48 列 | W2・W4 | `test_model_features` ほか、`test_train_writes_model_and_json` | 部分的。学習に渡る行が学習期間だけかは未検証（指摘 2） |
| A2 レース内 softmax、欠場除外、T は検証期間の対数損失最小 | W1・W4 | `test_softmax_*`、`test_fit_temperature_*`、`test_absent_and_canceled_excluded` | 部分的。T を検証期間のデータで決めたことを確かめるテストが無い（指摘 2） |
| A3 テキスト形式＋JSON、pickle 不使用、読み戻し一致 | W2 | `test_save_load_round_trip` ほか | 対応あり。書き先は指摘 1 |
| A4 検証期間の対数損失と 10 区分の校正表 | W1・W4 | `test_calibration_table_hand_computed`、`test_train_writes_model_and_json` | 対応あり |
| A5 テスト期間のファイルを開かない | W3・W4 | `test_test_period_never_opened`、`test_stale_days_does_not_open_later_k_days` | 対応あり |
| A6 オッズ・払戻を読まない | W2・W4 | `test_model_features`、`test_odds_and_payouts_not_read` | 対応あり |
| A7 ラベルと除外、同着 | W4 | `test_label_rows`、`test_race_log_loss_hand_computed` | 対応あり |
| A8 features が古い日があれば終了 1 | W3・W4 | `test_stale_days_*`、`test_stale_features_refused` | 対応あり。「models/ に書かない」の判定は指摘 1 に依存 |
| A9 データ不足は終了 1、既存モデルを残す | W4 | `test_data_shortage`、`test_existing_model_kept_on_failure` | 対応あり。同上 |
| A10 CLI と終了コード | W4 | `tests/test_cli.py` の IMPLEMENTED、`test_cli_train`、`test_interrupt_returns_130` | 対応あり |
| A11 依存の固定 | W1 | `test_dependencies_pinned`、既存 `test_pins_match_installed` | 対応あり |
| A12 検証ゲート | 全体 | 最終実行 | 対応あり。基準の 567 passed / 4 skipped は今回の実行で一致 |
| A13 実データのスモーク | 本体 | 手順のみ | 許容。「models/ に何も書かれない」の確認は指摘 1 の影響を受ける |
| A14 記録 | 本体 | 差分 | 対応あり |

## 指摘

### [MAJOR] テスト用の設定の `models_dir` が実リポジトリの `models/` を指すことへの手当てが無い

- 該当：plan の W4「test_features.py の place_day 系と同じ形で」、A3・A8・A9 の「models/ に書かない」「既存のモデルは残す」、冒頭の「テストはすべて合成データ（tmp_path）」
- 理由：`tests/test_features.py:709-711` の `make_cfg` は `role` と `data_dir` しか差し替えない。`models_dir` は `config.example.yaml` の位置基準で解決されたまま。この部品で `run_train` を呼ぶと、合成データのモデルが実行PCの本物の `models/fundamental.txt`・`.json` を置き換える。`models/` は .gitignore なので `git status` に出ず、テストも緑のままで気づけない。実モデルができた後は pytest のたびに上書きされ、フェーズ 8・11 が合成モデルを読む。「models/ に何も書かない」系のテストも実ディレクトリを見て判定することになる
- 示し方：`load_config("config.example.yaml")` → `dataclasses.replace(cfg, role="exec", data_dir=…)` で `models_dir` は `C:\Users\81901\boatrace\models`、`reports_dir` は `C:\Users\81901\boatrace\reports`
- 取りうる選択肢：(a) test_train.py 用の設定部品で `models_dir`（と `reports_dir`）を tmp_path 配下に差し替え、tmp_path 配下であることを assert する (b) `tests/test_cli.py` の `valid_config` と同じく tmp_path に config を書いて `load_config` する (c) どちらの場合も、テストの前後でリポジトリ直下の `models/` が変わらないことを確かめるテストを 1 本足す

### [MAJOR] パイプラインのテストが「どの期間で学習し、どの期間で T を決めたか」を確かめていない

- 該当：A1・A2 の担保テスト（`tests/test_train.py::test_train_writes_model_and_json`）、W4 の流れ 5
- 理由：受入基準 ① の中心は「学習期間で学習」「T は検証期間の対数損失が最小」。`test_fit_temperature_*` は関数単体のテストで `run_train` が何を渡したかは見ない。パイプライン側の確認は「JSON の `valid.logloss` が JSON の T で計算し直した値と一致」だけで、T がどのデータで決まっていても通る。「学習の行数が一致」は JSON の自己申告。W4 の合成データ（`synth_day` 形）は着順が日付で回るだけで信号が無く、T は境界に張り付く見込みで、値からも配線の誤りが見えない
- 示し方：流れ 5 で `fit_temperature` に学習期間（または学習＋検証）のスコアを渡す反例の実装でも、plan に挙がったテストは全部通る。検証期間の行を `x_train` に混ぜる実装も、JSON の件数を別経路で数えていれば通る
- 取りうる選択肢：(a) `model.train_booster` と `model.fit_temperature` を記録係で包み、前者に渡った行数とラベルの合計が学習期間の対象艇、後者に渡ったレース数が検証期間の対象レースと一致することを assert (b) 学習期間と検証期間で最適な T が異なる合成データを作り、JSON の T が検証期間の格子で最小であり、学習期間で決めた T とは違うことを確かめる

## 確認できなかったこと

- LightGBM 4.6.0 が Python 3.14.6＋numpy 2.5.5＋scipy 1.18.1 で動くか（未導入・導入禁止のため未実行）。PyPI の JSON で 4.6.0 の依存は numpy>=1.17.0 と scipy だけ、wheel は py3-none-win_amd64、4.7.0 は narwhals>=1.15 を追加で要すると確認。`C:/Windows/System32` に vcomp140.dll・msvcp140.dll がある
- 仮決め 1 の退避策（4.7.0＋narwhals に切り替え）は plan 自身の制約「新しい依存は lightgbm（と numpy・scipy）だけ」と食い違う。発動したら導入せずに止めて要判断にする形が整合する（条件付きなので指摘に数えない）
- `deterministic=True`＋`force_row_wise` でスレッド数を固定せずにモデル文字列が一致するか（未実行）
- モデルファイルの改行：Windows のテキストモードで書くと CRLF。LF 固定（バイト列で書く）が無難
- 全期間での `stale_days` と学習の所要時間・メモリ（見積もりのみ。特徴量行列は約 150 万行 × 48 列 × float64 ≒ 0.6 GB）
- 実データ：data/processed はファイル名の一覧だけ見た（plan の前提と一致）
- 既存 ADR：s05 の vault-notes の 0012〜0015 だけ見た。plan は 0014・0015 と矛盾しない
- 仮決め 7（早期打ち切りに検証期間を使う）：spec「閾値や特徴量をいじるのは検証期間までに限る」の範囲内と読めるが、利用者がこの読みを採るかは未確認で、要判断に載せるのが妥当

コードと照合して plan の記述どおりだった点：`features._plan_day`・`_KDays`・`_list_table_dates`・`parse.read_processed` は実在。`pageparse._kproxy_src` は対象日の results・races のメタデータだけを読む。`FEATURE_COLUMNS` は 49 列で string は `grade` だけ。`split.DEFAULT_PERIODS`・`validate_periods`・`Config.models_dir`・`test_stub_exit_code` の train・L6 の記録係は plan のとおり。
