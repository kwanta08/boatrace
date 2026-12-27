（W0 implementer opus/medium の返事の要旨を本体が写した）

STATUS: DONE — コミット 1b73cd0（worktree、ブランチ s28-decay-shadow-wip）。plan r2・r2.1 の変更点はすべて反映済み

## ファイル（新規だけ。既存のテストと boatev/ は変えていない）
- tests/decay_helpers.py（382 行）：合成データの道具。Race（1 レースの場面）から bets_log・odds_t5（betslog）、probs（shadow.probs_rows）・snapshots、processed の odds_win（final）・races・results・payouts を作る。役の艇は betting.select_candidate で決める。write_day はファイル、day_records は decay.DayRecords を直接作る
- tests/test_decay.py（884 行）：定数・帯・m2_cell、観測（役の艇は bets_log・ほかは probs・古い probs は使わない・probs の無いレースで odds_t5 に無い艇は出ない）、除外の順（r2）、分布（3 母集団・帯の境目・T-2・除外件数）、C5 推定と validate_params の拒否 11 通り・l_hat、C4 M0 と本判定の一致（同点・rules_json・p_min・上限・1 倍）・M1/M2、C3（probs の無いレース・late・no_close_time・no_rules・締切 1 秒前・引数に確定オッズ・成績が無い・settle_rows 前後と精算の列の任意の値で同じ・EV の計算し直し）、C8 採点の状態の順と払戻、C9 集計（日の集合・races・scored だけの平均・欠測率の max・last_settled_at_creation・整合の不一致）・昇格条件が全部真になる 120 レース
- tests/test_decay_cli.py（581 行）：C1（全コマンドの前後で decay/ とロックの外のファイルのバイトが同じ）、C5・C6（版の JSON・次の版数・v1 のバイトと mtime・official の候補不足・未精算・今日を含む期間は 1・同じ版は DecayError・検査落ちと select の版数も数える・allow_incomplete）、--update（select・scored の列と型・1 行目・select を書き直さない・版を推定し直さない・版を足すと v2 の行だけ増える・版が無ければ M0 だけ・STOP・ロック）、C3（確定オッズ・成績のファイルが有る・無い・違うで select が同じ）、C7（1 回だけ・select より前・一部の確定オッズ・成績の無い日では作らない・50 件未満で延長）、C11（status は読まず書かない・report の既定に今日を含めない・対象なし 0・読めない 1・CLI の配線・終了 2・130）
- tests/test_autorun_decay.py（196 行）：C2。test_autorun の World・偽の runner で run_day(decay=False) と比べる。段は最後に 1 回・引数と 600 秒・段より前の子・時刻・ログ・[異常]・終了コード・最後の 2 行が同じ・失敗（1・2・タイムアウト・例外）は 1 行・decay の STOP・打ち切り・起動時の STOP・レース中の STOP・weekly の後の autorun の STOP（r2、行も出ない）
- tests/test_decay_real.py（102 行）：C10。tests/fixtures/real/decay/data/（無ければ skip）で plan 2.6 の値、run_report の JSON が distribution と一致、12/26 の M0 の不一致 0

## 赤（本体の再実行、logs/w0-red.txt・w0-existing.txt）
- 新しい 4 ファイル：11 failed・66 errors・0 passed（errors は autouse の fixture の「boatev.decay が無い」、failed は run_day の decay 引数・KIND_DECAY が無い）
- 既存：1,893 passed・36 skipped（ベースラインと同じ）。ruff 2 本 exit 0

## 仮決め（api の曖昧な所）
1. --update の 1 行目は `シャドー採点 {now.date().isoformat()}: `
2. 「summary.txt の先頭」は最初の 3 行
3. report の JSON の days は精算済みの日を含めばよい（部分集合）。未精算は unsettled、今日はどちらにも出ない
4. CLI は decay.run_* をモジュールの属性として呼び、start・end・json_path・official・allow_incomplete をキーワードで渡す
5. 特払いのレースの K の艇は tokubarai・refund・100（resolve_win_payout_yen は K/F/L の返還が先）
6. 推定期間後の判定は版の last_settled_at_creation
7. C1 の「本判定のモジュールに差分なし」は git diff で確かめる（テストにしていない）

## 範囲外で気づいたこと
- W3 で run_day(decay=True) を既定にすると tests/test_autorun.py の子の並びを比べるテスト（test_morning_order_with_yesterday_rows・test_weekly_steps_at_end_of_day・test_snapshot_children_around_main_judgement など）が decay の子で落ちる。World.run_day は snapshots しか渡さず、FakeRunner.main_calls は weekly しか除かない → W3 で既存のテストの道具の手直しが要る
- 実データの C4 は 12/26 だけ（fixture に 12/27 が無い）
