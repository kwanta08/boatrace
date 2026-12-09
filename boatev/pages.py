"""オッズ・直前情報ページの URL・保存先・保存・形の判定・旧保存名の移行。"""

from __future__ import annotations

import datetime as dt
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

PAGE_KINDS = ("odds", "beforeinfo")
# ページ種別 → URL のパス部分（{race_page_base}/<path>?rno=..&jcd=..&hd=..）
PAGE_PATHS = {"odds": "oddstf", "beforeinfo": "beforeinfo"}
_TITLE_WORD = {"odds": "オッズ", "beforeinfo": "直前情報"}
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\s*>", re.IGNORECASE | re.DOTALL)
_DATE_DIR = re.compile(r"^\d{8}$")
_LEGACY_NAME = re.compile(r"^(\d{2})_([1-9])\.html$")


def page_url(race_page_base: str, kind: str, jcd: str, rno: int, date: dt.date) -> str:
    return f"{race_page_base.rstrip('/')}/{PAGE_PATHS[kind]}?rno={rno}&jcd={jcd}&hd={date:%Y%m%d}"


def page_path(data_dir: Path, kind: str, jcd: str, rno: int, date: dt.date) -> Path:
    """保存先 `data_dir/raw/pages/<kind>/YYYYMMDD/<jcd>_<rno 2 桁>.html`。"""
    name = f"{jcd}_{rno:02d}.html"
    return Path(data_dir) / "raw" / "pages" / kind / f"{date:%Y%m%d}" / name


def save_atomic(dest: Path, body: bytes) -> None:
    """同じディレクトリの一時ファイルに書いて置き換える。失敗時は一時ファイルを消す。"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        os.replace(tmp, dest)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def looks_like_page(kind: str, body: bytes) -> bool:
    """`<title>` に種別のキーワード（odds: オッズ、beforeinfo: 直前情報）があるか。"""
    word = _TITLE_WORD[kind]
    m = _TITLE_RE.search(body.decode("utf-8", errors="replace"))
    return m is not None and word in m.group(1)


@dataclass
class MigrationResult:
    renamed: list[tuple[Path, Path]] = field(default_factory=list)
    conflicts: list[Path] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)


def migrate_legacy_names(data_dir: Path) -> MigrationResult:
    """旧名 `<jcd>_<1 桁>.html` を `<jcd>_0<r>.html` へ改名する（上書きしない）。

    改名やディレクトリ一覧の OSError は上げず `errors`（パスと理由）に集めて次へ進む。
    """
    result = MigrationResult()
    root = Path(data_dir) / "raw" / "pages"
    for kind in PAGE_KINDS:
        kdir = root / kind
        try:
            if not kdir.is_dir():
                continue
            ddirs = sorted(kdir.iterdir())
        except OSError as e:
            result.errors.append((kdir, f"{type(e).__name__}: {e}"))
            continue
        for ddir in ddirs:
            try:
                if not ddir.is_dir() or not _DATE_DIR.match(ddir.name):
                    continue
                olds = sorted(ddir.iterdir())
            except OSError as e:
                result.errors.append((ddir, f"{type(e).__name__}: {e}"))
                continue
            for old in olds:
                m = _LEGACY_NAME.match(old.name)
                if not m or not old.is_file():
                    continue
                new = ddir / f"{m.group(1)}_0{m.group(2)}.html"
                if new.exists():
                    result.conflicts.append(old)
                    continue
                try:
                    os.rename(old, new)
                except OSError as e:
                    result.errors.append((old, f"{type(e).__name__}: {e}"))
                    continue
                result.renamed.append((old, new))
    return result
