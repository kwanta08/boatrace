"""s26 スナップショットの子 `boatev today --snapshot JCD R LABEL`（記録だけ。判定しない）。

締切 10 分前（T-10）・2 分前（T-2）の単勝オッズページを 1 回だけ取り、艇 1〜6 の行を
`data/today/shadow/snapshots/` に書く（`shadow.record_snapshot` の書き方の規則）。取れなかった回は
理由つきの欠測として書く。生の HTML は `data/today/shadow/pages/<YYYYMMDD>/` に残す。

手順（plan 2.4）：

1. 引数の検査（JCD 01〜24・R 1〜12・LABEL）→ role が exec でなければ取得前に終了 2
2. 当日の races から締切（無い → 欠測 no_race / no_close_time）。(race, label) に ok の行が既に
   あれば取らずに終了 0
3. 取得前の検査：now ≥ 締切 → after_close、T-10 でそのレースの T-5 がある（`find_t5`）→ after_t5
   （どちらも要求を出さない）
4. page ロック（取れない → busy）の中で、`today --race` と同じくロック直後に page_interval_sec
   待ち、オッズページを `Fetcher.get_page` で 1 回取る → 検査（HTTP・title）→ 保存 → パース
   （締切時オッズ → closed）。要求を出したら、どの経路でも最後の応答から間隔を待ってから
   ロックを放す（Ctrl-C のときは待たない）
5. 取得の後の検査（ロックの中）：fetched_at ≥ 締切 → after_close、T-10 で T-5 があり
   fetched_at ≥ T-5 → after_t5、T-2 で T-5 があり fetched_at ≤ T-5 → before_t5。違反したら ok と
   して書かない（ページは保存したまま）。T-5 の有無と時刻は `find_t5`（odds_t5 → probs →
   bets_log の順。全艇 0.0 の見送りは odds_t5 に行が無いため）
6. 艇 1〜6 の行（priced / zero_votes / absent / unlisted）を書く

締切の変更（s27）：締切は番組表の締切に、本判定が保存した直前情報ページ（`data/today/pages/
beforeinfo/`）の「締切予定時刻」の表を当てた今の締切（`closesched.close_of`。読めない・例外は
番組表の締切）。2 の「行が既にある」は ok の行の close_time が今の締切と同じときだけ（締切が変わる
前に取った行は取り直し、`record_snapshot` が close_time の違う行を置き換える）。5 の前に、取得した
オッズページの表での今の締切が使った締切と違えば close_changed の欠測（ページは保存したまま）。

bets_log・odds_t5・probs は読むだけ。本判定のページ置き場（`data/today/pages/`）は締切の表を
読むだけ。
終了コード：0 行を書いた（ok・欠測）か行が既にある / 1 書けなかった・入力を読めない /
2 引数・role / 130 中断。
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa
import requests

from boatev import betslog, closesched, fetch, pages, parse, parse_pages, shadow, today
from boatev.config import Config
from boatev.parse_b import VENUES
from boatev.textnorm import ParseError

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

_RACES_COLUMNS = ("race_id", "close_time")


def snapshot_page_name(jcd: str, rno: int, label: str, at: dt.datetime) -> str:
    """生 HTML のファイル名 `<jcd>_<rno 2 桁>_<T10|T2>_<HHMMSS>.html`（at は取得時刻）。"""
    tag = label.replace("-", "")
    return f"{jcd}_{rno:02d}_{tag}_{at.astimezone(today.JST):%H%M%S}.html"


def _read_close(data_dir: Path, date: dt.date, rid: str) -> tuple[bool, dt.time | None]:
    """(レースが当日の races にあるか, 締切)。races のファイルが無ければレースは無い扱い。"""
    t = parse.read_processed(data_dir, "races", start=date, end=date, columns=_RACES_COLUMNS)
    race = next((r for r in t.to_pylist() if r["race_id"] == rid), None)
    if race is None:
        return False, None
    return True, race.get("close_time")


def _current_close(
    data_dir: Path, date: dt.date, jcd: str, rno: int, programmed: dt.time | None
) -> dt.time | None:
    """保存済みの直前情報ページの表からの今の締切（s27）。読めない・例外は番組表の締切。"""
    if programmed is None:
        return None
    try:
        got = closesched.close_of(programmed, closesched.venue_schedule(data_dir, date, jcd), rno)
    except Exception:
        return programmed
    return got if isinstance(got, dt.time) else programmed


def _page_close(text: str, ctx: _Ctx, programmed: dt.time) -> dt.time:
    """取得したオッズページの表での今の締切（s27）。表が無い・読めない・例外は ctx.close_time。"""
    assert ctx.close_time is not None
    try:
        sched = closesched.parse_close_schedule(text, ctx.date, ctx.jcd)
        if sched is None:
            return ctx.close_time
        got = closesched.close_of(programmed, sched, ctx.rno)
    except Exception:
        return ctx.close_time
    return got if isinstance(got, dt.time) else ctx.close_time


@dataclass(frozen=True)
class T5:
    """そのレースの本判定の T-5 が済んでいること（lo ≤ T-5 の取得時刻 ≤ hi）。

    lo が None は「下限が分からない」（bets_log の行しか無い）、hi が None は上限も分からない。
    """

    lo: dt.datetime | None
    hi: dt.datetime | None
    source: str  # "odds_t5" / "probs" / "bets_log"


def find_t5(data_dir: Path, date: dt.date, rid: str) -> T5 | None:
    """そのレースの T-5 の有無と取得時刻（読むだけ）。無ければ None。

    全艇 0.0 の見送り（no_valid_runners）は odds_t5 に行が無いので、次の順で決める：
    odds_t5 の fetched_at → 無ければ shadow の probs の odds_at → 無ければ bets_log のそのレースの
    行（あれば T-5 は済んでいる。T-5 の取得は記録より前なので decided_at を上限に使う）。
    odds_t5・bets_log が読めなければ例外（`_T5_READ_ERRORS`）。probs が読めない・行が無いときは
    bets_log に進む（probs は bets_log の後に書く派生の記録で、時刻を細かくするだけ）。
    """
    rows = betslog.read_day(data_dir, betslog.TABLE_ODDS_T5, date)
    times = [
        r["fetched_at"]
        for r in rows
        if r["race_id"] == rid
        and r.get("snapshot") == betslog.SNAPSHOT_T5
        and r.get("fetched_at") is not None
    ]
    if times:
        return T5(min(times), max(times), "odds_t5")
    try:
        probs = shadow.read_day(data_dir, shadow.TABLE_PROBS, date)
    except shadow.ShadowError:
        probs = []
    times = [r["odds_at"] for r in probs if r["race_id"] == rid and r.get("odds_at") is not None]
    if times:
        return T5(min(times), max(times), "probs")
    logs = betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, date)
    decided = [r.get("decided_at") for r in logs if r["race_id"] == rid]
    if not decided:
        return None
    if any(d is None for d in decided):
        return T5(None, None, "bets_log")
    return T5(None, max(decided), "bets_log")


def t5_violation(label: str, fetched_at: dt.datetime, t5: T5) -> str | None:
    """取得の後の順序の検査。違反なら欠測の理由、無ければ None。

    分からない側（下限・上限が None）は違反として扱う（ok と書かない側に倒す）。
    """
    if label == shadow.LABEL_T10 and (t5.lo is None or fetched_at >= t5.lo):
        return shadow.REASON_AFTER_T5
    if label == shadow.LABEL_T2 and (t5.hi is None or fetched_at <= t5.hi):
        return shadow.REASON_BEFORE_T5
    return None


_T5_READ_ERRORS = (betslog.BetsLogError, OSError, pa.ArrowException)


class _Ctx:
    """1 回のスナップショットの共通の値。"""

    def __init__(
        self,
        cfg: Config,
        jcd: str,
        rno: int,
        label: str,
        wall: today._RaceClock,
        date: dt.date,
    ) -> None:
        self.cfg = cfg
        self.data_dir = cfg.data_dir
        self.jcd = jcd
        self.rno = rno
        self.label = label
        self.wall = wall
        self.date = date
        self.rid = betslog.race_id_of(date, jcd, rno)
        self.text = f"{date.isoformat()} {jcd} {VENUES[jcd]} {rno}R {label}"
        self.close_time: dt.time | None = None  # 今の締切（s27）
        self.programmed: dt.time | None = None  # 番組表の締切

    def missing(self, reason: str) -> list[dict[str, Any]]:
        return shadow.missing_rows(
            race_id=self.rid,
            date=self.date,
            jcd=self.jcd,
            rno=self.rno,
            close_time=self.close_time,
            label=self.label,
            reason=reason,
            source=shadow.SOURCE_SNAPSHOT,
            recorded_at=self.wall.wall(),
        )

    def ok_rows(
        self, op: parse_pages.OddsPage, fetched_at: dt.datetime, page_file: str
    ) -> list[dict[str, Any]]:
        close_at = shadow.close_at_of(self.date, self.close_time)
        assert close_at is not None
        target = close_at - shadow.SNAPSHOT_LEAD[self.label]
        recorded_at = self.wall.wall()
        out: list[dict[str, Any]] = []
        for b in shadow.BOATS:
            odds: float | None = None
            if b in op.odds:
                state, odds = shadow.ODDS_PRICED, float(op.odds[b])
            elif b in op.zero_votes:
                state = shadow.ODDS_ZERO
            elif b in op.absent:
                state = shadow.ODDS_ABSENT
            else:
                state = shadow.ODDS_UNLISTED
            out.append(
                {
                    "race_id": self.rid,
                    "date": self.date,
                    "jcd": self.jcd,
                    "rno": self.rno,
                    "close_time": self.close_time,
                    "label": self.label,
                    "boat": b,
                    "target_at": target,
                    "fetched_at": fetched_at,
                    "status": shadow.STATUS_OK,
                    "reason": None,
                    "odds_state": state,
                    "odds": odds,
                    "page_file": page_file,
                    "recorded_at": recorded_at,
                    "source": shadow.SOURCE_SNAPSHOT,
                }
            )
        return out


def _record(ctx: _Ctx, rows: list[dict[str, Any]]) -> int:
    status = rows[0]["status"]
    what = "取得した" if status == shadow.STATUS_OK else f"欠測（{rows[0]['reason']}）"
    try:
        wrote = shadow.record_snapshot(ctx.data_dir, ctx.date, rows)
    except (shadow.ShadowError, OSError) as e:
        print(f"{ctx.text}: {what}を記録できない: {e}")
        return EXIT_ERRORS
    if wrote:
        print(f"{ctx.text}: {what}。記録した")
    else:
        print(f"{ctx.text}: {what}。既に行があるので書かない")
    return EXIT_OK


def run_snapshot(
    cfg: Config,
    jcd: str,
    rno: int,
    label: str,
    *,
    now: dt.datetime | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """T-10・T-2 の単勝オッズを 1 回取って shadow に記録する（判定しない。手順はモジュールの冒頭）。

    引数の形は `today.run_race` と同じ。
    """
    if not isinstance(jcd, str) or jcd not in VENUES:
        print(f"場コードは 01〜24: {jcd!r}")
        return EXIT_USAGE
    if isinstance(rno, bool) or not isinstance(rno, int) or not 1 <= rno <= 12:
        print(f"レース番号は 1〜12: {rno!r}")
        return EXIT_USAGE
    if label not in shadow.LABELS:
        print(f"LABEL は {' か '.join(shadow.LABELS)}: {label!r}")
        return EXIT_USAGE
    if cfg.role != "exec":
        print(
            f"machine.role={cfg.role!r} ではページを取得しない"
            "（開発PCからオッズ・直前情報ページにはアクセスしない）"
        )
        return EXIT_USAGE
    clock_fn = clock if clock is not None else time.monotonic
    sleep_fn = sleep if sleep is not None else time.sleep
    # 壁時計と単調時計の基準を同じ時点で取る（today --race と同じ）
    mono0 = clock_fn()
    at = today._jst(now)
    ctx = _Ctx(cfg, jcd, rno, label, today._RaceClock(at, clock_fn, mono0), at.date())
    try:
        return _run(ctx, at, session=session, clock=clock_fn, sleep=sleep_fn)
    except KeyboardInterrupt:
        print(f"{ctx.text}: 中断した（スナップショットは記録していない）")
        return EXIT_INTERRUPTED


def _run(
    ctx: _Ctx,
    at: dt.datetime,
    *,
    session: Any,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> int:
    try:
        found, ctx.close_time = _read_close(ctx.data_dir, ctx.date, ctx.rid)
    except (OSError, pa.ArrowException) as e:
        print(f"{ctx.text}: 当日の races が読めない（取得していない）: {e}")
        return EXIT_ERRORS
    if not found:
        return _record(ctx, ctx.missing(shadow.REASON_NO_RACE))
    if ctx.close_time is None:
        return _record(ctx, ctx.missing(shadow.REASON_NO_CLOSE_TIME))
    ctx.programmed = ctx.close_time
    ctx.close_time = _current_close(ctx.data_dir, ctx.date, ctx.jcd, ctx.rno, ctx.programmed)
    try:
        existing = shadow.read_day(ctx.data_dir, shadow.TABLE_SNAPSHOTS, ctx.date)
    except shadow.ShadowError as e:
        print(f"{ctx.text}: スナップショットの表が読めない（取得していない）: {e}")
        return EXIT_ERRORS
    if any(
        r["race_id"] == ctx.rid
        and r["label"] == ctx.label
        and r["status"] == shadow.STATUS_OK
        and r["close_time"] == ctx.close_time
        for r in existing
    ):
        print(f"{ctx.text}: 既に取得済み（取得しない）")
        return EXIT_OK
    close_at = shadow.close_at_of(ctx.date, ctx.close_time)
    assert close_at is not None
    if at >= close_at:
        return _record(ctx, ctx.missing(shadow.REASON_AFTER_CLOSE))
    if ctx.label == shadow.LABEL_T10:
        try:
            t5 = find_t5(ctx.data_dir, ctx.date, ctx.rid)
        except _T5_READ_ERRORS as e:
            print(f"{ctx.text}: odds_t5・bets_log が読めない（取得していない）: {e}")
            return EXIT_ERRORS
        if t5 is not None:
            return _record(ctx, ctx.missing(shadow.REASON_AFTER_T5))
    try:
        with fetch.fetch_lock(ctx.data_dir, "page"):
            rows = _fetch_locked(ctx, close_at, session=session, clock=clock, sleep=sleep)
    except fetch.FetchBusy:
        return _record(ctx, ctx.missing(shadow.REASON_BUSY))
    if rows is None:
        return EXIT_ERRORS
    return _record(ctx, rows)


def _fetch_locked(
    ctx: _Ctx,
    close_at: dt.datetime,
    *,
    session: Any,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> list[dict[str, Any]] | None:
    """page ロックの中：両端の待ち・取得・保存・パース・取得の後の検査。

    書く行（ok か欠測）を返す。順序を検査できない（odds_t5 が読めない）ときは None。
    """
    cfg = ctx.cfg
    interval = today._page_interval(cfg)
    last_response: float | None = None
    interrupted = False
    try:
        # 前の保持者（本判定・長期の取得）の最後の要求から間隔を空ける
        today._wait_until(clock, sleep, clock() + interval)
        fetcher = fetch.Fetcher.from_config(cfg, session=session, clock=clock, sleep=sleep)
        url = pages.page_url(cfg.race_page_base, "odds", ctx.jcd, ctx.rno, ctx.date)
        try:
            try:
                resp = fetcher.get_page(url)
            finally:
                last_response = clock()
        except requests.RequestException as e:
            print(f"{ctx.text}: オッズページを取得できない: {type(e).__name__}: {e}")
            return ctx.missing(shadow.REASON_HTTP_ERROR)
        fetched_at = ctx.wall.wall()
        if resp.status_code != 200:
            print(f"{ctx.text}: オッズページが HTTP {resp.status_code}")
            return ctx.missing(shadow.REASON_HTTP_STATUS)
        body = resp.content
        if not pages.looks_like_page("odds", body):
            print(f"{ctx.text}: オッズページの形が想定と違う（title）")
            return ctx.missing(shadow.REASON_BAD_PAGE)
        name = snapshot_page_name(ctx.jcd, ctx.rno, ctx.label, fetched_at)
        path = shadow.pages_dir(ctx.data_dir, ctx.date) / name
        try:
            pages.save_atomic(path, body)
        except OSError as e:
            print(f"{ctx.text}: オッズページを保存できない: {e}")
            return ctx.missing(shadow.REASON_SAVE_ERROR)
        try:
            text = parse_pages.decode_page(body)
            op = parse_pages.parse_odds_page(
                text,
                ctx.date,
                ctx.jcd,
                ctx.rno,
                accept_zero_votes=True,
                accept_all_zero_votes=True,
            )
        except ParseError as e:
            print(f"{ctx.text}: オッズページを読めない: {e}（保存した {path}）")
            return ctx.missing(shadow.REASON_PARSE_ERROR)
        if op.final:
            print(f"{ctx.text}: 締切時オッズ（締切後）。保存した {path}")
            return ctx.missing(shadow.REASON_CLOSED)
        # 取得したページの表で締切が変わっていたら ok と書かない（s27）
        assert ctx.programmed is not None and ctx.close_time is not None
        page_close = _page_close(text, ctx, ctx.programmed)
        if page_close != ctx.close_time:
            print(
                f"{ctx.text}: 締切が {page_close:%H:%M} に変更（使った締切 "
                f"{ctx.close_time:%H:%M}、番組表 {ctx.programmed:%H:%M}）。保存した {path}"
            )
            return ctx.missing(shadow.REASON_CLOSE_CHANGED)
        # 取得の後の検査（本判定の T-5 との順序。ロックの中で）
        if fetched_at >= close_at:
            print(f"{ctx.text}: 取得が締切の後（{fetched_at:%H:%M:%S}）。保存した {path}")
            return ctx.missing(shadow.REASON_AFTER_CLOSE)
        try:
            t5 = find_t5(ctx.data_dir, ctx.date, ctx.rid)
        except _T5_READ_ERRORS as e:
            print(f"{ctx.text}: odds_t5・bets_log が読めず順序を確かめられない（記録しない）: {e}")
            return None
        reason = None if t5 is None else t5_violation(ctx.label, fetched_at, t5)
        if reason is not None:
            assert t5 is not None
            order = "の後" if reason == shadow.REASON_AFTER_T5 else "以前"
            print(
                f"{ctx.text}: 取得（{fetched_at:%H:%M:%S}）が T-5{order}（{t5.source} から判断）。"
                f"保存した {path}"
            )
            return ctx.missing(reason)
        return ctx.ok_rows(op, fetched_at, name)
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        # 次の保持者（本判定の --race を含む）との間隔を、失敗の終了でも保つ
        if last_response is not None and not interrupted:
            today._wait_until(clock, sleep, last_response + interval)
