# review-code-W6-1（code-reviewer、model fable、W6 tree 8ba48c1..b3b5be3）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

作業ツリーの boatev・tests は b3b5be3 と一致。Temp のコピーで lint 2 本緑、全スイート 1156 passed / 1 skipped / 1 failed（失敗はコピーに .gitattributes を置かなかったため。申告の 1157 / 1 と整合）。実サンプル E2E は 7-Zip と実サンプルで実際に走って通過。ミューテーション：cli.py 32 種、申し送り分（today.py・betslog.py）9 種をすべて検出。実サンプル E2E 単体でも 6 種中 5 種を検出（残る pace_edges=False は W2 のテストの担当）。

## 受入基準の対応（要約）
- 2 --prepare の入口、3 --race の入口（JCD 1〜24・1/01 可・R 1〜12・当日のみ）、4 --record・--status の入口、4 予算の消化状況（当月の過去日の未精算を含む）、5 --settle の入口（既定は前日）、5 通し（prepare → race → record → settle、オッズ差 0）、§2-15 モード排他・必須・--date は record/settle だけ・終了コード、§9-4 先頭で today 系を読まない・既存コマンド不変、§5 W6 既存テストの置き換え → すべて可
- 申し送り 6 点（合成 B/K の parse → settle E2E、遅延 import の検査拡張、--status の過去日未精算、download 終了 1・parse エラーで続ける分岐、betslog のコメント、run_record の date の型）→ すべて解消

## 実装者の仮決め（すべて妥当）
- run_download のモックを「解凍だけ」に：本番の _process の「解凍のみ」の段と同じ動き
- 「買い」前提：6 号艇 EV 1.96（閾値 1.10）で余裕があり、見送りで精算の経路を素通りするより失敗させるほうが安全
- 過去日の未精算を print_budget に：表示だけで判定には効かない
- _run_today の 130：内部で受けない経路を覆う

## 確認できなかったこと
- CLI 経由の --prepare・--race（取得まで）・--settle（取得あり）は取得禁止のため未実行。ネットワークを塞いだ空の一時データで main() から本物の run_* に通したのは --status、--record（記録・置き換え・見送り拒否・単位違い・未来日・int64 を超える額）、--settle（行なし・未来日）、--race（role=dev で終了 2）まで
- 長期取得の次段への影響：コピーで新しいプロセスから boatev.cli と pagefetch を import し、読み込まれるのが cli・config・fetch・lzh・pagefetch・pages・schedule だけであること、beforeinfo --from 2024-07-01 --to 2026-12-08 の解釈が変わらないことまで確認
- 実 K での的中・返還（実サンプル E2E の買い目は外れだけ。合成 E2E が代わりに担保）
- cp932 の端末・リダイレクトでの表示、Mac での実行

## 件数に数えない所見
- W6：CLI のテストはすべて today.run_* を差し替えており、main() から本物の run_* に入るコミット済みテストが無い。空の tmp データで main(["today", "--status", ...]) が 0 を返すテストを 1 本足すと塞がる
- W6：from boatev import today（cli.py:420）は try の外なので、import 中の Ctrl-C はトレースバック
- W6：CLI 層の検査エラーは stderr、today.run_* の文は stdout
- W6：当月の過去日の未精算の行は日付を全部 1 行に並べる
- ROADMAP：過去日の未精算の行は毎朝 --settle の前に前日分で必ず出る。恒久的に精算できない行があると月末まで出続ける（W5-1 の「手動で確定する口が無い」と同根）
- ROADMAP：このPCの config.yaml は role: exec。CLAUDE.md は「このPCは開発PC」と書いているが、role の検査はこのPCでは --race のページ取得を止めない。長期取得をこのPCで回している実態に CLAUDE.md の記述を合わせるかは利用者の判断
- 作業ツリーは LF と CRLF が混在（autocrlf=true でコミット時に LF。差分には影響なし）
