---
round: 1
work-item: W4 boatev odds / beforeinfo（＋移行エラーを終了コードに反映する小修正）
reviewer: code-reviewer (opus/high)
verdict: REVISE
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| P1 | `pagefetch.py:139-152, 191-208`、`cli.py` `_add_page_args` | `test_targets_from_b_and_filters`、`test_dates_newest_first`、`test_unspecified_venue_in_b_is_info_not_error`、cli の `test_page_passes_options` / `_defaults` | 充足 |
| P2 | `pagefetch.py:209, 230` | `test_saves_raw_bytes_to_padded_path`、`test_keyboard_interrupt_while_saving_leaves_no_partial` | 充足 |
| P3 | `pagefetch.py:128` | `test_page_intervals_at_least_3_sec`（2 日 × 2 場 × 2R）、`test_single_fetcher_per_run` | 充足 |
| P4 | `pagefetch.py:153-168, 210-212` | `test_rerun_skips_saved_pages`、`test_force_refetches`、`test_keyboard_interrupt_then_resume` | 充足 |
| P5 | `pagefetch.py:222-235` | `test_non_200_not_saved`、`test_unexpected_title_not_saved` | 充足 |
| P6 | `pagefetch.py:191-198, 217-237, 156-175` | `test_missing_b_*`、`test_unreadable_b_*`、`test_abort_after_5_consecutive_server_failures`（503 のみ）、`test_abort_on_request_exceptions`、`test_success_resets_failure_streak`、`test_summary_reports_counts_and_timing` | 部分的（MAJOR-1） |
| P7 | `pagefetch.py:76-81` | `test_dev_role_exits_2_without_requests` | 充足 |
| P8 | `cli.py` `_run_pagefetch`、`pagefetch.py:71-74` | `test_page_rejects_bad_date_ranges`、`_bad_date_format`、`test_page_missing_config_exits_2`、`test_invalid_args_raise` | 充足 |
| D10（page 側） | `pagefetch.py:83-88` | `test_exits_1_when_page_locked`（移行をロック前にする変異で落ちる） | 充足 |
| 仮決め 7 | `pagefetch.py:38-42, 217-235` | 503 と ConnectionError だけ | 部分的（MAJOR-1） |
| 移行エラーで終了 1（pagefetch / precheck） | `pagefetch.py:91-106, 121, 133`、`precheck.py:155-166, 211-212, 284-289` | `test_migration_error_makes_exit_1`、`test_migration_error_makes_exit_1_and_is_in_summary`（変異で落ちる） | 充足 |

## 指摘

### [MAJOR-1] 連続失敗の分類（403/429 を数える、404・title 違いを数えない）がテストで担保されていない
- `boatev/pagefetch.py:38`（`_SERVER_SIDE_STATUS`）・`:224`・`:227`、`tests/test_pagefetch.py:306-333`
- 打ち切りのテストは 503 と ConnectionError だけ。`test_success_resets_failure_streak` の 404 は 10 件中の最後（n=9）なので、404 を失敗に数えても呼び出しは 10 件のままで何も確かめていない
- 示し方：一時コピーで (1) `_SERVER_SIDE_STATUS = frozenset()` (2) 404 も数える (3) 404 で streak を保つ (4) title 違いで `streak += 1`、のどれでも `tests/test_pagefetch.py` は 29 passed のまま（実装自体は正しい：404 が 12 件続いても 12 件リクエスト、429・403 は 5 件で打ち切り）
- 選択肢：打ち切りを `[403, 429, 500, 503]` で parametrize。「503 × 4 → 404（または title 違い）→ 503 × 4」で 12R すべてリクエストされることを確かめる。`test_success_resets_failure_streak` の 404 を途中へ

## 確認できなかったこと
- 移行中（`_report_migration`）や Fetcher を作る間の Ctrl-C は try の外なので 130 ではなくトレースバックになるはず（未実行）
- precheck は形を見ずに保存し保存先が同じなので、precheck が保存したメンテナンス画面は pagefetch が飛ばし続ける（plan で承認済み。長期取得の前に利用者が把握するとよい）
- B に場はあるのにレース見出しが 0 件だとエラーにならず 0 件で終了 0（plan に定めなし）
- 実ネットワーク・実データでの実行はしていない

## 本体の確認（2026-12-09）
- MAJOR-1：`tests/test_pagefetch.py:324-333` で 404 が n=9（10 件中の最後）にあることを確認 → 事実。download 側（`tests/test_download.py`）の同種テストも同じ弱点がありうるので、あわせて強める
- 本体判断：移行・Fetcher 作成中の Ctrl-C も 130 にする。B に場があってレース見出しが 0 件の場はエラーにする（長期取得で黙った穴を作らないため）
