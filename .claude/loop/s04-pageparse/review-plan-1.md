# review-plan-1（plan-reviewer fable、plan rev 1）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 3

plan の「前提」節は 44 ページと data/processed の 10 日分で確かめ、下記 3 点と「10 場日」（実際は 11 場日）を除いて事実どおり。pytest は走らせていない。

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| A1 | W1 | test_odds_synthetic_values | OK |
| A2 | W1 | test_beforeinfo_synthetic_values ほか 2 本 | OK（A14 の期待値は実ファイルと全件一致） |
| A3 | W1・W2 | test_odds_absent_boat ほか 2 本 | 部分的（指摘 2） |
| A4 | W1・W2 | test_rejects_*、test_odds_not_final、test_bad_page_fails_day_and_keeps_existing | OK |
| A5 | W2 | test_writes_odds_win、test_fetched_at_is_file_mtime | 不可（指摘 1） |
| A6 | W2 | test_before_info_page_rows | OK |
| A7 | W2 | test_k_proxy_rows ほか 3 本 | OK |
| A8 | W2 | test_absent_boats_helper | 部分的（指摘 2） |
| A9 | W2 | test_scan_ignores_part_files、test_legacy_name_is_error | OK |
| A10 | W2 | test_skip_when_up_to_date ほか 2 本 | OK（--force と版の変更のテスト名が無い） |
| A11 | W2 | test_read_processed_page_tables、既存 test_parse.py | 不可（指摘 1） |
| A12 | W2 | test_cli.py、test_run_pageparse_exit_codes | OK（NAMES にも pageparse が要る。test_command_list が list(COMMANDS) == NAMES） |
| A13 | W3 | test_pagecheck.py 4 本 | 部分的（指摘 3） |
| A14 | W1 | test_real_odds、test_real_beforeinfo | OK（実サンプル 6 件は data/raw/pages の同名ファイルとバイト一致） |
| A15 | 本体 | 手動の記録 | OK |

## 指摘

### [MAJOR] fetched_at の型 timestamp[s, tz=+09:00] は Parquet を往復せず、読み戻すと ms になる
- 該当：仮決め 3・18、A5、A11
- 理由：宣言スキーマと読み戻した表のスキーマが食い違う。read_processed はファイルがあれば ms、0 件なら empty_table() の s を返す。既存 4 テーブルの契約（tests/test_parse.py:123・:164 の t.schema.equals(SCHEMAS[table])）を満たせない。書いた後に直すと版上げで全日やり直し
- 示し方：pyarrow 26.0.1 で timestamp("s", tz="+09:00") を write_table → read_table すると timestamp[ms, tz=+09:00]。equals は False、宣言スキーマの空表との concat_tables は ArrowInvalid。ms と us は往復した
- 選択肢：型を timestamp[ms, tz=+09:00]（または us）にし秒の切り捨ては値の側で。A11 のテストに「書いた日も 0 件も schema.equals」を両テーブル分明記

### [MAJOR] 欠場艇の判別（A3・A8）が自作の仮定だけで検証され、黙って外れる経路を検出できない
- 該当：仮決め 4・11、A3、A8、W3 (a)。spec 実装順序 7「欠場艇を判別できる」、データ仕様の注記
- 理由：テストは仮定した表記「欠場」を合成フィクスチャに書いて読むだけの循環。欠場艇の欄に数値が残る場合は行が作られ、absent_boats は空を返し、どのテストも --check も気づかない
- 示し方：オッズページの注記（data/raw/pages/odds/20231209/01_01.html:630）「レース開始後の返還欠場等によるオッズの変動は反映されません」。同じページで F で返還された 2 号艇のオッズ 9.2 が残っている。results の status=K は 10 日で 15 艇あるが該当レースのページは 0 枚
- 選択肢：--check に results.status=K と absent_boats の突き合わせ。欠場のある実ページの受け口（20231209/21_10、19_08、20261109/02_07。無ければ skip）。3 レースの取得を要判断に。report に「A3 は仮定の表記での確認」。数値が残る場合の扱いをフェーズ 6・10 へ申し送り

### [MAJOR] --check (c) の同一レース比較では風向の式（仮決め 8）の正否を判定できない
- 該当：仮決め 8、A13 (c)、W3 (c)、test_wind_direction
- 理由：ページの気象は同じレースの K ではなく、表示された時点のレースの K の値。式が正しくても同一レース比較は 4 割前後。「低ければ式を直す」は正しい式を壊す手戻りを招く
- 示し方：12R（11R時点）ページ vs 同じ場・日の K 11R：4 項目とも 11/11、風向 11/11。vs 同じレース：4/11。1R（現在）ページ vs K の 12R：11/11。vs 同じレース：1/11（風向 4/11）。式は時点の合う相手となら無風を含め 22/22
- 選択肢：(c) に「NR時点なら K の N レース」との比較を足して式の検証はそちらで。同一レースは「代用値のずれ」として別に。仮決め 8 の根拠を書き直す。申し送りに「ページ N の気象は K の N−1、1R の現在は最終レース」

## 確認できなかったこと
- 欠場艇のページ表記（オッズ・直前情報とも）— 実例なし。K0 と K1 の違いも未確認（parse_k.py:70-71 はどちらも K）
- 中止レース・存在しないレースのページの形 — 保存例なし。title が合って保存されると仮決め 10 によりその日全体がエラー、長期取得で頻発しうる
- 票数 0 の艇のオッズ表示 — 実例なし。`^\d+\.\d$` は 0.0 を通す
- スタート展示の並びが 1..6 以外のページ — 22 ページすべて 1..6
- 2R〜11R のページの気象の時点、プロペラ「新」、W−D が奇数になる場 — 保存は 1R と 12R だけ。5 場の 19 件はすべて偶数
- parse.py の共有化の形 — _up_to_date・_write_day はモジュールの SCHEMAS を直接回す（parse.py:206・:281）、tests/test_parse.py:151・:161 が SCHEMAS を全件回す。parse.SCHEMAS に足すと既存テストに当たるので別の辞書が要る

確認スクリプト：C:/Users/81901/AppData/Local/Temp/boatev-rev-s04-plan/（q1〜q5.py）

## 本体の確認（2026-12-09）
- 指摘 1：pyarrow で timestamp[s, +09:00] を書いて読むと timestamp[ms, +09:00] になることを再現（scratch q5.py）
- 指摘 3：ページの気象と「時点の合う K」（NR時点 → K の N、現在 → K の最終レース）が 4 項目とも 22/22 一致、同じレースとは 5/22 を再現（scratch q5.py）
