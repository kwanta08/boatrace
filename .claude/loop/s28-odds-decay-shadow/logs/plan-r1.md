---
task: s28-odds-decay-shadow
revision: 1
status: draft
---

# s28 plan — オッズ減衰シャドー補正（M1/M2 並行採点）

依頼は `brief.md`。目標と不変条件は `state.md` の冒頭（破る差分は BLOCKER）。関数・ファイルの形は `api.md`。
設計仕様書（2026-12-24「オッズ減衰モデル設計」）はリポジトリに無いので、brief の要約で進める。帯の切り方・縮小の強さは
この plan で事前に固定する（下の 2.4）。

## 1. 方針（要約）

- 新しいモジュール `boatev/decay.py` と CLI `boatev decay --report | --estimate | --update | --status` を足す。
  本判定のコード（`today.py`・`betting.py`・`betslog.py`・`backtest.py`・`shadow.py`・`weekly.py`・`config.py`）は
  変えない（読む関数を呼ぶだけ）。HTTP は出さない
- 置き場は `data/today/shadow/decay/`（`params/v<N>.json`・`select/<日>.parquet`・`scored/<日>.parquet`・
  `summary.json`・`summary.txt`・`STOP`）。ロックは `data/today/.locks/decay.lock`
- 入力：bets_log・odds_t5・shadow の probs・snapshots（判定時点まで）と、採点のときだけ processed の odds_win（final）・
  races・results・payouts（成績）。shadow/final は使わない（12/24 が無い。odds_win から同じ値を読む）
- autorun は一日の最後（status → 週次 → 最後のスナップショット の後、スナップショットのまとめ → `まとめ:` の前）に
  `decay --update` の子を 1 本だけ起動する。失敗は 1 行のログだけ（`[異常]` にしない）。`shadow/decay/STOP` で飛ばす
- 選別は前夜（その日の autorun の最後）に判定時点の記録から作って書き（書いた行は変えない）、確定オッズが入った後
  （翌朝の精算の後、翌日の autorun の最後）に採点する

## 2. 定義

### 2.1 観測（レース × 艇）

日 D の bets_log の各レースについて：

- **役の艇**（bets_log の買い `boat`・候補つき見送り `candidate_boat`）は bets_log の値を使う：p\* = `p_final`、
  T-5 オッズ = `odds_at_bet`、EV_T5 = `ev`（本判定の数字そのもの。brief の実測と同じ）
- **ほかの艇**は、そのレースの今の判定の probs（`shadow.day_report` と同じ条件：probs の decided_at が null でなく、
  bets_log の decided_at より前でない）があればその行（odds_state・odds_t5・p_final・ev）。無い日（12/24・12/25）・
  無いレースは odds_t5 の表の行（priced の艇だけ、p\* なし）
- 確定オッズ：processed odds_win の snapshot=final（0.0 以下は無いとみなす）。T-10・T-2：snapshots の status=ok・priced
- その日の odds_win に final の行が 1 件も無ければ、その日は**未精算**（分布・推定・採点の対象外。名前を出す）

### 2.2 変化率と除外

- r = 確定 ÷ T-5 − 1、l = ln(確定 ÷ T-5)、EV_final = p\* × 確定（`Decimal(str(p)) * Decimal(str(odds))`、shadow.ev_of と同じ）
- **除外**（上から最初に当たったもの 1 つ。件数を理由ごとに出す）：
  1. `canceled`：races.canceled（中止・返還）
  2. `tokubarai`：単勝特払いのレース（`backtest.is_win_tokubarai`）
  3. `t5_zero` / `t5_absent` / `t5_unlisted`：T-5 が 0.0（票数 0）・欠場・ページに無い（probs の odds_state）。
     probs が無く odds_t5 にも行が無い艇は `t5_missing`（0.0 と欠場の区別がつかない）
  4. `absent`：確定オッズが無く、results の status が K/F/L（`backtest._REFUND_STATUSES`。欠場・返還）
  5. `final_missing`：確定オッズが無い・0.0（上のどれでもない）
  6. `no_outcome`：その日は精算済みだがそのレースの成績が無い（採点だけ。分布は確定オッズがあれば使う）
- 保持：EV_final ≥ 1.0（`KEEP_EV`）。保持率の分母は EV_T5 ≥ 1.0 の観測（候補・買いは全部が EV_T5 ≥ 1.10 なので
  brief の「確定 EV ≥ 1.0 保持」と同じ）

### 2.3 分布レポート（`decay --report`）

- 母集団：**全艇**（T-5 が priced の全観測）・**候補**（役の艇＝買い＋候補つき見送り。spec ゲート 2 基準 2 の対象と同じ）・
  **買い**（decision=bet）
- 各母集団・各層で：件数、r の中央値・第 1〜第 3 四分位、l の中央値・平均、EV_T5 の中央値、EV_final の中央値、
  保持の件数と率、T-10 → 確定・T-2 → 確定の r の中央値と件数（スナップショットのある観測だけ）
- 層：全体・日別・オッズ帯（1〜2・2〜5・5〜10・10〜20・20〜50・50〜）・EV 帯（〜1.0・1.0〜1.1・1.1〜1.5・1.5〜2.0・
  2.0〜3.0・3.0〜・p\* なし）・p\* 帯（〜0.05・0.05〜0.1・0.1〜0.2・0.2〜0.4・0.4〜・p\* なし）。帯は下端を含み上端を含まない
- 除外の件数を母集団ごとに理由別に出す。未精算の日は名前を出して外す
- 期間：`--from`・`--to`（省略時は bets_log の最初の日〜昨日。**今日は読まない**＝autorun の稼働中に手で実行しても
  当日のファイルを開かない）。出力は標準出力のテキストと、`--json PATH` で同じ内容の JSON
- 受入：12/24〜12/26 で brief の実測（2.6）を再現する

### 2.4 パラメータ（M1・M2）と事前固定

- 推定の母集団：期間内の精算済みの日の**候補**（除外を除く）。l を使う
- **M1**：l̂ = 候補全体の l の中央値
- **M2**：セル = EV 帯（EV_T5：[〜1.5)・[1.5, 2.0)・[2.0〜)）× オッズ帯（T-5：[〜5)・[5, 10)・[10, 20)・[20〜)）の 12 セル。
  セルの l の中央値 m_c（n_c 件）を全体の中央値 m へ縮小：l̂_c = (n_c·m_c + K·m) / (n_c + K)、**K = 20**、n_c = 0 なら m。
  EV_T5 < 1.10 の艇（全艇の母集団で M1/M2 にかける艇）は EV 帯 [〜1.5) のセルを使う（外挿。l̂ ≤ 0 なら選ばれない）
  - 事前固定の根拠：12/24〜26 の候補で各帯の件数が偏らない境目（オッズ 1〜5：45、5〜10：60、10〜20：66、20〜50：91。
    EV の三分位はおよそ 1.42・1.96）を丸めた値。K = 20 はセル 20 件で半分を全体へ寄せる強さ。どちらも版の JSON に書き、
    変えるときは新しい版で検証をやり直す
- **版**：`params/v<N>.json`（N = 1, 2, …）。中身は api.md 3 節（版数・状態 provisional/official・推定期間・件数・日ごとの件数・
  除外の件数・M1・M2 のセル・帯・K・入力の sha256・作成時刻）
- **凍結**：書いた版は変えない（同じ名前があれば書かない。`--update`・`--report` は params を書かない。
  例外は 2.5 の正式版の自動作成で、新しい版を足すだけ）。読み込みは版の中身を検査し、ファイル名と版数が違う・
  形が違う版は使わず、その旨を出す（ほかの版は進める）
- **暫定版 v1**：反映の時点で精算済みの 12/24〜12/26 の候補で `decay --estimate --from 2026-12-24 --to 2026-12-26` を
  本体が実行して作る（status=provisional）

### 2.5 正式版（ゲート 2 測定期間）の自動作成

- 期間：ゲート 2 の測定期間（spec ゲート 2 基準 2）と同じ。開始 2026-12-24 から 14 日（〜2027-01-06）。
  使える候補が 50 件に満たなければ、達した日まで日単位で延ばす（`OFFICIAL_FROM`・`OFFICIAL_DAYS`・`OFFICIAL_MIN_N`）
- `decay --update` が、正式版（status=official）がまだ無く、期間の全部の日（bets_log のある日）が精算済みになったとき、
  その期間で推定した版を次の版数（v2 の見込み）で official として書く。条件を満たさなければ書かず、理由を 1 行出す
  （期間の終わりの前は何も出さない）。通常は 2027-01-07 の朝に 01-06 が精算され、その夜の autorun の最後で作られる
- 手動でも作れる：`decay --estimate --from … --to … --official`（正式版を作り直したいときは新しい版になる。
  既存の版は消さない・変えない）
- 自動にする理由：利用者が日々の操作をしない運用（autorun）で、期間の区切りが spec で決まっているため。
  手で作った版との違いは status だけ

### 2.6 再現する実測値（brief、12/24〜26）

買い 30 件：r 中央値 −66.2%、EV_T5 中央値 1.89（brief は 1.90。実値 1.8945 の丸め）→ EV_final 中央値 0.63、保持 3/30。
候補 262 件（263 行のうち確定オッズ欠測 1：202612251509 の 5 号艇）：r 中央値 −66.8%、保持 31/262。
候補のオッズ帯の r 中央値：1〜2 −22.2%・2〜5 −43.1%・5〜10 −61.5%・10〜20 −69.1%・20〜50 −79.8%。
12/26 の候補 79 件：T-2 → 確定の r 中央値 −33.3%。

### 2.7 選別（シャドー並行採点の前半）

日 D の bets_log の各レース・各モデルで 1 行（選ばなかったレースも boat=null で書く）：

- 規則はその行の `rules_json` の ev_min・p_min・odds_max（本判定と同じ。config は読まない）
- 対象（universe）：今の判定の probs があれば `all`＝probs の priced の全艇（p\* と T-5 オッズのある艇。役の艇は 2.1 の
  とおり bets_log の値）。無ければ `candidate`＝役の艇だけ（無ければ空）
- 時点の検査：締切（date + close_time）が無ければ `no_close_time`、rules_json が読めなければ `no_rules`、
  T-5 の取得時刻（probs の odds_at、無ければ odds_t5 の fetched_at の最大、無ければ decided_at）か decided_at が
  締切以後なら `late`。どれも選ばない（boat=null、excluded に理由）
- 資格：p\* ≥ p_min、1 < T-5 ≤ odds_max（本判定と同じ。Decimal で比べる）
- **M0**：EV_T5 ≥ ev_min の中で (EV_T5, p\*, −艇) が最大（`betting._select_from_valid_runners` と同じ規則。Decimal）
- **M1・M2**（版ごと）：EV_hat = EV_T5 × exp(l̂)（float）。EV_hat ≥ ev_min の中で (EV_hat, p\*, −艇) が最大
- 書き方：`select/<D>.parquet` に、まだ無い (race_id, model, param_version) の行だけ足す。**書いた行は変えない**
  （後から足された版・後から記録されたレースは足す）。M0 の param_version は 0
- 入力は bets_log・odds_t5・probs だけ（関数の引数に確定オッズ・成績を渡さない＝構造で漏れを防ぐ）

### 2.8 採点（後半）

- 精算済みの日 D について、`select/<D>` の boat のある行に確定オッズ・成績を結合して `scored/<D>.parquet` を作り直す（派生）
- 行の状態（`score_state`）：`stale`（select の decided_at が今の bets_log の decided_at と違う＝後で `--race` をやり直した）・
  `canceled`・`tokubarai`・`final_missing`（確定オッズ無し・0.0。欠場を含む）・`no_outcome`・`scored`
- `scored` の行：final_odds・EV_final・r・l・keep（EV_final ≥ 1.0）。成績のある行（canceled・tokubarai を含む）：
  result（hit/lose/refund）と payout_per100（100 円を賭けたときの払戻。`backtest.resolve_win_payout_yen(100, …)`。
  特払い 70、中止・K/F/L は返還 100）

### 2.9 集計（summary）

- 版ごとに、**推定期間内**（est_from〜est_to）と**推定期間後**（est_to の翌日以降の精算済みの日）の 2 つの期間で、
  M0・M1(v)・M2(v) を同じ日の集合で集計する
- 指標（モデル × 期間）：レース数、選別数、採点数、平均 EV_T5、平均 EV_hat（M0 は EV_T5）、平均・中央値 EV_final、保持率、
  r の中央値、実現回収率（Σ payout_per100 ÷ (100 × 成績のある選別数)、参考）、的中数、
  キャリブレーション（平均 EV_final ÷ 平均 EV_hat）、l − l̂ の中央値、欠測（判定時の入力の欠け＝universe candidate・
  late・no_close_time・no_rules のレース（M1/M2 だけ。M0 は late 等だけ）、final_missing、stale）と欠測率
  （(入力の欠け + final_missing + stale) ÷ レース数）
- 整合：probs のあるレースで M0 の艇が bets_log の役の艇と一致しない件数（0 のはず。本判定の再現の検査）
- 昇格条件（案、spec に記録。2.10）の判定を、版 × M1/M2 で出す。暫定版は「参考」と書く
- 主の版：正式版があれば最新の正式版、無ければ最新の暫定版
- `summary.json`（全部）と `summary.txt`（人が読む）。`--update` の標準出力（autorun のログに入る）は数行の要約

### 2.10 昇格条件（案。spec・ROADMAP に記録するだけで、判定はゲート 2 評価後のゲート 2b で利用者が行う）

正式版の推定期間後（ゲート 2 の後の期間と同じ日から）で、M1・M2 それぞれ：
1. 選別の平均 EV_final が M0 を超え、かつ 1.05 以上
2. 選別の件数が 100 以上
3. キャリブレーション（平均 EV_final ÷ 平均 EV_hat）が 0.90 以上 1.10 以下（**数値は本 plan の仮決め**。要判断に挙げる）
4. 選別の件数が同じ期間の M0 の 3 割以上
5. 欠測率 2% 未満

## 3. autorun の段

- `KIND_DECAY = "decay"`、`child_args` → `["decay", "--update", "--config", <path>]`、`CHILD_TIMEOUT_SEC = 600`
- `run_day`：`day.status() → day.weekly() → day.snap_final() → day.decay()` → `day.snap_report()` → `day.summary()`。
  `decay()` は weekly と同じ条件（打ち切り・STOP の日は動かない）。`shadow/decay/STOP` があれば
  「シャドー採点は止めてある: <path>」の 1 行で飛ばす。子は `check_stop=False`。終了コード ≠ 0・タイムアウトは
  「シャドー採点（decay --update）が失敗（…）：本判定には影響しない」の 1 行（`log.line`。`log.anomaly` にしない）。
  例外は受けて 1 行。終了 2 でもその日を打ち切らない（`_usage_abort` を通さない）
- `run_day(…, decay: bool = True)` を足す（False ならこの段を飛ばす。テストの比較用。既定は True）
- `--plan` の表示は変えない

## 4. 受入基準と確かめ方

| # | 受入基準 | 確かめ方 |
|---|---|---|
| C1 | 本判定の記録・表示・終了コードが不変：`decay` の全コマンドの前後で bets_log・odds_t5・probs・snapshots・final・weekly・prepared のファイルのバイトが同じ。本判定のモジュールに差分なし | 性質（合成データで hash 前後）・差分（`git diff --stat` で today/betting/betslog/backtest/shadow/weekly/config/config.example が 0） |
| C2 | autorun：decay の段の有無で、それより前の子の並び・引数・時刻、ログの `[異常]` 行、終了コード、`まとめ:` の行（最後の行）が同じ。段は status・週次・最後のスナップショットの後に 1 回。失敗（終了 1・2・タイムアウト・例外）でも同じで、`[異常]` を増やさない。STOP で飛ばす。打ち切り・STOP の日は動かない | E2E（偽の runner・時計。`run_day(decay=False)` と比べる） |
| C3 | 漏れなし：選別は確定オッズ・成績を入力にしない（確定オッズ・成績のファイルを変えても select の行が同じ）。T-5 の取得時刻か判定時刻が締切以後のレースは `late` で選ばない | 性質・単体 |
| C4 | M0 の艇は本判定の候補（bets_log の役の艇）と一致する（probs のあるレース）。M1・M2 は EV_hat の規則どおり | 単体（合成）・実データ（12/26〜27 の不一致 0） |
| C5 | 推定：M1 は候補の l の中央値、M2 は 12 セルの縮小（K=20、空のセルは全体）。版の JSON に版数・状態・期間・件数・帯・K が入る | 単体 |
| C6 | 凍結：既存の版は `--update`・`--estimate`・`--report` で変わらない（バイト・mtime）。`--estimate` は次の版数で書く。同じ版のファイルがあれば書かない。select の行に param_version が残り、書いた select の行は次の `--update` で変わらない | 性質・E2E |
| C7 | 正式版の自動作成：測定期間の全日が精算済みになった最初の `--update` で official を 1 回だけ作る。足りなければ作らず理由を出す。50 件未満なら日単位で延ばす | E2E（合成の日付で） |
| C8 | 採点：scored の状態・EV_final・r・l・keep・払戻（特払い 70・中止返還）が 2.8 のとおり。stale の検出 | 単体 |
| C9 | 集計：版ごとに推定期間内・後で M0・M1・M2 を同じ日の集合で集計。指標・欠測率・整合・昇格条件の判定が 2.9・2.10 のとおり | 単体・E2E |
| C10 | 分布レポート：3 母集団・層・除外件数。12/24〜26 の実データで 2.6 の値を再現 | 実データのテスト（`tests/fixtures/real/decay/`、無ければ skip）＋本体の実行（logs/） |
| C11 | CLI：`decay --report/--estimate/--update/--status` の終了コード・出力。`--status` は何も書かない・当日の記録を読まない。`--report` の既定の期間に今日を含めない。STOP があれば `--update` は書かずに 0 | E2E |
| C12 | spec・ROADMAP：シャドー補正の位置づけ、置き場、凍結の運用（暫定版・正式版の段取り）、昇格条件（案）、autorun の段、戻し方 | 差分（評価役が読む） |
| C13 | 検証ゲート：ruff 2 本・pytest 全体が緑（basetemp 回避策） | 動かす |
| C14 | 反映：本番ツリーで当日の `まとめ:` の後に squash merge → ゲート → 保護ファイル・当日記録の hash 前後一致 → v1 作成 → `decay --update`・`--status` → 翌日の autorun で段が動く（実データの確認は翌日のログ） | 動かす（本体） |

## 5. work-item

| W | 内容 | ファイル | risk | 依存 |
|---|---|---|---|---|
| W0 | 受入テスト（C1〜C11 の性質・単体・E2E、実データのテストは skip つき）。赤を確かめる | `tests/test_decay.py`・`tests/test_decay_cli.py`・`tests/test_autorun_decay.py`・`tests/test_decay_real.py`・`tests/decay_helpers.py` | high | — |
| W1 | `boatev/decay.py` の純粋な中核：観測・除外・帯・分布・推定・l̂・選別・採点・集計・昇格条件・テキスト | `boatev/decay.py` | mid | W0 |
| W2 | `decay.py` の入出力とコマンド：日の記録の読み込み、params の検査・書き込み（凍結）、select の書き足し、scored・summary の書き直し、正式版の自動作成、ロック・STOP、`run_report/run_estimate/run_update/run_status`、`cli.py` の `decay` | `boatev/decay.py`・`boatev/cli.py` | high | W1 |
| W3 | autorun の段（3 節） | `boatev/autorun.py` | high | W0（W1・W2 と並行可：偽の runner で試す） |
| W4 | spec・ROADMAP（C12） | `docs/spec.md`・`.claude/loop/ROADMAP.md` | low | — |

本体：実データでの再現（tools/、logs/）、全体の検証、反映（C14）、report.md・vault-notes.md。

## 6. 仮決め（取り消しやすい。report の要判断に挙げる）

1. 帯（M2：EV 1.5・2.0、オッズ 5・10・20）と K = 20（2.4）
2. 正式版は自動で作る（2.5）。手動のコマンドも残す
3. 全艇の母集団で M1/M2 にかける（probs のあるレース）。probs の無いレースは役の艇だけ
4. 選別は 1 レース 1 艇（本判定と同じ）。M1/M2 の資格は p_min・odds_max（T-5）が本判定と同じで、EV だけ EV_hat
5. 昇格条件 3 のキャリブレーションの範囲 0.90〜1.10、欠測率の定義（2.9）
6. 失敗は `[異常]` にしない（s26 のスナップショットと同じ。週次は `[異常]`）
7. コマンド名 `boatev decay`、置き場 `data/today/shadow/decay/`

## 7. 反映の手順（本体）

1. 当日の autorun の `まとめ:` を確かめる（12/27 は 20:43:19 に済み）。次の 05:40 より前に終える。間に合わなければ
   12/28 の `まとめ:` の後
2. 本番ツリーで worktree のブランチを squash merge → ruff 2 本・pytest → 保護ファイルと `data/today/` の既存ファイルの hash 前後
3. `tests/fixtures/real/decay/` を本番ツリーにも置く（git 外）
4. `boatev decay --estimate --from 2026-12-24 --to 2026-12-26`（v1 暫定）→ `decay --update` → `decay --status` → `autorun --plan`
5. コミット・push。翌日の autorun のログで段が動いたことを確かめるのは利用者（または次のセッション）
6. 戻し方：`data/today/shadow/decay/STOP` でこの段だけ止める。全部戻すときは `まとめ:` の後に `git revert`。
   `shadow/decay/` は本判定・週次・スナップショットから読まれないので、残しても消しても影響しない
