# review-code-W1-1（W1 の差分 `6fff3d8..ff1eec9`＝snap-W1-1 の評価、code-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W1 の差分は A1〜A10 をすべて満たしている。各基準に実装とテストがあり、範囲外の変更も無い。ROADMAP・report・features 全期間の実行は W2・W3 の担当。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 検証ゲート | — | 渡された結果は 1,298 passed / 1 skipped（passed が増え、skipped は 1 のまま）。reviewer は関係するテスト 33 件と leak 9 件を流し、すべて通った | 満たす |
| A2 GRADE_RANK | `boatev/features.py:162-164` | `tests/test_features.py::test_grade_rank_matches_parse_grades`（表の一致、`parse_b.GRADES` とキーの集合の一致、逆順で 0〜4） | 満たす |
| A3 build_day の符号化 | `features.py:188-194`（`_grade_rank`）、`:390` | `::test_build_day_encodes_grade`（5 値と null、6 艇とも同じ値、型が int）、`::test_base_columns`（SG を 4 に変更） | 満たす |
| A4 未知のグレードはエラー | `features.py:313`（races のループで検査）、`:390` | `::test_build_day_unknown_grade_is_error`（3 値 × entries のあり／なし）。entries なしの組は `:313` の検査を外すと落ちるので、検査を実際に縛っている | 満たす |
| A5 スキーマ・版・カテゴリのヒント | `features.py:59`、`:123`、`:131-132` | `::test_schema_order_and_types`（int32）、`::test_feature_columns_cover_spec_table`（`== ("jcd","wind_dir")`、`== model.MODEL_CATEGORICAL`）、`::test_features_version_is_2`、既存の `:888`（メタデータの版） | 満たす |
| A6 MODEL_FEATURES の整合 | `boatev/model.py:294-299` | `tests/test_model.py::test_model_features`（49 列、grade を含む、全列が数値型）、`::test_feature_matrix_nulls_to_nan`（49 列）、`::test_feature_matrix_encodes_grade_from_build_day`（0.0 / 4.0 / NaN）、既存の `trained` フィクスチャ | 満たす |
| A7 today も同じ符号 | build_day をそのまま使う（today.py は変更なし。plan 仮決め 6 どおり） | `tests/test_today.py::test_prepare_features_base_encodes_grade`（04 場 → 3、20 場 → 0、`build_day` の出力と一致）、既存の `::test_prepare_base_features_match_build_day` | 満たす |
| A8 リーク防止 | `FORBIDDEN_INPUTS`・`_RACES_DAY_COLUMNS`（`features.py:415`）は変更なし | `tests/test_features_leak.py` は差分ゼロで 9 passed | 満たす |
| A9 既存の assert | — | 書き換わった既存の assert は grade の旧仕様を表すもの（string 型、"SG"、48 列、string の grade 列）だけで、ほかは追加のみ（`git diff tests/` で確認） | 満たす |
| A10 文書 | `docs/spec.md:100`、`features.py:123,131`、`model.py:295-298` | 原文を確認。対応表、出典（番組表の開催名）、欠損値のまま渡すこと、`_IPPAN_RE` のシリーズだけが 0、約 8 割が欠損、の 5 点がすべて書かれている | 満たす |

## 指摘
なし

## 確認できなかったこと
- today で推定できない場が null になることは直接 assert されていない（合成の B は 04・20 の 2 場で、新テストは 2 場とも開催名を置き換える）。null の経路は `test_prepare_base_features_match_build_day`（元の B ではどちらの場も null、today の出力が build_day と一致）と `test_build_day_encodes_grade[None-None]` の組み合わせで間接的に押さえられているので指摘にしない
- spec.md:100 の行の出典の列は「前日までの成績から計算」のままで、グレードの出所（番組表）は左のセルにだけ書かれている。仕様の誤りではないので指摘にしない
- 版 "1" の features を train が読んだときの動き：train は features のメタデータの版を見ない（`boatev/train.py:258`）。値の入った string の grade 列は `model.feature_matrix` の cast で FundamentalModelError になるので黙って誤学習はしないと読んだ（実際には流していない）。W2 で全日を作り直すので W1 の範囲では問題にしない
- 見た場所：plan.md、brief.md、ルーブリック、差分の全体、`boatev/parse_b.py:100-146`、`boatev/train.py:50-120`、`boatev/model.py:325-360`、リポジトリ全体の `grade`・`CATEGORICAL_COLUMNS`・`MODEL_CATEGORICAL`・`FEATURES_VERSION` の参照
- 作業ツリーと ff1eec9 が同一であることを確かめてから関係するテストを流した。basetemp は削除済み。実データの CLI と `data/` には触れていない
