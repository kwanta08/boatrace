# review-plan-1（plan revision 1）

VERDICT: REVISE（BLOCKER 0 / MAJOR 3）

## MAJOR-1 autorun 自身の想定外の例外が記録されず、終了コード 1 が「異常あり」と区別できない
- pythonw では stdout/stderr が None で、捕まえていない例外のトレースバックが残らない。run_day を包む例外処理・ログへの書き出し・ログに書けないときの退避先が plan に無い。テストも無い
- 二重起動（A7）も 1。「レースが取れなかった」「autorun が壊れた」「二重起動」が同じ値
- betslog.read_day の BetsLogError（A3 の試行直前）、parse.read_processed の pyarrow 例外の扱いが未定
- 選択肢：外側で例外を捕まえて [異常] とトレースバックを day ログへ（書けなければ別の場所）、内部エラー・二重起動に別の終了コード、test_unexpected_exception_logged と bets_log が読めないときのテスト

## MAJOR-2 実行モードを本番開始前に一度も最後まで通さない。本物の CLI の子を起動する結合テストも無い
- run_day × subprocess_runner、child_python、argv を本物の cli.main が受け付けるか（未知の引数は parser.error で終了 2、cli.py:697-699）、pythonw 下の .lock・ログ・CREATE_NO_WINDOW が 12/24 に初めて組み合わさる
- 選択肢：(a) 本物の subprocess_runner で run_day を回す結合テスト（prepared あり・締切は全部過去 → 子は today --status だけ）(b) 12/23 の全レースの締切後に実行モードを 1 回動かす（bets_log は作られない。prepared/・autorun/ が残るので A12 を読み替える）(c) STOP を置いて実行モード

## MAJOR-3 朝の --settle が終了 1 でも再試行せずにレースへ進む（spec :238「精算はその日の最初の --race より前に済ませる」）
- run_settle は取得失敗でも終了 1 になりうる（today.py:1700-1703 → 1752-1765）。一時的な失敗で進めば全判定が低い資金で記録され直せない
- 選択肢：(a) settle にも上限付きの再試行 (b) 要判断に。どちらでも test_settle_failure_* を足す

## MINOR
- A9 の「test_cli.py の既存のテストが通る」は不成立（NAMES・IMPLEMENTED は完全一致）。更新が前提と書く
- §1-3 の :1238-1240 は実際は today.py:1247-1249
- W4a のツールに自動テストが無い
- pythonw の親から子を起動するときは stdin=DEVNULL を明示
- spec の書き換えは brief に明示が無い。report で知らせる

## 確認できなかったこと（要約）
- 当日の締切変更への追従（autorun・run_race とも朝の races の close_time）。report の発見か要判断に
- Interactive ログオンでの夜間再起動後の挙動（§3-10 で要判断）
- ops スクリプト実行時の ExecutionPolicy（本体確認：CurrentUser RemoteSigned・Process Bypass。-ExecutionPolicy Bypass で実行する）

## 本体の確認（指摘の根拠の実在）
- cli.py:695-699 の parse_known_args → unknown で parser.error を確認
- today.py:1247-1249 の placed=True の拒否を確認
- tests/test_cli.py:10-25・37-55 の完全一致比較を確認
- Get-ExecutionPolicy -List：CurrentUser RemoteSigned
