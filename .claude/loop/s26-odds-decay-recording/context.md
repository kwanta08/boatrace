# s26 context（評価役・実装役が最初に読むもの）

## 前提（リポジトリからは読めない事情）
- このPC（C:/Users/81901/boatrace）は実行PC。ペーパートレード（ゲート 2）が 2026-12-24 から `boatev autorun`（タスク BoatEvPaperTrade、毎朝 05:40、最終レース 22:50 ごろまで）で動いている。autorun の子は `python -m boatev …` で本番ツリーのコードを読むので、開発は worktree `C:/Users/81901/boatev-s26-wt`（ブランチ s26-odds-decay-wip）で行い、本番ツリーへの反映はその日の autorun の `まとめ:` の行の後
- 本判定（ゲート 2）は凍結。判定・閾値・モデル・config・月 1 万円上限・週次の並行記録（weekly）には触れない。減衰モデルの推定・判定への組み込みは範囲外
- 開発・テストからオッズ・直前情報ページにアクセスしない（HTTP はモック）。本番の autorun だけがページを取る。3 秒に 1 件以上・直列
- 12/24 の autorun の実測：`--race` の子 174 本、所要の中央値 17.7 秒（15.3〜26.4）。12/24 は 168 R、12/25 は 180 R
- s26-0 スキーマ監査（12/24）の結論は brief.md の「背景」

## 読む順
1. `.claude/loop/s26-odds-decay-recording/brief.md`（依頼）
2. `.claude/loop/s26-odds-decay-recording/state.md` の「目標」「不変条件」
3. `CLAUDE.md`（リポジトリの決まり）
4. `.claude/loop/s26-odds-decay-recording/plan.md`

## コード（worktree の行番号、aeb72c0）
- `boatev/today.py`：`run_race` 1142–1284、`_race_locked` 1300–1404（ロックの両端の待ち・取得・保存・パース）、`_decide_and_record` 1407–1561（p・q・p\*・decide_bet・bets_log と odds_t5 の書き込み 1470–1530、表示 1532–）、`_race_log_row` 1001–1072、`_skip_candidate` 1075–1101、`run_settle` 1641–1766、`_read_final_odds` 1578–1597
- `boatev/betslog.py`：表の列 97–159、検査 255–352、`_replace_atomic` 364–381、`write_day` 384–406、`log_lock` 409–430、`settle_rows` 718–791
- `boatev/autorun.py`：定数 39–106、`child_args` 123–155、`_Day.run_child` 296–325、`load_races` 401–429、`run_races` 435–491、`_attempt` 493–528、`status`・`weekly`・`summary` 532–573、`run_day` 576–616、`run_autorun` 737–776
- `boatev/cli.py`：today の引数 320–357、`_run_today` 391–440、`_run_autorun` 454–
- `boatev/fetch.py`：`fetch_lock` 71–、`Fetcher.get_page` 184–192（RateLimiter）
- `boatev/parse_pages.py`：`OddsPage` 216–223
- `boatev/betting.py`：EV の計算 385–392（Decimal）
- テスト：`tests/test_autorun.py` の偽の時計・runner・World 34–195、`tests/today_helpers.py`（合成ページ・偽の session・make_cfg・log_row）
- spec：`docs/spec.md` 219–262（システム構成・当日の運用フロー）、265–287（週次の手入力と一日の最後の段）
- ROADMAP：`.claude/loop/ROADMAP.md` 600–663（s24・s25 節：autorun の規則、週次の段の時刻と決定）
