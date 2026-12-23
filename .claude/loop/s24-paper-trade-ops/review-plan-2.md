# review-plan-2（plan revision 2）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 前周の解消状況
- MAJOR-1（内部エラーの記録・終了コード）：解消（A17・A7・A3・A8 とテスト）
- MAJOR-2（実行モードの通し・本物の子の結合テスト）：解消（A10 の test_child_argvs_accepted_by_cli_parser・test_run_day_with_real_children、W3-3 の 22:55 以降の通し）
- MAJOR-3（朝の精算の再試行）：解消（A1・仮決め 4、合計 4 回まで）
- 前周 MINOR：ほぼ解消（W4a のツールの自動テストだけ残る）

## MINOR（参考）
1. 朝の段で終了 1 以外（タイムアウト None・想定外のコード）の扱いが未定。1 と同じに扱うと 1 文とテスト 1 件
2. W4a のツールに自動テストが無い（前周からの残り）
3. 前々日以前の未精算は自動で拾わない → §7 に「--status の未精算を見て手で --settle --date」
4. A11 の担保欄（一時タスクで --plan・pythonw の --plan 出力）が W3 の手順（W3-2 は直接、pythonw の確認は W3-3）と食い違う
5. 1 レースの想定外の例外でその日が終了 5 で止まる → レース単位で捕まえて failed に数える案

## 確認できなかったこと（要約）
- pythonw 親 × CREATE_NO_WINDOW × タイムアウトの組み合わせ（W3-3 で確かめる）
- Interactive ログオンの夜間再起動後の挙動（要判断）
- 一時タスクの LastTaskResult に 1・4・5 がそのまま出るか（W3-3）
- 確認済み：日中に page ロックを取る既存タスクは無い／K(D−1) は前日 23 時前後／download は today−1 以降を取り直す（W3-3 の部分版 K(12/23) は W4b で上書き）／odds_win・raw/pages/odds の 20261223 は未作成／msvcrt のロックはプロセス終了で解放

## 本体の対応（revision 3）
- MINOR-1：A1 に「朝の段のタイムアウト・想定外のコードは終了 1 と同じ」、テスト test_morning_timeout_treated_as_failure
- MINOR-2：既知の妥協に（ツールは tested な settle_rows・summarize_day・_read_outcomes・_read_final_odds を呼ぶだけ。コード評価で見てもらう）
- MINOR-3：§7 に追記
- MINOR-4：A11 の担保欄を W3 に合わせた
- MINOR-5：採用。1 レースの試行中の想定外の例外は捕まえてトレースバックを [異常] で書き、そのレースは failed（連続の打ち切りに数える）。テスト test_exception_in_one_race_does_not_stop_others
