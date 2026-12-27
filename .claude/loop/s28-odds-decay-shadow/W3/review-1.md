（code-reviewer fable/medium、W3 の差分 git diff 1b73cd0 a35db86 の評価。返事の要旨を本体が写した）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

実装は plan 3 節・api.md 6 節・不変条件のとおり。止める理由は「本番の既定（run_autorun の decay=True）を守るテストが無い」の 1 点だけ。

## 受入基準の対応
定数・引数・STOP の場所／段の位置（snap_final の後、snap_report・summary の前に 1 回）／段の有無で前の子・時刻・[異常]・終了コード・まとめ が同じ／終了 1・2・タイムアウト・例外は 1 行で打ち切らない／decay/STOP／打ち切り・STOP の日／r2 の最後のスナップショットの待ちの間の STOP（行も無し）／ログの文字列／--plan 不変 → すべて充足。本番（CLI → run_autorun → run_day）で段が既定で動く → 実装は正しいがテスト無し（指摘 1）

## 指摘
1. [MAJOR] run_autorun の decay 既定値を守るテストが無い（boatev/autorun.py:1345・1368、呼び出し元 cli.py:502-507 は decay を渡さない）。World は常に decay=self.decay（既定 False）を渡し、test_cli.py の偽物は decay を見ず、test_constants_and_signature は run_day の既定だけ。s26 には test_snapshots_on_by_default（test_autorun.py:1458-1460）と test_cli.py の got["snapshots"] is True の守りがある。変異（autorun.py:1345 を False）で autorun 系 5 ファイルと test_cli.py は 324 passed で全部緑のまま。選択肢：test_autorun.py に run_day・run_autorun 両方の decay 既定が True のテスト、test_cli.py に got["decay"] is True、World(snapshots=True, decay=True).run_autorun() の E2E（decay --update が 1 回・最後が まとめ:）

## 確かめたこと
本番の既定で段が動く（一時コピーで run_autorun(snapshots=True) を CLI と同じ形で：末尾 weekly --update → weekly --status → today --snapshot 04 2 T-2 → decay --update、decay 1 回、最後 まとめ:、異常 0、終了 0）。既存テストの道具の変更は期待値を変えない。例外（OSError → 起動できないの 1 行）、KeyboardInterrupt は受けない、タイムアウト・終了 2、STOP の順（autorun の STOP は無言、decay/STOP は 1 行。today --status の子の間の STOP も確認）、順序、ログの文字列、decay_stop_path が W1 途中の decay.stop_path と同じ、保護ファイル不変、ruff・351 passed

## 確認できなかったこと
test_run_day_with_real_children が W1 完成後の本物の decay の子でどう動くか、本物の子のタイムアウト時の decay.lock・途中のファイル、spec（未コミット）、test_cli.py の未コミットの変更（W1）
