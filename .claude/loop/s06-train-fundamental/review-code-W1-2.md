---
task: s06-train-fundamental
review: code W1 R2
reviewer: code-reviewer（fable）
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 1 件は解消し、新しい指摘は無い。全体のゲートも再実行して緑（ruff check クリア、ruff format --check 133 files、pytest 578 passed / 4 skipped）。

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A2 softmax（欠場艇を除いて正規化） | `boatev/model.py:70` `softmax_by_race` | `test_softmax_by_race_sums_to_one`、`test_softmax_matches_formula`、`test_softmax_stable_and_shift_invariant` | 満たす |
| A2・仮決め 4 対数損失 | `boatev/model.py:139` `race_log_loss`、`:123` `_target_races` | `test_race_log_loss_hand_computed`、`test_race_log_loss_ignores_races_without_targets`（新規） | 満たす（前周の欠落は解消） |
| A2・仮決め 3 温度 T | `boatev/model.py:165` `fit_temperature`、`:27-28` `T_MIN`・`T_MAX` | `test_fit_temperature_recovers_true_t`、`_is_minimum`、`_flat_scores`、`_at_bound`（既定範囲の両端を数値で固定） | 満たす |
| A4・仮決め 5 校正表 | `boatev/model.py:224` `calibration_table` | `test_calibration_table_hand_computed` | 満たす |
| A7 同着の対数損失 | `boatev/model.py:102` `race_targets`、`race_log_loss` | `test_race_log_loss_hand_computed`、`test_race_log_loss_ignores_races_without_targets` | 満たす |
| A11・仮決め 1 依存の固定 | `requirements.txt`、`pyproject.toml` | `test_dependencies_pinned`、`test_pins_match_installed` | 満たす |

## 指摘

なし。

## 確認できなかったこと

- `boatev/model.py` が前周とバイト単位で同じか：前周のハッシュを控えていない。更新時刻は 13:51:31（implementer が変異を試して戻したため）。全文を読み直し、前周の差分と行ごとに突き合わせて内容の違いは無い（272 行、`git hash-object` は `39b08273`）
- W4 が `race_log_loss` に渡す `groups` の作り方（train.py は未実装）
- `fit_temperature`（下切り無し）と `race_log_loss`（1e-15 で下切り）のずれ：実データの生スコアの範囲では未確認
- Mac（開発PC）での cp314 wheel の有無

## 前周指摘の解消状況

| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 対数損失の「対象レースで平均」をテストが固定していない | 解消 | `tests/test_model.py:110-121` `test_race_log_loss_ignores_races_without_targets`。一時コピーで `model.py:162` を `per_race.mean()` や `per_race.sum() / n_groups` に変えると落ちる |
| （単独では止めない）`T_MIN`・`T_MAX` の既定値を固定する assert が無い | 解消 | `tests/test_model.py:194`・`:203-206`。`T_MIN`・`T_MAX` を変える変異と既定引数を定数から切り離す変異はどれも落ちる |

再実行した 20 変異はすべて落ち、無変異では 11 件が通る。
