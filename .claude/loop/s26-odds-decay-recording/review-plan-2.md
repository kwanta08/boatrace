VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

対象：plan.md revision 2。コードは worktree `C:/Users/81901/boatev-s26-wt`（aeb72c0）、ツールは `tools/replay_check.py`・`tools/snap_prod.py`、ログは `logs/replay-old-1〜4.txt` を読んだ。テスト・ツールは自分では実行していない。

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| C1 全艇の記録＋版数 | W1 | test_shadow（run_race の各場面） | 可 |
| C2 買い・候補艇の値が bets_log と一致 | W1 | test_shadow、replay_check `--expect-shadow` | 可 |
| C3 確定オッズの全艇結合 | W1 | test_shadow（精算の結合） | 可 |
| C4 T-10・T-2 の取得と理由つき欠測 | W2・W3 | test_snapshot、test_autorun 追加 | 可 |
| C5 時刻の順序と検査 | W1・W2 | test_snapshot、`check_order` | 可 |
| C6 on/off で本判定が同じ | W3 | test_autorun（STOP 3 場面・打ち切り 2 場面・遅い起動・タイムアウト・乱数。status・weekly の開始時刻とログの最後の行も比べる） | 可 |
| C7 失敗の注入 | W1・W3 | test_shadow（標準出力の全文も）、test_autorun（例外の注入 4 場面） | 可 |
| C8 リプレイ一致 | W1 | 合成のリプレイ（行と標準出力）、replay_check（旧と新の行・odds_t5・標準出力） | 可 |
| C9 直列・3 秒 | W2・W3 | test_snapshot（失敗の全経路で最後の待ち）、test_autorun、止めた本物の子の後のロック | 可 |
| C10 既存の記録・models・config を変えない | 反映の手順 | sha256・差分 | 可 |

## 指摘
なし。

## 確認できなかったこと
- 旧コードの再生で本番と違った 2 行（12/24 徳山 7R・11R の p_model・p_final・ev・kelly_f）の原因 — `logs/replay-old-4.txt` で 172 行中 170 行一致・判定は同じ、までは読んだ。「processed の races・entries が翌朝の parse で上書きされた」という説明は裏を取っていない。C8 は旧と新を同じ入力で比べるので plan の検証は成り立つが、report には「本番の行との一致は 170/172、2 行は入力の違い」とそのまま書くこと
- `logs/replay-old-3.txt` の WinError 32（一時フォルダで `os.replace` が他のプロセスにつかまって `--race` が終了 1）— 本番の `data/today/` でも、bets_log・odds_t5 を別のプロセスが読んでいる間は同じことが起きうる。新しい読み手（スナップショットの子の odds_t5 の読み、autorun の `day_report`）は子が 1 本ずつなので本判定の書き込みとは重ならない、と plan の規則 3 から読んだ。手で動かすツール（リプレイ・砂場）が本番の `data/today/` を直接読まないこと（`snap_prod.py` の写しだけを使う）は plan 4 節に書いてあるが、守られたかは作業の記録で確かめること。12/25 の autorun のログには 09:20 時点で `[異常]` の行は無い
- replay_check の WinError 32 のやり直し（185–194 行）は、失敗した回が bets_log を書いていないことを前提にしている — `today.py` 1518–1519 は odds_t5 を先に書くので、odds_t5 だけ書かれてやり直す場合がある。再生では同じ行で置き換わるので結果は同じと読んだ
- 規則 8 の「レースの途中のスナップショットの子の最中に STOP」の場面は off の側にスナップショットの子が無いので、同じ時刻に STOP を置く台本の作り方は W0 の実装で確かめる
- 締切 10 分前・2 分前のオッズページが `parse_odds_page` に通ること — 保存済みのページは見ていない（通らなければ `parse_error` の欠測で、本判定には影響しない）
- s25 の `test_main_records_unchanged` が `shadow/` の追加後も通るか — テスト本体は読んでいない
- 試算（`tools/sim_coverage.py`）は再実行していない

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| 1. 最後の段で STOP を拾うと終了コードと最後の行が変わる | 解消 | 2.5 規則 8（`day.stopped` を立てる場所は今と同じ、スナップショットの子は `check_stop=False`、窓までの待ちは別の待ち、最後の段は残りをやめるだけ）。C6 と W0（122 行）に STOP 3 場面・打ち切り・遅い起動を足し、status・weekly の開始時刻とログの最後の行を比べる。`autorun.py` 287 行の確認が本判定の子の前に必ず通るので、本判定の並びは off と同じになる |
| 2. autorun の中のスナップショットの処理に例外の囲いが無い | 解消 | 2.5 規則 9（すべて囲う、例外ならその日の残りをやめる、pending の状態は読むだけ）。W0（124 行）に壊れた表・runner の例外・`record_snapshot`・`day_report`・予定の組み立ての例外 |
| 3. 表示を変えない検証が無い | 解消 | C7・C8 に標準出力を追加、W0（114–117 行）で `[記録拡張]` の行を除く全文の一致（`--settle` も）、`replay_check.py` 203–213 行が行・odds_t5・標準出力を signature に書く |
| 4. W2 の risk が mid | 解消 | W2 を high・opus/medium、test_snapshot（119 行）に失敗の全経路の最後の待ち・取得後の検査はロックの中・Ctrl-C |
