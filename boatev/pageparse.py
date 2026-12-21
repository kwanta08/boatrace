"""`boatev pageparse`：保存済みのオッズ・直前情報ページを odds_win・before_info の Parquet にする。

入力は `data/raw/pages/{odds,beforeinfo}/<YYYYMMDD>/<jcd>_<rno 2 桁>.html` と、parse の出力の
results・races（直前情報ページが無いレースの before_info を K で代用する k_proxy に使う）。
出力は `data/processed/{odds_win,before_info}/<YYYYMMDD>.parquet`（1 日 1 ファイルずつ、
ページが無い日も 0 行で書く）。読み出しは `boatev.parse.read_processed`。

エラーは日単位：1 枚でも読めないページがあれば、その日の全エラーを表示して何も書かない
（既存の出力は残す）。ただし K で中止（races.canceled）のレースのページは飛ばして数える。

終了コード：0 全部成功 / 1 エラーあり / 130 Ctrl-C。
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from boatev import parse
from boatev.config import Config
from boatev.pages import PAGE_KINDS
from boatev.parse_pages import (
    BeforeInfoPage,
    day_canceled,
    decode_page,
    parse_beforeinfo_page,
    parse_odds_page,
)
from boatev.textnorm import ParseError

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_INTERRUPTED = 130

# パーサー・組み立ての出力（列・値）を変えたら上げる。指紋に入るので、上げると全日がやり直し
PAGEPARSE_VERSION = "2"

JST = dt.timezone(dt.timedelta(hours=9))
# tz="UTC" はこの Windows（tzdata なし）で読み戻せない。単位 s は Parquet で ms に変わる
FETCHED_AT_TYPE = pa.timestamp("ms", tz="+09:00")

_STR = pa.string()
_INT = pa.int32()
_F64 = pa.float64()

# parse.SCHEMAS とは別の辞書（parse の書き出しと既存テストを変えない）
SCHEMAS: dict[str, pa.Schema] = {
    "odds_win": pa.schema(
        [
            ("race_id", _STR),
            ("boat", _INT),
            ("snapshot", _STR),  # いまは final だけ
            ("odds", _F64),
            ("fetched_at", FETCHED_AT_TYPE),  # ページファイルの mtime（秒に切り捨て）
        ]
    ),
    "before_info": pa.schema(
        [
            ("race_id", _STR),
            ("boat", _INT),
            ("exhibition_time", _F64),
            ("exhibition_course", _INT),
            ("tilt", _F64),
            ("parts_changed", _STR),
            ("weather", _STR),
            ("wind_dir", _STR),
            ("wind_speed", _INT),
            ("wave", _INT),
            ("source", _STR),  # page / k_proxy
            ("weather_as_of", _STR),  # ページの「水面気象情報」の後ろ（k_proxy は null）
        ]
    ),
}

_META_PAGES = "boatev.pages_sha256"
_META_KPROXY = "boatev.kproxy_src"
_META_VERSION = "boatev.pageparse_version"

_DATE_DIR = re.compile(r"^\d{8}$")
_PAGE_NAME = re.compile(r"^(\d{2})_(\d{2})\.html$")
_RESULTS_NAME = re.compile(r"^(\d{8})\.parquet$")


class _DayError(Exception):
    """その日だけのエラー（何も書かず次の日へ進む）。"""


def _date_of(name: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(name, "%Y%m%d").date()
    except ValueError:
        return None


def list_page_dates(data_dir: Path) -> list[dt.date]:
    """`data/raw/pages/{odds,beforeinfo}/` 直下の 8 桁の日付ディレクトリと、
    `data/processed/results/<YYYYMMDD>.parquet` の日付の和集合（古い順）。"""
    found: set[dt.date] = set()
    for kind in PAGE_KINDS:
        base = Path(data_dir) / "raw" / "pages" / kind
        if not base.is_dir():
            continue
        for d in base.iterdir():
            if _DATE_DIR.match(d.name) and d.is_dir() and (date := _date_of(d.name)):
                found.add(date)
    res = Path(data_dir) / "processed" / "results"
    if res.is_dir():
        for f in res.iterdir():
            m = _RESULTS_NAME.match(f.name)
            if m and f.is_file() and (date := _date_of(m.group(1))):
                found.add(date)
    return sorted(found)


def k_proxy_rows(
    results_rows: list[dict[str, Any]], races_by_id: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """K（parse の results・races）から before_info（source=k_proxy）の行を作る。

    展示タイムは results.exhibition_time（欠場 status=K は null）、気象は同じ race_id の races
    （行が無ければ null）。展示進入・チルト・部品交換・weather_as_of は K に無いので null。
    """
    out: list[dict[str, Any]] = []
    for r in results_rows:
        race = races_by_id.get(r["race_id"]) or {}
        out.append(
            {
                "race_id": r["race_id"],
                "boat": r["boat"],
                "exhibition_time": None if r.get("status") == "K" else r.get("exhibition_time"),
                "exhibition_course": None,
                "tilt": None,
                "parts_changed": None,
                "weather": race.get("weather"),
                "wind_dir": race.get("wind_dir"),
                "wind_speed": race.get("wind_speed"),
                "wave": race.get("wave"),
                "source": "k_proxy",
                "weather_as_of": None,
            }
        )
    return out


def absent_boats(odds_win: pa.Table) -> dict[str, list[int]]:
    """odds_win に行のあるレースごとに、行の無い艇を返す。行の無い艇の無いレースは含めない。

    行が無いのは欠場艇と単勝 0.0（票数 0）の艇。欠場の確実な判別は results.status=K。
    行が 1 つも無いレースはオッズ自体が無いので含めない。
    """
    boats: dict[str, set[int]] = {}
    for rid, b in zip(
        odds_win.column("race_id").to_pylist(), odds_win.column("boat").to_pylist(), strict=True
    ):
        boats.setdefault(rid, set()).add(b)
    return {
        rid: missing
        for rid, have in sorted(boats.items())
        if (missing := [b for b in range(1, 7) if b not in have])
    }


@dataclass
class _Page:
    kind: str
    path: Path
    jcd: str
    rno: int
    raw: bytes
    mtime: float

    @property
    def label(self) -> str:
        return f"{self.kind}/{self.path.parent.name}/{self.path.name}"


def _scan_pages(data_dir: Path, date: dt.date) -> tuple[list[_Page], list[str]]:
    """その日のページを読む。返り値は (ページ, 名前のエラー)。`.html` で終わらないものは無視。"""
    pages: list[_Page] = []
    errors: list[str] = []
    for kind in PAGE_KINDS:
        ddir = Path(data_dir) / "raw" / "pages" / kind / f"{date:%Y%m%d}"
        if not ddir.is_dir():
            continue
        for f in sorted(ddir.iterdir()):
            if not f.name.endswith(".html"):
                continue  # 保存途中の .part など
            label = f"{kind}/{ddir.name}/{f.name}"
            m = _PAGE_NAME.match(f.name)
            if not m:
                errors.append(
                    f"{label}: 名前が <jcd>_<rno 2 桁>.html ではない（旧名なら "
                    "boatev odds / beforeinfo を一度実行すると改名される）"
                )
                continue
            jcd, rno = m.group(1), int(m.group(2))
            if not 1 <= int(jcd) <= 24 or not 1 <= rno <= 12:
                errors.append(f"{label}: 場コード 01〜24・レース番号 01〜12 ではない")
                continue
            if not f.is_file():
                errors.append(f"{label}: ファイルではない")
                continue
            try:
                raw = f.read_bytes()
                mtime = f.stat().st_mtime
            except OSError as e:
                errors.append(f"{label}: 読めない: {e}")
                continue
            pages.append(_Page(kind, f, jcd, rno, raw, mtime))
    return pages, errors


def _pages_sha(pages: list[_Page]) -> str:
    lines = sorted(f"{p.kind}/{p.path.name}:{hashlib.sha256(p.raw).hexdigest()}" for p in pages)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _read_meta(path: Path) -> dict[bytes, bytes] | None:
    if not path.is_file():
        return None
    return pq.read_schema(path).metadata or {}


def _kproxy_src(data_dir: Path, date: dt.date) -> str:
    """results のメタデータの parse の K の sha256 と PARSE_VERSION。results が無ければ none。"""
    res = _read_meta(parse._dest(data_dir, "results", date))
    races = _read_meta(parse._dest(data_dir, "races", date))
    if res is None and races is None:
        return "none"
    keys = (parse._META_K.encode(), parse._META_VERSION.encode())
    if res is None or races is None or any(res.get(k) != races.get(k) for k in keys):
        raise _DayError("parse の results と races が食い違う。boatev parse をやり直す")
    if any(res.get(k) is None for k in keys):
        raise _DayError("results に parse のメタデータが無い。boatev parse をやり直す")
    return f"k={res[keys[0]].decode()};v={res[keys[1]].decode()}"


def _read_rows(data_dir: Path, table: str, date: dt.date) -> list[dict[str, Any]]:
    p = parse._dest(data_dir, table, date)
    return pq.read_table(p).to_pylist() if p.is_file() else []


@dataclass
class _DayResult:
    skipped: bool
    counts: dict[str, int] = field(default_factory=dict)
    canceled_skips: list[str] = field(default_factory=list)


def _fetched_at(mtime: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(int(mtime), tz=JST)


def _parse_page(page: _Page, date: dt.date) -> tuple[str, list[dict[str, Any]], int]:
    """1 ページを (race_id, 行, 単勝 0.0 の艇数) にする。形違いは ParseError。

    単勝 0.0（票数 0）の艇は行を作らず、艇数だけ返す（直前情報ページは 0）。
    """
    text = decode_page(page.raw)
    if page.kind == "odds":
        op = parse_odds_page(text, date, page.jcd, page.rno, accept_zero_votes=True)
        if not op.final:
            raise ParseError("締切時オッズではない（final 以外の snapshot は扱わない）")
        at = _fetched_at(page.mtime)
        return (
            op.race_id,
            [
                {
                    "race_id": op.race_id,
                    "boat": b,
                    "snapshot": "final",
                    "odds": v,
                    "fetched_at": at,
                }
                for b, v in sorted(op.odds.items())
            ],
            len(op.zero_votes),
        )
    bp = parse_beforeinfo_page(text, date, page.jcd, page.rno)
    return bp.race_id, beforeinfo_rows(bp), 0


def beforeinfo_rows(bp: BeforeInfoPage) -> list[dict[str, Any]]:
    """直前情報ページのパース結果を before_info の行（`source="page"`、艇の並びのまま）にする。

    pageparse と today（締切前の直前情報）で同じ行を作るための共通部品。
    """
    return [
        {
            "race_id": bp.race_id,
            "boat": b.boat,
            "exhibition_time": b.exhibition_time,
            "exhibition_course": b.exhibition_course,
            "tilt": b.tilt,
            "parts_changed": b.parts_changed,
            "weather": bp.weather,
            "wind_dir": bp.wind_dir,
            "wind_speed": bp.wind_speed,
            "wave": bp.wave,
            "source": "page",
            "weather_as_of": bp.weather_as_of,
        }
        for b in bp.boats
    ]


def _process_day(cfg: Config, date: dt.date, force: bool) -> _DayResult:
    pages, errors = _scan_pages(cfg.data_dir, date)
    if errors:
        raise _DayError("\n".join(errors))
    meta = {
        _META_PAGES: _pages_sha(pages),
        _META_KPROXY: _kproxy_src(cfg.data_dir, date),
        _META_VERSION: PAGEPARSE_VERSION,
    }
    if not force and parse.tables_up_to_date(cfg.data_dir, date, meta, SCHEMAS):
        return _DayResult(True)

    races = _read_rows(cfg.data_dir, "races", date)
    results = _read_rows(cfg.data_dir, "results", date)
    races_by_id = {r["race_id"]: r for r in races}
    canceled = {rid for rid, r in races_by_id.items() if r.get("canceled")}
    unknown = {rid for rid, r in races_by_id.items() if r.get("canceled") is None}

    odds_rows: list[dict[str, Any]] = []
    page_rows: list[dict[str, Any]] = []
    page_races: set[str] = set()
    skipped_before: set[str] = set()  # 中止で飛ばした直前情報ページのレース（k_proxy も作らない）
    odds_pages = 0
    zero_votes = 0
    canceled_skips: list[str] = []
    for page in pages:
        rid = f"{date:%Y%m%d}{page.jcd}{page.rno:02d}"
        try:
            got_rid, rows, zero_n = _parse_page(page, date)
        except ParseError as e:
            if rid in canceled:
                canceled_skips.append(f"{page.label}: {e}")
                if page.kind == "beforeinfo":
                    skipped_before.add(rid)
            elif rid in unknown and day_canceled(page.raw):
                canceled_skips.append(
                    f"K 未登録・日付タブが中止のレースのページを飛ばした: {page.label}: {e}"
                )
                if page.kind == "beforeinfo":
                    skipped_before.add(rid)
            else:
                errors.append(f"{page.label}: {e}")
            continue
        if page.kind == "odds":
            odds_pages += 1
            zero_votes += zero_n
            odds_rows.extend(rows)
        else:
            page_races.add(got_rid)
            page_rows.extend(rows)
    if errors:
        raise _DayError("\n".join(errors))

    no_proxy = page_races | skipped_before
    proxy = k_proxy_rows([r for r in results if r["race_id"] not in no_proxy], races_by_id)
    before = sorted(page_rows + proxy, key=lambda r: (r["race_id"], r["boat"]))
    out = {
        "odds_win": sorted(odds_rows, key=lambda r: (r["race_id"], r["boat"])),
        "before_info": before,
    }
    for table, rows in out.items():
        seen: set[tuple[str, int]] = set()
        for r in rows:
            k = (r["race_id"], r["boat"])
            if k in seen:
                raise _DayError(f"{table} のキー (race_id, boat) が重複している: {k}")
            seen.add(k)
    parse.write_tables(cfg.data_dir, date, out, meta, SCHEMAS)
    return _DayResult(
        False,
        {
            "odds_win": len(out["odds_win"]),
            "odds_pages": odds_pages,
            "before_info": len(before),
            "page": len(page_rows),
            "k_proxy": len(proxy),
            "zero_votes": zero_votes,
        },
        canceled_skips,
    )


def run_pageparse(
    cfg: Config,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    force: bool = False,
) -> int:
    """start〜end（None は無制限、両端含む、古い順）の日を pageparse し、終了コードを返す。"""
    if start is not None and end is not None and start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    try:
        dates = [
            d
            for d in list_page_dates(cfg.data_dir)
            if (start is None or d >= start) and (end is None or d <= end)
        ]
    except OSError as e:
        print(f"data/raw/pages・data/processed/results を走査できない: {e}")
        return EXIT_ERRORS
    t0 = time.monotonic()
    written = skipped = error_days = canceled_total = zero_total = 0
    errors: list[str] = []
    interrupted = False
    try:
        for date in dates:
            day = date.isoformat()
            try:
                res = _process_day(cfg, date, force)
            except (_DayError, OSError, pa.ArrowException) as e:
                lines = str(e).splitlines() or [repr(e)]
                error_days += 1
                errors.extend(f"{day}: {line}" for line in lines)
                print(f"{day} エラー {len(lines)} 件（この日は何も書かない）:")
                for line in lines:
                    print(f"  {line}")
                continue
            if res.skipped:
                skipped += 1
                print(f"{day} 飛ばし")
                continue
            written += 1
            c = res.counts
            zero_note = (
                f" 単勝 0.0（票数 0、行を作らない） {c['zero_votes']} 艇" if c["zero_votes"] else ""
            )
            zero_total += c["zero_votes"]
            print(
                f"{day} 書き出し odds_win {c['odds_win']}（ページ {c['odds_pages']}）"
                f" before_info {c['before_info']}（page {c['page']} / k_proxy {c['k_proxy']}）"
                f"{zero_note}"
            )
            for line in res.canceled_skips:
                if line.startswith("K 未登録"):
                    print(f"  {line}")
                else:
                    print(f"  中止レースのページを飛ばした: {line}")
            canceled_total += len(res.canceled_skips)
    except KeyboardInterrupt:
        interrupted = True
    print(
        f"対象 {len(dates)} 日 / 書き出し {written} / 飛ばし {skipped} / "
        f"エラー {error_days} 日"
        f" / 中止レースのページ {canceled_total} 件"
        f" / 単勝 0.0 の艇 {zero_total}"
        f"　経過 {time.monotonic() - t0:.1f} 秒"
    )
    if errors:
        print(f"エラー {len(errors)} 件:")
        for line in errors:
            print(f"  {line}")
    if interrupted:
        print("中断した。同じコマンドを再実行すると続きから再開できる（済みの日は飛ばす）")
        return EXIT_INTERRUPTED
    return EXIT_ERRORS if errors else EXIT_OK
