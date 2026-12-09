import datetime as dt
import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from boatev import parse
from boatev.cli import main
from boatev.pagecheck import MAX_EXAMPLES, check_pages
from boatev.pageparse import SCHEMAS as PAGE_SCHEMAS

ROOT = Path(__file__).resolve().parent.parent
JCD = "04"
D1 = dt.date(2026, 1, 15)
D2 = dt.date(2026, 1, 16)
ODDS = {1: 2.5, 2: 3.4, 3: 10.0, 4: 7.7, 5: 25.3, 6: 99.9}
ALL_SCHEMAS = {**parse.SCHEMAS, **PAGE_SCHEMAS}


def rid(date: dt.date, rno: int, jcd: str = JCD) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def write(data_dir: Path, table: str, date: dt.date, rows: list[dict]) -> None:
    """小さな Parquet を直接書く（pageparse・parse を通さない）。"""
    d = data_dir / "processed" / table
    d.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(rows, schema=ALL_SCHEMAS[table]), d / f"{date:%Y%m%d}.parquet"
    )


def odds_rows(date, rno, odds=ODDS):
    return [
        {"race_id": rid(date, rno), "boat": b, "snapshot": "final", "odds": o}
        for b, o in odds.items()
    ]


def pay(date, rno, boat, yen):
    return {
        "race_id": rid(date, rno),
        "bet_type": "win",
        "combo": str(boat),
        "payout_yen": yen,
        "popularity": None,
    }


def res(date, rno, boat, exh=6.7, status=None):
    return {
        "race_id": rid(date, rno),
        "boat": boat,
        "exhibition_time": exh,
        "status": status,
    }


def race(date, rno, weather="晴", wind_dir="北", wind_speed=2, wave=3):
    return {
        "race_id": rid(date, rno),
        "date": date,
        "jcd": JCD,
        "rno": rno,
        "weather": weather,
        "wind_dir": wind_dir,
        "wind_speed": wind_speed,
        "wave": wave,
        "canceled": False,
    }


def before(date, rno, boat, *, source="page", exh=6.7, as_of="5R時点", **w):
    base = {"weather": "晴", "wind_dir": "北", "wind_speed": 2, "wave": 3}
    base.update(w)
    return {
        "race_id": rid(date, rno),
        "boat": boat,
        "exhibition_time": exh,
        "source": source,
        "weather_as_of": as_of,
        **base,
    }


def before_race(date, rno, as_of="5R時点", **w):
    return [before(date, rno, b, as_of=as_of, **w) for b in range(1, 7)]


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"


# ---------------------------------------------------------------- (a)


def test_odds_vs_payout(data_dir):
    odds, pays, results = [], [], []
    # 1R 一致
    odds += odds_rows(D1, 1)
    pays += [pay(D1, 1, 1, 250)]
    # 2R 同着で両方一致 → 一致に数える
    odds += odds_rows(D1, 2)
    pays += [pay(D1, 2, 1, 250), pay(D1, 2, 2, 340)]
    # 3R 同着で片方が違う → 同着
    odds += odds_rows(D1, 3)
    pays += [pay(D1, 3, 1, 250), pay(D1, 3, 2, 999)]
    # 4R 同着で片方が違い、F もある → 同着が先
    odds += odds_rows(D1, 4)
    pays += [pay(D1, 4, 1, 250), pay(D1, 4, 2, 999)]
    results += [res(D1, 4, 3, status="F")]
    # 5R 払戻が違い F がある → 返還あり
    odds += odds_rows(D1, 5)
    pays += [pay(D1, 5, 1, 300)]
    results += [res(D1, 5, 3, status="F")]
    # 6R 払戻が違い K がある → 返還あり
    odds += odds_rows(D1, 6)
    pays += [pay(D1, 6, 1, 300)]
    results += [res(D1, 6, 2, status="K")]
    # 7R 払戻が違い説明なし
    odds += odds_rows(D1, 7)
    pays += [pay(D1, 7, 1, 400)]
    results += [res(D1, 7, 1)]
    # 8R 払戻行なし
    odds += odds_rows(D1, 8)
    # 9R 一致（F があっても一致なら一致）
    odds += odds_rows(D1, 9)
    pays += [pay(D1, 9, 3, 1000)]
    results += [res(D1, 9, 3, status="F")]
    # 10R 払戻の艇にオッズの行が無い → 説明なし
    odds += odds_rows(D1, 10, {b: o for b, o in ODDS.items() if b != 1})
    pays += [pay(D1, 10, 1, 250)]
    # 払戻はあるがオッズが無いレース（11R）は数えない。複勝などは単勝として使わない
    pays += [pay(D1, 11, 1, 250)]
    pays += [{**pay(D1, 1, 1, 100), "bet_type": "place"}]
    write(data_dir, "odds_win", D1, odds)
    write(data_dir, "payouts", D1, pays)
    write(data_dir, "results", D1, results)

    o = check_pages(data_dir).odds
    assert o.races == 10
    assert o.matched == 3  # 1R・2R・9R
    assert o.dead_heat == 2  # 3R・4R
    assert o.refund == 2  # 5R・6R
    assert o.unexplained == 2  # 7R・10R
    assert o.no_payout == 1  # 8R
    assert o.matched + o.dead_heat + o.refund + o.unexplained + o.no_payout == o.races
    assert len(o.examples) == 2
    assert "7R" in o.examples[0] and "10R" in o.examples[1]


def test_odds_unexplained_examples_capped_at_10(data_dir):
    odds, pays = [], []
    for r in range(1, 13):
        odds += odds_rows(D1, r)
        pays += [pay(D1, r, 1, 999)]
    write(data_dir, "odds_win", D1, odds)
    write(data_dir, "payouts", D1, pays)
    o = check_pages(data_dir).odds
    assert o.unexplained == 12
    assert len(o.examples) == MAX_EXAMPLES == 10


def test_range_filters_by_race_date(data_dir):
    write(data_dir, "odds_win", D1, odds_rows(D1, 1))
    write(data_dir, "odds_win", D2, odds_rows(D2, 1))
    write(data_dir, "payouts", D1, [pay(D1, 1, 1, 250)])
    write(data_dir, "payouts", D2, [pay(D2, 1, 1, 999)])
    assert check_pages(data_dir).odds.races == 2
    only1 = check_pages(data_dir, D1, D1).odds
    assert (only1.races, only1.matched, only1.unexplained) == (1, 1, 0)
    only2 = check_pages(data_dir, D2, None).odds
    assert (only2.races, only2.matched, only2.unexplained) == (1, 0, 1)
    assert check_pages(data_dir, None, D1).odds.races == 1


# ---------------------------------------------------------------- (b)


def test_exhibition_match(data_dir):
    page = [
        before(D1, 1, 1, exh=6.70),  # 一致
        before(D1, 1, 2, exh=6.71),  # 不一致
        before(D1, 1, 3, exh=None),  # ページ null・K 値あり
        before(D1, 1, 4, exh=6.74),  # ページ値あり・K null
        before(D1, 1, 5, exh=None),  # 両方 null
        before(D1, 1, 6, exh=6.76),  # results に行なし
        before(D1, 2, 1, source="k_proxy", exh=9.99),  # page 以外は数えない
    ]
    results = [
        res(D1, 1, 1, exh=6.70),
        res(D1, 1, 2, exh=6.72),
        res(D1, 1, 3, exh=6.73),
        res(D1, 1, 4, exh=None),
        res(D1, 1, 5, exh=None),
        res(D1, 2, 1, exh=6.0),
    ]
    write(data_dir, "before_info", D1, page)
    write(data_dir, "results", D1, results)
    e = check_pages(data_dir).exhibition
    assert e.boats == 6
    assert e.both == 2
    assert e.matched == 1
    assert e.mismatched == 1
    assert e.page_only == 2  # 4 号艇（K null）・6 号艇（results なし）
    assert e.k_only == 1  # 3 号艇
    assert e.no_results == 1  # 6 号艇
    assert len(e.examples) == 1 and "2号艇" in e.examples[0]


# ---------------------------------------------------------------- (c1)


def test_weather_aligned(data_dir):
    races = [race(D1, r, wind_dir="北", wind_speed=r) for r in range(1, 13)]
    races[11] = race(D1, 12, weather=None, wind_dir=None, wind_speed=None, wave=None)  # 12R は null
    races += [{**race(D1, 12, wind_speed=99), "race_id": rid(D1, 12, "05")}]  # 別の場は無関係
    page = []
    # 1R: 「現在」→ 気象が null でない最大の rno（11R、風速 11）。全項目一致
    page += before_race(D1, 1, as_of="16:03現在", wind_speed=11)
    # 2R: 「5R時点」→ 5R（風速 5）。風向だけ違う
    page += before_race(D1, 2, as_of="5R時点", wind_speed=5, wind_dir="南")
    # 3R: 「7R時点」→ 7R。天候と波高が違う
    page += before_race(D1, 3, as_of="7R時点", wind_speed=7, weather="雨", wave=9)
    # 4R: 「5R時点」で全項目一致
    page += before_race(D1, 4, as_of="5R時点", wind_speed=5)
    # 5R: 相手が無い（場 04 に 13R は無い）
    page += before_race(D1, 5, as_of="13R時点")
    # 6R: weather_as_of が null
    page += before_race(D1, 6, as_of=None)
    # 7R: 知らない形
    page += before_race(D1, 7, as_of="不明")
    # k_proxy の行はページではないので数えない
    page += [before(D1, 8, 1, source="k_proxy", as_of=None)]
    write(data_dir, "races", D1, races)
    write(data_dir, "before_info", D1, page)

    c = check_pages(data_dir).aligned
    assert c.page_races == 7
    assert c.no_counterpart == 3
    assert c.compared == 4
    assert c.matched == {"weather": 3, "wind_dir": 3, "wind_speed": 4, "wave": 3}
    assert c.all_matched == 2
    assert len(c.examples) == 2
    assert "風向" in c.examples[0] and "2R" in c.examples[0]
    assert "天候" in c.examples[1] and "波高" in c.examples[1]


def test_weather_aligned_current_ignores_other_venues_and_days(data_dir):
    other_venue = {**race(D1, 12, wind_speed=99), "race_id": rid(D1, 12, "05")}
    other_day = race(D2, 12, wind_speed=88)
    races = [race(D1, 2, wind_speed=2), other_venue]
    write(data_dir, "races", D1, races)
    write(data_dir, "races", D2, [other_day])
    write(data_dir, "before_info", D1, before_race(D1, 1, as_of="16:03現在", wind_speed=2))
    c = check_pages(data_dir).aligned
    assert (c.compared, c.all_matched) == (1, 1)  # 場 04・同日の最大 rno は 2R


# ---------------------------------------------------------------- (c2)


def test_weather_same_race(data_dir):
    races = [
        race(D1, 1, wind_speed=2, wave=3),
        race(D1, 2, wind_speed=2, wave=3),
        race(D1, 3, wind_speed=2, wave=3),
        race(D1, 4, wind_speed=2, wave=3),
        race(D1, 5, wind_speed=2, wave=3),
        race(D1, 6, wind_speed=None, wave=None),
        race(D1, 7, wind_speed=2, wave=3),  # results なし
    ]
    results = [res(D1, r, b) for r in range(1, 7) for b in range(1, 7)]
    page = []
    # 現在：1R は全一致、2R は風速 +3・波高 +1・風向違い
    page += before_race(D1, 1, as_of="16:03現在", wind_speed=2, wave=3)
    page += before_race(D1, 2, as_of="09:00現在", wind_speed=5, wave=4, wind_dir="南")
    # 時点：3R は全一致、4R は天候違い・風速 -1
    page += before_race(D1, 3, as_of="3R時点", wind_speed=2, wave=3)
    page += before_race(D1, 4, as_of="11R時点", wind_speed=1, wave=3, weather="曇り")
    # その他：5R は風速が null（差は数えない）、6R は K が null（差は数えない・一致にもならない）
    page += before_race(D1, 5, as_of=None, wind_speed=None, wave=3)
    page += before_race(D1, 6, as_of="?", wind_speed=2, wave=3)
    # 7R は results なし
    page += before_race(D1, 7, as_of="7R時点")
    write(data_dir, "races", D1, races)
    write(data_dir, "results", D1, results)
    write(data_dir, "before_info", D1, page)

    p = check_pages(data_dir).proxy
    assert p.page_races == 7
    assert p.no_proxy == 1
    now, at, other = p.groups["現在"], p.groups["時点"], p.groups["その他"]

    assert now.races == 2
    assert now.equal == {"weather": 2, "wind_dir": 1, "wind_speed": 1, "wave": 1}
    assert now.all_equal == 1
    assert (now.diff_n["wind_speed"], now.diff_n["wave"]) == (2, 2)
    assert now.mean_diff("wind_speed") == pytest.approx(1.5)  # (0+3)/2
    assert now.mean_diff("wave") == pytest.approx(0.5)  # (0+1)/2

    assert at.races == 2
    assert at.equal == {"weather": 1, "wind_dir": 2, "wind_speed": 1, "wave": 2}
    assert at.all_equal == 1
    assert at.mean_diff("wind_speed") == pytest.approx(0.5)  # (0+1)/2
    assert at.mean_diff("wave") == pytest.approx(0.0)

    assert other.races == 2
    assert other.equal == {"weather": 2, "wind_dir": 2, "wind_speed": 0, "wave": 1}
    assert other.all_equal == 0
    assert (other.diff_n["wind_speed"], other.diff_n["wave"]) == (0, 1)
    assert other.mean_diff("wind_speed") is None
    assert other.mean_diff("wave") == pytest.approx(0.0)


# ---------------------------------------------------------------- (d)


def test_absent_vs_status_k(data_dir):
    full = ODDS
    odds = []
    # 1R: 2 号艇が K（欠場）で odds_win に行なし → 想定どおり
    odds += odds_rows(D1, 1, {b: o for b, o in full.items() if b != 2})
    # 2R: 3 号艇が K なのに行がある（数値が残る）
    odds += odds_rows(D1, 2)
    # 3R: 5 号艇が K でないのに行なし
    odds += odds_rows(D1, 3, {b: o for b, o in full.items() if b != 5})
    # 4R: 1 号艇が K で行なし、6 号艇は K でないのに行なし、4 号艇は K で行あり
    odds += odds_rows(D1, 4, {b: o for b, o in full.items() if b not in (1, 6)})
    # 5R: オッズのページが無い（行が 1 つも無い）。K の艇は対象外
    results = [
        res(D1, 1, 2, exh=None, status="K"),
        res(D1, 2, 3, exh=None, status="K"),
        res(D1, 2, 1, status="F"),  # K 以外の status は欠場ではない
        res(D1, 3, 1),
        res(D1, 4, 1, exh=None, status="K"),
        res(D1, 4, 4, exh=None, status="K"),
        res(D1, 5, 1, exh=None, status="K"),
    ]
    write(data_dir, "odds_win", D1, odds)
    write(data_dir, "results", D1, results)

    a = check_pages(data_dir).absent
    assert a.races == 4
    assert a.k_no_row == 2  # 1R 2 号艇・4R 1 号艇
    assert a.k_with_row == 2  # 2R 3 号艇・4R 4 号艇
    assert a.notk_no_row == 2  # 3R 5 号艇・4R 6 号艇
    assert len(a.k_with_row_examples) == 2
    assert "2R" in a.k_with_row_examples[0] and "3号艇" in a.k_with_row_examples[0]
    assert "4R" in a.k_with_row_examples[1] and "4号艇" in a.k_with_row_examples[1]
    assert len(a.notk_no_row_examples) == 2
    assert "3R" in a.notk_no_row_examples[0] and "5号艇" in a.notk_no_row_examples[0]
    assert "4R" in a.notk_no_row_examples[1] and "6号艇" in a.notk_no_row_examples[1]


def test_check_empty_data_dir(data_dir):
    pc = check_pages(data_dir)
    assert pc.odds.races == 0 and pc.exhibition.boats == 0
    assert pc.aligned.page_races == 0 and pc.proxy.page_races == 0
    assert pc.absent.races == 0


# ---------------------------------------------------------------- CLI


@pytest.fixture
def config_path(tmp_path, data_dir) -> Path:
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    text, n = re.subn(
        r"(?m)^(\s*data_dir:).*$", lambda m: f"{m.group(1)} {data_dir.as_posix()}", text
    )
    assert n == 1
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_check_cli(config_path, data_dir, capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("--check は書き出しをしない")

    monkeypatch.setattr("boatev.pageparse.run_pageparse", boom)
    write(data_dir, "odds_win", D1, odds_rows(D1, 1) + odds_rows(D1, 2))
    write(data_dir, "payouts", D1, [pay(D1, 1, 1, 250), pay(D1, 2, 1, 999)])
    write(data_dir, "odds_win", D2, odds_rows(D2, 1))
    write(data_dir, "payouts", D2, [pay(D2, 1, 1, 999)])
    (data_dir / "raw" / "pages" / "odds" / "20260115").mkdir(parents=True)
    (data_dir / "raw" / "pages" / "odds" / "20260115" / "04_01.html").write_bytes(b"x")
    before_files = snapshot(data_dir)

    # 説明なしがあっても終了コードは 0
    assert main(["pageparse", "--check", "--config", str(config_path)]) == 0
    out = capsys.readouterr().out
    for head in ("(a)", "(b)", "(c1)", "(c2)", "(d)"):
        assert head in out
    assert "オッズのあるレース 3" in out
    assert "一致 1" in out
    assert "説明なし 2" in out
    assert "例 20260115 場04 2R" in out
    assert snapshot(data_dir) == before_files  # 何も書かない・消さない

    # --from/--to で絞る
    argv = ["pageparse", "--check", "--from", "2026-01-15", "--to", "2026-01-15"]
    assert main([*argv, "--config", str(config_path)]) == 0
    out = capsys.readouterr().out
    assert "オッズのあるレース 2" in out
    assert "説明なし 1" in out
    assert "2026-01-15 〜 2026-01-15" in out
    assert snapshot(data_dir) == before_files


def test_check_cli_exit_codes(config_path, tmp_path, data_dir, capsys):
    # 設定エラーは 2
    assert main(["pageparse", "--check", "--config", str(tmp_path / "none.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err
    # --from が --to より後は 2
    argv = ["pageparse", "--check", "--from", "2026-01-16", "--to", "2026-01-15"]
    assert main([*argv, "--config", str(config_path)]) == 2
    assert "--from が --to より後" in capsys.readouterr().err
    # --force との併用は 2
    assert main(["pageparse", "--check", "--force", "--config", str(config_path)]) == 2
    assert "--force" in capsys.readouterr().err
    # data_dir が空でも表は読める → 0
    assert main(["pageparse", "--check", "--config", str(config_path)]) == 0
    capsys.readouterr()
    # 表を読めなければ 1
    bad = data_dir / "processed" / "odds_win"
    bad.mkdir(parents=True)
    (bad / "20260115.parquet").write_bytes(b"not a parquet file")
    assert main(["pageparse", "--check", "--config", str(config_path)]) == 1
    assert "照合できない" in capsys.readouterr().out


def test_out_of_range_files_are_not_read(config_path, data_dir, capsys):
    write(data_dir, "odds_win", D1, odds_rows(D1, 1))
    write(data_dir, "payouts", D1, [pay(D1, 1, 1, 250)])
    d = data_dir / "processed" / "odds_win"
    (d / "20250101.parquet").write_bytes(b"broken")  # 範囲より前
    (d / "20270101.parquet").write_bytes(b"broken")  # 範囲より後
    (d / ".20260115.parquet").write_bytes(b"broken")  # 一時ファイル
    pc = check_pages(data_dir, D1, D1)
    assert (pc.odds.races, pc.odds.matched) == (1, 1)
    argv = ["pageparse", "--check", "--from", "2026-01-15", "--to", "2026-01-15"]
    assert main([*argv, "--config", str(config_path)]) == 0
    assert "オッズのあるレース 1" in capsys.readouterr().out
    # 範囲に入れれば壊れたファイルを読んで失敗する
    assert main(["pageparse", "--check", "--config", str(config_path)]) == 1


def test_missing_column_exits_1(config_path, data_dir, capsys):
    d = data_dir / "processed" / "payouts"
    d.mkdir(parents=True)
    pq.write_table(pa.table({"race_id": [rid(D1, 1)], "bet_type": ["win"]}), d / "20260115.parquet")
    write(data_dir, "odds_win", D1, odds_rows(D1, 1))
    assert main(["pageparse", "--check", "--config", str(config_path)]) == 1
    out = capsys.readouterr().out
    assert "照合できない" in out and "combo" in out
