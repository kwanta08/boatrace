# review-code-all-1（全体差分、結合レベル）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0 / MINOR 4）

- A1〜A11・A14・A15・A17 満たす。A12（W3-4）・A13（W4b）は未着手（範囲外として扱う。コミット #1 の範囲に限った APPROVE）
- 記録と実装の一致：定数・子のタイムアウト・終了コード・ファイルの場所が report・ROADMAP・spec・ps1 のコメント・ADR 0046/0047 と一致。spec の「手順1・2・4」と ROADMAP の「手順 2・3・6」は別の一覧の番号で中身は同じ
- 登録したタスクと CLI の前提（絶対パスの --config・cwd・config の相対パスの解決・role exec・pythonw→python.exe）が噛み合う
- 12/24 05:40 の流れをコードで追跡：12/23 の bets_log 無し → settle 終了 0・odds/pageparse を飛ばす → prepare → races → 初回 08:28 前後。race_id の形は parse_b と betslog.race_id_of で同じ
- アクセス間隔：autorun・--race・odds・手動の操作の組み合わせで 3 秒を切る経路は見つからない（子のタイムアウトの kill でもロックは OS が放し、次の --race は取得直後に 3 秒待つ）

## MINOR
1. report.md:76（と plan §7・ROADMAP s24 節）：手で --race を混ぜてよいと書くが、記録済みのレースを手で再実行すると行が置き換わる（判定と T-5 が後の時刻になり基準 2 が変わる）ことを書いていない → 「記録済みのレースは手で再実行しない」を足す
2. ROADMAP.md:2 の frontmatter が W3-3・W4b の前に「完了」→ #1 では進行中に
3. ROADMAP s24 節の LastTaskResult の一覧に 130 が無い。state.md:43 の重複文。起動前の設定エラーで終了 2 のとき pythonw では理由が残らない → report に「LastTaskResult 2 なら手で --plan か today --status を実行して確かめる」
4. logs/task-registered.txt:18 に Windows のユーザー SID がそのまま入る → <SID> に置き換えてからコミット

## 確認できなかったこと
- Stop-ScheduledTask のとき「実行中の子は最後まで走る」は実機未確認（残った子はロックで守られる）
- 05:40 の時点で K(12/23) が公開済みか（未公開でも prepare は警告だけで進む）
- 選手名：--race の出力は autorun のログ（data/、gitignore）に入る。コミットする logs/ の 3 ファイルには無い。W3-3 の check-run も保存前に見る
