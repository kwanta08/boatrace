"""リーク防止のテスト（spec「特徴量設計」の時点ルール、plan s05-features の L1〜L9）。

比べ方（飛ばしで素通りさせない）：比べる 2 つの出力は、それぞれ別の tmp ディレクトリに入力を
書き、そのディレクトリで初めての `run_features` で作る。毎回、表示の「書き出し」に比べる日が
含まれ終了 0 であることを確かめてから値を比べる。「変わらない」側には同じ組み立てで「変わる」
側の陽性対照を置き、改変が届いていることを示す。

合成の表の書き方は tests/test_features.py の部品（parse・pageparse と同じ形、メタデータ込み、
before_info は `pageparse.k_proxy_rows`）を使う。
"""

from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from test_features import (
    make_cfg,
    out_file,
    page6,
    place_day,
    run,
    synth_day,
    written_days,
)

from boatev import parse
from boatev.features import (
    FEATURE_COLUMNS,
    FORBIDDEN_INPUTS,
    KEY_COLUMNS,
    META_COLUMNS,
    WIND_CODES,
)

D = dt.date(2024, 5, 10)
DM1 = D - dt.timedelta(days=1)
DM2 = D - dt.timedelta(days=2)
DP1 = D + dt.timedelta(days=1)

COMPARED = ("race_id", *FEATURE_COLUMNS, *META_COLUMNS)
HISTORY_COLUMNS = (
    "racer_avg_finish_10",
    "racer_avg_st_10",
    "racer_f_count_1y",
    "racer_boat_win_rate_1y",
    "venue_boat_win_rate_1y",
    "venue_wind_boat_win_rate_1y",
)


def base_world(*dates: dt.date) -> dict:
    return {d: synth_day(d) for d in (dates or (DM2, DM1, D))}


_counter = {"n": 0}


def first_run(tmp_path: Path, capsys, world: dict, *check: dt.date, k_sha=None, pages=None):
    """新しい tmp ディレクトリに world を書き、初めての run_features で作った check の日の行。

    返り値は {日付: {(race_id, boat): {列: 値}}}（列は FEATURE_COLUMNS・META_COLUMNS と race_id）。
    """
    return first_run_cfg(tmp_path, capsys, world, *check, k_sha=k_sha, pages=pages)[1]


def first_run_cfg(tmp_path: Path, capsys, world: dict, *check: dt.date, k_sha=None, pages=None):
    _counter["n"] += 1
    cfg = make_cfg(tmp_path / f"w{_counter['n']}")
    for d in sorted(world):
        place_day(
            cfg,
            d,
            world[d],
            k_sha=(k_sha or {}).get(d, "k1"),
            pages=(pages or {}).get(d, ()),
        )
    assert not (cfg.data_dir / "processed" / "features").exists()  # 初めての実行
    code, out = run(cfg, capsys)
    assert code == 0, out
    written = written_days(out)
    for d in check:
        assert d.isoformat() in written, out
    return cfg, {d: rows_of(cfg, d) for d in check}


def rows_of(cfg, date: dt.date) -> dict:
    return {
        (r["race_id"], r["boat"]): {c: r[c] for c in COMPARED}
        for r in pq.read_table(out_file(cfg, date)).to_pylist()
    }


def race_of(world: dict, date: dt.date, rno: int) -> str:
    return next(r["race_id"] for r in world[date]["races"] if r["rno"] == rno)


def swap_finish(world: dict, date: dt.date, rno: int = 1) -> None:
    """そのレースの 1 着と 6 着を入れ替える（展示タイムは変えない）。"""
    rid = race_of(world, date, rno)
    rows = [r for r in world[date]["results"] if r["race_id"] == rid]
    a = next(r for r in rows if r["finish"] == 1)
    b = next(r for r in rows if r["finish"] == 6)
    a["finish"], b["finish"] = 6, 1
    a["race_time"], b["race_time"] = b["race_time"], a["race_time"]


def mutate_results_and_payouts(world: dict, date: dt.date) -> None:
    """その日の結果の列（展示タイム以外）・canceled・払戻を全部書き換える。"""
    t = world[date]
    statuses = ("F", "S", "L", None, "F", "S")
    for i, r in enumerate(t["results"]):
        r["course"] = 7 - r["course"]
        r["st"] = -0.01 if statuses[i % 6] == "F" else r["st"] + 0.07
        new = statuses[i % 6]
        r["finish"] = (7 - r["finish"]) if new is None else None
        r["status"] = new
        r["status_code"] = None if new is None else f"{new}0"
        r["race_time"] = None if new else r["race_time"] + 3.0
        assert r["status"] != "K"  # 欠場は k_proxy の展示タイムを変えるので使わない
    for r in t["races"]:
        r["canceled"] = not r["canceled"]
    t["payouts"] = [
        {
            "race_id": r["race_id"],
            "bet_type": "単勝",
            "combo": "6",
            "payout_yen": 99990,
            "popularity": 6,
        }
        for r in t["races"]
    ]


def changed_columns(a: dict, b: dict) -> set[str]:
    assert a.keys() == b.keys()
    return {c for k in a for c in COMPARED if a[k][c] != b[k][c]}


# ---------------------------------------------------------------- L1・L2


def test_same_day_results_do_not_change_features(tmp_path, capsys):
    """L1：D の結果の列・canceled・払戻を書き換え K の sha を変えても D の特徴量は全列一致。"""
    base = first_run(tmp_path, capsys, base_world(), D)[D]

    w = base_world()
    mutate_results_and_payouts(w, D)
    got = first_run(tmp_path, capsys, w, D, k_sha={D: "k2"})[D]
    assert got == base

    # 陽性対照：同じ改変を D−1 に入れると D の履歴の列が変わる
    w = base_world()
    mutate_results_and_payouts(w, DM1)
    moved = first_run(tmp_path, capsys, w, D, k_sha={DM1: "k2"})[D]
    changed = changed_columns(base, moved)
    assert changed and changed <= set(HISTORY_COLUMNS)
    assert {"racer_avg_finish_10", "racer_avg_st_10", "racer_f_count_1y"} <= changed


def _naive_history(world: dict, date: dt.date) -> dict:
    """D の各艇の racer_avg_finish_10・racer_boat_win_rate_1y・venue_boat_win_rate_1y を
    world の前日までの results から素朴に計算する（この合成データは 10 走未満・status なし）。"""
    runs = [r for d in sorted(world) if d < date for r in world[d]["results"] if r["status"] != "K"]
    out = {}
    for e in world[date]["entries"]:
        mine = [r for r in runs if r["racer_id"] == e["racer_id"]][-10:]
        same_boat = [r for r in runs if r["racer_id"] == e["racer_id"] and r["boat"] == e["boat"]]
        venue = [
            r for r in runs if r["race_id"][8:10] == e["race_id"][8:10] and r["boat"] == e["boat"]
        ]
        out[(e["race_id"], e["boat"])] = (
            sum(6 if r["finish"] is None else r["finish"] for r in mine) / len(mine)
            if mine
            else None,
            sum(r["finish"] == 1 for r in same_boat) / len(same_boat) if same_boat else None,
            sum(r["finish"] == 1 for r in venue) / len(venue) if venue else None,
        )
    return out


def _history_triplet(rows: dict) -> dict:
    return {
        k: (v["racer_avg_finish_10"], v["racer_boat_win_rate_1y"], v["venue_boat_win_rate_1y"])
        for k, v in rows.items()
    }


def assert_triplets(got: dict, expected: dict) -> None:
    assert got.keys() == expected.keys()
    for k, exp in expected.items():
        assert exp[0] is not None  # この合成データでは D の全選手に前日までの走がある
        for g, e in zip(got[k], exp, strict=True):
            assert (g is None and e is None) or g == pytest.approx(e), k


def test_previous_day_results_change_history(tmp_path, capsys):
    """L2：D−1 の着順を変えると D の履歴の列が期待値どおりに変わり、それ以外の列は一致。"""
    w0 = base_world()
    base = first_run(tmp_path, capsys, w0, D)[D]
    w1 = base_world()
    swap_finish(w1, DM1, 1)
    swap_finish(w1, DM1, 2)
    got = first_run(tmp_path, capsys, w1, D, k_sha={DM1: "k2"})[D]

    assert_triplets(_history_triplet(base), _naive_history(w0, D))
    assert_triplets(_history_triplet(got), _naive_history(w1, D))
    changed = changed_columns(base, got)
    assert "racer_avg_finish_10" in changed and "venue_boat_win_rate_1y" in changed
    assert changed <= set(HISTORY_COLUMNS)


# ---------------------------------------------------------------- L3


def test_same_day_earlier_race_not_used(tmp_path, capsys):
    """L3：D の 1R の着順・ST を変えても D の 2R の同じ選手の履歴の列は変わらない。"""
    w0 = base_world(DM1, D, DP1)
    base = first_run(tmp_path, capsys, w0, D, DP1)

    w1 = base_world(DM1, D, DP1)
    r1 = race_of(w1, D, 1)
    target = next(r for r in w1[D]["results"] if r["race_id"] == r1 and r["finish"] != 1)
    racer = target["racer_id"]
    winner = next(r for r in w1[D]["results"] if r["race_id"] == r1 and r["finish"] == 1)
    target["finish"], winner["finish"] = 1, target["finish"]
    target["st"] = target["st"] + 0.15
    got = first_run(tmp_path, capsys, w1, D, DP1, k_sha={D: "k2"})

    # 同じ選手が D の 2R にも出ている
    r2 = race_of(w1, D, 2)
    (key2,) = [
        (e["race_id"], e["boat"])
        for e in w1[D]["entries"]
        if e["race_id"] == r2 and e["racer_id"] == racer
    ]
    for c in HISTORY_COLUMNS:
        assert got[D][key2][c] == base[D][key2][c], c
    assert got[D] == base[D]

    # 陽性対照：同じ改変で D＋1 のその選手の履歴の列は変わる
    keys_p1 = [(e["race_id"], e["boat"]) for e in w1[DP1]["entries"] if e["racer_id"] == racer]
    assert keys_p1
    for k in keys_p1:
        assert got[DP1][k]["racer_avg_finish_10"] != base[DP1][k]["racer_avg_finish_10"]
        assert got[DP1][k]["racer_avg_st_10"] != base[DP1][k]["racer_avg_st_10"]


# ---------------------------------------------------------------- L4


def test_future_days_do_not_change_features(tmp_path, capsys):
    """L4：D＋1 の K・entries・before_info を足す／D＋1 の着順を変えても D の特徴量は一致。"""
    without = first_run(tmp_path, capsys, base_world(DM2, DM1, D), D)[D]

    w = base_world(DM2, DM1, D, DP1)
    with_next = first_run(tmp_path, capsys, w, D, DP1)
    assert with_next[D] == without

    w2 = base_world(DM2, DM1, D, DP1)
    swap_finish(w2, DP1, 1)
    mutate_results_and_payouts(w2, DP1)
    changed_next = first_run(tmp_path, capsys, w2, D, DP1, k_sha={DP1: "k2"})
    assert changed_next[D] == without

    # 陽性対照：同じ組み立てで D の着順を変えると D＋1 の特徴量は変わる
    w3 = base_world(DM2, DM1, D, DP1)
    swap_finish(w3, D, 1)
    moved = first_run(tmp_path, capsys, w3, D, DP1, k_sha={D: "k2"})
    assert moved[D] == without
    assert changed_columns(with_next[DP1], moved[DP1]) & set(HISTORY_COLUMNS)


# ---------------------------------------------------------------- L5


def test_window_365_days(tmp_path, capsys):
    """L5：D−365 日の走は履歴に入り、D−366 日の走は入らない（run_features を通して）。"""
    edge_in = D - dt.timedelta(days=365)
    edge_out = D - dt.timedelta(days=366)
    days = (edge_out, edge_in, D)
    base = first_run(tmp_path, capsys, base_world(*days), D)[D]

    w_in = base_world(*days)
    swap_finish(w_in, edge_in, 1)
    got_in = first_run(tmp_path, capsys, w_in, D, k_sha={edge_in: "k2"})[D]
    assert changed_columns(base, got_in) & set(HISTORY_COLUMNS)

    w_out = base_world(*days)
    swap_finish(w_out, edge_out, 1)
    swap_finish(w_out, edge_out, 2)
    got_out = first_run(tmp_path, capsys, w_out, D, k_sha={edge_out: "k2"})[D]
    assert got_out == base
    # D−366 の日だけの世界では D の履歴は空（窓の外）
    only_out = first_run(tmp_path, capsys, base_world(edge_out, D), D)[D]
    assert all(v[c] is None for v in only_out.values() for c in HISTORY_COLUMNS)


# ---------------------------------------------------------------- L6


def test_odds_and_payouts_are_not_read(tmp_path, capsys, monkeypatch):
    """L6：odds_win・payouts に壊れたファイルを置いても読まず、出力は壊れていない場合と一致。"""
    clean = first_run(tmp_path, capsys, base_world(), D)[D]

    cfg = make_cfg(tmp_path / "broken")
    world = base_world()
    for d in sorted(world):
        place_day(cfg, d, world[d])
    for table in ("odds_win", "payouts"):
        for d in (DM1, D):
            parse._dest(cfg.data_dir, table, d).write_bytes(b"this is not parquet")

    opened: list[Path] = []

    def rec(where) -> None:
        opened.append(Path(str(where)))

    def wrap(fn):
        def inner(where, *a, **k):
            rec(where)
            return fn(where, *a, **k)

        return inner

    orig_pf = pq.ParquetFile

    class RecParquetFile(orig_pf):
        def __init__(self, source, *a, **k):
            rec(source)
            super().__init__(source, *a, **k)

    for name in ("read_table", "read_schema", "read_metadata", "read_pandas"):
        monkeypatch.setattr(pq, name, wrap(getattr(pq, name)))
    monkeypatch.setattr(pq, "ParquetFile", RecParquetFile)

    assert not (cfg.data_dir / "processed" / "features").exists()
    code, out = run(cfg, capsys)
    monkeypatch.undo()
    assert code == 0, out
    assert D.isoformat() in written_days(out)
    assert rows_of(cfg, D) == clean

    tables = {p.parent.name for p in opened}
    assert not tables & {"odds_win", "payouts"}, sorted(tables)
    # 陽性対照：記録の仕組みが働いている
    for t in ("entries", "races", "before_info", "results"):
        assert t in tables, t


# ---------------------------------------------------------------- L7


def test_feature_columns_exclude_results_and_odds(tmp_path, capsys):
    """L7：FEATURE・META に結果・オッズの列名が無く、出力の列は KEY ∪ FEATURE ∪ META だけ。"""
    forbidden = {c for cols in FORBIDDEN_INPUTS.values() for c in cols}
    assert not forbidden & set(FEATURE_COLUMNS)
    assert not forbidden & set(META_COLUMNS)
    assert {"course", "st", "finish", "status", "race_time", "odds", "payout_yen"} <= forbidden

    cfg, _ = first_run_cfg(tmp_path, capsys, base_world(), D)
    names = pq.read_schema(out_file(cfg, D)).names
    assert set(names) == set(KEY_COLUMNS) | set(FEATURE_COLUMNS) | set(META_COLUMNS)
    assert len(names) == len(set(names))


# ---------------------------------------------------------------- L8


def _weather_world(winds: dict[int, tuple[str, int, int]]) -> dict:
    w = base_world(DM1, D)
    t = w[D]
    t2 = synth_day(D, rnos=(1, 2, 3, 4))
    t.clear()
    t.update(t2)
    for r in t["races"]:
        r["wind_dir"], r["wind_speed"], r["wave"] = winds[r["rno"]]
    return w


WINDS0 = {1: ("北", 1, 1), 2: ("東", 2, 2), 3: ("南", 3, 3), 4: ("西", 4, 4)}


def _race_rows(rows: dict, race_id: str) -> dict:
    return {k: v for k, v in rows.items() if k[0] == race_id}


def _wind(rows: dict, race_id: str) -> set:
    return {
        (v["wind_dir"], v["wind_speed"], v["wave"], v["weather_src"])
        for v in _race_rows(rows, race_id).values()
    }


def test_weather_does_not_look_ahead(tmp_path, capsys):
    """L8：D の 3R の気象は 3R 以降の K を変えても変わらず、2R の K を変えると変わる。"""
    w0 = _weather_world(WINDS0)
    r1, r3 = race_of(w0, D, 1), race_of(w0, D, 3)
    base = first_run(tmp_path, capsys, w0, D)[D]
    assert _wind(base, r3) == {(WIND_CODES["東"], 2, 2, "k_prev")}
    # 1R は自分の K
    assert _wind(base, r1) == {(WIND_CODES["北"], 1, 1, "k_self")}

    later = {**WINDS0, 3: ("北西", 8, 8), 4: ("無風", 0, 0)}
    got = first_run(tmp_path, capsys, _weather_world(later), D, k_sha={D: "k2"})[D]
    assert _race_rows(got, r3) == _race_rows(base, r3)

    # 陽性対照：2R の K を変えると 3R が変わる
    earlier = {**WINDS0, 2: ("南西", 6, 5)}
    moved = first_run(tmp_path, capsys, _weather_world(earlier), D, k_sha={D: "k2"})[D]
    assert _wind(moved, r3) == {(WIND_CODES["南西"], 6, 5, "k_prev")}

    # 1R のページ「HH:MM現在」：締切（11:30）より後なら使わず k_self、締切以前なら page
    after = first_run(
        tmp_path, capsys, _weather_world(WINDS0), D, pages={D: page6(r1, "15:52現在")}
    )[D]
    assert _wind(after, r1) == {(WIND_CODES["北"], 1, 1, "k_self")}
    before_close = first_run(
        tmp_path, capsys, _weather_world(WINDS0), D, pages={D: page6(r1, "11:30現在")}
    )[D]
    assert _wind(before_close, r1) == {(WIND_CODES["南"], 7, 9, "page")}


# ---------------------------------------------------------------- L9


def test_page_only_columns_null_for_k_proxy(tmp_path, capsys):
    """L9：k_proxy のレースの展示進入・チルト・部品交換は null、page のレースは値がある。"""
    w = base_world()
    r_page, r_proxy = race_of(w, D, 1), race_of(w, D, 2)
    pages = copy.deepcopy(page6(r_page, "10:00現在"))
    pages[1]["parts_changed"] = "リング×1"
    got = first_run(tmp_path, capsys, w, D, pages={D: pages})[D]

    proxy_rows = _race_rows(got, r_proxy)
    assert len(proxy_rows) == 6
    for v in proxy_rows.values():
        assert v["before_source"] == "k_proxy"
        assert v["exhibition_course"] is None and v["tilt"] is None
        assert v["parts_changed"] is None
        assert v["exhibition_time"] is not None  # 展示タイムは K で代用する
    # 陽性対照：page のレースは値がある
    page_rows = _race_rows(got, r_page)
    assert len(page_rows) == 6
    for (_, boat), v in page_rows.items():
        assert v["before_source"] == "page"
        assert v["exhibition_course"] == boat and v["tilt"] == 0.0
        assert v["parts_changed"] == (1 if boat == 2 else 0)
