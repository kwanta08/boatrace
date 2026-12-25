"""s26 W3：autorun.plan_snapshots（予定の組み立て、純粋）の除外と並び。"""

from __future__ import annotations

import datetime as dt

import pytest
import test_autorun as ta

from boatev import autorun, shadow, today

D = dt.date(2026, 1, 15)


def at(h: int, m: int, s: int = 0) -> dt.datetime:
    return dt.datetime(D.year, D.month, D.day, h, m, s, tzinfo=today.JST)


def race(rno: int, close: dt.datetime | None, outcome: str | None = None) -> autorun._Race:
    return autorun._Race(f"{D:%Y%m%d}04{rno:02d}", "04", rno, close, outcome=outcome)


def test_plan_windows_and_order() -> None:
    races = [race(2, at(10, 5)), race(1, at(10, 0))]
    got = autorun.plan_snapshots(races, at(5, 40))
    assert [(s.rno, s.label, s.window_start, s.window_end) for s in got] == [
        (1, "T-10", at(9, 50), at(9, 52)),
        (2, "T-10", at(9, 55), at(9, 57)),
        (1, "T-2", at(9, 58), at(9, 59)),
        (2, "T-2", at(10, 3), at(10, 4)),
    ]


def test_plan_skips_passed_windows_and_settled_races() -> None:
    races = [
        race(1, None, outcome=autorun.NO_CLOSE_TIME),
        race(2, at(10, 0), outcome=autorun.BEFORE_START),
        race(3, at(10, 0), outcome=autorun.EXISTING),
        race(4, at(10, 10)),  # 起動 10:01：T-10 の窓（10:00〜10:02）の中、T-2 は先
        race(5, at(10, 5)),  # T-10 の窓（9:55〜9:57）は過ぎた
    ]
    got = autorun.plan_snapshots(races, at(10, 1))
    assert [(s.rno, s.label) for s in got] == [(4, "T-10"), (5, "T-2"), (4, "T-2")]


# -- 欠測の書き込みに時間がかかっても本判定の開始は off と同じ（W3 評価 1 周目の指摘 1）


@pytest.mark.parametrize("cost_sec", [1, 30])
def test_slow_missing_write_does_not_delay_main(tmp_path, monkeypatch, cost_sec: int) -> None:
    # 04 1 の本判定が 300 秒のタイムアウト（9:53〜9:58）。その間に 04 2・04 3 の T-10 の窓が
    # 過ぎ、9:58 の 04 2 の本判定は時刻が来ている。no_slot の書き込みは本判定の前にしない
    races = [("04", 1, ta.hm(10)), ("04", 2, ta.hm(10, 4)), ("04", 3, ta.hm(10, 5))]
    scene = ta.Scene(races, main=ta.by_cmd({"today --race 04 1": [(None, 300)]}))
    off = ta.scene_world(tmp_path, scene, False)
    code_off = off.run_autorun()
    on = ta.scene_world(tmp_path, scene, True)
    orig = shadow.record_snapshot

    def slow(*a, **k):
        on.clock.t += dt.timedelta(seconds=cost_sec)
        return orig(*a, **k)

    monkeypatch.setattr(shadow, "record_snapshot", slow)
    code_on = on.run_autorun()
    ta.assert_main_unchanged(off, code_off, on, code_on)
    # 書けなかった no_slot は後の空き（一日の最後の段を含む）で書く
    got = ta.snap_rows_by_key(on)
    for rno in (2, 3):
        rows = got[(f"{D:%Y%m%d}04{rno:02d}", "T-10")]
        assert {(r["status"], r["reason"]) for r in rows} == {("missing", "no_slot")}
