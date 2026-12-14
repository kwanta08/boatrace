import dataclasses
import datetime as dt
import os
from pathlib import Path

import pytest
import requests
from lzh_builder import build_lzh

from boatev import download
from boatev.config import load_config
from boatev.download import run_download
from boatev.fetch import Fetcher, fetch_lock
from boatev.lzh import ExtractError, extracted_txt, find_sevenzip, lzh_path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "config.example.yaml"

LZH_BASE = "https://lzh.example.invalid/od2"
LZH_BODY = b"\x20\x00-lh5-body"
TODAY = dt.date(2024, 1, 10)
OLD = [dt.date(2024, 1, 5), dt.date(2024, 1, 6), dt.date(2024, 1, 7)]  # today-2 より前


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        self.now += sec


class FakeResponse:
    def __init__(self, url: str, status_code: int = 200, content: bytes = b"") -> None:
        self.url = url
        self.status_code = status_code
        self.content = content


class FakeSession:
    """requests.Session の置き換え。全リクエストの URL と開始時刻を記録する。

    handler(url, n) が None 以外を返せばそれを応答にする（n は 0 始まりのリクエスト通番）。
    """

    def __init__(self, clock: FakeClock, duration: float = 0.0, handler=None) -> None:
        self.clock = clock
        self.duration = duration
        self.handler = handler
        self.calls: list[tuple[str, float]] = []

    def get(self, url, **kwargs):
        n = len(self.calls)
        self.calls.append((url, self.clock.now))
        self.clock.now += self.duration
        if self.handler is not None:
            resp = self.handler(url, n)
            if resp is not None:
                return resp
        return FakeResponse(url, content=LZH_BODY)

    @property
    def urls(self) -> list[str]:
        return [u for u, _ in self.calls]


def status(code: int):
    return lambda url, n: FakeResponse(url, status_code=code)


def make_cfg(tmp_path: Path):
    cfg = load_config(EXAMPLE)
    return dataclasses.replace(
        cfg, role="exec", data_dir=tmp_path / "data", sevenzip=Path("unused-7z"), lzh_base=LZH_BASE
    )


@pytest.fixture(autouse=True)
def fake_extract(monkeypatch):
    """7z を呼ばない。LZH と同じフォルダに TXT を置き、呼び出しを記録する。"""
    calls: list[Path] = []

    def fake(sevenzip, lzh_file, out_dir):
        if lzh_file.name in fake.fail_names:
            raise ExtractError(f"7z が終了コード 2: {lzh_file}")
        calls.append(lzh_file)
        txt = Path(out_dir) / f"{lzh_file.name[0].upper()}{lzh_file.name[1:7]}.TXT"
        txt.write_bytes(b"txt")
        return [txt]

    fake.fail_names = set()
    fake.calls = calls
    monkeypatch.setattr(download, "extract_lzh", fake)
    monkeypatch.setattr(download, "find_sevenzip", lambda p: Path("7z"))
    return fake


def run(cfg, dates, session, clock, *, today=TODAY, **kw):
    return run_download(
        cfg,
        dates[0],
        dates[-1],
        today=today,
        session=session,
        clock=clock.monotonic,
        sleep=clock.sleep,
        **kw,
    )


def setup(tmp_path, duration=0.5, handler=None):
    clock = FakeClock()
    return make_cfg(tmp_path), FakeSession(clock, duration, handler), clock


def url(kind: str, d: dt.date) -> str:
    return f"{LZH_BASE}/{kind}/{d:%Y%m}/{kind.lower()}{d:%y%m%d}.lzh"


def test_range_downloads_and_extracts_b_and_k(tmp_path, fake_extract):
    cfg, session, clock = setup(tmp_path)
    assert run(cfg, OLD, session, clock) == 0
    expected = [url(k, d) for d in OLD for k in "BK"]
    assert session.urls == expected
    assert len(session.urls) == 6
    for d in OLD:
        for k in "BK":
            p = lzh_path(cfg.data_dir, k, d)
            assert p.read_bytes() == LZH_BODY
            assert p.parent == cfg.data_dir / "raw" / k / "202401"
    assert [p.name for p in fake_extract.calls] == [
        f"{k.lower()}{d:%y%m%d}.lzh" for d in OLD for k in "BK"
    ]


def test_lzh_intervals_at_least_2_sec_across_dates(tmp_path):
    cfg, session, clock = setup(tmp_path, duration=0.3)
    run(cfg, OLD, session, clock)
    starts = [t for _, t in session.calls]
    assert starts[0] == 1000.0  # 初回は待たない
    assert all(b - a >= 2.0 for a, b in zip(starts, starts[1:], strict=False))


def test_single_fetcher_per_run(tmp_path, monkeypatch):
    made = []
    orig = Fetcher.from_config.__func__

    def spy(cls, *a, **k):
        f = orig(cls, *a, **k)
        made.append(f)
        return f

    monkeypatch.setattr(Fetcher, "from_config", classmethod(spy))
    cfg, session, clock = setup(tmp_path)
    run(cfg, OLD, session, clock)
    assert len(made) == 1


def test_rerun_skips_completed_days(tmp_path, fake_extract):
    cfg, session, clock = setup(tmp_path)
    run(cfg, OLD, session, clock)
    n_calls, n_extract = len(session.calls), len(fake_extract.calls)
    assert run(cfg, OLD, session, clock) == 0
    assert len(session.calls) == n_calls
    assert len(fake_extract.calls) == n_extract


def test_lzh_without_txt_is_extracted_without_request(tmp_path, fake_extract):
    cfg, session, clock = setup(tmp_path)
    for d in OLD:
        for k in "BK":
            p = lzh_path(cfg.data_dir, k, d)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(LZH_BODY)
    assert run(cfg, OLD, session, clock) == 0
    assert session.calls == []
    assert len(fake_extract.calls) == 6
    assert extracted_txt(cfg.data_dir, "B", OLD[0]) is not None


def test_unreadable_txt_is_reextracted(tmp_path, fake_extract, monkeypatch):
    cfg, session, clock = setup(tmp_path)
    run(cfg, OLD[:1], session, clock)
    n_extract = len(fake_extract.calls)
    orig_open = Path.open

    def guarded(self, mode="r", *a, **k):
        if self.suffix == ".TXT" and mode.startswith("r"):
            raise PermissionError(13, "Permission denied", str(self))
        return orig_open(self, mode, *a, **k)

    monkeypatch.setattr(Path, "open", guarded)
    n_requests = len(session.calls)
    assert run(cfg, OLD[:1], session, clock) == 0
    assert len(session.calls) == n_requests
    assert len(fake_extract.calls) == n_extract + 2


def test_keyboard_interrupt_then_resume(tmp_path, capsys):
    def handler(u, n):
        if n == 2:
            raise KeyboardInterrupt

    cfg, session, clock = setup(tmp_path, handler=handler)
    assert run(cfg, OLD, session, clock) == 130
    out = capsys.readouterr().out
    assert "再実行" in out
    assert "取得 2" in out
    assert not list((cfg.data_dir / "raw").rglob("*.part"))
    assert lzh_path(cfg.data_dir, "B", OLD[1]).exists() is False

    session2 = FakeSession(clock, 0.5)
    assert run(cfg, OLD, session2, clock) == 0
    assert session2.urls == [url(k, d) for d in OLD[1:] for k in "BK"]


def test_keyboard_interrupt_while_writing_leaves_no_part_or_lzh(tmp_path, monkeypatch, capsys):
    cfg, session, clock = setup(tmp_path)
    orig_replace = os.replace
    n_part = 0

    def interrupting(src, dst, *a, **k):
        nonlocal n_part
        if str(src).endswith(".part"):
            n_part += 1
            if n_part == 3:  # 3 件目（OLD[1] の B）の置き換え中
                assert Path(src).is_file()  # 一時ファイルは実在する
                raise KeyboardInterrupt
        return orig_replace(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", interrupting)
    assert run(cfg, OLD, session, clock) == 130
    out = capsys.readouterr().out
    assert "取得 2" in out
    assert "再実行" in out
    assert not list((cfg.data_dir / "raw").rglob("*.part"))
    assert lzh_path(cfg.data_dir, "B", OLD[1]).exists() is False
    assert lzh_path(cfg.data_dir, "B", OLD[0]).is_file()


def test_today_and_yesterday_are_refetched(tmp_path):
    dates = [TODAY - dt.timedelta(days=i) for i in (2, 1, 0)]
    cfg, session, clock = setup(tmp_path)
    run(cfg, dates, session, clock)
    session2 = FakeSession(clock, 0.5)
    assert run(cfg, dates, session2, clock) == 0
    assert session2.urls == [url(k, d) for d in dates[1:] for k in "BK"]  # today-2 は飛ばす


def test_refetch_failure_keeps_existing_lzh(tmp_path, fake_extract):
    d = TODAY
    cfg, session, clock = setup(tmp_path, handler=status(500))
    p = lzh_path(cfg.data_dir, "B", d)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\x20\x00-lh5-old")
    assert run(cfg, [d], session, clock) == 1
    assert p.read_bytes() == b"\x20\x00-lh5-old"
    assert fake_extract.calls == []


def test_404_today_is_not_published_not_error(tmp_path, capsys):
    cfg, session, clock = setup(
        tmp_path, handler=lambda u, n: FakeResponse(u, 404) if "/K/" in u else None
    )
    assert run(cfg, [TODAY], session, clock) == 0
    out = capsys.readouterr().out
    assert "未公開 1" in out
    assert "エラー 0" in out


def test_404_past_is_error_and_continues(tmp_path, capsys):
    cfg, session, clock = setup(
        tmp_path, handler=lambda u, n: FakeResponse(u, 404) if u == url("B", OLD[0]) else None
    )
    assert run(cfg, OLD, session, clock) == 1
    assert len(session.calls) == 6  # 後続も取得
    assert lzh_path(cfg.data_dir, "B", OLD[1]).is_file()
    assert "エラー 1" in capsys.readouterr().out


def test_errors_listed_exit_1(tmp_path, fake_extract, capsys):
    cfg, session, clock = setup(tmp_path)
    fake_extract.fail_names.add("k240106.lzh")
    assert run(cfg, OLD, session, clock) == 1
    out = capsys.readouterr().out
    assert "2024-01-06 K" in out
    assert "ExtractError" in out
    assert len(session.calls) == 6


@pytest.mark.parametrize("code", [403, 429, 500, 503])
def test_abort_after_5_consecutive_server_failures(code, tmp_path, capsys):
    cfg, session, clock = setup(tmp_path, handler=status(code))
    assert run(cfg, [OLD[0], OLD[0] + dt.timedelta(days=4)], session, clock) == 1
    assert len(session.calls) == 5  # 6 件目は出ない
    assert "打ち切" in capsys.readouterr().out


def test_abort_on_request_exceptions(tmp_path):
    def handler(u, n):
        raise requests.ConnectionError("down")

    cfg, session, clock = setup(tmp_path, handler=handler)
    assert run(cfg, [OLD[0], OLD[0] + dt.timedelta(days=4)], session, clock) == 1
    assert len(session.calls) == 5


def test_success_resets_failure_streak(tmp_path):
    fail = {0, 1, 2, 3, 5, 6, 7, 8}  # 4 連続失敗 → 成功 → 4 連続失敗
    cfg, session, clock = setup(
        tmp_path, handler=lambda u, n: FakeResponse(u, 503) if n in fail else None
    )
    dates = [OLD[0] + dt.timedelta(days=i) for i in range(6)]
    assert run(cfg, dates, session, clock) == 1
    assert len(session.calls) == 12


def test_404_in_the_middle_resets_failure_streak(tmp_path):
    fail = {0, 1, 2, 3, 5, 6, 7, 8}  # 503 x4 → 404（n=4）→ 503 x4
    cfg, session, clock = setup(
        tmp_path,
        handler=lambda u, n: FakeResponse(u, 503 if n in fail else 404) if n <= 8 else None,
    )
    dates = [OLD[0] + dt.timedelta(days=i) for i in range(6)]
    assert run(cfg, dates, session, clock) == 1
    assert len(session.calls) == 12  # 打ち切られず全件リクエスト


def test_missing_sevenzip_exit_2_before_any_request(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "find_sevenzip", lambda p: None)
    cfg, session, clock = setup(tmp_path)
    assert run(cfg, OLD, session, clock) == 2
    assert session.calls == []


def test_download_exits_1_when_locked(tmp_path):
    cfg, session, clock = setup(tmp_path)
    with fetch_lock(cfg.data_dir, "lzh"):
        assert run(cfg, OLD, session, clock) == 1
    assert session.calls == []
    assert not lzh_path(cfg.data_dir, "B", OLD[0]).exists()


def test_invalid_range_raises(tmp_path):
    cfg, session, clock = setup(tmp_path)
    with pytest.raises(ValueError):
        run_download(cfg, OLD[1], OLD[0], today=TODAY, session=session)
    with pytest.raises(ValueError):
        run_download(cfg, OLD[0], TODAY + dt.timedelta(days=1), today=TODAY, session=session)
    assert session.calls == []


def test_real_7z_extracts_synthetic_lzh(tmp_path, sevenzip_exe, monkeypatch):
    monkeypatch.undo()  # fake_extract を外し、本物の 7z で解凍する
    d = OLD[0]

    def handler(u, n):
        kind = "B" if "/B/" in u else "K"
        name = f"{kind}{d:%y%m%d}.TXT"
        return FakeResponse(u, content=build_lzh({name: f"{kind} body".encode("ascii")}))

    cfg, session, clock = setup(tmp_path, handler=handler)
    cfg = dataclasses.replace(cfg, sevenzip=sevenzip_exe)
    assert find_sevenzip(cfg.sevenzip) is not None
    assert run(cfg, [d], session, clock) == 0
    for k in "BK":
        txt = extracted_txt(cfg.data_dir, k, d)
        assert txt is not None
        assert txt.read_bytes() == f"{k} body".encode("ascii")


# ---------------------------------------------------------------- pace_edges（today 用）


class LockRecorder(list):
    """ロックを取った・放した時刻の記録（("acquire" | "release", 時刻) の列）。"""

    clock: FakeClock


@pytest.fixture
def lock_events(monkeypatch):
    """download.fetch_lock を包み、ロックを取った・放した時刻を記録する（時計は後で入れる）。"""
    import contextlib

    events = LockRecorder()
    orig = download.fetch_lock

    @contextlib.contextmanager
    def wrapped(data_dir, channel):
        with orig(data_dir, channel) as p:
            events.append(("acquire", events.clock.now))
            try:
                yield p
            finally:
                events.append(("release", events.clock.now))

    monkeypatch.setattr(download, "fetch_lock", wrapped)
    return events


def _locked_windows(events):
    acquires = [t for k, t in events if k == "acquire"]
    releases = [t for k, t in events if k == "release"]
    assert len(acquires) == len(releases)
    return list(zip(acquires, releases, strict=True))


def test_pace_edges_keeps_interval_across_runs(tmp_path, lock_events):
    duration = 0.4
    clock = FakeClock()
    lock_events.clock = clock
    cfg = make_cfg(tmp_path)
    # 1 回目：成功で終わる（3 日分 6 件）
    s1 = FakeSession(clock, duration)
    assert run(cfg, OLD, s1, clock, pace_edges=True) == 0
    # 2 回目：HTTP 500 の失敗で終わる（当日 B・K の 2 件）
    s2 = FakeSession(clock, duration, handler=status(500))
    assert run(cfg, [TODAY], s2, clock, pace_edges=True) == 1
    # 3 回目：成功（前日の B・K。取り直し対象）
    s3 = FakeSession(clock, duration)
    assert run(cfg, [TODAY - dt.timedelta(days=1)], s3, clock, pace_edges=True) == 0

    runs = [s1.calls, s2.calls, s3.calls]
    assert [len(c) for c in runs] == [6, 2, 2]
    starts = [t for calls in runs for _, t in calls]
    assert all(b - a >= 2.0 for a, b in zip(starts, starts[1:], strict=False))
    windows = _locked_windows(lock_events)
    assert len(windows) == 3
    for (acq, rel), calls in zip(windows, runs, strict=True):
        first_start = calls[0][1]
        last_end = calls[-1][1] + duration
        assert first_start - acq >= 2.0  # ロックを取ってから最初の要求まで
        assert rel - last_end >= 2.0  # 最後の応答からロックを放すまで


def test_pace_edges_waits_after_abort(tmp_path, lock_events):
    clock = FakeClock()
    lock_events.clock = clock
    cfg = make_cfg(tmp_path)
    session = FakeSession(clock, 0.3, handler=status(503))
    dates = [OLD[0], OLD[0] + dt.timedelta(days=4)]
    assert run(cfg, dates, session, clock, pace_edges=True) == 1
    assert len(session.calls) == 5  # 打ち切り
    ((acq, rel),) = _locked_windows(lock_events)
    assert session.calls[0][1] - acq >= 2.0
    assert rel - (session.calls[-1][1] + 0.3) >= 2.0


def test_pace_edges_waits_after_unexpected_exception(tmp_path, lock_events, monkeypatch):
    clock = FakeClock()
    lock_events.clock = clock
    cfg = make_cfg(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("想定外")

    monkeypatch.setattr(download, "extract_lzh", boom)
    session = FakeSession(clock, 0.3)
    with pytest.raises(RuntimeError):
        run(cfg, OLD[:1], session, clock, pace_edges=True)
    assert len(session.calls) == 1
    ((acq, rel),) = _locked_windows(lock_events)
    assert rel - (session.calls[-1][1] + 0.3) >= 2.0


def test_pace_edges_no_request_skips_trailing_wait(tmp_path, lock_events):
    clock = FakeClock()
    lock_events.clock = clock
    cfg = make_cfg(tmp_path)
    assert run(cfg, OLD, FakeSession(clock, 0.3), clock) == 0
    lock_events.clear()
    session = FakeSession(clock, 0.3)
    assert run(cfg, OLD, session, clock, pace_edges=True) == 0  # 全部取得済みで飛ばす
    assert session.calls == []
    ((acq, rel),) = _locked_windows(lock_events)
    assert rel - acq == pytest.approx(2.0)  # 最初の待ちだけ


def test_pace_edges_interrupt_does_not_wait_at_end(tmp_path, lock_events):
    clock = FakeClock()
    lock_events.clock = clock
    cfg = make_cfg(tmp_path)

    def handler(u, n):
        if n == 1:
            raise KeyboardInterrupt

    session = FakeSession(clock, 0.3, handler=handler)
    assert run(cfg, OLD, session, clock, pace_edges=True) == 130
    ((acq, rel),) = _locked_windows(lock_events)
    assert rel - session.calls[-1][1] < 2.0


def test_pace_edges_missing_sevenzip_or_lock_returns_without_wait(tmp_path, monkeypatch):
    clock = FakeClock()
    cfg = make_cfg(tmp_path)
    session = FakeSession(clock, 0.3)
    with fetch_lock(cfg.data_dir, "lzh"):
        assert run(cfg, OLD, session, clock, pace_edges=True) == 1
    assert clock.now == 1000.0
    monkeypatch.setattr(download, "find_sevenzip", lambda p: None)
    assert run(cfg, OLD, session, clock, pace_edges=True) == 2
    assert clock.now == 1000.0
    assert session.calls == []


def test_pace_edges_uses_configured_interval(tmp_path, lock_events):
    clock = FakeClock()
    lock_events.clock = clock
    cfg = dataclasses.replace(make_cfg(tmp_path), lzh_interval_sec=5.0)
    session = FakeSession(clock, 0.3)
    assert run(cfg, OLD[:1], session, clock, pace_edges=True) == 0
    ((acq, rel),) = _locked_windows(lock_events)
    assert session.calls[0][1] - acq == pytest.approx(5.0)
    assert rel - (session.calls[-1][1] + 0.3) == pytest.approx(5.0)
