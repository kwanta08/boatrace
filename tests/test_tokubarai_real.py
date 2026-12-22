"""単勝特払い（全艇 100 円あたり 70 円）の実サンプル確認（tests/fixtures/real/、git 管理外）。

2020-01-06 児島 1R（202001061601）は 4 号艇が 1 着で単勝の払戻が 70 円の 1 行だけ。
LZH だけを tmp の data_dir に置いて run_parse（解凍から）を通す。無ければ skip する。
today の精算は download をモックし（HTTP に出ない）、置いてある LZH を run_settle の中の
run_parse が解凍・parse する。日付はテスト期間（2025-07〜2026-06）の外。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import shutil
from pathlib import Path

import pytest
from today_helpers import log_row, now_at

from boatev import backtest, betslog, download, parse, today
from boatev.config import load_config
from boatev.lzh import lzh_path

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "real" / "lzh"
D = dt.date(2020, 1, 6)
TOKU = "202001061601"  # 児島 1R：特払い
NORMAL = "202001061602"  # 児島 2R：通常の単勝払戻
FINISH = {4: 1, 1: 2, 5: 3, 6: 4, 2: 5, 3: 6}


def _need() -> None:
    names = [f"{k}{D:%y%m%d}.lzh" for k in "bk"]
    missing = [n for n in names if not (REAL / n).is_file()]
    if missing:
        pytest.skip(f"実ファイルが無い（{REAL}）: {', '.join(missing)}")


def _cfg(tmp_path: Path, sevenzip: Path):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(
        cfg,
        role="exec",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        reports_dir=tmp_path / "reports",
        sevenzip=sevenzip,
    )


def _place(cfg) -> None:
    for kind in "BK":
        dest = lzh_path(cfg.data_dir, kind, D)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REAL / dest.name, dest)


@pytest.fixture(scope="module")
def parsed(tmp_path_factory, sevenzip_exe):
    _need()
    cfg = _cfg(tmp_path_factory.mktemp("real_s14"), sevenzip_exe)
    _place(cfg)
    assert parse.run_parse(cfg, D, D) == parse.EXIT_OK
    return cfg


def test_real_s14_backtest_tokubarai_all_boats_70(parsed):
    payouts = parse.read_processed(parsed.data_dir, "payouts")
    results = [
        r
        for r in parse.read_processed(parsed.data_dir, "results").to_pylist()
        if r["race_id"] in (TOKU, NORMAL)
    ]
    wins = backtest._extract_win_payouts(payouts)
    assert wins[TOKU] == {4: 70}
    assert backtest.is_win_tokubarai(wins[TOKU]) is True

    toku_res = {r["boat"]: r for r in results if r["race_id"] == TOKU}
    assert {b: r["finish"] for b, r in toku_res.items()} == FINISH
    assert all(r["status"] is None for r in toku_res.values())
    for boat in range(1, 7):
        for stake, expected in ((100, 70), (300, 210)):
            got = backtest.resolve_win_payout_yen(
                stake,
                boat,
                win_payouts_by_boat=wins[TOKU],
                race_canceled=False,
                boat_status=toku_res[boat]["status"],
            )
            assert got == (expected, boat == 4, False), (boat, stake)

    # 同じ日の通常のレースは従来どおり（1 着艇だけ payout_yen × stake / 100）
    win2 = wins[NORMAL]
    assert not backtest.is_win_tokubarai(win2)
    (winner, pay), *_ = win2.items()
    norm_res = {r["boat"]: r for r in results if r["race_id"] == NORMAL}
    for boat in range(1, 7):
        got = backtest.resolve_win_payout_yen(
            300,
            boat,
            win_payouts_by_boat=win2,
            race_canceled=False,
            boat_status=norm_res[boat]["status"],
        )
        if boat == winner:
            assert got == (pay * 300 // 100, True, False)
        else:
            assert got == (0, False, False)


@pytest.mark.parametrize("boat", [1, 4])
def test_real_s14_today_settle_tokubarai(tmp_path, monkeypatch, sevenzip_exe, boat):
    _need()
    cfg = _cfg(tmp_path, sevenzip_exe)
    _place(cfg)
    row = log_row(
        D,
        "16",
        1,
        boat=boat,
        stake=300,
        placed=True,
        placed_stake_yen=500,
    )
    assert row["race_id"] == TOKU
    betslog.write_day(cfg.data_dir, "bets_log", D, [row])

    calls: list[tuple] = []

    def no_download(cfg_, start, end, **kwargs):
        calls.append((start, end))
        return download.EXIT_OK

    monkeypatch.setattr(download, "run_download", no_download)

    now = now_at(D + dt.timedelta(days=1), 9, 0)
    assert today.run_settle(cfg, date=D, now=now) == today.EXIT_OK
    assert calls == [(D, D)]
    (got,) = betslog.read_day(cfg.data_dir, "bets_log", D)
    assert got["payout_yen"] == 210
    assert got["placed_payout_yen"] == 350
    assert got["win_payout_per100"] == 70
    assert got["result"] == ("hit" if boat == 4 else "lose")
    assert got["unsettled_reason"] is None

    assert today.run_record(cfg, "16", 1, 200, date=D, now=now) == today.EXIT_OK
    (got,) = betslog.read_day(cfg.data_dir, "bets_log", D)
    assert got["placed_stake_yen"] == 200
    assert got["placed_payout_yen"] == 140
