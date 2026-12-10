import datetime as dt
from pathlib import Path

import pytest

from boatev.parse_pages import (
    decode_page,
    parse_beforeinfo_page,
    parse_odds_page,
    wind_direction,
)
from boatev.textnorm import ParseError

FIX = Path(__file__).resolve().parent / "fixtures" / "pages"
DATE = dt.date(2026, 1, 15)
ODDS = (FIX / "odds.html").read_text(encoding="utf-8")
BEFORE = (FIX / "beforeinfo.html").read_text(encoding="utf-8")


def odds(page: str = ODDS, rno: int = 3):
    return parse_odds_page(page, DATE, "04", rno)


def before(page: str = BEFORE, rno: int = 3):
    return parse_beforeinfo_page(page, DATE, "04", rno)


def sub(page: str, old: str, new: str) -> str:
    assert old in page, old
    return page.replace(old, new)


def test_odds_synthetic_values():
    p = odds()
    assert p.race_id == "202601150403"
    assert p.final is True
    # 複勝の表（1.1-1.3 など）の値を拾わない
    assert p.odds == {1: 2.5, 2: 3.4, 3: 10.0, 4: 7.7, 5: 25.3, 6: 99.9}
    assert p.absent == ()


def test_odds_win_table_missing_is_error():
    # 単勝の見出しを消すと、後ろの複勝の表を単勝として読まずに落ちる
    with pytest.raises(ParseError, match="単勝オッズの見出し"):
        odds(sub(ODDS, '<span class="title7_mainLabel">単勝オッズ</span>', ""))
    # 単勝の表の値が複勝の形（1.1-1.3）なら、艇ごとの値として読めず落ちる
    with pytest.raises(ParseError, match="未知の値"):
        odds(sub(ODDS, '<td class="oddsPoint ">2.5</td>', '<td class="oddsPoint ">1.1-1.3</td>'))
    # 見出しが 2 つに増えても取り違えず落ちる
    with pytest.raises(ParseError, match="2 個"):
        odds(sub(ODDS, ">複勝オッズ</span>", ">単勝オッズ</span>"))


def test_odds_absent_boat():
    p = odds(sub(ODDS, '<td class="oddsPoint ">7.7</td>', '<td class="oddsPoint ">欠場</td>'))
    assert p.absent == (4,)
    assert 4 not in p.odds
    assert sorted(p.odds) == [1, 2, 3, 5, 6]
    # 実 HTML の欠場セル（oddsPoint is-miss is-fColor1）も同じ結果になる
    p_real = odds(
        sub(
            ODDS,
            '<td class="oddsPoint ">7.7</td>',
            '<td class="oddsPoint is-miss is-fColor1">欠場</td>',
        )
    )
    assert p_real.absent == (4,)
    assert 4 not in p_real.odds
    assert sorted(p_real.odds) == [1, 2, 3, 5, 6]


def test_odds_not_final():
    # 締切時オッズ以外の表示は final=False で返す（ParseError にするかは呼び出し側）
    p = odds(sub(ODDS, "締切時オッズ", "オッズ締切前"))
    assert p.final is False
    # 表示そのものが無いのは形違い
    with pytest.raises(ParseError, match="tab4_time"):
        odds(sub(ODDS, '<p class="tab4_time">締切時オッズ</p>', ""))


def test_beforeinfo_synthetic_values():
    p = before()
    assert p.race_id == "202601150403"
    assert [b.boat for b in p.boats] == [1, 2, 3, 4, 5, 6]
    assert [b.exhibition_time for b in p.boats] == [6.70, 6.81, 6.75, 6.77, 6.90, 6.66]
    assert [b.tilt for b in p.boats] == [-0.5, 0.0, 0.5, 1.0, 1.5, 3.0]
    # スタート展示の並びは 2,1,3,5,4,6：i 番目の艇が進入 i
    assert [b.exhibition_course for b in p.boats] == [2, 1, 3, 5, 4, 6]
    assert p.weather == "曇り"
    assert p.wind_dir == "西"
    assert p.wind_speed == 3
    assert p.wave == 7
    assert p.weather_as_of == "10:45現在"


def test_parts_changed_normalized():
    parts = [b.parts_changed for b in before().boats]
    # 全角数字は半角、`シリンダ&nbsp;` は空白を除く、交換なしは空文字
    assert parts == [
        "",
        "リング×1",
        "ピストン×2,シリンダ",
        "",
        "",
        "電気×1,ギヤ×1,キャブ×1,リング×2",
    ]


def test_wind_direction():
    assert wind_direction(8, 4) == "西"
    assert wind_direction(6, 4) == "南西"
    assert wind_direction(2, 14) == "西"
    assert wind_direction(4, 4) == "南"
    assert wind_direction(17, 4) == "無風"
    for w, d in ((1, 2), (0, 4), (4, 17), (18, 4)):
        with pytest.raises(ParseError):
            wind_direction(w, d)
    page = sub(BEFORE, "is-wind8", "is-wind17")
    assert before(page).wind_dir == "無風"
    with pytest.raises(ParseError):
        before(sub(BEFORE, "is-wind8", "is-wind7"))


def test_beforeinfo_absent_boat():
    page = sub(
        BEFORE,
        '<td rowspan="4">6.81</td>\n<td rowspan="4">0.0</td>',
        '<td rowspan="4">&nbsp;</td>\n<td rowspan="4"></td>',
    )
    b = before(page).boats[1]
    assert b.exhibition_time is None and b.tilt is None
    assert b.exhibition_course == 1
    # スタート展示に居ない艇の展示進入は null
    gone = sub(BEFORE, '<span class="table1_boatImage1Number is-type5">5</span>', "")
    p = before(gone)
    assert p.boats[4].exhibition_course is None
    assert [b.exhibition_course for b in p.boats] == [2, 1, 3, 4, None, 5]
    assert p.boats[3].exhibition_course == 4
    # 実 HTML と同じ tbody.is-fs12.is-miss・展示タイム/チルト &nbsp;・スタート展示除外
    real_miss = sub(
        BEFORE,
        '<tbody class="is-fs12 ">\n<tr>\n<td class="is-boatColor5 is-fs14" rowspan="4">5</td>',
        '<tbody class="is-fs12 is-miss">\n<tr>\n'
        '<td class="is-boatColor5 is-fs14" rowspan="4">5</td>',
    )
    real_miss = sub(
        real_miss,
        '<td rowspan="4">6.90</td>\n<td rowspan="4">1.5</td>',
        '<td rowspan="4">&nbsp;</td>\n<td rowspan="4">&nbsp;</td>',
    )
    real_miss = sub(real_miss, '<span class="table1_boatImage1Number is-type5">5</span>', "")
    p_miss = before(real_miss)
    assert len(p_miss.boats) == 6
    b5 = p_miss.boats[4]
    assert b5.boat == 5
    assert b5.exhibition_time is None
    assert b5.exhibition_course is None
    assert b5.tilt is None
    assert b5.parts_changed == ""
    assert [x.exhibition_course for x in p_miss.boats] == [2, 1, 3, 4, None, 5]


def test_rejects_wrong_title():
    with pytest.raises(ParseError, match="title"):
        odds(sub(ODDS, "オッズ（単勝・複勝）｜", "メンテナンス中｜"))
    with pytest.raises(ParseError, match="title"):
        before(sub(BEFORE, "<title>直前情報", "<title>オッズ（単勝・複勝）"))
    # 直前情報のページをオッズとして読まない
    with pytest.raises(ParseError):
        odds(BEFORE)


def test_rejects_wrong_race():
    with pytest.raises(ParseError, match="レースが違う"):
        odds(rno=4)
    with pytest.raises(ParseError, match="レースが違う"):
        parse_odds_page(ODDS, dt.date(2026, 1, 16), "04", 3)
    with pytest.raises(ParseError, match="レースが違う"):
        parse_beforeinfo_page(BEFORE, DATE, "05", 3)
    with pytest.raises(ParseError, match="racelist"):
        odds(sub(ODDS, "racelist?", "racelisx?"))
    two = sub(
        ODDS, "</ul>", '<li><a href="/x/racelist?rno=4&amp;jcd=04&amp;hd=20260115">x</a></li></ul>'
    )
    with pytest.raises(ParseError, match="2 種類"):
        odds(two)


def test_rejects_broken_shape():
    # オッズ：艇が 5 行しかない・艇番の重複
    row = ODDS.index('<tbody><tr>\n<td class="is-fs14 is-fBold is-boatColor6">')
    end = ODDS.index("</tbody>", row) + len("</tbody>")
    with pytest.raises(ParseError, match="1〜6"):
        odds(ODDS[:row] + ODDS[end:])
    with pytest.raises(ParseError):
        odds(sub(ODDS, 'is-boatColor6">6<', 'is-boatColor5">5<'))
    # 直前情報：列見出しの違い・tbody の欠け・スタート展示の見出しの欠け・気象の欠け
    with pytest.raises(ParseError, match="列見出し"):
        before(sub(BEFORE, ">チルト<", ">チルト角<"))
    i = BEFORE.index('<tbody class="is-fs12 ">')
    j = BEFORE.index("</tbody>", i) + len("</tbody>")
    with pytest.raises(ParseError, match="tbody"):
        before(BEFORE[:i] + BEFORE[j:])
    with pytest.raises(ParseError, match="スタート展示"):
        before(sub(BEFORE, "スタート展示", "スタ展"))
    with pytest.raises(ParseError, match="weather1_title"):
        before(sub(BEFORE, "weather1_title", "weather1_titel"))
    with pytest.raises(ParseError):
        before(sub(BEFORE, "is-weather", "is-weathex"))
    with pytest.raises(ParseError):
        odds("")
    with pytest.raises(ParseError):
        before("<html></html>")


def test_rejects_unknown_value():
    base = '<td class="oddsPoint ">7.7</td>'
    for bad in ("0.9", "0.0", "7.77", "-", "", "1.2-1.7"):
        with pytest.raises(ParseError):
            odds(sub(ODDS, base, f'<td class="oddsPoint ">{bad}</td>'))
    with pytest.raises(ParseError):
        before(sub(BEFORE, '<td rowspan="4">6.81</td>', '<td rowspan="4">---</td>'))
    with pytest.raises(ParseError):
        before(sub(BEFORE, '<td rowspan="4">3.0</td>', '<td rowspan="4">x</td>'))
    with pytest.raises(ParseError, match="天候"):
        before(sub(BEFORE, ">曇り<", ">竜巻<"))
    with pytest.raises(ParseError):
        before(sub(BEFORE, ">3m<", ">強い<"))
    with pytest.raises(ParseError, match="時点"):
        before(sub(BEFORE, "10:45現在", "いつか"))
    with pytest.raises(ParseError, match="スタート展示"):
        before(sub(BEFORE, 'is-type3">3</span>', 'is-type3">7</span>'))
    with pytest.raises(ParseError, match="スタート展示"):
        before(sub(BEFORE, 'is-type3">3</span>', 'is-type3">1</span>'))


def test_weather_blank_is_null_and_nr_as_of():
    page = sub(sub(BEFORE, ">3m<", "><"), "10:45現在", "11R時点")
    p = before(page)
    assert p.wind_speed is None
    assert p.weather_as_of == "11R時点"


def test_decode_page():
    assert decode_page("日本語".encode()) == "日本語"
    with pytest.raises(ParseError, match="UTF-8"):
        decode_page("日本語".encode("cp932"))


def test_deep_nesting_does_not_recurse():
    # 入れ子が極端に深くても RecursionError にならない（走査は再帰しない）
    deep = "<div>" * 20000
    assert odds(sub(ODDS, "<body>", "<body>" + deep)).odds == odds().odds
    assert before(sub(BEFORE, "<body>", "<body>" + deep)) == before()
    with pytest.raises(ParseError):
        odds("<html><head><title>x</title></head><body>" + deep + "</body></html>")


def test_rejects_non_ascii_digit_rno():
    # isdigit() が真で int() が受けない文字（上付きの 2）も ValueError でなく ParseError
    with pytest.raises(ParseError, match="レースが違う"):
        odds(sub(ODDS, "racelist?rno=3&amp;", "racelist?rno=²&amp;"))
    with pytest.raises(ParseError, match="レースが違う"):
        odds(sub(ODDS, "racelist?rno=3&amp;", "racelist?rno=３&amp;"))


def test_hostile_input_is_parse_error():
    # urlsplit が ValueError を出すリンク、int() の桁数上限（4,300 桁）を超える数字列も ParseError
    bad_url = sub(ODDS, 'href="/owpc/pc/race/racelist?', 'href="//[x/racelist?')
    with pytest.raises(ParseError, match="URL として読めない"):
        odds(bad_url)
    huge = "9" * 5000
    with pytest.raises(ParseError, match="レースが違う"):
        odds(sub(ODDS, "racelist?rno=3&amp;", f"racelist?rno={huge}&amp;"))
    with pytest.raises(ParseError, match="風向の画像"):
        before(sub(BEFORE, "is-wind8", f"is-wind{huge}"))
    with pytest.raises(ParseError, match="風向の画像"):
        before(sub(BEFORE, "is-direction4", f"is-direction{huge}"))
    with pytest.raises(ParseError, match="未知の値"):
        before(sub(BEFORE, ">3m<", f">{huge}m<"))
    with pytest.raises(ParseError, match="未知の値"):
        before(sub(BEFORE, ">7cm<", f">{huge}cm<"))
    # 400 桁のオッズは float で inf になる。桁数では絞らず、有限でない値を弾く
    with pytest.raises(ParseError, match="オッズが未知の値"):
        odds(
            sub(
                ODDS,
                '<td class="oddsPoint ">2.5</td>',
                f'<td class="oddsPoint ">{"9" * 400}.0</td>',
            )
        )
