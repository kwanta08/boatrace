# review-code-W2-1（W2：cli・subprocess_runner・child_python・run_plan・spec・ops スクリプト・today.py:922）

VERDICT: REVISE（BLOCKER 0 / MAJOR 1）

## 受入基準
- A9（role・--plan・test_cli の更新）：満たす。reviewer が手で --plan を実行し 14 場 168 R・data/today を作らないことを確認
- A10：pythonw→python.exe（実機でも確認）・-m boatev・--config 絶対パス・PYTHONIOENCODING・cwd・stdout/stderr をまとめる・タイムアウト・全 argv が本物のパーサーを通る・本物の子での run_day：満たす。**stdin=DEVNULL・CREATE_NO_WINDOW・不正なバイトの置換：テストが無い**
- A11（スクリプトの中身）：設定項目はすべて含む。構文解析エラー 0（実行はしていない）
- A14（spec）：plan の案文どおり
- today.py:922：1 行だけ

## MAJOR：A10 の CREATE_NO_WINDOW・stdin=DEVNULL・不正なバイトの置換を確かめるテストが無い
- autorun.py:619-620・:626・:648。rg で tests に 0 件（本体も確認）。どれを消しても test_autorun.py は全件通る
- creationflags が消えると子 1 本ごとにコンソールが開く。errors="strict" になると子の不正なバイト 1 つで UnicodeDecodeError → 朝の段なら終了 5 でその日を回さない
- 直し方：subprocess.run を monkeypatch して引数（stdin is DEVNULL・stderr is STDOUT・win32 なら creationflags & CREATE_NO_WINDOW）を確かめる。本物の子に b'\xff\xfe' を書かせ U+FFFD を含む出力と終了コードが戻ることを確かめる

## MINOR
- cli.py:369-391 の role=exec 側の配線（run_autorun に絶対パスの config と subprocess_runner(cwd=...) を渡す）を通るテストが無い
- cli.py:1-4 の docstring の実装済みコマンドの列挙に autorun が無い
- _run_autorun が _add_today_args と _today_jcd の間にあり today の補助関数が分かれている。遅延 import の理由のコメントが無い
- autorun.py:671-673：races が無いとき --plan が準備・STOP の有無を出さない（prepare 前に STOP を確かめられない）
- ops/register_autorun_task.ps1:28-34：-StartDate が今日で 05:40 を過ぎて登録すると StartWhenAvailable で直後に起動しうる（過去の日時は拒否か警告）。既定の「翌日」は 0〜05:40 の登録でその日の朝を飛ばす
- test_child_python_prefers_console_python が引数を省いた経路（sys.executable）を見ていない

## 確認できなかったこと
- タスクスケジューラからの起動（stdout None・LastTaskResult・Stop-ScheduledTask で子が残るか）→ W3
- CREATE_NO_WINDOW の子が 7-Zip を起動したときのウィンドウ（lzh.py:161 は creationflags なし）
- prepare のタイムアウト時の 7-Zip の孫プロセス
