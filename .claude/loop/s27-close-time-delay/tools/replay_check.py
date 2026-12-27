"""保存したページから `today.run_race` で過去日の記録済みレースを再生し、署名を書く（s27 C14）。

s26 の replay_check.py を元にした。写し（tools/snap_prod.py の出力）は読むだけで、一時フォルダ
（--work）に入力を写して再生する。ネットワークには出ない（偽の session、socket の接続を禁止）。
旧コードと新コードで同じ入力を再生し、tools/replay_compare.py で署名を比べる。

使い方（コードの木を --code で選ぶ。-I なので PYTHONPATH は効かない）：
    .venv/Scripts/python -I replay_check.py --code <木> --snap <写し> --work <一時フォルダ> \
        --models <models> --days 20261224 20261225 20261226 --signature <出力.jsonl>

各日について、写しの bets_log の行を decided_at の順に再生する。各レースの直前情報は T-5 の
オッズページより前で最後に保存したもの、オッズは odds_t5 の fetched_at の時刻のファイル。
時計は decided_at の 15 秒前から始める。署名はレースごとに、終了コード・標準出力・bets_log の行
（decided_at を除く全列）・odds_t5 の行・使った直前情報のファイル名。
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime as dt
import io
import json
import shutil
import socket
import sys
from pathlib import Path


def _no_network(*a, **k):
    raise RuntimeError("replay_check: ネットワークへの接続は禁止")


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, sec: float) -> None:
        assert sec >= 0
        self.t += sec


class Resp:
    def __init__(self, url: str, body: bytes) -> None:
        self.url = url
        self.status_code = 200
        self.content = body


class Session:
    def __init__(self, clock: Clock, pages: dict[str, bytes]) -> None:
        self.clock = clock
        self.pages = pages
        self.calls: list[str] = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        self.clock.t += 0.5
        kind = "odds" if "/oddstf" in url else "beforeinfo"
        return Resp(url, self.pages[kind])


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _jsonable(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--snap", required=True, type=Path, help="tools/snap_prod.py の写し")
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--models", required=True, type=Path, help="モデルのフォルダ（読むだけ）")
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--signature", required=True, type=Path)
    ap.add_argument(
        "--isolate",
        action="store_true",
        help="各レースの前に当日の bets_log を写しの「そのレースより前に記録された行」に戻す",
    )
    args = ap.parse_args()

    sys.path.insert(0, str(args.code.resolve()))
    socket.socket.connect = _no_network  # type: ignore[method-assign]
    socket.create_connection = _no_network  # type: ignore[assignment]

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    import boatev
    from boatev import betslog, today
    from boatev.config import load_config

    code_file = Path(boatev.__file__).resolve()
    print(f"boatev: {code_file}")
    if args.code.resolve() not in code_file.parents:
        print("boatev が --code の木から読まれていない")
        return 2

    snap_data = args.snap / "data"
    cfg0 = load_config(args.snap / "config.yaml")
    if args.work.exists():
        print(f"--work が既にある: {args.work}")
        return 2
    work_data = args.work / "data"
    cfg = dataclasses.replace(cfg0, data_dir=work_data, models_dir=args.models, role="exec")

    days = [dt.datetime.strptime(d, "%Y%m%d").date() for d in args.days]
    for d in days:
        ymd = f"{d:%Y%m%d}"
        for table_dir in (snap_data / "processed").iterdir():
            f = table_dir / f"{ymd}.parquet"
            if f.is_file():
                _copy(f, work_data / "processed" / table_dir.name / f.name)
        shutil.copytree(
            snap_data / "today" / "prepared" / ymd, work_data / "today" / "prepared" / ymd
        )
    total = 0
    sig_lines: list[str] = []
    for d in days:
        ymd = f"{d:%Y%m%d}"
        for f in (snap_data / "today" / "bets_log").glob("*.parquet"):
            if f.stem < ymd:
                _copy(f, work_data / "today" / "bets_log" / f.name)
        day_table = pq.read_table(snap_data / "today" / "bets_log" / f"{ymd}.parquet")
        rows = day_table.to_pylist()
        t5 = pq.read_table(snap_data / "today" / "odds_t5" / f"{ymd}.parquet").to_pylist()
        t5_at: dict[str, dt.datetime] = {}
        for r in t5:
            t5_at.setdefault(r["race_id"], r["fetched_at"])
        rows.sort(key=lambda r: (r["decided_at"], r["race_id"]))
        pages_dir = snap_data / "today" / "pages"
        for row in rows:
            rid, jcd, rno = row["race_id"], row["jcd"], row["rno"]
            fa = t5_at.get(rid)
            if fa is None:
                cands = sorted((pages_dir / "odds" / ymd).glob(f"{jcd}_{rno:02d}_*.html"))
                if not cands:
                    print(f"{rid}: オッズページが無い。飛ばす")
                    continue
                odds_file = cands[-1]
            else:
                hhmmss = fa.astimezone(today.JST).strftime("%H%M%S")
                odds_file = pages_dir / "odds" / ymd / f"{jcd}_{rno:02d}_{hhmmss}.html"
            if not odds_file.is_file():
                print(f"{rid}: オッズページ {odds_file.name} が無い。飛ばす")
                continue
            bi = sorted(
                p
                for p in (pages_dir / "beforeinfo" / ymd).glob(f"{jcd}_{rno:02d}_*.html")
                if p.stem.rsplit("_", 1)[1] <= odds_file.stem.rsplit("_", 1)[1]
            )
            if not bi:
                print(f"{rid}: 直前情報ページが無い。飛ばす")
                continue
            if args.isolate:  # 前のレースの再生の結果（予算）を持ち越さない
                dest = work_data / "today" / "bets_log" / f"{ymd}.parquet"
                dest.parent.mkdir(parents=True, exist_ok=True)
                col = day_table["decided_at"]
                mask = pc.less(col, pa.scalar(row["decided_at"], type=col.type))
                pq.write_table(day_table.filter(mask), dest)
            pages = {"odds": odds_file.read_bytes(), "beforeinfo": bi[-1].read_bytes()}
            clock = Clock()
            session = Session(clock, pages)
            at = row["decided_at"].astimezone(today.JST) - dt.timedelta(seconds=15)
            for _try in range(3):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = today.run_race(
                        cfg,
                        jcd,
                        rno,
                        now=at,
                        session=session,
                        clock=clock.monotonic,
                        sleep=clock.sleep,
                    )
                if code == 0 or "WinError 32" not in buf.getvalue():
                    break
                print(f"{rid}: WinError 32 で失敗。やり直す（{_try + 1}）")
            total += 1
            got = {r["race_id"]: r for r in betslog.read_day(work_data, "bets_log", d)}.get(rid)
            sig = {
                "race_id": rid,
                "exit": code,
                "beforeinfo": bi[-1].name,
                "odds": odds_file.name,
                "requests": len(session.calls),
                "stdout": buf.getvalue(),
                "row": None
                if got is None
                else {k: _jsonable(v) for k, v in got.items() if k != "decided_at"},
                "odds_t5": [
                    (r["boat"], r["odds"], r["snapshot"])
                    for r in betslog.read_day(work_data, "odds_t5", d)
                    if r["race_id"] == rid
                ],
            }
            sig_lines.append(json.dumps(sig, ensure_ascii=False, sort_keys=True))
        print(f"{ymd}: 再生 {len(rows)} 行")
    args.signature.write_text("\n".join(sig_lines) + "\n", encoding="utf-8")
    print(f"合計：再生 {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
