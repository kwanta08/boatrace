---
task: s06-train-fundamental
status: approved
revision: 2.2（rev 2 を review-plan-2 が APPROVE。2.1・2.2 は確認できなかったことの反映で、再評価なし。改訂履歴参照）
spec: docs/spec.md「モデル」段階 1、「検証」（期間の表・評価指標）、「前提と制約」（モデルの受け渡し）、「実装順序」10
roadmap: .claude/loop/ROADMAP.md フェーズ 7 train-fundamental
---

# plan: s06-train-fundamental — `boatev train` 段階 1（LightGBM 二値分類＋レース内 softmax＋温度 T）

## 目的

フェーズ 6 の特徴量表（`data/processed/features/`）と日付の分割（`boatev.split.DEFAULT_PERIODS`）を使い、学習期間で LightGBM の二値分類（1 着なら 1）を学習する。予測スコアをレース内で softmax 化し、温度 T を検証期間の対数損失が最小になる値に決める。モデルは LightGBM のテキスト形式、T は JSON で `models/` に保存する（pickle 不使用）。検証期間の対数損失と 10 区分の校正表を出す。

spec の原文（「モデル」段階 1）：「LightGBMの二値分類（1着なら1）で各艇のスコア s を出し、レース内でsoftmaxをかけて6艇の合計を1にする。温度 T は検証期間の対数損失が最小になる値に決める。」 p_i = exp(s_i/T) / Σ_{j∈race} exp(s_j/T)。「欠場艇は除いて残りの艇で正規化し直す」「校正は予測勝率を10区分に分け、予測と実際の1着率のずれで確認する」。「前提と制約」：「LightGBMの標準のテキスト形式と、T・α・βはJSONで保存する。pickleは使わない」。

## 受入基準と担保するテスト

ROADMAP フェーズ 7 の受入基準 ①②③ と、ブリーフ・CLAUDE.md の制約を分けて書く。テストはすべて合成データ（tmp_path）で、ネットワークに出ない。**テストの設定は data_dir・models_dir・reports_dir を全部 tmp_path 配下にする**（rev 2。`tests/test_features.py::make_cfg` は data_dir しか差し替えず、models_dir がリポジトリ直下の `models/` を指したままになるため。test_train.py の設定部品は 3 つを差し替え、tmp_path 配下であることを assert する）。

| # | 受入基準 | work-item | 担保するテスト |
|---|---|---|---|
| A1 | ① 学習期間の特徴量表で LightGBM 二値分類（ラベル = 1 着なら 1）を学習する。特徴量は `MODEL_FEATURES`（FEATURE_COLUMNS から grade を除いた 48 列）、カテゴリは jcd・wind_dir | W2・W4 | `tests/test_model.py::test_model_features`（MODEL_FEATURES = FEATURE_COLUMNS − {grade}、順序も同じ、KEY・META・オッズの列を含まない、カテゴリ ⊂ MODEL_FEATURES）、`test_feature_matrix_nulls_to_nan`（null → NaN、列順 = MODEL_FEATURES、int 列も float64）、`test_train_learns_signal`（1 号艇が勝ちやすい合成データで、検証の対数損失が一様（log 6）より小さい）、`tests/test_train.py::test_train_writes_model_and_json`（パイプライン：合成の parse・pageparse 形式の表 → run_features → run_train が終了 0）、`tests/test_train.py::test_trains_on_train_period_and_fits_t_on_valid`（rev 2。`model.train_booster` と `model.fit_temperature` を記録係で包む：train_booster に渡った x_train の行数・y_train の合計が「合成データから独立に数えた学習期間の対象艇数・勝ち数」と一致し、x_valid が検証期間の対象艇数と一致。学習期間と検証期間はレース数を変えて、件数で期間を見分けられるようにする） |
| A2 | ① 予測スコア（LightGBM の生スコア＝対数オッズ）をレース内で softmax し、欠場艇は除いて正規化する。T は検証期間の対数損失が最小になる値 | W1・W4 | `tests/test_model.py::test_softmax_by_race_sums_to_one`（mask で除いた艇は NaN、残りの和が 1）、`test_softmax_matches_formula`（手計算：2 艇なら p1 = 1/(1+exp(−(s1−s2)/T))、T を大きくすると一様に近づく）、`test_softmax_stable_and_shift_invariant`（スコア ±1000、レースごとに定数を足しても不変）、`test_race_log_loss_hand_computed`（2 レース、1 つは同着）、`test_fit_temperature_recovers_true_t`（T0 = 2.0 の softmax から勝者を引いた 5,000 レース、seed 固定、|T̂ − 2| / 2 < 0.1）、`test_fit_temperature_is_minimum`（T の格子 0.1〜10 のどの値でも loss(T̂) ≤ loss(T) + 1e-9）、`test_fit_temperature_flat_scores`（レース内のスコア差が全部 0 → T = 1.0、境界フラグ False）、`test_fit_temperature_at_bound`（スコアと勝ちが逆相関 → 境界フラグ True）、`tests/test_train.py::test_absent_and_canceled_excluded`（欠場艇・中止レースは学習の行にも softmax の正規化にも入らない）、`tests/test_train.py::test_trains_on_train_period_and_fits_t_on_valid`（rev 2。fit_temperature に渡ったスコアが「保存したモデルを読み戻して検証期間の対象艇の特徴量から計算したスコア」と一致し、レース数が検証期間の対象レース数と一致。JSON の T が、そのスコアで T の格子 0.1〜10 のどの値よりも対数損失が小さいか等しい） |
| A3 | ② モデルは LightGBM のテキスト形式、T は JSON で `cfg.models_dir` に保存（pickle 不使用）。読み戻すと同じ予測になる | W2 | `tests/test_model.py::test_save_load_round_trip`（保存 → 読み戻し：生スコアがビット一致、p が一致、T・特徴量の並びが一致。モデルファイルは UTF-8 テキストで `tree` で始まる。JSON は `allow_nan=False` で読める）、`test_load_rejects_mismatched_pair`（モデルファイルを書き換える → JSON の sha256 と合わず FundamentalModelError）、`test_load_rejects_missing_or_bad_json`、`test_save_keeps_old_pair_on_failure`（JSON の書き込みで例外 → 既存の JSON はそのまま、一時ファイルが残らない）、`test_no_pickle`（boatev/model.py・boatev/train.py のソースに `pickle`・`joblib` が無い）、`test_training_deterministic`（同じ入力で 2 回学習 → モデル文字列が一致） |
| A4 | ③ 検証期間の対数損失と 10 区分の校正表（予測確率の区分ごとの件数・予測の平均・実績 1 着率）を出す（標準出力と JSON） | W1・W4 | `tests/test_model.py::test_calibration_table_hand_computed`（区分の端：0.0・0.1 → 2 区分目・0.999・1.0 → 10 区分目、空の区分は件数 0・平均は None、NaN の行は数えない）、`tests/test_train.py::test_train_writes_model_and_json`（標準出力に検証の対数損失と 10 行の校正表、JSON の `valid.logloss` が JSON の T で計算し直した値と一致、校正表の件数の合計 = 検証の対象艇数） |
| A5 | テスト期間（`DEFAULT_PERIODS` の test）のデータで学習・評価をしない。テスト期間のファイルは開きもしない | W3・W4 | `tests/test_train.py::test_test_period_never_opened`（テスト期間の日に entries・races・results・before_info・features を置き、中身を壊したうえで、`pq.read_table`・`pq.read_schema`・`pq.read_metadata`・`pq.ParquetFile` が開いたパスを記録 → テスト期間の日のファイルが 1 つも無い。run_train は終了 0。陽性対照：学習・検証期間のファイルは記録される）、`tests/test_features.py::test_stale_days_does_not_open_later_k_days` |
| A6 | 時点ルール 5：オッズを勝率モデルに入れない。train は odds_win・payouts を読まない | W2・W4 | `test_model_features`（A1）、`tests/test_train.py::test_odds_and_payouts_not_read`（features の L6 と同じ記録係。odds_win・payouts の日のファイルを置いても記録されない。陽性対照：features・results・races は記録される） |
| A7 | ラベルと除外：ラベルは results.finish = 1。欠場艇（results.status = K）・results の行が無い艇・中止レース（races.canceled = True）・results が 1 行も無いレース・対象艇に 1 着の無いレースは学習と評価から除く。同着は両艇ラベル 1、対数損失の目標は 1/勝者数 | W4 | `tests/test_train.py::test_label_rows`（純粋関数：除外の理由ごとの件数、ラベル、目標の重み）、`test_absent_and_canceled_excluded`（A2）、`tests/test_model.py::test_race_log_loss_hand_computed`（同着） |
| A8 | features が今の入力・版で作られていない日（features の飛ばし判定が通らない日。エラーの日・ファイルの無い日を含む）が学習・検証期間にあれば、学習せず終了 1 で日と理由を出す（s05 の申し送り「features の終了コードが 1 の範囲では、エラーの日に古い出力が残っている」） | W3・W4 | `tests/test_features.py::test_stale_days_fresh_after_run`・`test_stale_days_detects_changed_input`・`test_stale_days_missing_features`・`test_stale_days_error_day`、`tests/test_train.py::test_stale_features_refused`（features の後に検証期間の日の before_info を書き換える → 終了 1、その日が出力に出る、models/ に何も書かない） |
| A9 | 学習・検証期間のどちらかに対象の日・レースが無いときは「データ不足」として終了 1、何も書かない。既存のモデルは残す | W4 | `tests/test_train.py::test_data_shortage`（検証期間に日が無い／対象レースが 0 → 終了 1、「データ不足」、tmp_path の models_dir に書かない）、`test_existing_model_kept_on_failure` |
| A9b | テストはリポジトリ直下の `models/`・`reports/` に書かない（rev 2） | W4 | `tests/test_train.py` の設定部品が models_dir・reports_dir を tmp_path 配下にして assert、`test_repo_models_dir_untouched`（パイプラインの run_train の前後で、リポジトリ直下の `models/` の有無とファイルの一覧・mtime・サイズが変わらない） |
| A10 | CLI：`boatev train [--config PATH]`。終了コード 0 成功 / 1 エラー（データ不足・features が古い・読めない）/ 2 使い方・設定 / 130 Ctrl-C。未知の引数はエラー | W4 | `tests/test_cli.py`（IMPLEMENTED に train を足す。既存の test_stub_exit_code から train が外れる）、`tests/test_train.py::test_cli_train`（`main(["train", "--config", …])` が run_train を呼ぶ、設定エラー → 2、未知の引数 → SystemExit 2）、`test_interrupt_returns_130` |
| A11 | 依存：lightgbm・numpy・scipy をバージョン固定で requirements.txt に足し、pyproject の dependencies に名前を足す。venv に入れる | W1 | `tests/test_model.py::test_dependencies_pinned`（requirements.txt に `lightgbm==`・`numpy==`・`scipy==`、pyproject に名前、`lightgbm.__version__` が固定値と一致）、既存の `tests/test_scaffold.py::test_pins_match_installed`（requirements-dev.txt の固定と venv に入っている配布物の集合が完全一致。lightgbm の導入で入る配布物はすべて固定する） |
| A12 | 検証ゲート全通過：ruff check・ruff format --check・pytest（回避策コマンド）。567 passed / 4 skipped を下回らない | 全体 | 本体の最終実行 |
| A13 | 実データでのスモーク：期間にデータがあれば実行、無ければ「データ不足で未実施」と明記（期間をずらさない） | 本体 | 本体が `boatev train` を実データで 1 回実行し、結果を report.md に書く（偵察の時点で検証期間の features は 0 日 → データ不足の見込み） |
| A14 | 記録：ROADMAP のフェーズ 7 の状態欄と申し送り、report.md（プロンプト / 変更 / 検証）、state.md、vault-notes.md | 本体 | 差分 |

## 前提（偵察で確かめた事実）

- `boatev/model.py` は 1 行のスタブ（`"""boatev.model（未実装）。"""`）。`boatev/cli.py` の `train` は未実装で終了 2（`tests/test_cli.py::test_stub_exit_code[train]`）
- `boatev/features.py`：`FEATURE_COLUMNS`（49 列、`grade` だけ string で常に null。他は int32 / float64）、`KEY_COLUMNS = ("race_id", "date", "boat")`、`META_COLUMNS`、`CATEGORICAL_COLUMNS = ("jcd", "wind_dir", "grade")`（jcd 1〜24、wind_dir 無風 0・北 1〜北西 8 の整数）、`FEATURES_VERSION = "1"`、`SCHEMAS["features"]`。1 行 = entries の 1 行で、ラベルは無い。欠場艇・中止レースの行もある
- 飛ばし判定：`features._plan_day(data_dir, date, kdays, force)`（features.py:568）＝ `_inputs_sha`（D の entries・races・before_info と窓の各日の results・races のメタデータの sha256）＋ `_check_kproxy` ＋ `parse.tables_up_to_date(..., SCHEMAS)`。`_KDays(data_dir)`（features.py:482）はコンストラクタで全期間の results・races のメタデータを読む。`_list_table_dates(data_dir, table)`（features.py:420）は名前だけ見る
- `boatev.parse.read_processed(data_dir, table, *, start, end, columns)`（parse.py:362）：両端ありは日付からパスを組み、ディレクトリを走査しない。table に features・results・races を使える。メタデータは落とす
- `boatev.split.DEFAULT_PERIODS`：train 2020-01-01〜2024-06-30 / valid 2024-07-01〜2025-06-30 / test 2025-07-01〜2026-06-30。`validate_periods` は重なり・逆転・名前の重複を ValueError
- results：status は F・L・K・S（K = 欠場。K の行は finish・展示・進入が null）、finish は 1〜6（同着は同じ着順が 2 艇）。races.canceled は K の中止で True（中止レースは results が無い）
- `Config.models_dir`（config の位置基準で解決、既定 `models`）。models/ は .gitignore 済みで、まだ無い
- 実データ（data/processed）の features は 10 日：2023-12-09（学習期間）、2025-12-09（テスト期間）、2026-11-09・2026-12-02〜08（どの期間にも入らない）。検証期間は 0 日
- LightGBM：venv に無い。`pip install --dry-run`：4.7.0 は narwhals・numpy・scipy を要する（narwhals はブリーフの許可範囲の外）。4.6.0 は numpy>=1.17.0・scipy だけで、wheel は py3-none-win_amd64。解決結果 numpy 2.5.5・scipy 1.18.1（どちらも cp314 の wheel）

## 仮決めした解釈（spec から読めず決めた点と、外れた場合の影響）

1. **LightGBM は 4.6.0 に固定**（ブリーフの許可は「LightGBM と、その依存の numpy / scipy」。4.7.0 は narwhals も入れる）。4.6.0 が Python 3.14 で動かなければ、**他のものは導入せずに W1 を BLOCKED で止め、要判断に積む**（rev 2。4.7.0＋narwhals への切り替えはブリーフの許可範囲の外なので利用者が決める）。外れた場合：requirements の 1 行を変えるだけ
2. **スコア s は LightGBM の生スコア（対数オッズ、`raw_score=True`）**。spec の「スコア s」を確率ではなく生スコアと読む（確率 p_bin を使うと softmax(log p_bin / T) と同じではなく、境界付近で歪む）。外れた場合：`scores()` の 1 か所
3. **T の探索は β = 1/T の凸最小化**：レース単位の交差エントロピーは β について凸（log-sum-exp が凸、目標の項は線形）なので、`scipy.optimize.minimize_scalar(method="bounded")` を β ∈ [1/20, 1/0.05]（T ∈ [0.05, 20]）で解く。最適値が境界から相対 1e-3 以内なら境界フラグを立てて警告を出す。レース内のスコア差が全部 0 なら T = 1.0
4. **検証期間の対数損失**：レースごとに −Σ_i y_i log p_i（y_i = 勝ち / 勝者数、同着は両艇に 1/2）を、検証期間の対象レースで平均する（自然対数、p は 1e-15 で下を切る）。比較のため T = 1 のときと一様（1/対象艇数）の値も出す
5. **校正表の 10 区分は等幅**（[0, 0.1), [0.1, 0.2), …, [0.9, 1.0]。最後は 1.0 を含む）。列は区分・件数・予測の平均・実績 1 着率（finish = 1 の割合。同着は両艇 1）。等分位にしない理由：モデル間・期間間で同じ区分で比べられる。外れた場合：`calibration_table` の区分の作り方だけ
6. **除外**（A7）：中止レース（races.canceled = True）、results が 1 行も無いレース、results の行が無い艇、欠場艇（status = K）、対象艇に finish = 1 が無いレース（不成立など）。F・L・S の艇は対象に残す（締切時点では走る予定の艇。ラベル 0）。ROADMAP s05 の申し送り「欠場艇と中止レースは学習・softmax の正規化から除く」に従う。除外の件数を理由ごとに出す
7. **早期打ち切りに検証期間を使う**：`num_boost_round` 上限 2000、検証期間の binary_logloss が 100 回改善しなければ止め、最良の回数のモデルを保存する。検証期間は spec で「温度 T、合成の α・β、EV 閾値の決定」に使う期間で、学習の回数もここで決める（テスト期間は使わない）。外れた場合（回数を固定したい）：定数を変えるだけ。報告する検証の対数損失は、同じ検証期間で打ち切りと T を決めた後の値なので楽観側に偏る（発見に書く）。**この読みは利用者の確認事項として state.md の要判断に載せる**（rev 2、review-plan-1 の「確認できなかったこと」）
8. **LightGBM のパラメータは model.py の定数**（`LGB_PARAMS`：objective binary、metric binary_logloss、learning_rate 0.05、num_leaves 31、min_data_in_leaf 20、feature_fraction 0.9、seed 0、deterministic True、force_row_wise True、verbose −1）。config.yaml には置かない（spec の config は閾値・ケリー係数・予算・間隔）。ハイパーパラメータの探索はしない。JSON に記録する
9. **grade は学習に入れない**（string で全行 null。出典は要判断のまま）。出典が決まって値が入ったら、整数の符号にして MODEL_FEATURES に足す（features 側の変更で FEATURES_VERSION も上がる）。カテゴリは jcd・wind_dir（LightGBM の categorical_feature）
10. **期間は `split.DEFAULT_PERIODS` の train・valid をそのまま使い、CLI で変えられない**（ブリーフ「無理に期間をずらして学習しない」、期間の確定はステップ 8 で利用者）。`run_train` はテスト用にキーワード引数 `periods` を受けるが、`validate_periods` を通し、名前 `test` の期間のデータは読まない
11. **読み方**：期間ごとに `read_processed(data_dir, "features", start=期間の始め, end=期間の終わり, columns=race_id・boat・MODEL_FEATURES)`、results は `columns=race_id・boat・finish・status`、races は `columns=race_id・canceled`。テスト期間の日付は範囲に入らない
12. **鮮度の確認は features の飛ばし判定と同じ規則**（A8）。features.py に公開関数を足す：`entry_dates(data_dir, start, end)`（entries のある日、`_list_table_dates` の範囲絞り）と `stale_days(data_dir, dates) -> list[tuple[date, str]]`（`_plan_day(..., force=False)` でエラーなら理由、飛ばしにならなければ「features が無い・古い」）。`_KDays` にキーワード引数 `before: date | None = None` を足し、`stale_days` は `before = max(dates)` で窓に要らない日（＝ max(dates) 以降の日。テスト期間を含む）のメタデータを開かない。既定 None は今と同じ挙動（features の既存の呼び出しは変えない）
13. **保存**：`cfg.models_dir/fundamental.txt`（`booster.model_to_string(num_iteration=最良の回数)` を UTF-8 のバイト列で書く。改行は LightGBM の出力のまま LF で、テキストモードの CRLF 変換を通さない。sha256 はこのバイト列で取る）と `cfg.models_dir/fundamental.json`（下の形）。どちらも `.` 始まりの一時ファイルに書いて `os.replace`。順序はモデル → JSON（JSON にモデルの sha256 を入れ、読み戻しで照合するので、途中で止まると読み戻しがエラーになり、古い JSON と新しいモデルの組を黙って使わない）。T は読み戻したモデル（`lgb.Booster(model_str=保存する文字列)`）のスコアで決める（保存したものと評価したものが同じ）。読み戻しはファイルを Python で読んで `model_str` で渡す（Windows の非 ASCII パス対策）
14. **上書き**：再学習は `fundamental.txt`・`fundamental.json` を置き換える（旧版は残さない。再生成できる出力）。フェーズ 8 の α・β は、この JSON の model_sha256 を控えて組を確かめる（申し送り）
15. **CLI の形**：`boatev train [--config PATH]`（既存の features・parse と同じく `--config` の既定は ./config.yaml）。段階 2（α・β）はフェーズ 8 で同じコマンドに足す。今回は段階 1 だけを実行し、最後に「段階 2（α・β）は未実装（フェーズ 8）」と出す

### fundamental.json の形

```json
{
  "format": "boatev.fundamental/1",
  "model_file": "fundamental.txt",
  "model_sha256": "<モデルファイルの sha256>",
  "temperature": 1.23,
  "temperature_at_bound": false,
  "score": "raw",
  "features": ["boat", "racer_class", "..."],
  "categorical_features": ["jcd", "wind_dir"],
  "features_version": "1",
  "lightgbm_version": "4.6.0",
  "params": {"objective": "binary", "...": "..."},
  "best_iteration": 123,
  "periods": {"train": ["2020-01-01", "2024-06-30"], "valid": ["2024-07-01", "2025-06-30"]},
  "data": {"train": {"days": 0, "races": 0, "rows": 0, "excluded": {"...": 0}}, "valid": {"...": 0}},
  "valid": {"logloss": 0.0, "logloss_t1": 0.0, "logloss_uniform": 0.0, "races": 0, "rows": 0,
            "calibration": [{"lo": 0.0, "hi": 0.1, "n": 0, "mean_p": null, "win_rate": null}]},
  "created_at": "2026-12-10T12:00:00+09:00"
}
```

NaN は入れない（`allow_nan=False`、空の区分は null）。

## 制約

- spec・CLAUDE.md：pathlib、ネットワークに出ない（テスト）、pickle を使わない、テスト期間のデータで学習・評価・バックテストをしない、オッズを勝率モデルの特徴量に入れない、Python 3.14、依存はバージョン固定ファイルから
- ブリーフ：新しい依存は lightgbm（と依存の numpy・scipy）だけ。取得・data/raw/・長期分の parse・pageparse・features をしない。フェーズ 8 に進まない
- 既存の呼び出し元：`features._KDays(data_dir)` の既存の呼び出し（run_features）と features の出力・`FEATURES_VERSION` を変えない。`read_processed` は変えない。`tests/test_cli.py` は IMPLEMENTED に train を足すだけ
- Vault に boatrace の ADR は無い。s05 の vault-notes の ADR 0014（特徴量表はラベルを持たず、フェーズ 7 が results と突き合わせる）・0015（分割はテスト期間を既定で返さない）に沿う

## work-item

### W1 依存の追加と計算部（`requirements.txt`、`pyproject.toml`、`boatev/model.py` の前半、`tests/test_model.py` の前半）— A2・A4・A7（同着）・A11

- requirements.txt に `lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1`（アルファベット順に挿入）、pyproject の dependencies に `lightgbm`・`numpy`・`scipy`。`.venv/Scripts/python.exe -m pip install -r requirements-dev.txt` で入れ、`import lightgbm` と小さな学習が動くことを確かめる（動かなければ仮決め 1 のとおり、他のものを導入せずに BLOCKED で返す）。導入後の venv の配布物の集合が requirements-dev.txt の固定と完全一致すること（既存の `test_pins_match_installed`）
- model.py（docstring を書き直す）：
  - `race_groups(race_ids) -> np.ndarray`（race_id の列 → 0 始まりのレース番号、`np.unique(..., return_inverse=True)`）
  - `softmax_by_race(scores, groups, temperature, mask=None) -> np.ndarray`（mask が False の艇は NaN、残りでレースごとに最大値を引いて softmax。対象艇の無いレースは全部 NaN）
  - `race_targets(won, groups, mask) -> np.ndarray`（対象艇の勝ち / レースの勝者数、対象外は 0）
  - `race_log_loss(p, y, groups, mask) -> float`（仮決め 4。対象レースの平均）
  - `fit_temperature(scores, y, groups, mask, *, t_min=0.05, t_max=20.0) -> tuple[float, bool]`（仮決め 3）
  - `calibration_table(p, won, mask, bins=10) -> list[dict]`（仮決め 5）
- テスト：A2・A4 の表の `test_softmax_*`・`test_race_log_loss_hand_computed`・`test_fit_temperature_*`・`test_calibration_table_hand_computed`、A11 の `test_dependencies_pinned`
- 壊しうる既存挙動：無し（新規モジュールの中身と依存の追加だけ）

### W2 LightGBM の学習・予測と保存・読み戻し（`boatev/model.py` の後半、`tests/test_model.py` の後半）— A1・A3・A6

- `MODEL_FEATURES`（仮決め 9）、`MODEL_CATEGORICAL = ("jcd", "wind_dir")`、`LGB_PARAMS`・`NUM_BOOST_ROUND = 2000`・`EARLY_STOPPING_ROUNDS = 100`（仮決め 7・8）
- `feature_matrix(table: pa.Table) -> np.ndarray`（MODEL_FEATURES の順、float64、null → NaN。列が欠けていれば KeyError ではなく `FundamentalModelError`）
- `train_booster(x_train, y_train, x_valid, y_valid) -> tuple[str, int]`（学習してモデル文字列（最良の回数まで）と最良の回数を返す）
- `class FundamentalModel`：`booster`・`temperature`・`meta`。`scores(table) -> np.ndarray`（生スコア）、`win_probs(table, mask=None) -> np.ndarray`（race_id でレースを作り softmax_by_race）
- `save_fundamental(models_dir, model_text, meta) -> tuple[Path, Path]`（仮決め 13。meta に model_sha256・model_file・format を入れて JSON を `allow_nan=False`・`ensure_ascii=False`・UTF-8 で書く）、`load_fundamental(models_dir) -> FundamentalModel`（JSON の format・sha256・features と booster.feature_name() の一致、T が正の有限値を確かめ、合わなければ `FundamentalModelError`）
- テスト：A1 の `test_model_features`・`test_feature_matrix_nulls_to_nan`・`test_train_learns_signal`、A3 の `test_save_load_round_trip`・`test_load_rejects_*`・`test_save_keeps_old_pair_on_failure`・`test_no_pickle`・`test_training_deterministic`
- 壊しうる既存挙動：無し

### W3 features の鮮度確認の公開関数（`boatev/features.py`、`tests/test_features.py` に追加）— A5・A8

- 仮決め 12 の `entry_dates(data_dir, start, end) -> list[date]`・`stale_days(data_dir, dates) -> list[tuple[date, str]]`、`_KDays(data_dir, *, before=None)`
- `stale_days` は dates が空なら `[]`。`_plan_day` を force=False で呼び、`plan.error` があれば (日, error)、`plan.skipped` が False なら (日, "features が無いか古い。boatev features を実行する")
- テスト：`test_stale_days_fresh_after_run`（run_features の後は空）、`test_stale_days_detects_changed_input`（窓の日の results のメタデータ・D の before_info を書き換えるとその日が出る）、`test_stale_days_missing_features`（features のファイルを消す）、`test_stale_days_error_day`（before_info が無い日はエラーの理由つき）、`test_stale_days_does_not_open_later_k_days`（max(dates) 以降の日の results・races を壊し、`pq.read_schema` 等の記録に出ない。`_KDays()` の既定は今までどおり全日を読む）
- 壊しうる既存挙動：`_KDays` の既定の挙動（既存の features テストを変更せずに通すことで担保）。features の出力・`FEATURES_VERSION` は変えない

### W4 `boatev train`（`boatev/train.py` を新設、`boatev/cli.py`、`tests/test_train.py` を新設、`tests/test_cli.py`）— A1・A2・A4〜A10

- `label_rows(features_table, results_table, races_table) -> Labeled`（純粋関数。対象の mask・won・groups・除外の理由ごとの件数。仮決め 6）
- `run_train(cfg, *, periods=DEFAULT_PERIODS) -> int` の流れ：
  1. `validate_periods`、train・valid を名前で引く（無ければ ValueError）
  2. 期間ごとに `features.entry_dates`。どちらかが 0 日 → 「データ不足：<期間名>（<始め>〜<終わり>）に features の対象日が無い」終了 1
  3. 両期間の「entries のある日 ∪ features のファイルがある日」をまとめて `features.stale_days`。1 日でもあれば日と理由を出して終了 1（「boatev features --from … --to … を終了 0 で通してから」）。features のある日も足すのは、entries が消えて features だけ残った日を read_processed が読んでしまうのに、entries の日だけの確認では素通りするため（rev 2.2、review-code-W3-1 の確認できなかったこと。`stale_days` はその日に「entries が無い」を返す）。features の日の一覧には features.py に公開の小関数を足してよい（例：`entry_dates` を一般化した `table_dates(data_dir, table, start, end)`。`entry_dates` の挙動は変えない）
  4. 期間ごとに read_processed で features・results・races を読む（仮決め 11）→ `label_rows`。対象レースが 0 → データ不足で終了 1
  5. `train_booster` → 文字列から読み戻した booster で検証期間のスコア → `fit_temperature` → 対数損失（T̂・T=1・一様）と校正表
  6. `save_fundamental`、標準出力に期間ごとの日数・レース数・行数・除外の件数、最良の回数、T（境界なら警告）、対数損失 3 つ、校正表、保存先、経過秒、「段階 2（α・β）は未実装（フェーズ 8）」
  7. 終了コード：0 / 1（データ不足・features が古い・OSError・ArrowException・FundamentalModelError）/ 130（KeyboardInterrupt。何も書かない）
- train.py は model.py の関数を `from boatev import model` のモジュール属性経由（`model.train_booster(...)`・`model.fit_temperature(...)` など）で呼ぶ。`from boatev.model import ...` で束縛しない（rev 2.1。記録係のテストを monkeypatch で効かせるため、review-plan-2 の確認できなかったこと）
- cli.py：`_add_train_args`（`--config`）、`_run_train`（設定エラー → 2）、`main` の実装済みに train を足す、docstring の実装済みの列挙
- テスト（パイプライン：test_features.py の place_day・place_before を使い、学習期間の終わり 2024-06-xx の約 20 日と検証期間の始め 2024-07-xx の約 10 日に合成の表を書き、run_features → run_train）：A1〜A10・A9b の表の `tests/test_train.py::*`、`tests/test_cli.py` の IMPLEMENTED
  - 設定部品は data_dir・models_dir・reports_dir を tmp_path 配下に差し替え、tmp_path 配下であることを assert する（rev 2）
  - 合成の着順は学習できる信号を持たせる（rev 2）：test_features の `synth_day` は着順が日付で回るだけなので使わず、1 号艇が勝ちやすい（例：レースごとの決まった並びで 1 号艇が約半分のレースで 1 着）着順の 1 日分の表を test_train.py で作る。学習期間と検証期間で 1 日のレース数を変え、記録係の件数で期間を見分けられるようにする
  - 欠場艇（status = K）・中止レース（races.canceled = True、results なし）・同着を含む日を混ぜる
  - `test_stale_features_refused` に、features を作った後で検証期間のある日の entries を消す場合（features だけ残る日）も足す（rev 2.2）
- 壊しうる既存挙動：cli の他のコマンド（test_cli の既存テストを通す）

## 本体が行う実データのスモーク（W4 の後）

- `boatev train`（config.yaml、実データ）を 1 回だけ実行する。偵察のとおり検証期間の features が 0 日なら「データ不足」で終了 1・models/ に何も書かれないことを確かめ、report.md に「データ不足で未実施」と書く。期間はずらさない。テスト期間の 2025-12-09 は範囲に入らないので読まれない
- 長期分の features は作らない（ブリーフ）

## スキーマ変更

- 無し（data/processed の表は変えない。models/ に 2 ファイルを新しく書く）

## やらないこと

- 段階 2（オッズとの合成、α・β）、バックテスト、買い目、today（フェーズ 8 以降）
- 期間を CLI・config で変える口、ハイパーパラメータの探索、ウォークフォワード、レポートのファイル出力（HTML・CSV はフェーズ 10）
- grade の符号化（出典は要判断のまま）
- 取得・data/raw/・長期分の parse・pageparse・features、テスト期間のデータでの学習・評価
- main へのマージ、既存の要判断への対応

## 改訂履歴

- rev 1（2026-12-10）：初版
- rev 2（2026-12-10）：review-plan-1（REVISE、MAJOR 2）に対応
  - MAJOR 1（テストの models_dir が実リポジトリの models/ を指す）→ 受入基準の前書き・A9b・W4 の設定部品：data_dir・models_dir・reports_dir を tmp_path 配下にして assert、`test_repo_models_dir_untouched` を新設
  - MAJOR 2（どの期間で学習し T を決めたかをパイプラインで確かめていない）→ A1・A2 に `test_trains_on_train_period_and_fits_t_on_valid`（train_booster・fit_temperature の記録係、件数で期間を見分ける、T の格子で最小）、W4 の合成データに信号を持たせ、期間ごとにレース数を変える
  - 確認できなかったことへの対応：仮決め 1 の退避策を「導入せず BLOCKED・要判断」に、仮決め 13 のモデルファイルを LF のバイト列に、仮決め 7 を要判断（確認事項）に、A11 に既存の `test_pins_match_installed`（venv の配布物と固定の完全一致）を明記
- rev 2.1（2026-12-10）：review-plan-2 APPROVE。確認できなかったことの「記録係の差し込み先」を W4 に 1 行明記（train.py は model の関数をモジュール属性経由で呼ぶ）。再評価なし
- rev 2.2（2026-12-10）：review-code-W3-1 の確認できなかったこと（entries が消えて features だけ残った日が鮮度確認を素通りする）を W4 の手順 3 とテストに反映。確認の対象を「entries のある日 ∪ features のある日」にする。再評価なし（W4 のコード評価で見る）
