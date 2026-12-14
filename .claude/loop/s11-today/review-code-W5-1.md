# review-code-W5-1（code-reviewer、model fable、W5 tree 10b064a..8ba48c1）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

作業ツリーは 8ba48c1 と一致。lint 2 本緑、全スイート 1131 passed / 1 skipped を再実行で確認。ミューテーション 43 種（Temp のコピー）のうち 37 種を W5 のテストが検出、生存 5 種、未適用 1 種（書き直して検出を確認）。

## 受入基準の対応（要約）
- 成績 K を既存の取得基盤で取り込む（run_download(D, D, pace_edges=True) → run_parse(D, D)、ページは取らない）：test_settle_downloads_and_parses_target_day → 可
- 払戻は resolve_win_payout_yen をそのまま、推奨額と実購入額の 2 回：test_settle_rows_uses_resolve_win_payout ほか → 可
- 結果なし・1 着なしは未精算で残し終了 1、再実行で精算 → 可
- 確定オッズは odds_win の final を読むだけ。無ければ null・コマンド表示・終了 0 → 可
- 日次収支と「T-5 − 確定」の集計 → 可
- 当日以降は終了 2、他の日と odds_t5 を変えない、130 / 2 の伝播、やり直し → 可
- 守るべき点 (1) 的中の行に必ず win_payout_per100、(2) 買い目の艇の T-5 は odds_at_bet → 可
- CLI の入口・実サンプル E2E → W6 の範囲

## 実装者の仮決め（すべて妥当）
- 未精算の理由 4 種：no_payout が無いと 1 着なのに単勝払戻が欠けた行が払戻 0 の外れで確定する（backtest も同じ状況を BacktestDataError にしている、backtest.py:662-666）。no_result_row は parse が 6 艇そろわないレースを弾くので実データでは到達しない防御
- 中止は成績行が無くても返還：合成 K を run_parse に通して確認（04 場 8R の中止、20 場の全 R 中止が返還）
- 行が無ければ K を取らずに終了 0 / 日次収支は精算済みだけ（表示に「精算 n / 未精算 m」）/ backtest の非公開名を読む（前例あり：backtest → train._PeriodData、betslog → fetch._try_lock）

## 確認できなかったこと
- 実データの K の特払・不成立・返還の表記（未対応の表記は parse がその日ごとエラーにし、その日の買いは全部 no_results で終了 1。安全側だが、パーサーを直すまでその日は精算できない）
- 別プロセスとの実際の競合（ロック外の read_day と別端末の os.replace）、OS ロックの実挙動
- 実行PCでの通し（K(D) の公開時刻と 404、確定オッズを後から埋める再実行）
- CLI 経由の表示：「−」「≥」は cp932 に無いので、リダイレクト時は「?」になる（cli.py の reconfigure(errors="replace") で落ちはしない）

## 件数に数えない所見
- 生存変異：download 終了 1 で警告して続ける分岐、parse エラーで続ける分岐は早期 return に変えても全テストが通る。未精算の行に final_odds を書く挙動、snapshot == "final" の絞り込み、EV の境界（>= と >）、ロック内での読み直しも未固定
- W6：実サンプルが無い環境でも parse → settle の境界（canceled が K 無しで null、中止は results 行なし、status の値）を通すコミット済みテストが無い。tests/fixtures/parse/{B,K}260115.TXT を run_parse に通して run_settle する合成 E2E を 1 本足す（手元の試行で的中 1・外れ 2・返還 5）
- W6：betslog が backtest（lightgbm など）をモジュール先頭で読むようになった。test_cli_does_not_import_today_at_module_load で boatev.betslog・boatev.backtest も sys.modules に無いことを見る
- ROADMAP：当月の過去日の未精算は --status に出ない（today.py:667-683。当日と前月以前だけ）。settle を 1 日飛ばすと資金が低く出続け、気付く手段が無い
- ROADMAP：恒久的に精算できない行（不成立、K に場が無い）は --settle --date D が毎回終了 1、手動で確定する口が無い
- ROADMAP：確定オッズ欠落の案内は、T-5 の後に欠場した艇が 1 艇でもあると odds_win があっても毎回出る
- 細かい点：betslog.py:128 のスキーマのコメントが 2 種のまま／SNAPSHOT_FINAL は backtest.FINAL_SNAPSHOT と重複／_unsettled_reason の status 検査は冗長／的中・返還の件数は推奨ベースだけ（実購入ベースは件数・賭け金・払戻・収支・回収率）

## 本体の判断
- APPROVE。所見のうち次を W6 に含める：合成 B/K の parse → settle E2E、遅延 import の検査拡張、--status に当月の過去日の未精算件数を出す（§2-11 の「前月の未精算の件数」と同じ扱いを当月の過去日にも）、download 終了 1・parse エラーで続ける分岐のテスト、betslog.py:128 のコメント
- 残りの所見（手動で確定する口、確定オッズ欠落の案内、cp932 の表示、実データの K の表記）は ROADMAP の申し送りへ
