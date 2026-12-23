# review-code-W2-2（W2 修正後）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 前周の解消状況
- MAJOR（CREATE_NO_WINDOW・stdin=DEVNULL・不正なバイトの置換のテスト）：解消。test_subprocess_runner_run_arguments（subprocess.run を差し替えて引数を確認、linux では creationflags なし）・test_subprocess_runner_replaces_invalid_utf8（本物の子が b'a\xff\xfeb' → U+FFFD・終了コード 4）。どの行を消してもテストが落ちることを reviewer が確認
- MINOR 6 件：すべて解消（exec 側の配線のテスト・docstring・関数の位置と遅延 import のコメント・races が無いときの --plan の準備/STOP・ops スクリプトの既定と過去日時の拒否・child_python の既定経路のテスト）

## 受入基準
A9・A10・A11（中身）・A14（spec）・today.py:922：満たす。reviewer が --plan を手で実行（14 場 168 R・準備 未・STOP なし・終了 0、data/today は作られない）

## MINOR
- ops スクリプトの -StartDate の既定が plan の「翌日」と違う（「次に来る -At の時刻」。前周の MINOR を受けた変更で妥当）→ report の変更に 1 行
- test_run_day_with_real_children は 0 時をまたぐと不安定になりうる（受け入れた設計）

## 確認できなかったこと
- タスクスケジューラから起動したときの挙動（W3）
- タイムアウトで子を kill したときの 7-Zip の孫（実機未確認）
- W1 部分が APPROVE 後に変わっていないか（未追跡で diff 不可。W2 の範囲と run_day・run_autorun の周りだけ読んだ）
