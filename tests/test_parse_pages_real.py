"""実ページ（tests/fixtures/real/pages/、git 管理外）での照合。無ければ skip する。"""

import datetime as dt
from pathlib import Path

import pytest

from boatev.parse_pages import parse_beforeinfo_page, parse_odds_page

REAL = Path(__file__).resolve().parent / "fixtures" / "real" / "pages"


def _page(kind: str, day: str, name: str) -> str:
    path = REAL / kind / day / f"{name}.html"
    if not path.is_file():
        pytest.skip(f"実ファイルが無い: {path}")
    return path.read_text(encoding="utf-8")


def _parse(kind: str, day: str, name: str):
    jcd, rno = name.split("_")
    date = dt.datetime.strptime(day, "%Y%m%d").date()
    fn = parse_odds_page if kind == "odds" else parse_beforeinfo_page
    return fn(_page(kind, day, name), date, jcd, int(rno))


ODDS = [
    ("20261208", "03_01", {1: 1.9, 2: 6.0, 3: 4.5, 4: 4.5, 5: 7.0, 6: 15.6}),
    ("20261208", "03_12", {1: 1.2, 2: 5.2, 3: 7.9, 4: 7.5, 5: 18.7, 6: 25.0}),
    ("20231209", "01_01", {1: 1.5, 2: 9.2, 3: 9.2, 4: 9.2, 5: 3.9, 6: 9.2}),
]

BEFORE = [
    (
        "20261208",
        "03_01",
        [6.76, 6.65, 6.69, 6.64, 6.71, 6.69],
        [0.5] * 6,
        ["", "リング×1", "", "", "", ""],
        ("晴", "西", 1, 5, "16:04現在"),
    ),
    (
        "20261208",
        "03_12",
        [6.78, 6.75, 6.89, 6.81, 6.74, 6.85],
        [1.5, 1.0, 1.5, 1.0, 0.5, 1.0],
        [""] * 6,
        ("晴", "南西", 1, 5, "11R時点"),
    ),
    (
        "20231209",
        "01_01",
        [6.67, 6.80, 6.78, 6.75, 6.75, 6.83],
        [-0.5, -0.5, 0.0, -0.5, 0.0, -0.5],
        [""] * 6,
        ("晴", "西", 2, 1, "20:45現在"),
    ),
]


@pytest.mark.parametrize(("day", "name", "expected"), ODDS)
def test_real_odds(day, name, expected):
    p = _parse("odds", day, name)
    assert p.final is True
    assert p.odds == expected
    assert p.absent == ()
    assert p.race_id == f"{day}{name.replace('_', '')}"


@pytest.mark.parametrize(("day", "name", "exh", "tilt", "parts", "weather"), BEFORE)
def test_real_beforeinfo(day, name, exh, tilt, parts, weather):
    p = _parse("beforeinfo", day, name)
    assert [b.exhibition_time for b in p.boats] == exh
    assert [b.tilt for b in p.boats] == tilt
    assert [b.parts_changed for b in p.boats] == parts
    assert [b.exhibition_course for b in p.boats] == [1, 2, 3, 4, 5, 6]
    assert (p.weather, p.wind_dir, p.wind_speed, p.wave, p.weather_as_of) == weather


# 欠場のある実ページ（取得・実表記確認済み）。(日, jcd_rno, 欠場の艇番)
# odds は td.oddsPoint.is-miss.is-fColor1「欠場」、
# beforeinfo は tbody.is-fs12.is-miss で展示項目空欄・スタート展示から除外。
ABSENT = [("20231209", "21_10", 1), ("20231209", "19_08", 2), ("20261109", "02_07", 3)]


@pytest.mark.parametrize(("day", "name", "boat"), ABSENT)
def test_real_absent_boat_pages(day, name, boat):
    o = _parse("odds", day, name)
    assert boat in o.absent
    assert o.absent == (boat,)
    assert boat not in o.odds
    assert sorted(o.odds) == [i for i in range(1, 7) if i != boat]
    b = _parse("beforeinfo", day, name)
    assert len(b.boats) == 6
    ab = b.boats[boat - 1]
    assert ab.boat == boat
    assert ab.exhibition_time is None
    assert ab.exhibition_course is None
    assert ab.tilt is None
