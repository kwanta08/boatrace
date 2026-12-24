---
task: s25-weekly-balance-limit
status: approved
revision: 3
---

# plan — s25 週次残高連動上限の並行記録

出典：`brief.md`（同じフォルダ、2026-12-24 利用者決定 1〜4 と承認済みの方針）、`docs/spec.md`「前提と制約」「買い目決定と資金管理」「当日の運用フロー」「システム構成」、`.claude/loop/ROADMAP.md` の s9・s11・s19・s24 節、`state.md` の不変条件。

revision 2 の変更点（review-plan-1 への対応）：週次の段を朝から**一日の最後（全レースの後）**へ移し、週次だけを止める `weekly/STOP` と戻す手順を足した（BLOCKER）／記録の開始日・確定の順序の規則（MAJOR 1）／ペーパートレード中の入力の時刻と `--status` のその場の再生、要判断へ（MAJOR 2）／桁区切りのエラー（MAJOR 3）／既存 autorun テストの扱いを名前で挙げた・本物の子のテスト（MAJOR 4）／`--status` は締切前のレースの艇・金額を出さない（MAJOR 5）／W1 を W1a・W1b に割って high（MAJOR 6）／MINOR 1〜4。
revision 3（review-plan-2 への対応）：残高の次の列が数字で始まる行をエラーに（`50,000円` のすり抜け、MAJOR）／当日のレースは締切予定から 15 分後に表示／作り直しは元と同じにならない旨／読む時刻の変更を要判断で伝える。

## 1. 目的と範囲

ペーパートレード（2026-12-24 開始、ゲート 2・2 か月）の本判定（月 1 万円上限・1 点 1,000 円・日次損切り＝月予算の 10%）はそのまま回し続け、
利用者が実弾移行時に切り替える候補の「週次残高連動上限」を、**仮想残高で並行記録**する。記録は本判定の bets_log を読むだけで作り、本判定の判定・記録・表示を変えない。

### 1.1 方式の要点（利用者決定 2026-12-24）
1. 残高は手入力ファイルで始める（自動読み取りは実弾移行時に検討）
2. 週上限は残高の 10%。1 点上限 1,000 円は維持
3. 入力がなかった週は前週の上限を据え置く。残高が減った週は上限も連動して下げる
4. ペーパートレード中は並行記録（本判定は月上限のまま、週次は仮想残高で）。ゲート 2 の物差しは変えない

## 2. 設計

### 2.1 並行記録の作り方（本判定の bets_log からの再生）
- 週次方式の判定は、本判定が `today --race` で記録した bets_log の行から**後で再生**して作る（`today.py` には手を入れない）。
  - 本判定の候補艇は予算に依らない（`betting.select_candidate` は EV・p*・オッズ上限だけで選ぶ）。bets_log には、買いの行は `boat`、上限・100 円未満で見送った行は `candidate_boat`（s19）に、その艇の `p_final`・`odds_at_bet`（締切前の判定に使ったオッズ）が残る。`betslog.candidate_boat_of(row)` で読める（実データ 12/24 の 125 行：買い 10・候補つき見送り 67・候補なし 48 を確認済み）
  - 週次方式は同じ候補・同じ p\*・同じオッズに、自分の予算（週上限・日次損切り・仮想残高）で賭け金を付け直すだけ。候補の無い行（`no_qualifying_candidate`・`no_valid_runners`、および上限で止まっていて候補も無かった行）は週次でも見送り
  - 本判定が記録しなかったレース（展示前のまま・失敗・起動前に締切）は週次にも無い
- 理由（却下した案）：`today --race` の中で週次も同時に判定・記録する案は、本判定の経路（`_decide_and_record`）と表示を変え、稼働中のペーパートレードに影響しうるので採らない。再生は bets_log が取り直せない記録である限り決定的で、同じ入力（`balance.csv`・bets_log）と同じ精算の状態なら、やり直しても同じ結果になる（週次の記録は `balance.csv` と本判定の bets_log から作り直せる派生データ。2.7）

### 2.2 日の判定の再生（1 日分、`d`）
- 対象：本判定の bets_log `data/today/bets_log/<d>.parquet` の行を `(date, decided_at, race_id)` の順（`betslog._order_key` と同じ）に 1 行ずつ
- 日の始めの状態（週 W の中）：
  - 仮想残高 `bankroll` = W の週初めの残高（2.4）＋ W の中の `d` より前の日の週次の買いの損益の和
  - 週の購入累計 `week_spent` = W の中の `d` より前の日の週次の買いの stake の和
  - 当日の損失 `daily_loss` = 0
  - 損益：精算済みは `payout_yen − stake`、未精算は `−stake`（本判定の `betslog.budget_state` と同じく未精算は損失とみなす）
- 行ごとの判定（この順）：
  1. 候補なし（`candidate_boat_of(row)` が None、または `p_final`・`odds_at_bet` が null）→ 見送り `no_candidate`
  2. 週の残り `cap − week_spent` が単位（100 円）未満 → 見送り `weekly_budget_exhausted`
  3. `daily_loss ≥ 日次損切りの閾値`（2.5）→ 見送り `daily_stop_loss`
  4. `stake, kelly_f = betting.compute_stake_yen(p_final, odds_at_bet, bankroll, rules, remaining_monthly_yen=None)`（ケリー k・1 点上限＝資金の 2% かつ 1,000 円・100 円切り捨て。本判定と同じ関数・同じ規則）を、さらに週の残りを 100 円単位で切り捨てた額で抑える。100 円未満 → 見送り `below_min_unit`
  5. 買い：`bankroll −= stake`、`week_spent += stake`、`daily_loss += stake`（その日のうちは未精算＝損失）
- 本判定の月上限・日次損切りで止まっていても、候補があれば週次は判定する（月上限は週次の判定に入れない）
- `rules`：`BettingRules.from_config(cfg)` の `kelly`・`bet_cap_fraction`・`bet_cap_yen`・`unit_yen` を週の記録に写して使う（閾値 `ev_min` などは使わない＝候補は本判定が選んだもの）。確定済みの週の日は、その週の記録に写した値で再生する
- `compute_stake_yen` が ValueError（本判定の記録の値が不正）なら、その日の再生をデータの誤りとして止める（2.6）

### 2.3 手入力ファイル（`data/today/weekly/balance.csv`）
- 置き場所：`data/today/weekly/balance.csv`（`today.today_dir(data_dir) / "weekly" / "balance.csv"`。weekly.py は today を import せず、betslog と同じく `data_dir / "today"` を自分で組む）。`data/today/` は丸ごとバックアップする記録の置き場（s23 決定）なので、入力も一緒に残る。システムはこのファイルを書かない（読むだけ）
- 書き方：
  ```
  # ボートレース専用口座の残高（週次方式の並行記録）
  # 日付,残高（円）[,メモ]
  2026-12-28,50000,初期値
  ```
  - 1 行 1 件：`日付,残高[,メモ]`。日付は `YYYY-MM-DD` か `YYYY/MM/DD`（月日は 1 桁も可）。残高は 0 以上 100,000,000 以下の整数の円（末尾の `円` は可）。3 列目以降はメモ（無視）
  - **桁区切りのカンマは使わない**：残高の次の列（メモ）が、NFKC と前後の空白の除去の後に**数字で始まる**行はエラーにする（「桁区切りのカンマは使わない。メモは数字以外で始める」と行番号を出す）。`50,000`・`50,000円`・`５０，０００円` が「残高 50 円＋メモ」と黙って読まれるのを防ぐ（メモを数字で始めたいときは `#` の行に書く）
  - 空行と `#` で始まる行は無視。1 列目が `date` か `日付` の行は見出しとして無視
  - 文字コードは UTF-8（BOM 可。メモ帳の既定）。UTF-8 で読めなければエラー（「UTF-8 で保存する」）。全角の数字・記号は NFKC で半角に直して読む
  - 日付の意味：**その日のレースより前（週初め）の時点の残高**
  - 同じ日付の行が複数あれば、ファイルで後の行が勝つ（訂正）
  - 日付が今日より後の行は、その日が来るまで使わない（エラーにしない）
  - 読めない行（日付・金額の形の誤り、範囲外、桁区切り）はファイル全体をエラーにする（行番号を出す）。そのときは新しい週を確定しない（2.6 の順序）。終了 1
- いつ読むか：`boatev weekly --update`（autorun が**一日の最後**、全レースと `today --status` の後に動かす。2.9）が読む。週の上限は**その週の月曜の時点の残高**（日付が月曜以前の行）で決め、その週で最初に `--update` が動いたとき（通常は月曜の夜、autorun の最後）に確定して固定する（2.4）。**月曜の日付の行は、月曜の autorun の終わり（その日の最終レースの締切の後）までに書けばその週に効く**。それより後に書いた行・火曜以降の日付の行は翌週から効く

### 2.4 週の上限の確定（週 W、月曜 M〜日曜 M+6）
- 入力の候補：今日 T（`--update` を動かした日）以前の日付の行だけ
- `floor100(x)`：100 円単位の切り捨て（Decimal で厳密に。`unit_yen` を使う）
- **記録の開始**（weeks.json がまだ空のとき）：
  - 候補の週を古い順に見る：本判定の bets_log がある T より前の日の週、最後に T の週
  - 各週 W で：日付が M 以前の最新の行（同じ日付はファイルで後の行）があれば、それをアンカーに `start_day = M`。無ければ、日付が M より後・`min(T, M+6)` 以下の行の中で最も早い日付 d0 の行（同じ日付は後の行）をアンカーに `start_day = d0`（週の途中から始める）。どちらも無ければ次の週へ
  - 最初に見つかった週を最初の週として確定する：`start_balance` = アンカーの残高、`cap = floor100(start_balance × 0.10)`、`basis = "input"`、`prev_cap_yen = null`
  - どの週にも見つからなければ未開始（何も書かない。終了 0、案内を出す）
  - **記録の開始日 `record_start` = 最初の週の `start_day`**。これより前の日は、後で入力をさかのぼって書いても対象にしない（未処理の日に数えない）
- **2 週目以降**（W の `week_start` > 最初の週の `week_start`。P = W より前で最も新しい確定済みの週）：`start_day = M`
  - アンカー：日付が M 以前の最新の行。それが P のアンカーより古い（行を消した）ときは P のアンカーを使う
  - 週初めの残高 `start_balance` = アンカーの残高 ＋ アンカーの日付以上・M 未満の日の週次の買いの損益の和（2.2 の損益。未精算は −stake）。0 未満は 0
  - 新しい入力（アンカーの (日付, 残高) が P のアンカーと違う）→ `cap = floor100(start_balance × 0.10)`、`basis = "input"`（上がることも下がることもある）
  - 新しい入力なし → `c = floor100(start_balance × 0.10)`。`c < P.cap` なら `cap = c`、`basis = "lowered"`（残高が減った週は下げる）、そうでなければ `cap = P.cap`、`basis = "held"`（据え置き。上げない）
- **確定の順序と固定**：
  - 週は古い順にしか確定しない。`--update` は未処理の日を古い順に進め、その日の週が未確定なら、その日を再生する前に確定する。未処理の日がすべて片付いたときだけ、最後に T の週を確定する（月曜の入力がここで読まれる）。途中で止まった（入力の誤り・データの誤り）ときは T の週を確定しない
  - 確定した週は `weeks.json` に書いて固定し、後から入力ファイルを直しても変えない（再計算しない）
  - 本判定の bets_log が無い週（autorun が動かなかった週）は確定しない。翌週の P は確定済みの最も新しい週
  - さかのぼって書いた行（過去の日付）は、記録の開始日以降の、まだ確定していない週にだけ効く

### 2.5 日次損切りの置き換え
- 閾値 = 週上限 × **0.15**（`WEEKLY_DAILY_STOP_FRACTION`、Decimal で厳密。週上限は 100 円単位なので整数円）。当日の損失（未精算の買いは損失）が閾値以上で、その日の残りは `daily_stop_loss`。翌日に戻す
- 根拠：本判定と同じく未精算を損失とみなすので、日次損切りは実質「1 日の購入上限」になる。本判定と同じ 0.10 にすると 7 日でも週上限の 70% しか使えず、週上限が効かない。週上限を 7 日で使い切れる最小の割合 1/7 ≈ 0.143 を 5% 刻みで切り上げた 0.15 にする（毎日少しずつ賭ける形。1 日で週上限を使い切らない）
- 他の候補（要判断に挙げる）：0.10（本判定と同じ割合、週上限は効かない）、0.43（本判定の「1 日 ＝ 期間の平均の約 3 日分」を週に縮めた値、週の前半で使い切る）

### 2.6 精算・仮想残高・`--update` の順序
- 週次の買いの行は、その日の成績（`data/processed/{races,results,payouts}/<d>.parquet`、朝の `today --settle` と `today --prepare` が取り込む）で精算する。払戻の規則は本判定と同じ（`betslog.race_outcomes` → `betslog.settle_rows`＝`backtest.resolve_win_payout_yen`。中止・K/F/L は返還、単勝特払いは 70 円）。`settle_rows` が足す `placed_payout_yen` は週次の行に無い列なので保存の前に落とす。確定オッズは `parse.read_processed(data_dir, "odds_win", start=d, end=d, columns=("race_id","boat","snapshot","odds"))` の `snapshot == "final"` を `final_odds` に書く（today を import しない。today の `_read_final_odds` と同じ読み方）
- 成績が無い・1 着が無いなどは未精算（`unsettled_reason`）のまま残し、次の `--update` で精算し直す（精算済みの行は書き換えない）。本判定の `--settle` と同じく推測しない
- 仮想残高：初期値はアンカーの残高（手入力）。以後は週次の買いの stake を判定時に引き、精算で払戻を足す（未精算は損失のまま）。次の週の週初めの残高（2.4）はアンカー＋アンカー以降の損益なので、入力の無い週が続いても仮想の損益が積み上がる
- 仮想残高の初期値の根拠：週上限は残高の 10% なので、初期値が金額の規模を決める。決定 1（残高は手入力ファイルで始める）どおり、専用口座に入れる（入れる予定の）残高を書いてもらう。システムは既定値を持たない（入力が無ければ未開始）。参考値は 50,000 円（ゲート 1 の仮想資金。1 点上限 1,000 円＝資金の 2% が効く下限）
- **`--update` の順序**（autorun は一日の最後に 1 回）：
  1. 入力ファイルを読む（誤りなら覚えておき、新しい週を確定しない）
  2. 保存済みの日の未精算の週次の行を精算する（T より前の日）
  3. 記録の開始（weeks.json が空なら 2.4）
  4. 未処理の日（`record_start` 以上・T 未満で、本判定の bets_log があり、週次の `bets/<日>.parquet` が無い日）を古い順に：週が未確定なら確定（入力の誤りがあれば、ここで止める）→ 再生して保存 → すぐ精算（成績があれば）
  5. 4 がすべて片付いたら T の週を確定
  6. 要約を表示。終了コード（2.8）
- その日の判定には前日までの精算の結果（`--update` の時点で分かっているもの）を使う。autorun は毎日最後に `--update` するので、日 d は d+1 の夜に再生され、d−1 の成績（d の朝に取り込み済み）が入る＝オンラインで d の朝に分かっていた情報と同じ。d−1 の精算が遅れた日だけ、オンラインより後の情報を使う（申し送りに書く）
- 当日（T）の行は保存しない（`--update` は T より前の日だけ）。T は翌日の夜の `--update` で保存する
- **ペーパートレード中の入力の書き方**（解釈 6、要判断に挙げる）：実際の口座の残高は動かない（投票しない）ので、口座の残高を毎週書くと仮想の損益が消える。**最初に一度書く。以後は、月曜に `boatev weekly --status` が出す「週初めの仮想残高（月曜の日付で書く値）」を、月曜の autorun の終わり（その日の最終レースの締切の後）までに月曜の日付で書くか、書かない**。月曜の朝 05:40 台の本判定の精算で日曜の成績が入った後なら、表示の値は日曜の払戻まで含む（2.8）。書かなければ 2.4 の「据え置き・下げる」だけが働き、勝っても週上限は上がらない（入力を忘れた週の挙動そのもの）
  - 代わりの案（要判断）：ペーパートレード中は月曜の仮想残高を自動で「読み取り」とみなす（`basis` を別の値にする）。決定 1 と承認済みの方針（手入力を読み、無ければ据え置き）から外れるので既定にはしない。週次の記録は派生データなので、案を変えたら `weekly/weeks.json` と `weekly/bets/` を退避して `--update` で作り直せる（本判定の bets_log が残っている限り）。ただし作り直すと、全部の週がその時点の `balance.csv` で一度に確定し（月曜の時点で書かれていなかった行も使われる）、各日の判定はその時点で分かっている精算の結果を使うので、元の記録と同じにはならない

### 2.7 保存するファイルと形式（すべて `data/today/weekly/` の下）
- `balance.csv`：手入力（2.3）。システムは書かない
- `STOP`：利用者が置くと autorun が週次の 2 段を飛ばす（2.9）。`boatev weekly` 自身は見ない（手で動かすのは止めない）
- `weeks.json`：確定した週（`{"format": "boatev.weekly_weeks/1", "weeks": [...]}`、週の古い順）。週ごとに `week_start`・`start_day`・`determined_on`（日付）・`determined_at`（JST の時刻）・`anchor_date`・`anchor_balance_yen`・`start_balance_yen`・`cap_yen`・`basis`（`input` / `held` / `lowered`）・`prev_cap_yen`（最初の週は null）・`daily_stop_yen`・`week_cap_fraction`（"0.10"）・`daily_stop_fraction`（"0.15"）・`kelly`・`bet_cap_fraction`・`bet_cap_yen`・`unit_yen`。記録の開始日は最初の週の `start_day`
- `bets/<YYYYMMDD>.parquet`：その日の再生の結果。本判定の bets_log の 1 行につき 1 行（買い・見送りとも）。列：`race_id`・`date`・`jcd`・`rno`・`close_time`・`decided_at`（本判定の行から）、`main_decision`・`main_skip_reason`・`main_stake`（本判定の参考）、`candidate_boat`・`p_final`・`odds_at_bet`・`ev`（候補。無ければ null）、`decision`（bet / skip）・`skip_reason`（`no_candidate` / `weekly_budget_exhausted` / `daily_stop_loss` / `below_min_unit`、買いは null）・`boat`（買いの艇、見送りは null）・`stake`（見送りは 0）・`kelly_f`、判定の前の状態 `bankroll_yen`・`week_start`・`week_cap_yen`・`week_spent_yen`・`daily_loss_yen`、精算 `status`・`race_canceled`・`finish`・`win_payout_per100`・`result`（hit / lose / refund、未精算は null）・`payout_yen`・`final_odds`・`settled_at`・`unsettled_reason`、`processed_at`
- ロック：`data/today/.locks/weekly.lock`（`--update` の二重起動を防ぐ。取れなければ終了 1）。本判定の `bets_log.lock` は取らない（`today --status` と同じく読むだけ。autorun の中では週次はレースの後に 1 本ずつ動くので、本判定の書き込みと重ならない。利用者が日中に手で `--status` を打ったときの Windows の置き換えの競合は `today --status` と同じ程度で、`--race` の再試行で拾われる）
- 書き込みは一時ファイル → `os.replace`（`betslog._replace_atomic` を使う）。pickle は使わない
- 読み出しの関数（テストと `--status` が使う）：`weekly.read_weeks(data_dir) -> list[dict]`（日付の欄は `datetime.date`、円は int）、`weekly.read_day(data_dir, date) -> list[dict]`（ファイルが無ければ空）

### 2.8 コマンド `boatev weekly`
- `boatev weekly --update [--config]`：2.6 の順序で記録を進める。HTTP を出さない。終了 0（未開始・何もしない日を含む）/ 1（入力ファイルの誤り・本判定の記録が読めない・データの誤り・ロック中。できたところまでは保存）/ 2（使い方・設定の誤り）/ 130（Ctrl-C）
- `boatev weekly --status [--config]`：**何も書かない**。保存済みの日に加え、**まだ保存していない日（`record_start` 以上・T 以前で本判定の bets_log がある日）をその場で再生・精算**して表示する（朝の `--update` が無い日や当日も、仮想残高と週の累計に入る）。未確定の週（今週の月曜の夜より前など）はその場で確定の計算をし、「見込み」と明記する
  - 表示：入力ファイルのパスと最新の行、今週の上限（確定済みか見込みか）・根拠（入力 / 据え置き / 下げた）・週初めの残高・週の購入累計・残り・日次損切りの閾値と今日の損失・停止中か、**「週初めの仮想残高（<今週の月曜の日付> の日付で balance.csv に書く値）」**（前週の日曜までの損益。未精算の件数があれば「損失として数えている」と添える）、今の仮想残高、週ごとの履歴（週・上限・根拠・買い件数・賭け金・払戻・損益・週末の残高）、未精算の件数
  - **当日のレースは締切予定（`close_time`）から 15 分たったものだけ、艇と仮想の賭け金を出す**。それより前のレース（と `close_time` の無い行）は件数だけ（「締切前 n 件は締切の後に表示」）。締切前に、月 1 万円の上限を超える艇・金額を出さないため（CLAUDE.md・spec「前提と制約」）。`close_time` は番組表の締切予定で、締切が遅れたレースもあるので 15 分の余裕を置く（autorun の `--status` は最終レースの後なので、日中に手で打ったときだけ効く）
  - 未開始なら、パスと書き方の例を出して終了 0
- 表示はすべて「週次（並行記録・仮想）」と分かる見出しを付け、本判定の「買い：N 号艇 X 円」と同じ書き方をしない（利用者が本判定の買い目と取り違えない）
- `--update` と `--status` は排他で必須。role の検査はしない（取得しないので）。`cli.py` は weekly を遅延 import（他のコマンドの起動で読み込まない）

### 2.9 autorun への組み込み
- 子の種類を 2 つ足す：`weekly`（`["weekly", "--update", "--config", <path>]`、タイムアウト 600 秒）と `weekly_status`（`["weekly", "--status", "--config", <path>]`、300 秒）。`child_args` で作る
- **置き場所は一日の最後**：`run_day` で `today --status` の後（STOP・打ち切りでないときだけ。`today --status` と同じ条件）に `weekly --update` → `weekly --status` を 1 回ずつ、その後に「まとめ」。全レースの試行と `today --status` が済んだ後なので、週次の子がタイムアウトまで止まっても本判定の段（settle・odds・pageparse・prepare・race・status）の実行と時刻は変わらない。朝の段取りには何も足さない
- `data/today/weekly/STOP` があれば、週次の 2 段を飛ばして 1 行（「週次は止めてある: <パス>」）を書く（`[異常]` にしない）
- 週次の子が 0 以外・タイムアウト → `[異常]` の行（「週次の並行記録（weekly --update）が失敗（…）：本判定には影響しない」）。**終了 2 でもその日を打ち切らない**（`_usage_abort` を通さない）。`--update` が失敗しても `--status` は動かす
- autorun の終了コードは、週次の `[異常]` があれば 1（既存の「異常あり」）。0 / 2 / 4 / 5 / 130 の意味は変えない
- 本判定の子の順序・引数・時刻の規則は変えない

### 2.10 反映のタイミングと戻し方（稼働中の運用への影響を避ける）
- 開発は worktree（`C:/Users/81901/boatev-s25-wt`、ブランチ `s25-weekly-wip`）で行い、本番ツリー（`C:/Users/81901/boatrace`）のコードは反映まで変えない。autorun の子は `python -m boatev` をそのつど起動し、editable install の対応（`boatev` → 本番ツリー）で本番ツリーのコードを読むので、日中に本番ツリーのコードを変えると当日の `today --race` に効いてしまう
- 反映：当日（12/24）の autorun がログに「まとめ」を書いて終わった後（最終レース 若松 12R 締切 22:50 の後、`Get-ScheduledTaskInfo` の LastTaskResult が 267009 でない）、翌朝 05:40 より前に、本番ツリーで `git merge --squash s25-weekly-wip` → コミット（`feature/boatev`）。WORK の未追跡ファイル（`.claude/loop/s25-weekly-balance-limit/`）は wip ブランチにコミットしない（ぶつからない）。反映後に別コミットで入れる。タスク `BoatEvPaperTrade` は登録し直さない（同じコマンドのまま、新しい autorun が週次の段を回す）
- 最初に週次の段が動くのは 2026-12-25 の autorun の最後（`balance.csv` が無ければ「未入力」の案内だけで終了 0、`[異常]` なし）。利用者が `balance.csv` を書いた日の夜の `--update` で記録が始まる（2.4。最初の週はその行の日付の週から。12/24 の日付で 12/27 までに書けば 12/24 から再生される）
- 当日中に反映が間に合わなければ、翌日以降の autorun の「まとめ」の後に反映する（autorun の実行中には反映しない）
- **戻し方**：週次だけを止める → `data\today\weekly\STOP` を作る（本判定はそのまま。次の autorun から効く、実行中の autorun でも一日の最後の段の前に見る）。コードを戻す → 本番ツリーで、その日の autorun の「まとめ」の後に `git revert <s25 のコミット>`（または利用者の判断で）。週次の段は全レースの後に動くので、戻すまでの間も本判定のレースには影響しない

## 3. 受入基準と確かめ方

| # | 受入基準 | 確かめ方 | テスト |
|---|---|---|---|
| A1 | 入力ファイルの書き方（2.3）どおりに読める：コメント・空行・見出し・BOM・全角数字・`/` 区切り・`円`・同日の訂正・未来日付は無視 | 単体 | `tests/test_weekly.py::test_input_format_accepted` |
| A2 | 読めない行（形の誤り・範囲外・**桁区切り `50,000`・`50,000円`・全角 `５０，０００円`**）があると `--update` は終了 1・行番号を出し、新しい週を確定しない。既に確定した週の日の再生と精算は進む | 単体 | `test_input_error_blocks_determination_only`・`test_thousands_separator_rejected` |
| A3 | 入力ファイルが無い／行が無い：`--update` は終了 0・週を確定せず・週次の記録を作らない。`--status` は未入力の案内（パスと書き方の例）で終了 0 | 単体 | `test_not_started_without_input` |
| A4 | 最初の週：月曜以前の日付の入力 → 週上限＝残高の 10%（100 円切り捨て）、月曜から再生。週の途中の日付の入力だけ → その日から再生、前の日は再生しない。**次の日の 2 回目の `--update` でも、記録の開始日より前の日は対象にならず（さかのぼって入力を足しても）、終了 0** | 単体 | `test_first_week_from_monday_input`・`test_first_week_midweek_start`・`test_days_before_record_start_ignored` |
| A5 | 入力の無い週：残高が増えた → 前週の上限のまま（held）。残高が減った → 残高の 10% に下げる（lowered） | 単体 | `test_no_input_week_holds_cap`・`test_no_input_week_lowers_cap` |
| A6 | 新しい入力のある週：入力の残高＋その日以降の仮想損益の 10%（上がることもある、basis input） | 単体 | `test_new_input_week_resets_cap` |
| A7 | 賭け金：本判定と同じケリー・1 点上限（資金 2% かつ 1,000 円）・100 円切り捨て、週の残りで抑える。100 円未満は below_min_unit | 単体 | `test_stake_caps` |
| A8 | 日次損切り：週上限の 15% で、その日の残りの候補は daily_stop_loss、翌日は戻る | 単体 | `test_daily_stop_at_15_percent_of_cap` |
| A9 | 週上限：週の stake の和が上限を超えない、使い切ると weekly_budget_exhausted、月曜に戻る | 単体 | `test_weekly_budget_exhausted_and_reset` |
| A10 | 候補：本判定の買い・候補つき見送り（below_min_unit・daily_stop_loss・monthly_budget_exhausted）は候補として使い、候補の無い行は no_candidate。本判定が月上限で止まっていても週次は判定する | 単体 | `test_candidates_from_main_rows` |
| A11 | 精算：的中・外れ・返還を本判定と同じ規則で精算、成績が無ければ未精算のまま残し次の `--update` で精算。精算の損益が次の週の週初めの残高に入る | 単体 | `test_settlement_and_next_week_balance` |
| A12 | 固定と冪等：確定した週は後で入力を直しても変わらない。`--update` を 2 回続けても結果が同じ（週・行とも） | 単体 | `test_weeks_frozen_and_update_idempotent` |
| A13 | **本判定の記録が不変**：`--update` と `--status` の前後で `data/` の下の `data/today/weekly/` と `data/today/.locks/weekly.lock` 以外の全ファイルのバイト列が同じで、新しいファイルも無い | 性質 | `test_main_records_unchanged` |
| A14 | `--status` は何も書かない（`data/` の下のファイルの一覧とバイト列が同じ）。まだ保存していない日もその場で再生して仮想残高に入れる。「週初めの仮想残高（月曜の日付で書く値）」を出す | 性質・単体 | `test_status_writes_nothing`・`test_status_replays_unsaved_days` |
| A15 | `--status` は当日の締切予定から 15 分たっていないレースの艇・仮想の賭け金を出さない（件数だけ）。15 分たったレースは出す | 単体 | `test_status_hides_races_before_close` |
| A16 | **autorun に組み込まれている**：一日の最後、`today --status` の後に `weekly --update` → `weekly --status`。朝の段取りには何も足さない。本判定の子の順序は従来と同じ | E2E（偽 runner） | `tests/test_autorun.py::test_weekly_steps_at_end_of_day` |
| A17 | 週次の失敗（終了 1・2・タイムアウト（600 秒止まる））は `[異常]` を書くが、その日を打ち切らず、レースと `today --status` の時刻と順序は週次が成功する場合と同じ。`--update` が失敗しても `--status` は動く。終了コードは 1 | E2E（偽 runner） | `test_weekly_failure_does_not_touch_main_steps` |
| A18 | `data/today/weekly/STOP` があると週次の 2 段を飛ばし、1 行書く（`[異常]` なし、終了 0） | E2E（偽 runner） | `test_weekly_stop_file_skips_weekly_only` |
| A19 | CLI：`boatev weekly` は `--update`／`--status` の排他・必須（無い・両方は終了 2）、設定の誤りは終了 2 | 単体 | `tests/test_cli.py::test_weekly_cli_usage` |
| A20 | 本物の子（`subprocess_runner`）で、週次の 2 段が終了 0 で動く（未入力の data で） | E2E（本物の子） | 既存 `test_run_day_with_real_children` に 1 行（`終了 weekly: 終了コード 0`・`終了 weekly_status: 終了コード 0`）と、子が試験対象のツリーのコードを読むための `PYTHONPATH` |
| A21 | 手入力ファイルの書き方と入力忘れ時の挙動が spec と ROADMAP に明記されている | 差分（評価） | — |

- A13・A16・A17 が「本判定の記録が不変であることをテストで確認できる」「自動運用に組み込まれ」（brief の受入基準 1）、A3・A5・A21 が「手入力ファイルの書き方と入力忘れ時の挙動が明記」（同 2）に当たる
- 受入テストは W0 で先に書いて赤を確かめ、`protect:` に入れる。細かい境界は W1a・W1b・W2 の単体テストで足す

## 4. 仮決めした解釈（外れたときの影響）
1. 週次の判定は本判定の bets_log からの再生で作る（2.1）。外れ＝「today --race の時点で同時に判定して表示もしてほしい」なら today に手を入れる別タスク（本判定の表示が変わる）
2. 日次損切りは週上限の 15%（2.5）。定数 1 つ。確定済みの週は確定時の値で固定される（作り直せば変えられる）→ 要判断
3. 入力の無い週の上限は min(前週の上限, 仮想残高の 10%)（2.4）。決定 3 の 2 文を両立させる読み方。外れ＝「入力の無い週は残高が減っても据え置き」なら 1 行の変更
4. 週は月曜〜日曜。週の上限は月曜の時点の残高（月曜以前の日付の行）で決め、その週で最初の `--update`（月曜の autorun の最後）で固定（2.4）。brief の「週初め（月曜朝の段取り時）に読み取る」は、本判定に影響しないよう一日の最後に読む形に変えた（読む行は「月曜の日付まで」で同じ。月曜の日付の行は月曜の夜までに書けば効く）。承認済みの方針からの変更なので、完了報告の要判断で利用者に伝える
5. 1 点上限は本判定と同じ「資金の 2% かつ 1,000 円」（決定 2 の「1 点上限 1,000 円は維持」を、今の規則をそのまま使うと読んだ）。資金は仮想残高
6. ペーパートレード中の入力は「最初に一度・以後は月曜に `--status` の値を写すか書かない」（2.6）。代わりの案（月曜の仮想残高を自動で読み取りとみなす）と合わせて要判断
7. 週次の失敗は autorun の `[異常]` に数える（LastTaskResult 1）。並行記録が止まったことに気付けるように。外れ＝「週次の失敗は異常にしない」なら行頭の印を変えるだけ
8. 記録の開始日より前の日は、後で入力をさかのぼって書いても再生しない（2.4）。最初の週を早めたいときは、週次の記録を退避して作り直す

## 5. 制約
- CLAUDE.md：取得の間隔と直列（週次は HTTP を出さない）、テストはネットワークに出ない、pickle 不使用、パスは pathlib、Python 3.14 と venv
- CLAUDE.md「月の賭け金上限 10,000 円を超える買い目を出さない」・spec「前提と制約」：週次の並行記録は買い目を出さない（仮想の記録）。締切前のレースの艇・金額は表示しない（2.8）。仮想の週上限の合計は月 10,000 円を超えうる（残高 50,000 円なら週 5,000 円）。実弾で週次に切り替えるときは、この決まり・`config.py` の `MONTHLY_YEN_MAX`・`betting.MONTHLY_BUDGET_HARD_CAP_YEN` を変える別の決定とタスクが要る（要判断に挙げる）
- s19 の bets_log の契約（`candidate_boat_of`、候補つき見送りの理由 3 つ）、s20 の 0.0 の艇（候補外。本判定の記録どおり）、s24 の autorun の契約（子は 1 本ずつ、終了コードの意味、STOP、本判定の段の順序）
- `fetch.py`・`today.py` などは変えない（不変条件）。`betslog` の非公開関数（`_order_key`・`_replace_atomic`）は呼んでよい（s11 で betslog が fetch の非公開関数を呼んでいるのと同じ扱い）

## 6. work-item

### W0 受入テスト（赤）— risk high（W1a・W1b に合わせる）
- 変更：`tests/test_weekly.py`（新規、A1〜A15）、`tests/test_autorun.py`（A16〜A18 を追加、A20 の 1 行と `PYTHONPATH`）、`tests/test_cli.py`（A19）
- 公開の名前（W1a・W1b・W2 はこれに合わせる）：`boatev.weekly` の `run_update(cfg, *, now=None) -> int`・`run_status(cfg, *, now=None) -> int`・`input_path(data_dir) -> Path`・`stop_path(data_dir) -> Path`（`data/today/weekly/STOP`）・`read_weeks(data_dir) -> list[dict]`・`read_day(data_dir, date) -> list[dict]`、定数 `WEEKLY_CAP_FRACTION`（Decimal "0.10"）・`WEEKLY_DAILY_STOP_FRACTION`（Decimal "0.15"）・見送りの理由 `SKIP_NO_CANDIDATE = "no_candidate"`・`SKIP_WEEKLY_BUDGET_EXHAUSTED = "weekly_budget_exhausted"`（`daily_stop_loss`・`below_min_unit` は betting の定数）・`BASIS_INPUT`・`BASIS_HELD`・`BASIS_LOWERED`。`now` は JST の datetime（今日＝`now.date()`）。autorun の `child_args("weekly", c)`・`child_args("weekly_status", c)`・`KIND_WEEKLY`・`KIND_WEEKLY_STATUS`
- 本判定の bets_log と processed は `tests/today_helpers.py` の `log_row`・`write_log`・`place_tables`・`make_cfg` で作る
- 満たす：赤（モジュールが無い・段が無いことで落ちる）。今どれがなぜ落ちるかを報告する。A20 は worktree では今「子が本番ツリーのコードを読む」ため、`PYTHONPATH` を足した後に赤になることを確かめる

### W1a `boatev/weekly.py` の純粋部分 — risk high
- 内容：入力の読み取り（2.3）、記録の開始と週の確定（2.4）、日の再生（2.2・2.5）、損益と週初めの残高。ファイル・時計に触れない関数として作り、性質テストで厚く確かめる（例：週の stake の和 ≤ cap、日の損失が閾値を越えた後に買いが無い、入力なしの週の cap ≤ 前週の cap、再生は同じ入力で同じ結果）
- 変更：`boatev/weekly.py`（新規）、`tests/test_weekly.py` に単体・性質テスト（W0 の受入テストは変えない）
- 満たす：A1・A2 の読み取り部分・A4〜A10 の規則部分（受入テストは W1b の I/O が揃うまで一部赤のままでよい）

### W1b `boatev/weekly.py` の I/O と `boatev weekly` — risk high
- 内容：パス・ロック・weeks.json と bets/ の読み書き・精算（2.6）・`run_update`（2.6 の順序）・`run_status`（2.8、その場の再生・締切前の非表示）・`cli.py` のサブコマンド `weekly`（遅延 import）
- 変更：`boatev/weekly.py`、`boatev/cli.py`、`tests/test_weekly.py`・`tests/test_cli.py` に単体テスト
- 満たす：A1〜A15・A19
- 壊しうる既存挙動：`cli.py` の他のコマンド（`boatev --help` の一覧が 1 行増えるだけにする）。`tests/test_cli.py` の既存のコマンド一覧のテスト（`IMPLEMENTED_COMMANDS` などに weekly を足すなら、その期待値の更新は理由を書く）
- 本判定のモジュール（today・betting・betslog・backtest・config）は変えない

### W2 autorun への組み込み — risk mid
- 変更：`boatev/autorun.py`（2.9）、`tests/test_autorun.py`
  - 偽 runner に本判定の子だけの `main_calls()` を足し、`cmds()` は本判定の子だけを返す（週次の子は `weekly_cmds()` で見る）。既存のテストの期待値＝本判定の子の並びは変えない
  - 期待値の書き方を変える既存テスト（理由：一日の最後に週次の子が足されるので、最後の子・最後の JSONL が週次になる）：`test_status_runs_at_end`（`calls[-1]` → `main_calls()[-1]`）、`test_log_and_jsonl_written`（最後の kind を本判定の kind に絞って見る）。ほかに落ちるものがあれば、名前と理由を報告に書く（期待値＝本判定の子の並び・時刻は変えない）
- 満たす：A16〜A18・A20。既存の 70 本が、本判定の子の並び・時刻の期待値を変えずに通る
- 壊しうる既存挙動：終了コード（週次の異常で 1）、一日の終わりの時刻（週次の子の分だけ「まとめ」が遅れる）

### W3 spec・ROADMAP — risk low
- 変更：`docs/spec.md`（「買い目決定と資金管理」に週次方式（並行記録）の小節：決定 1〜4・週上限 10%・据え置きと下げ・日次損切り 15% とその根拠・1 点上限・仮想残高の初期値と更新・ペーパートレード中は並行記録で判定に使わない／「当日の運用フロー」に手入力ファイルの書き方と入力忘れの挙動・ペーパートレード中の入力の仕方・autorun が一日の最後に回す段と `weekly/STOP`／「システム構成」のコマンド表に `boatev weekly`）、`.claude/loop/ROADMAP.md`（frontmatter の updated、フェーズ表の today 行の末尾に s25、s25 節、ループ外に「週次方式の初期残高の入力」「実弾移行時の切り替え」の行）
- 満たす：A21
- 書く内容は本 plan の 2 節が正（数値・挙動を書き換えない）。ROADMAP の s25 節は W4 の結果（検証の数、反映の時刻）を本体が後で埋める

### W4 本体 — 実データの砂場確認・全体・反映
- 砂場：一時フォルダに本番の `data/today/bets_log/20261224.parquet` と `data/processed/{races,results,payouts,odds_win}/20261224.parquet` を写し（本番の `data/` は読むだけ）、一時の config と `balance.csv`（`2026-12-24,50000`）で `run_status`（now=12/24 23:30）と `run_update`（now=12/25 23:30）を動かし、実データの bets_log を読めること・週次の行数が本判定の行数と一致すること・表示を確かめる（ネットワークなし）。ツールは WORK/tools/、出力は WORK/logs/
- 全体：worktree で検証ゲート、全体差分の評価
- 反映：2.10 のとおり、当日の autorun の「まとめ」の後に本番ツリーで取り込む → 本番ツリーで検証ゲート（実ファイルのテストと本物の子のテスト A20 を含む）→ 保護ファイルの sha256 → `boatev weekly --status`（実データ、未入力の案内）→ コミット・push → report.md・vault-notes.md

## 7. やらないこと
- 本判定の月上限・日次損切り・閾値・モデル・表示・bets_log の形の変更。ゲート 2 の物差しの変更。ゲート 1 の再実行・テスト期間の再評価
- 銀行・テレボートの残高の自動読み取り。投票・実購入。実弾での週次方式への切り替え（CLAUDE.md の月 10,000 円の決まり・`MONTHLY_YEN_MAX` の変更を含む）
- `balance.csv` の初期値を本体が書くこと（利用者が決める）
- main へのマージ

## 8. 既知の妥協
（plan 評価の後に書く）
