import datetime as dt
import os
from pathlib import Path

import pytest

from boatev import pages
from boatev.pages import (
    looks_like_page,
    migrate_legacy_names,
    page_path,
    page_url,
    save_atomic,
)

ROOT = Path(__file__).resolve().parent.parent
REAL_PAGES = ROOT / "tests" / "fixtures" / "real" / "pages"
BASE = "https://page.example.invalid/race"


def test_page_url_and_path(tmp_path):
    d = dt.date(2024, 1, 5)
    assert page_url(BASE, "odds", "03", 12, d) == f"{BASE}/oddstf?rno=12&jcd=03&hd=20240105"
    assert (
        page_url(BASE + "/", "beforeinfo", "24", 1, d)
        == f"{BASE}/beforeinfo?rno=1&jcd=24&hd=20240105"
    )
    base = tmp_path / "raw" / "pages"
    assert page_path(tmp_path, "odds", "03", 12, d) == base / "odds" / "20240105" / "03_12.html"
    assert page_path(tmp_path, "beforeinfo", "03", 1, d).name == "03_01.html"


def test_save_atomic_writes_bytes(tmp_path):
    dest = tmp_path / "a" / "b" / "x.html"
    save_atomic(dest, b"one")
    assert dest.read_bytes() == b"one"
    save_atomic(dest, b"two")
    assert dest.read_bytes() == b"two"
    assert [p.name for p in dest.parent.iterdir()] == ["x.html"]


@pytest.mark.parametrize("exc", [OSError("boom"), KeyboardInterrupt()])
@pytest.mark.parametrize("where", ["replace", "write"])
def test_save_atomic_leaves_nothing_on_failure(tmp_path, monkeypatch, where, exc):
    dest = tmp_path / "x.html"
    dest.write_bytes(b"orig")
    if where == "replace":

        def bad(*a, **k):
            raise exc

        monkeypatch.setattr(pages.os, "replace", bad)
    else:
        real_fdopen = os.fdopen

        class W:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

            def write(self, b):
                raise exc

        monkeypatch.setattr(pages.os, "fdopen", lambda fd, mode: W(real_fdopen(fd, mode)))
    with pytest.raises(type(exc)):
        save_atomic(dest, b"new")
    assert dest.read_bytes() == b"orig"
    assert [p.name for p in tmp_path.iterdir()] == ["x.html"]


def _html(title: str) -> bytes:
    return f"<html><head><title>{title}</title></head><body></body></html>".encode()


def test_looks_like_page_correct_title():
    assert looks_like_page("odds", _html("単勝オッズ | BOAT RACE"))
    assert looks_like_page("beforeinfo", _html("直前情報 | BOAT RACE"))


def test_looks_like_page_wrong_kind():
    assert not looks_like_page("beforeinfo", _html("単勝オッズ"))
    assert not looks_like_page("odds", _html("直前情報"))


def test_looks_like_page_no_title():
    assert not looks_like_page("odds", b"<html><body>\xe3\x82\xaa\xe3\x83\x83\xe3\x82\xba</body>")
    assert not looks_like_page("odds", b"")


def test_looks_like_page_maintenance():
    body = "<html><head><TITLE>メンテナンス中</TITLE></head><body>オッズ 直前情報</body></html>"
    assert not looks_like_page("odds", body.encode())
    assert not looks_like_page("beforeinfo", body.encode())


def test_looks_like_page_multiline_title_and_case():
    body = "<HTML><Title>\n  直前情報\n</TITLE></HTML>".encode()
    assert looks_like_page("beforeinfo", body)


def _mk(root: Path, kind: str, day: str, name: str, body: bytes = b"x") -> Path:
    p = root / "raw" / "pages" / kind / day / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return p


def test_migrate_renames_legacy_names(tmp_path):
    a = _mk(tmp_path, "odds", "20240105", "03_1.html", b"a")
    b = _mk(tmp_path, "beforeinfo", "20240105", "24_9.html", b"b")
    res = migrate_legacy_names(tmp_path)
    assert not a.exists() and not b.exists()
    assert (a.parent / "03_01.html").read_bytes() == b"a"
    assert (b.parent / "24_09.html").read_bytes() == b"b"
    assert sorted(res.renamed) == sorted(
        [(a, a.parent / "03_01.html"), (b, b.parent / "24_09.html")]
    )
    assert res.conflicts == []


def test_migrate_keeps_both_on_conflict(tmp_path):
    old = _mk(tmp_path, "odds", "20240105", "03_1.html", b"old")
    new = _mk(tmp_path, "odds", "20240105", "03_01.html", b"new")
    res = migrate_legacy_names(tmp_path)
    assert res.renamed == [] and res.conflicts == [old]
    assert old.read_bytes() == b"old" and new.read_bytes() == b"new"


def test_migrate_is_idempotent(tmp_path):
    _mk(tmp_path, "odds", "20240105", "03_1.html")
    first = migrate_legacy_names(tmp_path)
    second = migrate_legacy_names(tmp_path)
    assert len(first.renamed) == 1
    assert second.renamed == [] and second.conflicts == []


def test_migrate_ignores_other_files(tmp_path):
    keep = [
        _mk(tmp_path, "odds", "20240105", "01_12.html"),
        _mk(tmp_path, "odds", "20240105", "01_01.html"),
        _mk(tmp_path, "odds", "20240105", "01_1.html.part"),
        _mk(tmp_path, "odds", "20240105", "x.html"),
        _mk(tmp_path, "odds", "2024010", "01_1.html"),
        _mk(tmp_path, "odds", "latest", "01_1.html"),
    ]
    res = migrate_legacy_names(tmp_path)
    assert res.renamed == [] and res.conflicts == []
    assert all(p.exists() for p in keep)


def test_migrate_collects_rename_errors(tmp_path, monkeypatch):
    a = _mk(tmp_path, "odds", "20240105", "03_1.html", b"a")
    b = _mk(tmp_path, "odds", "20240105", "03_2.html", b"b")
    c = _mk(tmp_path, "odds", "20240105", "03_3.html", b"c")
    real_rename = os.rename
    calls = []

    def flaky(src, dst):
        calls.append(src)
        if len(calls) == 1:
            raise PermissionError("locked")
        real_rename(src, dst)

    monkeypatch.setattr(pages.os, "rename", flaky)
    res = migrate_legacy_names(tmp_path)
    assert len(res.errors) == 1
    assert res.errors[0][0] == a and "locked" in res.errors[0][1]
    assert a.exists()
    assert not b.exists() and not c.exists()
    assert (a.parent / "03_02.html").read_bytes() == b"b"
    assert (a.parent / "03_03.html").read_bytes() == b"c"
    assert sorted(old for old, _ in res.renamed) == [b, c]


def test_migrate_collects_listdir_errors(tmp_path, monkeypatch):
    a = _mk(tmp_path, "odds", "20240105", "03_1.html")
    bad = _mk(tmp_path, "beforeinfo", "20240105", "03_1.html").parent
    real_iterdir = Path.iterdir

    def flaky(self):
        if self == bad:
            raise PermissionError("denied")
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", flaky)
    res = migrate_legacy_names(tmp_path)
    assert [p for p, _ in res.errors] == [bad]
    assert (a.parent / "03_01.html").exists()


def test_migrate_without_pages_dir(tmp_path):
    res = migrate_legacy_names(tmp_path / "nothing")
    assert res.renamed == [] and res.conflicts == []


_REAL = sorted(REAL_PAGES.glob("*/**/*.html")) if REAL_PAGES.is_dir() else []


@pytest.mark.skipif(not _REAL, reason="tests/fixtures/real/pages/ に実ページが無い")
def test_real_pages_pass_shape_check():
    checked = 0
    for kind, other in (("odds", "beforeinfo"), ("beforeinfo", "odds")):
        for f in (REAL_PAGES / kind).rglob("*.html"):
            body = f.read_bytes()
            assert looks_like_page(kind, body), f
            assert not looks_like_page(other, body), f
            checked += 1
    assert checked
