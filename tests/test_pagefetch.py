import dataclasses
import datetime as dt
import os
from pathlib import Path

import pytest
import requests

from boatev import pagefetch
from boatev.config import load_config
from boatev.fetch import fetch_lock
from boatev.pagefetch import run_pagefetch
from boatev.pages import page_path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "config.example.yaml"

PAGE_BASE = "https://page.example.invalid/owpc"
TODAY = dt.date(2024, 1, 10)
D1 = dt.date(2024, 1, 7)
D2 = dt.date(2024, 1, 8)
KINDS = ["odds", "beforeinfo"]
URL_PATH = {"odds": "oddstf", "beforeinfo": "beforeinfo"}
TITLE = {"odds": "オッズ（単勝・複勝）", "beforeinfo": "直前情報"}


def page_body(kind: str, tag: str = "") -> bytes:
    return f"<html><head><title>{TITLE[kind]}｜BOAT RACE</title></head>{tag}</html>".encode()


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
    def __init__(self, clock: FakeClock, kind: str, duration: float = 0.5, handler=None) -> None:
        self.clock = clock
        self.kind = kind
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
        return FakeResponse(url, content=page_body(self.kind, url))

    @property
    def urls(self) -> list[str]:
        return [u for u, _ in self.calls]


def make_cfg(tmp_path: Path, role: str = "exec"):
    cfg = load_config(EXAMPLE)
    return dataclasses.replace(cfg, role=role, data_dir=tmp_path / "data", race_page_base=PAGE_BASE)


def make_b(cfg, date: dt.date, venues: dict[str, list[int]]) -> Path:
    lines = []
    for jcd, rnos in venues.items():
        lines.append(f"{jcd}BBGN")
        for r in rnos:
            lines.append(
                f"　{r:d}Ｒ".translate(str.maketrans("0123456789", "０１２３４５６７８９"))
            )
            lines.append("  予選  H1800m")
        lines.append(f"{jcd}BEND")
    p = cfg.data_dir / "raw" / "B" / f"{date:%Y%m}" / f"B{date:%y%m%d}.TXT"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp932"))
    return p


def setup(tmp_path, kind="odds", handler=None, duration=0.5, role="exec"):
    clock = FakeClock()
    return make_cfg(tmp_path, role), FakeSession(clock, kind, duration, handler), clock


def run(cfg, kind, session, clock, start=D1, end=D1, **kw):
    return run_pagefetch(
        cfg,
        kind,
        start,
        end,
        today=TODAY,
        session=session,
        clock=clock.monotonic,
        sleep=clock.sleep,
        **kw,
    )


def status(code: int):
    return lambda url, n: FakeResponse(url, status_code=code)


def test_invalid_args_raise(tmp_path):
    cfg, s, c = setup(tmp_path)
    with pytest.raises(ValueError):
        run(cfg, "parse", s, c)
    with pytest.raises(ValueError):
        run(cfg, "odds", s, c, start=D2, end=D1)
    with pytest.raises(ValueError):
        run(cfg, "odds", s, c, start=D1, end=TODAY)
    assert s.calls == []


@pytest.mark.parametrize("kind", KINDS)
def test_targets_from_b_and_filters(kind, tmp_path):
    cfg, s, c = setup(tmp_path, kind)
    make_b(cfg, D1, {"05": [1, 2], "03": [1, 12]})
    assert run(cfg, kind, s, c) == 0
    suffix = [u.split("?", 1)[1] for u in s.urls]
    assert suffix == [
        "rno=1&jcd=03&hd=20240107",
        "rno=12&jcd=03&hd=20240107",
        "rno=1&jcd=05&hd=20240107",
        "rno=2&jcd=05&hd=20240107",
    ]
    assert all(u.startswith(f"{PAGE_BASE}/{URL_PATH[kind]}?") for u in s.urls)

    cfg2, s2, c2 = setup(tmp_path / "b", kind)
    make_b(cfg2, D1, {"05": [1, 2], "03": [1, 12]})
    assert run(cfg2, kind, s2, c2, jcds=["05", "09"], rnos=[2, 12]) == 0
    assert [u.split("?", 1)[1] for u in s2.urls] == ["rno=2&jcd=05&hd=20240107"]


def test_unspecified_venue_in_b_is_info_not_error(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    assert run(cfg, "odds", s, c, jcds=["09"]) == 0
    assert s.calls == []
    assert "09" in capsys.readouterr().out


def test_dates_newest_first(tmp_path):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    make_b(cfg, D2, {"03": [1]})
    assert run(cfg, "odds", s, c, start=D1, end=D2) == 0
    assert [u[-8:] for u in s.urls] == ["20240108", "20240107"]


@pytest.mark.parametrize("kind", KINDS)
def test_saves_raw_bytes_to_padded_path(kind, tmp_path):
    body = page_body(kind, "<p>\x00生</p>")
    cfg, s, c = setup(tmp_path, kind, handler=lambda u, n: FakeResponse(u, content=body))
    make_b(cfg, D1, {"03": [1]})
    assert run(cfg, kind, s, c) == 0
    p = cfg.data_dir / "raw" / "pages" / kind / "20240107" / "03_01.html"
    assert p.read_bytes() == body
    assert p == page_path(cfg.data_dir, kind, "03", 1, D1)


def test_page_intervals_at_least_3_sec(tmp_path):
    cfg, s, c = setup(tmp_path, duration=0.5)
    make_b(cfg, D1, {"03": [1, 2], "05": [1, 2]})
    make_b(cfg, D2, {"03": [1, 2], "05": [1, 2]})
    assert run(cfg, "odds", s, c, start=D1, end=D2) == 0
    times = [t for _, t in s.calls]
    assert len(times) == 8
    assert times[0] == 1000.0  # 初回は待たない
    assert all(b - a >= 3.0 for a, b in zip(times, times[1:], strict=False))


def test_single_fetcher_per_run(tmp_path, monkeypatch):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    make_b(cfg, D2, {"03": [1]})
    made = []
    orig = pagefetch.Fetcher.from_config
    monkeypatch.setattr(
        pagefetch.Fetcher,
        "from_config",
        classmethod(lambda cls, *a, **k: made.append(1) or orig(*a, **k)),
    )
    assert run(cfg, "odds", s, c, start=D1, end=D2) == 0
    assert len(made) == 1


def test_rerun_skips_saved_pages(tmp_path):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1, 2]})
    assert run(cfg, "odds", s, c) == 0
    assert len(s.calls) == 2
    assert run(cfg, "odds", s, c) == 0
    assert len(s.calls) == 2


def test_force_refetches(tmp_path):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1, 2]})
    assert run(cfg, "odds", s, c) == 0
    assert run(cfg, "odds", s, c, force=True) == 0
    assert len(s.calls) == 4


def test_keyboard_interrupt_then_resume(tmp_path, capsys):
    def handler(url, n):
        if n == 2:
            raise KeyboardInterrupt
        return None

    cfg, s, c = setup(tmp_path, handler=handler)
    make_b(cfg, D1, {"03": [1, 2, 3, 4]})
    assert run(cfg, "odds", s, c) == 130
    out = capsys.readouterr().out
    assert "保存 2" in out
    assert "再実行" in out
    pdir = cfg.data_dir / "raw" / "pages" / "odds" / "20240107"
    assert sorted(p.name for p in pdir.iterdir()) == ["03_01.html", "03_02.html"]

    s2 = FakeSession(c, "odds")
    assert run(cfg, "odds", s2, c) == 0
    assert [u.split("?")[1][:5] for u in s2.urls] == ["rno=3", "rno=4"]


def test_keyboard_interrupt_while_saving_leaves_no_partial(tmp_path, monkeypatch, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1, 2]})
    real_replace = os.replace

    def replace(src, dst):
        if str(src).endswith(".part"):
            raise KeyboardInterrupt
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    assert run(cfg, "odds", s, c) == 130
    pdir = cfg.data_dir / "raw" / "pages" / "odds" / "20240107"
    assert list(pdir.iterdir()) == []
    assert "再実行" in capsys.readouterr().out


@pytest.mark.parametrize("code", [404, 500, 403])
def test_non_200_not_saved(code, tmp_path, capsys):
    cfg, s, c = setup(tmp_path, handler=status(code))
    make_b(cfg, D1, {"03": [1]})
    assert run(cfg, "odds", s, c) == 1
    pdir = cfg.data_dir / "raw" / "pages" / "odds"
    assert not pdir.exists() or list(pdir.rglob("*.html")) == []
    assert str(code) in capsys.readouterr().out
    # 次回の実行で取り直される
    s2 = FakeSession(c, "odds")
    assert run(cfg, "odds", s2, c) == 0
    assert len(s2.calls) == 1


@pytest.mark.parametrize("kind", KINDS)
def test_unexpected_title_not_saved(kind, tmp_path):
    other = "直前情報" if kind == "odds" else "オッズ"
    body = f"<html><title>{other}｜x</title></html>".encode()
    cfg, s, c = setup(tmp_path, kind, handler=lambda u, n: FakeResponse(u, content=body))
    make_b(cfg, D1, {"03": [1]})
    assert run(cfg, kind, s, c) == 1
    assert list((cfg.data_dir / "raw").rglob("*.html")) == []


def test_missing_b_is_error_and_next_date_continues(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})  # D2 は B 無し
    assert run(cfg, "odds", s, c, start=D1, end=D2) == 1
    out = capsys.readouterr().out
    assert "boatev download --from 2024-01-08 --to 2024-01-08" in out
    assert len(s.calls) == 1  # D1 は取れた
    assert page_path(cfg.data_dir, "odds", "03", 1, D1).is_file()


def test_unreadable_b_is_error_and_next_date_continues(tmp_path, monkeypatch, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    make_b(cfg, D2, {"03": [1]})
    real = pagefetch.read_b_races

    def fake(data_dir, date):
        if date == D2:
            raise PermissionError("denied")
        return real(data_dir, date)

    monkeypatch.setattr(pagefetch, "read_b_races", fake)
    assert run(cfg, "odds", s, c, start=D1, end=D2) == 1
    assert "B が読めない" in capsys.readouterr().out
    assert len(s.calls) == 1
    assert page_path(cfg.data_dir, "odds", "03", 1, D1).is_file()


@pytest.mark.parametrize("code", [403, 429, 500, 503])
def test_abort_after_5_consecutive_server_failures(code, tmp_path, capsys):
    cfg, s, c = setup(tmp_path, handler=status(code))
    make_b(cfg, D1, {"03": list(range(1, 13))})
    assert run(cfg, "odds", s, c) == 1
    assert len(s.calls) == 5
    assert "打ち切" in capsys.readouterr().out


def test_abort_on_request_exceptions(tmp_path):
    def boom(url, n):
        raise requests.ConnectionError("down")

    cfg, s, c = setup(tmp_path, handler=boom)
    make_b(cfg, D1, {"03": list(range(1, 13))})
    assert run(cfg, "odds", s, c) == 1
    assert len(s.calls) == 5


def test_success_resets_failure_streak(tmp_path):
    def handler(url, n):
        return None if n == 4 else FakeResponse(url, status_code=503)  # 4 連続 → 成功 → 4 連続

    cfg, s, c = setup(tmp_path, handler=handler)
    make_b(cfg, D1, {"03": list(range(1, 11))})
    assert run(cfg, "odds", s, c) == 1
    assert len(s.calls) == 10  # 打ち切られず最後まで


@pytest.mark.parametrize("middle", ["404", "title"])
def test_non_server_failure_in_the_middle_resets_failure_streak(middle, tmp_path):
    def handler(url, n):
        if n == 4:  # 503 x4 → 途中の 404 / title 違い → 503 x4
            if middle == "404":
                return FakeResponse(url, status_code=404)
            return FakeResponse(url, content="<html><title>メンテナンス</title></html>".encode())
        if n < 9:
            return FakeResponse(url, status_code=503)
        return None

    cfg, s, c = setup(tmp_path, handler=handler)
    make_b(cfg, D1, {"03": list(range(1, 13))})
    assert run(cfg, "odds", s, c) == 1
    assert len(s.calls) == 12  # 打ち切られず 12R すべて


def test_summary_reports_counts_and_timing(tmp_path, capsys):
    cfg, s, c = setup(tmp_path, duration=1.0)
    make_b(cfg, D1, {"03": [1, 2]})
    assert run(cfg, "odds", s, c) == 0
    assert run(cfg, "odds", s, c, force=False) == 0  # 全部飛ばし
    out = capsys.readouterr().out
    assert "2024-01-07 リクエスト 2 / 保存 2 / 飛ばし 0 / エラー 0" in out
    assert "合計 リクエスト 2 / 保存 2 / 飛ばし 0 / エラー 0" in out
    assert "経過 4.0 秒　1 リクエストあたり平均 2.0 秒" in out  # 1.0 + 待ち 2.0 + 1.0
    assert "2024-01-07 リクエスト 0 / 保存 0 / 飛ばし 2 / エラー 0" in out
    assert "平均 -" in out


def test_dev_role_exits_2_without_requests(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("リクエストしてはいけない")

    monkeypatch.setattr(requests.Session, "get", boom)
    cfg = make_cfg(tmp_path, role="dev")
    make_b(cfg, D1, {"03": [1]})
    legacy = cfg.data_dir / "raw" / "pages" / "odds" / "20240107" / "03_1.html"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"old")
    assert run_pagefetch(cfg, "odds", D1, D1, today=TODAY) == 2
    assert not (cfg.data_dir / "raw" / ".locks").exists()
    assert legacy.exists()
    assert not legacy.with_name("03_01.html").exists()
    assert "role" in capsys.readouterr().out


@pytest.mark.parametrize("kind", KINDS)
def test_exits_1_when_page_locked(kind, tmp_path):
    cfg, s, c = setup(tmp_path, kind)
    make_b(cfg, D1, {"03": [1]})
    legacy = cfg.data_dir / "raw" / "pages" / kind / "20240107" / "03_1.html"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(page_body(kind))
    with fetch_lock(cfg.data_dir, "page"):
        assert run(cfg, kind, s, c) == 1
    assert s.calls == []
    assert legacy.exists()
    assert not legacy.with_name("03_01.html").exists()
    assert [p.name for p in legacy.parent.iterdir()] == ["03_1.html"]


def test_migrates_legacy_names_before_skip_check(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    legacy = cfg.data_dir / "raw" / "pages" / "odds" / "20240107" / "03_1.html"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(page_body("odds", "legacy"))
    assert run(cfg, "odds", s, c) == 0
    assert s.calls == []
    assert not legacy.exists()
    assert b"legacy" in legacy.with_name("03_01.html").read_bytes()
    assert "改名 1" in capsys.readouterr().out


def test_migration_error_makes_exit_1(tmp_path, monkeypatch, capsys):
    from boatev.pages import MigrationResult

    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})
    bad = cfg.data_dir / "raw" / "pages" / "odds" / "20240107" / "03_1.html"
    monkeypatch.setattr(
        pagefetch,
        "migrate_legacy_names",
        lambda data_dir: MigrationResult(errors=[(bad, "PermissionError: denied")]),
    )
    assert run(cfg, "odds", s, c) == 1
    assert len(s.calls) == 1  # 取得は続く
    out = capsys.readouterr().out
    assert "エラー 1 件:" in out
    assert "旧保存名の移行" in out
    assert "PermissionError: denied" in out


def test_keyboard_interrupt_during_migration_exits_130(tmp_path, monkeypatch, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1]})

    def boom(data_dir):
        raise KeyboardInterrupt

    monkeypatch.setattr(pagefetch, "migrate_legacy_names", boom)
    assert run(cfg, "odds", s, c) == 130
    assert s.calls == []
    out = capsys.readouterr().out
    assert "合計 リクエスト 0" in out
    assert "再実行" in out


def test_b_venue_without_race_headings_is_error(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1], "05": []})
    assert run(cfg, "odds", s, c) == 1
    assert "2024-01-07: B にレース見出しが無い: 05" in capsys.readouterr().out
    assert len(s.calls) == 1  # 見出しのある場は取得する


def test_b_empty_venue_only_reported_when_selected_by_jcd(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {"03": [1], "05": []})
    assert run(cfg, "odds", s, c, jcds=["03"]) == 0
    assert "見出しが無い" not in capsys.readouterr().out
    assert run(cfg, "odds", s, c, jcds=["05"]) == 1


def test_b_without_venues_is_error(tmp_path, capsys):
    cfg, s, c = setup(tmp_path)
    make_b(cfg, D1, {})
    assert run(cfg, "odds", s, c) == 1
    assert "2024-01-07: B に開催場が無い" in capsys.readouterr().out
    assert s.calls == []
