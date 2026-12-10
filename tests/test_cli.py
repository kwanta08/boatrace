import datetime as dt
import re
from pathlib import Path

import pytest
import requests

from boatev.cli import COMMANDS, main

NAMES = [
    "download",
    "parse",
    "odds",
    "beforeinfo",
    "pageparse",
    "features",
    "train",
    "backtest",
    "today",
    "precheck",
]


def test_command_list():
    assert list(COMMANDS) == NAMES


def test_help_lists_all(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for name in NAMES:
        assert name in out


IMPLEMENTED = (
    "precheck",
    "download",
    "parse",
    "odds",
    "beforeinfo",
    "pageparse",
    "features",
    "train",
)


@pytest.mark.parametrize("name", [n for n in NAMES if n not in IMPLEMENTED])
def test_stub_exit_code(name, capsys):
    assert main([name]) == 2
    captured = capsys.readouterr()
    assert "未実装" in captured.err
    assert captured.out == ""


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def valid_config(tmp_path) -> Path:
    """config.example.yaml を写し、paths.data_dir を tmp_path 配下に向けた有効な設定。"""
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    data_dir = (tmp_path / "data").as_posix()
    text, n = re.subn(r"(?m)^(\s*data_dir:).*$", lambda m: f"{m.group(1)} {data_dir}", text)
    assert n == 1
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("ネットワークに出てはいけない")

    monkeypatch.setattr(requests.Session, "get", boom)


@pytest.mark.parametrize(
    ("argv_fn", "reason"),
    [
        pytest.param(
            lambda t: ["--from", "2024-01-06", "--to", "2024-01-05"],
            "--from が --to より後",
            id="from-after-to",
        ),
        pytest.param(
            lambda t: ["--from", "2024-01-05", "--to", (t + dt.timedelta(days=1)).isoformat()],
            "--to が今日",
            id="to-tomorrow",
        ),
    ],
)
def test_download_rejects_bad_date_ranges(argv_fn, reason, valid_config, no_network, capsys):
    argv = ["download", *argv_fn(dt.date.today()), "--config", str(valid_config)]
    assert main(argv) == 2
    assert reason in capsys.readouterr().err


def test_download_rejects_bad_date_format(valid_config, no_network):
    argv = ["download", "--from", "2024/01/05", "--to", "2024-01-06", "--config", str(valid_config)]
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


def test_download_missing_config_exits_2(tmp_path, no_network, capsys):
    missing = tmp_path / "no-such-config.yaml"
    argv = ["download", "--from", "2024-01-05", "--to", "2024-01-06", "--config", str(missing)]
    assert main(argv) == 2
    assert "設定エラー" in capsys.readouterr().err


@pytest.fixture
def recorded(monkeypatch):
    calls: list[dict] = []

    def fake(cfg, start, end, *, force=False, today=None, **kw):
        calls.append({"cfg": cfg, "start": start, "end": end, "force": force, "today": today})
        return 7

    monkeypatch.setattr("boatev.download.run_download", fake)
    return calls


def test_download_accepts_to_today(valid_config, recorded):
    today = dt.date.today()
    argv = ["download", "--from", today.isoformat(), "--to", today.isoformat()]
    assert main([*argv, "--config", str(valid_config)]) == 7
    assert len(recorded) == 1
    assert recorded[0]["end"] == today


@pytest.mark.parametrize("force", [True, False])
def test_download_passes_args_to_run_download(force, valid_config, recorded, tmp_path):
    argv = ["download", "--from", "2024-01-05", "--to", "2024-01-07"]
    if force:
        argv.append("--force")
    assert main([*argv, "--config", str(valid_config)]) == 7  # 戻り値をそのまま返す
    (c,) = recorded
    assert c["start"] == dt.date(2024, 1, 5)
    assert c["end"] == dt.date(2024, 1, 7)
    assert c["force"] is force
    assert c["today"] == dt.date.today()
    assert c["cfg"].data_dir == tmp_path / "data"


PAGE_KINDS = ["odds", "beforeinfo"]


@pytest.mark.parametrize("name", PAGE_KINDS)
@pytest.mark.parametrize(
    ("argv_fn", "reason"),
    [
        pytest.param(
            lambda t: ["--from", "2024-01-06", "--to", "2024-01-05"],
            "--from が --to より後",
            id="from-after-to",
        ),
        pytest.param(
            lambda t: ["--from", "2024-01-05", "--to", t.isoformat()],
            "--to が今日",
            id="to-today",
        ),
        pytest.param(
            lambda t: ["--from", "2024-01-05", "--to", (t + dt.timedelta(days=1)).isoformat()],
            "--to が今日",
            id="to-tomorrow",
        ),
    ],
)
def test_page_rejects_bad_date_ranges(name, argv_fn, reason, valid_config, no_network, capsys):
    argv = [name, *argv_fn(dt.date.today()), "--config", str(valid_config)]
    assert main(argv) == 2
    assert reason in capsys.readouterr().err


@pytest.mark.parametrize("name", PAGE_KINDS)
def test_page_rejects_bad_date_format(name, valid_config, no_network):
    argv = [name, "--from", "2024/01/05", "--to", "2024-01-06", "--config", str(valid_config)]
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


@pytest.mark.parametrize("name", PAGE_KINDS)
def test_page_missing_config_exits_2(name, tmp_path, no_network, capsys):
    missing = tmp_path / "no-such-config.yaml"
    argv = [name, "--from", "2024-01-05", "--to", "2024-01-06", "--config", str(missing)]
    assert main(argv) == 2
    assert "設定エラー" in capsys.readouterr().err


@pytest.fixture
def recorded_page(monkeypatch):
    calls: list[dict] = []

    def fake(cfg, kind, start, end, *, jcds=None, rnos=None, force=False, today=None, **kw):
        calls.append(
            {
                "cfg": cfg,
                "kind": kind,
                "start": start,
                "end": end,
                "jcds": jcds,
                "rnos": rnos,
                "force": force,
                "today": today,
            }
        )
        return 9

    monkeypatch.setattr("boatev.pagefetch.run_pagefetch", fake)
    return calls


@pytest.mark.parametrize("name", PAGE_KINDS)
def test_page_passes_defaults(name, valid_config, recorded_page, tmp_path, no_network):
    argv = [name, "--from", "2024-01-05", "--to", "2024-01-07", "--config", str(valid_config)]
    assert main(argv) == 9
    (c,) = recorded_page
    assert c["kind"] == name
    assert c["start"] == dt.date(2024, 1, 5)
    assert c["end"] == dt.date(2024, 1, 7)
    assert c["jcds"] is None
    assert c["rnos"] is None
    assert c["force"] is False
    assert c["today"] == dt.date.today()
    assert c["cfg"].data_dir == tmp_path / "data"


@pytest.mark.parametrize("name", PAGE_KINDS)
def test_page_passes_options(name, valid_config, recorded_page, no_network):
    argv = [name, "--from", "2024-01-05", "--to", "2024-01-05", "--jcd", "3,5", "--rno", "1,12"]
    assert main([*argv, "--force", "--config", str(valid_config)]) == 9
    (c,) = recorded_page
    assert c["jcds"] == ["03", "05"]
    assert c["rnos"] == [1, 12]
    assert c["force"] is True


@pytest.mark.parametrize("name", PAGE_KINDS)
def test_page_rejects_unknown_args(name):
    with pytest.raises(SystemExit) as e:
        main([name, "--from", "2024-01-05", "--to", "2024-01-05", "--bogus"])
    assert e.value.code == 2


def test_download_rejects_unknown_args(capsys):
    with pytest.raises(SystemExit) as e:
        main(["download", "--from", "2024-01-05", "--to", "2024-01-05", "--bogus"])
    assert e.value.code == 2


@pytest.fixture
def recorded_parse(monkeypatch):
    calls: list[dict] = []

    def fake(cfg, start=None, end=None, *, force=False, **kw):
        calls.append({"cfg": cfg, "start": start, "end": end, "force": force})
        return 5

    monkeypatch.setattr("boatev.parse.run_parse", fake)
    return calls


def test_parse_passes_defaults(valid_config, recorded_parse, tmp_path, no_network):
    assert main(["parse", "--config", str(valid_config)]) == 5
    (c,) = recorded_parse
    assert (c["start"], c["end"], c["force"]) == (None, None, False)
    assert c["cfg"].data_dir == tmp_path / "data"


def test_parse_passes_options(valid_config, recorded_parse, no_network):
    argv = ["parse", "--from", "2024-01-05", "--to", "2024-01-07", "--force"]
    assert main([*argv, "--config", str(valid_config)]) == 5
    (c,) = recorded_parse
    assert c["start"] == dt.date(2024, 1, 5)
    assert c["end"] == dt.date(2024, 1, 7)
    assert c["force"] is True


def test_parse_accepts_from_only(valid_config, recorded_parse, no_network):
    assert main(["parse", "--from", "2024-01-05", "--config", str(valid_config)]) == 5
    assert recorded_parse[0]["end"] is None


def test_parse_rejects_from_after_to(valid_config, recorded_parse, no_network, capsys):
    argv = ["parse", "--from", "2024-01-06", "--to", "2024-01-05", "--config", str(valid_config)]
    assert main(argv) == 2
    assert "--from が --to より後" in capsys.readouterr().err
    assert recorded_parse == []


def test_parse_missing_config_exits_2(tmp_path, no_network, capsys):
    assert main(["parse", "--config", str(tmp_path / "no-such-config.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err


def test_parse_rejects_bad_date_format(valid_config, no_network):
    with pytest.raises(SystemExit) as e:
        main(["parse", "--from", "2024/01/05", "--config", str(valid_config)])
    assert e.value.code == 2


def test_parse_rejects_unknown_args():
    with pytest.raises(SystemExit) as e:
        main(["parse", "--bogus"])
    assert e.value.code == 2


def test_parse_runs_on_empty_data_dir(valid_config, no_network, capsys):
    assert main(["parse", "--config", str(valid_config)]) == 0
    assert "対象 0 日" in capsys.readouterr().out


@pytest.fixture
def recorded_pageparse(monkeypatch):
    calls: list[dict] = []

    def fake(cfg, start=None, end=None, *, force=False, **kw):
        calls.append({"cfg": cfg, "start": start, "end": end, "force": force, **kw})
        return 5

    monkeypatch.setattr("boatev.pageparse.run_pageparse", fake)
    return calls


def test_pageparse_passes_defaults(valid_config, recorded_pageparse, tmp_path, no_network):
    assert main(["pageparse", "--config", str(valid_config)]) == 5
    (c,) = recorded_pageparse
    assert (c["start"], c["end"], c["force"]) == (None, None, False)
    assert c["cfg"].data_dir == tmp_path / "data"


def test_pageparse_passes_options(valid_config, recorded_pageparse, no_network):
    argv = ["pageparse", "--from", "2024-01-05", "--to", "2024-01-07", "--force"]
    assert main([*argv, "--config", str(valid_config)]) == 5
    (c,) = recorded_pageparse
    assert (c["start"], c["end"], c["force"]) == (dt.date(2024, 1, 5), dt.date(2024, 1, 7), True)


def test_pageparse_rejects_from_after_to(valid_config, recorded_pageparse, no_network, capsys):
    argv = ["pageparse", "--from", "2024-01-06", "--to", "2024-01-05"]
    assert main([*argv, "--config", str(valid_config)]) == 2
    assert "--from が --to より後" in capsys.readouterr().err
    assert recorded_pageparse == []


def test_pageparse_missing_config_exits_2(tmp_path, no_network, capsys):
    assert main(["pageparse", "--config", str(tmp_path / "no-such-config.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err


def test_pageparse_rejects_unknown_args():
    with pytest.raises(SystemExit) as e:
        main(["pageparse", "--bogus"])
    assert e.value.code == 2


def test_pageparse_runs_on_empty_data_dir(valid_config, no_network, capsys):
    assert main(["pageparse", "--config", str(valid_config)]) == 0
    assert "対象 0 日" in capsys.readouterr().out


@pytest.fixture
def recorded_features(monkeypatch):
    calls: list[dict] = []

    def fake(cfg, start=None, end=None, *, force=False, **kw):
        calls.append({"cfg": cfg, "start": start, "end": end, "force": force, **kw})
        return 5

    monkeypatch.setattr("boatev.features.run_features", fake)
    return calls


def test_features_help(capsys):
    with pytest.raises(SystemExit) as e:
        main(["features", "--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for opt in ("--from", "--to", "--force", "--config"):
        assert opt in out


def test_features_passes_args(valid_config, recorded_features, tmp_path, no_network):
    assert main(["features", "--config", str(valid_config)]) == 5
    argv = ["features", "--from", "2024-01-05", "--to", "2024-01-07", "--force"]
    assert main([*argv, "--config", str(valid_config)]) == 5
    c0, c1 = recorded_features
    assert (c0["start"], c0["end"], c0["force"]) == (None, None, False)
    assert c0["cfg"].data_dir == tmp_path / "data"
    assert (c1["start"], c1["end"], c1["force"]) == (dt.date(2024, 1, 5), dt.date(2024, 1, 7), True)


def test_features_from_after_to(valid_config, recorded_features, no_network, capsys):
    argv = ["features", "--from", "2024-01-06", "--to", "2024-01-05"]
    assert main([*argv, "--config", str(valid_config)]) == 2
    assert "--from が --to より後" in capsys.readouterr().err
    assert recorded_features == []


def test_features_bad_config(tmp_path, no_network, capsys):
    assert main(["features", "--config", str(tmp_path / "no-such-config.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err


def test_features_rejects_unknown_args():
    with pytest.raises(SystemExit) as e:
        main(["features", "--bogus"])
    assert e.value.code == 2


def test_features_runs_on_empty_data_dir(valid_config, no_network, capsys):
    assert main(["features", "--config", str(valid_config)]) == 0
    assert "対象 0 日" in capsys.readouterr().out
