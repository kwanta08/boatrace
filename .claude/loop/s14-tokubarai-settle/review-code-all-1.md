# review-code-all-1（全体差分 W1〜W4、018ee7f..6bd715b、code-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W1〜W3 を合わせても backtest と today で精算の結果は食い違わず、W4 の文書もコードと実データの数字に合っている。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 検証ゲート | 全体 | 受け取った結果（1282 / 1）。精算に関わる 6 モジュールを reviewer も実行し 215 passed、実サンプルも skip されずに走った | 満たす |
| A2 | backtest.py:419-420 | test_resolve_win_payout_tokubarai_pays_70_for_every_boat | 満たす |
| A3 | backtest.py:416-417 | test_resolve_win_payout_tokubarai_refund_precedence | 満たす |
| A4 | backtest.py:359-385・:691-694・:1339-1343 | test_win_tokubarai_detection_rejects_ambiguous_payouts | 満たす |
| A5 | _aggregate_strategy（backtest.py:735-830）は is_refund と payout_yen だけで集計 | test_simulate_backtest_tokubarai_race_counts_as_settled | 満たす |
| A6 | betslog.py:701-731 | test_settle_rows_tokubarai_pays_70_for_every_boat | 満たす |
| A7 | settle_rows・today._placed_payout（today.py:747-762） | test_settle_and_record_tokubarai_other_boat_pays_70 | 満たす |
| A8 | 新規ファイルのみ | test_tokubarai_real.py の 3 件 | 満たす |
| A9 | — | 既存テスト。tests/ の削除行 0（追加だけ） | 満たす |
| A10 | docs/spec.md:84-85、ROADMAP（フェーズ表 10・11、s14 節、ループ外） | 原文を確認 | 満たす |

## 結合レベルで確かめたこと（問題なし）
- 3 経路（backtest の resolve、today の settle_rows、--record の _placed_payout）に特払いのレース {4: 70}・stake 330 を同じ入力で与えると一致：1 着 231 hit 70／他艇（S 含む）231 lose 70／K 330 refund 70。同着の通常レース {1:150, 2:230} も 450・690・0 で一致
- 的中の扱いが揃う：backtest の is_hit、HTML レポートの的中／外れ（backtest_report.py:755）、today の result はどれも 1 着艇だけ。払戻は payout_yen で集計（summarize_day betslog.py:810、budget_state → betting.settle_bet、_aggregate_strategy）。is_hit や result から払戻を出していないので「外れで払戻 70」が集計から落ちない
- 例外は BacktestDataError に揃い、today 側は _read_outcomes → today.py:1588（成績が不正、終了 1）、settle_rows → :1603、run_record → :858 で捕まえる
- 呼び出し元の取りこぼし無し：resolve は 5 か所（3 戦略 :879・:963・:1008、settle_rows 2 回、_placed_payout）。_extract_win_payouts は backtest.py:1416 と betslog.py:615。win_payout_per100 を読むのは _placed_payout だけ。_check_log_row に result と per100 の組み合わせの制約は無い

## W4 の原文の確認（問題なし）
- spec.md:84：status=K は train.ABSENT_STATUS（train.py:54）、当日の「欠場」表記は parse_pages.py:272-273、オッズのある艇だけは today.py:1338、行が無いのは欠場と 0.0 は pageparse.absent_boats の docstring（:156）と parse_pages.py:212 と一致
- spec.md:85：返還は K/F/L・中止で _REFUND_STATUSES と一致、日付 2026-12-21 も ROADMAP と同じ
- ROADMAP の数字：282 = 214+28+28+12、2024-07-01 以降 68、multi70 空、70 以外の最小 100（check_pay.txt と一致）。テスト件数 4・1・1・3 で 1273+9 = 1282。300 円 → 210 円は A8 と一致。7-Zip の探し方は conftest.py:12-22 と一致。WinError 5 の 3 回目は ROADMAP:294 と state.md に合う
- 決定の文言：s13 要判断 ①〜③、退避データ ④、s12 要判断 2 の (b) は brief の方針 5 どおり。s14 節とループ外の 4 行の両方に入っている
- 範囲：plan の W1〜W4 に収まる。today.py は docstring だけ、betslog のコメントの修正は plan §4 の予定どおり

## 確認できなかったこと
- ROADMAP s14 節が挙げる all-1・report.md・vault-notes.md はまだ無い（W5 で作る前提）。評価の保存名が略記 all-1（review-code-all-1.md）と合うかはコミット前に確認
- 全スイートは流し直していない（6 モジュール 215 passed）
- data/ には何も実行していない。件数は check_pay.txt に頼った
