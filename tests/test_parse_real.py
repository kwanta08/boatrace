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
