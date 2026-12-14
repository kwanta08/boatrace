# review-code-W4-1（code-reviewer、model fable、W4 tree e39aff4..39f882e）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

run_race 本体に受入基準を外す欠陥は無し。MAJOR 2 件はどちらも、いまのコードは正しいが 1 行の退行をテストが検出しない箇所。today.py へのミューテーション 30 種のうち 24 種を W4 のテストが検出、6 種生存（2 種が下の MAJOR、4 種は実質等価）。

## 受入基準の対応（要約）
- 1c 運用側に上限外しが漏れない：today.py:1329-1340（BettingRules.from_config → budget_state → decide_bet → apply_bet）。test_race_respects_monthly_cap・_daily_stop_loss → 充足
- 3 直前情報 → オッズを 1 回ずつ・3 秒間隔（起動またぎ・失敗時も）：today.py:1202・:1206-1212・:1261-1267。間隔のテスト群と失敗系 3 本の assert_released_after_interval（7 種の変異を検出）→ 充足
- 3 モデルの組の照合・p・q・p*・EV・賭け金・見送り → 充足
- 3 締切 5 分前オッズの記録：today.py:1316-1326・:1359-1361。テストは単一レースだけ → 実装は充足、テスト不足（MAJOR 1）
- 3 取得前の失敗・締切時オッズ・HTTP・title・パースは記録なし → 充足
- 3 保存先を長期取得と分ける → 充足
- 4（W4 分）判定の追記・やり直し・予算の行：やり直し時の予算はテスト不足（MAJOR 2）
- W3 からの申し送り 2 項目（当日の日付で書く、write_day 経由）は守られている

## 指摘
### [MAJOR] 1. 同じ日の 2 レース目で 1 レース目の odds_t5 が消えても、どのテストも落ちない
- tests/test_today.py:1224-1232（test_consecutive_races_keep_page_interval）、:1352（test_race_records_t5_odds）。実装は boatev/today.py:1360
- odds_t5 は 1 日 1 ファイルで取り直せない記録。テストは 2 レース実行後に bets_log の race_id だけを見ている
- 失敗の示し方：today.py:1360 を `new_t5 = t5_rows` に変えても -k race は 34 passed。2 レース実行後に odds_t5 の race_id が {"202601150403", "202601152003"}・12 行であることを確かめるテストは現行で通り、この変異で落ちる
- 選択肢：(a) test_consecutive_races_keep_page_interval の末尾にその assert (b) test_race_records_t5_odds に別レースの odds_t5 を先に置いて残ることを確かめる節

### [MAJOR] 2. やり直しで自分の前の判定を予算に数えないこと（exclude_race_id）がテストで固定されていない
- tests/test_today.py:1567-1596（test_race_rerun_replaces_unplaced_and_keeps_placed）。実装は boatev/today.py:1329
- 外れると、やり直しのたびに前の自分の推奨額が月の累計と当日の損失に二重に入り、賭け金が下がるか daily_stop_loss の見送りに変わる
- 失敗の示し方：exclude_race_id=rid を消しても -k race は 34 passed。当日の別レースの未精算 800 円を置いて同じレースを同じオッズで 2 回実行し、2 回目の (decision, stake, bankroll_yen) が 1 回目と同じ（100 円・資金 9,200）ことを確かめるテストは現行で通り、変異で落ちる（資金 9,100）
- 選択肢：(a) 上のテストを足す (b) 別レースの未精算を 900 円にして daily_stop_loss に変わらないことで固定

## 確認できなかったこと
- 締切前の実ページの形（tab4_time の表記、発売直後の 0.0 表示、欠場の出方、直前情報の気象の時点表記）。実スモークは plan どおり未実施
- 既定の time.monotonic・time.sleep での実時間の間隔と別プロセス間の OS ロック、Mac の flock
- 作業ツリーそのものでの全スイート（一時コピーで実行）、W1〜W3 の範囲の再評価

## 件数に数えない所見
- W5：買い目の艇の T-5 オッズは bets_log.odds_at_bet を使う。odds_t5 → bets_log の 2 ファイル書き込みは 1 つの取引ではなく、やり直しで bets_log の書き込みだけ失敗すると odds_t5 は新、bets_log は旧のまま（表示はどちらが書けたかを出さない）
- W6 / ROADMAP：表示後の 3 秒待ちの間に Ctrl-C すると、記録済みなのに「中断した。締切前なら再実行する」で終了 130（today.py:1171-1172）。再実行は 2 件の余分な取得になる
- bets_log の異常（今日より後の日付の行、過去の日のファイル破損、log_lock の競合）は 2 件の取得の後でしか分からない。取得前の検査は当日の read_day だけ（today.py:1138-1146）。page ロックの前に read_all と budget_state を一度通せば取得前に止められる
- --race の Ctrl-C（終了 130）のテストが無い（実行して 130・記録なし・待たずにロック解放を確認、plan §9-1 どおり）
- 実質等価として数えなかった生存変異 4 種：apply_bet の呼び出し削除、looks_like_page の無効化、decide_bet に mask を渡さない、内側の KeyboardInterrupt 節の削除
- 軽微：_RaceClock の起点は run_race の開始時刻だが単調時計の基準はモデル読み込みの後（today.py:1163）。fetched_at・decided_at・ページのファイル名がモデル読み込みの時間だけ早くなる
- 運用（report / ROADMAP）：長期取得の実行中は --race が毎回「ロック中」で終了 1。ペーパートレードの開始は長期取得の終了か停止の後

## 本体による根拠の確認
- 1：today.py:1359-1360 で odds_t5 を当レース以外の既存行＋新しい行で書くことを確認。test_consecutive_races_keep_page_interval（test_today.py:1224-1232）は bets_log の race_id しか見ていない。事実どおり。(a) を採る（(b) も小さいので併せてよい）
- 2：today.py:1329 で exclude_race_id=rid を渡すこと、test_race_rerun_replaces_unplaced_and_keeps_placed（:1567-1596）が decision と odds_t5 しか見ないことを確認。事実どおり。(a) を採る
- 所見のうち次の 4 つを W4 の範囲の小さな修正として同時に直す：
  1. 取得前（page ロックの前）に bets_log 全体の read_all と budget_state を一度通し、異常なら要求 0 件で終了 1（テストで固定：今日より後の日付の行・過去の日のファイル破損）
  2. 記録の後（表示後の待ち）の Ctrl-C は「記録済み」と分かる文言にする（再実行を促さない。終了コードは 130 のまま）
  3. --race の Ctrl-C のテスト（取得中：130・記録なし・待たずにロック解放／記録後：130・記録は残る・文言）
  4. 時刻の起点（_RaceClock の壁時計と単調時計の基準を同じ時点で取る）
- W5 への申し送り（odds_at_bet を使う）と運用の所見は state.md と ROADMAP へ
