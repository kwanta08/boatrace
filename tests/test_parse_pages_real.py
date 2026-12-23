"""実ページ（tests/fixtures/real/pages/、git 管理外）での照合。無ければ skip する。"""

import dataclasses
import datetime as dt
from pathlib import Path

import pytest

from boatev.config import load_config
from boatev.pageparse import run_pageparse
from boatev.pages import page_path
from boatev.parse import read_processed
from boatev.parse_pages import (
    BeforeExhibitionError,
    ParseError,
    parse_beforeinfo_page,
    parse_odds_page,
)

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


# s13：単勝 0.0（票数 0 の表示）・風向の空欄・スタート展示の空欄の実ページ。
# (日, jcd_rno, odds の艇と値, 0.0 の艇, 欠場の艇)。すべてテスト期間外。
ZERO_VOTES = [
    ("20240701", "09_09", {1: 1.0, 3: 12.9, 4: 16.1, 5: 10.7, 6: 32.2}, (2,), ()),
    ("20240724", "22_01", {1: 1.0, 2: 146.2}, (3, 4, 5, 6), ()),
    ("20240723", "14_10", {1: 1.2, 2: 6.3, 3: 3.0, 5: 51.0, 6: 51.0}, (4,), ()),
    ("20240701", "18_06", {1: 2.2, 2: 3.6, 3: 2.6, 4: 4.4, 5: 75.7}, (6,), ()),
    ("20240702", "17_11", {1: 1.8, 2: 3.9, 4: 2.6, 5: 6.3}, (6,), (3,)),
]


def _parse_zero(day: str, name: str, **kw):
    jcd, rno = name.split("_")
    date = dt.datetime.strptime(day, "%Y%m%d").date()
    return parse_odds_page(_page("odds", day, name), date, jcd, int(rno), **kw)


@pytest.mark.parametrize(("day", "name", "odds", "zero", "absent"), ZERO_VOTES)
def test_real_s13_zero_votes(day, name, odds, zero, absent):
    p = _parse_zero(day, name, accept_zero_votes=True)
    assert p.final is True
    assert p.zero_votes == zero
    assert p.absent == absent
    assert p.odds == odds
    assert set(p.odds).isdisjoint(zero)
    assert set(p.odds) | set(zero) | set(absent) == {1, 2, 3, 4, 5, 6}
    assert p.race_id == f"{day}{name.replace('_', '')}"


@pytest.mark.parametrize(("day", "name", "odds", "zero", "absent"), ZERO_VOTES)
def test_real_s13_zero_votes_rejected_by_default(day, name, odds, zero, absent):
    with pytest.raises(ParseError, match="0.0"):
        _parse_zero(day, name)


def test_real_s13_wind_blank():
    p = _parse("beforeinfo", "20240705", "11_01")
    assert p.wind_dir is None
    assert p.wind_speed is None
    assert p.wave is None
    assert p.weather_as_of == "0:00現在"
    assert p.weather == "晴"
    assert [b.boat for b in p.boats] == [1, 2, 3, 4, 5, 6]
    assert [b.exhibition_time for b in p.boats] == [6.74, 6.73, 6.75, 6.71, 6.78, 6.77]
    assert [b.tilt for b in p.boats] == [0.0, -0.5, 0.0, -0.5, -0.5, 0.0]
    assert [b.exhibition_course for b in p.boats] == [1, 2, 3, 4, 5, 6]


def test_real_s13_start_exhibition_blank():
    p = _parse("beforeinfo", "20241207", "24_01")
    assert [b.boat for b in p.boats] == [1, 2, 3, 4, 5, 6]
    assert [b.exhibition_course for b in p.boats] == [None] * 6
    assert [b.exhibition_time for b in p.boats] == [6.85, 6.77, 6.8, 6.78, 6.83, 6.85]
    assert [b.tilt for b in p.boats] == [-0.5, 0.0, 0.0, 0.0, -0.5, 0.0]
    assert (p.weather, p.wind_dir, p.wind_speed, p.wave, p.weather_as_of) == (
        "雨",
        "東",
        1,
        1,
        "22:51現在",
    )


def test_real_s13_canceled_beforeinfo_still_error():
    assert issubclass(BeforeExhibitionError, ParseError)
    with pytest.raises(BeforeExhibitionError):
        _parse("beforeinfo", "20240705", "11_12")


# s22：展示前の実ページ（締切 9 分前の唐津 10R、約 10.5 時間前の若松 12R）。テスト期間外
@pytest.mark.parametrize("name", ["23_10", "20_12"])
def test_real_s22_before_exhibition(name):
    with pytest.raises(BeforeExhibitionError):
        _parse("beforeinfo_pre_exhibition", "20261223", name)


def test_real_s13_pageparse_zero_votes(tmp_path, capsys):
    text = _page("odds", "20240724", "22_01")
    root = Path(__file__).resolve().parent.parent
    cfg = dataclasses.replace(
        load_config(root / "config.example.yaml"), role="exec", data_dir=tmp_path / "data"
    )
    date = dt.date(2024, 7, 24)
    dest = page_path(cfg.data_dir, "odds", "22", 1, date)
    dest.parent.mkdir(parents=True)
    dest.write_text(text, encoding="utf-8")
    capsys.readouterr()
    assert run_pageparse(cfg, date, date) == 0
    out = capsys.readouterr().out
    assert "単勝 0.0（票数 0、行を作らない） 4 艇" in out
    got = read_processed(cfg.data_dir, "odds_win").to_pylist()
    assert {r["boat"]: r["odds"] for r in got} == {1: 1.0, 2: 146.2}


def test_real_s13_four_digit_odds():
    # 6 号艇が 1035（<span class= is-fColor1>1035</span> で囲まれた整数表示）。テスト期間外
    p = _parse("odds", "20241008", "15_10")
    assert p.final is True
    assert p.odds == {1: 1.0, 2: 10.4, 3: 29.5, 4: 30.4, 5: 103.5, 6: 1035.0}
    assert p.zero_votes == ()
    assert p.absent == ()


def test_real_s13_weather_typhoon():
    p = _parse("beforeinfo", "20260921", "10_01")
    assert p.weather == "台風"
    assert p.wind_dir is None
    assert p.wind_speed is None
    assert p.wave is None
    assert p.weather_as_of == "0:00現在"
    assert [b.boat for b in p.boats] == [1, 2, 3, 4, 5, 6]
    assert [b.exhibition_time for b in p.boats] == [6.97, 7.09, 6.96, 7.04, 6.91, 6.99]
    assert [b.exhibition_course for b in p.boats] == [1, 2, 3, 4, 5, 6]
