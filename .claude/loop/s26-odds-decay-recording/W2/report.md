STATUS: DONE（W2 implementer opus/medium。返事の全文から本体が写した）

## 変更（worktree）
- boatev/snapshot.py（新規）：run_snapshot（plan 2.4 の手順 1〜6）。引数・role（exec 以外は取得前に 2、shadow も作らない）→ 締切は当日の processed の races（無ければ no_race / no_close_time）→ ok が既にあれば要求なしで 0、締切後は after_close、T-10 で T-5 済みは after_t5（要求なし）→ fetch.fetch_lock(data_dir,"page")（モジュールの属性、取れなければ busy）→ 直後に today._page_interval 待ち → Fetcher.from_config(...).get_page でオッズページ 1 回 → http_error・http_status・bad_page・save_error・parse_error・closed → ロックの中で after_close・after_t5・before_t5 の検査 → finally で最後の応答から間隔を待って放す（Ctrl-C は待たずに 130、行も書かない）→ ロックを放した後に shadow.record_snapshot で艇 1〜6。bets_log・odds_t5・probs は読むだけ、data/today/pages/ は使わない。終了 0 書いた・既にある / 1 書けない・入力を読めない / 2 / 130
  - 追記への対応：find_t5（odds_t5 の fetched_at → probs の odds_at → bets_log の行（decided_at を上限））。t5_violation は分からない側を違反に（T-10 で bets_log にしか証拠が無ければ after_t5、T-2 で取得が decided_at 以前なら before_t5）。probs が読めなければ bets_log へ。odds_t5・bets_log が読めなければ取得前は終了 1、取得後は行を書かずに終了 1
- boatev/cli.py：today --snapshot JCD R LABEL（排他、JCD・R は --race と同じ検査、LABEL は T-10/T-2、--date は 2 で標準エラーに --date）。--date の誤りの文言を「（--prepare・--race・--snapshot は常に当日）」に
- tests/test_snapshot_extra.py（新規、9 件）：find_t5 の順、probs が読めないとき bets_log へ、全艇 0.0 のレースで T-10 が要求なしで after_t5、取得の間に bets_log が書かれたら after_t5、T-2 の before_t5 / ok

## 検証（implementer）
- ruff 2 本緑（418 files）。pytest 58 failed, 1636 passed, 65 skipped。赤は W3 の範囲（test_autorun の s26 追加分・test_cli_autorun_enables_snapshots）だけ

## 仮決めした点
1. page_file はファイル名だけ
2. 取得前に races・snapshots・odds_t5・bets_log が読めないときは行を書かずに終了 1（autorun 側で child_error）。取得後に順序を確かめられないときも同じ
3. 欠測同士で既に行があるときも終了 0
4. 行の書き込みは page ロックを放した後、検査はロックの中
5. 予期しない例外は握りつぶさない（finally の待ちは効く、トレースバックで 1）
6. T-10 は bets_log の行があれば必ず違反

## 確認できなかったこと
- unlisted はテストで通していない。本番の公式サイトでは動かしていない（決まりどおり）
