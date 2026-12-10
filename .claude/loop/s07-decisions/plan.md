---
task: s07-decisions
status: approved
updated: 2026-12-10 16:57
---

# s07-decisions 実装計画（W1 固定回数・W2 grade 推定・W3 欠場ページ取得）

## 1. 背景と目的

`.claude/loop/s07-decisions/brief.md` に記録された利用者決定 7 件のうち、コード変更・実ページ確認を伴う 3 件（W1・W2・W3）を実装・検証し、フェーズ 8 へ進む前の状態を整える。

## 2. 受入基準と検証方法

| ID | 受入基準 | work-item | 検証種別・テスト |
|---|---|---|---|
| AC-1a | `boatev/model.py` から検証期間による早期打ち切り（`EARLY_STOPPING_ROUNDS`, `valid_sets`, `lgb.early_stopping`）が取り除かれ、`NUM_BOOST_ROUND` が名前付き定数として固定回数（`500`）で学習する | W1 | 単体: `tests/test_model.py::test_model_features`, `test_train_booster_wiring`, `test_train_learns_signal`（`best == NUM_BOOST_ROUND` と `fit_temperature` 後の損失検証） |
| AC-1b | `boatev/train.py` の出力メタデータ（`fundamental.json`）と標準出力が固定回数学習（`best_iteration == NUM_BOOST_ROUND`, `early_stopping: False`）および「検証対数損失は温度 T のみ検証期間で決めた値」であることを明示する | W1 | 統合/性質: `tests/test_train.py::test_train_writes_model_and_json`, `test_trains_on_train_period_and_fits_t_on_valid` |
| AC-2a | `boatev/parse_b.py` に `event_name` から `grade`（`SG` / `G1` / `G2` / `G3` / `一般`、不明時は `None`）を推定する規則が実装され、`parse_b` が `races.grade` を埋める | W2 | 単体: `tests/test_parse_b.py::test_infer_grade_examples`, `test_parse_b_infers_grade_from_event_name` |
| AC-2b | `boatev/parse.py` の `PARSE_VERSION` が `"2"` に上がり、既存実データ 10 日分（`2023-12-09`, `2025-12-09`, `2026-11-09`, `2026-12-02..08`）の再実行がエラー 0 で完了し、grade 分布（件数・null 割合）が `report.md` に記録される | W2 | 統合/実データ: `tests/test_parse.py`, 統括役による 10 日分 `boatev parse` 再実行＋Parquet 集計 |
| AC-3a | `boatev` の取得コマンドを使わずに欠場レース 3 件（6 ページ）を 3 秒以上の間隔で直接取得・`looks_like_page` 検査して `tests/fixtures/real/pages/` に保存する（取得失敗があれば記録して取得分で進める） | W3 | 動かす: 統括役による直接取得スクリプト実行＋HTTP 200 / `looks_like_page` ログ |
| AC-3b | `tests/test_parse_pages_real.py::test_real_absent_boat_pages`（3 件）が通過する。欠場表記が仮定と異なって落ちた場合はテストを弱めず `boatev/parse_pages.py`（必要時 `PAGEPARSE_VERSION`）を実表記に合わせて修正する | W3 | 統合/実データ＋単体: `tests/test_parse_pages_real.py`, `tests/test_parse_pages.py` |
| AC-ALL | 全体検証ゲート（`ruff check .`, `ruff format --check .`, `pytest`）が緑になり、skip が 4 件から 1 件（または取得できた分だけ減）になる | 全体 | 全体検証ゲート（統括役が再実行） |

## 3. 仮決めした解釈と根拠

### 3.1 W1: 固定回数 `NUM_BOOST_ROUND = 500` の決定と根拠
- **決定値**: `NUM_BOOST_ROUND = 500`
- **根拠**:
  1. `LGB_PARAMS` は `learning_rate = 0.05`, `num_leaves = 31`, `min_data_in_leaf = 20`, `feature_fraction = 0.9` であり、現行の早期打ち切り上限 `2000` は「100 回連続非改善で止まる前提の十分大きい上限」として置かれたものであった。
  2. 早期打ち切りを外して `2000` 本をそのまま固定で打つと、`learning_rate = 0.05` に対して木数が過大になりやすく過学習と学習時間増（`tests/test_model.py` 合成データ 300 レースで `2000` 回は 3.91 秒・`T=7.674`・`loss_T=1.4457`、`500` 回は 1.96 秒・`T=5.120`・`loss_T=1.4275`）を招く。
  3. 表形式 GBDT（lr=0.05）の固定本数として標準的な `500` を採用する。
- **見直し方針**: 実行 PC での長期データ学習が未実施であり実測根拠はないため、**実データ学習後に `NUM_BOOST_ROUND` を見直す**旨を `plan.md`・`state.md`・`report.md`・`ROADMAP.md` に明記する。

### 3.2 W2: `event_name` からの `grade` 推定規則と根拠
1. **実データ 10 日分（123 場日、全 60 種の `event_name`）の確認結果**:
   - 明示の `SG` / `G1` / `G2` / `G3` 表記を含む開催名は 0 件（s03 偵察どおり）。
   - G1 周年記念の実例（6 種）:
     - `オールジャパン竹島特別 開設71周年記念競走`（蒲郡）
     - `大渦大賞開設73周年記念競走`（鳴門）
     - `徳山クラウン争奪戦開設73周年記念競走`（徳山）
     - `読売新聞社杯 全日本王座決定戦 開設71周年記念`（芦屋）
     - `開設71周年記念 海響王決定戦`（下関）
     - `開設72周年記念競走トコタンキング決定戦`（常滑）
     → いずれも場外施設名を含まず、「開設(71〜73)周年記念」を含む。
   - **誤分類しやすい実例（周年記念ではない）**:
     - `BTSみやき開設17周年記念` / `BTSりんくう開設14周年記念競走` / `BTSりんくう11周年泉佐野市制75周年記念競走` / `Mooovi浜名湖7周年記念三ケ日みかん杯` / `トータリゼータエンジニアリング杯BTS呉開設記念`
     → ボートレース場本体（24 場は 1952〜1956 年開設のため 2006 年以降は常に **50 周年以上**）ではなく場外発売場（BTS）や附帯施設の記念競走である。したがって場外・附帯施設語（日本語語：`ボートピア`, `ミニボートピア`, `オラレ`, `チケットショップ`, `外向発売所`、および ASCII 単語境界付き大小文字無視：`(?<![A-Za-z0-9])(?:BTS|MBP|BP|Mooovi)(?![A-Za-z0-9])`）を含む場合や、`開設(\d+)周年記念` の年数が 50 未満の場合は G1 と判定しない。ASCII 境界と大小文字無視（`re.IGNORECASE`）により、`JBP杯 開設71周年記念競走` は除外されず `"G1"`、`MOOOVI浜名湖開設50周年記念` は除外され `None` になる。
   - **G1 大会名・略称ではない紛らわしい実例**:
     - `福井新聞社杯第30回三国ボートレース大賞` → G2「モーターボート大賞」とは別（一般戦等の冠レース）なので `モーターボート大賞` のみ G2 とする。
     - `第54回高松宮記念特別競走`（住之江） → 公式 G1 競走。
     - `日本モーターボート選手会会長賞 マスターズ第10戦`（びわこ） → 公式 G3 マスターズリーグ（短縮表記 `マスターズ第\d+戦`）。
     - `ヴィーナスS第17戦是政プリンセスカップ`（多摩川）・`ヴィーナスシリーズ第18戦…`・`ヴィーナスシリーズ第19戦…` → 公式「一般戦」（ヴィーナスシリーズ）。
     - `オールレディース ビーナスちゃんカップ`・`オールレディース 三国レディースカップ` → 公式 G3（オールレディース）。
     - `スカパー!・JLC杯ルーキーシリーズ第23戦`・`ルーキーシリーズ第23戦スカパー!JLC杯` → 公式「一般戦」（ルーキーシリーズ）。
     - `にっぽん未来プロジェクト競走in…`（4 場）・`ミッドナイトボートレース9th…`・`MNBR下関8th…` → 公式「一般戦」。
     - `サッポロビールカップ`・`PayPay銀行杯`・`第13回富士通フロンテックカップ` 等 → 企業名の冠大会は開催名だけでは G3 企業杯と一般戦（スポンサー冠一般戦）を区別できないため、`企業杯` の明示語が無い限り **無理に埋めず `None`（null）にする**。
   - **併催開催の扱い（SG/G2 チャレンジカップ、PG1/G3 クイーンズクライマックス）**:
     - `チャレンジカップ`（SG）と `レディースチャレンジカップ`（G2）は毎年 11 月に同一場・同一開催で併催される。開催名が `第26回チャレンジカップ/第10回レディースチャレンジカップ` のような併催表記の場合、SG 開催として扱う（G2 単独表記 `レディースチャレンジカップ` は `レディース` が直前に挟まるため SG の境界付き正規表現 `(?<!レディース)(?<!レディース\s)(?:^|\s|第\d+回|ボートレース)チャレンジカップ` に一致しない）。よって SG 規則（規則 3）を先に評価し、`レディースチャレンジカップ` は G2 規則（規則 5）に置く。
     - `クイーンズクライマックス`（PG1=G1）と `クイーンズクライマックスシリーズ`（G3）が併催される場合、開催中 1〜2 日目は全 12R が G3、3〜6 日目も 1〜10R が G3（11〜12R のみ PG1）であり大半のレースが G3 のため、`クイーンズクライマックスシリーズ` / `QCシリーズ` を規則 2 で `"G3"` 優先とする（`クイーンズクライマックス` 単独表記のみ `"G1"`）。

2. **公式グレード分類（SG / G1 / G2 / G3 / 一般）と判定優先順位**:
   `unicodedata.normalize("NFKC", event_name).strip()` を対象に、上位語を含む下位大会名の誤マッチおよび併催誤分類を防ぐ順で判定する。
   1. **明示グレード表記**:
      - `(?<![A-Za-z0-9])SG(?![A-Za-z0-9])` → `"SG"`
      - `(?<![A-Za-z0-9])(?:PG|G)(?:1|I)(?![A-Za-z0-9])` → `"G1"`（PG1・G1・GI を含む）
      - `(?<![A-Za-z0-9])G(?:2|II)(?![A-Za-z0-9])` → `"G2"`
      - `(?<![A-Za-z0-9])G(?:3|III)(?![A-Za-z0-9])` → `"G3"`
   2. **SG・G1 語を部分文字列に含む下位グレード大会名（優先判定）**:
      - `クイーンズクライマックスシリーズ` / `QCシリーズ` → `"G3"`
      - `レディースオールスター` → `"G2"`
      - `ヤングダービー` → `"G1"`
      - `スピードクイーンメモリアル` → `"G1"`
   3. **SG 固定大会名**:
      - `ボートレースクラシック`, `総理大臣杯`, `鳳凰賞`, `ボートレースオールスター`, `笹川賞`, `グランドチャンピオン`, `オーシャンカップ`, `ボートレースメモリアル`, `モーターボート記念`, `ボートレースダービー`, `(?:^|\s|第\d+回)全日本選手権`, `(?<!レディース)(?<!レディース\s)(?:^|\s|第\d+回|ボートレース)チャレンジカップ`, `グランプリシリーズ`, `賞金王決定戦`, `賞金王シリーズ`, `ボートレースグランプリ`, `(?:^|\s|第\d+回)グランプリ(?=$|[\s/・(]|シリーズ|決定戦)`
      （※ローカル冠杯「○○グランプリ」「○○チャレンジカップ」誤爆および単独「レディースチャレンジカップ」一致を防ぐ境界条件付き。併催 `第26回チャレンジカップ/第10回レディースチャレンジカップ` は `"SG"`、単独 `第10回レディースチャレンジカップ` はここを通過し規則 5 で `"G2"` となる）
   4. **G1（PG1 含む）固定大会名・周年記念・地区選手権**:
      - `BBCトーナメント`, `ボートレースバトルチャンピオントーナメント`, `マスターズチャンピオン`, `(?:^|\s|第\d+回)名人戦`, `レディースチャンピオン`, `女子王座決定戦`, `クイーンズクライマックス`, `高松宮記念特別競走`, `ダイヤモンドカップ`, `(?:関東|東海|近畿|四国|中国|九州)地区選手権`
      - 場外・附帯施設語（`ボートピア`, `ミニボートピア`, `オラレ`, `チケットショップ`, `外向発売所`、および `(?<![A-Za-z0-9])(?:BTS|MBP|BP|Mooovi)(?![A-Za-z0-9])` の大小文字無視）を含まず、かつ `開設(\d{2,3})周年記念` の周年数が `>= 50` のもの → `"G1"`
   5. **G2 固定大会名**:
      - `レディースチャレンジカップ`, `モーターボート大賞`, `全国ボートレース甲子園`, `ボートレース甲子園`, `秩父宮妃記念杯`, `モーターボート誕生祭`
   6. **G3 固定大会名**:
      - `オールレディース`, `マスターズリーグ`, `マスターズ第\d+戦`, `イースタンヤング`, `ウエスタンヤング`, `企業杯`
   7. **一般と確定できるシリーズ・表記**:
      - `ルーキーシリーズ`, `ヴィーナスシリーズ`, `ヴィーナスS第\d+戦`, `にっぽん未来プロジェクト競走`, `ミッドナイトボートレース`, `(?<![A-Za-z0-9])MNBR(?![A-Za-z0-9])`, `一般戦`
   8. **その他 / 判定不能**: `None`（無理に埋めない）。

### 3.3 W3: 欠場ページ取得とパーサー修正方針
- `tests/test_parse_pages_real.py` の `ABSENT` 3 レース（`20231209/21_10` 欠場 1、`20231209/19_08` 欠場 2、`20261109/02_07` 欠場 3）の `odds` / `beforeinfo` 計 6 ページを、統括役が Python の標準 `urllib.request` で直接取得する（`boatev` の取得コマンドは使わず、`data/raw/` に一切触れない）。
- `boatev.pages.page_url` で URL を組み立て、`config.example.yaml` 準拠の `User-Agent`（`boatev/0.1.0 (private use)`）・タイムアウト（30 秒）、リクエスト間に **3.5 秒以上**の間隔を空け、HTTP 200 かつ `boatev.pages.looks_like_page(kind, body)` が真のときのみ `boatev.pages.save_atomic` で `tests/fixtures/real/pages/<kind>/<YYYYMMDD>/<jcd>_<rno 2 桁>.html` に保存する。
- 受け口テスト `tests/test_parse_pages_real.py` を実行し、落ちた場合は実 HTML の表記を確認した上で `boatev/parse_pages.py`（出力・判定変更を伴うなら `boatev/pageparse.py` の `PAGEPARSE_VERSION` も `"2"` へ）と `tests/test_parse_pages.py` を修正する（テストは弱めない）。
- 一発で通った場合も、実 HTML 上の欠場表記（オッズ文字列・tbody・展示項目等）を目視確認して `report.md` に記録し、`tests/test_parse_pages_real.py` の陳腐化したコメント更新や合成テストへの実表記固定を行って W3 コード評価を通す。

## 4. 制約・不変条件

- ブランチは `feature/boatev`、main へマージしない。
- `boatev` の取得コマンド（download / odds / beforeinfo / precheck）を実行しない。`data/raw/` を読み書きしない。
- 長期分の `parse` / `pageparse` / `features` を実行しない（W3 の 6 ページ直接取得＋fixtures 保存と、W2 の既存 10 日分 `--from/--to` 明示 `parse` 再実行のみ許可）。
- テスト期間（2025-07〜2026-06）で学習・評価・バックテストをしない。
- フェーズ 8（`train-blend`）へ進まない。pickle を使わない。
- 昇格端末で実行しない。pytest は `--basetemp` 回避策コマンドを使う。

## 5. work-item 一覧

### W1: 早期打ち切りを固定回数にする（risk: mid）
- **変更対象**:
  - `boatev/model.py`: `NUM_BOOST_ROUND = 500` に変更、`EARLY_STOPPING_ROUNDS` 削除、`train_booster(x_train, y_train)` から検証データ引数・`valid_sets`・`early_stopping` コールバックを削除し固定回数学習（`current_iteration()` を返却）に変更、docstring 更新。
  - `boatev/train.py`: docstring 更新、`_train_and_save` の `train_booster(x_train, y_train)` 呼び出し（不要な `x_valid`/`y_valid` 構築削除）、`meta` から `early_stopping_rounds` を削除し `early_stopping: False` と `valid.tuned_on_valid: ["temperature"]` を追加、標準出力文言を「学習回数（固定）」「温度 T のみ検証期間で決定」に更新。
  - `tests/test_model.py`, `tests/test_train.py`:
    - `test_model_features`: `NUM_BOOST_ROUND == 500` と `EARLY_STOPPING_ROUNDS` 非存在を検証。
    - `trained` fixture（`test_model.py`）および `rec_tb`（`test_train.py`）: `train_booster(xt, yt)` の 2 引数化に合わせる。
    - `test_train_learns_signal`: `assert trained["best"] == model.NUM_BOOST_ROUND` に変更し、固定 500 回では生スコアが大きくなるため段階 1 の仕様に沿って `fit_temperature` で求めた温度 `T` による `softmax_by_race(s, groups, t_hat)` で `loss < math.log(6) - 0.1` と 1 号艇勝率最大を検証する。
    - `test_train_booster_wiring`: `lgb.train` に `valid_sets`・`callbacks` が渡らず `lgb.early_stopping` が呼ばれないことを固定する。
    - `test_training_deterministic`: `train_booster` の 2 引数呼び出しに合わせる。
    - `test_train_writes_model_and_json`, `test_trains_on_train_period_and_fits_t_on_valid`: メタデータと標準出力の固定回数・T のみ検証期間決定を検証。
- **壊しうる既存挙動**: `train_booster` の呼び出しシグネチャ変更（リポジトリ内呼び出し元を `git grep` で確認済み：`boatev/train.py`, `tests/test_model.py`, `tests/test_train.py` のみ）。`fundamental.json` のメタデータキー変更（`early_stopping_rounds` → `early_stopping`、フェーズ 8 着手前で既存モデル無し）。

### W2: `grade` を開催名から推定する（risk: mid）
- **変更対象**:
  - `boatev/parse_b.py`: `GRADES` 定数と `infer_grade(event_name)` を実装し、`_parse_block` で `races.grade` を埋める。
  - `boatev/parse.py`: `PARSE_VERSION = "2"` に更新、`SCHEMAS["races"]` コメント更新。
  - `tests/test_parse_b.py`, `tests/test_parse.py`: 対応表テスト（実例＋紛らわしい非 G1 例＋併催 SG/G2・PG1/G3 例＋施設語大小文字・単語境界例 `JBP杯 開設71周年記念競走` / `MOOOVI浜名湖開設50周年記念`）、`parse_b` / `run_parse` 統合テスト、`PARSE_VERSION == "2"` 確認。
  - 既存実データ 10 日分の `parse` 再実行（統括役が `--from/--to` 指定で 4 回に分けて実施）と grade 分布集計。
- **壊しうる既存挙動**: `tests/test_parse_b.py::test_synthetic_b_values`（合成開催名 `架空杯争奪戦` / `テスト記念 特別選抜競走` はどちらも `None` のため互換維持）、`tests/test_parse_real.py`・`tests/test_parse.py`。また `PARSE_VERSION` 変更により既存 `pageparse` / `features` は次回実行時に再計算対象となる（本タスクでは `parse` 10 日分のみ再実行）。

### W3: 欠場レースの実ページ取得と受け口テスト・必要時パーサー修正（risk: mid）
- **変更対象**:
  - `tests/fixtures/real/pages/{odds,beforeinfo}/...`（git 外、6 ファイル保存）
  - テスト失敗時または表記確認結果に応じて `boatev/parse_pages.py`（必要時 `boatev/pageparse.py` の `PAGEPARSE_VERSION` 更新）、`tests/test_parse_pages.py`、`tests/test_parse_pages_real.py`
- **壊しうる既存挙動**: 既存の合成 HTML テスト（`tests/test_parse_pages.py`）と保存済み正常 6 ページの実テスト（`tests/test_parse_pages_real.py::test_real_odds`, `test_real_beforeinfo`）。欠場表記対応が既存正常セルの判定を緩めすぎないよう厳密にパターン定義する。

## 6. やらないこと

- `features`（`MODEL_FEATURES`）への `grade` 追加（`ROADMAP.md` に申し送りとして記録するのみ）。
- 温度 `T` の決定方法の変更。
- フェーズ 8（`train-blend`）の実装。
- テスト期間のデータでの学習・評価・バックテスト。
- 1 点上限 1000 円の変更（変更なし確定）、Vault 転記作業。
