"""B ファイル（番組表）を races / entries の行（dict）に読む。"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from boatev.textnorm import ParseError

VENUES: dict[str, str] = {
    "01": "桐生",
    "02": "戸田",
    "03": "江戸川",
    "04": "平和島",
    "05": "多摩川",
    "06": "浜名湖",
    "07": "蒲郡",
    "08": "常滑",
    "09": "津",
    "10": "三国",
    "11": "びわこ",
    "12": "住之江",
    "13": "尼崎",
    "14": "鳴門",
    "15": "丸亀",
    "16": "児島",
    "17": "宮島",
    "18": "徳山",
    "19": "下関",
    "20": "若松",
    "21": "芦屋",
    "22": "福岡",
    "23": "唐津",
    "24": "大村",
}

GRADES: tuple[str, ...] = ("SG", "G1", "G2", "G3", "一般")

_EXPLICIT_GRADE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<![A-Za-z0-9])SG(?![A-Za-z0-9])"), "SG"),
    (re.compile(r"(?<![A-Za-z0-9])(?:PG|G)(?:1|I)(?![A-Za-z0-9])"), "G1"),
    (re.compile(r"(?<![A-Za-z0-9])G(?:2|II)(?![A-Za-z0-9])"), "G2"),
    (re.compile(r"(?<![A-Za-z0-9])G(?:3|III)(?![A-Za-z0-9])"), "G3"),
)
_PRIORITY_SUBSTRING_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"クイーンズクライマックスシリーズ|QCシリーズ"), "G3"),
    (re.compile(r"レディースオールスター"), "G2"),
    (re.compile(r"ヤングダービー"), "G1"),
    (re.compile(r"スピードクイーンメモリアル"), "G1"),
)
_SG_RE = re.compile(
    r"ボートレースクラシック"
    r"|総理大臣杯"
    r"|鳳凰賞"
    r"|ボートレースオールスター"
    r"|笹川賞"
    r"|グランドチャンピオン"
    r"|オーシャンカップ"
    r"|ボートレースメモリアル"
    r"|モーターボート記念"
    r"|ボートレースダービー"
    r"|(?:^|\s|第\d+回)全日本選手権"
    r"|(?<!レディース)(?<!レディース\s)(?:^|\s|第\d+回|ボートレース)チャレンジカップ"
    r"|グランプリシリーズ"
    r"|賞金王決定戦"
    r"|賞金王シリーズ"
    r"|ボートレースグランプリ"
    r"|(?:^|\s|第\d+回)グランプリ(?=$|[\s/・(]|シリーズ|決定戦)"
)
_G1_RE = re.compile(
    r"BBCトーナメント"
    r"|ボートレースバトルチャンピオントーナメント"
    r"|マスターズチャンピオン"
    r"|(?:^|\s|第\d+回)名人戦"
    r"|レディースチャンピオン"
    r"|女子王座決定戦"
    r"|クイーンズクライマックス"
    r"|高松宮記念特別競走"
    r"|ダイヤモンドカップ"
    r"|(?:関東|東海|近畿|四国|中国|九州)地区選手権"
)
_FACILITY_JP_RE = re.compile(r"ボートピア|ミニボートピア|オラレ|チケットショップ|外向発売所")
_FACILITY_ASCII_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:BTS|MBP|BP|Mooovi)(?![A-Za-z0-9])", re.IGNORECASE
)
_ANNIVERSARY_RE = re.compile(r"開設(\d{2,3})周年記念")
_G2_RE = re.compile(
    r"レディースチャレンジカップ"
    r"|モーターボート大賞"
    r"|全国ボートレース甲子園"
    r"|ボートレース甲子園"
    r"|秩父宮妃記念杯"
    r"|モーターボート誕生祭"
)
_G3_RE = re.compile(
    r"オールレディース"
    r"|マスターズリーグ"
    r"|マスターズ第\d+戦"
    r"|イースタンヤング"
    r"|ウエスタンヤング"
    r"|企業杯"
)
_IPPAN_RE = re.compile(
    r"ルーキーシリーズ"
    r"|ヴィーナスシリーズ"
    r"|ヴィーナスS第\d+戦"
    r"|にっぽん未来プロジェクト競走"
    r"|ミッドナイトボートレース"
    r"|(?<![A-Za-z0-9])MNBR(?![A-Za-z0-9])"
    r"|一般戦"
)


def infer_grade(event_name: str | None) -> str | None:
    """開催名からグレード（SG / G1 / G2 / G3 / 一般）を推定する。判定不能なら None。"""
    if event_name is None:
        return None
    name = unicodedata.normalize("NFKC", event_name).strip()
    if not name:
        return None
    for pat, grade in _EXPLICIT_GRADE_RULES:
        if pat.search(name):
            return grade
    for pat, grade in _PRIORITY_SUBSTRING_RULES:
        if pat.search(name):
            return grade
    if _SG_RE.search(name):
        return "SG"
    if _G1_RE.search(name):
        return "G1"
    if (
        not _FACILITY_JP_RE.search(name)
        and not _FACILITY_ASCII_RE.search(name)
        and any(int(m.group(1)) >= 50 for m in _ANNIVERSARY_RE.finditer(name))
    ):
        return "G1"
    if _G2_RE.search(name):
        return "G2"
    if _G3_RE.search(name):
        return "G3"
    if _IPPAN_RE.search(name):
        return "一般"
    return None


_BLOCK_START = re.compile(r"^(\d{2})BBGN\s*$")
_BLOCK_END = re.compile(r"^(\d{2})BEND\s*$")
_BLOCK_START_LOOSE = re.compile(r"^\d{2}BBGN")
_BLOCK_END_LOOSE = re.compile(r"^\d{2}BEND")
_EVENT_MARK = re.compile(r"^\s*\*\*\*\s*番組表\s*\*\*\*\s*$")
# レース見出しの候補（schedule.py と同じ見方）。形が合わなければ ParseError にする
_RACE_CANDIDATE = re.compile(r"^[ \t]*(\d{1,2})R\s")
_RACE_HEADER = re.compile(
    r"^[ \t]*(\d{1,2})R\s+(?P<body>.*?)\s*H(?P<dist>\d{3,4})m\s+"
    r"電話投票締切予定(?P<h>\d{1,2}):(?P<m>\d{2})\s*$"
)
_ENTRY_CANDIDATE = re.compile(r"^[1-6] \d")
# 艇 登番(4) 氏名(4字) 年齢(2) 支部(2字) 体重(2) 級別 の後は固定幅
_ENTRY = re.compile(
    r"^(?P<boat>[1-6]) (?P<racer>\d{4})(?P<name>.{4})(?P<age>\d{2})(?P<branch>.{2})"
    r"(?P<weight>\d{2})(?P<cls>A1|A2|B1|B2)"
    r"(?P<nat_win>.{5})(?P<nat_2r>.{6})(?P<loc_win>.{5})(?P<loc_2r>.{6})"
    r"(?P<motor_no>.{3})(?P<motor_2r>.{6})(?P<boat_no>.{3})(?P<boat_2r>.{6})"
)
_WIN = re.compile(r"^\d{1,2}\.\d{2}$")
_RATE = re.compile(r"^\d{1,3}\.\d{2}$")
_NO = re.compile(r"^\d{1,3}$")
_FIXED_TAIL = re.compile(r"(?:^|\s)進入固定$")


_UNPUBLISHED_NOTICE_B = "この場のデータ更新は、いましばらくお待ちください。"


def is_unpublished_block(lines: list[str], start: int, end: int, jcd: str, notice: str) -> bool:
    """場ブロックが「データ未登録」の表示だけか（空でない行がちょうど 2 行：
    `ボートレース<場名>` と既知の文言）。空白（全角・NFKC 後の半角を含む）は無視して比べる。"""
    body = ["".join(ln.split()) for ln in lines[start:end] if ln.strip()]
    return len(body) == 2 and body[0] == f"ボートレース{VENUES[jcd]}" and body[1] == notice


@dataclass
class BResult:
    """unpublished_venues は「データ未登録」の表示だけだった場コード（その場の行は作らない）。"""

    races: list[dict[str, Any]] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)
    unpublished_venues: list[str] = field(default_factory=list)


def _num(pattern: re.Pattern[str], raw: str, label: str, line_no: int) -> str:
    s = raw.strip()
    if not pattern.match(s):
        raise ParseError(f"{label} の形が違う: {raw!r}", line_no)
    return s


def _parse_entry(m: re.Match[str], race_id: str, line_no: int) -> dict[str, Any]:
    g = m.groupdict()
    return {
        "race_id": race_id,
        "boat": int(g["boat"]),
        "racer_id": int(g["racer"]),
        "name": "".join(g["name"].split()),
        "age": int(g["age"]),
        "branch": "".join(g["branch"].split()),
        "weight": int(g["weight"]),
        "class": g["cls"],
        "nat_win": float(_num(_WIN, g["nat_win"], "全国勝率", line_no)),
        "nat_2r": float(_num(_RATE, g["nat_2r"], "全国2率", line_no)),
        "loc_win": float(_num(_WIN, g["loc_win"], "当地勝率", line_no)),
        "loc_2r": float(_num(_RATE, g["loc_2r"], "当地2率", line_no)),
        "motor_no": int(_num(_NO, g["motor_no"], "モーターNO", line_no)),
        "motor_2r": float(_num(_RATE, g["motor_2r"], "モーター2率", line_no)),
        "boat_no": int(_num(_NO, g["boat_no"], "ボートNO", line_no)),
        "boat_2r": float(_num(_RATE, g["boat_2r"], "ボート2率", line_no)),
    }


def parse_b(text: str, date: dt.date) -> BResult:
    """B ファイル本文（decode_official 済みでも生の復号結果でもよい）を読む。

    6 艇そろわないレース、表に無い場コード、形の違う行、STARTB/FINALB の欠け、閉じていない・
    重複した・レースの無い場ブロックは ParseError（行番号つき）。場が 0 個なら空の結果。
    「データ未登録」の表示だけの場ブロックはその場の行を作らず unpublished_venues に入れる。
    """
    lines = (
        unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    out = BResult()
    n = len(lines)
    first = next((k for k, ln in enumerate(lines) if ln.strip()), None)
    if first is None or lines[first].strip() != "STARTB":
        raise ParseError("先頭の行が STARTB でない（空または別の形式）", (first or 0) + 1)
    if not any(ln.strip() == "FINALB" for ln in lines):
        raise ParseError("FINALB が無い（途中で切れた B の可能性）", n)
    seen: set[str] = set()
    i = first + 1
    while i < n:
        line = lines[i]
        if _BLOCK_END_LOOSE.match(line):
            raise ParseError(f"開始の無い終了行: {line!r}", i + 1)
        if not _BLOCK_START_LOOSE.match(line):
            i += 1
            continue
        m = _BLOCK_START.match(line)
        if not m:
            raise ParseError(f"場の開始行に余計な文字がある: {line!r}", i + 1)
        jcd = m.group(1)
        if jcd not in VENUES:
            raise ParseError(f"場コード {jcd} が表に無い", i + 1)
        if jcd in seen:
            raise ParseError(f"場 {jcd} のブロックが重複している", i + 1)
        seen.add(jcd)
        start = i + 1
        end = start
        while (
            end < n
            and not _BLOCK_END_LOOSE.match(lines[end])
            and not _BLOCK_START_LOOSE.match(lines[end])
            and lines[end].strip() != "FINALB"
        ):
            end += 1
        e = _BLOCK_END.match(lines[end]) if end < n else None
        if e is None or e.group(1) != jcd:
            raise ParseError(f"場 {jcd} のブロックが同じ場コードの終了行で閉じていない", i + 1)
        if is_unpublished_block(lines, start, end, jcd, _UNPUBLISHED_NOTICE_B):
            out.unpublished_venues.append(jcd)
            i = end + 1
            continue
        before = len(out.races)
        _parse_block(lines, start, end, jcd, date, out)
        if len(out.races) == before:
            raise ParseError(f"場 {jcd} にレースが無い", i + 1)
        i = end + 1
    return out


def _parse_block(
    lines: list[str], start: int, end: int, jcd: str, date: dt.date, out: BResult
) -> None:
    event_name: str | None = None
    for k in range(start, end):
        if _EVENT_MARK.match(lines[k]):
            for j in range(k + 1, end):
                if lines[j].strip():
                    event_name = lines[j].strip()
                    break
            break
    if event_name is None:
        raise ParseError(f"場 {jcd} の開催名（*** 番組表 *** の次の行）が無い", start)
    grade = infer_grade(event_name)

    current: dict[str, Any] | None = None
    boats: list[dict[str, Any]] = []
    seen: set[int] = set()

    def finish() -> None:
        if current is None:
            return
        if sorted(e["boat"] for e in boats) != [1, 2, 3, 4, 5, 6]:
            got = sorted(e["boat"] for e in boats)
            raise ParseError(
                f"{jcd} {current['rno']}R の艇が 6 艇そろわない: {got}", current["_line"]
            )
        out.races.append({k: v for k, v in current.items() if k != "_line"})
        out.entries.extend(boats)

    for k in range(start, end):
        line = lines[k]
        line_no = k + 1
        if _RACE_CANDIDATE.match(line):
            finish()
            h = _RACE_HEADER.match(line)
            if not h:
                raise ParseError(f"レース見出しの形が違う: {line!r}", line_no)
            rno = int(h.group(1))
            if not 1 <= rno <= 12:
                raise ParseError(f"レース番号 {rno} が範囲外", line_no)
            if rno in seen:
                raise ParseError(f"{jcd} {rno}R が重複している", line_no)
            seen.add(rno)
            hour, minute = int(h.group("h")), int(h.group("m"))
            if hour > 23 or minute > 59:
                raise ParseError(f"締切時刻が不正: {hour}:{minute:02d}", line_no)
            body = h.group("body").strip()
            fixed = bool(_FIXED_TAIL.search(body))
            if fixed:
                body = _FIXED_TAIL.sub("", body).strip()
            current = {
                "race_id": f"{date:%Y%m%d}{jcd}{rno:02d}",
                "date": date,
                "jcd": jcd,
                "venue": VENUES[jcd],
                "rno": rno,
                "race_name": body,
                "grade": grade,
                "distance": int(h.group("dist")),
                "close_time": dt.time(hour, minute),
                "event_name": event_name,
                "entry_fixed": fixed,
                "_line": line_no,
            }
            boats = []
        elif _ENTRY_CANDIDATE.match(line):
            if current is None:
                raise ParseError("レース見出しの前に選手行がある", line_no)
            e = _ENTRY.match(line)
            if not e:
                raise ParseError(f"選手行の形が違う: {line!r}", line_no)
            boats.append(_parse_entry(e, current["race_id"], line_no))
    finish()
