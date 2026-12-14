# review-plan-1（plan-reviewer、model fable、plan revision 1 に対して）

VERDICT: REVISE
BLOCKER: 1 / MAJOR: 2

（コードを読んだだけの評価。plan が前提にしている関数・テスト・フィクスチャは実在を確認済み、とのこと）

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| 1a 判定は上限・損切りを外した仮想資金 | W1 | test_uncapped_strategy_ignores_monthly_cap_and_daily_stop ほか 3 本 | 部分的（MAJOR 1） |
| 1b 上限ありは参考として併記 | W1 | test_gate1_record_has_reference_capped_metrics、test_report_marks_judged_and_reference_strategies | 可 |
| 1c 上限外しが運用側に漏れない | W1・W4 | test_uncapped_path_not_exposed_by_betting_or_config、test_race_respects_monthly_cap ほか | 可（valid でも計算する仮決め 2 は妥当） |
| 1d 一度だけ実行は s10 のまま | W1 | 既存 7 本 | 可 |
| 2 --prepare | W2・W6 | test_prepare_* ほか | 可（LZH の連続起動は BLOCKER に付記） |
| 3 --race | W4・W6 | test_race_* | 不可（BLOCKER：起動をまたぐ 3 秒間隔の強制とテストが無い） |
| 4 bets_log と月予算の消化状況 | W3・W4・W6 | test_betslog.py::* ほか | 部分的（MAJOR 2） |
| 5 翌日の照合 | W5・W6 | test_settle_* ほか | 可 |

## 指摘

### [BLOCKER] today --race を続けて起動すると、ページ取得の 3 秒間隔がコードで守られない
- 該当: plan §2-8、§3、W4 の test_race_fetches_each_page_once_with_interval
- 理由: RateLimiter の _last_start はプロセス内だけで初回は待たない（boatev/fetch.py 114・118 行）。run_race ごとに Fetcher を作る。fetch_lock は同時実行を止めるだけ。--race はレースごとに起動し、締切が重なるのは普通。ROADMAP s01 も「間隔の強制はプロセス内だけなので、コマンドを繰り返し呼ぶ形にしない」と申し送っている
- 示し方: 共有の偽時計で run_race(01,5) の直後 0.5 秒進めて run_race(12,3) → 開始時刻 t, t+3, t+3.5（差 0.5 秒）
- 選択肢: (a) 最後のページ要求の開始から間隔が経つまで page ロックを保持してから解放 (b) 最後の開始時刻をロック配下のファイルに残し次の起動で不足分を待つ。どちらでも「連続 2 回の run_race の全要求の開始間隔が 3.0 秒以上」のテストを足す
- 付記: --settle（前日）→ --prepare を続けると LZH 2 秒も起動間で守られず、B/K(D−1) を 2 回ずつ取り直す（download.py 124〜134 行）

### [MAJOR 1] ゲート 1 の一度きりの実行で、仮想資金が黙って 10,000 円になる
- 該当: plan §2-3、W1 の --virtual-bankroll と _simulate_uncapped_strategy
- 理由: 決定の理由は「負けが続くとベットが止まり回収率推定に偏りが入る」のを外すこと（ROADMAP 211 行）。上限なし戦略は補充なしの仮想資金に 2% 上限と 100 円切り捨てを残すので、資金が 5,000 円を割ると以後 0 件になる。取り返せないテスト期間の実行で省略時 10,000 円が無確認で通る
- 示し方: betting.py 458〜469 行。資金 4,900 円なら 2% は 98 円 → 賭け金 0。資金 10,000・EV 1.10・オッズ 5.0 ならケリー額 62 円で見送り。件数が止まることを検出するテストも表示も無い
- 選択肢: --period test では --virtual-bankroll を必須に（何も読む前に終了 2）／上限なし戦略の見送り件数（below_min_unit）と最後に賭けた日を valid のレポートとゲート 1 記録に出す／固定の仮想資金（複利なし）にする。いずれもテストを足す

### [MAJOR 2] 予算状態を「全期間の bets_log を今の設定で再生」して作ると、設定変更で today が動かなくなる
- 該当: plan §2-10・§2-11、W3 の budget_state と test_budget_state_config_mismatch_raises
- 理由（設定変更）: apply_bet は過去の行にも今の bet_cap_yen・unit_yen・月上限・損切り閾値を当てて ValueError（betting.py 637〜659 行）。bets_log は消せないので設定を戻す以外に復旧手段が無い。monthly_yen を下げる・1 点上限を下げる現実的な変更がそのまま停止条件になる
- 理由（資金）: 資金は BudgetState.initial(rules) の 10,000 円固定で指定・補充の口が無く、月替わりでも戻らない（advance_date 504〜519 行）。通算 5,000 円負けると翌月以降も全レースが below_min_unit。仮決めにも要判断にも出ていない
- 示し方: 前月に推奨累計 10,000 円の bets_log がある状態で monthly_yen: 5000 → 前月の行で ValueError。通算損益 −5,100 円で decide_bet → SKIP_BELOW_MIN_UNIT
- 選択肢: 過去の行は検証せず集計（当月の推奨累計、当日の損益、資金 = 初期 + Σ(払戻 − 賭け金)）し上限は判定時だけ掛ける／判定時のルールと資金を行に残す（列は記録が溜まる前に決める）。資金の初期値と補充の扱いを仮決めと要判断に書き、「通算損失 5,000 円超」のテストを足す

## 確認できなかったこと
- 締切前のオッズページの形 — parse_odds_page は p.tab4_time がちょうど 1 個を要求（parse_pages.py 201〜204 行）。実サンプルはすべて締切後。形が違えば --race は毎回終了 1。report の「未実施」に含めるべき
- 当日の直前情報ページの気象の時点表記 — _AS_OF（parse_pages.py 29 行）と _page_before_close（features.py 202〜213 行）が受ける形か不明。受けなければ風の特徴量が全レース null
- K(D−1) が朝の --prepare までに公開されるか — 実測なし
- 1 着なしのレース（不成立など）の照合 — backtest は no_winner を除いてから払戻を解決（train.py 62・175 行）。plan §2-14 は「結果あり・単勝払戻なし・中止でない」を決めておらず、外れとして精算される
- backtest_report.py の全体 — 行数 4→5、24→30 の影響範囲は未確認

## 本体による根拠の確認（2026-12-14）
- BLOCKER：boatev/fetch.py 114〜124 行で _last_start はインスタンス変数・初回は待たないことを確認。事実どおり
- MAJOR 1：betting.py 458〜469 行（cap_frac = bankroll × 0.02、unit で切り捨て）を確認。事実どおり
- MAJOR 2：betting.py 637〜659 行（apply_bet の bet_cap・unit・月上限の検証）、504〜519 行（advance_date は bankroll を変えない）を確認。事実どおり
- 追加で確認した制約：タスクスケジューラ BoatEvFetchLong は State=Running で、このリポジトリの venv の `boatev.exe odds --from 2024-07-01 --to 2026-12-08`（2026-12-12 16:47 開始）を実行中。次の段 `beforeinfo` は新しいプロセスで cli・config・fetch・pages・pagefetch・schedule・lzh を読み込むので、これらのモジュール（cli を除く）はこのフェーズで変えない
