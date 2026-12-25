"""s26 シャドー記録（`boatev.shadow` と today の 2 か所の差し込み）の受入テスト。

基準は `.claude/loop/s26-odds-decay-recording/plan.md` の C1〜C3・C5・C7・C8。名前は同じフォルダの
api.md の取り決めだけを使う。ネットワークに出ない（ページは偽のセッション、取得は偽物）。
本判定の記録（bets_log・odds_t5）と表示は、シャドー記録の有無・失敗で変わらないことを確かめる。
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from test_today import (
    ALL_EVEN,
    FIX_ODDS,
    RACE_NOW,
    RID,
    SETTLE_NOW,
    expected_race,
    finishes,
    log_rows,
    place_final_odds,
    run_race,
    settle_tables,
)
from today_helpers import (
    D,
    build_race_base,
    copy_race_base,
    log_row,
    make_cfg,
    now_at,
    place_tables,
    snapshot_rows,
    write_log,
)

from boatev import betslog, betting, download, today
from boatev.features import FEATURES_VERSION
from boatev.today import JST

try:
    from boatev import shadow
except ImportError:  # W1 の前（受入テストは赤）
    shadow = None


@pytest.fixture(autouse=True)
def _need_shadow():
    if shadow is None:
        pytest.fail("boatev.shadow が無い（W1 の前）")


MARK = "[記録拡張]"
CLOSE = dt.time(11, 44)  # 合成 B の 04 3R の締切


def without_mark(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if not ln.startswith(MARK)]


def mark_lines(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith(MARK)]


@pytest.fixture(scope="module")
def shadow_base(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("shadow-base")
    build_race_base(root)
    return root


@pytest.fixture
def world(tmp_path, shadow_base):
    """shadow_base の写しを tmp_path/<name> に置いた設定を返す。"""

    def make(name: str = "a", **kw):
        return copy_race_base(shadow_base, tmp_path / name, **kw)

    return make


# ---------------------------------------------------------------- 置き場・表の形


def test_paths_and_schemas(tmp_path):
    data = tmp_path / "data"
    sd = today.today_dir(data) / "shadow"
    assert shadow.shadow_dir(data) == sd
    assert shadow.day_path(data, shadow.TABLE_PROBS, D) == sd / "probs" / "20260115.parquet"
    assert shadow.day_path(data, shadow.TABLE_SNAPSHOTS, D) == sd / "snapshots" / "20260115.parquet"
    assert shadow.day_path(data, shadow.TABLE_FINAL, D) == sd / "final" / "20260115.parquet"
    assert shadow.pages_dir(data, D) == sd / "pages" / "20260115"
    assert shadow.stop_path(data) == sd / "STOP"
    assert shadow.lock_path(data) == today.today_dir(data) / ".locks" / "shadow.lock"
    assert shadow.LABELS == ("T-10", "T-2")
    assert shadow.SNAPSHOT_LEAD == {
        "T-10": dt.timedelta(minutes=10),
        "T-2": dt.timedelta(minutes=2),
    }
    assert shadow.SCHEMAS[shadow.TABLE_PROBS].names == [
        "race_id",
        "date",
        "jcd",
        "rno",
        "close_time",
        "boat",
        "decided_at",
        "odds_at",
        "odds_state",
        "odds_t5",
        "p_model",
        "q_market",
        "p_final",
        "ev",
        "decision",
        "skip_reason",
        "role",
        "model_sha256",
        "temperature",
        "alpha",
        "beta",
        "features_version",
        "odds_page",
    ]
    assert shadow.SCHEMAS[shadow.TABLE_SNAPSHOTS].names == [
        "race_id",
        "date",
        "jcd",
        "rno",
        "close_time",
        "label",
        "boat",
        "target_at",
        "fetched_at",
        "status",
        "reason",
        "odds_state",
        "odds",
        "page_file",
        "recorded_at",
        "source",
    ]
    assert shadow.SCHEMAS[shadow.TABLE_FINAL].names == [
        "race_id",
        "date",
        "boat",
        "decision",
        "skip_reason",
        "role",
        "odds_t5",
        "p_final",
        "p_source",
        "final_odds",
        "final_state",
        "joined_at",
    ]
    # ファイルが無ければ空、壊れていれば ShadowError
    assert shadow.read_day(data, shadow.TABLE_PROBS, D) == []
    p = shadow.day_path(data, shadow.TABLE_SNAPSHOTS, D)
    p.parent.mkdir(parents=True)
    p.write_bytes(b"not a parquet file")
    with pytest.raises(shadow.ShadowError):
        shadow.read_day(data, shadow.TABLE_SNAPSHOTS, D)


def test_shadow_lock_is_exclusive(tmp_path):
    data = tmp_path / "data"
    with shadow.shadow_lock(data):
        with pytest.raises(shadow.ShadowError):
            with shadow.shadow_lock(data):
                pass
    with shadow.shadow_lock(data):  # 放した後は取れる
        pass


# ---------------------------------------------------------------- C1・C2 全艇の記録（--race）


def probs_of(cfg, rid: str = RID) -> dict[int, dict]:
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D)
    out = {r["boat"]: r for r in rows if r["race_id"] == rid}
    assert len(out) == sum(r["race_id"] == rid for r in rows)  # 艇の重複なし
    return out


def odds_fetched_at(session, now: dt.datetime) -> dt.datetime:
    """偽のセッションの 2 件目（オッズ）の応答時刻＝odds_t5 の fetched_at（秒に切り捨て）。"""
    sec = session.starts[1] + session.duration - 1000.0
    return (now + dt.timedelta(seconds=sec)).replace(microsecond=0)


def ev_of(p: float, odds: float) -> float:
    return float(Decimal(str(p)) * Decimal(str(odds)))


def assert_probs_match_log(cfg, session, odds_map, *, rid=RID, jcd="04", rno=3, now=RACE_NOW):
    """probs の行（全艇）が bets_log・odds_t5 の行・ページの状態と合う。役の艇を返す。"""
    log = log_rows(cfg)[rid]
    probs = probs_of(cfg, rid)
    assert sorted(probs) == [1, 2, 3, 4, 5, 6]
    odds_at = odds_fetched_at(session, now)
    page = today.today_page_path(cfg.data_dir, "odds", jcd, rno, D, odds_at)
    assert page.is_file()
    for r in probs.values():
        assert (r["race_id"], r["date"], r["jcd"], r["rno"]) == (rid, D, jcd, rno)
        assert r["close_time"] == log["close_time"]
        assert r["decided_at"] == log["decided_at"]
        assert r["odds_at"] == odds_at
        assert (r["decision"], r["skip_reason"]) == (log["decision"], log["skip_reason"])
        assert r["model_sha256"] == log["model_sha256"]
        assert (r["temperature"], r["alpha"], r["beta"]) == (
            log["temperature"],
            log["alpha"],
            log["beta"],
        )
        assert r["features_version"] == FEATURES_VERSION
        assert Path(r["odds_page"]).name == page.name
    # オッズの状態と値
    t5 = {
        x["boat"]: x
        for x in betslog.read_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D)
        if x["race_id"] == rid
    }
    eff = {**FIX_ODDS, **odds_map}
    for b, r in probs.items():
        v = eff[b]
        if v is None:
            assert r["odds_state"] == shadow.ODDS_ABSENT
            for c in ("odds_t5", "p_model", "q_market", "p_final", "ev"):
                assert r[c] is None, (b, c)
        elif v == 0.0:
            assert r["odds_state"] == shadow.ODDS_ZERO
            for c in ("odds_t5", "q_market", "ev"):
                assert r[c] is None, (b, c)
            assert r["p_model"] is not None and r["p_final"] == r["p_model"]
        else:
            assert r["odds_state"] == shadow.ODDS_PRICED
            assert r["odds_t5"] == v == t5[b]["odds"]
            assert t5[b]["fetched_at"] == odds_at
            assert r["p_model"] is not None and r["q_market"] is not None
            assert r["p_final"] is not None
            assert r["ev"] == ev_of(r["p_final"], v)
    assert set(t5) == {b for b, r in probs.items() if r["odds_state"] == shadow.ODDS_PRICED}
    # 役（買い・候補）の艇の値は bets_log の行と完全一致
    roles = {b: r["role"] for b, r in probs.items() if r["role"] is not None}
    if log["decision"] == "bet":
        assert roles == {log["boat"]: shadow.ROLE_BET}
    elif log["candidate_boat"] is not None:
        assert roles == {log["candidate_boat"]: shadow.ROLE_CANDIDATE}
    else:
        assert roles == {}
    for b in roles:
        r = probs[b]
        assert r["p_model"] == log["p_model"]
        assert r["q_market"] == log["q_market"]
        assert r["p_final"] == log["p_final"]
        assert r["odds_t5"] == log["odds_at_bet"]
        assert r["ev"] == log["ev"]
    return roles


def test_race_buy_records_all_boats(world, capsys):
    cfg = world()
    exp = expected_race(cfg, FIX_ODDS, [])
    assert exp["dec"].should_bet
    code, out, s = run_race(cfg, capsys)
    assert code == 0, out
    assert mark_lines(out) == []  # 成功時は何も出さない
    roles = assert_probs_match_log(cfg, s, {})
    assert roles == {exp["dec"].boat: shadow.ROLE_BET}
    probs = probs_of(cfg)
    for i, b in enumerate(exp["boats"]):
        assert probs[b]["p_model"] == exp["p"][i]
        assert probs[b]["q_market"] == exp["q"][i]
        assert probs[b]["p_final"] == exp["ps"][i]


@pytest.mark.parametrize(
    ("prior", "odds", "reason"),
    [
        pytest.param(
            lambda: [log_row(D, "04", 1, stake=600), log_row(D, "20", 1, stake=400)],
            {},
            betting.SKIP_DAILY_STOP_LOSS,
            id="daily-stop-candidate",
        ),
        pytest.param(lambda: [], ALL_EVEN, betting.SKIP_NO_QUALIFYING_CANDIDATE, id="no-candidate"),
        pytest.param(lambda: [], {2: 0.0, 5: 0.0}, None, id="zero-votes"),
        pytest.param(lambda: [], {4: None}, None, id="absent"),
        pytest.param(lambda: [], {2: 0.0, 4: None}, None, id="zero-and-absent"),
        pytest.param(
            lambda: [],
            dict.fromkeys(range(1, 7), 0.0),
            betting.SKIP_NO_VALID_RUNNERS,
            id="all-zero",
        ),
    ],
)
def test_race_records_all_boats_in_each_case(world, capsys, prior, odds, reason):
    cfg = world()
    write_log(cfg, prior())
    code, out, s = run_race(cfg, capsys, odds=odds)
    assert code == 0, out
    if reason is not None:
        assert log_rows(cfg)[RID]["skip_reason"] == reason
    roles = assert_probs_match_log(cfg, s, odds)
    if reason == betting.SKIP_DAILY_STOP_LOSS:
        assert list(roles.values()) == [shadow.ROLE_CANDIDATE]
    assert mark_lines(out) == []


def test_race_below_min_unit_records_candidate(world, capsys):
    cfg = world(monthly_yen=4000)  # 1 点上限 80 円 → 100 円未満で見送り
    code, out, s = run_race(cfg, capsys)
    assert code == 0, out
    assert log_rows(cfg)[RID]["skip_reason"] == betting.SKIP_BELOW_MIN_UNIT
    roles = assert_probs_match_log(cfg, s, {})
    assert list(roles.values()) == [shadow.ROLE_CANDIDATE]


def test_race_rerun_replaces_race_rows(world, capsys):
    cfg = world()
    code, _, _ = run_race(cfg, capsys, "20", 3, now=now_at(D, 11, 41))  # 別レース（締切 11:48）
    assert code == 0
    code, _, _ = run_race(cfg, capsys)
    assert code == 0
    other = [r for r in shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D) if r["race_id"] != RID]
    assert len(other) == 6
    code, out, s = run_race(cfg, capsys, odds=ALL_EVEN, now=RACE_NOW + dt.timedelta(minutes=1))
    assert code == 0, out
    assert len(probs_of(cfg)) == 6
    assert_probs_match_log(cfg, s, ALL_EVEN, now=RACE_NOW + dt.timedelta(minutes=1))
    assert [
        r for r in shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D) if r["race_id"] != RID
    ] == other


# ---------------------------------------------------------------- C7 全艇の記録の失敗


def _log_and_t5(cfg) -> tuple[list[dict], list[dict]]:
    return (
        betslog.read_day(cfg.data_dir, betslog.TABLE_BETS_LOG, D),
        betslog.read_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D),
    )


@pytest.mark.parametrize("how", ["write_raises", "lock_held"])
@pytest.mark.parametrize("odds", [pytest.param({}, id="buy"), pytest.param(ALL_EVEN, id="skip")])
def test_race_shadow_failure_does_not_change_main_record(world, capsys, monkeypatch, how, odds):
    ok = world("ok")
    code_ok, out_ok, _ = run_race(ok, capsys, odds=odds)
    assert code_ok == 0

    ng = world("ng")
    if how == "write_raises":

        def boom(*a, **k):
            raise OSError("書けない")

        monkeypatch.setattr(shadow, "write_probs", boom)
        code, out, _ = run_race(ng, capsys, odds=odds)
    else:
        with shadow.shadow_lock(ng.data_dir):  # 別のプロセスが shadow を書いている
            code, out, _ = run_race(ng, capsys, odds=odds)
    assert code == code_ok == 0
    assert _log_and_t5(ng) == _log_and_t5(ok)
    assert without_mark(out) == out_ok.splitlines()
    assert len(mark_lines(out)) == 1
    assert "本判定" in mark_lines(out)[0]


# ---------------------------------------------------------------- C8 合成のリプレイ

REPLAY = [
    # (jcd, rno, 締切, ページのオッズ)：買い → 候補なし → 0.0 の艇 → 欠場 → 買い → 日次損切り
    ("04", 1, dt.time(10, 45), {}),
    ("20", 1, dt.time(10, 50), ALL_EVEN),
    ("04", 2, dt.time(11, 14), {2: 0.0}),
    ("20", 2, dt.time(11, 20), {4: None}),
    ("04", 3, dt.time(11, 44), {}),
    ("20", 3, dt.time(11, 48), {}),
]


def _replay(cfg, capsys) -> tuple[list[tuple[int, str]], list]:
    write_log(cfg, [log_row(D, "20", 12, stake=600)])  # 当日の未精算 600 円
    results, sessions = [], []
    for jcd, rno, close, odds in REPLAY:
        now = dt.datetime.combine(D, close, tzinfo=JST) - dt.timedelta(minutes=7)
        code, out, s = run_race(cfg, capsys, jcd, rno, now=now, odds=odds)
        results.append((code, out))
        sessions.append(s)
    return results, sessions


def test_replay_main_record_identical_with_and_without_shadow(world, capsys, monkeypatch):
    a = world("with")
    res_a, sessions = _replay(a, capsys)
    decisions = [
        (r["decision"], r["skip_reason"])
        for r in sorted(
            betslog.read_day(a.data_dir, betslog.TABLE_BETS_LOG, D), key=lambda r: r["decided_at"]
        )
    ]
    # 場面がそろっている（買い・候補なし・日次損切りの候補）
    assert ("bet", None) in decisions
    assert ("skip", betting.SKIP_NO_QUALIFYING_CANDIDATE) in decisions
    assert ("skip", betting.SKIP_DAILY_STOP_LOSS) in decisions
    for (jcd, rno, close, odds), s in zip(REPLAY, sessions, strict=True):
        now = dt.datetime.combine(D, close, tzinfo=JST) - dt.timedelta(minutes=7)
        rid = betslog.race_id_of(D, jcd, rno)
        assert_probs_match_log(a, s, odds, rid=rid, jcd=jcd, rno=rno, now=now)

    # 全艇の記録をしない世界（拡張前と同じ）
    monkeypatch.setattr(shadow, "write_probs", lambda *a, **k: None)
    b = world("without")
    res_b, _ = _replay(b, capsys)
    assert res_b == res_a  # 終了コードと標準出力が完全一致
    assert _log_and_t5(b) == _log_and_t5(a)

    # 全艇の記録が毎回失敗する世界
    def boom(*args, **kw):
        raise RuntimeError("壊れた")

    monkeypatch.setattr(shadow, "write_probs", boom)
    c = world("failing")
    res_c, _ = _replay(c, capsys)
    assert [code for code, _ in res_c] == [code for code, _ in res_a]
    for (_, out_c), (_, out_a) in zip(res_c, res_a, strict=True):
        assert without_mark(out_c) == out_a.splitlines()
        assert len(mark_lines(out_c)) == 1
    assert _log_and_t5(c) == _log_and_t5(a)
    assert not shadow.day_path(c.data_dir, shadow.TABLE_PROBS, D).exists()


# ---------------------------------------------------------------- C3 確定オッズの全艇結合

SETTLE_RACES = {
    ("04", 1): {"canceled": False, "results": finishes(2, 1, 3, 4, 5, 6), "win": {2: 350}},
    ("04", 2): {"canceled": False, "results": finishes(1, 2, 3, 4, 5, 6), "win": {1: 150}},
    ("20", 1): {"canceled": False, "results": finishes(1, 2, 3, 5, 6, b4="K"), "win": {1: 210}},
    ("20", 2): {"canceled": False, "results": finishes(1, 2, 3, 4, 5, 6), "win": {1: 120}},
}
# 全艇の確定オッズ（20 1R の 4 号艇は欠場で無い）
ALL_FINAL = {
    (j, r, b): round(1.0 + b * 1.5 + r / 10, 1)
    for (j, r) in SETTLE_RACES
    for b in range(1, 7)
    if (j, r, b) != ("20", 1, 4)
}


def settle_world(cfg) -> None:
    """D の bets_log（買い 3・日次損切りの候補つき見送り 1）と odds_t5、成績を置く。"""
    write_log(
        cfg,
        [
            log_row(D, "04", 1, boat=2, stake=200, odds_at_bet=4.0, p_final=0.30),
            log_row(D, "04", 2, boat=3, stake=100, odds_at_bet=5.0, p_final=0.25),
            log_row(D, "20", 1, boat=4, stake=100, odds_at_bet=10.0, p_final=0.12),
            log_row(
                D,
                "20",
                2,
                decision="skip",
                skip_reason=betting.SKIP_DAILY_STOP_LOSS,
                candidate_boat=5,
                p_model=0.2,
                q_market=0.18,
                p_final=0.22,
                odds_at_bet=6.0,
                ev=1.32,
                kelly_f=0.01,
            ),
        ],
    )
    t5 = [
        {
            "race_id": f"20260115{j}{r:02d}",
            "boat": b,
            "snapshot": "T-5",
            "odds": o,
            "fetched_at": now_at(D, 10, 25),
        }
        for (j, r, b), o in {
            ("04", 1, 1): 2.0,
            ("04", 1, 2): 4.0,
            ("04", 2, 3): 5.0,
            ("20", 1, 4): 10.0,
            ("20", 2, 5): 6.0,
            ("20", 2, 6): 30.0,
        }.items()
    ]
    betslog.write_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D, t5)
    place_tables(cfg, D, settle_tables(D, SETTLE_RACES))


def settle(cfg, capsys) -> tuple[int, str]:
    capsys.readouterr()
    code = today.run_settle(cfg, now=SETTLE_NOW)
    return code, capsys.readouterr().out


@pytest.fixture
def no_download(monkeypatch):
    monkeypatch.setattr(download, "run_download", lambda *a, **k: 0)


def test_settle_joins_final_odds_for_all_boats(tmp_path, capsys, no_download):
    cfg = make_cfg(tmp_path)
    settle_world(cfg)
    place_final_odds(cfg, D, ALL_FINAL)
    code, out = settle(cfg, capsys)
    assert code == 0, out
    assert mark_lines(out) == []
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_FINAL, D)
    got = {(r["race_id"], r["boat"]): r for r in rows}
    assert len(got) == len(rows) == 4 * 6
    log = log_rows(cfg)
    t5 = {
        (x["race_id"], x["boat"]): x["odds"]
        for x in betslog.read_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D)
    }
    for j, r in SETTLE_RACES:
        rid = betslog.race_id_of(D, j, r)
        lr = log[rid]
        role_boat = lr["boat"] if lr["decision"] == "bet" else lr["candidate_boat"]
        for b in range(1, 7):
            row = got[(rid, b)]
            assert row["date"] == D
            assert (row["decision"], row["skip_reason"]) == (lr["decision"], lr["skip_reason"])
            assert row["odds_t5"] == t5.get((rid, b))
            fo = ALL_FINAL.get((j, r, b))
            assert row["final_odds"] == fo
            assert row["final_state"] == (shadow.FINAL_NONE if fo is None else shadow.FINAL_PRICED)
            assert row["joined_at"] == SETTLE_NOW
            if b == role_boat:
                want_role = shadow.ROLE_BET if lr["decision"] == "bet" else shadow.ROLE_CANDIDATE
                assert row["role"] == want_role
                # probs の無い日は bets_log の買い・候補艇の p
                assert (row["p_final"], row["p_source"]) == (lr["p_final"], "bets_log")
            else:
                assert row["role"] is None
                assert (row["p_final"], row["p_source"]) == (None, None)
    # 候補つき見送りの艇にも確定オッズ（bets_log の final_odds は買いの行だけのまま）
    cand = got[(betslog.race_id_of(D, "20", 2), 5)]
    assert cand["role"] == shadow.ROLE_CANDIDATE and cand["final_odds"] == ALL_FINAL[("20", 2, 5)]


def _probs_row(rid: str, boat: int, p_final: float, **kw) -> dict:
    row = {
        "race_id": rid,
        "date": D,
        "jcd": rid[8:10],
        "rno": int(rid[10:]),
        "close_time": dt.time(10, 30),
        "boat": boat,
        "decided_at": now_at(D, 10, 24),
        "odds_at": now_at(D, 10, 23),
        "odds_state": "priced",
        "odds_t5": 2.0 + boat,
        "p_model": p_final,
        "q_market": 0.15,
        "p_final": p_final,
        "ev": ev_of(p_final, 2.0 + boat),
        "decision": "bet",
        "skip_reason": None,
        "role": None,
        "model_sha256": "0" * 64,
        "temperature": 1.0,
        "alpha": 1.0,
        "beta": 1.0,
        "features_version": FEATURES_VERSION,
        "odds_page": f"{rid[8:10]}_{rid[10:]}_102300.html",
    }
    row.update(kw)
    return row


def test_settle_takes_p_final_from_probs(tmp_path, capsys, no_download):
    cfg = make_cfg(tmp_path)
    settle_world(cfg)
    place_final_odds(cfg, D, ALL_FINAL)
    rid = betslog.race_id_of(D, "04", 1)
    ps = {1: 0.25, 2: 0.30, 3: 0.15, 4: 0.12, 5: 0.10, 6: 0.08}  # 2 号艇は bets_log の p_final
    rows = [_probs_row(rid, b, p, role="bet" if b == 2 else None) for b, p in ps.items()]
    shadow.write_probs(cfg.data_dir, D, rid, rows)
    code, out = settle(cfg, capsys)
    assert code == 0, out
    got = {
        r["boat"]: r
        for r in shadow.read_day(cfg.data_dir, shadow.TABLE_FINAL, D)
        if r["race_id"] == rid
    }
    assert {b: (r["p_final"], r["p_source"]) for b, r in got.items()} == {
        b: (p, "probs") for b, p in ps.items()
    }


def test_settle_without_final_odds_writes_no_join(tmp_path, capsys, no_download):
    cfg = make_cfg(tmp_path)
    settle_world(cfg)
    code, out = settle(cfg, capsys)  # 朝の 1 回目：確定オッズはまだ無い
    assert code == 0, out
    assert not shadow.day_path(cfg.data_dir, shadow.TABLE_FINAL, D).exists()
    assert mark_lines(out) == []


def test_settle_join_failure_does_not_change_settlement(tmp_path, capsys, monkeypatch, no_download):
    ok = make_cfg(tmp_path / "ok")
    settle_world(ok)
    place_final_odds(ok, D, ALL_FINAL)
    code_ok, out_ok = settle(ok, capsys)

    def boom(*a, **k):
        raise OSError("書けない")

    monkeypatch.setattr(shadow, "write_final", boom)
    ng = make_cfg(tmp_path / "ng")
    settle_world(ng)
    place_final_odds(ng, D, ALL_FINAL)
    code, out = settle(ng, capsys)
    assert code == code_ok
    assert _log_and_t5(ng) == _log_and_t5(ok)
    assert without_mark(out) == out_ok.splitlines()
    assert len(mark_lines(out)) == 1


# ---------------------------------------------------------------- C5 書き方の規則・検査・まとめ

T10_AT = now_at(D, 11, 34) + dt.timedelta(seconds=3)
T5_AT = now_at(D, 11, 37) + dt.timedelta(seconds=6)
T2_AT = now_at(D, 11, 42) + dt.timedelta(seconds=3)
CLOSE_AT = dt.datetime.combine(D, CLOSE, tzinfo=JST)


def ok_rows(label: str, fetched_at: dt.datetime, **kw) -> list[dict]:
    return snapshot_rows(
        date=D, jcd="04", rno=3, close=CLOSE, label=label, fetched_at=fetched_at, **kw
    )


def missing(label: str, reason: str, source: str = "snapshot") -> list[dict]:
    return shadow.missing_rows(
        race_id=RID,
        date=D,
        jcd="04",
        rno=3,
        close_time=CLOSE,
        label=label,
        reason=reason,
        source=source,
        recorded_at=now_at(D, 11, 50),
    )


def snaps(cfg, label: str) -> list[dict]:
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)
    return sorted((r for r in rows if r["label"] == label), key=lambda r: r["boat"])


def test_missing_rows_shape():
    rows = missing("T-2", shadow.REASON_BUSY)
    assert [r["boat"] for r in rows] == [1, 2, 3, 4, 5, 6]
    for r in rows:
        assert (r["race_id"], r["label"], r["status"], r["reason"]) == (
            RID,
            "T-2",
            shadow.STATUS_MISSING,
            shadow.REASON_BUSY,
        )
        assert r["target_at"] == CLOSE_AT - dt.timedelta(minutes=2)
        assert r["fetched_at"] is None and r["odds"] is None
        assert r["source"] == "snapshot"


def test_record_snapshot_rules(tmp_path):
    cfg = make_cfg(tmp_path)
    # 欠測 → 書く。欠測は欠測を置き換えない
    assert shadow.record_snapshot(cfg.data_dir, D, missing("T-10", shadow.REASON_BUSY)) is True
    assert (
        shadow.record_snapshot(
            cfg.data_dir, D, missing("T-10", shadow.REASON_NO_SLOT, shadow.SOURCE_AUTORUN)
        )
        is False
    )
    assert {r["reason"] for r in snaps(cfg, "T-10")} == {shadow.REASON_BUSY}
    # 欠測を ok で置き換える
    assert shadow.record_snapshot(cfg.data_dir, D, ok_rows("T-10", T10_AT)) is True
    got = snaps(cfg, "T-10")
    assert len(got) == 6 and {r["status"] for r in got} == {shadow.STATUS_OK}
    # ok は上書きしない（ok でも欠測でも）
    assert shadow.record_snapshot(cfg.data_dir, D, ok_rows("T-10", T10_AT, odds={1: 9.9})) is False
    assert (
        shadow.record_snapshot(
            cfg.data_dir, D, missing("T-10", shadow.REASON_TIMEOUT, shadow.SOURCE_AUTORUN)
        )
        is False
    )
    assert snaps(cfg, "T-10") == got
    # 別のラベルは別のキー
    assert shadow.record_snapshot(cfg.data_dir, D, ok_rows("T-2", T2_AT)) is True
    assert len(shadow.read_day(cfg.data_dir, shadow.TABLE_SNAPSHOTS, D)) == 12


def test_write_probs_replaces_only_that_race(tmp_path):
    cfg = make_cfg(tmp_path)
    a, b = RID, betslog.race_id_of(D, "20", 1)
    shadow.write_probs(cfg.data_dir, D, a, [_probs_row(a, k, 0.1) for k in range(1, 7)])
    shadow.write_probs(cfg.data_dir, D, b, [_probs_row(b, k, 0.2) for k in range(1, 7)])
    shadow.write_probs(cfg.data_dir, D, a, [_probs_row(a, k, 0.3) for k in range(1, 7)])
    rows = shadow.read_day(cfg.data_dir, shadow.TABLE_PROBS, D)
    assert sorted((r["race_id"], r["boat"], r["p_final"]) for r in rows) == sorted(
        [(a, k, 0.3) for k in range(1, 7)] + [(b, k, 0.2) for k in range(1, 7)]
    )


def t5_rows(at: dt.datetime) -> list[dict]:
    return [
        {"race_id": RID, "boat": k, "snapshot": "T-5", "odds": 2.0 + k, "fetched_at": at}
        for k in range(1, 7)
    ]


def test_check_order_accepts_monotonic():
    rows = ok_rows("T-10", T10_AT) + ok_rows("T-2", T2_AT)
    assert shadow.check_order(rows, t5_rows(T5_AT), {RID: CLOSE_AT}) == []
    # 欠測の行は時刻を持たないので検査の外
    rows2 = missing("T-10", shadow.REASON_BUSY) + ok_rows("T-2", T2_AT)
    assert shadow.check_order(rows2, t5_rows(T5_AT), {RID: CLOSE_AT}) == []


@pytest.mark.parametrize(
    ("t10", "t5", "t2"),
    [
        pytest.param(T5_AT + dt.timedelta(seconds=1), T5_AT, T2_AT, id="T-10-after-T-5"),
        pytest.param(T10_AT, T5_AT, T5_AT - dt.timedelta(seconds=1), id="T-2-before-T-5"),
        pytest.param(T10_AT, T5_AT, CLOSE_AT, id="T-2-at-close"),
        pytest.param(T10_AT, CLOSE_AT + dt.timedelta(seconds=5), None, id="T-5-after-close"),
        pytest.param(CLOSE_AT + dt.timedelta(minutes=1), None, None, id="T-10-after-close"),
    ],
)
def test_check_order_detects_violation(t10, t5, t2):
    rows = ok_rows("T-10", t10) + ([] if t2 is None else ok_rows("T-2", t2))
    found = shadow.check_order(rows, [] if t5 is None else t5_rows(t5), {RID: CLOSE_AT})
    assert found and all(isinstance(v, str) and RID in v for v in found)


def test_day_report_counts(tmp_path):
    cfg = make_cfg(tmp_path)
    r2 = betslog.race_id_of(D, "20", 3)
    write_log(
        cfg,
        [
            log_row(D, "04", 3, close_time=CLOSE),
            log_row(D, "20", 3, decision="skip", close_time=dt.time(11, 48)),
        ],
    )
    betslog.write_day(cfg.data_dir, betslog.TABLE_ODDS_T5, D, t5_rows(T5_AT))
    shadow.write_probs(cfg.data_dir, D, RID, [_probs_row(RID, k, 0.1) for k in range(1, 7)])
    shadow.record_snapshot(cfg.data_dir, D, ok_rows("T-10", T10_AT))
    shadow.record_snapshot(cfg.data_dir, D, missing("T-2", shadow.REASON_BUSY))
    shadow.record_snapshot(
        cfg.data_dir,
        D,
        shadow.missing_rows(
            race_id=r2,
            date=D,
            jcd="20",
            rno=3,
            close_time=dt.time(11, 48),
            label="T-10",
            reason=shadow.REASON_NO_SLOT,
            source=shadow.SOURCE_AUTORUN,
            recorded_at=now_at(D, 11, 40),
        ),
    )
    rep = shadow.day_report(cfg.data_dir, D)
    assert (rep.bets_races, rep.probs_races) == (2, 1)
    assert rep.snap_ok.get("T-10", 0) == 1 and rep.snap_ok.get("T-2", 0) == 0
    assert rep.snap_missing.get("T-2") == {shadow.REASON_BUSY: 1}
    assert rep.snap_missing.get("T-10") == {shadow.REASON_NO_SLOT: 1}
    assert rep.order_violations == 0
    text = rep.text()
    assert isinstance(text, str) and text and "\n" not in text

    # 順序の違反（T-10 が T-5 より後）を数える
    cfg2 = make_cfg(tmp_path / "b")
    write_log(cfg2, [log_row(D, "04", 3, close_time=CLOSE)])
    betslog.write_day(cfg2.data_dir, betslog.TABLE_ODDS_T5, D, t5_rows(T5_AT))
    shadow.record_snapshot(cfg2.data_dir, D, ok_rows("T-10", T5_AT + dt.timedelta(seconds=30)))
    assert shadow.day_report(cfg2.data_dir, D).order_violations >= 1


def test_reason_constants():
    assert {
        shadow.REASON_AFTER_CLOSE,
        shadow.REASON_AFTER_T5,
        shadow.REASON_BEFORE_T5,
        shadow.REASON_CLOSED,
        shadow.REASON_BUSY,
        shadow.REASON_HTTP_ERROR,
        shadow.REASON_HTTP_STATUS,
        shadow.REASON_BAD_PAGE,
        shadow.REASON_PARSE_ERROR,
        shadow.REASON_SAVE_ERROR,
        shadow.REASON_NO_RACE,
        shadow.REASON_NO_CLOSE_TIME,
        shadow.REASON_NO_SLOT,
        shadow.REASON_TIMEOUT,
        shadow.REASON_CHILD_ERROR,
    } == {
        "after_close",
        "after_t5",
        "before_t5",
        "closed",
        "busy",
        "http_error",
        "http_status",
        "bad_page",
        "parse_error",
        "save_error",
        "no_race",
        "no_close_time",
        "no_slot",
        "timeout",
        "child_error",
    }
    assert (shadow.ODDS_PRICED, shadow.ODDS_ZERO, shadow.ODDS_ABSENT, shadow.ODDS_UNLISTED) == (
        "priced",
        "zero_votes",
        "absent",
        "unlisted",
    )
    assert (shadow.STATUS_OK, shadow.STATUS_MISSING) == ("ok", "missing")
    assert (shadow.SOURCE_SNAPSHOT, shadow.SOURCE_AUTORUN) == ("snapshot", "autorun")
    assert (shadow.ROLE_BET, shadow.ROLE_CANDIDATE) == ("bet", "candidate")
    assert (shadow.FINAL_PRICED, shadow.FINAL_NONE) == ("priced", "none")
