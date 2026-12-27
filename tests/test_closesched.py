"""s27 締切一覧の読み取り（`boatev.closesched`）の受入テスト（C1〜C3）。

基準は .claude/loop/s27-close-time-delay/plan.md の C1〜C3（2.1）、名前は api.md。
合成ページは `tests/fixtures/pages/` の直前情報・オッズの「締切予定時刻」の表をテストの中で
差し替えて作る（`page`）。実ページ（git 外の `tests/fixtures/real/pages/close_schedule/`）は
無ければ skip。期待値は番組表（processed の races）とページを開いて確かめた値。

`page`・`table_html` は today・snapshot・autorun の受入テストからも使う。
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest
from today_helpers import D, beforeinfo_page, blank_beforeinfo_page, odds_page

from boatev import parse_pages, shadow, today
from boatev.today import JST

try:
    from boatev import closesched
except ImportError:  # W1 の前（受入テストは赤）
    closesched = None

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "real" / "pages" / "close_schedule"


@pytest.fixture(autouse=True)
def _need_module():
    if closesched is None:
        pytest.fail("boatev.closesched が無い（W1 の前）")


# ---------------------------------------------------------------- 合成ページ（共用）

NOTICE_HTML = (
    '<div class="h-clear"> <ul class="notes2 h-floatR"> '
    "<li>締切予定時刻が変更されております。ご注意ください。</li> </ul></div>\r\n"
)
_TABLE_RE = re.compile(r'<thead class="is-fs13">.*?</tbody>', re.S)

Times = Mapping[int, "dt.time | str | None"]


def _cell(v) -> str:
    if v is None:
        return "&nbsp;"
    if isinstance(v, dt.time):
        return f"{v:%H:%M}"
    return v


def table_html(
    date: dt.date,
    jcd: str,
    times: Times,
    *,
    kind: str = "beforeinfo",
    rnos: Iterable[int] = range(1, 13),
    cells: list[str] | None = None,
) -> str:
    """実ページの形の締切予定時刻の表（見出しは場の R のリンク、本体は R ごとの時刻）。

    times に無い R は空のセル。cells を渡せば本体のセルをそのまま使う（形の崩れたページ用）。
    """
    rnos = list(rnos)
    path = "oddstf" if kind == "odds" else "beforeinfo"
    head = "".join(
        f'<th><a href="/owpc/pc/race/{path}?rno={r}&amp;jcd={jcd}&amp;hd={date:%Y%m%d}">'
        f"{r}R</a></th>"
        for r in rnos
    )
    if cells is None:
        cells = [_cell(times.get(r)) for r in rnos]
    body = "".join(f'<td class=" ">{c}</td>' for c in cells)
    return (
        '<thead class="is-fs13">\r\n<tr><th class="is-fs14" colspan="2">レース</th>'
        f"{head}</tr>\r\n</thead>\r\n"
        f'<tbody><tr><td class="is-fs14" colspan="2">締切予定時刻</td>{body}</tr></tbody>'
    )


def day_tab_html(date: dt.date, label: str) -> str:
    """当日のタブ（実ページの tab2_tabs の形。前日のタブも 1 つ置く）。"""
    prev = date - dt.timedelta(days=1)
    return (
        '<ul class="tab2_tabs">\r\n'
        f'<li><a class="tab2_inner" href="/owpc/pc/race/beforeinfo?rno=1&amp;jcd=04&amp;'
        f'hd={prev:%Y%m%d}">{prev.month}月{prev.day}日<span>初日</span></a></li>\r\n'
        f'<li class="is-active2"><span class="tab2_inner">{date.month}月{date.day}日'
        f"<span>{label}</span></span></li>\r\n</ul>\r\n"
    )


def page(
    kind: str = "beforeinfo",
    *,
    date: dt.date = D,
    jcd: str = "04",
    rno: int = 3,
    times: Times | None = None,
    table: bool = True,
    notice: bool = False,
    day: str | None = None,
    day_date: dt.date | None = None,
    blank: bool = False,
    rnos: Iterable[int] = range(1, 13),
    cells: list[str] | None = None,
) -> bytes:
    """合成の直前情報（blank=True は展示前）かオッズのページの表を差し替えたもの。

    table=False は表を消す。notice は変更の注記、day は当日のタブの表示（day_date はタブの日付）。
    """
    if kind == "odds":
        base = odds_page(date, jcd, rno)
    elif blank:
        assert date == D
        base = blank_beforeinfo_page(jcd=jcd, rno=rno)
    else:
        base = beforeinfo_page(date, jcd, rno)
    text = base.decode("utf-8")
    new = table_html(date, jcd, times or {}, kind=kind, rnos=rnos, cells=cells) if table else ""
    text, n = _TABLE_RE.subn(lambda m: new, text, count=1)
    assert n == 1
    extra = NOTICE_HTML if notice else ""
    if day is not None:
        extra += day_tab_html(day_date or date, day)
    assert text.count("</body>") == 1
    return text.replace("</body>", extra + "</body>").encode("utf-8")


def swap(body: bytes, old: str, new: str) -> bytes:
    text = body.decode("utf-8")
    assert text.count(old) == 1, old
    return text.replace(old, new).encode("utf-8")


def parse(body: bytes, date: dt.date = D, jcd: str = "04"):
    return closesched.parse_close_schedule(parse_pages.decode_page(body), date, jcd)


def t(s: str) -> dt.time:
    return dt.datetime.strptime(s, "%H:%M").time()


def times_of(s: str) -> dict[int, dt.time]:
    return {i + 1: t(x) for i, x in enumerate(s.split())}


def save_before(data_dir: Path, date: dt.date, name: str, body: bytes) -> Path:
    """本判定の保存ページの置き場（`today.today_page_path` の名前）に置く。"""
    p = Path(data_dir) / "today" / "pages" / "beforeinfo" / f"{date:%Y%m%d}" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return p


# ---------------------------------------------------------------- C1 実ページ（無ければ skip）

# 番組表（processed の races）の締切
OMURA_1225 = "15:17 15:53 16:26 16:55 17:22 17:51 18:18 18:46 19:16 19:48 20:16 20:45"
MIYAJIMA_1226 = "10:14 10:38 11:06 11:32 12:01 12:26 12:55 13:24 13:58 14:22 14:49 15:25"
MIKUNI_1226 = "08:47 09:13 09:39 10:05 10:33 11:03 11:35 12:06 12:39 13:13 13:49 14:27"
V03_1226 = "10:59 11:25 11:51 12:17 12:43 13:09 13:35 14:02 14:30 14:59 15:29 16:00"
OMURA_1225_CANCELLING = "15:17 15:53 16:26 16:55 17:22 18:19 18:20 18:26 18:32 18:38 18:44 19:11"
D1225 = dt.date(2026, 12, 25)
D1226 = dt.date(2026, 12, 26)

# ファイル → (場, 日, 表の 12 個, 注記, 当日のタブ)
REAL_PAGES: dict[str, tuple[str, dt.date, str, bool, str]] = {
    "beforeinfo/20261225/24_06_174413.html": (
        "24",
        D1225,
        "15:17 15:53 16:26 16:55 17:22 18:01 18:28 18:56 19:26 19:58 20:26 20:55",
        True,
        "２日目",
    ),
    "beforeinfo/20261225/24_08_183913.html": (
        "24",
        D1225,
        "15:17 15:53 16:26 16:55 17:22 18:19 18:20 18:26 18:32 18:43 18:53 19:03",
        True,
        "２日目",
    ),
    "beforeinfo/20261225/24_09_190913.html": ("24", D1225, OMURA_1225_CANCELLING, True, "２日目"),
    "beforeinfo/20261225/24_12_204114.html": ("24", D1225, OMURA_1225_CANCELLING, False, "２日目"),
    "beforeinfo/20261226/03_01_105213.html": ("03", D1226, V03_1226, False, "２日目"),
    "beforeinfo/20261226/10_01_084015.html": ("10", D1226, MIKUNI_1226, False, "３日目"),
    "beforeinfo/20261226/10_02_090614.html": ("10", D1226, MIKUNI_1226, False, "順延"),
    "beforeinfo/20261226/10_04_095812.html": (
        "10",
        D1226,
        "09:47 09:48 09:50 09:51 10:02 10:12 10:22 10:32 10:42 10:52 11:02 11:12",
        True,
        "順延",
    ),
    "beforeinfo/20261226/10_05_102614.html": (
        "10",
        D1226,
        "09:47 09:48 09:50 09:51 09:57 10:03 10:09 10:15 10:26 10:36 10:46 10:56",
        True,
        "順延",
    ),
    "beforeinfo/20261226/10_12_142212.html": (
        "10",
        D1226,
        "09:47 09:48 09:50 09:51 09:57 10:03 10:09 10:15 10:21 10:27 10:33 10:44",
        False,
        "順延",
    ),
    "beforeinfo/20261226/17_06_121914.html": (
        "17",
        D1226,
        "10:14 10:38 11:06 11:32 12:01 12:36 13:05 13:34 14:08 14:32 14:59 15:35",
        True,
        "２日目",
    ),
    "beforeinfo/20261226/17_06_122229.html": (
        "17",
        D1226,
        "10:14 10:38 11:06 11:32 12:01 12:36 13:05 13:34 14:08 14:32 14:59 15:35",
        True,
        "２日目",
    ),
    "beforeinfo/20261226/24_01_151015.html": (
        "24",
        D1226,
        "16:16 16:38 17:00 17:22 17:44 18:06 18:28 18:50 19:17 19:49 20:17 20:45",
        True,
        "３日目",
    ),
    "beforeinfo/20261226/24_12_204113.html": (
        "24",
        D1226,
        "16:28 16:49 17:15 18:03 18:27 18:47 19:07 19:27 19:47 20:16 20:35 20:54",
        True,
        "３日目",
    ),
    "odds/20261226/03_01_105214.html": ("03", D1226, V03_1226, False, "２日目"),
    "odds/20261226/17_06_T10_121631.html": ("17", D1226, MIYAJIMA_1226, False, "２日目"),
}


def real(rel: str) -> Path:
    p = REAL / rel
    if not p.is_file():
        pytest.skip(f"実ページが無い: {p}")
    return p


@pytest.mark.parametrize("rel", list(REAL_PAGES))
def test_real_pages_table_notice_and_tab(rel: str) -> None:
    jcd, date, times, notice, label = REAL_PAGES[rel]
    got = parse(real(rel).read_bytes(), date, jcd)
    assert got is not None
    assert got.times == times_of(times)
    assert got.changed_notice is notice
    assert got.day_label == label
    assert got.day_cancelled is (label == "順延")
    # 見出しの場・日付が違えば読まない
    assert parse(real(rel).read_bytes(), date, "01") is None
    assert parse(real(rel).read_bytes(), date - dt.timedelta(days=1), jcd) is None


def test_real_pages_named_cases() -> None:
    """C1 の確かめ方に挙げた実ページの要点（大村 12R・宮島 6R・三国・変更なし・T-10）。"""
    omura = parse(real("beforeinfo/20261226/24_12_204113.html").read_bytes(), D1226, "24")
    assert omura.times[12] == t("20:54") and omura.changed_notice
    miya = parse(real("beforeinfo/20261226/17_06_122229.html").read_bytes(), D1226, "17")
    assert (miya.times[6], miya.times[7]) == (t("12:36"), t("13:05"))
    mikuni = parse(real("beforeinfo/20261226/10_02_090614.html").read_bytes(), D1226, "10")
    assert mikuni.day_label == "順延" and mikuni.day_cancelled
    v03 = parse(real("beforeinfo/20261226/03_01_105213.html").read_bytes(), D1226, "03")
    assert v03.times == times_of(V03_1226) and not v03.changed_notice  # 変更なし = 番組表
    t10 = parse(real("odds/20261226/17_06_T10_121631.html").read_bytes(), D1226, "17")
    assert t10.times[6] == t("12:26")  # T-10（12:16）のオッズページではまだ番組表のまま


def test_real_cancelling_page_close_of_and_is_closed(tmp_path: Path) -> None:
    """大村 12/25 18:39：6R〜9R は過去の中止の時刻（締切済み）、10R〜12R は番組表より早い未来の
    時刻（追わない＝番組表の締切、締切済みでもない）、1R〜5R は番組表と同じ。"""
    rel = "beforeinfo/20261225/24_08_183913.html"
    save_before(tmp_path / "data", D1225, "24_08_183913.html", real(rel).read_bytes())
    vs = closesched.venue_schedule(tmp_path / "data", D1225, "24")
    assert vs is not None
    assert vs.fetched_at == dt.datetime(2026, 12, 25, 18, 39, 13, tzinfo=JST)
    assert vs.source == "24_08_183913.html"
    programmed = times_of(OMURA_1225)
    closed = {r for r in range(1, 13) if closesched.is_closed(vs, r, programmed[r])}
    assert closed == {6, 7, 8, 9}
    for r in (10, 11, 12):
        assert closesched.close_of(programmed[r], vs, r) == programmed[r]
    for r in range(1, 6):
        assert closesched.close_of(programmed[r], vs, r) == programmed[r]


def test_real_delay_pages_close_of(tmp_path: Path) -> None:
    rel = "beforeinfo/20261226/17_06_121914.html"
    save_before(tmp_path / "data", D1226, "17_06_121914.html", real(rel).read_bytes())
    vs = closesched.venue_schedule(tmp_path / "data", D1226, "17")
    programmed = times_of(MIYAJIMA_1226)
    assert closesched.close_of(programmed[6], vs, 6) == t("12:36")
    assert closesched.close_of(programmed[7], vs, 7) == t("13:05")
    assert closesched.close_of(programmed[5], vs, 5) == programmed[5]
    assert not any(closesched.is_closed(vs, r, programmed[r]) for r in range(1, 13))


# ---------------------------------------------------------------- C1 合成ページ


def test_constant_and_fixture_pages() -> None:
    assert closesched.CHANGED_NOTICE == "締切予定時刻が変更されております"
    # 既存の合成フィクスチャ（04・2026-01-15 の 1R・2R だけの表、注記・タブなし）
    for body in (beforeinfo_page(), odds_page()):
        got = parse(body)
        assert got is not None
        assert got.times == {1: t("10:45"), 2: t("11:14")}
        assert got.changed_notice is False
        assert got.day_label is None and got.day_cancelled is False
        assert parse(body, D, "20") is None  # 見出しの場が違う
        assert parse(body, D + dt.timedelta(days=1), "04") is None  # 日付が違う


@pytest.mark.parametrize("kind", ["beforeinfo", "odds"])
def test_synthetic_table_notice_and_tab(kind: str) -> None:
    body = page(kind, times={1: "10:45", 2: "11:24", 3: "9:05"}, notice=True, day="順延")
    got = parse(body)
    assert got.times == {1: t("10:45"), 2: t("11:24"), 3: t("09:05")}
    assert got.changed_notice is True
    assert got.day_label == "順延" and got.day_cancelled is True


@pytest.mark.parametrize(
    ("label", "cancelled"), [("中止", True), ("２日目", False), ("初日", False)]
)
def test_day_label(label: str, cancelled: bool) -> None:
    got = parse(page(times={1: "10:45"}, day=label))
    assert got.day_label == label and got.day_cancelled is cancelled


def test_day_tab_of_other_date_is_not_read() -> None:
    got = parse(page(times={1: "10:45"}, day="順延", day_date=D - dt.timedelta(days=1)))
    assert got is not None
    assert got.day_label is None and got.day_cancelled is False


def test_non_time_cells_drop_only_that_race() -> None:
    cells = ["10:45", "中止", "25:10", "9:05", "&nbsp;", "10:60", "", "11:5", "12:30"]
    got = parse(page(rnos=range(1, 10), cells=cells))
    assert got.times == {1: t("10:45"), 4: t("09:05"), 9: t("12:30")}


def test_last_n_cells_follow_the_heading() -> None:
    # 「締切予定時刻」の後に余分なセル（合成フィクスチャの &nbsp; のような）があっても後ろの N 個
    got = parse(page(rnos=range(1, 4), cells=["&nbsp;", "10:00", "10:30", "11:00"]))
    assert got.times == {1: t("10:00"), 2: t("10:30"), 3: t("11:00")}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(lambda: page(table=False), id="no-table"),
        pytest.param(lambda: page(rnos=range(1, 13), cells=["10:00"] * 11), id="too-few-cells"),
        pytest.param(lambda: page(rnos=[1, 2, 2, 3], times={1: "10:00"}), id="duplicate-r"),
        pytest.param(lambda: page(rnos=[1, 3, 2], times={1: "10:00"}), id="decreasing-r"),
        pytest.param(
            lambda: swap(page(times={1: "10:00"}), "rno=5&amp;jcd=04", "rno=5&amp;jcd=05"),
            id="mixed-venue",
        ),
        pytest.param(
            lambda: swap(
                page(times={1: "10:00"}),
                "rno=7&amp;jcd=04&amp;hd=20260115",
                "rno=7&amp;jcd=04&amp;hd=20260116",
            ),
            id="mixed-date",
        ),
        pytest.param(lambda: b"", id="empty"),
        pytest.param(lambda: "締切予定時刻".encode(), id="label-only"),
        pytest.param(
            lambda: (
                "<table><thead></thead><tbody><tr><td>締切予定時刻</td></tr></tbody></table>"
            ).encode(),
            id="empty-table",
        ),
    ],
)
def test_unreadable_table_is_none(body) -> None:
    assert parse(body()) is None


def test_page_without_change_has_no_change() -> None:
    programmed = {r: dt.time(9 + r, 30) for r in range(1, 13)}
    got = parse(page(times=programmed))
    assert got.times == programmed and not got.changed_notice
    assert all(closesched.close_of(programmed[r], got, r) == programmed[r] for r in programmed)


# ---------------------------------------------------------------- C2 保存ページから場の最新の一覧


def test_venue_schedule_latest_readable_page(tmp_path: Path) -> None:
    data = tmp_path / "data"
    save_before(data, D, "04_03_100000.html", page(times={3: "11:50"}))
    save_before(data, D, "04_05_110000.html", page(rno=5, times={3: "11:55", 5: "12:58"}))
    vs = closesched.venue_schedule(data, D, "04")
    assert vs.source == "04_05_110000.html"
    assert vs.fetched_at == dt.datetime(2026, 1, 15, 11, 0, 0, tzinfo=JST)
    assert vs.schedule.times == {3: t("11:55"), 5: t("12:58")}
    # 最新が読めない（表なし・壊れた）なら 1 つ前の読めるもの
    save_before(data, D, "04_06_113000.html", page(rno=6, table=False))
    save_before(data, D, "04_07_114500.html", b"\x00not a page")
    vs = closesched.venue_schedule(data, D, "04")
    assert vs.source == "04_05_110000.html"
    # str のパスも受ける
    assert closesched.venue_schedule(str(data), D, "04") == vs


def test_venue_schedule_ignores_other_venues_days_and_snapshot_pages(tmp_path: Path) -> None:
    data = tmp_path / "data"
    save_before(data, D, "04_03_100000.html", page(times={3: "11:50"}))
    later = page(times={3: "12:30"})
    # 他の場（見出しも 20 のページ）・他の日・名前の形が違うもの
    save_before(data, D, "20_03_120000.html", page(jcd="20", times={3: "12:30"}))
    save_before(data, D + dt.timedelta(days=1), "04_03_120000.html", later)
    for name in (
        "04_03_1200.html",
        "04_03_120000.html.tmp",
        "x04_03_120000.html",
        "04_3_120000.html",
    ):
        save_before(data, D, name, later)
    # スナップショットのページ・本判定のオッズページ
    snap = shadow.pages_dir(data, D) / "04_03_T10_120000.html"
    snap.parent.mkdir(parents=True)
    snap.write_bytes(page("odds", times={3: "12:30"}))
    odds = today.today_dir(data) / "pages" / "odds" / f"{D:%Y%m%d}" / "04_03_120000.html"
    odds.parent.mkdir(parents=True)
    odds.write_bytes(page("odds", times={3: "12:30"}))
    vs = closesched.venue_schedule(data, D, "04")
    assert vs.source == "04_03_100000.html"
    assert vs.schedule.times == {3: t("11:50")}


def test_venue_schedule_none(tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert closesched.venue_schedule(data, D, "04") is None  # フォルダなし
    save_before(data, D, "04_03_100000.html", page(table=False))
    save_before(data, D, "04_04_110000.html", b"garbage")
    assert closesched.venue_schedule(data, D, "04") is None  # どれも読めない


def test_today_page_path_names_are_read(tmp_path: Path) -> None:
    """本判定の保存先の名前（today_page_path）をそのまま読む。"""
    data = tmp_path / "data"
    at = dt.datetime(2026, 1, 15, 11, 36, 3, 500000, tzinfo=JST)
    p = today.today_page_path(data, "beforeinfo", "04", 3, D, at)
    p.parent.mkdir(parents=True)
    p.write_bytes(page(times={3: "11:54"}))
    vs = closesched.venue_schedule(data, D, "04")
    assert vs.source == p.name == "04_03_113603.html"
    assert vs.fetched_at == dt.datetime(2026, 1, 15, 11, 36, 3, tzinfo=JST)


# ---------------------------------------------------------------- C3 今の締切・締切済み


def _cs(times: Mapping[int, str], **kw):
    return closesched.CloseSchedule(
        times={r: t(v) for r, v in times.items()},
        changed_notice=kw.get("notice", False),
        day_label=kw.get("day"),
    )


def _vs(times: Mapping[int, str], fetched: str):
    h, m, s = (int(x) for x in fetched.split(":"))
    return closesched.VenueSchedule(
        schedule=_cs(times),
        fetched_at=dt.datetime(2026, 1, 15, h, m, s, tzinfo=JST),
        source=f"04_01_{h:02d}{m:02d}{s:02d}.html",
    )


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ({3: "11:54"}, "11:54"),  # 遅れ → その時刻
        ({3: "11:44"}, "11:44"),  # 番組表と同じ
        ({3: "11:30"}, "11:44"),  # 番組表より前 → 番組表（追わない）
        ({4: "12:30"}, "11:44"),  # その R が無い → 番組表
        ({}, "11:44"),
    ],
)
def test_close_of(table, expected) -> None:
    prog = t("11:44")
    assert closesched.close_of(prog, _cs(table), 3) == t(expected)
    assert closesched.close_of(prog, _vs(table, "11:36:03"), 3) == t(expected)


def test_close_of_without_table_or_programmed() -> None:
    assert closesched.close_of(t("11:44"), None, 3) == t("11:44")
    assert closesched.close_of(None, _cs({3: "11:54"}), 3) is None
    assert closesched.close_of(None, None, 3) is None


def test_day_cancelled_property() -> None:
    assert _cs({}, day="順延").day_cancelled is True
    assert _cs({}, day="12月26日 中止").day_cancelled is True
    assert _cs({}, day="３日目").day_cancelled is False
    assert _cs({}).day_cancelled is False


@pytest.mark.parametrize(
    ("table_time", "programmed", "fetched", "expected"),
    [
        ("18:19", "17:51", "18:39:13", True),  # 番組表より後の過去の時刻（中止の処理）
        ("18:19", "18:46", "18:39:13", True),  # 番組表より前の過去の時刻
        ("18:39", "18:46", "18:39:00", True),  # 取得時刻ちょうど
        ("18:43", "19:48", "18:39:13", False),  # 番組表より早い未来の時刻
        ("19:00", "18:46", "18:39:13", False),  # 遅れ（未来）
        ("17:51", "17:51", "18:39:13", False),  # 番組表と同じ時刻が過ぎただけ
    ],
)
def test_is_closed(table_time, programmed, fetched, expected) -> None:
    vs = _vs({6: table_time}, fetched)
    assert closesched.is_closed(vs, 6, t(programmed)) is expected


def test_is_closed_without_time_for_race() -> None:
    vs = _vs({6: "18:19"}, "18:39:13")
    assert closesched.is_closed(vs, 7, t("18:18")) is False


def test_real_dir_latest_page_per_venue(tmp_path: Path) -> None:
    """実ページのフォルダ全体を本判定の置き場に写しても、場ごとに最新が選ばれる。"""
    src = REAL / "beforeinfo" / "20261226"
    if not src.is_dir():
        pytest.skip(f"実ページが無い: {src}")
    dest = tmp_path / "data" / "today" / "pages" / "beforeinfo" / "20261226"
    shutil.copytree(src, dest)
    got = {
        jcd: closesched.venue_schedule(tmp_path / "data", D1226, jcd).source
        for jcd in ("03", "10", "17", "24")
    }
    assert got == {
        "03": "03_01_105213.html",
        "10": "10_12_142212.html",
        "17": "17_06_122229.html",
        "24": "24_12_204113.html",
    }
