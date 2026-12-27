---
task: s27-close-time-delay
course: 通常
plan: max
phase: done
updated: 2026-12-27 21:30
commit_gate: observe
stop_check: off
protect: [tests/test_closesched.py@24c8ac3, tests/test_today_close_change.py@24c8ac3, tests/test_snapshot_close_change.py@24c8ac3, tests/test_autorun_close_change.py@59618ff]
---

# s27-close-time-delay

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標
締切が遅れた（変更された）レースを取りこぼさず、変更後の締切に合わせて判定・記録する（brief の案 (A)）：
直前情報ページの「締切予定時刻」の一覧（場の全レース分）を読み、autorun の本判定（初回 締切 7 分前・展示前の再試行・締切 3 分前まで）と T-10・T-2 の予定を変更後の締切で組み直す。
`today --race` も変更後の締切で締切後の取得を止め、早すぎる判定はしない。中止レースは記録なしのまま、打ち切り条件（回数・時刻上限・場の順延の表示）で試行を止める。

## 不変条件（破る差分は BLOCKER）
- 本判定（月 1 万円上限）の判定条件・賭け金・記録形式を変えない。bets_log・odds_t5・shadow の表の列（スキーマ）は変えない。変えるのは「いつ判定するか」と、そのための締切時刻の読み取りだけ。締切時刻の列（bets_log・probs・snapshots の close_time）は変更後の締切で一貫させる
- **締切の変更が無いレース（ページの一覧が番組表と同じ、一覧が無い・読めない）では、`today --race`・`today --snapshot` の記録・標準出力・終了コードと、autorun の子の並び・開始時刻・終了コード・ログの `[異常]` 行と `まとめ:` は、変更前のコードとバイト単位で同じ**
- 本判定の予定は本判定（`today --race`）が保存した直前情報ページ（`data/today/pages/beforeinfo/`）だけから決める。スナップショットのページ（`shadow/pages/`）は本判定の予定に使わない（s26 の on/off 一致を保つ）
- 締切後の判定・記録を作らない（変更後の締切で）。締切の読み取りの失敗・例外は今までの動き（番組表の締切）に戻るだけで、本判定を止めない
- ページ取得は直列・3 秒に 1 件以上（ロックの両端で待つ既存の規則）。再試行もこの規則の中。並列取得なし
- 中止レースで無限に試行しない（回数・時刻の上限を定数で持ち、spec に書く）
- `betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py` は変更しない。閾値・モデル・`config.yaml`・`reports/gate1_judgment.json` に触れない。ゲート 1 を再実行しない。投票・実購入をしない。テストはネットワークに出ない
- 稼働中の autorun（12/27 05:40 起動）に影響させない：開発は worktree、本番ツリーへの反映は当日の `まとめ:` の後。本番の当日の bets_log・odds_t5 を直接読まない（memory no-live-reads）

## パス
- REPO（本番ツリー、autorun が動いている）: C:/Users/81901/boatrace / feature/boatev（HEAD e7325df）
- 開発ツリー（worktree）: C:/Users/81901/boatev-s27-wt / ブランチ s27-close-delay-wip（e7325df から）。コードの変更はここだけ。tests/fixtures/real は本番ツリーから写した（git 外）
- WORK: C:/Users/81901/boatrace/.claude/loop/s27-close-time-delay/（brief・state・plan・api・review-*・W*/・report・vault-notes・logs/・tools/）。サブエージェントは .claude/ の下に書けないので返事で全文を返させ、本体が写す（memory）
- ROADMAP: .claude/loop/ROADMAP.md（編集は worktree 側のファイルで）
- VAULT: このPCには無い（vault-notes.md に書き、利用者が転記。s19〜s26 と同じ）

## 検証コマンド（worktree の中で実行）
```
cd C:/Users/81901/boatev-s27-wt
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff check .
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff format --check .
PYTHONIOENCODING=utf-8 PYTHONPATH=C:/Users/81901/boatev-s27-wt C:/Users/81901/boatrace/.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s27
```

## ベースライン（2026-12-27 16:35 実測）
- 保護ファイルの sha256（開始時、s26 と同じ）：models/blend.json a3f5ef56… / models/fundamental.json f3ff1439… / models/fundamental.txt 2ac39f55… / reports/gate1_judgment.json 35ad9ce4… / config.yaml 7697d558…
- ruff・pytest（worktree、fixtures/real あり）：logs/baseline.txt（下の進捗に結果）
- 12/26 の autorun：大村 1〜12R・宮島 6R・7R が「締切 3 分前まで展示前のまま（4 回試行）」（data/today/autorun/20261226.log）

## 偵察の要点（plan の根拠。ページの実物で確認済み）
- 直前情報ページにもオッズページにも「締切予定時刻」の表がある（見出しは場の 1R〜12R のリンク `?rno=K&jcd=JJ&hd=YYYYMMDD`、本体の行は `締切予定時刻` のセルの後に各 R の `HH:MM`）。変更があると表の後に「締切予定時刻が変更されております。ご注意ください。」
- 遅延：宮島 12/26 6R は 12:16（T-10 のオッズページ）では 12:26 のまま、12:19（本判定の初回の直前情報）で 12:36、7R は 12:22 の 6R のページで 13:05・12:48 で 13:17。大村 12/26 は 15:10 の 1R の初回で 1R 16:16（当初 15:17）
- 中止：三国 12/26 は 09:06 以降、当日のタブが「12月26日 順延」。大村 12/25 は 6R 以降が遅延のあと中止（開催は 1〜4R）。中止を処理したレースの時刻は処理の時刻（ページの取得時刻より前）に置き換わるが、処理の途中では未処理の中止レースに**番組表より早い未来の時刻**が入る（18:39 のページで 10R〜12R 18:43〜19:03、番組表 19:48〜20:45。plan 評価 R1 指摘 1）。注記の無いページもある → 注記でなく時刻そのものを見る。番組表より早い時刻には追わず、取得時刻以前の時刻を締切済みとみなす
- 合成フィクスチャ `tests/fixtures/pages/beforeinfo.html`・`odds.html` にも表がある（見出しは jcd=04・hd=20260115 の 1R・2R だけ、`10:45`・`11:14`）。見出しの場・日付の検査で他の場のテストには効かない。04 の 1R・2R を使う既存テストがあれば W0 で確かめる
- `today --race` は取得の前に番組表の締切で `締切を過ぎている`（終了 1）を出す → 遅れたレースは子の側でも変更後の締切が要る
- bets_log の close_time は週次（`weekly --status` の 15 分）・`today --status`・shadow の probs（log_row から）・day_report の締切に使われる

## コースの選定
- 通常。見積もり：work-item 5（W0 受入テスト・W1 締切一覧の読み取り・W2 today --race とスナップショットの子・W3 autorun の組み直し・W4 spec/ROADMAP）＋本体の実ページの読み取りの確認・リプレイ・砂場・反映。持ち場は 1 本につながる（読み取り → 子 → autorun）。最大 risk は high（本判定の経路 today.py と autorun の予定）
- 選び直す条件：plan で work-item が 6 を超え、独立した持ち場が 2 つ以上になったら

## 進捗
- [x] 偵察（brief・ROADMAP s24〜s26・autorun.py 全体・today.py の --race・snapshot.py・shadow の close_time・保存ページの実物）
- [x] worktree 作成（C:/Users/81901/boatev-s27-wt、s27-close-delay-wip）
- [x] ベースライン：ruff check・format --check exit 0（450 files）、pytest 1,739 passed / 36 skipped（worktree、112.9 秒。skip は config.yaml が無く 7-Zip のパスが例の値のもの。合計 1,775 は本番の 1,774+1 と同じ）。logs/baseline.txt
- [x] plan → plan.md（revision 1）・api.md・context.md
- [x] plan 評価 R1 → REVISE（B2 M2：中止の途中の「番組表より早い未来の時刻」・変更前に取った T-10 の ok が古い締切のまま・試行したレースの結末と bad・例外の世界と --plan のテスト）→ plan revision 2（番組表より前には追わない・is_closed・古い行の置き換え・last を写してから _refresh・C12 --plan）。実ページ 4 枚を足した（計 15 枚）
- [x] plan 評価 R2 → REVISE（B1：再起動時の is_closed が変更の無い日でも before_start・existing を closed に変える）→ revision 3（is_closed は表の時刻が番組表と違うときだけ、起動時は 3 段）
- [x] plan 評価 R3 → APPROVE（B0 M0）。plan.md revision 3 approved
- コースの選び直し：plan の実数は work-item 5（W0〜W4）、持ち場は 1 本 → 通常のまま
- [x] W4 spec・ROADMAP — DONE（W4/report.md、worktree 未コミット）。spec 266 行の「表の時刻がページの取得時刻以前 → 締切済み」に「番組表と違う」を足す（revision 3 の変更。W3 の後に spec を実装に合わせるとき一緒に）
- [x] W0 受入テスト — DONE。本体の再実行：44 failed・57 errors は新しい 4 ファイルだけ、1,780 passed（既存 1,739＋今のコードで緑の性質テスト 41）・36 skipped（logs/w0-red.txt）。スナップショット 33e5797（W4）・24c8ac3（W0）。W0/report.md に仮決め 7 点
- [x] 本体の準備：tools/snap_prod.py（当日以降のファイルを開かない形に直した）で 12/24〜12/26 を C:/Users/81901/AppData/Local/Temp/s27-prod-snap に写した（16:13）。tools/replay_check.py で旧コード（本番ツリー e7325df）の再生を背景で開始（logs/replay-old-1.*）
- [x] 本体の準備（続き）：旧コードの再生 466 レースすべて終了 0・行あり（logs/replay-old-1.*）。砂場 tools/sim_delay_day.py を旧コードで回し、本番の実績と一致（12/25 記録 170・展示前のまま 10、12/26 記録 130・展示前のまま 26。logs/sim-old-1.*）。tools/close_parse_check.py は W1 の後に回す
- [x] W1 closesched.py — DONE、本体の再実行：test_closesched 57 passed。スナップショット f6a8f22
- [x] C14 前半（tools/close_parse_check.py、logs/close-parse-1.txt）：12/24〜12/26 の保存ページ 1,397 枚（直前情報 621・本判定のオッズ 466・スナップショット 310）で読めない 0。締切の変更は毎日数場（12/24 08・13、12/25 03・10・13・15・19・24、12/26 03・08・10・17・24）。記録済みのうち判定時のページで締切が変わっていたもの 28 件（12/24 6・12/25 12・12/26 10。今の締切の 7.7〜16.8 分前に判定）→ 要判断 5 の材料
- [x] W1 評価 R1 → REVISE（B0 M1：表の形の検査）→ bc62ec7（<tr> の中だけ・th の数 − 1 == N、tests/test_closesched_unit.py）→ R2 APPROVE（W1/review-2.md）。bc62ec7 で保存ページ 1,397 枚を読み直し同じ結果（logs/close-parse-2.txt）
- [x] W2 — DONE 18d8663（W2/report.md）。本体の再実行 24 failed（W3 の範囲だけ）/ 1,860 passed
- [ ] W2 評価 R1（fable/medium）→ REVISE（B0 M3 既存 1：締切の分からない欠測が ok を置き換える・変更後の締切の直前の取得でオッズと記録が締切の後・_check_reverted_close のテストなし。既存：変更なしの経路も同じ数秒の穴）→ W2 implementer に SendMessage
- [x] W3 — DONE（別の worktree）。autorun.py を取り込み 6532b9e。W2＋W3 の通し 1,884 passed / 36 skipped（logs/w3-tests.txt）。受入テストは 24c8ac3 から無変更、betting・betslog・backtest・config・config.example.yaml・weekly は差分なし
- [ ] W3 評価 R1（fable/medium、背景）
- [x] 砂場（tools/sim_delay_day.py。偽の子の取得は開始 + 15 秒＝本番 12/26 の実測の中央値 14 秒、保存ページを時刻順に読む不具合を直した版）：旧コードは本番の実績と一致（12/25 記録 170・展示前のまま 10、12/26 130・26）。revision 3 の実装は 12/26 記録 138 だが宮島 8R・12R（旧コードは記録）を落とす（前のレースのページの遅れを信じて初回を遅らせ、縮んだ実締切を過ぎた）。「未試行の初回は番組表の 7 分前のまま」の一時コピーは 140 で旧コードの記録を落とさない、子は 262 → 197 本（logs/sim-{old,new,probe}-2.*）→ plan revision 4
- [x] plan revision 4（C8 の初回の規則）→ plan 評価 R4 APPROVE（確認できなかったこと：砂場で開催されたのに revision 4 でも記録できない 12/26 の 4 件＝宮島 7R・大村 1R・4R・10R、締切 3 分前で再試行を終えた後にさらに遅れた型。report の要判断に件数と型を書く）・受入テスト tests/test_autorun_close_change.py の該当箇所の書き直し（W0 の作者、背景。書き直しの間だけ protect から外した）→ W3 の 2 周目に W3 評価の指摘と一緒に渡す
- [x] リプレイ（C14 後半、--isolate＝各レースの前に当日の bets_log を本番のそのレースより前の行に戻す）：旧コード（e7325df）・新コード（3246449、git archive で書き出し）とも 466 レース。締切が番組表と同じレース 423 件はバイト単位で一致（不一致 0）。締切が変わった 43 件：まだ早い（終了 0 → 4、本番なら変更後の締切 − 7 分に判定）21、close_time が変更後（1 分の遅れ）7、同じ 13、取得前の警告 1 行だけ 2（前のページの古い遅れ。取得したページでは番組表に戻り判定は同じ：202612260812・202612261712）。logs/replay-{old,new}-2.*・replay-compare-2.txt。1 回目（--isolate なし）の 23 件の不一致は、前のレースがまだ早いで記録されず当日の予算が変わった連鎖だった（replay-compare-1.txt）
- [ ] W2 → 評価
- [ ] W3 → 評価
- [x] 反映：12/27 の まとめ:（20:43:19、192 R 記録、異常 0、LastTaskResult 0）の後に本番ツリーで squash merge → 検証ゲートで tests/test_today_real.py が落ちた（実サンプルの 12/08 江戸川 1R のページが 10:59 → 11:07 の遅れ、新しい規則どおり まだ早い）→ worktree でテストを直し（6698698・73f5a52、評価 APPROVE all/review-real-1.md）→ 本番ツリーで ruff 2 本 exit 0・pytest 1,928 passed / 1 skipped（logs/deploy-gate-2.txt）→ hash 前後 2,204 件同じ → autorun --plan・weekly --status・today --status 終了 0 → コミット 312fd73
- [x] 12/27 の保存ページ 767 枚も読めない 0、判定時に締切が変わっていた記録 12 件（logs/close-parse-1227.txt）
- [x] report.md・vault-notes.md・ROADMAP の s27 節（検証・反映）・フェーズ表（完了）

## 次にやること
完了。コード 312fd73 と記録のコミットを feature/boatev に push。新しい規則が初めて動くのは 12/28 05:40 の autorun。利用者は report.md の要判断を見る

## 要判断
（なし）

## モデル割り当て
- plan評価 R1 plan-reviewer fable/medium → REVISE（B2 M2）
- plan評価 R2 同じ評価役に SendMessage
- W4 implementer sonnet/medium（R2 と並行）→ DONE
- plan評価 R2 → REVISE（B1 M0）
- plan評価 R3 同じ評価役に SendMessage → APPROVE
- W0 implementer opus/medium（R3 と並行）→ DONE（赤を確認）
- W1 implementer sonnet/medium → DONE f6a8f22
- W1 評価 R1 code-reviewer opus/high → REVISE（B0 M1）→ W1 implementer に SendMessage
- W2 implementer opus/medium（W1 評価と並行）
- W3 implementer opus/medium（別の worktree、並行）→ DONE
- W1 評価 R2（同じ評価役）→ APPROVE
- W2 評価 R1 code-reviewer fable/medium → REVISE（B0 M3）→ W2 implementer に SendMessage
- W3 評価 R1 code-reviewer fable/medium → REVISE（B1 M1）→ W3 implementer に SendMessage（本 worktree）
- W2 評価 R2 同じ評価役に SendMessage → APPROVE
- W3 implementer 2 周目（本 worktree）→ DONE fba7e7f
- W3 評価 R2 同じ評価役に SendMessage → APPROVE
- W4 implementer 2 周目（spec を実装に合わせる）SendMessage → DONE 800576d
- 全体評価 R1 code-reviewer fable/medium → REVISE（B0 M3）
- W3 implementer（通しのテスト）→ DONE 5fdd670
- 全体評価 R2 同じ評価役に SendMessage → APPROVE
- 実サンプルのテストの修正の評価 code-reviewer sonnet/high → APPROVE
- plan評価 R4（revision 4）同じ評価役に SendMessage → APPROVE
- W0 implementer に SendMessage（revision 4 の受入テストの書き直し）→ DONE 59618ff（W0/report-rev4.md、5 件）

## 発見（途中のメモ）
- 記録のコミットの前に、--isolate なしの 1 回目のリプレイの署名（logs/replay-{old,new}-1.sig.jsonl、各 1 MB）を消した（2 回目で置き換わり、要約は replay-compare-1.txt と state に残る）
- 締切の変更は毎日 2〜6 場で起きる（12/24〜12/26）。記録済みのうち判定時に既に締切が変わっていた 28 件（遅れ 3 分以下が 16 件）。1〜3 分の遅れのレースでは取れていた T-10 の ok が今の締切の no_slot に置き換わる見込み（3 日で 16 件程度。HTML は残る）→ 要判断 3
- 砂場で残る 4 件（宮島 7R、大村 1R・4R・10R。締切 3 分前で再試行を終えた後にさらに遅れた）→ 要判断 4
- 全体評価の確認できなかったこと：遅れが自分のページの後で縮む型（宮島 12/26 7R）、再起動の前に古い締切で取った T-10 が置き換えられずに残る（plan_snapshots は起動時に窓の過ぎたラベルを入れない）、12/26 のスナップショットのページ 310 枚のうち約 20 枚が close_changed になる目安、中止レースで初回の終了 4 の分だけ 1 回多い例（子の合計は減る）
- 既存（範囲外）：締切の変更が無いレースでもオッズの取得時刻が締切以後で締切時オッズの表示でなければ記録しうる（e7325df と同じ）。tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it が並行の pytest の時に 1 回だけ落ちた
