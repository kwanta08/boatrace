---
task: s03-parse
status: approved
revision: 3（review-plan-1 の MAJOR 5 件、review-plan-2 の MAJOR 1 件に対応。末尾「改訂履歴」）
spec: docs/spec.md（データソースの注記、データ仕様、システム構成、実装順序 6）
roadmap: .claude/loop/ROADMAP.md フェーズ 4 parse
---

# plan: s03-parse — `boatev parse`（番組表 B・競走成績 K → Parquet）

## 目的

data/raw の B/K（LZH と解凍済み TXT）を読み、races / entries / results / payouts を Parquet で `data/processed/` に出す。TXT が無い・読めない日は LZH を 7-Zip で解凍してから読む（spec「システム構成」：parse は「LZHを解凍・パースしてParquetに保存」）。ネットワークには出ない。

## 受入基準（ROADMAP フェーズ 4 と brief から）

| # | 受入基準 | 担保するテスト（すべて新規） |
|---|---|---|
| A1 | Shift_JIS（cp932）を復号し、全角数字・全角スペースを NFKC で正規化してからパースする | `tests/test_parse_b.py::test_fullwidth_header_and_digits`、`tests/test_parse_k.py::test_fullwidth_payout_labels` |
| A2 | B → races（date, jcd, venue, rno, race_name, grade, distance, close_time）と entries（race_id, boat, racer_id, name, age, branch, weight, class, nat_win, nat_2r, loc_win, loc_2r, motor_no, motor_2r, boat_no, boat_2r） | `tests/test_parse_b.py::test_synthetic_b_values`（全列を値で照合。grade は null、仮決め 5） |
| A3 | K → races の気象（weather, wind_dir, wind_speed, wave）、results（course, exhibition_time, st, finish, status, race_time）、payouts（bet_type, combo, payout_yen, popularity） | `tests/test_parse_k.py::test_synthetic_k_values`、`::test_synthetic_payouts` |
| A4 | 連結列（`31.98147` 型）を桁数指定の正規表現で切り出す。2 率が `100.00` で前の欄と隙間なく連結する場合も正しい | `tests/test_parse_b.py::test_concatenated_columns`（級別の後は固定幅：全国勝率 5・全国2率 6・当地勝率 5・当地2率 6・モーターNO 3・モーター2率 6・ボートNO 3・ボート2率 6 文字。` 37 31.98147`、`  5100.00 12`、`123100.00123` 等の境界値） |
| A5 | 欠場（K0/K1）・失格（S0/S1/S2）・F・L（L0 時間あり／L1 時間なし）・同着・中止（1 レース／場全体）の扱い | `tests/test_parse_k.py::test_status_codes`、`::test_dead_heat`、`::test_canceled_race`、`::test_canceled_whole_venue` |
| A6 | 払戻金を元ファイルと照合（合成で全券種、実ファイルで要約表と詳細の突き合わせ＋数件の値） | `tests/test_parse_k.py::test_synthetic_payouts`、`::test_summary_continuation_row`、`tests/test_parse_real.py::test_real_k_payouts_match_summary`（実 K 4 日分すべて）、`::test_real_spot_values` |
| A7 | 入力は `[BK]YYMMDD.TXT`（と同じ日の `[bk]YYMMDD.lzh`）の形だけ。TXT の場所は `lzh.extracted_txt(data_dir, kind, date)` で引く。`.extract-*`・`.part`・`data/raw/precheck/`・`data/raw/.locks/`・`data/raw/pages/` は対象外 | `tests/test_parse.py::test_scan_ignores_junk`、`::test_scan_includes_lzh_only_days` |
| A8 | race_id = 日付 8 桁＋場コード 2 桁＋レース番号 2 桁 | `tests/test_parse.py::test_race_id_format`、実データ確認 |
| A9 | Parquet で `data/processed/` に出す。同じ日を再パースしたら上書きする。出力ディレクトリに書きかけの残骸があってもまとめ読みできる | `tests/test_parse.py::test_writes_parquet_tables`、`::test_reparse_overwrites`、`::test_read_processed_ignores_leftovers` |
| A10 | TXT が無い・読めない日は LZH を 7-Zip で解凍してから読む（7z のパスは config） | `tests/test_parse.py::test_extracts_when_txt_missing`、`::test_extracts_when_txt_unreadable`、`::test_unreadable_txt_without_lzh_is_error`、`::test_lzh_only_day_without_sevenzip_is_error`、`::test_extract_lock_busy_is_error`、`::test_no_txt_no_lzh_kind_is_absent` |
| A11 | 実ファイル（`tests/fixtures/real/lzh/` の b231209・b261208・k261208、追加した k231209・b261202・k261202・b261206・k261206）での照合テストが実行PCで skip されずに通る。ファイルが無ければ skip | `tests/test_parse_real.py`（7z は既存の `sevenzip_exe` フィクスチャ） |
| A12 | `boatev parse` コマンドが動く（終了コード、表示） | `tests/test_cli.py`（`IMPLEMENTED` に parse を追加）、`tests/test_parse.py::test_run_parse_exit_codes` |
| A13 | Parquet 用の依存を pyproject.toml と requirements.txt に `==` 固定で追加（requirements-dev.txt は `-r requirements.txt` で継承） | 既存 `tests/test_scaffold.py::test_pins_match_installed`（現在赤）が緑になる |
| A14 | 検証ゲート全通過、実データ（data/raw の 10 日分）で parse を実行し行数・キー・払戻の数件照合 | ゲートのコマンド、実データ確認は本体が実行して state.md に記録 |

## 仮決めした解釈（仕様から読めず決めた点と、外れた場合の影響）

1. **出力の置き方**: `data/processed/<table>/<YYYYMMDD>.parquet`（テーブルごとのディレクトリに 1 日 1 ファイル）。日単位の上書きが「同じ日を再取得したら上書き」に素直に対応する。読み出しは `boatev.parse.read_processed(data_dir, table) -> pyarrow.Table`（`*.parquet` だけを名前順に読んで連結。書きかけの一時ファイルは拾わない）を下流の正とする。書き出しの一時ファイルは `.` で始まる名前（`.<dest名>.<乱数>.tmp`）にして、pyarrow のディレクトリ読み（`.`・`_` 始まりを無視）でも拾われないようにする。外れた場合（1 テーブル 1 ファイルが欲しい等）は読み出し側の変更で済む
2. **飛ばす条件**: 4 ファイルすべてが存在し、各ファイルの Parquet メタデータに入れた指紋（B と K の TXT の sha256、無ければ `none`、と `PARSE_VERSION`）が今の入力と一致する日は飛ばす。`--force` で全部やり直す。パーサーの出力を変えたら `PARSE_VERSION` を上げる。TXT の mtime は 7z が LZH 内の時刻を付けるので比較に使わない
3. **文字コード**: `bytes.decode("cp932", errors="replace")` のあと全文を NFKC。cp932 は Shift_JIS の上位集合（実データに齊・邉などがある）
4. **venue**: jcd → 場名の固定表（24 場、`boatev/parse_b.py` の `VENUES`）。表に無い jcd は ParseError
5. **grade は常に null**: B にも K にもグレードの明示列が無く、data/raw の 10 日分（のべ 123 場）の開催名にも SG/G1 などの文字は 1 件も無い（review-plan-1 指摘 3）。推定はしない。開催名の全文（`*** 番組表 ***` の次の非空行）を `event_name` 列に残す。→ 要判断「grade の出典」に積む（候補：開催名からの推定規則を利用者が決める／公式サイトのページから取る）。外れた場合：出典が決まったら parse に足して `PARSE_VERSION` を上げ、全期間を再実行（ローカル処理なので取得のやり直しは無い）
6. **列の型と単位**: race_id は 12 文字の文字列。date は date32、close_time は time32[s]（締切予定時刻）、distance は m の整数、wind_speed は m の整数、wave は cm の整数、weight は kg の整数、racer_id・motor_no・boat_no は整数、勝率・2 率は float64、payout_yen は int64、popularity は整数（単勝・複勝は null）
7. **spec 以外に足す列**（「主な列」の追加。どれも元ファイルにある値）: races.event_name、races.entry_fixed（進入固定なら True）、races.canceled（K の要約表で中止なら True、詳細ブロックがあれば False、K が無い・K にその場が無ければ null）、results.racer_id、results.status_code（`F`・`L0`・`K1`・`S2` のような元の記号）
8. **results の値**: finish は `01`〜`06` なら 1〜6、それ以外は null（同着は同じ着順を 2 艇に入れる）。status は記号の 1 文字目（F/L/K/S）、通常の着順なら null。st は F なら負（`F0.02` → -0.02）、L で時間があれば正（`L1.14` → 1.14）、`L .`・`K .` は null。race_time は秒（`1.49.6` → 109.6）、`.  .` は null。course・exhibition_time は欠場（K0/K1）で null
9. **payouts**: bet_type は `win`（単勝）・`place`（複勝）・`exacta`（2連単）・`quinella`（2連複）・`wide`（拡連複）・`trifecta`（3連単）・`trio`（3連複）。combo は元ファイルの表記（`1-4-3`、単勝・複勝は `1`）。券種名の無い継続行は直前の券種。複勝は 1 行に複数組。同着の複数行はそのまま複数行。キー (race_id, bet_type, combo) が重複したら ParseError
10. **K の要約表（`[払戻金]`）**: R 番号のある行でレースの一覧を作る（`中 止` ならそのレースは中止）。R 番号の無い継続行（同着で 3連単・3連複が 2 組ある等、2連単・2連複の欄は空白のことがある）は直前のレースに属し、レースの一覧には足さない。要約表に載ったレースは「詳細ブロックがある」か「中止」のどちらかでなければ ParseError。場の全レースが中止で詳細ブロックが 0 個の場ブロック（K261202 の 11 場）は正常（その場の races は canceled=True、results・payouts は 0 行）
11. **races の組み立て**: B のレースを基本に、K の気象・canceled を (jcd, rno) で付ける。B が無く K だけある日は K の見出しから races を作る（race_name・distance・entry_fixed は K の値、close_time・event_name は null。詳細ブロックが無い中止レースは要約表の R 番号から作り、race_name・distance も null）。K が無い日は気象・canceled が null で、results・payouts は 0 行のファイルを書く。B が無い日の entries も 0 行のファイル
12. **エラーの単位は日**: 未知の形（6 艇そろわない、着の記号が未知、払戻行の形が違う、要約表に載ったレースに詳細ブロックも中止表示も無い、など）は ParseError（ファイル名と行番号つき）。その日は 1 ファイルも書かず（既存の出力は残す）、エラーとして数えて次の日へ進む。推測で埋めない
13. **日付の列挙と解凍**: `data/raw/{B,K}/<6 桁>/` 直下で `^[BK]\d{6}\.TXT$` と `^[BK]\d{6}\.LZH$`（どちらも大文字小文字不問）に合うファイル名の和集合から日付を集める（月ディレクトリと日付が食い違うファイルは捨てる。YY は 20YY）。`--from`/`--to` で絞れる。各日・各種別（B/K）について：
    - TXT（`lzh.extracted_txt`）があって読めればそれを使う
    - TXT が無い、または読めない（OSError）で、LZH（`lzh.lzh_path`）があれば `lzh.extract_lzh(cfg.sevenzip, lzh, lzh.parent)` で解凍してから読む（download の「TXT が無い・読めない日は解凍だけやり直す」と同じ規則）。7z が見つからない・解凍に失敗した（`LzhError` のほか、既存 TXT を置き換えられない等の `OSError` も）らその日はエラー（終了 1、「7-Zip が見つからない（config の tools.sevenzip）」等を表示）。7z の確認は解凍が要るときだけ行う（TXT がそろっていれば 7z の無い PC でも parse できる）
    - TXT はあるが読めない（OSError）で、LZH が無ければ、その日はエラー（何も書かない・既存の出力は残す・終了 1。「TXT が読めない。昇格した端末で作ったファイルの可能性」等を表示）。「無いもの」として扱わない（扱うと指紋が変わり、既存の results / payouts を 0 行で上書きしてしまう）
    - TXT も LZH も無ければ、その種別はその日に無いものとして扱う（11 の B だけ／K だけの日）
    - 解凍するときは `fetch.fetch_lock(data_dir, "lzh")` を取ってから解凍し、解凍が済んだら放す（download の解凍と重なって古い TXT で置き直す順序を防ぐ）。取れなければ（download 実行中）その日はエラー（「download の実行中。終わってから再実行」）
14. **氏名**: NFKC 後に空白をすべて除く（`上原 崚` → `上原崚`）。branch も同様
15. **並列とロック**: parse は 1 プロセスで日付順に直列。ファイルは一時ファイル→置換で書くので、途中で止めても壊れたファイルは残らない（4 ファイルのうち一部だけ新しい日は指紋が合わず次回やり直す）。download との同時実行は止めない（TXT は 1 回で読み切る。同じ LZH を同時に解凍しても、どちらも作業ディレクトリ→置換で中身は同じ）

## 制約

- CLAUDE.md：Python 3.14、venv の python を直接、パスは pathlib、依存は pyproject.toml に名前・requirements.txt に `==` 固定、テストはネットワークに出ない、公式データはリポジトリに入れない（合成フィクスチャは架空の氏名・登番・値で作り、実ファイルの行を写さない）、実データのサンプルは `tests/fixtures/real/`（無ければ skip）、pickle を使わない、7z のパスは config から
- 既存の `lzh.extracted_txt`・`lzh.lzh_path`・`lzh.extract_lzh`・`lzh.find_sevenzip`・`lzh.SevenZipNotFound`/`ExtractError`、`fetch.fetch_lock`・`fetch.FetchBusy` を使う。`schedule.py` の B 走査（pagefetch が使う）は変えない。`pages.save_atomic` は一時ファイル名が `.part` で終わり `.` で始まらないので、Parquet には使わず parse.py に `.` 始まりの一時ファイルで書く関数を置く
- 既存 CLI の流儀に合わせる：遅延 import、未知の引数は error、終了コード 0 / 1 / 2 / 130、日本語の表示。`COMMANDS["parse"]` の説明（「LZH を解凍・パースして Parquet に保存する」）は挙動と合っているので変えない
- s02 の Gotcha：作業ディレクトリを `tempfile.mkdtemp` / `TemporaryDirectory` で作らない（Windows の保護 DACL）。ファイルの `mkstemp` は可。解凍は既存の `extract_lzh`（素の mkdir の作業ディレクトリ）を通す
- 依存は pyarrow==26.0.1（偵察中に venv へ導入済み。wheel のみ、numpy 不要）

## work-item

### W1 B パーサー（`boatev/parse_b.py`、`boatev/textnorm.py`）
- 変更対象: 新規 `boatev/textnorm.py`（`decode_official(raw: bytes) -> str`：cp932 復号＋NFKC、`ParseError(message, line_no)`）、新規 `boatev/parse_b.py`（`VENUES`、`parse_b(text, date) -> BResult`：races の行と entries の行の dict のリスト）、新規 `tests/fixtures/parse/` の合成 B（cp932・CRLF、2 場。全角数字・全角スペースのレース見出し 1R〜9R と半角 10R〜12R の両方、進入固定、空白入りレース名、全角スペース入り氏名、2 率 `100.00` の連結、当地成績なしの `0.00`）、新規 `tests/test_parse_b.py`
- 満たす基準: A1・A2・A4・A5（B 側：6 艇そろわないレースは ParseError）・A8（race_id の組み立て）
- 担保するテスト: 上記 A1・A2・A4 のテスト＋`test_parse_b.py::test_missing_boat_raises`、`::test_unknown_venue_raises`、`::test_event_name_and_null_grade`、`::test_agrees_with_schedule`（合成 B で `schedule.races_from_b_text` と同じレース集合）
- 壊しうる既存挙動: なし（新規モジュールのみ）

### W2 K パーサー（`boatev/parse_k.py`）
- 変更対象: 新規 `boatev/parse_k.py`（`parse_k(text, date) -> KResult`：races の気象・canceled（と K だけの日のための race_name・distance・entry_fixed）、results、payouts）、`tests/fixtures/parse/` の合成 K（W1 の合成 B と同じ日。F・L0・L1・K0・K1・S0・S1・S2・同着（3 着 2 艇、払戻の継続行、要約表の継続行で 2連単・2連複が空白）・1 レースの中止（要約表に `中　止`、詳細なし）・場全体の中止（要約表が全 R `中　止`、詳細ブロック 0 個の場ブロック）・無風 0m・進入固定・全券種）、新規 `tests/test_parse_k.py`
- 満たす基準: A1・A3・A5・A6（合成側）
- 担保するテスト: 上記＋`test_parse_k.py::test_unknown_finish_code_raises`、`::test_malformed_payout_raises`、`::test_summary_race_without_detail_raises`、`::test_duplicate_payout_key_raises`
- 壊しうる既存挙動: なし

### W3 組み立て・Parquet・走査・解凍・CLI・依存（`boatev/parse.py`、`boatev/cli.py`）
- 変更対象: `boatev/parse.py`（スタブを置き換え：`SCHEMAS`、`PARSE_VERSION`、日付の列挙、TXT の確保（必要なら解凍）、B/K の結合、指紋、`.` 始まりの一時ファイルでの日ごとの書き出し、`read_processed(data_dir, table)`、`run_parse(cfg, start, end, *, force) -> int`）、`boatev/cli.py`（`parse` に `--from`/`--to`（任意）・`--force`・`--config`、`_run_parse`。docstring の「実装済み」一覧に parse を足す）、`pyproject.toml`（dependencies に `pyarrow`）、`requirements.txt`（`pyarrow==26.0.1`）、`tests/test_cli.py`（`IMPLEMENTED` に parse）、新規 `tests/test_parse.py`、新規 `tests/test_parse_real.py`
- 満たす基準: A6（実ファイル側）・A7〜A13
- 担保するテスト:
  - `test_parse.py::test_writes_parquet_tables`（合成 B/K を tmp の data_dir に置き、4 テーブルを `read_processed` で読み戻して行数・型・キーの一意性）
  - `::test_race_id_format`（全テーブルの race_id が `^\d{12}$` で、date・jcd・rno と一致）
  - `::test_scan_ignores_junk`（`.extract-xxxx/` 内の TXT、`B261208.TXT.abc.part`・`.b261208.lzh.xxx.part`、`data/raw/precheck/*.json`、`.locks/`、`pages/`、月ディレクトリと食い違う TXT・LZH を拾わない）、`::test_scan_includes_lzh_only_days`（B・K とも LZH だけの日も列挙される）
  - `::test_extracts_when_txt_missing`・`::test_extracts_when_txt_unreadable`（`extract_lzh` をモックして呼ばれ方と、解凍後の TXT が読まれることを確かめる）、`::test_unreadable_txt_without_lzh_is_error`（K の TXT の読み込みが PermissionError・LZH なし・前回の出力あり → その日はエラー・前回の出力がそのまま残る・終了 1）、`::test_lzh_only_day_without_sevenzip_is_error`（その日はエラー・何も書かない・終了 1、TXT のある他の日は書かれる）、`::test_extract_oserror_is_error`（`extract_lzh` が PermissionError を投げてもその日だけのエラー）、`::test_extract_lock_busy_is_error`（別プロセス相当で lzh ロックを握った状態で解凍が要る日 → その日はエラー、TXT のそろった日は書かれる）、`::test_no_txt_no_lzh_kind_is_absent`
  - `::test_read_processed_ignores_leftovers`（`.20261208.parquet.xxx.tmp` と `20261209.parquet.abcd.part` を置いても `read_processed` が正しく読め、`pyarrow.parquet.read_table(dir)` も `.` 始まりの一時ファイルでは失敗しない）
  - `::test_skip_when_unchanged`・`::test_reparse_when_source_changes`・`::test_reparse_when_version_changes`・`::test_force`・`::test_reparse_overwrites`（K を後から置くと results が 0 行 → 実データになる）
  - `::test_b_only_day`・`::test_k_only_day`（中止レースを含む）
  - `::test_error_day_writes_nothing_and_continues`（壊れた日の既存出力が残り、他の日は書かれ、終了 1）
  - `::test_run_parse_exit_codes`（0 / 1 / Ctrl-C で 130）、`test_cli.py`（`--from` > `--to` で 2、設定エラーで 2、未知の引数で error）
  - 実ファイルでの 7z 解凍の通し（`sevenzip_exe` があるとき）：`test_parse_real.py::test_parse_from_lzh_only`（tmp の data_dir に実 LZH だけを置いて run_parse → TXT ができて 4 テーブルが出る）
  - `test_parse_real.py`（実ファイルがあるときだけ。7z で tmp に解凍）：
    - b261208＋k261208：races 132・entries 792・results 792、数件の値（福岡 1R の締切 10:47・距離 1800・1 号艇のモーター 37 / 31.98・ボート 147 / 22.76、気象 曇り・北西 3m・3cm、1 着 1 号艇・ST 0.20・タイム 109.6、単勝 1 = 100、3連単 1-4-3 = 940 人気 3、拡連複 3 行）
    - `test_real_k_payouts_match_summary`：k261208・k231209・k261202・k261206 の全レースで、要約表の 4 券種（継続行を含む）が詳細の払戻に含まれる
    - k231209：同着（17 場 5R の 3 着 2 艇・3連単 2 行・3連複 2 行）、F 2 艇（04 場 3R）、K0
    - b261206＋k261206：22 場 12R が canceled=True・results 0 行
    - b261202＋k261202：11 場の 12 レースすべて canceled=True・results 0 行、races 144
    - b231209 単独：entries 1008（14 場 × 12R × 6）
- 壊しうる既存挙動: `tests/test_cli.py::test_stub_exit_code` の parse（`IMPLEMENTED` に足して外す）。`test_scaffold.py::test_pins_match_installed` は今赤で、これで緑に戻る

### 実データでの確認（本体が実行。ネットワークなし）
- `boatev parse` を data/raw の 10 日分（2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08）に実行し、エラー 0・終了 0 を確かめる。2 回目は全日飛ばし
- 出力を `read_processed` で読んで：日ごとの races 数が B のレース数と一致、entries = 6 × races、results = 6 ×（中止でないレース）、race_id がすべて 12 桁で一意、payouts の数件を K のテキストと手で照合。結果を state.md と report.md に記録

## スキーマ変更
- 新規の出力（`data/processed/`）だけで、既存データの形は変えない。マイグレーション不要。やり直しは `data/processed/` を消して再実行（利用者の判断で。ループでは消さない）
- parse が data/raw に書くのは、TXT が無い・読めない日の解凍だけ（download と同じ置き場所・同じ関数）

## やらないこと
- フェーズ 5 以降（オッズ・直前情報ページのパース、before_info の k_proxy、features）
- LZH・ページの取得（ネットワークに出ない）
- 長期取得（ステップ 5）、学習期間の確定（ステップ 8）、バックテスト
- grade の推定（要判断）
- `schedule.py` の B 走査を新パーサーへ寄せる整理（挙動を変えないため。技術的負債として記録）
- 特払・不成立・返還の表記への対応（実データ 10 日分に無く、形が分からない。現れたら ParseError で止まるので、そのとき実ファイルを見て足す）

## 改訂履歴
- rev 2（review-plan-1 対応）
  - 指摘 1：日付は TXT と LZH の名前の和集合から集める（仮決め 13、`test_scan_includes_lzh_only_days`）
  - 指摘 2：選択肢 (b) を採る。parse は TXT が無い・読めない日に LZH を解凍する（spec「システム構成」の文どおり）。7z の不在・解凍失敗はその日だけのエラー（終了 1）。download の「7z 不在で終了 2」と違うのは、parse の主な仕事は TXT を読むことで、TXT がそろった日は 7z が無くても処理できるようにするため。A10 とテスト 4 本を追加
  - 指摘 3：選択肢 (a) を採る。grade は常に null、event_name を残し、要判断に積む。`test_grade_tokens` は `test_event_name_and_null_grade` に置き換え
  - 指摘 4：選択肢 (a)＋(b)。一時ファイルを `.` 始まりにし、`read_processed` は `*.parquet` だけ読む。`test_read_processed_ignores_leftovers` を追加
  - 指摘 5：合成 K に場全体の中止と要約表の継続行を足す（`test_canceled_whole_venue`、`test_summary_continuation_row`）。要約表との突き合わせを実 K 4 日分に広げ、実サンプル b261202・k261202 を tests/fixtures/real/lzh/ に追加（git 管理外）
- rev 3（review-plan-2 対応）
  - 指摘 1：選択肢 (a)。仮決め 13 に「TXT はあるが読めず LZH が無ければその日はエラー」を足し、`test_unreadable_txt_without_lzh_is_error` を W3 に戻した（既存の出力が残ることも確かめる）
  - 確認できなかったこと（download と同時の解凍）：parse が解凍するときだけ `fetch_lock(data_dir, "lzh")` を取る。取れなければその日はエラー。`test_extract_lock_busy_is_error` を追加
- R3 APPROVE。確認できなかったことの「extract_lzh の OSError」を仮決め 13 と `test_extract_oserror_is_error` に反映（download.py の `(LzhError, OSError)` と同じ扱い。挙動の追加ではなく明記）

## 実装時の変更（plan 承認後に決めたこと。いずれもコード評価で確認済み）
- close_time は time32[s] ではなく time32[ms]（Parquet の TIME 型は秒単位を持てず、[s] で書くと読み戻したときにスキーマが合わない。Python の値は datetime.time のまま）。W3
- B・K とも、ファイル全体と場ブロックの構造検査を足した（先頭が STARTB / STARTK、FINALB / FINALK が 1 回だけで末尾、各 NNxBGN が同じ jcd の NNxEND で閉じる、jcd の重複なし、レース 0 件の場なし、開始・終了行に余計な文字なし。STARTx と FINALx の間に場が 0 個なら空の結果）。W1 R1 の指摘を受けて W1・W2 に入れた
- K の要約表と詳細の整合を両向きにした（要約表の R 番号は 1〜12、詳細があるのに要約表に行が無いレースも ParseError）。W2 R1 の後
- K のブロック内の日付が引数の日付と違えば ParseError（W2 の実装者の追加。B 側は見ていない）
- `KResult.summary_payouts`（要約表の行）を足した。実ファイルのテストで詳細の払戻と突き合わせるため。W2
- 日付の列挙で、種別の文字とディレクトリが違うファイル（raw/B/ 内の K…TXT など）も捨てる。B がある日でも B に無い K のレースは K の値で races に足す（results の race_id が races に必ずあるように）。W3
- 一意性（races の race_id、entries・results の (race_id, boat)、payouts の (race_id, bet_type, combo)）は書き出し前に確かめ、崩れていればその日はエラー。W3
