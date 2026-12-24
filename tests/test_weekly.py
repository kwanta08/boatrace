"""週次残高連動上限の並行記録（boatev.weekly）の受入テスト（s25 plan 3 節 A1〜A15）。

本判定の bets_log と processed は合成データ（`today_helpers` の `log_row`・`write_log`・
`place_tables`・`make_cfg`）で作る。ネットワークには出ない。

日付は 2026-01 を使う（2026-01-05・01-12 が月曜）。金額は plan 2 節の規則から手で計算できる
場面にしてある（例：残高 50,000 円 → 週上限 5,000・日次損切り 750、1 点は資金の 2% かつ
1,000 円、ケリー k=0.25、100 円切り捨て。config.example.yaml の値）。
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from pathlib import Path

import pytest
from today_helpers import log_row, make_cfg, now_at, place_tables, write_log

from boatev import betting

M1 = dt.date(2026, 1, 5)  # 月曜
M2 = dt.date(2026, 1, 12)  # 次の月曜


def day(n: int) -> dt.date:
    """M1 から n 日後。"""
    return M1 + dt.timedelta(days=n)


@pytest.fixture
def weekly():
    # モジュールが無い間も他のテストファイルの収集を止めないよう、ここで読み込む
    from boatev import weekly as mod

    return mod


# ---------------------------------------------------------------- 場面の部品


def cand(
    date: dt.date,
    rno: int,
    *,
    p: float = 0.5,
    odds: float = 4.0,
    boat: int = 1,
    main: str = "bet",
    jcd: str = "04",
) -> dict:
    """候補のある本判定の行。main="bet" は買い、それ以外は候補つき見送りの理由。

    p=0.5・odds=4.0 はケリー額が大きく、1 点の上限（資金の 2% か 1,000 円）で決まる。
    p=0.27・odds=4.0 はケリー額（資金 × 0.25 × 0.08 / 3）で決まる（資金 10 万円前後で 600 円）。
    """
    ev = round(p * odds, 6)
    if main == "bet":
        return log_row(
            date, jcd, rno, decision="bet", boat=boat, stake=100, p_final=p, odds_at_bet=odds, ev=ev
        )
    return log_row(
        date,
        jcd,
        rno,
        decision="skip",
        skip_reason=main,
        candidate_boat=boat,
        p_final=p,
        odds_at_bet=odds,
        ev=ev,
    )


def nocand(date: dt.date, rno: int, reason: str = "no_qualifying_candidate") -> dict:
    """候補の無い本判定の見送りの行。"""
    return log_row(date, "04", rno, decision="skip", skip_reason=reason)


def place_outcomes(cfg, date: dt.date, spec: dict[int, tuple[int, int] | None]) -> None:
    """場 04 の rno → (1 着の艇, 単勝払戻（100 円あたり）)。None は中止（成績なし）。"""
    races, results, payouts = [], [], []
    for rno, s in spec.items():
        rid = f"{date:%Y%m%d}04{rno:02d}"
        races.append({"race_id": rid, "date": date, "jcd": "04", "rno": rno, "canceled": s is None})
        if s is None:
            continue
        winner, per100 = s
        others = iter(range(2, 7))
        for b in range(1, 7):
            fin = 1 if b == winner else next(others)
            results.append({"race_id": rid, "boat": b, "finish": fin, "status": None})
        payouts.append(
            {"race_id": rid, "bet_type": "win", "combo": str(winner), "payout_yen": per100}
        )
    place_tables(cfg, date, {"races": races, "entries": [], "results": results, "payouts": payouts})


def write_balance(weekly, cfg, text: str) -> Path:
    path = weekly.input_path(cfg.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def update(weekly, cfg, date: dt.date, hour: int = 23, minute: int = 30) -> int:
    return weekly.run_update(cfg, now=now_at(date, hour, minute))


def by_rno(rows: list[dict]) -> dict[int, dict]:
    return {r["rno"]: r for r in rows}


def output(capsys) -> str:
    c = capsys.readouterr()
    return c.out + c.err


def files_under(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def yen_re(n: int) -> str:
    """n 円の表記（桁区切りの有無を問わない）。"""
    s = f"{n:,}"
    return s.replace(",", ",?")


def line_no_re(n: int) -> str:
    """行番号 n の表記（「3 行目」「行 3」など）。"""
    return rf"(?<!\d){n}\s*行|行\s*{n}(?!\d)"


# ---------------------------------------------------------------- A1 入力ファイルの書き方


def test_input_format_accepted(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    assert weekly.input_path(cfg.data_dir) == Path(cfg.data_dir) / "today" / "weekly" / (
        "balance.csv"
    )
    write_log(cfg, [nocand(M1, 1)])
    write_balance(
        weekly,
        cfg,
        "﻿# ボートレース専用口座の残高（週次方式の並行記録）\n"
        "# 日付,残高（円）[,メモ]\n"
        "日付,残高,メモ\n"
        "date,balance\n"
        "\n"
        "2026/1/2,40000円,初期値\n"
        "２０２６－０１－０３，６００００，訂正前\n"
        "2026/1/3,７００００円,訂正\n"  # 同じ日付は後の行が勝つ
        "2026-01-20,90000,未来の行\n",  # 今日より後の日付は使わない（エラーにしない）
    )
    assert update(weekly, cfg, day(1)) == 0
    (w,) = weekly.read_weeks(cfg.data_dir)
    assert w["week_start"] == M1
    assert w["start_day"] == M1
    assert w["anchor_date"] == dt.date(2026, 1, 3)
    assert w["anchor_balance_yen"] == 70_000
    assert w["start_balance_yen"] == 70_000
    assert w["cap_yen"] == 7_000
    assert w["daily_stop_yen"] == 1_050
    assert w["basis"] == weekly.BASIS_INPUT
    assert w["prev_cap_yen"] is None


# ---------------------------------------------------------------- A2 読めない行


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param("2026-01-09,abc", id="amount-form"),
        pytest.param("2026-13-01,1000", id="date-form"),
        pytest.param("2026-01-09,100000001", id="over-range"),
        pytest.param("2026-01-09,-5", id="negative"),
    ],
)
def test_input_error_blocks_determination_only(tmp_path: Path, weekly, capsys, bad: str) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1), cand(M2, 1)])
    write_balance(weekly, cfg, "# 残高\n2026-01-05,100000\n")
    assert update(weekly, cfg, day(1)) == 0  # 週 M1 を確定、M1 を再生（未精算）
    weeks_before = weekly.read_weeks(cfg.data_dir)
    assert len(weeks_before) == 1
    capsys.readouterr()

    place_outcomes(cfg, M1, {1: (1, 400)})  # M1 の成績が後から入った
    write_balance(weekly, cfg, f"# 残高\n2026-01-05,100000\n{bad}\n")
    assert update(weekly, cfg, M2 + dt.timedelta(days=1)) == 1
    out = output(capsys)
    assert re.search(line_no_re(3), out), out
    # 新しい週（M2）は確定しない
    assert weekly.read_weeks(cfg.data_dir) == weeks_before
    assert weekly.read_day(cfg.data_dir, M2) == []
    # 確定済みの週の日の再生と、保存済みの日の精算は進む
    (r1,) = weekly.read_day(cfg.data_dir, day(1))
    assert r1["decision"] == "bet"
    (r0,) = weekly.read_day(cfg.data_dir, M1)
    assert (r0["result"], r0["payout_yen"]) == ("hit", 4_000)


@pytest.mark.parametrize("amount", ["50,000", "50,000円", "５０，０００円", "50,000,初期値"])
def test_thousands_separator_rejected(tmp_path: Path, weekly, capsys, amount: str) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(weekly, cfg, f"# 残高\n2026-01-05,{amount}\n")
    assert update(weekly, cfg, day(1)) == 1
    out = output(capsys)
    assert "桁区切り" in out
    assert re.search(line_no_re(2), out), out
    assert weekly.read_weeks(cfg.data_dir) == []
    assert weekly.read_day(cfg.data_dir, M1) == []


# ---------------------------------------------------------------- A3 未入力


@pytest.mark.parametrize("content", [None, "# 残高\n\n日付,残高\n"])
def test_not_started_without_input(tmp_path: Path, weekly, capsys, content: str | None) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    path = weekly.input_path(cfg.data_dir)
    if content is not None:
        write_balance(weekly, cfg, content)
    assert update(weekly, cfg, day(1)) == 0
    assert weekly.read_weeks(cfg.data_dir) == []
    assert weekly.read_day(cfg.data_dir, M1) == []
    assert weekly.stop_path(cfg.data_dir) == path.parent / "STOP"
    weekly_dir = path.parent
    made = sorted(
        p.relative_to(weekly_dir).as_posix() for p in weekly_dir.rglob("*") if p.is_file()
    )
    assert made == ([] if content is None else ["balance.csv"])
    capsys.readouterr()

    assert weekly.run_status(cfg, now=now_at(day(1), 23, 30)) == 0
    out = output(capsys)
    assert str(path) in out or path.as_posix() in out, out
    assert "残高" in out


# ---------------------------------------------------------------- A4 最初の週


def test_first_week_from_monday_input(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1)])
    write_balance(weekly, cfg, "2026-01-03,50000\n")  # 月曜より前の日付
    assert update(weekly, cfg, day(2)) == 0
    (w,) = weekly.read_weeks(cfg.data_dir)
    assert (w["week_start"], w["start_day"]) == (M1, M1)
    assert (w["cap_yen"], w["daily_stop_yen"], w["basis"]) == (5_000, 750, weekly.BASIS_INPUT)
    (a,) = weekly.read_day(cfg.data_dir, M1)
    assert (a["decision"], a["stake"], a["bankroll_yen"]) == ("bet", 1_000, 50_000)
    (b,) = weekly.read_day(cfg.data_dir, day(1))
    # 仮想残高 49,000 の 2% = 980 → 100 円切り捨てで 900
    assert (b["decision"], b["stake"], b["bankroll_yen"]) == ("bet", 900, 49_000)


def _midweek(weekly, cfg) -> None:
    write_log(cfg, [cand(day(n), 1) for n in range(4)])  # 月〜木
    write_balance(weekly, cfg, "2026-01-07,50000\n")  # 水曜の日付だけ
    assert update(weekly, cfg, day(4)) == 0


def test_first_week_midweek_start(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    _midweek(weekly, cfg)
    (w,) = weekly.read_weeks(cfg.data_dir)
    assert (w["week_start"], w["start_day"], w["cap_yen"]) == (M1, day(2), 5_000)
    assert weekly.read_day(cfg.data_dir, M1) == []
    assert weekly.read_day(cfg.data_dir, day(1)) == []
    (a,) = weekly.read_day(cfg.data_dir, day(2))
    assert (a["stake"], a["bankroll_yen"]) == (1_000, 50_000)
    (b,) = weekly.read_day(cfg.data_dir, day(3))
    assert (b["stake"], b["bankroll_yen"]) == (900, 49_000)


def test_days_before_record_start_ignored(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    _midweek(weekly, cfg)
    weeks = weekly.read_weeks(cfg.data_dir)
    # 次の日：記録の開始日より前の日付の行をさかのぼって足しても対象にならない
    write_balance(weekly, cfg, "2026-01-04,80000\n2026-01-07,50000\n")
    write_log(cfg, [cand(day(4), 1)])
    assert update(weekly, cfg, day(5)) == 0
    assert weekly.read_weeks(cfg.data_dir) == weeks
    assert weekly.read_day(cfg.data_dir, M1) == []
    assert weekly.read_day(cfg.data_dir, day(1)) == []
    (c,) = weekly.read_day(cfg.data_dir, day(4))
    # 48,100 の 2% = 962 → 900
    assert (c["stake"], c["bankroll_yen"]) == (900, 48_100)


# ---------------------------------------------------------------- A5 入力の無い週


def _no_input_week(tmp_path: Path, weekly, winner: int) -> tuple[dict, dict]:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(M2, 1)])
    place_outcomes(cfg, M1, {1: (winner, 400)})  # 1 号艇の 1,000 円：的中なら払戻 4,000
    write_balance(weekly, cfg, "2026-01-05,50000\n")
    assert update(weekly, cfg, M2 + dt.timedelta(days=1)) == 0
    w1, w2 = weekly.read_weeks(cfg.data_dir)
    assert (w1["cap_yen"], w1["basis"]) == (5_000, weekly.BASIS_INPUT)
    assert w2["week_start"] == M2 and w2["start_day"] == M2
    assert w2["prev_cap_yen"] == 5_000
    (r,) = weekly.read_day(cfg.data_dir, M2)
    return w2, r


def test_no_input_week_holds_cap(tmp_path: Path, weekly) -> None:
    w2, r = _no_input_week(tmp_path, weekly, winner=1)
    assert w2["start_balance_yen"] == 53_000
    assert (w2["cap_yen"], w2["basis"]) == (5_000, weekly.BASIS_HELD)
    assert w2["daily_stop_yen"] == 750
    assert (r["week_cap_yen"], r["bankroll_yen"], r["stake"]) == (5_000, 53_000, 1_000)


def test_no_input_week_lowers_cap(tmp_path: Path, weekly) -> None:
    w2, r = _no_input_week(tmp_path, weekly, winner=2)
    assert w2["start_balance_yen"] == 49_000
    assert (w2["cap_yen"], w2["basis"]) == (4_900, weekly.BASIS_LOWERED)
    assert w2["daily_stop_yen"] == 735
    assert (r["week_cap_yen"], r["bankroll_yen"], r["stake"]) == (4_900, 49_000, 900)


# ---------------------------------------------------------------- A6 新しい入力のある週


def test_new_input_week_resets_cap(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(3), 1), cand(M2, 1)])
    place_outcomes(cfg, M1, {1: (1, 400)})  # M1：+3,000（アンカーより前なので数えない）
    # day(3)（木）の 1,000 円は成績なし＝未精算で −1,000
    write_balance(weekly, cfg, "2026-01-05,50000\n2026-01-08,60000\n")
    assert update(weekly, cfg, M2 + dt.timedelta(days=1)) == 0
    w1, w2 = weekly.read_weeks(cfg.data_dir)
    assert (w1["anchor_date"], w1["cap_yen"]) == (M1, 5_000)
    assert (w2["anchor_date"], w2["anchor_balance_yen"]) == (day(3), 60_000)
    assert w2["start_balance_yen"] == 59_000  # 60,000 ＋ 木曜以降の損益 −1,000
    assert (w2["cap_yen"], w2["basis"], w2["prev_cap_yen"]) == (5_900, weekly.BASIS_INPUT, 5_000)
    (r,) = weekly.read_day(cfg.data_dir, M2)
    assert (r["week_cap_yen"], r["bankroll_yen"]) == (5_900, 59_000)


# ---------------------------------------------------------------- A7 賭け金


def test_stake_caps(tmp_path: Path, weekly) -> None:
    # 残高 100,000（週上限 10,000・日次損切り 1,500）
    cfg = make_cfg(tmp_path / "a")
    write_log(
        cfg,
        [
            cand(M1, 1, p=0.27, odds=4.0, boat=2),  # ケリー 666.6 → 600
            cand(M1, 2, p=0.202, odds=5.0, boat=3),  # ケリー 62.1 → 100 円未満
            cand(M1, 3, p=0.5, odds=4.0, boat=4),  # ケリー 8,283・2% 1,988 → 1,000 円の上限
        ],
    )
    write_balance(weekly, cfg, "2026-01-05,100000\n")
    assert update(weekly, cfg, day(1)) == 0
    rows = by_rno(weekly.read_day(cfg.data_dir, M1))
    assert [rows[n]["bankroll_yen"] for n in (1, 2, 3)] == [100_000, 99_400, 99_400]
    assert (rows[1]["decision"], rows[1]["boat"], rows[1]["stake"]) == ("bet", 2, 600)
    assert (rows[2]["decision"], rows[2]["skip_reason"]) == ("skip", betting.SKIP_BELOW_MIN_UNIT)
    assert (rows[2]["boat"], rows[2]["stake"]) == (None, 0)
    assert (rows[3]["decision"], rows[3]["boat"], rows[3]["stake"]) == ("bet", 4, 1_000)
    rules = betting.BettingRules.from_config(cfg)
    for r in rows.values():  # 本判定と同じ関数・同じ規則
        assert (
            r["stake"]
            == betting.compute_stake_yen(r["p_final"], r["odds_at_bet"], r["bankroll_yen"], rules)[
                0
            ]
        )

    # 残高 35,000：資金の 2%（700）が 1,000 円より先に効く
    cfg = make_cfg(tmp_path / "b")
    write_log(cfg, [cand(M1, 1)])
    write_balance(weekly, cfg, "2026-01-05,35000\n")
    assert update(weekly, cfg, day(1)) == 0
    (r,) = weekly.read_day(cfg.data_dir, M1)
    assert (r["decision"], r["stake"]) == ("bet", 700)


# ---------------------------------------------------------------- A8 日次損切り


def test_daily_stop_at_15_percent_of_cap(tmp_path: Path, weekly) -> None:
    assert weekly.WEEKLY_DAILY_STOP_FRACTION == Decimal("0.15")
    assert weekly.WEEKLY_CAP_FRACTION == Decimal("0.10")
    cfg = make_cfg(tmp_path)
    # 1 件 600 円（ケリー）。閾値 1,500：600・1,200 の後の 3 件目は買い、1,800 の後の 4 件目で止まる
    rows = [cand(M1, n, p=0.27, odds=4.0) for n in (1, 2, 3, 4, 5)]
    write_log(cfg, [*rows, cand(day(1), 1, p=0.27, odds=4.0)])
    write_balance(weekly, cfg, "2026-01-05,100000\n")
    assert update(weekly, cfg, day(2)) == 0
    (w,) = weekly.read_weeks(cfg.data_dir)
    assert (w["cap_yen"], w["daily_stop_yen"]) == (10_000, 1_500)
    got = by_rno(weekly.read_day(cfg.data_dir, M1))
    assert [got[n]["stake"] for n in (1, 2, 3, 4, 5)] == [600, 600, 600, 0, 0]
    assert [got[n]["daily_loss_yen"] for n in (1, 2, 3, 4)] == [0, 600, 1_200, 1_800]
    assert got[4]["skip_reason"] == got[5]["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS
    (nxt,) = weekly.read_day(cfg.data_dir, day(1))  # 翌日は戻る
    assert (nxt["decision"], nxt["stake"], nxt["daily_loss_yen"]) == ("bet", 600, 0)
    assert nxt["week_spent_yen"] == 1_800


# ---------------------------------------------------------------- A9 週上限


def test_weekly_budget_exhausted_and_reset(tmp_path: Path, weekly) -> None:
    assert weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED == "weekly_budget_exhausted"
    cfg = make_cfg(tmp_path)
    # 残高 35,000（週上限 3,500・日次損切り 525）。毎日 1 件、成績なし＝未精算（損失）
    write_log(cfg, [cand(day(n), 1) for n in range(8)])  # 月〜日と次の月曜
    write_balance(weekly, cfg, "2026-01-05,35000\n")
    assert update(weekly, cfg, M2 + dt.timedelta(days=1)) == 0
    week1 = [weekly.read_day(cfg.data_dir, day(n))[0] for n in range(7)]
    # 2% の上限：700、686→600、674→600、662→600、650→600、週の残り 400 で抑える、使い切り
    assert [r["stake"] for r in week1] == [700, 600, 600, 600, 600, 400, 0]
    assert [r["week_spent_yen"] for r in week1] == [0, 700, 1_300, 1_900, 2_500, 3_100, 3_500]
    assert sum(r["stake"] for r in week1) == 3_500
    assert week1[6]["skip_reason"] == weekly.SKIP_WEEKLY_BUDGET_EXHAUSTED
    # 月曜に戻る（入力なし：31,500 の 10% → 3,100 に下げる）
    (mon,) = weekly.read_day(cfg.data_dir, M2)
    assert (mon["week_start"], mon["week_cap_yen"], mon["week_spent_yen"]) == (M2, 3_100, 0)
    assert (mon["decision"], mon["stake"], mon["bankroll_yen"]) == ("bet", 600, 31_500)


# ---------------------------------------------------------------- A10 候補


def test_candidates_from_main_rows(tmp_path: Path, weekly) -> None:
    assert weekly.SKIP_NO_CANDIDATE == "no_candidate"
    cfg = make_cfg(tmp_path)
    k = {"p": 0.27, "odds": 4.0}  # 1 件 600 円
    write_log(
        cfg,
        [
            cand(M1, 1, boat=3, **k),  # 本判定の買い
            cand(M1, 2, boat=5, main=betting.SKIP_MONTHLY_BUDGET_EXHAUSTED, **k),
            nocand(M1, 3, betting.SKIP_NO_QUALIFYING_CANDIDATE),
            nocand(M1, 4, betting.SKIP_NO_VALID_RUNNERS),
            nocand(M1, 5, betting.SKIP_DAILY_STOP_LOSS),  # 止まっていて候補も無い
            cand(day(1), 1, boat=6, main=betting.SKIP_DAILY_STOP_LOSS, **k),
            cand(day(1), 2, boat=2, main=betting.SKIP_BELOW_MIN_UNIT, **k),
        ],
    )
    write_balance(weekly, cfg, "2026-01-05,100000\n")
    assert update(weekly, cfg, day(2)) == 0
    mon = by_rno(weekly.read_day(cfg.data_dir, M1))
    assert len(mon) == 5  # 本判定の 1 行につき 1 行
    assert (mon[1]["decision"], mon[1]["boat"], mon[1]["stake"]) == ("bet", 3, 600)
    assert (mon[2]["decision"], mon[2]["boat"], mon[2]["stake"]) == ("bet", 5, 600)
    assert mon[2]["main_skip_reason"] == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED
    assert mon[2]["candidate_boat"] == 5
    for n in (3, 4, 5):
        assert (mon[n]["decision"], mon[n]["skip_reason"]) == ("skip", weekly.SKIP_NO_CANDIDATE)
        assert (mon[n]["boat"], mon[n]["stake"]) == (None, 0)
    assert mon[1]["main_decision"] == "bet" and mon[3]["main_decision"] == "skip"
    tue = by_rno(weekly.read_day(cfg.data_dir, day(1)))
    assert (tue[1]["decision"], tue[1]["boat"], tue[1]["stake"]) == ("bet", 6, 600)
    assert (tue[2]["decision"], tue[2]["boat"], tue[2]["stake"]) == ("bet", 2, 600)


# ---------------------------------------------------------------- A11 精算


def test_settlement_and_next_week_balance(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    k = {"p": 0.27, "odds": 4.0}  # 1 件 600 円
    write_log(
        cfg,
        [
            cand(M1, 1, boat=1, **k),
            cand(M1, 2, boat=2, **k),
            cand(M1, 3, boat=3, **k),
            cand(day(1), 1, boat=1, **k),
        ],
    )
    # M1：1R は 1 号艇が 1 着（350 円）＝的中、2R は 1 号艇が 1 着＝外れ、3R は中止＝返還
    place_outcomes(cfg, M1, {1: (1, 350), 2: (1, 200), 3: None})
    write_balance(weekly, cfg, "2026-01-05,100000\n")
    assert update(weekly, cfg, day(2)) == 0
    mon = by_rno(weekly.read_day(cfg.data_dir, M1))
    assert [(mon[n]["result"], mon[n]["payout_yen"]) for n in (1, 2, 3)] == [
        ("hit", 2_100),
        ("lose", 0),
        ("refund", 600),
    ]
    (tue,) = weekly.read_day(cfg.data_dir, day(1))
    assert tue["bankroll_yen"] == 100_900  # 100,000 − 1,800 ＋ 2,100 ＋ 600
    assert (tue["result"], tue["payout_yen"]) == (None, None)  # 成績なし＝未精算のまま
    assert tue["unsettled_reason"] is not None

    # 次の --update：未精算の行を精算し直し、精算済みの行は書き換えない
    place_outcomes(cfg, day(1), {1: (1, 200)})
    write_log(cfg, [cand(M2, 1, **k)])
    assert update(weekly, cfg, M2 + dt.timedelta(days=1)) == 0
    assert by_rno(weekly.read_day(cfg.data_dir, M1)) == mon
    (tue,) = weekly.read_day(cfg.data_dir, day(1))
    assert (tue["result"], tue["payout_yen"], tue["unsettled_reason"]) == ("hit", 1_200, None)
    _, w2 = weekly.read_weeks(cfg.data_dir)
    # 100,000 ＋ 月曜 +900 ＋ 火曜 +600
    assert w2["start_balance_yen"] == 101_500
    assert (w2["cap_yen"], w2["basis"]) == (10_000, weekly.BASIS_HELD)


# ---------------------------------------------------------------- A12 固定と冪等


def test_weeks_frozen_and_update_idempotent(tmp_path: Path, weekly) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1)])
    write_balance(weekly, cfg, "2026-01-05,50000\n")
    assert update(weekly, cfg, day(2)) == 0
    weeks = weekly.read_weeks(cfg.data_dir)
    days = [weekly.read_day(cfg.data_dir, d) for d in (M1, day(1))]
    assert update(weekly, cfg, day(2)) == 0  # 2 回続けても同じ
    assert weekly.read_weeks(cfg.data_dir) == weeks
    assert [weekly.read_day(cfg.data_dir, d) for d in (M1, day(1))] == days

    # 確定した週は、後で入力を直しても変わらない
    write_balance(weekly, cfg, "2026-01-05,90000\n")
    write_log(cfg, [cand(day(2), 1)])
    assert update(weekly, cfg, day(3)) == 0
    assert weekly.read_weeks(cfg.data_dir) == weeks
    (r,) = weekly.read_day(cfg.data_dir, day(2))
    # 50,000 − 1,000 − 900 = 48,100 の 2% = 962 → 900
    assert (r["week_cap_yen"], r["bankroll_yen"], r["stake"]) == (5_000, 48_100, 900)


# ---------------------------------------------------------------- A13・A14 何を書くか


def _weekly_own(rel: str) -> bool:
    return rel.startswith("today/weekly/") or rel == "today/.locks/weekly.lock"


def test_main_records_unchanged(tmp_path: Path, weekly, capsys) -> None:
    cfg = make_cfg(tmp_path)
    data = Path(cfg.data_dir)
    write_log(
        cfg,
        [cand(M1, 1), cand(M1, 2, main=betting.SKIP_DAILY_STOP_LOSS), nocand(M1, 3)]
        + [cand(day(1), 1), cand(day(2), 1)],
    )
    place_outcomes(cfg, M1, {1: (1, 400), 2: (2, 300), 3: (3, 500)})
    other = data / "today" / "autorun" / "20260107.log"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("autorun のログ\n", encoding="utf-8")
    write_balance(weekly, cfg, "2026-01-05,50000\n")
    before = {k: v for k, v in files_under(data).items() if not _weekly_own(k)}

    assert update(weekly, cfg, day(2)) == 0
    assert weekly.read_day(cfg.data_dir, M1)  # 記録は作っている
    assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 0
    capsys.readouterr()
    after = {k: v for k, v in files_under(data).items() if not _weekly_own(k)}
    assert after.keys() == before.keys()
    assert after == before


def test_status_writes_nothing(tmp_path: Path, weekly, capsys) -> None:
    cfg = make_cfg(tmp_path)
    data = Path(cfg.data_dir)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1)])
    place_outcomes(cfg, M1, {1: (1, 400)})
    write_balance(weekly, cfg, "2026-01-05,50000\n")
    assert update(weekly, cfg, day(1)) == 0
    write_log(cfg, [cand(day(2), 1)])  # まだ保存していない日（と当日）
    before = files_under(data)
    assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 0
    assert files_under(data) == before
    out = output(capsys)
    assert "週次" in out and "仮想" in out


def test_status_replays_unsaved_days(tmp_path: Path, weekly, capsys) -> None:
    cfg = make_cfg(tmp_path)
    data = Path(cfg.data_dir)
    # 一度も --update していない。M1 の 1,000 円と火曜の 900 円はどちらも未精算（損失）
    write_log(cfg, [cand(M1, 1), cand(day(1), 1)])
    write_balance(weekly, cfg, "2026-01-05,50000\n")
    before = files_under(data)
    assert weekly.run_status(cfg, now=now_at(M2, 23, 30)) == 0
    assert files_under(data) == before
    out = output(capsys)
    assert "週次" in out and "仮想" in out
    assert "見込み" in out  # 今週（M2）の上限はまだ確定していない
    i = out.find("週初めの仮想残高")
    assert i >= 0, out
    near = out[i : i + 200]
    assert re.search(r"2026[-/]0?1[-/]12", near), near  # 月曜の日付で書く値
    assert re.search(yen_re(48_100), near), near  # 50,000 − 1,000 − 900
    assert "損失として数えている" in out  # 未精算がある
    assert not re.search(r"買い：\s*\d\s*号艇", out)  # 本判定の買い目と同じ書き方をしない


# ---------------------------------------------------------------- A15 締切前は出さない


def test_status_hides_races_before_close(tmp_path: Path, weekly, capsys) -> None:
    cfg = make_cfg(tmp_path)
    k = {"p": 0.27, "odds": 4.0}  # 1 件 600 円
    t = day(1)
    # log_row の締切予定：1R 10:30・2R 11:00・3R 11:30
    write_log(cfg, [cand(t, 1, boat=4, **k), cand(t, 2, boat=5, **k), cand(t, 3, boat=6, **k)])
    write_balance(weekly, cfg, "2026-01-05,100000\n")

    # 11:10：1R は締切 + 15 分（10:45）を過ぎた。2R（11:15）・3R（11:45）はまだ
    assert weekly.run_status(cfg, now=now_at(t, 11, 10)) == 0
    out = output(capsys)
    assert re.search(r"4\s*号艇", out), out
    assert not re.search(r"[56]\s*号艇", out), out
    assert re.search(r"締切前\s*2\s*件", out), out
    assert not re.search(r"買い：\s*\d\s*号艇", out)

    # 最終レースの後なら全部出す
    assert weekly.run_status(cfg, now=now_at(t, 23, 30)) == 0
    out = output(capsys)
    for b in (4, 5, 6):
        assert re.search(rf"{b}\s*号艇", out), out
