STATUS: DONE（W1 implementer 2 周目。返事の全文から本体が写した。コミット d64569d）

## 変更
- boatev/shadow.py（final_rows・day_report の中だけ）
  - final_rows：そのレースの probs の decided_at が bets_log の decided_at より前（または null）なら前の判定の残りとして使わない（probs の無いレースと同じ扱い：買い・候補艇だけ bets_log、p_source=bets_log）
  - day_report：probs_races は同じ条件の「今の判定の probs」だけ（bets_log に無いレースの probs も数えない）。odds_t5 に行の無いレース（全艇 0.0）は今の判定の probs の odds_at を T-5 の行として補ってから check_order
- tests/test_shadow_rerun.py（新規 5 件）：評価の再現手順（買い → write_probs が OSError の再実行で見送り → 翌日の settle）で final に p_source=probs が付かず odds_t5 は新しい判定の 1.0・day_report は (1, 0)、再実行が成功すれば全艇 p_source=probs で (1, 1)、全艇 0.0 のレースの順序（3 場面）

## 指摘への応答
| 指摘 | 応答 | 根拠 |
|---|---|---|
| MAJOR 1 | 修正（条件は (a) を変えた：下の仮決め 1） | shadow.py の final_rows・day_report、test_shadow_rerun.py::test_rerun_with_failed_probs_is_not_joined_as_probs |
| 確認できなかったこと 3 | 修正 | day_report の extra_t5、test_all_zero_race_uses_probs_odds_at_as_t5 |

## 仮決めした点
1. 「decided_at が同じときだけ」は承認済みの test_shadow.py の 2 件（test_settle_takes_p_final_from_probs：probs 10:24・bets_log 09:14、test_day_report_counts：probs 10:24・bets_log 09:34）と食い違うので、「probs の decided_at が bets_log より前（または null）なら使わない」にした。実際の流れでは probs は bets_log を書いた後に同じ decided_at で書き、bets_log が書けなければ probs も書かないので「より前」は前の判定の残りだけに当たる（本体も妥当と判断）
2. T-5 を補う元は今の判定の probs の odds_at だけ

## 検証
- ruff 2 本緑、pytest 58 failed（W3 の範囲だけ）, 1636 passed, 65 skipped（本体の再実行も同じ、logs/w2-tests.txt）
