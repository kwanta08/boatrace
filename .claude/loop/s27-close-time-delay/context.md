# s27 の前提と読む場所

## 前提（リポジトリからは読めない事情）
- このPC（C:/Users/81901）は実行PC。ペーパートレードの autorun（タスク `BoatEvPaperTrade`、毎朝 05:40）が本番ツリー C:/Users/81901/boatrace で動いている。12/27 の autorun は稼働中。コードの変更は worktree C:/Users/81901/boatev-s27-wt（ブランチ s27-close-delay-wip）だけ。反映は 12/27 の `まとめ:` の後
- 利用者の指示：ゲート 1 の再実行禁止、`reports/gate1_judgment.json`・閾値・モデル・config を変えない、本判定（月 1 万円上限）の判定条件・記録形式を変えない、ページ 3 秒に 1 件・並列なし、投票・実購入なし
- s26 までの経緯は `.claude/loop/ROADMAP.md` の s24〜s26 節（autorun の時刻の規則、週次、スナップショット）

## 仕様（docs/spec.md、worktree）
- 259 行：`today --race` の手順（展示前は終了 3）
- 266 行：autorun の時刻の規則（初回 締切 7 分前、展示前は 1 分おきに締切 3 分前まで）
- 273 行：スナップショット（T-10・T-2、窓、no_slot）
- 235〜236 行：コマンド表

## コード（worktree、行は e7325df）
- `boatev/autorun.py`：`_Race`（252〜267）、`plan_snapshots`（287〜304）、`load_races`（475〜503）、`run_races`（509〜569）、`_attempt`（571〜606）、スナップショット（624〜745）、`summary`（798〜816）、`run_plan`（934〜974）
- `boatev/today.py`：`run_race` の締切の検査（1225〜1237）、`_not_exhibited`（1288〜1298）、`_race_locked`（1301〜1408。取得・保存・decode・`parse_beforeinfo_page`・展示前・finally の間隔）、`_decide_and_record` の close_time（1411〜、1505〜1510、1563〜1564）、終了コード（68〜72）
- `boatev/snapshot.py`：`_read_close`（60〜66）、`_run`（268〜312）、`_fetch_locked`（315〜395）
- `boatev/shadow.py`：欠測の理由（78〜92）、`probs_rows` の close_time（430）、`check_order`・`day_report` の締切（570〜690）
- `boatev/weekly.py`：bets_log の close_time を写す（88）、表示の 15 分（1409〜1415）
- テストの足場：`tests/test_autorun.py`（偽の runner と時計の World）、`tests/test_autorun_snapshot_plan.py`、`tests/today_helpers.py`（合成ページ `beforeinfo_page`・`blank_beforeinfo_page`・`odds_page`、`PageSession`、`FakeClock`）、`tests/fixtures/pages/beforeinfo.html`（16 行に締切予定時刻の表。jcd=04・hd=20260115 の 1R・2R）

## ページの実物（git 外。読むだけ）
- worktree の `tests/fixtures/real/pages/close_schedule/`：beforeinfo/20261226/{24_12_204113（大村 12R、12R 20:54・注記）, 17_06_121914・17_06_122229（宮島 6R、12:36）, 24_01_151015（大村 1R、16:16）, 10_01_084015（三国、変更前）, 10_02_090614（三国、タブ「順延」）, 10_12_142212（三国、中止の時刻）, 03_01_105213（変更なし）}、beforeinfo/20261226/{10_04_095812・10_05_102614（三国、中止の途中：番組表より早い未来の時刻）}、beforeinfo/20261225/{24_06_174413（大村 6R 遅れ）, 24_08_183913（18:39、6R〜9R が過去の中止の時刻・10R〜12R が番組表より早い未来の時刻）, 24_09_190913（19:09、12R 19:11 は未来）, 24_12_204114（大村、中止の時刻・注記なし）}、odds/20261226/{17_06_T10_121631（T-10、6R 12:26 のまま）, 03_01_105214（変更なし）}
- 番組表の締切（processed の races）：12/26 大村 15:17,15:41,16:26,16:52,17:19,17:46,18:13,18:43,19:14,19:47,20:16,20:45／宮島 10:14,10:38,11:06,11:32,12:01,12:26,12:55,13:24,13:58,14:22,14:49,15:25／三国 08:47,09:13,09:39,10:05,10:33,11:03,11:35,12:06,12:39,13:13,13:49,14:27／場 03 10:59,11:25,11:51,12:17,12:43,13:09,13:35,14:02,14:30,14:59,15:29,16:00。12/25 大村 15:17,15:53,16:26,16:55,17:22,17:51,18:18,18:46,19:16,19:48,20:16,20:45
- 12/26 の autorun のログ：本番ツリーの `data/today/autorun/20261226.log`（大村 1〜12R・宮島 6R・7R が「締切 3 分前まで展示前のまま（4 回試行）」）
- 開催の有無（processed の results）：12/25 大村は 1〜4R だけ開催（5〜12R 中止）。12/26 大村・宮島は 12R すべて開催、三国は 0
