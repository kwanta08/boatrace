# s28 context（評価役・実装役が最初に読むもの）

## 前提（リポジトリからは読めない事情）
- このPC（C:/Users/81901/boatrace）は実行PC。ペーパートレード（ゲート 2）が 2026-12-24 から `boatev autorun`（タスク BoatEvPaperTrade、毎朝 05:40、最終レース 22:50 ごろまで）で動いている。autorun の子は `python -m boatev …` で本番ツリーのコードを読むので、開発は worktree `C:/Users/81901/boatev-s28-wt`（ブランチ s28-decay-shadow-wip）で行う。本番ツリー（C:/Users/81901/boatrace）のファイルを変えない
- 本判定（ゲート 2、月 1 万円上限）は凍結。判定・閾値・モデル・config・bets_log・週次（weekly）・s26 のシャドー記録（shadow.py）の挙動には触れない
- 開発・テストからページにアクセスしない（HTTP はモック）。このタスクは HTTP を一切足さない
- 設計仕様書（2026-12-24「オッズ減衰モデル設計」）はリポジトリに無い。brief の要約と plan.md が正
- 実データ（12/24〜26 の bets_log・odds_t5・probs・snapshots・processed odds_win/races/results/payouts）は `tests/fixtures/real/decay/data/`（git 外、worktree にある）。無い環境では実データのテストを skip する
- サブエージェントは `.claude/` の下にファイルを書けない（拒否される）。報告・評価の全文は返事に書く。本体が写す

## 読む順
1. `.claude/loop/s28-odds-decay-shadow/brief.md`（依頼）
2. `.claude/loop/s28-odds-decay-shadow/state.md` の「目標」「不変条件」
3. `CLAUDE.md`（リポジトリの決まり）
4. `.claude/loop/s28-odds-decay-shadow/plan.md`・`api.md`

## コード（worktree、542af99）
- `boatev/shadow.py`：表の形 105–175、`read_day` 234–251、`shadow_lock` 213–228（作りの手本）、`ev_of` 370–377、`role_boats` 384–390、`final_rows` 460–521（今の判定の probs の条件 485–491）、`day_report` 635–696
- `boatev/betslog.py`：`read_day`・`_replace_atomic`・`TABLE_BETS_LOG`・`TABLE_ODDS_T5`・`TS_TYPE`、`RaceOutcome`・`race_outcomes` 631–680、`settle_rows` 718–（払戻の出し方の手本）
- `boatev/backtest.py`：`_REFUND_STATUSES` 132、`is_win_tokubarai` 359、`resolve_win_payout_yen` 388、`WIN_TOKUBARAI_PER100`
- `boatev/betting.py`：`_select_from_valid_runners` 397–418（本判定の候補の規則）、`BettingRules`
- `boatev/today.py`：`_read_final_odds` 1783–1802、`_read_outcomes` 1805–1813（同じ読み方をする。today.py は変えない）
- `boatev/parse.py`：`read_processed` 369–
- `boatev/autorun.py`：定数 59–106、`child_args` 165–206、`weekly_stop_path` 225、`run_child` 401–430、`snap_final`・`snap_report` 1036–1061、`status`・`weekly`・`summary` 1064–1106、`run_day` 1109–1154
- `boatev/cli.py`：weekly の引数と実行 510–546、サブコマンドの登録 550–577、`main` 807–
- テスト：`tests/test_autorun.py` の偽の時計・runner・World、`tests/test_weekly.py`（一日の最後の段のテストの手本）、`tests/today_helpers.py`（make_cfg・合成の行）、`tests/test_shadow.py`

## 検証コマンド（worktree の中で）
```
cd C:/Users/81901/boatev-s28-wt
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff check .
C:/Users/81901/boatrace/.venv/Scripts/python -m ruff format --check .
PYTHONIOENCODING=utf-8 PYTHONPATH=C:/Users/81901/boatev-s28-wt C:/Users/81901/boatrace/.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s28-<自分の名前>
```
ベースライン：1,893 passed / 36 skipped（skip は config.yaml が無いもの）。
