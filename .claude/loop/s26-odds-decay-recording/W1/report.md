STATUS: DONE（W1 implementer opus/medium。返事の全文から本体が写した）

## 変更
- boatev/shadow.py（新規）：定数・SCHEMAS（plan 2.2 の列順、時刻は betslog.TS_TYPE、close_time は time32(ms)）・パス・shadow_lock（log_lock と同じ作り）・read_day（無ければ []、壊れていれば ShadowError）・書き込みの共通処理（スキーマ外の列・整数・race_id と日付・キーの null と重複を検査、NaN は null、betslog._replace_atomic）・write_probs（そのレースだけ置き換え）・record_snapshot（ok は上書きしない、欠測は ok で置き換え、欠測は欠測を置き換えない）・write_final（作り直し）・missing_rows・probs_rows・final_rows（純粋、配列は読むだけ、ev は Decimal）・check_order・day_report / DayReport.text()
- boatev/today.py（3 か所）：①`_race_locked` → `_decide_and_record` に odds_page= でファイル名を渡す（today_page_path を同じ引数で呼んで作り直す）②`_decide_and_record`：ロックのブロック成功の後、表示の前に `shadow.write_probs(..., shadow.probs_rows(...))`、except Exception → `[記録拡張] 全艇の記録を書けなかった（本判定は記録済み）: …` ③`run_settle`：精算のロックのブロックの後、確定オッズが 1 件以上なら `shadow.write_final(..., shadow.final_rows(...))`、失敗は `[記録拡張] …（本判定の精算は記録済み）…`。import に shadow

## 検証（implementer）
- ruff 2 本緑（415 files）。pytest：test_shadow.py 31 件すべて通過。赤は test_snapshot.py 全件（W2）・test_autorun の s26 追加 10 関数（W3）・test_cli の s26 追加 5 関数（W2・W3）だけ

## 仮決めした点
1. probs の odds_page はファイル名だけ
2. probs のレース・判定・decided_at・モデル版数は書いた bets_log の行（row）から取る
3. final：probs があれば p_final はそこから（p_source=probs）、無ければ買い・候補艇だけ bets_log、p_final が null の艇は p_source も null、確定オッズが 0.0 以下・無い艇は final_state=none・final_odds null、joined_at は settled_at
4. day_report：読めない表は空として数え errors に残し text() に「読めない: …」。ShadowError・BetsLogError・OSError・ArrowException 以外は呼ぶ側に任せる。締切は bets_log と snapshots の close_time から
5. check_order：T-10・T-5・T-2 の全組（T-5 が無いときも T-10 < T-2）
6. record_snapshot は行が 1 つの (race_id, label, status) にそろっていなければ ShadowError

## 確認できなかったこと
- unlisted は合成ページで試せていない
- 本番の記録のリプレイは本体の作業
