# W1b 報告（implementer opus/medium の返事（英語）を本体が要約して写した）

STATUS: DONE。スナップショット 87158c8（W1b の前は 4fe686e）。本体の再実行：ruff 2 本緑、全体 1,553 passed / 65 skipped（skip は worktree に無い tests/fixtures/real）。implementer の全体実行では test_today の 1 本が blend.json の os.replace で PermissionError（単体では通過、s06・s23 と同じ Temp の一過性）

## 変更
- boatev/weekly.py：W1a の上に I/O。パス・weekly.lock（fetch._try_lock の形）・weeks.json（ISO 文字列、read_weeks で date/datetime に戻し、鍵・型・月曜・順序・規則を検査）・bets/<日>.parquet（ROW_COLUMNS の固定スキーマ、read_day で列・型・日付・race_id の重複を検査）・精算（未精算の買いの行だけ settle_rows、placed_payout_yen を落とす、parse.read_processed だけ）・--update と --status が同じ手順（2.6 の 2〜5）を使い、--update は保存、--status はメモリの中で今日も含める・時刻は now から（マイクロ秒を落とす）・終了 0/1/2/130・W1a 評価の参考 1〜3
- boatev/cli.py：サブコマンド weekly（排他・必須、設定の誤り 2、Ctrl-C 130、role の検査なし、遅延 import）
- tests/test_cli.py：NAMES・IMPLEMENTED の期待値に "weekly" を足した（COMMANDS に足すのが W1b の仕事で、2 本のテストは一覧を完全一致で比べるため）
- tests/test_weekly_io.py（新規、36 本）：パス・weeks.json の往復・スキーマ・壊れたファイル・ロック・読めない bets_log の日で止まる・精算の再試行・2 回目の --update は何も書かない・--status の close_time 無し・CLI の遅延 import・W1a 参考 1〜3

## 仮決め
1. --update が今日の週を確定するのは、その週に本判定の bets_log があるときだけ（手で月曜の朝に動かして、月曜の行を書く前に確定しないように）。--status は常に「見込み」で計算。start_record（最初の週）は今日の週を bets_log 無しでも候補にする（W1a のまま）
2. 精算で成績・確定オッズが読めなければ終了 1、行は未精算のまま、その回は新しい週を確定しない（確定済みの週の日の再生と保存は進む）
3. 壊れた weeks.json・bets は何も書かずに終了 1（退避して --update で作り直す案内）。壊れたファイルは上書きしない
4. --status の終了コード：入力・記録の誤りは表示できる分を出して 1。未開始で誤りなしは案内で 0
5. 締切予定 + 15 分前の当日のレース（と close_time の無い行）は、一覧だけでなく週の累計・今日の損失・今の仮想残高からも外し、その旨を表示（合計から金額を逆算させない）
6. 「週初めの仮想残高（<月曜> の日付で balance.csv に書く値）」は確定済みでも見込みでも今週の週初めの残高。月曜より前に未精算があれば「（未精算 n 件を損失として数えている）」
7. 表示：「場 04 1R（締切予定 10:30）：仮想の賭け金 600 円・4 号艇」。本判定の「買い：N 号艇」の形は使わない
8. BettingRules.from_config の ValueError は設定の誤り（終了 2）

## W1a 評価の参考 1〜3
1. 日付・残高の正規表現を re.ASCII に（ASCII 以外の数字は形の誤り）。メモの検査だけはどの文字体系の数字も拾う（`50,٠٠٠` を通さないため）
2. int() の前に桁数で弾く（範囲の誤り「N 桁」、行番号つき）
3. メモが「- か + の直後に数字」で始まる行も桁区切りの誤り（全角 －０００ も NFKC 後に）。`-メモ`・`+ 入金` は可

## 範囲外
- boatev.weekly の import は betslog → backtest 経由で lightgbm を読む（W1a から。plan は today の import だけを禁じている）
