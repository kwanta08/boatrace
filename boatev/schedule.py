"""B ファイル（番組表）から開催場・レース番号を読む。"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from pathlib import Path

from boatev.lzh import extracted_txt

# 場の開始マーカー。NFKC で正規化した本文の行頭にある `NNBBGN`（K は `NNKBGN`）
_B_VENUE_MARKER = re.compile(r"^(\d{2})BBGN", re.MULTILINE)
_BLOCK_START = re.compile(r"^(\d{2})BBGN", re.MULTILINE)
_BLOCK_END = re.compile(r"^\d{2}BEND", re.MULTILINE)
_RACE_HEADER = re.compile(r"^[ \t]*(\d{1,2})R\s", re.MULTILINE)


def venues_from_b_text(text: str) -> list[str]:
    """B ファイル本文から、場の開始マーカー `NNBBGN` の jcd（2 桁）を昇順・重複なしで返す。

    全角が混ざることがあるので、NFKC で正規化してから探す。
    """
    normalized = unicodedata.normalize("NFKC", text)
    return sorted(set(_B_VENUE_MARKER.findall(normalized)))


def races_from_b_text(text: str) -> dict[str, list[int]]:
    """場ごとのレース番号（1〜12、昇順・重複なし）。

    場ブロックは `NNBBGN` から `NNBEND` または次の `NNBBGN` まで。
    """
    normalized = unicodedata.normalize("NFKC", text)
    starts = list(_BLOCK_START.finditer(normalized))
    out: dict[str, set[int]] = {}
    for i, m in enumerate(starts):
        end = len(normalized)
        if i + 1 < len(starts):
            end = starts[i + 1].start()
        e = _BLOCK_END.search(normalized, m.end(), end)
        if e:
            end = e.start()
        block = normalized[m.end() : end]
        nums = out.setdefault(m.group(1), set())
        for r in _RACE_HEADER.finditer(block):
            n = int(r.group(1))
            if 1 <= n <= 12:
                nums.add(n)
    return {jcd: sorted(nums) for jcd, nums in sorted(out.items())}


def read_b_races(data_dir: Path, date: dt.date) -> dict[str, list[int]] | None:
    """解凍済みの B を読んで場ごとのレース番号を返す。B が無ければ None。OSError はそのまま。"""
    p = extracted_txt(data_dir, "B", date)
    if p is None:
        return None
    return races_from_b_text(p.read_bytes().decode("cp932", errors="replace"))
