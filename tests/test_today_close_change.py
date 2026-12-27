"""s27 `today --race` の締切の変更（C4〜C6）の受入テスト。

基準は .claude/loop/s27-close-time-delay/plan.md の C4〜C6（2.2）、名前は api.md。
場面は合成の当日（04 3R、番組表の締切 11:44）。締切の変更は、本判定が保存した直前情報ページ
（`data/today/pages/beforeinfo/`）と、取得した直前情報ページの「締切予定時刻」の表で与える
（`test_closesched.page`）。ページは偽のセッション、時計と sleep は偽物（ネットワークに出ない）。

C5 は「変更前と同じ」を表す性質のテストで、今のコードでも緑になる。
"""

from __future__ import annotations

import contextlib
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
    blank_beforeinfo_page,
    build_race_base,
    copy_race_base,
    now_at,
)

from boatev import betslog, fetch, pages, shadow, today

try:
    from boatev import closesched
except ImportError:  # W1 の前
    closesched = None

INTERVAL = 3.0  # config.example.yaml の page_interval_sec（下限）
RID = "202601150403"
PROG = dt.time(11, 44)  # 04 3R の番組表の締切
NEW = dt.time(12, 4)  # 変更後の締切（20 分の遅れ）
# 合成の番組表（tests/fixtures/parse/B260115.TXT）の 04 の締切
PROG_04 = tc.times_of("10:45 11:14 11:44 12:12 12:50 13:19 13:49 14:20 14:50 15:30 16:01 16:30")
DELAYED = {**PROG_04, 3: "12:04", 4: "12:32"}
EARLIER_KNOWN = "04_02_110703.html"  # 同じ場の前のレースの本判定が保存したページ


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("close-change-base")
    build_race_base(root)
    return root


@pytest.fixture
def rw(tmp_path, base):
    return copy_race_base(base, tmp_path)


def known(cfg, times, name: str = EARLIER_KNOWN, **kw) -> None:
    """前の本判定が保存した直前情報ページ（表つき）を置く。"""
    rno = int(name.split("_")[1])
    tc.save_before(cfg.data_dir, D, name, tc.page(rno=rno, times=times, **kw))


def session_with(clock: FakeClock, before: bytes | None) -> PageSession:
    """直前情報は before（None なら合成フィクスチャのまま）、オッズは合成フィクスチャ。"""

    def handler(url, kind, n):
        if kind == "beforeinfo" and before is not None:
            return FakeResponse(url, content=before)
        return None

    return PageSession(clock, handler=handler)


def run(cfg, capsys, *, now, before: bytes | None, clock: FakeClock | None = None):
    clock = clock or FakeClock()
    session = session_with(clock, before)
    capsys.readouterr()
    code = today.run_race(
        cfg, "04", 3, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, capsys.readouterr().out, session


def records(cfg) -> dict[str, list[dict]]:
    return {
        "bets_log": betslog.read_day(cfg.data_dir, betslog.TABLE_BETS_LOG, D),
        "odds_t5": betslog.read_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D),
        "probs": shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D),
    }


def assert_nothing_recorded(cfg) -> None:
    assert records(cfg) == {"bets_log": [], "odds_t5": [], "probs": []}


def url(cfg, kind: str) -> str:
    return pages.page_url(cfg.race_page_base, kind, "04", 3, D)


def test_constants() -> None:
    assert today.EXIT_TOO_EARLY == 4
    assert today.CHANGED_CLOSE_LEAD == dt.timedelta(minutes=8)


# ---------------------------------------------------------------- C4 締切の変更あり


@pytest.mark.parametrize("fetched_table", ["same", "none"])
def test_delayed_race_recorded_with_new_close(rw, capsys, fetched_table: str) -> None:
    """番組表の締切（11:44）を過ぎても、保存ページの今の締切（12:04）の 7 分前なら取得して記録する。

    取得した直前情報に表が無ければ保存ページからの今の締切のまま。
    """
    known(rw, DELAYED)
    before = tc.page(times=DELAYED, table=fetched_table == "same")
    code, out, s = run(rw, capsys, now=now_at(D, 11, 57), before=before)
    assert code == 0, out
    assert s.urls == [url(rw, "beforeinfo"), url(rw, "odds")]
    (row,) = records(rw)["bets_log"]
    assert row["race_id"] == RID
    assert row["close_time"] == NEW
    assert row["decided_at"] < dt.datetime.combine(D, NEW, tzinfo=today.JST)
    probs = records(rw)["probs"]
    assert probs and {r["close_time"] for r in probs} == {NEW}
    assert len(records(rw)["odds_t5"]) == 6
    assert "（締切 12:04）" in out
    assert "（締切 11:44）" not in out


def test_pre_fetch_check_uses_known_close(rw, capsys) -> None:
    """取得前の検査は保存ページからの今の締切：過ぎていたら取得しない（終了 1）。"""
    known(rw, DELAYED)
    code, out, s = run(rw, capsys, now=now_at(D, 12, 4), before=tc.page(times=DELAYED))
    assert code == today.EXIT_ERRORS
    assert s.calls == []
    assert "締切が 12:04 に変更" in out
    assert_nothing_recorded(rw)


def test_too_early_for_new_close_exits_4(rw, capsys) -> None:
    """保存ページが無く番組表の締切 8 分前に取ったら、直前情報の表で 12:04 に変わっていた：
    今の締切 − 8 分より前なのでオッズを取らず何も記録しない（終了 4）。直前情報は保存する。"""
    code, out, s = run(rw, capsys, now=now_at(D, 11, 36), before=tc.page(times=DELAYED))
    assert code == today.EXIT_TOO_EARLY == 4
    assert s.urls == [url(rw, "beforeinfo")]
    assert "締切が 12:04 に変更" in out
    assert_nothing_recorded(rw)
    saved = rw.data_dir / "today" / "pages" / "beforeinfo" / f"{D:%Y%m%d}" / "04_03_113603.html"
    assert saved.is_file()


@pytest.mark.parametrize(
    ("now", "code"),
    [
        # 取得時刻は now + 3.5 秒（ロック直後の 3 秒 + 応答 0.5 秒）。境は 12:04 − 8 分 = 11:56:00
        (now_at(D, 11, 55) + dt.timedelta(seconds=56), 4),
        (now_at(D, 11, 55) + dt.timedelta(seconds=57), 0),
    ],
)
def test_too_early_boundary(rw, capsys, now, code) -> None:
    known(rw, DELAYED)
    got, out, s = run(rw, capsys, now=now, before=tc.page(times=DELAYED))
    assert got == code, out
    assert len(s.calls) == (1 if code == 4 else 2)


def test_after_new_close_on_fetched_page_exits_1(rw, capsys) -> None:
    """保存ページでは 12:04 だったが、取得したページでは 11:50 に縮んで既に過ぎていた：終了 1。"""
    known(rw, DELAYED)
    shrunk = {**PROG_04, 3: "11:50"}
    code, out, s = run(rw, capsys, now=now_at(D, 11, 58), before=tc.page(times=shrunk))
    assert code == today.EXIT_ERRORS
    assert s.urls == [url(rw, "beforeinfo")]  # オッズは取らない
    assert "締切が 11:50 に変更" in out
    assert_nothing_recorded(rw)


def test_not_exhibited_message_has_new_close(rw, capsys) -> None:
    known(rw, DELAYED)
    before = tc.page(times=DELAYED, blank=True)
    code, out, s = run(rw, capsys, now=now_at(D, 11, 57), before=before)
    assert code == today.EXIT_NOT_EXHIBITED
    assert len(s.calls) == 1
    assert "締切 12:04。" in out
    assert "締切 11:44" not in out
    assert_nothing_recorded(rw)


# ---------------------------------------------------------------- C6 終了 4 でもロックの両端で待つ


def test_too_early_keeps_page_interval_around_lock(rw, capsys, monkeypatch) -> None:
    clock = FakeClock()
    events: list[tuple[str, float]] = []
    orig = fetch.fetch_lock

    @contextlib.contextmanager
    def spy(data_dir, channel):
        with orig(data_dir, channel) as path:
            if channel == "page":
                events.append(("acquire", clock.now))
            try:
                yield path
            finally:
                if channel == "page":
                    events.append(("release", clock.now))

    monkeypatch.setattr(fetch, "fetch_lock", spy)
    code, _, s = run(rw, capsys, now=now_at(D, 11, 36), before=tc.page(times=DELAYED), clock=clock)
    assert code == 4
    assert [e for e, _ in events] == ["acquire", "release"]
    assert s.starts[0] - events[0][1] >= INTERVAL  # ロックを取った直後に待つ
    assert events[1][1] - (s.starts[-1] + s.duration) >= INTERVAL  # 最後の応答の後に待つ


# ---------------------------------------------------------------- C5 変更なしの世界は変更前と同じ
#
# 同じ場面を、合成フィクスチャのまま（基準）と 5 つの世界で回し、終了コード・標準出力（一時フォルダ
# のパスを除く）・bets_log・odds_t5・probs・要求の URL と時刻が全部同じこと。


def _world(cfg, world: str, monkeypatch, *, blank: bool) -> bytes | None:
    """世界ごとに保存ページを置き、取得する直前情報ページを返す（None は合成フィクスチャ）。"""
    if world == "fixture":
        return blank_beforeinfo_page() if blank else None
    if world == "same":  # 表 = 番組表
        known(cfg, PROG_04)
        return tc.page(times=PROG_04, blank=blank)
    if world == "none":  # 表が無い
        known(cfg, {}, table=False)
        return tc.page(table=False, blank=blank)
    if world == "unreadable":  # 形が違う表・壊れた保存ページ
        tc.save_before(cfg.data_dir, D, EARLIER_KNOWN, b"\x00 not a page")
        return tc.page(cells=["11:44"] * 5, blank=blank)
    if world == "early":  # 番組表より早い時刻だけ（中止の処理の途中の形）
        earlier = {**PROG_04, 3: "11:30", 4: "11:40"}
        known(cfg, earlier)
        return tc.page(times=earlier, blank=blank)
    if world == "raises":  # closesched の関数が例外（ページは遅れの形）
        if closesched is not None:

            def boom(*a, **k):
                raise RuntimeError("注入した失敗")

            monkeypatch.setattr(closesched, "venue_schedule", boom)
            monkeypatch.setattr(closesched, "parse_close_schedule", boom)
        known(cfg, DELAYED)
        return tc.page(times=DELAYED, blank=blank)
    raise AssertionError(world)


SCENES = {
    "record": (now_at(D, 11, 36), False),
    "early-warning": (now_at(D, 11, 30), False),
    "not-exhibited": (now_at(D, 11, 37), True),
    "after-close": (now_at(D, 11, 44), False),
}
WORLDS = ("same", "none", "unreadable", "early", "raises")


def _outcome(tmp_path: Path, base: Path, capsys, monkeypatch, world: str, scene: str):
    root = tmp_path / world
    cfg = copy_race_base(base, root)
    now, blank = SCENES[scene]
    with monkeypatch.context() as mp:
        before = _world(cfg, world, mp, blank=blank)
        code, out, s = run(cfg, capsys, now=now, before=before)
    for p in (str(root), root.as_posix()):
        out = out.replace(p, "<ROOT>")
    return code, out, records(cfg), s.calls


@pytest.mark.parametrize("scene", list(SCENES))
def test_unchanged_worlds_same_as_before(tmp_path, base, capsys, monkeypatch, scene: str) -> None:
    ref = _outcome(tmp_path, base, capsys, monkeypatch, "fixture", scene)
    if scene == "record":
        assert ref[0] == 0 and ref[2]["bets_log"]  # 比べる意味のある場面（記録した）
    for world in WORLDS:
        got = _outcome(tmp_path, base, capsys, monkeypatch, world, scene)
        assert got[0] == ref[0], world
        assert got[1] == ref[1], world
        assert got[2] == ref[2], world
        assert got[3] == ref[3], world
