"""s28 オッズ減衰シャドー補正（`boatev.decay`）の純粋な関数の受入テスト。

基準は `.claude/loop/s28-odds-decay-shadow/plan.md` の C3〜C5・C8・C9（定義は 2.1〜2.10）。
名前と形は同じフォルダの api.md の取り決めだけを使う。
データは合成（`decay_helpers`）。ネットワークに出ない。
"""

from __future__ import annotations

import datetime as dt
import inspect
import json
import math
import statistics

import pytest
from decay_helpers import (
    D1,
    D2,
    D3,
    ODDS6,
    ODDS_LOW,
    P6,
    P_LOW,
    Race,
    at,
    day_records,
    ev_of,
    rid_of,
    role_boat,
)

from boatev import betslog, betting

try:
    from boatev import decay
except ImportError:  # W1 の前（受入テストは赤）
    decay = None


@pytest.fixture(autouse=True)
def _need_decay():
    if decay is None:
        pytest.fail("boatev.decay が無い（W1 の前）")


SEL_AT = at(D1, 23, 30)


# ---------------------------------------------------------------- 定数・帯


def test_constants() -> None:
    assert (decay.MODEL_M0, decay.MODEL_M1, decay.MODEL_M2) == ("M0", "M1", "M2")
    assert (decay.STATUS_PROVISIONAL, decay.STATUS_OFFICIAL) == ("provisional", "official")
    assert decay.M2_EV_EDGES == (1.5, 2.0)
    assert decay.M2_ODDS_EDGES == (5.0, 10.0, 20.0)
    assert decay.SHRINK_K == 20
    assert decay.KEEP_EV == 1.0
    assert decay.OFFICIAL_FROM == dt.date(2026, 12, 24)
    assert decay.OFFICIAL_DAYS == 14
    assert decay.OFFICIAL_MIN_N == 50
    assert decay.PROMO_MIN_EV_FINAL == 1.05
    assert decay.PROMO_MIN_N == 100
    assert decay.PROMO_MIN_SHARE_OF_M0 == 0.30
    assert decay.PROMO_CALIBRATION == (0.90, 1.10)
    assert decay.PROMO_MAX_MISSING == 0.02


def test_band_of_and_m2_cell() -> None:
    edges = (1.5, 2.0)
    assert [decay.band_of(x, edges) for x in (0.5, 1.4999, 1.5, 1.99, 2.0, 9.0)] == [
        0,
        0,
        1,
        1,
        2,
        2,
    ]
    assert decay.m2_cell(1.49, 4.99) == (0, 0)
    assert decay.m2_cell(1.5, 5.0) == (1, 1)
    assert decay.m2_cell(1.2, 10.0) == (0, 2)
    assert decay.m2_cell(2.0, 20.0) == (2, 3)
    assert decay.m2_cell(0.8, 50.0) == (0, 3)  # EV < 1.1 は EV 帯 0（外挿）


# ---------------------------------------------------------------- 観測（plan 2.1・2.2）


def _by_key(obs) -> dict[tuple[str, int], object]:
    out = {(o.race_id, o.boat): o for o in obs}
    assert len(out) == len(obs)  # (レース, 艇) の重複なし
    return out


def test_observations_take_role_from_bets_log_and_others_from_probs() -> None:
    r1 = Race(rno=1, snaps={"T-10": {6: 36.0}, "T-2": {6: 33.0}})  # probs あり・買い（6 号艇）
    r2 = Race(
        rno=2, probs=False, skip_reason=betting.SKIP_DAILY_STOP_LOSS
    )  # probs なし・候補見送り
    r2.odds = {1: 2.0, 2: 4.0, 6: 30.0}  # 3〜5 号艇は odds_t5 に行が無い
    r3 = Race(rno=3, stale_probs=True)  # 前の判定の probs（使わない）
    rec = day_records(decay, D1, [r1, r2, r3])
    assert rec.settled
    obs = _by_key(decay.observations(rec))
    log = {r["race_id"]: r for r in rec.bets}

    a = rid_of(D1, "04", 1)
    o = obs[(a, 6)]
    assert o.role == "bet" and o.date == D1
    assert (o.p_star, o.odds_t5) == (log[a]["p_final"], log[a]["odds_at_bet"])
    assert o.ev_t5 == ev_of(log[a]["p_final"], log[a]["odds_at_bet"])
    assert o.t5_state == "priced" and o.excluded is None
    assert o.final_odds == 15.0
    assert o.r == pytest.approx(15.0 / 30.0 - 1)
    assert o.l == pytest.approx(math.log(15.0 / 30.0))
    assert o.ev_final == pytest.approx(ev_of(0.08, 15.0))
    assert (o.odds_t10, o.odds_t2) == (36.0, 33.0)
    o2 = obs[(a, 2)]  # ほかの艇は probs から
    assert o2.role is None
    assert (o2.p_star, o2.odds_t5, o2.ev_t5) == (0.20, 4.0, ev_of(0.20, 4.0))

    b = rid_of(D1, "04", 2)
    assert obs[(b, 6)].role == "candidate" and obs[(b, 6)].p_star == 0.08
    other = obs[(b, 1)]  # probs が無い：odds_t5 の行（p* なし）
    assert (other.p_star, other.ev_t5, other.odds_t5) == (None, None, 2.0)
    assert other.excluded is None and other.r == pytest.approx(1.0 / 2.0 - 1)
    assert (b, 4) not in obs  # probs が無ければ odds_t5 に行の無い艇は観測に現れない

    c = rid_of(D1, "04", 3)
    assert obs[(c, 1)].p_star is None  # 古い probs は使わない
    assert obs[(c, 6)].p_star == 0.08  # 役の艇は bets_log の値


def test_unsettled_day_is_not_settled() -> None:
    rec = day_records(decay, D1, [Race()], settled=False)
    assert rec.settled is False


def test_exclusion_reasons_in_plan_order() -> None:
    """除外は plan 2.2 の順。

    canceled → no_outcome → tokubarai → t5_* → absent → final_missing。
    """
    races = [
        # 1 中止（T-5 0.0 の艇もいる・確定オッズなし）→ 全艇 canceled
        Race(rno=1, odds={**{b: 3.0 for b in range(1, 6)}, 6: 0.0}, final={}, canceled=True),
        # 2 特払い（T-5 0.0 の艇も）→ 全艇 tokubarai
        Race(rno=2, odds={**{b: 3.0 for b in range(1, 6)}, 6: 0.0}, tokubarai=True),
        # 3 T-5 0.0・欠場・ページに無い（確定オッズも無い）→ t5_* が absent・final_missing より先
        Race(rno=3, odds={1: 2.0, 2: 0.0, 3: None, 5: 9.0, 6: 30.0}, final={1: 1.8, 6: 20.0}),
        # 4 確定オッズ無し + K → absent、0.0 → final_missing、無し → final_missing
        Race(rno=4, final={1: 1.5, 2: 0.0, 6: 15.0}, status={3: "K"}),
        # 5 確定オッズはあるが成績が無い → no_outcome（T-5 0.0 の艇も）
        Race(rno=5, outcome=False, odds={**ODDS6, 2: 0.0}),
        # 6 成績はあるが 1 着が無い（全艇 K）→ no_outcome
        Race(rno=6, status={b: "K" for b in range(1, 7)}),
        # 7 特払い＋確定オッズ無し＋ K → tokubarai が absent より先
        Race(rno=7, tokubarai=True, final={}, status={3: "K"}),
    ]
    races[2].status = {3: "K"}
    obs = _by_key(decay.observations(day_records(decay, D1, races)))

    def ex(rno: int, boat: int) -> str | None:
        return obs[(rid_of(D1, "04", rno), boat)].excluded

    assert {ex(1, b) for b in range(1, 7)} == {"canceled"}
    assert {ex(2, b) for b in range(1, 7)} == {"tokubarai"}
    assert (ex(3, 2), ex(3, 3), ex(3, 4)) == ("t5_zero", "t5_absent", "t5_unlisted")
    assert ex(3, 1) is None and ex(3, 5) == "final_missing"
    assert (ex(4, 3), ex(4, 2), ex(4, 4), ex(4, 1)) == (
        "absent",
        "final_missing",
        "final_missing",
        None,
    )
    assert {ex(5, b) for b in range(1, 7)} == {"no_outcome"}
    assert {ex(6, b) for b in range(1, 7)} == {"no_outcome"}
    assert {ex(7, b) for b in range(1, 7)} == {"tokubarai"}
    for o in obs.values():  # 除外の観測は r・l を持たない
        assert (o.r is None) == (o.excluded is not None)
        assert (o.l is None) == (o.excluded is not None)


# ---------------------------------------------------------------- 分布（plan 2.3）


def mk_obs(
    rno: int,
    boat: int,
    *,
    role: str | None,
    p: float | None,
    t5: float,
    final: float | None,
    excluded: str | None = None,
    t2: float | None = None,
    date: dt.date = D1,
):
    ok = excluded is None
    return decay.Obs(
        date=date,
        race_id=rid_of(date, "04", rno),
        boat=boat,
        role=role,
        p_star=p,
        odds_t5=t5,
        t5_state="priced",
        ev_t5=ev_of(p, t5),
        final_odds=final if ok else None,
        excluded=excluded,
        r=final / t5 - 1 if ok else None,
        l=math.log(final / t5) if ok else None,
        ev_final=ev_of(p, final) if ok else None,
        odds_t10=None,
        odds_t2=t2,
    )


def dist_obs():
    return [
        mk_obs(1, 1, role="bet", p=0.3, t5=4.0, final=2.0),  # EV 1.2 → 0.6
        mk_obs(2, 2, role="bet", p=0.1, t5=20.0, final=8.0, t2=10.0, date=D2),  # EV 2.0 → 0.8
        mk_obs(3, 3, role="candidate", p=0.2, t5=6.0, final=7.0),  # EV 1.2 → 1.4（保持）
        mk_obs(4, 4, role="candidate", p=0.1, t5=12.0, final=None, excluded="final_missing"),
        mk_obs(1, 2, role=None, p=0.2, t5=3.0, final=3.3),  # EV 0.6
        mk_obs(1, 3, role=None, p=0.05, t5=60.0, final=40.0),  # EV 3.0 → 2.0（保持）・オッズ 50〜
        mk_obs(2, 1, role=None, p=None, t5=1.5, final=1.4, date=D2),  # p* なし
    ]


def test_distribution_populations_and_bands() -> None:
    dist = decay.distribution(dist_obs(), days=[D1, D2], unsettled=[D3])
    json.dumps(dist)  # JSON にできる
    assert dist["days"] == ["2026-01-13", "2026-01-14"]
    assert dist["unsettled"] == ["2026-01-15"]
    pops = dist["populations"]
    assert set(pops) == {"all", "candidates", "bets"}

    bets = pops["bets"]["overall"]
    assert bets["n"] == 2
    assert bets["r_median"] == pytest.approx(statistics.median([-0.5, -0.6]))
    assert bets["ev_t5_median"] == pytest.approx(1.6)
    assert bets["ev_final_median"] == pytest.approx(0.7)
    assert (bets["keep_n"], bets["keep_base"]) == (0, 2)

    cand = pops["candidates"]
    rs = [-0.5, -0.6, 7.0 / 6.0 - 1]
    ls = [math.log(0.5), math.log(0.4), math.log(7.0 / 6.0)]
    q = statistics.quantiles(rs, n=4, method="inclusive")
    ov = cand["overall"]
    assert ov["n"] == 3
    assert ov["r_median"] == pytest.approx(statistics.median(rs))
    assert (ov["r_q1"], ov["r_q3"]) == (pytest.approx(q[0]), pytest.approx(q[2]))
    assert ov["l_median"] == pytest.approx(statistics.median(ls))
    assert ov["l_mean"] == pytest.approx(statistics.fmean(ls))
    assert (ov["keep_n"], ov["keep_base"]) == (1, 3)
    assert ov["keep_rate"] == pytest.approx(1 / 3)
    assert {k: v for k, v in cand["excluded"].items() if v} == {"final_missing": 1}
    # T-2 → 確定はスナップショットのある観測だけ（日別）
    d2 = cand["by_day"]["2026-01-14"]
    assert (d2["n"], d2["t2_n"]) == (1, 1)
    assert d2["t2_r_median"] == pytest.approx(8.0 / 10.0 - 1)
    d1 = cand["by_day"]["2026-01-13"]
    assert (d1["t2_n"], d1["t2_r_median"]) == (0, None)

    def nonzero(band: dict) -> dict[str, int]:
        return {k: v["n"] for k, v in band.items() if v["n"]}

    # 帯は下端を含み上端を含まない
    assert nonzero(pops["bets"]["by_odds"]) == {"2-5": 1, "20-50": 1}
    assert nonzero(pops["bets"]["by_ev"]) == {"1.1-1.5": 1, "2.0-3.0": 1}
    assert nonzero(pops["bets"]["by_p"]) == {"0.2-0.4": 1, "0.1-0.2": 1}
    al = pops["all"]
    assert al["overall"]["n"] == 6
    assert {k: v for k, v in al["excluded"].items() if v} == {"final_missing": 1}
    assert nonzero(al["by_odds"]) == {"1-2": 1, "2-5": 2, "5-10": 1, "20-50": 1, "50-": 1}
    assert nonzero(al["by_ev"]) == {"-1.0": 1, "1.1-1.5": 2, "2.0-3.0": 1, "3.0-": 1, "no_p": 1}
    assert nonzero(al["by_p"]) == {"0.05-0.1": 1, "0.1-0.2": 1, "0.2-0.4": 3, "no_p": 1}
    assert (al["overall"]["keep_n"], al["overall"]["keep_base"]) == (2, 4)
    text = decay.report_text(dist)
    assert isinstance(text, str) and text.strip()


# ---------------------------------------------------------------- 推定（plan 2.4、C5）


def est_obs():
    cell00 = [(1, 4.0, 4.0 * math.exp(v)) for v in (-0.2, -0.4, -0.6)]  # EV 1.2・オッズ 4 → (0, 0)
    out = [
        mk_obs(i + 1, 1, role="candidate", p=0.3, t5=t5, final=f)
        for i, (_, t5, f) in enumerate(cell00)
    ]
    out += [  # EV 2.4・オッズ 30 → (2, 3)
        mk_obs(10 + i, 6, role="bet", p=0.08, t5=30.0, final=30.0 * math.exp(v), date=D2)
        for i, v in enumerate((-1.5, -2.5))
    ]
    out.append(mk_obs(20, 2, role=None, p=0.3, t5=4.0, final=400.0))  # 役でない艇は使わない
    out.append(mk_obs(21, 3, role="candidate", p=0.3, t5=4.0, final=None, excluded="final_missing"))
    return out


def make_params(obs=None, *, version: int = 1, status: str | None = None, frm=D1, to=D2):
    """estimate の版に、書くときに足す coverage・last_settled_at_creation（api 3 節）を足す。"""
    p = decay.estimate(
        est_obs() if obs is None else obs,
        version=version,
        status=status or decay.STATUS_PROVISIONAL,
        est_from=frm,
        est_to=to,
        created_at=at(D3, 23),
    )
    days = [frm + dt.timedelta(days=i) for i in range((to - frm).days + 1)]
    cov = {"races": 3, "canceled": 0, "with_outcome": 3, "with_final": 3, "complete": True}
    p.setdefault("coverage", {d.isoformat(): dict(cov) for d in days})
    p.setdefault("last_settled_at_creation", to.isoformat())
    return p


def test_estimate_m1_m2_shrinkage() -> None:
    p = make_params()
    json.dumps(p)
    assert p["format"] == "boatev-decay-params" and p["format_version"] == 1
    assert (p["version"], p["status"]) == (1, "provisional")
    assert (p["est_from"], p["est_to"]) == ("2026-01-13", "2026-01-14")
    assert p["population"] == "candidates"
    assert p["n"] == 5
    assert p["n_by_day"] == {"2026-01-13": 3, "2026-01-14": 2}
    assert {k: v for k, v in p["excluded"].items() if v} == {"final_missing": 1}
    assert isinstance(p["inputs_sha256"], str) and len(p["inputs_sha256"]) == 64
    m = statistics.median([-0.2, -0.4, -0.6, -1.5, -2.5])
    assert p["m1"]["l_hat"] == pytest.approx(m)
    assert p["m1"]["factor"] == pytest.approx(math.exp(m))
    m2 = p["m2"]
    assert (m2["ev_edges"], m2["odds_edges"], m2["shrink_k"]) == ([1.5, 2.0], [5.0, 10.0, 20.0], 20)
    cells = m2["cells"]
    assert [(c["ev_band"], c["odds_band"]) for c in cells] == [
        (e, o) for e in range(3) for o in range(4)
    ]
    by = {(c["ev_band"], c["odds_band"]): c for c in cells}
    assert by[(0, 0)]["n"] == 3
    assert by[(0, 0)]["median_l"] == pytest.approx(-0.4)
    assert by[(0, 0)]["l_hat"] == pytest.approx((3 * -0.4 + 20 * m) / 23)
    assert by[(2, 3)]["n"] == 2
    assert by[(2, 3)]["l_hat"] == pytest.approx((2 * -2.0 + 20 * m) / 22)
    empty = [c for k, c in by.items() if k not in ((0, 0), (2, 3))]
    assert all(c["n"] == 0 and c["median_l"] is None for c in empty)
    assert all(c["l_hat"] == pytest.approx(m) for c in empty)
    assert decay.validate_params(p, version=1)["version"] == 1


def test_estimate_without_usable_candidates_raises() -> None:
    only_others = [o for o in est_obs() if o.role is None or o.excluded is not None]
    with pytest.raises(decay.DecayError):
        make_params(only_others)


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda p: p.update(format="x"), id="format"),
        pytest.param(lambda p: p.update(version=2), id="version-mismatch"),
        pytest.param(lambda p: p.update(status="draft"), id="status"),
        pytest.param(lambda p: p["m1"].update(l_hat=None), id="m1-null"),
        pytest.param(lambda p: p["m1"].update(l_hat=float("inf")), id="m1-inf"),
        pytest.param(lambda p: p["m2"]["cells"].pop(), id="11-cells"),
        pytest.param(lambda p: p["m2"]["cells"][0].update(l_hat=float("nan")), id="cell-nan"),
        pytest.param(lambda p: p["m2"].update(shrink_k="20"), id="shrink-k"),
        pytest.param(lambda p: p.update(est_from="2026/01/13"), id="date"),
        pytest.param(lambda p: p.pop("coverage"), id="no-coverage"),
        pytest.param(lambda p: p.pop("last_settled_at_creation"), id="no-last-settled"),
    ],
)
def test_validate_params_rejects_bad_shape(mutate) -> None:
    p = json.loads(json.dumps(make_params()))
    mutate(p)
    with pytest.raises(decay.DecayError):
        decay.validate_params(p, version=1)


def test_l_hat_m1_and_m2() -> None:
    p = make_params()
    by = {(c["ev_band"], c["odds_band"]): c["l_hat"] for c in p["m2"]["cells"]}
    for ev, odds in [(1.2, 4.0), (2.4, 30.0), (1.5, 5.0), (0.8, 20.0)]:
        assert decay.l_hat(p, "M1", ev, odds) == pytest.approx(p["m1"]["l_hat"])
        assert decay.l_hat(p, "M2", ev, odds) == pytest.approx(by[decay.m2_cell(ev, odds)])
    assert decay.l_hat(p, "M2", 2.4, 30.0) == pytest.approx(by[(2, 3)])
    assert decay.l_hat(p, "M2", 0.8, 3.0) == pytest.approx(by[(0, 0)])


# ---------------------------------------------------------------- 選別（plan 2.7、C3・C4）


def select(rec, params_list=()):
    return decay.select_day(
        rec.date, rec.bets, rec.t5, rec.probs, list(params_list), selected_at=SEL_AT
    )


def rows_of(rows, model: str, version: int | None = None) -> dict[str, dict]:
    out = {}
    for r in rows:
        if r["model"] == model and (version is None or r["param_version"] == version):
            assert r["race_id"] not in out
            out[r["race_id"]] = r
    return out


def test_select_has_no_settlement_inputs() -> None:
    names = list(inspect.signature(decay.select_day).parameters)
    assert names == ["date", "bets", "t5", "probs", "params_list", "selected_at"]


def test_select_m0_matches_main_decision() -> None:
    """C4：probs のあるレースで M0 の艇は本判定の候補（bets_log の役の艇）と同じ。"""
    races = [
        Race(rno=1),  # 6 号艇（EV 2.4）
        # EV 同点（1.2）→ p* の大きい 2 号艇
        Race(rno=2, p={**P_LOW, 2: 0.3, 3: 0.2}, odds={**ODDS_LOW, 2: 4.0, 3: 6.0}),
        # EV・p* 同点 → 艇番の小さい 4 号艇
        Race(rno=3, p={**P_LOW, 4: 0.2, 5: 0.2}, odds={**ODDS_LOW, 4: 6.0, 5: 6.0}),
        # 規則は rules_json から（ev_min 1.3・odds_max 20）→ 5 号艇（EV 1.5）
        Race(rno=4, rules=betting.BettingRules(ev_min=1.3, odds_max=20.0)),
        Race(rno=5, p=P_LOW, odds=ODDS_LOW),  # 候補なし
        # p_min 未満（6 号艇 p 0.04）・オッズ上限超え（5 号艇 60 倍）は資格なし → 4 号艇
        Race(rno=6, p={**P_LOW, 4: 0.12, 6: 0.04}, odds={**ODDS_LOW, 4: 10.0, 5: 60.0, 6: 90.0}),
        # 1 倍は資格なし → 3 号艇
        Race(rno=7, p={**P_LOW, 1: 0.9, 3: 0.2}, odds={**ODDS_LOW, 1: 1.0, 3: 6.0}),
    ]
    assert [role_boat(r) for r in races] == [6, 2, 4, 5, None, 4, 3]
    rec = day_records(decay, D1, races, settled=False)
    rows = select(rec)
    assert len(rows) == len(races)  # 版が無ければ M0 だけ
    m0 = rows_of(rows, "M0")
    for race in races:
        rid = race.rid(D1)
        r = m0[rid]
        log = next(x for x in rec.bets if x["race_id"] == rid)
        assert r["boat"] == role_boat(race), rid
        assert (r["universe"], r["excluded"], r["param_version"]) == ("all", None, 0)
        assert r["date"] == D1 and r["decided_at"] == log["decided_at"]
        assert r["odds_at"] == race.odds_at(D1) and r["selected_at"] == SEL_AT
        assert r["close_time"] == race.close_time
        assert r["l_hat"] is None
        if r["boat"] is not None:
            assert (r["p_star"], r["odds_t5"]) == (log["p_final"], log["odds_at_bet"])
            assert r["ev_t5"] == pytest.approx(log["ev"])
            assert r["ev_hat"] == pytest.approx(r["ev_t5"])
    assert m0[races[5].rid(D1)]["n_eligible"] == 4  # p_min 未満・上限超えを除く
    assert m0[races[6].rid(D1)]["n_eligible"] == 5  # 1 倍を除く


def decayed_params() -> dict:
    """(0, 0) は減衰しない、(0, 2)・(1, 2)・(2, 3) は強く減衰する版。

    (0, 0) は 400 件・l=0、ほかの 3 セルは 80 件ずつ・l=−2（計 640 件、l=−2 は 240 件）なので
    全体の中央値 m = 0。縮小（K=20）後：M1 の l̂ = 0、(0, 0) の l̂ = 0、3 セルの l̂ =
    (80×−2 + 20×0)/100 = −1.6（× 0.20）、空のセルは m = 0。
    """

    def cell(rno0: int, n: int, boat: int, p: float, t5: float, lv: float) -> list:
        role = "candidate" if lv == 0.0 else "bet"
        final = t5 * math.exp(lv)
        return [mk_obs(rno0 + i, boat, role=role, p=p, t5=t5, final=final) for i in range(n)]

    obs = cell(1000, 400, 1, 0.5, 2.4, 0.0)  # EV 1.2・オッズ 2.4 → (0, 0)
    obs += cell(2000, 80, 4, 0.1, 12.0, -2.0)  # EV 1.2・オッズ 12 → (0, 2)
    obs += cell(3000, 80, 5, 0.1, 15.0, -2.0)  # EV 1.5・オッズ 15 → (1, 2)
    obs += cell(4000, 80, 6, 0.08, 30.0, -2.0)  # EV 2.4・オッズ 30 → (2, 3)
    return make_params(obs)


def reference_pick(race: Race, params: dict, model: str):
    """M1・M2 の規則（plan 2.7）。

    資格のある艇の EV_hat ≥ ev_min の中で (EV_hat, p*, −艇) が最大。
    """
    best = None
    for b, p in race.p.items():
        o = race.priced().get(b)
        if o is None or p < race.rules.p_min or not (1.0 < o <= race.rules.odds_max):
            continue
        ev = ev_of(p, o)
        lh = decay.l_hat(params, model, ev, o)
        ev_hat = ev * math.exp(lh)
        if ev_hat < race.rules.ev_min:
            continue
        key = (ev_hat, p, -b)
        if best is None or key > best[0]:
            best = (key, b, ev_hat, lh)
    return best


def test_select_m1_m2_follow_ev_hat_rule() -> None:
    params = decayed_params()
    races = [
        # EV：1 号艇 1.2 (0, 0)・4 号艇 1.2 (0, 2)・5 号艇 1.5 (1, 2)・6 号艇 2.4 (2, 3)
        # M0・M1（l̂=0）は 6。M2 の EV_hat は 1.2・0.24・0.30・0.48 → 1 号艇だけが 1.10 以上
        Race(rno=1, p={**P6, 1: 0.5}, odds={**ODDS6, 1: 2.4}),
        Race(rno=2),
        Race(rno=3, p=P_LOW, odds=ODDS_LOW),
    ]
    rec = day_records(decay, D1, races, settled=False)
    rows = select(rec, [params])
    assert len(rows) == 3 * len(races)
    assert rows_of(rows, "M0")[races[0].rid(D1)]["boat"] == 6
    assert rows_of(rows, "M1", 1)[races[0].rid(D1)]["boat"] == 6
    assert rows_of(rows, "M2", 1)[races[0].rid(D1)]["boat"] == 1
    for model in ("M1", "M2"):
        got = rows_of(rows, model, 1)
        for race in races:
            r = got[race.rid(D1)]
            ref = reference_pick(race, params, model)
            assert r["universe"] == "all" and r["excluded"] is None
            if ref is None:
                assert r["boat"] is None, (model, race.rno)
                continue
            _, boat, ev_hat, lh = ref
            assert r["boat"] == boat, (model, race.rno)
            assert r["l_hat"] == pytest.approx(lh)
            assert r["ev_hat"] == pytest.approx(ev_hat)
            assert r["ev_t5"] == pytest.approx(ev_of(race.p[boat], race.priced()[boat]))
            if model == "M2":
                e, o = decay.m2_cell(r["ev_t5"], r["odds_t5"])
                assert r["cell"] == f"e{e}o{o}"
            else:
                assert r["cell"] is None


def test_select_one_row_per_model_and_version() -> None:
    p1 = make_params()
    p2 = make_params(version=2)
    rec = day_records(decay, D1, [Race(rno=1), Race(rno=2)], settled=False)
    rows = select(rec, [p1, p2])
    keys = sorted((r["race_id"], r["model"], r["param_version"]) for r in rows)
    want = sorted(
        (race, m, v)
        for race in (rid_of(D1, "04", 1), rid_of(D1, "04", 2))
        for m, v in [("M0", 0), ("M1", 1), ("M2", 1), ("M1", 2), ("M2", 2)]
    )
    assert keys == want


def test_select_without_probs_uses_role_boat_only() -> None:
    races = [
        Race(rno=1, probs=False),  # 役は 6 号艇
        Race(rno=2, probs=False, p=P_LOW, odds=ODDS_LOW),  # 候補なし
    ]
    rec = day_records(decay, D1, races, settled=False)
    none_decay = make_params([mk_obs(1, 1, role="bet", p=0.3, t5=4.0, final=4.0)])  # l̂ = 0
    rows = select(rec, [none_decay])
    a, b = races[0].rid(D1), races[1].rid(D1)
    for r in rows:
        assert r["universe"] == "candidate"
        assert r["boat"] == (6 if r["race_id"] == a else None), r
    assert {r["model"] for r in rows if r["race_id"] == b} == {"M0", "M1", "M2"}
    # 減衰が強ければ役の艇も選ばない（ほかの艇には p* が無いので選べない）
    rows2 = select(rec, [decayed_params()])
    assert rows_of(rows2, "M1", 1)[a]["boat"] in (None, 6)
    assert rows_of(rows2, "M2", 1)[a]["boat"] is None


def _late_case(case: str):
    race = Race(rno=1)
    probs = case != "t5-after-close-no-probs"
    race.probs = probs
    if case == "odds-at-close":
        race.t5_lead = dt.timedelta(0)
    elif case == "decided-after-close":
        race.decided_lead = dt.timedelta(seconds=-30)
    elif case == "t5-after-close-no-probs":
        race.t5_lead = dt.timedelta(seconds=-5)
    rec = day_records(decay, D1, [race], settled=False)
    bets = [dict(r) for r in rec.bets]
    probs_rows = [dict(r) for r in rec.probs]
    if case == "no-close-time":
        for r in bets + probs_rows:
            r["close_time"] = None
    elif case == "no-rules":
        bets[0]["rules_json"] = "not json"
    return decay.select_day(D1, bets, rec.t5, probs_rows, [decayed_params()], selected_at=SEL_AT)


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("odds-at-close", "late"),
        ("decided-after-close", "late"),
        ("t5-after-close-no-probs", "late"),
        ("no-close-time", "no_close_time"),
        ("no-rules", "no_rules"),
    ],
)
def test_select_skips_late_or_unknown_races(case: str, reason: str) -> None:
    """C3：T-5 の取得か判定が締切以後のレースは late で、どのモデルも選ばない。"""
    rows = _late_case(case)
    assert {r["model"] for r in rows} == {"M0", "M1", "M2"}
    assert all(r["boat"] is None and r["excluded"] == reason for r in rows), rows


def test_select_just_before_close_is_not_late() -> None:
    race = Race(rno=1, t5_lead=dt.timedelta(seconds=1), decided_lead=dt.timedelta(seconds=1))
    rows = select(day_records(decay, D1, [race], settled=False))
    assert [(r["boat"], r["excluded"]) for r in rows] == [(6, None)]


def test_select_same_with_or_without_settlement() -> None:
    """C3：確定オッズ・成績・精算の列は選別の入力にならない。"""
    races = [Race(rno=1), Race(rno=2, probs=False)]
    a = day_records(decay, D1, races, settled=True)
    b = day_records(decay, D1, races, settled=False)
    assert a.final_odds and not b.final_odds
    params = [decayed_params()]
    base = select(a, params)
    assert base == select(b, params)

    def sel(bets):
        return decay.select_day(D1, bets, a.t5, a.probs, params, selected_at=SEL_AT)

    # 精算後の bets_log の行（betslog.settle_rows）でも同じ
    settled = betslog.settle_rows(a.bets, a.outcomes, a.final_odds, at(D2, 6))
    assert any(r["result"] is not None for r in settled)
    assert sel(settled) == base
    # 精算の列を任意の値に変えても同じ
    junk = {
        "final_odds": 999.0,
        "result": "hit",
        "finish": 1,
        "status": "K",
        "race_canceled": True,
        "win_payout_per100": 12345,
        "payout_yen": 99999,
        "placed_payout_yen": 99999,
        "placed": True,
        "placed_stake_yen": 500,
        "settled_at": at(D2, 7),
        "unsettled_reason": "no_results",
    }
    assert sel([{**r, **junk} for r in a.bets]) == base


def test_ev_t5_is_recomputed_from_p_and_odds() -> None:
    """EV_T5 は bets_log の ev の列でなく Decimal(str(p*)) * Decimal(str(T-5)) で計算し直す。"""
    races = [Race(rno=1), Race(rno=2, probs=False)]
    rec = day_records(decay, D1, races)
    base = select(rec)
    bets = [{**r, "ev": 0.01} for r in rec.bets]  # 列の ev を壊す
    assert decay.select_day(D1, bets, rec.t5, rec.probs, [], selected_at=SEL_AT) == base
    tweaked = decay.DayRecords(
        date=rec.date,
        bets=bets,
        t5=rec.t5,
        probs=rec.probs,
        snaps=rec.snaps,
        final_odds=rec.final_odds,
        outcomes=rec.outcomes,
    )
    got = {(o.race_id, o.boat): o.ev_t5 for o in decay.observations(tweaked)}
    for race in races:
        assert got[(race.rid(D1), 6)] == ev_of(0.08, 30.0)


# ---------------------------------------------------------------- 採点（plan 2.8、C8）


def test_score_day_states_and_payouts() -> None:
    races = [
        Race(rno=1, winner=6, win_per100=3500, final={b: 5.0 for b in range(1, 6)} | {6: 25.0}),
        Race(rno=2, winner=1, win_per100=150, final={1: 1.5, 6: 12.0}),
        Race(rno=3, canceled=True, final={}),
        Race(rno=4, tokubarai=True, winner=1),
        Race(rno=5, status={6: "K"}, final={1: 1.4}),
        Race(rno=6, outcome=False),
        Race(rno=7, canceled=True),  # 後で --race をやり直した（decided_at が違う）。stale が先
        Race(rno=8, final={1: 1.4}),  # 確定オッズ無し（K/F/L でない）
        Race(rno=9, tokubarai=True, final={1: 1.4}, status={6: "K"}),  # tokubarai が absent より先
    ]
    old = day_records(decay, D1, races)
    sel = select(old)
    assert all(r["boat"] == 6 for r in sel)
    races[6].decided_lead = dt.timedelta(minutes=6)
    rec = day_records(decay, D1, races)
    rows = decay.score_day(rec, sel, scored_at=at(D2, 23))
    got = {r["race_id"]: r for r in rows}
    assert len(got) == len(rows) == len(races)
    rid = {race.rno: race.rid(D1) for race in races}

    hit = got[rid[1]]
    assert hit["score_state"] == "scored" and hit["scored_at"] == at(D2, 23)
    assert (hit["model"], hit["param_version"], hit["boat"]) == ("M0", 0, 6)
    assert hit["final_odds"] == 25.0
    assert hit["ev_final"] == pytest.approx(ev_of(0.08, 25.0))
    assert hit["r"] == pytest.approx(25.0 / 30.0 - 1)
    assert hit["l"] == pytest.approx(math.log(25.0 / 30.0))
    assert hit["keep"] is True
    assert (hit["result"], hit["payout_per100"]) == ("hit", 3500)

    lose = got[rid[2]]
    assert lose["score_state"] == "scored" and lose["keep"] is False
    assert lose["ev_final"] == pytest.approx(ev_of(0.08, 12.0))
    assert (lose["result"], lose["payout_per100"]) == ("lose", 0)

    assert got[rid[3]]["score_state"] == "canceled"
    assert (got[rid[3]]["result"], got[rid[3]]["payout_per100"]) == ("refund", 100)
    assert got[rid[4]]["score_state"] == "tokubarai"
    assert got[rid[4]]["payout_per100"] == 70
    k = got[rid[5]]
    assert (k["score_state"], k["final_odds"], k["ev_final"]) == ("absent", None, None)
    assert (k["result"], k["payout_per100"]) == ("refund", 100)
    no = got[rid[6]]
    assert no["score_state"] == "no_outcome"
    assert (no["ev_final"], no["result"], no["payout_per100"]) == (None, None, None)
    assert got[rid[7]]["score_state"] == "stale"
    fm = got[rid[8]]
    assert (fm["score_state"], fm["final_odds"]) == ("final_missing", None)
    assert (fm["result"], fm["payout_per100"]) == ("lose", 0)
    tk = got[rid[9]]  # 特払いのレースでも K の艇は返還
    assert (tk["score_state"], tk["result"], tk["payout_per100"]) == ("tokubarai", "refund", 100)
    for r in rows:
        if r["score_state"] != "scored":
            assert r["ev_final"] is None and r["r"] is None and r["keep"] is None


def test_score_day_only_rows_with_a_boat() -> None:
    races = [Race(rno=1), Race(rno=2, p=P_LOW, odds=ODDS_LOW)]
    rec = day_records(decay, D1, races)
    sel = select(rec, [decayed_params()])
    rows = decay.score_day(rec, sel, scored_at=at(D2, 23))
    picked = {(r["race_id"], r["model"], r["param_version"]) for r in sel if r["boat"] is not None}
    assert {(r["race_id"], r["model"], r["param_version"]) for r in rows} == picked


# ---------------------------------------------------------------- 集計（plan 2.9・2.10、C9）


def _world(day_races: dict[dt.date, list[Race]], params_list):
    sel, scored, bets = {}, {}, {}
    for d, races in day_races.items():
        rec = day_records(decay, d, races)
        sel[d] = decay.select_day(d, rec.bets, rec.t5, rec.probs, params_list, selected_at=SEL_AT)
        scored[d] = decay.score_day(rec, sel[d], scored_at=at(D3, 23))
        bets[d] = rec.bets
    return sel, scored, bets


def _summ(sel, scored, bets, params_list, note=None):
    return decay.summarize(
        sel,
        scored,
        bets,
        params_list,
        settled_days=sorted(scored),
        generated_at=at(D3, 23, 30),
        official_note=note,
    )


def _expected(scored_rows, sel_rows, bets_rows, model: str, version: int) -> dict:
    """plan 2.9 の数え方（races は bets_log のレース数、平均・保持率は scored の行だけ）。"""
    v = 0 if model == "M0" else version
    sel = [r for r in sel_rows if r["model"] == model and r["param_version"] == v]
    sc = [r for r in scored_rows if r["model"] == model and r["param_version"] == v]
    ok = [r for r in sc if r["score_state"] == "scored"]
    res = [r for r in sc if r["result"] is not None]
    return {
        "races": len({r["race_id"] for r in bets_rows}),
        "selected": sum(r["boat"] is not None for r in sel),
        "scored": len(ok),
        "mean_ev_final": statistics.fmean([r["ev_final"] for r in ok]) if ok else None,
        "hits": sum(r["result"] == "hit" for r in res),
        "roi": sum(r["payout_per100"] for r in res) / (100 * len(res)) if res else None,
        "keep_rate": sum(r["keep"] for r in ok) / len(ok) if ok else None,
    }


def test_summarize_periods_metrics_and_consistency() -> None:
    d1_races = [Race(rno=1, winner=6, win_per100=1500), Race(rno=2)]
    d2_races = [
        Race(rno=1, winner=6, win_per100=2800),
        Race(rno=2, p={**P6, 1: 0.5}, odds={**ODDS6, 1: 2.4}),
        Race(rno=3, probs=False, skip_reason=betting.SKIP_DAILY_STOP_LOSS),
    ]
    params = make_params(
        [mk_obs(i, 6, role="bet", p=0.08, t5=30.0, final=15.0) for i in range(3)], frm=D1, to=D1
    )
    sel, scored, bets = _world({D1: d1_races, D2: d2_races}, [params])
    s = _summ(sel, scored, bets, [params])
    json.dumps(s)
    assert s["selected_days"] == s["settled_days"] == ["2026-01-13", "2026-01-14"]
    assert [v["version"] for v in s["versions"]] == [1]
    assert s["versions"][0]["status"] == "provisional"
    assert s["primary_version"] == 1
    assert s["official"]["version"] is None
    assert s["consistency"]["races_checked"] == 4  # probs のあるレース
    assert s["consistency"]["m0_mismatch"] == 0

    bv = s["by_version"]["1"]
    assert bv["in_sample"]["days"] == ["2026-01-13"]
    assert bv["out_of_sample"]["days"] == ["2026-01-14"]
    for period, d in (("in_sample", D1), ("out_of_sample", D2)):
        for model in ("M0", "M1", "M2"):
            got = bv[period][model]
            want = _expected(scored[d], sel[d], bets[d], model, 1)
            for k, v in want.items():
                assert got[k] == (pytest.approx(v) if isinstance(v, float) else v), (
                    period,
                    model,
                    k,
                )
            if got["mean_ev_final"] is not None and got["mean_ev_hat"]:
                assert got["calibration"] == pytest.approx(
                    got["mean_ev_final"] / got["mean_ev_hat"]
                )
            rates = [got["input_missing"] / got["races"]]
            if got["selected"]:
                rates.append((got["final_missing"] + got["stale"]) / got["selected"])
            assert got["missing_rate"] == pytest.approx(max(rates))
    out = bv["out_of_sample"]
    assert out["M0"]["races"] == 3
    assert out["M0"]["mean_ev_hat"] == pytest.approx(out["M0"]["mean_ev_t5"])
    # probs の無いレース（universe candidate）は M1・M2 だけの入力の欠け
    assert (out["M0"]["input_missing"], out["M1"]["input_missing"], out["M2"]["input_missing"]) == (
        0,
        1,
        1,
    )
    for model in ("M1", "M2"):
        promo = bv["promotion"][model]
        assert promo["provisional"] is True
        assert promo["n_ge_min"] is False and promo["all"] is False
    assert decay.summary_text(s).strip()

    # 推定期間後は max(est_to, last_settled_at_creation) より後の日だけ
    late_params = {**params, "last_settled_at_creation": D2.isoformat()}
    s3 = _summ(sel, scored, bets, [late_params])
    assert s3["by_version"]["1"]["out_of_sample"]["days"] == []
    assert s3["by_version"]["1"]["in_sample"]["days"] == ["2026-01-13"]

    # M0 の艇を変えると整合の検査が拾う
    bad = {d: [dict(r) for r in rows] for d, rows in sel.items()}
    target = rid_of(D2, "04", 1)
    for r in bad[D2]:
        if r["race_id"] == target and r["model"] == "M0":
            r["boat"] = 1
    s2 = _summ(bad, scored, bets, [params])
    assert s2["consistency"]["m0_mismatch"] == 1
    assert target in s2["consistency"]["mismatch_races"]


def test_summarize_promotion_conditions() -> None:
    """2.10：推定期間後で M1・M2 の平均 EV_final が M0 を超え 1.05 以上・件数 100 以上・
    キャリブレーション 0.90〜1.10・M0 の 3 割以上・欠測 2% 未満なら all。"""
    half = [mk_obs(1, 1, role="bet", p=0.3, t5=4.0, final=2.0)]  # l̂ = ln 0.5（全セル）
    params = make_params(half, status=decay.STATUS_OFFICIAL, frm=D1, to=D1)
    others = {2: 0.2, 3: 0.15, 4: 0.1, 5: 0.08, 6: 0.07}
    odds = {1: 6.0, 2: 3.0, 3: 4.0, 4: 5.0, 5: 6.0, 6: 8.0}
    jcds = [f"{j:02d}" for j in range(1, 11)]
    grid = [(j, r) for j in jcds for r in range(1, 13)]
    # Y：EV 2.4 → 確定 3.0 で EV_final 1.2（M1・M2 の EV_hat 1.2）
    # X：EV 1.2 → 0.6（M1・M2 は選ばない）
    keep = [
        Race(jcd=j, rno=r, p={1: 0.4, **others}, odds=odds, final={**odds, 1: 3.0}, winner=2)
        for j, r in grid[:100]
    ]
    drop = [
        Race(jcd=j, rno=r, p={1: 0.2, **others}, odds=odds, final={**odds, 1: 3.0}, winner=2)
        for j, r in grid[100:120]
    ]
    sel, scored, bets = _world({D1: [Race(rno=1)], D2: keep + drop}, [params])
    s = _summ(sel, scored, bets, [params], note="正式版")
    assert s["official"]["version"] == 1 and s["primary_version"] == 1
    out = s["by_version"]["1"]["out_of_sample"]
    assert (out["M0"]["selected"], out["M1"]["selected"], out["M2"]["selected"]) == (120, 100, 100)
    assert out["M0"]["mean_ev_final"] == pytest.approx(1.1)
    for model in ("M1", "M2"):
        assert out[model]["mean_ev_final"] == pytest.approx(1.2)
        assert out[model]["calibration"] == pytest.approx(1.0)
        promo = s["by_version"]["1"]["promotion"][model]
        assert promo == {
            "provisional": False,
            "ev_final_gt_m0": True,
            "ev_final_ge_min": True,
            "n_ge_min": True,
            "calibration_ok": True,
            "share_ge_min": True,
            "missing_ok": True,
            "all": True,
        }


def test_role_constants_match_shadow() -> None:
    # 観測の役は shadow の ROLE_*（bets_log の決定の値とは別の名前空間）
    assert betslog.DECISION_BET == "bet"
    obs = decay.observations(day_records(decay, D1, [Race(rno=1)]))
    assert {o.role for o in obs} == {"bet", None}
