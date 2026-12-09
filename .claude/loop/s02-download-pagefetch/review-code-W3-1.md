---
round: 1
work-item: W3 ページの共通化と保存名の移行
reviewer: code-reviewer (opus/high)
verdict: REVISE
---

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| P1（B の読み取り） | `schedule.py:13-57`（見出しは `^[ \t]*(\d{1,2})R\s`。`\s*` は改行をまたぐので狭めたのは妥当） | `test_races_from_b_text_fullwidth_headers`、`_fewer_races`、`test_races_ignores_lines_outside_venue_blocks`、`test_races_ignores_out_of_range_and_blocks_without_end`、`test_read_b_races_*`、`test_real_b_races_consecutive_from_1`（PASSED。b231209 は 14 場、b261208 は 11 場、全場 12R） | 充足 |
| P2（保存関数） | `pages.py:31-46` | `test_save_atomic_leaves_nothing_on_failure`、`test_save_atomic_writes_bytes` | 充足 |
| P5（形の判定） | `pages.py:49-53` | `test_looks_like_page_*`、`test_real_pages_pass_shape_check`（実ページで逆の種別は偽も確認） | 充足 |
| P9 | `pages.py:21-28`、`precheck.py:34,126` | `test_page_url_and_path`、`test_saved_page_names_use_two_digit_rno` | 充足 |
| P10 | `pages.py:62-83`、`precheck.py:155-162` | `test_migrate_*`、`test_precheck_migrates_legacy_names_at_start` | 充足 |
| D10（precheck 側） | `precheck.py:145-166` | `test_precheck_exits_1_when_locked`（リクエスト 0 件と要約 JSON なしだけ） | 部分的（→ MAJOR-1） |
| 仮決め 1・5・6・8・10 | — | 上記 | 充足 |

## 指摘

### [MAJOR-1] precheck がロックを取れないときに「移行をしない」ことをテストが確かめていない
- `tests/test_precheck.py::test_precheck_exits_1_when_locked`、実装 `boatev/precheck.py:152-155`
- D10 の原文は「取れなければリクエスト・保存・移行をせずに終了コード 1」。実装の順序は正しいが、テストのデータに旧名ファイルが無いので、移行をロックの前に動かしても全テストが緑
- 選択肢：テストの先頭で `data/raw/pages/odds/20240105/03_1.html` を置き、ロック中の実行後に `03_1.html` が残り `03_01.html` が無いことを assert

## 確認できなかったこと
- precheck のページ保存が `save_atomic` を通ることはテストで固定されていない（`dest.write_bytes` に戻しても緑）。P9 のテスト欄の要求外なので指摘にしない
- 移行中に `os.rename` が OSError を出すと `run_precheck` はトレースバックで終わる（改名済みは残り、再実行は冪等なのでデータは壊れない）。W4 で同じ関数を呼ぶときの扱いを揃えるかは本体の判断
- 実データの移行は一時コピーで確認：1 回目 16 件改名・衝突 0、2 回目 0 件、合計 32 件のまま。実ファイルの ACL は継承で利用者フルコントロール（改名できる）
- POSIX の `os.rename` は改名先を黙って上書きする（exists と rename の間の競合。ページロック内なので boatev 同士では起きない）

参考：`precheck.py:259` のエラー文が `{jcd}_{rno}`（0 埋めなし）で保存名と表記が揃っていない

## 本体の確認（2026-12-09）
- MAJOR-1：plan の D10 に「移行をせずに」とあり、`test_precheck_exits_1_when_locked` が旧名ファイルを置いていないことを確認 → 事実
- 移行の OSError：W4 も同じ関数を呼ぶので、関数側で per-file の OSError を結果に集めて上げない形に揃える（本体判断。W3 の修正に含める）
