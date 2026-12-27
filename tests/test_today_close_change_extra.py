"""s27 W2 の評価 R1 で足したテスト（承認済みの受入テストの外）。

- 保存ページでは締切が変更されていたが、取得した直前情報では番組表の締切に戻っていた場面
  （`today._check_reverted_close`）
- 締切が変更されたレースで、オッズの取得が変更後の締切以後なら記録しない
- close_time の無い欠測（no_race など）は、取れていた ok の行を置き換えない（s26 の規則のまま）

場面は test_today_close_change.py と同じ合成の当日（04 3R、番組表の締切 11:44）。
ネットワークには出ない（偽のセッション・偽の時計）。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
import requests
import test_closesched as tc
import test_today_close_change as tcc
from today_helpers import (
    D,
    FakeClock,
    PageSession,
    build_race_base,
    copy_race_base,
    now_at,
    place_tables,
    race_cfg,
    snapshot_rows,
)

from boatev import shadow, snapshot, today

PROG = tcc.PROG  # 11:44
NEW = tcc.NEW  # 12:04


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("close-change-extra-base")
    build_race_base(root)
    return root


@pytest.fixture
def rw(tmp_path, base):
    return copy_race_base(base, tmp_path)


def _close_at(t: dt.time) -> dt.datetime:
    return dt.datetime.combine(D, t, tzinfo=today.JST)


# ---------------------------------------------------- 取得したページで番組表の締切に戻った


def test_reverted_close_after_programmed_exits_1(rw, capsys) -> None:
    """保存ページでは 12:04、取得したページでは番組表の 11:44 に戻っていて、取得は 11:44 の後：
    番組表の締切を過ぎた取得なので終了 1。オッズは取らず何も記録しない。"""
    tcc.known(rw, tcc.DELAYED)
    code, out, s = tcc.run(rw, capsys, now=now_at(D, 11, 50), before=tc.page(times=tcc.PROG_04))
    assert code == today.EXIT_ERRORS, out
    assert s.urls == [tcc.url(rw, "beforeinfo")]
    assert "締切 11:44 を過ぎている" in out
    tcc.assert_nothing_recorded(rw)


def test_reverted_close_before_programmed_records_with_programmed(rw, capsys) -> None:
    """同じ食い違いで、取得が番組表の締切より前なら番組表の締切で判定・記録する。"""
    tcc.known(rw, tcc.DELAYED)
    code, out, s = tcc.run(rw, capsys, now=now_at(D, 11, 36), before=tc.page(times=tcc.PROG_04))
    assert code == 0, out
    assert s.urls == [tcc.url(rw, "beforeinfo"), tcc.url(rw, "odds")]
    (row,) = tcc.records(rw)["bets_log"]
    assert row["close_time"] == PROG
    assert row["decided_at"] < _close_at(PROG)
    assert "（締切 11:44）" in out


# ---------------------------------------------------- オッズの取得が変更後の締切の後


def test_odds_fetched_after_new_close_not_recorded(rw, capsys) -> None:
    """直前情報は 12:04 の前（12:03:58.5）に取れたが、オッズの取得が 12:04 の後：
    終了 1、記録なし。"""
    tcc.known(rw, tcc.DELAYED)
    now = now_at(D, 12, 3) + dt.timedelta(seconds=55)
    code, out, s = tcc.run(rw, capsys, now=now, before=tc.page(times=tcc.DELAYED))
    assert code == today.EXIT_ERRORS, out
    assert s.urls == [tcc.url(rw, "beforeinfo"), tcc.url(rw, "odds")]
    assert "締切 12:04 の後" in out
    tcc.assert_nothing_recorded(rw)


def test_odds_fetched_before_new_close_recorded(rw, capsys) -> None:
    """オッズの取得が 12:04 の前なら記録し、odds_t5 の取得時刻と decided_at は締切より前。"""
    tcc.known(rw, tcc.DELAYED)
    now = now_at(D, 12, 3) + dt.timedelta(seconds=50)
    code, out, s = tcc.run(rw, capsys, now=now, before=tc.page(times=tcc.DELAYED))
    assert code == 0, out
    rec = tcc.records(rw)
    (row,) = rec["bets_log"]
    assert row["close_time"] == NEW
    assert row["decided_at"] < _close_at(NEW)
    assert rec["odds_t5"] and all(r["fetched_at"] < _close_at(NEW) for r in rec["odds_t5"])


# ---------------------------------------------------- close_time の無い欠測


def test_missing_without_close_does_not_replace_ok(tmp_path: Path) -> None:
    data = tmp_path / "data"
    ok = snapshot_rows(
        date=D, jcd="04", rno=3, close=PROG, label="T-10", fetched_at=now_at(D, 11, 34)
    )
    assert shadow.record_snapshot(data, D, ok)
    for reason in (shadow.REASON_NO_RACE, shadow.REASON_NO_CLOSE_TIME):
        miss = shadow.missing_rows(
            race_id=tcc.RID,
            date=D,
            jcd="04",
            rno=3,
            close_time=None,
            label="T-10",
            reason=reason,
            source=shadow.SOURCE_SNAPSHOT,
            recorded_at=now_at(D, 11, 40),
        )
        assert shadow.record_snapshot(data, D, miss) is False
    got = shadow.read_day(data, shadow.TABLE_SNAPSHOTS, D)
    assert {(r["status"], r["close_time"]) for r in got} == {(shadow.STATUS_OK, PROG)}
    assert len(got) == 6


def test_snapshot_child_no_race_after_ok_keeps_ok(tmp_path, capsys) -> None:
    """ok の T-10 を書いた後に races からそのレースが見えなくなっても、ok の行は残る。"""
    cfg = race_cfg(tmp_path)
    rows = [
        {
            "race_id": f"{D:%Y%m%d}0404",
            "date": D,
            "jcd": "04",
            "rno": 4,
            "close_time": dt.time(12, 12),
        }
    ]
    place_tables(cfg, D, {"races": rows, "entries": [], "results": [], "payouts": []})
    ok = snapshot_rows(
        date=D, jcd="04", rno=3, close=PROG, label="T-10", fetched_at=now_at(D, 11, 34)
    )
    assert shadow.record_snapshot(cfg.data_dir, D, ok)
    clock = FakeClock()
    session = PageSession(clock)
    capsys.readouterr()
    code = snapshot.run_snapshot(
        cfg,
        "04",
        3,
        "T-10",
        now=now_at(D, 11, 35),
        session=session,
        clock=clock.monotonic,
        sleep=clock.sleep,
    )
    out = capsys.readouterr().out
    assert code == 0, out
    assert session.calls == []
    assert "既に行があるので書かない" in out
    got = [r for r in shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)]
    assert {(r["status"], r["close_time"]) for r in got} == {(shadow.STATUS_OK, PROG)}
