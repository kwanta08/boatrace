"""K ファイル（競走成績）を races の K 側の値 / results / payouts の行（dict）に読む。"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from boatev.parse_b import VENUES, is_unpublished_block
from boatev.textnorm import ParseError

_BLOCK_START = re.compile(r"^(\d{2})KBGN\s*$")
_BLOCK_END = re.compile(r"^(\d{2})KEND\s*$")
_BLOCK_ANY = re.compile(r"^\d{2}K(?:BGN|END)")
_SUMMARY_MARK = re.compile(r"^\s*\[払戻金\]")
_DATE_LINE = re.compile(r"(\d{4})/\s*(\d{1,2})/\s*(\d{1,2})")

# レース見出しの候補。形が合わなければ ParseError にする
_RACE_CANDIDATE = re.compile(r"^\s*(\d{1,2})R\s")
_RACE_HEADER = re.compile(
    r"^\s*(\d{1,2})R\s+(?P<body>.*?)\s*H(?P<dist>\d{3,4})m\s+(?P<weather>\S+)\s+"
    r"風\s+(?P<dir>\S+)\s+(?P<ws>\d+)m\s+波\s+(?P<wave>\d+)cm\s*$"
)
_FIXED_TAIL = re.compile(r"(?:^|\s)進入固定$")
_COLUMN_HEADER = re.compile(r"^\s*着\s+艇\s+登番")
_DASHES = re.compile(r"^-{10,}\s*$")

# 要約表。着順の昇順で 3連単・3連複・2連単・2連複が並ぶ（同着の継続行では 2 券種が空白のことがある）
_SUM_CANCEL = re.compile(r"^\s*(\d{1,2})R\s+中\s*止\s*$")
_SUM_ROW = re.compile(r"^\s*(\d{1,2})R(?=\s+(?:[1-6]-[1-6]|不成立|特払い))")
_SUM_CONT = re.compile(r"^\s+(?=[1-6]-[1-6])")
_SUM_TOKEN = re.compile(r"([1-6](?:-[1-6]){1,2})\s+(\d+)|(不成立|特払い)")
_KIND_OF = {"不成立": "fuseiritsu", "特払い": "tokubarai"}
_SUM_BET_TYPES = ("trifecta", "trio", "exacta", "quinella")
# トークンの開始位置（行頭からの表示幅。全角・W は 2 桁）で券種を決める。
# 「不成立」「特払い」は全角 3 文字（6 桁）なので、文字数で数えると後ろのトークンがずれる
_SUM_BANDS = ((24, "trifecta"), (41, "trio"), (57, "exacta"), (10_000, "quinella"))

_LABELS = {
    "単勝": "win",
    "複勝": "place",
    "2連単": "exacta",
    "2連複": "quinella",
    "拡連複": "wide",
    "3連単": "trifecta",
    "3連複": "trio",
}
_COMBO_PARTS = {"exacta": 2, "quinella": 2, "wide": 2, "trifecta": 3, "trio": 3}
_PAY_LABELED = re.compile(
    r"^\s+(?P<label>単勝|複勝|2連単|2連複|拡連複|3連単|3連複)\s+(?P<rest>\S.*?)\s*$"
)
_KIND_JA = {"fuseiritsu": "不成立", "tokubarai": "特払い"}
_TOKUBARAI = re.compile(r"特払い\s+(\d+)")
_PAY_CONT = re.compile(r"^\s+(?P<rest>[1-6].*?)\s*$")
_BOAT_YEN = re.compile(r"([1-6])\s+(\d+)")
_BOAT_YEN_ALL = re.compile(r"[1-6]\s+\d+(?:\s+[1-6]\s+\d+)*")
_COMBO_ROW = re.compile(r"^(?P<combo>[1-6](?:-[1-6]){1,2})\s+(?P<yen>\d+)\s+人気\s+(?P<pop>\d+)$")

_UNPUBLISHED_NOTICE_K = "データは、この場の全レース終了後に登録されます。"
_NOT_ESTABLISHED = re.compile(r"^\s*レース不成立\s*$")
_RESULT_CANDIDATE = re.compile(r"^\s{1,4}\S{1,2}\s+[1-6]\s\d{4}\s")
_RESULT = re.compile(
    r"^\s{1,4}(?P<fin>\S{1,2})\s+(?P<boat>[1-6])\s(?P<racer>\d{4})\s(?P<name>.+?)"
    r"\s+(?P<motor>\d{1,3})\s+(?P<bno>\d{1,3})\s+(?P<exh>\d\.\d\d|K \.)"
    r"\s+(?P<course>[1-6]?)\s+(?P<st>[FL]?\d\.\d\d|[FLK] \.)"
    r"\s+(?P<time>\d\.\d\d\.\d|\.\s+\.)\s*$"
)
_TIME = re.compile(r"^(\d)\.(\d\d)\.(\d)$")

_NORMAL_FINISH = {f"{i:02d}": i for i in range(1, 7)}
# 着 00：着順が付かなかった艇（実データではレース不成立のレースにだけ出る）
_NO_RANK = "00"
_STATUS_CODES = {
    "F": "F",
    "L0": "L",
    "L1": "L",
    "K0": "K",
    "K1": "K",
    "S0": "S",
    "S1": "S",
    "S2": "S",
}


@dataclass
class KResult:
    """races は K 側の値だけ（jcd, rno, race_id, weather, wind_dir, wind_speed, wave, canceled,
    race_name, distance, entry_fixed）。summary_payouts は要約表の 4 券種（継続行を含む）。"""

    races: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    payouts: list[dict[str, Any]] = field(default_factory=list)
    summary_payouts: list[dict[str, Any]] = field(default_factory=list)
    # 「データ未登録」の表示だけだった場コード（その場の行は作らない）
    unpublished_venues: list[str] = field(default_factory=list)


def _st_value(text: str, line_no: int) -> float | None:
    if text.endswith("."):  # 「L .」「K .」「F .」
        return None
    if text[0] in "FL":
        v = float(text[1:])
        return -v if text[0] == "F" else v
    return float(text)


def _race_time(text: str) -> float | None:
    m = _TIME.match(text)
    if not m:
        return None
    return round(int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 10, 1)


def _parse_result(m: re.Match[str], race_id: str, line_no: int) -> dict[str, Any]:
    fin = m.group("fin")
    exh, st_text, course = m.group("exh"), m.group("st"), m.group("course")
    if fin in _NORMAL_FINISH:
        finish: int | None = _NORMAL_FINISH[fin]
        status: str | None = None
        code: str | None = None
    elif fin == _NO_RANK:
        finish, status, code = None, None, fin
    elif fin in _STATUS_CODES:
        finish, status, code = None, _STATUS_CODES[fin], fin
    else:
        raise ParseError(f"着の記号が未知: {fin!r}", line_no)
    absent = status == "K"
    # 欠場（K）は展示タイムが数値のことがある（進入・ST は空）。K 以外で「K .」は不可
    if exh == "K ." and not absent:
        raise ParseError(f"着 {fin} と展示タイムの欄が合わない: {exh!r}", line_no)
    if absent != (st_text == "K ."):
        raise ParseError(f"着 {fin} と ST の欄が合わない: {st_text!r}", line_no)
    if absent:
        if course:
            raise ParseError(f"着 {fin} と進入の欄が合わない: {course!r}", line_no)
    elif not course and not (status == "L" and st_text == "L ."):
        # 進入が空でよいのは、L0・L1 で ST も「L .」のときだけ
        raise ParseError(f"着 {fin} と進入の欄が合わない: {course!r}", line_no)
    if st_text[0] == "F" and status != "F" or status == "F" and st_text[0] != "F":
        raise ParseError(f"着 {fin} と ST の記号が合わない: {st_text!r}", line_no)
    if st_text[0] == "L" and status != "L":
        raise ParseError(f"着 {fin} と ST の記号が合わない: {st_text!r}", line_no)
    return {
        "race_id": race_id,
        "boat": int(m.group("boat")),
        "racer_id": int(m.group("racer")),
        "finish": finish,
        "status": status,
        "status_code": code,
        "course": int(course) if course else None,
        "exhibition_time": None if exh == "K ." else float(exh),
        "st": _st_value(st_text, line_no),
        "race_time": _race_time(m.group("time")),
    }


def parse_k(text: str, date: dt.date) -> KResult:
    """K ファイル本文（decode_official 済みでも生の復号結果でもよい）を読む。

    表に無い場コード、6 艇そろわないレース、未知の着の記号、形の違う払戻行、
    要約表に載ったのに詳細ブロックも中止表示も無いレース、払戻キーの重複は ParseError。
    場全体の中止（要約表が全 R 中止で詳細ブロックが 0 個）は正常。
    「データ未登録」の表示だけの場ブロックはその場の行を作らず unpublished_venues に入れる。
    """
    lines = (
        unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    out = KResult()
    seen_venues: set[str] = set()
    pay_keys: set[tuple[str, str, str]] = set()
    n = len(lines)
    i = 0
    while i < n and not lines[i].strip():
        i += 1
    if i >= n or lines[i].strip() != "STARTK":
        raise ParseError("先頭の行が STARTK でない", i + 1 if i < n else None)
    i += 1
    closed = False
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.strip() == "FINALK":
            if closed:
                raise ParseError("FINALK が 2 回以上ある", i + 1)
            closed = True
            i += 1
            continue
        if closed:
            raise ParseError(f"FINALK の後に行がある: {line!r}", i + 1)
        m = _BLOCK_START.match(line)
        if not m:
            raise ParseError(f"場ブロックの外に未知の行がある: {line!r}", i + 1)
        jcd = m.group(1)
        if jcd not in VENUES:
            raise ParseError(f"場コード {jcd} が表に無い", i + 1)
        if jcd in seen_venues:
            raise ParseError(f"場 {jcd} のブロックが重複している", i + 1)
        seen_venues.add(jcd)
        start = i + 1
        end = start
        while end < n and not _BLOCK_ANY.match(lines[end]) and lines[end].strip() != "FINALK":
            end += 1
        if end >= n or not (e := _BLOCK_END.match(lines[end])):
            raise ParseError(f"場 {jcd} のブロックが KEND で閉じていない", end + 1)
        if e.group(1) != jcd:
            raise ParseError(
                f"場 {jcd} のブロックが別の場 {e.group(1)} の KEND で閉じている", end + 1
            )
        if is_unpublished_block(lines, start, end, jcd, _UNPUBLISHED_NOTICE_K):
            out.unpublished_venues.append(jcd)
        else:
            _parse_block(lines, start, end, jcd, date, out, pay_keys)
        i = end + 1
    if not closed:
        raise ParseError("FINALK が無い（途中で切れたファイルの可能性）")
    return out


def _band(col: int) -> str:
    for limit, name in _SUM_BANDS:
        if col < limit:
            return name
    raise AssertionError("unreachable")


def _display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _summary_tokens(
    line: str, skip: int, race_id: str, line_no: int
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """要約表の 1 行を (組番の行, {券種: "fuseiritsu" | "tokubarai"}) に読む。"""
    body = " " * skip + line[skip:]
    if _SUM_TOKEN.sub("", body).strip():
        raise ParseError(f"払戻金の要約表の行の形が違う: {line!r}", line_no)
    rows = []
    kinds: dict[str, str] = {}
    for tok in _SUM_TOKEN.finditer(body):
        bet = _band(_display_width(body[: tok.start()]))
        if tok.group(3):
            kind = _KIND_OF[tok.group(3)]
            if kind == "tokubarai" and bet in ("trifecta", "trio"):
                raise ParseError(f"要約表の特払いが券種 {bet} の位置にある: {line!r}", line_no)
            if bet in kinds:
                raise ParseError(f"要約表の券種 {bet} が 1 行に 2 回ある: {line!r}", line_no)
            kinds[bet] = kind
            continue
        combo = tok.group(1)
        if combo.count("-") + 1 != _COMBO_PARTS[bet]:
            raise ParseError(f"要約表の組番 {combo} が券種 {bet} の位置と合わない", line_no)
        rows.append(
            {"race_id": race_id, "bet_type": bet, "combo": combo, "payout_yen": int(tok.group(2))}
        )
    return rows, kinds


def _settle_specials(
    cur: dict[str, Any],
    rows: list[dict[str, Any]],
    specials: dict[str, tuple[str, int | None, int]],
    win_multi: tuple[set[int], int] | None,
    add_pay: Any,
) -> None:
    """結果行がそろったレースで、単勝の複数艇の検査と特払いの組番の導出をする。"""
    first = [r["boat"] for r in rows if r["finish"] == 1]
    second = [r["boat"] for r in rows if r["finish"] == 2]
    if win_multi is not None and win_multi[0] != set(first):
        raise ParseError(
            f"{cur['rno']}R の単勝の行の艇が 1 着の艇と違う: {sorted(win_multi[0])} {first}",
            win_multi[1],
        )
    for bet, (kind, yen, line_no) in specials.items():
        if kind != "tokubarai":
            continue
        assert yen is not None
        need_second = bet != "win"
        if len(first) != 1 or (need_second and len(second) != 1):
            raise ParseError(f"{cur['rno']}R の {bet} の特払いの組番が着順から決まらない", line_no)
        a = first[0]
        b = second[0] if need_second else None
        if bet == "win":
            add_pay("win", str(a), yen, None, line_no)
        elif bet == "place":
            add_pay("place", str(a), yen, None, line_no)
            add_pay("place", str(b), yen, None, line_no)
        elif bet == "exacta":
            add_pay("exacta", f"{a}-{b}", yen, None, line_no)
        else:  # quinella
            add_pay("quinella", f"{min(a, b)}-{max(a, b)}", yen, None, line_no)  # type: ignore[type-var]


def _parse_block(
    lines: list[str],
    start: int,
    end: int,
    jcd: str,
    date: dt.date,
    out: KResult,
    pay_keys: set[tuple[str, str, str]],
) -> None:
    def rid(rno: int) -> str:
        return f"{date:%Y%m%d}{jcd}{rno:02d}"

    mode = "pre"  # pre → summary → race
    summary: dict[int, tuple[bool, int]] = {}  # rno -> (中止か, 行番号)
    last_summary_rno: int | None = None
    details: dict[int, dict[str, Any]] = {}
    detail_lines: dict[int, int] = {}
    cur: dict[str, Any] | None = None
    rows: list[dict[str, Any]] = []
    pays: list[dict[str, Any]] = []
    last_bet: str | None = None
    # 詳細の「<券種> 不成立」「<券種> 特払い N」：券種 -> (種別, 金額, 行番号)
    specials: dict[str, tuple[str, int | None, int]] = {}
    win_multi: tuple[set[int], int] | None = None  # 単勝の 1 行に 2 艇以上（艇の集合, 行番号）
    not_est: int | None = None  # 詳細の「レース不成立」の行番号
    sum_kinds: dict[int, dict[str, str]] = {}  # 要約表の rno -> {券種: 種別}
    detail_kinds: dict[int, dict[str, str]] = {}

    def add_pay(bet: str, combo: str, yen: int, pop: int | None, line_no: int) -> None:
        key = (cur["race_id"], bet, combo)  # type: ignore[index]
        if key in pay_keys:
            raise ParseError(f"払戻のキーが重複している: {key}", line_no)
        pay_keys.add(key)
        pays.append(
            {
                "race_id": key[0],
                "bet_type": bet,
                "combo": combo,
                "payout_yen": yen,
                "popularity": pop,
            }
        )

    def finish() -> None:
        nonlocal cur, rows, pays, last_bet, specials, win_multi, not_est
        if cur is None:
            return
        got = sorted(r["boat"] for r in rows)
        if got != [1, 2, 3, 4, 5, 6]:
            raise ParseError(f"{jcd} {cur['rno']}R の艇が 6 艇そろわない: {got}", cur["_line"])
        no_rank = [r for r in rows if r["status_code"] == _NO_RANK]
        if not_est is None and no_rank:
            raise ParseError(
                f"{jcd} {cur['rno']}R はレース不成立でないのに着 00 がある", cur["_line"]
            )
        if not_est is not None:
            if any(r["finish"] is not None for r in rows):
                raise ParseError(
                    f"{jcd} {cur['rno']}R はレース不成立なのに着 01〜06 の艇がある", not_est
                )
            cur["canceled"] = True
        _settle_specials(cur, rows, specials, win_multi, add_pay)
        if not_est is not None:
            # レース不成立のレースの要約表は 4 券種とも「不成立」
            detail_kinds[cur["rno"]] = dict.fromkeys(_SUM_BET_TYPES, "fuseiritsu")
        else:
            detail_kinds[cur["rno"]] = {b: v[0] for b, v in specials.items()}
        detail_lines[cur["rno"]] = cur["_line"]
        details[cur["rno"]] = {k: v for k, v in cur.items() if k != "_line"}
        out.results.extend(rows)
        out.payouts.extend(pays)
        cur, rows, pays, last_bet = None, [], [], None
        specials, win_multi, not_est = {}, None, None

    for k in range(start, end):
        line = lines[k]
        line_no = k + 1
        if not line.strip():
            continue
        if mode == "pre":
            d = _DATE_LINE.search(line)
            if d and (int(d.group(1)), int(d.group(2)), int(d.group(3))) != (
                date.year,
                date.month,
                date.day,
            ):
                raise ParseError(f"場 {jcd} の日付 {d.group(0)} がファイル名の日付と違う", line_no)
            if _SUMMARY_MARK.match(line):
                mode = "summary"
                continue
            if not _RACE_CANDIDATE.match(line):
                continue
            mode = "race"
        elif mode == "summary":
            c = _SUM_CANCEL.match(line)
            r = _SUM_ROW.match(line)
            if c:
                rno = int(c.group(1))
                if not 1 <= rno <= 12:
                    raise ParseError(f"要約表のレース番号 {rno} が範囲外", line_no)
                if rno in summary:
                    raise ParseError(f"要約表に {rno}R が重複している", line_no)
                summary[rno] = (True, line_no)
                last_summary_rno = rno
                continue
            if r:
                rno = int(r.group(1))
                if not 1 <= rno <= 12:
                    raise ParseError(f"要約表のレース番号 {rno} が範囲外", line_no)
                if rno in summary:
                    raise ParseError(f"要約表に {rno}R が重複している", line_no)
                summary[rno] = (False, line_no)
                last_summary_rno = rno
                srows, kinds = _summary_tokens(line, r.end(), rid(rno), line_no)
                out.summary_payouts.extend(srows)
                sum_kinds[rno] = kinds
                continue
            r = _SUM_CONT.match(line)
            if r:
                if last_summary_rno is None or summary[last_summary_rno][0]:
                    raise ParseError("要約表の継続行の前にレースの行が無い", line_no)
                srows, kinds = _summary_tokens(line, 0, rid(last_summary_rno), line_no)
                out.summary_payouts.extend(srows)
                for bet in kinds:
                    if bet in sum_kinds[last_summary_rno]:
                        raise ParseError(f"要約表の券種 {bet} が重複している", line_no)
                sum_kinds[last_summary_rno].update(kinds)
                continue
            if not _RACE_CANDIDATE.match(line):
                raise ParseError(f"払戻金の要約表の行の形が違う: {line!r}", line_no)
            mode = "race"

        # ここからレース詳細
        if _RACE_CANDIDATE.match(line):
            finish()
            h = _RACE_HEADER.match(line)
            if not h:
                raise ParseError(f"レース見出しの形が違う: {line!r}", line_no)
            rno = int(h.group(1))
            if not 1 <= rno <= 12:
                raise ParseError(f"レース番号 {rno} が範囲外", line_no)
            if rno in details:
                raise ParseError(f"{jcd} {rno}R が重複している", line_no)
            body = h.group("body").strip()
            fixed = bool(_FIXED_TAIL.search(body))
            if fixed:
                body = _FIXED_TAIL.sub("", body).strip()
            cur = {
                "jcd": jcd,
                "rno": rno,
                "race_id": rid(rno),
                "weather": h.group("weather"),
                "wind_dir": h.group("dir"),
                "wind_speed": int(h.group("ws")),
                "wave": int(h.group("wave")),
                "canceled": False,
                "race_name": body,
                "distance": int(h.group("dist")),
                "entry_fixed": fixed,
                "_line": line_no,
            }
            rows, pays, last_bet = [], [], None
            specials, win_multi, not_est = {}, None, None
            continue
        if cur is None:
            raise ParseError(f"レース見出しの前に未知の行がある: {line!r}", line_no)
        if _NOT_ESTABLISHED.match(line):
            if not_est is not None:
                raise ParseError("レース不成立が 1 レースに 2 回ある", line_no)
            if pays or specials:
                raise ParseError("レース不成立のレースに払戻の行がある", line_no)
            not_est = line_no
            last_bet = None
            continue
        if _COLUMN_HEADER.match(line) or _DASHES.match(line):
            continue
        if _RESULT_CANDIDATE.match(line):
            m = _RESULT.match(line)
            if not m:
                raise ParseError(f"結果行の形が違う: {line!r}", line_no)
            rows.append(_parse_result(m, cur["race_id"], line_no))
            continue
        if not_est is not None:
            raise ParseError(f"レース不成立のレースに結果行以外の行がある: {line!r}", line_no)
        lab = _PAY_LABELED.match(line)
        if lab:
            bet = _LABELS[lab.group("label")]
            rest = lab.group("rest")
        else:
            cont = _PAY_CONT.match(line)
            if not cont or last_bet is None:
                raise ParseError(f"未知の行: {line!r}", line_no)
            bet, rest = last_bet, cont.group("rest")
        if lab and (rest == "不成立" or _TOKUBARAI.fullmatch(rest)):
            if bet == "win" and rest == "不成立":
                raise ParseError(f"単勝の不成立は未対応: {line!r}", line_no)
            if rest != "不成立" and bet in ("wide", "trifecta", "trio"):
                raise ParseError(f"{lab.group('label')} の特払いは未対応: {line!r}", line_no)
            if bet in specials or any(p["bet_type"] == bet for p in pays):
                raise ParseError(f"{lab.group('label')} の行が重複している: {line!r}", line_no)
            tb = _TOKUBARAI.fullmatch(rest)
            specials[bet] = (
                ("tokubarai", int(tb.group(1)), line_no) if tb else ("fuseiritsu", None, line_no)
            )
            last_bet = None
            continue
        if bet in specials:
            raise ParseError(f"不成立・特払いの券種に払戻の行が続いている: {line!r}", line_no)
        if bet in ("win", "place"):
            if not _BOAT_YEN_ALL.fullmatch(rest):
                raise ParseError(f"払戻行の形が違う: {line!r}", line_no)
            pairs = _BOAT_YEN.findall(rest)
            if bet == "win" and len(pairs) != 1:
                if lab is None or win_multi is not None:
                    raise ParseError(f"単勝の払戻行の形が違う: {line!r}", line_no)
                win_multi = ({int(b) for b, _ in pairs}, line_no)
            for boat, yen in pairs:
                add_pay(bet, boat, int(yen), None, line_no)
        else:
            c = _COMBO_ROW.match(rest)
            if not c or c.group("combo").count("-") + 1 != _COMBO_PARTS[bet]:
                raise ParseError(f"払戻行の形が違う: {line!r}", line_no)
            add_pay(bet, c.group("combo"), int(c.group("yen")), int(c.group("pop")), line_no)
        last_bet = bet
    finish()

    if not summary:
        raise ParseError(f"場 {jcd} に払戻金の要約表（レースの行）が無い", start)
    for rno, (canceled, line_no) in summary.items():
        if canceled and rno in details:
            raise ParseError(f"{jcd} {rno}R は要約表で中止だが詳細ブロックがある", line_no)
        if not canceled and rno not in details:
            raise ParseError(f"{jcd} {rno}R は要約表にあるが詳細ブロックも中止表示も無い", line_no)
    for rno, line_no in detail_lines.items():
        if rno not in summary:
            raise ParseError(f"{jcd} {rno}R の詳細ブロックがあるが要約表に行が無い", line_no)
    for rno, (canceled, line_no) in summary.items():
        if canceled:
            continue
        for bet in _SUM_BET_TYPES:
            for kind in ("fuseiritsu", "tokubarai"):
                s_has = sum_kinds.get(rno, {}).get(bet) == kind
                d_has = detail_kinds[rno].get(bet) == kind
                if s_has != d_has:
                    raise ParseError(
                        f"{jcd} {rno}R の {bet} の {_KIND_JA[kind]} が要約表と詳細で食い違う",
                        line_no,
                    )
    for rno in sorted(set(details) | {r for r, (c, _) in summary.items() if c}):
        if rno in details:
            out.races.append(details[rno])
        else:
            out.races.append(
                {
                    "jcd": jcd,
                    "rno": rno,
                    "race_id": rid(rno),
                    "weather": None,
                    "wind_dir": None,
                    "wind_speed": None,
                    "wave": None,
                    "canceled": True,
                    "race_name": None,
                    "distance": None,
                    "entry_fixed": None,
                }
            )
