---
round: 1
work-item: W1 基盤（解凍の ACL 修正と取得ロック）
reviewer: code-reviewer (opus/high)
verdict: APPROVE
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| D9 解凍した TXT が保護 DACL を持たず out_dir の ACL を継承 | `boatev/lzh.py` `extract_lzh`（`_make_stage` の素の mkdir、finally で rmtree） | `test_extracted_file_inherits_marker_ace`、`test_extract_does_not_use_tempfile_dirs`、`test_extract_leaves_no_stage_dir_on_failure`、既存 `test_extract_*` | 満たす |
| D9 付随 `extracted_txt` | `boatev/lzh.py` `extracted_txt` | `test_extracted_txt_*` | 満たす |
| D10 前半 経路ごとのプロセス間排他ロック | `boatev/fetch.py` `FetchBusy` / `fetch_lock` / `_try_lock` / `_unlock` | `test_fetch_lock_excludes_second_holder`、`_excludes_other_process`、`_channels_independent`、`_released_after_exit`、`_bad_channel` | 満たす |
| D10 後半（各コマンドがロックを取る） | — | — | W2〜W4 の範囲 |

評価側でも修正前の lzh.py（HEAD）に戻した一時コピーで `test_extracted_file_inherits_marker_ace`（SDDL `D:P(A;;FA;;;OW)(A;;FA;;;SY)(A;;FA;;;BA)`）と `test_extract_does_not_use_tempfile_dirs` が落ちることを再現。範囲外の変更・秘密情報・pickle・ハードコードしたパスなし。

## 指摘
なし。

参考（マージを止める理由ではない）
- Windows では、ロックを持つプロセスを kill した直後の約 50 ms はまだ FetchBusy になる（OS が非同期に外すため）。kill 直後に取れる前提のテストは不安定になる。今のテストは子が明示的に unlock して正常終了するので影響なし
- `test_fetch_lock_excludes_other_process` の `child.stdout.readline()` にタイムアウトが無い（子が止まるとテストが返らない）
- `extracted_txt` はディレクトリの一覧が読めないと OSError を投げる（docstring に無い）。W2 で日付単位に拾う必要がある

## 確認できなかったこと
- Windows 以外の fcntl.flock 経路は未実行
- 実データでは読み取りだけ：`extracted_txt(Path('data'), …)` は 4 日分 B・K 8 件をすべて見つけ、8 件とも開くと PermissionError（W2 の実動作確認で解凍し直す対象）
- 実データ上で `fetch_lock` は呼んでいない。`.locks` が data/raw を走査するコードに混ざらないことは rg で確認（precheck.py・lzh.py は種別ごとのサブディレクトリを直接指定）
