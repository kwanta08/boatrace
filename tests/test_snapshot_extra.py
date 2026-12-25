"""s26 W2 の追加テスト：T-5 の有無と時刻を odds_t5 → probs → bets_log の順で決める。終了 1 の経路。

全艇 0.0 のレース（no_valid_runners の見送り）は odds_t5 に行が無いので、odds_t5 だけを見ると
T-10 の after_t5・T-2 の before_t5 の検査が効かない。そのレースでも検査が効くことを確かめる。
受入テスト（tests/test_snapshot.py）と同じ偽の時計・セッションを使い、ネットワークに出ない。
"""

from __future__ import annotations

import contextlib
import datetime as dt

import pytest
import requests
from today_helpers import D, FakeClock, PageSession, log_row, now_at, place_tables, race_cfg

from boatev import betslog, fetch, parse, parse_pages, shadow, snapshot

RID = "202601150403"
CLOSE = dt.time(11, 44)
T10_NOW = now_at(D, 11, 34)
T2_NOW = now_at(D, 11, 42)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture
def cfg(tmp_path):
    c = race_cfg(tmp_path)
    races = [{"race_id": RID, "date": D, "jcd": "04", "rno": 3, "close_time": CLOSE}]
    place_tables(c, D, {"races": races, "entries": [], "results": [], "payouts": []})
    return c


def put_t5(cfg, at: dt.datetime) -> None:
    rows = [
        {"race_id": RID, "boat": b, "snapshot": "T-5", "odds": 2.0 + b, "fetched_at": at}
        for b in range(1, 7)
    ]
    betslog.write_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D, rows)


def put_probs(cfg, odds_at: dt.datetime) -> None:
    """全艇 0.0 の見送りの probs の行（odds_t5 には行が無い）。"""
    rows = [
        {
            "race_id": RID,
            "date": D,
            "jcd": "04",
            "rno": 3,
            "close_time": CLOSE,
            "boat": b,
            "odds_at": odds_at,
            "odds_state": shadow.ODDS_ZERO,
            "decision": "skip",
            "skip_reason": "no_valid_runners",
        }
        for b in range(1, 7)
    ]
    shadow.write_probs(cfg.data_dir, D, RID, rows)


def put_log(cfg, decided_at: dt.datetime) -> None:
    row = log_row(
        D, "04", 3, decision="skip", decided_at=decided_at, skip_reason="no_valid_runners"
    )
    row["close_time"] = CLOSE
    betslog.write_day(cfg.data_dir, betslog.TABLE_BETS_LOG, D, [row])


def snap(cfg, label, *, now, handler=None):
    clock = FakeClock()
    session = PageSession(clock, handler=handler)
    code = snapshot.run_snapshot(
        cfg, "04", 3, label, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, session


def state(cfg, label) -> set[tuple[str, str | None]]:
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    return {(r["status"], r["reason"]) for r in rows if r["race_id"] == RID and r["label"] == label}


# ---------------------------------------------------------------- find_t5 の順


def test_find_t5_order(cfg):
    assert snapshot.find_t5(cfg.data_dir, D, RID) is None
    put_log(cfg, now_at(D, 11, 39))
    t5 = snapshot.find_t5(cfg.data_dir, D, RID)
    assert (t5.lo, t5.hi, t5.source) == (None, now_at(D, 11, 39), "bets_log")
    put_probs(cfg, now_at(D, 11, 38))
    t5 = snapshot.find_t5(cfg.data_dir, D, RID)
    assert (t5.lo, t5.hi, t5.source) == (now_at(D, 11, 38), now_at(D, 11, 38), "probs")
    put_t5(cfg, now_at(D, 11, 37))
    t5 = snapshot.find_t5(cfg.data_dir, D, RID)
    assert (t5.lo, t5.hi, t5.source) == (now_at(D, 11, 37), now_at(D, 11, 37), "odds_t5")


def test_find_t5_skips_unreadable_probs(cfg):
    put_log(cfg, now_at(D, 11, 39))
    path = shadow.day_path(cfg.data_dir, shadow.TABLE_PROBS, D)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not parquet")
    t5 = snapshot.find_t5(cfg.data_dir, D, RID)
    assert (t5.hi, t5.source) == (now_at(D, 11, 39), "bets_log")


# ------------------------------------------------ 全艇 0.0 のレース（odds_t5 に行が無い）


@pytest.mark.parametrize("where", ["probs", "bets_log"])
def test_t10_after_all_zero_t5_no_request(cfg, where):
    put_log(cfg, now_at(D, 11, 36))
    if where == "probs":
        put_probs(
            cfg,
            now_at(
                D,
                11,
                35,
            ),
        )
    code, s = snap(cfg, "T-10", now=now_at(D, 11, 37))
    assert code == 0 and s.calls == []
    assert state(cfg, "T-10") == {(shadow.STATUS_MISSING, shadow.REASON_AFTER_T5)}


def test_t10_all_zero_t5_written_meanwhile_is_not_ok(cfg):
    def meanwhile(url, kind, n):  # 取得の間に本判定が全艇 0.0 の見送りを記録した
        put_log(cfg, T10_NOW + dt.timedelta(seconds=10))
        return None

    code, s = snap(cfg, "T-10", now=T10_NOW, handler=meanwhile)
    assert code == 0 and len(s.calls) == 1
    assert state(cfg, "T-10") == {(shadow.STATUS_MISSING, shadow.REASON_AFTER_T5)}


@pytest.mark.parametrize("where", ["probs", "bets_log"])
def test_t2_before_all_zero_t5_is_not_ok(cfg, where):
    later = T2_NOW + dt.timedelta(seconds=30)
    put_log(cfg, later)
    if where == "probs":
        put_probs(cfg, later - dt.timedelta(seconds=5))
    code, s = snap(cfg, "T-2", now=T2_NOW)
    assert code == 0 and len(s.calls) == 1
    assert state(cfg, "T-2") == {(shadow.STATUS_MISSING, shadow.REASON_BEFORE_T5)}


@pytest.mark.parametrize("where", ["probs", "bets_log"])
def test_t2_after_all_zero_t5_is_ok(cfg, where):
    put_log(cfg, now_at(D, 11, 38))
    if where == "probs":
        put_probs(cfg, now_at(D, 11, 37))
    code, s = snap(cfg, "T-2", now=T2_NOW)
    assert code == 0 and len(s.calls) == 1
    assert state(cfg, "T-2") == {(shadow.STATUS_OK, None)}


# -------------------------------------------------- 終了 1 の経路（W2 評価 1 の指摘 1）
#
# 終了 1 は「行を書いていない」（autorun は終了 0 以外で行が無いときだけ欠測を書く。
# plan 2.5 規則 5）。
# 要求を出した後の経路では、最後の応答から間隔を待ってから page ロックを放す（plan 2.4 手順 4）。

INTERVAL = 3.0  # config.example.yaml の page_interval_sec（下限）
GARBAGE = b"not parquet"


@pytest.fixture
def lock_spy(monkeypatch):
    """page ロックの取得・解放の時刻（偽の時計）を残す（test_snapshot.py の lock_spy と同じ形）。"""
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


def run_spied(cfg, lock_spy, label, *, now, handler=None):
    clock = FakeClock()
    events = lock_spy(clock)
    session = PageSession(clock, handler=handler)
    code = snapshot.run_snapshot(
        cfg, "04", 3, label, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, session, events


def assert_released_after_interval(events, session) -> None:
    acquire = [t for ev, ch, t in events if ev == "acquire" and ch == "page"]
    release = [t for ev, ch, t in events if ev == "release" and ch == "page"]
    assert len(acquire) == len(release) == 1
    assert session.starts[0] - acquire[0] >= INTERVAL
    assert release[0] - (session.starts[-1] + session.duration) >= INTERVAL


def no_rows(cfg) -> bool:
    """snapshots の表に行が 1 つも無い（autorun が欠測を書ける状態）。"""
    path = shadow.day_path(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    return not path.exists() or shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D) == []


def corrupt(path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(GARBAGE)


def odds_t5_path(cfg):
    return betslog.day_path(cfg.data_dir, betslog.TABLE_ODDS_T5, D)


def bets_log_path(cfg):
    return betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, D)


def saved_pages(cfg) -> list[str]:
    d = shadow.pages_dir(cfg.data_dir, D)
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


# (a) 取得の後に odds_t5・bets_log が読めない（順序を確かめられない）


@pytest.mark.parametrize(
    ("label", "now", "table", "when"),
    [
        pytest.param("T-2", T2_NOW, "odds_t5", "before", id="T2-odds_t5-broken"),
        pytest.param("T-2", T2_NOW, "bets_log", "before", id="T2-bets_log-broken"),
        pytest.param("T-10", T10_NOW, "odds_t5", "meanwhile", id="T10-odds_t5-broken-meanwhile"),
        pytest.param("T-10", T10_NOW, "bets_log", "meanwhile", id="T10-bets_log-broken-meanwhile"),
    ],
)
def test_order_unreadable_after_request_exits_1_and_waits(cfg, lock_spy, label, now, table, when):
    path = odds_t5_path(cfg) if table == "odds_t5" else bets_log_path(cfg)
    handler = None
    if when == "before":
        corrupt(path)
    else:

        def handler(url, kind, n):  # 取得の間に表が壊れた（T-10 の取得前の検査は通った後）
            corrupt(path)
            return None

    code, s, events = run_spied(cfg, lock_spy, label, now=now, handler=handler)
    assert code == 1
    assert len(s.calls) == 1
    assert no_rows(cfg)
    assert len(saved_pages(cfg)) == 1  # ページは保存したまま
    assert_released_after_interval(events, s)


# (b) ロックを放した後の record_snapshot が失敗する


def _raise_shadow_error(*a, **k):
    raise shadow.ShadowError("書けない")


def _raise_os_error(*a, **k):
    raise OSError("ディスクがいっぱい")


@pytest.mark.parametrize("how", ["shadow_lock_held", "ShadowError", "OSError"])
def test_record_failure_exits_1_and_waits(cfg, lock_spy, monkeypatch, how):
    if how == "ShadowError":
        monkeypatch.setattr(shadow, "record_snapshot", _raise_shadow_error)
    elif how == "OSError":
        monkeypatch.setattr(shadow, "record_snapshot", _raise_os_error)
    with (
        shadow.shadow_lock(cfg.data_dir) if how == "shadow_lock_held" else contextlib.nullcontext()
    ):
        code, s, events = run_spied(cfg, lock_spy, "T-10", now=T10_NOW)
    assert code == 1
    assert len(s.calls) == 1
    assert no_rows(cfg)
    assert_released_after_interval(events, s)


# (c) 取得の後の予期しない例外：例外は上がる。間隔を待ってから page ロックを放す


def test_unexpected_error_after_request_waits_and_releases(cfg, lock_spy, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("想定外")

    monkeypatch.setattr(parse_pages, "parse_odds_page", boom)
    clock = FakeClock()
    events = lock_spy(clock)
    session = PageSession(clock)
    with pytest.raises(RuntimeError, match="想定外"):
        snapshot.run_snapshot(
            cfg,
            "04",
            3,
            "T-10",
            now=T10_NOW,
            session=session,
            clock=clock.monotonic,
            sleep=clock.sleep,
        )
    assert len(session.calls) == 1
    assert no_rows(cfg)
    assert_released_after_interval(events, session)
    with fetch.fetch_lock(cfg.data_dir, "page"):  # ロックは放されている
        pass


# 取得前に読めない（要求を出さない）


@pytest.mark.parametrize("what", ["races", "snapshots", "odds_t5", "bets_log"])
def test_unreadable_before_request_exits_1_without_request(cfg, what):
    if what == "races":
        path = parse._dest(cfg.data_dir, "races", D)
    elif what == "snapshots":
        path = shadow.day_path(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    elif what == "odds_t5":
        path = odds_t5_path(cfg)
    else:
        path = bets_log_path(cfg)
    corrupt(path)
    code, s = snap(cfg, "T-10", now=T10_NOW)
    assert code == 1
    assert s.calls == []
    assert saved_pages(cfg) == []
    if what == "snapshots":
        assert path.read_bytes() == GARBAGE  # 書き換えていない
    else:
        assert no_rows(cfg)
    assert not (cfg.data_dir / "raw" / ".locks" / "page.lock").exists()  # page ロックも取らない
