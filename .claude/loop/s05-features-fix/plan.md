---
task: s05-features-fix
status: approved
revision: 1.1（review-plan-1 APPROVE。「確認できなかったこと」の競合の指摘に合わせて仮決め 5 と W2 の変更を直した）
spec: docs/spec.md「特徴量設計」、ROADMAP フェーズ 3 の「読み出しは `boatev.parse.read_processed` を正とする」
roadmap: .claude/loop/ROADMAP.md フェーズ 6 features（完了済み）の要判断 2 件
---

# plan: s05-features-fix — features の入力読み出しを `read_processed` 経由にする（出力は変えない）

## 目的

フェーズ 6（s05-features）完了時に積んだ要判断 2 件を、利用者の決定（2026-12-10）どおりに片付ける。

1. **直近 10 走の期間**：直近 1 年の窓の中の最後の 10 走で計算する（s05 の仮決め 5）を正式決定とする。**コードは変えない**。記録だけ直す
2. **読み出し方**：features の入力読み出しを、日ごとのファイルの直接読み（`pq.read_table(parse._dest(...))`）から `boatev.parse.read_processed` 経由に変える（s05 ブリーフの文言「読み出しは `boatev.parse.read_processed` を正とする」どおり）。**特徴量の定義・計算・出力スキーマ・出力のバイト列は変えない**

## 受入基準と担保するテスト

| # | 受入基準 | work-item | 担保するテスト・確認 |
|---|---|---|---|
| A1 | `read_processed` に後方互換な任意引数（キーワード専用 `start` / `end` / `columns`、既定 None）が増え、既定の呼び出しの挙動は変わらない | W1 | 既存の `tests/test_parse.py::test_read_processed_empty`・`test_read_processed_ignores_leftovers` と、parse・pageparse・features の既存テスト（`read_processed(cfg.data_dir, table)` を使うもの）を**変更せずに**通す |
| A2 | `start` / `end` で日付（ファイル名 `YYYYMMDD.parquet`）の範囲に絞れる（両端含む、片方だけも可、古い順） | W1 | `tests/test_parse.py` に新設：`test_read_processed_date_range`（3 日分＋一時ファイル `.xxx.tmp`・`.part`・日付でない名前の `extra.parquet`・日付として無効な `20261340.parquet` を置き、両端・start だけ・end だけ・start == end・ファイルの無い範囲を確かめる。両端指定の結果が「全部読んで日付列で絞った結果」と一致）、`test_read_processed_bad_range`（start > end は ValueError） |
| A3 | `columns` で読む列を絞れる。ファイルが無いときも同じ列の 0 行の表。スキーマに無い列名は ValueError。ファイルに列が欠けていれば pyarrow の ArrowException（ArrowInvalid）がそのまま上がる | W1 | `tests/test_parse.py` に新設：`test_read_processed_columns`（列の絞り込み・0 行の表の列・未知の列名の ValueError）、`test_read_processed_missing_column_in_file`（列を落としたファイル → `pa.ArrowException`） |
| A4 | 両端のある範囲はディレクトリを走査しない（日付からパスを組んで `is_file`）。features は 1 日に 5 回読むので、走査すると 7 年分で約 200 秒の上乗せになる（偵察の計測） | W1 | `tests/test_parse.py` に新設：`test_read_processed_bounded_does_not_scan`（`Path.glob`・`Path.iterdir`・`os.scandir` を例外を投げる関数に差し替えても、両端指定の読み出しが通る） |
| A5 | features の入力のデータ行（D の entries・races・before_info、窓の日の results・races）は `parse.read_processed(data_dir, table, start=日, end=日, columns=…)` 経由でだけ読む。features.py から `pq.read_table` の直接呼び出しが無くなる | W2 | `tests/test_features.py` に新設：`test_inputs_read_via_read_processed`（`parse.read_processed` を記録係で包み、`pq.read_table` も包んで「read_processed の外で呼ばれたら失敗」にして `run_features` を走らせる。記録に entries・races・before_info・results があり、各呼び出しが start == end、columns が既存の定数（`_RACES_DAY_COLUMNS`・`_RESULTS_HIST_COLUMNS`・`_RACES_HIST_COLUMNS`、entries・before_info は None）と一致） |
| A6 | エラーの挙動を変えない：読む直前にファイルが消えていればこれまでどおり OSError（D の入力なら日のエラー、窓の日なら打ち切り）。read_processed の「ファイルが無ければ 0 行」に落ちて 0 行の特徴量や空の履歴を作らない。列の欠けたファイルは今と同じ扱い | W2 | 既存の `test_unreadable_window_day_stops[bytes/columns/one_side]`・`test_missing_column_is_day_error`・`test_missing_races_is_day_error` を変更せずに通す。新設：`test_input_vanishes_before_read_is_day_error`（全日の判定（`_plan_day`）の後、書き出し前に R2 の entries を消す → R2 は日のエラー、R2 の出力なし、R3 は書く）、`test_window_day_vanishes_before_read_stops`（判定の後に窓の日 R1 の results を消す → R2 で打ち切り、0 行の履歴で書かない）、`test_read_rows_zero_rows_vs_missing`（rev 1.1：0 行のファイルは `[]`、ファイルが無ければ FileNotFoundError） |
| A7 | リーク防止テスト L1〜L9 と既存テストを含め全部通る。テストの意図を弱めない | W1・W2 | `tests/test_features_leak.py` 全体（とくに L6 `test_odds_and_payouts_are_not_read`：pq.read_table の記録は read_processed 経由でも働き、陽性対照の 4 テーブルが記録される）、`test_no_history_read_when_nothing_to_do`、`test_partial_rerun_matches_full_force`。既存テストは書き換えない予定。書き換えが要るときは理由を報告し、意図（何を落とせば赤くなるか）を保つ |
| A8 | 実データ 10 日分の features 出力が変更前とバイト単位で一致する | W3（本体） | 本体の手順（下の「実データの突き合わせ」）。結果を report.md に明記 |
| A9 | 決定の記録：直近 10 走（1 年の窓）と読み出し（read_processed 経由）の 2 件を ROADMAP（フェーズ 6 の行・申し送り・要判断）と s05-features の state.md・report.md に「2026-12-10 利用者決定」として反映。s05-features-fix の state.md の要判断に 2 件を載せない | W3（本体） | 記録の差分（git diff）。features.py の docstring（入力の読み出し経路）も W2 で直す |
| A10 | 検証ゲート全通過：ruff check・ruff format --check・pytest（回避策コマンド）。558 passed / 4 skipped を下回らない | 全体 | 本体の最終実行 |

## 前提（偵察で確かめた事実）

- `boatev/parse.py:348` `read_processed(data_dir, table)`：table は `parse.SCHEMAS`・`pageparse.SCHEMAS`・`features.SCHEMAS`（遅延 import）のどれか、それ以外は ValueError。`data/processed/<table>/` の `glob("*.parquet")` のうち `is_file()` で `.` 始まりでないものを名前順に `pq.read_table(p).replace_schema_metadata(None)` して `pa.concat_tables`。無ければ `schemas[table].empty_table()`。日付でない名前の `*.parquet` も読む
- `boatev/features.py:450` `_read_rows(data_dir, table, date, columns=None)` が features のデータ読み出しの唯一の入口（`pq.read_table(parse._dest(data_dir, table, date), columns=cols).to_pylist()`）。呼び出しは 5 つ：`_build_and_write`（features.py:571〜573）で D の entries（全列）・races（`_RACES_DAY_COLUMNS`）・before_info（全列）、`_KDays.read`（features.py:514〜515）で窓の日の results（`_RESULTS_HIST_COLUMNS`）・races（`_RACES_HIST_COLUMNS`）。odds_win・payouts は読まない
- メタデータの読みは別：`_meta_text`（features.py:434、`pq.read_schema`）、`_check_kproxy`（features.py:548、`pq.read_schema`）、`parse.tables_up_to_date`（parse.py:206、`pq.read_schema`）。日付の列挙は `_list_table_dates`（features.py:418、`iterdir`＋`_DAY_NAME = ^(\d{8})\.parquet$`）
- pyarrow 26.0.1：`pq.read_table(p, columns=[ファイルに無い列])` は `ArrowInvalid`（`ArrowException` の子、`ValueError` の子）。`test_unreadable_window_day_stops[columns]` はこれで打ち切りを確かめている
- 走査の計測（2,600 ファイルのディレクトリ、このPC）：`glob`＋全件 `is_file` 80 ms/回、`glob`＋名前で絞ってから `is_file` 16 ms/回、パスを組んで `is_file` 0.03 ms/回
- 変更前のコード（ca746b3）で実データ 10 日分を `--force` で作り直すと、退避した出力と sha256 が 10/10 一致する（書き出しは決定的）

## 仮決めした解釈

1. **「読み出し」はデータ行の読み出しを指す**。指紋・飛ばし判定・k_proxy の元の照合に使うファイルのメタデータの読み（`_meta_text`・`_check_kproxy`・`parse.tables_up_to_date`）と、対象日の列挙（`_list_table_dates`）は今のまま日ごとのファイルを見る。`read_processed` はメタデータを落とす設計で、parse・pageparse も同じ `tables_up_to_date` を共有しているため。外れた場合（メタデータも read_processed 経由を求められた場合）：read_processed にメタデータを返す口を足す別の変更になる。出力は変わらない
2. **日付の絞り込みはファイル名で行う**（`YYYYMMDD.parquet`、表の date 列ではない）。parse・pageparse・features はどれも 1 日 1 ファイルでファイル名＝日付。両端あり：`start`〜`end` の各日について `<dir>/<YYYYMMDD>.parquet` を組んで `is_file()` のものを古い順に読む（走査しない）。片方だけ：今の `glob("*.parquet")` の結果から、名前が `^(\d{8})\.parquet$` で日付として有効、かつ範囲内のものを `is_file()` の前に名前で絞る。どちらも、日付でない名前の `*.parquet`（`extra.parquet` など）と一時ファイルは読まない。両方 None なら今と同じ（日付でない名前の `*.parquet` も読む）
3. **start > end は ValueError**（`run_parse`・`run_features` と同じ）
4. **`columns` はスキーマに無い列名なら ValueError**（ファイルの有無によらず、呼び出し側の誤り）。ファイルに列が欠けているのは pyarrow の例外のまま（features の既存のエラー処理がこれを前提にしている）。0 行の表は `schemas[table].empty_table().select(columns)`
5. **features の `_read_rows` は残し、中身を read_processed 呼び出しにする**。read_processed はファイルが無いと 0 行の表を返すので、`_read_rows` は read_processed の結果が 0 行のときだけ `parse._dest(...).is_file()` を確かめ、無ければ `FileNotFoundError`（今の `pq.read_table` と同じ OSError の子）を投げる（rev 1.1、review-plan-1 の「確認できなかったこと」への対応。事前の `is_file()` は置かない：事前と read_processed 内の 2 回の確認の間に消えると 0 行に落ちるため）。残る隙間は「読む時点で無く、直後の確認までに同じ名前で作られた」場合だけ（`write_tables` は `os.replace` で置き換えるので通常は起きない）
6. **`FEATURES_VERSION` は上げない**。出力が変わらず、指紋の作り方も変えないので、上げると全日のやり直しが起きるだけになる
7. **直近 10 走は変えない**（利用者決定 1）。`racer_avg_finish_10`・`racer_avg_st_10` は 1 年の窓の中の最後の 10 走のまま

## 制約

- spec・CLAUDE.md：pathlib、ネットワークに出ない、新しい依存を入れない（pyarrow と標準ライブラリ）、pickle を使わない
- 長期取得の実行中：取得コマンドを実行しない。data/raw/ を読み書きしない。長期分の parse・pageparse・features をしない。テストは tmp_path の合成データだけ
- 既存の呼び出し元：`read_processed(data_dir, table)` の位置引数 2 つの呼び出し（tests/test_parse.py・test_pageparse.py・test_features.py、ROADMAP に記載の利用者向けの読み方）を壊さない。新しい引数はキーワード専用
- ADR：Vault に boatrace の ADR は無い。s05 の plan の仮決め 1〜14 は 12（読み出し）以外変えない

## work-item

### W1 `read_processed` に `start` / `end` / `columns`（`boatev/parse.py`・`tests/test_parse.py`）

- 変更：`read_processed(data_dir, table, *, start: dt.date | None = None, end: dt.date | None = None, columns: Iterable[str] | None = None) -> pa.Table`。仮決め 2〜4 のとおり。各ファイルは `pq.read_table(p, columns=…)`（columns が None なら今と同じ全列）→ `replace_schema_metadata(None)` → `pa.concat_tables`。docstring を更新
- 満たす受入基準：A1〜A4（A7 の一部）
- 担保するテスト：A1〜A4 の欄のテスト（新設 5 本）と既存の `test_read_processed_*`
- 壊しうる既存挙動：引数なしの呼び出し（table 名の検証、`.` 始まり・`.part` を読まない、0 行の表のスキーマ）。引数なしの分岐は今のコードのまま残す

### W2 features の入力を `read_processed` 経由に（`boatev/features.py`・`tests/test_features.py`）

- 変更：`_read_rows` を「`parse.read_processed(data_dir, table, start=date, end=date, columns=columns)` で読み、0 行なら `parse._dest(...).is_file()` を確かめて無ければ `FileNotFoundError`、それ以外は `.to_pylist()`」にする（仮決め 5）。呼び出し 5 か所・列の定数・メタデータの読み・指紋・飛ばし判定・計算部は変えない。モジュール docstring の読み出しの説明を直す（入力も read_processed 経由、メタデータと日付の列挙はファイルを直接見る）
- 満たす受入基準：A5・A6（A7 の残り）
- 担保するテスト：`test_inputs_read_via_read_processed`・`test_input_vanishes_before_read_is_day_error`・`test_window_day_vanishes_before_read_stops`（新設）、L1〜L9 と既存の features テスト全部（変更なしで通す）
- 壊しうる既存挙動：L6 の陽性対照（pq.read_table の記録に entries・races・before_info・results が載る）、`test_no_history_read_when_nothing_to_do`（やり直す日が無ければ pq.read_table を呼ばない）、列の欠けた表のエラー処理、出力のバイト列

### W3 実データの突き合わせと記録（本体）

- 実データの突き合わせ：変更前の出力は退避済み（`%TEMP%/boatev-scratch/s05fix/features-orig/` と sha256）。変更後に `boatev features --from 2023-12-09 --to 2026-12-08 --force` → 10 ファイルの sha256 を退避分と比べて 10/10 一致、終了 0。続けて force なし → 10 日飛ばし（指紋が変わっていない）。範囲は data/processed にある 10 日分だけ
- 記録：A9 のとおり ROADMAP・s05-features の state.md と report.md・この task の state.md と report.md

## スキーマ変更

なし（parse・pageparse・features の出力スキーマとメタデータは変えない。マイグレーション不要）。

## やらないこと

- 特徴量の定義・計算・出力スキーマの変更（直近 10 走を含む）、`FEATURES_VERSION` の引き上げ
- pageparse（`_read_rows`）・pagecheck（日の範囲の読み）の読み出し経路の変更（今回の決定は features が対象）
- メタデータの読み出しを read_processed に寄せること（仮決め 1）
- フェーズ 7 以降、学習、main へのマージ、他の要判断（grade 出典・1 点の上限額・Vault 転記先・git user 設定・pytest 残骸・欠場の表記）
- 長期分のデータでの実行、取得コマンド、data/raw/ へのアクセス
