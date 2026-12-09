from __future__ import annotations

import datetime as dt

import pyarrow as pa
import pytest

from boatev.split import DEFAULT_PERIODS, Period, period_of, split_by_date, validate_periods

D = dt.date


def _table(dates: list[dt.date], *, with_date: bool) -> pa.Table:
    rids = [f"{d:%Y%m%d}04{1 + i % 12:02d}" for i, d in enumerate(dates)]
    cols = {"race_id": rids, "boat": [1 + i % 6 for i in range(len(dates))]}
    if with_date:
        cols["date"] = pa.array(dates, type=pa.date32())
    return pa.table(cols)


def test_default_periods_match_spec():
    got = {p.name: (p.start, p.end) for p in DEFAULT_PERIODS}
    assert got == {
        "train": (D(2020, 1, 1), D(2024, 6, 30)),
        "valid": (D(2024, 7, 1), D(2025, 6, 30)),
        "test": (D(2025, 7, 1), D(2026, 6, 30)),
    }
    validate_periods(DEFAULT_PERIODS)


@pytest.mark.parametrize(
    ("date", "expected"),
    [
        (D(2019, 12, 31), None),
        (D(2020, 1, 1), "train"),
        (D(2024, 6, 30), "train"),
        (D(2024, 7, 1), "valid"),
        (D(2025, 6, 30), "valid"),
        (D(2025, 7, 1), "test"),
        (D(2026, 6, 30), "test"),
        (D(2026, 7, 1), None),
    ],
)
def test_boundaries(date, expected):
    assert period_of(date) == expected


def test_same_date_never_in_two_periods():
    days = []
    d = D(2019, 12, 1)
    while d <= D(2026, 7, 31):
        days.extend([d, d])  # 同じ日に 2 行（同じ日のレースが複数）
        d += dt.timedelta(days=1)
    for with_date in (True, False):
        parts = split_by_date(_table(days, with_date=with_date), include_test=True)
        seen: dict[str, str] = {}
        for name, t in parts.items():
            for rid in t.column("race_id").to_pylist():
                day = rid[:8]
                assert seen.setdefault(day, name) == name
        # 行は欠けも増えもしない（期間外を除く）
        expected = sum(1 for x in days if period_of(x) is not None)
        assert sum(t.num_rows for t in parts.values()) == expected


def test_split_uses_date_column_or_race_id():
    # date 列があれば race_id より優先する
    t = pa.table(
        {
            "race_id": ["202001010401", "202001010402"],
            "date": pa.array([D(2024, 7, 1), D(2020, 1, 1)], type=pa.date32()),
        }
    )
    parts = split_by_date(t)
    assert parts["train"].column("race_id").to_pylist() == ["202001010402"]
    assert parts["valid"].column("race_id").to_pylist() == ["202001010401"]
    # date 列が無ければ race_id の先頭 8 桁
    t2 = pa.table({"race_id": ["202407010401", "202001010402", "201901010101"]})
    parts2 = split_by_date(t2)
    assert parts2["train"].column("race_id").to_pylist() == ["202001010402"]
    assert parts2["valid"].column("race_id").to_pylist() == ["202407010401"]
    assert parts2["train"].schema == t2.schema


def test_include_test_default_false():
    t = _table([D(2025, 7, 1), D(2025, 6, 30)], with_date=True)
    assert set(split_by_date(t)) == {"train", "valid"}
    parts = split_by_date(t, include_test=True)
    assert set(parts) == {"train", "valid", "test"}
    assert parts["test"].num_rows == 1
    assert parts["test"].schema == t.schema


def test_invalid_periods_rejected():
    ok = Period("a", D(2020, 1, 1), D(2020, 12, 31))
    with pytest.raises(ValueError):  # 重なり
        validate_periods([ok, Period("b", D(2020, 12, 31), D(2021, 6, 30))])
    with pytest.raises(ValueError):  # 逆順
        validate_periods([Period("a", D(2021, 1, 1), D(2020, 1, 1))])
    with pytest.raises(ValueError):  # 名前重複
        validate_periods([ok, Period("a", D(2022, 1, 1), D(2022, 12, 31))])
    with pytest.raises(ValueError):
        split_by_date(_table([D(2020, 1, 1)], with_date=False), [ok, ok])


def test_empty_table():
    for with_date in (True, False):
        t = _table([], with_date=with_date)
        parts = split_by_date(t, include_test=True)
        assert set(parts) == {"train", "valid", "test"}
        for p in parts.values():
            assert p.num_rows == 0
            assert p.schema == t.schema
