---
task: s26-odds-decay-recording
revision: 2
status: draft（R1 の MAJOR 4 件を反映：STOP の拾い方、例外の囲い、表示の比較、W2 を high）
---

# s26 plan — オッズ減衰のシャドー記録（記録の拡張だけ）

brief: `.claude/loop/s26-odds-decay-recording/brief.md`。目標と不変条件は `state.md` の冒頭（ここでは繰り返さない。破る差分は BLOCKER）。

## 1. 受入基準（brief の実装範囲・不変条件・検証ゲートから）

| # | 基準 | 確かめ方 |
|---|---|---|
| C1 | `today --race` が記録するたびに、そのレースの出走艇の全艇について p_model・q_market・p_final・ev・T-5 オッズとその状態（数値・0.0 除外・欠場）と、モデル版数（model_sha256・T・α・β・FEATURES_VERSION）を判定時点で記録する。候補なし・全艇 0.0 の見送りも含む | 単体（合成ページで run_race） |
| C2 | C1 の記録で、買い艇・候補艇の p_model・q_market・p_final・オッズ・ev・decided_at は bets_log の行と完全一致。数値のある艇のオッズは odds_t5 と一致 | 単体 |
| C3 | 候補見送りの艇を含む全艇の確定オッズを、翌朝の精算（確定オッズのある `--settle`）で別ファイルに結合して保存する | 単体（合成の odds_win final） |
| C4 | T-10・T-2 のオッズを autorun が取って記録する（判定に使わない）。取れなかった回は理由つきの欠測として記録する | 単体（偽の runner・偽のページ） |
| C5 | 取得時刻が締切前、T-10 < T-5 < T-2 < 締切。子は違反する取得をしない／ok として記録しない。検査する関数がある | 単体・性質 |
| C6 | T-10・T-2 を足しても、autorun の本判定の子（引数・開始時刻・終了コード）、status・weekly の開始時刻、異常の行、終了コード、ログの最後の行（`まとめ:`。STOP の日は `STOP で止めた`）は足す前と同じ | 性質（同じ台本で on/off を比べる。STOP・打ち切り・遅い起動・本判定のタイムアウトの場面と乱数の台本を含む） |
| C7 | 拡張記録の失敗（書けない・例外・ロック・子の失敗・タイムアウト・runner の例外・壊れた shadow の表・予定の組み立ての例外）を注入しても、bets_log・odds_t5・精算の結果・終了コード・表示（`[記録拡張]` の 1 行を除く）は変わらず、autorun は本判定を続ける | 失敗注入 |
| C8 | 既存記録のリプレイで、拡張前後の bets_log の判定の列と `--race` の標準出力が完全一致 | 合成のリプレイ（テスト）＋本番の 12/24・12/25 を旧コードと新コードで再生し、行と標準出力を比べる（本体のツール） |
| C9 | ページ取得は直列・ロックの両端で 3 秒以上。スナップショットの子も同じ | 単体（偽の時計） |
| C10 | 既存の `data/today/` の記録・gate1_judgment.json・models・config.yaml を変えない（sha256・差分） | 差分・反映前後の確認 |

## 2. 設計

### 2.1 置き場（追加だけ。既存の `data/today/` の表は変えない）

`data/today/shadow/`（新設。バックアップの対象に spec で足す）：

| ファイル | 1 行 | キー | 書く人・時 | 書き方 |
|---|---|---|---|---|
| `probs/<YYYYMMDD>.parquet` | レース × 艇（出走表の艇） | (race_id, boat) | `today --race`（bets_log を書いた直後） | そのレースの行を置き換え（bets_log の upsert と同じ。`--race` の手での再実行に追従） |
| `snapshots/<YYYYMMDD>.parquet` | レース × ラベル（T-10/T-2）× 艇 1〜6 | (race_id, label, boat) | `today --snapshot`（子）と autorun（欠測だけ） | (race_id, label) ごとに：行が無ければ書く、既存が欠測で新しいのが ok なら置き換える、それ以外は書かない（ok は上書きしない＝追加だけ） |
| `final/<YYYYMMDD>.parquet` | レース × 艇 1〜6（その日の bets_log の全レース） | (race_id, boat) | `today --settle`（確定オッズが 1 件以上あるとき、bets_log を書いた直後） | 日のファイルを作り直す（派生。何度でも同じ） |
| `pages/<YYYYMMDD>/<jcd>_<rno 2 桁>_<T10\|T2>_<HHMMSS>.html` | スナップショットの生 HTML | — | `today --snapshot` | `pages.save_atomic` |
| `STOP` | — | — | 利用者 | あるとスナップショットの子を起動しない（全艇の記録・確定オッズの結合は止めない） |

ロックは `data/today/.locks/shadow.lock`（`betslog.log_lock` と同じ作り。取れなければ例外＝呼ぶ側では失敗扱い）。書き込みは一時ファイル → fsync → `os.replace`（`betslog._replace_atomic` を呼ぶ。betslog は変えない）。pickle なし。

### 2.2 表の列（`boatev/shadow.py` の `SCHEMAS`）

- probs：race_id, date, jcd, rno, close_time, boat, decided_at（bets_log の行と同じ値）, odds_at（T-5 のオッズページの取得時刻＝odds_t5 の fetched_at）, odds_state（`priced` / `zero_votes`＝0.0 除外 / `absent`＝欠場 / `unlisted`＝ページに無い）, odds_t5（priced だけ）, p_model, q_market（priced だけ）, p_final, ev（priced だけ。`betting` と同じ `Decimal(str(p)) * Decimal(str(odds))` を float に）, decision, skip_reason, role（`bet` / `candidate` / null）, model_sha256, temperature, alpha, beta, features_version, odds_page（保存した T-5 のオッズページのファイル名）。NaN は null
- snapshots：race_id, date, jcd, rno, close_time, label, boat, target_at（締切 − 10 分 / − 2 分）, fetched_at（欠測は null）, status（`ok` / `missing`）, reason（ok は null）, odds_state（ok だけ）, odds（priced だけ）, page_file, recorded_at, source（`snapshot` / `autorun`）
- final：race_id, date, boat, decision, skip_reason, role, odds_t5（odds_t5 の表から）, p_final（probs から。無い日は bets_log の買い・候補艇だけ）, p_source（`probs` / `bets_log` / null）, final_odds（processed odds_win の final）, final_state（`priced` / `none`＝0.0・欠場・未取得）, joined_at

欠測の理由（`REASON_*`）：`after_close`（締切後なので取らない）・`after_t5`（T-10 なのに T-5 が既にある）・`before_t5`（T-2 の取得が T-5 以前）・`closed`（締切時オッズ）・`busy`（page ロック）・`http_error`・`http_status`・`bad_page`・`parse_error`・`save_error`・`no_race`・`no_close_time`・`no_slot`（本判定の空きが窓の中に無かった）・`timeout`・`child_error`（子が終了 0 以外で行を書かずに終わった）。

### 2.3 `today --race` への差し込み（W1。today.py の変更はこの 2 か所だけ）

- `_decide_and_record`：bets_log・odds_t5 を書くロックのブロックが成功した**後**（`progress["recorded"] = True` の後、表の表示の前）に、全艇の行を `shadow.probs_rows(...)` で作り `shadow.write_probs(...)` で書く。`except Exception` で受けて `[記録拡張] 全艇の記録を書けなかった（本判定は記録済み）: …` の 1 行を出すだけ。終了コード・表・判定・予算の表示は変えない。成功時は何も出さない。判定の計算（p・q・p\*・decide_bet・apply_bet・候補）には触らない。保存した T-5 のオッズページのファイル名は `_race_locked` から渡す（引数を足すだけ）
- `run_settle`：bets_log の精算のロックのブロックが成功した後、確定オッズ（`final_odds`）が 1 件以上なら `shadow.final_rows(...)` → `shadow.write_final(...)`。同じく `except Exception` → `[記録拡張] …` の 1 行。確定オッズが 0 件（朝の 1 回目の `--settle`）は何もしない。終了コードは変えない

`betslog.py`・`betting.py`・`backtest.py`・`config.py`・`weekly.py` は変えない。

### 2.4 スナップショットの子 `boatev today --snapshot JCD R LABEL`（W2、`boatev/snapshot.py`）

LABEL は `T-10` か `T-2`。日付は常に当日。終了コード：0 行を書いた（ok・欠測）か ok が既にある / 1 書けなかった / 2 引数・role / 130 中断。

1. 引数の検査（JCD・R は `--race` と同じ、LABEL）→ role が exec でなければ取得前に 2
2. 当日の races から締切（無い → 欠測 `no_race` / `no_close_time`）。(race, label) に ok の行が既にあれば取らずに 0
3. 取得前の検査：now ≥ 締切 → `after_close`、T-10 で odds_t5 にそのレースの行がある → `after_t5`（どちらも要求を出さない）
4. page ロック（取れない → `busy`）の中で、`_race_locked` と同じく取得直後に間隔を待ち、オッズページだけを `Fetcher.get_page` で 1 回取る → 検査（HTTP・title）→ `shadow/pages/` に保存 → `parse_odds_page(accept_zero_votes=True, accept_all_zero_votes=True)`（final → `closed`）。最後の応答から間隔を待ってからロックを放す（Ctrl-C のときは待たない）
5. 取得の後の検査：fetched_at ≥ 締切 → `after_close`、T-10 で odds_t5 にそのレースの T-5 があり fetched_at ≥ T-5 → `after_t5`、T-2 で T-5 があり fetched_at ≤ T-5 → `before_t5`。違反したら ok として書かない（ページは保存したまま）
6. 艇 1〜6 の行（priced / zero_votes / absent / unlisted）を `shadow.record_snapshot` で書く

判定はしない。bets_log・odds_t5・probs は読むだけ。

### 2.5 autorun への組み込み（W3）

- 定数：`KIND_SNAPSHOT = "snapshot"`、`SNAPSHOT_LEAD`（T-10 = 10 分、T-2 = 2 分。shadow と同じ値）、`SNAPSHOT_WINDOW`（窓の長さ：T-10 = 120 秒、T-2 = 60 秒。窓 = [締切 − リード, 締切 − リード + 窓]）、`CHILD_TIMEOUT_SEC["snapshot"] = 35`、`SNAPSHOT_GUARD = 40 秒`（子の上限 + 5 秒）
- `child_args("snapshot", cfg, jcd=, rno=, label=)` → `today --snapshot <jcd> <rno> <label> --config …`
- `run_day(..., snapshots=True)`・`run_autorun(..., snapshots=True)`（既定で有効）。既存の `tests/test_autorun.py` の `World` は既定で `snapshots=False` を渡す（既存の期待値は 1 文字も変えず、本判定だけの基準として残す）
- **重なりの規則**（brief の「同時刻に複数レースのスナップショットが重なる場合」）：
  1. 本判定の試行が先。時刻の来た本判定があればスナップショットより先に動かす
  2. スナップショットは、次の本判定の試行（pending の `next_time` の最小、展示前・失敗の再試行を含む）まで `SNAPSHOT_GUARD` 以上あるときだけ始める。子は `CHILD_TIMEOUT_SEC["snapshot"]` で止められるので、本判定の開始は遅れない
  3. 窓の中にあるスナップショットが複数なら、窓の終わりが早い順（同じなら締切、race_id）に 1 本ずつ。並行しない（子は 1 本ずつ。間隔は子のロックの両端の待ちで守る）
  4. 各 (レース, ラベル) の試行は 1 回だけ（再試行しない）。窓の終わりまでに始められなければ autorun が欠測 `no_slot` を書く
  5. 子が終了 0 以外・タイムアウトなら、(レース, ラベル) の行が無いときだけ autorun が欠測（`timeout` / `child_error`）を書く。終了 0 なら子を信じて書かない
  6. 本判定の打ち切り（子の終了 2・5 レース連続の失敗）・`STOP` では、残りのスナップショットはしない（行も書かない。まとめで未実施と数える）。`data/today/shadow/STOP` があればスナップショットの子を起動しない（本判定はそのまま）
  7. スナップショットの失敗は `[異常]` にしない（終了コード・異常の行数を変えない）。autorun が欠測を書けない（例外）ときだけ普通の行で残す
  8. **STOP の拾い方は今と同じ場所だけ**（R1 指摘 1）：`day.stopped` を立てるのは今と同じく本判定の待ち（`wait_until`）と本判定・朝の段の子の後だけ。スナップショットの子は `check_stop=False`。スナップショットのための待ち（窓の始まりまで）は `day.stopped` を変えない別の待ち（`STOP_POLL_SEC` ごとに STOP の有無を見るだけ。あれば待ちをやめて本判定の `wait_until` に戻り、そこで今と同じく止まる）。一日の最後の残りのスナップショットの段は、STOP があれば残りをやめるだけ（`day.stopped` を立てない。まとめ・終了コード・最後の行は off と同じ）
  9. **例外の囲い**（R1 指摘 2）：スナップショットに関わる処理（予定の組み立て・次の窓の計算・`shadow/STOP` の確認・子の実行・欠測の読み書き・jsonl・最後のまとめの 1 行）はすべて `except Exception` で囲う。囲いで例外を受けたら、その日の残りのスナップショットをやめ（普通の行に例外の要約を残す。`[異常]` にしない）、本判定は off と同じ流れで続ける。スナップショットの処理は pending の本判定の状態（`next_time`・`attempts`・`errors`・`last`・`outcome`・`bad`）を読むだけで書かない
- **一日の流れ**：本判定の pending が空になったら、今と同じく `today --status` → 週次（時刻は今と同じ）→ 残りのスナップショット（最後のいくつかのレースの T-2）→ スナップショットのまとめの 1 行（`shadow.day_report` から：全艇の記録 n/m レース、T-10・T-2 の取得・欠測、順序の違反、読めなければその旨）→ `まとめ:`（最後の行のまま）
- 起動時に窓が過ぎていたスナップショット（起動前に締切・記録済みのレースを含む）は予定に入れない（行は書かない、まとめで未実施）。締切の無いレースは対象外
- jsonl：子は既存の `run_child` の行（kind `snapshot`、race_id）。autorun が取らなかった・欠測を書いたものは `{"kind": "snapshot_skip", "race_id", "label", "reason"}`

### 2.6 検査（W1、`shadow.check_order` と `shadow.day_report`）

- `check_order(snap_rows, t5_rows, closes)`：レースごとに ok の T-10 < T-5（odds_t5 の fetched_at）< ok の T-2 < 締切、すべての取得時刻 < 締切。違反を文字列のリストで返す
- `day_report(data_dir, date)`：bets_log のレース数・probs のあるレース数・ラベルごとの ok / 欠測（理由別）・順序の違反の数

### 2.7 試算（参考、`tools/sim_coverage.py`）

12/24（168 R）・12/25（180 R）の締切で、本判定 18 秒・スナップショット 10 秒・ガード 40 秒なら T-10・T-2 とも全件、本判定の遅れ 0（展示前の再試行は入れていない）。

## 3. work-items

| W | 内容 | 触るファイル | risk | 担当 |
|---|---|---|---|---|
| W0 | 受入テスト（赤）。C1〜C9 を表す。API は 2.1〜2.6 の名前 | `tests/test_shadow.py`（新規）・`tests/test_snapshot.py`（新規）・`tests/test_autorun.py`（末尾に追加、`World` に `snapshots` 引数）・`tests/test_cli.py`（追加） | mid | implementer opus/medium |
| W1 | `boatev/shadow.py`（表・置き場・ロック・書き方の規則・probs_rows・final_rows・check_order・day_report）と today.py の 2 か所の差し込み | `boatev/shadow.py`・`boatev/today.py` | high | implementer opus/medium |
| W2 | `boatev/snapshot.py`（`run_snapshot`）と CLI `today --snapshot` | `boatev/snapshot.py`・`boatev/cli.py` | high（本番で公式サイトへ新しい要求を出し、本判定と共有の page ロックを持つ。R1 指摘 4） | implementer opus/medium |
| W3 | autorun の予定の組み方（2.5） | `boatev/autorun.py`（`cli.py` は `run_autorun` の呼び方が変わるときだけ） | high | implementer opus/medium |
| W4 | spec（データ仕様／システム構成の置き場・当日の運用フロー・コマンド表）と ROADMAP（s26 節・フェーズ表・ループ外） | `docs/spec.md`・`.claude/loop/ROADMAP.md` | low | implementer sonnet/medium（W0 と並行） |

本体：W1 の後に本番の記録のリプレイ（旧コード＝本番ツリー aeb72c0、新コード＝worktree）、W3 の後に本番の締切での砂場（偽の runner）、全体評価、22:50 以降に反映。

### W0 の受入テスト（主なもの）

- `test_shadow.py`：
  - 合成ページの run_race で、買い・候補つき見送り（100 円未満・日次損切り）・候補なし見送り・0.0 の艇あり・欠場あり・全艇 0.0 の各場面の probs の行（数・状態・値・版数・decided_at・odds_at・odds_page）と、買い艇・候補艇の値が bets_log の行と一致（C1・C2）
  - 失敗の注入（`shadow.write_probs` が例外・ロックが取れない）：終了 0、bets_log・odds_t5 の行（全列）が失敗なしの別の世界と一致、標準出力は `[記録拡張]` の 1 行を除いて全文が一致（C7）
  - 書いた後に渡した配列（p・q・p\*・odds）を変えない：probs を書いた世界と書かない世界で表の表示（p\*・EV の列）が同じ（上の全文の一致で兼ねる）
  - 合成のリプレイ：数レースを順に（買い → 日次損切りまで）shadow あり・shadow が毎回失敗の 2 つの世界で回し、bets_log・odds_t5 の行と標準出力（`[記録拡張]` の行を除く）が完全一致（C8）
  - 精算の結合：確定オッズのある `--settle --date` で final が全レース × 艇 1〜6、候補見送りの艇に final_odds。結合の書き込みが例外でも bets_log の精算の結果・終了コード・標準出力（`[記録拡張]` の行を除く）は同じ。確定オッズ 0 件では final を作らない（C3・C7）
  - 書き方の規則（ok は上書きしない、欠測を ok で置き換える、欠測は欠測を置き換えない）、`check_order` の検出（C5）、`day_report`
- `test_snapshot.py`：ok の経路（要求 1 回、ロック直後と最後の応答の後に間隔、艇 1〜6 の状態、ページの保存先）、各欠測の理由（`after_close`・`after_t5` は要求なし、`closed`・`http_error`・`http_status`・`bad_page`・`save_error`・`parse_error`・`busy`、`before_t5`）、要求を出した後の**すべての失敗の経路で最後の応答から間隔を待ってから page ロックを放す**（取得後の検査は page ロックの中）、Ctrl-C では待たずに 130、ok が既にあれば要求なしで 0、role が dev なら要求なしで 2、HTTP はモックだけ（C4・C5・C9）
- `test_autorun.py`（末尾に追加）：
  - T-10 が本判定の前、T-2 が後、窓の中で始まる、次の本判定の開始まで 40 秒以上、子は重ならない（C4・C5・C9）
  - on/off で本判定の子（cmd・開始時刻）・status と weekly の開始時刻・異常の行・終了コード・ログの最後の行が一致：決まった場面（密な締切、展示前の再試行、失敗、本判定のタイムアウト、子の終了 2 の打ち切り、5 連続の打ち切り、遅い起動、最後のレースの判定の後に STOP、レースの途中のスナップショットの子の最中に STOP、本判定の待ちの間に STOP）と、乱数の台本（種を固定、30 場面程度。スナップショットの子の終了 0/1/2/タイムアウト・所要 ≤ 35 秒）（C6）
  - スナップショットの子の失敗・タイムアウトで autorun が欠測を書く（行が無いときだけ）、`no_slot`、`shadow/STOP` で子を起動しない、打ち切り・STOP の後はしない、`まとめ:` が最後の行でその前にスナップショットの行（C4・C7）
  - 例外の注入：snapshots の表が壊れている、スナップショットの子の runner が例外、`shadow.record_snapshot`・`shadow.day_report` が例外、予定の組み立て（窓の計算）が例外、の各場面で本判定の子の並び・時刻・終了コード・`まとめ:` が off と同じ（C7）
  - タイムアウトで止めた本物の子（`subprocess_runner`、page ロックを取って眠る子）の後、すぐに page ロックが取れる（R1 の確認できなかったこと 1）
- `test_cli.py`：`today --snapshot 4 1 T-10` が `run_snapshot(cfg, "04", 1, "T-10")` を呼ぶ、LABEL の誤り・`--date` つきは 2、`autorun` はスナップショットを有効にして呼ぶ

受入テストは小さく保ち、W0 の報告に「今どれがなぜ落ちるか」を書く。赤を確かめたら state.md の `protect:` に書く。

## 4. 検証

- 各 W：変更した箇所のテスト → 本体が全体（ruff 2 本・pytest）を再実行
- 本番の記録のリプレイ（`tools/replay_check.py`。本番の `data/` は `tools/snap_prod.py` で `--race` の時刻を避けて一度写し、その写しから一時フォルダで再生）：12/24・12/25（その時点までの記録済み）の各レースを、保存した直前情報・T-5 のオッズページ（ファイル名の時刻 = odds_t5 の fetched_at）を返す偽の session と固定の時計で `today.run_race` に通す。bets_log の判定の列（decision〜beta、decided_at と精算の列を除く）が本番の行と一致することを、旧コード（本番ツリー）と新コード（worktree）の両方で確かめ、旧と新の再生の行（decided_at を除く全列）・odds_t5・レースごとの標準出力が完全一致すること、新コードでは probs が全レースで書かれ、買い艇・候補艇の値が一致することも見る。旧コードの 1 回目（09:20、`logs/replay-old-4.txt`）：172 行中 170 行が本番と一致、違う 2 行（12/24 徳山 7R・11R の p など。判定は同じ）は processed の races・entries が翌朝の精算の parse（12/25 05:40）で上書きされたため（入力の違い。旧と新の比較は同じ入力なので影響しない）
- 砂場：本番の 12/25 の races の締切で、偽の runner の autorun を on/off で回し、本判定の子の時刻が一致・スナップショットの取得数
- 反映：12/25 の autorun が `まとめ:` を書き、`Get-ScheduledTaskInfo` が 267009 でなくなってから、本番ツリーで squash merge → 検証ゲート → sha256 → `data/today/` の既存ファイルの sha256 が反映の前後で同じ → コミット・push。タスク `BoatEvPaperTrade` は登録し直さない（操作は同じ `autorun`）。新しい記録が初めて動くのは 12/26 05:40 の autorun（朝の `--settle --date 12/25` で final、各レースで probs・snapshots）

## 5. 戻し方

- スナップショットの子だけ止める：`data/today/shadow/STOP` を置く（実行中の autorun でも次のスナップショットから効く。本判定はそのまま）
- 全部戻す：本番ツリーで、その日の autorun の `まとめ:` の後に `git revert <s26 のコミット>`。`data/today/shadow/` は本判定・週次から読まれないので、残しても消しても本判定に影響しない（消すかは利用者）
- 表の形を後で変えるとき：shadow の 3 表は派生の記録ではない（T-10・T-2 は取り直せない）が、他の表から参照されないので、変換のツールで新しい形に移せる

## 6. 仮決め（取り消しやすい判断。report の「要判断」に並べる）

1. 置き場 `data/today/shadow/` と 3 つの表の形（縦持ち、艇 1〜6）
2. T-10 の窓 120 秒・T-2 の窓 60 秒・子の上限 35 秒・ガード 40 秒。取れなかった回は再試行しない
3. T-2 は本判定が記録されなかったレース（展示前のまま・失敗）でも取る（オッズの推移として使える）
4. 一日の最後の T-2 は status・週次の後に取る（週次の時刻を変えないため。`まとめ:` は最後のレースの締切の約 1 分前に遅れる）
5. 確定オッズの結合は `--settle` の中で作る（確定オッズのある回ごとに作り直す）。12/24・12/25 の probs は作らない（再計算しない。final は bets_log の買い・候補艇の p だけ）
6. 票数（brief の 5）は単勝オッズページに艇ごとの表示が無いので対象外（根拠の訂正・全体評価：保存ページは UTF-8。写しの 172 ページを UTF-8 で読むと「票」は 1,548 か所ですべてメニューの「投票」。最初の「cp932 で読んで票の字が無い」は読み方の誤りで確認になっていなかった）
7. `data/today/shadow/STOP` でスナップショットの子だけ止める
