"""学習・検証・テストの日付分割（spec「特徴量設計」の時点ルール 6）。

分けるのは日付だけで決める。同じ日のレースが複数の期間にまたがらない。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pyarrow as pa


@dataclass(frozen=True)
class Period:
    """期間。start・end は両端を含む。"""

    name: str
    start: dt.date
    end: dt.date


# spec「検証」の表の仮置きの範囲。ステップ 8 で確定したらここを直す。
DEFAULT_PERIODS: tuple[Period, ...] = (
    Period("train", dt.date(2020, 1, 1), dt.date(2024, 6, 30)),
    Period("valid", dt.date(2024, 7, 1), dt.date(2025, 6, 30)),
    Period("test", dt.date(2025, 7, 1), dt.date(2026, 6, 30)),
)

TEST_NAME = "test"


def validate_periods(periods: tuple[Period, ...] | list[Period]) -> None:
    """start > end、名前の重複、期間の重なりは ValueError。"""
    names: set[str] = set()
    for p in periods:
        if p.start > p.end:
            raise ValueError(f"期間 {p.name} の開始が終了より後です: {p.start} > {p.end}")
        if p.name in names:
            raise ValueError(f"期間名が重複しています: {p.name}")
        names.add(p.name)
    ordered = sorted(periods, key=lambda p: p.start)
    for a, b in zip(ordered, ordered[1:], strict=False):
        if b.start <= a.end:
            raise ValueError(f"期間が重なっています: {a.name} と {b.name}")


def period_of(
    date: dt.date, periods: tuple[Period, ...] | list[Period] = DEFAULT_PERIODS
) -> str | None:
    """その日が入る期間名。どれにも入らなければ None。"""
    for p in periods:
        if p.start <= date <= p.end:
            return p.name
    return None


def _row_dates(table: pa.Table) -> list[dt.date | None]:
    """行ごとの日付。date 列があればそれ、無ければ race_id の先頭 8 桁。"""
    if "date" in table.column_names:
        out: list[dt.date | None] = []
        for v in table.column("date").to_pylist():
            if isinstance(v, dt.datetime):
                v = v.date()
            out.append(v)
        return out
    if "race_id" not in table.column_names:
        raise ValueError("date 列も race_id 列もありません")
    out = []
    for rid in table.column("race_id").to_pylist():
        try:
            out.append(dt.datetime.strptime(str(rid)[:8], "%Y%m%d").date())
        except ValueError:
            out.append(None)
    return out


def split_by_date(
    table: pa.Table,
    periods: tuple[Period, ...] | list[Period] = DEFAULT_PERIODS,
    *,
    include_test: bool = False,
) -> dict[str, pa.Table]:
    """行の日付で期間ごとに分ける。どの期間にも入らない行は捨てる。

    include_test=False のとき名前 "test" の期間は返さない。
    返す表のスキーマは入力と同じ。
    """
    validate_periods(periods)
    dates = _row_dates(table)
    names = [None if d is None else period_of(d, periods) for d in dates]
    out: dict[str, pa.Table] = {}
    for p in periods:
        if p.name == TEST_NAME and not include_test:
            continue
        mask = pa.array([n == p.name for n in names], type=pa.bool_())
        out[p.name] = table.filter(mask)
    return out
