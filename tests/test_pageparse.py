import dataclasses
import datetime as dt
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from today_helpers import FINAL_MARK, PRE_CLOSE_MARK

from boatev import pageparse, parse
from boatev.config import load_config
from boatev.pageparse import (
    JST,
    SCHEMAS,
    absent_boats,
    k_proxy_rows,
    list_page_dates,
    run_pageparse,
)
from boatev.pages import page_path
from boatev.parse import read_processed

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "pages"
ODDS = (FIX / "odds.html").read_text(encoding="utf-8")
BEFORE = (FIX / "beforeinfo.html").read_text(encoding="utf-8")
LINK = "racelist?rno=3&amp;jcd=04&amp;hd=20260115"  # 合成フィクスチャのレース
D1 = dt.date(2026, 1, 15)
D2 = dt.date(2026, 1, 16)
JCD = "04"
FIX_ODDS = {1: 2.5, 2: 3.4, 3: 10.0, 4: 7.7, 5: 25.3, 6: 99.9}


def make_cfg(tmp_path: Path):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(cfg, role="exec", data_dir=tmp_path / "data")


def rid(date: dt.date, rno: int, jcd: str = JCD) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def page_text(kind: str, date: dt.date, rno: int, text: str | None = None) -> str:
    base = text if text is not None else (ODDS if kind == "odds" else BEFORE)
    if LINK not in base:
        return base  # 形の壊れたページはそのまま置く
    return base.replace(LINK, f"racelist?rno={rno}&amp;jcd={JCD}&amp;hd={date:%Y%m%d}")


def place_page(cfg, kind: str, date: dt.date, rno: int, text: str | None = None) -> Path:
    p = page_path(cfg.data_dir, kind, JCD, rno, date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(page_text(kind, date, rno, text).encode("utf-8"))
    return p


def race(date, rno, *, weather="晴", wind_dir="北", wind_speed=2, wave=3, canceled=False):
    return {
        "race_id": rid(date, rno),
        "date": date,
        "jcd": JCD,
        "rno": rno,
        "weather": weather,
        "wind_dir": wind_dir,
        "wind_speed": wind_speed,
        "wave": wave,
        "canceled": canceled,
    }


def result(date, rno, boat, exh=6.7, status=None):
    return {
        "race_id": rid(date, rno),
        "boat": boat,
        "exhibition_time": exh,
        "status": status,
        "status_code": None if status is None else "K0",
    }


def place_k(cfg, date, races, results, *, k_sha="k1", races_k_sha=None) -> None:
    """parse の出力（4 テーブル）を parse.SCHEMAS で直接書く。"""
    rows = {"races": races, "entries": [], "results": results, "payouts": []}
    for table, schema in parse.SCHEMAS.items():
        sha = races_k_sha if (table == "races" and races_k_sha is not None) else k_sha
        meta = {
            parse._META_B: "b",
            parse._META_K: sha,
            parse._META_VERSION: parse.PARSE_VERSION,
        }
        parse.write_tables(cfg.data_dir, date, {table: rows[table]}, meta, {table: schema})


def k_day(cfg, date, rnos=(1, 3), **kw) -> None:
    place_k(
        cfg,
        date,
        [race(date, r) for r in rnos],
        [result(date, r, b, 6.5 + b / 100) for r in rnos for b in range(1, 7)],
        **kw,
    )


def run(cfg, capsys, start=None, end=None, **kw) -> tuple[int, str]:
    capsys.readouterr()
    code = run_pageparse(cfg, start, end, **kw)
    return code, capsys.readouterr().out


def rows(cfg, table: str) -> list[dict]:
    return read_processed(cfg.data_dir, table).to_pylist()


def out_file(cfg, table: str, date: dt.date) -> Path:
    return cfg.data_dir / "processed" / table / f"{date:%Y%m%d}.parquet"


def meta(cfg, table: str, date: dt.date) -> dict[bytes, bytes]:
    return pq.read_schema(out_file(cfg, table, date)).metadata


# ---------------------------------------------------------------- odds_win


def test_writes_odds_win(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3)
    code, out = run(cfg, capsys)
    assert code == 0
    assert "2026-01-15 書き出し odds_win 6（ページ 1） before_info 0（page 0 / k_proxy 0）" in out
    got = rows(cfg, "odds_win")
    assert [r["race_id"] for r in got] == [rid(D1, 3)] * 6
    assert {r["boat"]: r["odds"] for r in got} == FIX_ODDS
    assert {r["snapshot"] for r in got} == {"final"}
    assert rows(cfg, "before_info") == []  # ページも K も無いので 0 行（ファイルは書く）
    assert out_file(cfg, "before_info", D1).is_file()


def test_fetched_at_is_file_mtime(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    p = place_page(cfg, "odds", D1, 3)
    t = dt.datetime(2026, 1, 15, 14, 30, 5, 750000, tzinfo=JST).timestamp()
    os.utime(p, (t, t))
    assert run(cfg, capsys)[0] == 0
    tbl = read_processed(cfg.data_dir, "odds_win")
    assert tbl.schema.field("fetched_at").type == pa.timestamp("ms", tz="+09:00")
    want = dt.datetime(2026, 1, 15, 14, 30, 5, tzinfo=JST)  # 秒に切り捨て
    got = tbl.column("fetched_at").to_pylist()
    assert got == [want] * 6
    assert got[0].utcoffset() == dt.timedelta(hours=9)


def test_absent_boat_has_no_odds_row(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    text = ODDS.replace('<td class="oddsPoint ">7.7</td>', '<td class="oddsPoint ">欠場</td>')
    assert text != ODDS
    place_page(cfg, "odds", D1, 3, text)
    assert run(cfg, capsys)[0] == 0
    got = rows(cfg, "odds_win")
    assert [r["boat"] for r in got] == [1, 2, 3, 5, 6]
    assert absent_boats(read_processed(cfg.data_dir, "odds_win")) == {rid(D1, 3): [4]}


def _zero_text(*values: str) -> str:
    text = ODDS
    for v in values:
        text = text.replace(f'<td class="oddsPoint ">{v}</td>', '<td class="oddsPoint ">0.0</td>')
    assert text != ODDS
    return text


def test_zero_votes_boat_has_no_odds_row(tmp_path, capsys):
    base = make_cfg(tmp_path / "base")
    place_page(base, "odds", D1, 3)
    place_page(base, "beforeinfo", D1, 3)
    assert run(base, capsys)[0] == 0
    cfg = make_cfg(tmp_path / "zero")
    place_page(cfg, "odds", D1, 3, _zero_text("7.7"))
    place_page(cfg, "beforeinfo", D1, 3)
    code, out = run(cfg, capsys)
    assert code == 0
    got = rows(cfg, "odds_win")
    assert [r["boat"] for r in got] == [1, 2, 3, 5, 6]
    assert {r["boat"]: r["odds"] for r in got} == {b: v for b, v in FIX_ODDS.items() if b != 4}
    assert rows(cfg, "before_info") == rows(base, "before_info")
    assert rows(cfg, "before_info")


def test_zero_votes_count_printed(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3, _zero_text("7.7", "99.9"))
    place_page(cfg, "odds", D2, 3)
    code, out = run(cfg, capsys)
    assert code == 0
    day1 = next(ln for ln in out.splitlines() if ln.startswith("2026-01-15 書き出し"))
    day2 = next(ln for ln in out.splitlines() if ln.startswith("2026-01-16 書き出し"))
    assert day1.endswith(" 単勝 0.0（票数 0、行を作らない） 2 艇")
    assert day2.endswith("before_info 0（page 0 / k_proxy 0）")
    assert "/ 単勝 0.0 の艇 2" in out


def test_zero_votes_only_page_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3, _zero_text("2.5", "3.4", "10.0", "7.7", "25.3", "99.9"))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "数値のオッズが 1 艇も無い" in out
    assert not out_file(cfg, "odds_win", D1).exists()


def test_pageparse_version_is_2(tmp_path, capsys):
    assert pageparse.PAGEPARSE_VERSION == "2"
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3)
    assert run(cfg, capsys)[0] == 0
    assert meta(cfg, "odds_win", D1)[b"boatev.pageparse_version"] == b"2"
    assert meta(cfg, "before_info", D1)[b"boatev.pageparse_version"] == b"2"


def test_odds_not_final_is_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3, ODDS.replace(FINAL_MARK, PRE_CLOSE_MARK))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "締切時オッズではない" in out
    assert not out_file(cfg, "odds_win", D1).exists()


def test_absent_boats_helper():
    def table(pairs):
        return pa.Table.from_pylist(
            [{"race_id": r, "boat": b, "snapshot": "final", "odds": 2.0} for r, b in pairs],
            schema=pa.schema([(f.name, f.type) for f in SCHEMAS["odds_win"]][:4]),
        )

    full = [("A", b) for b in range(1, 7)]
    two_absent = [("B", b) for b in (1, 2, 4, 6)]
    assert absent_boats(table(full + two_absent)) == {"B": [3, 5]}
    assert absent_boats(table(full)) == {}  # 欠場なしのレースは含めない
    assert absent_boats(SCHEMAS["odds_win"].empty_table()) == {}  # 行の無いレースは含めない


# ---------------------------------------------------------------- before_info


def test_before_info_page_rows(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "beforeinfo", D1, 3)
    code, out = run(cfg, capsys)
    assert code == 0
    assert "before_info 6（page 6 / k_proxy 0）" in out
    assert SCHEMAS["before_info"].names == [
        "race_id",
        "boat",
        "exhibition_time",
        "exhibition_course",
        "tilt",
        "parts_changed",
        "weather",
        "wind_dir",
        "wind_speed",
        "wave",
        "source",
        "weather_as_of",
    ]
    got = rows(cfg, "before_info")
    assert [r["boat"] for r in got] == [1, 2, 3, 4, 5, 6]
    assert {r["race_id"] for r in got} == {rid(D1, 3)}
    assert [r["exhibition_time"] for r in got] == [6.70, 6.81, 6.75, 6.77, 6.90, 6.66]
    assert [r["exhibition_course"] for r in got] == [2, 1, 3, 5, 4, 6]
    assert [r["tilt"] for r in got] == [-0.5, 0.0, 0.5, 1.0, 1.5, 3.0]
    assert got[1]["parts_changed"] == "リング×1" and got[0]["parts_changed"] == ""
    for r in got:
        assert (r["weather"], r["wind_dir"], r["wind_speed"], r["wave"]) == ("曇り", "西", 3, 7)
        assert (r["source"], r["weather_as_of"]) == ("page", "10:45現在")


def test_beforeinfo_rows_matches_pageparse_output(tmp_path, capsys):
    """公開の beforeinfo_rows はパーサーの結果から pageparse の出力と同じ行を作る。"""
    from boatev.parse_pages import decode_page, parse_beforeinfo_page

    cfg = make_cfg(tmp_path)
    p = place_page(cfg, "beforeinfo", D1, 3)
    code, _ = run(cfg, capsys)
    assert code == 0
    bp = parse_beforeinfo_page(decode_page(p.read_bytes()), D1, JCD, 3)
    got = pageparse.beforeinfo_rows(bp)
    assert got == rows(cfg, "before_info")
    assert all(set(r) == set(SCHEMAS["before_info"].names) for r in got)
    assert {r["source"] for r in got} == {"page"}


def test_k_proxy_rows():
    races_by_id = {rid(D1, 1): race(D1, 1, weather="雨", wind_dir="南東", wind_speed=4, wave=6)}
    got = k_proxy_rows([result(D1, 1, 1, 6.71), result(D1, 1, 2, 6.8)], races_by_id)
    assert [r["exhibition_time"] for r in got] == [6.71, 6.8]
    for r in got:
        assert set(r) == set(SCHEMAS["before_info"].names)
        assert (r["weather"], r["wind_dir"], r["wind_speed"], r["wave"]) == ("雨", "南東", 4, 6)
        assert r["source"] == "k_proxy"
        for c in ("exhibition_course", "tilt", "parts_changed", "weather_as_of"):
            assert r[c] is None


def test_k_proxy_rows_written(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    k_day(cfg, D1, rnos=(1,))
    code, out = run(cfg, capsys)
    assert code == 0
    assert "odds_win 0（ページ 0） before_info 6（page 0 / k_proxy 6）" in out
    got = rows(cfg, "before_info")
    assert [r["exhibition_time"] for r in got] == pytest.approx(
        [6.5 + b / 100 for b in range(1, 7)]
    )
    assert {r["source"] for r in got} == {"k_proxy"}
    assert {(r["weather"], r["wind_dir"], r["wind_speed"], r["wave"]) for r in got} == {
        ("晴", "北", 2, 3)
    }
    assert rows(cfg, "odds_win") == []


def test_k_proxy_absent_boat():
    # 欠場（status=K）は展示タイムを null にする。races に行の無いレースの気象は null
    got = k_proxy_rows([result(D1, 2, 3, 6.9, status="K"), result(D1, 2, 4, 6.7)], {})
    assert [r["exhibition_time"] for r in got] == [None, 6.7]
    assert all(r["weather"] is None and r["wave"] is None for r in got)


def test_page_wins_over_k_proxy(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    k_day(cfg, D1, rnos=(1, 3))
    place_page(cfg, "beforeinfo", D1, 3)
    code, out = run(cfg, capsys)
    assert code == 0
    assert "before_info 12（page 6 / k_proxy 6）" in out
    got = rows(cfg, "before_info")
    by_race = {}
    for r in got:
        by_race.setdefault(r["race_id"], set()).add(r["source"])
    assert by_race == {rid(D1, 1): {"k_proxy"}, rid(D1, 3): {"page"}}
    assert len({(r["race_id"], r["boat"]) for r in got}) == 12


def test_page_only_when_k_not_parsed(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "beforeinfo", D1, 3)
    assert run(cfg, capsys)[0] == 0
    assert {r["source"] for r in rows(cfg, "before_info")} == {"page"}
    assert meta(cfg, "before_info", D1)[b"boatev.kproxy_src"] == b"none"


def test_kproxy_src_mismatch_is_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    k_day(cfg, D1, races_k_sha="other")
    code, out = run(cfg, capsys)
    assert code == 1
    assert "parse をやり直す" in out
    assert not out_file(cfg, "before_info", D1).exists()


# ---------------------------------------------------------------- エラーの単位


def test_bad_page_fails_day_and_keeps_existing(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3)
    assert run(cfg, capsys)[0] == 0
    before_bytes = {t: out_file(cfg, t, D1).read_bytes() for t in SCHEMAS}

    place_page(cfg, "odds", D1, 4, ODDS.replace("<title>", "<title>メンテナンス"))
    place_page(cfg, "beforeinfo", D1, 4, BEFORE.replace("10:45現在", "10:45ごろ"))
    place_page(cfg, "odds", D2, 3)
    code, out = run(cfg, capsys)
    assert code == 1
    # その日の全エラー（パスと理由）を出す
    assert "2026-01-15 エラー 2 件" in out
    assert "odds/20260115/04_04.html: title が違う" in out
    assert "beforeinfo/20260115/04_04.html: 気象の時点が未知の形" in out
    # その日は何も書かず、既存の出力は残す。次の日へ進む
    assert {t: out_file(cfg, t, D1).read_bytes() for t in SCHEMAS} == before_bytes
    assert "2026-01-16 書き出し" in out
    assert {r["race_id"] for r in rows(cfg, "odds_win")} == {rid(D1, 3), rid(D2, 3)}


def test_undecodable_page_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    p = place_page(cfg, "odds", D1, 3)
    p.write_bytes(ODDS.encode("cp932", errors="replace"))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "UTF-8 として読めない" in out


def test_deeply_nested_page_does_not_crash(tmp_path, capsys):
    # 入れ子が極端に深いページでも RecursionError で落ちず、日のエラーか成功になる
    cfg = make_cfg(tmp_path)
    deep = "<div>" * 20000
    good = ODDS.replace("<body>", "<body>" + deep, 1)
    assert good != ODDS
    place_page(cfg, "odds", D1, 3, good)
    place_page(cfg, "odds", D1, 4, good.replace('<p class="tab4_time">締切時オッズ</p>', ""))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "odds/20260115/04_04.html: tab4_time が 0 個" in out
    os.remove(page_path(cfg.data_dir, "odds", JCD, 4, D1))
    assert run(cfg, capsys)[0] == 0
    assert {r["boat"]: r["odds"] for r in rows(cfg, "odds_win")} == FIX_ODDS


def test_canceled_race_bad_page_is_skipped(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(
        cfg,
        D1,
        [race(D1, 3), race(D1, 5, canceled=True)],
        [result(D1, r, b) for r in (3, 5) for b in range(1, 7)],
    )
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "beforeinfo", D1, 3)
    place_page(cfg, "odds", D1, 5, ODDS.replace("締切時オッズ", "発売中止"))
    place_page(cfg, "beforeinfo", D1, 5, "<html><title>直前情報</title></html>")
    code, out = run(cfg, capsys)
    assert code == 0
    assert "中止レースのページを飛ばした: odds/20260115/04_05.html" in out
    assert "中止レースのページを飛ばした: beforeinfo/20260115/04_05.html" in out
    assert "中止レースのページ 2 件" in out
    assert {r["race_id"] for r in rows(cfg, "odds_win")} == {rid(D1, 3)}
    assert {r["race_id"] for r in rows(cfg, "before_info")} == {rid(D1, 3)}  # 05 は作らない

    # 中止でないレース・parse 前（races が無い）の日は通常のエラー
    place_page(cfg, "odds", D2, 5, ODDS.replace("締切時オッズ", "発売中止"))
    code, out = run(cfg, capsys, D2, D2)
    assert code == 1
    assert "2026-01-16 エラー 1 件" in out


def _before_exhibition_page() -> str:
    text = BEFORE
    for n in (2, 1, 3, 5, 4, 6):
        old = f'<span class="table1_boatImage1Number is-type{n}">{n}</span>'
        assert old in text
        text = text.replace(old, "")
    for t in ("6.70", "6.81", "6.75", "6.77", "6.90", "6.66"):
        old = f'<td rowspan="4">{t}</td>'
        assert old in text
        text = text.replace(old, '<td rowspan="4">&nbsp;</td>')
    return text


def test_canceled_race_before_exhibition_page_is_skipped(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(
        cfg,
        D1,
        [race(D1, 3), race(D1, 5, canceled=True)],
        [result(D1, r, b) for r in (3, 5) for b in range(1, 7)],
    )
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "beforeinfo", D1, 3)
    place_page(cfg, "beforeinfo", D1, 5, _before_exhibition_page())
    code, out = run(cfg, capsys)
    assert code == 0
    assert "中止レースのページを飛ばした: beforeinfo/20260115/04_05.html" in out
    assert "中止レースのページ 1 件" in out
    assert "展示の掲載が無い" in out  # 飛ばした理由は展示前の例外
    assert {r["race_id"] for r in rows(cfg, "before_info")} == {rid(D1, 3)}

    # 中止でないレース（parse 前で races が無い日）は通常のエラー
    place_page(cfg, "beforeinfo", D2, 5, _before_exhibition_page())
    code, out = run(cfg, capsys, D2, D2)
    assert code == 1
    assert "2026-01-16 エラー 1 件" in out

    # K に登録済みで canceled=False のレースに置いても、その日のエラー
    place_k(
        cfg,
        D2,
        [race(D2, 3), race(D2, 5)],
        [result(D2, r, b) for r in (3, 5) for b in range(1, 7)],
    )
    code, out = run(cfg, capsys, D2, D2)
    assert code == 1
    assert "2026-01-16 エラー 1 件" in out
    assert "中止レースのページを飛ばした" not in out


def test_canceled_race_good_page_is_kept(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(cfg, D1, [race(D1, 3, canceled=True)], [])
    place_page(cfg, "odds", D1, 3)
    assert run(cfg, capsys)[0] == 0
    assert len(rows(cfg, "odds_win")) == 6


def tabbed(text: str, label: str) -> str:
    tab = (
        '<ul class="tab2_tabs"><li class="is-active2"><span class="tab2_inner">'
        f"1月15日<span>{label}</span></span></li></ul>"
    )
    return text.replace("<body>", "<body>" + tab, 1)


UNREADABLE_ODDS = ODDS.replace('<p class="tab4_time">締切時オッズ</p>', "")
UNREADABLE_BEFORE = "<html><title>直前情報</title><body></body></html>"


def test_k_unpublished_canceled_day_pages_are_skipped(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(
        cfg,
        D1,
        [race(D1, 3), race(D1, 5, canceled=None)],
        [result(D1, r, b) for r in (3, 5) for b in range(1, 7)],
    )
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "beforeinfo", D1, 3)
    place_page(cfg, "odds", D1, 5, tabbed(UNREADABLE_ODDS, "中止"))
    place_page(cfg, "beforeinfo", D1, 5, tabbed(UNREADABLE_BEFORE, "中止"))
    code, out = run(cfg, capsys)
    assert code == 0
    assert "K 未登録・日付タブが中止のレースのページを飛ばした: odds/20260115/04_05.html" in out
    assert (
        "K 未登録・日付タブが中止のレースのページを飛ばした: beforeinfo/20260115/04_05.html" in out
    )
    assert "中止レースのページ 2 件" in out
    assert {r["race_id"] for r in rows(cfg, "odds_win")} == {rid(D1, 3)}
    assert {r["race_id"] for r in rows(cfg, "before_info")} == {
        rid(D1, 3)
    }  # 05 は k_proxy も作らない


def test_k_unpublished_not_canceled_tab_is_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(cfg, D1, [race(D1, 5, canceled=None)], [])
    place_page(cfg, "odds", D1, 5, tabbed(UNREADABLE_ODDS, "２日目"))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "2026-01-15 エラー 1 件" in out
    assert not out_file(cfg, "odds_win", D1).exists()


def test_k_false_canceled_tab_is_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(cfg, D1, [race(D1, 5, canceled=False)], [])
    place_page(cfg, "odds", D1, 5, tabbed(UNREADABLE_ODDS, "中止"))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "2026-01-15 エラー 1 件" in out
    assert not out_file(cfg, "odds_win", D1).exists()


def test_k_unpublished_undecodable_page_is_day_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_k(cfg, D1, [race(D1, 3, canceled=None)], [])
    p = place_page(cfg, "odds", D1, 3)
    p.write_bytes(tabbed(ODDS, "中止").encode("cp932", errors="replace"))
    code, out = run(cfg, capsys)
    assert code == 1
    assert "UTF-8 として読めない" in out
    assert "Traceback" not in out
    assert not out_file(cfg, "odds_win", D1).exists()


# ---------------------------------------------------------------- 走査


def test_scan_ignores_part_files(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    p = place_page(cfg, "odds", D1, 3)
    (p.parent / f"{p.name}.ab12cd.part").write_bytes(b"broken")  # pages.save_atomic の一時名
    (p.parent / "memo.txt").write_bytes(b"x")
    code, out = run(cfg, capsys)
    assert code == 0
    assert len(rows(cfg, "odds_win")) == 6


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("04_3.html", "旧名"),
        ("foo.html", "<jcd>_<rno 2 桁>.html ではない"),
        ("04_13.html", "レース番号 01〜12"),
        ("25_01.html", "場コード 01〜24"),
    ],
)
def test_legacy_name_is_error(tmp_path, capsys, name, reason):
    cfg = make_cfg(tmp_path)
    p = place_page(cfg, "odds", D1, 3)
    (p.parent / name).write_bytes(p.read_bytes())
    code, out = run(cfg, capsys)
    assert code == 1
    assert f"odds/20260115/{name}" in out
    assert reason in out
    assert not out_file(cfg, "odds_win", D1).exists()


def test_list_page_dates(tmp_path):
    cfg = make_cfg(tmp_path)
    assert list_page_dates(cfg.data_dir) == []
    base = cfg.data_dir / "raw" / "pages"
    for d in ("odds/20260115", "beforeinfo/20260117", "odds/2026011", "odds/20261340"):
        (base / d).mkdir(parents=True)
    (base / "odds" / "20260118").write_bytes(b"")  # ファイルは対象外
    k_day(cfg, D2)
    res = cfg.data_dir / "processed" / "results"
    (res / ".20260119.parquet.ab.tmp").write_bytes(b"")
    (res / "20260120.parquet.part").write_bytes(b"")
    assert list_page_dates(cfg.data_dir) == [D1, D2, dt.date(2026, 1, 17)]


def test_date_range_filter(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "odds", D2, 3)
    code, out = run(cfg, capsys, D2, None)
    assert code == 0
    assert "対象 1 日" in out
    assert {r["race_id"] for r in rows(cfg, "odds_win")} == {rid(D2, 3)}


# ---------------------------------------------------------------- 指紋


def _mtimes(cfg, date=D1):
    return {t: out_file(cfg, t, date).stat().st_mtime_ns for t in SCHEMAS}


def _setup_full_day(cfg):
    k_day(cfg, D1)
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "beforeinfo", D1, 3)


def test_skip_when_up_to_date(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    first = _mtimes(cfg)
    md = meta(cfg, "odds_win", D1)
    assert md[b"boatev.pageparse_version"] == pageparse.PAGEPARSE_VERSION.encode()
    assert md[b"boatev.kproxy_src"] == f"k=k1;v={parse.PARSE_VERSION}".encode()
    assert len(md[b"boatev.pages_sha256"]) == 64
    code, out = run(cfg, capsys)
    assert code == 0
    assert "2026-01-15 飛ばし" in out
    assert _mtimes(cfg) == first


def test_rerun_when_page_changes(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    place_page(cfg, "odds", D1, 3, ODDS.replace(">99.9<", ">88.8<"))
    code, out = run(cfg, capsys)
    assert code == 0 and "2026-01-15 書き出し" in out
    assert {r["boat"]: r["odds"] for r in rows(cfg, "odds_win")}[6] == 88.8


def test_rerun_when_page_added_or_mtime_only(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    # mtime だけ変わっても中身が同じなら飛ばす（fetched_at は指紋に入れない）
    p = page_path(cfg.data_dir, "odds", JCD, 3, D1)
    os.utime(p, (1_700_000_000, 1_700_000_000))
    assert "飛ばし" in run(cfg, capsys)[1]
    place_page(cfg, "odds", D1, 1)
    assert "書き出し odds_win 12" in run(cfg, capsys)[1]


def test_rerun_when_k_changes(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    k_day(cfg, D1, rnos=(1, 2, 3), k_sha="k2")
    code, out = run(cfg, capsys)
    assert code == 0 and "2026-01-15 書き出し" in out
    assert "k_proxy 12" in out
    assert meta(cfg, "before_info", D1)[b"boatev.kproxy_src"].startswith(b"k=k2;")


def test_rerun_when_version_changes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    monkeypatch.setattr(pageparse, "PAGEPARSE_VERSION", "next")
    code, out = run(cfg, capsys)
    assert code == 0 and "2026-01-15 書き出し" in out
    assert meta(cfg, "odds_win", D1)[b"boatev.pageparse_version"] == b"next"


def test_rerun_when_one_output_is_missing(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    out_file(cfg, "before_info", D1).unlink()
    assert "2026-01-15 書き出し" in run(cfg, capsys)[1]
    assert out_file(cfg, "before_info", D1).is_file()


def test_force_rewrites(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    _setup_full_day(cfg)
    assert run(cfg, capsys)[0] == 0
    code, out = run(cfg, capsys, force=True)
    assert code == 0 and "2026-01-15 書き出し" in out


# ---------------------------------------------------------------- 読み出し


def test_read_processed_page_tables(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    assert rows(cfg, "odds_win") == [] and rows(cfg, "before_info") == []
    _setup_full_day(cfg)
    place_page(cfg, "odds", D2, 3)
    assert run(cfg, capsys)[0] == 0
    # 一時ファイルの残りは読まない
    (cfg.data_dir / "processed" / "odds_win" / ".20260117.parquet.ab.tmp").write_bytes(b"x")
    got = rows(cfg, "odds_win")
    assert [r["race_id"] for r in got] == [rid(D1, 3)] * 6 + [rid(D2, 3)] * 6
    assert len(rows(cfg, "before_info")) == 12  # D1: page 6 + k_proxy 6、D2: 0
    # 既存のテーブルも従来どおり読める
    assert len(rows(cfg, "results")) == 12
    with pytest.raises(ValueError):
        read_processed(cfg.data_dir, "nope")


def test_read_processed_schema_roundtrip(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    for t in SCHEMAS:
        assert read_processed(cfg.data_dir, t).schema.equals(SCHEMAS[t])  # 0 件
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "beforeinfo", D1, 3)
    k_day(cfg, D2)  # D2 の odds_win は 0 行のファイル
    assert run(cfg, capsys)[0] == 0
    for t in SCHEMAS:
        assert read_processed(cfg.data_dir, t).schema.equals(SCHEMAS[t])
    one = pq.read_table(out_file(cfg, "odds_win", D2)).replace_schema_metadata(None)
    assert one.num_rows == 0 and one.schema.equals(SCHEMAS["odds_win"])


# ---------------------------------------------------------------- 終了コード


def test_run_pageparse_exit_codes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    assert run(cfg, capsys)[0] == 0  # 対象なし
    place_page(cfg, "odds", D1, 3)
    place_page(cfg, "odds", D2, 3)
    assert run(cfg, capsys)[0] == 0
    place_page(cfg, "odds", D2, 3, "<html>broken</html>")
    code, out = run(cfg, capsys)
    assert code == 1
    assert "エラー 1 日" in out

    orig = pageparse._process_day

    def interrupt_on_d2(c, date, force):
        if date == D2:
            raise KeyboardInterrupt
        return orig(c, date, force)

    monkeypatch.setattr(pageparse, "_process_day", interrupt_on_d2)
    code, out = run(cfg, capsys, force=True)
    assert code == 130
    assert "再実行" in out
    with pytest.raises(ValueError):
        run_pageparse(cfg, D2, D1)


def test_keyboard_interrupt_while_writing_leaves_nothing(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_page(cfg, "odds", D1, 3)
    orig = pq.write_table
    n = {"calls": 0}

    def interrupt_second(table, where, *a, **k):
        n["calls"] += 1
        if n["calls"] == 2:
            raise KeyboardInterrupt
        return orig(table, where, *a, **k)

    monkeypatch.setattr(parse.pq, "write_table", interrupt_second)
    assert run(cfg, capsys)[0] == 130
    processed = cfg.data_dir / "processed"
    assert not processed.exists() or [p for p in processed.rglob("*") if p.is_file()] == []
    monkeypatch.setattr(parse.pq, "write_table", orig)
    assert run(cfg, capsys)[0] == 0
    assert len(rows(cfg, "odds_win")) == 6
