# report — s27-close-time-delay（締切時刻の変更（遅延）への追随、2026-12-27、実行PC）

brief：`brief.md`。plan：`plan.md`（revision 4、approved）。コース：通常（W0〜W4）。開発は git worktree（`C:/Users/81901/boatev-s27-wt`、ブランチ `s27-close-delay-wip`。W3 の 1 周目だけ別の worktree `boatev-s27-wt3`）、本番ツリーへの反映は 12/27 の autorun の「まとめ」の後。

## 要判断

どれも取り消しやすい仮決め（plan 6 節）。推奨のまま反映した。

1. **上限の値**：遅れの上限 3 時間（`autorun.MAX_CLOSE_DELAY`）、1 レースの `--race` の試行 12 回（`MAX_RACE_ATTEMPTS`）、「まだ早い」の境 8 分（`today.CHANGED_CLOSE_LEAD`。autorun の初回 7 分前 + 1 分の余裕。通しのテストで 7 分と 8 分の関係を固定）
2. **中止の扱い**：番組表より早い時刻には追わない（中止の処理の途中で番組表より早い未来の時刻が入るため）。表の時刻が番組表と違い、かつページの取得時刻以前なら「締切済み（一覧）」、場の当日のタブが「順延」「中止」なら場の残りは「中止」。どちらも「5 レース続けて失敗」に入れない。`[異常]` は 1 回の読み取りで理由ごとに 1 行（今までは中止レース 1 件ごとに「展示前のまま」の 1 行）。砂場では 12/26 の三国が 09:07 の 2R のページで残り 11 レースを止め、--race の子が 1 日 262 → 197 本に減った
3. **T-10・T-2 の置き換え**：締切が変わる前に取った行は、取り直した行（または今の締切の `no_slot`）で置き換える（列の締切を今の締切で一貫させるため。元のオッズは `shadow/pages/` の HTML に残る）。**小さな遅れのレースでは、取れていた T-10 の ok が `no_slot` に置き換わることがある**（1 分の遅れは初回で記録するので必ず置き換わる＝通しのテストで確認。2〜3 分は新しい T-10 の窓が本判定の空きに入れば取り直す。12/24〜12/27 の記録済みで判定時に締切が変わっていた 40 件のうち、遅れ 3 分以下は 26 件＝多くて 1 日 6〜7 件。12/26 のスナップショットのページ 310 枚を新しい規則に当てると約 20 枚が `close_changed`＝全体評価の目安）。代わりの案：取れていた行の close_time だけを今の締切に書き換えて ok を残す（取得時刻は T-10 の窓の外になる）
4. **一度結末の付いたレースは戻さない**：砂場（12/26）で、開催されたのに新コードでも記録できないレースが 4 件残った。3 件（大村 1R・4R・10R）は締切 3 分前で再試行を終えた後に同じ場の次のページで締切がさらに遅れていた型、1 件（宮島 7R）は自分のページの後で遅れが縮んだ型（12:48〜12:53 のページで 13:17、実締切 13:06。変更後の締切 − 7 分の再試行が実締切の後になる。旧コードも記録できていない）。砂場のページは旧コードの取得時刻のものだけなので、本番で本当に落ちるかは分からない。戻す規則を足すと、中止レースの試行が増える
5. **ゲート 2 基準 2 の測定期間**：`--race` の時刻の規則の定数（`FIRST_LEAD` 7 分・`RETRY_GAP`・`LAST_START`）は変えず、基準を「今の締切」に直しただけなので、測定期間はやり直さない（推奨）。ただし、今までの記録には判定時に既に締切が変わっていたレースが 40 件あり（12/24 6・12/25 12・12/26 10・12/27 12、実締切の 7.7〜16.8 分前に判定、bets_log の close_time は番組表の値）、展示前のままで記録できなかったレース 38 件（12/24 2・12/25 10・12/26 26。中止を含む）の多くは遅れか中止だった。補正値を固定するとき、この 28 件を除くか含めるかを決める必要がある（`logs/close-parse-2.txt`・`close-parse-1227.txt` に一覧）

## 変更

### W0 受入テスト（implementer opus/medium）— risk mid
- `tests/test_closesched.py`・`test_today_close_change.py`・`test_snapshot_close_change.py`・`test_autorun_close_change.py`（新規）。実ページ 16 枚（`tests/fixtures/real/pages/close_schedule/`、git 外）を含む。赤 44 failed・57 errors を本体が確かめた（`24c8ac3`）。plan revision 4 で `test_autorun_close_change.py` の 5 件を書き直した（`59618ff`、`W0/report-rev4.md`）
- 検証：本体の再実行 `logs/w0-red.txt`

### W1 `boatev/closesched.py`（implementer sonnet/medium）— risk mid
- 締切予定時刻の表の読み取り（`parse_close_schedule`）、保存ページからの場の最新の一覧（`venue_schedule`）、今の締切（`close_of`）、締切済み（`is_closed`）。評価 R1 の MAJOR（本体の 2 行目・リンクの無い見出しで別の行・列を読む）を直した（`bc62ec7`、`tests/test_closesched_unit.py`）
- 検証：test_closesched 57＋単体 3 passed、12/24〜12/26 の保存ページ 1,397 枚で読めない 0（`logs/close-parse-2.txt`）

### W2 `today --race`・`today --snapshot`・`shadow.record_snapshot`（implementer opus/medium）— risk high
- `today.py`：取得前・取得後の今の締切の検査、終了 4「まだ早い」（`EXIT_TOO_EARLY`、`CHANGED_CLOSE_LEAD` 8 分）、変更後の締切の後のオッズは記録しない、保存ページでは遅れていたが番組表に戻ったページの扱い。`snapshot.py`：今の締切、`close_changed`、古い締切の行の取り直し。`shadow.py`：`REASON_CLOSE_CHANGED`、close_time の違う行の置き換え（None は置き換えない）
- 評価 R1 の MAJOR 3 件（close_time の無い欠測が ok を置き換える・変更後の締切の直前の取得でオッズが締切の後・分岐のテスト）を直した（`3246449`、`tests/test_today_close_change_extra.py`）
- 検証：`logs/w2-tests.txt`・`w2r2-tests.txt`

### W3 autorun（implementer opus/medium）— risk high
- `_refresh`（`--race` の子の後・起動時に場の一覧を読み、今の締切・中止・締切済み・追わないを当てる）、起動時の 3 段、未試行の初回は番組表の 7 分前のまま（plan revision 4）、試行済みは max(+60 秒, 今の締切 − 7 分)、12 回の上限、スナップショットの組み直しと `no_slot` での置き換え、`--plan` の表示、jsonl `close_change`・`venue_cancelled`
- 評価 R1 の BLOCKER（revision 4 の初回の規則）を直した（`fba7e7f`）。全体評価 R1 の MAJOR に応えて本物の子を通すテストを足した（`5fdd670`、`tests/test_autorun_close_change_e2e.py`）
- 検証：`logs/w3-tests.txt`・`w3r2-tests.txt`・`all-r1-tests.txt`

### W4 spec・ROADMAP（implementer sonnet/medium、2 周）— risk low
- spec 259・266・273 行（`today --race`・autorun・スナップショット）。全体評価 R1 で spec の 12 回の扱い（plan どおり最後の結末で数える）と ROADMAP の s27 節を本体が直した（`d871440`）。反映の後に ROADMAP の検証・反映の行を本体が書いた

### 反映の途中の修正（本体）— risk low
- `tests/test_today_real.py`：実サンプル（12/08 江戸川 1R）のページが番組表 10:59 → 11:07 の遅れで、新しい規則どおり番組表の 7 分前は「まだ早い」になった。1 回目（終了 4）→ 今の締切の 7 分前に 2 回目（記録、close_time 11:07）の形に直した（`6698698`・`73f5a52`、評価 APPROVE `all/review-real-1.md`）

本番ツリーのコミット：`312fd73`（squash、15 ファイル、+3,120 −48）

## 確認方法と止め方

- 確認：翌日以降の `data\today\autorun\<YYYYMMDD>.log` の `締切変更:` の行（締切の変更を読んで今の締切を直した記録）、`[異常]` の行（中止・締切済み・追わない・12 回・追いつけない）、`まとめ:` の結末の数（`中止`・`締切済み（一覧）`・`締切変更を追わない` が増えた）。jsonl の `close_change`・`venue_cancelled`・`race_outcome` の `programmed`。`boatev autorun --plan` は「（番組表 HH:MM から変更）」を出す
- 実データでの遅延追随は、次に遅延が起きた日のログで確かめる（12/27 も江戸川・多摩川・宮島で 1〜5 分の変更があったので、12/28 以降もほぼ毎日出る見込み）
- 止め方：締切の変更への追随だけを止めるスイッチは無い。戻すときは、その日の autorun の `まとめ:` の後に本番ツリーで `git revert 312fd73`（新しい置き場・ファイルは無い。bets_log・probs・snapshots の close_time は変更後の締切のまま残る）。autorun 全体を止めるのは今までどおり `data\today\autorun\STOP`

## 反映

- 12/27 の autorun の `まとめ:`（20:43:19、192 R すべて記録、`[異常]` 0、LastTaskResult 0）の後に、本番ツリー（HEAD `e7325df`、feature/boatev）で `git merge --squash s27-close-delay-wip` → 実サンプルのフィクスチャ（`tests/fixtures/real/pages/close_schedule/`、git 外）を写す → 検証ゲート → 実サンプルのテストの修正 → 検証ゲート → コミット `312fd73`
- 反映と読み取りの確認の前後で `data/today/`（shadow を含む）と保護ファイルの sha256 2,204 件が同じ（`logs/deploy-hash-before.txt`・`after.txt`・`after2.txt`）。`autorun --plan`・`weekly --status`・`today --status` は終了 0（`logs/deploy-readonly.txt`）
- タスク `BoatEvPaperTrade` は登録し直していない。新しい規則が初めて動くのは 2026-12-28 05:40 の autorun

## 検証

- 本番ツリー：ruff check・format --check exit 0（492 files）、pytest **1,928 passed / 1 skipped**（`logs/deploy-gate-2.txt`。1 回目は実サンプルのテストが 1 failed：`logs/deploy-gate.txt`）
- 受入テスト（`protect:`）：`test_closesched.py`・`test_today_close_change.py`・`test_snapshot_close_change.py` は `24c8ac3` から、`test_autorun_close_change.py` は `59618ff`（plan revision 4 の書き直し）から無変更
- 変更の無いレースが同じこと：リプレイ（`tools/replay_check.py --isolate`）で 12/24〜12/26 の記録済み 466 レース中、締切が番組表と同じ 423 件の bets_log の行・odds_t5・標準出力・要求の数が旧コードとバイト単位で一致（`logs/replay-compare-2.txt`）。受入テストの 4 つの世界（ページなし・表＝番組表・番組表より早い時刻だけ・例外）と再起動、評価役の乱数 120 場面
- 締切が変わったレース 43 件：まだ早い 21、close_time が変更後 7、同じ 13、取得前の警告 1 行だけ 2（判定は同じ）
- 実ページの砂場（`tools/sim_delay_day.py`。偽の子の取得は開始 + 15 秒＝本番の実測の中央値 14 秒）：旧コードは本番の実績と一致（12/25 記録 170・展示前のまま 10、12/26 130・26）。新コード：旧コードが記録したレースを落とさず、12/26 は 140（＋10）・中止 11・展示前のまま 5、子 262 → 197 本。12/25 は 170 のまま、締切済み 7、子 221 → 207 本（`logs/sim-old-2.*`・`sim-final-3.*`）。全体評価の 12/24：166 → 168
- 保存ページ 2,164 枚（12/24〜12/27）の締切の表で読めない 0
- 確かめられなかったこと：実際の遅延の日に新コードの autorun が動くこと（次の遅延日のログで確かめる）。砂場のページは旧コードの取得時刻のものだけで、再試行の時刻に実際に出ていたページは分からない。本物の子プロセス（`subprocess_runner`）での通しは回していない（通しのテストは同じプロセスで本物の `run_race`・`run_snapshot` を呼ぶ形）

## 発見

- **締切の変更は毎日起きている**：12/24〜12/27 の 4 日とも 2〜6 場で 1〜10 分の締切の変更があり、記録済みのうち 40 件は判定時に既に締切が変わっていた（今までの判定は実締切の 7.7〜16.8 分前）。新コードでは、遅れが 2 分以上のレースは番組表の 7 分前で「まだ早い」になり、変更後の締切の 7 分前に判定する（要判断 5 に関係）
- 残した妥協：一度結末の付いたレースは戻さない（要判断 4）。小さな遅れの T-10 の ok が `no_slot` に置き換わる（要判断 3）。再起動の前に古い締切で取った T-10 の行は、新しい窓が過ぎていると置き換えられずに残る（`plan_snapshots` は起動時に窓の過ぎたラベルを予定に入れない。plan 2.5 の文との差。全体評価の確認できなかったこと）。中止レースで初回の終了 4 の分だけ試行が 1 回多い例がある（砂場 12/25 の 3 件、子の合計は減る）。`--plan` は 3 時間を超える変更でも「から変更」と出し、追わないことは出さない
- 既存の問題（範囲外、手を付けていない）：締切の変更が無いレースでも、オッズの取得時刻が締切以後で締切時オッズの表示でなければ記録しうる（`today.py`、e7325df と同じ。数秒の窓）。`tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が並行の pytest の時に 1 回だけ落ちた
- 開発中の見落とし：worktree には `config.yaml` が無く、7-Zip を使う実サンプルのテストが skip されていたため、`tests/test_today_real.py` の食い違いを反映の検証で初めて見つけた。次からは worktree にも `config.yaml` を写すか、実サンプルのテストを本番ツリーで先に回す（CLAUDE.md・ループの手順に足す候補）
- 未追跡の `.claude/loop/s28-odds-decay-shadow/`（今日のうちに作られた次の brief と見られる）には触れていない
- Vault：`vault-notes.md` に ADR 0054〜0056 と Gotcha 3 件・session を下書き（このPCに Vault の `projects/` が無いため。転記は利用者）
- 周回と指摘の行き先：plan 4 周（B3 M2）、W1 2（M1）、W2 2（M3）、W3 2（B1 M1）、全体 2（M3）、実サンプルの修正 1。指摘はすべて修正（BLOCKER・MAJOR の退け 0）
- モデル別の呼び出し（続きの SendMessage を含む）：fable 10（plan 評価 4・W2 評価 2・W3 評価 2・全体評価 2）、opus 9（W0 2・W1 評価 2・W2 実装 2・W3 実装 3）、sonnet 5（W1 実装 2・W4 2・実サンプルの修正の評価 1）。昇格なし
- `/usage` でキャッシュの割合と出力量を確認
