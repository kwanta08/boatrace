"""生データ（番組表 B・成績 K・直前情報ページ）の独立した読み取り部品（s17 W2）。

boatev を import しない。標準ライブラリと pyarrow だけを使う。
ファイルを開く関数はすべて日付を受け取り、TEST_START 以降なら例外にする（日付の番人）。
開いたファイルの日付は種類別に記録し、max_opened() で最大値を返す。

戻り値は dict / list / tuple だけの素のデータで、呼び出し側でそのままキャッシュできる。
パースできない行・レースは捨てずに数えて戻り値に入れる。
"""

# ruff: noqa: E501
# 日本語の出力文字列が多く、ruff は全角を 2 桁で数えるため行長（E501）はこのファイルでは見ない。

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pyarrow.parquet as pq

TEST_START = date(2025, 7, 1)

JCD_BY_NAME = {
    "桐生": "01",
    "戸田": "02",
    "江戸川": "03",
    "平和島": "04",
    "多摩川": "05",
    "浜名湖": "06",
    "蒲郡": "07",
    "常滑": "08",
    "津": "09",
    "三国": "10",
    "びわこ": "11",
    "住之江": "12",
    "尼崎": "13",
    "鳴門": "14",
    "丸亀": "15",
    "児島": "16",
    "宮島": "17",
    "徳山": "18",
    "下関": "19",
    "若松": "20",
    "芦屋": "21",
    "福岡": "22",
    "唐津": "23",
    "大村": "24",
}

# 風向の表記 → 数値（plan §5）
WIND_DIR_CODE = {
    "無風": 0,
    "北": 1,
    "北東": 2,
    "東": 3,
    "南東": 4,
    "南": 5,
    "南西": 6,
    "西": 7,
    "北西": 8,
}

CLASS_CODE = {"B2": 1, "B1": 2, "A2": 3, "A1": 4}


class TestPeriodAccess(Exception):
    """テスト期間（TEST_START 以降）のファイルを開こうとした。"""


_ROOT = Path(".")
_OPENED: dict[str, date] = {}
_OPEN_COUNT: dict[str, int] = {}


def set_root(root: str | Path) -> None:
    global _ROOT
    _ROOT = Path(root)


def get_root() -> Path:
    return _ROOT


def _guard(kind: str, d: date) -> None:
    """開く前に呼ぶ。TEST_START 以降なら例外、そうでなければ日付を記録する。"""
    if not isinstance(d, date):
        raise TypeError(f"date が要る: {d!r}")
    if d >= TEST_START:
        raise TestPeriodAccess(f"{kind}: {d} は TEST_START {TEST_START} 以降")
    prev = _OPENED.get(kind)
    if prev is None or d > prev:
        _OPENED[kind] = d
    _OPEN_COUNT[kind] = _OPEN_COUNT.get(kind, 0) + 1


def max_opened() -> dict[str, date]:
    return dict(_OPENED)


def open_counts() -> dict[str, int]:
    return dict(_OPEN_COUNT)


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _norm(path: Path) -> str:
    return unicodedata.normalize("NFKC", path.read_bytes().decode("cp932", errors="replace"))


# ---------------------------------------------------------------- B（番組表）

_B_BGN = re.compile(r"^(\d\d)BBGN")
_B_END = re.compile(r"^(\d\d)BEND")
_B_RACE = re.compile(r"^\s*(\d{1,2})R\s+(.*?)\s*H(\d{3,4})m\s+電話投票締切予定\s*(\d{1,2}):(\d{2})")
_B_VENUE = re.compile(r"^ボートレース\s*(.+?)\s+\d+月")
_B_DAYNO = re.compile(r"第\s*(\d+)日")
_B_ROWLIKE = re.compile(r"^\s*[1-6]\s+\d{4}")
_FLOAT2 = re.compile(r"^\s*\d{1,3}\.\d{2}$")
_INT_FIELD = re.compile(r"^\s*\d{1,3}$")
# 固定幅で切れなかったときの代替（桁数を決めた正規表現。連結列 57.14158 型を切る）
_B_FALLBACK = re.compile(
    r"^([1-6])\s+(\d{4})(.{4})(\d{2})(.{2})(\d{2})([AB][12])"
    r"\s*(\d{1,2}\.\d{2})\s*(\d{1,3}\.\d{2})\s*(\d{1,2}\.\d{2})\s*(\d{1,3}\.\d{2})"
    r"\s*(\d{1,3})\s*(\d{1,3}\.\d{2})\s*(\d{1,3})\s*(\d{1,3}\.\d{2})"
)


def _b_row_fixed(line: str) -> dict | None:
    if len(line) < 58 or line[1] != " " or line[0] not in "123456":
        return None
    f = {
        "nat_win": line[18:23],
        "nat_2r": line[23:29],
        "loc_win": line[29:34],
        "loc_2r": line[34:40],
        "motor_2r": line[43:49],
        "boat_2r": line[52:58],
    }
    for v in f.values():
        if not _FLOAT2.match(v):
            return None
    if not (_INT_FIELD.match(line[40:43]) and _INT_FIELD.match(line[49:52])):
        return None
    racer, age, weight, cls = line[2:6], line[10:12], line[14:16], line[16:18]
    if not (racer.isdigit() and age.isdigit() and weight.isdigit() and cls in CLASS_CODE):
        return None
    return {
        "boat": int(line[0]),
        "racer_id": int(racer),
        "age": int(age),
        "branch": line[12:14],
        "weight": int(weight),
        "class": cls,
        "nat_win": float(f["nat_win"]),
        "nat_2r": float(f["nat_2r"]),
        "loc_win": float(f["loc_win"]),
        "loc_2r": float(f["loc_2r"]),
        "motor_no": int(line[40:43]),
        "motor_2r": float(f["motor_2r"]),
        "boat_no": int(line[49:52]),
        "boat_2r": float(f["boat_2r"]),
        "session_raw": line[59:71],
        "tail_raw": line[71:].strip(),
        "parsed_by": "fixed",
    }


def _b_row_fallback(line: str) -> dict | None:
    m = _B_FALLBACK.match(line)
    if not m:
        return None
    g = m.groups()
    return {
        "boat": int(g[0]),
        "racer_id": int(g[1]),
        "age": int(g[3]),
        "branch": g[4],
        "weight": int(g[5]),
        "class": g[6],
        "nat_win": float(g[7]),
        "nat_2r": float(g[8]),
        "loc_win": float(g[9]),
        "loc_2r": float(g[10]),
        "motor_no": int(g[11]),
        "motor_2r": float(g[12]),
        "boat_no": int(g[13]),
        "boat_2r": float(g[14]),
        "session_raw": line[59:71],
        "tail_raw": line[71:].strip(),
        "parsed_by": "fallback",
    }


def parse_b_text(text: str, d: date) -> dict:
    ds = d.strftime("%Y%m%d")
    races: dict[str, dict] = {}
    bad_rows: list[tuple[str, str]] = []
    n_fallback = 0
    n_name_mismatch = 0
    jcd = None
    venue_name = None
    event_name = None
    day_no = None
    after_title = False
    cur = None
    for line in text.splitlines():
        m = _B_BGN.match(line)
        if m:
            jcd, venue_name, event_name, day_no, after_title, cur = (
                m.group(1),
                None,
                None,
                None,
                False,
                None,
            )
            continue
        if _B_END.match(line):
            jcd, cur = None, None
            continue
        if jcd is None:
            continue
        m = _B_VENUE.match(line)
        if m and venue_name is None:
            venue_name = m.group(1).replace(" ", "")
            if JCD_BY_NAME.get(venue_name) != jcd:
                n_name_mismatch += 1
        if "番組表" in line and "***" in line:
            after_title = True
            continue
        if after_title and event_name is None and line.strip():
            event_name = line.strip()
            continue
        if day_no is None:
            m = _B_DAYNO.search(line)
            if m:
                day_no = int(m.group(1))
        m = _B_RACE.match(line)
        if m:
            rno = int(m.group(1))
            rid = f"{ds}{jcd}{rno:02d}"
            cur = {
                "race_id": rid,
                "jcd": jcd,
                "rno": rno,
                "race_name": m.group(2).strip(),
                "distance": int(m.group(3)),
                "close_hm": (int(m.group(4)), int(m.group(5))),
                "event_name": event_name,
                "day_no": day_no,
                "venue_name": venue_name,
                "boats": [],
            }
            races[rid] = cur
            continue
        if cur is not None and _B_ROWLIKE.match(line):
            row = _b_row_fixed(line)
            if row is None:
                row = _b_row_fallback(line)
                if row is not None:
                    n_fallback += 1
            if row is None:
                bad_rows.append((cur["race_id"], line[:1]))
            else:
                cur["boats"].append(row)
    short = [r for r, v in races.items() if len(v["boats"]) != 6]
    return {
        "date": d,
        "exists": True,
        "races": races,
        "bad_rows": bad_rows,
        "n_fallback_rows": n_fallback,
        "venue_name_mismatch": n_name_mismatch,
        "races_not_6_boats": short,
    }


def read_b(d: date) -> dict:
    _guard("B", d)
    p = _ROOT / "data" / "raw" / "B" / d.strftime("%Y%m") / f"B{d.strftime('%y%m%d')}.TXT"
    if not p.exists():
        return {
            "date": d,
            "exists": False,
            "races": {},
            "bad_rows": [],
            "n_fallback_rows": 0,
            "venue_name_mismatch": 0,
            "races_not_6_boats": [],
        }
    return parse_b_text(_norm(p), d)


# ---------------------------------------------------------------- K（成績）

_K_BGN = re.compile(r"^(\d\d)KBGN")
_K_END = re.compile(r"^(\d\d)KEND")
_K_VENUE = re.compile(r"^(.+?)\[成績\]")
_K_RACE = re.compile(
    r"^\s+(\d{1,2})R\s+(.*?)\s*H(\d{3,4})m\s+(\S+)\s+風\s+(\S+)\s+(\d+)m\s+波\s+(\d+)cm"
)
_K_CANCEL = re.compile(r"^\s+(\d{1,2})R\s+中\s*止")
_K_ROWLIKE = re.compile(r"^\s{2}\S{1,2}\s+\d\s+\d{4}\s")
_K_ROW = re.compile(r"^\s{2}(\S{1,2})\s+([1-6])\s+(\d{4})\s")


def _k_row(line: str) -> dict | None:
    """固定幅（NFKC 後の文字位置）。47 文字以上の行だけ（実データの艇の行は 58 文字）。"""
    m = _K_ROW.match(line)
    if not m or len(line) < 47:
        return None
    motor = line[22:24].strip()
    boat_no = line[26:29].strip()
    if not (motor.isdigit() and boat_no.isdigit()):
        return None
    return {
        "finish_raw": m.group(1),
        "boat": int(m.group(2)),
        "racer_id": int(m.group(3)),
        "motor_no": int(motor),
        "boat_no": int(boat_no),
        "ex_raw": line[29:35].strip(),
        "course_raw": line[36:40].strip(),
        "st_raw": line[40:47].strip(),
        "time_raw": line[47:].strip(),
    }


def parse_k_text(text: str, d: date) -> dict:
    ds = d.strftime("%Y%m%d")
    races: dict[str, dict] = {}
    bad_rows: list[tuple[str, str]] = []
    bad_races: list[str] = []
    n_name_mismatch = 0
    jcd = None
    venue_name = None
    cur = None
    for line in text.splitlines():
        m = _K_BGN.match(line)
        if m:
            jcd, venue_name, cur = m.group(1), None, None
            continue
        if _K_END.match(line):
            jcd, cur = None, None
            continue
        if jcd is None:
            continue
        if venue_name is None:
            m = _K_VENUE.match(line)
            if m:
                venue_name = m.group(1).replace(" ", "")
                if JCD_BY_NAME.get(venue_name) != jcd:
                    n_name_mismatch += 1
                continue
        m = _K_RACE.match(line)
        if m:
            rno = int(m.group(1))
            rid = f"{ds}{jcd}{rno:02d}"
            wd = m.group(5)
            cur = {
                "race_id": rid,
                "jcd": jcd,
                "rno": rno,
                "canceled": False,
                "wind_dir_text": wd if wd in WIND_DIR_CODE else None,
                "wind_dir": WIND_DIR_CODE.get(wd),
                "wind_speed": int(m.group(6)),
                "wave": int(m.group(7)),
                "boats": [],
            }
            if wd not in WIND_DIR_CODE:
                bad_races.append(rid + ":wind_dir=" + wd)
            races[rid] = cur
            continue
        m = _K_CANCEL.match(line)
        if m:
            rno = int(m.group(1))
            rid = f"{ds}{jcd}{rno:02d}"
            cur = {
                "race_id": rid,
                "jcd": jcd,
                "rno": rno,
                "canceled": True,
                "wind_dir_text": None,
                "wind_dir": None,
                "wind_speed": None,
                "wave": None,
                "boats": [],
            }
            races[rid] = cur
            continue
        if cur is not None and _K_ROWLIKE.match(line):
            row = _k_row(line)
            if row is None:
                bad_rows.append((cur["race_id"], line[:6]))
            else:
                cur["boats"].append(row)
    short = [r for r, v in races.items() if not v["canceled"] and len(v["boats"]) != 6]
    return {
        "date": d,
        "exists": True,
        "races": races,
        "bad_rows": bad_rows,
        "bad_races": bad_races,
        "venue_name_mismatch": n_name_mismatch,
        "races_not_6_boats": short,
    }


def read_k(d: date) -> dict:
    _guard("K", d)
    p = _ROOT / "data" / "raw" / "K" / d.strftime("%Y%m") / f"K{d.strftime('%y%m%d')}.TXT"
    if not p.exists():
        return {
            "date": d,
            "exists": False,
            "races": {},
            "bad_rows": [],
            "bad_races": [],
            "venue_name_mismatch": 0,
            "races_not_6_boats": [],
        }
    return parse_k_text(_norm(p), d)


def k_st_value(st_raw: str) -> float | None:
    """ST の表記が数値（0.06 / -0.01 など）なら値。F0.01・L .・. は None。"""
    if re.fullmatch(r"-?\d?\.\d\d", st_raw):
        return float(st_raw)
    return None


def k_ex_value(ex_raw: str) -> float | None:
    if re.fullmatch(r"\d\.\d\d", ex_raw):
        return float(ex_raw)
    return None


# ---------------------------------------------------------------- 直前情報ページ

_P_TBODY = re.compile(r'<tbody class="is-fs12([^"]*)">(.*?)</tbody>', re.S)
_P_TR = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_P_TD = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_P_TAG = re.compile(r"<[^>]+>")
_P_TITLE = re.compile(r'weather1_title">([^<]*)<')
_P_WIND_IMG = re.compile(r'is-windDirection">\s*<p class="weather1_bodyUnitImage is-wind(\d+)"')
_P_WIND_SPEED = re.compile(r'is-wind">.*?風速</span>\s*<span[^>]*>\s*(\d+)\s*m', re.S)
_P_WAVE = re.compile(r'is-wave">.*?波高</span>\s*<span[^>]*>\s*(\d+)\s*cm', re.S)
_P_ASOF_N = re.compile(r"(\d{1,2})R時点")
_P_ASOF_T = re.compile(r"(\d{1,2}):(\d{2})現在")


def _cell(html: str) -> str:
    return unicodedata.normalize("NFKC", _P_TAG.sub("", html)).replace("&nbsp;", "").strip()


def parse_beforeinfo_html(html: str) -> dict:
    boats: dict[int, dict] = {}
    bad = 0
    for cls_extra, body in _P_TBODY.findall(html):
        tr = _P_TR.search(body)
        tds = [_cell(x) for x in _P_TD.findall(tr.group(1))] if tr else []
        if len(tds) < 7 or not tds[0].isdigit():
            bad += 1
            continue
        ex_txt = tds[4]
        blank_cells = all(tds[i] == "" for i in (4, 5, 6))
        boats[int(tds[0])] = {
            "ex_raw": ex_txt,
            "ex": float(ex_txt) if re.fullmatch(r"\d\.\d\d", ex_txt) else None,
            "blank_row": blank_cells,
            "absent_text": "欠場" in body,
            "tbody_extra_class": cls_extra.strip(),
        }
    title = _P_TITLE.search(html)
    title_s = unicodedata.normalize("NFKC", title.group(1)) if title else ""
    asof_kind = asof_n = asof_hm = None
    m = _P_ASOF_N.search(title_s)
    if m:
        asof_kind, asof_n = "N", int(m.group(1))
    else:
        m = _P_ASOF_T.search(title_s)
        if m:
            asof_kind, asof_hm = "T", (int(m.group(1)), int(m.group(2)))
    wi = _P_WIND_IMG.search(html)
    ws = _P_WIND_SPEED.search(html)
    wv = _P_WAVE.search(html)
    return {
        "exists": True,
        "boats": boats,
        "bad_tbody": bad,
        "asof_raw": title_s.strip(),
        "asof_kind": asof_kind,
        "asof_n": asof_n,
        "asof_hm": asof_hm,
        "wind_img": int(wi.group(1)) if wi else None,
        "wind_speed": int(ws.group(1)) if ws else None,
        "wave": int(wv.group(1)) if wv else None,
    }


def read_beforeinfo(d: date, jcd: str, rno: int) -> dict:
    _guard("pages", d)
    p = (
        _ROOT
        / "data"
        / "raw"
        / "pages"
        / "beforeinfo"
        / d.strftime("%Y%m%d")
        / f"{jcd}_{rno:02d}.html"
    )
    if not p.exists():
        return {"exists": False}
    return parse_beforeinfo_html(p.read_text(encoding="utf-8", errors="replace"))


def list_pages(d: date) -> list[tuple[str, int]]:
    """その日のページのファイル名（場コード, rno）の一覧（値は読まない）。"""
    _guard("pages", d)
    dd = _ROOT / "data" / "raw" / "pages" / "beforeinfo" / d.strftime("%Y%m%d")
    out = []
    if dd.exists():
        for p in sorted(dd.glob("*_*.html")):
            m = re.fullmatch(r"(\d\d)_(\d\d)\.html", p.name)
            if m:
                out.append((m.group(1), int(m.group(2))))
    return out


# ---------------------------------------------------------------- processed（照合の相手・表記の確認用）


def read_processed(table: str, d: date) -> list[dict]:
    """data/processed/<table>/YYYYMMDD.parquet を行の dict のリストで返す。無ければ []。"""
    _guard(f"processed:{table}", d)
    p = _ROOT / "data" / "processed" / table / f"{d.strftime('%Y%m%d')}.parquet"
    if not p.exists():
        return []
    return pq.read_table(p).to_pylist()
