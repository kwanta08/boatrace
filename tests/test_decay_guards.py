"""s28 シャドー補正の守りの分岐のテスト（全体評価 R1 の指摘 1 の a〜e）。

a. 正式版の期間の終わり（今日を含む）の前は自動作成しない
b. 欠測率は 2 つの割合の大きい方（plan 2.9）
c. `--estimate` は今日を含む期間を、今日のファイルを開く前に断る
d. `--estimate` は decay のロックが取れなければ書かない
e. M0 の同点（EV_T5 が Decimal で同値）は p* の大きい艇（本判定と同じ規則）

データは合成（`decay_helpers`）。ネットワークに出ない。
"""

from __future__ import annotations

import math

from decay_helpers import (
    D1,
    D2,
    D3,
    D4,
    ODDS_LOW,
    P_LOW,
    Race,
    at,
    day_records,
    make_cfg,
    role_boat,
    write_day,
)

from boatev import betslog, betting, decay, fetch


def _params(cfg) -> list[str]:
    d = decay.params_path(cfg.data_dir, 1).parent
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


# ---------------------------------------------------------------- a


def test_no_official_before_period_end(tmp_path, capsys, monkeypatch) -> None:
    """期間の最終日（D2）が今日のうちは、D1 だけで足りていても正式版を作らない。"""
    monkeypatch.setattr(decay, "OFFICIAL_FROM", D1)
    monkeypatch.setattr(decay, "OFFICIAL_DAYS", 2)
    monkeypatch.setattr(decay, "OFFICIAL_MIN_N", 1)
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, [Race(rno=1), Race(rno=2, skip_reason=betting.SKIP_DAILY_STOP_LOSS)])
    assert decay.run_update(cfg, now=at(D2, 23)) == 0
    assert _params(cfg) == []
    capsys.readouterr()


# ---------------------------------------------------------------- b


def test_missing_rate_is_the_larger_ratio() -> None:
    """入力の欠け 0/2、採点不能 1/2 → 欠測率 0.5（小さい方の 0 ではない）。"""
    races = [
        Race(rno=1),  # 6 号艇、確定オッズあり
        Race(rno=2, final={1: 1.4}),  # 6 号艇の確定オッズが無い（K/F/L でない）→ final_missing
    ]
    rec = day_records(decay, D1, races)
    sel = decay.select_day(D1, rec.bets, rec.t5, rec.probs, [], selected_at=at(D1, 23, 30))
    scored = decay.score_day(rec, sel, scored_at=at(D2, 23))
    assert sorted(r["score_state"] for r in scored) == ["final_missing", "scored"]
    obs = [
        decay.Obs(
            date=D1,
            race_id="20260113" + "04" + "99",
            boat=1,
            role="bet",
            p_star=0.3,
            odds_t5=4.0,
            t5_state="priced",
            ev_t5=1.2,
            final_odds=2.0,
            excluded=None,
            r=-0.5,
            l=math.log(0.5),
            ev_final=0.6,
            odds_t10=None,
            odds_t2=None,
        )
    ]
    p = decay.estimate(
        obs, version=1, status="provisional", est_from=D1, est_to=D1, created_at=at(D3, 23)
    )
    p["coverage"] = {}
    p["last_settled_at_creation"] = D1.isoformat()
    s = decay.summarize(
        {D1: sel},
        {D1: scored},
        {D1: rec.bets},
        [p],
        settled_days=[D1],
        generated_at=at(D3, 23),
        official_note=None,
    )
    m0 = s["by_version"]["1"]["in_sample"]["M0"]
    assert (m0["races"], m0["input_missing"], m0["selected"], m0["final_missing"]) == (2, 0, 2, 1)
    assert m0["missing_rate"] == 0.5


# ---------------------------------------------------------------- c


def test_estimate_refuses_today_without_opening_todays_files(tmp_path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, [Race(rno=1)])
    write_day(cfg, D2, [Race(rno=1)])
    todays = betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, D4)
    todays.write_bytes(b"broken")
    assert decay.run_estimate(cfg, start=D1, end=D4, now=at(D4, 12)) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    assert "今日" in text and D4.isoformat() in text
    assert "読めない" not in text
    assert _params(cfg) == []


# ---------------------------------------------------------------- d


def test_estimate_lock_busy_writes_nothing(tmp_path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, [Race(rno=1)])
    write_day(cfg, D2, [Race(rno=1)])
    path = decay.lock_path(cfg.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as f:
        assert fetch._try_lock(f)
        try:
            assert decay.run_estimate(cfg, start=D1, end=D2, now=at(D4, 12)) == 1
        finally:
            fetch._unlock(f)
    assert _params(cfg) == []
    assert "ロック" in capsys.readouterr().err


# ---------------------------------------------------------------- e


def test_m0_tie_on_decimal_ev_prefers_larger_p() -> None:
    """2 号艇 0.2 × 10.0 と 5 号艇 0.25 × 8.0 は EV 2.0 で同値 → p* の大きい 5 号艇。"""
    race = Race(rno=1, p={**P_LOW, 2: 0.2, 5: 0.25}, odds={**ODDS_LOW, 2: 10.0, 5: 8.0})
    assert role_boat(race) == 5  # 本判定（betting.select_candidate）も 5 号艇
    rec = day_records(decay, D1, [race], settled=False)
    (row,) = decay.select_day(D1, rec.bets, rec.t5, rec.probs, [], selected_at=at(D1, 23))
    assert (row["universe"], row["boat"]) == ("all", 5)
    assert row["ev_t5"] == 2.0 and row["n_eligible"] == 6
