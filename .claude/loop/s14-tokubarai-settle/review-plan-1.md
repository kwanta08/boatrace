# review-plan-1（plan revision 1、plan-reviewer）

VERDICT: REVISE
BLOCKER: 1 / MAJOR: 0

## 受入基準の対応
| 受入基準（brief） | work-item | テスト | 判定 |
|---|---|---|---|
| ruff check / format 緑、pytest 全通過（1,273 passed / 1 skipped が基準。basetemp 回避策を使う） | 全部（A1） | §6 の検証コマンド | 可 |
| 特払いレースで 1 着艇・他艇とも 100 円あたり 70 円で精算（backtest 経路） | W1（A2〜A5）、W3（A8） | `test_resolve_win_payout_tokubarai_*`、`test_win_tokubarai_detection_rejects_ambiguous_payouts`、`test_simulate_backtest_tokubarai_race_counts_as_settled`、`test_real_s14_backtest_tokubarai_all_boats_70` | 可 |
| 同上（today 経路） | W2（A6・A7）、W3（A8） | `test_settle_rows_tokubarai_pays_70_for_every_boat`、`test_settle_and_record_tokubarai_other_boat_pays_70`、`test_real_s14_today_settle_tokubarai` | 可 |
| 通常レースの精算が変わらない | W1・W2（A9） | 既存テストを assert を変えずに通す。同着は `tests/test_betslog.py:593-594`・`tests/test_backtest.py:517-532` が既にある | 可 |
| ROADMAP に s14 節と決定（s13 要判断①〜④）を記録 | W4（A10） | 差分のコード評価 | 可 |
| spec.md:84 の文言修正（方針 5） | W4（A10） | 差分のコード評価 | 可 |
| **コミットして feature/boatev へ push。vault-notes.md を残す** | **なし** | **なし** | **不可**（下の BLOCKER） |

## 指摘

### [BLOCKER] 受入基準「コミット・push・vault-notes.md」に対応する受入基準の行と work-item が無い
- 該当：plan.md §2 の受入基準の表（A1〜A10）と §5 の work-item（W1〜W4）
- 理由：brief.md「受入基準」の 4 つ目は「コミットして feature/boatev へ push。ROADMAP に s14 節と上記決定を記録。vault-notes.md を残す。」。plan は ROADMAP だけを A10・W4 で拾い、コミット・push と vault-notes.md は無い。rubric-plan.md は「対応の無い基準があれば BLOCKER」
- 示し方：`grep -n "push\|vault\|コミット" plan.md` は 0 件。s13 の plan.md:82 は「A12 コミットして feature/boatev へ push。ROADMAP の s13 節・vault-notes.md ｜ 本体」と行を立てている
- 取りうる選択肢：A11「コミットして feature/boatev へ push（main へは merge しない）。vault-notes.md（と report.md）を残す」を足す。担当は本体の W5（または W4）、確かめ方は push 後の `git log origin/feature/boatev` とファイルの有無

## 確認したこと（指摘ではない）
- resolve（backtest.py:355-390）・3 戦略（:836・:920・:965）・settle_rows（betslog.py:697-716）・_placed_payout（today.py:747-760）の分析はコードと一致
- 仮決め 4（返還の艇にも 70）と _placed_payout の組み合わせで --record の再計算も 70、返還は resolve が先に返す
- parse_k._settle_specials（parse_k.py:277-287）は単勝特払いを 1 着艇の 1 行で書き、1 着が決まらなければ ParseError → 判別「1 艇だけで 70」と一致
- K200106 を一時ディレクトリに解凍して確認：児島 1R 1 着 4・2 着 1・3 着 5・4 着 6・5 着 2・6 着 3、status なし、「単勝 特払い 70」。2R の単勝は 1 号艇 110 円
- check_pay.txt は plan の数字と一致
- 既存テストの単勝払戻は全部 100 以上（make_race の既定は round(odds*100)、test_backtest.py:137）
- data/today/ は無い

## 確認できなかったこと
- A8 の today 実サンプルテストの通し（run_download を「何もしない」モックにし run_parse に解凍させる形）。parse.py:163-191 で run_parse が LZH を解凍することは確認。_read_final_odds は odds_win が無い日でも空の扱いの見込み。走らせていない
- 新テスト追加後も skipped が 1 のままか（pytest は走らせていない）
- spec.md:84 の新しい文言「欠場の判別は results.status=K」は過去データには当てはまるが、当日（T-5）の欠場はオッズページの「欠場」表記で判別している。文言が当日運用まで言い切って読めるかは W4 の差分評価で見ること（指摘にはしない）
