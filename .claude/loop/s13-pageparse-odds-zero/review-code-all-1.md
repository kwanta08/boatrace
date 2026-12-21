# review-code-all-1（全体差分 `dcdcda2..7a701e0` の結合レベルの評価）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 | parse_pages.py OddsPage.zero_votes、parse_odds_page の `val == "0.0"` 分岐 | test_odds_zero_votes_accepted | 満たす |
| A2 | accept_zero_votes=False の分岐（today.py:1264 は既定で呼ぶ） | test_rejects_unknown_value・test_odds_zero_votes_rejected_by_default・test_race_parse_error[_zero_odds] | 満たす |
| A3 | `elif v < 1.0` と _ODDS | test_odds_zero_votes_only_exact_0_0 | 満たす |
| A4 | `if zero and not odds` | test_odds_all_zero_is_error・test_zero_votes_only_page_is_day_error | 満たす |
| A5 | _parse_weather の `w_blank and speed is None` | test_beforeinfo_wind_image_blank | 満たす |
| A5b | parse_beforeinfo_page の `not order and any(exh)` | test_beforeinfo_start_exhibition_blank | 満たす |
| A6 | pageparse._parse_page・_process_day・run_pageparse | test_zero_votes_boat_has_no_odds_row・test_zero_votes_count_printed | 満たす |
| A7 | pageparse.py:43 | test_pageparse_version_is_2・test_rerun_when_version_changes | 満たす |
| A8 | 同上 | test_real_s13_*（6 関数・14 件、skip なし） | 満たす |
| A9 | — | ruff 2 本 exit 0・1263 passed / 1 skipped（+32 件は新規） | 満たす |

## 指摘

なし。結合の観点で確認：
- W1 と W2：_parse_page は accept_zero_votes=True、行は op.odds からだけ。戻り値 3 要素の呼び出し元は _process_day だけ。OddsPage の生成は 1 か所。中止レースの飛ばしは不変
- today.py：1264 は既定で呼ぶので 0.0 は「読めない」のまま。mask に 0.0 の艇が紛れる経路は無い。t5_rows は op.odds から。精算は確定オッズの無い艇を missing と数えるだけ。直前情報の wind_dir=None は VENUE_WIND_DIRS（today.py:77）が受ける
- features.py：_wind_code(None) は None。_choose_weather は page の風向が null なら K に戻る。exhibition_course の null はそのまま渡る
- train / backtest：align_valid_odds は一部の艇の行が無いレースを incomplete_odds で除外するだけ。backtest.py:1361 も同じ
- バージョン：_process_day は PAGEPARSE_VERSION を meta に入れ、tables_up_to_date は完全一致で判定するので version "1" はやり直し
- pagecheck (d)：数え方は不変、文言だけ

## 確認できなかったこと

- A10・A10a（範囲外の運用項目）
- 参考：pagecheck の (a)（pagecheck.py:189-225）で単勝特払いのレースは 1 着艇が 0.0 で行が無く「説明なし」に数えられる（偵察で 3 レース）。終了コードは不変。report の要判断 1 に書くとよい
- 参考：today でも直前情報の風向の空欄・スタート展示の空は T-5 で「読めない」で終わらず null で判定まで進む（plan W1 で受け入れ済み、today 側のテストは無い）
- 参考：before_info の書き直し後に features の _inputs_sha がやり直しにするかは追っていない
