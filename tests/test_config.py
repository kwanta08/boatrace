from pathlib import Path

import pytest
import yaml

from boatev import __version__
from boatev.config import MONTHLY_YEN_MAX, VERSION_PLACEHOLDER, ConfigError, load_config

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "config.example.yaml"


def _write(tmp_path: Path, mutate=None) -> Path:
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    if mutate:
        mutate(raw)
    p = tmp_path / "sub" / "config.yaml"
    p.parent.mkdir(exist_ok=True)
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return p


def test_example_loads():
    cfg = load_config(EXAMPLE)
    assert cfg.role == "dev"
    assert cfg.lzh_interval_sec == 2.0
    assert cfg.page_interval_sec == 3.0
    assert cfg.monthly_yen == 10000
    assert isinstance(cfg.sevenzip, Path)


def test_relative_paths_resolved_from_config_dir(tmp_path):
    cfg = load_config(_write(tmp_path))
    assert cfg.data_dir == (tmp_path / "sub" / "data").resolve()
    assert cfg.models_dir == (tmp_path / "sub" / "models").resolve()
    assert cfg.reports_dir == (tmp_path / "sub" / "reports").resolve()


def test_absolute_path_kept(tmp_path):
    abs_dir = (tmp_path / "abs").resolve()

    def m(raw):
        raw["paths"]["data_dir"] = str(abs_dir)

    assert load_config(_write(tmp_path, m)).data_dir == abs_dir


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [("fetch", "lzh_interval_sec", 1.9), ("fetch", "page_interval_sec", 2.9)],
)
def test_interval_below_floor_rejected(tmp_path, section, key, value):
    def m(raw):
        raw[section][key] = value

    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, m))


@pytest.mark.parametrize("key", ["lzh_interval_sec", "page_interval_sec"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_interval_non_finite_rejected(tmp_path, key, value):
    def m(raw):
        raw["fetch"][key] = value

    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, m))


@pytest.mark.parametrize("value", [0, -1, -0.5, float("nan"), float("inf"), float("-inf")])
def test_timeout_must_be_positive_finite(tmp_path, value):
    def m(raw):
        raw["fetch"]["timeout_sec"] = value

    with pytest.raises(ConfigError, match="timeout_sec"):
        load_config(_write(tmp_path, m))


def test_timeout_positive_ok(tmp_path):
    def m(raw):
        raw["fetch"]["timeout_sec"] = 0.5

    assert load_config(_write(tmp_path, m)).timeout_sec == 0.5


def test_user_agent_version_filled_from_package(tmp_path):
    example = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert VERSION_PLACEHOLDER in example["fetch"]["user_agent"]
    assert __version__ not in example["fetch"]["user_agent"]  # 版の直書きなし
    cfg = load_config(EXAMPLE)
    assert cfg.user_agent == f"boatev/{__version__} (private use)"


def test_user_agent_without_placeholder_kept(tmp_path):
    def m(raw):
        raw["fetch"]["user_agent"] = "my-agent/1"

    assert load_config(_write(tmp_path, m)).user_agent == "my-agent/1"


def test_interval_at_floor_ok(tmp_path):
    def m(raw):
        raw["fetch"]["lzh_interval_sec"] = 2
        raw["fetch"]["page_interval_sec"] = 3

    assert load_config(_write(tmp_path, m)).page_interval_sec == 3.0


@pytest.mark.parametrize(
    ("section", "key"),
    [("tools", "sevenzip"), ("paths", "data_dir"), ("betting", "kelly"), ("machine", "role")],
)
def test_missing_key(tmp_path, section, key):
    def m(raw):
        del raw[section][key]

    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, m))


def test_missing_section(tmp_path):
    def m(raw):
        del raw["budget"]

    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, m))


def test_bad_role(tmp_path):
    def m(raw):
        raw["machine"]["role"] = "prod"

    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, m))


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


def test_no_hardcoded_sevenzip_in_code():
    for f in (ROOT / "boatev").glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "7z.exe" not in text, f
        assert "Program Files" not in text, f


def test_example_bet_cap_yen_comment_confirmed():
    assert MONTHLY_YEN_MAX == 10_000
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "仮置き" not in text
    bet_cap_lines = [line for line in text.splitlines() if line.strip().startswith("bet_cap_yen:")]
    assert len(bet_cap_lines) == 1
    assert "# 2026-12-10 確定（spec「決めること」）" in bet_cap_lines[0]
    assert load_config(EXAMPLE).bet_cap_yen == 1000


@pytest.mark.parametrize(
    ("section", "key", "value", "expected"),
    [
        ("betting", "ev_min", 1.0, 1.0),
        ("betting", "ev_min", 1, 1.0),
        ("betting", "p_min", 0.0, 0.0),
        ("betting", "p_min", 1.0, 1.0),
        ("betting", "odds_max", 1.0001, 1.0001),
        ("betting", "odds_max", 50, 50.0),
        ("betting", "kelly", 1e-6, 1e-6),
        ("betting", "kelly", 1.0, 1.0),
        ("betting", "bet_cap_fraction", 1e-6, 1e-6),
        ("betting", "bet_cap_fraction", 1.0, 1.0),
        ("betting", "bet_cap_yen", 1, 1),
        ("betting", "unit_yen", 1, 1),
        ("budget", "monthly_yen", 1, 1),
        ("budget", "monthly_yen", 10000, 10000),
        ("budget", "daily_stop_fraction", 1e-6, 1e-6),
        ("budget", "daily_stop_fraction", 1.0, 1.0),
    ],
)
def test_betting_and_budget_valid_boundaries(tmp_path, section, key, value, expected):
    def m(raw):
        raw[section][key] = value

    cfg = load_config(_write(tmp_path, m))
    assert getattr(cfg, key) == expected


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("betting", "ev_min", 0.999999),
        ("betting", "ev_min", 0.0),
        ("betting", "ev_min", -1.0),
        ("betting", "p_min", -1e-9),
        ("betting", "p_min", -0.1),
        ("betting", "p_min", 1.0 + 1e-9),
        ("betting", "p_min", 1.5),
        ("betting", "odds_max", 1.0),
        ("betting", "odds_max", 0.99),
        ("betting", "odds_max", 0.0),
        ("betting", "odds_max", -5.0),
        ("betting", "kelly", 0.0),
        ("betting", "kelly", -0.01),
        ("betting", "kelly", 1.0 + 1e-9),
        ("betting", "kelly", 1.5),
        ("betting", "bet_cap_fraction", 0.0),
        ("betting", "bet_cap_fraction", -0.02),
        ("betting", "bet_cap_fraction", 1.0 + 1e-9),
        ("betting", "bet_cap_fraction", 2.0),
        ("betting", "bet_cap_yen", 0),
        ("betting", "bet_cap_yen", -1),
        ("betting", "bet_cap_yen", -100),
        ("betting", "unit_yen", 0),
        ("betting", "unit_yen", -1),
        ("betting", "unit_yen", -100),
        ("budget", "monthly_yen", 0),
        ("budget", "monthly_yen", -1),
        ("budget", "monthly_yen", -10000),
        ("budget", "monthly_yen", 10001),
        ("budget", "monthly_yen", 20000),
        ("budget", "daily_stop_fraction", 0.0),
        ("budget", "daily_stop_fraction", -0.1),
        ("budget", "daily_stop_fraction", 1.0 + 1e-9),
        ("budget", "daily_stop_fraction", 1.1),
    ],
)
def test_betting_and_budget_out_of_range_rejected(tmp_path, section, key, value):
    def m(raw):
        raw[section][key] = value

    with pytest.raises(ConfigError, match=rf"{section}\.{key}"):
        load_config(_write(tmp_path, m))


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("betting", "ev_min"),
        ("betting", "p_min"),
        ("betting", "odds_max"),
        ("betting", "kelly"),
        ("betting", "bet_cap_fraction"),
        ("budget", "daily_stop_fraction"),
    ],
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_betting_and_budget_non_finite_rejected(tmp_path, section, key, value):
    def m(raw):
        raw[section][key] = value

    with pytest.raises(ConfigError, match=rf"{section}\.{key}"):
        load_config(_write(tmp_path, m))


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("betting", "ev_min", True),
        ("betting", "ev_min", "1.10"),
        ("betting", "p_min", False),
        ("betting", "odds_max", True),
        ("betting", "kelly", True),
        ("betting", "bet_cap_fraction", False),
        ("betting", "bet_cap_yen", True),
        ("betting", "bet_cap_yen", 1000.0),
        ("betting", "unit_yen", False),
        ("betting", "unit_yen", 100.5),
        ("budget", "monthly_yen", True),
        ("budget", "monthly_yen", 10000.0),
        ("budget", "monthly_yen", "10000"),
        ("budget", "daily_stop_fraction", True),
    ],
)
def test_betting_and_budget_bad_types_rejected(tmp_path, section, key, value):
    def m(raw):
        raw[section][key] = value

    with pytest.raises(ConfigError, match=rf"{section}\.{key}"):
        load_config(_write(tmp_path, m))
