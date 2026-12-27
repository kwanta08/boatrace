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
    "autorun",
    "weekly",
    "decay",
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
    "backtest",
    "today",
    "autorun",
    "weekly",
    "decay",
)


def test_all_commands_implemented(monkeypatch, capsys):
    """全コマンドが実装済み。スタブの分岐（EXIT_NOT_IMPLEMENTED）は一覧に無いコマンドで残る。"""
    from boatev import cli

    assert set(cli.IMPLEMENTED_COMMANDS) == set(NAMES) == set(IMPLEMENTED)
    monkeypatch.setitem(cli.COMMANDS, "stubcmd", "未実装のコマンド（テスト用）")
    assert main(["stubcmd"]) == cli.EXIT_NOT_IMPLEMENTED == 2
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


# ---------------------------------------------------------------- backtest CLI テスト


def _tree_state(path: Path) -> tuple[tuple[str, int, int], ...] | None:
    if not path.exists():
        return None
    return tuple(
        sorted(
            (str(p.relative_to(path)), p.stat().st_mtime_ns, p.stat().st_size)
            for p in path.rglob("*")
        )
    )


@pytest.fixture
def backtest_config(tmp_path) -> Path:
    """data_dir / models_dir / reports_dir をすべて tmp_path 配下に向けた有効な設定。"""
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    for key, sub in (("data_dir", "data"), ("models_dir", "models"), ("reports_dir", "reports")):
        target = (tmp_path / sub).as_posix()
        text, n = re.subn(
            rf"(?m)^(\s*{key}:).*$",
            lambda m, t=target: f"{m.group(1)} {t}",
            text,
        )
        assert n == 1
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def recorded_backtest(monkeypatch):
    calls: list[dict] = []

    def fake(
        cfg,
        *,
        period_name=None,
        start=None,
        end=None,
        confirm_gate1=False,
        initial_bankroll_yen=None,
        bootstrap_resamples=10000,
        bootstrap_seed=42,
        out_dir=None,
        **kw,
    ):
        calls.append(
            {
                "cfg": cfg,
                "period_name": period_name,
                "start": start,
                "end": end,
                "confirm_gate1": confirm_gate1,
                "initial_bankroll_yen": initial_bankroll_yen,
                "bootstrap_resamples": bootstrap_resamples,
                "bootstrap_seed": bootstrap_seed,
                "out_dir": out_dir,
                **kw,
            }
        )
        return 6

    monkeypatch.setattr("boatev.backtest.run_backtest", fake)
    return calls


def test_no_stub_commands_remain():
    assert [n for n in NAMES if n not in IMPLEMENTED] == []


def test_backtest_help(capsys):
    with pytest.raises(SystemExit) as e:
        main(["backtest", "--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for opt in (
        "--period",
        "--from",
        "--to",
        "--confirm-gate1",
        "--bankroll",
        "--virtual-bankroll",
        "--bootstrap-n",
        "--seed",
        "--out-dir",
        "--config",
        "valid",
        "train",
        "test",
    ):
        assert opt in out


def test_backtest_defaults_to_valid_period(
    backtest_config, recorded_backtest, tmp_path, no_network
):
    assert main(["backtest", "--config", str(backtest_config)]) == 6
    (c,) = recorded_backtest
    assert c["period_name"] == "valid"
    assert c["start"] is None
    assert c["end"] is None
    assert c["confirm_gate1"] is False
    assert c["initial_bankroll_yen"] is None
    assert c["bootstrap_resamples"] == 10000
    assert c["bootstrap_seed"] == 42
    assert c["out_dir"] is None
    assert c["cfg"].data_dir == tmp_path / "data"
    assert c["cfg"].models_dir == tmp_path / "models"
    assert c["cfg"].reports_dir == tmp_path / "reports"


def test_backtest_passes_all_options(backtest_config, recorded_backtest, tmp_path, no_network):
    out_dir = tmp_path / "custom_out"
    argv_custom = [
        "backtest",
        "--from",
        "2024-07-01",
        "--to",
        "2024-07-31",
        "--bankroll",
        "50000",
        "--bootstrap-n",
        "500",
        "--seed",
        "-7",
        "--out-dir",
        str(out_dir),
        "--config",
        str(backtest_config),
    ]
    assert main(argv_custom) == 6

    argv_zero_bankroll = [
        "backtest",
        "--period",
        "train",
        "--bankroll",
        "0",
        "--config",
        str(backtest_config),
    ]
    assert main(argv_zero_bankroll) == 6

    argv_gate1 = [
        "backtest",
        "--period",
        "test",
        "--confirm-gate1",
        "--virtual-bankroll",
        "100000",
        "--seed",
        "99",
        "--config",
        str(backtest_config),
    ]
    assert main(argv_gate1) == 6

    c_custom, c_train, c_gate1 = recorded_backtest
    assert c_custom["period_name"] is None
    assert c_custom["start"] == dt.date(2024, 7, 1)
    assert c_custom["end"] == dt.date(2024, 7, 31)
    assert c_custom["confirm_gate1"] is False
    assert c_custom["initial_bankroll_yen"] == 50000
    assert c_custom["bootstrap_resamples"] == 500
    assert c_custom["bootstrap_seed"] == -7
    assert c_custom["out_dir"] == out_dir

    assert c_train["period_name"] == "train"
    assert c_train["start"] is None
    assert c_train["end"] is None
    assert c_train["initial_bankroll_yen"] == 0
    assert c_train["confirm_gate1"] is False

    assert c_gate1["period_name"] == "test"
    assert c_gate1["start"] is None
    assert c_gate1["end"] is None
    assert c_gate1["confirm_gate1"] is True
    assert c_gate1["bootstrap_resamples"] == 10000
    assert c_gate1["bootstrap_seed"] == 99
    assert c_gate1["virtual_bankroll_yen"] == 100000


@pytest.mark.parametrize("code", [0, 1, 2, 130])
def test_backtest_forwards_exit_codes(code, backtest_config, monkeypatch, no_network):
    monkeypatch.setattr("boatev.backtest.run_backtest", lambda *a, **kw: code)
    assert main(["backtest", "--config", str(backtest_config)]) == code


@pytest.mark.parametrize(
    "extra_argv",
    [
        ["--period", "valid", "--from", "2024-07-01", "--to", "2024-07-31"],
        ["--period", "train", "--from", "2024-01-01"],
        ["--period", "test", "--to", "2025-07-10", "--confirm-gate1"],
    ],
)
def test_backtest_rejects_period_with_from_or_to(
    extra_argv, backtest_config, recorded_backtest, no_network, capsys
):
    assert main(["backtest", *extra_argv, "--config", str(backtest_config)]) == 2
    assert "併用" in capsys.readouterr().err
    assert recorded_backtest == []


@pytest.mark.parametrize(
    "extra_argv",
    [
        ["--from", "2024-07-01"],
        ["--to", "2024-07-31"],
    ],
)
def test_backtest_rejects_one_sided_from_or_to(
    extra_argv, backtest_config, recorded_backtest, no_network, capsys
):
    assert main(["backtest", *extra_argv, "--config", str(backtest_config)]) == 2
    err = capsys.readouterr().err
    assert "--from" in err and "--to" in err
    assert recorded_backtest == []


def test_backtest_rejects_from_after_to(backtest_config, recorded_backtest, no_network, capsys):
    argv = [
        "backtest",
        "--from",
        "2024-07-10",
        "--to",
        "2024-07-09",
        "--config",
        str(backtest_config),
    ]
    assert main(argv) == 2
    assert "--from が --to より後" in capsys.readouterr().err
    assert recorded_backtest == []


@pytest.mark.parametrize(
    "extra_argv",
    [
        ["--confirm-gate1"],
        ["--period", "valid", "--confirm-gate1"],
        ["--period", "train", "--confirm-gate1"],
        ["--from", "2024-07-01", "--to", "2024-07-31", "--confirm-gate1"],
    ],
)
def test_backtest_rejects_confirm_gate1_on_non_test_period(
    extra_argv, backtest_config, recorded_backtest, no_network, capsys
):
    assert main(["backtest", *extra_argv, "--config", str(backtest_config)]) == 2
    assert "--confirm-gate1" in capsys.readouterr().err
    assert recorded_backtest == []


def test_backtest_rejects_test_without_confirm_gate1_before_loading_config(
    tmp_path, monkeypatch, recorded_backtest, no_network, capsys
):
    def forbid_load_config(*a, **kw):
        raise AssertionError("confirm-gate1 無しの拒否時は設定・データ・記録を読んではいけない")

    monkeypatch.setattr("boatev.config.load_config", forbid_load_config)
    missing_cfg = tmp_path / "no-such-config.yaml"
    assert main(["backtest", "--period", "test", "--config", str(missing_cfg)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "警告" in captured.err
    assert "--confirm-gate1" in captured.err
    assert recorded_backtest == []


@pytest.mark.parametrize("n", ["1", "9999", "10001"])
def test_backtest_rejects_test_with_non_default_bootstrap_n_before_loading_config(
    n, tmp_path, monkeypatch, recorded_backtest, no_network, capsys
):
    def forbid_load_config(*a, **kw):
        raise AssertionError("bootstrap-n 不正の拒否時は設定を読んではいけない")

    monkeypatch.setattr("boatev.config.load_config", forbid_load_config)
    missing_cfg = tmp_path / "no-such-config.yaml"
    argv = [
        "backtest",
        "--period",
        "test",
        "--confirm-gate1",
        "--virtual-bankroll",
        "100000",
        "--bootstrap-n",
        n,
    ]
    assert main([*argv, "--config", str(missing_cfg)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--bootstrap-n" in captured.err
    assert "10000" in captured.err
    assert recorded_backtest == []


@pytest.mark.parametrize(
    ("start_s", "end_s"),
    [
        ("2025-06-30", "2025-07-01"),
        ("2026-06-30", "2026-07-01"),
        ("2025-08-01", "2025-08-10"),
        ("2025-01-01", "2026-12-31"),
    ],
)
def test_backtest_rejects_custom_range_overlapping_test_period(
    start_s, end_s, backtest_config, recorded_backtest, no_network, capsys
):
    argv = [
        "backtest",
        "--from",
        start_s,
        "--to",
        end_s,
        "--config",
        str(backtest_config),
    ]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "テスト期間" in err and "重複" in err
    assert recorded_backtest == []


@pytest.mark.parametrize(
    "bad_argv",
    [
        ["backtest", "--bankroll", "-1"],
        ["backtest", "--bankroll=-100"],
        ["backtest", "--bankroll", "abc"],
    ],
)
def test_backtest_rejects_negative_or_invalid_bankroll(bad_argv, no_network):
    with pytest.raises(SystemExit) as e:
        main(bad_argv)
    assert e.value.code == 2


@pytest.mark.parametrize(
    "bad_argv",
    [
        ["backtest", "--bootstrap-n", "0"],
        ["backtest", "--bootstrap-n", "-10"],
        ["backtest", "--bootstrap-n", "abc"],
    ],
)
def test_backtest_rejects_non_positive_or_invalid_bootstrap_n(bad_argv, no_network):
    with pytest.raises(SystemExit) as e:
        main(bad_argv)
    assert e.value.code == 2


def test_backtest_missing_config_exits_2(tmp_path, recorded_backtest, no_network, capsys):
    assert main(["backtest", "--config", str(tmp_path / "no-such-config.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err
    assert recorded_backtest == []


@pytest.mark.parametrize(
    "bad_argv",
    [
        ["backtest", "--bogus"],
        ["backtest", "--period", "invalid"],
        ["backtest", "--from", "2024/07/01", "--to", "2024-07-02"],
        ["backtest", "--seed", "not-an-int"],
    ],
)
def test_backtest_rejects_unknown_or_malformed_args(bad_argv, no_network):
    with pytest.raises(SystemExit) as e:
        main(bad_argv)
    assert e.value.code == 2


def _save_cli_test_models(models_dir: Path) -> str:
    import lightgbm as lgb
    import numpy as np

    from boatev import blend, model

    rng = np.random.default_rng(77)
    n_rows = 120
    x = rng.normal(size=(n_rows, len(model.MODEL_FEATURES)))
    boats = np.tile(np.arange(1, 7), n_rows // 6)
    x[:, model.MODEL_FEATURES.index("boat")] = boats
    for col_name in model.MODEL_CATEGORICAL:
        x[:, model.MODEL_FEATURES.index(col_name)] = rng.integers(1, 4, size=n_rows)
    y = (boats == 1).astype(np.float64)
    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(model.MODEL_FEATURES),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=4)
    model.save_fundamental(
        models_dir,
        booster.model_to_string(num_iteration=4),
        {"temperature": 0.9, "features": list(model.MODEL_FEATURES)},
    )
    sha = model.load_fundamental(models_dir).meta["model_sha256"]
    blend.save_blend(models_dir, 0.8, 0.3, sha, {"temperature": 0.9})
    return sha


def _place_cli_test_day(data_dir: Path, date: dt.date) -> None:
    from boatev import features, pageparse, parse

    jcd = "01"
    classes = ("A1", "A2", "B1", "B2", "B1", "A2")
    winds = tuple(features.WIND_CODES.keys())
    races, entries, results, payouts, odds_rows = [], [], [], [], []
    fetched = dt.datetime(date.year, date.month, date.day, 16, 0, tzinfo=pageparse.JST)
    for rno in range(1, 3):
        r_id = f"{date:%Y%m%d}{jcd}{rno:02d}"
        races.append(
            {
                "race_id": r_id,
                "date": date,
                "jcd": jcd,
                "venue": "桐生",
                "rno": rno,
                "race_name": "一般",
                "grade": None,
                "event_name": "CLIE2E",
                "distance": 1800,
                "close_time": dt.time(11 + rno, 0),
                "entry_fixed": False,
                "weather": "晴",
                "wind_dir": winds[(date.day + rno) % len(winds)],
                "wind_speed": 2,
                "wave": 1,
                "canceled": False,
            }
        )
        base_odds = {1: 2.4, 2: 4.5, 3: 6.5, 4: 10.0, 5: 14.0, 6: 20.0}
        for b in range(1, 7):
            entries.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "racer_id": 5200 + b,
                    "name": f"選手{b}",
                    "age": 26 + b,
                    "branch": "東京",
                    "weight": 52,
                    "class": classes[b - 1],
                    "nat_win": 7.4 - 0.4 * (b - 1),
                    "nat_2r": 50.0 - 3.0 * (b - 1),
                    "loc_win": 7.1 - 0.3 * (b - 1),
                    "loc_2r": 46.0 - 2.5 * (b - 1),
                    "motor_no": 20 + b,
                    "motor_2r": 40.0,
                    "boat_no": 70 + b,
                    "boat_2r": 36.0,
                }
            )
            results.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "racer_id": 5200 + b,
                    "course": b,
                    "exhibition_time": 6.72 + b * 0.01,
                    "st": 0.14,
                    "finish": b,
                    "status": None,
                    "status_code": None,
                    "race_time": 110.0 + b,
                }
            )
            odds_rows.append(
                {
                    "race_id": r_id,
                    "boat": b,
                    "snapshot": "final",
                    "odds": base_odds[b],
                    "fetched_at": fetched,
                }
            )
        payouts.append(
            {
                "race_id": r_id,
                "bet_type": "win",
                "combo": "1",
                "payout_yen": 240,
                "popularity": 1,
            }
        )

    meta = {parse._META_B: "b1", parse._META_K: "k1", parse._META_VERSION: parse.PARSE_VERSION}
    parse.write_tables(
        data_dir,
        date,
        {"races": races, "entries": entries, "results": results, "payouts": payouts},
        meta,
        parse.SCHEMAS,
    )
    races_by_id = {r["race_id"]: r for r in races}
    before_rows = sorted(
        pageparse.k_proxy_rows(results, races_by_id),
        key=lambda r: (r["race_id"], r["boat"]),
    )
    p_meta = {
        pageparse._META_PAGES: "p1",
        pageparse._META_KPROXY: pageparse._kproxy_src(data_dir, date),
        pageparse._META_VERSION: pageparse.PAGEPARSE_VERSION,
    }
    parse.write_tables(
        data_dir,
        date,
        {"odds_win": odds_rows, "before_info": before_rows},
        p_meta,
        pageparse.SCHEMAS,
    )


def test_backtest_clean_failure_on_empty_data_dir(backtest_config, tmp_path, no_network, capsys):
    repo_before = {n: _tree_state(ROOT / n) for n in ("models", "reports")}

    # 1) モデル不在 + 空 data_dir でも終了 1 でレポート未作成
    assert main(["backtest", "--period", "valid", "--config", str(backtest_config)]) == 1
    assert "エラー:" in capsys.readouterr().err
    assert not (tmp_path / "reports").exists()

    # 2) モデル配置済み + 空 data_dir でデータ不足として終了 1・レポート未作成
    _save_cli_test_models(tmp_path / "models")
    assert main(["backtest", "--period", "valid", "--config", str(backtest_config)]) == 1
    err = capsys.readouterr().err
    assert "データ不足" in err
    assert not (tmp_path / "reports").exists()

    repo_after = {n: _tree_state(ROOT / n) for n in ("models", "reports")}
    assert repo_before == repo_after


def test_backtest_e2e_valid_generates_reports_without_touching_repo_dirs(
    backtest_config, tmp_path, no_network, capsys
):
    from boatev import features
    from boatev.config import load_config

    repo_before = {n: _tree_state(ROOT / n) for n in ("models", "reports")}
    cfg = load_config(backtest_config)
    for d in (dt.date(2024, 7, 1), dt.date(2024, 7, 2)):
        _place_cli_test_day(cfg.data_dir, d)
    assert features.run_features(cfg) == 0
    capsys.readouterr()
    sha = _save_cli_test_models(cfg.models_dir)

    assert main(["backtest", "--period", "valid", "--config", str(backtest_config)]) == 0
    captured = capsys.readouterr()
    assert "バックテスト完了" in captured.out
    assert captured.err == ""

    reports_dir = tmp_path / "reports"
    assert not (reports_dir / "gate1_judgment.json").exists()
    subdirs = [p for p in reports_dir.iterdir() if p.is_dir()]
    assert len(subdirs) == 1
    valid_dir = subdirs[0]
    assert valid_dir.name.startswith("valid_")

    expected_files = ["bets.csv", "monthly.csv", "odds_bands.csv", "report.html", "summary.csv"]
    assert sorted(p.name for p in valid_dir.iterdir()) == expected_files
    for fname in expected_files:
        raw = (valid_dir / fname).read_bytes()
        assert len(raw) > 0
        assert b"\r" not in raw
        assert raw.endswith(b"\n")
        raw.decode("utf-8")
    assert sha in (valid_dir / "report.html").read_text(encoding="utf-8")
    assert sha in (valid_dir / "summary.csv").read_text(encoding="utf-8")

    repo_after = {n: _tree_state(ROOT / n) for n in ("models", "reports")}
    assert repo_before == repo_after


def test_backtest_test_period_requires_virtual_bankroll(
    tmp_path, monkeypatch, recorded_backtest, no_network, capsys
):
    def forbid_load_config(*a, **kw):
        raise AssertionError("仮想資金なしの拒否時は設定を読んではいけない")

    monkeypatch.setattr("boatev.config.load_config", forbid_load_config)
    missing_cfg = tmp_path / "no-such-config.yaml"
    argv = ["backtest", "--period", "test", "--confirm-gate1", "--config", str(missing_cfg)]
    assert main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--virtual-bankroll" in captured.err
    assert recorded_backtest == []


def test_backtest_virtual_bankroll_option(backtest_config, recorded_backtest, no_network):
    argv_valid = [
        "backtest",
        "--virtual-bankroll",
        "200000",
        "--config",
        str(backtest_config),
    ]
    assert main(argv_valid) == 6
    argv_omitted = ["backtest", "--bankroll", "30000", "--config", str(backtest_config)]
    assert main(argv_omitted) == 6
    c_valid, c_omitted = recorded_backtest
    assert c_valid["period_name"] == "valid"
    assert c_valid["virtual_bankroll_yen"] == 200000
    # valid・custom で省略すると None を渡し、run_backtest 側で --bankroll と同じになる
    assert c_omitted["virtual_bankroll_yen"] is None
    assert c_omitted["initial_bankroll_yen"] == 30000

    for bad in (
        ["--virtual-bankroll", "-1"],
        ["--virtual-bankroll=-100"],
        ["--virtual-bankroll", "x"],
    ):
        with pytest.raises(SystemExit) as e:
            main(["backtest", *bad, "--config", str(backtest_config)])
        assert e.value.code == 2
    assert len(recorded_backtest) == 2


def test_backtest_test_period_rejects_unbettable_virtual_bankroll(
    backtest_config, tmp_path, monkeypatch, no_network, capsys
):
    from boatev import backtest

    def forbid(*a, **kw):
        raise AssertionError("賭けられない仮想資金の拒否時は記録を読んではいけない")

    monkeypatch.setattr(backtest, "load_gate1_record", forbid)
    argv = [
        "backtest",
        "--period",
        "test",
        "--confirm-gate1",
        "--virtual-bankroll",
        "4900",
        "--config",
        str(backtest_config),
    ]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "1 件も賭けられない仮想資金" in err
    assert not (tmp_path / "reports" / "gate1_judgment.json").exists()


# ---------------------------------------------------------------- today（s11 W6）


@pytest.fixture
def recorded_today(monkeypatch):
    """today.run_* の呼び出しを記録する（取得・書き込みはしない）。

    記録の前に本物の run_* のシグネチャに束縛する（today.py 側の引数名・数が変わったら、
    CLI のテストが落ちる。何でも受ける偽関数だと CLI だけ TypeError になっても緑のまま）。
    """
    import inspect

    from boatev import today

    calls: list[tuple[str, tuple, dict]] = []

    def fake(name: str, code: int):
        sig = inspect.signature(getattr(today, name))

        def f(*args, **kwargs):
            sig.bind(*args, **kwargs)  # 合わなければ TypeError
            calls.append((name, args, kwargs))
            return code

        return f

    for name, code in (
        ("run_prepare", 11),
        ("run_race", 12),
        ("run_record", 13),
        ("run_status", 14),
        ("run_settle", 15),
    ):
        monkeypatch.setattr(f"boatev.today.{name}", fake(name, code))
    return calls


def test_today_help_lists_modes(capsys):
    with pytest.raises(SystemExit) as e:
        main(["today", "--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for opt in ("--prepare", "--race", "--record", "--status", "--settle", "--date", "--config"):
        assert opt in out
    assert "JCD R YEN" in out


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param([], id="none"),
        pytest.param(["--prepare", "--status"], id="prepare-status"),
        pytest.param(["--race", "1", "1", "--settle"], id="race-settle"),
        pytest.param(["--record", "1", "1", "100", "--race", "1", "1"], id="record-race"),
    ],
)
def test_today_requires_exactly_one_mode(argv, valid_config, recorded_today, no_network):
    with pytest.raises(SystemExit) as e:
        main(["today", *argv, "--config", str(valid_config)])
    assert e.value.code == 2
    assert recorded_today == []


def test_today_prepare_dispatch(valid_config, recorded_today, tmp_path, no_network):
    assert main(["today", "--prepare", "--config", str(valid_config)]) == 11
    ((name, args, kwargs),) = recorded_today
    assert name == "run_prepare"
    assert args[0].data_dir == tmp_path / "data"
    assert len(args) == 1 and kwargs == {}


def test_today_race_dispatch_and_validation(
    valid_config, recorded_today, tmp_path, no_network, capsys
):
    for jcd in ("1", "01"):
        assert main(["today", "--race", jcd, "12", "--config", str(valid_config)]) == 12
    assert [(n, a[1:], k) for n, a, k in recorded_today] == [
        ("run_race", ("01", 12), {}),
        ("run_race", ("01", 12), {}),
    ]
    assert recorded_today[0][1][0].data_dir == tmp_path / "data"
    assert main(["today", "--race", "24", "1", "--config", str(valid_config)]) == 12
    assert recorded_today[-1][1][1:] == ("24", 1)
    recorded_today.clear()
    capsys.readouterr()
    for jcd, rno in (("0", "1"), ("25", "1"), ("x", "1"), ("001", "1"), ("1", "0"), ("1", "13")):
        assert main(["today", "--race", jcd, rno, "--config", str(valid_config)]) == 2, (jcd, rno)
        assert "boatev today --race" in capsys.readouterr().err
    assert recorded_today == []
    # 設定を読む前に止める（設定が無くても 2、run_race は呼ばれない）
    assert main(["today", "--race", "25", "1", "--config", str(tmp_path / "none.yaml")]) == 2
    assert recorded_today == []


def test_today_race_passes_through_exit_3(valid_config, recorded_today, no_network, monkeypatch):
    """run_race が展示前（3）を返したら、CLI はそのまま 3 を返す。"""
    from boatev import today

    assert today.EXIT_NOT_EXHIBITED == 3
    monkeypatch.setattr(today, "run_race", lambda *a, **k: 3)
    assert main(["today", "--race", "4", "3", "--config", str(valid_config)]) == 3


def test_today_record_and_status_dispatch(
    valid_config, recorded_today, tmp_path, no_network, capsys
):
    cfg = ["--config", str(valid_config)]
    assert main(["today", "--record", "3", "5", "300", *cfg]) == 13
    assert main(["today", "--record", "03", "5", "0", "--date", "2026-12-08", *cfg]) == 13
    assert main(["today", "--status", *cfg]) == 14
    (n1, a1, k1), (n2, a2, k2), (n3, a3, k3) = recorded_today
    assert (n1, a1[1:], k1) == ("run_record", ("03", 5, 300), {"date": None})
    assert (n2, a2[1:], k2) == ("run_record", ("03", 5, 0), {"date": dt.date(2026, 12, 8)})
    assert type(k2["date"]) is dt.date  # datetime でなく date で渡す
    assert (n3, a3[1:], k3) == ("run_status", (), {})
    assert a3[0].data_dir == tmp_path / "data"
    recorded_today.clear()
    capsys.readouterr()
    for bad in (["3", "5", "-100"], ["3", "5", "1.5"], ["3", "5", "x"], ["0", "5", "100"]):
        assert main(["today", "--record", *bad, *cfg]) == 2, bad
        assert "boatev today --record" in capsys.readouterr().err
    assert recorded_today == []


def test_today_settle_dispatch(valid_config, recorded_today, no_network):
    cfg = ["--config", str(valid_config)]
    assert main(["today", "--settle", *cfg]) == 15
    assert main(["today", "--settle", "--date", "2026-12-08", *cfg]) == 15
    (n1, a1, k1), (n2, a2, k2) = recorded_today
    # 既定（前日）は run_settle が日本時間で決める（CLI は None を渡す）
    assert (n1, a1[1:], k1) == ("run_settle", (), {"date": None})
    assert (n2, a2[1:], k2) == ("run_settle", (), {"date": dt.date(2026, 12, 8)})
    assert type(k2["date"]) is dt.date


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(["--race", "1", "1"], id="race"),
        pytest.param(["--prepare"], id="prepare"),
        pytest.param(["--status"], id="status"),
    ],
)
def test_today_date_only_with_record_or_settle(
    mode, valid_config, recorded_today, no_network, capsys
):
    argv = ["today", *mode, "--date", "2026-12-08", "--config", str(valid_config)]
    assert main(argv) == 2
    assert "--date は --record・--settle だけ" in capsys.readouterr().err
    assert recorded_today == []


def test_today_config_error_exit_2(tmp_path, recorded_today, no_network, capsys):
    missing = tmp_path / "none.yaml"
    for mode in (["--prepare"], ["--race", "1", "1"], ["--record", "1", "1", "0"], ["--status"]):
        assert main(["today", *mode, "--config", str(missing)]) == 2, mode
        assert "設定エラー" in capsys.readouterr().err
    bad = tmp_path / "bad.yaml"
    bad.write_text("machine: [\n", encoding="utf-8")
    assert main(["today", "--settle", "--config", str(bad)]) == 2
    assert "設定エラー" in capsys.readouterr().err
    assert recorded_today == []


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--status", "--force"], id="unknown-option"),
        pytest.param(["--race", "1", "1", "3"], id="extra-value"),
        pytest.param(["--status", "extra"], id="positional"),
        pytest.param(["--race", "1"], id="too-few-values"),
        pytest.param(["--settle", "--date", "2026/12/08"], id="bad-date"),
    ],
)
def test_today_unknown_args_rejected(argv, valid_config, recorded_today, no_network):
    with pytest.raises(SystemExit) as e:
        main(["today", *argv, "--config", str(valid_config)])
    assert e.value.code == 2
    assert recorded_today == []


def test_today_ctrl_c_exits_130(valid_config, monkeypatch, no_network):
    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr("boatev.today.run_status", interrupted)
    assert main(["today", "--status", "--config", str(valid_config)]) == 130


def test_cli_does_not_import_today_at_module_load():
    """長期取得の beforeinfo の段が新しいプロセスで cli を読むとき、today 系を読み込まない。"""
    import subprocess
    import sys

    code = (
        "import sys, boatev.cli\n"
        "print(sorted(m for m in ('boatev.today', 'boatev.betslog', 'boatev.backtest', "
        "'lightgbm') if m in sys.modules))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
        timeout=120,
    ).stdout
    assert out.strip() == "[]"


def _exit_code(argv: list[str]) -> int:
    """main の終了コード（argparse の使い方の誤りは SystemExit のコード）。"""
    try:
        return main(argv)
    except SystemExit as e:
        return e.code


def test_weekly_cli_usage(valid_config, tmp_path, monkeypatch, no_network, capsys):
    """boatev weekly：--update／--status は排他で必須、設定の誤りは終了 2、role は見ない。"""
    calls: list[tuple[str, object]] = []
    monkeypatch.setattr(
        "boatev.weekly.run_update", lambda cfg, **k: calls.append(("update", cfg)) or 7
    )
    monkeypatch.setattr(
        "boatev.weekly.run_status", lambda cfg, **k: calls.append(("status", cfg)) or 8
    )
    cfg = ["--config", str(valid_config)]
    assert _exit_code(["weekly", *cfg]) == 2
    assert _exit_code(["weekly", "--update", "--status", *cfg]) == 2
    missing = tmp_path / "no-such-config.yaml"
    assert _exit_code(["weekly", "--update", "--config", str(missing)]) == 2
    assert _exit_code(["weekly", "--status", "--config", str(missing)]) == 2
    assert calls == []
    capsys.readouterr()
    # valid_config は config.example.yaml の role（dev）のまま
    assert main(["weekly", "--update", *cfg]) == 7
    assert main(["weekly", "--status", *cfg]) == 8
    assert [n for n, _ in calls] == ["update", "status"]
    assert all(c.data_dir == tmp_path / "data" for _, c in calls)


# ---------------------------------------------------------------- s26 today --snapshot・autorun


@pytest.fixture
def recorded_snapshot(monkeypatch):
    """snapshot.run_snapshot の呼び出しを記録する（本物のシグネチャに束縛してから）。"""
    import importlib
    import inspect

    try:
        snapshot = importlib.import_module("boatev.snapshot")
    except ImportError:
        pytest.fail("boatev.snapshot が無い（s26 W2 の前）")
    sig = inspect.signature(snapshot.run_snapshot)
    calls: list[tuple[tuple, dict]] = []

    def fake(*args, **kwargs):
        sig.bind(*args, **kwargs)
        calls.append((args, kwargs))
        return 21

    monkeypatch.setattr(snapshot, "run_snapshot", fake)
    return calls


def test_today_snapshot_dispatch(valid_config, recorded_snapshot, tmp_path, no_network):
    cfg = ["--config", str(valid_config)]
    assert main(["today", "--snapshot", "4", "1", "T-10", *cfg]) == 21
    assert main(["today", "--snapshot", "24", "12", "T-2", *cfg]) == 21
    assert [(a[1:], k) for a, k in recorded_snapshot] == [
        (("04", 1, "T-10"), {}),
        (("24", 12, "T-2"), {}),
    ]
    assert recorded_snapshot[0][0][0].data_dir == tmp_path / "data"


@pytest.mark.parametrize(
    "values",
    [
        pytest.param(["4", "1", "T-5"], id="label-T-5"),
        pytest.param(["4", "1", "t-10"], id="label-lower"),
        pytest.param(["4", "1", "T10"], id="label-no-dash"),
        pytest.param(["25", "1", "T-10"], id="jcd"),
        pytest.param(["4", "13", "T-2"], id="rno"),
    ],
)
def test_today_snapshot_rejects_bad_args(
    values, valid_config, recorded_snapshot, recorded_today, no_network
):
    assert _exit_code(["today", "--snapshot", *values, "--config", str(valid_config)]) == 2
    assert recorded_snapshot == [] and recorded_today == []


def test_today_snapshot_rejects_date(valid_config, recorded_snapshot, no_network, capsys):
    argv = ["today", "--snapshot", "4", "1", "T-10", "--date", "2026-12-08"]
    assert _exit_code([*argv, "--config", str(valid_config)]) == 2
    assert "--date" in capsys.readouterr().err
    assert recorded_snapshot == []


def test_today_snapshot_is_exclusive_with_other_modes(valid_config, recorded_snapshot, no_network):
    with pytest.raises(SystemExit) as e:
        main(
            [
                "today",
                "--snapshot",
                "4",
                "1",
                "T-10",
                "--race",
                "4",
                "1",
                "--config",
                str(valid_config),
            ]
        )
    assert e.value.code == 2
    assert recorded_snapshot == []


def test_cli_autorun_enables_snapshots(tmp_path, monkeypatch):
    import inspect

    from boatev import autorun

    text = (
        (ROOT / "config.example.yaml")
        .read_text(encoding="utf-8")
        .replace("role: dev", "role: exec")
    )
    for key in ("data", "models", "reports"):
        text = text.replace(f"{key}_dir: {key}", f"{key}_dir: {(tmp_path / key).as_posix()}")
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(text, encoding="utf-8")
    sig = inspect.signature(autorun.run_autorun)
    got: dict = {}

    def fake(*args, **kwargs):
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
        got.update(bound.arguments)
        return 0

    monkeypatch.setattr(autorun, "run_autorun", fake)
    monkeypatch.setattr(autorun, "subprocess_runner", lambda **kw: "RUNNER")
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("子を起動した"))
    assert main(["autorun", "--config", str(cfg_path)]) == 0
    assert got["snapshots"] is True
    assert got["decay"] is True  # CLI は decay を渡さない（既定 True：一日の最後にシャドー採点）
