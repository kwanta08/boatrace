"""s26 シャドー記録：`--race` の再実行で probs を書けなかったときの古い行と、全艇 0.0 のレースの
T-5 の時刻（W1 評価 1 周目の指摘 1 と「確認できなかったこと」の 3 点目）。

- 再実行の write_probs が失敗して前の判定の probs が残っても、翌日の確定オッズの結合（final）は
  それを p_source=probs として使わず、day_report も「全艇の記録あり」と数えない
- 全艇 0.0 の見送りは odds_t5 に行が無いので、day_report は probs の odds_at を T-5 の時刻として
  順序を検査する

ネットワークに出ない（ページは偽のセッション、取得は偽物）。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from test_today import (
    ALL_EVEN,
    RACE_NOW,
    RID,
    SETTLE_NOW,
    finishes,
    log_rows,
    place_final_odds,
    run_race,
    settle_tables,
)
from today_helpers import D, build_race_base, copy_race_base, place_tables, snapshot_rows

from boatev import betslog, download, shadow, today

CLOSE = dt.time(11, 44)  # 合成 B の 04 3R の締切
FINAL = {("04", 3, b): round(1.5 + b, 1) for b in range(1, 7)}


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("shadow-rerun-base")
    build_race_base(root)
    return root


@pytest.fixture
def world(tmp_path, base):
    def make(name: str = "a"):
        return copy_race_base(base, tmp_path / name)

    return make


@pytest.fixture
def no_download(monkeypatch):
    monkeypatch.setattr(download, "run_download", lambda *a, **k: 0)


def _probs(cfg) -> dict[int, dict]:
    return {
        r["boat"]: r
        for r in shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D)
        if r["race_id"] == RID
    }


def _settle(cfg, capsys) -> tuple[int, str, dict[int, dict]]:
    place_tables(
        cfg,
        D,
        settle_tables(
            D,
            {
                ("04", 3): {
                    "canceled": False,
                    "results": finishes(1, 2, 3, 4, 5, 6),
                    "win": {1: 250},
                }
            },
        ),
    )
    place_final_odds(cfg, D, FINAL)
    capsys.readouterr()
    code = today.run_settle(cfg, now=SETTLE_NOW)
    out = capsys.readouterr().out
    final = {
        r["boat"]: r
        for r in shadow.read_day(cfg.data_dir, shadow.TABLE_FINAL, D)
        if r["race_id"] == RID
    }
    return code, out, final


def test_rerun_with_failed_probs_is_not_joined_as_probs(world, capsys, monkeypatch, no_download):
    cfg = world()
    code, out, _ = run_race(cfg, capsys)  # 買い
    assert code == 0, out
    assert log_rows(cfg)[RID]["decision"] == "bet"

    def boom(*a, **k):
        raise OSError("書けない")

    orig = shadow.write_probs
    monkeypatch.setattr(shadow, "write_probs", boom)
    later = RACE_NOW + dt.timedelta(minutes=1)
    code, out, _ = run_race(cfg, capsys, odds=ALL_EVEN, now=later)  # 再実行：見送り
    assert code == 0, out
    monkeypatch.setattr(shadow, "write_probs", orig)  # no_download は残す
    log = log_rows(cfg)[RID]
    assert (log["decision"], log["candidate_boat"]) == ("skip", None)
    # probs には前の判定の行が残っている（前提）
    stale = _probs(cfg)
    assert len(stale) == 6
    assert {r["decided_at"] for r in stale.values()} != {log["decided_at"]}

    code, out, final = _settle(cfg, capsys)
    assert code == 0, out
    assert sorted(final) == [1, 2, 3, 4, 5, 6]
    for r in final.values():
        assert r["p_source"] != shadow.P_SOURCE_PROBS
        # 見送り（候補なし）なので役の艇も無く、p_final は無い
        assert (r["p_final"], r["p_source"], r["role"]) == (None, None, None)
        assert r["odds_t5"] == 1.0  # 新しい判定の T-5 オッズ
    rep = shadow.day_report(cfg.data_dir, D)
    assert (rep.bets_races, rep.probs_races) == (1, 0)


def test_rerun_with_written_probs_is_joined_as_probs(world, capsys, no_download):
    cfg = world()
    assert run_race(cfg, capsys)[0] == 0
    later = RACE_NOW + dt.timedelta(minutes=1)
    assert run_race(cfg, capsys, odds=ALL_EVEN, now=later)[0] == 0
    probs = _probs(cfg)
    assert {r["decided_at"] for r in probs.values()} == {log_rows(cfg)[RID]["decided_at"]}

    code, out, final = _settle(cfg, capsys)
    assert code == 0, out
    assert {b: (r["p_final"], r["p_source"]) for b, r in final.items()} == {
        b: (probs[b]["p_final"], shadow.P_SOURCE_PROBS) for b in range(1, 7)
    }
    rep = shadow.day_report(cfg.data_dir, D)
    assert (rep.bets_races, rep.probs_races) == (1, 1)


@pytest.mark.parametrize(
    ("t10", "t2", "violated"),
    [
        pytest.param(-60, 60, False, id="in-order"),
        pytest.param(30, None, True, id="T-10-after-T-5"),
        pytest.param(-60, -30, True, id="T-2-before-T-5"),
    ],
)
def test_all_zero_race_uses_probs_odds_at_as_t5(world, capsys, t10, t2, violated):
    cfg = world()
    code, out, _ = run_race(cfg, capsys, odds=dict.fromkeys(range(1, 7), 0.0))
    assert code == 0, out
    t5 = betslog.read_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D)
    assert [r for r in t5 if r["race_id"] == RID] == []  # 前提：odds_t5 に行が無い
    odds_at = next(iter(_probs(cfg).values()))["odds_at"]
    assert odds_at is not None

    def ok(label: str, sec: int) -> list[dict]:
        return snapshot_rows(
            date=D,
            jcd="04",
            rno=3,
            close=CLOSE,
            label=label,
            fetched_at=odds_at + dt.timedelta(seconds=sec),
        )

    assert shadow.record_snapshot(cfg.data_dir, D, ok("T-10", t10))
    if t2 is not None:
        assert shadow.record_snapshot(cfg.data_dir, D, ok("T-2", t2))
    rep = shadow.day_report(cfg.data_dir, D)
    assert rep.probs_races == 1
    assert (rep.order_violations > 0) is violated
