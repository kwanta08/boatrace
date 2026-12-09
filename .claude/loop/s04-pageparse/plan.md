---
task: s04-pageparse
status: approved
revision: 2（review-plan-1 の MAJOR 3 件に対応。review-plan-2 で APPROVE。末尾「改訂履歴」）
spec: docs/spec.md（データ仕様の odds_win / before_info と注記、特徴量設計の時点ルール 2〜4、実装順序 7）
roadmap: .claude/loop/ROADMAP.md フェーズ 5 pageparse
---

# plan: s04-pageparse — 保存済み HTML → odds_win・before_info（Parquet）

## 目的

`data/raw/pages/{odds,beforeinfo}/<YYYYMMDD>/<jcd>_<rno 2 桁>.html`（s02 の `boatev odds|beforeinfo` と precheck が保存した UTF-8 の HTML）をパースし、odds_win と before_info を `data/processed/<table>/<YYYYMMDD>.parquet` に出す。直前情報ページが無いレースは、s03 の parse が出した results（展示タイム）と races（K の気象）から before_info を代用（source=k_proxy）で作る。ネットワークには出ない。新しい依存も入れない（HTML は標準ライブラリで読む）。

## 前提（偵察で確かめた事実。data/raw/pages の 44 ページ＝オッズ 22・直前情報 22、5 日・11 場日）

- title は全件「オッズ（単勝・複勝）｜BOAT RACE オフィシャルウェブサイト」「直前情報｜BOAT RACE オフィシャルウェブサイト」
- どちらのページにも `racelist?rno=<R>&amp;jcd=<jcd>&amp;hd=<YYYYMMDD>` のリンクがちょうど 1 つあり、そのページのレースを指す（他のレース・他の日へのリンクは `oddstf?`・`beforeinfo?` で別）
- オッズページ：`<p class="tab4_time">締切時オッズ</p>`。見出し `<span class="title7_mainLabel">単勝オッズ</span>` の後の表に 6 行（`<td class="is-fs14 is-fBold is-boatColorN">N</td>`、氏名、`<td class="oddsPoint ">1.9</td>`）。その後に「複勝オッズ」の表（`1.2-1.7` 形式）があり、取り違えてはいけない。欠場艇の表示は実例が無い
- 単勝オッズ×100 と K の単勝払戻は 22 レース中 21 で一致。残り 1 件はそのレースに F（返還で払戻が再計算される。ページ注記「レース開始後の返還欠場等によるオッズの変動は反映されません」）。オッズの最小は 1.0
- 直前情報ページ：本体の表の thead は「枠・写真・ボートレーサー・体重（調整重量）・展示タイム・チルト・プロペラ・部品交換・前走成績」。艇ごとに `<tbody class="is-fs12 ">` が 1 つ（6 個）。1 行目の td が順に 枠（`is-boatColorN`）・写真・氏名・体重・展示タイム（`6.76`）・チルト（`-0.5`〜`3.0`）・プロペラ（`&nbsp;`、変更時「新」）・部品交換（`<ul class="labelGroup1">` の `<span class="label4 is-type1">リング×１</span>` が 0〜4 個。全角数字や `シリンダ&nbsp;` を含む）
- スタート展示の表：`<span class="table1_boatImage1Number is-typeN">B</span>` がコース順に並ぶ（i 番目＝コース i、B＝艇番）
- 気象：`<p class="weather1_title">水面気象情報　16:03現在</p>`（1R のページ）／`水面気象情報　11R時点`（12R のページ）。**1R のページの気象は当日の最後の更新（締切より後）**。天候は `is-weather` の単位の `weather1_bodyUnitLabelTitle`（晴・曇り・雨）、風速 `<span class="weather1_bodyUnitLabelData">1m</span>`、波高 `5cm`、風向は画像のクラス `is-wind<W>`（1〜16、無風は 17）と会場の図の向き `is-direction<D>`（1〜16、場ごとに固定）
- 展示タイムはページと K の results.exhibition_time が 132 艇すべてで一致
- **ページの気象は同じレースの K の値ではなく、表示された時点のレースの K の値**：「NR時点」のページは同じ場・日の K の N レース、1R の「HH:MM現在」は同じ場・日の K の最終レースと、天候・風向（下の換算後）・風速・波高の 4 項目が 22 ページすべてで一致する。同じレースの K と 4 項目とも一致するのは 5/22（review-plan-1 で判明、本体が再確認）
- 保存ページの 44 件にはオッズの欠場表記・中止レース・存在しないレースの実例が無い。results の status=K（欠場）は 10 日で 15 艇あり、そのうちページのある日のレース：20231209 の 21 場 10R（1 号艇 K0）・19 場 8R（2 号艇 K0）、20261109 の 02 場 7R（3 号艇 K1）。どれもページは未保存
- pyarrow の timestamp に tz="UTC" を付けると、この Windows（tzdata なし）では読み戻し（to_pylist）が ArrowInvalid になる。"+09:00" のような固定オフセットは往復できる。単位 s は Parquet に無く、書いて読むと ms になる（ms・us は往復する）

## 受入基準

| # | 受入基準 | 担保するテスト（すべて新規、W 列は担当） |
|---|---|---|
| A1 | オッズページ → 6 艇の単勝オッズ。締切時オッズ（final）かどうかを返す。複勝の表を取り違えない | `tests/test_parse_pages.py::test_odds_synthetic_values`（W1） |
| A2 | 直前情報ページ → 艇ごとの展示タイム・展示進入・チルト・部品交換、レースの天候・風向・風速・波高・気象の時点 | `tests/test_parse_pages.py::test_beforeinfo_synthetic_values`、`::test_parts_changed_normalized`、`::test_wind_direction`（W1） |
| A3 | 欠場艇：オッズページの「欠場」は行を作らない。直前情報の空欄は null、スタート展示に居ない艇の展示進入は null。**表記は仮定（実例なし）**なので、欠場のある実ページの受け口テストを用意し（無ければ skip）、--check で results.status=K と突き合わせる（A13 (d)） | `tests/test_parse_pages.py::test_odds_absent_boat`、`::test_beforeinfo_absent_boat`（W1）、`tests/test_parse_pages_real.py::test_real_absent_boat_pages`（W1、受け口）、`tests/test_pageparse.py::test_absent_boat_has_no_odds_row`（W2） |
| A4 | 形が違うページを弾く：title 違い（メンテナンス画面）、レースの食い違い、表・見出しの欠け、6 艇そろわない、未知の値（オッズ 1.0 未満を含む）、締切時オッズでない → ParseError。日単位のエラーにして、その日は何も書かない（既存の出力は残す）、終了 1。ただし K で中止のレースのページは飛ばして数える（仮決め 19） | `tests/test_parse_pages.py::test_rejects_wrong_title`、`::test_rejects_wrong_race`、`::test_rejects_broken_shape`、`::test_rejects_unknown_value`、`::test_odds_not_final`（W1）、`tests/test_pageparse.py::test_bad_page_fails_day_and_keeps_existing`、`::test_canceled_race_bad_page_is_skipped`（W2） |
| A5 | odds_win（race_id, boat, snapshot, odds, fetched_at）を出す。snapshot は final、fetched_at はファイルの保存時刻（秒に切り捨て、型は timestamp[ms, tz=+09:00]） | `tests/test_pageparse.py::test_writes_odds_win`、`::test_fetched_at_is_file_mtime`（W2） |
| A6 | before_info（source=page）を出す。列は spec の 9 列＋weather_as_of | `tests/test_pageparse.py::test_before_info_page_rows`（W2） |
| A7 | before_info（source=k_proxy）：直前情報ページが無く K の results があるレースは、results.exhibition_time と races の気象から作る。K の欠場（status=K）は展示タイム null。展示進入・チルト・部品交換は null | `tests/test_pageparse.py::test_k_proxy_rows`、`::test_k_proxy_absent_boat`、`::test_page_wins_over_k_proxy`、`::test_page_only_when_k_not_parsed`（W2） |
| A8 | 欠場艇を判別できる：`absent_boats(odds_win)` が「odds_win に行のあるレースで行の無い艇」を返す（行の無いレースはオッズ自体が無いので含めない） | `tests/test_pageparse.py::test_absent_boats_helper`（W2） |
| A9 | 入力の走査：`<jcd>_<rno 2 桁>.html` だけを読む。旧名（`03_1.html`）や名前の合わない `.html` はその日のエラー。`.part` などは無視 | `tests/test_pageparse.py::test_scan_ignores_part_files`、`::test_legacy_name_is_error`（W2） |
| A10 | 指紋で飛ばす：ページの中身・K の parse 結果・`PAGEPARSE_VERSION` が変わらない日は飛ばす。変われば書き直す。`--force` で全部やり直す | `tests/test_pageparse.py::test_skip_when_up_to_date`、`::test_rerun_when_page_changes`、`::test_rerun_when_k_changes`、`::test_rerun_when_version_changes`、`::test_force_rewrites`（W2） |
| A11 | `boatev.parse.read_processed(data_dir, "odds_win" / "before_info")` で読める。書いた日を読んでも 0 件でも、返す表のスキーマは `pageparse.SCHEMAS[table]` と `equals` で一致する（両テーブル）。既存 4 テーブルの読み出しと `boatev parse` の挙動は変えない | `tests/test_pageparse.py::test_read_processed_page_tables`、`::test_read_processed_schema_roundtrip`（W2）、既存 `tests/test_parse.py` 全件 |
| A12 | `boatev pageparse [--from] [--to] [--force] [--config]` が動く（終了コード 0 / 1 / 2 / 130、表示） | `tests/test_cli.py`（`NAMES` と `IMPLEMENTED` に pageparse）、`tests/test_pageparse.py::test_run_pageparse_exit_codes`（W2） |
| A13 | 照合レポート `boatev pageparse --check [--from] [--to]`：(a) 単勝オッズ×100 と単勝払戻の一致数と、不一致の内訳（同着／返還あり／説明なし）(b) 展示タイムのページと K の一致数 (c1) 気象のページと「時点の合う K のレース」の一致数（風向の換算式の検証）(c2) 気象のページと同じレースの k_proxy の一致率・平均差（代用値のずれ、時点ルール 4）(d) 欠場：results.status=K の艇と `absent_boats` の突き合わせ | `tests/test_pagecheck.py::test_odds_vs_payout`、`::test_exhibition_match`、`::test_weather_aligned`、`::test_weather_same_race`、`::test_absent_vs_status_k`、`::test_check_cli`（W3） |
| A14 | 実サンプル（`tests/fixtures/real/pages/` の odds・beforeinfo 各 3 件）で値を照合し、実行PCで skip されずに通る。無ければ skip | `tests/test_parse_pages_real.py::test_real_odds`、`::test_real_beforeinfo`（W1） |
| A15 | 検証ゲート全通過。実データ（data/raw/pages の 44 ページと data/processed の 10 日分）で pageparse と --check を実行し、行数と照合の数字を記録 | 本体が実行して state.md・report.md に記録 |

## 仮決めした解釈（仕様から読めず決めた点と、外れた場合の影響）

1. **CLI は別サブコマンド `boatev pageparse`**。`boatev parse`（B・K）は変えない。理由：(a) ページ 1 枚の形違いで B・K の出力まで止めない（エラーの単位を分ける）(b) 指紋と終了コードを分けられる (c) 既存の parse のテストと挙動に触れない。k_proxy は parse の出力（results・races）を読むので、手順は `boatev parse` → `boatev pageparse`。順番を逆にしても、後で parse すると K の指紋が変わって pageparse がその日をやり直す。外れた場合（1 コマンドにまとめたい）は cli で parse の後に pageparse を呼ぶだけで足せる
2. **snapshot は final だけ**：`tab4_time` が「締切時オッズ」のページを final とする。それ以外（締切前の取得）は ParseError（その日のエラー）。T-5 の記録はフェーズ 11（today）で扱う。パーサーは final かどうかを返すだけにして、today からも使える形にする
3. **fetched_at はページファイルの mtime**（`os.stat().st_mtime`、秒に切り捨て）。型は `timestamp[ms, tz=+09:00]`（日本時間の固定オフセット。tz="UTC" はこの Windows で読み戻せない。単位 s は Parquet を往復すると ms に変わるので最初から ms にし、値の側で秒に切り捨てる）。ファイルを別 PC にコピーして mtime が変わると値も変わる（指紋には入れないので、中身が同じなら書き直さない）。確定オッズなので下流で fetched_at は使わない見込み。外れた場合（取得時刻を正確に残したい）は pagefetch が保存時刻を記録する形に変える
4. **欠場の表示は「欠場」と仮定**：オッズの欄が `^\d+\.\d$` で 1.0 以上なら値（1.0 未満・`0.0` は ParseError。下流の 1/o を壊さないため）、`欠場` なら行を作らない（欠場艇として返す）、それ以外は ParseError。直前情報の展示タイム・チルトの欄は数値か空欄（`&nbsp;`・空文字）だけを受け、空欄は null、それ以外は ParseError。保存ページに欠場の実例が無いので、長期取得で別の表記が出たらその日がエラーになる → 実ファイルを見て対応を足し、`PAGEPARSE_VERSION` を上げる（s03 の ADR 0007 と同じ方針）。**欠場艇の欄に数値が残る場合**（ページ注記「レース開始後の返還欠場等によるオッズの変動は反映されません」、F で返還された艇の 9.2 が残る実例あり）は行が作られ、`absent_boats` では判別できない。これはテストでは検出できないので、--check (d) が results.status=K なのに odds_win に行がある艇を数えて出す。欠場のある 3 レース（前提の節）の odds・beforeinfo の取得は要判断に積む（取得はこのタスクの範囲外）。フェーズ 6・10 には「欠場の確実な判別は results.status=K、odds_win の行の有無は補助」と申し送る
5. **before_info はレースごとに 1 つの出典**：直前情報ページがあるレースは page、無くて K の results があるレースは k_proxy。両方そろうレースでも k_proxy の行は作らない（キー race_id, boat が一意。比較は --check がその場で k_proxy を計算して行う）
6. **k_proxy の値**：exhibition_time は results.exhibition_time（欠場 K0/K1 は null のまま）。weather・wind_dir・wind_speed・wave は同じ race_id の races の値（K 由来。races に行が無ければ null）。exhibition_course・tilt・parts_changed・weather_as_of は null（時点ルール 2・3：本番の進入は使わない、展示進入・チルト・部品交換は K に無い）。results に行の無いレース（中止・K が無い）は作らない
7. **weather_as_of 列を足す**（spec に無い列）：ページの「水面気象情報」の後ろの文言を NFKC して保存（`16:03現在`、`11R時点`）。過去ページの気象は「N レースのページ＝K の N−1 レースの値、1R＝K の最終レースの値（締切より後）」なので、使うかどうか・k_proxy（同じレースの K＝そのレースの時点の値）との関係はフェーズ 6 で決める（申し送り）。k_proxy は null
8. **風向の換算**：W=17 は「無風」。W・D が 1〜16 なら、方位 =((W−D)×22.5°+180°) mod 360 を 8 方位（北・北東・東・南東・南・南西・西・北西、K と同じ表記）にする。(W−D) が奇数（8 方位に乗らない）や範囲外は ParseError。根拠：観測した (W, D) はすべて W−D が偶数で、ページの気象を「時点の合う K のレース」（前提の節：「NR時点」は K の N レース、1R の「現在」は K の最終レース）と比べると、無風を含め 22 ページすべてで風向が一致する（天候・風速・波高も 22/22）。同じレースの K と比べると一致は 4 割前後に下がるが、これは 1 レース分の時点差で、式の誤りではない。外れた場合：--check (c1)（時点の合う K との一致数）が下がるので、長期取得後に (c1) を見て、ずれていれば式を直して `PAGEPARSE_VERSION` を上げる（申し送り）。(c2)（同じレース）の一致率は式の判定に使わない
9. **parts_changed は文字列**：部品交換のラベルを `html.unescape` → NFKC → 前後の空白除去したものを `,` でつなぐ（例 `ピストン×2,リング×1`、`シリンダ`）。交換なしは空文字 `""`（不明の null と区別）、k_proxy は null。プロペラの「新」・体重・調整重量・展示の ST・気温・水温は spec に無いので出さない（HTML は残るので、要れば足して版を上げる）
10. **エラーの単位は日**：その日のページを全部パースし、1 枚でも ParseError（または UTF-8 として読めない）なら、その日の全エラー（ファイルのパスと理由）を表示して何も書かない（既存の出力は残す）。次の日へ進み、終了 1。ページ単位で飛ばして書くと、次回は指紋が一致して黙って飛ばされ、欠けが見えなくなるため
11. **日付の集合と出力**：`data/raw/pages/{odds,beforeinfo}/` 直下の 8 桁の日付ディレクトリと、`data/processed/results/<YYYYMMDD>.parquet` の日付の和集合（`--from`/`--to` で絞る）。各日について odds_win と before_info の 2 ファイルを必ず書く（ページが無い日の odds_win は 0 行）。欠場の判定は「そのレースに odds_win の行が 1 つ以上あり、その艇の行が無い」（A8 の `absent_boats`）。レースに行が 1 つも無いのは「オッズが無い」で、欠場ではない
12. **指紋**：Parquet のメタデータに `boatev.pages_sha256`（その日の全ページの `<kind>/<ファイル名>:<中身の sha256>` を並べたものの sha256）、`boatev.kproxy_src`（`data/processed/results/<日>.parquet` のメタデータにある parse の K の sha256 と PARSE_VERSION。results が無ければ `none`。races とメタデータが食い違えばその日のエラー「parse をやり直す」）、`boatev.pageparse_version`。2 ファイルとも一致すれば飛ばす
13. **ファイル名**：日付ディレクトリ直下の `^\d{2}_\d{2}\.html$` だけを読む（jcd・rno はファイル名から。rno は 1〜12）。それ以外の `*.html`（旧名 `03_1.html` など）はその日のエラー（「旧名。boatev odds / beforeinfo を一度実行すると改名される」）。`.part` など `.html` で終わらないものは無視
14. **値の正規化**：抜き出した文字列ごとに `html.unescape` → NFKC → strip。ページ全体は UTF-8（strict）で復号し、失敗は ParseError
15. **展示進入**：スタート展示で i 番目に並ぶ艇の exhibition_course = i。艇番は 1〜6・重複なし・6 個以下（欠場で減る想定）でなければ ParseError。並ばない艇は null
16. **--check の終了コード**：レポートなので、表を読めれば 0（不一致があっても 0）、読めなければ 1、設定エラーは 2
17. **ロックは取らない**：pageparse は読むだけのページと、parse が置き換えで書く results・races を読み、自分の 2 テーブルを一時ファイル→置換で書く。odds / beforeinfo / parse と同時に走っても壊れたファイルはできない（途中の状態を読んだ日は次回、指紋の違いでやり直す）
18. **型**：race_id は 12 文字の文字列、boat・exhibition_course・wind_speed（m）・wave（cm）は int32、odds・exhibition_time・tilt は float64、snapshot・parts_changed・weather・wind_dir・source・weather_as_of は文字列、fetched_at は timestamp[ms, tz=+09:00]。スキーマは `pageparse.SCHEMAS`（`parse.SCHEMAS` とは別の辞書。parse.SCHEMAS に足すと parse の書き出しと既存テスト（`tests/test_parse.py` が SCHEMAS を全件回す）が変わる）
19. **K で中止のレースのページ**：races.canceled=True（parse の出力）のレースのページが ParseError のときは、その日のエラーにせず「中止レースのページを飛ばした（パス・理由）」と表示して数え、そのレースの行は作らない（中止レースはオッズも直前情報も下流で使わない）。中止レースのページの形は実例が無く、長期取得で中止のある日（10 日中 2 日）が丸ごと止まるのを避ける。パースできたなら通常どおり行を作る。parse 前で races が無い日は通常のエラー
20. **(c1) の「時点の合う K」**：weather_as_of が `NR時点` なら同じ場・日の races の N レース、`…現在` なら同じ場・日で気象が null でない最大の rno のレース。見つからなければ比べない（件数に出す）

## 制約

- CLAUDE.md：Python 3.14、venv の python を直接、パスは pathlib、テストはネットワークに出ない、公式データはリポジトリに入れない（合成フィクスチャは構造だけを写した最小の HTML で、氏名・値は架空。実ページの本文を貼らない）、実サンプルは `tests/fixtures/real/`（無ければ skip）、pickle を使わない、オッズは勝率モデルの特徴量に入れない（このフェーズは表を作るだけ）
- 依存を足さない（標準ライブラリの `html.parser` / `html` / `re` / `unicodedata`）。pyarrow は既存
- s03 の流儀：出力は `data/processed/<table>/<YYYYMMDD>.parquet`、`.` 始まりの一時ファイル→置換、指紋で飛ばす、読み出しは `boatev.parse.read_processed`、未知の形はその日のエラー（ADR 0006・0007）。parse.py の書き出し・指紋の比較は、pageparse から使えるように引数でテーブルの組を渡せる形にして共有する（コピーしない）。parse.py の既存の振る舞い・出力は変えない
- `textnorm.ParseError` を使う。`pages.page_path` の命名（`<jcd>_<rno 2 桁>.html`）に合わせる
- 検証コマンドは state.md の「検証コマンドと前提」。basetemp はエージェントごとに分ける

## work-item

### W1 ページのパーサー（`boatev/parse_pages.py`、テストと合成フィクスチャ）— risk: mid

- 変更：新規 `boatev/parse_pages.py`
  - `parse_odds_page(html: str, date, jcd: str, rno: int) -> OddsPage`（race_id、final: bool、odds: dict[boat, float]（欠場艇を含まない）、absent: tuple[int, ...]）
  - `parse_beforeinfo_page(html: str, date, jcd, rno) -> BeforeInfoPage`（race_id、艇ごと（boat, exhibition_time, exhibition_course, tilt, parts_changed）、weather, wind_dir, wind_speed, wave, weather_as_of）
  - `wind_direction(w: int, d: int) -> str`（仮決め 8）
  - 検査：title（NFKC 後に「オッズ(単勝・複勝)」「直前情報」で始まる）、`racelist?` のリンクがちょうど 1 種類で (rno, jcd, hd) が引数と一致、単勝の表（見出し「単勝オッズ」の直後の表）に boat 1〜6 が 1 行ずつ、直前情報の thead の列見出しの並び（仮決め・前提の通り）、tbody 6 個で枠 1〜6、スタート展示の艇番（仮決め 15）、気象ブロックの各値（空欄は null、未知は ParseError）。bytes の復号は呼び出し側（W2）でも、ここに `decode_page(raw: bytes) -> str`（UTF-8 strict、失敗は ParseError）を置いてもよい
- 合成フィクスチャ：`tests/fixtures/pages/odds.html`・`beforeinfo.html`（実ページの構造（クラス名・表の入れ子・rowspan・単勝の後に複勝の表・部品交換の全角と `&nbsp;`・スタート展示の並びが 1..6 でない順）を写した最小の HTML。氏名・値は架空）。欠場・形違いの変種はテスト内で文字列置換して作る
- 実サンプルのテスト：`tests/test_parse_pages_real.py`（`tests/fixtures/real/pages/{odds,beforeinfo}/<日>/<jcd>_<rno>.html`。無ければ skip）。期待値はテストに書く：odds 20261208/03_01 = {1: 1.9, 2: 6.0, 3: 4.5, 4: 4.5, 5: 7.0, 6: 15.6}、20261208/03_12 = {1: 1.2, 2: 5.2, 3: 7.9, 4: 7.5, 5: 18.7, 6: 25.0}、20231209/01_01 = {1: 1.5, 2: 9.2, 3: 9.2, 4: 9.2, 5: 3.9, 6: 9.2}、いずれも final。beforeinfo 20261208/03_01 = 展示 6.76, 6.65, 6.69, 6.64, 6.71, 6.69、チルト全艇 0.5、部品交換は 2 号艇だけ `リング×1`、展示進入 1..6、晴・西（W=8, D=4）・1m・5cm・`16:04現在`。20261208/03_12 = 展示 6.78, 6.75, 6.89, 6.81, 6.74, 6.85、チルト 1.5, 1.0, 1.5, 1.0, 0.5, 1.0、部品交換なし（全艇 `""`）、展示進入 1..6、晴・南西（W=6, D=4）・1m・5cm・`11R時点`。20231209/01_01 = 展示 6.67, 6.80, 6.78, 6.75, 6.75, 6.83、チルト -0.5, -0.5, 0.0, -0.5, 0.0, -0.5、部品交換なし、展示進入 1..6、晴・西（W=2, D=14）・2m・1cm・`20:45現在`（値は偵察スクリプトで抜いたもの。実サンプルは data/raw/pages の同名ファイルと同一）
- 欠場のある実ページの受け口：`test_real_absent_boat_pages`。`tests/fixtures/real/pages/{odds,beforeinfo}/` に 20231209/21_10（1 号艇）・20231209/19_08（2 号艇）・20261109/02_07（3 号艇）があればパースし、オッズではその艇が `absent` に入って `odds` に無いこと、直前情報はパースできることを確かめる（ファイルごとに無ければ skip。いまは全件 skip。取得は要判断）。spec の注記どおりにならない（数値が残る）ときはこのテストが落ちて分かる
- 満たす受入基準：A1〜A4（パーサー部分）、A14
- 壊しうる既存挙動：なし（新規モジュール）

### W2 pageparse の組み立て・k_proxy・書き出し・CLI（`boatev/pageparse.py`、`boatev/parse.py`、`boatev/cli.py`）— risk: high（3 モジュールにまたがる・既存 parse.py の書き出しの共有化）

- 変更：
  - 新規 `boatev/pageparse.py`：`SCHEMAS`（odds_win・before_info）、`PAGEPARSE_VERSION = "1"`、`list_page_dates(data_dir)`、`k_proxy_rows(results_rows, races_by_id)`（W3 も使う）、`absent_boats(odds_win: pa.Table) -> dict[str, list[int]]`、`run_pageparse(cfg, start, end, *, force) -> int`（表示と終了コードは parse に合わせる：日ごとに「書き出し odds_win N（ページ a）before_info M（page p / k_proxy k）」／「飛ばし」／「エラー」、最後に件数と経過、Ctrl-C で 130）
  - `boatev/parse.py`：`read_processed` が odds_win・before_info も読む（循環 import を作らない：関数内の遅延 import か、スキーマを別モジュールに置く）。書き出し（`_write_day`）と指紋の比較（`_up_to_date`）をテーブルの組を引数で受ける形にして pageparse と共有。parse の既存の挙動・出力・テストは変えない
  - `boatev/cli.py`：`COMMANDS` に `pageparse`（「保存済みのオッズ・直前情報ページをパースして Parquet に保存する」）、引数 `--from` `--to` `--force` `--config`（W3 で `--check` を足す）。設定エラーは 2。`boatev parse` の引数・挙動は変えない
  - 中止レースのページ（仮決め 19）：パースに失敗したページのレースが、その日の races で canceled=True なら飛ばして数える
- 満たす受入基準：A3（odds_win に行が無い）、A4（日単位のエラーと中止レースの例外）、A5〜A12
- テスト：新規 `tests/test_pageparse.py`（tmp の data_dir に W1 の合成フィクスチャを `<jcd>_<rno>.html` で置き、results・races は parse の SCHEMAS で小さな Parquet を直接書く。`PAGEPARSE_VERSION` の変更は monkeypatch）、`tests/test_cli.py` の `NAMES` と `IMPLEMENTED` に pageparse を足す
- 壊しうる既存挙動：parse の書き出し・指紋の比較・read_processed（既存の tests/test_parse.py・test_parse_real.py が全件通ること）、cli の他コマンド

### W3 照合レポート（`boatev/pagecheck.py`、`boatev/cli.py`）— risk: mid

- 変更：新規 `boatev/pagecheck.py`：`check_pages(data_dir, start, end) -> PageCheck`（数値を持つ dataclass）と表示関数。`read_processed` で odds_win・before_info・results・races・payouts を読み、race_id の日付で絞る
  - (a) odds_win（final）のあるレースごとに単勝の払戻行と突き合わせる：全行で payout_yen == round(odds×100) なら一致。不一致は「同着」（単勝の払戻が 2 行以上）→「返還あり」（results にそのレースの status F/L/K がある）→「説明なし」の順に分類。払戻行が無いレースは「払戻なし」。説明なしは最大 10 件の例を出す
  - (b) before_info（source=page）の展示タイムと results.exhibition_time：両方 non-null の艇数・一致数（差 < 1e-9）・不一致の例。片方だけ null の数
  - (c1) page の行があるレースごとに、ページの気象（天候・風向・風速・波高）を「時点の合う K のレース」（仮決め 20）の races の値と比べ、4 項目それぞれの一致数と 4 項目とも一致したレース数を出す（風向の換算式の検証。不一致は最大 10 件の例）。相手が見つからないレース数も出す
  - (c2) 同じレースの `k_proxy_rows` の気象と比べる（代用値のずれ、時点ルール 4）。weather_as_of の末尾で「現在」「時点」「その他」に分け、各群で weather・wind_dir の一致率、wind_speed・wave の一致率と平均絶対差（両方 non-null のものだけ、件数も出す）
  - (d) 欠場：odds_win に行のあるレースで、results.status=K の艇と `absent_boats` を突き合わせ、「K で odds_win にも行が無い」「K なのに odds_win に行がある」（仮決め 4 の数値が残る場合）「K でないのに odds_win に行が無い」の艇数と例を出す
- `boatev/cli.py`：`pageparse --check`（書き出しはしない。`--from`/`--to` を使う。終了コードは仮決め 16）
- テスト：新規 `tests/test_pagecheck.py`（小さな Parquet を直接書いて数値を照合、CLI の終了コードと表示）
- 満たす受入基準：A13
- 壊しうる既存挙動：pageparse の書き出し（--check は書かない）

### 実データでの確認（本体が実行。ネットワークなし）

`boatev pageparse --config config.yaml` を data/raw/pages の 5 日分（2023-12-09、2025-12-09、2026-11-09、2026-12-07・08）と data/processed の 10 日分に実行し、2 回目が全日飛ばしになること、行数（odds_win = 22 レース × 6、before_info の page = 132 行、k_proxy = 残りの results の行数）、`--check` の (a)・(b)・(c1)・(c2)・(d) の数字を state.md と report.md に記録する。偵察での期待値：(a) 22 レース中 21 一致・1 返還あり、(b) 132/132 一致、(c1) 4 項目とも 22/22、(c2) 4 項目とも一致は 5/22、(d) odds_win のあるレースに status=K の艇は無い（0 件）

## スキーマ変更

新しいテーブル odds_win・before_info（新しいディレクトリ `data/processed/odds_win/`・`before_info/`）を足すだけ。既存の 4 テーブルの列・ファイルは変えない（PARSE_VERSION は上げない）。マイグレーションは無し。ロールバックは 2 ディレクトリを消せば元に戻る（どちらも data/raw から作り直せる）。

## やらないこと

- フェーズ 6（features）以降、weather_as_of をどう使うかの決定、T-5 のオッズ（today）
- 新規の取得（LZH・ページとも）、長期取得、学習期間の確定、テスト期間でのバックテスト、自動投票
- `boatev parse` への統合、parse の出力や PARSE_VERSION の変更、races.grade の出典
- 依存の追加、取得時刻の記録の仕組み（pagefetch の変更）、旧名ファイルの自動改名（odds / beforeinfo の役目）
- プロペラ・体重・調整重量・展示 ST・気温・水温の列

## 改訂履歴

- rev 2（review-plan-1：BLOCKER 0 / MAJOR 3 に対応）
  - MAJOR 1（fetched_at の型が Parquet を往復しない）：型を `timestamp[ms, tz=+09:00]`、値は秒に切り捨て（仮決め 3・18、A5）。A11 に「書いた日も 0 件もスキーマが `equals` で一致」と `test_read_processed_schema_roundtrip` を追加。本体が pyarrow で s → ms を再現して確認
  - MAJOR 2（欠場の判別が自作の仮定だけで検証される）：仮決め 4 に「数値が残る場合」の扱いと申し送りを追加。W1 に欠場のある実ページの受け口テスト（いまは skip）、W3 に (d) results.status=K と `absent_boats` の突き合わせを追加。3 レースの取得を要判断に積む
  - MAJOR 3（同一レース比較では風向の式を判定できない）：前提に「ページの気象は時点の合う K のレースと 22/22 一致」を追加（本体が再確認：4 項目とも 22/22、同じレースとは 5/22）。仮決め 8 の根拠と外れた場合を書き直し、W3 の (c) を (c1) 時点の合う K との比較（式の検証）と (c2) 同じレースの k_proxy との比較（代用値のずれ）に分けた（仮決め 20）
  - その他（確認できなかったことへの対応）：オッズ 1.0 未満を ParseError（仮決め 4）、K で中止のレースのページは飛ばして数える（仮決め 19、`test_canceled_race_bad_page_is_skipped`）、`pageparse.SCHEMAS` を parse.SCHEMAS と別の辞書と明記（仮決め 18）、`--force`・版の変更のテスト名を追加（A10）、test_cli の `NAMES` を明記（A12）、前提の「10 場日」を 11 場日に訂正
