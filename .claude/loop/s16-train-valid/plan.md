---
task: s16-train-valid
status: approved
revision: 1
---

> 2026-12-22：review-plan-1 で APPROVE（BLOCKER 0 / MAJOR 0）。注意に従い W1 の docstring の文言を「valid は 98% 前後」にとどめる形に直した（それ以外は revision 1 のまま）。

# plan — 展示系 5 列を勝率モデルの特徴量から外し、本学習（段階 1＋α・β）と valid バックテストを実行し、退避データを削除する

## 1. 背景と偵察の結果（plan の前提）

- **利用者の決定（2026-12-22、brief.md）**：s15 の要判断 1 は **(b) 学習時に展示系 5 列を `MODEL_FEATURES` から外す。退避データも削除する**。
- **brief.md「承認済みの方針」の要約**（全文は `.claude/loop/s16-train-valid/brief.md`）：
  1. `model.py` の `MODEL_FEATURES` から `exhibition_course`・`tilt`・`tilt_rank`・`tilt_diff`・`parts_changed` を外す（49 → 44 列）。features は再実行しない（出力列はそのまま）。`MODEL_FEATURES == FEATURE_COLUMNS` を前提にしたテストは除外リストを明示する形に直す。除外の理由と「学習期間がページ期間（2024-07 以降）にかかるようになったら戻す」条件をコードと spec / ROADMAP に記録。today 側も同じ MODEL_FEATURES を使うことを確認
  2. 本学習：段階 1 `boatev train`（NUM_BOOST_ROUND=500 は仮採用のまま、T は valid の対数損失最小）、段階 2 α・β（valid の条件付き最尤）。保存形式・sha256 紐付けは既存どおり
  3. valid バックテスト `boatev backtest --period valid`（既定の閾値・資金設定）。`--period test` は実行しない
  4. report.md：行数・レース数（train / valid）、除外 5 列の確認、段階 1 の valid 対数損失（T 適用前後）と市場 q との比較、α・β と解釈、valid バックテストの指標（回収率・ベット数・的中率・純利益・最大 DD・月別収支・95%CI・オッズ帯別、月予算上限あり／なし、仮想資金 50,000 円での見送り内訳）、特徴量の重要度上位（grade の位置）、NUM_BOOST_ROUND=500 の妥当性の材料（あれば）
  5. 退避データの削除（`data/backup/s12-before/`・`s13-before/`・`s15-before/`・s13 / s15 の実行ログ類）。削除前の一覧とサイズ、削除後の空き容量。上記以外は消さずに報告
  6. コミット・push、ROADMAP に s16 節と決定、vault-notes.md
- **展示系 5 列の実データ（s15 の検証、`.claude/loop/s15-grade-features/report.md:17,83-97`）**：train（2020-01-01〜2024-06-30）の features で値があるのは `before_source = "page"` の 24 行（2023-12-09 の 4 レース、s02 の事前確認のページ）だけで、残り 1,510,896 行は null。valid の null は exhibition_course 1.86%・tilt 1.63%・parts_changed 1.42%。
- **`MODEL_FEATURES` の定義と参照（コードで確認）**：
  - `boatev/model.py:294` `MODEL_FEATURES = tuple(FEATURE_COLUMNS)`（49 列）、docstring `:295-299`。`:301` `MODEL_CATEGORICAL = ("jcd", "wind_dir")`。`:332` `feature_matrix(table, columns=MODEL_FEATURES)`、`:355-356` `_check_xy` が列数を `len(MODEL_FEATURES)` で検査、`:380-381` `train_booster` の `feature_name`・`categorical_feature`
  - `boatev/train.py:66-68` `FEATURE_READ_COLUMNS = ("race_id", "boat", *MODEL_FEATURES)`（features の読み込み列。外した 5 列は読まなくなる）、`:309` 読み戻しの `FundamentalModel(..., {"features": list(MODEL_FEATURES)})`、`:326` `fundamental.json` の `features`
  - **推論側はモデルの JSON の `features` を使う**：`model.FundamentalModel.features`（`:401-403` = `meta["features"]`）→ `scores`（`:405-410`）は `feature_matrix(table, self.features)`。backtest は `boatev/backtest.py:1374` で `fm.features` の列だけ読み、`:1446` `fm.win_probs`。today は `boatev/today.py:1329-1346` で `features.build_day` の全列の表を作り `fm.win_probs(table, mask)`。→ today・backtest は **学習時の MODEL_FEATURES（fundamental.json の features）と同じ列**で予測する。today に専用のコード変更は要らない
  - `model.load_fundamental`（`:526-571`）は JSON の features とモデルの特徴量名の一致だけを見る（`MODEL_FEATURES` との照合は無い）
- **5 列の位置**（`boatev/features.py:84-127`）：`_BASE` の `exhibition_course`・`tilt`・`parts_changed`、`_REL`（`REL_METRICS` の `tilt`）の `tilt_rank`・`tilt_diff`。FEATURE_COLUMNS の順では exhibition_course（12 番目）・tilt（13）・parts_changed（14）・tilt_rank（38）・tilt_diff（39）。`exhibition_time`（と `_rank`・`_diff`）は train でも k_proxy で 98.72% に値があるので残す
- **テストの前提（コードで確認）**：`tests/test_model.py:275-306` `test_model_features`（`MODEL_FEATURES == tuple(FEATURE_COLUMNS)`、49）、`:309-338` `test_feature_matrix_nulls_to_nan`（`tilt` の列で NaN と cast エラーを確かめ、shape 49）。ほかのテスト（`tests/test_backtest.py:1762-1787`・`test_backtest_report.py:619-637`・`test_blend.py:385-409`・`test_cli.py:808-826`・`today_helpers.py:261-280`・`test_train.py:590-602,735`）は `len(MODEL_FEATURES)`・`MODEL_FEATURES.index(...)` で合成モデルを作るので列数に追従する（`boat`・`nat_win`・`jcd`・`wind_dir` だけを index で引く。5 列は引かない）
- **データの状態**：`models/`・`reports/` は無い（学習前）。features は全期間 2,535 日・版 "2"（s15）。`config.yaml` は role exec、`paths.models_dir: models`・`reports_dir: reports`、betting・budget は既定値（ev_min 1.10・p_min 0.05・odds_max 50・kelly 0.25・bet_cap_fraction 0.02・bet_cap_yen 1000・unit_yen 100・monthly_yen 10000・daily_stop_fraction 0.10）
- **`data/backup/` の中身（2026-12-22 偵察）**：ディレクトリ `s12-before/`・`s13-before/`・`s15-before/`、ファイル `s12-diff.txt`・`s12-parse.exit`・`s12-parse.log`・`s13-pageparse-r1〜r4.{log,exit}`・`s13-pageparse-rerun-{2025-08-27,2026-05-16,2026-09-21}.{log,exit}`・`s15-features.{log,exit,start}`。C: の空き 28.16 GB
- **開始時の検証ゲート**：HEAD `c605772`。ruff check exit 0、ruff format --check exit 0（275 files）、pytest **1,298 passed / 1 skipped**（75 秒、brief と一致）

## 2. 受入基準（受入テスト）

| # | 基準 | 担保するテスト・検証 | work-item |
|---|---|---|---|
| A1 | `MODEL_FEATURES` は `FEATURE_COLUMNS` から除外リスト `MODEL_EXCLUDED_FEATURES = ("exhibition_course", "tilt", "parts_changed", "tilt_rank", "tilt_diff")` を除いた 44 列で、順序は FEATURE_COLUMNS のまま。除外リストは FEATURE_COLUMNS の部分集合（モジュールの読み込み時に検査）。grade・exhibition_time（と `_rank`・`_diff`）は残る。`MODEL_CATEGORICAL ⊂ MODEL_FEATURES` | `tests/test_model.py::test_model_features`（書き直し：`MODEL_FEATURES == tuple(c for c in FEATURE_COLUMNS if c not in MODEL_EXCLUDED_FEATURES)`、44 列・重複なし、`MODEL_EXCLUDED_FEATURES` の値そのもの、5 列が MODEL_FEATURES に無い、`grade`・`exhibition_time`・`exhibition_time_rank`・`exhibition_time_diff` が有る、他の既存の検査はそのまま） | W1 |
| A2 | `feature_matrix` の既定は 44 列で、表に除外列があっても読まない（除外列の値・型によらず同じ行列） | `tests/test_model.py::test_feature_matrix_nulls_to_nan`（`tilt` を使う箇所を MODEL_FEATURES に残る列に替え、shape 44）、新規 `test_feature_matrix_ignores_excluded_columns`（全 FEATURE_COLUMNS の表で、除外列を null・数値・文字列に替えても `feature_matrix` が同じ、除外列を落とした表でも同じ） | W1 |
| A3 | 学習は 44 列で行い、`fundamental.json` の `features` は MODEL_FEATURES（除外列を含まない）。train は除外列を読まない | `tests/test_train.py` の既存の通し（`meta["features"] == list(model.MODEL_FEATURES)`、`:590`）に「除外列が `meta["features"]` に無い」を追加、新規 `test_feature_read_columns_exclude_model_excluded`（`train.FEATURE_READ_COLUMNS` に除外列が無く、`("race_id", "boat", *MODEL_FEATURES)` の重複除き） | W1 |
| A4 | today・backtest は学習済みモデルの `features`（= 学習時の MODEL_FEATURES）で予測し、除外列の値は p に効かない | 新規 `tests/test_model.py::test_win_probs_ignore_excluded_columns`（`train_booster` で学習した 44 列のモデルの `FundamentalModel.win_probs` が、全列の features の表で除外列の値を変えても同じ）。新規 `tests/test_today.py::test_race_model_features_exclude_exhibition_columns`（`rw` の世界で today が読むモデルの `fm.features == MODEL_FEATURES` で除外列を含まないこと、`run_race` の p（`prob_spy["p"]`）が除外列を null にした表で計算した p と一致すること） | W1 |
| A5 | 除外の理由と戻す条件をコード（`model.py` の除外リストの docstring と MODEL_FEATURES の docstring）と spec（「特徴量設計」の時点ルール 3）に書く | レビューで確認（文言は §3-3） | W1 |
| A6 | 検証ゲート：ruff check・ruff format --check exit 0、pytest 全通過（1,298 + 新規、skip 1） | 本体が再実行 | W1・全体 |
| A7 | 実データで `boatev train --config config.yaml` が終了 0。`models/fundamental.txt`・`fundamental.json`・`blend.json` が保存され、読み戻し検証（`model.load_fundamental`：sha256・features・T、`blend.load_blend(verify_fundamental=True)`：段階 1 の sha256・T との組）が通る。`fundamental.json` の `features` が 44 列で除外 5 列を含まない | 本体が実行（ログ `reports/s16-train.log`）。読み戻しは解析スクリプト `analyze_model.py`（§4 W2）で実行し、出力を report.md に | W2 |
| A8 | `boatev backtest --period valid --config config.yaml`（既定）と `--virtual-bankroll 50000` を付けた実行が終了 0 で、`reports/valid_<日時>/` に report.html・summary.csv・monthly.csv・odds_bands.csv・bets.csv が出る。指標（brief §4）が report.md にある | 本体が実行（ログ `reports/s16-backtest-*.log`）。数値は CSV から転記 | W3 |
| A9 | 退避データの削除：削除前の一覧とサイズ、削除後の空き容量、残したもの（対象外）が report.md にある。削除後に対象が存在しない | 本体が実行（PowerShell の集計と `Test-Path`） | W4 |
| A10 | ROADMAP に s16 節と決定（s15 要判断 1・退避データの削除の「ループ外」欄の更新を含む）、report.md、vault-notes.md、コミット・push | 全体差分の評価で確認 | W5 |

## 3. 仮決めした解釈（外れた場合の影響）

1. **除外リストは `model.py` の公開定数 `MODEL_EXCLUDED_FEATURES`（タプル、FEATURE_COLUMNS の順）にし、`MODEL_FEATURES` はそこから導く**。features の `FEATURE_COLUMNS`・`FEATURES_VERSION` は変えない（features の出力は変わらない、brief §1）。外れた場合（features 側に置くべき等）：定数の場所を移すだけ。
2. **除外列が FEATURE_COLUMNS に無いときはモジュール読み込み時に `RuntimeError`**（綴りの誤りで「外したつもりで外れていない」を防ぐ）。テストでも値を固定する。
3. **today・backtest のコードは変えない**。どちらもモデルの JSON の `features` で予測するので、学習し直せば 44 列になる。既存の 49 列のモデルが仮にあっても（このPCには無い）、features の表は 49 列を全部持つので読めて予測できる（後方互換）。`load_fundamental` に MODEL_FEATURES との照合は足さない（足すと旧モデルの読み戻しが壊れる。今回の受入基準にない）。
4. **戻す条件**：学習期間に直前情報ページの期間（2024-07-01 以降、ページの値が揃う期間）がかかるようになったら（例：学習期間を後ろにずらす・ウォークフォワードで再学習する）、`MODEL_EXCLUDED_FEATURES` を見直して戻す。戻すときは features の再実行は要らず、再学習だけ（`FEATURES_VERSION` は変えない）。
5. **spec の記録の場所**：「特徴量設計」の時点ルール 3 の後ろに、「学習期間（2020-01〜2024-06）は直前情報ページの期間（2024-07 以降）にかからない（2023-12-09 の 4 レース 24 行だけ）ため、展示進入・チルト（とその順位・差）・部品交換の 5 列は features には出すが勝率モデル（段階 1）の特徴量からは外す。学習期間がページの期間にかかるようになったら戻す（2026-12-22 決定）」を足す。特徴量の表（区分の一覧）は変えない（features の出力は変わらないため）。
6. **backtest は既定（`--bankroll`・`--virtual-bankroll` とも省略＝月予算 10,000 円）と `--virtual-bankroll 50000`（ゲート 1 の仮想資金、2026-12-15 利用者決定）の 2 回**。閾値・`--bankroll` は既定のまま。`--bootstrap-n`・`--seed` も既定（10,000・42）。2 回目は上限なし戦略（`model_blend_uncapped`）の初期資金だけが変わり、上限あり（`model_blend`）・`flat_all`・`boat1`・`market_q` は 1 回目と同じになるはず（違えば報告）。これは閾値のチューニングではなく、決定済みの仮想資金での見送り内訳（`skip_counts`・`last_bet_date`）を出すため（brief §4）。
7. **NUM_BOOST_ROUND=500 の材料**：学習済みの 500 回のモデルを `num_iteration=k`（k = 50, 100, …, 500）で予測し、valid のレース単位の対数損失（各 k で T を推定した値と T=1 の値）を表にする（学習曲線）。学習はやり直さない。値を見て NUM_BOOST_ROUND を変えない（報告だけ。spec「閾値や特徴量をいじるのは検証期間までに限る」の範囲だが、brief が「仮採用のまま」と指定）。train の対数損失は読み込みが重いので出さない（brief「無理に作らない」）。
8. **特徴量の重要度**：保存した booster の `feature_importance("split")` と `("gain")` の全 44 列の順位と、grade の順位。
9. **テスト期間に触れないこと**：train は `split.DEFAULT_PERIODS` の train・valid だけ読む（既存実装、`train.py` の docstring）。backtest は `--period valid` だけ。解析スクリプトは valid と train の features・results・races と valid の odds_win だけを読み、テスト期間のファイルを開かない（`parse.read_processed` に valid の start・end を渡す）。テスト期間は何も数えない（今回は件数も要らない）。
10. **ログの置き場所**：`reports/s16-train.log`・`reports/s16-backtest-default.log`・`reports/s16-backtest-vb50000.log`（`reports/` は git 外、実行PCに残る）。標準出力は cp932 で化けるので `PYTHONIOENCODING=utf-8` を付けて実行する（s10 の Gotcha）。
11. **退避データの削除の範囲**：brief §5 の列挙どおり `s12-before/`・`s13-before/`・`s15-before/`、`s13-pageparse-*.log`・`s13-pageparse-*.exit`（r1〜r4 と rerun の 3 日）、`s15-features.log`・`.exit`・`.start`。**`s12-diff.txt`・`s12-parse.exit`・`s12-parse.log` は brief の列挙に無いので消さずに報告する**（「上記以外のものがあれば、消さずに報告する」）。

## 4. work-item

### W1 MODEL_FEATURES から展示系 5 列を外す（implementer）

- 変更対象：
  - `boatev/model.py`：`MODEL_EXCLUDED_FEATURES`（docstring に理由＝学習期間に値があるのは 2023-12-09 の 4 レース 24 行だけで valid は 98% 前後に値がある（テスト期間は測っていないので書かない。review-plan-1 の注意）、`min_data_in_leaf=20` だと 24 行で分割を作りうる、と戻す条件＝§3-4。2026-12-22 利用者決定）、読み込み時の部分集合の検査、`MODEL_FEATURES = tuple(c for c in FEATURE_COLUMNS if c not in MODEL_EXCLUDED_FEATURES)`、`MODEL_FEATURES` の docstring（44 列）。`feature_matrix`・`_check_xy`・`train_booster` は MODEL_FEATURES を参照しているので変更不要（docstring の列数の記述があれば直す）
  - `tests/test_model.py`：A1・A2・A4 のテスト
  - `tests/test_train.py`：A3 のテスト
  - `tests/test_today.py`：A4 の today のテスト（既存の `rw`・`prob_spy`・`expected_race` 等のヘルパーを使う。p の比較は既存の `test_race_computes_pstar_ev_stake_like_backtest` と同じく完全一致）
  - `docs/spec.md`：§3-5 の文言
- 満たす受入基準：A1〜A6
- 壊しうる既存挙動：合成モデルを作るテスト（列数に追従するはず）、`train.FEATURE_READ_COLUMNS`（読む列が減る）。today・backtest の予測（モデルの features に従うので変わらない）
- やらないこと：features.py・FEATURES_VERSION・today.py・backtest.py・train.py の本体の変更、`load_fundamental` の照合の追加

### W2 本学習と解析（本体）

1. W1 の APPROVE 後、`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m boatev train --config config.yaml`（ログ `reports/s16-train.log`、所要時間を記録）。終了 0 を確認
2. `.claude/loop/s16-train-valid/analyze_model.py`（本体が書く解析用、製品コードではない）→ 出力 `analyze_model.txt`：
   - 読み戻し：`model.load_fundamental(models)`（sha256・features・T）、`blend.load_blend(models, verify_fundamental=True)`、fundamental.txt の sha256 を自前でも計算して JSON と一致を確認、`features` が 44 列で除外 5 列を含まない
   - fundamental.json・blend.json の主な値（data.train / data.valid の days・races・rows・excluded、T、T の境界張り付き、valid の対数損失（推定 T・T=1・一様）、校正表、α・β、合成後・モデル単体・市場だけ・一様の対数損失と差、blend の除外艇数）
   - 5 列の値のある行数（train・valid の features。値の分布は見ない）
   - 特徴量の重要度（split・gain、44 列の順位、grade の順位）
   - 学習曲線（§3-7、valid のみ）
3. 結果を report.md に転記

### W3 valid バックテスト（本体）

1. `boatev backtest --period valid --config config.yaml`（既定）→ `reports/valid_<日時>/`
2. `boatev backtest --period valid --virtual-bankroll 50000 --config config.yaml` → 別の `reports/valid_<日時>/`
3. 各回の summary.csv・monthly.csv・odds_bands.csv から report.md に転記：戦略ごと（`model_blend_uncapped`・`model_blend`・`flat_all`・`boat1`・`market_q`）の回収率・ベット数・的中率・純利益・最大 DD・95%CI・見送り理由の件数・最終ベット日、月別収支（上限あり／なし）、オッズ帯別。`flat_all` がおよそ 75%、`market_q` がほぼ 0 件であることの確認（外れたら計算かデータを疑って報告）

### W4 退避データの削除（本体）

1. 削除前：`data/backup/` の各項目のファイル数・バイト数（ディレクトリは再帰の合計）を一覧にし、C: の空きを記録
2. §3-11 の対象だけを `Remove-Item -Recurse -Force` で削除
3. 削除後：対象が無いこと（`Test-Path`）、残った項目の一覧、C: の空き
4. report.md に記録

### W5 記録（本体）

- ROADMAP：フェーズ表の 7・8・10 の状態欄に実データの実行（2026-12-22 s16）を追記、s16 節（済んだこと・結果の数値・決定・要判断・申し送り）、ループ外の「学習期間の直前情報ページの 24 行（s15 要判断 1）」を決定済み・実施済みに、「退避データ」を実施済みに、「長期取得」の次の行動を更新。s15 節の退避・ログへの言及に「s16 で削除」の注記
- report.md（brief §4 の全項目、削除の記録、要判断）・vault-notes.md（ADR：5 列の除外、Gotcha 候補、session）

## 5. スキーマ変更

なし（features の出力は変わらない。`fundamental.json` の形も変わらない＝`features` の中身が 44 列になるだけ）。

## 6. やらないこと

- テスト期間（2025-07〜2026-06）のデータでの学習・評価・バックテスト、`--period test`、ゲート 1、テスト期間の odds_win / features の値・分布を見ること
- 閾値（EV・p*・オッズ上限・ケリー・1 点上限・予算）と NUM_BOOST_ROUND の変更、`config.yaml` の変更
- today の実データ実行、取得コマンド、parse / pageparse / features の再実行
- `load_fundamental` への MODEL_FEATURES 照合の追加、today・backtest・train 本体の変更
- main へのマージ
