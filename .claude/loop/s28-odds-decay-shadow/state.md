---
task: s28-odds-decay-shadow
course: 通常
plan: max
phase: done
updated: 2026-12-27 23:00
commit_gate: observe
stop_check: off
protect: [tests/test_decay.py@074c8e2, tests/test_decay_cli.py@1b73cd0, tests/test_autorun_decay.py@1b73cd0, tests/test_decay_real.py@1b73cd0, tests/decay_helpers.py@1b73cd0]
---

# s28-odds-decay-shadow

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標
本判定（月 1 万円上限のゲート 2）を一切変えずに、オッズ減衰の補正モデル M1（候補全体の対数変化率の中央値）と
M2（EV 3 帯 × オッズ 4 帯のセルごとの中央値を全体の中央値へ縮小）をシャドーで並行採点し、M0（現行判定）と
同じ母集団・期間で毎日集計する。あわせて、全艇・候補・買いの 3 母集団の減衰の分布レポート（CLI）、
版数つきで凍結するパラメータ（暫定版 v1 → ゲート 2 測定期間 12/24〜01/06 の正式版）、spec・ROADMAP への
位置づけ・凍結の運用・昇格条件の記録を作る。昇格（本判定への組み込み）は範囲外。

## 不変条件（破る差分は BLOCKER）
- 本判定（月 1 万円上限）の判定・賭け金・記録（bets_log・odds_t5・prepared・pages）・表示（today --race / --status / --settle の出力）・終了コードを変えない。`today.py`・`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py`・`shadow.py` の既存の挙動は変えない（読むための関数の呼び出しは可）
- シャドー採点の記録は `data/today/shadow/decay/` の別ファイルだけに書く（例外はロックファイル `data/today/.locks/decay.lock`。shadow・weekly のロックと同じ置き場）。bets_log・odds_t5・shadow の probs・snapshots・final・weekly の表に書かない・列を足さない
- シャドー採点の入力は判定時点までの情報だけ（probs・bets_log の p*・T-5 オッズ・EV・rules_json・時刻）。確定オッズ・成績は採点（後の結合）にだけ使う。T-5 オッズの取得時刻・判定時刻が締切以後のレースは選別に使わない
- パラメータは版数つきの JSON で、一度書いた版は書き換えない（再推定は新しい版）。`--update` は既存の版を推定し直さない
- autorun：シャドー採点の段は一日の最後（status・週次・最後のスナップショットの後、まとめの前）に 1 回だけ。失敗・例外・タイムアウトは 1 行のログだけで `[異常]` にせず、本判定の子の並び・時刻・終了コード・`まとめ:` の行を変えない。`まとめ:` は最後の行のまま。`data/today/shadow/decay/STOP` でこの段だけ止まる
- ページ取得を足さない（HTTP なし）。並列取得なし
- 閾値・モデル・`config.yaml`・`reports/gate1_judgment.json` に触れない。ゲート 1 を再実行しない。投票・実購入をしない。テストはネットワークに出ない。テスト期間のデータでバックテストしない
- 稼働中の autorun に影響させない：開発は worktree、本番ツリーへの反映は当日の `まとめ:` の後で次の 05:40 より前。autorun の稼働中は本番の当日の bets_log・odds_t5・probs を直接読まない（memory no-live-reads）

## パス
- REPO（本番ツリー）: C:/Users/81901/boatrace / feature/boatev（HEAD 542af99）
- 開発ツリー（worktree）: C:/Users/81901/boatev-s28-wt / ブランチ s28-decay-shadow-wip（542af99 から）。tests/fixtures/real は本番ツリーから写した（git 外）
- WORK: C:/Users/81901/boatrace/.claude/loop/s28-odds-decay-shadow/（brief・state・context・plan・api・review-*・W*/・report・vault-notes・logs/・tools/）。サブエージェントは .claude/ の下に書けないので返事で全文を返させ、本体が写す（memory）
- ROADMAP: .claude/loop/ROADMAP.md（編集は worktree 側のファイルで）
- 本番データの写し（読むだけ）：C:/Users/81901/AppData/Local/Temp/s28-prod-snap（12/27 21:40 に写した。bets_log・odds_t5 12/24〜27、shadow probs・snapshots 12/26〜27・final 12/25〜26、processed odds_win・races・results・payouts 12/2x）
- VAULT: このPCには無い（vault-notes.md に書き、利用者が転記）

## 検証コマンド（worktree の中で実行）
```
cd C:/Users/81901/boatev-s28-wt
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff check .
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff format --check .
PYTHONIOENCODING=utf-8 PYTHONPATH=C:/Users/81901/boatev-s28-wt C:/Users/81901/boatrace/.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s28
```

## ベースライン（2026-12-27 21:50 実測）
- 保護ファイルの sha256：models/blend.json a3f5ef56… / models/fundamental.json f3ff1439… / models/fundamental.txt 2ac39f55… / reports/gate1_judgment.json 35ad9ce4… / config.yaml 7697d558…（s27 と同じ）
- ruff・pytest（worktree）：logs/baseline.txt
- 12/27 の autorun：20:43:19 に まとめ（192 R 記録、異常 0、LastTaskResult 0）。次は 12/28 05:40

## 偵察の要点
- brief の実測値は bets_log（買い・候補つき見送りの行の odds_at_bet・ev・p_final）＋ processed odds_win の final で再現できた（tools/probe_brief.py）：買い 30 件 中央値 −66.2%・EV 中央値 1.8945（brief の 1.90 は丸め）→ 確定 0.63・保持 3/30。候補 263 行のうち確定オッズ欠測 1（202612251509 艇 5）→ 262 件 −66.8%・保持 31/262。オッズ帯 1〜2 −22.2%・2〜5 −43.1%・5〜10 −61.5%・10〜20 −69.1%・20〜50 −79.8%。12/26 の候補 79 件の T-2 → 確定 −33.3%（T-10 は 69 件 −55.8%）
- shadow/final は 12/25・12/26 だけ（12/24 は s26 の前に精算）。確定オッズは processed odds_win の final から読む（12/24 もある）
- 本判定の候補は betting._select_from_valid_runners：p* ≥ p_min、1 < odds ≤ odds_max、EV ≥ ev_min の中で (EV, p*, −艇) が最大の 1 艇。規則は bets_log の rules_json（ev_min 1.1・p_min 0.05・odds_max 50）
- 候補の EV 帯 × オッズ帯（12/24〜26）：EV が高いほど減衰が大きい（EV ≥ 2.0・オッズ 20〜50 の l 中央値 −1.86）。M1 の l = log(1−0.668) ≈ −1.10（× 0.33）

## コースの選定
- 通常。見積もり：work-item 5（W0 受入テスト・W1 decay の中核（純粋）・W2 ファイル・CLI・凍結・W3 autorun の段・W4 spec/ROADMAP）＋本体の実データでの再現・反映。持ち場は 1 本（中核 → ファイル・CLI → autorun）。最大 risk は high（3 モジュール以上・本番の autorun）
- 選び直す条件：plan で work-item が 6 を超え、独立した持ち場が 2 つ以上になったら

## 進捗
- [x] 偵察（brief・ROADMAP s24〜s27・shadow.py・autorun の一日の最後・betting の候補の選び方・betslog の精算・spec のゲート 2 とオッズ減衰の記録）
- [x] worktree 作成（C:/Users/81901/boatev-s28-wt、s28-decay-shadow-wip）
- [x] ベースライン：ruff check・format --check exit 0、pytest 1,893 passed / 36 skipped（worktree、123 秒。合計 1,929 は本番の 1,928+1 と同じ）。logs/baseline.txt
- [x] plan → plan.md（revision 1）・api.md・context.md。実データの fixture を worktree の tests/fixtures/real/decay/data/ に作った（12/24〜26、git 外）
- [x] plan 評価 R1 → REVISE（B0 M3：select_day の bets_log の精算の列・「精算済み」が凍結に弱い・指標の定義の未確定。MINOR 8）→ review-plan-1.md
- [x] plan revision 2（【r2】の印。完全な日・DECISION_COLUMNS・除外の順・集計の数え方・正式版の作成を select の前・版数・decay() の STOP）。tools/probe_coverage.py：12/24〜26 の中止でない全レースに確定オッズと 1 着
- [x] plan 評価 R2 → APPROVE（B0 M0、MINOR 2：完全でない日が残ると正式版を作れない・validate_params の新しいキー）→ revision 2.1（【r2.1】--allow-incomplete・必須キー）。review-plan-2.md
- コースの選び直し：plan の実数は work-item 5（W0〜W4）、持ち場は 1 本 → 通常のまま
- [x] W4 spec・ROADMAP 文案 — DONE（spec は worktree で未コミット +21 −1、ROADMAP の文案は W4/report.md・W4/roadmap-s28-section.md。反映の後に数字を埋めて入れる）
- [x] W0 受入テスト — DONE 1b73cd0。本体の再実行：新しい 4 ファイル 11 failed・66 errors（decay が無い・run_day の decay 引数が無い）、既存 1,893 passed / 36 skipped（logs/w0-red.txt・w0-existing.txt）。W0/report.md に仮決め 7 点
- plan の変更（受入基準は不変）：W1 と W2 は同じ decay.py なので 1 本の work-item W1（中核＋入出力＋CLI、risk high、opus/medium）にまとめた。work-item は 4（W0・W1・W3・W4）
- [x] W1 decay.py・cli.py — BLOCKED（実装はコミット eb6c2ac。受入テスト 1 件 test_decay.py:497 が plan 2.4 の縮小と食い違う）→ 本体が計算で確かめた（decayed_params の全体の中央値 −1.01、セル (0,0) の l̂ −0.218、EV_hat 0.965 < 1.10。テスト自身の reference_pick も None）→ テストの誤り。W0 の作者に SendMessage で decayed_params を直してもらう（この間だけ tests/test_decay.py を protect から外す）。本体の再実行：新しい 3 ファイル 65 passed・1 failed
- [x] 実データの通し（tools/verify_real.py、eb6c2ac＋1c1f82d、logs/verify-real-1.txt）：--report で候補 262・−66.8%・保持 31/262・オッズ帯 5 つ・12/26 の T-2 −33.3%（79）を再現。--estimate で v1（262 件、除外 canceled 1、M1 l̂ −1.104 × 0.33、12 セル）。--update 2 回とも終了 0、整合の不一致 0/322、decay/ の外のファイル 42 件は不変、v1・select は 2 回目で不変。M0 の的中 57・回収率 0.711 は成績から独立に数えた値と一致（tools/probe_hits.py）
- [x] W1 評価 R1 → REVISE（B0 M2：書き込みの OSError で --update が途中の日で丸ごと落ちる・既存の正式版が一時的に読めない晩に正式版がもう 1 つ作られる。どちらも再現つき）→ W1 implementer に SendMessage（＋test_cli.py の got["decay"]）。W1/review-1.md
- [x] W4 の spec を本体がコミット b212dfd
- [x] W1 2 周目 DONE 9c9a622（書き込みの OSError を DecayError に、日ごとに続行して最後に 1、読めない・壊れた版があれば自動作成を見送る、tests/test_decay_io_errors.py 6 件、test_cli.py に got["decay"]）。本体の再実行 192 passed、保護したテストは 074c8e2 の分だけ
- [x] W1 評価 R2 → APPROVE（B0 M0。評価役が decay.py を eb6c2ac に戻して新しい 6 件が全部落ちるのを確認。注記：壊れた版が残ると自動作成が毎晩見送られる（終了 0）・書き込みに失敗した日はその晩の集計から外れる → spec に一言と要判断）。W1/review-2.md
- [x] 実データの通し 2 回目（9c9a622、logs/verify-real-2.txt）：1 回目と同じ結果
- [x] W4 2 周目：spec に 2 文（壊れた版で自動作成を見送る・書き込みに失敗した日は翌晩に書き直す）→ 本体がコミット 05414fc
- [x] 全体のテスト（9c9a622、logs/full-9c9a622.txt）：ruff 2 本 exit 0、pytest 1,978 passed / 36 skipped（新規 85 件）
- [x] 反映前の hash：本番の保護ファイル 5＋data/today 2,205 件（C:/Users/81901/AppData/Local/Temp/s28-hash-before.json、tools/hash_tree.py）。autorun は State Ready・まとめ済み（22:22）
- [x] 全体評価 R1 → REVISE（B0 M2 既存 1：守りの分岐 5 か所にテストが無い（変異が緑）・spec の食い違い 2 か所。既存：spec のパッケージの木が古い）。all/review-1.md
- [x] W1 implementer がテスト a〜e を tests/test_decay_guards.py に（ec1c736。5 つの変異で対応するテストだけ赤、decay.py 不変）。本体の再実行 decay 系 77 passed
- [x] W4 が spec a〜c → 本体がコミット 26449f3
- [x] 全体のゲート ec1c736（logs/full-ec1c736.txt）：ruff 2 本 exit 0、1,983 passed / 36 skipped
- [x] 全体評価 R2 → APPROVE（B0 M0。境界の変異 3 個を足した 8 個が全部赤、spec の食い違い解消。ROADMAP は反映後に本体が入れる前提）。all/review-2.md
- [x] 反映（22:37〜）：autorun は State Ready・まとめ 20:43:19・LastTaskResult 0 → 本番ツリーで squash merge → tests/fixtures/real/decay を写す → ruff（タスクフォルダの確認用スクリプトと api.md のコードブロックを直した）→ ruff 2 本 exit 0・pytest 2,018 passed / 1 skipped（logs/deploy-gate-2.txt）→ hash 2,205 件不変 → decay --estimate（v1 暫定、262 件、M1 −1.104）・--update（終了 0、不一致 0/322）・--status・--report・autorun --plan・weekly --status・today --status 終了 0（logs/deploy-decay-1.txt・deploy-readonly-1.txt）→ hash 2,205 件不変 → コミット 07015a2
- [x] ROADMAP（フェーズの表 14・s28 の節・後続の行）・report.md・vault-notes.md
- [x] W0 の作者がテストを直した 074c8e2（decayed_params をセル (0,0) 400 件 l=0・3 セル 80 件 l=−2 に。提案の 320 件案は 5 号艇が上回るので不採用、M1==6 の assert を足した）。差分は test_decay.py の 3 か所だけ。本体の再実行：新しい 3 ファイル 66 passed。protect に 074c8e2 で戻した
- [x] W3 autorun の段 — DONE、本体の再実行 tests/test_autorun*.py 204 passed・ruff 緑 → 本体がコミット a35db86（W3/report.md）
- [x] W3 評価 R1 → REVISE（B0 M1：run_autorun の decay 既定値を守るテストが無い。変異で全部緑）→ W3 implementer が tests/test_autorun.py に 2 本（変異で 2 本とも赤）→ 本体の再実行 147 passed → コミット 1c1f82d。W3/review-1.md
- [x] W3 評価 R2 → APPROVE（B0 M0。評価役が変異を自分で回して赤を確認。残り：test_cli.py に got["decay"] is True を W1 の後に 1 行）。W3/review-2.md

## 次にやること
完了。記録のコミットを feature/boatev に push。新しい段が初めて動くのは 12/28 05:40 の autorun の最後（実データでの確認は翌日のログと decay --status）。利用者は report.md の要判断を見る

（以前の記述）plan 評価 R1 と W0 の返事を待つ。R1 の指摘で plan を直し、W0 の赤を本体で確かめる。その後 W1（sonnet/medium）・W3（opus/medium）・W4（sonnet/medium）を並行に、W1 の後に W2（opus/medium）

## 要判断
（なし）

## モデル割り当て
- plan評価 R1 plan-reviewer fable/medium（背景）
- W0 implementer opus/medium（背景、R1 と並行）
- plan評価 R1 → REVISE（B0 M3）
- plan評価 R2 同じ評価役に SendMessage → APPROVE
- W4 implementer sonnet/medium → DONE
- W0 → DONE 1b73cd0
- W3 implementer opus/medium → DONE（コミットは本体 a35db86）
- W3 評価 R1 code-reviewer fable/medium → REVISE（B0 M1）→ W3 implementer に SendMessage → DONE 1c1f82d
- W1 implementer opus/medium → BLOCKED（テストの誤り 1 件）eb6c2ac
- W3 評価 R2 同じ評価役に SendMessage → APPROVE
- W0 の作者にテストの修正を SendMessage → DONE 074c8e2
- W1 評価 R1 code-reviewer fable/medium → REVISE（B0 M2）→ W1 implementer に SendMessage → DONE 9c9a622
- W1 評価 R2 同じ評価役に SendMessage → APPROVE
- W4 2 周目 SendMessage → DONE（コミット 05414fc は本体）
- 全体評価 R1 code-reviewer fable/medium → REVISE（B0 M2）
- W1 implementer にテスト a〜e を SendMessage → DONE ec1c736
- W4 implementer に spec a〜c を SendMessage → DONE（コミット 26449f3 は本体）
- 全体評価 R2 同じ評価役に SendMessage → APPROVE
- W0 に r2 の変更点を SendMessage
