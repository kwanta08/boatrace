VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1a（早期打ち切り削除・固定回数 `NUM_BOOST_ROUND = 500`） | W1 | `tests/test_model.py::test_model_features`, `test_train_booster_wiring`, `test_train_learns_signal` | 要修正（`test_train_learns_signal` の `T=1.0` 評価の扱いが未記載 → 指摘 1） |
| AC-1b（`train.py` メタデータ・標準出力で固定回数と「T のみ検証期間決定」を明示） | W1 | `tests/test_train.py::test_train_writes_model_and_json`, `test_trains_on_train_period_and_fits_t_on_valid` | OK |
| AC-2a（`event_name` → `grade` 推定規則実装・`parse_b` 反映） | W2 | `tests/test_parse_b.py::test_infer_grade_examples`, `test_parse_b_infers_grade_from_event_name` | 要修正（併催大会の優先順位と施設語境界に欠陥 → 指摘 2） |
| AC-2b（`PARSE_VERSION = "2"`・既存 10 日分 `parse` 再実行・grade 分布を `report.md` 記録） | W2 | `tests/test_parse.py`、10 日分 `boatev parse` 再実行＋Parquet 集計 | OK |
| AC-3a（`boatev` 取得コマンド不使用で 6 ページ直接取得・`looks_like_page` 検査・fixtures 保存） | W3 | 直接取得スクリプト実行＋HTTP 200 / `looks_like_page` ログ（＋`tests/test_pages.py::test_real_pages_pass_shape_check`） | OK |
| AC-3b（`test_real_absent_boat_pages` 3 件通過・必要時テストを弱めずパーサー修正） | W3 | `tests/test_parse_pages_real.py`, `tests/test_parse_pages.py` | OK |
| AC-ALL（検証ゲート全通過・skip 4 → 1 件想定） | 全体 | `ruff check .`, `ruff format --check .`, `pytest`（`--basetemp`） | OK |

## 指摘

### [MAJOR] W1: `tests/test_model.py::test_train_learns_signal` の `T=1.0` 損失検証が固定 500 回学習と衝突するおそれがある
- **該当**: `plan.md` 2 節（AC-1a）・3.1 節（31 行目）・5 節 W1（107 行目）
- **理由**:
  - 既存の `tests/test_model.py::test_train_learns_signal`（412〜427 行目）は、300 レース（1,800 行）の合成データで学習したモデルに対して ① `assert 1 <= trained["best"] < model.NUM_BOOST_ROUND`（413 行目）、② 温度 `T = 1.0` 固定の `p = model.softmax_by_race(s, groups, 1.0)` で `assert loss < math.log(6) - 0.1`（420〜423 行目）を検証している。
  - `plan.md` 3.1 節（31 行目）自身の計測では、この 300 レース合成データで固定 500 回学習すると最適温度が `T = 5.120`（温度校正後 `loss_T = 1.4275`）になっており、生スコアが約 5 倍過信側に振れている。そのため `T = 1.0` のまま評価する 420〜423 行目は `loss < math.log(6) - 0.1`（1.6918）を満たせず落ちる可能性が極めて高い。
  - `plan.md` 5 節 W1 は「固定回数前提・`early_stopping` 非呼び出し・メタデータと標準出力の検証に更新」としか書いておらず、`test_train_learns_signal` で `T=1.0` 評価を `fit_temperature` 後の評価に改めるのか別の基準にするのかが未決のままになっている。この状態で実装に入ると、実装役がテスト基準を独断変更してコード評価で「根拠なきテスト緩和」として差し戻される手戻りが起きる。
- **示し方**:
  - `tests/test_model.py:412-427`（`assert 1 <= trained["best"] < model.NUM_BOOST_ROUND` および `p = model.softmax_by_race(s, groups, 1.0)` → `assert loss < math.log(6) - 0.1`）。
  - `plan.md:31`（同合成データ 300 レース・500 回学習で `T=5.120・loss_T=1.4275`）。
- **取りうる選択肢**:
  1. `plan.md` 5 節 W1 に、`test_train_learns_signal` の更新内容を明記する：`trained["best"] == model.NUM_BOOST_ROUND` の固定に加え、段階 1 の仕様（`softmax(s/T)`）に沿って `fit_temperature` で求めた温度 `T` で `loss < math.log(6) - 0.1` と 1 号艇勝率最大を検証する（早期打ち切り廃止後は生スコアのスケールが `T` で校正されるため）。あわせて `test_training_deterministic`（513 行目）と `tests/test_train.py::trained`（349 行目）の 2 引数化も更新対象として明示する。
  2. あるいは `T = 1.0` で `loss < math.log(6) - 0.1` を満たすよう合成データのレース数・ノイズ量を増やす場合は、その変更理由と計算時間への影響を `plan.md` に明記する（ただし選択肢 1 のほうが仕様に忠実でテスト時間も増えない）。

### [MAJOR] W2: `infer_grade` の規則順で SG/G2 併催の「チャレンジカップ」が G2 に誤分類される・施設除外語の境界と大小文字が未指定
- **該当**: `plan.md` 3.2 節（66〜77 行目）
- **理由**:
  1. **SG チャレンジカップ / G2 レディースチャレンジカップの併催誤分類**: ボートレースの「チャレンジカップ（SG）」と「レディースチャレンジカップ（G2）」は 2014 年以降毎年 11 月に同一場・同一開催で併催される。B ファイルの `event_name` には明示の `SG` / `G2` が入らないのが通例（`plan.md` 37 行目・s03 偵察でも 60 種中 0 件）であるため、併催の開催名は `第26回チャレンジカップ/第10回レディースチャレンジカップ` のように両大会名を含む形になる。現行の `plan.md` 3.2 節は規則 2（`レディースチャレンジカップ` → `"G2"`）を規則 3（`(?:^|\s|第\d+回|ボートレース)チャレンジカップ` → `"SG"`）より先に判定しているため、この併催開催（1 開催 6 日間・年約 72 レース、うち約 8/12 レースが SG）が全レース `"G2"` に誤分類される。長期データ（2020〜2026 年の約 500 レース）にそのまま適用すると、後から `PARSE_VERSION` を再更新して全期間再パースする手戻りが生じる。
  2. **規則 4（周年記念）の場外・附帯施設除外語の境界・大小文字**: `plan.md` 77 行目は `BTS`・`MBP`・`BP`・`Mooovi` を列挙しているが、ASCII 略語に単語境界（`(?<![A-Za-z0-9])...(?![A-Za-z0-9])`）を指定せず部分文字列判定すると、冠名・略称に `BP` を含む正当な G1 周年記念を誤除外しうる。また `Mooovi` を大文字小文字区別ありで判定すると `MOOOVI` 等の表記揺れを取り逃す。
- **示し方**:
  - 反例 1: `event_name = "第26回チャレンジカップ/第10回レディースチャレンジカップ"` → 規則 1 不一致 → 規則 2 `レディースチャレンジカップ` に一致し `"G2"` を返す（期待 `"SG"`）。なお規則 3 の `(?:^|\s|第\d+回|ボートレース)チャレンジカップ` は単独の `"第10回レディースチャレンジカップ"` にはそもそも一致しない（`レディース` が直前に挟まるため）。
  - 反例 2: `event_name = "JBP杯 開設71周年記念競走"` で部分文字列 `"BP"` 除外を行うと G1 が `None` になる。`event_name = "MOOOVI浜名湖開設50周年記念"` で大小文字区別すると除外が効かない。
- **取りうる選択肢**:
  1. 規則 3 の SG `チャレンジカップ` に `(?<!レディース\s)` を添えて「単独の `レディースチャレンジカップ`（空白入り含む）には一致せず、併催の `第26回チャレンジカップ/...レディースチャレンジカップ` には一致する」形にし、`レディースチャレンジカップ` の G2 判定は規則 3 の後ろ（規則 5 の G2 枠）へ移す。また「クイーンズクライマックス（PG1）/ QC シリーズ（G3）」の併催については、10/12 レースが G3（1〜2 日目は全 12R が G3）という実態を踏まえて規則 2（G3 優先）とするか G1 優先とするかを `plan.md` に意図として明記し、両併催例と単独例を `test_infer_grade_examples` に固定する。
  2. 規則 4 の場外・附帯施設語のうち ASCII 語（`BTS`, `MBP`, `BP`, `Mooovi`）は `(?<![A-Za-z0-9])...(?![A-Za-z0-9])` かつ大小文字無視（`re.IGNORECASE` または大文字化）で判定する仕様を `plan.md` に明記し、境界ケースを単体テストに含める。

## 確認できなかったこと
- 実データ 10 日分の `event_name` 全 60 種の実物 — `--mode plan` のため Python / Parquet 読み出し不可、また不変条件により `data/raw/` を参照していない（`plan.md` 3.2 節および `.claude/loop/s07-decisions/state.md` の記載のみ確認）。
- `tests/test_model.py::test_train_learns_signal` の `NUM_BOOST_ROUND = 500`・`T = 1.0` での実測 `race_log_loss` — `--mode plan` のため Python 実行不可（`plan.md` 3.1 節の実測値 `T = 5.120` からの推定）。
- W3 の対象 6 ページの実際の HTTP 応答および欠場表記 — 未取得のため未確認（なお直接取得スクリプトでは `config.yaml` の `user_agent`・`timeout_sec` を使うのが望ましい）。
- `data/raw/` に既存 10 日分の解凍済み `.TXT` がすべて揃っているか — 不変条件により `data/raw/` を未参照（`boatev/parse.py:160-196` を確認：`.TXT` が読めれば `lzh` ロックを取らず読み取りのみで済むが、`.TXT` 欠損日があると `fetch_lock("lzh")` を試みて長期取得と競合しうる）。
