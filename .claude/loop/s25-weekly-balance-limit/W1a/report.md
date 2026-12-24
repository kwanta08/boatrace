# W1a 報告（implementer opus/medium の返事を本体が写した）

STATUS: DONE。boatev/weekly.py（純粋部分、621 行）、tests/test_weekly_unit.py（128 本）。スナップショット 4fe686e（W1a の前は 72bb895）
検証：ruff 2 本緑、test_weekly_unit 128 passed（本体の再実行で同じ）。全体 1 回：29 failed（受入テスト：test_weekly 27 本は input_path が無い・test_cli A19・A20。いずれも W1b 待ち）/ 1488 passed / 65 skipped（worktree に tests/fixtures/real が無い）

## W1b への引き継ぎ（作った関数）
例外：
- BalanceInputError(errors)：.errors は (行番号 | None, 理由) のタプル。str() は 1 件 1 行の "N 行目: 理由"。桁区切りの理由に「桁区切り」。UTF-8 で読めないときは行番号 None
- WeeklyDataError：本判定の行の日付違い、compute_stake_yen の ValueError、円の値の不正（2.6 の「データの誤り」）

入力ファイル（2.3）：
- parse_balance_bytes(raw: bytes) -> list[BalanceEntry]（decode_balance(raw) -> str（utf-8-sig）と parse_balance_text(text) をつないだもの）
- BalanceEntry(date, balance_yen, line_no)（frozen、ファイルの順。同じ日付・未来の日付の行も残す）
- usable_entries(entries, today) -> dict[date, BalanceEntry]（today 以前、日付ごとに後の行が勝つ、日付の昇順）

日付・金額：week_start_of(day)、floor100(x, unit_yen=100)、weekly_cap_yen(start_balance_yen, unit_yen)、daily_stop_yen(cap_yen)

週の確定（2.4）：
- start_record(entries, log_days, today, rules, now) -> dict | None：weeks.json が空のとき。log_days は本判定の bets_log がある日（today 以降は無視）。rules は BettingRules.from_config(cfg)
- determine_week(week_start, entries, weeks, weekly_rows, today, rules, now) -> dict：2 週目以降。weeks は確定済みを古い順（空でない）、P = weeks[-1]。week_start が P 以前・月曜でない・today より後は ValueError。weekly_rows は保存済みの週次の行（アンカーの日付以上・M 未満を数える）。入力の誤りがあるときは呼ばない（2.6 の手順 1 で覚えて 4・5 で止める）
- 週の記録は WEEK_KEYS の順の dict（日付は date、determined_at は now の datetime、円は int、week_cap_fraction・daily_stop_fraction は "0.10"/"0.15"、kelly・bet_cap_fraction は float）。JSON への変換と読むときの date への戻しは W1b
- record_start(weeks) -> date | None、week_of(weeks, day) -> dict | None、week_rules(week) -> BettingRules

日の再生（2.2・2.5）：
- day_start_state(week, weekly_rows, day) -> (bankroll_yen, week_spent_yen)
- replay_day(day, main_rows, week, *, bankroll_yen, week_spent_yen, processed_at) -> list[dict]：ROW_COLUMNS の順、並びは betslog._order_key。精算の列（SETTLEMENT_COLUMNS）は None のまま（W1b が埋める）。processed_at は now から。範囲外の日は ValueError

損益：row_pnl(row)、row_spent(row)、pnl_between(rows, start, end)、spent_between(rows, start, end)（start 以上・end 未満、payout_yen が None なら −stake）
その他の定数：WEEKLY_SKIP_REASONS、BASES、BALANCE_MAX_YEN、MSG_THOUSANDS、MSG_UTF8

## 仮決めした点
1. daily_stop_yen は週上限 × 0.15 を切り上げた整数円（週上限が 100 円単位なら割り切れる。0〜19,900 の全件で確認）
2. 候補艇はあるのに p_final・odds_at_bet が null/NaN の行は no_candidate、その行の candidate_boat・p_final・odds_at_bet・ev も null
3. kelly_f は賭け金を計算した行（買いと below_min_unit）だけ
4. 資金が 0 以下なら compute_stake_yen に max(0, bankroll) を渡す（below_min_unit）。行の bankroll_yen は計算したままの値
5. 入力の細部：見出しの date は大小文字を問わない。日付の区切りは - か / のどちらかに揃える。残高と「円」の間の空白は可。+5・5.5・空はエラー。日付の形の誤り → 桁区切り → 残高の形の順に検査
6. 記録の開始で入力が日曜の日付なら、その週の日曜から始まる（2.4 をそのまま当てはめた）
