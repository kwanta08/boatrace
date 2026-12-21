import datetime as dt
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

from boatev.parse_b import VENUES
from boatev.parse_k import parse_k
from boatev.textnorm import ParseError, decode_official

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "parse" / "K260115.TXT"
DATE = dt.date(2026, 1, 15)

RACE_KEYS = {
    "jcd",
    "rno",
    "race_id",
    "weather",
    "wind_dir",
    "wind_speed",
    "wave",
    "canceled",
    "race_name",
    "distance",
    "entry_fixed",
}
RESULT_KEYS = [
    "race_id",
    "boat",
    "racer_id",
    "finish",
    "status",
    "status_code",
    "course",
    "exhibition_time",
    "st",
    "race_time",
]
PAY_KEYS = ["race_id", "bet_type", "combo", "payout_yen", "popularity"]

# 04 場（平和島）の K 側の値：rno -> (天候, 風向, 風速, 波, レース名, 進入固定)。8R は中止
RACES_04 = {
    1: ("晴", "南", 2, 1, "一般戦", False),
    2: ("晴", "南東", 2, 1, "ぷらす 戦", False),
    3: ("曇り", "北西", 3, 3, "進入固定戦隊", True),
    4: ("曇り", "無風", 0, 1, "予選", True),
    5: ("雨", "北", 5, 10, "一般戦", False),
    6: ("雨", "東", 1, 2, "一般戦", False),
    7: ("晴", "西", 4, 4, "一般戦", False),
    9: ("晴", "北東", 1, 2, "一般~特選", False),  # 原文は cp932 の「～」(0x8160)。NFKC で ~ になる
    10: ("曇り", "南西", 2, 2, "準優勝戦", False),
    11: ("曇り", "南", 1, 1, "準優勝戦", False),
    12: ("晴", "北", 1, 1, "優勝戦", False),
}


@pytest.fixture(scope="module")
def raw() -> bytes:
    return FIXTURE.read_bytes()


@pytest.fixture(scope="module")
def text(raw) -> str:
    return decode_official(raw)


@pytest.fixture(scope="module")
def result(text):
    return parse_k(text, DATE)


def _results(result, race_id):
    return [r for r in result.results if r["race_id"] == race_id]


def _pays(result, race_id):
    return [
        (p["bet_type"], p["combo"], p["payout_yen"], p["popularity"])
        for p in result.payouts
        if p["race_id"] == race_id
    ]


def _once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def _line_no(text: str, needle: str) -> int:
    for i, ln in enumerate(text.split("\r\n")):
        if needle in ln:
            return i + 1
    raise AssertionError(needle)


def test_fullwidth_payout_labels(raw, text, result):
    decoded = raw.decode("cp932")
    # 元のファイルは全角の券種名・全角スペースの「中　止」を持つ。CRLF で書かれている
    assert "２連単" in decoded and "２連複" in decoded and "３連単" in decoded
    assert "３連複" in decoded and "中　止" in decoded
    assert raw.count(b"\r\n") == raw.count(b"\n")
    assert "２連単" not in text and "３連複" not in text and "中　止" not in text
    kinds = {p["bet_type"] for p in result.payouts}
    assert kinds == {"win", "place", "exacta", "quinella", "wide", "trifecta", "trio"}
    assert ("exacta", "4-2", 1100, 11) in _pays(result, "202601150401")
    assert ("trio", "2-3-4", 2100, 4) in _pays(result, "202601150401")


def test_cp932_specific_characters(raw, text):
    # shift_jis では読めない（または別の文字になる）文字を cp932 で読んでいる
    decoded = raw.decode("cp932")
    assert "髙" in decoded and "～" in decoded
    with pytest.raises(UnicodeDecodeError):
        raw.decode("shift_jis")
    assert "髙" in text and "一般~特選" in text and "～" not in text


def test_synthetic_k_values(result):
    assert len(result.races) == 24
    assert len(result.results) == 66  # 04 の 11 レース（8R は中止）× 6 艇
    assert len(result.payouts) == 114
    for r in result.races:
        assert set(r) == RACE_KEYS
    got = [r for r in result.races if r["jcd"] == "04"]
    assert [r["rno"] for r in got] == list(range(1, 13))
    for r in got:
        assert r["race_id"] == f"20260115{r['jcd']}{r['rno']:02d}"
        if r["rno"] == 8:
            continue
        weather, wdir, ws, wave, name, fixed = RACES_04[r["rno"]]
        assert (
            r["weather"],
            r["wind_dir"],
            r["wind_speed"],
            r["wave"],
            r["race_name"],
            r["entry_fixed"],
        ) == (weather, wdir, ws, wave, name, fixed)
        assert r["distance"] == 1800 and r["canceled"] is False
    # 無風は風向「無風」・風速 0
    r4 = got[3]
    assert (r4["wind_dir"], r4["wind_speed"]) == ("無風", 0)
    assert isinstance(got[4]["wave"], int) and got[4]["wave"] == 10

    # 04 の 1R：全列（登番は 3000 + rno × 10 + 艇番）
    want = [
        # boat, racer, finish, status, code, course, exh, st, time
        (4, 3014, 1, None, None, 4, 6.94, 0.09, 109.1),
        (2, 3012, 2, None, None, 2, 6.92, 0.07, 109.8),
        (3, 3013, 3, None, None, 3, 6.93, 0.08, 110.5),
        (5, 3015, 4, None, None, 5, 6.95, 0.10, 111.2),
        (6, 3016, 5, None, None, 6, 6.96, 0.11, None),
        (1, 3011, 6, None, None, 1, 6.91, 0.06, None),
    ]
    assert _results(result, "202601150401") == [
        dict(zip(RESULT_KEYS, ("202601150401", *w), strict=True)) for w in want
    ]
    # 2R：進入が艇番と違う（1 号艇が 2 コース、2 号艇が 1 コース）
    r2 = {r["boat"]: r for r in _results(result, "202601150402")}
    assert (r2[1]["course"], r2[2]["course"]) == (2, 1)
    # 型
    for r in result.results:
        assert isinstance(r["racer_id"], int) and isinstance(r["boat"], int)
        assert r["finish"] is None or isinstance(r["finish"], int)
        assert r["race_time"] is None or isinstance(r["race_time"], float)
    # 全レースの艇番は 1〜6 がそろう
    boats: dict[str, list[int]] = {}
    for r in result.results:
        boats.setdefault(r["race_id"], []).append(r["boat"])
    assert len(boats) == 11 and all(sorted(b) == [1, 2, 3, 4, 5, 6] for b in boats.values())


def test_synthetic_payouts(result):
    assert _pays(result, "202601150401") == [
        ("win", "4", 110, None),
        ("place", "4", 120, None),
        ("place", "2", 130, None),
        ("exacta", "4-2", 1100, 11),
        ("quinella", "2-4", 600, 6),
        ("wide", "2-4", 210, 3),
        ("wide", "3-4", 310, 5),
        ("wide", "2-3", 260, 4),
        ("trifecta", "4-2-3", 6000, 21),
        ("trio", "2-3-4", 2100, 4),
    ]
    # 12R
    assert _pays(result, "202601150412") == [
        ("win", "6", 220, None),
        ("place", "6", 230, None),
        ("place", "5", 240, None),
        ("exacta", "6-5", 2200, 22),
        ("quinella", "5-6", 1700, 17),
        ("wide", "5-6", 320, 4),
        ("wide", "4-6", 420, 6),
        ("wide", "4-5", 370, 5),
        ("trifecta", "6-5-4", 17000, 32),
        ("trio", "4-5-6", 3200, 15),
    ]
    for p in result.payouts:
        assert list(p) == PAY_KEYS
        assert isinstance(p["payout_yen"], int)
        assert (p["popularity"] is None) == (p["bet_type"] in ("win", "place"))
    counts = Counter(p["bet_type"] for p in result.payouts)
    assert counts == {
        "win": 11,
        "place": 22,
        "exacta": 11,
        "quinella": 11,
        "wide": 35,
        "trifecta": 12,
        "trio": 12,
    }
    keys = [(p["race_id"], p["bet_type"], p["combo"]) for p in result.payouts]
    assert len(keys) == len(set(keys))
    # 中止のレース・場の払戻は無い
    assert not [
        p for p in result.payouts if p["race_id"][8:] in ("0408",) or p["race_id"][8:10] == "20"
    ]


def test_status_codes(result):
    by = {(int(r["race_id"][10:]), r["boat"]): r for r in result.results}

    def row(rno, boat):
        r = by[(rno, boat)]
        return (
            r["finish"],
            r["status"],
            r["status_code"],
            r["course"],
            r["exhibition_time"],
            r["st"],
            r["race_time"],
        )

    # F（2 艇）：ST は負、着順なし
    assert row(2, 5) == (None, "F", "F", 5, 6.95, -0.02, None)
    assert row(2, 6) == (None, "F", "F", 6, 6.96, -0.05, None)
    # L0（時間あり）は ST が正、L1（時間なし）は ST が null
    assert row(3, 5) == (None, "L", "L0", 5, 6.95, 1.14, None)
    assert row(5, 1) == (None, "L", "L1", 1, 6.91, None, None)
    # K0・K1（欠場）：進入・展示・ST・タイムが全部 null
    assert row(4, 6) == (None, "K", "K0", None, None, None, None)
    assert row(5, 3) == (None, "K", "K1", None, None, None, None)
    # S0・S1・S2（失格）：進入と ST はある
    assert row(4, 2) == (None, "S", "S0", 2, 6.92, 0.07, None)
    assert row(7, 4) == (None, "S", "S1", 4, 6.94, 0.09, None)
    assert row(7, 3) == (None, "S", "S2", 3, 6.93, 0.08, None)
    codes = Counter(r["status_code"] for r in result.results if r["status_code"])
    assert codes == {
        c: (2 if c == "F" else 1) for c in ("F", "L0", "L1", "K0", "K1", "S0", "S1", "S2")
    }
    # 通常の着順は status・status_code が null、finish は 1〜6
    for r in result.results:
        if r["status_code"] is None:
            assert r["status"] is None and r["finish"] in range(1, 7)
        else:
            assert r["finish"] is None and r["status"] == r["status_code"][0]
    # 着外（5・6 着）の race_time は null、1〜4 着は秒
    r1 = {r["finish"]: r for r in _results(result, "202601150401")}
    assert r1[5]["race_time"] is None and r1[4]["race_time"] == 111.2


def test_dead_heat(result):
    rows = _results(result, "202601150406")
    assert [(r["finish"], r["boat"]) for r in rows] == [
        (1, 3),
        (2, 1),
        (3, 5),
        (3, 2),
        (5, 4),
        (6, 6),
    ]
    assert rows[2]["race_time"] == rows[3]["race_time"] == 111.0
    assert _pays(result, "202601150406") == [
        ("win", "3", 160, None),
        ("place", "3", 170, None),
        ("place", "1", 180, None),
        ("exacta", "3-1", 1600, 16),
        ("quinella", "1-3", 1100, 11),
        ("wide", "1-3", 260, 2),
        ("wide", "3-5", 360, 5),
        ("wide", "1-5", 310, 4),
        ("wide", "2-3", 340, 6),
        ("wide", "1-2", 290, 3),
        ("trifecta", "3-1-5", 7600, 22),
        ("trifecta", "3-1-2", 6400, 20),
        ("trio", "1-3-5", 2600, 9),
        ("trio", "1-2-3", 2100, 6),
    ]


def test_canceled_race(result):
    r8 = next(r for r in result.races if r["race_id"] == "202601150408")
    assert r8 == {
        "jcd": "04",
        "rno": 8,
        "race_id": "202601150408",
        "weather": None,
        "wind_dir": None,
        "wind_speed": None,
        "wave": None,
        "canceled": True,
        "race_name": None,
        "distance": None,
        "entry_fixed": None,
    }
    assert not _results(result, "202601150408") and not _pays(result, "202601150408")
    assert [r["rno"] for r in result.races if r["jcd"] == "04" and r["canceled"]] == [8]
    # 要約表にも 8R の払戻は無い
    assert not [s for s in result.summary_payouts if s["race_id"] == "202601150408"]


def test_canceled_whole_venue(result):
    races = [r for r in result.races if r["jcd"] == "20"]
    assert [r["rno"] for r in races] == list(range(1, 13))
    assert all(r["canceled"] is True and r["weather"] is None for r in races)
    assert races[0]["race_id"] == "202601152001" and races[11]["race_id"] == "202601152012"
    assert not [r for r in result.results if r["race_id"][8:10] == "20"]
    assert not [p for p in result.payouts if p["race_id"][8:10] == "20"]
    # 場全体の中止だけのファイルも正常
    text = (
        "STARTK\r\n20KBGN\r\n   [払戻金]\r\n          1R  中 止\r\n"
        "          2R  中 止\r\n20KEND\r\nFINALK\r\n"
    )
    res = parse_k(text, DATE)
    assert [(r["race_id"], r["canceled"]) for r in res.races] == [
        ("202601152001", True),
        ("202601152002", True),
    ]
    assert not res.results and not res.payouts


def test_summary_continuation_row(result):
    s6 = [
        (s["bet_type"], s["combo"], s["payout_yen"])
        for s in result.summary_payouts
        if s["race_id"] == "202601150406"
    ]
    # 継続行（3連単・3連複だけ。2連単・2連複は空白）も 6R に属する
    assert s6 == [
        ("trifecta", "3-1-5", 7600),
        ("trio", "1-3-5", 2600),
        ("exacta", "3-1", 1600),
        ("quinella", "1-3", 1100),
        ("trifecta", "3-1-2", 6400),
        ("trio", "1-2-3", 2100),
    ]
    assert len(result.summary_payouts) == 46
    # 要約表の 4 券種はすべて詳細の払戻に含まれる
    detail = {(p["race_id"], p["bet_type"], p["combo"], p["payout_yen"]) for p in result.payouts}
    for s in result.summary_payouts:
        assert (s["race_id"], s["bet_type"], s["combo"], s["payout_yen"]) in detail
    # 継続行があってもレースの一覧は増えない
    assert len([r for r in result.races if r["jcd"] == "04"]) == 12


def test_unknown_finish_code_raises(text):
    bad = _once(text, "  S2  3 3073", "  S3  3 3073")
    with pytest.raises(ParseError) as ei:
        parse_k(bad, DATE)
    assert ei.value.line_no == _line_no(bad, "  S3  3 3073")
    assert "S3" in str(ei.value)
    with pytest.raises(ParseError):
        parse_k(_once(text, "  06  1 3011", "  07  1 3011"), DATE)
    # 欠場の記号なのに展示タイムがある行
    with pytest.raises(ParseError):
        parse_k(_once(text, "  S2  3 3073", "  K0  3 3073"), DATE)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("2連単   4-2       1100  人気    11", "2連単   4-2       1100"),  # 人気が無い
        ("3連単   4-2-3     6000", "3連単   4-2       6000"),  # 組番の数が違う
        ("拡連複   2-4", "特払     2-4"),  # 未知の券種
        ("複勝     4          120  2          130", "複勝     4          120  2"),
        ("単勝     4          110", "単勝     4          11x"),
        ("  06  1 3011 甲 野", "  06  1 3011甲 野"),  # 結果行の形が違う
    ],
)
def test_malformed_payout_raises(text, old, new):
    bad = _once(text, old, new)
    with pytest.raises(ParseError) as ei:
        parse_k(bad, DATE)
    assert ei.value.line_no is not None


def test_summary_race_without_detail_raises(text):
    # 8R の要約表の行を払戻の入った行にすると、詳細ブロックも中止表示も無いレースになる
    old = "          8R  中 止"
    assert text.count(old) == 2  # 04 と 20（先に出るのは 04）
    bad = text.replace(
        old, "          8R  1-2-3    1000    1-2-3     500    1-2     300    1-2     200", 1
    )
    with pytest.raises(ParseError) as ei:
        parse_k(bad, DATE)
    assert "8R" in str(ei.value) and ei.value.line_no == _line_no(bad, "          8R  1-2-3")
    # 12R の詳細ブロックを削る
    k = text.index("12R       優勝戦")
    a = text.rindex("\r\n", 0, k) + 2
    b = text.index("04KEND")
    with pytest.raises(ParseError) as ei:
        parse_k(text[:a] + text[b:], DATE)
    assert "12R" in str(ei.value)
    # 要約表で中止なのに詳細ブロックがある（9R の要約表の行を丸ごと中止の行にする）
    lines = text.split("\r\n")
    idx = next(i for i, ln in enumerate(lines) if ln.strip().startswith("9R  1-2-3"))
    lines[idx] = "          9R  中 止"
    with pytest.raises(ParseError, match="中止だが詳細ブロックがある") as ei:
        parse_k("\r\n".join(lines), DATE)
    assert ei.value.line_no == idx + 1 and "9R" in str(ei.value)


def test_summary_detail_consistency_raises(text):
    # 要約表のレース番号が 1〜12 でない
    bad = _once(text, "         12R  中 止", "         13R  中 止")
    with pytest.raises(ParseError, match="13 が範囲外") as ei:
        parse_k(bad, DATE)
    assert ei.value.line_no == _line_no(bad, "13R  中 止")
    # 詳細ブロックがあるのに要約表にそのレースの行が無い（04 の 12R の要約表の行を消す）
    lines = text.split("\r\n")
    idx = next(i for i, ln in enumerate(lines) if ln.strip().startswith("12R  6-5-4"))
    del lines[idx]
    bad = "\r\n".join(lines)
    with pytest.raises(ParseError, match="要約表に行が無い") as ei:
        parse_k(bad, DATE)
    assert "12R" in str(ei.value) and ei.value.line_no == _line_no(bad, "12R       優勝戦")


def test_duplicate_payout_key_raises(text):
    win = "        単勝     4          110  \r\n"
    with pytest.raises(ParseError) as ei:
        parse_k(_once(text, win, win + win), DATE)
    assert "重複" in str(ei.value)
    with pytest.raises(ParseError):
        parse_k(
            _once(
                text,
                "複勝     4          120  2          130",
                "複勝     4          120  2          130  2          135",
            ),
            DATE,
        )


def test_empty_file_and_structure_errors(text):
    assert parse_k("STARTK\r\nFINALK\r\n", DATE).races == []
    res = parse_k("\r\nSTARTK\r\n\r\nFINALK\r\n\r\n", DATE)
    assert not res.races and not res.results and not res.payouts
    block = text[text.index("04KBGN") : text.index("04KEND") + len("04KEND\r\n")]
    cases = {
        "empty": ("", "STARTK でない"),
        "no STARTK": (text.replace("STARTK", "", 1), "STARTK でない"),
        "no FINALK": (text.replace("FINALK", ""), "FINALK が無い"),
        "cut in block": (text[: text.index("4R       予選")], "KEND で閉じていない"),
        "block twice": (text.replace(block, block + block), "ブロックが重複"),
        "KEND of other venue": (text.replace("04KEND", "05KEND"), "別の場 05 の KEND"),
        "unclosed": (text.replace("04KEND", ""), "KEND で閉じていない"),
        "BGN with junk": (text.replace("04KBGN", "04KBGN x"), "ブロックの外に未知の行"),
        "KEND with junk": (text.replace("04KEND", "04KEND x"), "KEND で閉じていない"),
        "no summary": ("STARTK\r\n20KBGN\r\n20KEND\r\nFINALK\r\n", "要約表.*が無い"),
        "empty summary": (
            "STARTK\r\n20KBGN\r\n   [払戻金]\r\n20KEND\r\nFINALK\r\n",
            "要約表.*が無い",
        ),
        "unknown venue": ("STARTK\r\n25KBGN\r\n25KEND\r\nFINALK\r\n", "場コード 25"),
        "text after FINALK": (text + "04KBGN\r\n", "FINALK の後に行がある"),
        "FINALK twice": (text.replace("FINALK\r\n", "FINALK\r\nFINALK\r\n"), "2 回以上"),
    }
    for bad, message in cases.values():
        with pytest.raises(ParseError, match=message):
            parse_k(bad, DATE)


def test_date_mismatch_raises(text):
    with pytest.raises(ParseError):
        parse_k(text, dt.date(2026, 1, 16))


# --- 不成立・特払い・単勝の同着 1 行（合成テキストを組み立てて確かめる）---

_PAY_DEFAULT = {
    "win": ["        単勝     4          110"],
    "place": ["        複勝     4          120  2          130"],
    "exacta": ["        2連単   4-2       1100  人気    11"],
    "quinella": ["        2連複   2-4        600  人気     6"],
    "wide": ["        拡連複   2-4        210  人気     3"],
    "trifecta": ["        3連単   4-2-3     6000  人気    21"],
    "trio": ["        3連複   2-3-4     2100  人気     4"],
}
_SUM_DEFAULT = ["4-2-3    6000", "2-3-4    2100", "4-2    1100", "2-4     600"]
_FINS = ["01", "02", "03", "04", "05", "06"]
_BOATS = [4, 2, 3, 5, 6, 1]


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _sum_row(rno: int, toks: list[str]) -> str:
    s = " " * 10 + f"{rno}R"
    for tok, col in zip(toks, (14, 30, 46, 61), strict=True):
        if tok:
            s += " " * (col - _width(s)) + tok
    return s


def _rline(fin, b, exh=None, course=None, st=None, time=None) -> str:
    exh = f"6.9{b}" if exh is None else exh
    course = str(b) if course is None else course
    st = f"0.0{b}" if st is None else st
    time = f"1.49.{b}" if time is None else time
    head = f"  {fin}  {b} {3000 + b} 架空 一郎  東京 {20 + b} {100 + b}"
    return f"{head}  {exh}   {course}    {st}     {time}"


def _race_text(rno, fins, boats, pays, rows=None) -> str:
    out = [
        f"   {rno}R       一般戦    H1800m  晴   風  南  2m  波   1cm",
        "  着 艇 登番  選手名  ﾓｰﾀｰ ﾎﾞｰﾄ 展示 進入 ｽﾀｰﾄ ﾚｰｽﾀｲﾑ",
        "-" * 79,
    ]
    if rows is not None:  # 結果行をそのまま使う（_rline で作る）
        out.extend(rows)
    else:
        for fin, b in zip(fins, boats, strict=True):
            out.append(_rline(fin, b))
    out.append("")
    for lines in pays:
        out.extend(lines)
    out.append("")
    return "\n".join(out)


def _k_text(races) -> str:
    """races: dict(rno, sums, pays, fins, boats)。場は 04 の 1 つ。"""
    head = ["STARTK", "04KBGN", "", "   [払戻金]       3連単  3連複  2連単  2連複"]
    body = []
    for r in races:
        head.append(_sum_row(r["rno"], r.get("sums", _SUM_DEFAULT)))
        pays = {**_PAY_DEFAULT, **r.get("pays", {})}
        body.append(
            _race_text(
                r["rno"],
                r.get("fins", _FINS),
                r.get("boats", _BOATS),
                [pays[b] for b in _PAY_DEFAULT if pays[b] is not None],
                r.get("rows"),
            )
        )
    return "\n".join([*head, "", *body, "04KEND", "FINALK", ""])


def _one(**kw) -> str:
    return _k_text([{"rno": 1, **kw}])


def _race_pays(res, rno=1):
    return _pays(res, f"2026011504{rno:02d}")


def test_summary_special_tokens():
    text = _k_text(
        [
            {
                "rno": 1,
                "sums": ["不成立", "不成立", "6-5    170", "不成立"],
                "boats": [6, 5, 3, 4, 2, 1],
                "pays": {
                    "win": ["        単勝     6          180"],
                    "place": ["        複勝     6          120  5          130"],
                    "exacta": ["        2連単   6-5        170  人気     2"],
                    "quinella": ["        2連複   不成立"],
                    "trifecta": ["        3連単   不成立"],
                    "trio": ["        3連複   不成立"],
                },
            },
            {
                "rno": 2,
                "sums": ["3-1-2    7000", "1-2-3    2200", "3-1    1200", "特払い"],
                "boats": [3, 1, 2, 4, 5, 6],
                "pays": {"quinella": ["        2連複   特払い   70"]},
            },
        ]
    )
    res = parse_k(text, DATE)
    by = {}
    for s in res.summary_payouts:
        by.setdefault(s["race_id"], []).append((s["bet_type"], s["combo"], s["payout_yen"]))
    # 不成立・特払いは行にならず、同じ行の組番は今までどおり行になる
    assert by["202601150401"] == [("exacta", "6-5", 170)]
    assert by["202601150402"] == [
        ("trifecta", "3-1-2", 7000),
        ("trio", "1-2-3", 2200),
        ("exacta", "3-1", 1200),
    ]


def test_summary_band_uses_display_width():
    # 不成立は全角 3 文字（表示 6 桁）。文字数で数えると 4 つ目が 2連単の帯に入ってしまう
    text = _k_text(
        [
            {
                "rno": 1,
                "sums": ["不成立"] * 4,
                "pays": {
                    "exacta": ["        2連単   不成立"],
                    "quinella": ["        2連複   不成立"],
                    "trifecta": ["        3連単   不成立"],
                    "trio": ["        3連複   不成立"],
                },
            },
            {
                "rno": 2,
                "sums": ["不成立", "不成立", "6-5    170", "不成立"],
                "boats": [6, 5, 3, 4, 2, 1],
                "pays": {
                    "exacta": ["        2連単   6-5        170  人気     2"],
                    "quinella": ["        2連複   不成立"],
                    "trifecta": ["        3連単   不成立"],
                    "trio": ["        3連複   不成立"],
                },
            },
        ]
    )
    res = parse_k(text, DATE)
    assert [(s["race_id"][-2:], s["bet_type"], s["combo"]) for s in res.summary_payouts] == [
        ("02", "exacta", "6-5")
    ]
    assert {p["bet_type"] for p in res.payouts if p["race_id"].endswith("01")} == {
        "win",
        "place",
        "wide",
    }


def test_detail_fuseiritsu_makes_no_rows():
    text = _one(
        sums=["4-2-3    6000", "2-3-4    2100", "4-2    1100", "不成立"],
        pays={"place": ["        複勝     不成立"], "quinella": ["        2連複   不成立"]},
    )
    res = parse_k(text, DATE)
    bets = [p[0] for p in _race_pays(res)]
    assert "place" not in bets and "quinella" not in bets
    assert ("win", "4", 110, None) in _race_pays(res)
    assert ("exacta", "4-2", 1100, 11) in _race_pays(res)


def test_tokubarai_derived_combos():
    text = _one(
        sums=["4-2-3    6000", "2-3-4    2100", "特払い", "特払い"],
        pays={
            "win": ["        単勝     特払い   70"],
            "place": ["        複勝     特払い   70"],
            "exacta": ["        2連単   特払い   70"],
            "quinella": ["        2連複   特払い   70"],
        },
    )
    got = _race_pays(parse_k(text, DATE))
    assert ("win", "4", 70, None) in got
    assert ("place", "4", 70, None) in got and ("place", "2", 70, None) in got
    assert ("exacta", "4-2", 70, None) in got
    assert ("quinella", "2-4", 70, None) in got
    assert len([p for p in got if p[2] == 70]) == 5


def test_win_dead_heat_on_one_line():
    text = _one(
        fins=["01", "01", "03", "04", "05", "06"],
        boats=[1, 2, 3, 4, 5, 6],
        pays={"win": ["        単勝     1          110  2          100"]},
    )
    got = _race_pays(parse_k(text, DATE))
    assert [p for p in got if p[0] == "win"] == [("win", "1", 110, None), ("win", "2", 100, None)]


@pytest.mark.parametrize(
    "kw",
    [
        {"pays": {"win": ["        単勝     不成立"]}},
        {"pays": {"trifecta": ["        3連単   特払い   70"]}},
        {"pays": {"wide": ["        拡連複   特払い   70"]}},
        {"pays": {"trio": ["        3連複   特払い   70"]}},
        # 特払いで 1 着が 1 艇でない
        {
            "fins": ["01", "01", "03", "04", "05", "06"],
            "pays": {"win": ["        単勝     特払い   70"]},
        },
        # 複勝・2連単・2連複の特払いで 2 着が 1 艇でない
        {
            "fins": ["01", "02", "02", "04", "05", "06"],
            "pays": {"place": ["        複勝     特払い   70"]},
        },
        {
            "fins": ["01", "02", "02", "04", "05", "06"],
            "sums": ["4-2-3    6000", "2-3-4    2100", "特払い", "2-4     600"],
            "pays": {"exacta": ["        2連単   特払い   70"]},
        },
        {
            "fins": ["01", "02", "02", "04", "05", "06"],
            "sums": ["4-2-3    6000", "2-3-4    2100", "4-2    1100", "特払い"],
            "pays": {"quinella": ["        2連複   特払い   70"]},
        },
        # 不成立・特払いの行の直後の継続行
        {"pays": {"place": ["        複勝     不成立", "                 2          130"]}},
        {"pays": {"place": ["        複勝     特払い   70", "                 2          130"]}},
        # 不成立・特払いの行の後に同じ券種のラベル付き払戻行
        {"pays": {"win": ["        単勝     特払い   70", "        単勝     2          110"]}},
        {"pays": {"place": ["        複勝     不成立", "        複勝     4          120"]}},
        {
            "pays": {
                "wide": ["        拡連複   不成立", "        拡連複   2-4        210  人気     3"]
            }
        },
        {
            "sums": ["4-2-3    6000", "2-3-4    2100", "4-2    1100", "不成立"],
            "pays": {
                "quinella": [
                    "        2連複   不成立",
                    "        2連複   2-4        600  人気     6",
                ]
            },
        },
        # 1 着が 1 艇なのに単勝の行に 2 艇
        {"pays": {"win": ["        単勝     4          110  2          100"]}},
        # 単勝の行の艇が 1 着の艇と違う
        {
            "fins": ["01", "01", "03", "04", "05", "06"],
            "boats": [1, 2, 3, 4, 5, 6],
            "pays": {"win": ["        単勝     1          110  3          100"]},
        },
        # 要約表の特払いが 3連単・3連複の帯
        {"sums": ["特払い", "2-3-4    2100", "4-2    1100", "2-4     600"]},
        {"sums": ["4-2-3    6000", "特払い", "4-2    1100", "2-4     600"]},
        # 要約表と詳細で不成立・特払いが食い違う
        {"sums": ["4-2-3    6000", "2-3-4    2100", "4-2    1100", "不成立"]},
        {"pays": {"quinella": ["        2連複   不成立"]}},
        {"pays": {"quinella": ["        2連複   特払い   70"]}},
        {"sums": ["4-2-3    6000", "2-3-4    2100", "4-2    1100", "特払い"]},
    ],
)
def test_special_payout_violations_raise(kw):
    with pytest.raises(ParseError):
        parse_k(_one(**kw), DATE)


# --- 結果行（着 L・K・00）とレース不成立 ---

_NR_LINE = "  レース不成立"
_NO_PAYS = {b: None for b in _PAY_DEFAULT}


def _frow(b, fin="F"):
    return _rline(fin, b, st=f"F0.0{b}", time=".  .")


def _nr_race(rno, fins, boats=(1, 2, 3, 4, 5, 6), pays=None):
    rows = []
    for fin, b in zip(fins, boats, strict=True):
        if fin == "F":
            rows.append(_frow(b))
        elif fin == "00":
            rows.append(_rline("00", b, st="0.12", time=".  ."))
        else:
            rows.append(_rline(fin, b))
    return {
        "rno": rno,
        "sums": ["不成立"] * 4,
        "boats": list(boats),
        "fins": list(fins),
        "rows": rows,
        "pays": pays or {**_NO_PAYS, "win": [_NR_LINE]},
    }


def _res(res, rno, boat):
    return next(
        r for r in res.results if r["race_id"].endswith(f"04{rno:02d}") and r["boat"] == boat
    )


def test_late_start_without_course():
    text = _one(
        fins=["01", "02", "03", "04", "L0", "L1"],
        boats=[4, 2, 3, 5, 6, 1],
        rows=[
            _rline("01", 4),
            _rline("02", 2),
            _rline("03", 3),
            _rline("04", 5),
            _rline("L0", 6, exh="6.88", course="", st="L .", time=".  ."),
            _rline("L1", 1, exh="6.74", course="", st="L .", time=".  ."),
        ],
    )
    res = parse_k(text, DATE)
    for boat, exh, code in ((6, 6.88, "L0"), (1, 6.74, "L1")):
        r = _res(res, 1, boat)
        assert (r["course"], r["st"], r["exhibition_time"]) == (None, None, exh)
        assert (r["status"], r["status_code"], r["finish"]) == ("L", code, None)
    # 進入のある L は従来どおり
    assert _res(parse_k(_one(fins=["L1", *_FINS[1:]]), DATE), 1, 4)["course"] == 4


def test_absent_with_exhibition_time():
    text = _one(
        fins=["01", "02", "03", "04", "K0", "K1"],
        boats=[4, 2, 3, 5, 6, 1],
        rows=[
            _rline("01", 4),
            _rline("02", 2),
            _rline("03", 3),
            _rline("04", 5),
            _rline("K0", 6, exh="6.94", course="", st="K .", time=".  ."),
            _rline("K1", 1, exh="K .", course="", st="K .", time=".  ."),
        ],
    )
    res = parse_k(text, DATE)
    r6, r1 = _res(res, 1, 6), _res(res, 1, 1)
    assert (r6["status"], r6["exhibition_time"], r6["course"], r6["st"]) == ("K", 6.94, None, None)
    assert (r1["status"], r1["exhibition_time"], r1["course"], r1["st"]) == ("K", None, None, None)


def test_race_not_established():
    text = _k_text(
        [
            _nr_race(1, ["F", "F", "F", "F", "F", "00"]),
            _nr_race(2, ["F"] * 6),
            {"rno": 3},
        ]
    )
    res = parse_k(text, DATE)
    races = {r["rno"]: r for r in res.races}
    assert races[1] == {
        "jcd": "04",
        "rno": 1,
        "race_id": "202601150401",
        "weather": "晴",
        "wind_dir": "南",
        "wind_speed": 2,
        "wave": 1,
        "canceled": True,
        "race_name": "一般戦",
        "distance": 1800,
        "entry_fixed": False,
    }
    assert races[2]["canceled"] is True and races[2]["weather"] == "晴"
    assert races[3]["canceled"] is False
    for rno in (1, 2):
        assert len(_results(res, f"2026011504{rno:02d}")) == 6
        assert not _race_pays(res, rno)
    r1 = [
        (r["boat"], r["finish"], r["status"], r["status_code"])
        for r in _results(res, "202601150401")
    ]
    assert r1 == [(b, None, "F", "F") for b in range(1, 6)] + [(6, None, None, "00")]
    r00 = _res(res, 1, 6)
    assert (r00["course"], r00["st"], r00["race_time"]) == (6, 0.12, None)
    assert all(r["status"] == "F" and r["st"] < 0 for r in _results(res, "202601150402"))
    assert _race_pays(res, 3)  # 通常のレースは払戻あり


@pytest.mark.parametrize(
    ("make", "match"),
    [
        # 着 00 がレース不成立でないレースにある
        (lambda: _one(fins=["01", "02", "03", "04", "05", "00"]), "着 00"),
        # レース不成立のレースに払戻の行がある（後・前）
        (
            lambda: _k_text(
                [
                    _nr_race(
                        1,
                        ["F"] * 6,
                        pays={**_NO_PAYS, "win": [_NR_LINE], "place": _PAY_DEFAULT["place"]},
                    )
                ]
            ),
            "結果行以外の行",
        ),
        (
            lambda: _k_text(
                [
                    _nr_race(
                        1,
                        ["F"] * 6,
                        pays={**_NO_PAYS, "win": _PAY_DEFAULT["win"], "place": [_NR_LINE]},
                    )
                ]
            ),
            "払戻の行",
        ),
        # 「不成立」「特払い」の行の後にレース不成立
        (
            lambda: _k_text(
                [
                    _nr_race(
                        1,
                        ["F"] * 6,
                        pays={**_NO_PAYS, "place": ["        複勝   不成立"], "trio": [_NR_LINE]},
                    )
                ]
            ),
            "払戻の行がある",
        ),
        (
            lambda: _k_text(
                [
                    _nr_race(
                        1,
                        ["F"] * 6,
                        pays={
                            **_NO_PAYS,
                            "win": ["        単勝   特払い   70"],
                            "place": [_NR_LINE],
                        },
                    )
                ]
            ),
            "払戻の行がある",
        ),
        # レース不成立のレースに着 01〜06 がある
        (lambda: _k_text([_nr_race(1, ["01", "F", "F", "F", "F", "00"])]), "着 01〜06"),
        # レース不成立が 1 レースに 2 回
        (
            lambda: _k_text(
                [_nr_race(1, ["F"] * 6, pays={**_NO_PAYS, "win": [_NR_LINE, _NR_LINE]})]
            ),
            "2 回",
        ),
        # レース見出しの前のレース不成立
        (lambda: _one().replace("\n   1R ", f"\n{_NR_LINE}\n   1R ", 1), "要約表の行の形"),
        # L で進入が空なのに ST が数値
        (
            lambda: _one(
                fins=["01", "02", "03", "04", "05", "L0"],
                rows=[_rline(f, b) for f, b in zip(_FINS[:5], _BOATS[:5], strict=True)]
                + [_rline("L0", 1, course="", st="0.10", time=".  .")],
            ),
            "進入の欄",
        ),
        # K で進入がある
        (
            lambda: _one(
                fins=["01", "02", "03", "04", "05", "K0"],
                rows=[_rline(f, b) for f, b in zip(_FINS[:5], _BOATS[:5], strict=True)]
                + [_rline("K0", 1, exh="6.94", course="1", st="K .", time=".  .")],
            ),
            "進入の欄",
        ),
        # 完走・F・S・00 で進入が空
        (
            lambda: _one(
                rows=[
                    _rline("01", 4, course=""),
                    *[_rline(f, b) for f, b in zip(_FINS[1:], _BOATS[1:], strict=True)],
                ]
            ),
            "進入の欄",
        ),
        (
            lambda: _k_text(
                [
                    {
                        **_nr_race(1, ["F"] * 6),
                        "rows": [_rline("F", 1, course="", st="F0.01", time=".  .")]
                        + [_frow(b) for b in range(2, 7)],
                    }
                ]
            ),
            "進入の欄",
        ),
        (
            lambda: _one(
                fins=["01", "02", "03", "04", "05", "S0"],
                rows=[_rline(f, b) for f, b in zip(_FINS[:5], _BOATS[:5], strict=True)]
                + [_rline("S0", 1, course="")],
            ),
            "進入の欄",
        ),
        (
            lambda: _k_text(
                [
                    {
                        **_nr_race(1, ["F", "F", "F", "F", "F", "00"]),
                        "rows": [_frow(b) for b in range(1, 6)]
                        + [_rline("00", 6, course="", st="0.12", time=".  .")],
                    }
                ]
            ),
            "進入の欄",
        ),
        # K 以外で展示タイムが「K .」
        (
            lambda: _one(
                rows=[
                    _rline("01", 4, exh="K ."),
                    *[_rline(f, b) for f, b in zip(_FINS[1:], _BOATS[1:], strict=True)],
                ]
            ),
            "展示タイムの欄",
        ),
    ],
)
def test_race_status_violations_raise(make, match):
    with pytest.raises(ParseError, match=match):
        parse_k(make(), DATE)


_UNPUB_K = "データは、この場の全レース終了後に登録されます。"


def _unpub_k(jcd="13", name=None, notice=_UNPUB_K, extra=()):
    name = VENUES[jcd] if name is None else name
    # 実データは場名の字間に全角スペースが入る（「ボートレース尼　崎」）
    shown = name[0] + "　" + name[1:] if len(name) == 2 else name
    return [f"{jcd}KBGN", "", "", f"ボートレース{shown}", notice, *extra, "", "", f"{jcd}KEND"]


def _k_with_unpublished(block) -> str:
    base = _one().split("\n")  # STARTK, 04KBGN ... 04KEND, FINALK, ""
    at = base.index("FINALK")
    return "\r\n".join([*base[:at], *block, *base[at:]])


def test_unpublished_venue_k():
    res = parse_k(_k_with_unpublished(_unpub_k("13")), DATE)
    assert res.unpublished_venues == ["13"]
    # 他の場は通常どおり、未登録の場の行は作らない
    assert {r["jcd"] for r in res.races} == {"04"}
    assert {r["race_id"][8:10] for r in res.results} == {"04"}
    assert {p["race_id"][8:10] for p in res.payouts} == {"04"}
    assert len(res.results) == 6
    assert parse_k(_one(), DATE).unpublished_venues == []
    # 場が全部未登録の K は 0 行で正常
    only = parse_k("\r\n".join(["STARTK", *_unpub_k("13"), "FINALK", ""]), DATE)
    assert only.unpublished_venues == ["13"]
    assert only.races == [] and only.results == [] and only.payouts == []


@pytest.mark.parametrize(
    "block",
    [
        _unpub_k("13", notice="データは、この場の全レース終了後に登録されません。"),  # 文言が違う
        _unpub_k("13", notice="この場のデータ更新は、いましばらくお待ちください。"),  # B の文言
        _unpub_k("13", name="宮島"),  # 場名が場コードと違う
        _unpub_k("13", extra=["余計な行"]),  # 未登録の文言に加えて他の行
    ],
)
def test_unpublished_venue_k_violations_raise(block):
    with pytest.raises(ParseError):
        parse_k(_k_with_unpublished(block), DATE)
