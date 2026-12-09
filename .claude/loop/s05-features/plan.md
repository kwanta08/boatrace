---
task: s05-features
status: approved
revision: 2（review-plan-1 の MAJOR 2 件と列数の不整合に対応。review-plan-2 で APPROVE。末尾「改訂履歴」）
spec: docs/spec.md（特徴量設計の表と時点ルール 1〜6、検証の期間の表、データ仕様、実装順序 9）
roadmap: .claude/loop/ROADMAP.md フェーズ 6 features
---

# plan: s05-features — Parquet（parse・pageparse の出力）→ 特徴量表

## 目的

parse（races / entries / results）と pageparse（before_info）の出力から、spec「特徴量設計」の表の 7 区分（枠・選手の期別成績・機材・直前情報・レース内相対値・選手の履歴・場の特性）を 1 艇 1 行で作り、`data/processed/features/<YYYYMMDD>.parquet`（1 日 1 ファイル）に出す `boatev features` を実装する。リーク防止の時点ルール 1〜6 を守り、それをテストで機械的に確かめる。日付単位の分割ユーティリティを足す。学習・モデルは作らない（フェーズ 7）。ネットワークに出ない。新しい依存も入れない（pyarrow と標準ライブラリだけ）。

## 受入基準（ROADMAP フェーズ 6）と担保するテスト

| # | 受入基準 | work-item | 担保するテスト |
|---|---|---|---|
| ① | 特徴量表の各区分（枠・期別・機材・直前・相対値・履歴・場の特性）を作る | W2（履歴・場の集計）、W3（1 日分の組み立て）、W4（書き出し） | `tests/test_history.py`（履歴・場の集計値）、`tests/test_features.py` の `test_base_columns`・`test_racer_class_rank`・`test_before_info_columns`・`test_parts_changed_flag`・`test_wind_code`・`test_relative_rank_and_diff`・`test_relative_ties_and_nulls`・`test_nighter_flag`・`test_history_columns_joined`・`test_feature_columns_cover_spec_table`、`test_writes_one_row_per_entry` |
| ② | リーク防止：履歴・場の特性は前日までの K だけ（同日の前レースも使わない）、結果列（本番進入・ST・レースタイム・着順）とオッズを使わない | W2（構造：同日以降の K が入った状態での参照を拒否）、W4（端から端までのテスト） | `tests/test_features_leak.py` の全テスト（下の「リーク防止テスト」）、`tests/test_history.py` の `test_snapshot_rejects_same_or_later_day`・`test_window_boundary` |
| ③ | 日付単位の分割ユーティリティ（同日が期間をまたがない） | W1 | `tests/test_split.py` の全テスト |

spec 実装順序 9 の完了条件「リーク防止ルールのテスト（前日までの情報しか使っていないこと）が通る」は ② のテストで担保する。

## 前提（偵察で確かめた事実。data/processed の 10 日分：2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08）

- 読む表と列（すべて `data/processed/<table>/<YYYYMMDD>.parquet`、パスは `boatev.parse._dest(data_dir, table, date)`）
  - entries（B）：race_id, boat, racer_id, name, age, branch, weight, class（A1/A2/B1/B2 のどれか。`parse_b` の正規表現で限定）, nat_win, nat_2r, loc_win, loc_2r, motor_no, motor_2r, boat_no, boat_2r。null なし
  - races（B＋K）：race_id, date, jcd, rno, grade（常に null）, close_time（B。K にだけあるレースは null）, weather / wind_dir / wind_speed / wave（K。中止レース・K が無い日は null）, canceled（K）
  - results（K）：race_id, boat, racer_id, course, exhibition_time, st（F は負）, finish（1〜6、F/L/K/S は null、同着は同じ着順）, status（F/L/K/S/null）, status_code, race_time
  - before_info（pageparse）：race_id, boat, exhibition_time, exhibition_course, tilt, parts_changed（交換なし `""`、k_proxy は null）, weather, wind_dir, wind_speed, wave, source（page / k_proxy）, weather_as_of（page だけ：`11R時点`・`16:03現在` の形）
- 10 日分の実データ：races 1,476 / entries 8,856（全レース 6 艇。races と entries のレース集合は一致）/ results 8,778（中止 13 レースは results も K の気象も無い）/ before_info 8,778（page 132・k_proxy 8,646）
- K の wind_dir は「北・北東・東・南東・南・南西・西・北西」と「無風」（風速 0 のとき）。page の wind_dir も同じ 9 値（`parse_pages.wind_direction`）
- ページの気象の時点（s04 の照合 c1、22/22）：N レースのページ（`(N−1)R時点`）＝ K の N−1 レースの気象、1R のページ（`HH:MM現在`）＝ K の最終レースの気象（締切より後）。同じレースの K（k_proxy）とページの一致は 5/22
- 展示タイムは page と K で 132/132 一致（s04 の照合 b）
- 場日ごとの最終レースの締切（B の close_time）：ナイター場（01・07・12・15・19・20・24）は 20:30〜22:45、それ以外は 14:07〜16:35
- parse は 1 日 4 テーブルを同じメタデータ（`boatev.b_sha256`・`boatev.k_sha256`・`boatev.parse_version`）で書く。before_info のメタデータ `boatev.kproxy_src` は `k=<K sha>;v=<PARSE_VERSION>` で、今の parse の出力から同じ文字列を `boatev.pageparse._kproxy_src(data_dir, date)` で作れる（results・races とも無ければ `none`、食い違えば `_DayError`）
- 既存の共有部品：`parse.write_tables`（一時ファイル→置き換え）、`parse.tables_up_to_date`（メタデータの一致で飛ばす）、`parse.read_processed`（`*.parquet` だけ読む。table 名を `parse.SCHEMAS` と `pageparse.SCHEMAS` から引き、それ以外は ValueError）
- CLI：`boatev features` はスタブ（`cli.py` の COMMANDS にあり、実装済みの一覧に無いので「未実装」で終了 2）。`tests/test_cli.py` の `IMPLEMENTED` にも無い

## 特徴量の定義（spec「特徴量設計」の表との対応）

1 行 = entries の 1 行（race_id, boat）。レースの集合は B 基準（entries にあるレース）。欠場艇・中止レースの行も残す（判定に K の結果を使わない。学習時に除くのはフェーズ 7・8）。

列は 3 種類。`KEY_COLUMNS = ("race_id", "date", "boat")`、`FEATURE_COLUMNS`（下の 49 列＝基本 17・相対値 22・選手の履歴 4・場の特性 6。boat は KEY と FEATURE の両方）、`META_COLUMNS = ("weather_src", "before_source")`（特徴量ではない。出典の確認用）。`CATEGORICAL_COLUMNS = ("jcd", "wind_dir", "grade")`（フェーズ 7 へのヒント）。

| 区分（spec） | 列 | 型 | 定義 |
|---|---|---|---|
| 枠：艇番 | boat | int32 | entries.boat |
| 選手の期別成績：級別 | racer_class | int32 | B2=1, B1=2, A2=3, A1=4（順序のある符号） |
| 〃 全国勝率・2連率、当地勝率・2連率 | nat_win, nat_2r, loc_win, loc_2r | float64 | entries の値のまま（当地の記録なしの 0.00 もそのまま） |
| 〃 年齢、体重 | age, weight | int32 | entries の値 |
| 機材：モーター2連率、ボート2連率 | motor_2r, boat_2r | float64 | entries の値 |
| 直前情報：展示タイム | exhibition_time | float64 | before_info.exhibition_time（page でも k_proxy でも。時点ルール 2・4） |
| 〃 展示進入コース、チルト角 | exhibition_course（int32）, tilt（float64） | | before_info の値。k_proxy では null のまま（時点ルール 3） |
| 〃 部品交換の有無 | parts_changed | int32 | before_info.parts_changed が `""` → 0、空でない → 1、null（k_proxy・行なし）→ null |
| 〃 風向・風速・波高 | wind_dir（int32：無風=0、北=1、北東=2、東=3、南東=4、南=5、南西=6、西=7、北西=8）, wind_speed, wave（int32） | | 下の「気象の選び方」 |
| レース内相対値 | `<m>_rank`（int32）, `<m>_diff`（float64）。m = racer_class, nat_win, nat_2r, loc_win, loc_2r, age, weight, motor_2r, boat_2r, exhibition_time, tilt の 11 指標 → 22 列 | | rank：同じレースで値が null でない艇の中の順位。1 = 値が最大（exhibition_time だけ 1 = 最小＝最速）。同値は小さい方の順位（1,1,3）。値が null の艇は null。diff：値 − 同じレースの null でない値の平均。値が null なら null |
| 選手の履歴：直近10走の平均着順 | racer_avg_finish_10 | float64 | 下の「履歴の定義」 |
| 〃 平均ST | racer_avg_st_10 | float64 | 〃 |
| 〃 直近1年のF回数 | racer_f_count_1y | int32 | 〃 |
| 〃 艇番別の1着率 | racer_boat_win_rate_1y | float64 | 〃 |
| 場の特性：場コード | jcd | int32 | race_id の場コード（1〜24） |
| 〃 場×艇番の1着率 | venue_boat_win_rate_1y | float64 | 下の「履歴の定義」 |
| 〃 場×風向の1着率 | venue_wind_boat_win_rate_1y | float64 | 〃 |
| 〃 ナイター | nighter | int32 | 同じ日・同じ場の races（B の close_time）の最大が 18:00 以降なら 1、それ以外 0、全部 null なら null |
| 〃 レース番号 | rno | int32 | races.rno |
| 〃 グレード | grade | string | races.grade のまま（いまは常に null。出典は要判断） |

### 気象の選び方（直前情報の wind_dir・wind_speed・wave）

「そのレースの締切前に公開されている観測」に揃える。出典を `weather_src` に残す。上から順に最初に当てはまるもの：

1. `page`：そのレースの before_info が source=page で、weather_as_of が `^(\d{1,2})R時点$` かつその番号 < そのレースの rno、または `^(\d{1,2}):(\d{2})現在$` かつその時刻 ≤ そのレースの close_time（締切前の観測と確かめられるとき）→ before_info の wind_dir・wind_speed・wave
2. `k_prev`：同じ日・同じ場で rno がそのレースより小さく、races の K の wind_dir が null でないレースのうち rno が最大のもの → その races の wind_dir・wind_speed・wave（ページが締切前に出す「(N−1)R時点」の値と同じもの、s04 c1 で 22/22）
3. `k_self`：そのレース自身の races の K の値（wind_dir が null でないとき）。1R と、前のレースがすべて中止の場合だけここに来る（時点ルール 2 の「過去分の気象は成績ファイルで代用」）
4. どれも無ければ 3 列とも null、weather_src も null

1R のページの「HH:MM現在」は過去日付では締切より後の値（当日最後の更新）なので、規則 1 の時刻の条件で落ちて k_self になる。当日運用（フェーズ 11）で締切前に取ったページは規則 1 で使える。spec の特徴量表に「天候」は無いので、weather（晴・曇り・雨）は特徴量にしない。

### 履歴の定義（選手の履歴・場の特性の集計）

- 使う K：results と races（wind_dir だけ）。そのレース日 D に対し、日付 d が `D − 365 日 ≤ d ≤ D − 1` の日だけ（時点ルール 1。同日のレースは前のレースも使わない）
- 「走」：results の行で status が K（欠場）でないもの（F・L・S・完走）。選手は results.racer_id、順序は (日付, race_id)
- racer_avg_finish_10：窓の中の、その選手の最後の 10 走（10 走未満ならあるだけ）の着順の平均。finish が null の走（F・L・S）は 6 として数える。走が 0 なら null
- racer_avg_st_10：同じ最後の 10 走のうち、status が F・L でなく st が null でない走の st の平均。該当が 0 なら null
- racer_f_count_1y：窓の中のその選手の status=F の数。走が 0 なら null（「記録なし」と「F 0 回」を分ける）
- racer_boat_win_rate_1y：窓の中のその選手の、そのレースと同じ艇番からの走のうち finish=1 の割合。その艇番の走が 0 なら null
- venue_boat_win_rate_1y：窓の中の同じ場の走のうち、同じ艇番の走での finish=1 の割合。0 走なら null
- venue_wind_boat_win_rate_1y：窓の中の同じ場で、そのレースの races の K の wind_dir（過去日の自分のレースの値）が、いま作るレースの特徴量 wind_dir と同じレースの、同じ艇番の走での finish=1 の割合。いま作るレースの wind_dir が null、または 0 走なら null
- 同着の 1 着は両艇とも 1 着として数える

### 時点ルールとの対応

| ルール | どう守るか | テスト |
|---|---|---|
| 1 履歴・場の特性は前日までの成績だけ | History は日付の昇順に 1 日ずつ足し、`snapshot(asof)` は足した日のどれかが asof 以降なら ValueError。runner は「D の特徴量を作る → D の K を足す」の順。窓は 365 日 | L1・L2・L3・L4・L5、`test_snapshot_rejects_same_or_later_day`・`test_window_boundary` |
| 2 K の値は展示タイム・気象だけを直前情報の代用に | 同日の K から読むのは before_info.exhibition_time（k_proxy 経由）と races の wind_dir・wind_speed・wave だけ。results の course・st・finish・status・race_time、races.canceled、payouts は同日分を読まない | L1・L6・L7・L8 |
| 3 展示進入・チルト・部品交換は page の期間だけ | before_info の値をそのまま使う（k_proxy は null） | L9、`test_before_info_columns` |
| 4 代用値と実際の一致の確認 | s04 の `boatev pageparse --check`（展示タイム 132/132、気象 c1・c2）で済み。features では出典を weather_src・before_source に残す | `test_weather_src_values` |
| 5 オッズを入れない | odds_win・payouts を読まない | L6・L7 |
| 6 日付で分割 | split.py（日付だけで期間を決める） | `tests/test_split.py` |

## 仮決めした解釈（spec から読めず決めた点と、外れた場合の影響）

1. **レースの集合は B 基準**（entries にあるレースだけ）。K にだけあるレースは entries が無く、期別・機材の特徴量が作れないので出さない。影響：K にだけあるレースは学習に入らない（10 日分の実データには無い）
2. **欠場艇・中止レースの行も残す**。欠場の判定は K（results.status=K）か odds_win の有無で、どちらも特徴量の入力にしない。学習で除くのはフェーズ 7・8。ただし k_proxy の欠場艇は展示タイムが null になる（s04 の仕様）。影響：フェーズ 7 で除き忘れると欠場艇が学習に入る → フェーズ 7 への申し送りに書く
3. **気象は「締切前に公開される観測」に揃える**（上の規則。N≥2 は K の N−1 レース、1R は K の自分のレース）。spec の「過去分の気象は成績ファイルで代用」を、ページが締切前に実際に出す値（s04 c1）に合わせて読んだ。外れた場合（同じレースの K を使うべきだった）：`_weather_for` の規則 2 を外すだけで直せる（FEATURES_VERSION を上げて全日やり直し）
4. **天候（晴・曇り・雨）は入れない**（spec の特徴量表の直前情報は「風向・風速・波高」）。brief の「気象」は spec の表に従って読んだ
5. **直近 10 走も 1 年の窓の中だけ**。1 年以上走っていない選手の 10 走は遡らない。依存する入力を 365 日に限るため（飛ばし判定の指紋が有限になる）。spec は「直近10走」に期間を付けていないので、state.md の要判断に「直近 10 走を 1 年の窓に限ってよいか」を積む（外れた場合：History の racer の両端キューを窓と別に last_n 件まで保つ形に変え、指紋の窓を無制限にする）
6. **F・L・S の着順は 6 として平均着順に入れる**、平均 ST からは F・L を除く（F の st は負、L は出遅れで大きい）。欠場（K）は走に数えない
7. **場×風向の 1 着率は艇番ごと**（場×風向×艇番）。艇番を分けないと 1 着率は常に約 1/6 で意味が無いため
8. **艇番別・場×艇番・場×風向の 1 着率の窓も 1 年**（spec に期間の指定なし。直近 1 年の F 回数と揃えた）。データの最初の 1 年は窓が短い（2020-01 の頃は履歴がほぼ null）。学習の開始をずらすかはフェーズ 7 で決める
9. **ナイターは同じ場日の最終締切が 18:00 以降**（B の close_time。結果ではなく番組表の値）。場コードの固定リストにしない（ナイター場は年によって変わる）。閾値は 11〜12 月の 10 日分（ナイター 20:30〜22:45、それ以外 14:07〜16:35）で決めた。最終締切が 17〜19 時台の薄暮・サマータイム開催がどちらに入るかは未確認 → 長期分を parse した後に場日ごとの最終締切の分布を見て確かめる（フェーズ 7 への申し送り）。閾値は定数 `NIGHTER_LAST_CLOSE`
10. **レース内相対値は B の 9 指標＋展示タイム・チルト**（spec「上記各指標と展示タイム」。風向・風速・波高はレースで共通なので除く。展示進入コースは自身が順位なので除く）。z-score は spec に無いので作らない。母集団は entries の 6 艇（欠場艇も含む。欠場の判定に K を使わないため）、展示タイムなど null の艇は除く
11. **グレードは races.grade をそのまま**（いまは常に null。出典が決まったら parse が埋め、FEATURES_VERSION を上げる）
12. **読み出し**：spec の正は `parse.read_processed` だが、features は日ごとのファイルを `parse._dest` で直接読む（pageparse の `_read_rows` と同じ流儀。飛ばし判定にファイルのメタデータが要り、全期間を一度に Python のリストにすると数 GB になるため）。出力は `read_processed(data_dir, "features")` で読めるようにする
13. **分割の期間は spec「検証」の仮置きの値をコードの定数に置く**（学習 2020-01-01〜2024-06-30 / 検証 2024-07-01〜2025-06-30 / テスト 2025-07-01〜2026-06-30）。ステップ 8 で確定したら定数を直す。config には入れない（spec が正）
14. **分割ユーティリティはテスト期間を既定で返さない**（`include_test=False`）。CLAUDE.md「テスト期間のデータでバックテストを実行しない」を呼び出し側の明示に寄せるため

## 制約

- CLAUDE.md：テストはネットワークに出ない。pickle 不使用。パスは pathlib。オッズは勝率モデルの特徴量に入れない。テスト期間のデータでバックテストしない（features の作成はバックテストではないので、テスト期間の日の特徴量も作る）
- brief：data/raw/ を読まない・書かない（features は data/processed だけを読む）。取得・長期分の parse / pageparse をしない。実データの確認は 10 日分だけ
- 既存の流儀：出力は 1 日 1 ファイル、一時ファイル→置き換え（`parse.write_tables`）、メタデータの指紋で飛ばす（`parse.tables_up_to_date`）、エラーは日単位で次の日へ、終了コード 0 / 1 / 2（使い方・設定）/ 130（Ctrl-C）
- 既存の挙動を変えない：parse・pageparse の出力と `parse.SCHEMAS`・`pageparse.SCHEMAS` は変えない。`read_processed` は table 名の一覧に "features" を足すだけ

## work-item

### W1 日付分割ユーティリティ（`boatev/split.py`、`tests/test_split.py`）— 受入基準 ③

- `Period`（frozen dataclass：name, start, end。両端含む）と `DEFAULT_PERIODS = (train 2020-01-01〜2024-06-30, valid 2024-07-01〜2025-06-30, test 2025-07-01〜2026-06-30)`（spec「検証」の仮置き。コメントで出典を書く）
- `validate_periods(periods)`：start > end、名前の重複、期間の重なりは ValueError
- `period_of(date, periods=DEFAULT_PERIODS) -> str | None`：その日が入る期間名（どれにも入らなければ None）
- `split_by_date(table: pa.Table, periods=DEFAULT_PERIODS, *, include_test=False) -> dict[str, pa.Table]`：行の日付（`date` 列があればそれ、無ければ race_id の先頭 8 桁）で期間ごとに分ける。どの期間にも入らない行は捨てる。`include_test=False` のとき名前 "test" の期間は返さない。返す表の列とスキーマは入力と同じ
- テスト：`test_default_periods_match_spec`（3 期間の端の日付）、`test_boundaries`（2019-12-31→None、2020-01-01→train、2024-06-30→train、2024-07-01→valid、2025-06-30→valid、2025-07-01→test、2026-06-30→test、2026-07-01→None）、`test_same_date_never_in_two_periods`（2019-12-01〜2026-07-31 の全日で、分けた結果に同じ日が 2 つの期間に現れない。同じ race_id の行が同じ期間に入る）、`test_split_uses_date_column_or_race_id`、`test_include_test_default_false`、`test_invalid_periods_rejected`（重なり・逆順・名前重複）、`test_empty_table`
- 壊しうる既存挙動：なし（新規モジュール）

### W2 K の履歴の集計（`boatev/history.py`、`tests/test_history.py`）— 受入基準 ①（履歴・場）② の構造

- `History(days=365, last_n=10)`（days・last_n は引数で変えられる。テストで小さい窓を使うため。features は既定値だけを使う）
  - `add_day(date, results_rows, races_rows)`：その日の K（results の行の dict：race_id, boat, racer_id, finish, st, status を使う。races の行の dict：race_id, wind_dir を使う）を足す。日付は前に足した日より厳密に後でなければ ValueError
  - `snapshot(asof) -> HistoryView`：足した日のどれかが asof 以降なら ValueError（同日以降の K が入った状態で参照させない）。asof が前回の snapshot より前でも ValueError（古い日を捨てていくため）。窓（asof−365 日 〜 asof−1 日）より古い日をここで捨てる
  - `HistoryView.racer(racer_id, boat) -> RacerStats(avg_finish_10, avg_st_10, f_count_1y, boat_win_rate_1y)`、`HistoryView.venue(jcd, boat, wind_dir: str | None) -> VenueStats(boat_win_rate_1y, wind_boat_win_rate_1y)`。定義は上の「履歴の定義」
- 計算量：1 走の追加・削除は償却 O(1)（選手ごとの両端キュー＋件数のカウンタ、場の集計は日ごとの寄与を持って窓から出るとき引く）。参照は O(last_n)。全期間（約 7 年・約 230 万走）で 1 日ずつ回せる大きさにする
- テスト：`test_avg_finish_last_10`（11 走のうち最後の 10）、`test_finish_null_counts_as_6`、`test_absent_not_a_run`（status=K は数えない）、`test_avg_st_excludes_f_and_l`、`test_f_count_1y`、`test_boat_win_rate`（艇番ごと、同着 1 着）、`test_venue_boat_win_rate`、`test_venue_wind_boat_win_rate`（wind_dir が違うレースは数えない、None は null）、`test_no_history_is_null`（走 0 の選手は 4 項目とも null）、`test_window_boundary`（既定の days=365 で、asof−365 日の走は入り asof−366 日の走は入らないことを **6 つの集計値すべて**で確かめる：境界の日に複数の走（F の走、1 着の走、特定の風向・場・艇番の走）を置いて、avg_finish_10・avg_st_10・f_count_1y・boat_win_rate_1y・venue の boat_win_rate_1y・wind_boat_win_rate_1y がそれぞれ変わることを示す）、`test_matches_brute_force`（増分更新の突き合わせ：乱数の種を固定した合成データ＝60 日・2 場・選手 12 人・1 日 1〜3 レース、F・L・S・K・同着・9 種の風向・走らない日を含む、を `History(days=7, last_n=3)` に 1 日ずつ足し、毎日 snapshot を進めて、全選手×全艇番×全場×全風向（None を含む）の 6 つの集計値を「その時点の窓の走を全走査して定義どおりに計算した値」と比べる。素朴な計算はテスト内に書く。生成データに F・L・S・K・同着・窓から出る走が実際に含まれることもテスト内で assert する。同じことを `days=365, last_n=10` で 400 日・1 場の疎なデータでも行う）、`test_snapshot_rejects_same_or_later_day`（asof と同じ日・後の日を足した後の snapshot は ValueError）、`test_add_day_must_increase`、`test_snapshot_must_not_go_back`、`test_order_within_day`（同じ日の 2 走は race_id 順）
- 壊しうる既存挙動：なし（新規モジュール）

### W3 1 日分の特徴量の組み立て（`boatev/features.py` の計算部、`tests/test_features.py` の前半）— 受入基準 ①

- 定数：`FEATURES_VERSION = "1"`、`KEY_COLUMNS`・`FEATURE_COLUMNS`・`META_COLUMNS`・`CATEGORICAL_COLUMNS`、`REL_METRICS`、`WIND_CODES`（9 値→0〜8）、`CLASS_RANK`、`SCHEMAS = {"features": pa.schema(...)}`（KEY → FEATURE（boat の重複を除く）→ META の順。型は上の表）、`FORBIDDEN_INPUTS`（下の L7 で使う：results の course・st・finish・status・status_code・race_time、races の canceled、odds_win の odds・snapshot・fetched_at、payouts の payout_yen・popularity・bet_type・combo）
- `build_day(date, entries_rows, races_rows, before_rows, view: HistoryView) -> list[dict]`：上の定義どおりに、entries の行ごとに 1 行（race_id, boat の順に並べる）。純粋な関数（ファイルを読まない）
- 未知の値（class が 4 値以外、wind_dir が 9 値以外）は `FeatureError`（その日のエラーにする）
- テスト（合成の行で `build_day` を直接呼ぶ）：`test_base_columns`（期別・機材・枠・jcd・rno・grade の写し）、`test_racer_class_rank`、`test_before_info_columns`（page の展示進入・チルト、k_proxy は null、before_info の行が無い艇は null）、`test_parts_changed_flag`（`""`→0、`"リング×1"`→1、null→null）、`test_wind_code`（9 値と未知の値で FeatureError）、`test_weather_rule_page_time_point`（`11R時点` の 12R → page）、`test_weather_rule_page_now_before_close`（`HH:MM現在` が締切以前 → page、締切より後 → k_self）、`test_weather_rule_k_prev`（N≥2 は K の N−1、N−1 が中止なら N−2）、`test_weather_rule_k_self_for_1r`、`test_weather_rule_none`、`test_weather_src_values`、`test_relative_rank_and_diff`（6 艇の値で順位と平均との差、展示タイムは小さいほど 1）、`test_relative_ties_and_nulls`、`test_nighter_flag`（最終締切 20:30 → 1、16:30 → 0、18:00 ちょうど → 1）、`test_history_columns_joined`（view の値がその艇の列に入る。racer_id と艇番・場・風向で引く）、`test_feature_columns_cover_spec_table`（spec の表の各項目に対応する列が FEATURE_COLUMNS にある：上の表の列名の一覧と一致）
- 壊しうる既存挙動：`boatev/features.py` はスタブ（docstring だけ）を置き換える。他から import されていない

### W4 `boatev features`（書き出し・飛ばし・CLI）とリーク防止テスト（`boatev/features.py` の runner、`boatev/parse.py`、`boatev/cli.py`、`tests/test_features.py` の後半、`tests/test_features_leak.py`、`tests/test_cli.py`）— 受入基準 ①②

- `run_features(cfg, start=None, end=None, *, force=False) -> int`
  - 対象日：`data/processed/entries/<YYYYMMDD>.parquet` のある日のうち start〜end（None は無制限）。古い順に直列
  - 日 D の入力：entries(D)・races(D)・before_info(D)、窓（D−365〜D−1）の results(d)・races(d)。odds_win・payouts は読まない
  - 指紋：`boatev.features_version`（FEATURES_VERSION）と `boatev.features_inputs`（sha256。D の entries・races・before_info のメタデータの値、窓の各日の results・races のメタデータの値を日付順に並べたもの）。`parse.tables_up_to_date` で一致すれば飛ばす（`--force` で無視）。窓に日が増えても減っても、過去の日の K を parse し直しても指紋が変わる
  - 先に全対象日の指紋を作り、やり直す日が無ければ履歴を読まずに終わる。ある場合は最初にやり直す日の 365 日前から results・races を 1 日ずつ History に足しながら進む（D の特徴量を作ってから D を足す）
  - 日のエラー（何も書かず既存の出力を残して次の日へ）：races(D) が無い、before_info(D) が無い（「boatev pageparse を先に実行」）、before_info(D) の `boatev.kproxy_src` が `pageparse._kproxy_src(D)` と違う（「pageparse をやり直す」）、FeatureError、キー (race_id, boat) の重複、OSError・ArrowException
  - 窓の日の results・races が読めない（OSError・ArrowException）、または片方だけある：その時点で打ち切って終了 1（以後の日の履歴が正しくならないため。書いた日は残す）
  - 書き出し：`parse.write_tables(data_dir, D, {"features": rows}, meta, SCHEMAS)`
  - 表示と終了コードは parse に揃える：日ごとに「書き出し features N 行 / 飛ばし / エラー」、最後に「対象 N 日 / 書き出し / 飛ばし / エラー　経過 秒」。0 全部成功 / 1 エラーあり / 130 Ctrl-C（「同じコマンドを再実行すると続きから」）
- `parse.read_processed`：`features.SCHEMAS` を遅延 import して table 名に "features" を足す（既存の table の挙動は変えない）
- `cli.py`：`boatev features [--from] [--to] [--force] [--config]`（parse と同じ引数の形。--from > --to は終了 2、設定エラーは終了 2、未知の引数はエラー）。docstring の「実装済み」に features を足す
- `tests/test_cli.py`：`IMPLEMENTED` に "features" を足す（スタブの終了 2 のテストから外れる）。`test_features_help`・`test_features_from_after_to`・`test_features_bad_config`
- `tests/test_features.py`（後半、tmp_path に parse・pageparse の形で合成の表を書いて `run_features` を呼ぶ）：`test_writes_one_row_per_entry`（行数＝entries、スキーマが SCHEMAS と一致、read_processed で読める）、`test_skip_when_up_to_date`、`test_rerun_when_window_day_changes`（窓の日の K のメタデータが変わる／日が増える）、`test_rerun_when_before_info_changes`、`test_rerun_when_version_changes`、`test_force_rewrites`、`test_missing_before_info_is_day_error`、`test_stale_before_info_is_day_error`、`test_missing_races_is_day_error`、`test_unreadable_window_day_stops`、`test_date_range_filter`、`test_history_uses_days_before_start`（--from より前 365 日の K を履歴に使う）、`test_partial_rerun_matches_full_force`（全日を書いた後、途中の日の K を変えて before_info も作り直し force なしで再実行 → 書き出し件数がその日と窓でその日を含む後の日だけで、出力の全日が、同じ入力を別の tmp ディレクトリに置いて全日 force で作った出力と一致）、`test_exit_codes`（0 / 1 / 130、Ctrl-C で書きかけが残らない）
- `tests/test_features_leak.py`（受入基準 ② のリーク防止テスト。下の L1〜L9）
- 壊しうる既存挙動：`read_processed` の table 名の検証（既存テスト `test_read_processed_*` を全部通す）、CLI のスタブ一覧（test_cli）

### リーク防止テスト（`tests/test_features_leak.py`、W4）

合成の 3 日（D−2・D−1・D、同じ選手が複数日・同じ日の 1R と 2R にも出る）を parse・pageparse と同じ形（メタデータ込み、before_info は `pageparse.k_proxy_rows` で作る）で書き、`run_features` の出力（FEATURE_COLUMNS と META_COLUMNS の全値）を比べる。

**比べ方（飛ばしで素通りさせない）**：比べる 2 つの出力は、それぞれ**別の tmp ディレクトリ**に入力を書いて、そのディレクトリで初めての `run_features` で作る（指紋による飛ばしが起こりえない）。毎回、表示の「書き出し」に D が含まれ、終了 0 であることを assert してから値を比べる。「変わらない」側には必ず同じ組み立てで「変わる」側の陽性対照を置き、改変が届いていることを示す。

- L1 `test_same_day_results_do_not_change_features`：D の results の course・st・finish・status・status_code・race_time（展示タイムは変えない。status は K 以外の値どうしで書き換える：null→F・S→null など）、races の canceled、payouts を全部書き換え、K の sha を変えて before_info を作り直す（展示タイム・気象は同じ）→ D の特徴量が全列一致。陽性対照は L2
- L2 `test_previous_day_results_change_history`：D−1 の着順を変える → D の履歴の列が期待値どおりに変わり、履歴・場の 1 着率以外の列は一致（陽性対照。L1 が素通りでないことを示す）
- L3 `test_same_day_earlier_race_not_used`：同じ選手の D の 1R の着順・ST を変えても、D の 2R のその選手の履歴の列が変わらない。陽性対照：同じ改変で D＋1 のその選手の履歴の列は変わる
- L4 `test_future_days_do_not_change_features`：D＋1 の K（results・races）と entries・before_info を足す／D＋1 の着順を変える → D の特徴量が一致。陽性対照：同じ組み立てで D＋1 の特徴量は D の着順の改変で変わる
- L5 `test_window_365_days`：D−365 日の走は履歴に入り、D−366 日の走は入らない（run_features を通して。D−365 の走を変えると D が変わり、D−366 の走を変えても変わらない）
- L6 `test_odds_and_payouts_are_not_read`：odds_win・payouts の D と D−1 の場所に壊れたファイル（Parquet でないバイト列）を**最初の実行の前に**置き、そのディレクトリで初めての `run_features` が終了 0・D を書き出し、特徴量が壊れたファイルの無い別ディレクトリの出力と一致。`pyarrow.parquet` の読み出し関数（`read_table`・`read_schema`・`read_metadata`・`ParquetFile` のうち features が使うものすべて）を monkeypatch で包んで開いたパスを記録し、odds_win・payouts の下のパスが 1 つも無く、entries・races・before_info・results の下のパスはそれぞれ 1 つ以上ある（記録の仕組みが働いている陽性対照）
- L7 `test_feature_columns_exclude_results_and_odds`：`FEATURE_COLUMNS` と `META_COLUMNS` に `FORBIDDEN_INPUTS` の列名が無い。出力のスキーマの列名が KEY ∪ FEATURE ∪ META と一致（余計な列が無い）
- L8 `test_weather_does_not_look_ahead`：D の 3R の特徴量の wind_dir・wind_speed・wave は、D の 3R 以降の races の K の気象を変えても変わらず、2R の K の気象を変えると変わる（陽性対照）。1R は自分の K。1R ページの「HH:MM現在」が締切より後のとき page の値を使わず、締切以前なら使う（陽性対照）
- L9 `test_page_only_columns_null_for_k_proxy`：k_proxy のレースの exhibition_course・tilt・parts_changed が null、page のレースは値がある（時点ルール 3）

## 本体が行う実データの確認（W4 の後）

10 日分（data/processed）に `boatev features` を実行する（data/raw には触れない）：1 回目 10 日書き出し・エラー 0・行数 8,856、2 回目 10 日飛ばし。weather_src・before_source の内訳、2023-12-09 の履歴列がすべて null（前の日が無い）、2026-12-08 の履歴列が埋まる割合、経過時間を記録する。

## スキーマ変更

新しいテーブル `data/processed/features/`（新規。既存のテーブルは変えない）。マイグレーション不要。ロールバックは `data/processed/features/` を消すだけ（他のコマンドは読まない）。

## やらないこと

- フェーズ 7 以降（ラベルの付与、学習、softmax、T・α・β、バックテスト）。features 表にラベル（着順）は入れない
- 取得、data/raw の読み書き、長期分の parse・pageparse、テスト期間のデータでのバックテスト
- grade の出典（races.grade の null をそのまま通す）
- spec に無い特徴量（z-score、天候、選手 ID・モーター番号そのもの、出走数など）
- ウォークフォワード（spec「検証」の頑健性の確認）の分割。今回は 3 期間の分割だけ
- 当日運用（today）向けの入口。build_day は当日のページ（page の気象・展示）も受けられる形にしておくが、today からの呼び出しはフェーズ 11

## 改訂履歴

- rev 2（review-plan-1 に対応）
  - MAJOR-1（L4・L6 が飛ばしで素通りしうる）→「リーク防止テスト」に「比べ方」を足した：比べる出力は別の tmp ディレクトリで初めての実行で作り、D の書き出しを assert してから比べる。「変わらない」側ごとに陽性対照を置く。L6 は壊れたファイルを最初の実行の前に置き、開いたパスに entries・races・before_info・results が含まれることも確かめる。L3・L4・L5・L8・L9 に陽性対照を明記
  - MAJOR-2（増分更新を素朴な再計算と突き合わせるテストが無い）→ W2 に `test_matches_brute_force`（固定の種の合成データで 1 日ずつ snapshot を進め、6 つの集計値すべてを全走査の値と比べる。小さい窓と既定の窓の 2 通り）を足し、`test_window_boundary` を 6 値すべてで確かめると明記。W4 に `test_partial_rerun_matches_full_force` を足した。History の days・last_n を引数にした
  - 列数の不整合 → FEATURE_COLUMNS は 49 列（基本 17・相対値 22・履歴 4・場 6）
  - 確認できなかったことへの対応：仮決め 5（直近 10 走を 1 年の窓に限る）を state.md の要判断に積むと明記。仮決め 9（ナイターの閾値）に未確認の範囲と申し送りを明記
- rev 2 承認後（review-plan-2 の実装時の注意を反映、判定に影響しない）：test_window_boundary は境界の日に複数の走、L1 の改変に status（K 以外）を含める、L6 は features が使う pyarrow.parquet の読み出し関数すべてを包む、test_matches_brute_force は生成データの網羅を assert
