VERDICT: REVISE
BLOCKER: 1 / MAJOR: 1 / 既存: 0

対象: worktree C:/Users/81901/boatev-s27-wt の `git diff 18d8663 6532b9e`（boatev/autorun.py だけ、+336 −27）。
REVIEW.md は分岐元（18d8663）に無い。ルーブリックは rubric-code.md。

先に 1 点。評価の途中（17:15 ごろ）で plan.md が revision 3 → 4（approved）に変わり、受入テスト
tests/test_autorun_close_change.py が 59618ff で差し替わった（state.md の protect も @59618ff）。
依頼は revision 3 だったので、下の表は「rev 3 での判定」と「いまの rev 4 での判定」を分けて書く。
BLOCKER 1 件は rev 4 に対する不充足で、rev 3 に対しては不充足は見つからなかった。

## 受入基準の対応
| 受入基準 | 実装箇所（autorun.py） | 担保するテスト | 判定 |
|---|---|---|---|
| C8 子の後と起動時に締切を直す・変更ごとにログ 1 行と jsonl 1 件 | `_attempt` 625-666、`_refresh` 792-809、`_decide` 680-715、`_apply` 717-790、起動時 `_startup_closes` 811-828 / `_startup_settle` 830-847、`run_races` 554-565 | test_miyajima_…、test_omura_…、test_delay_shrinks、test_delay_found_after_not_exhibited_attempt、test_restart_applies_… | rev 3: 満たす（6532b9e 時点で緑）。**rev 4: 満たさない（指摘 1）** |
| C9 打ち切り①〜⑤・bad に入れない・`[異常]` の行数 | `_decide` 695-712、`_apply` 748-789、`_attempt` 644-666、`run_races` 588-602 | test_venue_postponed_cancels_rest、test_cancelled_races_in_list_are_closed、test_closed_races_do_not_count_…、test_delay_over_three_hours_not_followed、test_attempts_per_race_capped_at_12、test_too_early_without_readable_close_… | 満たす |
| C10 変更の無い日・例外の世界・再起動・on/off | `_decide`（変更なしなら空）、`_read_schedule` 673-678、`_attempt` 643（max = started + 60 秒） | test_unchanged_worlds_*、test_on_off_same_main_with_close_changes、既存 test_autorun.py・test_autorun_snapshot_plan.py（無変更で緑） | 満たす（下の自分の確認も） |
| C11 スナップショットの組み直し | `_snap_replan` 1004-1033、`_snap_replace_stale` 996-1002、`_snap_until` 905-907、`_snap_take` 961-972 | test_snapshots_follow_new_close、test_snapshots_of_cancelled_races_are_dropped、test_failed_retake_writes_missing_with_new_close、test_passed_new_window_replaces_old_ok_with_no_slot | 満たす |
| C12 --plan | `run_plan` 1252-1282 | test_plan_unchanged_day_same_output、test_plan_shows_changed_close、test_plan_shows_postponed_and_closed | rev 3: 満たす。**rev 4: 満たさない（指摘 1。test_plan_shows_changed_close）** |
| 不変条件：変更の無い世界でバイト単位で同じ | 同上 | 同上 | 破っていない |
| 不変条件：本判定の予定は beforeinfo だけ・スナップショットの有無で変わらない | `_read_schedule` は `closesched.venue_schedule` だけ。`_snap_replan` は `_snap_todo` だけを書く | on/off のテスト | 破っていない |
| 不変条件：中止レースで無限に試行しない | 661-666（12 回）、709-712（3 時間）、695-698（タブ） | 上の C9 のテスト | 破っていない |

自分で確かめたこと（リポジトリ外の確認用テスト。C:/Users/81901/AppData/Local/Temp/s27-rv3-probe/test_probe.py）:
- 旧コード（18d8663 の autorun.py をそのまま読み込んだもの）と新コードを、`ta._random_scene` の 60 場面 × スナップショット on/off で「ページなし・表＝番組表・番組表より早い未来の時刻」の 3 世界に流し、子の全部（スナップショットを含む。引数・開始・終了・上限）、ログの全文（一時フォルダのパスだけ置き換え）、jsonl の全件、終了コードを比べた。120 件すべて一致。既存の C10 のテストは新コードの世界どうしの比較なので、旧コードとの直接の比較を足した形
- 締切が変わる世界の乱数の場面 300 件（2 場、遅れ・縮む・番組表より早い・中止の処理・タブの順延・3 時間超・毎回延びる・表なしを時刻で切り替え、終了 0/3/4/1/タイムアウトを混ぜる）で、スナップショット on/off の本判定の子・`[異常]`・まとめ・終了コードが一致、1 レースの試行 ≤ 12、どの `--race` の開始も「その時点の保存ページでの今の締切」の 3 分前以前、今の締切 − 番組表 ≤ 3 時間、全レースに結末、「内部エラー」なし。300 件すべて通過（rev 3 の規則での確認。開始 ≥ 今の締切 − 7 分も rev 3 では成立）
- tests/test_autorun_close_change.py・test_autorun.py・test_autorun_snapshot_plan.py：6532b9e の時点（24c8ac3 版のテスト）で 190 passed。59618ff 版のテストでは test_autorun_close_change.py が 5 failed / 47 passed

## 指摘

### [BLOCKER] 1. 未試行のレースの初回を新しい締切 − 7 分に動かしている（plan revision 4 の C8・2.4・2.6・C12 に合わない）
- ファイル:行 — boatev/autorun.py:743-747（`_apply`。`x.attempts == 0` のとき `x.next_time = new − FIRST_LEAD`）。同じ種類の箇所：起動時①も `_startup_closes` 827 → `_apply` を通るので同じ。`run_plan` 1273-1277（変更があると「初回」を新しい締切 − 7 分で表示）。`rg "FIRST_LEAD" boatev/autorun.py` の残り（531 load_races、643 `_attempt` の再試行、1268 変更なしの表示）は rev 4 と合っている
- 問題の種類 — 受入基準の不充足（評価中に改訂された基準に対して）
- 理由 — rev 4 は「未試行のレースの初回は番組表の締切 − FIRST_LEAD のまま（変えない）。試行済みだけ max(retry_after, close − FIRST_LEAD)」。根拠は plan 4 節の砂場（rev 3 の実装は 12/26 の宮島 8R・12R を落とす：前のレースのページの遅れを信じて初回を遅らせ、縮んだ実締切を過ぎる）。旧コードが記録できたレースを落とすので、目標「取りこぼさない」に反する
- 失敗の示し方 — worktree の HEAD（59618ff、autorun.py は 6532b9e と同じ）で `pytest tests/test_autorun_close_change.py` → 5 failed：test_miyajima_delay_found_on_first_attempt、test_omura_one_hour_delay_moves_all_races、test_delay_shrinks[13:05…]、test_restart_applies_known_changes_from_saved_pages、test_plan_shows_changed_close
- 取りうる選択肢 — `_apply` で未試行（`attempts == 0`）は `next_time` を触らない（`close` と `programmed` は直す）。`run_plan` の「初回」は番組表の締切 − 7 分のまま、「締切」だけ今の締切にする。直すときに確かめること：(a) 未試行で締切が遅れたレースは初回が今の締切 − 7 分より前になるので、`_attempt` 643 の注記「started ≥ close − 7 分」は変更ありの世界では成り立たなくなる（式 `max(retry_after, close − 7 分)` 自体は rev 4 のまま正しい）(b) 遅れたレース 1 件につき終了 4 が 1 回増えるので、12 回の上限に 1 回ぶん近づく (c) スナップショットの窓は今の締切のまま（rev 4 2.6）なので `_snap_replan` は変えない

### [MAJOR] 2. docs/spec.md の autorun の記述が実装と食い違う（差分で古くなった行）
- ファイル:行 — docs/spec.md:266、273（worktree）。autorun.py の差分の外だが、この差分で内容が決まった行
- 問題の種類 — 変更で古くなった文書。同じ種類の全箇所：
  - 266「`--race` の子の後（どの終了コードでも）」→ 実装は終了 2 では読まない（autorun.py:628-630。仮決め③）
  - 266「表の時刻がページの取得時刻以前（締切済み）」→ 実装は「番組表と違い、かつ取得時刻以前」（`closesched.is_closed`。state.md の進捗に既に控えあり）
  - 266「未試行は新しい締切の7分前」→ rev 4 では番組表の 7 分前のまま（指摘 1 を直した後の姿に合わせる）
  - 266 に、終了 1・タイムアウトの次の試行が「前の試行の 60 秒後か新しい締切の 7 分前の遅いほう」になること（仮決め④）が無い
  - 273「変わる前に取った行は取り直して置き換える」→ 新しい窓が過ぎていたラベルは今の締切の `no_slot` で置き換える（autorun.py:996-1002、1028-1031）が書かれていない
- 理由 — CLAUDE.md「仕様は docs/spec.md が正」。終了コードごとの動きと欠測の意味は翌朝のログ・shadow の読み方に直結する
- 失敗の示し方 — spec 266 の文と autorun.py:628-630・643、spec 273 と autorun.py:1028-1031 を並べて読む
- 取りうる選択肢 — W3 の範囲は autorun.py だけなので、本体が spec を合わせる段（state.md の進捗に控えのあるもの）で上の 5 点をまとめて直す

## 仮決め①〜⑤の判定
- ① not_followed のレースの close を番組表のままにする — 妥当。追わないと決めた締切を jsonl の close に書かないほうが、「close = autorun が使った締切」で一貫する。表の時刻は `[異常]` 行に出ている（785 行）
- ② 終了 0 のレースも締切を直してスナップショットを組み直す（順延・中止のタブでは直さない）— 妥当。子は取得したページの表で close_time を記録するので、`r.close` と bets_log の close_time が揃い、T-2 が今の締切の窓に動く（test_passed_new_window_… が通る）。結末は `recorded` のまま（`_decide` 701 の `eligible`）
- ③ 終了 2 では一覧を読まない — 妥当。その日を打ち切るので読んだ結果を使う場面が無い。spec の「どの終了コードでも」は直す（指摘 2）
- ④ 終了 1・タイムアウトの次の試行を max(retry_after, close − 7 分) — 妥当。変更が無いときは started + 60 秒と同じ（旧コードとの 120 場面の比較で一致）。締切が今回の読み取りで遅れたときだけ違い、plan どおり 60 秒後に試行しても子は「まだ早い」（終了 4）で帰るだけなので、要求が 1 件減る。失敗 2 回で終える規則は同じ
- ⑤ `replace_stale` と `_snap_replace_stale` — 妥当。本判定の側（`_refresh`）で行を書かず、スナップショットの段で SNAPSHOT_GUARD の検査（899 行）の後に書くので、本判定の開始を遅らせない（on/off の 300 場面で一致）。古い close_time の行だけがあるときしか書かない（1001 行）ので、今の締切の ok は消さない

## チェックリスト
- brief.md に信頼性チェックリストの項目は挙がっていない

## 既存
- なし

## 確認できなかったこと
- 実ページ（12/24〜12/26）での旧／新の並び — 本体が砂場（tools/sim_delay_day.py）で回すと聞いたので自分では回していない。見たのは合成ページの場面だけ。rev 4 の根拠の砂場の結果（logs/sim-*-2.*）も読んでいない
- 評価中に worktree の boatev/shadow.py・boatev/today.py に未コミットの変更が入った（W2 の修正中とみられる）。自分の乱数の確認はその作業ツリーの上で回っている。autorun.py は 6532b9e と同じであることを `git diff --quiet HEAD -- boatev/autorun.py` で確かめた。shadow.record_snapshot の規則が変わると、`_snap_take` 964-972 と `_snap_replace_stale` の結果は変わりうる
- `--plan` は番組表 + 3 時間を超える変更でも「締切 HH:MM（番組表 HH:MM から変更）」と出し、autorun が追わないことは出さない（run_plan 1271-1277 に MAX_CLOSE_DELAY の検査が無い。実装役の報告にもある）。C12 の文面はこの場合を定めていないので指摘にはしていない。読み取りだけの表示
- 結末の付いたレース（記録・展示前のまま・失敗）の締切が後のページでさらに変わった場合、そのレースのスナップショットの予定は古い締切のまま（plan 2.4 が「まだ結末の無いレース」に限るため）。子は自分で今の締切を読むので行の close_time は子の側で揃うが、autorun が書く `no_slot`・`child_error` は古い締切になる。同じ場の次の `--race` はふつう 20 分以上後なので実際に起きるかは実データで見ていない
- `_apply`（717-790）は `_refresh`・起動時の try の外。例外になりうるのはログ・jsonl の書き込みだけと読んだ（辞書の引きは `is_closed`・`close_of` が真のときだけで KeyError にならない）。書き込みの失敗は `run_child` の同じ書き込みでも起き、レース中は run_races 583-585 が受けて `failed`、起動時は run_autorun が受けて終了 5 になる。実際に I/O を失敗させては確かめていない
- 12 回の上限は、受入テストでは終了 4 の経路だけ。終了 3・1 の混ざる経路は自分の乱数 300 場面（試行 ≤ 12）で見ただけで、専用のテストは無い
