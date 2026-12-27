（code-reviewer fable/medium、W3 R2：git diff a35db86 1c1f82d の W3 の分（tests/test_autorun.py +37）。返事の要旨を本体が写した）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

R1 の MAJOR（run_autorun の decay 既定値を守るテストが無い）は解消。test_decay_on_by_default（tests/test_autorun.py:1463-1466）が run_day・run_autorun 両方の既定 True、test_decay_runs_from_run_autorun（:1482-1497）が World(snapshots=True, decay=True) と引数なしの autorun.run_autorun の 2 通りで、decay --update 1 回・子の末尾 4 本（weekly --update → weekly --status → today --snapshot 04 2 T-2 → decay --update）・異常 0・最後 まとめ:・終了 0。
評価役が自分で変異を回した：run_autorun の既定を False → 新しい 2 本が赤（R1 では全部緑）、decay=decay の受け渡しを消し run_day の既定も False → 新しい 2 本と test_constants_and_signature が赤。
autorun.py は a35db86 から不変、保護ファイル不変、既存の期待値・道具に差分なし、ruff 緑、autorun 系 5 ファイル＋test_cli.py 326 passed。
残り（止める理由にしない）：CLI が decay=False を明示して渡す変更だけは今も拾えない → W1 の後に test_cli.py に got["decay"] is True を 1 行足す予定はそのまま。
確認できなかったこと：test_run_day_with_real_children の本物の decay の子の中身・時間、本物の子のタイムアウト時の decay.lock・途中のファイル、spec（未コミット）。
