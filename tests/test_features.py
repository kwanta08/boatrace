"""boatev.features（特徴量の組み立て）のテスト。

前半は build_day を合成の行で直接呼ぶ。後半は tmp_path に parse・pageparse の形で合成の表を
書いて run_features を呼ぶ（リーク防止のテストは tests/test_features_leak.py）。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import re
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from boatev import features, model, pageparse, parse, parse_b
from boatev.config import load_config
from boatev.features import (
    CATEGORICAL_COLUMNS,
    CLASS_RANK,
    FEATURE_COLUMNS,
    FEATURES_VERSION,
    GRADE_RANK,
    KEY_COLUMNS,
    META_COLUMNS,
    NIGHTER_LAST_CLOSE,
    REL_METRICS,
    SCHEMAS,
    WIND_CODES,
    FeatureError,
    build_day,
    run_features,
)
from boatev.history import History
from boatev.pageparse import k_proxy_rows
from boatev.parse import read_processed

D = dt.date(2024, 3, 10)
CLASSES = ("A1", "A2", "B1", "B2", "B1", "A2")


def rid(jcd: str, rno: int, date: dt.date = D) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def entry(race_id: str, boat: int, racer_id: int | None = None, **kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "race_id": race_id,
        "boat": boat,
        "racer_id": 4000 + boat if racer_id is None else racer_id,
        "name": f"選手{boat}",
        "age": 20 + boat,
        "branch": "東京",
        "weight": 50 + boat,
        "class": CLASSES[boat - 1],
        "nat_win": 5.0 + boat / 10,
        "nat_2r": 30.0 + boat,
        "loc_win": 4.0 + boat / 10,
        "loc_2r": 20.0 + boat,
        "motor_no": 10 + boat,
        "motor_2r": 35.0 + boat,
        "boat_no": 60 + boat,
        "boat_2r": 25.0 + boat,
    }
    row.update(kw)
    return row


def entries6(race_id: str, **kw: Any) -> list[dict[str, Any]]:
    return [entry(race_id, b, **kw) for b in range(1, 7)]


def race(
    race_id: str,
    close: dt.time | None = dt.time(15, 0),
    wind_dir: str | None = "北",
    wind_speed: int | None = 3,
    wave: int | None = 2,
    grade: str | None = None,
) -> dict[str, Any]:
    return {
        "race_id": race_id,
        "date": D,
        "jcd": race_id[8:10],
        "venue": "場",
        "rno": int(race_id[10:12]),
        "race_name": "一般",
        "grade": grade,
        "event_name": "開催",
        "distance": 1800,
        "close_time": close,
        "entry_fixed": False,
        "weather": None if wind_dir is None else "晴",
        "wind_dir": wind_dir,
        "wind_speed": wind_speed,
        "wave": wave,
        "canceled": None if wind_dir is None else False,
    }


def before(
    race_id: str,
    boat: int,
    source: str = "k_proxy",
    exhibition_time: float | None = 6.80,
    exhibition_course: int | None = None,
    tilt: float | None = None,
    parts_changed: str | None = None,
    wind_dir: str | None = "北",
    wind_speed: int | None = 3,
    wave: int | None = 2,
    weather_as_of: str | None = None,
) -> dict[str, Any]:
    return {
        "race_id": race_id,
        "boat": boat,
        "exhibition_time": exhibition_time,
        "exhibition_course": exhibition_course,
        "tilt": tilt,
        "parts_changed": parts_changed,
        "weather": None if wind_dir is None else "晴",
        "wind_dir": wind_dir,
        "wind_speed": wind_speed,
        "wave": wave,
        "source": source,
        "weather_as_of": weather_as_of,
    }


def page6(race_id: str, as_of: str, wind_dir: str = "南", speed: int = 7, wave: int = 9):
    return [
        before(
            race_id,
            b,
            source="page",
            exhibition_course=b,
            tilt=0.0,
            parts_changed="",
            wind_dir=wind_dir,
            wind_speed=speed,
            wave=wave,
            weather_as_of=as_of,
        )
        for b in range(1, 7)
    ]


def empty_view(date: dt.date = D):
    return History().snapshot(date)


def build(entries, races, befores=(), view=None, date: dt.date = D):
    return build_day(date, entries, races, list(befores), view or empty_view(date))


def by_key(rows: list[dict[str, Any]]) -> dict[tuple[str, int], dict[str, Any]]:
    return {(r["race_id"], r["boat"]): r for r in rows}


# --- 定数・スキーマ ---


def test_feature_columns_cover_spec_table():
    # plan「特徴量の定義」の表（spec「特徴量設計」の 7 区分）の列名
    base = [
        "boat",  # 枠
        "racer_class",  # 期別：級別
        "nat_win",
        "nat_2r",
        "loc_win",
        "loc_2r",
        "age",
        "weight",
        "motor_2r",  # 機材
        "boat_2r",
        "exhibition_time",  # 直前情報
        "exhibition_course",
        "tilt",
        "parts_changed",
        "wind_dir",
        "wind_speed",
        "wave",
    ]
    rel_metrics = [
        "racer_class",
        "nat_win",
        "nat_2r",
        "loc_win",
        "loc_2r",
        "age",
        "weight",
        "motor_2r",
        "boat_2r",
        "exhibition_time",
        "tilt",
    ]
    rel = [f"{m}_{k}" for m in rel_metrics for k in ("rank", "diff")]
    racer = [
        "racer_avg_finish_10",
        "racer_avg_st_10",
        "racer_f_count_1y",
        "racer_boat_win_rate_1y",
    ]
    venue = [
        "jcd",
        "venue_boat_win_rate_1y",
        "venue_wind_boat_win_rate_1y",
        "nighter",
        "rno",
        "grade",
    ]
    expected = base + rel + racer + venue
    assert len(base) == 17 and len(rel) == 22 and len(racer) == 4 and len(venue) == 6
    assert list(FEATURE_COLUMNS) == expected
    assert len(FEATURE_COLUMNS) == 49
    assert list(REL_METRICS) == rel_metrics
    assert set(CATEGORICAL_COLUMNS) <= set(FEATURE_COLUMNS)
    assert CATEGORICAL_COLUMNS == ("jcd", "wind_dir")
    assert CATEGORICAL_COLUMNS == model.MODEL_CATEGORICAL


def test_schema_order_and_types():
    schema = SCHEMAS["features"]
    expected = (
        list(KEY_COLUMNS)
        + [c for c in FEATURE_COLUMNS if c not in KEY_COLUMNS]
        + list(META_COLUMNS)
    )
    assert schema.names == expected
    assert schema.field("race_id").type == pa.string()
    assert schema.field("date").type == pa.date32()
    assert schema.field("boat").type == pa.int32()
    assert schema.field("racer_class").type == pa.int32()
    assert schema.field("nat_win").type == pa.float64()
    assert schema.field("exhibition_course").type == pa.int32()
    assert schema.field("tilt").type == pa.float64()
    assert schema.field("parts_changed").type == pa.int32()
    assert schema.field("wind_dir").type == pa.int32()
    assert schema.field("wave").type == pa.int32()
    assert schema.field("nat_win_rank").type == pa.int32()
    assert schema.field("nat_win_diff").type == pa.float64()
    assert schema.field("racer_f_count_1y").type == pa.int32()
    assert schema.field("jcd").type == pa.int32()
    assert schema.field("nighter").type == pa.int32()
    assert schema.field("grade").type == pa.int32()
    assert schema.field("weather_src").type == pa.string()
    assert schema.field("before_source").type == pa.string()


def test_rows_fit_schema():
    r = rid("01", 1)
    rows = build(entries6(r), [race(r)], [before(r, b) for b in range(1, 7)])
    schema = SCHEMAS["features"]
    assert all(set(row) == set(schema.names) for row in rows)
    table = pa.Table.from_pylist(rows, schema=schema)
    assert table.num_rows == 6


# --- 基本の列 ---


def test_base_columns():
    r = rid("05", 3)
    rows = build(entries6(r), [race(rid("05", 1)), race(r, grade="SG")])
    assert [(x["race_id"], x["boat"]) for x in rows] == [(r, b) for b in range(1, 7)]
    x = by_key(rows)[(r, 4)]
    e = entry(r, 4)
    for c in ("nat_win", "nat_2r", "loc_win", "loc_2r", "age", "weight", "motor_2r", "boat_2r"):
        assert x[c] == e[c]
    assert x["date"] == D
    assert x["jcd"] == 5
    assert x["rno"] == 3
    assert x["grade"] == 4
    # entries に無いレース（1R）は行にならない
    assert all(x["race_id"] == r for x in rows)


def test_grade_rank_matches_parse_grades():
    assert GRADE_RANK == {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}
    assert set(GRADE_RANK) == set(parse_b.GRADES)
    # parse_b.GRADES は SG→一般の並び。逆順で 0,1,2,3,4 と単調に増える
    assert [GRADE_RANK[g] for g in reversed(parse_b.GRADES)] == [0, 1, 2, 3, 4]


@pytest.mark.parametrize(
    ("grade", "code"),
    [("一般", 0), ("G3", 1), ("G2", 2), ("G1", 3), ("SG", 4), (None, None)],
)
def test_build_day_encodes_grade(grade, code):
    r = rid("05", 3)
    rows = build(entries6(r), [race(r, grade=grade)])
    assert len(rows) == 6
    assert [x["grade"] for x in rows] == [code] * 6
    if code is not None:
        assert type(rows[0]["grade"]) is int


@pytest.mark.parametrize("bad", ["G4", "", "一般戦"])
@pytest.mark.parametrize("with_entries", [True, False])
def test_build_day_unknown_grade_is_error(bad, with_entries):
    r = rid("05", 3)
    other = rid("05", 4)
    races_rows = [race(r), race(other, grade=bad)]
    # with_entries=False は entries の無いレースの races の行（other）だけが未知
    ents = entries6(r) + (entries6(other) if with_entries else [])
    with pytest.raises(FeatureError, match="未知のグレード"):
        build(ents, races_rows)


def test_features_version_is_2():
    assert FEATURES_VERSION == "2"


def test_rows_sorted_by_race_and_boat():
    a, b = rid("02", 2), rid("01", 5)
    ents = list(reversed(entries6(a))) + entries6(b)
    rows = build(ents, [race(a), race(b)])
    keys = [(x["race_id"], x["boat"]) for x in rows]
    assert keys == sorted(keys)


def test_entry_without_race_is_error():
    r = rid("01", 1)
    with pytest.raises(FeatureError):
        build(entries6(r), [])


def test_duplicate_entry_is_error():
    r = rid("01", 1)
    with pytest.raises(FeatureError):
        build(entries6(r) + [entry(r, 1)], [race(r)])


def test_view_must_be_for_the_day():
    r = rid("01", 1)
    with pytest.raises(ValueError):
        build_day(D, entries6(r), [race(r)], [], History().snapshot(D - dt.timedelta(days=1)))


def test_racer_class_rank():
    assert CLASS_RANK == {"B2": 1, "B1": 2, "A2": 3, "A1": 4}
    r = rid("01", 1)
    rows = build(entries6(r), [race(r)])
    assert [x["racer_class"] for x in rows] == [4, 3, 2, 1, 2, 3]
    with pytest.raises(FeatureError):
        build([entry(r, 1, **{"class": "A3"})], [race(r)])


def test_before_info_columns():
    p, k = rid("01", 2), rid("01", 3)
    befores = [
        before(
            p,
            b,
            source="page",
            exhibition_time=6.7 + b / 100,
            exhibition_course=7 - b,
            tilt=-0.5 + b / 2,
            parts_changed="",
            weather_as_of="1R時点",
        )
        for b in range(1, 7)
    ]
    # k の 6 号艇は before_info の行が無い
    befores += [before(k, b, exhibition_time=6.9) for b in range(1, 6)]
    rows = by_key(build(entries6(p) + entries6(k), [race(p), race(k)], befores))
    x = rows[(p, 2)]
    assert x["exhibition_time"] == pytest.approx(6.72)
    assert x["exhibition_course"] == 5
    assert x["tilt"] == pytest.approx(0.5)
    assert x["before_source"] == "page"
    y = rows[(k, 2)]
    assert y["exhibition_time"] == pytest.approx(6.9)
    assert y["exhibition_course"] is None
    assert y["tilt"] is None
    assert y["parts_changed"] is None
    assert y["before_source"] == "k_proxy"
    z = rows[(k, 6)]
    for c in ("exhibition_time", "exhibition_course", "tilt", "parts_changed", "before_source"):
        assert z[c] is None


def test_parts_changed_flag():
    r = rid("01", 2)
    befores = page6(r, "1R時点")
    befores[1]["parts_changed"] = "リング×1"
    befores[2]["parts_changed"] = None
    rows = build(entries6(r), [race(r)], befores)
    assert [x["parts_changed"] for x in rows[:3]] == [0, 1, None]


def test_wind_code():
    assert WIND_CODES == {
        "無風": 0,
        "北": 1,
        "北東": 2,
        "東": 3,
        "南東": 4,
        "南": 5,
        "南西": 6,
        "西": 7,
        "北西": 8,
    }
    r = rid("01", 1)
    for name, code in WIND_CODES.items():
        rows = build(entries6(r), [race(r, wind_dir=name)])
        assert {x["wind_dir"] for x in rows} == {code}
    with pytest.raises(FeatureError):
        build(entries6(r), [race(r, wind_dir="北北東")])
    # ページの未知の風向も同じ
    with pytest.raises(FeatureError):
        build(entries6(r), [race(r)], page6(r, "1R時点", wind_dir="上"))


# --- 気象の選び方 ---


def weather(rows, race_id):
    x = by_key(rows)[(race_id, 1)]
    return x["wind_dir"], x["wind_speed"], x["wave"], x["weather_src"]


def test_weather_rule_page_time_point():
    races = [race(rid("01", n), wind_dir="北", wind_speed=n, wave=n) for n in range(1, 13)]
    r12 = rid("01", 12)
    rows = build(entries6(r12), races, page6(r12, "11R時点", wind_dir="南", speed=7, wave=9))
    assert weather(rows, r12) == (WIND_CODES["南"], 7, 9, "page")
    # 時点が自分のレース以降（12R時点）は締切前と確かめられない → k_prev
    rows = build(entries6(r12), races, page6(r12, "12R時点"))
    assert weather(rows, r12) == (WIND_CODES["北"], 11, 11, "k_prev")


def test_weather_rule_page_now_before_close():
    r1 = rid("01", 1)
    races = [race(r1, close=dt.time(10, 30), wind_dir="西", wind_speed=1, wave=1)]
    for as_of in ("10:29現在", "10:30現在"):
        rows = build(entries6(r1), races, page6(r1, as_of, wind_dir="東", speed=4, wave=5))
        assert weather(rows, r1) == (WIND_CODES["東"], 4, 5, "page")
    # 締切より後（過去日付の 1R ページ）は使わない → k_self
    rows = build(entries6(r1), races, page6(r1, "16:03現在", wind_dir="東"))
    assert weather(rows, r1) == (WIND_CODES["西"], 1, 1, "k_self")
    # 締切が null なら確かめられない
    races_no_close = [race(r1, close=None, wind_dir="西", wind_speed=1, wave=1)]
    rows = build(entries6(r1), races_no_close, page6(r1, "08:00現在", wind_dir="東"))
    assert weather(rows, r1)[3] == "k_self"


def test_weather_rule_k_prev():
    r1, r2, r3, r4 = (rid("01", n) for n in range(1, 5))
    other = rid("02", 2)
    races = [
        race(r1, wind_dir="北", wind_speed=1, wave=1),
        race(r2, wind_dir=None, wind_speed=None, wave=None),  # 中止
        race(r3, wind_dir="南西", wind_speed=3, wave=3),
        race(r4, wind_dir="西", wind_speed=4, wave=4),
        race(rid("02", 1), wind_dir="無風", wind_speed=0, wave=0),  # 別の場
        race(other, wind_dir="東", wind_speed=9, wave=9),
    ]
    ents = entries6(r2) + entries6(r3) + entries6(r4) + entries6(other)
    rows = build(ents, races)
    # N−1 の K
    assert weather(rows, r4) == (WIND_CODES["南西"], 3, 3, "k_prev")
    # N−1（2R）が中止なら N−2
    assert weather(rows, r3) == (WIND_CODES["北"], 1, 1, "k_prev")
    # 中止のレース自身は前のレースの値
    assert weather(rows, r2) == (WIND_CODES["北"], 1, 1, "k_prev")
    # 別の場の K は使わない
    assert weather(rows, other) == (WIND_CODES["無風"], 0, 0, "k_prev")
    # k_proxy の before_info があっても気象は races から（ページの規則だけが before_info を見る）
    rows = build(entries6(r4), races, [before(r4, b, wind_dir="北西") for b in range(1, 7)])
    assert weather(rows, r4) == (WIND_CODES["南西"], 3, 3, "k_prev")


def test_weather_rule_k_self_for_1r():
    r1, r2 = rid("01", 1), rid("01", 2)
    races = [
        race(r1, wind_dir="南東", wind_speed=2, wave=3),
        race(r2, wind_dir="西", wind_speed=5, wave=6),
    ]
    rows = build(entries6(r1), races)
    assert weather(rows, r1) == (WIND_CODES["南東"], 2, 3, "k_self")
    # 前のレースがすべて中止なら自分の K
    r3 = rid("01", 3)
    races = [race(r1, wind_dir=None), race(r2, wind_dir=None), race(r3, wind_dir="東", wave=1)]
    rows = build(entries6(r3), races)
    assert weather(rows, r3) == (WIND_CODES["東"], 3, 1, "k_self")


def test_weather_rule_none():
    r1, r2 = rid("01", 1), rid("01", 2)
    races = [race(r1, wind_dir=None), race(r2, wind_dir=None)]
    rows = build(entries6(r1) + entries6(r2), races)
    for r in (r1, r2):
        assert weather(rows, r) == (None, None, None, None)
        x = by_key(rows)[(r, 1)]
        assert x["venue_wind_boat_win_rate_1y"] is None


def test_weather_src_values():
    r1, r2, r3 = rid("01", 1), rid("01", 2), rid("02", 1)
    races = [race(r1), race(r2), race(r3, wind_dir=None)]
    befores = page6(r2, "1R時点") + [before(r1, b) for b in range(1, 7)]
    rows = build(entries6(r1) + entries6(r2) + entries6(r3), races, befores)
    src = {x["race_id"]: x["weather_src"] for x in rows}
    assert src == {r1: "k_self", r2: "page", r3: None}
    before_src = {x["race_id"]: x["before_source"] for x in rows}
    assert before_src == {r1: "k_proxy", r2: "page", r3: None}
    # 1 つのレースの中では全艇が同じ気象
    for r in (r1, r2, r3):
        assert len({(x["wind_dir"], x["weather_src"]) for x in rows if x["race_id"] == r}) == 1


# --- レース内相対値 ---


def test_relative_rank_and_diff():
    r = rid("01", 1)
    nat = [5.0, 6.0, 4.0, 7.0, 3.0, 5.5]
    exh = [6.80, 6.70, 6.90, 6.75, 6.85, 6.65]
    ents = [entry(r, b, nat_win=nat[b - 1]) for b in range(1, 7)]
    befores = [before(r, b, exhibition_time=exh[b - 1]) for b in range(1, 7)]
    rows = build(ents, [race(r)], befores)
    assert [x["nat_win_rank"] for x in rows] == [4, 2, 5, 1, 6, 3]
    mean = sum(nat) / 6
    assert [x["nat_win_diff"] for x in rows] == pytest.approx([v - mean for v in nat])
    # 展示タイムは小さいほど 1
    assert [x["exhibition_time_rank"] for x in rows] == [4, 2, 6, 3, 5, 1]
    emean = sum(exh) / 6
    assert [x["exhibition_time_diff"] for x in rows] == pytest.approx([v - emean for v in exh])
    # 級別（A1=4 … B2=1）も順位になる：4,3,2,1,2,3
    assert [x["racer_class_rank"] for x in rows] == [1, 2, 4, 6, 4, 2]
    # 整数の指標の diff も float
    assert all(isinstance(x["age_diff"], float) for x in rows)
    assert [x["age_rank"] for x in rows] == [6, 5, 4, 3, 2, 1]
    # レースごとに計算する（別のレースの値は混ぜない）
    r2 = rid("01", 2)
    rows2 = build(ents + [entry(r2, b, nat_win=1.0) for b in range(1, 7)], [race(r), race(r2)])
    assert [x["nat_win_rank"] for x in rows2 if x["race_id"] == r] == [4, 2, 5, 1, 6, 3]
    assert {x["nat_win_rank"] for x in rows2 if x["race_id"] == r2} == {1}
    assert {x["nat_win_diff"] for x in rows2 if x["race_id"] == r2} == {0.0}


def test_relative_ties_and_nulls():
    r = rid("01", 1)
    nat = [6.0, 6.0, 5.0, 7.0, 5.0, 4.0]
    ents = [entry(r, b, nat_win=nat[b - 1]) for b in range(1, 7)]
    # 展示タイム：2 号艇は null、6 号艇は before_info の行なし。1・3 号艇が同値
    exh = {1: 6.70, 2: None, 3: 6.70, 4: 6.60, 5: 6.80}
    befores = [before(r, b, exhibition_time=t) for b, t in exh.items()]
    rows = build(ents, [race(r)], befores)
    # 同値は小さい方の順位（1,1,3 型）
    assert [x["nat_win_rank"] for x in rows] == [2, 2, 4, 1, 4, 6]
    assert [x["exhibition_time_rank"] for x in rows] == [2, None, 2, 1, 4, None]
    valid = [6.70, 6.70, 6.60, 6.80]
    m = sum(valid) / 4
    diffs = [x["exhibition_time_diff"] for x in rows]
    assert diffs[1] is None and diffs[5] is None
    assert [diffs[i] for i in (0, 2, 3, 4)] == pytest.approx(
        [6.70 - m, 6.70 - m, 6.60 - m, 6.80 - m]
    )
    # k_proxy ではチルトは全艇 null → 順位・差も null
    assert all(x["tilt_rank"] is None and x["tilt_diff"] is None for x in rows)


# --- ナイター ---


def test_nighter_flag():
    assert NIGHTER_LAST_CLOSE == dt.time(18, 0)
    cases = {
        "01": [dt.time(15, 0), dt.time(20, 30)],
        "02": [dt.time(10, 0), dt.time(16, 30)],
        "03": [dt.time(14, 0), dt.time(18, 0)],
        "04": [dt.time(17, 59)],
        "05": [None, None],
    }
    races = []
    ents = []
    for jcd, closes in cases.items():
        for n, c in enumerate(closes, start=1):
            races.append(race(rid(jcd, n), close=c))
        ents += entries6(rid(jcd, 1))
    # 01 の 3R は K にだけある（close_time null）。最大の計算に影響しない
    races.append(race(rid("01", 3), close=None))
    rows = build(ents, races)
    got = {x["jcd"]: x["nighter"] for x in rows}
    assert got == {1: 1, 2: 0, 3: 1, 4: 0, 5: None}


# --- 履歴・場の特性 ---


def test_history_columns_joined():
    h = History()
    prev = D - dt.timedelta(days=1)
    p1, p2 = rid("03", 1, prev), rid("04", 1, prev)
    results = [
        # 選手 900：3 号艇で 1 着（場 03、風向 南）、1 号艇で F
        {"race_id": p1, "boat": 3, "racer_id": 900, "finish": 1, "st": 0.10, "status": None},
        {"race_id": p1, "boat": 1, "racer_id": 901, "finish": 2, "st": 0.20, "status": None},
        {"race_id": p2, "boat": 1, "racer_id": 900, "finish": None, "st": -0.02, "status": "F"},
        {"race_id": p2, "boat": 3, "racer_id": 902, "finish": 1, "st": 0.12, "status": None},
    ]
    h.add_day(prev, results, [{"race_id": p1, "wind_dir": "南"}, {"race_id": p2, "wind_dir": "北"}])
    view = h.snapshot(D)

    r = rid("03", 2)
    ents = [entry(r, b, racer_id=900 if b == 3 else 5000 + b) for b in range(1, 7)]
    races = [race(rid("03", 1), wind_dir="南"), race(r, wind_dir="東")]
    rows = by_key(build(ents, races, view=view))
    x = rows[(r, 3)]
    # 選手 900 は racer_id と艇番 3 で引く
    s = view.racer(900, 3)
    assert x["racer_avg_finish_10"] == pytest.approx(s.avg_finish_10) == pytest.approx(3.5)
    assert x["racer_avg_st_10"] == pytest.approx(0.10)
    assert x["racer_f_count_1y"] == 1
    assert x["racer_boat_win_rate_1y"] == pytest.approx(1.0)
    # 場 03×艇番 3 は 1/1、風向は選んだ気象（k_prev＝1R の 南）で引く
    assert x["weather_src"] == "k_prev"
    assert x["venue_boat_win_rate_1y"] == pytest.approx(1.0)
    assert x["venue_wind_boat_win_rate_1y"] == pytest.approx(1.0)
    # 走の無い選手は null、場 03×艇番 1 は 0/1
    y = rows[(r, 1)]
    for c in ("racer_avg_finish_10", "racer_avg_st_10", "racer_f_count_1y"):
        assert y[c] is None
    assert y["venue_boat_win_rate_1y"] == pytest.approx(0.0)
    assert y["venue_wind_boat_win_rate_1y"] == pytest.approx(0.0)
    # 場 04 の走（艇番 3 の 1 着）は場 03 の列に入らない
    assert rows[(r, 2)]["venue_boat_win_rate_1y"] is None

    # 風向が違えば場×風向の 1 着率は null（自分の K の「東」ではなく選んだ気象で引く）
    h2 = History()
    h2.add_day(
        prev, results, [{"race_id": p1, "wind_dir": "南"}, {"race_id": p2, "wind_dir": "北"}]
    )
    races_e = [race(rid("03", 1), wind_dir="東"), race(r, wind_dir="南")]
    x2 = by_key(build(ents, races_e, view=h2.snapshot(D)))[(r, 3)]
    assert x2["venue_boat_win_rate_1y"] == pytest.approx(1.0)
    assert x2["venue_wind_boat_win_rate_1y"] is None


# --- 想定外の入力（build_day の FeatureError） ---


def _bad_inputs(kind: str):
    """(entries, races, befores) に 1 つだけ想定外を入れたもの。"""
    r = rid("01", 1)
    ents = entries6(r)
    races = [race(r)]
    befores = [before(r, b) for b in range(1, 7)]
    if kind == "races_dup":
        races = [race(r), race(r)]
    elif kind == "before_dup":
        befores = [*befores, before(r, 1)]
    elif kind == "before_source":
        befores = [before(r, 1, source="odds"), *befores[1:]]
    elif kind == "other_day":
        other = rid("01", 2, D - dt.timedelta(days=1))
        ents = [*ents, entry(other, 1)]
        races = [*races, race(other)]
    elif kind == "other_day_races":
        races = [*races, race(rid("01", 2, D + dt.timedelta(days=1)))]
    elif kind == "jcd_range":
        bad = rid("25", 1)
        ents, races, befores = entries6(bad), [race(bad)], []
    elif kind == "jcd_zero":
        bad = rid("00", 1)
        ents, races, befores = entries6(bad), [race(bad)], []
    else:  # pragma: no cover
        raise AssertionError(kind)
    return ents, races, befores


BAD_KINDS = (
    "races_dup",
    "before_dup",
    "before_source",
    "other_day",
    "other_day_races",
    "jcd_range",
    "jcd_zero",
)


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_unexpected_input_is_feature_error(kind):
    ents, races, befores = _bad_inputs(kind)
    with pytest.raises(FeatureError):
        build(ents, races, befores)


def test_page_without_wind_falls_back():
    # page の行の wind_dir が null なら規則 1 を使わず、k_prev / k_self に落ちる
    r1, r2 = rid("01", 1), rid("01", 2)
    races = [
        race(r1, close=dt.time(15, 0), wind_dir="東", wind_speed=1, wave=1),
        race(r2, close=dt.time(15, 30), wind_dir="西", wind_speed=2, wave=2),
    ]
    pages = [
        *(
            before(
                r1,
                b,
                source="page",
                wind_dir=None,
                wind_speed=None,
                wave=None,
                weather_as_of="10:00現在",
            )
            for b in range(1, 7)
        ),
        *(
            before(
                r2,
                b,
                source="page",
                wind_dir=None,
                wind_speed=None,
                wave=None,
                weather_as_of="1R時点",
            )
            for b in range(1, 7)
        ),
    ]
    rows = build(entries6(r1) + entries6(r2), races, pages)
    assert weather(rows, r1) == (WIND_CODES["東"], 1, 1, "k_self")
    assert weather(rows, r2) == (WIND_CODES["東"], 1, 1, "k_prev")
    # 陽性対照：wind_dir があれば同じ時点で page を使う
    pages_ok = [{**p, "wind_dir": "南", "wind_speed": 7, "wave": 9} for p in pages]
    rows = build(entries6(r1) + entries6(r2), races, pages_ok)
    assert weather(rows, r1) == (WIND_CODES["南"], 7, 9, "page")
    assert weather(rows, r2) == (WIND_CODES["南"], 7, 9, "page")


# ================================================================ runner（run_features）
#
# tmp_path に parse・pageparse と同じ形（メタデータ込み）で合成の表を書いて run_features を呼ぶ。
# 下の部品は tests/test_features_leak.py でも使う。

ROOT = Path(__file__).resolve().parent.parent
WINDS = tuple(WIND_CODES)
JCD = "01"


def make_cfg(base: Path):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(cfg, role="exec", data_dir=base / "data")


def synth_day(date: dt.date, *, jcd: str = JCD, rnos=(1, 2), shift: int = 0) -> dict:
    """1 日分の parse の 4 テーブルの行。どのレースにも同じ 6 人が艇番を変えて出る。"""
    races, entries, results, payouts = [], [], [], []
    for rno in rnos:
        r = f"{date:%Y%m%d}{jcd}{rno:02d}"
        k = date.toordinal() + rno + shift
        races.append(
            {
                "race_id": r,
                "date": date,
                "jcd": jcd,
                "venue": "場",
                "rno": rno,
                "race_name": "一般",
                "grade": None,
                "event_name": "開催",
                "distance": 1800,
                "close_time": dt.time(10 + rno, 30),
                "entry_fixed": False,
                "weather": "晴",
                "wind_dir": WINDS[k % 9],
                "wind_speed": k % 5,
                "wave": k % 4,
                "canceled": False,
            }
        )
        for b in range(1, 7):
            racer = 5001 + (b + rno) % 6
            fin = (b + k) % 6 + 1
            entries.append(entry(r, b, racer_id=racer))
            results.append(
                {
                    "race_id": r,
                    "boat": b,
                    "racer_id": racer,
                    "course": b,
                    "exhibition_time": 6.70 + b / 100,
                    "st": 0.10 + (b + k) % 5 / 100,
                    "finish": fin,
                    "status": None,
                    "status_code": None,
                    "race_time": 110.0 + fin,
                }
            )
            if fin == 1:
                payouts.append(
                    {
                        "race_id": r,
                        "bet_type": "単勝",
                        "combo": str(b),
                        "payout_yen": 230,
                        "popularity": 1,
                    }
                )
    return {"races": races, "entries": entries, "results": results, "payouts": payouts}


def place_day(cfg, date: dt.date, tables: dict, *, k_sha="k1", b_sha="b1", pages=()) -> None:
    """parse の 4 テーブルと pageparse の odds_win（0 行）・before_info を書く。

    before_info は pages（source=page の行）と、page の無いレースの `k_proxy_rows`。
    """
    meta = {parse._META_B: b_sha, parse._META_K: k_sha, parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(cfg.data_dir, date, tables, meta, parse.SCHEMAS)
    place_before(cfg, date, tables, pages=pages)


def place_before(cfg, date: dt.date, tables: dict, *, pages=(), pages_sha="p1") -> None:
    page_races = {p["race_id"] for p in pages}
    races_by_id = {r["race_id"]: r for r in tables["races"]}
    proxy = k_proxy_rows(
        [r for r in tables["results"] if r["race_id"] not in page_races], races_by_id
    )
    rows = sorted([*pages, *proxy], key=lambda r: (r["race_id"], r["boat"]))
    meta = {
        pageparse._META_PAGES: pages_sha,
        pageparse._META_KPROXY: pageparse._kproxy_src(cfg.data_dir, date),
        pageparse._META_VERSION: pageparse.PAGEPARSE_VERSION,
    }
    parse.write_tables(
        cfg.data_dir, date, {"odds_win": [], "before_info": rows}, meta, pageparse.SCHEMAS
    )


def place_world(cfg, world: dict, **kw) -> None:
    for date in sorted(world):
        place_day(cfg, date, world[date], **kw)


def run(cfg, capsys, start=None, end=None, **kw) -> tuple[int, str]:
    capsys.readouterr()
    code = run_features(cfg, start, end, **kw)
    return code, capsys.readouterr().out


def out_file(cfg, date: dt.date) -> Path:
    return cfg.data_dir / "processed" / "features" / f"{date:%Y%m%d}.parquet"


def feature_rows(cfg, date: dt.date) -> list[dict]:
    return pq.read_table(out_file(cfg, date)).to_pylist()


def written_days(out: str) -> list[str]:
    return re.findall(r"^(\d{4}-\d{2}-\d{2}) 書き出し", out, flags=re.M)


def skipped_days(out: str) -> list[str]:
    return re.findall(r"^(\d{4}-\d{2}-\d{2}) 飛ばし", out, flags=re.M)


R1 = dt.date(2024, 5, 1)
R2 = dt.date(2024, 5, 2)
R3 = dt.date(2024, 5, 3)


def three_days(cfg) -> dict:
    world = {d: synth_day(d) for d in (R1, R2, R3)}
    place_world(cfg, world)
    return world


def test_writes_one_row_per_entry(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    code, out = run(cfg, capsys)
    assert code == 0
    assert written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    assert f"{R1.isoformat()} 書き出し features 12 行" in out
    assert "対象 3 日 / 書き出し 3 / 飛ばし 0 / エラー 0" in out
    for d in (R1, R2, R3):
        t = pq.read_table(out_file(cfg, d))
        assert t.num_rows == len(world[d]["entries"])
        assert t.schema.remove_metadata().equals(SCHEMAS["features"])
        md = t.schema.metadata
        assert md[b"boatev.features_version"] == FEATURES_VERSION.encode()
        assert len(md[b"boatev.features_inputs"]) == 64
    got = read_processed(cfg.data_dir, "features")
    assert got.schema.equals(SCHEMAS["features"])
    assert got.num_rows == 36
    assert read_processed(tmp_path / "none", "features").schema.equals(SCHEMAS["features"])
    # 1 日目は履歴なし、2 日目からは前日の K が入る
    assert all(r["racer_avg_finish_10"] is None for r in feature_rows(cfg, R1))
    assert all(r["racer_avg_finish_10"] is not None for r in feature_rows(cfg, R2))
    assert {r["before_source"] for r in feature_rows(cfg, R1)} == {"k_proxy"}


def test_skip_when_up_to_date(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    code, out = run(cfg, capsys)
    assert code == 0
    assert skipped_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    assert "書き出し 0 / 飛ばし 3" in out


def test_no_history_read_when_nothing_to_do(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0

    def boom(*a, **k):
        raise AssertionError("やり直す日が無いのに表を読んだ")

    monkeypatch.setattr(pq, "read_table", boom)
    assert run(cfg, capsys)[0] == 0


def test_rerun_when_window_day_changes(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    # 窓の日（R1）の K を parse し直した（メタデータが変わる）→ R1 自身と、窓に R1 を含む R2・R3
    place_day(cfg, R1, world[R1], k_sha="k2")
    code, out = run(cfg, capsys)
    assert code == 0 and written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    # 窓に日が増える（R1 の前日に entries の無い K だけの日 r0 を足す）→ 窓に r0 が入る 3 日
    r0 = R1 - dt.timedelta(days=1)
    k_only = ("races", "results")
    meta = {parse._META_B: "b", parse._META_K: "k", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(
        cfg.data_dir,
        r0,
        {t: synth_day(r0)[t] for t in k_only},
        meta,
        {t: parse.SCHEMAS[t] for t in k_only},
    )
    code, out = run(cfg, capsys)
    assert code == 0 and written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    # 日が減る（R0 を消す）→ また同じ 3 日
    for t in ("races", "results"):
        parse._dest(cfg.data_dir, t, r0).unlink()
    code, out = run(cfg, capsys)
    assert code == 0 and written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    assert len(skipped_days(run(cfg, capsys)[1])) == 3


def test_rerun_when_window_day_leaves_window(tmp_path, capsys):
    # 窓から出る日の K を変えても、その日を窓に含まない日はやり直さない
    cfg = make_cfg(tmp_path)
    old = R3 - dt.timedelta(days=366)
    world = {d: synth_day(d) for d in (old, R2, R3)}
    place_world(cfg, world)
    assert run(cfg, capsys)[0] == 0
    place_day(cfg, old, world[old], k_sha="k2")
    code, out = run(cfg, capsys)
    # old 自身と、窓（R2−365 〜）に old を含む R2 はやり直し、R3（窓は R3−365 〜）は飛ばし
    assert code == 0
    assert written_days(out) == [old.isoformat(), R2.isoformat()]
    assert skipped_days(out) == [R3.isoformat()]


def test_rerun_when_before_info_changes(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    place_before(cfg, R2, world[R2], pages_sha="p2")
    code, out = run(cfg, capsys)
    assert code == 0
    assert written_days(out) == [R2.isoformat()]
    assert skipped_days(out) == [R1.isoformat(), R3.isoformat()]


def test_rerun_when_version_changes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    monkeypatch.setattr(features, "FEATURES_VERSION", "next")
    code, out = run(cfg, capsys)
    assert code == 0 and len(written_days(out)) == 3
    md = pq.read_schema(out_file(cfg, R1)).metadata
    assert md[b"boatev.features_version"] == b"next"


def test_force_rewrites(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    code, out = run(cfg, capsys, force=True)
    assert code == 0 and len(written_days(out)) == 3


def test_missing_before_info_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    (cfg.data_dir / "processed" / "before_info" / f"{R2:%Y%m%d}.parquet").unlink()
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R2.isoformat()} エラー" in out and "boatev pageparse を先に実行" in out
    assert not out_file(cfg, R2).exists()
    assert out_file(cfg, R1).exists() and out_file(cfg, R3).exists()


def test_stale_before_info_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    before_md = pq.read_table(out_file(cfg, R2)).schema.metadata
    # R2 の K を parse し直したが pageparse はやり直していない
    meta = {parse._META_B: "b1", parse._META_K: "k2", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(cfg.data_dir, R2, world[R2], meta, parse.SCHEMAS)
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R2.isoformat()} エラー" in out and "pageparse をやり直す" in out
    # 既存の出力は残す（書き換えない）
    assert pq.read_table(out_file(cfg, R2)).schema.metadata == before_md


def test_missing_races_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    # R3 の races だけ消す（R3 は最後の日なので窓の日にはならない）
    parse._dest(cfg.data_dir, "races", R3).unlink()
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R3.isoformat()} エラー" in out and "races が無い" in out
    assert written_days(out) == [R1.isoformat(), R2.isoformat()]
    assert not out_file(cfg, R3).exists()


def _corrupt(path: Path, how: str) -> None:
    if how == "bytes":
        path.write_bytes(b"not a parquet file")
    else:  # メタデータは読めるが列が足りない
        t = pq.read_table(path)
        pq.write_table(t.select(["race_id"]).replace_schema_metadata(t.schema.metadata), path)


@pytest.mark.parametrize("how", ["bytes", "columns", "one_side"])
def test_unreadable_window_day_stops(tmp_path, capsys, how):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    path = parse._dest(cfg.data_dir, "results", R2)
    if how == "one_side":
        path.unlink()
    else:
        _corrupt(path, how)
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R3.isoformat()} 打ち切り" in out
    assert re.search(r"^対象 3 日 / .* / 打ち切り", out, flags=re.M)
    # 書いた日は残し、打ち切った日は書かない
    assert out_file(cfg, R1).exists()
    assert not out_file(cfg, R3).exists()
    if how == "columns":
        # R2 自身は窓の日 R1 が読めるので書ける
        assert written_days(out) == [R1.isoformat(), R2.isoformat()]
    else:
        # R2 自身は results が無い・読めないので日のエラー
        assert written_days(out) == [R1.isoformat()]
        assert f"{R2.isoformat()} エラー" in out


def test_window_day_with_other_date_race_id_stops(tmp_path, capsys):
    # 窓の日 R2 の results に別の日（R1）の race_id の行がある → History.add_day の ValueError
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    results = [*world[R2]["results"], dict(world[R1]["results"][0])]
    meta = {parse._META_B: "b1", parse._META_K: "k1", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(
        cfg.data_dir, R2, {"results": results}, meta, {"results": parse.SCHEMAS["results"]}
    )
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R3.isoformat()} 打ち切り" in out and "履歴に足せない" in out
    assert re.search(r"^対象 3 日 / .* / 打ち切り", out, flags=re.M)
    # それまでの日は書き、打ち切った日は書かない
    assert written_days(out) == [R1.isoformat(), R2.isoformat()]
    assert out_file(cfg, R1).exists() and out_file(cfg, R2).exists()
    assert not out_file(cfg, R3).exists()


def test_missing_column_is_day_error(tmp_path, capsys):
    # R2 の entries に class 列が無い → その日のエラー、次の日へ進む
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    path = parse._dest(cfg.data_dir, "entries", R2)
    t = pq.read_table(path)
    pq.write_table(t.drop_columns(["class"]).replace_schema_metadata(t.schema.metadata), path)
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R2.isoformat()} エラー" in out and "class" in out
    assert not out_file(cfg, R2).exists()
    assert written_days(out) == [R1.isoformat(), R3.isoformat()]


# 入力のデータ行は parse.read_processed 経由でだけ読む（s05-features-fix の A5・A6）
_INPUT_TABLES = ("entries", "races", "before_info", "results")


def test_inputs_read_via_read_processed(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    processed = (cfg.data_dir / "processed").resolve()
    calls: list[tuple[str, dt.date | None, dt.date | None, tuple[str, ...] | None]] = []
    outside: list[Path] = []
    depth = {"n": 0}
    orig_rp = parse.read_processed
    orig_rt = pq.read_table

    def rp(data_dir, table, *, start=None, end=None, columns=None):
        calls.append((table, start, end, None if columns is None else tuple(columns)))
        depth["n"] += 1
        try:
            return orig_rp(data_dir, table, start=start, end=end, columns=columns)
        finally:
            depth["n"] -= 1

    def rt(source, *a, **k):
        if isinstance(source, (str, Path)) and depth["n"] == 0:
            p = Path(source).resolve()
            if p.parent.parent == processed and p.parent.name in _INPUT_TABLES:
                outside.append(p)
                raise AssertionError(f"read_processed の外で入力を読んだ: {p}")
        return orig_rt(source, *a, **k)

    monkeypatch.setattr(parse, "read_processed", rp)
    monkeypatch.setattr(pq, "read_table", rt)
    code, out = run(cfg, capsys)
    assert code == 0, out
    assert written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    assert outside == []

    assert {c[0] for c in calls} == set(_INPUT_TABLES)
    allowed = {
        "entries": {None},
        "before_info": {None},
        "races": {features._RACES_DAY_COLUMNS, features._RACES_HIST_COLUMNS},
        "results": {features._RESULTS_HIST_COLUMNS},
    }
    for table, start, end, cols in calls:
        assert start is not None and start == end, (table, start, end)
        assert start in (R1, R2, R3)
        assert cols in allowed[table], (table, cols)
    # D の入力は 3 日とも、窓の日（R1・R2）の results・races も読んでいる
    days = _days_by_table(calls)
    assert days["entries"] == days["before_info"] == {R1, R2, R3}
    assert days[("races", features._RACES_DAY_COLUMNS)] == {R1, R2, R3}
    assert days[("races", features._RACES_HIST_COLUMNS)] == {R1, R2}
    assert days["results"] == {R1, R2}

    # 陽性対照：read_processed の外の pq.read_table は検出される。中なら通る
    with pytest.raises(AssertionError, match="read_processed の外"):
        pq.read_table(parse._dest(cfg.data_dir, "entries", R1))
    assert outside == [parse._dest(cfg.data_dir, "entries", R1).resolve()]
    assert parse.read_processed(cfg.data_dir, "entries", start=R1, end=R1).num_rows == 12


def _days_by_table(calls) -> dict:
    """read_processed の記録を、表名と (表名, 列) ごとの日の集合にまとめる。"""
    days: dict = {}
    for table, start, _end, cols in calls:
        days.setdefault(table, set()).add(start)
        days.setdefault((table, cols), set()).add(start)
    return days


def _unlink_after_plans(monkeypatch, path: Path, last: dt.date) -> None:
    """全日の判定（最後の日 last の _plan_day）が済んだ直後に path を消す。"""
    orig = features._plan_day

    def plan_day(data_dir, date, kdays, force):
        plan = orig(data_dir, date, kdays, force)
        if date == last:
            path.unlink()
        return plan

    monkeypatch.setattr(features, "_plan_day", plan_day)


def test_input_vanishes_before_read_is_day_error(tmp_path, capsys, monkeypatch):
    # 判定の後・読む前に R2 の entries が消えた → 0 行の特徴量を書かず、R2 は日のエラー
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    _unlink_after_plans(monkeypatch, parse._dest(cfg.data_dir, "entries", R2), R3)
    code, out = run(cfg, capsys)
    assert code == 1
    assert re.search(rf"^{R2.isoformat()} エラー: .*entries", out, flags=re.M), out
    assert not out_file(cfg, R2).exists()
    assert written_days(out) == [R1.isoformat(), R3.isoformat()]
    assert out_file(cfg, R1).exists() and out_file(cfg, R3).exists()


def test_window_day_vanishes_before_read_stops(tmp_path, capsys, monkeypatch):
    # 判定の後・読む前に窓の日 R1 の results が消えた → 空の履歴で書かず、R2 で打ち切り
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    _unlink_after_plans(monkeypatch, parse._dest(cfg.data_dir, "results", R1), R3)
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R2.isoformat()} 打ち切り" in out
    assert re.search(r"^対象 3 日 / .* / 打ち切り", out, flags=re.M)
    assert written_days(out) == [R1.isoformat()]
    assert out_file(cfg, R1).exists()
    assert not out_file(cfg, R2).exists() and not out_file(cfg, R3).exists()


def test_read_rows_zero_rows_vs_missing(tmp_path):
    cfg = make_cfg(tmp_path)
    meta = {parse._META_B: "b1", parse._META_K: "k1", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(
        cfg.data_dir, R1, {"results": []}, meta, {"results": parse.SCHEMAS["results"]}
    )
    assert parse._dest(cfg.data_dir, "results", R1).is_file()
    assert features._read_rows(cfg.data_dir, "results", R1) == []
    assert features._read_rows(cfg.data_dir, "results", R1, features._RESULTS_HIST_COLUMNS) == []
    missing = parse._dest(cfg.data_dir, "results", R2)
    with pytest.raises(FileNotFoundError, match=re.escape(str(missing))):
        features._read_rows(cfg.data_dir, "results", R2, features._RESULTS_HIST_COLUMNS)


def test_date_range_filter(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    code, out = run(cfg, capsys, R2, R2)
    assert code == 0 and written_days(out) == [R2.isoformat()]
    assert "対象 1 日" in out
    assert not out_file(cfg, R1).exists() and not out_file(cfg, R3).exists()
    code, out = run(cfg, capsys, R2, None)
    assert written_days(out) == [R3.isoformat()] and skipped_days(out) == [R2.isoformat()]
    code, out = run(cfg, capsys, None, R1)
    assert written_days(out) == [R1.isoformat()]
    with pytest.raises(ValueError):
        run_features(cfg, R3, R1)


def test_history_uses_days_before_start(tmp_path, capsys):
    # --from より前（365 日以内）の K を履歴に使う。範囲外の日の特徴量は作らない
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    code, out = run(cfg, capsys, R3, R3)
    assert code == 0 and written_days(out) == [R3.isoformat()]
    partial = feature_rows(cfg, R3)

    other = make_cfg(tmp_path / "full")
    three_days(other)
    assert run(other, capsys)[0] == 0
    assert partial == feature_rows(other, R3)
    assert all(r["racer_avg_finish_10"] is not None for r in partial)


def test_partial_rerun_matches_full_force(tmp_path, capsys):
    days = [R1 + dt.timedelta(days=i) for i in range(5)]
    mid = days[2]

    def world_for(changed: bool) -> dict:
        w = {d: synth_day(d) for d in days}
        if changed:
            for r in w[mid]["results"]:
                r["finish"] = 7 - r["finish"]
                r["st"] = r["st"] + 0.05
        return w

    cfg = make_cfg(tmp_path / "a")
    place_world(cfg, world_for(False))
    assert run(cfg, capsys)[0] == 0
    # 途中の日の K を変えて parse し直し、before_info も作り直す
    place_day(cfg, mid, world_for(True)[mid], k_sha="k2")
    code, out = run(cfg, capsys)
    assert code == 0
    assert written_days(out) == [d.isoformat() for d in days[2:]]
    assert skipped_days(out) == [d.isoformat() for d in days[:2]]

    ref = make_cfg(tmp_path / "b")
    w = world_for(True)
    for d in days:
        place_day(ref, d, w[d], k_sha="k2" if d == mid else "k1")
    code, out = run(ref, capsys, force=True)
    assert code == 0 and len(written_days(out)) == 5
    for d in days:
        assert pq.read_table(out_file(cfg, d)).equals(pq.read_table(out_file(ref, d))), d
        a = pq.read_schema(out_file(cfg, d)).metadata
        assert a == pq.read_schema(out_file(ref, d)).metadata, d
    # 変えた日の後の履歴は実際に変わっている（突き合わせが素通りでない）
    base = make_cfg(tmp_path / "c")
    place_world(base, world_for(False))
    assert run(base, capsys)[0] == 0
    assert feature_rows(base, days[3]) != feature_rows(cfg, days[3])
    assert feature_rows(base, days[1]) == feature_rows(cfg, days[1])


@pytest.mark.parametrize("kind", BAD_KINDS)
def test_unexpected_input_is_day_error_in_runner(tmp_path, capsys, kind):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    # R2 の表に想定外を入れる（parse・pageparse の出力をそのまま書き換えた形）
    t = world[R2]
    races = list(t["races"])
    entries = list(t["entries"])
    meta_b = {parse._META_B: "b1", parse._META_K: "k1", parse._META_VERSION: parse.PARSE_VERSION}
    before_tbl = pq.read_table(parse._dest(cfg.data_dir, "before_info", R2))
    before_rows = before_tbl.to_pylist()
    r0 = races[0]["race_id"]
    if kind == "races_dup":
        races.append(dict(races[0]))
    elif kind == "before_dup":
        before_rows.append(dict(before_rows[0]))
    elif kind == "before_source":
        before_rows[0]["source"] = "odds"
    elif kind == "other_day":
        e = dict(entries[0], race_id=f"{R1:%Y%m%d}{r0[8:]}")
        entries.append(e)
    elif kind == "other_day_races":
        races.append(dict(races[0], race_id=f"{R3:%Y%m%d}{r0[8:]}"))
    elif kind in ("jcd_range", "jcd_zero"):
        jcd = "25" if kind == "jcd_range" else "00"
        bad = f"{R2:%Y%m%d}{jcd}01"
        races.append(dict(races[0], race_id=bad, jcd=jcd))
        entries.extend(dict(e, race_id=bad) for e in entries[:6])
    for name, rows in (("races", races), ("entries", entries)):
        parse.write_tables(cfg.data_dir, R2, {name: rows}, meta_b, {name: parse.SCHEMAS[name]})
    meta_p = {
        k.decode(): v.decode()
        for k, v in before_tbl.schema.metadata.items()
        if k.startswith(b"boatev.")
    }
    parse.write_tables(
        cfg.data_dir,
        R2,
        {"before_info": before_rows},
        meta_p,
        {"before_info": pageparse.SCHEMAS["before_info"]},
    )
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"{R2.isoformat()} エラー" in out
    assert not out_file(cfg, R2).exists()
    assert written_days(out) == [R1.isoformat(), R3.isoformat()]


def test_exit_codes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    code, out = run(cfg, capsys)
    assert code == 0 and "対象 0 日" in out  # 対象なし
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    (cfg.data_dir / "processed" / "before_info" / f"{R3:%Y%m%d}.parquet").unlink()
    code, out = run(cfg, capsys)
    assert code == 1 and "エラー 1" in out
    assert run(cfg, capsys, R1, R2)[0] == 0

    # Ctrl-C：書きかけ（一時ファイル）も出力も残らない
    cfg2 = make_cfg(tmp_path / "ctrlc")
    three_days(cfg2)
    orig = pq.write_table
    n = {"calls": 0}

    def interrupt_second(table, where, *a, **k):
        n["calls"] += 1
        if n["calls"] == 2:
            raise KeyboardInterrupt
        return orig(table, where, *a, **k)

    monkeypatch.setattr(parse.pq, "write_table", interrupt_second)
    code, out = run(cfg2, capsys)
    assert code == 130
    assert "同じコマンドを再実行すると続きから" in out
    fdir = cfg2.data_dir / "processed" / "features"
    assert sorted(p.name for p in fdir.iterdir()) == [f"{R1:%Y%m%d}.parquet"]
    monkeypatch.setattr(parse.pq, "write_table", orig)
    code, out = run(cfg2, capsys)
    assert code == 0
    assert skipped_days(out) == [R1.isoformat()]
    assert written_days(out) == [R2.isoformat(), R3.isoformat()]


# ---------------------------------------------------------------- 鮮度の確認（stale_days）

STALE = features.STALE_REASON


def test_entry_dates_range(tmp_path):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    dd = cfg.data_dir
    assert features.entry_dates(dd, None, None) == [R1, R2, R3]
    assert features.entry_dates(dd, R2, R3) == [R2, R3]
    assert features.entry_dates(dd, R1, R1) == [R1]
    assert features.entry_dates(dd, None, R2) == [R1, R2]
    assert features.entry_dates(dd, R2, None) == [R2, R3]
    assert features.entry_dates(dd, R3 + dt.timedelta(days=1), None) == []
    assert features.entry_dates(tmp_path / "none", None, None) == []


def test_stale_days_fresh_after_run(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    # features を作る前は全日が古い
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == [(d, STALE) for d in (R1, R2, R3)]
    assert run(cfg, capsys)[0] == 0
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == []
    assert features.stale_days(cfg.data_dir, [R2]) == []
    assert features.stale_days(cfg.data_dir, []) == []
    # 版が変われば全日が古い（run_features の飛ばし判定と同じ規則）
    monkeypatch.setattr(features, "FEATURES_VERSION", "next")
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == [(d, STALE) for d in (R1, R2, R3)]


def test_stale_days_detects_changed_input(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    # 窓の日 R1 の K を parse し直した（results・races のメタデータが変わる）→ 窓に R1 を含む日
    place_day(cfg, R1, world[R1], k_sha="k2")
    assert features.stale_days(cfg.data_dir, [R2, R3]) == [(R2, STALE), (R3, STALE)]
    code, out = run(cfg, capsys)
    assert code == 0 and written_days(out) == [d.isoformat() for d in (R1, R2, R3)]
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == []
    # D（R2）の before_info を書き換えた → R2 だけ
    place_before(cfg, R2, world[R2], pages_sha="p2")
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == [(R2, STALE)]
    # run_features の判定と一致する
    code, out = run(cfg, capsys)
    assert code == 0 and written_days(out) == [R2.isoformat()]


def test_stale_days_missing_features(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    out_file(cfg, R2).unlink()
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == [(R2, STALE)]
    # 順不同・重複ありで渡しても、日付順・重複なしで返る
    assert features.stale_days(cfg.data_dir, [R3, R2, R1, R2]) == [(R2, STALE)]


def test_stale_days_error_day(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    assert run(cfg, capsys)[0] == 0
    # features を作った後に before_info が消えた（古い features が残っている）
    (cfg.data_dir / "processed" / "before_info" / f"{R2:%Y%m%d}.parquet").unlink()
    assert out_file(cfg, R2).exists()
    got = features.stale_days(cfg.data_dir, [R1, R2, R3])
    assert [d for d, _ in got] == [R2]
    reason = got[0][1]
    assert reason != STALE and "before_info が無い" in reason and "pageparse" in reason


def _record_opened(monkeypatch) -> list[Path]:
    """pq.read_schema・read_table・read_metadata・ParquetFile に渡されたパスを記録する。"""
    opened: list[Path] = []

    def note(source) -> None:
        if isinstance(source, (str, Path)):
            opened.append(Path(source).resolve())

    def wrap(orig):
        def f(source, *a, **k):
            note(source)
            return orig(source, *a, **k)

        return f

    for name in ("read_schema", "read_table", "read_metadata"):
        monkeypatch.setattr(pq, name, wrap(getattr(pq, name)))

    orig_pf = pq.ParquetFile

    class RecordingParquetFile(orig_pf):
        def __init__(self, source, *a, **k):
            note(source)
            super().__init__(source, *a, **k)

    monkeypatch.setattr(pq, "ParquetFile", RecordingParquetFile)
    return opened


def test_stale_days_does_not_open_later_k_days(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    r4 = R3 + dt.timedelta(days=1)
    r5 = R3 + dt.timedelta(days=2)
    world = {d: synth_day(d) for d in (R1, R2, R3, r4, r5)}
    place_world(cfg, world)
    assert run(cfg, capsys)[0] == 0
    # dates より後の日の results・races を壊す（開けば例外か、読めない印になる）
    later = set()
    for d in (r4, r5):
        for t in ("results", "races"):
            p = parse._dest(cfg.data_dir, t, d)
            p.write_bytes(b"not a parquet file")
            later.add(p.resolve())

    opened = _record_opened(monkeypatch)
    assert features.stale_days(cfg.data_dir, [R1, R2, R3]) == []
    assert later.isdisjoint(opened)
    # 陽性対照：窓の日（R1・R2）の results・races は記録される
    window = {
        parse._dest(cfg.data_dir, t, d).resolve() for d in (R1, R2) for t in ("results", "races")
    }
    assert window <= set(opened)

    # before なしの _KDays は今までどおり全日（後の日を含む）のメタデータを開く
    opened.clear()
    kdays = features._KDays(cfg.data_dir)
    assert kdays.dates == [R1, R2, R3, r4, r5]
    assert later <= set(opened)
    assert kdays.meta("results", r4) == features._UNREADABLE
    # before を渡すと before より前の日だけ
    opened.clear()
    kdays = features._KDays(cfg.data_dir, before=R3)
    assert kdays.dates == [R1, R2]
    assert {p.name for p in opened} == {f"{d:%Y%m%d}.parquet" for d in (R1, R2)}


# ------------------------------------------------ history_view・day_inputs（today 用）


def test_history_view_matches_run_features_history(tmp_path, capsys):
    """history_view(D) は run_features が D で使う履歴と同じ値を返す（窓の日・値）。"""
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    view, k_days = features.history_view(cfg.data_dir, R3)
    assert view.asof == R3
    assert k_days == [R1, R2]
    h = History(days=features.HISTORY_DAYS)
    for d in (R1, R2):
        h.add_day(d, world[d]["results"], world[d]["races"])
    ref = h.snapshot(R3)
    for e in world[R3]["entries"]:
        assert view.racer(e["racer_id"], e["boat"]) == ref.racer(e["racer_id"], e["boat"])
    for b in range(1, 7):
        for w in (*WINDS, None):
            assert view.venue(JCD, b, w) == ref.venue(JCD, b, w)
    # D 自身と D 以降の K は入らない
    assert features.history_view(cfg.data_dir, R1)[1] == []


def test_history_view_excludes_b_only_days_from_k_days(tmp_path):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    b_only = {**world[R2], "results": [], "payouts": []}
    place_day(cfg, R2, b_only)
    view, k_days = features.history_view(cfg.data_dir, R3)
    assert k_days == [R1]
    assert view.asof == R3


def test_history_view_one_sided_or_unreadable_day_is_feature_error(tmp_path):
    cfg = make_cfg(tmp_path)
    three_days(cfg)
    parse._dest(cfg.data_dir, "races", R1).unlink()
    with pytest.raises(FeatureError, match="片方"):
        features.history_view(cfg.data_dir, R3)
    cfg2 = make_cfg(tmp_path / "b")
    three_days(cfg2)
    parse._dest(cfg2.data_dir, "results", R2).write_bytes(b"not a parquet file")
    with pytest.raises(FeatureError, match="読めない"):
        features.history_view(cfg2.data_dir, R3)


def test_history_view_window_limits(tmp_path):
    cfg = make_cfg(tmp_path)
    old = R3 - dt.timedelta(days=features.HISTORY_DAYS + 1)
    edge = R3 - dt.timedelta(days=features.HISTORY_DAYS)
    for d in (old, edge):
        place_day(cfg, d, synth_day(d))
    assert features.history_view(cfg.data_dir, R3)[1] == [edge]


def test_day_inputs_reads_entries_and_race_columns(tmp_path):
    cfg = make_cfg(tmp_path)
    world = three_days(cfg)
    entries, races = features.day_inputs(cfg.data_dir, R2)
    assert entries == read_processed(cfg.data_dir, "entries", start=R2, end=R2).to_pylist()
    assert len(entries) == len(world[R2]["entries"])
    assert set(races[0]) == set(features._RACES_DAY_COLUMNS)
    assert len(races) == len(world[R2]["races"])
    with pytest.raises(FileNotFoundError):
        features.day_inputs(cfg.data_dir, R3 + dt.timedelta(days=1))
