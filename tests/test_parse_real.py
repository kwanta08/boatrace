"""実ファイル（tests/fixtures/real/lzh/、git 管理外）での照合。無ければ skip する。

LZH だけを tmp の data_dir に置いて run_parse を通す（7z での解凍の通しを兼ねる）。
"""

import dataclasses
import datetime as dt
import shutil
from pathlib import Path

import pytest

from boatev.config import load_config
from boatev.lzh import extracted_txt, lzh_path
from boatev.parse import read_processed, run_parse
from boatev.parse_k import parse_k
from boatev.textnorm import decode_official

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "real" / "lzh"

D_1209 = dt.date(2023, 12, 9)
D_1202 = dt.date(2026, 12, 2)
D_1206 = dt.date(2026, 12, 6)
D_1208 = dt.date(2026, 12, 8)
DAYS = (D_1209, D_1202, D_1206, D_1208)


def _need(*names: str) -> None:
    missing = [n for n in names if not (REAL / n).is_file()]
    if missing:
        pytest.skip(f"実ファイルが無い（{REAL}）: {', '.join(missing)}")


def _cfg(tmp_path: Path, sevenzip: Path):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(cfg, role="exec", data_dir=tmp_path / "data", sevenzip=sevenzip)


def _place(cfg, kind: str, date: dt.date) -> None:
    dest = lzh_path(cfg.data_dir, kind, date)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(REAL / dest.name, dest)


def _rows(cfg, table: str, date: dt.date) -> list[dict]:
    prefix = f"{date:%Y%m%d}"
    return [
        r for r in read_processed(cfg.data_dir, table).to_pylist() if r["race_id"][:8] == prefix
    ]


@pytest.fixture(scope="module")
def parsed(tmp_path_factory, sevenzip_exe):
    """実 LZH 8 本だけを置いて run_parse（解凍から）を 1 回通した data_dir を持つ cfg。"""
    _need(*(f"{k}{d:%y%m%d}.lzh" for d in DAYS for k in "bk"))
    cfg = _cfg(tmp_path_factory.mktemp("real"), sevenzip_exe)
    for d in DAYS:
        for kind in "BK":
            _place(cfg, kind, d)
    assert run_parse(cfg, None, None) == 0
    return cfg


def test_parse_from_lzh_only(parsed):
    for d in DAYS:
        for kind in "BK":
            assert extracted_txt(parsed.data_dir, kind, d) is not None
    for table in ("races", "entries", "results", "payouts"):
        assert read_processed(parsed.data_dir, table).num_rows > 0
    ids = [r["race_id"] for r in read_processed(parsed.data_dir, "races").to_pylist()]
    assert len(ids) == len(set(ids))
    assert all(len(i) == 12 and i.isdigit() for i in ids)


def test_real_1208_counts(parsed):
    assert len(_rows(parsed, "races", D_1208)) == 132
    assert len(_rows(parsed, "entries", D_1208)) == 792
    assert len(_rows(parsed, "results", D_1208)) == 792


def test_real_spot_values(parsed):
    rid = "202612082201"  # 福岡 1R
    race = next(r for r in _rows(parsed, "races", D_1208) if r["race_id"] == rid)
    assert (race["jcd"], race["rno"]) == ("22", 1)
    assert race["venue"] == "福岡"
    assert race["close_time"] == dt.time(10, 47)
    assert race["distance"] == 1800
    assert (race["weather"], race["wind_dir"], race["wind_speed"], race["wave"]) == (
        "曇り",
        "北西",
        3,
        3,
    )
    assert race["canceled"] is False
    e1 = next(r for r in _rows(parsed, "entries", D_1208) if r["race_id"] == rid and r["boat"] == 1)
    assert (e1["motor_no"], e1["motor_2r"]) == (37, 31.98)
    assert (e1["boat_no"], e1["boat_2r"]) == (147, 22.76)
    first = next(
        r for r in _rows(parsed, "results", D_1208) if r["race_id"] == rid and r["finish"] == 1
    )
    assert first["boat"] == 1
    assert first["st"] == 0.20
    assert first["race_time"] == 109.6
    pays = [p for p in _rows(parsed, "payouts", D_1208) if p["race_id"] == rid]
    win = next(p for p in pays if p["bet_type"] == "win")
    assert (win["combo"], win["payout_yen"]) == ("1", 100)
    tri = next(p for p in pays if p["bet_type"] == "trifecta" and p["combo"] == "1-4-3")
    assert (tri["payout_yen"], tri["popularity"]) == (940, 3)
    assert sum(p["bet_type"] == "wide" for p in pays) == 3


@pytest.mark.parametrize("date", [D_1208, D_1209, D_1202, D_1206], ids=lambda d: d.isoformat())
def test_real_k_payouts_match_summary(parsed, date):
    txt = extracted_txt(parsed.data_dir, "K", date)
    res = parse_k(decode_official(txt.read_bytes()), date)
    assert res.summary_payouts
    detail = {(p["race_id"], p["bet_type"], p["combo"]): p["payout_yen"] for p in res.payouts}
    for s in res.summary_payouts:
        key = (s["race_id"], s["bet_type"], s["combo"])
        assert detail.get(key) == s["payout_yen"], key


def test_real_1209_special_cases(parsed):
    results = _rows(parsed, "results", D_1209)
    pays = _rows(parsed, "payouts", D_1209)
    third = [r for r in results if r["race_id"] == "202312091705" and r["finish"] == 3]
    assert len(third) == 2  # 同着
    for bet in ("trifecta", "trio"):
        assert sum(p["bet_type"] == bet and p["race_id"] == "202312091705" for p in pays) == 2
    assert sum(r["race_id"] == "202312090403" and r["status_code"] == "F" for r in results) == 2
    assert any(r["status_code"] == "K0" for r in results)
    assert len(_rows(parsed, "entries", D_1209)) == 1008


def test_real_1206_canceled_race(parsed):
    races = _rows(parsed, "races", D_1206)
    race = next(r for r in races if r["race_id"] == "202612062212")
    assert race["canceled"] is True
    assert not [r for r in _rows(parsed, "results", D_1206) if r["race_id"] == race["race_id"]]


def test_real_1202_whole_venue_canceled(parsed):
    races = _rows(parsed, "races", D_1202)
    assert len(races) == 144
    v11 = [r for r in races if r["jcd"] == "11"]
    assert len(v11) == 12
    assert all(r["canceled"] is True for r in v11)
    results = _rows(parsed, "results", D_1202)
    assert not [r for r in results if r["race_id"][8:10] == "11"]


def test_real_b_only_day(tmp_path, sevenzip_exe):
    _need("b231209.lzh")
    cfg = _cfg(tmp_path, sevenzip_exe)
    _place(cfg, "B", D_1209)
    assert run_parse(cfg, None, None) == 0
    assert len(_rows(cfg, "entries", D_1209)) == 1008
    assert len(_rows(cfg, "races", D_1209)) == 168
    assert _rows(cfg, "results", D_1209) == []


# ---- s12：不成立・特払い・着 L/K/00・レース不成立・データ未登録の場（実 LZH 14 日分）----------

S12_DAYS = tuple(
    dt.date.fromisoformat(d)
    for d in (
        "2020-01-05",
        "2020-01-06",
        "2020-03-03",
        "2020-02-29",
        "2024-07-10",
        "2020-01-21",
        "2020-01-22",
        "2020-04-10",
        "2020-12-05",
        "2020-02-22",
        "2021-02-23",
        "2023-11-18",
        "2020-08-03",
        "2026-05-16",
    )
)


@pytest.fixture(scope="module")
def parsed_s12(tmp_path_factory, sevenzip_exe):
    """s12 の実 LZH 14 日分（B・K）だけを置いて run_parse（解凍から）を 1 回通した cfg。"""
    _need(*(f"{k}{d:%y%m%d}.lzh" for d in S12_DAYS for k in "bk"))
    cfg = _cfg(tmp_path_factory.mktemp("real_s12"), sevenzip_exe)
    for d in S12_DAYS:
        for kind in "BK":
            _place(cfg, kind, d)
    assert run_parse(cfg, None, None) == 0
    return cfg


def _race(cfg, table: str, date: dt.date, race_id: str) -> list[dict]:
    return [r for r in _rows(cfg, table, date) if r["race_id"] == race_id]


def _pay_set(cfg, date: dt.date, race_id: str) -> set[tuple]:
    return {
        (p["bet_type"], p["combo"], p["payout_yen"], p["popularity"])
        for p in _race(cfg, "payouts", date, race_id)
    }


def test_real_s12_fuseiritsu_summary_and_detail(parsed_s12):
    d, rid = dt.date(2020, 1, 5), "202001051311"  # 尼崎 11R：2 艇完走・4 艇フライング
    assert _pay_set(parsed_s12, d, rid) == {("win", "6", 180, None), ("exacta", "6-5", 170, 2)}
    results = _race(parsed_s12, "results", d, rid)
    assert len(results) == 6
    assert sum(r["status"] == "F" for r in results) == 4
    race = _race(parsed_s12, "races", d, rid)[0]
    assert race["canceled"] is False


def test_real_s12_tokubarai_win(parsed_s12):
    d, rid = dt.date(2020, 1, 6), "202001061601"  # 児島 1R
    pays = _race(parsed_s12, "payouts", d, rid)
    win = [p for p in pays if p["bet_type"] == "win"]
    assert [(p["combo"], p["payout_yen"], p["popularity"]) for p in win] == [("4", 70, None)]
    assert {p["bet_type"] for p in pays} >= {"place", "exacta", "quinella", "trifecta"}


def test_real_s12_tokubarai_quinella(parsed_s12):
    d, rid = dt.date(2020, 3, 3), "202003031309"  # 尼崎 9R（要約表は 2連複の帯に特払い）
    quin = [p for p in _race(parsed_s12, "payouts", d, rid) if p["bet_type"] == "quinella"]
    assert [(p["combo"], p["payout_yen"], p["popularity"]) for p in quin] == [("4-5", 70, None)]


def test_real_s12_tokubarai_place(parsed_s12):
    d, rid = dt.date(2020, 2, 29), "202002291704"  # 宮島 4R
    place = {
        (p["combo"], p["payout_yen"])
        for p in _race(parsed_s12, "payouts", d, rid)
        if p["bet_type"] == "place"
    }
    assert place == {("6", 70), ("3", 70)}


def test_real_s12_tokubarai_exacta_and_quinella(parsed_s12):
    d, rid = dt.date(2024, 7, 10), "202407101501"  # 丸亀 1R（1 着 6 号艇）
    pays = _pay_set(parsed_s12, d, rid)
    assert ("exacta", "6-5", 70, None) in pays
    assert ("quinella", "5-6", 70, None) in pays
    place = [p for p in _race(parsed_s12, "payouts", d, rid) if p["bet_type"] == "place"]
    assert [(p["combo"], p["payout_yen"]) for p in place] == [("5", 350)]


def _result(cfg, date: dt.date, race_id: str, boat: int) -> dict:
    return next(r for r in _race(cfg, "results", date, race_id) if r["boat"] == boat)


def test_real_s12_late_start_without_course(parsed_s12):
    d, rid = dt.date(2020, 1, 21), "202001212105"  # 芦屋 5R：1 号艇 L1
    r = _result(parsed_s12, d, rid, 1)
    assert (r["status"], r["status_code"], r["finish"]) == ("L", "L1", None)
    assert r["course"] is None and r["st"] is None
    assert r["exhibition_time"] == 6.74


def test_real_s12_late_start_and_start_accident(parsed_s12):
    d, rid = dt.date(2020, 1, 22), "202001222010"  # 若松 10R
    for boat in (2, 5):
        r = _result(parsed_s12, d, rid, boat)
        assert (r["status"], r["status_code"]) == ("L", "L0")
        assert r["course"] is None and r["st"] is None and r["exhibition_time"] is not None
    r6 = _result(parsed_s12, d, rid, 6)
    assert (r6["status"], r6["status_code"], r6["course"]) == ("S", "S0", 2)


def test_real_s12_absent_with_exhibition_time(parsed_s12):
    d, rid = dt.date(2020, 4, 10), "202004101209"  # 住之江 9R：5 号艇 K0
    r = _result(parsed_s12, d, rid, 5)
    assert (r["status"], r["status_code"]) == ("K", "K0")
    assert r["exhibition_time"] == 6.94
    assert r["course"] is None and r["st"] is None


def test_real_s12_absent_exhibition_time_variants(parsed_s12):
    d, rid = dt.date(2020, 12, 5), "202012051109"  # びわこ 9R
    r5 = _result(parsed_s12, d, rid, 5)  # 展示タイムも「K .」
    assert (r5["status"], r5["status_code"]) == ("K", "K0")
    assert r5["exhibition_time"] is None
    r6 = _result(parsed_s12, d, rid, 6)
    assert (r6["status"], r6["status_code"]) == ("K", "K1")
    assert r6["exhibition_time"] == 6.76
    assert r6["course"] is None and r6["st"] is None


def test_real_s12_race_not_established_with_no_rank(parsed_s12):
    d, rid = dt.date(2020, 2, 22), "202002220403"  # 平和島 3R
    race = _race(parsed_s12, "races", d, rid)[0]
    assert race["canceled"] is True
    assert race["weather"] is not None and race["distance"] is not None
    results = _race(parsed_s12, "results", d, rid)
    assert len(results) == 6
    assert sum(r["status"] == "F" for r in results) == 5
    r6 = _result(parsed_s12, d, rid, 6)
    assert r6["status_code"] == "00"
    assert r6["finish"] is None and r6["status"] is None
    assert r6["st"] == 0.12 and r6["course"] is not None and r6["race_time"] is None
    assert _race(parsed_s12, "payouts", d, rid) == []


def test_real_s12_race_not_established_all_flying(parsed_s12):
    d, rid = dt.date(2021, 2, 23), "202102230401"  # 平和島 1R
    assert _race(parsed_s12, "races", d, rid)[0]["canceled"] is True
    results = _race(parsed_s12, "results", d, rid)
    assert len(results) == 6 and all(r["status"] == "F" for r in results)
    assert _race(parsed_s12, "payouts", d, rid) == []


def test_real_s12_win_dead_heat_on_one_line(parsed_s12):
    d, rid = dt.date(2023, 11, 18), "202311180704"  # 蒲郡 4R
    win = {
        (p["combo"], p["payout_yen"])
        for p in _race(parsed_s12, "payouts", d, rid)
        if p["bet_type"] == "win"
    }
    assert win == {("1", 110), ("2", 100)}


def test_real_s12_unpublished_venue_in_b_and_k(parsed_s12):
    d = dt.date(2020, 8, 3)  # 宮島（17）は B・K とも未登録
    for table in ("races", "entries", "results", "payouts"):
        rows = _rows(parsed_s12, table, d)
        assert rows, table
        assert not [r for r in rows if r["race_id"][8:10] == "17"], table
    assert len({r["jcd"] for r in _rows(parsed_s12, "races", d)}) >= 2


def test_real_s12_unpublished_venue_in_k_only(parsed_s12):
    d = dt.date(2026, 5, 16)  # 尼崎（13）は K だけ未登録（B はある）
    races = [r for r in _rows(parsed_s12, "races", d) if r["jcd"] == "13"]
    assert len(races) == 12
    assert all(r["weather"] is None and r["canceled"] is None for r in races)
    assert all(r["close_time"] is not None and r["event_name"] for r in races)
    entries = [r for r in _rows(parsed_s12, "entries", d) if r["race_id"][8:10] == "13"]
    assert len(entries) == 72
    for table in ("results", "payouts"):
        assert not [r for r in _rows(parsed_s12, table, d) if r["race_id"][8:10] == "13"]
    # 他の場は通常どおり
    assert [r for r in _rows(parsed_s12, "results", d) if r["race_id"][8:10] == "10"]
