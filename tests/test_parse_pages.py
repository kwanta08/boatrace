import datetime as dt
from pathlib import Path

import pytest
from today_helpers import FINAL_MARK, PRE_CLOSE_MARK

from boatev.parse_pages import (
    BeforeExhibitionError,
    day_canceled,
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
    # 締切前は実ページの形（tab4_time 無し・tab4_refreshText）で final=False
    p = odds(sub(ODDS, FINAL_MARK, PRE_CLOSE_MARK))
    assert p.final is False
    assert odds().final is True
    # 表示そのものが無いのは形違い
    with pytest.raises(ParseError, match="tab4_time"):
        odds(sub(ODDS, FINAL_MARK, ""))


def test_odds_pre_close_refresh_text():
    p = odds(sub(ODDS, FINAL_MARK, PRE_CLOSE_MARK))
    q = odds()
    assert p.final is False
    assert p.odds == q.odds
    assert p.absent == q.absent
    assert sorted(p.odds) == [1, 2, 3, 4, 5, 6]


REAL_PRE_CLOSE = (
    Path(__file__).resolve().parent / "fixtures/real/pages/odds_pre_close/20261223/09_05.html"
)


def test_odds_pre_close_real_sample():
    if not REAL_PRE_CLOSE.is_file():
        pytest.skip(f"実サンプルが無い: {REAL_PRE_CLOSE}")
    page = REAL_PRE_CLOSE.read_text(encoding="utf-8")
    d = dt.date(2026, 12, 23)
    p = parse_odds_page(page, d, "09", 5, accept_zero_votes=True)
    assert p.final is False
    assert p.odds == {1: 1.3, 2: 14.2, 3: 7.1, 4: 2.8, 6: 28.5}
    assert p.zero_votes == (5,)
    assert p.absent == ()
    with pytest.raises(ParseError, match="0.0"):
        parse_odds_page(page, d, "09", 5)


def _refresh(text: str) -> str:
    return f'<div class="tab4_refresh"><p class="tab4_refreshText">{text}</p></div>'


@pytest.mark.parametrize(
    ("page", "match"),
    [
        (sub(ODDS, FINAL_MARK, ""), "tab4_time が 0 個"),
        (sub(ODDS, FINAL_MARK, FINAL_MARK + PRE_CLOSE_MARK), "両方ある"),
        (sub(ODDS, FINAL_MARK, FINAL_MARK * 2), "tab4_time が 2 個"),
        (sub(ODDS, FINAL_MARK, PRE_CLOSE_MARK * 2), "tab4_refreshText が 2 個"),
        (sub(ODDS, FINAL_MARK, _refresh("オッズ更新時間")), "オッズ更新時間の表示が未知"),
        (sub(ODDS, FINAL_MARK, _refresh("発売前")), "オッズ更新時間の表示が未知"),
        (
            sub(ODDS, FINAL_MARK, _refresh("オッズ更新時間 12:17 以降")),
            "オッズ更新時間の表示が未知",
        ),
        (sub(ODDS, FINAL_MARK, '<p class="tab4_time">11:30現在</p>'), "tab4_time の表示が未知"),
        (sub(ODDS, FINAL_MARK, '<p class="tab4_time">オッズ締切前</p>'), "tab4_time の表示が未知"),
    ],
)
def test_odds_time_marker_errors(page, match):
    with pytest.raises(ParseError, match=match):
        odds(page)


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


def test_beforeinfo_weather_other():
    assert before(sub(BEFORE, ">曇り<", ">その他<")).weather == "その他"
    assert before(sub(BEFORE, ">曇り<", ">台風<")).weather == "台風"
    with pytest.raises(ParseError, match="天候"):
        before(sub(BEFORE, ">曇り<", ">竜巻<"))


def _tabbed(inner: str) -> bytes:
    tabs = f'<ul class="tab2_tabs">{inner}</ul>'
    return sub(ODDS, "<body>", "<body>" + tabs).encode("utf-8")


def test_day_canceled():
    active = '<li class="is-active2"><span class="tab2_inner">5月16日<span>{}</span></span></li>'
    other = '<li class=""><span class="tab2_inner">5月17日<span>中止</span></span></li>'
    assert day_canceled(_tabbed(active.format("中止") + other)) is True
    assert day_canceled(_tabbed(active.format("中 止"))) is True
    assert day_canceled(_tabbed(active.format("２日目") + other)) is False
    assert day_canceled(_tabbed(other)) is False
    assert day_canceled(_tabbed(active.format("中止") + active.format("中止"))) is False
    assert day_canceled(ODDS.encode("utf-8")) is False  # タブ無し
    assert day_canceled(ODDS.encode("cp932", errors="replace")) is False
    assert day_canceled(b"\xff\xfe\x00") is False
    # is-active2 が ul.tab2_tabs の外にあるときは数えない
    assert day_canceled(sub(ODDS, "<body>", "<body>" + active.format("中止")).encode()) is False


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


def _odds_with(**cells: str) -> str:
    page = ODDS
    base = {
        1: "2.5",
        2: "3.4",
        3: "10.0",
        4: "7.7",
        5: "25.3",
        6: "99.9",
    }
    for k, v in cells.items():
        old = f'<td class="oddsPoint ">{base[int(k[1:])]}</td>'
        page = sub(page, old, f'<td class="oddsPoint ">{v}</td>')
    return page


def test_odds_zero_votes_accepted():
    p = parse_odds_page(_odds_with(b4="0.0"), DATE, "04", 3, accept_zero_votes=True)
    assert p.zero_votes == (4,)
    assert sorted(p.odds) == [1, 2, 3, 5, 6]
    assert p.absent == ()
    p = parse_odds_page(_odds_with(b2="0.0", b5="0.0"), DATE, "04", 3, accept_zero_votes=True)
    assert p.zero_votes == (2, 5)
    assert sorted(p.odds) == [1, 3, 4, 6]
    p = parse_odds_page(_odds_with(b3="欠場", b6="0.0"), DATE, "04", 3, accept_zero_votes=True)
    assert p.zero_votes == (6,)
    assert p.absent == (3,)
    assert sorted(p.odds) == [1, 2, 4, 5]
    assert odds().zero_votes == ()


def test_odds_zero_votes_rejected_by_default():
    page = _odds_with(b4="0.0")
    with pytest.raises(ParseError, match="0.0（票数 0 の表示）"):
        odds(page)
    with pytest.raises(ParseError, match="0.0（票数 0 の表示）"):
        parse_odds_page(page, DATE, "04", 3, accept_zero_votes=False)


@pytest.mark.parametrize("bad", ["0.5", "0.9", "00.0", "0.00", "-", "", "1.2-1.7", "0.0x"])
def test_odds_zero_votes_only_exact_0_0(bad):
    with pytest.raises(ParseError):
        parse_odds_page(_odds_with(b4=bad), DATE, "04", 3, accept_zero_votes=True)


def test_odds_all_zero_is_error():
    page = _odds_with(b1="0.0", b2="0.0", b3="0.0", b4="0.0", b5="0.0", b6="0.0")
    with pytest.raises(ParseError, match="1 艇も無い"):
        parse_odds_page(page, DATE, "04", 3, accept_zero_votes=True)
    page = _odds_with(b1="0.0", b2="欠場", b3="欠場", b4="0.0", b5="欠場", b6="欠場")
    with pytest.raises(ParseError, match="1 艇も無い"):
        parse_odds_page(page, DATE, "04", 3, accept_zero_votes=True)
    # 欠場だけのレースは従来どおり通す
    page = _odds_with(b1="欠場", b2="欠場", b3="欠場", b4="欠場", b5="欠場", b6="欠場")
    p = odds(page)
    assert p.odds == {} and p.zero_votes == () and len(p.absent) == 6


def test_odds_all_zero_accepted_when_allowed():
    page = _odds_with(b1="0.0", b2="0.0", b3="0.0", b4="0.0", b5="0.0", b6="0.0")
    p = parse_odds_page(page, DATE, "04", 3, accept_zero_votes=True, accept_all_zero_votes=True)
    assert p.odds == {} and p.zero_votes == (1, 2, 3, 4, 5, 6) and p.absent == ()
    page = _odds_with(b1="0.0", b2="欠場", b3="欠場", b4="0.0", b5="欠場", b6="欠場")
    p = parse_odds_page(page, DATE, "04", 3, accept_zero_votes=True, accept_all_zero_votes=True)
    assert p.odds == {} and p.zero_votes == (1, 4) and p.absent == (2, 3, 5, 6)


def test_odds_all_zero_flag_requires_accept_zero_votes():
    page = _odds_with(b1="0.0", b2="0.0", b3="0.0", b4="0.0", b5="0.0", b6="0.0")
    with pytest.raises(ValueError, match="accept_zero_votes"):
        parse_odds_page(page, DATE, "04", 3, accept_all_zero_votes=True)


def test_beforeinfo_wind_image_blank():
    blank = sub(
        sub(BEFORE, ">3m<", "><"),
        '<p class="weather1_bodyUnitImage is-wind8"></p>',
        '<p class="weather1_bodyUnitImage "></p>',
    )
    p = before(blank)
    assert p.wind_dir is None and p.wind_speed is None
    assert p.weather == "曇り"
    # 風速があるのに風向の画像が無い
    with pytest.raises(ParseError, match="風向の画像"):
        before(sub(BEFORE, "is-wind8", ""))
    # 風向の画像が 2 個
    two = sub(
        BEFORE,
        '<p class="weather1_bodyUnitImage is-wind8"></p>',
        '<p class="weather1_bodyUnitImage is-wind8"></p>'
        '<p class="weather1_bodyUnitImage is-wind7"></p>',
    )
    with pytest.raises(ParseError, match="風向の画像"):
        before(two)
    # 風速が空でも is-directionN が無ければエラー
    with pytest.raises(ParseError, match="風向の画像"):
        before(sub(blank, "is-direction4", ""))
    # 風速が空でも、形の合わない・範囲外の is-windN は空とみなさない
    no_speed = sub(BEFORE, ">3m<", "><")
    for bad in ("is-wind0", "is-wind9999", "is-wind99"):
        with pytest.raises(ParseError):
            before(sub(no_speed, "is-wind8", bad))
    # 風向の画像が空でも会場の向きが範囲外ならエラー
    for bad_d in ("is-direction99", "is-direction0"):
        with pytest.raises(ParseError):
            before(sub(blank, "is-direction4", bad_d))


def test_beforeinfo_start_exhibition_blank():
    page = BEFORE
    for n in (2, 1, 3, 5, 4, 6):
        page = sub(
            page,
            f'<span class="table1_boatImage1Number is-type{n}">{n}</span>',
            "",
        )
    p = before(page)
    assert [b.exhibition_course for b in p.boats] == [None] * 6
    assert [b.exhibition_time for b in p.boats] == [6.70, 6.81, 6.75, 6.77, 6.90, 6.66]
    assert [b.tilt for b in p.boats] == [-0.5, 0.0, 0.5, 1.0, 1.5, 3.0]
    assert p.wind_dir == "西"
    # 展示タイムが 1 艇だけあっても受ける
    one = page
    for t in ("6.70", "6.81", "6.75", "6.77", "6.90"):
        one = sub(one, f'<td rowspan="4">{t}</td>', '<td rowspan="4">&nbsp;</td>')
    assert [b.exhibition_time for b in before(one).boats] == [None] * 5 + [6.66]
    # 展示タイムも全艇空（展示前・中止レース）なら BeforeExhibitionError（ParseError の子）
    none = one
    none = sub(none, '<td rowspan="4">6.66</td>', '<td rowspan="4">&nbsp;</td>')
    assert issubclass(BeforeExhibitionError, ParseError)
    with pytest.raises(BeforeExhibitionError, match="展示の掲載が無い"):
        before(none)


def _before_exhibition_page() -> str:
    page = BEFORE
    for n in (2, 1, 3, 5, 4, 6):
        page = sub(page, f'<span class="table1_boatImage1Number is-type{n}">{n}</span>', "")
    for t in ("6.70", "6.81", "6.75", "6.77", "6.90", "6.66"):
        page = sub(page, f'<td rowspan="4">{t}</td>', '<td rowspan="4">&nbsp;</td>')
    return page


def test_beforeinfo_before_exhibition_requires_valid_rows():
    page = _before_exhibition_page()
    with pytest.raises(BeforeExhibitionError):
        before(page)
    # 6 艇の行の形が壊れていれば、展示前とは言わず一般の ParseError
    broken = {
        "チルトの形": sub(page, '<td rowspan="4">-0.5</td>', '<td rowspan="4">x</td>'),
        "展示タイムの形": page.replace('<td rowspan="4">&nbsp;</td>', '<td rowspan="4">x</td>', 1),
        "艇番の重複": sub(
            page,
            '<td class="is-boatColor6 is-fs14" rowspan="4">6</td>',
            '<td class="is-boatColor5 is-fs14" rowspan="4">5</td>',
        ),
    }
    for name, bad in broken.items():
        with pytest.raises(ParseError) as ei:
            before(bad)
        assert not isinstance(ei.value, BeforeExhibitionError), name


def test_beforeinfo_not_before_exhibition_shapes():
    page = _before_exhibition_page()
    empty = '<span class="table1_boatImage1Number"> </span>'

    def _not_before(bad: str) -> None:
        with pytest.raises(ParseError) as ei:
            before(bad)
        assert not isinstance(ei.value, BeforeExhibitionError)

    # スタート展示のスパンが空文字で並ぶ（艇番入りが 1 つも無い）
    _not_before(sub(page, '<tbody class="is-p10-0">', '<tbody class="is-p10-0">' + empty * 6))
    # 艇番の重複・7 個以上
    dup = "".join(
        f'<span class="table1_boatImage1Number is-type{n}">{n}</span>' for n in (1, 1, 2, 3, 4, 5)
    )
    _not_before(sub(page, '<tbody class="is-p10-0">', '<tbody class="is-p10-0">' + dup))
    seven = "".join(
        f'<span class="table1_boatImage1Number is-type{n}">{n}</span>'
        for n in (1, 2, 3, 4, 5, 6, 1)
    )
    _not_before(sub(page, '<tbody class="is-p10-0">', '<tbody class="is-p10-0">' + seven))
    # スタート展示 0 個でも展示タイムが 1 艇でもあれば受ける
    one = page.replace('<td rowspan="4">&nbsp;</td>', '<td rowspan="4">6.70</td>', 1)
    p = before(one)
    assert [b.exhibition_course for b in p.boats] == [None] * 6
    assert [b.exhibition_time for b in p.boats] == [6.70] + [None] * 5


def test_odds_four_digit_integer():
    p = odds(_odds_with(b6="1035"))
    assert p.odds[6] == 1035.0 and isinstance(p.odds[6], float)
    assert p.odds[1] == 2.5 and p.zero_votes == () and p.absent == ()
    p = odds(_odds_with(b6="<span class= is-fColor1>1035</span>"))
    assert p.odds[6] == 1035.0
    assert odds(_odds_with(b6="12345")).odds[6] == 12345.0
    # accept_zero_votes に関係なく受ける
    p = parse_odds_page(_odds_with(b6="1035"), DATE, "04", 3, accept_zero_votes=True)
    assert p.odds[6] == 1035.0
    for bad in ("35", "0123", "1,035", "1035.", "1035.25", "9" * 400):
        with pytest.raises(ParseError):
            odds(_odds_with(b6=bad))
    # 既存の値の読み方は不変
    assert odds(_odds_with(b6="103.5")).odds[6] == 103.5
    assert odds(_odds_with(b6="欠場")).absent == (6,)


def test_beforeinfo_start_exhibition_empty_slot():
    last = '<span class="table1_boatImage1Number is-type6">6</span>'
    empty = '<span class="table1_boatImage1Number"> </span>'
    # 最後の行が空き：読み飛ばして 5 艇に進入 1〜5、並びに無い艇は None
    p = before(sub(BEFORE, last, empty))
    assert {b.boat: b.exhibition_course for b in p.boats} == {2: 1, 1: 2, 3: 3, 5: 4, 4: 5, 6: None}
    # 空きが複数でも後ろに艇番入りが無ければ読み飛ばす
    two = sub(
        sub(BEFORE, last, empty),
        '<span class="table1_boatImage1Number is-type4">4</span>',
        empty,
    )
    assert {b.boat: b.exhibition_course for b in before(two).boats} == {
        2: 1,
        1: 2,
        3: 3,
        5: 4,
        4: None,
        6: None,
    }
    # 全行が空き（6 個とも空の span）はエラー
    allempty = BEFORE
    for n in (2, 1, 3, 5, 4, 6):
        allempty = sub(
            allempty,
            f'<span class="table1_boatImage1Number is-type{n}">{n}</span>',
            empty,
        )
    with pytest.raises(ParseError, match="スタート展示の艇番"):
        before(allempty)
    # 艇番入り 6 個の後ろに空きを足した 7 個はエラー
    with pytest.raises(ParseError, match="スタート展示の艇番"):
        before(sub(BEFORE, last, last + empty))
    # 途中の行が空き（後ろに艇番入りがある）
    mid = sub(BEFORE, '<span class="table1_boatImage1Number is-type3">3</span>', empty)
    with pytest.raises(ParseError, match="スタート展示の艇番"):
        before(mid)
    # is-typeN があるのに文字が空
    typed = sub(BEFORE, last, '<span class="table1_boatImage1Number is-type6"> </span>')
    with pytest.raises(ParseError, match="スタート展示の艇番"):
        before(typed)
    # 文字が 1〜6 でない
    with pytest.raises(ParseError, match="スタート展示の艇番"):
        before(sub(BEFORE, last, '<span class="table1_boatImage1Number is-type6">7</span>'))
