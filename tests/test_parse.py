import dataclasses
import datetime as dt
import re
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from boatev import parse
from boatev.config import load_config
from boatev.fetch import fetch_lock
from boatev.lzh import ExtractError, extracted_txt, lzh_path
from boatev.parse import SCHEMAS, list_dates, read_processed, run_parse
from boatev.parse_b import VENUES

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "parse"
D1 = dt.date(2026, 1, 15)  # 合成フィクスチャの日付
D2 = dt.date(2026, 1, 16)
D3 = dt.date(2026, 1, 17)

B_BYTES = (FIXTURES / "B260115.TXT").read_bytes()
K_BYTES = (FIXTURES / "K260115.TXT").read_bytes()


def make_cfg(tmp_path: Path, sevenzip: Path = Path("unused-7z")):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(cfg, role="exec", data_dir=tmp_path / "data", sevenzip=sevenzip)


def fixture_bytes(kind: str, date: dt.date) -> bytes:
    """合成フィクスチャを別の日に使うため、K の日付行だけ書き換える（B は日付を持たない）。"""
    if kind == "B":
        return B_BYTES
    new = f"{date.year}/{date.month:>2}/{date.day:>2}".encode("ascii")
    out = K_BYTES.replace(b"2026/ 1/15", new)
    assert out.count(new) == K_BYTES.count(b"2026/ 1/15") > 0
    return out


def txt_path(cfg, kind: str, date: dt.date) -> Path:
    return lzh_path(cfg.data_dir, kind, date).with_name(f"{kind}{date:%y%m%d}.TXT")


def place_txt(cfg, kind: str, date: dt.date, data: bytes | None = None) -> Path:
    p = txt_path(cfg, kind, date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(fixture_bytes(kind, date) if data is None else data)
    return p


def place_lzh(cfg, kind: str, date: dt.date) -> Path:
    p = lzh_path(cfg.data_dir, kind, date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\x20\x00-lh5-dummy")
    return p


def place_day(cfg, date: dt.date, kinds: str = "BK") -> None:
    for kind in kinds:
        place_txt(cfg, kind, date)


def run(cfg, capsys, start=None, end=None, **kw) -> tuple[int, str]:
    capsys.readouterr()
    code = run_parse(cfg, start, end, **kw)
    return code, capsys.readouterr().out


def rows(cfg, table: str) -> list[dict]:
    return read_processed(cfg.data_dir, table).to_pylist()


def processed_files(cfg) -> list[Path]:
    return sorted((cfg.data_dir / "processed").rglob("*")) if cfg.data_dir.exists() else []


@pytest.fixture
def fake_extract(monkeypatch):
    """7z を呼ばない。LZH と同じフォルダにフィクスチャの TXT を置き、呼び出しを記録する。"""
    calls: list[tuple[Path, Path]] = []

    def fake(sevenzip, lzh_file, out_dir):
        calls.append((lzh_file, out_dir))
        kind = lzh_file.name[0].upper()
        date = dt.datetime.strptime(lzh_file.name[1:7], "%y%m%d").date()
        p = Path(out_dir) / f"{kind}{date:%y%m%d}.TXT"
        p.write_bytes(fixture_bytes(kind, date))
        return [p]

    fake.calls = calls
    monkeypatch.setattr(parse, "extract_lzh", fake)
    return fake


def block_txt_reads(monkeypatch, root: Path):
    """root 配下の *.TXT を読み用に開くと PermissionError にする。state の名前だけが対象。"""
    state = {"B260115.TXT", "K260115.TXT"}
    orig_open = Path.open

    def guarded(self, mode="r", *a, **k):
        if self.name in state and mode.startswith("r") and root in self.parents:
            raise PermissionError(13, "Permission denied", str(self))
        return orig_open(self, mode, *a, **k)

    monkeypatch.setattr(Path, "open", guarded)
    return state


# ---- 書き出しと読み戻し -------------------------------------------------------------


def test_writes_parquet_tables(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    code, out = run(cfg, capsys)
    assert code == 0
    assert "書き出し 1" in out
    counts = {"races": 24, "entries": 144, "results": 66, "payouts": 114}
    for table, n in counts.items():
        t = read_processed(cfg.data_dir, table)
        assert t.schema.equals(SCHEMAS[table]), table
        assert t.num_rows == n, table
        assert (cfg.data_dir / "processed" / table / "20260115.parquet").is_file()
    races = rows(cfg, "races")
    assert len({r["race_id"] for r in races}) == 24
    r = next(r for r in races if r["race_id"] == "202601150401")
    assert r["date"] == D1
    assert r["venue"] == "平和島"
    assert r["close_time"] == dt.time(10, 45)
    assert r["grade"] is None
    assert r["canceled"] is False
    assert (r["weather"], r["wind_speed"], r["wave"]) == ("晴", 2, 1)
    assert next(r for r in races if r["race_id"] == "202601150408")["canceled"] is True
    entries = rows(cfg, "entries")
    assert len({(e["race_id"], e["boat"]) for e in entries}) == 144
    results = rows(cfg, "results")
    assert len({(e["race_id"], e["boat"]) for e in results}) == 66
    pays = rows(cfg, "payouts")
    assert len({(p["race_id"], p["bet_type"], p["combo"]) for p in pays}) == 114
    win = next(p for p in pays if p["bet_type"] == "win")
    assert win["popularity"] is None


def test_race_id_format(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    place_day(cfg, D2)
    assert run(cfg, capsys)[0] == 0
    for table in SCHEMAS:
        for r in rows(cfg, table):
            assert re.fullmatch(r"\d{12}", r["race_id"]), (table, r["race_id"])
    for r in rows(cfg, "races"):
        assert r["race_id"] == f"{r['date']:%Y%m%d}{r['jcd']}{r['rno']:02d}"
    assert {r["date"] for r in rows(cfg, "races")} == {D1, D2}
    assert read_processed(cfg.data_dir, "races").num_rows == 48


def test_read_processed_empty(tmp_path):
    for table, schema in SCHEMAS.items():
        t = read_processed(tmp_path / "none", table)
        assert t.num_rows == 0
        assert t.schema.equals(schema)
    with pytest.raises(ValueError):
        read_processed(tmp_path, "nope")


def test_read_processed_ignores_leftovers(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    place_day(cfg, D2)
    assert run(cfg, capsys)[0] == 0
    d = cfg.data_dir / "processed" / "races"
    (d / ".20261208.parquet.xxx.tmp").write_bytes(b"not parquet")
    (d / "20261209.parquet.abcd.part").write_bytes(b"not parquet")
    assert read_processed(cfg.data_dir, "races").num_rows == 48
    # pyarrow のディレクトリ読みも、`.` 始まりの一時ファイルは拾わない
    (d / "20261209.parquet.abcd.part").unlink()
    assert pq.read_table(d).num_rows == 48


def _three_days(tmp_path, capsys):
    """races を 3 日分作り、余計なファイルも置く。extra と無効日付は 1 行ずつ。"""
    cfg = make_cfg(tmp_path)
    for d in (D1, D2, D3):
        place_day(cfg, d)
    assert run(cfg, capsys)[0] == 0
    d = cfg.data_dir / "processed" / "races"
    one = read_processed(cfg.data_dir, "races").slice(0, 1)
    # 読まれたら見分けられるよう、race_id を日付と無関係な値にする
    i = one.schema.get_field_index("race_id")
    one = one.set_column(i, "race_id", pa.array(["000000000000"]))
    pq.write_table(one, d / "extra.parquet")
    pq.write_table(one, d / "20261340.parquet")
    (d / ".20260115.parquet.xxx.tmp").write_bytes(b"not parquet")
    (d / "20260116.parquet.abcd.part").write_bytes(b"not parquet")
    return cfg


def test_read_processed_date_range(tmp_path, capsys):
    cfg = _three_days(tmp_path, capsys)
    dd = cfg.data_dir

    def dates(t):
        return [r["date"] for r in t.to_pylist()]

    every = read_processed(dd, "races")  # 引数なしは日付でない名前も読む
    assert every.num_rows == 72 + 2
    base = [r for r in every.to_pylist() if r["race_id"] != "000000000000"]
    assert len(base) == 72
    # 日付でない名前を除いた全読みを date 列で絞った結果と、両端指定が一致する
    both = read_processed(dd, "races", start=D1, end=D2)
    assert both.num_rows == 48
    assert both.to_pylist() == [r for r in base if D1 <= r["date"] <= D2]
    assert set(dates(both)) == {D1, D2}
    assert read_processed(dd, "races", start=D1, end=D3).num_rows == 72
    # 片方だけ：extra・無効な日付は読まない
    assert set(dates(read_processed(dd, "races", start=D2))) == {D2, D3}
    assert dates(read_processed(dd, "races", start=D2)) == [D2] * 24 + [D3] * 24
    assert dates(read_processed(dd, "races", end=D2)) == [D1] * 24 + [D2] * 24
    assert read_processed(dd, "races", start=D2).num_rows == 48
    assert set(dates(read_processed(dd, "races", end=D2))) == {D1, D2}
    assert read_processed(dd, "races", end=D2).num_rows == 48
    assert read_processed(dd, "races", start=D1).num_rows == 72
    one = read_processed(dd, "races", start=D2, end=D2)
    assert set(dates(one)) == {D2}
    assert one.num_rows == 24
    # ファイルの無い範囲
    none = read_processed(dd, "races", start=dt.date(2025, 1, 1), end=dt.date(2025, 1, 5))
    assert none.num_rows == 0
    assert none.schema.equals(SCHEMAS["races"])
    assert read_processed(dd, "races", start=dt.date(2030, 1, 1)).num_rows == 0


def test_read_processed_bad_range(tmp_path):
    with pytest.raises(ValueError):
        read_processed(tmp_path, "races", start=D2, end=D1)


def test_read_processed_columns(tmp_path, capsys):
    cfg = _three_days(tmp_path, capsys)
    t = read_processed(cfg.data_dir, "races", start=D1, end=D2, columns=["rno", "date"])
    assert t.column_names == ["rno", "date"]
    assert t.num_rows == 48
    e = read_processed(tmp_path / "none", "races", columns=["rno", "date"])
    assert e.num_rows == 0
    assert e.column_names == ["rno", "date"]
    for kw in ({}, {"start": D1, "end": D2}):
        with pytest.raises(ValueError):
            read_processed(cfg.data_dir, "races", columns=["rno", "nope"], **kw)
    with pytest.raises(ValueError):
        read_processed(tmp_path / "none", "races", columns=["nope"])


def test_read_processed_missing_column_in_file(tmp_path, capsys):
    cfg = _three_days(tmp_path, capsys)
    p = cfg.data_dir / "processed" / "races" / f"{D2:%Y%m%d}.parquet"
    t = pq.read_table(p)
    pq.write_table(t.drop_columns(["rno"]), p)
    with pytest.raises(pa.ArrowException):
        read_processed(cfg.data_dir, "races", start=D1, end=D3, columns=["rno"])


def test_read_processed_bounded_does_not_scan(tmp_path, capsys, monkeypatch):
    cfg = _three_days(tmp_path, capsys)

    def boom(*a, **k):
        raise AssertionError("ディレクトリを走査した")

    monkeypatch.setattr(Path, "glob", boom)
    monkeypatch.setattr(Path, "iterdir", boom)
    monkeypatch.setattr(parse.os, "scandir", boom)
    monkeypatch.setattr(parse.os, "listdir", boom)
    t = read_processed(cfg.data_dir, "races", start=D1, end=D2)
    assert t.num_rows == 48
    assert {r["date"] for r in t.to_pylist()} == {D1, D2}


# ---- 走査 -----------------------------------------------------------------------


def test_scan_ignores_junk(tmp_path):
    cfg = make_cfg(tmp_path)
    raw = cfg.data_dir / "raw"
    place_txt(cfg, "B", dt.date(2026, 12, 8), b"x")  # 拾う
    month = raw / "B" / "202612"
    (month / ".extract-abcd").mkdir()
    (month / ".extract-abcd" / "B261209.TXT").write_bytes(b"x")
    (month / "B261208.TXT.abc.part").write_bytes(b"x")
    (month / ".b261208.lzh.xxx.part").write_bytes(b"x")
    (month / "B261332.TXT").write_bytes(b"x")  # 存在しない日付
    (month / "B261107.TXT").write_bytes(b"x")  # 月ディレクトリと食い違う
    (month / "K261210.TXT").write_bytes(b"x")  # 種別がディレクトリと違う
    (raw / "K" / "202612").mkdir(parents=True)
    (raw / "K" / "202612" / "k261107.lzh").write_bytes(b"x")
    (raw / "K" / "notamonth").mkdir()
    (raw / "K" / "notamonth" / "K261208.TXT").write_bytes(b"x")
    (raw / "precheck").mkdir()
    (raw / "precheck" / "B261201.json").write_bytes(b"{}")
    (raw / ".locks").mkdir()
    (raw / ".locks" / "lzh.lock").write_bytes(b"")
    (raw / "pages" / "odds" / "202612").mkdir(parents=True)
    (raw / "pages" / "odds" / "202612" / "B261202.TXT").write_bytes(b"x")
    assert list_dates(cfg.data_dir) == [dt.date(2026, 12, 8)]


def test_scan_includes_lzh_only_days(tmp_path):
    cfg = make_cfg(tmp_path)
    place_lzh(cfg, "B", dt.date(2026, 12, 9))  # B の LZH だけ
    place_lzh(cfg, "K", dt.date(2026, 12, 10))  # K の LZH だけ
    place_lzh(cfg, "B", dt.date(2026, 12, 11))  # B・K とも LZH だけ
    place_lzh(cfg, "K", dt.date(2026, 12, 11))
    place_txt(cfg, "B", dt.date(2026, 12, 12), b"x")
    p = lzh_path(cfg.data_dir, "K", dt.date(2026, 12, 13))
    p.write_bytes(b"x")
    p.rename(p.with_name("K261213.LZH"))  # 大文字の拡張子
    assert list_dates(cfg.data_dir) == [dt.date(2026, 12, d) for d in (9, 10, 11, 12, 13)]


def test_scan_empty_data_dir(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    assert list_dates(cfg.data_dir) == []
    code, out = run(cfg, capsys)
    assert code == 0
    assert "対象 0 日" in out


def test_date_range_filter(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    for d in (D1, D2, D3):
        place_day(cfg, d)
    assert run(cfg, capsys, D2, D2)[0] == 0
    assert [p.name for p in (cfg.data_dir / "processed" / "races").glob("*.parquet")] == [
        "20260116.parquet"
    ]
    assert run(cfg, capsys, D2)[0] == 0  # 開始だけ：D2 は飛ばし、D3 を書く
    assert sorted(p.name for p in (cfg.data_dir / "processed" / "races").glob("*.parquet")) == [
        "20260116.parquet",
        "20260117.parquet",
    ]
    with pytest.raises(ValueError):
        run_parse(cfg, D3, D1)


# ---- 解凍 -----------------------------------------------------------------------


def test_extracts_when_txt_missing(tmp_path, capsys, fake_extract):
    cfg = make_cfg(tmp_path, sevenzip=Path("my-7z"))
    place_lzh(cfg, "B", D1)
    place_lzh(cfg, "K", D1)
    assert extracted_txt(cfg.data_dir, "B", D1) is None
    code, out = run(cfg, capsys)
    assert code == 0
    assert sorted(c[0].name for c in fake_extract.calls) == ["b260115.lzh", "k260115.lzh"]
    assert all(c[1] == c[0].parent for c in fake_extract.calls)
    assert extracted_txt(cfg.data_dir, "B", D1) is not None
    assert "B:解凍 K:解凍" in out
    assert len(rows(cfg, "races")) == 24
    # 2 回目は TXT があるので解凍しない
    fake_extract.calls.clear()
    assert run(cfg, capsys)[0] == 0
    assert fake_extract.calls == []


def test_extracts_when_txt_unreadable(tmp_path, capsys, monkeypatch, fake_extract):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    place_lzh(cfg, "B", D1)
    place_lzh(cfg, "K", D1)
    state = block_txt_reads(monkeypatch, cfg.data_dir)

    def extract_and_unblock(sevenzip, lzh_file, out_dir):
        state.discard(f"{lzh_file.name[0].upper()}{lzh_file.name[1:7]}.TXT")  # 解凍し直せば読める
        return fake_extract(sevenzip, lzh_file, out_dir)

    monkeypatch.setattr(parse, "extract_lzh", extract_and_unblock)
    code, out = run(cfg, capsys)
    assert code == 0
    assert len(fake_extract.calls) == 2
    assert "B:解凍 K:解凍" in out
    assert len(rows(cfg, "results")) == 66


def test_unreadable_txt_without_lzh_is_error(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    before = {p: p.read_bytes() for p in processed_files(cfg) if p.is_file()}
    assert len(before) == 4
    block_txt_reads(monkeypatch, cfg.data_dir)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "昇格した端末" in out
    assert "K260115.TXT" in out or "B260115.TXT" in out
    after = {p: p.read_bytes() for p in processed_files(cfg) if p.is_file()}
    assert after == before  # 0 行で上書きしない


def test_lzh_only_day_without_sevenzip_is_error(tmp_path, capsys):
    cfg = make_cfg(tmp_path, sevenzip=Path("no-such-7z-for-test"))
    place_lzh(cfg, "B", D1)
    place_lzh(cfg, "K", D1)
    place_day(cfg, D2)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "7-Zip" in out
    assert not list((cfg.data_dir / "processed").rglob("20260115*"))
    assert (cfg.data_dir / "processed" / "races" / "20260116.parquet").is_file()


def test_extract_oserror_is_error(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_lzh(cfg, "B", D1)
    place_lzh(cfg, "K", D1)
    place_day(cfg, D2)

    def boom(sevenzip, lzh_file, out_dir):
        raise PermissionError(13, "Permission denied", str(lzh_file))

    monkeypatch.setattr(parse, "extract_lzh", boom)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "2026-01-15" in out
    assert not list((cfg.data_dir / "processed").rglob("20260115*"))
    assert (cfg.data_dir / "processed" / "races" / "20260116.parquet").is_file()


def test_extract_error_is_error(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_lzh(cfg, "B", D1)

    def boom(sevenzip, lzh_file, out_dir):
        raise ExtractError("7z が終了コード 2")

    monkeypatch.setattr(parse, "extract_lzh", boom)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "7z が終了コード 2" in out


def test_extract_lock_busy_is_error(tmp_path, capsys, fake_extract):
    cfg = make_cfg(tmp_path)
    place_lzh(cfg, "B", D1)
    place_lzh(cfg, "K", D1)
    place_day(cfg, D2)
    with fetch_lock(cfg.data_dir, "lzh"):  # download 実行中の相当
        code, out = run(cfg, capsys)
    assert code == 1
    assert "download の実行中" in out
    assert fake_extract.calls == []
    assert not list((cfg.data_dir / "processed").rglob("20260115*"))
    assert (cfg.data_dir / "processed" / "races" / "20260116.parquet").is_file()


def test_lock_not_needed_when_txt_present(tmp_path, capsys, fake_extract):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    with fetch_lock(cfg.data_dir, "lzh"):
        assert run(cfg, capsys)[0] == 0
    assert fake_extract.calls == []


def test_no_txt_no_lzh_kind_is_absent(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_txt(cfg, "B", D1)  # K は TXT も LZH も無い
    code, out = run(cfg, capsys)
    assert code == 0
    assert "K:なし" in out
    assert len(rows(cfg, "races")) == 24


# ---- 指紋と飛ばし ---------------------------------------------------------------


def test_skip_when_unchanged(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    files = [p for p in processed_files(cfg) if p.is_file()]
    mtimes = {p: p.stat().st_mtime_ns for p in files}
    code, out = run(cfg, capsys)
    assert code == 0
    assert "書き出し 0 / 飛ばし 1" in out
    assert {p: p.stat().st_mtime_ns for p in files} == mtimes


def test_reparse_when_source_changes(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    place_txt(cfg, "K", D1, fixture_bytes("K", D1) + b"\r\n")
    code, out = run(cfg, capsys)
    assert code == 0
    assert "書き出し 1 / 飛ばし 0" in out


def test_reparse_when_one_output_is_missing(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    (cfg.data_dir / "processed" / "payouts" / "20260115.parquet").unlink()
    assert "書き出し 1" in run(cfg, capsys)[1]
    assert len(rows(cfg, "payouts")) == 114


def test_reparse_when_version_changes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    monkeypatch.setattr(parse, "PARSE_VERSION", "next")
    code, out = run(cfg, capsys)
    assert code == 0
    assert "書き出し 1 / 飛ばし 0" in out
    md = pq.read_schema(cfg.data_dir / "processed" / "races" / "20260115.parquet").metadata
    assert md[b"boatev.parse_version"] == b"next"


def test_force(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    assert run(cfg, capsys)[0] == 0
    code, out = run(cfg, capsys, force=True)
    assert code == 0
    assert "書き出し 1 / 飛ばし 0" in out


def test_fingerprint_in_metadata(tmp_path, capsys):
    assert parse.PARSE_VERSION == "3"
    cfg = make_cfg(tmp_path)
    place_txt(cfg, "B", D1)
    assert run(cfg, capsys)[0] == 0
    md = pq.read_schema(cfg.data_dir / "processed" / "entries" / "20260115.parquet").metadata
    assert md[b"boatev.b_sha256"] == parse._sha(B_BYTES).encode()
    assert md[b"boatev.k_sha256"] == b"none"
    assert md[b"boatev.parse_version"] == b"3"


def test_run_parse_writes_inferred_grade_and_k_only_null(tmp_path, capsys):
    assert parse.PARSE_VERSION == "3"
    cfg = make_cfg(tmp_path)
    src_04 = "架空杯争奪戦".encode("cp932")
    src_20 = "テスト記念　特別選抜競走".encode("cp932")
    assert src_04 in B_BYTES and src_20 in B_BYTES
    b_graded = B_BYTES.replace(
        src_04,
        "開設71周年記念 海響王決定戦".encode("cp932"),
    ).replace(
        src_20,
        "スカパー!・JLC杯ルーキーシリーズ第23戦".encode("cp932"),
    )
    place_txt(cfg, "B", D1, b_graded)
    place_txt(cfg, "K", D1)
    place_txt(cfg, "K", D2)  # K のみの日
    assert run(cfg, capsys)[0] == 0

    d1_races = read_processed(cfg.data_dir, "races", start=D1, end=D1).to_pylist()
    assert len(d1_races) == 24
    assert {r["grade"] for r in d1_races if r["jcd"] == "04"} == {"G1"}
    assert {r["grade"] for r in d1_races if r["jcd"] == "20"} == {"一般"}

    d2_races = read_processed(cfg.data_dir, "races", start=D2, end=D2).to_pylist()
    assert len(d2_races) == 24
    assert all(r["grade"] is None and r["event_name"] is None for r in d2_races)


def test_reparse_overwrites(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_txt(cfg, "B", D1)
    assert run(cfg, capsys)[0] == 0
    assert len(rows(cfg, "results")) == 0
    place_txt(cfg, "K", D1)
    assert run(cfg, capsys)[0] == 0
    assert len(rows(cfg, "results")) == 66
    assert len(rows(cfg, "races")) == 24  # 重複しない
    assert Counter(r["canceled"] for r in rows(cfg, "races")) == {False: 11, True: 13}


# ---- B だけ・K だけの日 ----------------------------------------------------------------


def test_b_only_day(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_txt(cfg, "B", D1)
    assert run(cfg, capsys)[0] == 0
    races = rows(cfg, "races")
    assert len(races) == 24
    assert all(r["canceled"] is None and r["weather"] is None for r in races)
    assert all(r["close_time"] is not None and r["event_name"] for r in races)
    assert len(rows(cfg, "entries")) == 144
    assert len(rows(cfg, "results")) == 0
    assert len(rows(cfg, "payouts")) == 0
    assert (cfg.data_dir / "processed" / "results" / "20260115.parquet").is_file()


def test_k_only_day(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_txt(cfg, "K", D1)
    assert run(cfg, capsys)[0] == 0
    races = rows(cfg, "races")
    assert len(races) == 24
    assert all(r["close_time"] is None and r["event_name"] is None for r in races)
    assert all(r["grade"] is None and r["date"] == D1 for r in races)
    assert Counter(r["canceled"] for r in races) == {False: 11, True: 13}
    r8 = next(r for r in races if r["race_id"] == "202601150408")
    assert r8["canceled"] is True
    assert (r8["race_name"], r8["distance"], r8["weather"]) == (None, None, None)
    assert r8["venue"] == "平和島"
    r1 = next(r for r in races if r["race_id"] == "202601150401")
    assert (r1["race_name"], r1["distance"], r1["weather"]) == ("一般戦", 1800, "晴")
    assert len(rows(cfg, "entries")) == 0
    assert len(rows(cfg, "results")) == 66
    assert len(rows(cfg, "payouts")) == 114


def _unpublished_block(kind: str, jcd: str) -> str:
    """「データ未登録」の表示だけの場ブロック（実データの形。場名の字間は全角スペース）。"""
    name = VENUES[jcd]
    notice = (
        "この場のデータ更新は、いましばらくお待ちください。"
        if kind == "B"
        else "データは、この場の全レース終了後に登録されます。"
    )
    lines = [f"{jcd}{kind}BGN", "", "", f"ボートレース{name[0]}　{name[1:]}", notice, "", ""]
    return "\r\n".join([*lines, f"{jcd}{kind}END", ""])


def unpublished_bytes(kind: str, date: dt.date, *, add=(), replace=()) -> bytes:
    """合成フィクスチャに未登録の場ブロックを足す（add）、既存の場ブロックと入れ替える（replace）。"""
    text = fixture_bytes(kind, date).decode("cp932")
    for jcd in replace:
        text, n = re.subn(
            rf"{jcd}{kind}BGN\r\n.*?{jcd}{kind}END\r\n",
            lambda _m, jcd=jcd: _unpublished_block(kind, jcd),
            text,
            flags=re.DOTALL,
        )
        assert n == 1
    final = f"FINAL{kind}"
    assert text.count(final) == 1
    head, tail = text.split(final)
    text = head + "".join(_unpublished_block(kind, j) for j in add) + final + tail
    return text.encode("cp932")


def test_run_parse_reports_unpublished_venues(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    # D1：B だけ 17 宮島、K だけ 13 尼崎が未登録（別々の場）
    place_txt(cfg, "B", D1, unpublished_bytes("B", D1, add=["17"]))
    place_txt(cfg, "K", D1, unpublished_bytes("K", D1, add=["13"]))
    # D2：B・K とも 17 が未登録、K だけ 20 若松（B には番組表がある）も未登録
    place_txt(cfg, "B", D2, unpublished_bytes("B", D2, add=["17"]))
    place_txt(cfg, "K", D2, unpublished_bytes("K", D2, add=["17"], replace=["20"]))
    # D3：未登録なし（警告の行が出ない）
    place_day(cfg, D3)
    code, out = run(cfg, capsys)
    assert code == 0
    lines = out.splitlines()
    warn1 = "  警告：データ未登録の場（その場の行は作らない） B: 17 宮島 / K: 13 尼崎"
    warn2 = "  警告：データ未登録の場（その場の行は作らない） B: 17 宮島 / K: 17 宮島 20 若松"
    i1 = next(i for i, ln in enumerate(lines) if ln.startswith("2026-01-15"))
    assert "書き出し" in lines[i1] and lines[i1 + 1] == warn1
    i2 = next(i for i, ln in enumerate(lines) if ln.startswith("2026-01-16"))
    assert lines[i2 + 1] == warn2
    i3 = next(i for i, ln in enumerate(lines) if ln.startswith("2026-01-17"))
    assert not lines[i3 + 1].startswith("  警告")
    assert sum("警告：データ未登録の場" in ln for ln in lines) == 2
    # 最後の集計行の次に場日の数（D1 で 17・13 の 2 場日、D2 で 17・20 の 2 場日）
    k = next(i for i, ln in enumerate(lines) if ln.startswith("対象 3 日"))
    assert lines[k + 1] == "データ未登録の場 4 場日（上の警告。その場の行は作っていない）"
    # D1：B の 17・K の 13 はどちらの表にも行が無い。他の場は通常どおり
    for table, n in (("races", 24), ("entries", 144), ("results", 66), ("payouts", 114)):
        got = [r for r in rows(cfg, table) if r["race_id"][:8] == "20260115"]
        assert len(got) == n
        assert not [r for r in got if r["race_id"][8:10] in ("17",)]
    # D2：B にある 20 は K だけ未登録。races・entries は B の値で K の列は null、結果と払戻は無い
    races20 = [r for r in rows(cfg, "races") if r["race_id"][:10] == "2026011620"]
    assert len(races20) == 12
    assert all(r["canceled"] is None and r["weather"] is None for r in races20)
    assert all(r["close_time"] is not None and r["event_name"] for r in races20)
    assert len([e for e in rows(cfg, "entries") if e["race_id"][:10] == "2026011620"]) == 72
    assert not [r for r in rows(cfg, "results") if r["race_id"][:10] == "2026011620"]
    assert not [r for r in rows(cfg, "payouts") if r["race_id"][:10] == "2026011620"]
    assert not [r for r in rows(cfg, "races") if r["race_id"][:10] == "2026011617"]
    # 同じ raw での 2 回目は飛ばしで、警告も場日の行も出ない（書き出した実行でだけ出る）
    code, out = run(cfg, capsys)
    assert code == 0
    assert "書き出し 0 / 飛ばし 3" in out
    assert "データ未登録" not in out


def test_parse_version_is_3():
    assert parse.PARSE_VERSION == "3"


# ---- エラーの単位 ---------------------------------------------------------------------


def test_error_day_writes_nothing_and_continues(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    place_day(cfg, D2)
    assert run(cfg, capsys)[0] == 0
    before = {p: p.read_bytes() for p in processed_files(cfg) if p.is_file()}
    broken = fixture_bytes("K", D2).replace(b"FINALK", b"")
    place_txt(cfg, "K", D2, broken)
    place_day(cfg, D3)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "エラー 1 件" in out
    assert "K260116.TXT" in out
    for p, data in before.items():
        assert p.read_bytes() == data  # エラーの日も他の日の既存出力もそのまま
    assert (cfg.data_dir / "processed" / "races" / "20260117.parquet").is_file()
    assert not [p for p in processed_files(cfg) if p.name.startswith(".")]


def test_duplicate_keys_are_error(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    orig = parse.parse_b

    def doubled(text, date):
        res = orig(text, date)
        res.entries.append(dict(res.entries[0]))
        return res

    monkeypatch.setattr(parse, "parse_b", doubled)
    code, out = run(cfg, capsys)
    assert code == 1
    assert "entries" in out
    assert processed_files(cfg) == []


@pytest.mark.parametrize(
    ("table", "keys"),
    [
        ("races", ("race_id",)),
        ("results", ("race_id", "boat")),
        ("payouts", ("race_id", "bet_type", "combo")),
    ],
)
def test_check_unique(table, keys):
    row = {"race_id": "x", "boat": 1, "bet_type": "win", "combo": "1"}
    parse._check_unique([row], keys, table)
    with pytest.raises(parse._DayError):
        parse._check_unique([row, dict(row)], keys, table)


def test_run_parse_exit_codes(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    assert run(cfg, capsys)[0] == 0  # 対象なし
    for d in (D1, D2):
        place_day(cfg, d)
    assert run(cfg, capsys)[0] == 0
    place_txt(cfg, "B", D2, b"STARTB\r\n")  # 壊す
    assert run(cfg, capsys)[0] == 1

    orig = parse._process_day

    def interrupt_on_d2(c, date, force):
        if date == D2:
            raise KeyboardInterrupt
        return orig(c, date, force)

    monkeypatch.setattr(parse, "_process_day", interrupt_on_d2)
    code, out = run(cfg, capsys, force=True)
    assert code == 130
    assert "再実行" in out


def test_keyboard_interrupt_while_writing_leaves_nothing(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    place_day(cfg, D1)
    orig = pq.write_table
    n = {"calls": 0}

    def interrupt_third(table, where, *a, **k):
        n["calls"] += 1
        if n["calls"] == 3:
            raise KeyboardInterrupt
        return orig(table, where, *a, **k)

    monkeypatch.setattr(parse.pq, "write_table", interrupt_third)
    assert run(cfg, capsys)[0] == 130
    assert [p for p in processed_files(cfg) if p.is_file()] == []
    monkeypatch.setattr(parse.pq, "write_table", orig)
    assert run(cfg, capsys)[0] == 0
    assert len(rows(cfg, "races")) == 24


def test_schema_has_expected_columns():
    assert SCHEMAS["races"].names == [
        "race_id",
        "date",
        "jcd",
        "venue",
        "rno",
        "race_name",
        "grade",
        "event_name",
        "distance",
        "close_time",
        "entry_fixed",
        "weather",
        "wind_dir",
        "wind_speed",
        "wave",
        "canceled",
    ]
    assert SCHEMAS["payouts"].field("payout_yen").type == pa.int64()
    assert SCHEMAS["races"].field("close_time").type == pa.time32("ms")


def test_fixture_txt_kept_byte_exact():
    """合成 B/K は公式と同じ CRLF のまま保つ。autocrlf で LF に変わるとパーサーのテストが落ちる。"""
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "tests/fixtures/parse/*.TXT -text" in [ln.strip() for ln in attrs]
    for name in ("B260115.TXT", "K260115.TXT"):
        raw = (FIXTURES / name).read_bytes()
        assert b"\r\n" in raw
        assert b"\n" not in raw.replace(b"\r\n", b"")
