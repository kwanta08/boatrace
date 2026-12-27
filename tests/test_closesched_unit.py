"""closesched の形の検査（評価 R1 の指摘）。形が違う表は None で、別の行・列は読まない。"""

from __future__ import annotations

import datetime as dt

from boatev import closesched

D = dt.date(2026, 1, 15)


def _link(r: int) -> str:
    return (
        f'<th><a href="/owpc/pc/race/beforeinfo?rno={r}&amp;jcd=04&amp;hd=20260115">{r}R</a></th>'
    )


def _t(s: str) -> dt.time:
    return dt.datetime.strptime(s, "%H:%M").time()


def test_second_body_row_is_not_read() -> None:
    text = (
        "<thead><tr><th>レース</th>" + "".join(_link(r) for r in (1, 2, 3)) + "</tr></thead>"
        "<tbody><tr><td>締切予定時刻</td><td>10:00</td><td>10:30</td><td>11:00</td></tr>"
        "<tr><td>発売開始</td><td>08:00</td><td>08:10</td><td>08:20</td></tr></tbody>"
    )
    got = closesched.parse_close_schedule(text, D, "04")
    assert got is not None
    assert got.times == {1: _t("10:00"), 2: _t("10:30"), 3: _t("11:00")}


def test_label_row_after_other_row() -> None:
    text = (
        "<thead><tr><th>レース</th>" + _link(1) + _link(2) + "</tr></thead>"
        "<tbody><tr><td>発売開始</td><td>08:00</td><td>08:10</td></tr>"
        "<tr><td>締切予定時刻</td><td>10:00</td><td>10:30</td></tr></tbody>"
    )
    got = closesched.parse_close_schedule(text, D, "04")
    assert got is not None and got.times == {1: _t("10:00"), 2: _t("10:30")}


def test_heading_without_link_is_none() -> None:
    text = (
        "<thead><tr><th>レース</th>" + _link(1) + "<th>2R</th>" + _link(3) + _link(4) + "</tr>"
        "</thead><tbody><tr><td>締切予定時刻</td><td>10:00</td><td>10:30</td>"
        "<td>11:00</td><td>11:30</td></tr></tbody>"
    )
    assert closesched.parse_close_schedule(text, D, "04") is None
