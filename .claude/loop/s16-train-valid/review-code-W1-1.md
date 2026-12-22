VERDICT: REVISE
BLOCKER: 1 / MAJOR: 0

（code-reviewer、W1 の 1 周目。差分は作業ツリー（基点 HEAD `c605772`）、コピー `C:/Users/81901/AppData/Local/Temp/s16/W1-1.diff`。2026-12-22）

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 列は 44 列で順序は FEATURE_COLUMNS のまま。除外リストの値は固定。部分集合かどうかを読み込み時に検査。grade・exhibition_time 系は残す。CATEGORICAL ⊂ MODEL_FEATURES | `boatev/model.py:294-329` | `tests/test_model.py::test_model_features`（:275-318） | 満たす |
| A2 `feature_matrix` は既定で 44 列。除外列の値・型が何でも、列ごと無くても結果が同じ | 本体の変更は不要（既定の引数が `MODEL_FEATURES`、`model.py:363`） | `test_feature_matrix_nulls_to_nan`、`test_feature_matrix_ignores_excluded_columns`（:361-374） | 満たす |
| A3 train は 44 列で学習し、除外列を読まない | 本体の変更は不要（`train.py:65-68,309,326`） | `test_feature_read_columns_exclude_model_excluded`、`test_train_writes_model_and_json` の 2 つの assert | 満たす |
| A4（model 側）`win_probs` は除外列の値に左右されない | `FundamentalModel.features` / `scores` | `test_win_probs_ignore_excluded_columns`（:499-515） | 満たす |
| A4（today 側）today の p が、除外列を null にした表で計算した p と一致する | today.py は変更なし（plan §3-3） | `tests/test_today.py::test_race_model_features_exclude_exhibition_columns`（:1366-1384） | **満たさない（BLOCKER）** |
| A5 理由と戻す条件をコードと spec に書く | `model.py` の 2 つの docstring、`docs/spec.md:107` | レビューで確認 | 満たす |
| A6 検証ゲート | — | 本体の再実行結果（1302 passed / 1 skipped）。変更・追加したテスト 9 件は手元でも通った | 満たす |

## 指摘

### [BLOCKER] today のテストの p の比較が、spy が上書きした値どうしの比較になっていて何も確かめていない
- 場所：`tests/test_today.py:1383-1384`（`p_nulled = fm.win_probs(nulled, prob_spy["mask"])` → `np.testing.assert_array_equal(prob_spy["p"], p_nulled)`）
- 理由：`prob_spy`（:1147-1165）は `model.FundamentalModel.win_probs` をクラスごと monkeypatch で差し替え、呼ばれるたびに `got.update(table=..., mask=..., p=out)` で記録を上書きする。テストの中の `fm.win_probs(nulled, ...)` も spy を通るので、`prob_spy["p"]` は `p_nulled` と同じオブジェクトに置き換わる。today の経路がどう壊れても通る。残りの assert（`fm.features == MODEL_FEATURES`、`null_count`）は today の p について何も言っていない。
- 失敗の示し方：同じフィクスチャでなぞると `prob_spy["p"] is p_nulled` → True、`prob_spy["table"] is nulled` → True、`run_race` 直後に取っておいた p について `p_today is p_nulled` → False（リポジトリ外の使い捨てテストで確認、削除済み）。
- 補足：同じ確認で、このフィクスチャの today の p は 6 艇とも 0.16666667 の一様分布だった。この世界での p の比較は区別する力が弱い。
- 直し方の候補：
  1. `run_race` の直後に `p_today = np.array(prob_spy["p"])`・`table`・`mask` を取っておき、それと比べる
  2. 比較用の p を spy を通らない経路で計算する（元の関数、または `model.softmax_by_race(...)` を直接）
  どちらでも、`run_race` の p が一様でない世界にするか、少なくとも `p_today` が一様でないことを assert する。

## 確認できなかったこと
- 読み込み時の `RuntimeError`（`model.py:316-320`）の分岐はテストで実行されていない。plan の A1 は値の固定と部分集合の確認だけを求めているので指摘にしない。条件と例外の内容はコードで確認。
- `_unknown_excluded` がモジュールの名前空間に残る。害は無いと判断。
- 合成モデルを作る他のテストが列数の変化に追従するかは rg で参照箇所を確かめただけ（全件は本体の 1302 passed を根拠）。
- 「49 列」の記述の残りは `tests/test_features.py:218` の `len(FEATURE_COLUMNS) == 49` だけで、これは features の出力の列数なので正しい。
- 範囲外の変更：差分は plan W1 の変更対象 5 ファイルだけ。

## 発見
- `prob_spy` は `FundamentalModel.win_probs` をクラスごと差し替えるので、テストの中で同じクラスのメソッドを後から呼ぶと記録が上書きされる。比べる値は先に取り出しておく。
- `rw` の世界の today の p は 6 艇とも一様（1/6）だった。既存の `test_race_computes_pstar_ev_stake_like_backtest` の p の比較も、この世界では区別する力が弱い可能性がある（範囲外）。

## 本体の確認（2026-12-22）
- 指摘の根拠は実在：`tests/test_today.py:1153-1156` の `win` が `got.update(table=table, mask=list(mask), p=out)` で上書きし、:1383 の `fm.win_probs` も同じクラスのメソッドなので spy を通る。本体も差分を読んだ段階で同じ箇所を確認していた
