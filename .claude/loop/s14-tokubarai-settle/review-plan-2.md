# review-plan-2（plan revision 2、plan-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

revision 2 で前周の BLOCKER は解消。今回の修正で入った新しい問題は無し。

## 受入基準の対応
| 受入基準（brief） | work-item | テスト | 判定 |
|---|---|---|---|
| ruff check / format 緑、pytest 全通過（基準 1,273 passed / 1 skipped、basetemp 回避策） | 全部（A1） | §6 の検証コマンド | 可 |
| 特払いレースは 1 着艇でも他艇でも 100 円あたり 70 円（backtest 経路） | W1（A2〜A5）、W3（A8） | `test_resolve_win_payout_tokubarai_*`、`test_win_tokubarai_detection_rejects_ambiguous_payouts`、`test_simulate_backtest_tokubarai_race_counts_as_settled`、`test_real_s14_backtest_tokubarai_all_boats_70` | 可 |
| 同じ精算（today 経路） | W2（A6・A7）、W3（A8） | `test_settle_rows_tokubarai_pays_70_for_every_boat`、`test_settle_and_record_tokubarai_other_boat_pays_70`、`test_real_s14_today_settle_tokubarai` | 可 |
| 通常レースの精算が変わらない | W1・W2（A9） | 既存テストを assert を変えずに通す | 可 |
| spec.md:84 の修正と ROADMAP への s14 節・決定の記録 | W4（A10） | 全体差分のコード評価 | 可 |
| コミットして feature/boatev へ push、vault-notes.md を残す | W5（A11） | push 後の git status・git log -1 origin/feature/boatev・タスクフォルダの一覧 | 可 |

## 指摘
なし。

- W4 の spec.md:84 の新しい文言（当日はオッズページの「欠場」表記、オッズのある艇だけが買い目）は today.py:1336-1338 の mask、parse_pages.py:211-212 の OddsPage.absent / zero_votes、pageparse.py:156 の docstring と矛盾しない。brief 方針 5 の中身はすべて入っている
- A11・W5：data/・tests/fixtures/real/・config.yaml が .gitignore にあることを確認
- A1〜A9・W1〜W3 は revision 1 から不変

## 確認できなかったこと（前周と同じ、走らせていない）
- A8 の today 実サンプルテストの通し
- 新テスト追加後も skipped が 1 のままか

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [BLOCKER] 受入基準「コミット・push・vault-notes.md」に対応する行と work-item が無い | 解消 | plan.md:44 の A11、W5（plan.md:104-108）と確かめ方 |
