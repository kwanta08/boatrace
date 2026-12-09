---
round: 1
work-item: W2 boatev download
reviewer: code-reviewer (opus/high)
verdict: REVISE
---

VERDICT: REVISE
BLOCKER: 1 / MAJOR: 2

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| D1 日付範囲の B・K を古い順・直列で取得、保存、解凍 | `download.py` `_run_locked` / `_process`、`cli.py:143-159` | `test_range_downloads_and_extracts_b_and_k`、`test_real_7z_extracts_synthetic_lzh` | 部分的（CLI の正常系の配線が未検証 → MAJOR-2） |
| D2 2 秒以上・Fetcher 1 つ | `Fetcher.from_config` 1 回 | `test_lzh_intervals_at_least_2_sec_across_dates`、`test_single_fetcher_per_run` | 充足 |
| D3 取得済みは飛ばす | `lzh.is_file()`＋`extracted_txt`＋`_readable` | `test_rerun_skips_completed_days` | 充足 |
| D4(a) 解凍だけやり直す | 解凍のみの経路 | `test_lzh_without_txt_is_extracted_without_request`、`test_unreadable_txt_is_reextracted` | 充足 |
| D4(b) Ctrl-C で途中の LZH を残さず、件数と案内、130 | `except KeyboardInterrupt`、`download_lzh` の `except BaseException` | `test_keyboard_interrupt_then_resume` | 部分的（`.part` の assert が空振り → MAJOR-1） |
| D4(c) 再実行で残りだけ | 同上 | 同上 | 充足 |
| D5 当日・前日の取り直し | `refetch_from`、`force or recent` | `test_today_and_yesterday_are_refetched`、`test_refetch_failure_keeps_existing_lzh` | 充足 |
| D6 404 の扱い | `status_code == 404 and recent` | `test_404_*` | 充足 |
| D7 エラー一覧・打ち切り・7z 不在 | `_is_server_side`、`MAX_CONSECUTIVE_FAILURES`、`find_sevenzip` | `test_errors_listed_exit_1`、`test_abort_*`、`test_success_resets_failure_streak`、`test_missing_sevenzip_exit_2_before_any_request` | 充足 |
| D8 日付違反は終了コード 2 | `cli.py:148-153` | `test_download_rejects_bad_ranges` | 不充足（→ BLOCKER-1） |
| D10 download 側 | `fetch_lock(cfg.data_dir, "lzh")` | `test_download_exits_1_when_locked` | 充足 |

## 指摘

### [BLOCKER-1] D8 のテストが日付の検証を見ておらず、設定ファイルが無いことで 2 になっているだけ
- `tests/test_cli.py:43-70`、`boatev/cli.py:148-153`
- 全ケースで存在しない config を渡しているので、`from-after-to` と `to-tomorrow` は日付の検証が無くても ConfigError で 2 になる。設定が正しい実環境で日付の検証が抜けると `run_download` の ValueError でトレースバック（終了コード 1）
- 示し方：一時コピーで `cli.py:148` と `:151` の if を `if False:` にしても `tests/test_cli.py` は 14 passed
- 選択肢：日付ケースには有効な config（example を tmp_path に写し data_dir を tmp_path 配下に）。stderr に理由が出ることを assert。no-config は別テスト。境界「`--to` が今日なら受け付ける」も確かめる

### [MAJOR-1] D4(b)「途中の LZH を残さない」の assert が空振り
- `tests/test_download.py:201-215`（とくに 210 行）
- KeyboardInterrupt を `session.get` の中で出しているので一時ファイルを作る前。`.part` が無いのは当然。`download_lzh` の `except BaseException` を直接担保するテストも無い。「それまでの件数を出す」も assert していない
- 示し方：一時コピーで `download_lzh` の `except BaseException:` を `except Exception:` に狭めても test_download・test_lzh は 63 passed
- 選択肢：書き込み中（`os.replace` か書き込みを差し替え）に KeyboardInterrupt を出し、130、`.part` も対象 LZH も残らないこと。出力に件数（例 `取得 2`）が含まれること

### [MAJOR-2] CLI から `run_download` への配線（`--force`・`--config`・today）を通すテストが無い
- `boatev/cli.py:159`、`tests/test_cli.py`
- 示し方：一時コピーで `force=args.force` を `force=False` にしても download・cli のテストは落ちない
- 選択肢：`boatev.download.run_download` を記録用の偽物に差し替え、`main(["download", "--from", …, "--to", …, "--force", "--config", <有効な config>])` で渡った start / end / force / today / cfg.data_dir と、戻り値をそのまま返すことを確かめる

## 確認できなかったこと
- 所有者 Administrators の読めない TXT への `os.replace` 失敗がエラーとして扱われるか（コード上は `except (LzhError, OSError)` で記録して次へ。実 ACL では未確認、本体の実地確認項目）
- 一時コピーでの 1 回、`test_extract_overwrites_same_name_and_returns_it` が `os.replace` の PermissionError（WinError 5）で落ちた。本体で 3 回再実行すると緑。ウイルス対策などの一時ロックの可能性。download の解凍し直しでも稀にエラーになりうるが、記録して次へ進み再実行で回復する
- data/ と実ネットワークには触れていない

## 本体の確認（2026-12-09）
- BLOCKER-1：`tests/test_cli.py:59-70` が全ケースで `tmp_path / "no-such-config.yaml"` を渡していることを確認 → 事実
- MAJOR-1：`tests/test_download.py:201-215` の handler が `session.get` の 2 件目で KeyboardInterrupt → 書き込み前で事実
- MAJOR-2：`main(["download", ...])` を正常な引数で呼ぶテストが無いことを確認 → 事実
