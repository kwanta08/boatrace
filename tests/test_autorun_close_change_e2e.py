"""s27 締切の変更：autorun と本物の子（`today.run_race`・`snapshot.run_snapshot`）を通すテスト。

`test_autorun_close_change.py` の偽の runner は台本の終了コードを返すだけなので、子の「まだ早い」
（終了 4、`today.CHANGED_CLOSE_LEAD`）と autorun の再試行（`autorun.FIRST_LEAD`）の境が
噛み合っているかは見ない。ここでは runner が同じプロセスで本物の子を呼ぶ（偽のセッション・偽の
時計、ネットワークなし）。場面は合成の当日（04、番組表の 3R 11:44・4R 12:12）で、11:30 に起動する。

- 遅れ：3R 12:04・4R 12:32（20 分）。3R の初回（番組表の 7 分前 11:37）は子が終了 4 → 子が保存
  したページを autorun が読み、12:04 − 7 分（11:57）に再試行 → close_time 12:04 で記録。
  古い締切で取った T-10 は、組み直した窓（11:54）で取り直され 12:04 の行に置き換わる
- 1 分の遅れ（3R 11:45）：初回で記録。新しい T-10 の窓は過ぎているので、古い締切の ok は
  今の締切の no_slot に置き換わる

本物の子を呼ぶのは 04 の 3R・4R だけで、ほかの子（他のレース・status・週次）は終了 0 を返す偽物。
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import test_autorun as ta
import test_closesched as tc
from today_helpers import (
    D,
    FakeClock,
    FakeResponse,
    PageSession,
    build_race_base,
    copy_race_base,
    now_at,
)

from boatev import autorun, betslog, shadow, snapshot, today

# 合成の番組表（tests/fixtures/parse/B260115.TXT）の 04 の締切
PROG_04 = tc.times_of("10:45 11:14 11:44 12:12 12:50 13:19 13:49 14:20 14:50 15:30 16:01 16:30")
REAL = {3, 4}  # 本物の子を呼ぶ 04 の R


def rid(rno: int) -> str:
    return f"{D:%Y%m%d}04{rno:02d}"


def at(h: int, m: int, s: int = 0) -> dt.datetime:
    return now_at(D, h, m) + dt.timedelta(seconds=s)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("本物の HTTP 要求を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("close-change-e2e-base")
    build_race_base(root)
    return root


class Day:
    """autorun の 1 日。runner は 04 の 3R・4R の --race・--snapshot を本物の子で回す。

    子の中の時刻は「子の開始 + 偽の単調時計の進み」。子が終われば autorun の時計を子の所要
    + 1 秒進める。ページ（直前情報・オッズ）の締切予定時刻の表は times（R → 'HH:MM'）。
    """

    def __init__(self, cfg, times: dict) -> None:
        self.cfg = cfg
        self.times = times
        self.clock = ta.FakeNow(at(11, 30))
        self.calls: list[tuple[str, dt.datetime, int | None, list[str]]] = []

    def _session(self, fc: FakeClock) -> PageSession:
        def handler(url, kind, n):
            q = parse_qs(urlsplit(url).query)
            body = tc.page(kind, rno=int(q["rno"][0]), times=self.times)
            return FakeResponse(url, content=body)

        return PageSession(fc, handler=handler)

    def runner(self, argv: list[str], timeout: float) -> autorun.ChildResult:
        t0 = self.clock.t
        real = argv[:2] in (["today", "--race"], ["today", "--snapshot"]) and (
            argv[2] == "04" and int(argv[3]) in REAL
        )
        if not real:
            self.clock.t = t0 + dt.timedelta(seconds=1)
            return autorun.ChildResult(0, "")
        fc = FakeClock()
        m0 = fc.monotonic()
        s = self._session(fc)
        kw = dict(now=t0, session=s, clock=fc.monotonic, sleep=fc.sleep)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            if argv[1] == "--race":
                code = today.run_race(self.cfg, argv[2], int(argv[3]), **kw)
            else:
                code = snapshot.run_snapshot(self.cfg, argv[2], int(argv[3]), argv[4], **kw)
        self.clock.t = t0 + dt.timedelta(seconds=fc.monotonic() - m0 + 1)
        kinds = ["odds" if urlsplit(u).path.endswith("/oddstf") else "before" for u in s.urls]
        self.calls.append(
            (" ".join(argv[:5] if argv[1] == "--snapshot" else argv[:4]), t0, code, kinds)
        )
        return autorun.ChildResult(code, buf.getvalue())

    def run(self) -> int:
        return autorun.run_day(
            self.cfg,
            ta.CONFIG,
            runner=self.runner,
            now=self.clock.now,
            sleep=self.clock.sleep,
            snapshots=True,
        )

    def races(self, rno: int) -> list[tuple[dt.datetime, int | None, list[str]]]:
        return [(t, c, k) for cmd, t, c, k in self.calls if cmd == f"today --race 04 {rno}"]

    def snaps(self, rno: int) -> list[tuple[str, dt.datetime, int | None]]:
        cmd = f"today --snapshot 04 {rno} "
        return [(c[len(cmd) :], t, code) for c, t, code, _ in self.calls if c.startswith(cmd)]

    def bets(self) -> dict[str, dict]:
        rows = betslog.read_day(self.cfg.data_dir, betslog.TABLE_BETS_LOG, D)
        return {r["race_id"]: r for r in rows}

    def odds_t5(self, rno: int) -> list[dict]:
        rows = betslog.read_day(self.cfg.data_dir, betslog.TABLE_ODDS_T5, D)
        return [r for r in rows if r["race_id"] == rid(rno)]

    def snap_rows(self, rno: int, label: str) -> list[dict]:
        rows = shadow.read_day(self.cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
        return [r for r in rows if r["race_id"] == rid(rno) and r["label"] == label]

    def outcome(self, rno: int) -> dict:
        text = autorun.jsonl_path(self.cfg.data_dir, D).read_text(encoding="utf-8")
        rows = [json.loads(ln) for ln in text.splitlines()]
        (r,) = [r for r in rows if r["kind"] == "race_outcome" and r["race_id"] == rid(rno)]
        return r


def jst(v: dt.datetime) -> dt.datetime:
    return v.astimezone(today.JST)


def test_lead_boundaries() -> None:
    """autorun の再試行（新しい締切 − FIRST_LEAD）は、子の「まだ早い」の境
    （新しい締切 − CHANGED_CLOSE_LEAD）より後でなければならない（下の通しのテストの前提）。"""
    assert autorun.FIRST_LEAD == dt.timedelta(minutes=7)
    assert today.CHANGED_CLOSE_LEAD == dt.timedelta(minutes=8)
    assert autorun.FIRST_LEAD < today.CHANGED_CLOSE_LEAD


def test_delay_too_early_then_retried_and_recorded(tmp_path: Path, base: Path) -> None:
    cfg = copy_race_base(base, tmp_path)
    day = Day(cfg, {**PROG_04, 3: "12:04", 4: "12:32"})
    day.run()

    for rno, first, retry, new in (
        (3, at(11, 37), at(11, 57), at(12, 4)),
        (4, at(12, 5), at(12, 25), at(12, 32)),
    ):
        # 初回は番組表の 7 分前：子は直前情報 1 件だけ取って終了 4（オッズは取らない）。
        # 再試行は新しい締切の 7 分前：子が判定して記録（直前情報とオッズ 1 件ずつ）
        assert day.races(rno) == [
            (first, today.EXIT_TOO_EARLY, ["before"]),
            (retry, 0, ["before", "odds"]),
        ]
        assert retry == new - autorun.FIRST_LEAD
        assert new - today.CHANGED_CLOSE_LEAD <= retry  # 子の「まだ早い」の境を越えている

        bet = day.bets()[rid(rno)]
        assert bet["close_time"] == new.time()
        assert retry <= jst(bet["decided_at"]) < new
        t5 = day.odds_t5(rno)
        assert len(t5) == 6
        assert all(retry <= jst(r["fetched_at"]) < new for r in t5)

        out = day.outcome(rno)
        assert (out["outcome"], out["attempts"], out["close"]) == ("recorded", 2, f"{new:%H:%M}")
        assert out["programmed"] == PROG_04[rno].strftime("%H:%M")

    # 3R の T-10 は古い締切（11:44）の窓で取った後、新しい締切の窓（11:54）で取り直す。
    # T-2 は新しい窓へ動く。行はどれも今の締切 12:04 の ok
    assert day.snaps(3) == [
        ("T-10", at(11, 34), 0),
        ("T-10", at(11, 54), 0),
        ("T-2", at(12, 2), 0),
    ]
    for label, start in (("T-10", at(11, 54)), ("T-2", at(12, 2))):
        rows = day.snap_rows(3, label)
        assert len(rows) == 6
        assert {(r["status"], r["close_time"], r["source"]) for r in rows} == {
            ("ok", dt.time(12, 4), "snapshot")
        }
        assert all(start <= jst(r["fetched_at"]) < at(12, 4) for r in rows)
    # 4R は締切の変更が分かった後に窓が来るので、最初から新しい窓で 1 回ずつ
    assert day.snaps(4) == [("T-10", at(12, 22), 0), ("T-2", at(12, 30), 0)]
    for label in ("T-10", "T-2"):
        assert {r["close_time"] for r in day.snap_rows(4, label)} == {dt.time(12, 32)}


def test_one_minute_delay_recorded_first_and_old_t10_replaced_by_no_slot(
    tmp_path: Path, base: Path
) -> None:
    cfg = copy_race_base(base, tmp_path)
    day = Day(cfg, {**PROG_04, 3: "11:45"})
    day.run()

    # 初回（11:37）は新しい締切 11:45 の 8 分前ちょうど：まだ早いにせず記録する
    assert day.races(3) == [(at(11, 37), 0, ["before", "odds"])]
    assert day.bets()[rid(3)]["close_time"] == dt.time(11, 45)
    # T-10 は古い締切の窓（11:34）で取った。新しい窓（11:35〜11:37）は過ぎているので取り直さず、
    # 古い締切の ok を今の締切の no_slot で置き換える。T-2 は新しい窓（11:43）
    assert day.snaps(3) == [("T-10", at(11, 34), 0), ("T-2", at(11, 43), 0)]
    rows = day.snap_rows(3, "T-10")
    assert len(rows) == 6
    assert {(r["status"], r["reason"], r["close_time"], r["source"]) for r in rows} == {
        ("missing", shadow.REASON_NO_SLOT, dt.time(11, 45), shadow.SOURCE_AUTORUN)
    }
    assert {r["close_time"] for r in day.snap_rows(3, "T-2")} == {dt.time(11, 45)}
    assert day.outcome(3)["close"] == "11:45"
