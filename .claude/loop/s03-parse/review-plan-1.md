# review-plan-1（plan-reviewer、opus/high）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 5

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| ROADMAP 4-① Shift_JIS・全角を正規化し、B → races/entries、K → races（気象）/results/payouts を Parquet に出す | W1・W2・W3 | test_parse_b::test_fullwidth_header_and_digits / test_synthetic_b_values、test_parse_k::test_synthetic_k_values / test_synthetic_payouts、test_parse::test_writes_parquet_tables | 対応あり。ただし grade 列は実データ 10 日分で全部 null になる（指摘 3） |
| ROADMAP 4-② 連結列を桁数指定の正規表現で切り出す | W1 | test_parse_b::test_concatenated_columns | 対応あり。実データ 10 日分の B 全行（7,992 行）が plan の桁幅で切れることを確かめた |
| ROADMAP 4-③ 合成フィクスチャで照合（払戻、欠場・失格・F/L）。実ファイルがあれば照合、無ければ skip | W2・W3 | test_parse_k::test_status_codes / test_dead_heat / test_canceled_race / test_synthetic_payouts、test_parse_real.py | 対応あり。合成 K に実データにある形が 2 つ入っていない（指摘 5） |
| spec 実装順序 6：サンプルの LZH で 4 テーブルが正しく出る。払戻金を元ファイルと数件照合 | W3 | test_parse_real::test_real_k_payouts_match_summary / test_real_spot_values | 対応あり。plan の照合値は実ファイルの値と一致した |
| brief：入力は `[BK]YYMMDD.TXT` だけ、`extracted_txt` で引く、残骸・precheck・.locks・pages は対象外 | W3 | test_parse::test_scan_ignores_junk | 対応あり。ただし LZH だけがある日を取りこぼす（指摘 1） |
| spec データ仕様：race_id | W1・W3 | test_parse::test_race_id_format | 対応あり |
| spec データ仕様：Parquet、data/processed/、同じ日は上書き | W3 | test_parse::test_writes_parquet_tables / test_reparse_overwrites / test_reparse_when_source_changes | 対応あり。まとめ読みの前提に穴（指摘 4） |
| spec システム構成：`boatev parse`（LZH を解凍・パース） | W3 | test_cli.py、test_parse::test_run_parse_exit_codes | 部分的。parse は解凍しない方針だが仕様からの逸脱として記録されていない（指摘 2） |
| brief：Parquet の依存を `==` で固定 | W3 | test_scaffold::test_pins_match_installed | 対応あり |

## 指摘

### [MAJOR] 日付の列挙が TXT の名前だけなので、LZH はあるのに TXT が無い日を黙って飛ばす
- 該当: 仮決め 12 と 11、`test_lzh_without_txt_is_error`
- 理由: B・K とも LZH だけで TXT が無い日は列挙されず、終了 0 のまま出力が欠ける。extract_lzh は 7z 失敗時に何も置かない、s02 で読めない TXT が 8 件出た、LZH を手で持っていく場合、で実際に起きる
- 取りうる選択肢: 日付を `[bk]\d{6}\.lzh` と TXT の和集合から集め、「B・K とも LZH しか無い」ケースをテストに入れる

### [MAJOR] 「parse は LZH を解凍しない」が仕様の文と食い違うのに、仮決めにも要判断にも載っていない
- 該当: plan の「やらないこと」、cli.py の `COMMANDS["parse"]`（「LZH を解凍・パースして…」）
- 理由: spec「システム構成」は parse を「LZHを解凍・パースしてParquetに保存」と定める
- 取りうる選択肢: (a) 仮決め＋要判断＋help の文言を直す (b) parse が TXT の無い日に extract_lzh を呼ぶ（7z 不在の流儀とテストが要る）

### [MAJOR] grade の推定ルールが、実データに存在しない形に頼っている
- 該当: 仮決め 5、`test_grade_tokens`、state.md の偵察メモ
- 理由: data/raw の 20 ファイルで SG/G1/GI 等のトークンは 0 件。開催名のべ 123 場はどれもトークンを含まない。grade は実データで全部 null になる
- 取りうる選択肢: (a) 事実を要判断に書き、推定はやめて grade は常に null（event_name は残す） (b) 推定規則を利用者に決めてもらう

### [MAJOR] 出力ディレクトリに残った `.part` のせいで、`read_table("data/processed/races")` がまとめ読みできなくなる
- 該当: 仮決め 1・14、制約（`pages.save_atomic` を使う）
- 理由: save_atomic の一時ファイル名は `<dest>.<rand>.part`。強制終了で残ると、pyarrow のディレクトリ読み（`.`・`_` 始まりだけ無視）が Parquet として開いて失敗する
- 示し方: `races/20261208.parquet` と `races/20261209.parquet.abcd1234.part` を並べて `pq.read_table(races_dir)` → ArrowInvalid（Parquet magic bytes not found）
- 取りうる選択肢: (a) 一時ファイル名を `.` で始める書き出し関数 (b) 読み出しは `*.parquet` の glob に限る関数を parse.py に置く。どちらも `.part` を置いた状態で読み戻すテストを足す

### [MAJOR] 合成 K に、実データにある形が 2 つ入っておらず、自動テストで確かめられない
- 該当: W2 の合成 K の構成
- 理由: (1) 場全体の中止（K261202 の 11 場：要約表が 1R〜12R すべて `中　止`、詳細ブロック 0 で `11KEND`）(2) 要約表の継続行（K231209 の 17 場 5R：`               5-3-4    1940    3-4-5     190`、R 番号なし、2連単・2連複は空白）。どちらも仮決め 11 の ParseError 判定にかかわるのに自動テストで固定されていない。要約表との突き合わせも k261208 だけ
- 取りうる選択肢: 合成 K に両方を足し、要約表との突き合わせを k231209 にも広げる

## 確認できなかったこと
- Mac（開発PC）向けに pyarrow 26.0.1 の cp314 wheel があるか（ネットワークに出ない条件のため未確認）
- 10 日分以外の期間の形（特払・不成立・返還、6 艇そろわない B、K1 の行の形）
- NFKC が氏名の異体字を変えないか（固定幅の切り出しには影響しないことは確認）

## 本体の確認（2026-12-09）
- 指摘 5 の 2 つの形は実ファイルで確認した（K261202 11KBGN〜11KEND、K231209 17KBGN の要約表）。偵察で K261202 の 132 と B の 144 の差を見落としていた
- 指摘 4 の再現スクリプト（C:/Users/81901/AppData/Local/Temp/boatev-review-scripts/pqchk.py）の内容を確認した
- 実サンプル b261202.lzh・k261202.lzh も tests/fixtures/real/lzh/ にコピーした（git 管理外）
