"""`boatev parse`：番組表 B・競走成績 K（TXT、無ければ LZH を解凍）を Parquet にする。

出力は `data/processed/<table>/<YYYYMMDD>.parquet`（table は races / entries / results / payouts、
1 日 1 ファイル）。読み出しは `read_processed`。日付は古い順に直列で処理し、エラーは日単位で
数えて次の日へ進む（エラーの日は何も書かず、既存の出力は残す）。

終了コード：0 全部成功 / 1 エラーあり / 130 Ctrl-C。
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import os
import re
import secrets
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from boatev.config import Config
from boatev.fetch import FetchBusy, fetch_lock
from boatev.lzh import KINDS, LzhError, extract_lzh, extracted_txt, lzh_path
from boatev.parse_b import VENUES, BResult, parse_b
from boatev.parse_k import KResult, parse_k
from boatev.textnorm import ParseError, decode_official

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_INTERRUPTED = 130

# パーサーの出力（列・値）を変えたら上げる。指紋に入るので、上げると全日がやり直しになる
PARSE_VERSION = "3"

_STR = pa.string()
_INT = pa.int32()
_F64 = pa.float64()
_BOOL = pa.bool_()

SCHEMAS: dict[str, pa.Schema] = {
    "races": pa.schema(
        [
            ("race_id", _STR),
            ("date", pa.date32()),
            ("jcd", _STR),
            ("venue", _STR),
            ("rno", _INT),
            ("race_name", _STR),
            ("grade", _STR),  # event_name から推定（不明は null）
            ("event_name", _STR),
            ("distance", _INT),
            ("close_time", pa.time32("ms")),
            ("entry_fixed", _BOOL),
            ("weather", _STR),
            ("wind_dir", _STR),
            ("wind_speed", _INT),
            ("wave", _INT),
            ("canceled", _BOOL),
        ]
    ),
    "entries": pa.schema(
        [
            ("race_id", _STR),
            ("boat", _INT),
            ("racer_id", _INT),
            ("name", _STR),
            ("age", _INT),
            ("branch", _STR),
            ("weight", _INT),
            ("class", _STR),
            ("nat_win", _F64),
            ("nat_2r", _F64),
            ("loc_win", _F64),
            ("loc_2r", _F64),
            ("motor_no", _INT),
            ("motor_2r", _F64),
            ("boat_no", _INT),
            ("boat_2r", _F64),
        ]
    ),
    "results": pa.schema(
        [
            ("race_id", _STR),
            ("boat", _INT),
            ("racer_id", _INT),
            ("course", _INT),
            ("exhibition_time", _F64),
            ("st", _F64),
            ("finish", _INT),
            ("status", _STR),
            ("status_code", _STR),
            ("race_time", _F64),
        ]
    ),
    "payouts": pa.schema(
        [
            ("race_id", _STR),
            ("bet_type", _STR),
            ("combo", _STR),
            ("payout_yen", pa.int64()),
            ("popularity", _INT),
        ]
    ),
}

_META_B = "boatev.b_sha256"
_META_K = "boatev.k_sha256"
_META_VERSION = "boatev.parse_version"

_RAW_NAME = re.compile(r"^([BK])(\d{6})\.(?:TXT|LZH)$", re.IGNORECASE)
_MONTH_DIR = re.compile(r"^\d{6}$")

_RACE_B_COLS = ("race_name", "grade", "event_name", "distance", "close_time", "entry_fixed")
_RACE_K_COLS = ("weather", "wind_dir", "wind_speed", "wave", "canceled")


class _DayError(Exception):
    """その日だけのエラー（何も書かず次の日へ進む）。"""


def list_dates(data_dir: Path) -> list[dt.date]:
    """data/raw/{B,K}/<YYYYMM>/ の `[BK]YYMMDD.(TXT|LZH)` の名前から日付を集める（古い順）。

    TXT と LZH のどちらかがあればその日を含む。月ディレクトリと日付が食い違うもの、
    種別の文字がディレクトリと違うもの、一時ファイル（`.part` など）は対象外。
    """
    found: set[dt.date] = set()
    for kind in KINDS:
        base = Path(data_dir) / "raw" / kind
        if not base.is_dir():
            continue
        for mdir in base.iterdir():
            if not _MONTH_DIR.match(mdir.name) or not mdir.is_dir():
                continue
            for f in mdir.iterdir():
                m = _RAW_NAME.match(f.name)
                if not m or m.group(1).upper() != kind or not f.is_file():
                    continue
                yy, mm, dd = (int(m.group(2)[i : i + 2]) for i in (0, 2, 4))
                try:
                    d = dt.date(2000 + yy, mm, dd)
                except ValueError:
                    continue
                if f"{d:%Y%m}" == mdir.name:
                    found.add(d)
    return sorted(found)


def _read(path: Path) -> bytes:
    with path.open("rb") as f:
        return f.read()


def _acquire(cfg: Config, kind: str, date: dt.date) -> tuple[bytes | None, str]:
    """(TXT の中身, 由来) を返す。由来は "TXT" / "解凍" / "なし"。

    TXT が読めればそれ。無い・読めないで LZH があれば lzh ロックを取って解凍してから読む。
    読めない TXT があって LZH が無い、解凍できない、ロックが取れないはその日のエラー。
    TXT も LZH も無ければ None（その種別はその日に無い）。
    """
    txt = extracted_txt(cfg.data_dir, kind, date)
    lzh = lzh_path(cfg.data_dir, kind, date)
    read_err: OSError | None = None
    if txt is not None:
        try:
            return _read(txt), "TXT"
        except OSError as e:
            read_err = e
    if not lzh.is_file():
        if txt is not None:
            raise _DayError(
                f"{kind}: TXT が読めない（昇格した端末で作ったファイルの可能性）: {txt.name} "
                f"({read_err})"
            )
        return None, "なし"
    try:
        with fetch_lock(cfg.data_dir, "lzh"):
            extract_lzh(cfg.sevenzip, lzh, lzh.parent)
    except FetchBusy:
        raise _DayError(f"{kind}: download の実行中。終わってから再実行") from None
    except (LzhError, OSError) as e:
        raise _DayError(f"{kind}: LZH を解凍できない: {e}") from e
    txt = extracted_txt(cfg.data_dir, kind, date)
    if txt is None:
        raise _DayError(f"{kind}: 解凍したのに TXT が見つからない: {lzh.name}")
    try:
        return _read(txt), "解凍"
    except OSError as e:
        raise _DayError(f"{kind}: 解凍した TXT が読めない: {txt.name} ({e})") from e


def _sha(raw: bytes | None) -> str:
    return "none" if raw is None else hashlib.sha256(raw).hexdigest()


def _dest(data_dir: Path, table: str, date: dt.date) -> Path:
    return Path(data_dir) / "processed" / table / f"{date:%Y%m%d}.parquet"


def tables_up_to_date(
    data_dir: Path, date: dt.date, meta: dict[str, str], tables: Iterable[str]
) -> bool:
    """`tables` の各テーブルのその日のファイルがあり、メタデータが `meta` とすべて一致するか。

    parse（SCHEMAS の 4 テーブル）と pageparse（odds_win・before_info）が共有する。
    """
    for table in tables:
        try:
            md = pq.read_schema(_dest(data_dir, table, date)).metadata or {}
        except OSError, pa.ArrowException:
            return False
        if any(md.get(k.encode()) != v.encode() for k, v in meta.items()):
            return False
    return True


def _check_unique(rows: list[dict[str, Any]], keys: tuple[str, ...], label: str) -> None:
    seen: set[tuple[Any, ...]] = set()
    for r in rows:
        k = tuple(r[c] for c in keys)
        if k in seen:
            raise _DayError(f"{label} のキー {keys} が重複している: {k}")
        seen.add(k)


def _combine(
    date: dt.date, b: BResult | None, k: KResult | None
) -> dict[str, list[dict[str, Any]]]:
    """B と K を 4 テーブルの行にする。races は B が基本で K の気象・canceled を付ける。

    B に無い K のレースは K の値で足す（B が無い日はすべてこれ）。
    """
    kmap = {r["race_id"]: r for r in (k.races if k else [])}
    races: list[dict[str, Any]] = []
    seen: set[str] = set()
    for br in b.races if b else []:
        kr = kmap.get(br["race_id"])
        row: dict[str, Any] = {c: br[c] for c in ("race_id", "date", "jcd", "venue", "rno")}
        row.update({c: br[c] for c in _RACE_B_COLS})
        row.update({c: (kr[c] if kr else None) for c in _RACE_K_COLS})
        races.append(row)
        seen.add(br["race_id"])
    for kr in kmap.values():
        if kr["race_id"] in seen:
            continue
        row = {
            "race_id": kr["race_id"],
            "date": date,
            "jcd": kr["jcd"],
            "venue": VENUES[kr["jcd"]],
            "rno": kr["rno"],
            "race_name": kr["race_name"],
            "grade": None,
            "event_name": None,
            "distance": kr["distance"],
            "close_time": None,
            "entry_fixed": kr["entry_fixed"],
        }
        row.update({c: kr[c] for c in _RACE_K_COLS})
        races.append(row)
    races.sort(key=lambda r: r["race_id"])
    out = {
        "races": races,
        "entries": list(b.entries) if b else [],
        "results": list(k.results) if k else [],
        "payouts": list(k.payouts) if k else [],
    }
    _check_unique(out["races"], ("race_id",), "races")
    _check_unique(out["entries"], ("race_id", "boat"), "entries")
    _check_unique(out["results"], ("race_id", "boat"), "results")
    _check_unique(out["payouts"], ("race_id", "bet_type", "combo"), "payouts")
    return out


def write_tables(
    data_dir: Path,
    date: dt.date,
    rows: dict[str, list[dict[str, Any]]],
    meta: dict[str, str],
    schemas: Mapping[str, pa.Schema],
) -> None:
    """`schemas` の各テーブルを `.` 始まりの一時ファイルに書いてから置き換える。途中で止まっても
    壊れたファイルは残らない（一部だけ新しい日は指紋が合わず、次回やり直す）。

    parse（SCHEMAS の 4 テーブル）と pageparse（odds_win・before_info）が共有する。
    """
    staged: list[tuple[Path, Path]] = []
    try:
        for table, schema in schemas.items():
            dest = _dest(data_dir, table, date)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.parent / f".{dest.name}.{secrets.token_hex(4)}.tmp"
            staged.append((tmp, dest))
            data = [{c: r.get(c) for c in schema.names} for r in rows[table]]
            pq.write_table(pa.Table.from_pylist(data, schema=schema.with_metadata(meta)), tmp)
        for tmp, dest in staged:
            os.replace(tmp, dest)
    finally:
        for tmp, _ in staged:
            with contextlib.suppress(OSError):
                tmp.unlink()


@dataclass
class _DayResult:
    skipped: bool
    sources: str
    counts: dict[str, int]
    # 種別（"B"・"K"）-> 「データ未登録」の表示だけだった場コード。その場の行は作っていない
    unpublished: dict[str, list[str]] = field(default_factory=dict)


def _process_day(cfg: Config, date: dt.date, force: bool) -> _DayResult:
    raws: dict[str, bytes | None] = {}
    how: dict[str, str] = {}
    for kind in KINDS:
        raws[kind], how[kind] = _acquire(cfg, kind, date)
    sources = f"B:{how['B']} K:{how['K']}"
    meta = {
        _META_B: _sha(raws["B"]),
        _META_K: _sha(raws["K"]),
        _META_VERSION: PARSE_VERSION,
    }
    if not force and tables_up_to_date(cfg.data_dir, date, meta, SCHEMAS):
        return _DayResult(True, sources, {})

    b: BResult | None = None
    k: KResult | None = None
    try:
        if raws["B"] is not None:
            b = parse_b(decode_official(raws["B"]), date)
    except ParseError as e:
        raise _DayError(f"B{date:%y%m%d}.TXT: {e}") from e
    try:
        if raws["K"] is not None:
            k = parse_k(decode_official(raws["K"]), date)
    except ParseError as e:
        raise _DayError(f"K{date:%y%m%d}.TXT: {e}") from e
    rows = _combine(date, b, k)
    write_tables(cfg.data_dir, date, rows, meta, SCHEMAS)
    unpublished = {
        kind: list(res.unpublished_venues)
        for kind, res in (("B", b), ("K", k))
        if res is not None and res.unpublished_venues
    }
    return _DayResult(False, sources, {t: len(r) for t, r in rows.items()}, unpublished)


_PROCESSED_NAME = re.compile(r"(\d{8})\.parquet")


def _name_date(name: str) -> dt.date | None:
    """`YYYYMMDD.parquet` の名前から日付を返す。形が違う・日付として無効なら None。"""
    m = _PROCESSED_NAME.fullmatch(name)
    if m is None:
        return None
    try:
        return dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None


def read_processed(
    data_dir: Path,
    table: str,
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    columns: Iterable[str] | None = None,
) -> pa.Table:
    """`data/processed/<table>/` の `*.parquet` だけを名前（日付）順に読んで連結する。

    table は SCHEMAS の 4 テーブルと、pageparse の odds_win・before_info、features の features。
    `.` で始まる一時ファイルや `.part` などは読まない。1 つも無ければ 0 行の表。

    start・end（両端含む）で日付を絞れる。
    - 両方 None：`*.parquet` を走査して全部読む（日付でない名前の `*.parquet` も読む）。
    - 両方あり：start〜end の各日の `<YYYYMMDD>.parquet` を直接組んで読む。
      ディレクトリは走査しない（日ごとに呼ばれても遅くならない）。
    - 片方だけ：`*.parquet` を走査し、名前が `YYYYMMDD.parquet` で日付として有効な
      範囲内のものだけを読む。日付でない名前・無効な日付のファイルは読まない。
    start > end は ValueError。

    columns を渡すとその列だけを読む（順序は columns の順）。スキーマに無い列名は
    ファイルの有無によらず ValueError。ファイルの中に列が無いときは pyarrow の例外を
    そのまま上げる。
    """
    # 遅延 import：pageparse・features は parse を import するので、モジュールの先頭では読まない
    from boatev.features import SCHEMAS as FEATURE_SCHEMAS
    from boatev.pageparse import SCHEMAS as PAGE_SCHEMAS

    schemas = {**SCHEMAS, **PAGE_SCHEMAS, **FEATURE_SCHEMAS}
    if table not in schemas:
        raise ValueError(f"table は {tuple(schemas)} のどれか: {table!r}")
    if start is not None and end is not None and start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    cols: list[str] | None = None
    if columns is not None:
        cols = list(columns)
        unknown = [c for c in cols if c not in schemas[table].names]
        if unknown:
            raise ValueError(f"{table} に無い列: {unknown}")
    d = Path(data_dir) / "processed" / table
    files: list[Path]
    if start is not None and end is not None:
        days = (end - start).days + 1
        cands = (d / f"{start + dt.timedelta(days=i):%Y%m%d}.parquet" for i in range(days))
        files = [p for p in cands if p.is_file()]
    elif not d.is_dir():
        files = []
    else:
        named = sorted(p for p in d.glob("*.parquet") if not p.name.startswith("."))
        if start is not None or end is not None:
            kept = []
            for p in named:
                day = _name_date(p.name)
                if day is None or (start is not None and day < start):
                    continue
                if end is not None and day > end:
                    continue
                kept.append(p)
            named = kept
        files = [p for p in named if p.is_file()]
    if not files:
        empty = schemas[table].empty_table()
        return empty if cols is None else empty.select(cols)
    tables = [pq.read_table(p, columns=cols).replace_schema_metadata(None) for p in files]
    return pa.concat_tables(tables)


def run_parse(
    cfg: Config,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    force: bool = False,
) -> int:
    """start〜end（None は無制限、両端含む、古い順）の日を parse し、終了コードを返す。"""
    if start is not None and end is not None and start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    try:
        dates = [
            d
            for d in list_dates(cfg.data_dir)
            if (start is None or d >= start) and (end is None or d <= end)
        ]
    except OSError as e:
        print(f"data/raw を走査できない: {e}")
        return EXIT_ERRORS
    t0 = time.monotonic()
    written = skipped = 0
    unpublished_days = 0  # データ未登録の (日, 場) の数（B・K をまたいで重複を数えない）
    errors: list[str] = []
    interrupted = False
    try:
        for date in dates:
            try:
                res = _process_day(cfg, date, force)
            except (_DayError, OSError, pa.ArrowException) as e:
                errors.append(f"{date.isoformat()}: {e}")
                print(f"{date.isoformat()} エラー: {e}")
                continue
            if res.skipped:
                skipped += 1
                print(f"{date.isoformat()} {res.sources} 飛ばし")
            else:
                written += 1
                c = res.counts
                print(
                    f"{date.isoformat()} {res.sources} 書き出し "
                    f"races {c['races']} entries {c['entries']} "
                    f"results {c['results']} payouts {c['payouts']}"
                )
                if res.unpublished:
                    names = " / ".join(
                        f"{kind}: " + " ".join(f"{j} {VENUES[j]}" for j in sorted(js))
                        for kind, js in sorted(res.unpublished.items())
                    )
                    print(f"  警告：データ未登録の場（その場の行は作らない） {names}")
                    unpublished_days += len({j for js in res.unpublished.values() for j in js})
    except KeyboardInterrupt:
        interrupted = True
    print(
        f"対象 {len(dates)} 日 / 書き出し {written} / 飛ばし {skipped} / エラー {len(errors)}"
        f"　経過 {time.monotonic() - t0:.1f} 秒"
    )
    if unpublished_days:
        print(f"データ未登録の場 {unpublished_days} 場日（上の警告。その場の行は作っていない）")
    if errors:
        print(f"エラー {len(errors)} 件:")
        for line in errors:
            print(f"  {line}")
    if interrupted:
        print("中断した。同じコマンドを再実行すると続きから再開できる（済みの日は飛ばす）")
        return EXIT_INTERRUPTED
    return EXIT_ERRORS if errors else EXIT_OK
