---
task: s26-odds-decay-recording
course: 通常
plan: max
phase: done
updated: 2026-12-25 23:15
commit_gate: observe
stop_check: off
protect: [tests/test_shadow.py@d5d41d0, tests/test_snapshot.py@d5d41d0, tests/test_autorun.py の W0 追加分@d5d41d0, tests/test_cli.py の W0 追加分@d5d41d0]
---

# s26-odds-decay-recording

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標
オッズ減衰の分析（別タスク）に要る記録を、本判定（ゲート 2）を凍結したまま足す：
① 判定時点の全艇の p_model / q_market / p_final / ev / T-5 オッズとその状態（0.0 除外・欠場）＋モデル版数
② 確定オッズの全艇結合（候補見送りの艇も）③ T-10 / T-2 のオッズのスナップショット（記録だけ、判定に使わない、欠測は理由つき）。
④ 票数は単勝オッズページに艇ごとの表示が無いので対象外（全体評価が UTF-8 で 172 ページを確認：「票」は 1,548 か所すべてメニューの「投票」。本体の最初の cp932 での確認は誤り）。

## 不変条件（破る差分は BLOCKER）
- 本判定の判定・記録・表示を変えない：bets_log・odds_t5 の行（判定の列）は拡張前と完全一致。`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py` は変更しない。閾値・モデル・`config.yaml`・月 1 万円上限・週次の並行記録に触れない
- 新しい記録は `data/today/shadow/` の下に追加するだけ。既存の `data/today/` の記録（bets_log・odds_t5・prepared・pages・autorun・weekly）は書き換えない
- 拡張記録の失敗（書けない・例外）は本判定の終了コード・記録・autorun の本判定の段を変えない
- ページ取得は直列・3 秒に 1 件以上の間隔（ロックの両端で待つ既存の規則）。T-10 / T-2 は本判定の `--race` の開始を遅らせない（次の本判定の開始まで子の上限＋余裕が無ければ始めない）
- autorun の本判定の子の並び・開始時刻・終了コード・`まとめ:` の行が最後であることは変えない
- ゲート 1 の再実行・`reports/gate1_judgment.json` の変更をしない。投票・実購入をしない。テストはネットワークに出ない
- 稼働中の autorun（12/25 05:40 起動）に影響させない：開発は worktree、本番ツリーへの反映は当日の `まとめ:` の後（22:50 以降）

## パス
- REPO（本番ツリー、autorun が動いている）: C:/Users/81901/boatrace（実行PC）/ feature/boatev（HEAD aeb72c0）
- 開発ツリー（worktree）: C:/Users/81901/boatev-s26-wt / ブランチ s26-odds-decay-wip（aeb72c0 から）。コードの変更はここだけ
- WORK: C:/Users/81901/boatrace/.claude/loop/s26-odds-decay-recording/（brief・state・plan・review-*・W*/・report・vault-notes・logs/・tools/）
- ROADMAP: .claude/loop/ROADMAP.md（編集は worktree 側のファイルで）
- VAULT: このPCには無い（vault-notes.md に書き、利用者が転記。s19〜s25 と同じ）

## 検証コマンド（worktree の中で実行）
```
cd C:/Users/81901/boatev-s26-wt
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff check .
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff format --check .
PYTHONIOENCODING=utf-8 C:/Users/81901/boatrace/.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s26
```
- 本物の子を起こすテストは `PYTHONPATH` を worktree に（無いと子は本番ツリーを読む。memory deploy-after-autorun-summary）
- tests/fixtures/real は worktree に無いので実ファイルのテストは skip（最後に本番ツリーで全体を回す）

## ベースライン（2026-12-25 09:00 実測）
- ruff check / format --check：exit 0（worktree、412 files）。logs/baseline-ruff.txt
- pytest（本番ツリー）：1,621 passed / 1 skipped（104.9 秒）。logs/baseline-pytest-main.txt
- 保護ファイルの sha256（開始時、s25 と同じ）：models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc / reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa
- 本番の状態（08:57）：BoatEvPaperTrade 実行中（267009）、次回 12/26 05:40
- 12/24 の autorun：`--race` の子 174 本、所要の中央値 17.7 秒（15.3〜26.4）、終了 0 が 166・3 が 8
- 試算（tools/sim_coverage.py、本判定 18 秒・スナップショット 10 秒・展示前の再試行は無視）：子の上限＋余裕 40 秒なら 12/24（168 R）・12/25（180 R）とも T-10・T-2 全件、45 秒で T-2 の欠測 1〜4、本判定の遅れ 0

## コースの選定
- 通常。見積もり：work-item 5（受入テスト・shadow の記録と today の差し込み・スナップショットの子・autorun の割り込み・spec/ROADMAP）＋本体のリプレイ確認と反映。持ち場は 1 本につながる（shadow → 子 → autorun）。最大 risk は high（稼働中の本判定の経路 today.py と autorun の予定の組み方を触る）
- 選び直す条件：plan で work-item が 6 を超え、独立した持ち場が 2 つ以上になったら

## 進捗
- [x] 偵察（brief・ROADMAP 共通の前提/s24/s25/ループ外・today.py の --race と --settle・betslog の表と検査・autorun の予定と子・cli の today・fetch のロックと間隔・test_autorun の偽 runner・today_helpers・spec の該当節）
- [x] plan → plan.md（revision 2）
- [x] plan 評価 2/3 周 → APPROVE（R1 REVISE M4：STOP の拾い方・例外の囲い・表示の比較・W2 を high → rev 2／R2 APPROVE 指摘なし）。plan.md revision 2 approved。テストと実装が共有する名前は api.md
- コースの選び直し：plan の実数は work-item 5（W0〜W4）、持ち場は 1 本 → 通常のまま
- [x] W0 受入テスト（赤）— implementer DONE、本体の再実行で赤は新しいテストだけ（58 failed・64 errors、1,558 passed、logs/w0-red.txt）。スナップショット d5d41d0（W4 は 5c7320c）。W0/report.md に仮決め 16 点
- [x] W4 spec・ROADMAP — 5c7320c（評価は全体評価の中で）
- [x] W1 shadow.py と today の差し込み — implementer DONE、本体の再実行：test_shadow 31 通過、赤は W2・W3 の受入テストだけ（logs/w1-tests.txt、58 failed・33 errors・1,589 passed）。スナップショット fda093f
- [ ] W1 評価 R1 → REVISE（B0 M1：再実行＋write_probs の失敗で古い probs が final に p_source=probs で混ざる → 案 (a) decided_at で突き合わせ。あわせて全艇 0.0 のレースの T-5 の時刻を probs の odds_at で補う）→ W1 implementer に SendMessage → d64569d（条件は「probs の decided_at が bets_log より前なら使わない」。「同じとき」は承認済みテスト 2 件と食い違う。本体も妥当と判断）→ W1 評価 R2 APPROVE（B0 M0。W1/review-2.md）
- [x] W2 snapshot.py と CLI — implementer DONE（T-5 の有無は odds_t5 → probs → bets_log）。本体の再実行：58 failed（W3 の範囲だけ）・1,636 passed（logs/w2-tests.txt）。スナップショット fccc8ed
- [x] W2 評価 2/3 周 → APPROVE（R1 REVISE M1：終了 1 の経路のテスト → f308ddc で 12 件／R2 APPROVE）
- [x] W3 autorun — implementer DONE、本体の再実行：1,708 passed / 65 skipped、ruff 緑。スナップショット e942880
- [ ] W3 評価 R1 → REVISE（B0 M1：時刻の来た本判定の前に no_slot を上限なしに書き、GUARD の判定も書く前の now → 書き込みの時間だけ本判定が遅れうる。既存 1：test_morning_order_with_yesterday_rows が os.replace の PermissionError で 1/4 回落ちる）→ W3 implementer に SendMessage → 7dfade8（毎周 now を読み直し、GUARD 未満なら書かずに戻る、no_slot は 1 周 1 件）→ W3 評価 R2 APPROVE
- [x] 砂場（tools/sandbox_autorun.py、logs/sandbox-1.txt・sandbox-1-summary.txt、コード e942880）：12/24（168 R）・12/25（180 R）× 場面 base（本判定 18 秒・子 10 秒・展示前 5%）/ slow（本判定 26 秒・子が毎回 35 秒でタイムアウト）の 4 つすべてで on/off の本判定の子（cmd・開始）・終了コード・[異常]・最後の行が一致、重なり 0・ガード違反 0。base は T-10・T-2 とも全レースで子が動いた。slow は no_slot 5〜10 件／日、他は timeout の欠測
- [x] 子の起動時間の実測：role=dev の設定で `python -m boatev today --snapshot 01 1 T-10`（PYTHONPATH=worktree）が 0.72〜0.78 秒で終了 2、shadow のファイルは作らない
- [x] リプレイ確認（最終コード 7dfade8 でも旧と signature がバイト単位で一致：logs/replay-new-2。本番の 12/24・12/25 の記録を旧コードと新コードで再生し、bets_log の判定の列が一致）— 旧コード済み：tools/snap_prod.py で 09:13 に写し（C:/Users/81901/AppData/Local/Temp/s26-prod-snap-1）、tools/replay_check.py で 172 行中 170 行一致（logs/replay-old-4.txt・.sig.jsonl。2 行は processed の上書きによる入力の違い）。旧コードをもう一度（logs/replay-old-5、signature に標準出力つき）。新コード fda093f（一時の worktree C:/Users/81901/AppData/Local/Temp/s26-code-fda093f）で再生（logs/replay-new-1）：signature（bets_log の decided_at 以外の全列・odds_t5・レースごとの標準出力）が旧と**バイト単位で一致**、shadow の不備 0（172 レースすべてに probs、買い 11・候補 84 艇の値が bets_log と一致）。12/24 の probs 996 行：priced 820・zero_votes 175・absent 1
- [x] 確定オッズの結合を本番の 12/24 で（tools/final_join_check.py、一時フォルダ、logs/final-join-2.txt）：12/24 だけを再生した記録（replay-new-3）と本番の確定オッズで 996 行（166 R × 6）、final_state priced 989・none 7、p_source probs 995・null 1（欠場）。参考：買い 10 艇の T-5 → 確定の変化率の中央値 −63.3%・確定で EV≥1.0 は 0/10、候補 82 艇 −62.6%・11/82、全艇 820 艇 +0.0%（分析は別タスク）
- [x] 全体評価 R1 → APPROVE（B0 M0。all/review-1.md。評価役の通しの検査：run_autorun → cli → 本物の run_snapshot（偽のページ）→ shadow で T-10・T-2 8/8 ok。spec に窓の長さ・最後の T-2・未実施の 1 文を足した（worktree、未コミット））
- [x] 反映：12/25 の まとめ:（20:41:22）の後、22:50 に本番ツリーで squash merge → ruff 2 本 exit 0（タスクフォルダのツールの lint を直した）・pytest 1,774 passed / 1 skipped（logs/deploy-pytest.txt）→ hash_today 前後一致（737＋5 件）→ 砂場を反映後のコードで再実行（同じ）→ autorun --plan 終了 0 → コミット 1e63188 → 記録のコミット・push。worktree 3 つは外した。wip ブランチは残した（22:50 以降、まとめの後）→ 全体テスト → コミット・push → report・vault-notes

## 次にやること
完了。コード 1e63188 と記録のコミットを feature/boatev に push。新しい記録が初めて動くのは 12/26 05:40 の autorun。利用者は report.md の要判断を見る
## 要判断
（なし）

## モデル割り当て
- plan評価 R1 plan-reviewer fable/medium → REVISE（B0 M4）
- plan評価 R2 同じ評価役に SendMessage → APPROVE（B0 M0）
- W0 implementer opus/medium（受入テスト）
- W4 implementer sonnet/medium（spec・ROADMAP、W0 と並行）→ DONE（報告は本体が写した：サブエージェントは .claude/ の下に書けない）
- W0 → DONE（赤を確認）
- W1 implementer opus/medium → DONE、fda093f
- W1 評価 R1 code-reviewer fable/medium → REVISE（B0 M1）→ W1 implementer に SendMessage
- W2 へ追記（T-5 の有無：odds_t5 → probs → bets_log）
- W1 implementer 2 周目 → DONE d64569d
- W2 implementer → DONE fccc8ed
- W1 評価 R2（同じ評価役に SendMessage）→ APPROVE
- W2 評価 R1 code-reviewer fable/medium
- W3 implementer opus/medium
- W2 評価 R1 → REVISE（B0 M1）→ W2 implementer に SendMessage → f308ddc
- W2 評価 R2 → APPROVE
- W3 implementer → DONE e942880
- W3 評価 R1 code-reviewer fable/medium → REVISE（B0 M1・既存 1）→ W3 implementer に SendMessage → 7dfade8
- W3 評価 R2 → APPROVE
- 全体評価 R1 code-reviewer fable/medium → APPROVE
- W2 implementer opus/medium（W1 評価と並行）

## 発見（途中のメモ）
- 全体のテストの揺れ：7dfade8 の直後の 1 回だけ 2 failed（名前を残せていない。W3 の評価役が同じ worktree でテストを並行に回していた時間帯）。その後の 6 回（単独 4・並行 2）はすべて 1,710 passed。W3 評価の既存 1（betslog の os.replace の PermissionError）と同じ種類とみられる。反映の後の本番ツリーの全体は -rf つきで回して名前を残す
- 既存の揺れ：Windows で betslog の os.replace が PermissionError になり tests/test_autorun.py::test_morning_order_with_yesterday_rows が 4 回に 1 回落ちた（W3 評価。差分の行は通らない。WinError 32 と同じ種類と見られる）
- 本番の bets_log・odds_t5 の当日のファイルを autorun の稼働中に読むと、Windows では読み中のファイルへの `os.replace` が失敗しうる（砂場で WinError 32 が 1 回出た。ウイルス対策の走査と思われる）。本番の読みは `--race` の時刻を避けて一度だけ写す（tools/snap_prod.py）
- 過去日の再生は processed の races・entries が翌朝の `--settle` の parse で上書きされるので本番と完全には一致しない（12/24 は 166 行中 2 行で p が僅かに違う。判定は同じ）。再計算に頼らず判定時点の全艇の値を残す、という brief の動機の裏づけ
