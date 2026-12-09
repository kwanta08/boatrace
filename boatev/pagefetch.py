"""`boatev odds` / `boatev beforeinfo`：オッズ・直前情報ページの取得（spec「実装順序」4）。

処理順：role 確認 → ロック `page` → 旧保存名の移行 → Fetcher 1 つ → 日付の新しい順。
対象レースは B（番組表）から決める。保存済みは飛ばす（force で取り直し）。
HTTP 200 かつ `<title>` が種別に合うときだけ保存する。

終了コード：0 全部成功 / 1 エラーあり・打ち切り・ロック中 / 2 role / 130 Ctrl-C。
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import requests

from boatev.config import Config
from boatev.fetch import FetchBusy, Fetcher, fetch_lock
from boatev.pages import (
    PAGE_KINDS,
    looks_like_page,
    migrate_legacy_names,
    page_path,
    page_url,
    save_atomic,
)
from boatev.schedule import read_b_races

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_ROLE = 2
EXIT_INTERRUPTED = 130

MAX_CONSECUTIVE_FAILURES = 5
_SERVER_SIDE_STATUS = frozenset({403, 429})


def _is_server_side(status: int) -> bool:
    return status in _SERVER_SIDE_STATUS or 500 <= status <= 599


@dataclass
class _Counts:
    requests: int = 0
    saved: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def run_pagefetch(
    cfg: Config,
    kind: str,
    start: dt.date,
    end: dt.date,
    *,
    jcds: list[str] | None = None,
    rnos: list[int] | None = None,
    force: bool = False,
    today: dt.date | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """start〜end（両端含む、新しい順）のページを取得して保存し、終了コードを返す。"""
    if kind not in PAGE_KINDS:
        raise ValueError(f"kind は {PAGE_KINDS} のどちらか: {kind!r}")
    today = today if today is not None else dt.date.today()
    if start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    if end >= today:
        raise ValueError(f"end が今日（{today}）以降: {end}")

    if cfg.role != "exec":
        print(
            f"machine.role={cfg.role!r} ではページを取得しない"
            "（開発PCからオッズ・直前情報ページにはアクセスしない）"
        )
        return EXIT_ROLE

    try:
        with fetch_lock(cfg.data_dir, "page"):
            return _run_locked(cfg, kind, start, end, jcds, rnos, force, session, clock, sleep)
    except FetchBusy as e:
        print(f"取得を始められません: {e}")
        return EXIT_ERRORS


def _report_migration(cfg: Config) -> list[str]:
    """旧保存名を移行して結果を表示し、移行エラーをエラー一覧用の文字列で返す。"""
    res = migrate_legacy_names(cfg.data_dir)
    if not (res.renamed or res.conflicts or res.errors):
        return []
    print(
        f"旧保存名の移行: 改名 {len(res.renamed)} / 衝突 {len(res.conflicts)} / "
        f"エラー {len(res.errors)}"
    )
    for old, new in res.renamed:
        print(f"  改名 {old} -> {new}")
    for old in res.conflicts:
        print(f"  衝突（新名が既にある。旧名は残す） {old}")
    for path, reason in res.errors:
        print(f"  移行エラー {path}: {reason}")
    return [f"旧保存名の移行: {path}: {reason}" for path, reason in res.errors]


def _run_locked(
    cfg: Config,
    kind: str,
    start: dt.date,
    end: dt.date,
    jcds: list[str] | None,
    rnos: list[int] | None,
    force: bool,
    session: Any,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
) -> int:
    now = clock if clock is not None else time.monotonic
    t0 = now()
    counts = _Counts()
    streak = 0
    aborted = False
    interrupted = False

    try:
        counts.errors.extend(_report_migration(cfg))
        kwargs: dict[str, Any] = {"session": session}
        if clock is not None:
            kwargs["clock"] = clock
        if sleep is not None:
            kwargs["sleep"] = sleep
        fetcher = Fetcher.from_config(cfg, **kwargs)

        date = end
        while date >= start and not aborted:
            before = (counts.requests, counts.saved, counts.skipped, len(counts.errors))
            streak, aborted = _process_date(
                fetcher, cfg, kind, date, jcds, rnos, force, counts, streak
            )
            r, s, k, e = (
                counts.requests - before[0],
                counts.saved - before[1],
                counts.skipped - before[2],
                len(counts.errors) - before[3],
            )
            print(f"{date.isoformat()} リクエスト {r} / 保存 {s} / 飛ばし {k} / エラー {e}")
            date -= dt.timedelta(days=1)
    except KeyboardInterrupt:
        interrupted = True

    elapsed = now() - t0
    avg = f"{elapsed / counts.requests:.1f} 秒" if counts.requests else "-"
    print(
        f"合計 リクエスト {counts.requests} / 保存 {counts.saved} / 飛ばし {counts.skipped} / "
        f"エラー {len(counts.errors)}　経過 {elapsed:.1f} 秒　1 リクエストあたり平均 {avg}"
    )
    if counts.errors:
        print(f"エラー {len(counts.errors)} 件:")
        for line in counts.errors:
            print(f"  {line}")
    if interrupted:
        print("中断した。同じコマンドを再実行すると続きから再開できる（保存済みは飛ばす）")
        return EXIT_INTERRUPTED
    if aborted:
        print(
            f"通信例外・HTTP 403/429/5xx が {MAX_CONSECUTIVE_FAILURES} 件連続したので打ち切った。"
            "時間をおいて同じコマンドを再実行すると続きから再開できる"
        )
        return EXIT_ERRORS
    return EXIT_ERRORS if counts.errors else EXIT_OK


def _process_date(
    fetcher: Fetcher,
    cfg: Config,
    kind: str,
    date: dt.date,
    jcds: list[str] | None,
    rnos: list[int] | None,
    force: bool,
    counts: _Counts,
    streak: int,
) -> tuple[int, bool]:
    """1 日分を処理して (連続失敗数, 打ち切りか) を返す。"""
    label = date.isoformat()
    try:
        races = read_b_races(cfg.data_dir, date)
    except OSError as e:
        counts.errors.append(f"{label}: B が読めない: {type(e).__name__}: {e}")
        return streak, False
    if races is None:
        counts.errors.append(f"{label}: B が無い。先に boatev download --from {label} --to {label}")
        return streak, False

    if not races:
        counts.errors.append(f"{label}: B に開催場が無い")
        return streak, False
    empty = sorted(j for j, r in races.items() if not r and (jcds is None or j in jcds))
    for jcd in empty:
        counts.errors.append(f"{label}: B にレース見出しが無い: {jcd}")

    if jcds is not None:
        missing = [j for j in jcds if j not in races]
        if missing:
            print(f"{label} 指定した場が B に無い: {','.join(missing)}")
        races = {j: r for j, r in races.items() if j in jcds}
    for jcd in sorted(races):
        for rno in sorted(races[jcd]):
            if rnos is not None and rno not in rnos:
                continue
            path = page_path(cfg.data_dir, kind, jcd, rno, date)
            if not force and path.exists():
                counts.skipped += 1
                continue
            name = f"{label} {jcd} {rno}R"
            counts.requests += 1
            try:
                resp = fetcher.get_page(page_url(cfg.race_page_base, kind, jcd, rno, date))
            except requests.RequestException as e:
                counts.errors.append(f"{name}: {type(e).__name__}: {e}")
                streak += 1
            else:
                body = resp.content
                if resp.status_code != 200:
                    counts.errors.append(f"{name}: HTTP {resp.status_code}")
                    streak = streak + 1 if _is_server_side(resp.status_code) else 0
                elif not looks_like_page(kind, body):
                    counts.errors.append(f"{name}: ページの形が想定と違う（title）。保存しない")
                    streak = 0
                else:
                    try:
                        save_atomic(path, body)
                    except OSError as e:
                        counts.errors.append(f"{name}: 保存できない: {type(e).__name__}: {e}")
                    else:
                        counts.saved += 1
                    streak = 0
            if streak >= MAX_CONSECUTIVE_FAILURES:
                return streak, True
    return streak, False
