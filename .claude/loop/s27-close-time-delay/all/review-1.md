VERDICT: REVISE
BLOCKER: 0 / MAJOR: 3 / 既存: 1

（全体評価 R1、code-reviewer fable/medium。評価役は .md を書けなかったので、返事の全文を本体が写した。差分 e7325df..800576d、13 ファイル）

自分で回したもの：
- 検証ゲート：800576d で ruff 2 本 緑、pytest 1,890 passed / 36 skipped
- 保護と範囲：protect の 4 ファイルは指定コミットから差分なし。既存テスト・設定・変更禁止の 6 ファイルも差分なし
- 12/24 の砂場（本体は 12/25・12/26 だけ）：旧コード 記録 166・展示前のまま 2、新コード 記録 168・異常 0。旧コードが記録したレースを落とさない
- 実ページでの打ち切り規則：12/24〜12/26 の直前情報 621 枚で、開催されたレースが実締切より前に closed になる例 0、開催のある場に順延・中止のタブが付く例 0
- 子と autorun の通し：本物の today.run_race・snapshot.run_snapshot を autorun の子として合成ページで回した（4 場面）。終了 4 → 変更後の締切 7 分前に再試行 → 変更後の close_time で記録、T-10・T-2 の取り直しまで仕様どおり

## 受入基準の対応
| 受入基準 | 実装箇所（800576d） | テスト | 判定 |
|---|---|---|---|
| C1 | closesched.py:87-131 | test_closesched.py（実ページ skip なし）・_unit.py | 満たす |
| C2 | closesched.py:139-162 | test_closesched.py | 満たす |
| C3 | closesched.py:169-187。today.py:1361,1382、snapshot.py:83,96、autorun.py:701,1272 | test_closesched.py | 満たす |
| C4 | today.py:1241-1260,1488-1517,1541-1553 | test_today_close_change.py・_extra.py | 満たす |
| C5 | 同上 | test_unchanged_worlds_same_as_before、既存テスト、リプレイ 423 件一致 | 満たす |
| C6 | today.py:1502-1503 → finally 1580-1583 | test_too_early_keeps_page_interval_around_lock | 満たす |
| C7 | snapshot.py:317-332,415-423、shadow.py:340-348 | test_snapshot_close_change.py・_extra.py:120,144 | 満たす |
| C8 | autorun.py:608-668,717-748,811-847 | test_autorun_close_change.py:157-278 | 実装は満たす。子と autorun を通すテストが無い（指摘 3） |
| C9 | autorun.py:680-715,749-790,646-668 | 同 :287-407 | 満たす（spec の文が食い違う。指摘 2） |
| C10 | _decide が空、_read_schedule:673-678 | test_unchanged_worlds_*、test_on_off_same_main_with_close_changes | 満たす |
| C11 | autorun.py:961-972,997-1034 | 同 :541-660 | 満たす |
| C12 | autorun.py:1252-1283 | 同 :663-705 | 満たす |
| C13 | docs/spec.md:259,266,273、ROADMAP.md:39,693-715 | 差分 | 満たさない（指摘 1・2） |
| C14 | 本体のツールとログ | 12/24 の砂場と実ページの照合を追加 | 満たす（限界は下） |

## 指摘
### [MAJOR] 1. ROADMAP の s27 節が revision 2 のままで、最終の規則と食い違う
- 場所：.claude/loop/ROADMAP.md:693,699,708,713（800576d は spec だけを直した）
- 693「plan.md（revision 2）」→ revision 4。699「（どの終了コードでも）」→ 終了 2 では読まない（autorun.py:629-631）。699「初回・再試行の時刻を組み直す」→ 未試行の初回は番組表の 7 分前のまま（744-748）。699・708「表の時刻がページの取得時刻以前 → closed」→「番組表と違い、かつ」が抜け（closesched.py:185）。713「多くは次の取得の時点で変更後の締切も過ぎている」→ 砂場と合わない：sim-final-3 の開催されたのに記録できない 4 件のうち 3 件は打ち切り後の同じ場の次のページで締切がまだ先（大村 1R：16:13 打ち切り、16:19 のページで 16:28。4R：17:33、17:39 で 17:51。10R：20:04、実締切 20:16）
- 選択肢：spec 266 行の文に合わせて 4 行を直す。713 は砂場の件数と型（締切 3 分前で打ち切った後にさらに遅れた）に書き換え、要判断への記載と揃える

### [MAJOR] 2. spec は「12 回に達した」を連続失敗に数えないと書くが、実装は数える
- 場所：docs/spec.md:266 と autorun.py:663-668（r.outcome = r.last）、596-603（FAILED・NOT_EXHIBITED で bad += 1）
- plan C9 は数に入れないのを ①〜③ に限っている。示し方：scripts/probe_bad.py（4 レース展示前のまま → 1 レースが終了 4×11 → 3 で 12 回 → 打ち切り、残り 2 レース未実施）
- 選択肢：(a) spec から 12 回を外し「最後の試行が展示前・失敗なら数に入る」と書く（plan どおり、コード無変更）(b) 実装を spec に合わせる（テストを足す）

### [MAJOR] 3. 子の終了 4 と autorun の再試行を通すテストが無い
- 場所：tests/test_autorun_close_change.py:81-102（偽の runner は台本の終了コード）。test_today_close_change.py は子だけ。rg "run_race|run_snapshot" tests/test_autorun*.py は 0 件
- 同じ種類 2 経路：--race の終了 4 → 保存ページ → _refresh → 再試行。--snapshot の close_changed・古い締切の行 → _snap_replan の取り直し → record_snapshot の置き換え
- 示し方：C:/Users/81901/AppData/Local/Temp/s27-all-review/scripts/e2e.py（今のコードで通る。delay：3R 11:37 終了 4 → 11:57 close_time 12:04 で記録、4R 12:05 終了 4 → 12:25 記録、T-10・T-2 は 12:04・12:32 の行に置き換え。delay1：1 分の遅れは初回で記録、T-10 の ok は no_slot に置き換え）
- 選択肢：today_helpers.build_race_base と test_closesched.page を使い、runner が本物の run_race・run_snapshot を呼ぶテストを 1〜2 本足す

## 既存
- today.py:1541 — 締切の変更が無いレースは、オッズの取得時刻が番組表の締切以後でも、締切時オッズの表示でなければ記録する（e7325df と同じ動き）

## 確認できなかったこと
- 遅れが自分のページの後で縮む型：宮島 12/26 7R は 12:48〜12:53 の直前情報で 13:17、実締切 13:06（13:14 のスナップショットのページ）。新コードは 13:10 に再試行するので締切の後。旧コードも記録できていないので後退ではないが、展示が載っていて旧コードなら記録できた回に同じ縮みが起きれば新コードだけが落とす。3 日分では 0 件
- 砂場の限界：偽の子が見るページは本番の旧コードが取った時刻のものだけ。記録できない 4 件（宮島 7R、大村 1R・4R・10R）が本番で本当に落ちるかは分からない
- 再起動時の古い行：plan_snapshots（autorun.py:331）は起動時に窓の過ぎたラベルを予定に入れない。再起動の前に古い締切で取った T-10 の行は、新しい窓が過ぎていると置き換えられずに残る（plan 2.5 の文と合わない。読んだだけ）
- close_changed の件数：12/26 のスナップショットのページ 310 枚を当てると約 20 枚（scripts/snapreal.py。新コードでは取る時刻が変わるので目安）
- 中止レースの試行回数：砂場で 12/25 の 3 件（202612251510・202612252406・202612252407）が 6 回で旧の 5 回より 1 回多い（初回の終了 4 の分。子の合計は減っている）
- 見ていないもの：反映の手順、当日 12/27 のファイル
