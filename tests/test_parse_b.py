import datetime as dt
from pathlib import Path

import pytest

from boatev.parse_b import GRADES, VENUES, infer_grade, parse_b
from boatev.schedule import races_from_b_text
from boatev.textnorm import ParseError, decode_official

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "parse" / "B260115.TXT"
DATE = dt.date(2026, 1, 15)

NAME_04 = "架空杯争奪戦"
NAME_20 = "テスト記念 特別選抜競走"
TIMES_04 = "10:45 11:14 11:44 12:12 12:50 13:19 13:49 14:20 14:50 15:30 16:01 16:30".split()
TIMES_20 = "10:50 11:20 11:48 12:18 12:55 13:25 13:55 14:25 14:57 15:35 16:07 16:36".split()
RACE_NAMES_04 = [
    "一般戦",
    "ぷらす 戦",
    "進入固定戦隊",
    "予選",
    "一般戦",
    "ぷらす~戦",
    "一般戦",
    "一般戦",
    "一般戦",
    "準優勝戦",
    "準優勝戦",
    "優勝戦",
]
RACE_NAMES_20 = [
    "一般戦",
    "一般戦",
    "テスト 特選",
    "一般戦",
    "一般戦",
    "一般戦",
    "一般戦",
    "一般戦",
    "一般戦",
    "準優勝戦",
    "準優勝戦",
    "優勝戦",
]
FIXED_04 = {3, 4}
FIXED_20 = {12}

ENTRY_KEYS = [
    "race_id",
    "boat",
    "racer_id",
    "name",
    "age",
    "branch",
    "weight",
    "class",
    "nat_win",
    "nat_2r",
    "loc_win",
    "loc_2r",
    "motor_no",
    "motor_2r",
    "boat_no",
    "boat_2r",
]


@pytest.fixture(scope="module")
def raw() -> bytes:
    return FIXTURE.read_bytes()


@pytest.fixture(scope="module")
def text(raw) -> str:
    return decode_official(raw)


@pytest.fixture(scope="module")
def result(text):
    return parse_b(text, DATE)


def _t(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def _entries(result, race_id):
    return [e for e in result.entries if e["race_id"] == race_id]


def _rows(race_id, rows):
    return [dict(zip(ENTRY_KEYS, (race_id, *r), strict=True)) for r in rows]


def test_fullwidth_header_and_digits(raw, text, result):
    # 元のファイルは cp932 の全角で書かれた 1R〜9R 見出しと、半角の 10R〜12R 見出しの両方を持つ
    decoded = raw.decode("cp932")
    assert "　１Ｒ" in decoded and "　９Ｒ" in decoded
    assert "\r\n10R " in decoded and "\r\n12R " in decoded
    assert raw.count(b"\r\n") == raw.count(b"\n")
    assert "１Ｒ" not in text and "Ｈ" not in text
    for jcd, times in (("04", TIMES_04), ("20", TIMES_20)):
        races = [r for r in result.races if r["jcd"] == jcd]
        assert [r["rno"] for r in races] == list(range(1, 13))
        assert [r["close_time"] for r in races] == [_t(s) for s in times]
        assert all(r["distance"] == 1800 for r in races)


def test_synthetic_b_values(result):
    assert len(result.races) == 24
    assert len(result.entries) == 144
    for jcd, venue, event, names, times, fixed in (
        ("04", "平和島", NAME_04, RACE_NAMES_04, TIMES_04, FIXED_04),
        ("20", "若松", NAME_20, RACE_NAMES_20, TIMES_20, FIXED_20),
    ):
        got = [r for r in result.races if r["jcd"] == jcd]
        want = [
            {
                "race_id": f"20260115{jcd}{rno:02d}",
                "date": DATE,
                "jcd": jcd,
                "venue": venue,
                "rno": rno,
                "race_name": names[rno - 1],
                "grade": None,
                "distance": 1800,
                "close_time": _t(times[rno - 1]),
                "event_name": event,
                "entry_fixed": rno in fixed,
            }
            for rno in range(1, 13)
        ]
        assert got == want
    assert [e["race_id"] for e in result.entries][:7] == ["202601150401"] * 6 + ["202601150402"]

    # 04 の 1R：全列
    assert _entries(result, "202601150401") == _rows(
        "202601150401",
        [
            (
                1,
                3011,
                "甲野太一",
                26,
                "大阪",
                48,
                "B1",
                3.60,
                26.01,
                2.91,
                19.50,
                18,
                30.48,
                112,
                32.42,
            ),
            (
                2,
                3012,
                "乙川太一",
                29,
                "福岡",
                49,
                "B2",
                4.10,
                31.02,
                3.31,
                23.50,
                25,
                30.85,
                123,
                32.71,
            ),
            (
                3,
                3013,
                "丙田太一",
                32,
                "埼玉",
                50,
                "A1",
                4.60,
                36.03,
                3.71,
                27.50,
                32,
                31.22,
                134,
                33.00,
            ),
            (
                4,
                3014,
                "丁原太一",
                35,
                "愛知",
                51,
                "A2",
                5.10,
                41.04,
                4.11,
                31.50,
                39,
                31.59,
                145,
                33.29,
            ),
            (
                5,
                3015,
                "戊森太一",
                38,
                "群馬",
                52,
                "B1",
                5.60,
                46.05,
                4.51,
                35.50,
                46,
                31.96,
                156,
                33.58,
            ),
            (
                6,
                3016,
                "己谷太一",
                41,
                "東京",
                53,
                "B2",
                6.10,
                51.06,
                4.91,
                39.50,
                53,
                32.33,
                167,
                33.87,
            ),
        ],
    )
    # 04 の 5R：2 率 100.00 の連結、3 桁の NO、当地成績なし
    assert _entries(result, "202601150405") == _rows(
        "202601150405",
        [
            (
                1,
                3051,
                "甲野五助",
                25,
                "大阪",
                48,
                "B1",
                7.50,
                100.00,
                2.95,
                21.50,
                22,
                30.92,
                116,
                32.94,
            ),
            (
                2,
                3052,
                "乙川五助",
                28,
                "福岡",
                49,
                "B2",
                4.20,
                35.02,
                5.50,
                100.00,
                29,
                31.29,
                127,
                33.23,
            ),
            (
                3,
                3053,
                "丙田五助",
                31,
                "埼玉",
                50,
                "A1",
                4.70,
                40.03,
                3.75,
                29.50,
                123,
                100.00,
                138,
                33.52,
            ),
            (
                4,
                3054,
                "丁原五助",
                34,
                "愛知",
                51,
                "A2",
                5.20,
                45.04,
                4.15,
                33.50,
                43,
                32.03,
                123,
                100.00,
            ),
            (
                5,
                3055,
                "戊森五助",
                37,
                "群馬",
                52,
                "B1",
                5.70,
                50.05,
                0.00,
                0.00,
                50,
                32.40,
                160,
                34.10,
            ),
            (
                6,
                3056,
                "己谷五助",
                40,
                "東京",
                53,
                "B2",
                9.99,
                99.99,
                4.95,
                41.50,
                57,
                32.77,
                171,
                34.39,
            ),
        ],
    )
    # 20 の 10R（半角見出し）：全列
    assert _entries(result, "202601152010") == _rows(
        "202601152010",
        [
            (
                1,
                3701,
                "甲野十郎",
                25,
                "福岡",
                49,
                "B2",
                3.60,
                35.01,
                3.00,
                24.00,
                27,
                31.47,
                121,
                33.59,
            ),
            (
                2,
                3702,
                "乙川十郎",
                28,
                "埼玉",
                50,
                "A1",
                4.10,
                40.02,
                3.40,
                28.00,
                34,
                31.84,
                132,
                33.88,
            ),
            (
                3,
                3703,
                "丙田十郎",
                31,
                "愛知",
                51,
                "A2",
                4.60,
                45.03,
                3.80,
                32.00,
                41,
                32.21,
                143,
                34.17,
            ),
            (
                4,
                3704,
                "丁原十郎",
                34,
                "群馬",
                52,
                "B1",
                5.10,
                50.04,
                4.20,
                36.00,
                48,
                32.58,
                154,
                34.46,
            ),
            (
                5,
                3705,
                "戊森十郎",
                37,
                "東京",
                53,
                "B2",
                5.60,
                55.05,
                4.60,
                40.00,
                55,
                32.95,
                165,
                34.75,
            ),
            (
                6,
                3706,
                "己谷十郎",
                40,
                "大阪",
                54,
                "A1",
                6.10,
                60.06,
                5.00,
                44.00,
                62,
                33.32,
                176,
                35.04,
            ),
        ],
    )
    # 全角スペース入りの氏名（3 文字の氏名）は空白が除かれる。型も確かめる
    e = _entries(result, "202601150403")[0]
    assert e["name"] == "甲野三" and e["racer_id"] == 3031
    for e in result.entries:
        assert " " not in e["name"] and " " not in e["branch"]
        assert isinstance(e["racer_id"], int) and isinstance(e["nat_win"], float)
    boats = {}
    for e in result.entries:
        boats.setdefault(e["race_id"], []).append(e["boat"])
    assert all(b == [1, 2, 3, 4, 5, 6] for b in boats.values()) and len(boats) == 24


def _block(tail: str, prefix: str = "1 3011甲野太一26大阪48B1") -> str:
    entries = [prefix + tail + " 1 21    11"]
    for b in range(2, 7):
        entries.append(
            f"{b} 30{10 + b}乙川太一29福岡49B2 4.10 31.02 3.31 23.50 25 30.85123 32.71 2 22    12"
        )
    return (
        "STARTB\r\n04BBGN\r\n*** 番組表 ***\r\n\r\n  テスト\r\n\r\n"
        " 1R  一般戦             H1800m  電話投票締切予定10:45 \r\n"
        + "\r\n".join(entries)
        + "\r\n04BEND\r\nFINALB\r\n"
    )


@pytest.mark.parametrize(
    ("tail", "want"),
    [
        # モーター 2 率とボート NO が隙間なく連結
        (
            " 5.55 44.44 4.44 33.33 41 29.87123 31.01",
            (5.55, 44.44, 4.44, 33.33, 41, 29.87, 123, 31.01),
        ),
        # 全国 2 率 100.00 が全国勝率と連結
        (
            " 8.00100.00 3.00 20.00 12 40.00101 40.00",
            (8.00, 100.00, 3.00, 20.00, 12, 40.00, 101, 40.00),
        ),
        # 当地 2 率 100.00
        (
            " 4.00 40.00 6.50100.00 12 40.00101 40.00",
            (4.00, 40.00, 6.50, 100.00, 12, 40.00, 101, 40.00),
        ),
        # モーター NO 3 桁とモーター 2 率 100.00
        (
            " 4.00 40.00 3.00 20.00123100.00101 40.00",
            (4.00, 40.00, 3.00, 20.00, 123, 100.00, 101, 40.00),
        ),
        # ボート NO 3 桁とボート 2 率 100.00（行末まで隙間なし）
        (
            " 4.00 40.00 3.00 20.00 12 40.00123100.00",
            (4.00, 40.00, 3.00, 20.00, 12, 40.00, 123, 100.00),
        ),
        # 当地成績なし
        (
            " 4.00 40.00 0.00  0.00 12 40.00101 40.00",
            (4.00, 40.00, 0.00, 0.00, 12, 40.00, 101, 40.00),
        ),
    ],
)
def test_concatenated_columns(tail, want):
    res = parse_b(_block(tail), DATE)
    e = res.entries[0]
    got = tuple(
        e[k]
        for k in (
            "nat_win",
            "nat_2r",
            "loc_win",
            "loc_2r",
            "motor_no",
            "motor_2r",
            "boat_no",
            "boat_2r",
        )
    )
    assert got == want
    assert (e["class"], e["weight"], e["branch"], e["name"], e["racer_id"]) == (
        "B1",
        48,
        "大阪",
        "甲野太一",
        3011,
    )
    assert len(res.entries) == 6


def test_malformed_entry_raises():
    text = _block(" 5.55 44.44 4.44 33.33 41 29.87123 31.0x")
    with pytest.raises(ParseError) as ei:
        parse_b(text, DATE)
    assert ei.value.line_no == 8
    with pytest.raises(ParseError):
        parse_b(_block(" 5.55 44.44 4.44", prefix="1 3011甲野太一26大阪48B1"), DATE)
    bad_header = _block(" 5.55 44.44 4.44 33.33 41 29.87123 31.01").replace("H1800m", "H18")
    with pytest.raises(ParseError) as ei:
        parse_b(bad_header, DATE)
    assert ei.value.line_no == 7


def test_missing_boat_raises(text):
    lines = text.split("\r\n")
    header = next(i for i, ln in enumerate(lines) if ln.startswith("04BBGN"))
    # 04 の 2R の 6 号艇の行を消す
    target = next(i for i, ln in enumerate(lines) if ln.startswith("6 3026"))
    del lines[target]
    race2 = next(i for i in range(header, len(lines)) if " 2R " in lines[i])
    with pytest.raises(ParseError) as ei:
        parse_b("\r\n".join(lines), DATE)
    assert ei.value.line_no == race2 + 1
    assert "2R" in str(ei.value)
    # 6 艇でも番号が重複していれば同じく ParseError
    lines = text.split("\r\n")
    i6 = next(i for i, ln in enumerate(lines) if ln.startswith("6 3026"))
    lines[i6] = lines[i6].replace("6 3026", "5 3026", 1)
    with pytest.raises(ParseError):
        parse_b("\r\n".join(lines), DATE)


def test_unknown_venue_raises(text):
    bad = text.replace("04BBGN", "25BBGN", 1)
    with pytest.raises(ParseError) as ei:
        parse_b(bad, DATE)
    assert ei.value.line_no == text.split("\r\n").index("04BBGN") + 1
    assert "25" in str(ei.value)
    assert len(VENUES) == 24 and VENUES["22"] == "福岡" and VENUES["11"] == "びわこ"


def test_event_name_and_null_grade(result):
    assert {r["event_name"] for r in result.races if r["jcd"] == "04"} == {NAME_04}
    # 開催名は 10 文字に切り詰められていない全文
    assert {r["event_name"] for r in result.races if r["jcd"] == "20"} == {NAME_20}
    assert len(NAME_20) > 10
    assert all(r["grade"] is None for r in result.races)


def test_agrees_with_schedule(raw, text, result):
    want = races_from_b_text(raw.decode("cp932"))
    got: dict[str, list[int]] = {}
    for r in result.races:
        got.setdefault(r["jcd"], []).append(r["rno"])
    assert got == want == {"04": list(range(1, 13)), "20": list(range(1, 13))}


def test_decode_official_uses_cp932():
    # cp932 の読み（波ダッシュは U+FF5E で NFKC 後は ~）。shift_jis なら別の文字や不正になる
    assert decode_official(b"\x81\x60") == "~"
    assert decode_official(b"\xee\xe0") == "髙"
    assert decode_official(b"\x81\x20") == "\ufffd "
    assert decode_official("１Ｒ　Ｈ１８００ｍ".encode("cp932")) == "1R H1800m"


def test_cp932_only_characters_in_fixture(raw, result):
    assert "ぷらす～戦".encode("cp932") in raw
    assert "髙".encode("cp932") in raw
    r6 = next(r for r in result.races if r["race_id"] == "202601150406")
    assert r6["race_name"] == "ぷらす~戦"
    assert _entries(result, "202601150406")[0]["name"] == "髙野六"
    with pytest.raises(UnicodeDecodeError):
        raw.decode("shift_jis")


_RACE = " 1R  一般戦             H1800m  電話投票締切予定10:45 "
_ENTRIES = [
    f"{b} 30{10 + b}乙川太一29福岡49B2 4.10 31.02 3.31 23.50 25 30.85123 32.71 2 22    12"
    for b in range(1, 7)
]


def _venue(jcd="04", end=None, begin=None):
    lines = [begin or f"{jcd}BBGN", "*** 番組表 ***", "", "  テスト", "", _RACE, *_ENTRIES]
    if end is not False:
        lines.append(end or f"{jcd}BEND")
    return lines


def _file(*parts, start="STARTB", final="FINALB"):
    lines = [start] if start else []
    for p in parts:
        lines += p
    if final:
        lines.append(final)
    return "\r\n".join(lines) + "\r\n"


def test_minimal_valid_and_empty_body():
    assert len(parse_b(_file(_venue("04"), _venue("20")), DATE).races) == 2
    res = parse_b(_file(), DATE)
    assert res.races == [] and res.entries == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "\r\n\r\n",
        _file(_venue(), start=None),
        _file(_venue(), start="STARTK"),
        _file(_venue(), final=None),
        _file(_venue(end=False), final=None),
        _file(_venue(end=False)),  # 場の途中で切れて FINALB だけが来る
        _file(_venue(end="20BEND")),
        _file(_venue("04"), _venue("04")),
        _file(_venue(begin="04BBGN x")),
        _file(_venue(end="04BEND x")),
        _file(["04BBGN", "*** 番組表 ***", "", "  テスト", "", "04BEND"]),
        _file(["04BEND"]),
        _file(_venue(end=False), _venue("20")),  # 04 が閉じないまま次の場が始まる
    ],
)
def test_structure_errors_raise(text):
    with pytest.raises(ParseError):
        parse_b(text, DATE)


_INFER_GRADE_CASES: list[tuple[str | None, str | None]] = [
    # None・空文字・空白のみ
    (None, None),
    ("", None),
    ("   ", None),
    ("\u3000\t\n", None),
    # 規則 1: 明示グレード表記（全角・ローマ数字の NFKC 正規化および英数字境界を含む）
    ("SG第39回グランプリ", "SG"),
    ("ＳＧボートレースダービー", "SG"),
    ("PG1第13回クイーンズクライマックス", "G1"),
    ("ＰＧⅠレディースチャンピオン", "G1"),
    ("G1開設71周年記念", "G1"),
    ("GI高松宮記念", "G1"),
    ("ＧⅠダイヤモンドカップ", "G1"),
    ("G2モーターボート誕生祭", "G2"),
    ("GII秩父宮妃記念杯", "G2"),
    ("ＧⅡ全国ボートレース甲子園", "G2"),
    ("G3企業杯", "G3"),
    ("GIIIオールレディース", "G3"),
    ("ＧⅢウエスタンヤング", "G3"),
    ("BIG1カップ", None),
    ("KING2戦", None),
    ("5G3カップ", None),
    ("ESG杯", None),
    ("SG1カップ", None),
    ("G10記念", None),
    # 規則 2: SG・G1 語を部分文字列に含む下位グレード大会名・併催優先
    ("クイーンズクライマックスシリーズ", "G3"),
    ("QCシリーズ", "G3"),
    ("第13回クイーンズクライマックス/QCシリーズ", "G3"),
    ("第13回クイーンズクライマックス/クイーンズクライマックスシリーズ", "G3"),
    ("レディースオールスター", "G2"),
    ("第9回レディースオールスター", "G2"),
    ("ヤングダービー", "G1"),
    ("第11回ヤングダービー", "G1"),
    ("スピードクイーンメモリアル", "G1"),
    ("第1回スピードクイーンメモリアル", "G1"),
    # 規則 3: SG 固定大会名・併催・境界条件
    ("ボートレースクラシック", "SG"),
    ("第59回総理大臣杯", "SG"),
    ("鳳凰賞", "SG"),
    ("ボートレースオールスター", "SG"),
    ("笹川賞", "SG"),
    ("グランドチャンピオン", "SG"),
    ("オーシャンカップ", "SG"),
    ("ボートレースメモリアル", "SG"),
    ("モーターボート記念", "SG"),
    ("ボートレースダービー", "SG"),
    ("全日本選手権", "SG"),
    ("第71回全日本選手権", "SG"),
    ("チャレンジカップ", "SG"),
    ("第26回チャレンジカップ", "SG"),
    ("ボートレースチャレンジカップ", "SG"),
    ("第26回チャレンジカップ/第10回レディースチャレンジカップ", "SG"),
    ("グランプリシリーズ", "SG"),
    ("賞金王決定戦", "SG"),
    ("賞金王シリーズ", "SG"),
    ("ボートレースグランプリ", "SG"),
    ("グランプリ", "SG"),
    ("第39回グランプリ", "SG"),
    ("第39回グランプリ（賞金王決定戦）", "SG"),
    ("唐津チャレンジカップ", None),
    ("住之江グランプリ", None),
    ("グランプリカップ", None),
    ("市民全日本選手権", None),
    # 規則 4: G1 固定大会名・地区選手権・周年記念・場外施設語除外・単語境界・大小文字無視
    ("BBCトーナメント", "G1"),
    ("ボートレースバトルチャンピオントーナメント", "G1"),
    ("マスターズチャンピオン", "G1"),
    ("名人戦", "G1"),
    ("第25回名人戦", "G1"),
    ("レディースチャンピオン", "G1"),
    ("女子王座決定戦", "G1"),
    ("第13回クイーンズクライマックス", "G1"),
    ("第54回高松宮記念特別競走", "G1"),
    ("ダイヤモンドカップ", "G1"),
    ("関東地区選手権", "G1"),
    ("東海地区選手権", "G1"),
    ("近畿地区選手権", "G1"),
    ("四国地区選手権", "G1"),
    ("中国地区選手権", "G1"),
    ("九州地区選手権", "G1"),
    ("オールジャパン竹島特別 開設71周年記念競走", "G1"),
    ("大渦大賞開設73周年記念競走", "G1"),
    ("徳山クラウン争奪戦開設73周年記念競走", "G1"),
    ("読売新聞社杯 全日本王座決定戦 開設71周年記念", "G1"),
    ("開設71周年記念 海響王決定戦", "G1"),
    ("開設72周年記念競走トコタンキング決定戦", "G1"),
    ("開設50周年記念競走", "G1"),
    ("開設100周年記念競走", "G1"),
    ("開設49周年記念競走", None),
    ("JBP杯 開設71周年記念競走", "G1"),
    ("MOOOVI浜名湖開設50周年記念", None),
    ("BTSみやき開設17周年記念", None),
    ("BTSみやき開設55周年記念", None),
    ("BTSりんくう開設14周年記念競走", None),
    ("BTSりんくう11周年泉佐野市制75周年記念競走", None),
    ("Mooovi浜名湖7周年記念三ケ日みかん杯", None),
    ("トータリゼータエンジニアリング杯BTS呉開設記念", None),
    ("MBP洲本開設55周年記念", None),
    ("BP梅田開設55周年記念", None),
    ("ボートピア梅田開設55周年記念", None),
    ("ミニボートピア洲本開設55周年記念", None),
    ("オラレ日南開設55周年記念", None),
    ("ボートレースチケットショップ河辺開設55周年記念", None),
    ("外向発売所開設55周年記念", None),
    ("江戸川名人戦", None),
    # 規則 5: G2 固定大会名・紛らわしい非 G2 実例
    ("レディースチャレンジカップ", "G2"),
    ("第10回レディースチャレンジカップ", "G2"),
    ("モーターボート大賞", "G2"),
    ("全国ボートレース甲子園", "G2"),
    ("ボートレース甲子園", "G2"),
    ("秩父宮妃記念杯", "G2"),
    ("モーターボート誕生祭", "G2"),
    ("福井新聞社杯第30回三国ボートレース大賞", None),
    # 規則 6: G3 固定大会名
    ("オールレディース ビーナスちゃんカップ", "G3"),
    ("オールレディース 三国レディースカップ", "G3"),
    ("マスターズリーグ", "G3"),
    ("日本モーターボート選手会会長賞 マスターズ第10戦", "G3"),
    ("イースタンヤング", "G3"),
    ("ウエスタンヤング", "G3"),
    ("サッポロビール企業杯", "G3"),
    # 規則 7: 一般と確定できるシリーズ・表記
    ("スカパー!・JLC杯ルーキーシリーズ第23戦", "一般"),
    ("ルーキーシリーズ第23戦スカパー!JLC杯", "一般"),
    ("ヴィーナスシリーズ第18戦常滑シンデレラカップ", "一般"),
    ("ヴィーナスS第17戦是政プリンセスカップ", "一般"),
    ("にっぽん未来プロジェクト競走in桐生", "一般"),
    ("ミッドナイトボートレース9th", "一般"),
    ("MNBR下関8th", "一般"),
    ("一般戦", "一般"),
    ("XMNBR杯", None),
    ("MNBR2杯", None),
    # 規則 8: 企業冠・合成フィクスチャ等の判定不能 → None
    ("サッポロビールカップ", None),
    ("PayPay銀行杯", None),
    ("第13回富士通フロンテックカップ", None),
    (NAME_04, None),
    (NAME_20, None),
]


@pytest.mark.parametrize(("event_name", "want"), _INFER_GRADE_CASES)
def test_infer_grade_examples(event_name, want):
    assert GRADES == ("SG", "G1", "G2", "G3", "一般")
    got = infer_grade(event_name)
    assert got == want
    assert got is None or got in GRADES


def test_parse_b_infers_grade_from_event_name():
    events = [
        ("01", "第26回チャレンジカップ/第10回レディースチャレンジカップ", "SG"),
        ("02", "JBP杯 開設71周年記念競走", "G1"),
        ("03", "第10回レディースチャレンジカップ", "G2"),
        ("04", "オールレディース 三国レディースカップ", "G3"),
        ("05", "ヴィーナスS第17戦是政プリンセスカップ", "一般"),
        ("06", "サッポロビールカップ", None),
    ]
    race2 = " 2R  予選               H1800m  電話投票締切予定11:15 "
    blocks = [
        [
            f"{jcd}BBGN",
            "*** 番組表 ***",
            "",
            f"  {event_name}",
            "",
            _RACE,
            *_ENTRIES,
            race2,
            *_ENTRIES,
            f"{jcd}BEND",
        ]
        for jcd, event_name, _ in events
    ]
    res = parse_b(_file(*blocks), DATE)
    assert len(res.races) == 12
    for jcd, event_name, want_grade in events:
        venue_races = [r for r in res.races if r["jcd"] == jcd]
        assert len(venue_races) == 2
        assert {r["event_name"] for r in venue_races} == {event_name}
        assert [r["grade"] for r in venue_races] == [want_grade, want_grade]


_UNPUB_B = "この場のデータ更新は、いましばらくお待ちください。"


def _unpub_b(jcd="17", name=None, notice=_UNPUB_B, extra=()):
    name = VENUES[jcd] if name is None else name
    # 実データは場名の字間に全角スペースが入る（「ボートレース宮　島」）
    shown = name[0] + "　" + name[1:] if len(name) == 2 else name
    return [f"{jcd}BBGN", "", "", f"ボートレース{shown}", notice, *extra, "", "", f"{jcd}BEND"]


def test_unpublished_venue_b():
    res = parse_b(_file(_venue("04"), _unpub_b("17"), _venue("20")), DATE)
    assert res.unpublished_venues == ["17"]
    assert [r["jcd"] for r in res.races] == ["04", "20"]
    assert {e["race_id"][8:10] for e in res.entries} == {"04", "20"}
    # 場が全部未登録の B は races・entries 0 行で正常
    only = parse_b(_file(_unpub_b("17"), _unpub_b("03")), DATE)
    assert only.races == [] and only.entries == []
    assert only.unpublished_venues == ["17", "03"]
    assert parse_b(_file(_venue("04")), DATE).unpublished_venues == []


@pytest.mark.parametrize(
    "block",
    [
        _unpub_b("17", notice="この場のデータは、いましばらくお待ちください。"),  # 文言が違う
        _unpub_b("17", notice="データは、この場の全レース終了後に登録されます。"),  # K の文言
        _unpub_b("17", name="尼崎"),  # 場名が場コードと違う
        _unpub_b("17", extra=["余計な行"]),  # 未登録の文言に加えて他の行
        _unpub_b("17")[:3] + [_unpub_b("17")[4]] + _unpub_b("17")[5:],  # 場名の行が無い
    ],
)
def test_unpublished_venue_b_violations_raise(block):
    with pytest.raises(ParseError):
        parse_b(_file(block), DATE)
