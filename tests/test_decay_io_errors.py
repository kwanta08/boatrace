"""s28 シャドー補正の入出力の失敗の扱い（W1 評価 R1 の指摘 1・2）。

- 1 日分の select・scored の書き込みが OSError（Windows で読み手がいると os.replace が
  PermissionError）でも、ほかの日の select・scored と summary は書かれ、終了 1
- params/ に読めない・検査を通らない v<N>.json があれば、正式版の自動作成を見送って理由を出す
  （一時的に読めないだけで正式版を増やさない）
- 版の書き込み（os.link）が OSError でも run_estimate は例外を外へ出さず終了 1、残骸を残さない

データは合成（`decay_helpers`）。ネットワークに出ない。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from decay_helpers import D1, D2, D3, D4, Race, at, make_cfg, write_day

from boatev import betslog, betting, decay

NOW = at(D4, 23)


def build(cfg) -> None:
    write_day(cfg, D1, [Race(rno=1), Race(rno=2, skip_reason=betting.SKIP_DAILY_STOP_LOSS)])
    write_day(cfg, D2, [Race(rno=1), Race(jcd="20", rno=2)])
    write_day(cfg, D3, [Race(rno=1)])


def out_of(capsys) -> str:
    c = capsys.readouterr()
    return c.out + c.err


def fail_replace_for(monkeypatch, target: Path) -> list[Path]:
    """target への `betslog._replace_atomic` だけ PermissionError にする（呼ばれた先を返す）。"""
    real = betslog._replace_atomic
    hit: list[Path] = []

    def fake(dest, write):
        if Path(dest) == target:
            hit.append(Path(dest))
            raise PermissionError(13, "別のプロセスが使用中", str(dest))
        return real(dest, write)

    monkeypatch.setattr(betslog, "_replace_atomic", fake)
    return hit


@pytest.mark.parametrize("which", ["select", "scored"])
def test_one_day_write_failure_keeps_other_days_and_summary(
    tmp_path: Path, capsys, monkeypatch, which: str
) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    data = cfg.data_dir
    target = (decay.select_path if which == "select" else decay.scored_path)(data, D2)
    hit = fail_replace_for(monkeypatch, target)
    assert decay.run_update(cfg, now=NOW) == 1
    assert hit == [target]
    out = out_of(capsys)
    assert "2026-01-14" in out
    assert not target.exists()
    for d in (D1, D3):
        assert decay.select_path(data, d).is_file()
        assert decay.scored_path(data, d).is_file()
    if which == "scored":
        assert decay.select_path(data, D2).is_file()  # 選別は書けた
    ddir = decay.decay_dir(data)
    summary = json.loads((ddir / "summary.json").read_text(encoding="utf-8"))
    assert "2026-01-13" in summary["settled_days"] and "2026-01-15" in summary["settled_days"]
    assert "2026-01-14" not in summary["settled_days"]
    assert (ddir / "summary.txt").read_text(encoding="utf-8").strip()

    # 次の晩は書ける：その日も揃う
    monkeypatch.undo()
    assert decay.run_update(cfg, now=NOW) == 0
    assert target.is_file()
    out_of(capsys)


def test_summary_write_failure_exits_1_but_keeps_days(tmp_path: Path, capsys, monkeypatch) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    target = decay.decay_dir(cfg.data_dir) / "summary.json"
    fail_replace_for(monkeypatch, target)
    assert decay.run_update(cfg, now=NOW) == 1
    assert decay.select_path(cfg.data_dir, D3).is_file()
    assert not target.exists()
    assert "summary.json" in out_of(capsys)


@pytest.fixture
def short_period(monkeypatch):
    monkeypatch.setattr(decay, "OFFICIAL_FROM", D1)
    monkeypatch.setattr(decay, "OFFICIAL_DAYS", 2)
    monkeypatch.setattr(decay, "OFFICIAL_MIN_N", 1)


def officials(cfg) -> list[dict]:
    good, _ = decay.load_params(cfg.data_dir)
    return [p for p in good if p["status"] == "official"]


def params_state(cfg) -> dict[str, bytes]:
    d = decay.decay_dir(cfg.data_dir) / "params"
    return {p.name: p.read_bytes() for p in sorted(d.iterdir())} if d.is_dir() else {}


def test_unreadable_official_does_not_create_another(
    tmp_path: Path, capsys, monkeypatch, short_period
) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    assert decay.run_update(cfg, now=at(D3, 23)) == 0
    (off,) = officials(cfg)
    assert off["version"] == 1
    out_of(capsys)
    frozen = params_state(cfg)

    v1 = decay.params_path(cfg.data_dir, 1)
    real = Path.read_text

    def flaky(self, *a, **k):
        if self == v1:
            raise PermissionError(13, "別のプロセスが使用中", str(self))
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", flaky)
    assert decay.run_update(cfg, now=NOW) == 0
    out = out_of(capsys)
    assert "見送" in out and "v1.json" in out
    assert params_state(cfg) == frozen  # 正式版を増やさない
    head = (decay.decay_dir(cfg.data_dir) / "summary.txt").read_text(encoding="utf-8")
    assert "見送" in "".join(head.splitlines()[:3])

    monkeypatch.undo()
    assert decay.run_update(cfg, now=NOW) == 0
    assert params_state(cfg) == frozen
    summary = json.loads(
        (decay.decay_dir(cfg.data_dir) / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["official"]["version"] == 1 and summary["primary_version"] == 1
    out_of(capsys)


def test_broken_params_file_blocks_auto_official(tmp_path: Path, capsys, short_period) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    bad = decay.params_path(cfg.data_dir, 1)
    bad.parent.mkdir(parents=True)
    bad.write_text("{broken", encoding="utf-8")
    assert decay.run_update(cfg, now=NOW) == 0
    assert "見送" in out_of(capsys)
    assert officials(cfg) == []
    assert params_state(cfg) == {"v1.json": b"{broken"}
    # 手動の --estimate --official は従来どおり作れる
    assert decay.run_estimate(cfg, start=D1, end=D2, official=True, now=NOW) == 0
    assert [p["version"] for p in officials(cfg)] == [2]
    out_of(capsys)


def test_estimate_link_failure_exits_1_without_leftovers(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)

    def no_link(src, dst):
        raise OSError(1, "hard links are not supported", str(dst))

    monkeypatch.setattr(os, "link", no_link)
    assert decay.run_estimate(cfg, start=D1, end=D2, now=NOW) == 1
    assert "v1" in out_of(capsys)
    pdir = decay.params_path(cfg.data_dir, 1).parent
    assert list(pdir.iterdir()) == []
