---
task: s15-grade-features
date: 2026-12-22
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 6fff3d8）
---

# 完了報告 — s15-grade-features（grade を特徴量に追加し、features を全期間で実行）

## プロンプト

`.claude/loop/s15-grade-features/brief.md` に基づき、`autonomous-dev-loop` スキルで、grade（開催グレード）を順序の数値符号で features と `MODEL_FEATURES` に追加し（`FEATURES_VERSION` "2"、today も同じ符号）、`boatev features` を全期間（2,535 日）で実行して検証の数値をここにまとめる。train / backtest / today と取得コマンドは実行しない。テスト期間の odds_win の値と features の値の分布は見ない（件数だけ）。最後にコミットして feature/boatev へ push し、report.md と vault-notes.md を残す。

## 要判断

1. **学習期間に、直前情報ページ由来の行が 2023-12-09 の 4 レース（24 行）だけある**（次の `boatev train` の前に決めたい。今回のタスクの範囲では何も変えていない）
   - 事実：train（2020-01-01〜2024-06-30）の features で `before_source = "page"` は 24 行（`202312090101`・`…0112`・`…0301`・`…0312`、s02 の事前確認で取ったページ）。展示進入・チルト・部品交換（と tilt の順位・差）は train ではこの 24 行にしか値が無く、残りの 1,510,896 行は null。valid では 98% 前後に値がある（下の「直前情報の入り方」）
   - 影響の見立て：train でほぼ全部が欠損の列は、モデルがほとんど学べない。一方で `LGB_PARAMS` の `min_data_in_leaf = 20` だと、この 24 行で「チルト ≤ x」のような分割を作れてしまうおそれがある。そうした分割は、値がそろう valid・test のほぼ全行に当てはまる。学習した 24 行は 4 レース分しかない
   - ただし未確認：LightGBM はビンを標本（既定 20 万行）から作り、分割できない列を事前に外す（`feature_pre_filter`、既定で有効）。150 万行中 24 行の列は、この段階で外れて実害が無い可能性もある。学習を回していないので、どちらになるかは確かめていない
   - 選択肢：
     - (a) 今のまま。学習後に、この 5 列の分割の回数と重要度を確かめる
     - (b) **（推奨）** 学習の段階で、学習期間にほぼ値の無い列（`exhibition_course`・`tilt`・`tilt_rank`・`tilt_diff`・`parts_changed`）を `MODEL_FEATURES` から外す。features の再実行は要らず、`model.py` の `MODEL_FEATURES` とそのテスト（`MODEL_FEATURES == FEATURE_COLUMNS` の確認）の変更で済む。学習期間がページの期間（2024-07 以降）にかかるようになったら戻す。推奨の理由：上の「未確認」がどちらでも、train でこの列から学べることは無く、外せば結果が LightGBM の内部の扱いによらず決まる
     - (c) pageparse または features で、2024-07-01 より前の page を使わず k_proxy にそろえる。features の再実行が要る

## 変更

plan は 2 周で承認した（`review-plan-1.md` REVISE MAJOR 1 → `review-plan-2.md` APPROVE）。W1 は implementer → 本体が検証ゲートを再実行 → code-reviewer の順で、1 周目で APPROVE（`review-code-W1-1.md`）。W2（features の実行と検証）と W3（記録）は本体が行った。全体差分の評価は `review-code-all-1.md`（REVISE MAJOR 2）→ `review-code-all-2.md`（REVISE MAJOR 1）→ `review-code-all-3.md` APPROVE。本体はプロダクトコードを書いていない（検証スクリプト `verify_features.py` は読み取り専用の集計）。

- **W1 grade の符号化・MODEL_FEATURES・文書**（implementer）
  - `boatev/features.py`
    - `GRADE_RANK = {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}` と `_grade_rank` を足した。推定できない null は null のまま、GRADES 以外の文字列は `FeatureError`（その日のエラー）。entries の無いレースの races の行も検査する（風向と同じ）
    - features の `grade` 列を string から int32 にした
    - `CATEGORICAL_COLUMNS` を `("jcd", "wind_dir")` にした。grade は順序の数値なのでカテゴリのヒントから外し、`model.MODEL_CATEGORICAL` とそろえた
    - `FEATURES_VERSION` を "1" から "2" に上げ、古いコメント（「いまは常に null。出典は要判断」）を直した
  - `boatev/model.py`：`MODEL_FEATURES = tuple(FEATURE_COLUMNS)`（48 列から 49 列、grade は末尾）にして、docstring を直した
  - `docs/spec.md:100`：「場の特性」のグレードに次の 4 点を書いた
    - 符号の対応表
    - 出典は番組表の開催名からの推定であること
    - 推定できないものは欠損値のまま LightGBM に渡すこと
    - 「一般（0）は名前で一般格と分かるシリーズ（`parse_b._IPPAN_RE`）だけで、普通の一般戦は推定できず欠損（学習期間の races で約 8 割）」
  - today：`today --prepare` と `--race` はどちらも `features.day_inputs` → `build_day` を通るので、today.py は変えずに同じ符号になる。テストで固定した
  - テスト（1,282 → 1,298 passed / 1 skipped）
    - 新規：`test_features.py` の `test_grade_rank_matches_parse_grades`・`test_build_day_encodes_grade`（5 値と null）・`test_build_day_unknown_grade_is_error`（`"G4"`・`""`・`"一般戦"` を、entries のあるレースと無いレースの両方で）・`test_features_version_is_2`、`test_model.py` の `test_feature_matrix_encodes_grade_from_build_day`（0.0・4.0・NaN）、`test_today.py` の `test_prepare_features_base_encodes_grade`（合成 B の開催名を置き換え、G1 → 3、ルーキーシリーズ → 0、`build_day` と一致）
    - 書き換えた既存の assert は、grade の旧仕様を表すもの（string 型、`"SG"`、48 列、string の grade 列）だけ。`tests/test_features_leak.py`（L1〜L9）は無変更で通る
- **W2 features 全期間の実行と検証**（本体）
  - 版 "1" の features 10 日分を `data/backup/s15-before/features/` に退避した（sha256 一致 10/10、git 管理外）
  - `.venv/Scripts/python.exe -m boatev features --config config.yaml`（範囲指定なし）を単一プロセスで実行した（下の「実行の結果」）
  - 検証スクリプト `.claude/loop/s15-grade-features/verify_features.py` を書いて実行し、出力を `verify_features.txt` に保存した。テスト期間はファイルのフッター（行数・メタデータ・スキーマ）だけを読む
- **W3 記録**（本体）
  - `.claude/loop/ROADMAP.md`：フェーズ 6 の状態欄、s15 節、ループ外の grade の行と次に実行するもの、古くなる記述（s03・s05・s06・s07・s08・s10・s11 節の grade・48 列・`CATEGORICAL_COLUMNS`）への「→ s15 で…」の注記を更新した。履歴の本文は消していない
  - `report.md`（このファイル）・`vault-notes.md`・`state.md`

## 実行の結果（features 全期間）

- コマンド：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m boatev features --config config.yaml`
- ログは `data/backup/s15-features.log`、終了コードは `.exit`（0）、開始と終了の時刻は `.start`（いずれも git 管理外）
- 実行時刻は 2026-12-22 14:06:00〜14:11:20
- 最終行：**`対象 2535 日 / 書き出し 2535 / 飛ばし 0 / エラー 0　経過 318.9 秒`、exit 0**。エラーの日は無い
- 並行実行はしていない（plan §3-7）
  - 範囲を分けても正しさは保たれる。D の出力は D の入力と窓（D−365〜D−1）の K だけで決まり、History は各プロセスが自分の範囲の窓から作る
  - それでも分けなかった。単一プロセスで 5 分 19 秒で終わったので、分ける利点が無かった（plan の見込みは 1 時間程度だった）

### ファイルとメタデータ（全期間。フッターだけを読んだ）

- features 2,535 ファイル、entries 2,535 ファイル。entries があって features が無い日は 0、その逆も 0。一時ファイルの残りは 0
- `boatev.features_version` は **2,535 ファイルすべて "2"**。スキーマが `SCHEMAS["features"]` と違う日は 0。features の行数が entries の行数と違う日は 0

| 期間 | 範囲 | 日数 | 行数（1 艇 1 行） |
|---|---|---|---|
| train | 2020-01-01〜2024-06-30 | 1,643 | 1,510,920 |
| valid | 2024-07-01〜2025-06-30 | 365 | 337,896 |
| test | 2025-07-01〜2026-06-30 | 365 | 333,936（件数だけ） |
| 2026-07 以降 | 2026-07-01〜2026-12-09 | 162 | 150,768 |
| 計 | | 2,535 | 2,333,520 |

### 特徴量ごとの null 率（train / valid）

値が全行にある列（null 0）：`boat`・`racer_class`・`nat_win`・`nat_2r`・`loc_win`・`loc_2r`・`age`・`weight`・`motor_2r`・`boat_2r`、これら 9 指標のレース内相対値（`*_rank`・`*_diff` の 18 列。相対値 22 列のうち展示タイム・チルトの 4 列は下の表）、`jcd`・`nighter`・`rno`。train・valid とも 0.00%。

| 列 | train null | train 率 | valid null | valid 率 |
|---|---|---|---|---|
| exhibition_time（と `_rank`・`_diff`） | 22,572 | 1.49% | 5,544 | 1.64% |
| exhibition_course | 1,510,896 | 100.00% | 6,300 | 1.86% |
| tilt（と `_rank`・`_diff`） | 1,510,896 | 100.00% | 5,494 | 1.63% |
| parts_changed | 1,510,896 | 100.00% | 4,806 | 1.42% |
| wind_dir・wind_speed・wave | 14,472 | 0.96% | 3,384 | 1.00% |
| racer_avg_finish_10 | 2,805 | 0.19% | 86 | 0.03% |
| racer_avg_st_10 | 2,807 | 0.19% | 86 | 0.03% |
| racer_f_count_1y | 2,805 | 0.19% | 86 | 0.03% |
| racer_boat_win_rate_1y | 11,035 | 0.73% | 443 | 0.13% |
| venue_boat_win_rate_1y | 1,728 | 0.11% | 0 | 0.00% |
| venue_wind_boat_win_rate_1y | 18,463 | 1.22% | 3,408 | 1.01% |
| **grade** | 1,220,256 | **80.76%** | 255,600 | **75.64%** |
| weather_src（特徴量ではない） | 14,472 | 0.96% | 3,384 | 1.00% |
| before_source（特徴量ではない） | 19,290 | 1.28% | 4,806 | 1.42% |

- train の exhibition_course・tilt・parts_changed の 100.00% は四捨五入による表示。値があるのは 24 行（要判断 1）
- 選手の履歴の null は、窓の中に走が無い選手（データの始まり 2020 年初めの数日、新人）。s05 の見込みでは「2020 年前半はほぼ null」としていたが、実際は 0.19% だった。1 走でもあれば値が出るため。窓が短い間は、少ない走数での値になる

### grade の分布と null 件数（train / valid）

| grade（符号） | train 行 | train 率 | train レース | valid 行 | valid 率 | valid レース |
|---|---|---|---|---|---|---|
| 一般（0） | 116,280 | 7.70% | 19,380 | 44,712 | 13.23% | 7,452 |
| G3（1） | 67,536 | 4.47% | 11,256 | 13,752 | 4.07% | 2,292 |
| G2（2） | 18,288 | 1.21% | 3,048 | 3,888 | 1.15% | 648 |
| G1（3） | 74,232 | 4.91% | 12,372 | 16,920 | 5.01% | 2,820 |
| SG（4） | 14,328 | 0.95% | 2,388 | 3,024 | 0.89% | 504 |
| **null** | **1,220,256** | **80.76%** | **203,376** | **255,600** | **75.64%** | **42,600** |

- レース内で grade がそろわないレース：train 0・valid 0
- **races.grade との突き合わせ**：race_id ごとに features の grade と `GRADE_RANK[races.grade]`（null は null）を比べた。train は 1,510,920 行、valid は 337,896 行を照合して、**不一致 0**、races に無い行 0
- テスト期間の races.grade は、偵察で行数（55,656）と「GRADES 以外の値 0 件」だけを数えた。分布は見ていない
- **注：一般（0）は、開催名で一般格と分かるシリーズだけ**。普通の一般戦（スポンサー杯など）の大半は null 側にある。null の開催名の上位は「マンスリーBOATRACE杯」「サッポロビールカップ」「サンケイスポーツ杯」「日本財団会長杯」など（偵察 `C:/Users/81901/AppData/Local/Temp/s15/grade_recon.txt`）。「一般」に当たった語の内訳（races のレース数）は次の表

| `parse_b._IPPAN_RE` の語 | train | valid |
|---|---|---|
| ルーキーシリーズ | 6,624 | 1,476 |
| ヴィーナスシリーズ | 6,228 | 1,380 |
| にっぽん未来プロジェクト競走 | 4,200 | 3,204 |
| ミッドナイトボートレース | 1,812 | 960 |
| ヴィーナスS第N戦 | 516 | 72 |
| MNBR | 0 | 360 |
| 計 | 19,380 | 7,452 |

  - train → valid で「一般」の割合が 7.70% → 13.23% に増えた主な理由は「にっぽん未来プロジェクト競走」。1 年あたり train 約 930 レース（4.5 年で 4,200）に対し、valid は 3,204 レース
  - あわせて「MNBR」（valid だけ）・「ミッドナイトボートレース」が増えた
  - 開催名の付け方の変化による分布の差で、モデルから見ると「名前で分かる一般格」の比率が期間で違う

### 直前情報の入り方（train と valid の違い。既知の分布差の確認）

| 列 | train null 率 | valid null 率 |
|---|---|---|
| exhibition_time | 1.49% | 1.64% |
| exhibition_course | 100.00%（値は 24 行） | 1.86% |
| tilt | 100.00%（値は 24 行） | 1.63% |
| parts_changed | 100.00%（値は 24 行） | 1.42% |
| wind_dir・wind_speed・wave | 0.96% | 1.00% |

| before_source | train 行 | train 率 | valid 行 | valid 率 |
|---|---|---|---|---|
| k_proxy | 1,491,606 | 98.72% | 0 | 0.00% |
| page | 24 | 0.00% | 333,090 | 98.58% |
| null（before_info の行なし） | 19,290 | 1.28% | 4,806 | 1.42% |

| weather_src | train 行 | train 率 | valid 行 | valid 率 |
|---|---|---|---|---|
| k_prev（同じ場の前のレースの K） | 1,371,732 | 90.79% | 1,458 | 0.43% |
| k_self（1R など、自分の K） | 124,704 | 8.25% | 27,798 | 8.23% |
| page（締切前のページ） | 12 | 0.00% | 305,256 | 90.34% |
| null | 14,472 | 0.96% | 3,384 | 1.00% |

- 既知のとおり、train の直前情報は K の代用（k_proxy：展示タイムだけ）。展示進入・チルト・部品交換は無い（spec 時点ルール 3）
- valid はページ（page）が 98.58% で、展示進入・チルト・部品交換が入る。valid の page の行での null 率は、展示タイム 0.22%・展示進入 0.45%・チルト 0.21%・部品交換 0.00%・気象 0.01%
- valid の before_source が null の 4,806 行は、直前情報の行が無い艇（中止レースなど）。この行の展示・チルト・部品交換は 100% null、気象は 69.66% null
- 気象の出典は、train が「前のレースの K」（90.79%）、valid が「ページ」（90.34%）と入れ替わる。1R はどちらも自分の K（約 8.2%）
  - s05 では、ページの気象が K の N−1 レースと 66/66 一致した
  - よって値の性質は近い見込み。ただし全期間での一致率（spec 時点ルール 4）はまだ確かめていない
- train の page の 24 行・12 行は、2023-12-09 の事前確認のページ（要判断 1）

### エラーの日

なし（0 日）。

## 発見

- **仮決めした解釈**（plan §3）
  1. 符号は brief の例どおり、一般=0・G3=1・G2=2・G1=3・SG=4
  2. **null は null のまま**（LightGBM の欠損値）。理由は 3 つ
     - (a) 他の特徴量の null の扱いと spec 時点ルール 3 にそろう
     - (b) 符号 0 は `_IPPAN_RE` に当たるシリーズだけで、普通の一般戦は null 側にある。0 に寄せると、この区別と推定の誤りが固定される
     - (c) 番兵 -1 は、順序の下端に意味のない位置を与える
  3. 未知の文字列はその日のエラー
  4. grade はカテゴリにせず数値にし、`CATEGORICAL_COLUMNS` から外した
  5. `MODEL_FEATURES` は `FEATURE_COLUMNS` と同じ 49 列
  6. today は build_day の符号をそのまま使う
  7. 並行実行はしない
  8. 版 "1" の 10 日分を退避した
  9. テスト期間はメタデータだけを読む
- **評価の主な指摘**
  - plan 1 周目 MAJOR 1：spec に「一般=0」とだけ書くと、普通の一般戦も 0 と読める。実際は `_IPPAN_RE` のシリーズだけが 0。→ spec・理由・report の内訳に書いた
  - plan 2 周目の参考：ROADMAP の古い記述の漏れ 4 か所 → A13 に追加した
  - コード評価 W1 は指摘 0
- **評価の周回**：plan 2 周、コード W1 1 周、全体差分 3 周（1 周目 REVISE MAJOR 2：report の相対値の列数の誤記「20 列」→ 18 列、vault-notes に session が無い。2 周目 REVISE MAJOR 1：足した session 節の「見積もりが外れた原因」が plan の前提と食い違う。3 周目 APPROVE（`review-code-all-3.md`））
  - implementer は sonnet、評価は opus（プロジェクトの `.claude/agents/` の定義）
  - flag によるモデルの切り替えは無かった
- **見込みとの違い**：features 全期間は 5 分 19 秒（plan の見込みは 1 時間程度、約 11 倍の外れ）
  - 偵察の読み込み速度（races 2,535 ファイルの 3 列で 45 秒、約 57 ファイル/秒）のままなら、約 3 万ファイルで約 9 分の計算だった
  - そこへ s13 の申し送り（Defender の冷えた読み込みは毎秒 10〜12 ファイル）を当てはめて、1 時間程度と多めに置いた。実際は parquet の読み込みでその遅れは出ず、偵察の速さと同じかそれ以上だった（約 3 万ファイルを 318.9 秒、毎秒 90 前後）
  - 見積もりには計算の式と前提（どの速さを使ったか）を残す
- **既知の妥協**：なし
- **Vault に記録するもの**（`vault-notes.md`）
  - ADR 0035：grade の順序の符号と、null を null のままにする判断
  - Gotcha：「grade=0（一般）の行が少なく、一般戦の大半が grade null になっている」
  - session ログ
- **後続への申し送り**：ROADMAP の s15 節に書いた。次に実行するのは `boatev train`（要判断 1 を決めてから）→ valid のバックテスト。退避データ（`data/backup/s12-before/`・`s13-before/`・`s15-before/`）は features の確認後に利用者が消す（s14 の決定どおり。今回で features は全期間そろった）

## 検証ゲート（最終）

- `ruff check .` exit 0
- `ruff format --check .` exit 0
- `pytest` **1,298 passed / 1 skipped**（開始時 1,282 / 1）
