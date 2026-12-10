# review-code-W2-1（code-reviewer / fable / effort high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A5 入力のデータ行は read_processed(start=日, end=日, columns=…) 経由でだけ読む。pq.read_table の直接呼び出しが無くなる | features.py:453-467（_read_rows）。呼び出し 5 か所（526・527・583〜585）と列の定数は無変更。残る pq. は read_schema の 2 か所（444・560、仮決め 1） | test_inputs_read_via_read_processed | 充足 |
| A6 エラーの挙動を変えない | features.py:463-466（0 行のときだけ is_file() → FileNotFoundError）。_KDays.read（528）と run_features（671）の except は無変更 | 新設 test_input_vanishes_before_read_is_day_error・test_window_day_vanishes_before_read_stops・test_read_rows_zero_rows_vs_missing。既存 test_unreadable_window_day_stops[bytes/columns/one_side]・test_missing_column_is_day_error・test_missing_races_is_day_error は無変更で通過 | 充足 |
| A7 L1〜L9 と既存テスト、意図を弱めない | test_features_leak.py は無変更。test_features.py の差分は追加 125 行だけ | L6、test_no_history_read_when_nothing_to_do、test_partial_rerun_matches_full_force | 充足 |
| 仮決め 1 | _meta_text・_check_kproxy・_list_table_dates・_inputs_sha・_plan_day は無変更 | 既存の飛ばし・指紋のテスト群 | 充足 |
| 仮決め 5 | features.py:462-467 が plan の文言どおり | test_read_rows_zero_rows_vs_missing | 充足 |
| 仮決め 6 | FEATURES_VERSION は "1" のまま | test_skip_when_up_to_date ほか | 充足 |
| やらないこと・範囲 | W2 差分は features.py（docstring と _read_rows）と test_features.py だけ | — | 充足 |

## 指摘

なし。

確かめたこと:
- ゲート：567 passed / 4 skipped、ruff 2 本クリア
- 一時コピーで _read_rows を 6 通りに壊し、どれも赤（旧実装に戻す／0 行の FileNotFoundError を外す／columns を渡さない／start・end を渡さず全期間を読む／無いファイルの検出を entries だけにする／before_info だけ pq.ParquetFile で直接読む）
- 読み出し結果の同値：data/processed の実データ 10 日 × 5 通りの 50 件で旧経路と新 _read_rows の行が一致（読むだけ）
- 仮決め 5 に残る隙間：os.replace 約 12,900 回に対し is_file() 約 39 万回で False は 0 回（置き換え中の open は PermissionError → OSError として上がる）
- 速度：両端指定の read_processed は 1 回約 95 µs（ファイルの無い日）

## 確認できなかったこと
- A8（実データのバイト一致）：実データでの features 実行は禁止なので再現していない（本体の報告を受け取っただけ）
- 別プロセスの parse と features の同時書き読みの競合：同一プロセスのスレッドと 20KB のダミーで計測しただけ
- races・before_info（D の入力）と窓の日の races が読む直前に消える場合：テストは entries と results の 2 通り。_read_rows は表によらず同じ分岐を通ることをコードで確認
- W3 の記録（A9）：評価対象外

## 本体の対応（2026-12-10）
- 指摘なし。確認できなかったことは全体差分の評価（review-code-all-1）で記録も含めて見てもらう
