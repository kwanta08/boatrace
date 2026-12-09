"""公式データ（cp932、全角数字・全角スペース混在）の復号と正規化。"""

from __future__ import annotations

import unicodedata


class ParseError(Exception):
    """公式ファイルの形が想定と違う。line_no は 1 始まりの行番号（不明なら None）。"""

    def __init__(self, message: str, line_no: int | None = None) -> None:
        self.message = message
        self.line_no = line_no
        super().__init__(f"{line_no}行目: {message}" if line_no is not None else message)


def decode_official(raw: bytes) -> str:
    """cp932 で復号し（不正なバイトは置換）、NFKC で全角英数・全角スペースを正規化する。

    cp932 は Shift_JIS の上位集合で、実データの齊・邉などを読める。
    """
    return unicodedata.normalize("NFKC", raw.decode("cp932", errors="replace"))
