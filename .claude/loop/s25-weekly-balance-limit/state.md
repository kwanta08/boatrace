---
task: s25-weekly-balance-limit
course: 通常
plan: max
phase: done
updated: 2026-12-24 22:55
commit_gate: observe
stop_check: off
protect: [tests/test_weekly.py@8096f13, tests/test_autorun.py の W0 追加分@8096f13, tests/test_cli.py の W0 追加分@8096f13]
---

# s25-weekly-balance-limit

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標
ペーパートレード中に、週次残高連動上限（週上限＝残高の 10%、1 点 1,000 円、入力なしは前週据え置き・残高が減れば下げる）を
仮想残高で並行記録する仕組みを作り、自動運用（BoatEvPaperTrade）に組み込む。本判定（月 1 万円上限）の記録・判定・表示は変えない。

## 不変条件（破る差分は BLOCKER）
- `boatev/today.py`・`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml` は変更しない（本判定の判定・記録・表示）
- 週次の並行記録は `data/today/weekly/` とロック `data/today/.locks/weekly.lock` 以外に書かない。bets_log・odds_t5・prepared・pages・autorun のログ以外の本判定の記録を読むだけ
- 週次の失敗は autorun の本判定の段（settle・odds・pageparse・prepare・race・status）の順序と実行を変えない（打ち切りにしない）
- ゲート 1 の再実行・`reports/gate1_judgment.json`・`models/`・`config.yaml`・閾値の変更をしない。投票・実購入をしない
- ページ取得を足さない（週次は HTTP を出さない）。テストはネットワークに出ない
- 稼働中の autorun（2026-12-24 05:40 起動、最終レース 22:50）に影響させない：開発は worktree、本番ツリーへの反映は当日の autorun の「まとめ」の後

## パス
- REPO（本番ツリー、autorun が動いている）: C:/Users/81901/boatrace（実行PC DESKTOP-76T1CQK）/ ブランチ feature/boatev（HEAD 9c99c53）
- 開発ツリー（worktree）: C:/Users/81901/boatev-s25-wt / ブランチ s25-weekly-wip（9c99c53 から）。コードの変更はここだけ
- WORK: C:/Users/81901/boatrace/.claude/loop/s25-weekly-balance-limit/（brief・state・plan・review-*・report・vault-notes・logs/・tools/）
- ROADMAP: .claude/loop/ROADMAP.md（編集は worktree 側のファイルで）
- VAULT: このPCには無い（vault-notes.md に書き、利用者が転記。s19〜s24 と同じ）

## 検証コマンドと前提（worktree の中で実行）
```
cd C:/Users/81901/boatev-s25-wt
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff check .
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff format --check .
C:/Users/81901/boatrace/.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s25
```
- worktree から `python -m` で動かすと `boatev` は worktree のものが読まれる（確認済み 17:20）。tests/fixtures/real は worktree に無いので実ファイルのテストは skip（最後に本番ツリーで全体を回す）
- 出力は `PYTHONIOENCODING=utf-8` を付けて Git Bash で読む
- 保護ファイルの sha256（開始時 17:30、s24 と同じ）：models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc / reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa
- 開始時の pytest：1,419 passed / 1 skipped（s24 の記録。worktree で collect 1,420）
- 本番の状態（17:01）：BoatEvPaperTrade 実行中（267009）、12/24 は 10 件買い・日次損切りで停止中、[異常] 2 行（展示前のまま 2 R）。次回 2026-12-25 05:40

## コースの選定
- 通常。見積もり：work-item 4（受入テスト・weekly 本体と CLI・autorun 組み込み・spec/ROADMAP）＋本体の実データ確認と反映。持ち場は 1 本につながる（weekly → autorun → 記録）。最大 risk は mid（新しいロジックだが本判定と切り離した別モジュール、autorun の段の追加）
- 選び直す条件：plan で work-item が 6 を超え、独立した持ち場が 2 つ以上になったら（ならない見込み）

## 進捗
- [x] 偵察（brief・ROADMAP 共通の前提/s11/s19〜s24/ループ外・spec 買い目決定と資金管理/当日の運用フロー/コマンド表・autorun.py 全体・betslog の読み・予算・精算・betting の stake/判定・today の settle の読み方・tests/test_autorun.py の偽 runner・today_helpers）
- [x] plan → plan.md（revision 2）
- [x] plan 評価 3/3 周 → APPROVE（R1 REVISE B1 M6：週次の朝の段のタイムアウトがレースを潰す → 一日の最後へ、記録の開始日、桁区切り、締切前の非表示、W1 を high に割る／R2 REVISE M1：`50,000円` のすり抜け／R3 APPROVE、MINOR 1 は 2.1 に一言足した）。plan.md revision 3 approved
- [x] W0 受入テスト（赤）— implementer DONE、本体の再実行で新しい 34 本が赤・既存 179 本は緑（3 ファイル）。スナップショット 8096f13（W3 は c095088）。W0/report.md に仮決め 10 点
- [x] W1a 純粋部分 4fe686e 評価 1/3 周 APPROVE（参考 3 は W1b で直し、W1b の評価で見る）／W1b I/O・CLI 87158c8→2c32b8a 評価 2/3 周 APPROVE
- [x] W2 autorun への組み込み — 72bb895、評価 1/3 周 APPROVE（A20 は W1b 後に確認）
- [x] W3 spec・ROADMAP — 全体評価の中で評価（R1 M1 期限の誤り → 直した、R2 APPROVE）。ROADMAP s25 節の「（W4 で記入）」は本体が埋める
- [x] W4 本体：砂場 済み（logs/sandbox-1.txt、87158c8 のコード：12/23 スモーク 15 行・12/24 本番 134 行で週次の行数一致、週 12/21 を start_day 12/23・上限 5,000・入力で確定、12/23 買い 3 件 1,400 円 全外れ・12/24 買い 2 件 900 円・日次損切りの見送り 81 件、2 回目の --update は変化なし、未入力の案内 OK）→ 実データの砂場確認 → 全体評価 → 反映（autorun のまとめの後）→ 全体テスト → コミット・push → report・vault-notes

## 次にやること
完了。コード cb7e13f と記録のコミットを feature/boatev に push。週次の段が初めて動くのは 12/25 の autorun の一日の最後。利用者は balance.csv を書く（要判断 1）
（旧）22:50 以降、autorun の「まとめ」を待って反映（plan 2.10）。background の待ち（until grep まとめ、2 時間で切れるので張り直す）。report.md・vault-notes.md は下書き済み（反映の結果を記入）。worktree の ROADMAP に未コミットの直し（要判断 1 の書き方・砂場の行）あり → 反映の前に wip にコミット
（旧）全体評価の結果 → （直し）→ 22:50 以降、autorun のまとめを確かめて本番ツリーへ squash merge → 本番ツリーで検証ゲート → sha256 → weekly --status（実データ）→ ROADMAP の（W4 で記入）を埋める → コミット・push → report・vault-notes → worktree と一時ブランチの片付け
（旧）W1a・W2 の完了を待つ → 本体がテストを再実行 → それぞれパスを限ってスナップショット（git add <path>）→ コード評価（W1a：fable/medium＋verifier、W2：opus/high）→ W1b

## モデル割り当て
- plan評価 R1 plan-reviewer opus/high → REVISE（B1 M6 m4）
- plan評価 R2 同じ評価役に SendMessage → REVISE（B0 M1：`50,000円` のすり抜け）→ rev 3
- plan評価 R3 同じ評価役 → APPROVE（m1）
- W0 implementer opus/medium（受入テスト、R3 と並行）
- W3 implementer sonnet/medium（spec・ROADMAP、W0 と並行。git 操作なし）→ DONE
- W0 → DONE（赤を確認）
- W1a implementer opus/medium（weekly の純粋部分）→ DONE（128 passed）、スナップショット 4fe686e
- W1a 評価 R1 code-reviewer fable/medium → APPROVE（B0 M0、参考 3：数字の範囲 re.ASCII・長い残高の int 例外・`50,-000`。W1b に送った。指摘 0 なので verifier は不要）
- W1b implementer opus/medium（W1a 評価と並行）→ DONE、スナップショット 87158c8。本体の全体：1,553 passed / 65 skipped、ruff 緑、保護テストと本判定のモジュールは無変更
- W1b 評価 R1 code-reviewer fable/medium → REVISE（B0 M1：符号＋数字のメモを拒否＝本体が送った W1a 参考 3 の指示が plan より厳しかった。参考 5）→ W1b implementer に SendMessage（M1 は plan どおりに戻す、参考 2 点を直す）→ 2c32b8a（380 passed）
- W1b 評価 R2 同じ評価役 → APPROVE（B0 M0）
- 砂場の再実行（2c32b8a）logs/sandbox-2.txt：前回と同じ（本番の行が 2 増えた分だけ）
- 全体評価 R1 code-reviewer fable/medium（W3 の評価を含む）→ REVISE（B0 M2：spec の月曜の期限が実際（最終締切の 3〜7 分前に確定）より遅い／未来の日付の行だけのとき「入力が無い」と案内。参考 3）。all/review-1.md
- 直し：W1b implementer（案内の出し分け、weekly.py）と W3 implementer（spec・ROADMAP）に並行で SendMessage → 9786603（全体 1,557 passed / 65 skipped、ruff 緑）
- 全体評価 R2 同じ評価役 → APPROVE（B0 M0、参考 1：打ち切りの日は週次の段がもっと早い）
- W2 implementer sonnet/medium（autorun、W1a と並行）→ DONE（本体の再実行 75 passed / 1 failed＝A20 は W1b 待ち）、スナップショット 72bb895
- W2 評価 R1 code-reviewer opus/high → APPROVE（B0 M0。A20 は W1b の後に本体が再実行で確認）

## 要判断

## 既知の妥協

## 発見（完了報告と session ログに転記する）
- 記録が始まる前なら、後から書いた入力でもその日付から再生される（start_record が bets_log のある日の週を古い順に見る）。plan 2.10・W3 の「12/27 までに書けば」は不要な期限だった（ROADMAP・report を直した）
- plan 2.3・2.6・2.8 の「月曜の autorun の終わり（最終レースの締切の後）」は誤り：autorun は最後の --race の直後（最終締切の 3〜7 分前）に weekly --update を動かす（全体評価 R1 M1）。plan は承認済みのまま、spec・ROADMAP を正しい期限（最終締切の 10 分前まで）に直した
- 本体の誤り：W1a 評価の参考 3（`50,-000`）を「直す」と W1b に送ったら、`+5000 入金` のような plan に合うメモまで拒否する形になり W1b R1 の MAJOR になった。参考は「記録として残す」だった。参考を直させるときは plan の規則と突き合わせてから送る（Gotcha 候補）
- 砂場：残高 50,000 円・日次損切り 750 円（週上限の 15%）だと週次の仮想の買いは 1 日 2〜3 件（12/24：2 件 900 円、日次損切りの見送り 81 件。本判定は 100 円×10 件で日次損切り）。要判断（日次損切りの割合）の材料

## 反映（W4）
- 22:43:20 autorun のまとめ（168 R：記録 166・展示前のまま 2、LastTaskResult 1）→ 22:43 squash merge → 本番ツリーで ruff 緑・pytest 1,621 passed / 1 skipped → sha256 5 つ一致 → 本番の weekly --status 終了 0・未入力の案内・何も書かない（logs/status-after-deploy.txt）→ コミット cb7e13f → worktree・wip ブランチ（木は cb7e13f と同一）・砂場を削除
