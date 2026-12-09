import datetime as dt
from collections import Counter
from pathlib import Path

import pytest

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
