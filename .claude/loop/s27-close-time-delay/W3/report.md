STATUS: DONE（implementer opus/medium、別の worktree C:/Users/81901/boatev-s27-wt3。返事の要点を本体が写した。本体が autorun.py を s27-close-delay-wip に取り込み、コミット 6532b9e）

## 変更（boatev/autorun.py だけ）
- 定数 MAX_CLOSE_DELAY 3 時間・MAX_RACE_ATTEMPTS 12、結末 CANCELLED・CLOSED・NOT_FOLLOWED
- _Race.programmed（省略時は close）・retry_after。close は今の締切。SnapshotSlot.replace_stale（締切が変わった後、取得済みのラベルの新しい窓が過ぎていたときの印）
- _attempt：終了コードを last に写す（3 → not_exhibited、4 → missed、1・タイムアウト・その他 → failed、errors+1）→ _refresh。終了 0 は recorded を先に付ける（一覧の結末で上書きしないが締切は直す）。終了 2 は一覧を読まずに打ち切る。結末が無ければ next = max(retry_after, close − 7 分)、展示前・まだ早いは next > close − 3 分で終える（まだ早いは [異常]「締切の変更に追いつけない」）。12 回で last の結末と [異常]
- _refresh・_decide・_apply：タブが順延・中止 → 全部 cancelled（[異常] 1 行・jsonl venue_cancelled）。それ以外は is_closed → closed、今の締切 > 番組表 + 3 時間 → not_followed（締切は直さない）、違えば close を直し「締切変更: …」と jsonl close_change、次の試行（未試行 close − 7 分、試行済み max(retry_after, close − 7 分)）。[異常] は 1 回の読み取りで理由ごとに 1 行
- 起動時の 3 段：_startup_closes → 既存の記録済み／起動前に締切の判定（文はそのまま）→ _startup_settle（bets_log に無く結末の無いレースだけ）
- ループ：毎周 pending を結末の無いものに絞る。一覧で付いた結末は bad に入れず戻さない
- _snap_replan：予定にあるラベルは窓を動かす（過ぎていれば no_slot）。予定に無いラベルは新しい窓の終わりが今以降なら足し直し、過ぎていれば replace_stale の予定にしてスナップショットの段で _snap_replace_stale が古い close_time の行だけのときに今の締切の no_slot を書く。結末の付いたレースは外して snapshot_skip（reason は結末）。本判定の側では行を書かない。例外は _snap_give_up
- _snap_take：「行はある」の判定は今の締切の close_time の行だけ
- summary：race_outcome に番組表と違うときだけ programmed
- run_plan：場ごとに venue_schedule（例外は今の表示）、変更・順延・締切済みの表示。parse_b の import を先頭へ

## 変更が無いときに今と同じ経路になること
- 一覧が無い・番組表と同じ・番組表より早い時刻だけ → close_of は番組表、is_closed は False → 締切・結末・ログ・jsonl は変わらない
- started ≥ next_time ≥ close − 7 分なので max(started + 60 秒, close − 7 分) = started + 60 秒
- 試行は最大 5 回（展示前）・2 回（失敗）で 12 回に届かない。まとめは 0 件のラベルを出さない。programmed は違うときだけ。起動時の①③は何も書かない

## _refresh の例外
- venue_schedule の例外は _read_schedule で受け、ログ 1 行「締切一覧が読めない（jcd、型: 文）: 予定はそのまま」（[異常] ではない）。_decide の例外も同じ。判定を先にまとめて作ってから当てるので途中までの状態は残らない。組み直しの例外は _snap_give_up。run_plan は None 扱い

## 検証
- ruff 2 本 緑。4 ファイル 19 failed（17 は today.EXIT_TOO_EARLY が無い、2 は record_snapshot の新しい規則も要る：W2 の範囲）。リポジトリ外の確認用の差し込みで 310 passed
- 本体の取り込み後の通し（W2＋W3）：1,884 passed / 36 skipped（logs/w3-tests.txt）

## 仮決めした点
- not_followed のレースの close は番組表のまま（jsonl の close も番組表）
- 終了 0 のレースも締切は直しスナップショットを組み直す。順延・中止のタブのときは直さない
- 終了 2 のときは一覧を読まない（plan 2.4「今と同じ」を C8「どの終了コードでも」より優先）
- 終了 1・タイムアウトの次の試行は max(retry_after, close − 7 分)（変更が無ければ今の started + 60 秒と同じ。締切が変わったときは新しい締切の 7 分前まで待つ）
- [異常] 行の文面

## 確認できなかったこと
- --plan で番組表 + 3 時間超のとき「追わない」は表示しない
- venue_schedule が例外を出し続ける世界では --race の子ごとにログ 1 行（[異常] ではない）
