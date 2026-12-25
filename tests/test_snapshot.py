"""s26 スナップショットの子 `today --snapshot`（`boatev.snapshot.run_snapshot`）の受入テスト。

基準は plan.md の C4・C5・C9（2.4 の手順）。ページは偽のセッション、時計と sleep は偽物
（`today_helpers.PageSession`・`FakeClock`）。HTTP の本物の要求は出さない（出したら落とす）。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
from pathlib import Path

import pytest
import requests
from today_helpers import (
    FIX_WIN_ODDS,
    D,
    FakeClock,
    FakeResponse,
    PageSession,
    now_at,
    odds_page,
    place_tables,
    race_cfg,
)

from boatev import betslog, fetch
from boatev.today import JST

try:
    from boatev import shadow, snapshot
except ImportError:  # W1・W2 の前（受入テストは赤）
    shadow = snapshot = None


INTERVAL = 3.0  # config.example.yaml の page_interval_sec（下限）
RID = "202601150403"
CLOSE = dt.time(11, 44)
CLOSE_AT = dt.datetime.combine(D, CLOSE, tzinfo=JST)
T10_NOW = now_at(D, 11, 34)  # T-10 の窓の始まり
T2_NOW = now_at(D, 11, 42)  # T-2 の窓の始まり
FIX = {b: float(v) for b, v in FIX_WIN_ODDS.items()}


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    if shadow is None or snapshot is None:
        pytest.fail("boatev.shadow・boatev.snapshot が無い（W1・W2 の前）")

    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


def place_races(cfg, races: list[tuple[str, int, dt.time | None]]) -> None:
    rows = [
        {
            "race_id": betslog.race_id_of(D, jcd, rno),
            "date": D,
            "jcd": jcd,
            "rno": rno,
            "close_time": ct,
        }
        for jcd, rno, ct in races
    ]
    place_tables(cfg, D, {"races": rows, "entries": [], "results": [], "payouts": []})


@pytest.fixture
def cfg(tmp_path):
    c = race_cfg(tmp_path)
    place_races(c, [("04", 3, CLOSE), ("04", 4, dt.time(12, 12)), ("20", 5, None)])
    return c


def put_t5(cfg, at: dt.datetime, rid: str = RID) -> None:
    rows = [
        {"race_id": rid, "boat": b, "snapshot": "T-5", "odds": v, "fetched_at": at}
        for b, v in FIX.items()
    ]
    betslog.write_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D, rows)


@pytest.fixture
def lock_spy(monkeypatch):
    """page ロックの取得・解放の時刻（偽の時計）を残す。"""
    events: list[tuple[str, str, float]] = []
    orig = fetch.fetch_lock

    def install(clock: FakeClock):
        @contextlib.contextmanager
        def spy(data_dir, channel):
            with orig(data_dir, channel) as path:
                events.append(("acquire", channel, clock.now))
                try:
                    yield path
                finally:
                    events.append(("release", channel, clock.now))

        monkeypatch.setattr(fetch, "fetch_lock", spy)
        return events

    return install


def snap(cfg, label="T-10", *, jcd="04", rno=3, now=T10_NOW, clock=None, session=None, **kw):
    clock = clock or FakeClock()
    session = session or PageSession(clock, **kw)
    code = snapshot.run_snapshot(
        cfg, jcd, rno, label, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, session


def rows_of(cfg, label: str, rid: str = RID) -> list[dict]:
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    return sorted(
        (r for r in rows if r["race_id"] == rid and r["label"] == label), key=lambda r: r["boat"]
    )


def assert_missing(cfg, label: str, reason: str, rid: str = RID) -> None:
    rows = rows_of(cfg, label, rid)
    assert [r["boat"] for r in rows] == [1, 2, 3, 4, 5, 6]
    for r in rows:
        assert (r["status"], r["reason"]) == (shadow.STATUS_MISSING, reason)
        assert r["source"] == shadow.SOURCE_SNAPSHOT
        assert r["odds"] is None


def assert_released_after_interval(events, session) -> None:
    acquire = [t for ev, ch, t in events if ev == "acquire" and ch == "page"]
    release = [t for ev, ch, t in events if ev == "release" and ch == "page"]
    assert len(acquire) == len(release) == 1
    assert session.starts[0] - acquire[0] >= INTERVAL  # ロック直後に間隔
    last_response = session.starts[-1] + session.duration
    assert release[0] - last_response >= INTERVAL  # 最後の応答から間隔を待って放す


# ---------------------------------------------------------------- ok の経路


@pytest.mark.parametrize("label", ["T-10", "T-2"])
def test_snapshot_ok_records_six_boats(cfg, lock_spy, label):
    clock = FakeClock()
    events = lock_spy(clock)
    now = T10_NOW if label == "T-10" else T2_NOW
    if label == "T-2":
        put_t5(cfg, now_at(D, 11, 37))
    code, s = snap(cfg, label, now=now, clock=clock, odds={2: 0.0, 4: None})
    assert code == 0
    assert len(s.calls) == 1
    assert s.urls[0].split("?")[0].endswith("/oddstf")
    assert "jcd=04" in s.urls[0] and "rno=3" in s.urls[0] and "hd=20260115" in s.urls[0]
    assert_released_after_interval(events, s)
    rows = rows_of(cfg, label)
    assert [r["boat"] for r in rows] == [1, 2, 3, 4, 5, 6]
    lead = {"T-10": 10, "T-2": 2}[label]
    fetched = rows[0]["fetched_at"]
    assert now <= fetched <= now + dt.timedelta(seconds=5)
    assert fetched < CLOSE_AT
    tag = label.replace("-", "")
    page = shadow.pages_dir(cfg.data_dir, D) / f"04_03_{tag}_{fetched.astimezone(JST):%H%M%S}.html"
    assert page.is_file()
    assert page.read_bytes() == s.bodies[0]
    for r in rows:
        assert (r["race_id"], r["date"], r["jcd"], r["rno"]) == (RID, D, "04", 3)
        assert r["close_time"] == CLOSE
        assert r["label"] == label
        assert r["target_at"] == CLOSE_AT - dt.timedelta(minutes=lead)
        assert r["fetched_at"] == fetched
        assert (r["status"], r["reason"]) == (shadow.STATUS_OK, None)
        assert r["source"] == shadow.SOURCE_SNAPSHOT
        assert Path(r["page_file"]).name == page.name
        assert r["recorded_at"] is not None
    state = {r["boat"]: (r["odds_state"], r["odds"]) for r in rows}
    assert state == {
        1: (shadow.ODDS_PRICED, FIX[1]),
        2: (shadow.ODDS_ZERO, None),
        3: (shadow.ODDS_PRICED, FIX[3]),
        4: (shadow.ODDS_ABSENT, None),
        5: (shadow.ODDS_PRICED, FIX[5]),
        6: (shadow.ODDS_PRICED, FIX[6]),
    }
    # 判定の記録には触らない
    assert not betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, D).exists()
    assert not shadow.day_path(cfg.data_dir, shadow.TABLE_PROBS, D).exists()


def test_snapshot_ok_exists_makes_no_request(cfg):
    code, s = snap(cfg)
    assert code == 0 and len(s.calls) == 1
    before = rows_of(cfg, "T-10")
    code, s2 = snap(cfg, now=T10_NOW + dt.timedelta(seconds=30))
    assert code == 0
    assert s2.calls == []
    assert rows_of(cfg, "T-10") == before


def test_consecutive_snapshots_keep_page_interval(cfg):
    clock = FakeClock()
    session = PageSession(clock)
    assert snap(cfg, clock=clock, session=session)[0] == 0
    assert snap(cfg, rno=4, clock=clock, session=session)[0] == 0
    starts = session.starts
    assert len(starts) == 2 and starts[1] - starts[0] >= INTERVAL


# ---------------------------------------------------------------- 取得前の欠測（要求なし）


def test_after_close_no_request(cfg):
    code, s = snap(cfg, "T-2", now=CLOSE_AT)
    assert code == 0 and s.calls == []
    assert_missing(cfg, "T-2", shadow.REASON_AFTER_CLOSE)


def test_t10_after_t5_no_request(cfg):
    put_t5(cfg, now_at(D, 11, 36))
    code, s = snap(cfg, "T-10", now=now_at(D, 11, 35))
    assert code == 0 and s.calls == []
    assert_missing(cfg, "T-10", shadow.REASON_AFTER_T5)


def test_busy_page_lock_no_request(cfg):
    with fetch.fetch_lock(cfg.data_dir, "page"):  # 本判定か長期の取得が取っている
        code, s = snap(cfg)
    assert code == 0 and s.calls == []
    assert_missing(cfg, "T-10", shadow.REASON_BUSY)


def test_no_race_and_no_close_time(cfg):
    code, s = snap(cfg, rno=9)
    assert code == 0 and s.calls == []
    assert_missing(cfg, "T-10", shadow.REASON_NO_RACE, rid="202601150409")
    code, s = snap(cfg, jcd="20", rno=5)
    assert code == 0 and s.calls == []
    assert_missing(cfg, "T-10", shadow.REASON_NO_CLOSE_TIME, rid="202601152005")


# ---------------------------------------------------------------- 取得後の欠測（ロックの中で検査）


def _conn_error(url, kind, n):
    raise requests.ConnectionError("接続できない")


def _http_500(url, kind, n):
    return FakeResponse(url, status_code=500)


def _title_error(url, kind, n):
    return FakeResponse(url, content="<html><head><title>エラー</title></head></html>".encode())


def _bad_odds(url, kind, n):
    body = odds_page().replace(b'<td class="oddsPoint ">2.5</td>', b'<td class="oddsPoint ">x</td>')
    return FakeResponse(url, content=body)


@pytest.mark.parametrize(
    ("kw", "reason"),
    [
        pytest.param({"handler": _conn_error}, "http_error", id="http_error"),
        pytest.param({"handler": _http_500}, "http_status", id="http_status"),
        pytest.param({"handler": _title_error}, "bad_page", id="bad_page"),
        pytest.param({"handler": _bad_odds}, "parse_error", id="parse_error"),
        pytest.param({"final": True}, "closed", id="closed"),
    ],
)
def test_failure_after_request_is_missing_and_waits(cfg, lock_spy, kw, reason):
    clock = FakeClock()
    events = lock_spy(clock)
    code, s = snap(cfg, clock=clock, **kw)
    assert code == 0
    assert len(s.calls) == 1
    assert_missing(cfg, "T-10", reason)
    assert_released_after_interval(events, s)


def test_save_error_is_missing_and_waits(cfg, lock_spy):
    pdir = shadow.pages_dir(cfg.data_dir, D)
    pdir.parent.mkdir(parents=True)
    pdir.write_text("ディレクトリの場所にファイル", encoding="utf-8")  # 保存できない
    clock = FakeClock()
    events = lock_spy(clock)
    code, s = snap(cfg, clock=clock)
    assert code == 0 and len(s.calls) == 1
    assert_missing(cfg, "T-10", shadow.REASON_SAVE_ERROR)
    assert_released_after_interval(events, s)


def test_fetched_after_close_is_not_ok(cfg, lock_spy):
    clock = FakeClock()
    events = lock_spy(clock)
    # 取得前は締切前だが、ロック直後の待ち（3 秒）で応答は締切後になる
    code, s = snap(cfg, "T-2", now=CLOSE_AT - dt.timedelta(seconds=2), clock=clock)
    assert code == 0 and len(s.calls) == 1
    assert_missing(cfg, "T-2", shadow.REASON_AFTER_CLOSE)
    assert_released_after_interval(events, s)


def test_t10_fetched_after_t5_written_meanwhile_is_not_ok(cfg, lock_spy):
    clock = FakeClock()
    events = lock_spy(clock)

    def t5_meanwhile(url, kind, n):  # 取得の間に本判定が T-5 を記録した
        put_t5(cfg, T10_NOW)
        return None

    code, s = snap(cfg, "T-10", clock=clock, handler=t5_meanwhile)
    assert code == 0 and len(s.calls) == 1
    assert_missing(cfg, "T-10", shadow.REASON_AFTER_T5)
    assert_released_after_interval(events, s)


def test_t2_fetched_before_t5_is_not_ok(cfg, lock_spy):
    put_t5(cfg, T2_NOW + dt.timedelta(seconds=30))
    clock = FakeClock()
    events = lock_spy(clock)
    code, s = snap(cfg, "T-2", now=T2_NOW, clock=clock)
    assert code == 0 and len(s.calls) == 1
    assert_missing(cfg, "T-2", shadow.REASON_BEFORE_T5)
    assert_released_after_interval(events, s)


def test_missing_replaced_by_later_ok(cfg):
    with fetch.fetch_lock(cfg.data_dir, "page"):
        assert snap(cfg)[0] == 0
    assert_missing(cfg, "T-10", shadow.REASON_BUSY)
    code, s = snap(cfg, now=T10_NOW + dt.timedelta(seconds=20))
    assert code == 0 and len(s.calls) == 1
    assert {r["status"] for r in rows_of(cfg, "T-10")} == {shadow.STATUS_OK}


# ---------------------------------------------------------------- 中断・使い方・role


def test_ctrl_c_exits_130_without_waiting(cfg, lock_spy):
    clock = FakeClock()
    events = lock_spy(clock)

    def interrupt(url, kind, n):
        raise KeyboardInterrupt

    code, s = snap(cfg, clock=clock, handler=interrupt)
    assert code == 130
    release = [t for ev, ch, t in events if ev == "release" and ch == "page"]
    assert release == [s.starts[-1] + s.duration]  # 待たずに放した
    with fetch.fetch_lock(cfg.data_dir, "page"):  # ロックは放されている
        pass
    assert [r for r in rows_of(cfg, "T-10") if r["status"] == shadow.STATUS_OK] == []


def test_dev_role_exits_2_without_request(cfg):
    dev = dataclasses.replace(cfg, role="dev")
    code, s = snap(dev)
    assert code == 2 and s.calls == []
    assert not shadow.shadow_dir(cfg.data_dir).exists()


@pytest.mark.parametrize(
    ("jcd", "rno", "label"),
    [("99", 3, "T-10"), ("04", 13, "T-10"), ("04", 3, "T-5"), ("04", 3, "T10")],
)
def test_bad_args_exit_2_without_request(cfg, jcd, rno, label):
    code, s = snap(cfg, label, jcd=jcd, rno=rno)
    assert code == 2 and s.calls == []
    assert not shadow.shadow_dir(cfg.data_dir).exists()


def test_snapshot_never_writes_main_records(cfg):
    put_t5(cfg, now_at(D, 11, 37))
    t5_before = betslog.day_path(cfg.data_dir, betslog.TABLE_ODDS_T5, D).read_bytes()
    assert snap(cfg, "T-2", now=T2_NOW)[0] == 0
    assert betslog.day_path(cfg.data_dir, betslog.TABLE_ODDS_T5, D).read_bytes() == t5_before
    assert not betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, D).exists()
    assert not (Path(cfg.data_dir) / "today" / "pages").exists()  # 本判定のページ置き場も使わない
