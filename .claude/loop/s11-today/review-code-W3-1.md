# review-code-W3-1（code-reviewer、model fable、W3 tree 91691e9..d11d9cc）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

確認済み：budget_state は plan §2-11 どおり（推奨累計 10,000 円で monthly_budget_exhausted、9,900 円なら 100 円、当日の未精算 1,000 円で daily_stop_loss を decide_bet で確認）。ロックは別プロセスから取れない。ミューテーション 20 件中 19 件検出。長期取得が読む 8 モジュールは無変更。

## 指摘
### [MAJOR] 1. bets_log の書き込みが fsync なしで、OS の異常終了では前の版も新しい版も残らないことがある
- betslog.py:263-272（_replace_atomic）、:291（pq.write_table(t, tmp) の直後に os.replace）
- 1 日 1 ファイルを --race・--record・--settle のたびに丸ごと書き直すので、その日の実購入額の記録ごと失う。同じリポジトリの消せない出力は fsync してから置き換えている（model.py:462-466、blend.py:453、backtest.py:1256、backtest_report.py:868）
- 選択肢：(a) 一時ファイルを開いて pq.write_table(t, f) → flush → os.fsync → 閉じてから os.replace、呼び出し順のテスト (b) 既知の妥協

### [MAJOR] 2. --record が投票済みの記録を黙って上書きし、前の額がどこにも残らない
- today.py:790-792（無条件の上書き）、:811（表示は新しい値だけ）、tests/test_today.py:762-765
- レース番号の打ち間違いで実際の購入額が 0 になりうる（終了 0）。0 にした後は placed=False なので --race のやり直しで判定の行ごと置き換えられる
- 選択肢：(a) 既に記録がある行を変えるときは「前の記録：投票 300 円（12:00）→ 0 円に置き換えた」と表示しテストで固定 (b) placed=True の行の変更は明示の指定があるときだけ (c) 既知の妥協

## 件数に数えない所見（W4・W5 への申し送り）
- write_day の検証が読む側（budget_state）より緩い：「買いで stake 0」「stake −100」「race_id と合わない jcd・rno」を受け付け、入ると budget_state が BetsLogError でその月の --status・--record・--race がすべて終了 1
- _placed_payout は行の win_payout_per100 だけを見る：result="hit" で win_payout_per100 が null の行は実購入の払戻が黙って 0。W5 の settle は的中の行に必ずこの列を書く
- 書き込み後の集計失敗の表示（today.py:814）：書き込みは成功しているのに「bets_log を更新できない」と終了 1
- 使われていない関数 today.py:703 _month_status_now
- run_record(date=datetime) は TypeError がそのまま出る（W6 の CLI が date を渡すなら起きない）

## 確認できなかったこと
- 全スイートの再実行、停電での実際のファイル状態、Mac でのロック、os.replace の失敗の再現、read_all の所要時間
- 見送りのレースや --race を通していないレースで実際に買った分は記録できず実購入の安全柵にも入らない（plan §2-12 の承認済み決定）。spec「全ベットの収支ログを残す」との関係を ROADMAP に書く

## 本体による根拠の確認
- 1：betslog.py:263-291 で write(tmp) の直後に os.replace、fsync なしを確認。事実どおり。(a) を採る
- 2：today.py:790-792 で既存の placed を確認せず上書き、表示は新しい値だけを確認。事実どおり。(a) を採る（訂正の口を残し、前の記録を表示）
- 所見のうち write_day の検証の強化・書き込み後の表示の修正・未使用関数の削除も W3 の範囲の小さな修正として同時に直す
