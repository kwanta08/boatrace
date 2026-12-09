# review-code-W3-1（code-reviewer、opus/high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W3 の差分にマージを止める問題は無い。受入基準 A6〜A13 はどれも実装箇所と中身のあるテストが対応している。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A6 払戻金の照合（実ファイル側） | parse.py `_combine`、`_check_unique` | test_parse_real.py `test_real_k_payouts_match_summary`（実 K 4 日分、要約表の各組が詳細にあり金額も一致）、`test_real_spot_values`、`test_real_1209_special_cases` | 満たす |
| A7 入力の形と走査対象 | parse.py `list_dates` 126-151、`_acquire`（`extracted_txt` / `lzh_path`） | `test_scan_ignores_junk`、`test_scan_includes_lzh_only_days`、`test_scan_empty_data_dir` | 満たす |
| A8 race_id | parse_b / parse_k、`_check_unique` | `test_race_id_format`、`test_parse_from_lzh_only` | 満たす |
| A9 Parquet・上書き・残骸 | `_dest`、`_write_day` 274-293、`read_processed` 334-350 | `test_writes_parquet_tables`、`test_reparse_overwrites`、`test_read_processed_ignores_leftovers`、`test_keyboard_interrupt_while_writing_leaves_nothing`、`test_skip_when_unchanged` / `test_reparse_when_*` / `test_force` | 満たす |
| A10 解凍 | `_acquire` 159-194 | `test_extracts_when_txt_missing`、`test_extracts_when_txt_unreadable`、`test_unreadable_txt_without_lzh_is_error`（前回の出力がバイト単位で残る）、`test_lzh_only_day_without_sevenzip_is_error`、`test_extract_oserror_is_error`、`test_extract_error_is_error`、`test_extract_lock_busy_is_error`、`test_lock_not_needed_when_txt_present`、`test_no_txt_no_lzh_kind_is_absent` | 満たす |
| A11 実ファイル 8 本 | test_parse_real.py（`_need` で skip、`sevenzip_exe`） | 8 テスト。skip されずに通った | 満たす |
| A12 `boatev parse` | cli.py `_add_parse_args`、`_run_parse`、`main` | test_cli.py の parse 関連 8 本、`test_run_parse_exit_codes`（0 / 1 / 130） | 満たす |
| A13 依存の固定 | pyproject.toml `pyarrow`、requirements.txt `pyarrow==26.0.1` | `test_pins_match_installed`（緑） | 満たす |

## 指摘
なし。

## 評価役が自分で確かめたこと
- ゲート：専用 basetemp で lint 2 本と 378 passed / 1 skipped（skip は test_precheck.py:530 だけ）
- 実データ：data/raw の TXT 20 本を tmp の data_dir に写して run_parse を 2 回（1 回目 10 日書き出し・終了 0、2 回目 10 日飛ばし・終了 0）。races の数が B と K のレース数に一致、entries = 6 × races、results = 6 × 中止でないレース（中止 12/02 が 12、12/06 が 1）、canceled が null の行 0。data/processed には書いていない
- 想定外の例外：合成 B/K に行の削除・複製・書き換えの変異を 8000 回入れて parse_b / parse_k を通し、run_parse が捕まえる例外（_DayError / OSError / ArrowException）以外は出なかった
- `tests/fixtures/real/` は .gitignore（git check-ignore で確認）。コミット対象の新しいフィクスチャは合成の 2 本だけ。`COMMANDS["parse"]` の説明は不変。parse を呼ぶのは cli.py だけ
- 実装者の仮決め：close_time の time32[ms] は妥当（Parquet の TIME は秒単位を持てない）。種別の文字とディレクトリが違うファイルを捨てるのも仮決め 13 の意図に沿う

## 確認できなかったこと
- B がある日に K だけにあるレースを races に足す挙動（parse.py 242-259）：B と K が両方あって K にだけ余分なレースがある組み合わせのテストは無い。実データ 10 日分にも無い（K にあって B に無いレースは全日 0 件）。起きればその日は entries が races の 6 倍にならず、そのレースの close_time と event_name は null
- 大文字小文字を区別する FS で大文字名の `.LZH` しか無い日：list_dates は大文字小文字を区別せずに日付を拾い、_acquire は小文字名の lzh_path しか見ないので、TXT が消えてその LZH だけが残ると、その種別を「無い」と扱い results / payouts を 0 行で上書きしうる。download は常に小文字名で保存し、Windows と既定の APFS では起きない（parse.py 141-149・166-180、lzh.py 78-80・202-211）
- 別プロセスとのロックの衝突は同一プロセス内の fetch_lock で模している（OS ロックは fetch.py の既存テストに頼る）

## 本体の判断
- 2 点目は既知の妥協として state.md・report.md に記録する（download が小文字名でしか保存しない、対象 OS で起きない、data/raw から再実行で戻せる）
- 1 点目は発見として申し送り（features でレースの集合を B 基準にするか K 基準にするか）
