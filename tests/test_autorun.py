"""autorun（当日運用の自動化）のテスト。

偽の runner（呼ばれた CLI 引数と偽の時刻を記録し、決めた終了コードを返し、時計を進める）と
偽の時計だけで動かす。ネットワーク・本物の子プロセスは使わない。bets_log・processed の races は
本物のファイルを置く（合成データ）。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import inspect
import json
import os
import random
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from today_helpers import D, log_row, make_cfg, now_at, place_tables, snapshot_rows, write_log

from boatev import autorun, betslog, cli, fetch, parse, today
from boatev.autorun import ChildResult
from boatev.config import load_config

Y = D - dt.timedelta(days=1)
CONFIG = Path("C:/boatev-test/config.yaml")
CFG_ARGS = ["--config", str(CONFIG)]


# ---------------------------------------------------------------- 偽の時計・runner


class FakeNow:
    """偽の時計。sleep は時計を進めるだけ（on_sleep で STOP を置くなどの副作用を足せる）。"""

    def __init__(self, start: dt.datetime) -> None:
        self.t = start
        self.sleeps: list[float] = []
        self.on_sleep: Callable[[], None] | None = None

    def now(self) -> dt.datetime:
        return self.t

    def sleep(self, sec: float) -> None:
        assert sec >= 0
        self.sleeps.append(sec)
        self.t += dt.timedelta(seconds=sec)
        if self.on_sleep is not None:
            self.on_sleep()


@dataclasses.dataclass
class Call:
    argv: list[str]
    start: dt.datetime
    end: dt.datetime
    timeout: float

    @property
    def cmd(self) -> str:
        """`--config <path>` を除いた引数（例 `today --race 04 1`）。"""
        assert self.argv[-2] == "--config"
        return " ".join(self.argv[:-2])

    @property
    def is_race(self) -> bool:
        return self.argv[:2] == ["today", "--race"]


Script = Callable[[Call], "int | None | tuple[int | None, float]"]


class FakeRunner:
    """script(call) は終了コード（None はタイムアウト）か (コード, 所要秒) を返す既定 0・10 秒"""

    def __init__(self, clock: FakeNow, script: Script | None = None, duration: float = 10) -> None:
        self.clock = clock
        self.script = script
        self.duration = duration
        self.calls: list[Call] = []
        self.overlaps = 0
        self._busy = False

    def __call__(self, argv: list[str], timeout: float) -> ChildResult:
        if self._busy:
            self.overlaps += 1
        self._busy = True
        try:
            call = Call(list(argv), self.clock.t, self.clock.t, timeout)
            self.calls.append(call)
            out = 0 if self.script is None else self.script(call)
            code, dur = out if isinstance(out, tuple) else (out, self.duration)
            self.clock.t += dt.timedelta(seconds=dur)
            call.end = self.clock.t
            return ChildResult(code, f"出力 {call.cmd}\n展示前" if code else f"出力 {call.cmd}")
        finally:
            self._busy = False

    def main_calls(self) -> list[Call]:
        """本判定の子だけ（s25 の週次の子 `weekly …` を除く）。"""
        return [c for c in self.calls if c.argv[0] != "weekly"]

    def weekly_cmds(self) -> list[str]:
        return [c.cmd for c in self.calls if c.argv[0] == "weekly"]

    def cmds(self) -> list[str]:
        return [c.cmd for c in self.main_calls()]

    def races(self) -> list[Call]:
        return [c for c in self.calls if c.is_race]


# ---------------------------------------------------------------- 場面の組み立て


def hm(h: int, m: int = 0) -> dt.time:
    return dt.time(h, m)


def place_races(cfg, races: list[tuple[str, int, dt.time | None]], date: dt.date = D) -> None:
    rows = [
        {
            "race_id": betslog.race_id_of(date, jcd, rno),
            "date": date,
            "jcd": jcd,
            "rno": rno,
            "close_time": ct,
        }
        for jcd, rno, ct in races
    ]
    place_tables(cfg, date, {"races": rows, "entries": [], "results": [], "payouts": []})


def place_prepared(cfg, date: dt.date = D) -> None:
    p = today.prepared_json_path(cfg.data_dir, date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}", encoding="utf-8")


def _snapshots_kw(fn: Callable, snapshots: bool) -> dict:
    """fn が snapshots を受けるときだけ渡す（s26 W3 の前は受けない。True を求めたら赤）。"""
    if "snapshots" in inspect.signature(fn).parameters:
        return {"snapshots": snapshots}
    if snapshots:
        pytest.fail(f"{fn.__name__} に snapshots の引数が無い（s26 W3 の前）")
    return {}


def _decay_kw(fn: Callable, decay: bool) -> dict:
    """fn が decay を受けるときだけ渡す（s28 W3 の前は受けない）。"""
    if "decay" in inspect.signature(fn).parameters:
        return {"decay": decay}
    return {}


class World:
    def __init__(
        self,
        tmp_path: Path,
        *,
        races: list[tuple[str, int, dt.time | None]] | None = None,
        start: tuple[int, int] = (5, 40),
        prepared: bool = True,
        script: Script | None = None,
        duration: float = 10,
        snapshots: bool = False,
        decay: bool = False,
    ) -> None:
        self.cfg = make_cfg(tmp_path)
        if races is not None:
            place_races(self.cfg, races)
        if prepared:
            place_prepared(self.cfg)
        self.clock = FakeNow(now_at(D, *start))
        self.runner = FakeRunner(self.clock, script, duration)
        # 既存のテストは本判定だけの基準（s26 のスナップショットは切る）
        self.snapshots = snapshots
        # 同じく s28 のシャドー採点の段（`decay --update`）も切る（段の有無は test_autorun_decay）
        self.decay = decay

    def run_day(self) -> int:
        return autorun.run_day(
            self.cfg,
            CONFIG,
            runner=self.runner,
            now=self.clock.now,
            sleep=self.clock.sleep,
            **_snapshots_kw(autorun.run_day, self.snapshots),
            **_decay_kw(autorun.run_day, self.decay),
        )

    def run_autorun(self) -> int:
        return autorun.run_autorun(
            self.cfg,
            CONFIG,
            runner=self.runner,
            now=self.clock.now,
            sleep=self.clock.sleep,
            **_snapshots_kw(autorun.run_autorun, self.snapshots),
            **_decay_kw(autorun.run_autorun, self.decay),
        )

    @property
    def log_text(self) -> str:
        return autorun.log_path(self.cfg.data_dir, D).read_text(encoding="utf-8")

    def anomaly_lines(self) -> list[str]:
        return [ln for ln in self.log_text.splitlines() if ln.startswith("[異常]")]

    def jsonl(self) -> list[dict]:
        text = autorun.jsonl_path(self.cfg.data_dir, D).read_text(encoding="utf-8")
        return [json.loads(ln) for ln in text.splitlines()]


def at(h: int, m: int = 0, s: int = 0) -> dt.datetime:
    return now_at(D, h, m) + dt.timedelta(seconds=s)


def code_for(mapping: dict[str, list]) -> Script:
    """cmd ごとに終了コードを順に返す。mapping に無い cmd と使い切った後は 0。"""
    state = {k: list(v) for k, v in mapping.items()}

    def script(call: Call):
        q = state.get(call.cmd)
        return q.pop(0) if q else 0

    return script


# ---------------------------------------------------------------- 子の引数


def test_child_args_forms() -> None:
    c = CONFIG
    assert autorun.child_args("settle", c) == ["today", "--settle", *CFG_ARGS]
    assert autorun.child_args("settle", c, date=Y) == [
        "today",
        "--settle",
        "--date",
        "2026-01-14",
        *CFG_ARGS,
    ]
    assert autorun.child_args("odds", c, date=Y) == [
        "odds",
        "--from",
        "2026-01-14",
        "--to",
        "2026-01-14",
        *CFG_ARGS,
    ]
    assert autorun.child_args("pageparse", c, date=Y)[0] == "pageparse"
    assert autorun.child_args("prepare", c) == ["today", "--prepare", *CFG_ARGS]
    assert autorun.child_args("race", c, jcd="01", rno=1) == [
        "today",
        "--race",
        "01",
        "1",
        *CFG_ARGS,
    ]
    assert autorun.child_args("status", c) == ["today", "--status", *CFG_ARGS]
    with pytest.raises(ValueError):
        autorun.child_args("odds", c)
    with pytest.raises(ValueError):
        autorun.child_args("nope", c)


# ---------------------------------------------------------------- A1 朝の段取り


def test_morning_order_with_yesterday_rows(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    assert w.run_day() == 0
    assert w.runner.cmds() == [
        "today --settle",
        f"odds --from {Y} --to {Y}",
        f"pageparse --from {Y} --to {Y}",
        f"today --settle --date {Y}",
        "today --prepare",
        "today --race 04 1",
        "today --status",
    ]
    # 子は 1 本ずつ（前の終了の後に次を始める）
    for a, b in zip(w.runner.calls, w.runner.calls[1:], strict=False):
        assert b.start >= a.end


def test_morning_skips_final_odds_without_yesterday_rows(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    assert w.run_day() == 0
    assert w.runner.cmds() == [
        "today --settle",
        "today --prepare",
        "today --race 04 1",
        "today --status",
    ]


def test_settle_failure_retried_before_prepare(tmp_path: Path) -> None:
    script = code_for({"today --settle": [1], f"today --settle --date {Y}": [1, 0]})
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False, script=script)
    assert w.run_day() == 0  # 再試行で精算できたので異常なし
    cmds = w.runner.cmds()
    assert cmds[:4] == [
        "today --settle",
        f"today --settle --date {Y}",
        f"today --settle --date {Y}",
        "today --prepare",
    ]
    for a, b in zip(w.runner.calls[:2], w.runner.calls[1:3], strict=True):
        assert b.start - a.end >= dt.timedelta(minutes=10)
    assert w.anomaly_lines() == []


def test_settle_failure_gives_up_after_4_attempts(tmp_path: Path) -> None:
    script = code_for({"today --settle": [1], f"today --settle --date {Y}": [1, 1, 1, 1, 1]})
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False, script=script)
    assert w.run_day() == 1
    cmds = w.runner.cmds()
    assert sum(c.startswith("today --settle") for c in cmds) == autorun.SETTLE_MAX_ATTEMPTS == 4
    assert "today --prepare" in cmds  # それでも進む
    assert len(w.anomaly_lines()) == 1
    assert "精算" in w.anomaly_lines()[0]


def test_prepare_retried_every_10_min_at_most_12(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        races=[("04", 1, hm(12))],
        prepared=False,
        script=code_for({"today --prepare": [1, 1]}),
    )
    assert w.run_day() == 0  # 3 回目で成功
    prep = [c for c in w.runner.calls if c.cmd == "today --prepare"]
    assert len(prep) == 3
    for a, b in zip(prep, prep[1:], strict=False):
        assert b.start - a.end >= autorun.PREPARE_RETRY_GAP

    w2 = World(
        tmp_path / "b",
        races=[("04", 1, hm(12))],
        prepared=False,
        script=code_for({"today --prepare": [1] * 20}),
    )
    w2.run_day()
    assert w2.runner.cmds().count("today --prepare") == autorun.PREPARE_MAX_ATTEMPTS == 12


def test_prepare_gave_up_runs_no_race(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        races=[("04", 1, hm(20))],
        prepared=False,
        script=code_for({"today --prepare": [1] * 20}),
    )
    assert w.run_day() == 1
    assert w.runner.races() == []
    assert w.runner.cmds()[-1] == "today --status"
    assert any("prepare" in ln for ln in w.anomaly_lines())


def test_morning_timeout_treated_as_failure(tmp_path: Path) -> None:
    # settle・odds・prepare のタイムアウトと想定外の終了コードはいずれも失敗扱い
    script = code_for(
        {
            "today --settle": [None],
            f"odds --from {Y} --to {Y}": [None],
            f"today --settle --date {Y}": [7, 0],
            "today --prepare": [None, 0],
        }
    )
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False, script=script)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    assert w.run_day() == 1  # odds の失敗が異常として残る
    cmds = w.runner.cmds()
    assert cmds.count(f"today --settle --date {Y}") == 2  # 7 → 再試行 → 0
    assert f"pageparse --from {Y} --to {Y}" in cmds  # odds が落ちても次へ
    assert cmds.count("today --prepare") == 2
    assert "today --race 04 1" in cmds
    assert len(w.anomaly_lines()) == 1
    assert "odds" in w.anomaly_lines()[0]
    assert any(c.timeout == autorun.CHILD_TIMEOUT_SEC["odds"] for c in w.runner.calls)


# ---------------------------------------------------------------- A2 時刻の規則


def test_first_attempt_at_close_minus_7(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))])
    assert w.run_day() == 0
    (call,) = w.runner.races()
    assert call.start == at(9, 53)
    assert call.argv == ["today", "--race", "04", "1", *CFG_ARGS]
    assert call.timeout == autorun.CHILD_TIMEOUT_SEC["race"] == 300
    assert max(w.clock.sleeps) <= autorun.STOP_POLL_SEC


def test_not_exhibited_retried_until_close_minus_3(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))], script=lambda c: 3 if c.is_race else 0)
    assert w.run_day() == 1  # 展示前のままは異常
    starts = [c.start for c in w.runner.races()]
    assert starts == [at(9, 53), at(9, 54), at(9, 55), at(9, 56), at(9, 57)]
    assert any("展示前" in ln for ln in w.anomaly_lines())


def test_not_exhibited_then_recorded(tmp_path: Path) -> None:
    w = World(
        tmp_path, races=[("04", 1, hm(10))], script=code_for({"today --race 04 1": [3, 3, 0]})
    )
    assert w.run_day() == 0
    assert [c.start for c in w.runner.races()] == [at(9, 53), at(9, 54), at(9, 55)]


@pytest.mark.parametrize(("codes", "n_calls", "exit_code"), [([1, 0], 2, 0), ([1, 1, 0], 2, 1)])
def test_error_retried_once(tmp_path: Path, codes, n_calls, exit_code) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))], script=code_for({"today --race 04 1": codes}))
    assert w.run_day() == exit_code
    starts = [c.start for c in w.runner.races()]
    assert starts == [at(9, 53), at(9, 54)][:n_calls]


def test_timeout_counts_as_error(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))], script=lambda c: (None, 5) if c.is_race else 0)
    assert w.run_day() == 1
    assert len(w.runner.races()) == autorun.MAX_ERROR_ATTEMPTS == 2
    assert any("失敗" in ln and "タイムアウト" in ln for ln in w.anomaly_lines())


def test_races_processed_in_close_order(tmp_path: Path) -> None:
    races = [("20", 2, hm(11, 30)), ("04", 1, hm(10, 0)), ("20", 1, hm(10, 40)), ("04", 2, hm(14))]
    w = World(tmp_path, races=races)
    assert w.run_day() == 0
    assert [c.cmd for c in w.runner.races()] == [
        "today --race 04 1",
        "today --race 20 1",
        "today --race 20 2",
        "today --race 04 2",
    ]


# ---------------------------------------------------------------- A3 二重記録の防止


def test_skips_race_already_in_bets_log(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10)), ("04", 2, hm(10, 30))])
    write_log(w.cfg, [log_row(D, "04", 1)])
    assert w.run_day() == 0
    assert [c.cmd for c in w.runner.races()] == ["today --race 04 2"]
    assert "記録済み 1" in w.log_text


def test_row_appearing_after_not_exhibited_stops_retry(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))])

    def script(call: Call):
        if call.is_race:  # 手動の --race が間に記録した
            write_log(w.cfg, [log_row(D, "04", 1)])
            return 3
        return 0

    w.runner.script = script
    assert w.run_day() == 0
    assert len(w.runner.races()) == 1
    assert "記録済み" in w.log_text


def test_unreadable_bets_log_race_not_attempted(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10)), ("04", 2, hm(11))])
    path = betslog.day_path(w.cfg.data_dir, betslog.TABLE_BETS_LOG, D)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a parquet file")
    assert w.run_day() == 1
    assert w.runner.races() == []
    assert len(w.anomaly_lines()) == 3  # 起動時の 1 行と各レースの 1 行
    assert all("bets_log が読めない" in ln for ln in w.anomaly_lines())


# ---------------------------------------------------------------- A4 並列禁止・HTTP なし・上限


def test_children_run_one_at_a_time(tmp_path: Path) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(10, 1)), ("20", 1, hm(10, 2))]
    w = World(tmp_path, races=races, prepared=False, script=lambda c: 3 if c.is_race else 0)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    w.run_day()
    assert len(w.runner.calls) > 10
    assert w.runner.overlaps == 0  # 呼び出し中に別の呼び出しが入っていない
    for a, b in zip(w.runner.calls, w.runner.calls[1:], strict=False):
        assert b.start >= a.end


def test_autorun_makes_no_http_request(tmp_path: Path, monkeypatch) -> None:
    import requests.sessions

    def boom(*a, **k):
        raise AssertionError("autorun が HTTP を出した")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)
    w = World(tmp_path, races=[("04", 1, hm(10))], prepared=False)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    assert w.run_day() == 0
    assert len(w.runner.main_calls()) == 7


def test_attempts_per_race_bounded(tmp_path: Path) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]
    w = World(tmp_path, races=races, script=lambda c: 3 if c.cmd == "today --race 04 1" else 1)
    w.run_day()
    per = {}
    for c in w.runner.races():
        per[c.cmd] = per.get(c.cmd, 0) + 1
    assert per == {"today --race 04 1": 5, "today --race 04 2": 2}


def test_consecutive_failed_races_stop_the_day(tmp_path: Path) -> None:
    races = [("04", n, hm(9 + n)) for n in range(1, 9)]
    w = World(tmp_path, races=races, script=lambda c: 1 if c.is_race else 0)
    assert w.run_day() == 1
    ran = {c.cmd for c in w.runner.races()}
    assert ran == {f"today --race 04 {n}" for n in range(1, 6)}  # 5 レースで打ち切り
    assert any("打ち切る" in ln for ln in w.anomaly_lines())
    assert w.runner.cmds()[-1] == "today --status"
    assert "未実施 3" in w.log_text


def test_recorded_race_resets_bad_count(tmp_path: Path) -> None:
    races = [("04", n, hm(9 + n)) for n in range(1, 10)]
    # 失敗するレースは 2 回ずつ呼ばれる。1〜4 番は失敗、5 番は記録、6〜9 番は失敗
    script = code_for(
        {
            **{f"today --race 04 {n}": [1, 1] for n in (1, 2, 3, 4, 6, 7, 8, 9)},
            "today --race 04 5": [0],
        }
    )
    w = World(tmp_path, races=races, script=script)
    assert w.run_day() == 1
    assert {c.cmd for c in w.runner.races()} == {f"today --race 04 {n}" for n in range(1, 10)}


# ---------------------------------------------------------------- A5 再起動・遅い起動


def test_morning_skipped_when_prepared_exists(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], start=(9, 0))
    write_log(w.cfg, [log_row(Y, "04", 1)])
    assert w.run_day() == 0
    assert w.runner.cmds() == ["today --race 04 1", "today --status"]


def test_races_past_at_start_not_attempted(tmp_path: Path) -> None:
    races = [("04", 1, hm(9)), ("04", 2, hm(10)), ("04", 3, hm(10, 20)), ("04", 4, hm(12))]
    w = World(tmp_path, races=races, start=(10, 0))
    write_log(w.cfg, [log_row(D, "04", 1)])  # 1 番は記録済みなので異常ではない
    assert w.run_day() == 1
    assert [c.cmd for c in w.runner.races()] == ["today --race 04 3", "today --race 04 4"]
    (line,) = w.anomaly_lines()
    assert "起動前に締切: 1 レース" in line
    assert f"{D:%Y%m%d}0402" in line


def test_falling_behind_marks_missed(tmp_path: Path) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(10, 2))]
    # 1 番の子が 10 分かかり、2 番の最後の試行時刻（9:59）を過ぎる
    w = World(
        tmp_path, races=races, script=lambda c: (0, 600) if c.cmd == "today --race 04 1" else 0
    )
    assert w.run_day() == 1
    assert [c.cmd for c in w.runner.races()] == ["today --race 04 1"]
    assert "時間切れ 1" in w.log_text
    assert any("04" in ln and "間に合わない" in ln for ln in w.anomaly_lines())


# ---------------------------------------------------------------- A6 STOP


def test_stop_file_at_start(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    stop = autorun.stop_path(w.cfg.data_dir)
    stop.parent.mkdir(parents=True)
    stop.write_text("", encoding="utf-8")
    assert w.run_autorun() == 0
    assert w.runner.calls == []
    assert "STOP" in w.log_text


def test_stop_file_during_wait(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))])
    stop = autorun.stop_path(w.cfg.data_dir)

    def put_stop() -> None:
        if len(w.clock.sleeps) == 3:
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text("", encoding="utf-8")

    w.clock.on_sleep = put_stop
    assert w.run_day() == 0
    assert w.runner.calls == []
    assert len(w.clock.sleeps) == 3
    assert max(w.clock.sleeps) <= autorun.STOP_POLL_SEC


def test_stop_file_after_child(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10)), ("04", 2, hm(10, 30))])
    stop = autorun.stop_path(w.cfg.data_dir)

    def script(call: Call):
        stop.parent.mkdir(parents=True, exist_ok=True)
        stop.write_text("", encoding="utf-8")  # 子の実行中に置かれた
        return 0

    w.runner.script = script
    assert w.run_day() == 0
    assert [c.cmd for c in w.runner.races()] == ["today --race 04 1"]  # その子の終了後に止まる


@pytest.mark.parametrize(
    "cmd",
    [
        "today --settle",
        f"odds --from {Y} --to {Y}",
        f"pageparse --from {Y} --to {Y}",
        f"today --settle --date {Y}",
        "today --prepare",
    ],
)
def test_stop_file_during_morning_child(tmp_path: Path, cmd: str) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    stop = autorun.stop_path(w.cfg.data_dir)

    def script(call: Call):
        if call.cmd == cmd:  # 朝の子の実行中に STOP が置かれた
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text("", encoding="utf-8")
        return 0

    w.runner.script = script
    assert w.run_day() == 0
    assert w.runner.cmds()[-1] == cmd  # その子の後には何も起動しない（status も）
    assert "today --status" not in w.runner.cmds()


# ---------------------------------------------------------------- A7 二重起動


def test_second_instance_exits_4(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))])
    lock = autorun.lock_path(w.cfg.data_dir)
    lock.parent.mkdir(parents=True)
    with open(lock, "a+b") as held:
        assert fetch._try_lock(held)
        try:
            assert w.run_autorun() == 4
        finally:
            fetch._unlock(held)
    assert w.runner.calls == []
    assert len(w.anomaly_lines()) == 1
    # ロックが空けば普通に動く
    assert w.run_autorun() == 0


# ---------------------------------------------------------------- A8 ログと終了コード


def test_log_and_jsonl_written(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))], script=code_for({"today --race 04 1": [3, 0]}))
    assert w.run_autorun() == 0
    text = w.log_text
    assert "開始 race: boatev today --race 04 1" in text
    assert "終了 race: 終了コード 3" in text
    assert "    出力 today --race 04 1" in text  # 子の出力はインデントして入る
    assert "まとめ:" in text and "記録 1" in text and "異常 0 行" in text
    rows = w.jsonl()
    races = [r for r in rows if r["kind"] == "race"]
    assert [(r["race_id"], r["attempt"], r["exit_code"]) for r in races] == [
        (f"{D:%Y%m%d}0401", 1, 3),
        (f"{D:%Y%m%d}0401", 2, 0),
    ]
    assert races[0]["ts"].startswith("2026-01-15T09:53:00")
    main = [r["kind"] for r in rows if r["kind"] not in ("race_outcome", "weekly", "weekly_status")]
    assert main[-1] == "status"
    assert all(
        {"ts", "kind", "attempt", "exit_code", "elapsed_sec", "argv"} <= set(r)
        for r in rows
        if r["kind"] != "race_outcome"
    )
    # 2 回目の autorun は追記する
    w.run_autorun()
    assert w.log_text.startswith(text)


def test_exit_code_0_when_all_recorded(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10)), ("04", 2, hm(11))])
    assert w.run_autorun() == 0
    assert w.anomaly_lines() == []


def test_exit_code_1_when_anomaly(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        races=[("04", 1, hm(10)), ("04", 2, hm(11))],
        script=code_for({"today --race 04 1": [3] * 5}),
    )
    assert w.run_autorun() == 1
    lines = w.anomaly_lines()
    assert len(lines) == 1 and "04" in lines[0]
    assert "まとめ:" in w.log_text and "異常 1 行" in w.log_text


@pytest.mark.parametrize("cmd", ["today --race 04 1", "today --prepare", "today --settle"])
def test_child_exit_2_stops_the_day(tmp_path: Path, cmd: str) -> None:
    w = World(
        tmp_path,
        races=[("04", 1, hm(10)), ("04", 2, hm(11))],
        prepared=False,
        script=code_for({cmd: [2]}),
    )
    assert w.run_autorun() == 2
    assert w.runner.cmds().count(cmd) == 1
    if cmd == "today --race 04 1":
        assert "today --race 04 2" not in w.runner.cmds()
    else:
        assert w.runner.races() == []
    assert "today --status" not in w.runner.cmds()
    assert any("終了コード 2" in ln for ln in w.anomaly_lines())


def test_status_runs_at_end(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))])
    assert w.run_day() == 0
    assert w.runner.main_calls()[-1].argv == ["today", "--status", *CFG_ARGS]
    assert w.runner.main_calls()[-1].timeout == autorun.CHILD_TIMEOUT_SEC["status"]
    assert "出力 today --status" in w.log_text


@pytest.mark.parametrize("how", ["missing", "corrupt", "empty"])
def test_unreadable_races_anomaly(tmp_path: Path, how: str) -> None:
    w = World(tmp_path, races=None if how == "missing" else [])
    if how == "corrupt":
        p = parse._dest(w.cfg.data_dir, "races", D)
        p.write_bytes(b"not a parquet file")
    assert w.run_day() == 1
    assert w.runner.races() == []
    assert w.runner.cmds() == ["today --status"]
    (line,) = w.anomaly_lines()
    assert "races" in line


# ---------------------------------------------------------------- A17 内部エラー


def test_unreadable_bets_log_at_start_logged(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(9)), ("04", 2, hm(12))], start=(10, 0))
    path = betslog.day_path(w.cfg.data_dir, betslog.TABLE_BETS_LOG, D)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a parquet file")
    assert w.run_day() == 1
    lines = w.anomaly_lines()
    assert any("起動時に bets_log が読めない" in ln for ln in lines)
    assert any("起動前に締切: 1 レース" in ln for ln in lines)  # 今の扱いのまま


def test_race_outcomes_written_to_jsonl(tmp_path: Path) -> None:
    races = [
        ("04", 1, hm(9)),
        ("04", 2, hm(10)),
        ("04", 3, hm(11)),
        ("04", 4, hm(12)),
        ("04", 5, None),
    ]
    script = code_for({"today --race 04 2": [3] * 5, "today --race 04 3": [1, 1]})
    w = World(tmp_path, races=races, start=(9, 30), script=script)
    write_log(w.cfg, [log_row(D, "04", 1)])
    assert w.run_day() == 1
    out = {r["race_id"]: r for r in w.jsonl() if r["kind"] == "race_outcome"}
    got = {k[-2:]: (v["outcome"], v["attempts"], v["close"]) for k, v in out.items()}
    assert got == {
        "01": ("existing", 0, "09:00"),
        "02": ("not_exhibited", 5, "10:00"),
        "03": ("failed", 2, "11:00"),
        "04": ("recorded", 1, "12:00"),
        "05": ("no_close_time", 0, None),
    }
    assert sum(r["kind"] == "race" for r in w.jsonl()) == 8  # 試行ごとの行はそのまま


@pytest.mark.parametrize("code", [7, 130])
def test_unexpected_race_exit_code_treated_as_error(tmp_path: Path, code: int) -> None:
    w = World(
        tmp_path, races=[("04", 1, hm(10))], script=code_for({"today --race 04 1": [code, 0]})
    )
    assert w.run_day() == 0  # 1 回だけ再試行して記録できた
    assert [c.start for c in w.runner.races()] == [at(9, 53), at(9, 54)]
    w2 = World(tmp_path / "b", races=[("04", 1, hm(10))], script=lambda c: code if c.is_race else 0)
    assert w2.run_day() == 1
    assert len(w2.runner.races()) == 2
    assert any("失敗" in ln and f"終了コード {code}" in ln for ln in w2.anomaly_lines())


def test_child_config_path_is_absolute(tmp_path: Path, monkeypatch) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10))])
    (tmp_path / "rel").mkdir()
    monkeypatch.chdir(tmp_path / "rel")
    rel = Path("..") / "config.yaml"
    assert not rel.is_absolute()
    autorun.run_day(w.cfg, rel, runner=w.runner, now=w.clock.now, sleep=w.clock.sleep)
    expected = str((tmp_path / "config.yaml").resolve())
    assert w.runner.calls
    for c in w.runner.calls:
        assert c.argv[-2:] == ["--config", expected]
        assert Path(c.argv[-1]).is_absolute()


def test_exception_in_one_race_does_not_stop_others(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(10)), ("04", 2, hm(11))])

    def script(call: Call):
        if call.cmd == "today --race 04 1":
            raise RuntimeError("子の起動に失敗")
        return 0

    w.runner.script = script
    assert w.run_day() == 1
    assert [c.cmd for c in w.runner.races()] == ["today --race 04 1", "today --race 04 2"]
    text = w.log_text
    assert "RuntimeError: 子の起動に失敗" in text and "Traceback" in text
    assert any("内部エラー" in ln for ln in w.anomaly_lines())


def test_unexpected_exception_logged_exit_5(tmp_path: Path) -> None:
    def script(call: Call):
        if call.cmd == "today --status":
            raise RuntimeError("想定外")
        return 0

    w = World(tmp_path, races=[("04", 1, hm(9))], start=(12, 0), script=script)
    assert w.run_autorun() == 5
    text = w.log_text
    assert "[異常]" in text and "内部エラー" in text and "RuntimeError: 想定外" in text


def test_crash_file_when_log_dir_unwritable(tmp_path: Path, monkeypatch) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))])
    adir = autorun.autorun_dir(w.cfg.data_dir)
    adir.write_text("ディレクトリの場所にファイル", encoding="utf-8")
    tmp = tmp_path / "systmp"
    tmp.mkdir()
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp))
    assert w.run_autorun() == 5
    (crash,) = tmp.glob("boatev-autorun-crash-20260115-054000.txt")
    assert "内部エラー" in crash.read_text(encoding="utf-8")
    assert w.runner.calls == []


def test_keyboard_interrupt_exits_130(tmp_path: Path) -> None:
    def script(call: Call):
        raise KeyboardInterrupt

    w = World(tmp_path, races=[("04", 1, hm(10))], script=script)
    assert w.run_autorun() == 130
    assert "中断" in w.log_text


# ---------------------------------------------------------------- W2：CLI・--plan・本物の子


def write_config(tmp_path: Path, role: str = "exec") -> Path:
    """config.example.yaml を元に、role と data_dir 以下を tmp に向けた config.yaml を書く。"""
    text = (Path(__file__).resolve().parent.parent / "config.example.yaml").read_text(
        encoding="utf-8"
    )
    text = text.replace("role: dev", f"role: {role}")
    for key in ("data", "models", "reports"):
        text = text.replace(f"{key}_dir: {key}", f"{key}_dir: {(tmp_path / key).as_posix()}")
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def test_cli_autorun_requires_exec(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg_path = write_config(tmp_path, role="dev")
    before = _files(tmp_path)

    def boom(*a, **k):
        raise AssertionError("子を起動してはいけない")

    monkeypatch.setattr("subprocess.run", boom)
    monkeypatch.setattr("subprocess.Popen", boom)
    assert cli.main(["autorun", "--config", str(cfg_path)]) == 2
    assert _files(tmp_path) == before
    assert not (tmp_path / "data").exists()
    assert "exec" in capsys.readouterr().err


def test_plan_prints_schedule_without_side_effects(tmp_path: Path, monkeypatch, capsys) -> None:
    import requests.sessions

    cfg_path = write_config(tmp_path, role="dev")  # どの role でも可
    cfg = load_config(cfg_path)
    place_races(
        cfg,
        [("04", 2, hm(10, 30)), ("20", 1, hm(9, 5)), ("04", 1, hm(9, 0)), ("20", 3, None)],
    )
    place_prepared(cfg)

    def boom(*a, **k):
        raise AssertionError("副作用は出さない")

    monkeypatch.setattr(requests.sessions.Session, "request", boom)
    monkeypatch.setattr("subprocess.run", boom)
    monkeypatch.setattr("subprocess.Popen", boom)
    monkeypatch.setattr(autorun, "subprocess_runner", boom)

    now = now_at(D, 6, 0)
    before = _files(tmp_path)
    assert autorun.run_plan(cfg, now=lambda: now) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"boatev autorun --plan：{D}（2 場 4 R、準備 済み、STOP なし）"
    assert lines[1:] == [
        "初回 08:53／締切 09:00　04 平和島 1R",
        "初回 08:58／締切 09:05　20 若松 1R",
        "初回 10:23／締切 10:30　04 平和島 2R",
        "初回 なし／締切なし　20 若松 3R",
    ]
    assert _files(tmp_path) == before

    # STOP ありと準備なし
    stop = autorun.stop_path(cfg.data_dir)
    stop.parent.mkdir(parents=True)
    stop.write_text("", encoding="utf-8")
    today.prepared_json_path(cfg.data_dir, D).unlink()
    before = _files(tmp_path)
    assert autorun.run_plan(cfg, now=lambda: now) == 0
    assert "準備 未、STOP あり" in capsys.readouterr().out.splitlines()[0]
    assert _files(tmp_path) == before


def test_plan_without_races_and_via_cli(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg_path = write_config(tmp_path, role="dev")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("子を起動した"))
    assert cli.main(["autorun", "--plan", "--config", str(cfg_path)]) == 0
    out = capsys.readouterr().out
    assert "番組表が未取得（--prepare の前）" in out
    assert "準備 未、STOP なし" in out
    assert not (tmp_path / "data").exists()


def test_plan_unreadable_races_exits_1(tmp_path: Path, capsys) -> None:
    cfg = load_config(write_config(tmp_path))
    place_races(cfg, [("04", 1, hm(9))])
    parse._dest(cfg.data_dir, "races", D).write_bytes(b"not a parquet file")
    assert autorun.run_plan(cfg, now=lambda: now_at(D, 6, 0)) == 1
    assert "races が読めない" in capsys.readouterr().out


def test_subprocess_runner_real_child_utf8(tmp_path: Path) -> None:
    runner = autorun.subprocess_runner(
        cwd=tmp_path,
        python=sys.executable,
        prefix=("-c", "import sys; print('展示前'); print('異常', file=sys.stderr); sys.exit(3)"),
    )
    res = runner([], 30)
    assert res.exit_code == 3
    assert "展示前" in res.output and "異常" in res.output


def test_subprocess_runner_passes_args_and_cwd(tmp_path: Path) -> None:
    runner = autorun.subprocess_runner(
        cwd=tmp_path,
        python=sys.executable,
        prefix=(
            "-c",
            "import os, sys; print(os.getcwd(), sys.argv[1:], os.environ['PYTHONIOENCODING'])",
        ),
    )
    res = runner(["a", "--config", "x"], 30)
    assert res.exit_code == 0
    assert str(tmp_path.resolve()).lower() in res.output.lower()
    assert "['a', '--config', 'x']" in res.output and "utf-8" in res.output


def test_subprocess_runner_start_failure_is_exit_1(tmp_path: Path) -> None:
    runner = autorun.subprocess_runner(cwd=tmp_path, python=tmp_path / "no-such-python.exe")
    res = runner(["today", "--status"], 5)
    assert res.exit_code == 1
    assert "起動できない" in res.output


def test_subprocess_runner_timeout(tmp_path: Path) -> None:
    runner = autorun.subprocess_runner(
        cwd=tmp_path,
        python=sys.executable,
        prefix=("-c", "import time; print('途中', flush=True); time.sleep(5)"),
    )
    t0 = time.monotonic()
    res = runner([], 0.5)
    assert time.monotonic() - t0 < 4
    assert res.exit_code is None
    assert "タイムアウト" in res.output


def test_subprocess_runner_waits_for_child(tmp_path: Path) -> None:
    marker = tmp_path / "done.txt"
    runner = autorun.subprocess_runner(
        cwd=tmp_path,
        python=sys.executable,
        prefix=(
            "-c",
            "import sys, time; time.sleep(1); open(sys.argv[1], 'w').write('x')",
        ),
    )
    res = runner([str(marker)], 30)
    assert res.exit_code == 0
    assert marker.exists()  # 戻った時点で子は終わっている（1 本ずつの本当の担保）


def test_child_python_prefers_console_python(tmp_path: Path) -> None:
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    assert autorun.child_python(tmp_path / "pythonw.exe") == str(tmp_path / "python.exe")
    other = tmp_path / "sub"
    other.mkdir()
    (other / "PythonW.EXE").write_bytes(b"")
    assert autorun.child_python(other / "PythonW.EXE") == str(
        other / "PythonW.EXE"
    )  # python.exe 無し
    (other / "python.exe").write_bytes(b"")
    assert autorun.child_python(other / "PythonW.EXE") == str(other / "python.exe")
    assert autorun.child_python(tmp_path / "python.exe") == str(tmp_path / "python.exe")


def test_child_python_default_uses_sys_executable(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "pythonw.exe"))
    assert autorun.child_python() == str(tmp_path / "python.exe")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    assert autorun.child_python() == str(tmp_path / "python.exe")


def test_child_argvs_accepted_by_cli_parser() -> None:
    parser = cli.build_parser()
    c = CONFIG

    def parse_(args: list[str]):
        ns, unknown = parser.parse_known_args(args)
        assert unknown == [], args
        assert ns.config == c
        return ns

    ns = parse_(autorun.child_args("settle", c))
    assert (ns.command, ns.settle, ns.date) == ("today", True, None)
    ns = parse_(autorun.child_args("settle", c, date=Y))
    assert (ns.command, ns.settle, ns.date) == ("today", True, Y)
    for kind in ("odds", "pageparse"):
        ns = parse_(autorun.child_args(kind, c, date=Y))
        assert (ns.command, ns.start, ns.end) == (kind, Y, Y)
    ns = parse_(autorun.child_args("prepare", c))
    assert (ns.command, ns.prepare) == ("today", True)
    ns = parse_(autorun.child_args("race", c, jcd="04", rno=7))
    assert (ns.command, ns.race) == ("today", ["04", "7"])
    ns = parse_(autorun.child_args("status", c))
    assert (ns.command, ns.status) == ("today", True)


def test_run_day_with_real_children(tmp_path: Path, monkeypatch) -> None:
    # 子（python -m boatev）が、editable install の対応先でなく試験対象のツリーのコードを読む
    root = str(Path(__file__).resolve().parent.parent)
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")]))
    )
    cfg_path = write_config(tmp_path)
    cfg = load_config(cfg_path)
    day = dt.datetime.now(today.JST).date()  # 子の today --status は本物の時計で動く
    place_races(cfg, [("04", 1, hm(9)), ("20", 2, hm(10))], date=day)
    place_prepared(cfg, day)  # 朝の段取りは飛ぶ
    late = dt.datetime(day.year, day.month, day.day, 23, 30, tzinfo=today.JST)
    runner = autorun.subprocess_runner(cwd=cfg_path.parent)
    code = autorun.run_day(cfg, cfg_path, runner=runner, now=lambda: late, sleep=lambda s: None)
    assert code == 1
    log = autorun.log_path(cfg.data_dir, day).read_text(encoding="utf-8")
    assert "起動前に締切" in log
    assert "終了 status: 終了コード 0" in log
    assert "終了 weekly: 終了コード 0" in log and "終了 weekly_status: 終了コード 0" in log
    assert "bets_log 0 行" in log
    assert "today --race" not in log.replace("開始 race", "")
    assert not today.today_dir(cfg.data_dir).joinpath("bets_log").exists()


def test_subprocess_runner_run_arguments(tmp_path: Path, monkeypatch) -> None:
    import subprocess

    seen: dict = {}

    def fake_run(argv, **kw):
        seen["argv"] = argv
        seen.update(kw)
        return subprocess.CompletedProcess(argv, 0, stdout=b"ok", stderr=None)

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = autorun.subprocess_runner(cwd=tmp_path, python="py.exe")
    res = runner(["today", "--status"], 12)
    assert res == ChildResult(0, "ok")
    assert seen["argv"] == ["py.exe", "-m", "boatev", "today", "--status"]
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["stdout"] == subprocess.PIPE
    assert seen["stderr"] == subprocess.STDOUT
    assert seen["timeout"] == 12
    assert seen["cwd"] == str(tmp_path)
    assert seen["env"]["PYTHONIOENCODING"] == "utf-8"
    assert not seen.get("text") and not seen.get("encoding")  # バイトで受ける
    if sys.platform == "win32":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW
    else:
        assert "creationflags" not in seen

    monkeypatch.setattr(sys, "platform", "linux")
    seen.clear()
    runner(["x"], 1)
    assert "creationflags" not in seen


def test_subprocess_runner_replaces_invalid_utf8(tmp_path: Path) -> None:
    runner = autorun.subprocess_runner(
        cwd=tmp_path,
        python=sys.executable,
        prefix=("-c", r"import sys; sys.stdout.buffer.write(b'a\xff\xfeb'); sys.exit(4)"),
    )
    res = runner([], 30)
    assert res.exit_code == 4
    assert "�" in res.output and res.output.startswith("a") and "b" in res.output


def test_cli_autorun_exec_wiring(tmp_path: Path, monkeypatch) -> None:
    cfg_path = write_config(tmp_path, role="exec")
    got: dict = {}

    def fake_run_autorun(cfg, config_path, *, runner, **kw):
        got.update(cfg=cfg, config_path=config_path, runner=runner)
        return 0

    def fake_runner_factory(*, cwd, **kw):
        got["cwd"] = cwd
        return "RUNNER"

    monkeypatch.setattr(autorun, "run_autorun", fake_run_autorun)
    monkeypatch.setattr(autorun, "subprocess_runner", fake_runner_factory)
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("子を起動した"))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["autorun", "--config", "config.yaml"]) == 0
    assert got["config_path"] == cfg_path.resolve() and got["config_path"].is_absolute()
    assert Path(got["cwd"]) == cfg_path.resolve().parent
    assert got["runner"] == "RUNNER"
    assert got["cfg"].role == "exec"


# ---------------------------------------------------------------- s25 週次の段（A16〜A18）


def _weekly_calls(runner: FakeRunner) -> list[Call]:
    return [c for c in runner.calls if c.argv[0] == "weekly"]


def _main_calls(runner: FakeRunner) -> list[Call]:
    return [c for c in runner.calls if c.argv[0] != "weekly"]


def _weekly_stop(cfg) -> Path:
    return Path(cfg.data_dir) / "today" / "weekly" / "STOP"


def test_weekly_steps_at_end_of_day(tmp_path: Path) -> None:
    assert (autorun.KIND_WEEKLY, autorun.KIND_WEEKLY_STATUS) == ("weekly", "weekly_status")
    assert autorun.child_args("weekly", CONFIG) == ["weekly", "--update", *CFG_ARGS]
    assert autorun.child_args("weekly_status", CONFIG) == ["weekly", "--status", *CFG_ARGS]
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    assert w.run_day() == 0
    assert [c.cmd for c in w.runner.calls] == [
        "today --settle",
        f"odds --from {Y} --to {Y}",
        f"pageparse --from {Y} --to {Y}",
        f"today --settle --date {Y}",
        "today --prepare",
        "today --race 04 1",
        "today --status",
        "weekly --update",
        "weekly --status",
    ]
    upd, st = _weekly_calls(w.runner)
    assert (upd.timeout, st.timeout) == (600, 300)
    for a, b in zip(w.runner.calls, w.runner.calls[1:], strict=False):
        assert b.start >= a.end  # 1 本ずつ
    text = w.log_text
    assert "終了 weekly: 終了コード 0" in text
    assert "終了 weekly_status: 終了コード 0" in text
    assert text.index("開始 weekly_status") < text.index("まとめ:")
    assert w.anomaly_lines() == []


def _main_timeline(w: World) -> list[tuple[str, dt.datetime, dt.datetime]]:
    return [(c.cmd, c.start, c.end) for c in _main_calls(w.runner)]


@pytest.mark.parametrize(
    "outcome",
    [
        pytest.param(1, id="exit-1"),
        pytest.param(2, id="exit-2"),
        pytest.param((None, 600), id="timeout"),
    ],
)
def test_weekly_failure_does_not_touch_main_steps(tmp_path: Path, outcome) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]

    def make(sub: str, script: Script | None) -> World:
        w = World(tmp_path / sub, races=races, prepared=False, script=script)
        write_log(w.cfg, [log_row(Y, "04", 1)])
        return w

    ok = make("ok", None)
    assert ok.run_day() == 0

    def script(call: Call):
        return outcome if call.cmd == "weekly --update" else 0

    ng = make("ng", script)
    assert ng.run_day() == 1  # 異常あり（打ち切りの 2 にしない）
    # 本判定の子の順序と時刻は、週次が成功する場合と同じ
    assert _main_timeline(ng) == _main_timeline(ok)
    assert "today --status" in [c.cmd for c in _main_calls(ng.runner)]
    # --update が失敗しても --status は動く
    assert [c.cmd for c in _weekly_calls(ng.runner)] == ["weekly --update", "weekly --status"]
    (line,) = ng.anomaly_lines()
    assert "週次" in line and "weekly --update" in line and "本判定には影響しない" in line
    assert "まとめ:" in ng.log_text


def test_weekly_stop_file_skips_weekly_only(tmp_path: Path) -> None:
    w = World(tmp_path, races=[("04", 1, hm(12))], prepared=False)
    write_log(w.cfg, [log_row(Y, "04", 1)])
    stop = _weekly_stop(w.cfg)
    stop.parent.mkdir(parents=True)
    stop.write_text("", encoding="utf-8")
    assert w.run_autorun() == 0
    assert _weekly_calls(w.runner) == []
    assert [c.cmd for c in w.runner.calls][-2:] == ["today --race 04 1", "today --status"]
    assert f"週次は止めてある: {stop}" in w.log_text
    assert w.anomaly_lines() == []


def test_weekly_not_run_when_day_aborted(tmp_path: Path) -> None:
    w = World(
        tmp_path,
        races=[("04", 1, hm(10))],
        prepared=False,
        script=code_for({"today --prepare": [2]}),
    )
    assert w.run_autorun() == 2
    assert w.runner.weekly_cmds() == []


# ---------------------------------------------------------------- s26 スナップショット（T-10・T-2）
# 基準は .claude/loop/s26-odds-decay-recording/plan.md の C4〜C7・C9（2.5 の規則 1〜9）。
# 本判定の子（引数・開始時刻・終了コード）・status と週次の時刻・異常の行・終了コード・最後の行は、
# スナップショットを切った世界（既存のテストの World の既定）と同じであること


def _shadow():
    import importlib

    try:
        return importlib.import_module("boatev.shadow")
    except ImportError:
        pytest.fail("boatev.shadow が無い（s26 W1 の前）")


SNAP_LEAD = {"T-10": dt.timedelta(minutes=10), "T-2": dt.timedelta(minutes=2)}
SNAP_WINDOW = {"T-10": dt.timedelta(seconds=120), "T-2": dt.timedelta(seconds=60)}
SNAP_GUARD = dt.timedelta(seconds=40)
SNAP_TIMEOUT = 35


def is_snap(c: Call) -> bool:
    return c.argv[:2] == ["today", "--snapshot"]


def snap_calls(w: World) -> list[Call]:
    return [c for c in w.runner.calls if is_snap(c)]


def judge_timeline(w: World) -> list[tuple[str, dt.datetime, dt.datetime, float]]:
    """スナップショット以外の子（朝の段・本判定・status・週次）の引数・時刻・上限。"""
    return [(c.cmd, c.start, c.end, c.timeout) for c in w.runner.calls if not is_snap(c)]


def strip_ts(line: str) -> str:
    return re.sub(r"^(\[異常\] )?\d\d:\d\d:\d\d ", r"\1", line)


def last_line(w: World) -> str:
    return strip_ts(w.log_text.splitlines()[-1])


def snap_key(c: Call) -> tuple[str, int, str]:
    return c.argv[2], int(c.argv[3]), c.argv[4]


def snap_rows_by_key(w: World) -> dict[tuple[str, str], list[dict]]:
    out: dict[tuple[str, str], list[dict]] = {}
    for r in _shadow().read_day(w.cfg.data_dir, "snapshots", D):
        out.setdefault((r["race_id"], r["label"]), []).append(r)
    return out


@dataclasses.dataclass
class Scene:
    """on/off を比べる 1 場面。main・snap は (cmd, n 回目) → 終了コードか (コード, 秒)。"""

    races: list[tuple[str, int, dt.time | None]]
    start: tuple[int, int] = (5, 40)
    prepared: bool = True
    yesterday: bool = False
    main: Callable[[str, int], object] | None = None
    snap: Callable[[str, int], object] | None = None
    stop_at: dt.datetime | None = None  # この時刻に autorun の STOP を置く（子の最中なら子の中で）
    stop_in_snap: str | None = None  # on ではこのスナップショットの子の最中に STOP、off は同じ時刻
    duration: float = 10


def by_cmd(mapping: dict[str, list]) -> Callable[[str, int], object]:
    def f(cmd: str, n: int):
        q = mapping.get(cmd)
        return q[n] if q is not None and n < len(q) else 0

    return f


def scene_world(tmp_path: Path, scene: Scene, snapshots: bool, stop_at=None) -> World:
    w = World(
        tmp_path / ("on" if snapshots else "off"),
        races=scene.races,
        start=scene.start,
        prepared=scene.prepared,
        duration=scene.duration,
        snapshots=snapshots,
    )
    if scene.yesterday:
        write_log(w.cfg, [log_row(Y, "04", 1)])
    stop = autorun.stop_path(w.cfg.data_dir)
    counts: dict[str, int] = {}
    w.stop_placed = None  # type: ignore[attr-defined]

    def place() -> None:
        if w.stop_placed is None:  # type: ignore[attr-defined]
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text("", encoding="utf-8")
            w.stop_placed = w.clock.t  # type: ignore[attr-defined]

    def script(call: Call):
        n = counts.get(call.cmd, 0)
        counts[call.cmd] = n + 1
        fn = scene.snap if is_snap(call) else scene.main
        out = 0 if fn is None else fn(call.cmd, n)
        code, dur = out if isinstance(out, tuple) else (out, scene.duration)
        if snapshots and scene.stop_in_snap == call.cmd:
            place()
        if stop_at is not None and call.start <= stop_at <= call.start + dt.timedelta(seconds=dur):
            place()  # 子の実行中に置かれた
        return code, dur

    def on_sleep() -> None:
        if stop_at is not None and w.clock.t >= stop_at:
            place()

    w.runner.script = script
    w.clock.on_sleep = on_sleep
    return w


def run_on_off(tmp_path: Path, scene: Scene) -> tuple[World, int, World, int]:
    """同じ台本で on（スナップショットあり）と off を回す。on を先に回す（stop_in_snap の時刻）。"""
    on = scene_world(tmp_path, scene, True, scene.stop_at)
    code_on = on.run_autorun()
    stop_at = scene.stop_at
    if scene.stop_in_snap is not None:
        assert on.stop_placed is not None, "STOP を置く子が動いていない"  # type: ignore[attr-defined]
        stop_at = on.stop_placed  # type: ignore[attr-defined]
    off = scene_world(tmp_path, scene, False, stop_at)
    code_off = off.run_autorun()
    return off, code_off, on, code_on


def assert_main_unchanged(off: World, code_off: int, on: World, code_on: int) -> None:
    assert snap_calls(off) == []
    assert judge_timeline(on) == judge_timeline(off)
    assert on.anomaly_lines() == off.anomaly_lines()
    assert code_on == code_off
    assert last_line(on) == last_line(off)


def assert_snapshot_rules(on: World, races) -> None:
    """子は 1 本ずつ・窓の中で始まる・次の本判定の開始まで 40 秒以上・(レース, ラベル) に 1 回。"""
    closes = {
        (j, r): dt.datetime.combine(D, ct, tzinfo=today.JST) for j, r, ct in races if ct is not None
    }
    calls = on.runner.calls
    assert on.runner.overlaps == 0
    for a, b in zip(calls, calls[1:], strict=False):
        assert b.start >= a.end
    seen = set()
    for i, c in enumerate(calls):
        if not is_snap(c):
            continue
        jcd, rno, label = snap_key(c)
        assert (jcd, rno, label) not in seen
        seen.add((jcd, rno, label))
        assert c.argv == ["today", "--snapshot", jcd, str(rno), label, *CFG_ARGS]
        assert c.timeout == SNAP_TIMEOUT
        ws = closes[(jcd, rno)] - SNAP_LEAD[label]
        assert ws <= c.start <= ws + SNAP_WINDOW[label], (c.cmd, c.start)
        nxt = next((d for d in calls[i + 1 :] if d.is_race), None)
        if nxt is not None:
            assert nxt.start - c.start >= SNAP_GUARD, (c.cmd, c.start, nxt.cmd, nxt.start)
    placed = getattr(on, "stop_placed", None)
    if placed is not None:  # STOP の後はスナップショットの子を起動しない
        assert all(c.start <= placed for c in snap_calls(on))


def test_snapshot_constants_and_child_args() -> None:
    assert autorun.KIND_SNAPSHOT == "snapshot"
    assert autorun.CHILD_TIMEOUT_SEC["snapshot"] == SNAP_TIMEOUT
    assert autorun.SNAPSHOT_WINDOW == SNAP_WINDOW
    assert autorun.SNAPSHOT_GUARD == SNAP_GUARD
    assert autorun.child_args("snapshot", CONFIG, jcd="04", rno=7, label="T-10") == [
        "today",
        "--snapshot",
        "04",
        "7",
        "T-10",
        *CFG_ARGS,
    ]
    ns, unknown = cli.build_parser().parse_known_args(
        autorun.child_args("snapshot", CONFIG, jcd="20", rno=12, label="T-2")
    )
    assert unknown == []
    assert (ns.command, ns.snapshot, ns.config) == ("today", ["20", "12", "T-2"], CONFIG)


def test_snapshots_on_by_default() -> None:
    for fn in (autorun.run_day, autorun.run_autorun):
        assert inspect.signature(fn).parameters["snapshots"].default is True


def test_decay_on_by_default() -> None:
    """s28：本番の CLI は decay を渡さないので、run_day・run_autorun の既定で段が動く。"""
    for fn in (autorun.run_day, autorun.run_autorun):
        assert inspect.signature(fn).parameters["decay"].default is True


def _decay_end_of_day(w: World) -> None:
    cmds = [c.cmd for c in w.runner.calls]
    assert cmds.count("decay --update") == 1
    assert cmds[-4:] == [
        "weekly --update",
        "weekly --status",
        "today --snapshot 04 2 T-2",
        "decay --update",
    ]
    assert w.anomaly_lines() == []
    assert strip_ts(w.log_text.splitlines()[-1]).startswith("まとめ:")


def test_decay_runs_from_run_autorun(tmp_path: Path) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]
    w = World(tmp_path / "w", races=races, snapshots=True, decay=True)
    assert w.run_autorun() == 0
    _decay_end_of_day(w)
    # CLI と同じ形（snapshots・decay を渡さない）でも段が動く
    cli_like = World(tmp_path / "cli", races=races)
    code = autorun.run_autorun(
        cli_like.cfg,
        CONFIG,
        runner=cli_like.runner,
        now=cli_like.clock.now,
        sleep=cli_like.clock.sleep,
    )
    assert code == 0
    _decay_end_of_day(cli_like)


def test_snapshot_children_around_main_judgement(tmp_path: Path) -> None:
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]
    off, code_off, on, code_on = run_on_off(tmp_path, Scene(races))
    assert code_on == code_off == 0
    assert [c.cmd for c in on.runner.calls] == [
        "today --snapshot 04 1 T-10",
        "today --race 04 1",
        "today --snapshot 04 1 T-2",
        "today --snapshot 04 2 T-10",
        "today --race 04 2",
        "today --status",
        "weekly --update",
        "weekly --status",
        "today --snapshot 04 2 T-2",  # 一日の最後の T-2 は status・週次の後
    ]
    assert_main_unchanged(off, code_off, on, code_on)
    assert_snapshot_rules(on, races)
    lines = on.log_text.splitlines()
    assert strip_ts(lines[-1]).startswith("まとめ:")
    assert "スナップショット" in lines[-2]
    snaps = [r for r in on.jsonl() if r["kind"] == "snapshot"]
    assert [(r["race_id"], r["exit_code"]) for r in snaps] == [
        (f"{D:%Y%m%d}0401", 0),
        (f"{D:%Y%m%d}0401", 0),
        (f"{D:%Y%m%d}0402", 0),
        (f"{D:%Y%m%d}0402", 0),
    ]
    assert on.anomaly_lines() == []


# -- 決まった場面と乱数の台本で on/off を比べる（C6）


def _fixed_scenes() -> dict[str, Scene]:
    two = [("04", 1, hm(10)), ("04", 2, hm(11))]
    return {
        "dense": Scene(
            [
                ("04", 1, hm(10)),
                ("20", 1, hm(10, 1)),
                ("04", 2, hm(10, 2)),
                ("20", 2, hm(10, 4)),
                ("04", 3, hm(10, 5)),
            ],
            duration=20,
        ),
        "not-exhibited-retry": Scene(two, main=by_cmd({"today --race 04 1": [3, 3, 0]})),
        "failed": Scene(two, main=by_cmd({"today --race 04 1": [1, 1]})),
        "race-timeout": Scene(two, main=by_cmd({"today --race 04 1": [(None, 300), 0]})),
        "child-exit-2": Scene(two, main=by_cmd({"today --race 04 1": [2]})),
        "five-bad": Scene(
            [("04", n, hm(9 + n)) for n in range(1, 9)],
            main=lambda cmd, n: 1 if cmd.startswith("today --race") else 0,
        ),
        "late-start": Scene(
            [("04", 1, hm(9)), ("04", 2, hm(10)), ("04", 3, hm(10, 20)), ("04", 4, hm(12))],
            start=(10, 0),
        ),
        "morning": Scene(two, prepared=False, yesterday=True),
        "stop-after-last-race": Scene(two, stop_at=at(10, 53, 5)),
        "stop-during-snapshot-child": Scene(two, stop_in_snap="today --snapshot 04 2 T-10"),
        "stop-during-wait": Scene(two, stop_at=at(10, 30)),
        "snapshot-failures": Scene(
            two,
            snap=by_cmd(
                {
                    "today --snapshot 04 1 T-10": [(1, 5)],
                    "today --snapshot 04 1 T-2": [(None, SNAP_TIMEOUT)],
                    "today --snapshot 04 2 T-10": [(2, 3)],
                }
            ),
        ),
    }


@pytest.mark.parametrize("name", list(_fixed_scenes()))
def test_on_off_same_main_fixed_scenes(tmp_path: Path, name: str) -> None:
    scene = _fixed_scenes()[name]
    off, code_off, on, code_on = run_on_off(tmp_path, scene)
    assert_main_unchanged(off, code_off, on, code_on)
    assert_snapshot_rules(on, scene.races)
    if name == "stop-during-snapshot-child":
        assert last_line(on) == "STOP で止めた"
        assert [c.cmd for c in on.runner.races()] == ["today --race 04 1"]
    if name == "stop-after-last-race":
        assert last_line(on) == "STOP で止めた"
    if name in ("child-exit-2", "five-bad"):
        # 打ち切りの後はスナップショットの子を起動しない
        last_race = on.runner.races()[-1]
        assert all(c.start < last_race.start for c in snap_calls(on))


def _random_scene(seed: int) -> Scene:
    rng = random.Random(seed)
    n = rng.randint(2, 9)
    t = at(9, 30) + dt.timedelta(minutes=rng.randint(0, 90))
    races: list[tuple[str, int, dt.time | None]] = []
    for i in range(n):
        t += dt.timedelta(minutes=rng.choice([0, 1, 1, 2, 3, 5, 8, 15, 30]))
        ct = None if rng.random() < 0.05 else t.time()
        races.append((rng.choice(["04", "20"]), i + 1, ct))
    start = rng.choice([(5, 40), (5, 40), (9, rng.randint(0, 59)), (10, rng.randint(0, 59))])
    stop_at = None
    if rng.random() < 0.25:
        stop_at = at(9, 20) + dt.timedelta(seconds=rng.randint(0, int((t - at(9, 20)).seconds)))

    def main(cmd: str, k: int):
        r = random.Random(f"{seed}|{cmd}|{k}")
        x = r.random()
        if cmd.startswith("today --race"):
            if x < 0.6:
                return 0, r.uniform(12, 30)
            if x < 0.75:
                return 3, r.uniform(12, 20)
            if x < 0.87:
                return 1, r.uniform(5, 20)
            if x < 0.95:
                return None, 300
            if x < 0.98:
                return 7, 10
            return 2, 10
        return (1, 10) if x < 0.1 else (0, r.uniform(5, 60))

    def snap(cmd: str, k: int):
        r = random.Random(f"{seed}|snap|{cmd}|{k}")
        code = r.choice([0, 0, 0, 1, 2, None])
        return (None, SNAP_TIMEOUT) if code is None else (code, r.uniform(2, SNAP_TIMEOUT))

    return Scene(
        races,
        start=start,
        prepared=rng.random() < 0.6,
        yesterday=rng.random() < 0.5,
        main=main,
        snap=snap,
        stop_at=stop_at,
    )


@pytest.mark.parametrize("seed", range(30))
def test_on_off_same_main_random_scripts(tmp_path: Path, seed: int) -> None:
    scene = _random_scene(20261225 + seed)
    off, code_off, on, code_on = run_on_off(tmp_path, scene)
    assert_main_unchanged(off, code_off, on, code_on)
    assert_snapshot_rules(on, scene.races)


# -- 欠測を autorun が書く・取らない場面（C4・C7）


def test_autorun_writes_missing_only_when_child_left_no_rows(tmp_path: Path) -> None:
    sh = _shadow()
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]
    holder: dict = {}

    def snap(cmd: str, n: int):
        if cmd == "today --snapshot 04 1 T-10":
            return 1, 5  # 行を書かずに失敗
        if cmd == "today --snapshot 04 1 T-2":
            return None, SNAP_TIMEOUT
        if cmd == "today --snapshot 04 2 T-10":  # 行を書いた後に失敗
            rows = snapshot_rows(
                date=D, jcd="04", rno=2, close=hm(11), label="T-10", fetched_at=holder["w"].clock.t
            )
            sh.record_snapshot(holder["w"].cfg.data_dir, D, rows)
            return 1, 5
        return 0, 5  # 04 2 T-2：終了 0 なら子を信じて書かない

    scene = Scene(races, snap=snap)
    on = scene_world(tmp_path, scene, True)
    holder["w"] = on
    assert on.run_autorun() == 0
    assert on.anomaly_lines() == []  # スナップショットの失敗は異常にしない
    got = snap_rows_by_key(on)
    r1, r2 = f"{D:%Y%m%d}0401", f"{D:%Y%m%d}0402"
    assert set(got) == {(r1, "T-10"), (r1, "T-2"), (r2, "T-10")}
    for key, reason in (((r1, "T-10"), "child_error"), ((r1, "T-2"), "timeout")):
        rows = got[key]
        assert sorted(r["boat"] for r in rows) == [1, 2, 3, 4, 5, 6]
        assert {(r["status"], r["reason"], r["source"]) for r in rows} == {
            ("missing", reason, "autorun")
        }
    assert {(r["status"], r["source"]) for r in got[(r2, "T-10")]} == {("ok", "snapshot")}
    skips = {
        (r["race_id"], r["label"], r["reason"]) for r in on.jsonl() if r["kind"] == "snapshot_skip"
    }
    assert skips == {(r1, "T-10", "child_error"), (r1, "T-2", "timeout")}


def test_no_slot_when_window_is_taken_by_main_judgement(tmp_path: Path) -> None:
    # 04 1 の本判定（9:53〜9:56:20）が 04 2 の T-10 の窓（9:54〜9:56）をふさぐ
    races = [("04", 1, hm(10)), ("04", 2, hm(10, 4))]
    scene = Scene(races, main=by_cmd({"today --race 04 1": [(0, 200)]}))
    off, code_off, on, code_on = run_on_off(tmp_path, scene)
    assert_main_unchanged(off, code_off, on, code_on)
    assert "today --snapshot 04 2 T-10" not in [c.cmd for c in on.runner.calls]
    assert "today --snapshot 04 1 T-10" in [c.cmd for c in on.runner.calls]
    rows = snap_rows_by_key(on)[(f"{D:%Y%m%d}0402", "T-10")]
    assert {(r["status"], r["reason"], r["source"]) for r in rows} == {
        ("missing", "no_slot", "autorun")
    }
    skips = [r for r in on.jsonl() if r["kind"] == "snapshot_skip"]
    assert [(r["race_id"], r["label"], r["reason"]) for r in skips] == [
        (f"{D:%Y%m%d}0402", "T-10", "no_slot")
    ]


def test_shadow_stop_file_skips_snapshot_children_only(tmp_path: Path) -> None:
    sh = _shadow()
    races = [("04", 1, hm(10)), ("04", 2, hm(11))]
    scene = Scene(races)
    on = scene_world(tmp_path, scene, True)
    stop = sh.stop_path(on.cfg.data_dir)
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.write_text("", encoding="utf-8")
    code_on = on.run_autorun()
    off = scene_world(tmp_path, scene, False)
    code_off = off.run_autorun()
    assert snap_calls(on) == []
    assert_main_unchanged(off, code_off, on, code_on)
    assert strip_ts(on.log_text.splitlines()[-1]).startswith("まとめ:")


@pytest.mark.parametrize(
    "scene",
    [
        pytest.param(
            Scene([("04", 1, hm(10)), ("04", 2, hm(11))], main=by_cmd({"today --race 04 1": [2]})),
            id="exit-2",
        ),
        pytest.param(
            Scene([("04", 1, hm(10)), ("04", 2, hm(11))], stop_at=at(10, 0, 30)), id="stop"
        ),
    ],
)
def test_no_snapshot_rows_after_abort_or_stop(tmp_path: Path, scene: Scene) -> None:
    off, code_off, on, code_on = run_on_off(tmp_path, scene)
    assert_main_unchanged(off, code_off, on, code_on)
    # 04 2 は試していないので、スナップショットの子も欠測の行も無い
    assert [snap_key(c) for c in snap_calls(on) if snap_key(c)[1] == 2] == []
    assert [k for k in snap_rows_by_key(on) if k[0].endswith("0402")] == []


# -- 例外の注入（C7）：本判定はスナップショットを切ったときと同じ流れで続く

INJECTED = "注入した失敗"


def _boom(*a, **k):
    raise RuntimeError(INJECTED)


@pytest.mark.parametrize(
    "where",
    [
        "corrupt_table",
        "runner_raises",
        "record_snapshot",
        "missing_rows",
        "read_day",
        "day_report",
        "plan_snapshots",
    ],
)
def test_snapshot_exceptions_do_not_touch_main(tmp_path: Path, monkeypatch, where: str) -> None:
    sh = _shadow()
    races = [("04", 1, hm(10)), ("04", 2, hm(11)), ("20", 3, hm(11, 30))]
    main = by_cmd({"today --race 04 2": [1, 0]})

    def snap(cmd: str, n: int):
        if where == "runner_raises":
            raise RuntimeError(INJECTED)
        return 1, 5  # 行を書かずに失敗（autorun が欠測を読み書きする）

    scene = Scene(races, main=main, snap=snap)
    off = scene_world(tmp_path, scene, False)
    code_off = off.run_autorun()

    on = scene_world(tmp_path, scene, True)
    if where == "corrupt_table":
        p = sh.day_path(on.cfg.data_dir, sh.TABLE_SNAPSHOTS, D)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"not a parquet file")
    elif where == "plan_snapshots":
        monkeypatch.setattr(autorun, "plan_snapshots", _boom)
    elif where != "runner_raises":
        monkeypatch.setattr(sh, where, _boom)
    code_on = on.run_autorun()
    assert_main_unchanged(off, code_off, on, code_on)
    if where in ("runner_raises", "record_snapshot", "day_report", "plan_snapshots"):
        assert INJECTED in on.log_text  # 普通の行に例外の要約を残す（[異常] にしない）


def test_real_child_killed_on_timeout_releases_page_lock(tmp_path: Path, monkeypatch) -> None:
    """タイムアウトで止めた本物の子（page ロックを取って眠る）の後、すぐに page ロックが取れる。"""
    root = str(Path(__file__).resolve().parent.parent)
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")]))
    )
    data = tmp_path / "data"
    marker = tmp_path / "locked.txt"
    code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from boatev import fetch\n"
        "with fetch.fetch_lock(Path(sys.argv[1]), 'page'):\n"
        "    Path(sys.argv[2]).write_text('x')\n"
        "    time.sleep(60)\n"
    )
    runner = autorun.subprocess_runner(cwd=tmp_path, python=sys.executable, prefix=("-c", code))
    t0 = time.monotonic()
    res = runner([str(data), str(marker)], 8)
    assert time.monotonic() - t0 < 30
    assert res.exit_code is None  # タイムアウト
    assert marker.exists()  # 子はロックを取っていた
    with fetch.fetch_lock(data, "page"):  # すぐに取れる（FetchBusy にならない）
        pass
