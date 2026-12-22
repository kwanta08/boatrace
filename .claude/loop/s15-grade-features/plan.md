---
task: s15-grade-features
status: approved
revision: 2
---

# plan — grade（開催グレード）を順序の数値符号で特徴量に入れ、features を全期間で作り直す

> revision 2（2026-12-22）：revision 1 の評価（`review-plan-1.md`：MAJOR 1。「一般=0」とだけ書くと普通の一般戦も 0 と読めるが、実際は `parse_b.py:106-114` の `_IPPAN_RE` に当たる名前の決まったシリーズだけが 0 で、スポンサー杯などの普通の一般戦の大半は null）に対応し、§1 に `_IPPAN_RE` の中身、§3-2 の理由、A10 の spec の文言、A12 の report（「一般」の内訳を train / valid で）を直した。あわせて評価の「確認できなかったこと」の注意から、A13 に ROADMAP の古くなる記述（:104・:109・:130）へ s15 での変更の注記を足すこと、A7 に today --race 側は同じ build_day を通ること（専用テストは置かない）を書いた。符号化そのものは変えていない。

## 1. 背景と偵察の結果（plan の前提）

- **利用者の決定（2026-12-22、brief.md）**：grade を特徴量に追加してから features 全期間を回す（後から入れると features 再実行＋再学習になるため）。
- **brief.md「承認済みの方針」**（原文の要約。全文は `.claude/loop/s15-grade-features/brief.md`）：
  1. grade を数値符号化して features の出力と `MODEL_FEATURES` に追加する。符号化は順序尺度（例：一般=0, G3=1, G2=2, G1=3, SG=4 のような単調な対応）。実際の grade 値の集合はコードとデータで確認し、対応表を spec / コードに明記する。推定不能（null）の扱いは偵察して決め、理由を記録する
  2. `FEATURES_VERSION` を "1" → "2"。旧コメント・docstring の grade の記述を実態に合わせる。today 側の特徴量生成も同じ符号化で揃える（today の実データ実行はしない）
  3. テスト：grade 符号化・null 扱い・MODEL_FEATURES 整合の単体テストを追加。リーク防止テスト L1〜L9 が通ること。既存テストが壊れないこと（開始時 1,282 passed / 1 skipped）
  4. `boatev features` を全期間（既定範囲、2020-01-01〜2026-12-09 の 2,535 日）で実行。範囲を分けた並行実行は、出力が日単位で独立で安全だと確認できた場合のみ可
  5. 実行後の検証を report.md に（期間ごとの日数と行数［テスト期間は件数だけ］、特徴量ごとの null 率［train / valid］、grade の分布と null 件数［train / valid］、直前情報の null 率の train と valid の違い、エラーの日の内容）
  6. コミットして feature/boatev へ push。ROADMAP に s15 節。vault-notes.md
- **grade の出所（コードで確認）**：`boatev/parse_b.py:40` `GRADES = ("SG", "G1", "G2", "G3", "一般")`、`:117-146` `infer_grade(event_name)` は B の開催名（番組表＝締切前に公開）から推定し、返す値は `GRADES` のどれかか `None`。`boatev/parse_b.py:294,339` で races の行の `grade` に入る（`boatev/parse.py:55` races スキーマ `("grade", string)`）。
- **features の今の扱い**：`boatev/features.py:123` `("grade", _STR)`（コメント「いまは常に null。出典は要判断」＝古い）、`:132` `CATEGORICAL_COLUMNS = ("jcd", "wind_dir", "grade")`（学習でカテゴリとして扱う列の「ヒント」。参照は `tests/test_features.py:219` だけ）、`:377` `"grade": race.get("grade")`（文字列のまま）、`:402` `_RACES_DAY_COLUMNS` に grade を含む、`:59` `FEATURES_VERSION = "1"`。`boatev/model.py:294-299` `MODEL_FEATURES = FEATURE_COLUMNS から grade を除いた 48 列`（docstring「grade は string で全行 null のため入れない（plan 仮決め 9）」＝古い）、`:301` `MODEL_CATEGORICAL = ("jcd", "wind_dir")`。`model.feature_matrix`（`:332-349`）は各列を float64 に cast し null を NaN にする（string の grade は cast できないので除いていた）。
- **today の経路（コードで確認）**：`today --prepare`（`boatev/today.py:590,620`）と `today --race`（`:1138,1330`）はどちらも `features.day_inputs`（races は `_RACES_DAY_COLUMNS` の列）で当日の races を読み、`features.build_day` をそのまま呼ぶ。当日の races は parse が B(D) から作るので grade は同じ `infer_grade`。→ **build_day の中で符号化すれば today も同じ符号になる**（today 専用のコード変更は不要。テストで固定する）。`prepared.json` の `features_version` 照合（`:477`）で版 "1" の準備は使えなくなる（このPCに `data/today/` は無い）。
- **下流（コードで確認）**：`boatev/train.py:66-67` `FEATURE_READ_COLUMNS` と `:309,326` は `model.MODEL_FEATURES` を使う。`boatev/backtest.py:1374` はモデルの JSON の `features` の列を読む。`model.load_fundamental` は JSON の `features` とモデルの特徴量名の一致だけを見る（`MODEL_FEATURES` との照合は無い）。このPCに `models/` は無い（学習前）。
- **実データの grade の値**（`data/processed/races/` 全 2,535 日、スクリプトはリポジトリ外 `C:/Users/81901/AppData/Local/Temp/s15/grade_recon.py`、出力 `grade_recon.txt`。**テスト期間は行数と「GRADES 以外の値の件数」だけ数え、分布は見ていない**）：
  | 期間 | races 行 | 一般 | G3 | G2 | G1 | SG | null |
  |---|---|---|---|---|---|---|---|
  | train（2020-01-01〜2024-06-30、1,643 日） | 251,820 | 19,380（7.70%） | 11,256（4.47%） | 3,048（1.21%） | 12,372（4.91%） | 2,388（0.95%） | 203,376（80.76%） |
  | valid（2024-07-01〜2025-06-30、365 日） | 56,316 | 7,452（13.23%） | 2,292（4.07%） | 648（1.15%） | 2,820（5.01%） | 504（0.89%） | 42,600（75.64%） |
  | test（365 日） | 55,656 | — | — | — | — | — | —（GRADES 以外の値 0 件） |
  | 2026-07 以降（162 日） | 25,128 | 13.23% | 4.92% | 1.10% | 4.68% | 0.86% | 75.21% |
  - 値の集合は全期間で `GRADES ∪ {null}`（GRADES 以外 0）。null は train 2,164 種・valid 587 種の開催名で、上位は「マンスリーBOATRACE杯」「サッポロビールカップ」「サンケイスポーツ杯」「日本財団会長杯」などスポンサー名・冠の一般戦の名前（一般戦の可能性が高いが、開催名だけでは一般と言い切れない）
  - **「一般」が指すもの**：`infer_grade` が「一般」を返すのは、開催名が `_IPPAN_RE`（`boatev/parse_b.py:106-114`：ルーキーシリーズ・ヴィーナスシリーズ・ヴィーナスS第N戦・にっぽん未来プロジェクト競走・ミッドナイトボートレース・MNBR・一般戦）に当たるときだけ（その前に SG〜G3 の規則に当たらないこと）。スポンサー名の普通の一般戦はどの規則にも当たらず null（`:146`）。つまり **符号 0 は「名前で一般格と分かるシリーズ」で、普通の一般戦の大半は null 側**に入る。train → valid の「一般」の割合の差（7.70% → 13.23%）はこのシリーズの数の差と見られる（W2 の report で内訳を出す）
- **features の実行の性質（コードで確認、並行の可否）**：`run_features`（`boatev/features.py:700-791`）は対象日の判定を先に全部作り、やり直す日の最初の日の 365 日前から results・races を 1 日ずつ `History` に足しながら「D を作ってから D を足す」で進む。D の出力は D の entries・races・before_info と窓（D−365〜D−1）の K だけで決まり、他の日の features の出力を読まない。書き込みは日ごとに一時ファイル → `os.replace`（`boatev/parse.py:298-303`）。→ **範囲を分けた並行実行は正しさの点では安全**（各プロセスが自分の範囲の最初の日の窓から History を作る）。ただし各プロセスが全 K のメタデータ（5,070 ファイル）と窓 365 日分を重複して読む。偵察で races 2,535 ファイルの 3 列読みは 45 秒（約 57 ファイル/秒）だったので、全期間の読み込み（日あたり約 10 ファイル、計 3 万前後）は単一プロセスで 1 時間程度と見込む
- **既存の features**：`data/processed/features/` に版 "1" の 10 日分（2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08）。版を上げるので全日やり直しになる。entries は 2,535 日（2020-01-01〜2026-12-09）
- **開始時の検証ゲート**：HEAD `6fff3d8`、ruff check exit 0・ruff format --check exit 0（264 files）・pytest **1,282 passed / 1 skipped**（84 秒、brief と一致）

## 2. 受入基準（受入テスト）

| # | 基準 | 担保するテスト | work-item |
|---|---|---|---|
| A1 | 検証ゲート：`ruff check .`・`ruff format --check .` exit 0、pytest 全通過（開始時 1,282 passed / 1 skipped。passed は増え、skipped は 1 のまま） | 検証コマンド（§6） | W1 |
| A2 | 符号の対応表：`features.GRADE_RANK == {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}`、キーの集合が `parse_b.GRADES` と一致、`parse_b.GRADES` の並び（SG→一般）の逆順で値が 0,1,2,3,4 と単調に増える | `tests/test_features.py::test_grade_rank_matches_parse_grades` | W1 |
| A3 | build_day の符号化：races の grade が `一般`・`G3`・`G2`・`G1`・`SG` なら features の `grade` は 0・1・2・3・4（int）、同じレースの 6 艇とも同じ値。null は null（欠損値のまま） | `tests/test_features.py::test_build_day_encodes_grade`（5 値＋null を parametrize）、既存 `::test_base_columns` の `grade="SG"` の期待値を 4 に | W1 |
| A4 | 未知の grade：races の grade が GRADES 以外の文字列（`"G4"`・`""`・`"一般戦"`）なら build_day は `FeatureError`（その日のエラー）。entries の無いレースの races の行でも同じ（風向の検査 `features.py:300` と同じ扱い） | `tests/test_features.py::test_build_day_unknown_grade_is_error`（entries のあるレース・無いレースの 2 通り） | W1 |
| A5 | スキーマと版：`SCHEMAS["features"]` の `grade` は `int32`、`FEATURES_VERSION == "2"`、`CATEGORICAL_COLUMNS == ("jcd", "wind_dir")`（grade は順序の数値なのでカテゴリのヒントから外す）。run_features が書いた features のメタデータ `boatev.features_version` は "2" | 既存 `tests/test_features.py::test_schema_order_and_types` の grade の型を int32 に、`::test_feature_columns_cover_spec_table`（:165-219）に `CATEGORICAL_COLUMNS == model.MODEL_CATEGORICAL` を足す、新 `::test_features_version_is_2`、既存の runner のテスト（:849 のメタデータの版の確認）はそのまま通る | W1 |
| A6 | MODEL_FEATURES の整合：`model.MODEL_FEATURES == features.FEATURE_COLUMNS`（49 列、grade を含み順序もそのまま、重複なし）、MODEL_FEATURES の全列が `SCHEMAS["features"]` で整数か浮動小数の型、`MODEL_CATEGORICAL == ("jcd", "wind_dir")` のまま。`feature_matrix` は build_day の出力の表（grade 一般・SG・null の行を含む）から grade の列を 0.0・4.0・NaN にする。合成データの学習（既存の `trained` フィクスチャ）が 49 列で通る | `tests/test_model.py::test_model_features`（48 → 49、grade を含む、全列が数値型）、`::test_feature_matrix_nulls_to_nan`（48 → 49、string の grade の列を外す）、新 `::test_feature_matrix_encodes_grade_from_build_day` | W1 |
| A7 | today も同じ符号：`today --prepare` の `features_base.parquet` の grade は、当日の B の開催名から parse が推定した grade を A2 の表で符号にした値（例：開催名に `G1` を含む場は 3、推定できない場は null）で、`build_day` の出力と一致する。today --race（`today.py:1138,1330`）は同じ `features.day_inputs`・`build_day` を通るので符号は同じ（専用のテストは置かない） | `tests/test_today.py::test_prepare_features_base_encodes_grade`（合成の B の開催名を場ごとに変える。`tests/test_parse.py:547` の `B_BYTES.replace` と同じやり方）、既存 `::test_prepare_base_features_match_build_day` | W1 |
| A8 | リーク防止：`tests/test_features_leak.py` の L1〜L9 を期待値を変えずに通す。grade は races（B の番組表由来）だけから作り、results・odds_win・payouts を読まない（`FORBIDDEN_INPUTS` と `_RACES_DAY_COLUMNS` は変えない） | `tests/test_features_leak.py` 全件（無変更） | W1 |
| A9 | 既存テストを壊さない：既存の assert を変えてよいのは、grade の旧仕様（文字列・MODEL_FEATURES から除外・48 列・CATEGORICAL_COLUMNS に grade）を表すものだけ。それ以外の既存の assert は変えない（追加のみ） | 既存テスト全件（`git diff tests/` をコード評価で確認） | W1 |
| A10 | 文書：`docs/spec.md` の特徴量設計（:100 の「場の特性」のグレード）に符号の対応表（一般=0, G3=1, G2=2, G1=3, SG=4）と、出典（番組表の開催名から推定）と、推定できないものは欠損値のまま渡すことを書く。あわせて「一般（0）は開催名で一般格と分かるシリーズ（ルーキーシリーズ・ヴィーナスシリーズ・ミッドナイトなど、`parse_b._IPPAN_RE`）だけで、スポンサー名などの普通の一般戦は推定できず欠損値（学習期間の races で約 8 割が欠損）」を書く。`features.py:123` の旧コメント、`model.py:295-299` の docstring、`features.py:131-132` のヒントのコメントを実態に合わせる | 全体差分のコード評価で原文を確認 | W1 |
| A11 | features 全期間：`.venv/Scripts/python.exe -m boatev features --config config.yaml`（範囲指定なし＝entries のある全日）が「対象 2535 日 / … / エラー 0」で exit 0。`data/processed/features/` が 2,535 ファイルで、全ファイルのメタデータ `boatev.features_version` が "2"、各ファイルの行数がその日の entries の行数と一致。エラーの日が出たら原因を report.md に書き、握りつぶさない（コードを直す必要があれば要判断に積む） | 実行ログ（`data/backup/s15-features.log`）と検証スクリプト `.claude/loop/s15-grade-features/verify_features.py` の出力（メタデータと行数だけを読む部分は全期間、値を読む部分は train / valid だけ） | W2 |
| A12 | report.md の検証の数値：期間ごと（train / valid / test / 2026-07 以降）の日数と行数（test は件数だけ）、特徴量ごとの null 率（train / valid）、grade の分布と null 件数（train / valid）と races.grade との突き合わせ（race_id ごとに features の grade == GRADE_RANK[races.grade]、不一致 0）、「一般」（0）の内訳（`_IPPAN_RE` のどの語に当たったか、train / valid）と「0 は名前で分かるシリーズだけ・普通の一般戦は null」の注記、直前情報（展示タイム・展示進入・チルト・部品交換・風向・風速・波高、before_source・weather_src の内訳）の null 率の train と valid の違い、エラーの日の内容 | `verify_features.py` の出力（`verify_features.txt`）を report.md に転記 | W2 |
| A13 | 記録とコミット：ROADMAP に s15 節（結果・決定・申し送り）とフェーズ 6 の状態欄の更新、古くなる記述（s05 節 :104 の `CATEGORICAL_COLUMNS` に grade・:109 の「grade は全行 null」、s06 節 :130 の「48 列」、s07・s08・s10（:216）・s11（:261）節の「grade 特徴量追加は別タスク」、s03 節 :74 の「grade は常に null」、ループ外 :352 の「MODEL_FEATURES への追加は後続申し送り」）に「s15 で変更」の注記（履歴の本文は消さない）、`report.md`・`vault-notes.md` をタスクフォルダに残し、変更（コード・テスト・spec・ROADMAP・タスクフォルダ）を 1 コミットにして `feature/boatev` へ push（main へは merge しない。`data/`・`tests/fixtures/real/` はコミットしない） | push 後に `git status`（クリーン）・`git log -1 origin/feature/boatev`・`ls .claude/loop/s15-grade-features/` で確かめる | W3 |

## 3. 仮決めした解釈

1. **符号は brief の例どおり 一般=0, G3=1, G2=2, G1=3, SG=4**。値の集合は parse_b の `GRADES` の 5 値で、実データ（全期間）にもそれ以外は無い。級別（`CLASS_RANK` B2=1〜A1=4）と同じく「大きいほど上位」の順序の符号にする。外れた場合の影響：符号の向き・間隔は木のモデルでは分割の位置が変わるだけで、順序が保たれていれば表現力は同じ
2. **推定不能（null）は null のまま（LightGBM に欠損値として渡す）**。理由：(a) 他の特徴量（展示進入・チルト・履歴など）の null と同じ扱いで、spec の時点ルール 3「欠損値のままLightGBMに渡す」とも揃う。`feature_matrix` は null を NaN にし、LightGBM は分割ごとに欠損の行をどちら側に送るかを学習するので、null（80% 前後）を独立の区分として扱える (b) null の中身は一般戦が多いと見られる（§1 の上位の開催名）が、開催名だけでは言い切れず、`infer_grade` の規則に無い G3 などの開催も含みうる。null を 0（一般）に寄せると推定の誤りを特徴量に固定する。また符号 0 は `_IPPAN_RE` に当たる名前の決まったシリーズ（ルーキー・ヴィーナス・ミッドナイトなど）だけを指し（§1）、普通の一般戦の大半は null 側にある。null を独立の区分のまま残せば、モデルは「名前の決まった一般格のシリーズ」と「名前から格の分からない開催（大半は普通の一般戦）」を分けて扱える。0 と null を混ぜると、この区別が消える (c) -1 などの明示的な番兵値は、順序の符号の下端に「一般より下」という意味のない位置を与える。却下した案：null → 0（一般）、null → -1（番兵）。外れた場合の影響：null と一般を同じに扱いたい場合は符号の関数だけを変えて版を上げれば済む
3. **未知の文字列は FeatureError（その日のエラー）**。級別・風向の未知の値と同じ扱い（`features.py:176-189`）。parse_b は GRADES 以外を返さないので、出たら上流の誤り。entries の無いレースの races の行も検査する（風向の `:300` と同じ）
4. **grade は数値の特徴量（順序あり）として MODEL_FEATURES に入れ、`MODEL_CATEGORICAL` には入れない**。`CATEGORICAL_COLUMNS`（features 側のヒント）からも外して `MODEL_CATEGORICAL` と揃える。理由：brief が順序尺度を指定している。級別（racer_class）も順序の整数で、カテゴリにしていない
5. **MODEL_FEATURES は FEATURE_COLUMNS と同じ 49 列（順序そのまま、grade は末尾）**。`MODEL_FEATURES` の定義は `tuple(FEATURE_COLUMNS)` にする（除外の条件を残さない）
6. **today は build_day の中の符号化をそのまま使う**（today.py は変えない）。当日の races は parse が B(D) から作るので grade の出所も同じ
7. **並行実行はしない（単一プロセスで全期間を 1 回）**。並行は正しさの点では安全（§1）だが、見込み時間（1 時間程度）では分ける利点が小さく、各プロセスが窓と全 K のメタデータを重複して読む。実行中の進み（書き出しの日数）から全体が 3 時間を超えると見込まれたら、止めて年の境で 2〜4 範囲に分けて並行に切り替えてよい（そのときは記録する。止めても日ごとの書き込みは一時ファイル → `os.replace` なので書きかけの features は残らない。止めた後に `.*.tmp` が残っていないか確かめる）
8. **既存の版 "1" の features 10 日分は、上書きの前に `data/backup/s15-before/features/` に写す**（s12・s13 の退避と同じ。削除は利用者）
9. **report.md のテスト期間は、ファイルのメタデータ（`pq.read_metadata` の行数とキー値メタデータ）だけを読む**。値（列のデータ）は読まない。entries の行数との突き合わせも行数だけ。races.grade との突き合わせ・null 率・分布は train / valid だけ

## 4. 制約

- CLAUDE.md：テストはネットワークに出ない。train / backtest / today / 取得コマンドを実データで実行しない。parse / pageparse を再実行しない。テスト期間の odds_win の値・features の値の分布を見ない。pickle を使わない。パスは pathlib
- 特徴量はリーク防止の時点ルールに従い、オッズは勝率モデルの特徴量に入れない（grade は番組表＝締切前の情報）
- `parse_b.infer_grade`・`GRADES`・`PARSE_VERSION` は変えない（parse の再実行をしない）
- `FORBIDDEN_INPUTS`・`_RACES_DAY_COLUMNS`・History・時点ルールの実装は変えない
- 退避データ（`data/backup/`）を消さない。config.yaml を変えない。main へマージしない
- 重い読み込み（features 全期間）と pytest を同時に走らせない（s13 の申し送り）

## 5. work-item

### W1 grade の符号化・MODEL_FEATURES・文書（implementer）

- 変更対象：
  - `boatev/features.py`：`GRADE_RANK` を追加（対応表のコメント付き）、`_grade_rank(value)`（None → None、表にあれば int、無ければ `FeatureError(f"未知のグレード: {value!r}")`）、`_VENUE` の `("grade", _INT)`、build_day の races のループで `_grade_rank(r.get("grade"))` を検査し、行の `"grade"` を符号に、`CATEGORICAL_COLUMNS = ("jcd", "wind_dir")`、`FEATURES_VERSION = "2"`、旧コメント（:123・:131）を実態に
  - `boatev/model.py`：`MODEL_FEATURES = tuple(FEATURE_COLUMNS)` と docstring（49 列、grade は順序の符号で null は NaN）
  - `docs/spec.md`：特徴量設計の「場の特性」のグレードの符号と欠損の扱い（A10）
  - テスト：`tests/test_features.py`・`tests/test_model.py`・`tests/test_today.py`（A2〜A7 の新テストと、grade の旧仕様を表す既存の assert の更新）
- 満たす受入基準：A1〜A10
- 担保するテスト：§2 の各行
- 壊しうる既存挙動：features の出力の grade 列の型（string → int32）。版 "1" の features は飛ばし判定で古いと判定され作り直しになる（意図どおり）。MODEL_FEATURES の列数（48 → 49）に依存するテスト（`test_model`・`test_train`・`test_blend`・`test_backtest`・`test_backtest_report`・`test_cli` の合成モデル）は `len(model.MODEL_FEATURES)` で書かれているので値の書き換えは不要の見込み。today の prepared.json の版照合（版 "1" の準備は使えなくなる）

### W2 features 全期間の実行と検証（本体）

1. W1 のコード評価が APPROVE になってから行う（実行中に pytest を走らせない）
2. 既存の版 "1" の 10 日分を `data/backup/s15-before/features/` に写す
3. `.venv/Scripts/python.exe -m boatev features --config config.yaml > data/backup/s15-features.log 2>&1`（バックグラウンド、終了コードは `data/backup/s15-features.exit`）。進みはログの「書き出し」の行数で見る（§3-7）
4. 検証スクリプト `.claude/loop/s15-grade-features/verify_features.py`（本体が書く読み取り専用の集計。features・entries・races の parquet を読む。テスト期間はメタデータだけ）を実行し、出力を `verify_features.txt` に
5. 結果を report.md にまとめる（A11・A12）。エラーの日があれば内容を書き、コードの修正が要るなら要判断に積む
- 満たす受入基準：A11・A12

### W3 記録・コミット・push（本体）

- ROADMAP（フェーズ 6 の状態欄、s15 節、ループ外の「次に実行するもの」）、report.md、vault-notes.md、state.md を書き、1 コミットで feature/boatev に push
- 満たす受入基準：A13

## 6. 検証コマンド

```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s15
```

## 7. スキーマ変更

- features の出力の `grade` 列：string → int32。マイグレーションは「版を上げて全日を作り直す」（`FEATURES_VERSION` "2"。飛ばし判定がメタデータの版を見るので、版 "1" のファイルはすべて作り直しになる）。ロールバックは、コードを戻して `boatev features --force`（退避した版 "1" の 10 日分は `data/backup/s15-before/features/` にある）
- parse・pageparse の出力（races・entries など）は変えない

## 8. やらないこと

- train / backtest / today の実データ実行。取得コマンド。parse / pageparse の再実行
- テスト期間の odds_win の値・features の値の分布・races.grade の分布を見ること（件数・エラー有無・メタデータは可）
- `infer_grade` の規則の改良（null を減らすこと）。null の中身の詳しい分類
- grade をカテゴリ特徴量にすること、null を一般に寄せること
- today の T-5 の 0.0 対応（別タスク）、退避データの削除、main へのマージ
