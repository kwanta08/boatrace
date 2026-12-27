# s27 API の取り決め（W0 の受入テストと W1〜W3 の実装が共有する名前）

plan.md の 2.1〜2.5 を、テストが参照する名前に落としたもの。ここに無い内部の名前は実装が決めてよい。

## `boatev/closesched.py`（W1、新規）

- `CHANGED_NOTICE = "締切予定時刻が変更されております"`
- `@dataclass(frozen=True) class CloseSchedule`：
  - `times: dict[int, dt.time]`（R → 締切予定。読めた R だけ）
  - `changed_notice: bool`
  - `day_label: str | None`（当日のタブの表示。例 `"３日目"`・`"順延"`。前後の空白は除く。全角・半角はページのまま）
  - プロパティ `day_cancelled: bool`（`day_label` に `"順延"` か `"中止"` を含む）
- `@dataclass(frozen=True) class VenueSchedule`：`schedule: CloseSchedule`、`fetched_at: dt.datetime`（ファイル名の HHMMSS と日付、日本時間の aware）、`source: str`（ファイル名）
- `parse_close_schedule(text: str, date: dt.date, jcd: str) -> CloseSchedule | None`：`text` は `parse_pages.decode_page` の結果。読めなければ None（例外にしない）
- `venue_schedule(data_dir: Path | str, date: dt.date, jcd: str) -> VenueSchedule | None`：`data_dir / "today" / "pages" / "beforeinfo" / f"{date:%Y%m%d}"` の `^{jcd}_\d{2}_\d{6}\.html$`（= `today.today_page_path` の名前）を HHMMSS の新しい順に読み、最初に表が読めたもの
- `close_of(programmed: dt.time | None, schedule: CloseSchedule | VenueSchedule | None, rno: int) -> dt.time | None`：表にその R の時刻があり programmed 以後ならその時刻、それ以外（表なし・R なし・番組表より前）は programmed。programmed が None なら None
- `is_closed(schedule: VenueSchedule, rno: int, programmed: dt.time | None) -> bool`：表にその R の時刻があり、その時刻が programmed と違い、`combine(date, 時刻, JST) <= schedule.fetched_at`

呼ぶ側（today・snapshot・autorun）は `closesched.venue_schedule(...)`・`closesched.parse_close_schedule(...)` をモジュールの属性として引く（テストが `monkeypatch.setattr(closesched, "venue_schedule", …)` で例外を入れられる）。

## `boatev/today.py`（W2）

- `EXIT_TOO_EARLY = 4`（`--race` のみ。締切が変更され、変更後の締切の `CHANGED_CLOSE_LEAD` より前。オッズは取らず何も記録しない）
- `CHANGED_CLOSE_LEAD = dt.timedelta(minutes=8)`
- 終了 4 と、変更後の締切を過ぎた終了 1 の標準出力は `締切が HH:MM に変更` を含む
- bets_log・probs の `close_time`、表の見出しの締切は、変更があれば変更後の締切

## `boatev/shadow.py`（W2）

- `REASON_CLOSE_CHANGED = "close_changed"`（表の列は同じ）
- `record_snapshot(data_dir, date, rows) -> bool` の規則に 1 つ足す：既存の行（ok・欠測）の close_time が新しい行の close_time と違えば置き換える（True）。同じなら s26 の規則のまま

## `boatev/snapshot.py`（W2）

- 締切は `closesched.close_of(番組表の締切, closesched.venue_schedule(...), rno)`。取得したオッズページの表での `close_of` が違えば `shadow.REASON_CLOSE_CHANGED` の欠測
- 「既に取得済み」（要求せずに終了 0）は、ok の行の close_time が今の締切と同じときだけ

## `boatev/autorun.py`（W3）

- `MAX_CLOSE_DELAY = dt.timedelta(hours=3)`、`MAX_RACE_ATTEMPTS = 12`
- 結末 `CANCELLED = "cancelled"`（ラベル `中止`）、`CLOSED = "closed"`（ラベル `締切済み（一覧）`）、`NOT_FOLLOWED = "not_followed"`（ラベル `締切変更を追わない`）。`OUTCOMES` の後ろにこの順で足す
- `today.EXIT_TOO_EARLY`（終了 4）を「まだ早い」として扱う
- ログ：締切の変更は `締切変更: ` で始まる行（`[異常]` ではない）。`cancelled`・`closed`・`not_followed` は 1 回の読み取りで付いた分を理由ごとに `[異常]` 1 行。12 回・終了 4 の後に追いつけない（`missed`）はレースごとに `[異常]` 1 行。`_refresh` の例外はログ 1 行（`[異常]` ではない）
- jsonl：
  - `{"kind": "close_change", "race_id", "programmed": "HH:MM", "from": "HH:MM", "to": "HH:MM", "source": <ファイル名>, "ts"}`
  - `{"kind": "venue_cancelled", "jcd", "source", "race_ids": [...], "ts"}`
  - `race_outcome` の `close` は今わかっている締切（`HH:MM`）。番組表と違えば `"programmed": "HH:MM"` を足す
- `--race` の子の後とレースの読み込みの後に `closesched.venue_schedule` を読む（ほかの子の後には読まない）
