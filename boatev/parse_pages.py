"""保存済みのオッズ・直前情報ページ（UTF-8 の HTML）を読む。標準ライブラリだけを使う。

形が想定と違うページは ParseError にする（未知の値を黙って通さない）。
"""

from __future__ import annotations

import datetime as dt
import html
import math
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from boatev.textnorm import ParseError

_VOID = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)  # 閉じタグを持たない要素

WEATHERS = frozenset({"晴", "曇り", "雨", "雪", "霧"})
_DIRS8 = ("北", "北東", "東", "南東", "南", "南西", "西", "北西")
_ODDS = re.compile(r"^(\d+)\.(\d)$")
_EXH_TIME = re.compile(r"^\d\.\d\d$")
_TILT = re.compile(r"^-?\d\.\d$")
_AS_OF = re.compile(r"^(?:\d{1,2}:\d{2}現在|\d{1,2}R時点)$")
_BOAT_CLASS = re.compile(r"^is-boatColor([1-6])$")
_WIND_IMG = re.compile(r"^is-wind(\d{1,3})$")
_DIR_IMG = re.compile(r"^is-direction(\d{1,3})$")
_BEFOREINFO_HEAD = [
    "枠",
    "写真",
    "ボートレーサー",
    "体重",
    "展示タイム",
    "チルト",
    "プロペラ",
    "部品交換",
    "前走成績",
]


# ---------------------------------------------------------------- 最小の DOM


class _Node:
    __slots__ = ("attrs", "children", "classes", "parent", "tag", "text")

    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.classes = frozenset(attrs.get("class", "").split())
        self.parent = parent
        self.children: list[_Node] = []
        self.text: list[str | _Node] = []  # 本文の断片と子ノードを出現順に並べる


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {}, None)
        self._cur = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {k: (v or "") for k, v in attrs}, self._cur)
        self._cur.children.append(node)
        self._cur.text.append(node)
        if tag not in _VOID:
            self._cur = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {k: (v or "") for k, v in attrs}, self._cur)
        self._cur.children.append(node)
        self._cur.text.append(node)

    def handle_endtag(self, tag: str) -> None:
        n: _Node | None = self._cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self._cur = n.parent

    def handle_data(self, data: str) -> None:
        self._cur.text.append(data)


def _parse_dom(page: str) -> _Node:
    b = _Builder()
    b.feed(page)
    b.close()
    return b.root


def _walk(node: _Node) -> Iterator[_Node]:
    """文書順（先行順）で子孫を返す。入れ子が深くても再帰しない（RecursionError にしない）。"""
    stack = list(reversed(node.children))
    while stack:
        c = stack.pop()
        yield c
        stack.extend(reversed(c.children))


def _raw_text(node: _Node) -> str:
    """子孫の本文を出現順につなぐ。再帰しない。"""
    parts: list[str] = []
    stack: list[str | _Node] = list(reversed(node.text))
    while stack:
        t = stack.pop()
        if isinstance(t, _Node):
            stack.extend(reversed(t.text))
        else:
            parts.append(t)
    return "".join(parts)


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", html.unescape(s)).strip()


def _text(node: _Node) -> str:
    return _norm(_raw_text(node))


def _find(root: _Node, tag: str, cls: str | None = None) -> list[_Node]:
    return [n for n in _walk(root) if n.tag == tag and (cls is None or cls in n.classes)]


def decode_page(raw: bytes) -> str:
    """UTF-8（strict）で復号する。失敗は ParseError。"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ParseError(f"UTF-8 として読めない: {e}") from e


# ---------------------------------------------------------------- 共通の検査


def _check_title(root: _Node, prefix: str) -> None:
    titles = _find(root, "title")
    if len(titles) != 1:
        raise ParseError(f"title が {len(titles)} 個（1 個のはず）")
    t = _text(titles[0])
    if not t.startswith(prefix):
        raise ParseError(f"title が違う: {t!r}（{prefix!r} で始まるはず）")


def _check_race(root: _Node, date: dt.date, jcd: str, rno: int) -> str:
    seen: set[tuple[str, str, str]] = set()
    for a in _find(root, "a"):
        href = a.attrs.get("href", "")
        if "racelist?" not in href:
            continue
        try:
            q = parse_qs(urlsplit(html.unescape(href)).query)
        except ValueError as e:  # urlsplit の「Invalid IPv6 URL」など
            raise ParseError(f"racelist のリンクを URL として読めない: {href!r}") from e
        try:
            seen.add((q["rno"][0], q["jcd"][0], q["hd"][0]))
        except (KeyError, IndexError) as e:
            raise ParseError(f"racelist のリンクの形が違う: {href!r}") from e
    if len(seen) != 1:
        raise ParseError(f"racelist のリンクが {len(seen)} 種類（1 種類のはず）")
    (got,) = seen
    want = (str(rno), jcd, f"{date:%Y%m%d}")
    got_norm = (str(int(got[0])) if re.fullmatch(r"[0-9]{1,4}", got[0]) else got[0], got[1], got[2])
    if got_norm != want:
        raise ParseError(f"ページのレースが違う: {got}（期待 {want}）")
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def _boat_of(td: _Node) -> int:
    ms = [m for c in td.classes if (m := _BOAT_CLASS.match(c))]
    if len(ms) != 1:
        raise ParseError("艇番のセルに is-boatColorN が無い")
    n = int(ms[0].group(1))
    if _text(td) != str(n):
        raise ParseError(f"艇番のセルの文字 {_text(td)!r} とクラス {n} が食い違う")
    return n


# ---------------------------------------------------------------- オッズ


@dataclass(frozen=True)
class OddsPage:
    race_id: str
    final: bool
    odds: dict[int, float]  # 欠場艇を含まない
    absent: tuple[int, ...]


def parse_odds_page(page: str, date: dt.date, jcd: str, rno: int) -> OddsPage:
    root = _parse_dom(page)
    _check_title(root, "オッズ(単勝・複勝)")
    race_id = _check_race(root, date, jcd, rno)

    tabs = _find(root, "p", "tab4_time")
    if len(tabs) != 1:
        raise ParseError(f"tab4_time が {len(tabs)} 個（1 個のはず）")
    final = _text(tabs[0]) == "締切時オッズ"

    nodes = list(_walk(root))
    labels = [
        i
        for i, n in enumerate(nodes)
        if n.tag == "span" and "title7_mainLabel" in n.classes and _text(n) == "単勝オッズ"
    ]
    if len(labels) != 1:
        raise ParseError(f"単勝オッズの見出しが {len(labels)} 個（1 個のはず）")
    table = next((n for n in nodes[labels[0] + 1 :] if n.tag == "table"), None)
    if table is None:
        raise ParseError("単勝オッズの見出しの後に表が無い")

    odds: dict[int, float] = {}
    absent: list[int] = []
    seen: list[int] = []
    for tr in _find(table, "tr"):
        tds = _find(tr, "td")
        points = [td for td in tds if "oddsPoint" in td.classes]
        if not points:
            continue  # thead の行など
        boats = [td for td in tds if any(_BOAT_CLASS.match(c) for c in td.classes)]
        if len(points) != 1 or len(boats) != 1:
            raise ParseError("単勝の行の形が違う（艇番・オッズのセルが 1 つずつではない）")
        boat = _boat_of(boats[0])
        seen.append(boat)
        val = _text(points[0])
        m = _ODDS.match(val)
        if m:
            v = float(val)
            if not math.isfinite(v):  # 桁が多すぎて inf になる
                raise ParseError(f"{boat} 号艇のオッズが未知の値: {val[:20]!r}…（{len(val)} 文字）")
            if v < 1.0:
                raise ParseError(f"{boat} 号艇のオッズが 1.0 未満: {val!r}")
            odds[boat] = v
        elif val == "欠場":
            absent.append(boat)
        else:
            raise ParseError(f"{boat} 号艇のオッズが未知の値: {val!r}")
    if sorted(seen) != [1, 2, 3, 4, 5, 6]:
        raise ParseError(f"単勝の表の艇番が 1〜6 を 1 行ずつではない: {seen}")
    return OddsPage(race_id, final, odds, tuple(sorted(absent)))


# ---------------------------------------------------------------- 直前情報


@dataclass(frozen=True)
class BoatInfo:
    boat: int
    exhibition_time: float | None
    exhibition_course: int | None
    tilt: float | None
    parts_changed: str


@dataclass(frozen=True)
class BeforeInfoPage:
    race_id: str
    boats: tuple[BoatInfo, ...]
    weather: str | None
    wind_dir: str | None
    wind_speed: int | None
    wave: int | None
    weather_as_of: str


def wind_direction(w: int, d: int) -> str:
    """ページの風向の画像番号 w（1〜16、17=無風）と会場の向き d（1〜16）から 8 方位にする。"""
    if w == 17:
        return "無風"
    if not (1 <= w <= 16 and 1 <= d <= 16):
        raise ParseError(f"風向の番号が範囲外: w={w}, d={d}")
    diff = w - d
    if diff % 2:
        raise ParseError(f"風向が 8 方位に乗らない: w={w}, d={d}")
    return _DIRS8[((diff // 2) * 45 + 180) % 360 // 45]


def _optional(value: str, pattern: re.Pattern[str], what: str) -> float | None:
    if value == "":
        return None
    if not pattern.match(value):
        raise ParseError(f"{what}が未知の値: {value!r}")
    return float(value)


def _class_number(node: _Node, pattern: re.Pattern[str]) -> int | None:
    ms = [m for c in node.classes if (m := pattern.match(c))]
    return int(ms[0].group(1)) if len(ms) == 1 else None


def _unit(root: _Node, kind: str) -> _Node:
    us = [n for n in _find(root, "div", "weather1_bodyUnit") if kind in n.classes]
    if len(us) != 1:
        raise ParseError(f"気象の {kind} が {len(us)} 個（1 個のはず）")
    return us[0]


def _label(unit: _Node, cls: str) -> str:
    ls = _find(unit, "span", cls)
    if len(ls) != 1:
        raise ParseError(f"気象の {cls} が {len(ls)} 個（1 個のはず）")
    return _text(ls[0])


def _parse_weather(
    root: _Node,
) -> tuple[str | None, str, int | None, int | None, str]:
    titles = _find(root, "p", "weather1_title")
    if len(titles) != 1:
        raise ParseError(f"weather1_title が {len(titles)} 個（1 個のはず）")
    title = _text(titles[0])
    if not title.startswith("水面気象情報"):
        raise ParseError(f"気象の見出しが違う: {title!r}")
    as_of = title.removeprefix("水面気象情報").strip()
    if not _AS_OF.match(as_of):
        raise ParseError(f"気象の時点が未知の形: {as_of!r}")

    weather = _label(_unit(root, "is-weather"), "weather1_bodyUnitLabelTitle")
    if weather == "":
        weather_v = None
    elif weather in WEATHERS:
        weather_v = weather
    else:
        raise ParseError(f"天候が未知の値: {weather!r}")

    def _measure(kind: str, unit_re: str) -> int | None:
        s = _label(_unit(root, kind), "weather1_bodyUnitLabelData")
        if s == "":
            return None
        m = re.match(rf"^(\d{{1,4}}){unit_re}$", s)
        if not m:
            raise ParseError(f"{kind} が未知の値: {s!r}")
        return int(m.group(1))

    speed = _measure("is-wind", "m")
    wave = _measure("is-wave", "cm")

    w_imgs = [p for p in _find(_unit(root, "is-windDirection"), "p") if _class_number(p, _WIND_IMG)]
    d_imgs = [p for p in _find(_unit(root, "is-direction"), "p") if _class_number(p, _DIR_IMG)]
    if len(w_imgs) != 1 or len(d_imgs) != 1:
        raise ParseError("風向の画像（is-windN / is-directionN）が 1 つずつではない")
    w = _class_number(w_imgs[0], _WIND_IMG)
    d = _class_number(d_imgs[0], _DIR_IMG)
    assert w is not None and d is not None
    return weather_v, wind_direction(w, d), speed, wave, as_of


def parse_beforeinfo_page(page: str, date: dt.date, jcd: str, rno: int) -> BeforeInfoPage:
    root = _parse_dom(page)
    _check_title(root, "直前情報")
    race_id = _check_race(root, date, jcd, rno)

    mains = []
    for table in _find(root, "table"):
        theads = [c for c in table.children if c.tag == "thead"]
        if not theads:
            continue
        trs = [c for c in theads[0].children if c.tag == "tr"]
        if trs and [_text(th) for th in _find(trs[0], "th")] == _BEFOREINFO_HEAD:
            mains.append(table)
    if len(mains) != 1:
        raise ParseError(f"直前情報の本体の表（列見出し）が {len(mains)} 個（1 個のはず）")
    bodies = [c for c in mains[0].children if c.tag == "tbody" and "is-fs12" in c.classes]
    if len(bodies) != 6:
        raise ParseError(f"艇ごとの tbody が {len(bodies)} 個（6 個のはず）")

    rows: dict[int, tuple[float | None, float | None, str]] = {}
    for body in bodies:
        trs = [c for c in body.children if c.tag == "tr"]
        if not trs:
            raise ParseError("tbody に行が無い")
        tds = [c for c in trs[0].children if c.tag == "td"]
        if len(tds) < 8:
            raise ParseError(f"艇の 1 行目のセルが {len(tds)} 個（8 個以上のはず）")
        boat = _boat_of(tds[0])
        if boat in rows:
            raise ParseError(f"{boat} 号艇が重複している")
        exh = _optional(_text(tds[4]), _EXH_TIME, f"{boat} 号艇の展示タイム")
        tilt = _optional(_text(tds[5]), _TILT, f"{boat} 号艇のチルト")
        groups = [u for u in _find(tds[7], "ul") if "labelGroup1" in u.classes]
        if len(groups) != 1:
            raise ParseError(f"{boat} 号艇の部品交換の ul.labelGroup1 が {len(groups)} 個")
        labels = [_text(s) for s in _find(groups[0], "span", "label4")]
        rows[boat] = (exh, tilt, ",".join(x for x in labels if x))
    if sorted(rows) != [1, 2, 3, 4, 5, 6]:
        raise ParseError(f"枠が 1〜6 でそろわない: {sorted(rows)}")

    heads = [th for th in _find(root, "th") if _text(th) == "スタート展示"]
    if len(heads) != 1:
        raise ParseError(f"スタート展示の見出しが {len(heads)} 個（1 個のはず）")
    order: list[int] = []
    for s in _find(root, "span", "table1_boatImage1Number"):
        t = _text(s)
        if not re.fullmatch(r"[1-6]", t):
            raise ParseError(f"スタート展示の艇番が未知の値: {t!r}")
        order.append(int(t))
    if not order or len(order) > 6 or len(set(order)) != len(order):
        raise ParseError(f"スタート展示の並びが不正: {order}")
    course = {b: i for i, b in enumerate(order, start=1)}

    weather, wind_dir, speed, wave, as_of = _parse_weather(root)
    boats = tuple(
        BoatInfo(b, rows[b][0], course.get(b), rows[b][1], rows[b][2]) for b in range(1, 7)
    )
    return BeforeInfoPage(race_id, boats, weather, wind_dir, speed, wave, as_of)
