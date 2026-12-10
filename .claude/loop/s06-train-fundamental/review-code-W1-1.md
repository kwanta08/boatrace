---
task: s06-train-fundamental
review: code W1 R1
reviewer: code-reviewer（fable）
date: 2026-12-10
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

実装そのものに誤りは見つからなかった。止める理由は、対数損失の分母を固定するテストが 1 点欠けていることだけ。

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A2 softmax（欠場艇を除いて正規化、p_i = exp(s_i/T)/Σ） | `boatev/model.py:70` `softmax_by_race` | `test_softmax_by_race_sums_to_one`、`test_softmax_matches_formula`、`test_softmax_stable_and_shift_invariant` | 満たす（softmax の変異 6 種はすべて落ちた） |
| A2・仮決め 4 対数損失（対象レースの平均、自然対数、1e-15 で下切り） | `boatev/model.py:139` `race_log_loss`、`:123` `_target_races` | `test_race_log_loss_hand_computed` | 実装は満たす。「対象レースで平均」の分母をテストが固定していない（指摘 1） |
| A2・仮決め 3 温度 T（β = 1/T の凸最小化、T ∈ [0.05, 20]、境界フラグ、スコア差 0 なら 1.0） | `boatev/model.py:165` `fit_temperature` | `test_fit_temperature_recovers_true_t`、`_is_minimum`、`_flat_scores`、`_at_bound` | 満たす |
| A4・仮決め 5 校正表（等幅 10 区分、最後は 1.0 を含む、空は None） | `boatev/model.py:224` `calibration_table` | `test_calibration_table_hand_computed` | 満たす（変異 7 種はすべて落ちた） |
| A7 同着の対数損失（目標 = 1/勝者数） | `boatev/model.py:102` `race_targets`、`race_log_loss` | `test_race_log_loss_hand_computed` | 満たす |
| A11・仮決め 1 依存の固定 | `requirements.txt`（lightgbm==4.6.0・numpy==2.5.5・scipy==1.18.1）、`pyproject.toml` | `test_dependencies_pinned`、既存の `test_pins_match_installed` | 満たす |

A11 の追加確認：venv の配布物は固定と完全一致（narwhals などの余分は無い）。Python 3.14.6 で LightGBM 4.6.0 の小さな二値学習、`raw_score=True` の予測、`model_to_string` から `Booster(model_str=…)` への読み戻しが動き、スコアはビット一致（メモリ内のみ）。

## 指摘

### [MAJOR] 対数損失の「対象レースで平均」をテストが固定していない

- ファイル:行：`tests/test_model.py:88-107`（`test_race_log_loss_hand_computed`）。実装は `boatev/model.py:162` の `return float(per_race[races].mean())`
- 理由：仮決め 4 と W1 の節は「対象レースの平均」と定めているが、対数損失を数値で確かめるテストに対象艇の無いレースが 1 つも無い。`test_fit_temperature_is_minimum` は丸ごと除いたレースを含むが大小比較だけなので、分母が一律にずれても通る。W4 では中止レースや 1 着の無いレースが mask 全 False のまま groups に入る見込みで、本番で必ず通る経路になる。W4 のテストが同じ関数で計算し直すなら、フェーズ全体で分母が未検証のまま残る
- 失敗の示し方：一時コピーで `model.py:162` を `return float(per_race.mean())` に変えても `tests/test_model.py` は 10 件すべて通る（35 変異のうち契約に関わる生き残りはこれだけ）。再現入力：`groups=[0,0,0,5,5,5,5,9,9]`、`p=[0.5,0.3,0.2,nan,0.6,0.3,0.1,nan,nan]`、`won=[T,F,F,T,T,T,F,T,F]`、`mask=[T,T,T,F,T,T,T,F,F]`。現在の実装は 0.7752731973…（手計算と一致）、変異版は分母が 10 になりその 1/5
- 取りうる選択肢：(a) `test_race_log_loss_hand_computed` に対象艇の無いレースを足し、番号も連番でなくして（上の入力）、期待値が 2 レースの平均のままであることを assert (b) 別テスト `test_race_log_loss_ignores_races_without_targets`。ついでに（単独では止めない）：`T_MIN`・`T_MAX` の既定値を 0.5・5 に変える変異も生き残る。仮決め 3 の探索範囲 [0.05, 20] を固定する assert が無い

## 確認できなかったこと

- W4 が `race_log_loss` に渡す `groups` の作り方（train.py は未実装、plan から推定）
- `fit_temperature` の目的関数（下切り無し）と `race_log_loss`（1e-15 で下切り）のずれ：p が 1e-15 を下回るのはレース内のスコア差が 34.5·T を超えるときだけで docstring に明記。合成データ（T0 = 0.2・1・5、スコア ±800）では破綻しなかった。実データの生スコアの範囲では未確認
- Mac（開発PC）での cp314 wheel の有無
- 全体の pytest は再実行していない（`tests/test_model.py` と `tests/test_scaffold.py` の 15 件は全通過、差分 2 ファイルへの ruff 2 本はクリア）

境界の入力（空、1 艇だけのレース、1 レースだけ、pyarrow の ChunkedArray、負のレース番号、校正表の浮動小数の境界）は docstring どおり。`boatev.model` の呼び出し元は `tests/test_model.py` だけで、差分は W1 の 4 ファイルに収まっている。
