"""締切一覧（直前情報・オッズのページの「締切予定時刻」の表）の読み取り（s27）。

番組表の締切が当日に変わる（遅れ・順延・中止の処理）ことがある。ページの表は場ごとの 12R 分の
最新の締切予定を載せるので、本判定で保存した直前情報ページから場の最新の一覧を読み、
各 R の「今の締切」と「締切済みか」を求める。読めないものは None（例外を外に出さない）。
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from boatev import parse_pages

JST = dt.timezone(dt.timedelta(hours=9))

CHANGED_NOTICE = "締切予定時刻が変更されております"
_LABEL = "締切予定時刻"
_CANCEL_WORDS = ("順延", "中止")

_TABLE_RE = re.compile(r"<thead\b[^>]*>(.*?)</thead>\s*<tbody\b[^>]*>(.*?)</tbody>", re.S)
_LINK_RE = re.compile(r"rno=(\d+)&(?:amp;)?jcd=(\w+)&(?:amp;)?hd=(\d{8})")
_TR_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S)
_TH_RE = re.compile(r"<th\b")
_TD_RE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S)
_TAG_RE = re.compile(r"<[^>]*>")
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")
_TAB_RE = re.compile(r'<ul\b[^>]*class="[^"]*\btab2_tabs\b[^"]*"[^>]*>(.*?)</ul>', re.S)
_ACTIVE_RE = re.compile(r'<li\b[^>]*class="[^"]*\bis-active2\b[^"]*"[^>]*>(.*?)</li>', re.S)
_ACTIVE_LABEL_RE = re.compile(r"(\d{1,2})月(\d{1,2})日\s*<span\b[^>]*>(.*?)</span>", re.S)
_NAME_RE = re.compile(r"(\d{2})_(\d{2})_(\d{6})\.html")


@dataclass(frozen=True)
class CloseSchedule:
    times: dict[int, dt.time]  # R → 締切予定（読めた R だけ）
    changed_notice: bool = False
    day_label: str | None = None

    @property
    def day_cancelled(self) -> bool:
        return self.day_label is not None and any(w in self.day_label for w in _CANCEL_WORDS)


@dataclass(frozen=True)
class VenueSchedule:
    schedule: CloseSchedule
    fetched_at: dt.datetime
    source: str


def _text(cell: str) -> str:
    return _TAG_RE.sub("", cell).replace("&nbsp;", " ").strip()


def _parse_time(s: str) -> dt.time | None:
    m = _TIME_RE.fullmatch(s)
    if m is None:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return dt.time(h, mi)


def _day_label(text: str, date: dt.date) -> str | None:
    for tab in _TAB_RE.finditer(text):
        for active in _ACTIVE_RE.finditer(tab.group(1)):
            m = _ACTIVE_LABEL_RE.search(active.group(1))
            if m is None:
                continue
            if (int(m.group(1)), int(m.group(2))) != (date.month, date.day):
                continue
            label = _text(m.group(3))
            return label or None
    return None


def _parse(text: str, date: dt.date, jcd: str) -> CloseSchedule | None:
    for m in _TABLE_RE.finditer(text):
        head, body = m.group(1), m.group(2)
        if _LABEL not in body:
            continue
        links = _LINK_RE.findall(head)
        if not links:
            return None
        rnos = [int(r) for r, _, _ in links]
        if any(j != jcd or h != f"{date:%Y%m%d}" for _, j, h in links):
            return None
        if any(b <= a for a, b in zip(rnos, rnos[1:], strict=False)):
            return None
        if len(_TH_RE.findall(head)) - 1 != len(rnos):  # 先頭の「レース」以外は全部 R のリンク
            return None
        row = next((r for r in _TR_RE.findall(body) if _LABEL in _text(r)), None)
        if row is None:
            return None
        cells = _TD_RE.findall(row)
        idx = next((i for i, c in enumerate(cells) if _LABEL in _text(c)), None)
        if idx is None:
            return None
        cells = cells[idx + 1 :]
        if len(cells) < len(rnos):
            return None
        cells = cells[-len(rnos) :]
        times: dict[int, dt.time] = {}
        for rno, cell in zip(rnos, cells, strict=True):
            t = _parse_time(_text(cell))
            if t is not None:
                times[rno] = t
        return CloseSchedule(
            times=times,
            changed_notice=CHANGED_NOTICE in text,
            day_label=_day_label(text, date),
        )
    return None


def parse_close_schedule(text: str, date: dt.date, jcd: str) -> CloseSchedule | None:
    """ページ（`decode_page` の結果）の締切予定時刻の表を読む。読めなければ None。"""
    try:
        return _parse(text, date, jcd)
    except Exception:
        return None


def _pages_dir(data_dir: Path | str, date: dt.date) -> Path:
    # today.today_page_path と同じ置き場（today を import すると循環しうる）
    return Path(data_dir) / "today" / "pages" / "beforeinfo" / f"{date:%Y%m%d}"


def venue_schedule(data_dir: Path | str, date: dt.date, jcd: str) -> VenueSchedule | None:
    """場の保存済み直前情報ページのうち、表が読める最新のものの一覧。無ければ None。"""
    try:
        d = _pages_dir(data_dir, date)
        found: list[tuple[str, str]] = []
        for p in d.iterdir():
            m = _NAME_RE.fullmatch(p.name)
            if m is not None and m.group(1) == jcd:
                found.append((m.group(3), p.name))
        for hms, name in sorted(found, reverse=True):
            try:
                at = dt.datetime.combine(
                    date, dt.time(int(hms[:2]), int(hms[2:4]), int(hms[4:])), JST
                )
                sched = parse_close_schedule(
                    parse_pages.decode_page((d / name).read_bytes()), date, jcd
                )
            except Exception:
                continue
            if sched is not None:
                return VenueSchedule(schedule=sched, fetched_at=at, source=name)
    except Exception:
        return None
    return None


def _sched(schedule: CloseSchedule | VenueSchedule | None) -> CloseSchedule | None:
    return schedule.schedule if isinstance(schedule, VenueSchedule) else schedule


def close_of(
    programmed: dt.time | None, schedule: CloseSchedule | VenueSchedule | None, rno: int
) -> dt.time | None:
    """今の締切。表の時刻が番組表以後ならそれ、それ以外（表なし・R なし・番組表より前）は番組表。"""
    if programmed is None:
        return None
    s = _sched(schedule)
    t = s.times.get(rno) if s is not None else None
    if t is not None and t >= programmed:
        return t
    return programmed


def is_closed(schedule: VenueSchedule, rno: int, programmed: dt.time | None) -> bool:
    """表の時刻が番組表と違い、その時刻が取得時刻以前なら締切済み（中止の処理などの過去の時刻）。"""
    t = schedule.schedule.times.get(rno)
    if t is None or t == programmed:
        return False
    return dt.datetime.combine(schedule.fetched_at.date(), t, JST) <= schedule.fetched_at
