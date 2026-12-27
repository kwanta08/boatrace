"""s28 オッズ減衰シャドー補正の入出力・コマンドの受入テスト（run_report・run_estimate・run_update・
run_status と `boatev decay …`）。

基準は `.claude/loop/s28-odds-decay-shadow/plan.md` の C1・C3・C6・C7・C11（revision 2.1）。
名前と形は api.md の取り決めだけを使う。データは合成（`decay_helpers`）。ネットワークに出ない。
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from decay_helpers import (
    D1,
    D2,
    D3,
    D4,
    ODDS_LOW,
    P_LOW,
    Race,
    at,
    day_tables,
    files_under,
    make_cfg,
    write_day,
    write_settlement,
)

from boatev import betslog, betting, cli, fetch, shadow, today

try:
    from boatev import decay
except ImportError:  # W1・W2 の前（受入テストは赤）
    decay = None


@pytest.fixture(autouse=True)
def _need_decay():
    if decay is None:
        pytest.fail("boatev.decay が無い（W1・W2 の前）")


NOW = at(D4, 23)
ROOT = Path(__file__).resolve().parent.parent


def d1_races() -> list[Race]:
    return [
        Race(rno=1),  # probs あり・買い
        # probs なし・候補見送り
        Race(rno=2, probs=False, skip_reason=betting.SKIP_DAILY_STOP_LOSS),
        Race(rno=3, p=P_LOW, odds=ODDS_LOW),  # 候補なし
    ]


def d2_races() -> list[Race]:
    return [Race(rno=1), Race(jcd="20", rno=2, skip_reason=betting.SKIP_BELOW_MIN_UNIT)]


def d3_races() -> list[Race]:
    return [Race(rno=1), Race(rno=2, skip_reason=betting.SKIP_DAILY_STOP_LOSS)]


N_RACES = {D1: 3, D2: 2, D3: 2}


def build(cfg, *, settle_d3: bool = False) -> None:
    """D1・D2 は精算済み（完全な日）、D3 は settle_d3 でなければ未精算。"""
    write_day(cfg, D1, d1_races())
    write_day(cfg, D2, d2_races())
    write_day(cfg, D3, d3_races(), settled=settle_d3)


def out_of(capsys) -> str:
    c = capsys.readouterr()
    return c.out + c.err


def read_rows(path: Path) -> list[dict]:
    rows = pq.read_table(path).to_pylist()
    return sorted(rows, key=lambda r: (r["race_id"], r["model"], r["param_version"]))


def params_state(cfg) -> dict[str, tuple[bytes, int]]:
    d = decay.decay_dir(cfg.data_dir) / "params"
    if not d.is_dir():
        return {}
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(d.iterdir())}


def versions(cfg) -> list[dict]:
    good, _ = decay.load_params(cfg.data_dir)
    return good


def estimate(cfg, start=D1, end=D2, **kw) -> int:
    kw.setdefault("now", NOW)
    return decay.run_estimate(cfg, start=start, end=end, **kw)


# ---------------------------------------------------------------- 置き場


def test_paths(tmp_path: Path) -> None:
    data = tmp_path / "data"
    base = shadow.shadow_dir(data) / "decay"
    assert decay.decay_dir(data) == base
    assert decay.params_path(data, 3) == base / "params" / "v3.json"
    assert decay.select_path(data, D1) == base / "select" / "20260113.parquet"
    assert decay.scored_path(data, D1) == base / "scored" / "20260113.parquet"
    assert decay.stop_path(data) == base / "STOP"
    assert decay.lock_path(data) == today.today_dir(data) / ".locks" / "decay.lock"


def test_record_days(tmp_path: Path) -> None:
    cfg = make_cfg(tmp_path)
    assert decay.record_days(cfg.data_dir) == []
    build(cfg)
    assert decay.record_days(cfg.data_dir) == [D1, D2, D3]


# ---------------------------------------------------------------- C1 本判定の記録は変わらない


def test_main_records_unchanged_by_all_commands(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    t = day_tables(D1, d1_races())
    final = shadow.final_rows(
        log_rows=t.bets, t5_rows=t.t5, probs=t.probs, final_odds=t.final_odds, joined_at=at(D2, 6)
    )
    shadow.write_final(cfg.data_dir, D1, final)
    weekly = Path(cfg.data_dir) / "today" / "weekly" / "state.json"
    weekly.parent.mkdir(parents=True)
    weekly.write_bytes(b'{"week": 1}')
    prepared = today.prepared_json_path(cfg.data_dir, D4)
    prepared.parent.mkdir(parents=True, exist_ok=True)
    prepared.write_bytes(b"{}")
    data = Path(cfg.data_dir)
    skip = [decay.decay_dir(data), decay.lock_path(data)]
    before = files_under(data, skip=skip)

    assert decay.run_report(cfg, json_path=tmp_path / "out.json", now=NOW) == 0
    assert estimate(cfg) == 0
    assert decay.run_update(cfg, now=NOW) == 0
    assert decay.run_status(cfg) == 0
    assert decay.run_report(cfg, start=D1, end=D2, now=NOW) == 0
    out_of(capsys)
    assert files_under(data, skip=skip) == before


# ---------------------------------------------------------------- 版の書き方（C5・C6）


def test_estimate_writes_next_version_and_freezes(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    assert estimate(cfg) == 0
    p1 = decay.params_path(cfg.data_dir, 1)
    text = p1.read_text(encoding="utf-8")
    v1 = json.loads(text)
    assert text.strip() == json.dumps(v1, ensure_ascii=False, indent=2, sort_keys=True)
    assert decay.validate_params(v1, version=1)["version"] == 1
    assert v1["status"] == "provisional"
    assert (v1["est_from"], v1["est_to"]) == ("2026-01-13", "2026-01-14")
    assert v1["n"] == 4  # D1：買い・候補見送り、D2：買い・候補見送り
    assert set(v1["coverage"]) == {"2026-01-13", "2026-01-14"}
    assert all(c["complete"] is True for c in v1["coverage"].values())
    assert v1["last_settled_at_creation"] == "2026-01-14"  # D3 は未精算
    frozen = params_state(cfg)

    assert estimate(cfg) == 0  # 同じ期間でも次の版
    v2 = json.loads(decay.params_path(cfg.data_dir, 2).read_text(encoding="utf-8"))
    assert v2["version"] == 2
    assert params_state(cfg)["v1.json"] == frozen["v1.json"]
    out_of(capsys)

    two = params_state(cfg)
    assert estimate(cfg, official=True) == 1  # 使える候補が OFFICIAL_MIN_N 未満
    assert estimate(cfg, end=D3) == 1  # D3 は未精算
    assert "2026-01-15" in out_of(capsys)
    assert estimate(cfg, end=D4) != 0  # 今日を含む
    assert params_state(cfg) == two

    # 同じ版のファイルがあれば書かない
    with pytest.raises(decay.DecayError):
        decay.write_params(cfg.data_dir, v1)
    assert params_state(cfg) == two


def test_version_numbers_count_rejected_files_and_select(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    assert estimate(cfg) == 0  # v1
    pdir = decay.params_path(cfg.data_dir, 1).parent
    (pdir / "v3.json").write_text("not json", encoding="utf-8")
    bad = json.loads((pdir / "v1.json").read_text(encoding="utf-8"))
    bad["version"] = 4
    (pdir / "v5.json").write_text(json.dumps(bad), encoding="utf-8")  # 名前と版数が違う
    good, problems = decay.load_params(cfg.data_dir)
    assert [p["version"] for p in good] == [1]
    assert len(problems) == 2
    assert estimate(cfg) == 0
    assert decay.params_path(cfg.data_dir, 6).is_file()  # 検査に落ちた版の名前も数える

    assert decay.run_update(cfg, now=NOW) == 0
    for name in ("v3.json", "v5.json", "v6.json"):
        (pdir / name).unlink()
    # select に出た版数（6）も数える
    assert estimate(cfg) == 0
    assert decay.params_path(cfg.data_dir, 7).is_file()
    assert not decay.params_path(cfg.data_dir, 6).exists()
    out_of(capsys)


def test_estimate_refuses_incomplete_day_unless_allowed(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, d1_races())
    write_day(cfg, D2, [Race(rno=1), Race(jcd="20", rno=2, outcome=False)])  # 成績の無いレース
    assert estimate(cfg) == 1
    assert "2026-01-14" in out_of(capsys)
    assert params_state(cfg) == {}
    assert estimate(cfg, allow_incomplete=True) == 0
    v1 = json.loads(decay.params_path(cfg.data_dir, 1).read_text(encoding="utf-8"))
    assert v1["coverage"]["2026-01-14"]["complete"] is False
    assert v1["coverage"]["2026-01-13"]["complete"] is True


# ---------------------------------------------------------------- --update（C6・C11）

SELECT_COLUMNS = {
    "race_id": pa.string(),
    "date": pa.date32(),
    "model": pa.string(),
    "param_version": pa.int32(),
    "boat": pa.int32(),
    "universe": pa.string(),
    "excluded": pa.string(),
    "p_star": pa.float64(),
    "odds_t5": pa.float64(),
    "ev_t5": pa.float64(),
    "l_hat": pa.float64(),
    "ev_hat": pa.float64(),
    "cell": pa.string(),
    "n_eligible": pa.int32(),
    "decided_at": pa.timestamp("ms", tz="+09:00"),
    "odds_at": pa.timestamp("ms", tz="+09:00"),
    "close_time": pa.time32("ms"),
    "selected_at": pa.timestamp("ms", tz="+09:00"),
}
SCORED_EXTRA = {
    "final_odds": pa.float64(),
    "ev_final": pa.float64(),
    "r": pa.float64(),
    "l": pa.float64(),
    "keep": pa.bool_(),
    "result": pa.string(),
    "payout_per100": pa.int32(),
    "score_state": pa.string(),
    "scored_at": pa.timestamp("ms", tz="+09:00"),
}


def test_update_appends_select_and_never_rewrites(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    assert estimate(cfg) == 0
    out_of(capsys)
    frozen = params_state(cfg)
    assert decay.run_update(cfg, now=NOW) == 0
    first_line = out_of(capsys).splitlines()[0]
    assert first_line.startswith(f"シャドー採点 {D4.isoformat()}: ")

    data = cfg.data_dir
    sel = {d: read_rows(decay.select_path(data, d)) for d in (D1, D2, D3)}
    for d, rows in sel.items():
        assert len(rows) == 3 * N_RACES[d]  # M0 + v1 の M1・M2
        assert {r["param_version"] for r in rows} == {0, 1}
    schema = pq.read_schema(decay.select_path(data, D1))
    assert {n: schema.field(n).type for n in schema.names} == SELECT_COLUMNS
    assert decay.scored_path(data, D1).is_file() and decay.scored_path(data, D2).is_file()
    assert not decay.scored_path(data, D3).exists()  # 未精算
    sschema = pq.read_schema(decay.scored_path(data, D1))
    want = (
        {k: SELECT_COLUMNS[k] for k in list(SELECT_COLUMNS)[:4]}
        | {k: SELECT_COLUMNS[k] for k in ("boat", "p_star", "odds_t5", "ev_t5", "l_hat", "ev_hat")}
        | SCORED_EXTRA
    )
    assert {n: sschema.field(n).type for n in sschema.names} == want
    summary = json.loads((decay.decay_dir(data) / "summary.json").read_text(encoding="utf-8"))
    assert summary["primary_version"] == 1
    assert (decay.decay_dir(data) / "summary.txt").read_text(encoding="utf-8").strip()

    # 次の --update：書いた select の行は変わらない・版は推定し直さない
    assert decay.run_update(cfg, now=NOW + dt.timedelta(hours=1)) == 0
    assert {d: read_rows(decay.select_path(data, d)) for d in sel} == sel
    assert params_state(cfg) == frozen
    assert decay.run_report(cfg, now=NOW) == 0
    assert params_state(cfg) == frozen

    # 版を足すと、その版の行だけ足す
    assert estimate(cfg) == 0
    assert decay.run_update(cfg, now=NOW + dt.timedelta(hours=2)) == 0
    for d, old in sel.items():
        rows = read_rows(decay.select_path(data, d))
        assert len(rows) == 5 * N_RACES[d]
        assert [r for r in rows if r["param_version"] != 2] == old
    summary = json.loads((decay.decay_dir(data) / "summary.json").read_text(encoding="utf-8"))
    assert summary["primary_version"] == 2
    assert set(summary["by_version"]) == {"1", "2"}
    assert params_state(cfg)["v1.json"] == frozen["v1.json"]
    out_of(capsys)


def test_update_without_versions_selects_m0_only(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    assert decay.run_update(cfg, now=NOW) == 0
    rows = read_rows(decay.select_path(cfg.data_dir, D1))
    assert {r["model"] for r in rows} == {"M0"} and len(rows) == N_RACES[D1]
    assert params_state(cfg) == {}  # 正式版の期間（2026-12-24〜）の前なので版を作らない
    out_of(capsys)


def test_update_stop_file_writes_nothing(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    stop = decay.stop_path(cfg.data_dir)
    stop.parent.mkdir(parents=True)
    stop.write_text("", encoding="utf-8")
    assert decay.run_update(cfg, now=NOW) == 0
    assert "止めて" in out_of(capsys)
    assert sorted(p.name for p in decay.decay_dir(cfg.data_dir).rglob("*")) == ["STOP"]


def test_update_lock_busy_exits_1(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    path = decay.lock_path(cfg.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as f:
        assert fetch._try_lock(f)
        try:
            assert decay.run_update(cfg, now=NOW) == 1
        finally:
            fetch._unlock(f)
    assert not decay.select_path(cfg.data_dir, D1).exists()
    out_of(capsys)


def test_select_does_not_depend_on_settlement_files(tmp_path: Path, capsys) -> None:
    """C3：確定オッズ・成績のファイルが有る・無い・違うで select の行が同じ。"""
    worlds = {}
    for name in ("settled", "bare", "other"):
        cfg = make_cfg(tmp_path / name)
        for d, rs in ((D1, d1_races()), (D2, d2_races()), (D3, d3_races())):
            if name == "other":  # 確定オッズ・1 着を変える
                for r in rs:
                    r.final = {b: 99.0 for b in range(1, 7)}
                    r.winner = 6
            write_day(cfg, d, rs, settled=name != "bare")
        assert decay.run_update(cfg, now=NOW) == 0
        worlds[name] = {d: read_rows(decay.select_path(cfg.data_dir, d)) for d in (D1, D2, D3)}
    assert worlds["settled"] == worlds["bare"] == worlds["other"]
    out_of(capsys)


# ---------------------------------------------------------------- C7 正式版の自動作成


@pytest.fixture
def short_period(monkeypatch):
    monkeypatch.setattr(decay, "OFFICIAL_FROM", D1)
    monkeypatch.setattr(decay, "OFFICIAL_DAYS", 2)
    monkeypatch.setattr(decay, "OFFICIAL_MIN_N", 1)


def officials(cfg) -> list[dict]:
    return [p for p in versions(cfg) if p["status"] == "official"]


def test_official_created_once_after_period_complete(tmp_path: Path, capsys, short_period) -> None:
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, d1_races())
    t2 = write_day(cfg, D2, d2_races(), settled=False)
    assert estimate(cfg, end=D1, now=at(D2, 12)) == 0  # v1 暫定
    assert decay.run_update(cfg, now=at(D2, 23)) == 0
    assert officials(cfg) == []  # D2 は未精算

    write_settlement(cfg, D2, t2)
    assert decay.run_update(cfg, now=at(D3, 23)) == 0
    (off,) = officials(cfg)
    assert (off["version"], off["est_from"], off["est_to"]) == (2, "2026-01-13", "2026-01-14")
    # select より前に作るので、作った夜の select・集計に v2 が出る
    rows = read_rows(decay.select_path(cfg.data_dir, D2))
    assert {r["param_version"] for r in rows} == {0, 1, 2}
    summary = json.loads(
        (decay.decay_dir(cfg.data_dir) / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["official"]["version"] == 2 and summary["primary_version"] == 2
    frozen = params_state(cfg)

    assert decay.run_update(cfg, now=at(D4, 23)) == 0
    assert len(officials(cfg)) == 1  # 1 回だけ
    assert params_state(cfg) == frozen
    out_of(capsys)


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param({"final": {}}, id="final-odds-partly-missing"),
        pytest.param({"outcome": False}, id="no-results"),
    ],
)
def test_official_not_created_from_incomplete_last_day(
    tmp_path: Path, capsys, short_period, broken
) -> None:
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, d1_races())
    write_day(cfg, D2, [Race(rno=1), Race(jcd="20", rno=2, **broken)])
    assert decay.run_update(cfg, now=at(D3, 23)) == 0
    assert officials(cfg) == []
    # 期間は終わったので待っている理由（完全でない日）を出す
    assert "2026-01-14" in out_of(capsys)
    txt = (decay.decay_dir(cfg.data_dir) / "summary.txt").read_text(encoding="utf-8")
    head = txt.splitlines()[:3]  # summary.txt の先頭
    assert any("2026-01-14" in line for line in head)


def test_official_period_extends_until_min_n(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(decay, "OFFICIAL_FROM", D1)
    monkeypatch.setattr(decay, "OFFICIAL_DAYS", 2)
    monkeypatch.setattr(decay, "OFFICIAL_MIN_N", 5)  # D1・D2 の候補は 4 件
    cfg = make_cfg(tmp_path)
    write_day(cfg, D1, [Race(rno=1), Race(rno=2, skip_reason=betting.SKIP_DAILY_STOP_LOSS)])
    write_day(cfg, D2, d2_races())
    t3 = write_day(cfg, D3, d3_races(), settled=False)
    assert decay.run_update(cfg, now=at(D4, 23)) == 0
    assert officials(cfg) == []  # 延ばした先の D3 が未精算
    write_settlement(cfg, D3, t3)
    assert decay.run_update(cfg, now=at(D4, 23, 30)) == 0
    (off,) = officials(cfg)
    assert (off["est_from"], off["est_to"], off["n"]) == ("2026-01-13", "2026-01-15", 6)
    out_of(capsys)


# ---------------------------------------------------------------- --status・--report（C11）


def test_status_reads_nothing_and_writes_nothing(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    data = Path(cfg.data_dir)
    before = files_under(data)
    assert decay.run_status(cfg) == 0  # summary が無ければ案内
    assert out_of(capsys).strip()
    assert files_under(data) == before

    assert decay.run_update(cfg, now=NOW) == 0
    out_of(capsys)
    txt = (decay.decay_dir(data) / "summary.txt").read_text(encoding="utf-8")
    betslog.day_path(data, betslog.TABLE_BETS_LOG, D1).write_bytes(b"broken")  # 記録を読まない
    before = files_under(data)
    assert decay.run_status(cfg) == 0
    assert txt.strip() in out_of(capsys)
    assert files_under(data) == before


def test_report_default_period_excludes_today(tmp_path: Path, capsys) -> None:
    cfg = make_cfg(tmp_path)
    build(cfg)
    todays = betslog.day_path(cfg.data_dir, betslog.TABLE_BETS_LOG, D4)
    todays.write_bytes(b"broken")  # 今日のファイルは開かない
    out = tmp_path / "rep.json"
    assert decay.run_report(cfg, json_path=out, now=at(D4, 12)) == 0
    assert out_of(capsys).strip()
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert {"2026-01-13", "2026-01-14"} <= set(rep["days"])
    assert "2026-01-15" in rep["unsettled"]
    assert "2026-01-16" not in rep["days"] + rep["unsettled"]
    assert set(rep["populations"]) == {"all", "candidates", "bets"}
    assert rep["populations"]["candidates"]["overall"]["n"] == 4
    assert decay.run_report(cfg, start=D1, end=D4, now=at(D4, 12)) == 0  # 今日は前日に詰める
    assert decay.run_report(cfg, start=dt.date(2025, 1, 1), end=dt.date(2025, 1, 2), now=NOW) == 0
    assert "対象の日が無い" in out_of(capsys)
    betslog.day_path(cfg.data_dir, betslog.TABLE_ODDS_T5, D2).write_bytes(b"broken")
    assert decay.run_report(cfg, start=D1, end=D2, now=NOW) == 1
    out_of(capsys)


# ---------------------------------------------------------------- CLI


def write_config(tmp_path: Path) -> Path:
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    for key in ("data", "models", "reports"):
        text = text.replace(f"{key}_dir: {key}", f"{key}_dir: {(tmp_path / key).as_posix()}")
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_cli_registered() -> None:
    assert "decay" in cli.IMPLEMENTED_COMMANDS


def test_cli_wiring(tmp_path: Path, monkeypatch) -> None:
    cfg_path = write_config(tmp_path)
    seen: list[tuple[str, dict]] = []

    def fake(name):
        def f(cfg, **kw):
            assert Path(cfg.data_dir) == tmp_path / "data"
            seen.append((name, kw))
            return 0

        return f

    for name in ("run_report", "run_estimate", "run_update", "run_status"):
        monkeypatch.setattr(decay, name, fake(name))
    c = ["--config", str(cfg_path)]
    assert cli.main(["decay", "--update", *c]) == 0
    assert cli.main(["decay", "--status", *c]) == 0
    out = tmp_path / "r.json"
    rep = ["--report", "--from", "2026-01-13", "--to", "2026-01-14", "--json", str(out)]
    assert cli.main(["decay", *rep, *c]) == 0
    est = ["--estimate", "--from", "2026-01-13", "--to", "2026-01-14", "--official"]
    assert cli.main(["decay", *est, *c]) == 0
    est2 = ["--estimate", "--from", "2026-01-13", "--to", "2026-01-14", "--allow-incomplete"]
    assert cli.main(["decay", *est2, *c]) == 0
    names = [n for n, _ in seen]
    assert names == ["run_update", "run_status", "run_report", "run_estimate", "run_estimate"]
    r = seen[2][1]
    assert (r["start"], r["end"], Path(r["json_path"])) == (D1, D2, out)
    e = seen[3][1]
    assert (e["start"], e["end"], e["official"]) == (D1, D2, True)
    assert not e.get("allow_incomplete", False)
    e2 = seen[4][1]
    assert e2["allow_incomplete"] is True and not e2.get("official", False)


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param([], id="no-mode"),
        pytest.param(["--update", "--status"], id="two-modes"),
        pytest.param(["--estimate", "--from", "2026-01-13"], id="estimate-without-to"),
    ],
)
def test_cli_usage_errors(tmp_path: Path, argv) -> None:
    cfg_path = write_config(tmp_path)
    with pytest.raises(SystemExit) as e:
        cli.main(["decay", *argv, "--config", str(cfg_path)])
    assert e.value.code == 2


def test_cli_ctrl_c_exits_130(tmp_path: Path, monkeypatch) -> None:
    cfg_path = write_config(tmp_path)

    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(decay, "run_update", interrupted)
    assert cli.main(["decay", "--update", "--config", str(cfg_path)]) == 130


def test_cli_report_and_status_end_to_end(tmp_path: Path, capsys) -> None:
    cfg_path = write_config(tmp_path)
    cfg = make_cfg(tmp_path)  # data_dir は同じ tmp_path/data
    build(cfg)
    out = tmp_path / "rep.json"
    argv = ["decay", "--report", "--from", "2026-01-13", "--to", "2026-01-14", "--json", str(out)]
    assert cli.main([*argv, "--config", str(cfg_path)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["days"] == ["2026-01-13", "2026-01-14"]
    assert cli.main(["decay", "--status", "--config", str(cfg_path)]) == 0
    assert out_of(capsys).strip()
