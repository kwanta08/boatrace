# review-code-W1-1（W1、差分 018ee7f..b64a1aa、code-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A2 特払いは艇によらず stake*70//100、is_hit は 1 着艇だけ | backtest.py:129-130（定数）、:359-385（is_win_tokubarai）、:419-420（resolve の分岐） | test_backtest.py:2930 `test_resolve_win_payout_tokubarai_pays_70_for_every_boat`（100/300/150/110/0 × 1〜6 号艇、2 号艇は S） | 満たす |
| A3 返還が特払いより優先 | backtest.py:416-417 | :2947 `test_resolve_win_payout_tokubarai_refund_precedence` | 満たす |
| A4 判別の固定を 3 か所で同じ helper | resolve :419、_validate_race_data :690-694、_extract_win_payouts :1339-1343 | :2972 `test_win_tokubarai_detection_rejects_ambiguous_payouts`（3 経路・5 ケース） | 満たす |
| A5 backtest の集計 | 3 戦略が resolve の結果を使う（:879・:963・:1008） | :3013 `test_simulate_backtest_tokubarai_race_counts_as_settled` | 満たす |
| A9 通常レースの精算は不変 | 100 以上だけなら helper は False で従来の分岐 | 既存テスト。tests/ の差分は末尾への追加だけ | 満たす（backtest 側） |

確かめたこと：作業ツリーとスナップショットは同一。新テスト 4 件通過。018ee7f の boatev/ に新テストを合わせると pays_70・rejects_ambiguous・counts_as_settled が落ちる（refund_precedence は既存挙動の固定なので通るのが正しい）。_validate_race_data の検査だけ外すと rejects_ambiguous が落ちる（match=race_id）。精算まわりの既存テスト 210 件通過。一時コピーは削除済み。

## 指摘
なし。

差分の外の呼び出し元：
- betslog.race_outcomes（betslog.py:614）：混在・1〜99 で BacktestDataError → today.py:1585 が受けて終了 1（plan W1 の「壊しうる既存挙動」どおり）
- settle_rows（:700・:710）と today._placed_payout（today.py:753-756）は {boat: per100} の 1 艇だけを渡すので、W1 時点では today の結果は不変（他艇 70 円は W2）
- resolve の BacktestDataError は today.py:855（record）・:1600（settle）で受けている

## 確認できなかったこと
- 実データ全期間の _extract_win_payouts が新しい検査で止まらないか（plan §1 の件数が根拠。実データでは未実行）
- A6〜A8・A10・A11 は W2〜W5 の範囲
