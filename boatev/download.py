"""`boatev download`：番組表 B・競走成績 K の LZH の取得と解凍（spec「実装順序」ステップ 3）。

日付は古い順、1 日の中は B → K。Fetcher は 1 回の実行で 1 つだけ作り、全日付で使い回す
（LZH の 2 秒間隔を日付をまたいでも守るため）。別プロセスとの同時実行はロック `lzh` で止める。

1 件の処理：
- 取り直し対象（force、または日付が today-1 以降）：必ず取得して上書きし、解凍し直す
- それ以外：LZH あり＋TXT が読める → 飛ばす / LZH あり＋TXT 無し・読めない → 解凍だけ /
  LZH 無し → 取得して解凍

`pace_edges=True`（today 用）：lzh ロックを取った直後に `lzh_interval_sec` 待ってから始め、
要求を 1 件でも出したら、どう終わっても（Ctrl-C を除く）最後の応答の後に `lzh_interval_sec`
待ってからロックを放す。RateLimiter はプロセス内だけなので、両端で待つことで別の起動
（長期の download など）の要求との間隔もロックをまたいで保つ。

終了コード：0 全部成功 / 1 エラーあり・打ち切り・ロック中 / 2 7z 不在 / 130 Ctrl-C。
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from boatev.config import LZH_INTERVAL_MIN, Config
from boatev.fetch import FetchBusy, Fetcher, fetch_lock
from boatev.lzh import (
    KINDS,
    DownloadError,
    LzhError,
    download_lzh,
    extract_lzh,
    extracted_txt,
    find_sevenzip,
    lzh_path,
)

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_NO_SEVENZIP = 2
EXIT_INTERRUPTED = 130

MAX_CONSECUTIVE_FAILURES = 5
# 相手側の不調とみなす HTTP ステータス（通信例外と合わせて連続 5 件で打ち切る）
_SERVER_SIDE_STATUS = frozenset({403, 429})


def _is_server_side(status: int | None) -> bool:
    return status is not None and (status in _SERVER_SIDE_STATUS or 500 <= status <= 599)


@dataclass
class _Counts:
    downloaded: int = 0
    extract_only: int = 0
    skipped: int = 0
    unpublished: int = 0
    errors: list[str] = field(default_factory=list)


def _readable(path: Path) -> bool:
    """実際に開いて読めるか（ACL で読めない TXT を「取得済み」と誤認しない）。"""
    try:
        with path.open("rb") as f:
            f.read(1)
    except OSError:
        return False
    return True


def run_download(
    cfg: Config,
    start: dt.date,
    end: dt.date,
    *,
    force: bool = False,
    today: dt.date | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    pace_edges: bool = False,
) -> int:
    """start〜end（両端含む、古い順）の B・K を取得・解凍し、終了コードを返す。

    pace_edges：ロックを取った直後と（要求を出したときは）放す前に lzh_interval_sec 待つ
    （起動をまたいだ間隔の保証。モジュールの説明を参照）。既定 False は従来どおり。
    """
    today = today if today is not None else dt.date.today()
    if start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    if end > today:
        raise ValueError(f"end が今日（{today}）より後: {end}")

    if find_sevenzip(cfg.sevenzip) is None:
        print(f"7-Zip が見つかりません（config の tools.sevenzip）: {cfg.sevenzip}")
        return EXIT_NO_SEVENZIP

    try:
        with fetch_lock(cfg.data_dir, "lzh"):
            if not pace_edges:
                return _run_locked(cfg, start, end, force, today, session, clock, sleep)
            return _run_paced(cfg, start, end, force, today, session, clock, sleep)
    except FetchBusy as e:
        print(f"取得を始められません: {e}")
        return EXIT_ERRORS


class _CountingSession:
    """session の get の呼び出し数を数える（要求を 1 件でも出したかの判定用）。"""

    def __init__(self, session: Any) -> None:
        self._session = session
        self.requests = 0

    def get(self, url: str, **kwargs: Any) -> Any:
        self.requests += 1
        return self._session.get(url, **kwargs)


def _run_paced(
    cfg: Config,
    start: dt.date,
    end: dt.date,
    force: bool,
    today: dt.date,
    session: Any,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
) -> int:
    """lzh ロックの中で、両端に lzh_interval_sec の待ちを入れて `_run_locked` を呼ぶ。"""
    interval = max(cfg.lzh_interval_sec, LZH_INTERVAL_MIN)
    do_sleep = sleep if sleep is not None else time.sleep
    counting = _CountingSession(session if session is not None else requests.Session())
    try:
        do_sleep(interval)  # 前の保持者の最後の要求から間隔を空ける
    except KeyboardInterrupt:
        print("中断した。同じコマンドを再実行すると続きから再開できる（取得済みは飛ばす）")
        return EXIT_INTERRUPTED
    code: int | None = None
    try:
        code = _run_locked(cfg, start, end, force, today, counting, clock, sleep)
    finally:
        # 要求を出したなら、成功・失敗・打ち切り・例外のどれでも次の保持者との間隔を空ける
        # （Ctrl-C のときだけは待たない）
        if counting.requests > 0 and code != EXIT_INTERRUPTED:
            try:
                do_sleep(interval)
            except KeyboardInterrupt:
                code = EXIT_INTERRUPTED
    return code


def _run_locked(
    cfg: Config,
    start: dt.date,
    end: dt.date,
    force: bool,
    today: dt.date,
    session: Any,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
) -> int:
    kwargs: dict[str, Any] = {"session": session}
    if clock is not None:
        kwargs["clock"] = clock
    if sleep is not None:
        kwargs["sleep"] = sleep
    fetcher = Fetcher.from_config(cfg, **kwargs)
    now = clock if clock is not None else time.monotonic
    t0 = now()

    counts = _Counts()
    streak = 0
    aborted = False
    interrupted = False
    refetch_from = today - dt.timedelta(days=1)

    try:
        date = start
        while date <= end and not aborted:
            recent = date >= refetch_from
            parts: list[str] = []
            for kind in KINDS:
                status, streak = _process(
                    fetcher, cfg, kind, date, force or recent, recent, counts, streak
                )
                parts.append(f"{kind}:{status}")
                if streak >= MAX_CONSECUTIVE_FAILURES:
                    aborted = True
                    break
            print(f"{date.isoformat()} {' '.join(parts)}")
            date += dt.timedelta(days=1)
    except KeyboardInterrupt:
        interrupted = True

    elapsed = now() - t0
    print(
        f"取得 {counts.downloaded} / 解凍のみ {counts.extract_only} / 飛ばし {counts.skipped} / "
        f"未公開 {counts.unpublished} / エラー {len(counts.errors)}　経過 {elapsed:.1f} 秒"
    )
    if counts.errors:
        print(f"エラー {len(counts.errors)} 件:")
        for line in counts.errors:
            print(f"  {line}")
    if interrupted:
        print("中断した。同じコマンドを再実行すると続きから再開できる（取得済みは飛ばす）")
        return EXIT_INTERRUPTED
    if aborted:
        print(
            f"通信例外・HTTP 403/429/5xx が {MAX_CONSECUTIVE_FAILURES} 件連続したので打ち切った。"
            "時間をおいて同じコマンドを再実行すると続きから再開できる"
        )
        return EXIT_ERRORS
    return EXIT_ERRORS if counts.errors else EXIT_OK


def _process(
    fetcher: Fetcher,
    cfg: Config,
    kind: str,
    date: dt.date,
    refetch: bool,
    recent: bool,
    counts: _Counts,
    streak: int,
) -> tuple[str, int]:
    """1 件（kind, date）を処理して (進捗の語, 新しい連続失敗数) を返す。"""
    label = f"{date.isoformat()} {kind}"
    lzh = lzh_path(cfg.data_dir, kind, date)
    try:
        if not refetch and lzh.is_file():
            txt = extracted_txt(cfg.data_dir, kind, date)
            if txt is not None and _readable(txt):
                counts.skipped += 1
                return "飛ばし", streak
            extract_lzh(cfg.sevenzip, lzh, lzh.parent)
            counts.extract_only += 1
            return "解凍のみ", streak

        res = download_lzh(fetcher, cfg.lzh_base, cfg.data_dir, kind, date, force=refetch)
        streak = 0  # 応答を正常に受け取った
        extract_lzh(cfg.sevenzip, res.path, res.path.parent)
        counts.downloaded += 1
        return "取得", streak
    except DownloadError as e:
        if e.status_code == 404 and recent:
            counts.unpublished += 1
            return "未公開", 0
        counts.errors.append(f"{label}: {e}")
        return "エラー", streak + 1 if _is_server_side(e.status_code) else 0
    except requests.RequestException as e:
        counts.errors.append(f"{label}: {type(e).__name__}: {e}")
        return "エラー", streak + 1
    except (LzhError, OSError) as e:
        counts.errors.append(f"{label}: {type(e).__name__}: {e}")
        return "エラー", streak
