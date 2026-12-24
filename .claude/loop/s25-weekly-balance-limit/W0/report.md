# W0 報告（implementer opus/medium の返事を本体が写した。implementer は Write を拒否されたと報告）

STATUS: DONE
- ruff 2 本緑。pytest（test_weekly・test_autorun・test_cli）7 failed / 179 passed / 27 errors。落ちるのは新しいテストだけ（本体の再実行 17:5x で同じ：新しい 34 本が赤、既存 179 本は緑）
- 変更：tests/test_weekly.py（新規、A1〜A15。boatev.weekly は fixture の中で import）、tests/test_autorun.py（A16〜A18 を末尾に、A20 は既存 test_run_day_with_real_children に PYTHONPATH と 2 行の確認、import os）、tests/test_cli.py（A19 test_weekly_cli_usage と補助 _exit_code）

## 今落ちる理由
- A1〜A15：boatev.weekly が無い（ERROR）
- A16：autorun.KIND_WEEKLY が無い / A17：週次の子が起動されず run_day が 0 / A18：「週次は止めてある: <パス>」が無い
- A19：boatev.weekly.run_update の monkeypatch で ImportError / A20：ログに「終了 weekly: …」が無い（PYTHONPATH を足した後の赤。子の boatev.__file__ が worktree を指すことを確認）

## 仮決めした点（W1b・W2 はこれに合わせる）
1. 行番号は「3 行目」「行 3」の形（正規表現）。メッセージは stdout・stderr を合わせて見る
2. --status の艇は「N 号艇」。締切前の件数は「締切前 2 件」の形
3. 週初めの仮想残高：見出しから 200 文字の中に月曜の日付（2026-01-12 か / 区切り）と 48,100（48100 も可）。「見込み」「損失として数えている」の文字
4. 未入力の案内はパス（str か posix）と「残高」の文字を含む。未開始の --update の後、weekly/ の下に balance.csv 以外のファイルが無い
5. read_day の week_start も date、円は int、未精算は None
6. 冪等：同じ now での 2 回目の --update と、精算済みの行の次の --update の後で、行の全列（processed_at・settled_at を含む）が等しい（時刻は now から作る）
7. A17 の [異常] はちょうど 1 行で「週次」「weekly --update」「本判定には影響しない」を含む
8. A16・A18 は FakeRunner.cmds() を使わず runner.calls から読む（W2 で cmds() が変わっても書き換え不要）
9. A18 のログは「週次は止めてある: {str(data_dir/today/weekly/STOP)}」を含む
10. A1 の未来日付はエラーにならず結果も変わらないことだけを確かめる

## 範囲外
- test_cli.py::test_command_list・test_all_commands_implemented は W1b で weekly を COMMANDS に足すと期待値の更新が要る
