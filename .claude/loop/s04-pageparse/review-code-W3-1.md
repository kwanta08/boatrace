# review-code-W3-1（code-reviewer opus、W3 照合レポート pageparse --check）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A13 (a) | pagecheck.py:166-203 _check_odds | test_odds_vs_payout、test_odds_unexplained_examples_capped_at_10、test_range_filters_by_race_date | 満たす（実データ 22 / 一致 21 / 返還あり 1） |
| A13 (b) | pagecheck.py:206-230 _check_exhibition | test_exhibition_match | 満たす（実データ 132/132） |
| A13 (c1) | pagecheck.py:242-292 _aligned_race・_check_aligned | test_weather_aligned、test_weather_aligned_current_ignores_other_venues_and_days | 満たす（実データ 4 項目とも 22/22） |
| A13 (c2) | pagecheck.py:295-330 _check_proxy | test_weather_same_race | 満たす（実データ 現在 1/11、時点 4/11、計 5/22） |
| A13 (d) | pagecheck.py:333-364 _check_absent | test_absent_vs_status_k | 満たす（実データ 0／0／0） |
| A13 CLI | cli.py の _add_pageparse_args・_run_pageparse、pagecheck.py:472-481 run_check | test_check_cli（run_pageparse を例外に差し替え、data_dir が変わらない）、test_check_cli_exit_codes | 満たす |

ゲート再実行：ruff 2 本クリア、453 passed / 4 skipped。実データで --check 終了 0。

## 指摘
なし

## 確認できなかったこと
- 長期データでのメモリと時間：pagecheck.py:140-144 の _load は read_processed で全日の表を読み、to_pylist() してから日付で絞る。--from/--to を指定しても読み込みは減らない。年 5 万レース × 10 年の見積もりで dict だけ 6 GB 前後。日付で読むファイルを絞れば避けられる
- 想定外の形の表：終了 1 になるのは OSError と ArrowException だけ。列がそろって欠けた表（snapshot の無い odds_win など）は KeyError のトレースバック。現状の書き出し経路からは生まれない
- 欠場のある実ページでの (d)：実データは 0／0／0。「数値が残る場合」の検出は合成テストだけ

## 本体の対応
- 1 点目（--from/--to で読むファイルを絞る）と 2 点目（列の欠けた表は終了 1）を同じ implementer に小修正として依頼。全体差分の評価で確認する
