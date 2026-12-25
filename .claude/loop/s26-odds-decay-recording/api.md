# s26 API の取り決め（W0 の受入テストと W1〜W3 の実装が共有する名前）

plan.md revision 2（approved）の 2.1〜2.6 を、テストが参照する名前に落としたもの。ここに無い内部の名前は実装が決めてよい。

## `boatev/shadow.py`（W1）

- 定数：`SHADOW_SUBDIR = "shadow"`、`TABLE_PROBS = "probs"`、`TABLE_SNAPSHOTS = "snapshots"`、`TABLE_FINAL = "final"`、`SCHEMAS: dict[str, pa.Schema]`（列は plan 2.2 の順・名前）
- ラベル：`LABEL_T10 = "T-10"`、`LABEL_T2 = "T-2"`、`LABELS = (LABEL_T10, LABEL_T2)`、`SNAPSHOT_LEAD = {LABEL_T10: timedelta(minutes=10), LABEL_T2: timedelta(minutes=2)}`
- 状態：`STATUS_OK = "ok"`、`STATUS_MISSING = "missing"`、`SOURCE_SNAPSHOT = "snapshot"`、`SOURCE_AUTORUN = "autorun"`
- オッズの状態：`ODDS_PRICED = "priced"`、`ODDS_ZERO = "zero_votes"`、`ODDS_ABSENT = "absent"`、`ODDS_UNLISTED = "unlisted"`。final は `FINAL_PRICED = "priced"`、`FINAL_NONE = "none"`
- role：`ROLE_BET = "bet"`、`ROLE_CANDIDATE = "candidate"`
- 欠測の理由：`REASON_AFTER_CLOSE = "after_close"`、`REASON_AFTER_T5 = "after_t5"`、`REASON_BEFORE_T5 = "before_t5"`、`REASON_CLOSED = "closed"`、`REASON_BUSY = "busy"`、`REASON_HTTP_ERROR = "http_error"`、`REASON_HTTP_STATUS = "http_status"`、`REASON_BAD_PAGE = "bad_page"`、`REASON_PARSE_ERROR = "parse_error"`、`REASON_SAVE_ERROR = "save_error"`、`REASON_NO_RACE = "no_race"`、`REASON_NO_CLOSE_TIME = "no_close_time"`、`REASON_NO_SLOT = "no_slot"`、`REASON_TIMEOUT = "timeout"`、`REASON_CHILD_ERROR = "child_error"`
- パス：`shadow_dir(data_dir) -> Path`（`data/today/shadow`）、`day_path(data_dir, table, date) -> Path`（`shadow/<table>/<YYYYMMDD>.parquet`）、`pages_dir(data_dir, date) -> Path`（`shadow/pages/<YYYYMMDD>`）、`stop_path(data_dir) -> Path`（`shadow/STOP`）、`lock_path(data_dir) -> Path`（`data/today/.locks/shadow.lock`）
- ロック：`shadow_lock(data_dir)`（context manager。取れなければ `ShadowError`）。`class ShadowError(Exception)`
- 読み：`read_day(data_dir, table, date) -> list[dict]`（ファイルが無ければ `[]`。壊れていれば `ShadowError`）
- 書き：
  - `write_probs(data_dir, date, race_id, rows) -> Path`：そのレースの行を置き換える（ロックの中）
  - `record_snapshot(data_dir, date, rows) -> bool`：rows は 1 つの (race_id, label) の艇 1〜6 の行。行が無い→書く、既存が欠測で新しいのが ok →置き換える、それ以外→書かない。書いたら True
  - `missing_rows(*, race_id, date, jcd, rno, close_time, label, reason, source, recorded_at) -> list[dict]`：艇 1〜6 の欠測の行（target_at は close_time から）
  - `write_final(data_dir, date, rows) -> Path`：日のファイルを作り直す
- 行を作る（純粋）：`probs_rows(...)`・`final_rows(...)`（引数は実装が決める。today から呼ぶ）
- 検査：`check_order(snap_rows, t5_rows, closes) -> list[str]`（closes は race_id → 締切の datetime（日本時間）。違反の説明のリスト。違反なしは `[]`）
- まとめ：`day_report(data_dir, date) -> DayReport`（dataclass。`bets_races`・`probs_races`・`snap_ok: dict[label, int]`・`snap_missing: dict[label, dict[reason, int]]`・`order_violations: int` と、1 行の文 `text()`）

## `boatev/today.py`（W1）

- `_decide_and_record` の中で bets_log・odds_t5 を書いた後に `shadow.write_probs(...)` を呼ぶ（呼び方は `shadow.write_probs` を名前で引くこと＝テストが `monkeypatch.setattr(shadow, "write_probs", …)` で失敗を入れられる）
- `run_settle` で bets_log を書いた後、確定オッズが 1 件以上なら `shadow.write_final(...)` を呼ぶ（同じく名前で引く）
- 失敗したときの 1 行は `[記録拡張]` で始める

## `boatev/snapshot.py`（W2）

- `run_snapshot(cfg, jcd, rno, label, *, now=None, session=None, clock=None, sleep=None) -> int`（引数の形は `today.run_race` と同じ。終了コードは plan 2.4：0 / 1 / 2 / 130）
- 生 HTML：`shadow.pages_dir(data_dir, date) / f"{jcd}_{rno:02d}_{T10|T2}_{HHMMSS}.html"`
- CLI：`boatev today --snapshot JCD R LABEL`（JCD・R は `--race` と同じ検査、LABEL は `T-10` か `T-2`、`--date` は使えない＝終了 2）。cli から `snapshot.run_snapshot(cfg, jcd, rno, label)` を呼ぶ

## `boatev/autorun.py`（W3）

- `KIND_SNAPSHOT = "snapshot"`、`CHILD_TIMEOUT_SEC["snapshot"] = 35`、`SNAPSHOT_WINDOW = {LABEL_T10: timedelta(seconds=120), LABEL_T2: timedelta(seconds=60)}`、`SNAPSHOT_GUARD = timedelta(seconds=40)`
- `child_args("snapshot", config_path, jcd=, rno=, label=)` → `["today", "--snapshot", jcd, str(rno), label, "--config", path]`
- `plan_snapshots(races, start) -> list`：予定（各要素は race_id・jcd・rno・label・close・窓の始まり・窓の終わりを持つ）。テストはこれを例外にして「予定の組み立ての例外」を入れる
- `run_day(cfg, config_path, *, runner, now=None, sleep=None, log=None, snapshots=True)`、`run_autorun(..., snapshots=True)`
- jsonl：autorun が取らなかった・欠測を書いたものは `{"kind": "snapshot_skip", "race_id", "label", "reason", ...}`
- まとめの前の 1 行は `スナップショット` を含む（`まとめ:` は最後の行のまま）
