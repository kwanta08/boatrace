"""boatev.weekly の I/O（W1b）の単体テスト：weeks.json・bets/ の読み書き、ロック、壊れた記録、
精算の再試行、本判定の bets_log が読めない日で止まること、--status の表示の細部、CLI の配線。

本判定の bets_log と processed は合成データ（`today_helpers`）。ネットワークには出ない。
2026-01-05・01-12 が月曜。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from today_helpers import log_row, make_cfg, now_at, place_tables, write_log

from boatev import betslog, weekly

M1 = dt.date(2026, 1, 5)
M2 = dt.date(2026, 1, 12)
ROOT = Path(__file__).resolve().parent.parent


def day(n: int) -> dt.date:
    return M1 + dt.timedelta(days=n)


def cand(d: dt.date, rno: int, *, boat: int = 1, **fields) -> dict:
    """候補のある本判定の買いの行（p=0.27・odds=4.0：資金 10 万円前後で 600 円）。"""
    return log_row(
        d, "04", rno, decision="bet", boat=boat, p_final=0.27, odds_at_bet=4.0, ev=1.08, **fields
    )


def place_outcomes(cfg, d: dt.date, spec: dict[int, tuple[int, int]]) -> None:
    races, results, payouts = [], [], []
    for rno, (winner, per100) in spec.items():
        rid = f"{d:%Y%m%d}04{rno:02d}"
        races.append({"race_id": rid, "date": d, "jcd": "04", "rno": rno, "canceled": False})
        others = iter(range(2, 7))
        for b in range(1, 7):
            fin = 1 if b == winner else next(others)
            results.append({"race_id": rid, "boat": b, "finish": fin, "status": None})
        payouts.append(
            {"race_id": rid, "bet_type": "win", "combo": str(winner), "payout_yen": per100}
        )
    place_tables(cfg, d, {"races": races, "entries": [], "results": results, "payouts": payouts})


def write_balance(cfg, text: str) -> Path:
    path = weekly.input_path(cfg.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def update(cfg, d: dt.date, hour: int = 23, minute: int = 30) -> int:
    return weekly.run_update(cfg, now=now_at(d, hour, minute))


def files_under(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def output(capsys) -> str:
    c = capsys.readouterr()
    return c.out + c.err


# ---------------------------------------------------------------- パス


def test_paths(tmp_path: Path) -> None:
    data = tmp_path / "data"
    w = data / "today" / "weekly"
    assert weekly.input_path(data) == w / "balance.csv"
    assert weekly.stop_path(data) == w / "STOP"
    assert weekly.weeks_path(data) == w / "weeks.json"
    assert weekly.bets_path(data, M1) == w / "bets" / "20260105.parquet"
    assert weekly.lock_path(data) == data / "today" / ".locks" / "weekly.lock"


# ---------------------------------------------------------------- weeks.json と bets/ の形式


def test_weeks_json_format_and_round_trip(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(M2, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, M2 + dt.timedelta(days=1)) == 0
    raw = json.loads(weekly.weeks_path(cfg.data_dir).read_text(encoding="utf-8"))
    assert raw["format"] == "boatev.weekly_weeks/1"
    assert [w["week_start"] for w in raw["weeks"]] == ["2026-01-05", "2026-01-12"]
    first = raw["weeks"][0]
    assert list(first) == list(weekly.WEEK_KEYS)
    assert first["determined_at"] == "2026-01-13T23:30:00+09:00"
    assert first["prev_cap_yen"] is None and first["week_cap_fraction"] == "0.10"

    weeks = weekly.read_weeks(cfg.data_dir)
    for w in weeks:
        for k in ("week_start", "start_day", "determined_on", "anchor_date"):
            assert type(w[k]) is dt.date
        assert isinstance(w["determined_at"], dt.datetime) and w["determined_at"].tzinfo
        for k in ("anchor_balance_yen", "start_balance_yen", "cap_yen", "daily_stop_yen"):
            assert type(w[k]) is int
    assert weekly.parse_weeks_text(weekly.weeks_to_text(weeks)) == weeks


def test_bets_file_schema(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), log_row(M1, "04", 2, decision="skip", skip_reason="x")])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, day(1)) == 0
    t = pq.read_table(weekly.bets_path(cfg.data_dir, M1))
    assert t.schema.equals(weekly.ROW_SCHEMA)
    rows = weekly.read_day(cfg.data_dir, M1)
    assert [list(r) for r in rows] == [list(weekly.ROW_COLUMNS)] * 2
    bet = rows[0]
    assert type(bet["week_start"]) is dt.date and type(bet["stake"]) is int
    assert bet["processed_at"] == now_at(day(1), 23, 30)
    assert bet["result"] is None and bet["unsettled_reason"] == betslog.UNSETTLED_NO_RESULTS
    assert "placed_payout_yen" not in bet
    assert weekly.read_day(cfg.data_dir, day(3)) == []


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"format": "other/1", "weeks": []}',
        '{"format": "boatev.weekly_weeks/1"}',
        '{"format": "boatev.weekly_weeks/1", "weeks": [{"week_start": "2026-01-05"}]}',
    ],
)
def test_parse_weeks_text_rejects(text: str) -> None:
    with pytest.raises(weekly.WeeklyDataError):
        weekly.parse_weeks_text(text)


def test_parse_weeks_text_rejects_bad_values(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, day(1)) == 0
    good = json.loads(weekly.weeks_path(cfg.data_dir).read_text(encoding="utf-8"))
    for key, value in [
        ("week_start", "2026-01-06"),  # 月曜でない
        ("cap_yen", -1),
        ("cap_yen", True),
        ("basis", "other"),
        ("determined_at", "2026-01-06T23:30:00"),  # タイムゾーンなし
        ("start_day", "2026-01-12"),  # 週の外
        ("unit_yen", 0),  # 規則として不正
    ]:
        bad = json.loads(json.dumps(good))
        bad["weeks"][0][key] = value
        with pytest.raises(weekly.WeeklyDataError):
            weekly.parse_weeks_text(json.dumps(bad))
    two = json.loads(json.dumps(good))
    two["weeks"].append(two["weeks"][0])  # 同じ週が 2 回
    with pytest.raises(weekly.WeeklyDataError, match="古い順"):
        weekly.parse_weeks_text(json.dumps(two))


# ---------------------------------------------------------------- 壊れた記録・ロック


def _started(tmp_path: Path):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, day(1)) == 0
    return cfg


def test_broken_weeks_json_stops_update_and_status(tmp_path: Path, capsys) -> None:
    cfg = _started(tmp_path)
    path = weekly.weeks_path(cfg.data_dir)
    path.write_text("{broken", encoding="utf-8")
    data = Path(cfg.data_dir)
    before = files_under(data / "today" / "weekly")
    capsys.readouterr()
    assert update(cfg, day(2)) == 1
    out = output(capsys)
    assert "weeks.json" in out and "退避" in out
    assert files_under(data / "today" / "weekly") == before  # 何も書かない
    assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 1
    assert "読めない" in output(capsys)


def test_broken_bets_file_stops_update(tmp_path: Path, capsys) -> None:
    cfg = _started(tmp_path)
    path = weekly.bets_path(cfg.data_dir, M1)
    path.write_bytes(b"not parquet")
    capsys.readouterr()
    assert update(cfg, day(2)) == 1
    assert "読めない" in output(capsys)
    assert path.read_bytes() == b"not parquet"
    assert not weekly.bets_path(cfg.data_dir, day(1)).exists()
    with pytest.raises(weekly.WeeklyDataError):
        weekly.read_day(cfg.data_dir, M1)


def test_bets_file_with_wrong_columns_rejected(tmp_path: Path) -> None:
    cfg = _started(tmp_path)
    path = weekly.bets_path(cfg.data_dir, M1)
    t = pq.read_table(path)
    pq.write_table(t.drop_columns(["week_cap_yen"]), path)
    with pytest.raises(weekly.WeeklyDataError, match="列が違う"):
        weekly.read_day(cfg.data_dir, M1)


def test_update_lock_busy(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    with weekly.update_lock(cfg.data_dir):
        assert update(cfg, day(1)) == 1
        assert "ロック" in output(capsys)
    assert weekly.read_weeks(cfg.data_dir) == []
    assert update(cfg, day(1)) == 0  # 放した後は動く
    assert len(weekly.read_weeks(cfg.data_dir)) == 1


def test_status_works_while_update_lock_held(tmp_path: Path) -> None:
    cfg = _started(tmp_path)
    with weekly.update_lock(cfg.data_dir):  # --status はロックを取らない
        assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 0


def test_status_creates_no_lock(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert weekly.run_status(cfg, now=now_at(M1, 23, 30)) == 0
    assert not weekly.lock_path(cfg.data_dir).exists()
    assert not weekly.weeks_path(cfg.data_dir).exists()


# ---------------------------------------------------------------- 本判定の bets_log が読めない日


def test_unreadable_main_log_day_stops_and_keeps_today_week(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(day(1), 1), cand(day(2), 1), cand(M2, 1)])
    bad = betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, day(1))
    good = bad.read_bytes()
    bad.write_bytes(b"broken")
    write_balance(cfg, "2026-01-05,100000\n")
    capsys.readouterr()
    assert update(cfg, M2 + dt.timedelta(days=1)) == 1
    out = output(capsys)
    assert "2026-01-06" in out and "bets_log" in out
    assert weekly.read_day(cfg.data_dir, M1) != []
    assert weekly.read_day(cfg.data_dir, day(1)) == []
    assert weekly.read_day(cfg.data_dir, day(2)) == []  # 先の日は進めない
    assert [w["week_start"] for w in weekly.read_weeks(cfg.data_dir)] == [M1]  # M2 は確定しない
    assert bad.read_bytes() == b"broken"  # 本判定の記録は変えない

    bad.write_bytes(good)  # 直した後の --update で続きから進む
    assert update(cfg, M2 + dt.timedelta(days=1)) == 0
    assert [w["week_start"] for w in weekly.read_weeks(cfg.data_dir)] == [M1, M2]
    assert len(weekly.read_day(cfg.data_dir, day(2))) == 1
    assert len(weekly.read_day(cfg.data_dir, M2)) == 1


def test_main_log_with_bad_values_is_data_error(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    # 候補つきの見送りで p_final が 1 を超える（賭け金を計算できない）
    row = log_row(
        day(1),
        "04",
        1,
        decision="skip",
        skip_reason="below_min_unit",
        candidate_boat=2,
        p_final=1.5,
        odds_at_bet=4.0,
        ev=6.0,
    )
    write_log(cfg, [row, cand(day(2), 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    capsys.readouterr()
    assert update(cfg, day(3)) == 1
    assert "再生できない" in output(capsys)
    assert weekly.read_day(cfg.data_dir, M1) != []
    assert weekly.read_day(cfg.data_dir, day(1)) == []
    assert weekly.read_day(cfg.data_dir, day(2)) == []


# ---------------------------------------------------------------- 精算の再試行


def test_settlement_read_error_retried_and_blocks_new_week(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1), cand(M2, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, day(1)) == 0
    place_outcomes(cfg, M1, {1: (1, 400)})
    results = Path(cfg.data_dir) / "processed" / "results" / "20260105.parquet"
    good = results.read_bytes()
    results.write_bytes(b"broken")
    capsys.readouterr()
    assert update(cfg, M2 + dt.timedelta(days=1)) == 1
    assert "精算" in output(capsys)
    (r,) = weekly.read_day(cfg.data_dir, M1)
    assert r["result"] is None  # 未精算のまま
    assert [w["week_start"] for w in weekly.read_weeks(cfg.data_dir)] == [M1]  # M2 は確定しない
    assert weekly.read_day(cfg.data_dir, M2) == []

    results.write_bytes(good)
    assert update(cfg, M2 + dt.timedelta(days=2)) == 0
    (r,) = weekly.read_day(cfg.data_dir, M1)
    assert (r["result"], r["payout_yen"]) == ("hit", 2_400)
    assert r["settled_at"] == now_at(M2 + dt.timedelta(days=2), 23, 30)
    w2 = weekly.read_weeks(cfg.data_dir)[1]
    assert w2["start_balance_yen"] == 101_800  # 100,000 − 600 + 2,400


def test_settle_day_only_unsettled_bets() -> None:
    settled = {c: None for c in weekly.ROW_COLUMNS} | {
        "race_id": "202601050401",
        "date": M1,
        "decision": "bet",
        "boat": 1,
        "stake": 600,
        "result": "lose",
        "payout_yen": 0,
    }
    open_ = dict(settled, race_id="202601050402", result=None, payout_yen=None)
    skip = dict(settled, race_id="202601050403", decision="skip", boat=None, stake=0, result=None)
    outcomes = {
        "202601050401": betslog.RaceOutcome(False, {1: (1, None)}, {1: 300}),
        "202601050402": betslog.RaceOutcome(False, {1: (1, None)}, {1: 300}),
    }
    at = now_at(M1, 23, 30)
    out = weekly.settle_day([settled, open_, skip], outcomes, {}, at)
    assert out[0] == settled  # 精算済みは書き換えない（的中に変わらない）
    assert out[2] == skip
    assert (out[1]["result"], out[1]["payout_yen"], out[1]["settled_at"]) == ("hit", 1_800, at)
    assert list(out[1]) == list(weekly.ROW_COLUMNS)  # placed_payout_yen は落とす


# ---------------------------------------------------------------- 週の確定の条件


def test_today_week_not_determined_without_main_log(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, M2 + dt.timedelta(days=1)) == 0
    # T の週（M2）に本判定の bets_log が無い：確定しない（plan 2.4）
    assert [w["week_start"] for w in weekly.read_weeks(cfg.data_dir)] == [M1]
    capsys.readouterr()
    # --status は見込みとして計算する
    assert weekly.run_status(cfg, now=now_at(M2 + dt.timedelta(days=1), 23, 30)) == 0
    out = output(capsys)
    assert "見込み" in out and "2026-01-12〜2026-01-18" in out
    # bets_log が入った後の --update で確定する
    write_log(cfg, [cand(M2 + dt.timedelta(days=1), 1)])
    assert update(cfg, M2 + dt.timedelta(days=1)) == 0
    assert [w["week_start"] for w in weekly.read_weeks(cfg.data_dir)] == [M1, M2]


def test_update_does_not_save_today(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert update(cfg, M1) == 0
    assert len(weekly.read_weeks(cfg.data_dir)) == 1
    assert weekly.saved_days(cfg.data_dir) == []  # 当日の行は翌日の --update で保存する


def test_second_update_writes_nothing(tmp_path: Path, capsys) -> None:
    cfg = _started(tmp_path)
    assert update(cfg, day(2)) == 0
    files = files_under(Path(cfg.data_dir) / "today" / "weekly")
    mtimes = {p: p.stat().st_mtime_ns for p in weekly.weekly_dir(cfg.data_dir).rglob("*")}
    capsys.readouterr()
    assert update(cfg, day(2)) == 0
    assert "進めるものは無かった" in output(capsys)
    assert files_under(Path(cfg.data_dir) / "today" / "weekly") == files
    assert {p: p.stat().st_mtime_ns for p in weekly.weekly_dir(cfg.data_dir).rglob("*")} == mtimes


# ---------------------------------------------------------------- --status の表示の細部


def test_status_hides_rows_without_close_time_and_from_totals(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1, boat=4), cand(M1, 2, boat=5, close_time=None)])
    write_balance(cfg, "2026-01-05,100000\n")
    assert weekly.run_status(cfg, now=now_at(M1, 23, 30)) == 0
    out = output(capsys)
    assert re.search(r"4\s*号艇", out) and not re.search(r"5\s*号艇", out)
    assert re.search(r"締切前\s*1\s*件", out)
    assert "週の購入累計 600 円" in out  # 締切前の行は合計にも入れない
    assert "今の仮想残高：99,400 円" in out


def test_status_with_input_error_after_start(tmp_path: Path, capsys) -> None:
    cfg = _started(tmp_path)
    write_balance(cfg, "2026-01-05,100000\n2026-01-06,50,000\n")
    capsys.readouterr()
    assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 1
    out = output(capsys)
    assert "週次（並行記録・仮想）" in out  # 確定済みの週の表示は出す
    assert "桁区切り" in out and re.search(r"2 行目", out)


def test_status_not_started_with_input_error(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    write_balance(cfg, "2026-01-05,abc\n")
    assert weekly.run_status(cfg, now=now_at(M1, 23, 30)) == 1
    assert "1 行目" in output(capsys)


# ------------------------------------------------ 入力の読み取り（W1a の評価の参考 1・2）


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("2026-01-05,٥٠,٠٠٠", id="arabic-indic-digits"),
        pytest.param("2026-01-05,٥٠٠٠٠", id="arabic-indic-amount"),
        pytest.param("٢٠٢٦-01-05,50000", id="arabic-indic-date"),
        pytest.param("2026-01-05,50,٠٠٠", id="arabic-indic-memo"),
        pytest.param("2026-01-05," + "9" * 5000, id="huge-amount"),
        pytest.param("2026-01-05,50,000", id="thousands"),
        pytest.param("2026-01-05,50,000円", id="thousands-yen"),
        pytest.param("2026-01-05,５０，０００円", id="fullwidth"),
    ],
)
def test_parse_rejects_non_ascii_digits_huge_and_separators(line: str) -> None:
    with pytest.raises(weekly.BalanceInputError) as e:
        weekly.parse_balance_text(f"# 残高\n{line}\n")
    assert [n for n, _ in e.value.errors] == [2]


def test_parse_signed_memo_allowed() -> None:
    """plan 2.3：メモが数字で始まる行だけがエラー。符号で始まるメモ（入出金の覚え書き）は通る。"""
    got = weekly.parse_balance_text(
        "2026-01-05,50000,+5000 入金\n2026-01-06,45000,-5000 出金\n2026-01-07,0000060000,-メモ\n"
    )
    assert [(e.balance_yen, e.line_no) for e in got] == [(50_000, 1), (45_000, 2), (60_000, 3)]


def test_parse_huge_amount_is_range_error() -> None:
    with pytest.raises(weekly.BalanceInputError, match="以下"):
        weekly.parse_balance_text("2026-01-05," + "1" * 5000 + "\n")


# ---------------------------------------------------------------- CLI


def test_cli_weekly_ctrl_c_exits_130(tmp_path: Path, monkeypatch) -> None:
    from boatev import cli

    cfg_path = tmp_path / "config.yaml"
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^(\s*data_dir:).*$", lambda m: f"{m.group(1)} {tmp_path.as_posix()}", text)
    cfg_path.write_text(text, encoding="utf-8")

    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(weekly, "run_update", interrupted)
    assert cli.main(["weekly", "--update", "--config", str(cfg_path)]) == 130


def test_cli_does_not_import_weekly_at_module_load() -> None:
    code = "import sys, boatev.cli\nprint('boatev.weekly' in sys.modules)\n"
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
        timeout=120,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    ).stdout
    assert out.strip() == "False"


# ---------------------------------------------------------------- W1b 評価 R1 の参考


def test_status_reports_bad_saved_row_instead_of_traceback(tmp_path: Path, capsys) -> None:
    cfg = _started(tmp_path)
    path = weekly.bets_path(cfg.data_dir, M1)
    t = pq.read_table(path)
    i = t.column_names.index("stake")
    pq.write_table(t.set_column(i, t.schema.field("stake"), [[-5]]), path)  # 金額の欄が負
    capsys.readouterr()
    assert weekly.run_status(cfg, now=now_at(day(2), 23, 30)) == 1
    out = output(capsys)
    assert "計算できない" in out and "stake" in out


def test_update_write_failure_exits_1_and_resumes(tmp_path: Path, monkeypatch, capsys) -> None:
    cfg = _started(tmp_path)  # 週 M1 と M1 の行を保存済み、day(1) は未保存
    write_log(cfg, [cand(day(2), 1)])
    real_replace = os.replace

    def failing(src, dst):
        if str(dst).endswith(".parquet"):
            raise PermissionError(13, "アクセスが拒否されました", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing)
    before = files_under(weekly.weekly_dir(cfg.data_dir))
    capsys.readouterr()
    assert update(cfg, day(3)) == 1
    out = output(capsys)
    assert "書けない" in out and "20260106.parquet" in out
    assert files_under(weekly.weekly_dir(cfg.data_dir)) == before  # 前の版のまま・一時ファイルなし

    monkeypatch.setattr(os, "replace", real_replace)
    assert update(cfg, day(3)) == 0  # 次の --update で続きから
    assert weekly.saved_days(cfg.data_dir) == [M1, day(1), day(2)]


# ---------------------------------------- 全体評価 R1 の MAJOR 2：未来の日付の行だけ


def test_not_started_with_only_future_rows(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    path = write_balance(
        cfg, "# 残高\n2026-01-09,60000,あとで\n2026-01-08,40000,訂正前\n2026-01-08,50000,初期値\n"
    )
    capsys.readouterr()
    for run in (weekly.run_update, weekly.run_status):
        assert run(cfg, now=now_at(day(1), 23, 30)) == 0
        out = output(capsys)
        assert str(path) in out
        assert "日付がまだ来ていない" in out
        assert "最も早い行は 2026-01-08（50,000 円、4 行目）" in out
        assert "2026-01-08 の autorun の一日の最後" in out
        assert "残高の入力が無い" not in out
    assert weekly.read_weeks(cfg.data_dir) == []
    assert weekly.saved_days(cfg.data_dir) == []

    # その日が来たら記録が始まる
    assert update(cfg, dt.date(2026, 1, 8)) == 0
    (w,) = weekly.read_weeks(cfg.data_dir)
    assert (w["start_day"], w["anchor_balance_yen"]) == (dt.date(2026, 1, 8), 50_000)


def test_not_started_without_rows_keeps_input_guide(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_log(cfg, [cand(M1, 1)])
    capsys.readouterr()
    assert update(cfg, day(1)) == 0
    out = output(capsys)
    assert "残高の入力が無い" in out and "2026-12-28,50000,初期値" in out
    assert "最後のレースの判定の直後" in out
    assert "日付がまだ来ていない" not in out
