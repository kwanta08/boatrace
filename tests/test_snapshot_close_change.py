"""s27 `today --snapshot` と書き方の規則の締切の変更（C7）の受入テスト。

基準は .claude/loop/s27-close-time-delay/plan.md の C7（2.3）、名前は api.md。
場面は合成の当日（04 3R、番組表の締切 11:44）。今の締切は本判定が保存した直前情報ページの表から
（`test_closesched.page`）、取得したオッズページの表も同じ形で与える。ページは偽のセッション、
時計と sleep は偽物（ネットワークに出ない）。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
import requests
import test_closesched as tc
from today_helpers import (
    D,
    FakeClock,
    FakeResponse,
    PageSession,
    now_at,
    place_tables,
    race_cfg,
    snapshot_rows,
)

from boatev import betslog, shadow, snapshot
from boatev.today import JST

try:
    from boatev import closesched
except ImportError:  # W1 の前
    closesched = None

RID = "202601150403"
PROG = dt.time(11, 44)  # 04 3R の番組表の締切
NEW = dt.time(12, 4)  # 変更後の締切
PROG_04 = {3: "11:44", 4: "12:12"}
DELAYED = {3: "12:04", 4: "12:32"}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture
def cfg(tmp_path):
    c = race_cfg(tmp_path)
    rows = [
        {"race_id": f"{D:%Y%m%d}04{r:02d}", "date": D, "jcd": "04", "rno": r, "close_time": ct}
        for r, ct in ((3, PROG), (4, dt.time(12, 12)))
    ]
    place_tables(c, D, {"races": rows, "entries": [], "results": [], "payouts": []})
    return c


def known(cfg, times, name: str = "04_02_110703.html") -> None:
    """本判定が保存した直前情報ページ（同じ場の前のレース、表つき）。"""
    tc.save_before(cfg.data_dir, D, name, tc.page(rno=2, times=times))


def snap(cfg, label: str = "T-10", *, now, odds_times=None, clock=None):
    """odds_times があればオッズページの表をその時刻にする（None は合成フィクスチャのまま）。"""
    clock = clock or FakeClock()

    def handler(url, kind, n):
        if odds_times is None:
            return None
        return FakeResponse(url, content=tc.page("odds", times=odds_times))

    session = PageSession(clock, handler=handler)
    code = snapshot.run_snapshot(
        cfg, "04", 3, label, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, session


def rows_of(cfg, label: str = "T-10") -> list[dict]:
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    return sorted(
        (r for r in rows if r["race_id"] == RID and r["label"] == label), key=lambda r: r["boat"]
    )


def put_ok(cfg, close: dt.time, fetched: dt.datetime, label: str = "T-10") -> None:
    rows = snapshot_rows(date=D, jcd="04", rno=3, close=close, label=label, fetched_at=fetched)
    assert shadow.record_snapshot(cfg.data_dir, D, rows)


def missing(close: dt.time, reason: str = shadow.REASON_NO_SLOT, label: str = "T-10"):
    return shadow.missing_rows(
        race_id=RID,
        date=D,
        jcd="04",
        rno=3,
        close_time=close,
        label=label,
        reason=reason,
        source=shadow.SOURCE_AUTORUN,
        recorded_at=now_at(D, 11, 0),
    )


def test_reason_constant() -> None:
    assert shadow.REASON_CLOSE_CHANGED == "close_changed"


# ---------------------------------------------------------------- 今の締切で取る


def test_t10_of_new_close_is_taken(cfg) -> None:
    """番組表の締切（11:44）を過ぎた 11:54 でも、今の締切 12:04 の T-10 として取る。"""
    known(cfg, DELAYED)
    code, s = snap(cfg, now=now_at(D, 11, 54), odds_times=DELAYED)
    assert code == 0
    assert len(s.calls) == 1
    rows = rows_of(cfg)
    assert [r["boat"] for r in rows] == [1, 2, 3, 4, 5, 6]
    for r in rows:
        assert (r["status"], r["reason"]) == (shadow.STATUS_OK, None)
        assert r["close_time"] == NEW
        assert r["target_at"] == dt.datetime.combine(D, NEW, tzinfo=JST) - dt.timedelta(minutes=10)


def test_after_new_close_is_after_close(cfg) -> None:
    known(cfg, DELAYED)
    code, s = snap(cfg, "T-2", now=now_at(D, 12, 4), odds_times=DELAYED)
    assert code == 0 and s.calls == []
    rows = rows_of(cfg, "T-2")
    assert {(r["status"], r["reason"], r["close_time"]) for r in rows} == {
        (shadow.STATUS_MISSING, shadow.REASON_AFTER_CLOSE, NEW)
    }


@pytest.mark.parametrize(
    ("saved", "now", "odds_times", "close"),
    [
        # 保存ページでは 12:04、取ったオッズページでは 12:10 にさらに遅れた
        (DELAYED, now_at(D, 11, 54), {3: "12:10"}, NEW),
        # 保存ページでは 12:04、オッズページの表は番組表のまま
        (DELAYED, now_at(D, 11, 54), PROG_04, NEW),
        # 保存ページは無い（番組表の締切）、オッズページでは 11:54 に遅れていた
        (None, now_at(D, 11, 34), {3: "11:54"}, PROG),
    ],
)
def test_close_changed_on_fetched_page_is_missing(cfg, saved, now, odds_times, close) -> None:
    if saved is not None:
        known(cfg, saved)
    code, s = snap(cfg, now=now, odds_times=odds_times)
    assert code == 0
    assert len(s.calls) == 1
    rows = rows_of(cfg)
    assert [r["boat"] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert {(r["status"], r["reason"], r["close_time"]) for r in rows} == {
        (shadow.STATUS_MISSING, shadow.REASON_CLOSE_CHANGED, close)
    }
    pages = list(shadow.pages_dir(cfg.data_dir, D).iterdir())  # ページは保存する
    assert len(pages) == 1 and pages[0].read_bytes() == tc.page("odds", times=odds_times)


# ---------------------------------------------------------------- 締切が変わる前に取った行


def test_ok_taken_before_change_is_retaken_and_replaced(cfg) -> None:
    put_ok(cfg, PROG, now_at(D, 11, 34))  # 番組表の締切で取った T-10
    known(cfg, DELAYED)
    code, s = snap(cfg, now=now_at(D, 11, 54), odds_times=DELAYED)
    assert code == 0
    assert len(s.calls) == 1  # 「既に取得済み」にしない
    rows = rows_of(cfg)
    assert len(rows) == 6
    assert {(r["status"], r["close_time"]) for r in rows} == {(shadow.STATUS_OK, NEW)}
    assert all(r["fetched_at"] >= now_at(D, 11, 54) for r in rows)


def test_ok_with_same_close_is_not_retaken(cfg) -> None:
    known(cfg, DELAYED)
    put_ok(cfg, NEW, now_at(D, 11, 54))
    before = rows_of(cfg)
    code, s = snap(cfg, now=now_at(D, 11, 55), odds_times=DELAYED)
    assert code == 0 and s.calls == []
    assert rows_of(cfg) == before


# ---------------------------------------------------------------- record_snapshot の規則


def _ok(close: dt.time):
    return snapshot_rows(
        date=D, jcd="04", rno=3, close=close, label="T-10", fetched_at=now_at(D, 11, 34)
    )


@pytest.mark.parametrize(
    ("old", "new", "wrote"),
    [
        # close_time が違う → 新しい行で置き換える
        (lambda: _ok(PROG), lambda: _ok(NEW), True),
        (lambda: _ok(PROG), lambda: missing(NEW, shadow.REASON_CLOSE_CHANGED), True),
        (lambda: missing(PROG), lambda: missing(NEW), True),
        (lambda: missing(PROG), lambda: _ok(NEW), True),
        # close_time が同じ → s26 の規則のまま
        (lambda: _ok(NEW), lambda: _ok(NEW), False),
        (lambda: _ok(NEW), lambda: missing(NEW), False),
        (lambda: missing(NEW), lambda: missing(NEW, shadow.REASON_TIMEOUT), False),
        (lambda: missing(NEW), lambda: _ok(NEW), True),
    ],
)
def test_record_snapshot_replaces_rows_of_other_close(tmp_path: Path, old, new, wrote) -> None:
    data = tmp_path / "data"
    old_rows, new_rows = old(), new()
    other = snapshot_rows(
        date=D, jcd="04", rno=4, close=dt.time(12, 12), label="T-10", fetched_at=now_at(D, 12, 2)
    )
    assert shadow.record_snapshot(data, D, other)
    assert shadow.record_snapshot(data, D, old_rows)
    assert shadow.record_snapshot(data, D, new_rows) is wrote
    got = shadow.read_day(data, shadow.TABLE_SNAPSHOTS, D)
    mine = sorted((r for r in got if r["race_id"] == RID), key=lambda r: r["boat"])
    expect = new_rows if wrote else old_rows
    assert [(r["status"], r["reason"], r["close_time"]) for r in mine] == [
        (r["status"], r["reason"], r["close_time"]) for r in expect
    ]
    assert sum(r["race_id"] != RID for r in got) == 6  # 他のレースの行はそのまま


# ---------------------------------------------------------- 変更なし・例外の世界は今までと同じ


def _world(cfg, world: str, mp) -> None:
    if world == "same":
        known(cfg, PROG_04)
    elif world == "earlier":
        known(cfg, {3: "11:30", 4: "11:40"})
    elif world == "raises":
        if closesched is not None:

            def boom(*a, **k):
                raise RuntimeError("注入した失敗")

            mp.setattr(closesched, "venue_schedule", boom)
            mp.setattr(closesched, "parse_close_schedule", boom)
        known(cfg, DELAYED)
    else:
        assert world == "fixture"


SCENES = {
    "t10-ok": ("T-10", now_at(D, 11, 34), False),
    "t2-after-close": ("T-2", now_at(D, 11, 44), False),
    "t10-already-taken": ("T-10", now_at(D, 11, 35), True),
}


def _outcome(tmp_path: Path, capsys, monkeypatch, world: str, scene: str):
    root = tmp_path / world
    c = race_cfg(root)
    place_tables(
        c,
        D,
        {
            "races": [
                {"race_id": RID, "date": D, "jcd": "04", "rno": 3, "close_time": PROG},
            ],
            "entries": [],
            "results": [],
            "payouts": [],
        },
    )
    label, now, taken = SCENES[scene]
    if taken:
        put_ok(c, PROG, now_at(D, 11, 34))
    with monkeypatch.context() as mp:
        _world(c, world, mp)
        capsys.readouterr()
        code, s = snap(c, label, now=now)  # オッズページは合成フィクスチャのまま
        out = capsys.readouterr().out
    for p in (str(root), root.as_posix()):
        out = out.replace(p, "<ROOT>")
    rows = shadow.read_day(c.data_dir, shadow.TABLE_SNAPSHOTS, D)
    assert betslog.read_day(c.data_dir, betslog.TABLE_BETS_LOG, D) == []
    return code, out, rows, s.calls


@pytest.mark.parametrize("scene", list(SCENES))
def test_unchanged_worlds_same_as_before(tmp_path, capsys, monkeypatch, scene: str) -> None:
    ref = _outcome(tmp_path, capsys, monkeypatch, "fixture", scene)
    for world in ("same", "earlier", "raises"):
        assert _outcome(tmp_path, capsys, monkeypatch, world, scene) == ref, world
