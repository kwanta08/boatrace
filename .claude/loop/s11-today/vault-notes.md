# Vault 記録の下書き（s11-today、2026-12-14）

このPC（実行PC、DESKTOP-76T1CQK）の Vault には `projects/` が無いため、リポジトリ外への変更を避けてここに下書きを置く（s02〜s10 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する。ADR 番号は s10 の 0019〜0021 の続きを仮に振った（転記時に Vault 側の最新番号を確かめて振り直す）。秘密情報・選手名・実 ID は含まない。

---

## ADR 0022 — ゲート 1 は backtest の中だけの「上限なし戦略」で判定し、月 1 万円上限ありは参考として併記する

- status: accepted / date: 2026-12-14 / task: s11-today
- 文脈：月予算 1 万円・100 円単位ではテスト期間 12 か月で最大 1,200 件しか賭けられず、ゲート 1 の「ベット 1,000 件以上」とほぼ両立しない。2026-12-14 に利用者が「判定は月予算上限を外した仮想資金で、3 条件はそのまま、上限ありは参考併記」と決めた。一方 `config.py` と `betting.py` は月 1 万円を二重に強制しており、運用（today）でこれを外せてはいけない
- 決定：
  - backtest に新しい戦略 `model_blend_uncapped` を足す。同じ p*・同じ `betting.select_candidate`・同じ `compute_stake_yen`（`remaining_monthly_yen` を渡さない）・同じ実払戻規則で、月予算上限と日次損切りだけを外し、仮想資金を払戻で増減させる。ゲート 1 はこれで判定し、上限ありの `model_blend` は記録（`boatev.gate1/2` の `reference_capped`）とレポートに参考として出す
  - `betting.py`・`config.py` は変えない（today から上限外しに到達する口を作らない）
  - 仮想資金の初期額 `--virtual-bankroll` はテスト期間で必須（既定値なし、1 件も賭けられない額は拒否）。見送り理由の件数 `skip_counts` と `last_bet_date` を出し、資金の仕組みで件数が止まったことを見えるようにする
- 却下した案：(a) `model_blend` 自体を上限なしにする（上限ありの参考値が消え、運用と同じ経路の数値が残らない）(b) `BettingRules` に上限外しのフラグを足す（today や設定から誤って使える口になる）(c) 仮想資金に既定値（10,000 円）を置く（一度きりの実行で、1 点上限 2% が 100 円を割る小さな資金が黙って使われ、件数が止まって判定に偏りが入る）
- 覆す条件：ゲート 2 で実予算のベット頻度が判定に要ると分かったとき、または資金管理込みの評価を判定に戻すと利用者が決めたとき

## ADR 0023 — 当日の運用データは `data/today/` に分け、長期取得の保存先・処理済みテーブルと混ぜない

- status: accepted / date: 2026-12-14 / task: s11-today
- 文脈：`--race` が締切前に取るページ（直前情報・オッズ）と、締切 5 分前オッズ（T-5）、bets_log は取り直せない記録。長期取得の保存先 `data/raw/pages/{odds,beforeinfo}/` に締切前のページを置くと、`boatev odds` が「保存済み」として確定オッズを取らなくなり、`pageparse` は締切時オッズでないページをその日のエラーにする。また `pageparse` は `data/processed/odds_win/<日>.parquet` を日単位で上書きするので、同じファイルに T-5 の行を入れると消える
- 決定：`data/today/pages/{beforeinfo,odds}/<日>/<jcd>_<rno>_<HHMMSS>.html`、`data/today/odds_t5/<日>.parquet`（odds_win と同じ列、`snapshot="T-5"`）、`data/today/bets_log/<日>.parquet`（1 行 = 1 レースの判定、見送りは boat が null）、`data/today/prepared/<日>/`、ロックは `data/today/.locks/`。書き込みは検証 → 一時ファイル → fsync → `os.replace`
- 却下した案：(a) 長期取得の保存先に置く（上の衝突）(b) spec のデータ仕様どおり odds_win に T-5 を入れる（pageparse の日単位の上書きで消える）(c) bets_log を spec どおり (race_id, boat) のキーにする（見送りを記録できない）
- 既知の差：`docs/spec.md` のデータ仕様は「odds_win に T-5」「bets_log のキーは race_id, boat」のまま（反映は利用者の判断）
- 覆す条件：pageparse が T-5 と final を同じファイルで保持できるようになったとき

## ADR 0024 — today の予算の状態は当月の bets_log から再生し、過去の行は今のルールで検証し直さない

- status: accepted / date: 2026-12-14 / task: s11-today
- 文脈：today は 1 レースずつ別の起動で判定するので、月の推奨累計・当日の損益・日次損切りを毎回 bets_log から作り直す必要がある。全期間を今のルールで `apply_bet` し直す形は、設定（`bet_cap_yen`・`monthly_yen`）を途中で変えると過去の行が検査で落ちて today 全体が止まり、資金も戻らない（plan 評価 R1 の MAJOR）
- 決定：当月の行だけを (date, decided_at) の順に `betting.advance_date` → 推奨累計に stake を足す（`apply_bet` は通さない）→ 買いの行は `settle_bet`（未精算は払戻 0 ＝損失とみなす）と進める。資金は月ごとに実効月予算から始める。実購入累計が推奨累計を超えていれば判定前に置き換える（安全柵）。上限・単位・停止の検査は今の判定にだけ掛ける。行には判定時の資金と `rules_json` を残す
- 却下した案：(a) 全期間を今のルールで再生（設定変更に弱い）(b) 状態を別ファイルに持つ（bets_log と食い違ったときの正が二つになる）(c) 未精算を 0 損益とみなす（当日の結果はシステムが翌日まで知らないので、日次損切りが効かない）
- 既知の影響：当日中は資金が減るので、資金 10,000 円では 1 本目 200 円・2 本目以降 100 円に落ちる。backtest（すぐ精算）とは件数と賭け金の分布が違う（ゲート 2 の比べ方は要判断）
- 覆す条件：前月までの損益を持ち越すと決めたとき（初期資金だけを変える）、または当日中の結果を取り込むようにしたとき

## ADR 0025 — 起動をまたぐアクセス間隔は「ロックを取った直後と放す前に間隔ぶん待つ」で守る

- status: accepted / date: 2026-12-14 / task: s11-today
- 文脈：RateLimiter はプロセスの中だけなので、`today --race` を続けて起動したり、長期の `odds`・`beforeinfo` の直後に起動したりすると、プロセスをまたいだ 2 件の要求の間隔が 3 秒を割りうる（plan 評価 R1 の BLOCKER）。LZH も `--settle` → `--prepare` で同じ
- 決定：取得のロック（page・lzh）の保持者は必ず 1 つなので、ロックを取った直後に間隔ぶん待ってから最初の要求を出し、最後の応答の後も間隔ぶん待ってから放す。成功・HTTP エラー・パースエラー・例外のどれで終わるときも待つ（Ctrl-C のときだけ待たない）。`download.run_download(pace_edges=True)`（既定 False で従来どおり）と `today.run_race`。偽の時計と sleep を共有して、連続起動・他の取得の後の起動で全要求の間隔をテストで確かめる
- 却下した案：(a) 最後の要求時刻をファイルに残して次の起動が読む（`fetch.py` の変更が要り、実行中の長期取得が次の段で読むモジュールを変えることになる）(b) 片端だけ待つ（待たずに始める長期取得との間隔が守れない）
- 覆す条件：長期取得の後に `fetch.py` を変えられるようになり、共有の最終アクセス時刻を持てるようになったとき

## ADR 0026 — 翌日の照合で精算できない行は推測せず未精算で残し、理由を書く

- status: accepted / date: 2026-12-14 / task: s11-today
- 文脈：成績 K に結果が無い、1 着が無い（不成立など）、買った艇の成績行が無い、1 着なのに単勝払戻が無い、といった行を外れや返還に寄せると、収支と回収率が黙って歪む。不成立の返還の表記は実データで未確認
- 決定：`settle_rows` は `backtest.resolve_win_payout_yen` を推奨額と実購入額の 2 回使い、精算できない行は精算の列を null に戻して `unsettled_reason`（`no_results`・`no_winner`・`no_result_row`・`no_payout`）を書き、`--settle` は終了 1（再実行で精算できる）。中止（`races.canceled`）は成績行が無くても返還。的中の行には必ず `win_payout_per100` を書く（`--record` の払戻の再計算がこれだけを見る）
- 却下した案：(a) 1 着が無いレースを返還とみなす（実データの表記が未確認）(b) 払戻が欠けた的中を 0 円の外れにする（backtest は同じ状況を `BacktestDataError` にしている）
- 既知の欠落：恒久的に精算できない行を手動で確定する口が無い（毎回終了 1、`--status` に月末まで出る）
- 覆す条件：実データの K で不成立・特払の表記を確かめ、規則が決まったとき

## Gotcha — 実行中の長期取得が次の段で読むモジュールが、編集の途中で数秒 import できなくなる

- 症状：`boatev/cli.py` を Edit で少しずつ変えたとき、最初の Edit で `_TWO_DIGITS = re.compile(...)` を入れ、次の Edit で `import re` を足したため、その間の数秒 `import boatev.cli` が NameError になった。もしその瞬間にタスクスケジューラの長期取得（BoatEvFetchLong）が次の段（`boatev beforeinfo`）を新しいプロセスで起動していたら、その段は落ちる（今回は同じ `odds` プロセスが実行中のままで影響なし）
- 再現条件：venv に editable install したパッケージを、そのパッケージを読む長時間のジョブが段ごとに新しいプロセスを起動している最中に編集する
- 原因：Edit は 1 回ごとにファイルを書くので、複数の Edit からなる変更の途中の状態がディスクに出る
- 対処：新しい名前の定義と、それが使う import を同じ Edit に入れる（各 Edit の後に `python -c "import boatev.cli"`）。変更が大きければ別ファイルで完成させてから 1 回で置き換える。実行中のジョブが次に読むモジュール（今回は `__init__`・`cli`・`config`・`fetch`・`pages`・`pagefetch`・`schedule`・`lzh`）を plan の制約に書き、`cli.py` 以外は変えない
- 次回最初に見る場所：タスクスケジューラの BoatEvFetchLong の状態と、`Get-CimInstance Win32_Process` の boatev のプロセス（起動時刻が変わっていないか）

## Gotcha — `ruff format --check .` の件数が、コードを変えていないのに増える

- 症状：`ruff format --check .` の「N files already formatted」が、評価ファイルを書くたびに 1 ずつ増える（191 → 211）
- 再現条件：ruff 0.17.2 で、リポジトリに `.md` が増えたとき
- 原因：ruff 0.17 は Markdown も format の対象に数える（`.claude/loop/` の記録も含む）
- 対処：件数の変化はコードの変化ではない。逆に、`.claude/loop/` の Markdown が ruff の形に合わないと検証ゲートが赤くなるので、記録を書いたら `ruff format --check <ファイル>` を通す
- 次回最初に見る場所：`ruff format --check -v .` の出力の拡張子

## Gotcha — Windows で `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が 1 回だけ PermissionError で落ちる

- 症状：全スイートの 1 回目で `os.replace` が `PermissionError: [WinError 5]` で 1 件落ち、単独でも全体でも再実行では緑
- 再現条件：Windows、全スイートを続けて走らせたとき（ウイルス対策や検索インデクサが一時ファイルを掴んでいると見ている。未確定）
- 原因：未確定（`lzh.py` は無変更）
- 対処：1 回だけなら再実行で確かめる。繰り返すなら `os.replace` に短い再試行を入れるかを検討する（`lzh.py` は長期取得が読むので、長期取得の後に）
- 次回最初に見る場所：失敗したテストの basetemp の中のファイルと、その時刻に動いていたプロセス

## session 2026-12-14（実行PC）— s11-today

- フェーズ 11（`today`）とゲート 1 判定の月予算上限外しを完了。`boatev/betslog.py`（新規）、`boatev/today.py`（prepare・race・record・status・settle）、`boatev today` CLI、backtest の上限なし戦略と `--virtual-bankroll`
- ループ実績：plan 評価 2 周（R1 REVISE BLOCKER 1 / MAJOR 2 → R2 APPROVE）／コード評価 W1 2 周（MAJOR 3）・W2 2 周（MAJOR 1）・W3 2 周（MAJOR 2：fsync なし、`--record` の黙った上書き）・W4 2 周（MAJOR 2：どちらもテストの穴）・W5 1 周・W6 1 周・全体差分 1 周（テストだけ 2 点を追加）。本体 Opus 5.5、評価役 Fable、implementer Opus。1 回目のセッションが 13:18 に使用量上限で W3 R1 の修正中に停止し、2 回目が `state.md` と作業ツリーから再開（修正の中身を本体が確かめてから R2 へ）
- 学び：評価役のミューテーション（Temp のコピー）が効いた。W4 の MAJOR 2 件はどちらも「今のコードは正しいが 1 行の退行をテストが検出しない」もので、受入テストの表だけでは見えなかった。work-item の評価の所見を次の work-item の範囲に「同時に直す」として渡すと、周回を増やさずに穴が埋まる
- テスト：963 → 1158 passed / 1 skipped（実サンプル E2E はこのPCで実際に走る）
- 実データ：today の実データ取得スモークは長期取得と競合するため未実施。モデル未学習のため実データの買い目確認も未実施。テスト期間は未使用
- 未決（利用者）：ゲート 1 の仮想資金の初期額、資金を月ごとに戻すか、当日の未精算を損失とみなす日次損切り、ゲート 2 の比べる相手（上限なし・上限あり、見送り行に候補が残らない件を含む）、spec のデータ仕様と実装の差、このPCの位置づけ（role: exec）
