import datetime as dt
from pathlib import Path

import pytest

from boatev.lzh import extract_lzh
from boatev.schedule import races_from_b_text, read_b_races, venues_from_b_text

ROOT = Path(__file__).resolve().parent.parent
REAL_LZH_DIR = ROOT / "tests" / "fixtures" / "real" / "lzh"


def test_venues_from_b_text_sorted_unique_and_ignores_k():
    text = "STARTB\r\n24BBGN\r\nx\r\n24BEND\r\n03BBGN\r\n04BBGN\r\n03BBGN\r\n03KBGN\r\n05KBGN\r\n"
    assert venues_from_b_text(text) == ["03", "04", "24"]


def test_venues_from_b_text_normalizes_fullwidth_and_needs_line_start():
    text = "０９ＢＢＧＮ\r\n 12BBGN\r\nxx13BBGN\r\n07BBGN\r\n"
    assert venues_from_b_text(text) == ["07", "09"]


def test_venues_from_b_text_empty():
    assert venues_from_b_text("STARTB\r\n") == []


def _venue(jcd: str, n: int) -> str:
    lines = [f"{jcd}BBGN", "ボートレース場　１月　１日"]
    for r in range(1, n + 1):
        if r < 10:
            head = "　" + chr(0xFF10 + r) + "Ｒ"
        else:
            head = "".join(chr(0xFF10 + int(c)) for c in str(r)) + "Ｒ"
        lines.append(f"{head}  予選　　　　 H1800m  電話投票締切予定10:30")
        lines.append("-" * 20)
        lines.append("1 3944ＡＢＣ 25 東京 55B1 5.00 30.00 4.00 30.00 12 43.00")
        lines.append("2 4000ＤＥＦ 26 大阪 55A1 7.00 50.00 6.00 50.00 12月 43.00")
    lines.append(f"{jcd}BEND")
    return "\r\n".join(lines) + "\r\n"


def test_races_from_b_text_fullwidth_headers():
    text = "STARTB\r\n" + _venue("03", 12) + _venue("24", 12)
    assert races_from_b_text(text) == {"03": list(range(1, 13)), "24": list(range(1, 13))}


def test_races_from_b_text_fewer_races():
    text = _venue("03", 8) + _venue("04", 12)
    got = races_from_b_text(text)
    assert got["03"] == list(range(1, 9))
    assert got["04"] == list(range(1, 13))


def test_races_ignores_lines_outside_venue_blocks():
    text = "　１Ｒ  前置き\r\n" + _venue("03", 2) + "13R  ブロック外\r\n" + "99R x\r\n"
    assert races_from_b_text(text) == {"03": [1, 2]}


def test_races_ignores_out_of_range_and_blocks_without_end():
    text = "05BBGN\r\n　１Ｒ x\r\n13R x\r\n0R x\r\n06BBGN\r\n　２Ｒ x\r\n"
    assert races_from_b_text(text) == {"05": [1], "06": [2]}


def test_read_b_races_none_when_missing(tmp_path):
    assert read_b_races(tmp_path, dt.date(2024, 1, 5)) is None


def test_read_b_races_reads_cp932(tmp_path):
    d = tmp_path / "raw" / "B" / "202401"
    d.mkdir(parents=True)
    (d / "B240105.TXT").write_bytes(_venue("03", 12).encode("cp932"))
    assert read_b_races(tmp_path, dt.date(2024, 1, 5)) == {"03": list(range(1, 13))}


_REAL_B = sorted(REAL_LZH_DIR.glob("b*.lzh")) if REAL_LZH_DIR.is_dir() else []


@pytest.mark.skipif(not _REAL_B, reason="tests/fixtures/real/lzh/ に実 B が無い")
def test_real_b_races_consecutive_from_1(tmp_path, sevenzip_exe):
    for i, lzh in enumerate(_REAL_B):
        out = tmp_path / str(i)
        out.mkdir()
        (txt,) = [p for p in extract_lzh(sevenzip_exe, lzh, out) if p.suffix.lower() == ".txt"]
        text = txt.read_bytes().decode("cp932", errors="replace")
        races = races_from_b_text(text)
        assert set(races) == set(venues_from_b_text(text)), lzh
        for jcd, nums in races.items():
            if not nums:  # 「データ未登録」の場（s12 の b200803）。レースの行が無い
                assert "いましばらくお待ちください" in text, (lzh, jcd)
                continue
            assert nums == list(range(1, len(nums) + 1)), (lzh, jcd)
            assert 1 <= len(nums) <= 12, (lzh, jcd)
