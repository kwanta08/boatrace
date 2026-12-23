---
task: s20-paper-prep-odds-zero
review: code
work-item: W2
round: 1
target: git diff a17389a -- boatev/today.py tests/test_today.py
reviewer: code-reviewer（agentId ab0998629a60dc640）
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W2 には、マージを止める問題は見つかりませんでした。plan §2-1 の数式（案 (D)）、§2-2、§2-4 は書かれたとおりに実装されています。A1〜A10・A4b の各基準には、それを実際に確かめるテストがあります。関連テスト 26 件を再実行して通過し、作業ツリーは変更していません。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 0.0 の艇があっても終了 0 で、bets_log と odds_t5 に記録する | `today.py:1338-1345`、`:1420-1442` | `test_race_zero_vote_boat_excluded_from_candidates` | 満たす |
| A2 買いになる艇を 0.0 にすると判定が別の艇になり、行の値が期待値と一致する | `:1420-1424`（mask は priced）、`:1462-1473` | 同上。`assert_row_matches_expected` が boat・stake・p_model・q_market・p_final・odds_at_bet・ev・kelly_f を照合 | 満たす |
| A3 p は出走艇で計算し、priced だけで計算した p とは値が違う | `:1429` `fm.win_probs(table, running)` | `test_race_zero_vote_probabilities` | 満たす |
| A4 q は 0.0 の艇で NaN、最終の p\* の式と和、表の表示 | `:1430-1442`、`_print_race_table` `:1117-1134` | 同上（`final_spy` が `decide_bet` に渡る `p_star` を残す） | 満たす |
| A4b 0.0 が複数艇 | 同上 | `test_race_multiple_zero_vote_boats` | 満たす |
| A5 odds_t5 に 0.0 の艇の行を作らない | `:1447-1456` | `test_race_zero_vote_probabilities` ほか | 満たす |
| A6 0.0 と欠場が同じレースにある | `:1420-1442`、`:1117-1125` | `test_race_zero_vote_and_absent` | 満たす |
| A7 全艇 0.0、または 0.0 と欠場だけ | `:1437-1442` | `test_race_all_zero_votes_records_skip`（2 通り） | 満たす |
| A8 全艇 0.0 で上限に当たると候補は null | 既存の `_skip_candidate` → `select_candidate`（mask 全 False） | `test_race_all_zero_votes_under_cap_keeps_nulls` | 満たす |
| A9 上限で見送るとき、候補は priced の艇から選ぶ | `:1473`（mask=priced） | `test_race_cap_with_zero_vote_boat_records_priced_candidate` | 満たす |
| A10 `0.5` は従来どおり「読めない」で終了 1・記録しない | parser の既存の分岐 | `test_race_parse_error`（`_zero_odds` → `_sub_one_odds`） | 満たす |
| A12 today 部分（0.0 の無いレースは従来どおり） | `:1431-1432` | 既存の today テストは変更なし（`expected_race`・`assert_candidate_row_matches_uncapped` の後方互換の拡張と A10 の置き換えだけ） | 満たす |
| A13 today 以外を変えない | — | `git diff --stat a17389a`：変更は 4 ファイル | 満たす |

## 指摘
なし。

## 確認できなかったこと
- **合成モデルの勝率 p が一様（参考。マージは止めない）**：合成モデルでの対象レースの p は出走艇すべてで 1/6（欠場が 1 艇なら 1/5）。このため、0.0 の艇の p\* に別の艇の p を入れるような添字の取り違えや、Z を「0.0 の艇の p の和」以外で数える誤りは今のテストでは捕まらない。案 (A)・×(1−Z) の掛け忘れ・`win_probs` に priced を渡す誤りは検出できる。実装はコードを読んで正しいことを確認した（`today.py:1436-1442`）。見た場所：`tests/today_helpers.py:245-285`、一時ディレクトリでの `expected_race` の出力（確認後に削除）
- **数値の端の場合（参考）**：priced の艇の p がアンダーフローするほど小さいと `1 - z_sum` がごくわずかに負になり、`decide_bet` 側で ValueError になる可能性は理論上ある。実際のスコアの幅では起きないと判断。見た場所：`boatev/model.py:87-116`、`boatev/betting.py:355-380`
- **0.0 の艇がいるレースを後日 settle・集計するときの見え方**：`summarize_day` は odds_t5 の行を (race_id, 艇) で突き合わせるだけなので壊れないことを読んで確認。実データでの通しは準備③の範囲
- **report.md（A14）**：W2 の範囲外

## 本体の対応

- 「p が一様」は実在を確認した（`tests/today_helpers.py` の合成モデル。既存の `_save_signal_models`（`tests/test_today.py:1395`）は艇ごとに p が違うモデルを作れる）。テストを強める修正として implementer に戻す：p が艇ごとに違うモデルで 0.0 が複数艇のケースを足し、Z が 0.0 の艇の p の和であること・0.0 の艇の p\* がその艇の p であることを、値の違う艇で確かめる
- あわせて直す：`tests/test_today.py:1789` のコメント（「0.0 の艇の p\* は prob_spy の ps（掛ける前の出力）では NaN でなく」は事実と逆。ps の 0.0 の艇は NaN）、W1 の MINOR（`tests/test_parse_pages.py:391` の `pytest.raises(ValueError)` に `match=`）
- 「1 − Z が負」は、Z が 1 になるのは数値のある艇の p が浮動小数で 0 に丸まるときだけで、そのときは `decide_bet` の範囲検査で ValueError →「判定を作れない（記録していない）」終了 1（握りつぶさない）。コードは変えず report の発見に書く
- 修正の差分は全体差分の評価で見る
