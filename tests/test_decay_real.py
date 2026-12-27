"""s28 分布レポートが brief の実測（plan 2.6、12/24〜12/26）を再現する受入テスト（C10）と、
実データでの M0 と本判定の候補の一致（C4）。

実データは `tests/fixtures/real/decay/data/`（git 外。実行PCの記録の写し）。
無ければ module ごと skip。
fixtures は読むだけ（run_report は tmp_path の写しにかけ、--json も tmp_path に書く）。
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
from decay_helpers import make_cfg

FIX = Path(__file__).resolve().parent / "fixtures" / "real" / "decay" / "data"
if not FIX.is_dir():
    pytest.skip(f"実データが無い: {FIX}", allow_module_level=True)

try:
    from boatev import decay
except ImportError:  # W1・W2 の前（受入テストは赤）
    decay = None

DAYS = [dt.date(2026, 12, 24), dt.date(2026, 12, 25), dt.date(2026, 12, 26)]
PT = 0.0005  # ±0.05 ポイント


@pytest.fixture(autouse=True)
def _need_decay():
    if decay is None:
        pytest.fail("boatev.decay が無い（W1 の前）")


@pytest.fixture(scope="module")
def dist() -> dict:
    if decay is None:
        pytest.fail("boatev.decay が無い（W1 の前）")
    obs = []
    for d in DAYS:
        obs.extend(decay.observations(decay.load_day(FIX, d)))
    return decay.distribution(obs, days=DAYS, unsettled=[])


def test_bets_reproduce_brief(dist) -> None:
    ov = dist["populations"]["bets"]["overall"]
    assert ov["n"] == 30
    assert ov["r_median"] == pytest.approx(-0.662, abs=PT)
    assert ov["ev_t5_median"] == pytest.approx(1.8945, abs=0.001)
    assert ov["ev_final_median"] == pytest.approx(0.63, abs=0.005)
    assert (ov["keep_n"], ov["keep_base"]) == (3, 30)


def test_candidates_reproduce_brief(dist) -> None:
    cand = dist["populations"]["candidates"]
    ov = cand["overall"]
    assert ov["n"] == 262
    assert ov["r_median"] == pytest.approx(-0.668, abs=PT)
    assert (ov["keep_n"], ov["keep_base"]) == (31, 262)
    # 263 行のうち 202612251509 の 5 号艇は中止のレース（plan 2.6 r2）
    assert {k: v for k, v in cand["excluded"].items() if v} == {"canceled": 1}
    want = {"1-2": -0.222, "2-5": -0.431, "5-10": -0.615, "10-20": -0.691, "20-50": -0.798}
    for band, r in want.items():
        assert cand["by_odds"][band]["r_median"] == pytest.approx(r, abs=PT), band
    d26 = cand["by_day"]["2026-12-26"]
    assert (d26["n"], d26["t2_n"]) == (79, 79)
    assert d26["t2_r_median"] == pytest.approx(-0.333, abs=PT)


def test_run_report_json_matches(dist, tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    shutil.copytree(FIX, cfg.data_dir)
    out = tmp_path / "rep.json"
    now = dt.datetime(2026, 12, 27, 23, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))
    code = decay.run_report(cfg, start=DAYS[0], end=DAYS[-1], json_path=out, now=now)
    assert code == 0, capsys.readouterr().out
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["days"] == [d.isoformat() for d in DAYS]
    assert rep["populations"] == json.loads(json.dumps(dist["populations"]))


def test_m0_matches_main_decision_on_real_probs() -> None:
    """C4：probs のある日（12/26）で、M0 の艇は bets_log の役の艇と一致する。"""
    rec = decay.load_day(FIX, DAYS[-1])
    rows = decay.select_day(
        rec.date,
        rec.bets,
        rec.t5,
        rec.probs,
        [],
        selected_at=dt.datetime(2026, 12, 27, 23, 0, tzinfo=dt.timezone(dt.timedelta(hours=9))),
    )
    role = {
        r["race_id"]: (r["boat"] if r["decision"] == "bet" else r["candidate_boat"])
        for r in rec.bets
    }
    checked = [r for r in rows if r["universe"] == "all" and r["excluded"] is None]
    assert len(checked) > 100
    assert [r["race_id"] for r in checked if r["boat"] != role[r["race_id"]]] == []
