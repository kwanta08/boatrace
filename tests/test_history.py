"""boatev.history（K の履歴の集計）のテスト。"""

from __future__ import annotations

import datetime as dt
import math
import random
from collections import defaultdict
from typing import Any

import pytest

from boatev.history import History, RacerStats, VenueStats

D0 = dt.date(2024, 1, 1)
WINDS = ("無風", "北", "北東", "東", "南東", "南", "南西", "西", "北西")


def rid(date: dt.date, jcd: str, rno: int) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def res(
    race_id: str,
    boat: int,
    racer_id: int,
    finish: int | None,
    st: float | None = 0.15,
    status: str | None = None,
) -> dict[str, Any]:
    return {
        "race_id": race_id,
        "boat": boat,
        "racer_id": racer_id,
        "finish": finish,
        "st": st,
        "status": status,
    }


def race(race_id: str, wind_dir: str | None = "北") -> dict[str, Any]:
    return {"race_id": race_id, "wind_dir": wind_dir}


def day(n: int) -> dt.date:
    return D0 + dt.timedelta(days=n)


def add_single(h: History, date: dt.date, rows: list[dict[str, Any]], wind: str | None = "北"):
    """rows の race_id ごとに races の行を作って 1 日分を足す。"""
    races = [race(r, wind) for r in sorted({row["race_id"] for row in rows})]
    h.add_day(date, rows, races)


def test_avg_finish_last_10():
    h = History()
    # 11 走：1 走目だけ 6 着、残り 10 走は 1 着 → 最後の 10 走の平均は 1.0
    for i in range(11):
        add_single(h, day(i), [res(rid(day(i), "01", 1), 1, 100, 6 if i == 0 else 1)])
    s = h.snapshot(day(11)).racer(100, 1)
    assert s.avg_finish_10 == pytest.approx(1.0)
    assert s.boat_win_rate_1y == pytest.approx(10 / 11)


def test_finish_null_counts_as_6():
    h = History()
    add_single(h, day(0), [res(rid(day(0), "01", 1), 1, 100, None, status="S")])
    add_single(h, day(1), [res(rid(day(1), "01", 1), 1, 100, 2)])
    assert h.snapshot(day(2)).racer(100, 1).avg_finish_10 == pytest.approx(4.0)


def test_absent_not_a_run():
    h = History()
    add_single(h, day(0), [res(rid(day(0), "01", 1), 1, 100, None, st=None, status="K")])
    add_single(h, day(1), [res(rid(day(1), "01", 1), 2, 100, 3)])
    v = h.snapshot(day(2))
    s = v.racer(100, 1)
    assert s.avg_finish_10 == pytest.approx(3.0)
    assert s.boat_win_rate_1y is None  # 艇番 1 は欠場だけ
    assert v.venue("01", 1, "北") == VenueStats(None, None)
    only_absent = History()
    add_single(only_absent, day(0), [res(rid(day(0), "01", 1), 1, 7, None, None, "K")])
    assert only_absent.snapshot(day(1)).racer(7, 1) == RacerStats(None, None, None, None)


def test_avg_st_excludes_f_and_l():
    h = History()
    add_single(h, day(0), [res(rid(day(0), "01", 1), 1, 100, None, st=-0.05, status="F")])
    add_single(h, day(1), [res(rid(day(1), "01", 1), 1, 100, None, st=1.20, status="L")])
    add_single(h, day(2), [res(rid(day(2), "01", 1), 1, 100, 2, st=0.10)])
    add_single(h, day(3), [res(rid(day(3), "01", 1), 1, 100, 3, st=None)])
    add_single(h, day(4), [res(rid(day(4), "01", 1), 1, 100, None, st=0.30, status="S")])
    s = h.snapshot(day(5)).racer(100, 1)
    assert s.avg_st_10 == pytest.approx(0.20)
    assert s.avg_finish_10 == pytest.approx((6 + 6 + 2 + 3 + 6) / 5)

    only_f = History()
    add_single(only_f, day(0), [res(rid(day(0), "01", 1), 1, 100, None, -0.01, "F")])
    s = only_f.snapshot(day(1)).racer(100, 1)
    assert s.avg_st_10 is None
    assert s.avg_finish_10 == pytest.approx(6.0)


def test_f_count_1y():
    h = History(last_n=2)
    add_single(h, day(0), [res(rid(day(0), "01", 1), 1, 100, None, -0.01, "F")])
    add_single(h, day(1), [res(rid(day(1), "01", 1), 1, 100, None, -0.02, "F")])
    add_single(h, day(2), [res(rid(day(2), "01", 1), 1, 100, 1)])
    add_single(h, day(3), [res(rid(day(3), "01", 1), 1, 100, 1)])
    add_single(h, day(4), [res(rid(day(4), "01", 1), 1, 200, 1)])
    v = h.snapshot(day(5))
    # F 回数は last_n ではなく窓全体で数える
    assert v.racer(100, 1).f_count_1y == 2
    # 走があって F が無い選手は 0（記録なしの None と分ける）
    assert v.racer(200, 1).f_count_1y == 0
    assert v.racer(300, 1).f_count_1y is None


def test_boat_win_rate():
    h = History()
    r0 = rid(day(0), "01", 1)
    # 同着の 1 着は両艇とも 1 着
    add_single(h, day(0), [res(r0, 1, 100, 1), res(r0, 2, 200, 1), res(r0, 3, 300, 3)])
    r1 = rid(day(1), "01", 1)
    add_single(h, day(1), [res(r1, 1, 100, 4), res(r1, 3, 200, 1)])
    r2 = rid(day(2), "01", 1)
    add_single(h, day(2), [res(r2, 2, 100, 1)])
    v = h.snapshot(day(3))
    assert v.racer(100, 1).boat_win_rate_1y == pytest.approx(0.5)
    assert v.racer(100, 2).boat_win_rate_1y == pytest.approx(1.0)
    assert v.racer(100, 3).boat_win_rate_1y is None
    assert v.racer(200, 2).boat_win_rate_1y == pytest.approx(1.0)
    assert v.racer(200, 3).boat_win_rate_1y == pytest.approx(1.0)


def test_venue_boat_win_rate():
    h = History()
    a = rid(day(0), "01", 1)
    b = rid(day(0), "01", 2)
    c = rid(day(0), "02", 1)
    rows = [
        res(a, 1, 1, 1),
        res(a, 2, 2, 1),  # 同着
        res(b, 1, 3, 2),
        res(b, 2, 4, None, -0.01, "F"),
        res(b, 3, 5, None, None, "K"),  # 欠場は数えない
        res(c, 1, 6, 1),
    ]
    add_single(h, day(0), rows)
    v = h.snapshot(day(1))
    assert v.venue("01", 1, None).boat_win_rate_1y == pytest.approx(0.5)
    assert v.venue("01", 2, None).boat_win_rate_1y == pytest.approx(0.5)
    assert v.venue("01", 3, None).boat_win_rate_1y is None
    assert v.venue("02", 1, None).boat_win_rate_1y == pytest.approx(1.0)
    assert v.venue("03", 1, None).boat_win_rate_1y is None


def test_venue_wind_boat_win_rate():
    h = History()
    a = rid(day(0), "01", 1)
    b = rid(day(0), "01", 2)
    c = rid(day(0), "01", 3)
    results = [res(a, 1, 1, 1), res(b, 1, 2, 2), res(c, 1, 3, 1)]
    races = [race(a, "北"), race(b, "北"), race(c, "南")]
    h.add_day(day(0), results, races)
    d = rid(day(1), "01", 1)
    h.add_day(day(1), [res(d, 1, 4, 1)], [race(d, None)])  # 風向が null のレース
    v = h.snapshot(day(2))
    assert v.venue("01", 1, "北").wind_boat_win_rate_1y == pytest.approx(0.5)
    assert v.venue("01", 1, "南").wind_boat_win_rate_1y == pytest.approx(1.0)
    assert v.venue("01", 1, "東").wind_boat_win_rate_1y is None
    # いま作るレースの wind_dir が None なら null（場×艇番の方は数える）
    s = v.venue("01", 1, None)
    assert s.wind_boat_win_rate_1y is None
    assert s.boat_win_rate_1y == pytest.approx(3 / 4)


def test_no_history_is_null():
    h = History()
    add_single(h, day(0), [res(rid(day(0), "01", 1), 1, 100, 1)])
    v = h.snapshot(day(1))
    assert v.racer(999, 1) == RacerStats(None, None, None, None)
    assert History().snapshot(day(0)).racer(100, 1) == RacerStats(None, None, None, None)


def _boundary_stats(run_day: dt.date, asof: dt.date) -> tuple[RacerStats, RacerStats, VenueStats]:
    """境界の日 run_day に複数の走を置き、asof − 10 日に基準の走を置いた History の集計値。"""
    h = History()  # 既定の days=365, last_n=10
    edge = rid(run_day, "01", 1)
    h.add_day(
        run_day,
        [
            res(edge, 1, 100, 1, st=0.10),  # 1 着の走（選手 100、艇番 1）
            res(edge, 2, 200, None, st=-0.03, status="F"),  # F の走（選手 200）
            res(edge, 3, 300, 2, st=0.20),
        ],
        [race(edge, "北")],
    )
    base_day = asof - dt.timedelta(days=10)
    base = rid(base_day, "01", 1)
    h.add_day(
        base_day,
        [
            res(base, 1, 100, 3, st=0.20),
            res(base, 2, 200, 2, st=0.15),
            res(base, 3, 300, 1, st=0.12),
        ],
        [race(base, "北")],
    )
    v = h.snapshot(asof)
    return v.racer(100, 1), v.racer(200, 2), v.venue("01", 1, "北")


def test_window_boundary():
    asof = dt.date(2025, 3, 1)
    inside = asof - dt.timedelta(days=365)
    outside = asof - dt.timedelta(days=366)

    r1_in, r2_in, v_in = _boundary_stats(inside, asof)
    r1_out, r2_out, v_out = _boundary_stats(outside, asof)

    # avg_finish_10：選手 100 は (1+3)/2 と 3、選手 200 は (6+2)/2 と 2
    assert r1_in.avg_finish_10 == pytest.approx(2.0)
    assert r1_out.avg_finish_10 == pytest.approx(3.0)
    assert r2_in.avg_finish_10 == pytest.approx(4.0)
    assert r2_out.avg_finish_10 == pytest.approx(2.0)
    # avg_st_10：選手 100 は (0.10+0.20)/2 と 0.20
    assert r1_in.avg_st_10 == pytest.approx(0.15)
    assert r1_out.avg_st_10 == pytest.approx(0.20)
    # f_count_1y：選手 200 は 1 と 0
    assert r2_in.f_count_1y == 1
    assert r2_out.f_count_1y == 0
    # boat_win_rate_1y：選手 100 の艇番 1 は 1/2 と 0
    assert r1_in.boat_win_rate_1y == pytest.approx(0.5)
    assert r1_out.boat_win_rate_1y == pytest.approx(0.0)
    # 場×艇番・場×風向×艇番：1/2 と 0
    assert v_in.boat_win_rate_1y == pytest.approx(0.5)
    assert v_out.boat_win_rate_1y == pytest.approx(0.0)
    assert v_in.wind_boat_win_rate_1y == pytest.approx(0.5)
    assert v_out.wind_boat_win_rate_1y == pytest.approx(0.0)


def test_snapshot_rejects_same_or_later_day():
    h = History()
    add_single(h, day(5), [res(rid(day(5), "01", 1), 1, 100, 1)])
    with pytest.raises(ValueError):
        h.snapshot(day(5))
    with pytest.raises(ValueError):
        h.snapshot(day(4))
    assert h.snapshot(day(6)).racer(100, 1).avg_finish_10 == pytest.approx(1.0)


def test_add_day_must_increase():
    h = History()
    h.add_day(day(3), [], [])
    with pytest.raises(ValueError):
        h.add_day(day(3), [], [])
    with pytest.raises(ValueError):
        h.add_day(day(2), [], [])
    h.add_day(day(4), [], [])


def test_snapshot_must_not_go_back():
    h = History()
    h.snapshot(day(10))
    h.snapshot(day(10))  # 同じ asof は可
    with pytest.raises(ValueError):
        h.snapshot(day(9))


def test_view_invalid_after_change():
    h = History()
    v = h.snapshot(day(1))
    h.add_day(day(1), [], [])
    with pytest.raises(RuntimeError):
        v.racer(100, 1)


def test_order_within_day():
    h = History(last_n=1)
    late = rid(day(0), "01", 3)
    early = rid(day(0), "01", 1)
    # 行の並びは逆順で渡す。最後の 1 走は race_id の大きい方（5 着）
    rows = [res(late, 1, 100, 5, st=0.30), res(early, 1, 100, 1, st=0.10)]
    add_single(h, day(0), rows)
    s = h.snapshot(day(1)).racer(100, 1)
    assert s.avg_finish_10 == pytest.approx(5.0)
    assert s.avg_st_10 == pytest.approx(0.30)


# ---- 増分更新と素朴な全走査の突き合わせ ----


def _generate(
    rng: random.Random, n_days: int, venues: tuple[str, ...], n_racers: int, p_race_day: float
) -> list[tuple[dt.date, list[dict[str, Any]], list[dict[str, Any]], bool]]:
    """合成した K。(日付, results, races, add_day を呼ぶか) の日付順のリスト。"""
    out = []
    for i in range(n_days):
        date = day(i)
        if rng.random() >= p_race_day:
            # 走らない日：add_day を呼ばない日と、空で呼ぶ日の両方を作る
            out.append((date, [], [], rng.random() < 0.5))
            continue
        results: list[dict[str, Any]] = []
        races: list[dict[str, Any]] = []
        for jcd in venues:
            n_races = rng.randint(1, 3) if len(venues) == 1 else rng.randint(0, 3)
            rnos = rng.sample(range(1, 13), n_races)
            for rno in rnos:
                race_id = rid(date, jcd, rno)
                races.append(race(race_id, rng.choice(WINDS + (None,))))
                racers = rng.sample(range(1, n_racers + 1), 6)
                order = list(range(1, 7))
                rng.shuffle(order)
                dead_heat = rng.random() < 0.15
                for boat, (racer_id, finish) in enumerate(zip(racers, order, strict=True), 1):
                    u = rng.random()
                    status: str | None = None
                    f: int | None = finish
                    st: float | None = round(rng.uniform(0.0, 0.4), 2)
                    if u < 0.06:
                        status, f, st = "K", None, None
                    elif u < 0.12:
                        status, f, st = "F", None, -round(rng.uniform(0.01, 0.05), 2)
                    elif u < 0.16:
                        status, f, st = "L", None, round(rng.uniform(1.0, 2.0), 2)
                    elif u < 0.20:
                        status, f = "S", None
                    elif u < 0.25:
                        st = None
                    if dead_heat and finish == 2 and f is not None:
                        f = 1
                    results.append(res(race_id, boat, racer_id, f, st, status))
        rng.shuffle(results)
        out.append((date, results, races, True))
    return out


def _naive(
    all_runs: list[dict[str, Any]], asof: dt.date, days: int, last_n: int
) -> tuple[dict[tuple[int, int], tuple], dict[tuple[str, int, str | None], tuple]]:
    """窓の走を全走査して定義どおりに計算する。キーに無い組は全部 None。"""
    lo = asof - dt.timedelta(days=days)
    hi = asof - dt.timedelta(days=1)
    window = [
        r
        for r in all_runs
        if lo <= r["date"] <= hi and r["status"] != "K"  # 欠場は走でない
    ]
    window.sort(key=lambda r: (r["date"], r["race_id"]))

    by_racer: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in window:
        by_racer[r["racer_id"]].append(r)
    racer_out: dict[tuple[int, int], tuple] = {}
    for racer_id, runs in by_racer.items():
        last = runs[-last_n:]
        avg_finish = sum(6 if r["finish"] is None else r["finish"] for r in last) / len(last)
        sts = [r["st"] for r in last if r["status"] not in ("F", "L") and r["st"] is not None]
        avg_st = sum(sts) / len(sts) if sts else None
        f_count = sum(1 for r in runs if r["status"] == "F")
        for boat in range(1, 7):
            same = [r for r in runs if r["boat"] == boat]
            rate = sum(1 for r in same if r["finish"] == 1) / len(same) if same else None
            racer_out[(racer_id, boat)] = (avg_finish, avg_st, f_count, rate)

    venue_out: dict[tuple[str, int, str | None], tuple] = {}
    jcds = {r["race_id"][8:10] for r in window}
    for jcd in jcds:
        for boat in range(1, 7):
            same = [r for r in window if r["race_id"][8:10] == jcd and r["boat"] == boat]
            rate = sum(1 for r in same if r["finish"] == 1) / len(same) if same else None
            for wind in WINDS + (None,):
                if wind is None:
                    wrate = None
                else:
                    ws = [r for r in same if r["wind_dir"] == wind]
                    wrate = sum(1 for r in ws if r["finish"] == 1) / len(ws) if ws else None
                venue_out[(jcd, boat, wind)] = (rate, wrate)
    return racer_out, venue_out


def _close(a: float | int | None, b: float | int | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


@pytest.mark.parametrize(
    ("days", "last_n", "n_days", "venues", "p_race_day", "seed"),
    [
        (7, 3, 60, ("01", "02"), 0.8, 20240101),
        (365, 10, 400, ("01",), 0.3, 20240102),
    ],
)
def test_matches_brute_force(days, last_n, n_days, venues, p_race_day, seed):
    rng = random.Random(seed)
    n_racers = 12
    data = _generate(rng, n_days, venues, n_racers, p_race_day)

    all_runs: list[dict[str, Any]] = []
    for date, results, races, _ in data:
        wind_of = {r["race_id"]: r["wind_dir"] for r in races}
        for r in results:
            all_runs.append({**r, "date": date, "wind_dir": wind_of[r["race_id"]]})

    # 生成データに F・L・S・K・同着・窓から出る走が含まれる
    statuses = {r["status"] for r in all_runs}
    assert {"F", "L", "S", "K", None} <= statuses
    wins_per_race: dict[str, int] = defaultdict(int)
    for r in all_runs:
        if r["finish"] == 1:
            wins_per_race[r["race_id"]] += 1
    assert any(n >= 2 for n in wins_per_race.values())
    final_asof = day(n_days + 3)
    assert any(r["date"] < final_asof - dt.timedelta(days=days) for r in all_runs)
    assert any(r["st"] is None and r["status"] is None for r in all_runs)

    h = History(days=days, last_n=last_n)
    racer_ids = list(range(1, n_racers + 1)) + [999]
    jcds = venues + ("99",)
    asofs = [d for d, *_ in data] + [day(n_days + k) for k in range(4)]
    by_date = {d: (results, races, call) for d, results, races, call in data}
    expired_checked = False
    for asof in asofs:
        view = h.snapshot(asof)
        racer_exp, venue_exp = _naive(all_runs, asof, days, last_n)
        for racer_id in racer_ids:
            for boat in range(1, 7):
                got = view.racer(racer_id, boat)
                exp = racer_exp.get((racer_id, boat), (None, None, None, None))
                got_t = (got.avg_finish_10, got.avg_st_10, got.f_count_1y, got.boat_win_rate_1y)
                assert all(map(_close, got_t, exp, strict=True)), (asof, racer_id, boat, got_t, exp)
        for jcd in jcds:
            for boat in range(1, 7):
                for wind in WINDS + (None,):
                    got_v = view.venue(jcd, boat, wind)
                    exp_v = venue_exp.get((jcd, boat, wind), (None, None))
                    got_vt = (got_v.boat_win_rate_1y, got_v.wind_boat_win_rate_1y)
                    assert all(map(_close, got_vt, exp_v, strict=True)), (asof, jcd, boat, wind)
        if any(r["date"] < asof - dt.timedelta(days=days) for r in all_runs):
            expired_checked = True
        if asof in by_date:
            results, races, call = by_date[asof]
            if call:
                h.add_day(asof, results, races)
    # 窓から出た走がある時点でも突き合わせた
    assert expired_checked
