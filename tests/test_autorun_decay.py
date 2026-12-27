"""s28 autorun のシャドー採点の段（`decay --update`）の受入テスト（plan C2、revision 2.1）。

`tests/test_autorun.py` の偽の時計・runner・World を使う（ネットワーク・本物の子プロセスは
使わない）。段の有無（`run_day(decay=False)`）で、段より前の子の並び・引数・時刻、ログ、
`[異常]` の行、終了コード、最後の `まとめ:` の行が同じことを確かめる。
名前は api.md 6 節の取り決めだけを使う。
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest
from test_autorun import CFG_ARGS, CONFIG, Call, World, Y, code_for, hm, strip_ts
from today_helpers import log_row, write_log

from boatev import autorun

RACES = [("04", 1, hm(10)), ("04", 2, hm(11))]


def is_decay(c: Call) -> bool:
    return c.argv[0] == "decay"


def world(tmp_path: Path, name: str, script=None, **kw) -> World:
    w = World(tmp_path / name, races=RACES, prepared=False, script=script, **kw)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    return w


def run(w: World, decay: bool) -> int:
    return autorun.run_day(
        w.cfg,
        CONFIG,
        runner=w.runner,
        now=w.clock.now,
        sleep=w.clock.sleep,
        snapshots=True,
        decay=decay,
    )


def timeline(w: World) -> list[tuple]:
    return [(c.cmd, c.start, c.end, c.timeout) for c in w.runner.calls if not is_decay(c)]


def lines(w: World) -> list[str]:
    return w.log_text.splitlines()


def decay_stop(w: World) -> Path:
    return Path(w.cfg.data_dir) / "today" / "shadow" / "decay" / "STOP"


def on_off(tmp_path: Path, script=None):
    off = world(tmp_path, "off", script)
    code_off = run(off, False)
    on = world(tmp_path, "on", script)
    code_on = run(on, True)
    return off, code_off, on, code_on


def assert_main_same(off: World, code_off: int, on: World, code_on: int) -> None:
    """段より前の子・ログ、異常の行、終了コード、最後の 2 行（スナップショットのまとめ・まとめ:）
    が同じ。"""
    assert [c for c in off.runner.calls if is_decay(c)] == []
    assert timeline(on) == timeline(off)
    assert on.anomaly_lines() == off.anomaly_lines()
    assert code_on == code_off
    lo, ln = lines(off), lines(on)
    assert ln[: len(lo) - 2] == lo[:-2]
    assert [strip_ts(x) for x in ln[-2:]] == [strip_ts(x) for x in lo[-2:]]
    assert strip_ts(ln[-1]).startswith("まとめ:")


def decay_line(w: World) -> list[str]:
    return [strip_ts(x) for x in lines(w) if "シャドー採点" in x]


def test_constants_and_signature() -> None:
    assert autorun.KIND_DECAY == "decay"
    assert autorun.CHILD_TIMEOUT_SEC["decay"] == 600
    assert autorun.child_args("decay", CONFIG) == ["decay", "--update", *CFG_ARGS]
    data = Path("C:/boatev-test/data")
    assert autorun.decay_stop_path(data) == data / "today" / "shadow" / "decay" / "STOP"
    assert inspect.signature(autorun.run_day).parameters["decay"].default is True


def test_decay_runs_once_at_the_very_end(tmp_path: Path) -> None:
    off, code_off, on, code_on = on_off(tmp_path)
    assert code_on == code_off == 0
    assert_main_same(off, code_off, on, code_on)
    cmds = [c.cmd for c in on.runner.calls]
    (d,) = [c for c in on.runner.calls if is_decay(c)]
    assert d.argv == ["decay", "--update", *CFG_ARGS] and d.timeout == 600
    assert cmds[-1] == "decay --update"  # status・週次・最後のスナップショットの後
    assert cmds.index("weekly --status") < cmds.index("today --snapshot 04 2 T-2") < len(cmds) - 1
    for a, b in zip(on.runner.calls, on.runner.calls[1:], strict=False):
        assert b.start >= a.end
    assert on.anomaly_lines() == []


@pytest.mark.parametrize(
    ("outcome", "head"),
    [
        pytest.param(1, "シャドー採点（decay --update）が失敗（", id="exit-1"),
        pytest.param(2, "シャドー採点（decay --update）が失敗（", id="exit-2"),
        pytest.param((None, 600), "シャドー採点（decay --update）が失敗（", id="timeout"),
        pytest.param(
            "raise", "シャドー採点（decay --update）を起動できない（RuntimeError", id="exc"
        ),
    ],
)
def test_decay_failure_is_one_line_and_not_an_anomaly(tmp_path: Path, outcome, head) -> None:
    def script(call: Call):
        if is_decay(call):
            if outcome == "raise":
                raise RuntimeError("boom")
            return outcome
        return 0

    off, code_off, on, code_on = on_off(tmp_path, script)
    assert code_on == code_off == 0  # 終了 2 でもその日を打ち切らない
    assert_main_same(off, code_off, on, code_on)
    (line,) = [x for x in decay_line(on) if x.startswith("シャドー採点（")]
    assert line.startswith(head) and line.endswith("本判定には影響しない")
    assert sum(is_decay(c) for c in on.runner.calls) == 1


def test_decay_stop_file_skips_only_this_step(tmp_path: Path) -> None:
    off = world(tmp_path, "off")
    code_off = run(off, False)
    on = world(tmp_path, "on")
    stop = decay_stop(on)
    stop.parent.mkdir(parents=True)
    stop.write_text("", encoding="utf-8")
    code_on = run(on, True)
    assert [c for c in on.runner.calls if is_decay(c)] == []
    assert decay_line(on) == [f"シャドー採点は止めてある: {stop}"]
    assert timeline(on) == timeline(off)
    assert on.anomaly_lines() == off.anomaly_lines() == []
    assert code_on == code_off == 0
    assert strip_ts(lines(on)[-1]) == strip_ts(lines(off)[-1])


def test_not_run_when_day_aborted(tmp_path: Path) -> None:
    w = world(tmp_path, "a", code_for({"today --prepare": [2]}))
    assert run(w, True) == 2
    assert [c for c in w.runner.calls if is_decay(c)] == []


def test_not_run_when_autorun_stopped_at_start(tmp_path: Path) -> None:
    w = world(tmp_path, "a")
    stop = autorun.stop_path(w.cfg.data_dir)
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.write_text("", encoding="utf-8")
    assert run(w, True) == 0
    assert w.runner.calls == []


def test_not_run_when_autorun_stopped_during_races(tmp_path: Path) -> None:
    holder: dict[str, World] = {}

    def script(call: Call):
        if call.cmd == "today --race 04 1":
            stop = autorun.stop_path(holder["w"].cfg.data_dir)
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text("", encoding="utf-8")
        return 0

    w = world(tmp_path, "a", script)
    holder["w"] = w
    assert run(w, True) == 0
    cmds = [c.cmd for c in w.runner.calls]
    assert "decay --update" not in cmds and "weekly --update" not in cmds


def test_not_run_when_stop_placed_during_final_snapshot_wait(tmp_path: Path) -> None:
    """r2：最後のスナップショットの待ちの間に置かれた autorun の STOP でも段は動かない。"""
    holder: dict[str, World] = {}

    def script(call: Call):
        if call.cmd == "weekly --status":  # この後に最後の T-2 の待ち
            stop = autorun.stop_path(holder["w"].cfg.data_dir)
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text("", encoding="utf-8")
        return 0

    w = world(tmp_path, "a", script)
    holder["w"] = w
    run(w, True)
    assert [c for c in w.runner.calls if is_decay(c)] == []
    assert decay_line(w) == []
    assert [c.cmd for c in w.runner.calls][-1] == "weekly --status"  # 最後の T-2 は取らない
