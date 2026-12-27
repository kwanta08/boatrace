"""旧コードと新コードのリプレイの署名（tools/replay_check.py の出力）を比べる（s27 C14 後半）。

レースを「今の締切が番組表と同じ」「違う」に分ける。違うかどうかは、そのレースの判定の時点
（使った直前情報ページの取得時刻）までに写しに保存された同じ場の直前情報ページのどれかで、
`closesched.close_of` が番組表と違うか（新コードの関数で判定する）。
- 同じレース：署名（終了コード・標準出力・bets_log の行・odds_t5・要求の数）が
  バイト単位で一致すること
- 違うレース：違いの種類（終了コード、close_time、標準出力だけ）を数えて並べる

使い方：python -I replay_compare.py --code <新コードの木> --snap <写し>
    --old <旧.jsonl> --new <新.jsonl>
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

NAME = re.compile(r"^(\d{2})_(\d{2})_(\d{6})\.html$")


def load(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            out[d["race_id"]] = d
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--snap", required=True, type=Path)
    ap.add_argument("--old", required=True, type=Path)
    ap.add_argument("--new", required=True, type=Path)
    args = ap.parse_args()
    sys.path.insert(0, str(args.code.resolve()))

    import pyarrow.parquet as pq

    from boatev import closesched, parse_pages

    old, new = load(args.old), load(args.new)
    data = args.snap / "data"
    cache: dict[Path, object] = {}

    def sched(p: Path, day: dt.date, jcd: str):
        if p not in cache:
            cache[p] = closesched.parse_close_schedule(
                parse_pages.decode_page(p.read_bytes()), day, jcd
            )
        return cache[p]

    progs: dict[str, dict[str, dt.time]] = {}
    same_ok = same_bad = 0
    changed: Counter = Counter()
    lines = []
    for rid in sorted(set(old) | set(new)):
        o, n = old.get(rid), new.get(rid)
        if o is None or n is None:
            same_bad += 1
            lines.append(f"{rid}: 片方にしか無い（旧 {o is not None}・新 {n is not None}）")
            continue
        ymd, jcd, rno = rid[:8], rid[8:10], int(rid[10:12])
        day = dt.datetime.strptime(ymd, "%Y%m%d").date()
        if ymd not in progs:
            rows = pq.read_table(data / "processed" / "races" / f"{ymd}.parquet").to_pylist()
            progs[ymd] = {r["race_id"]: r["close_time"] for r in rows}
        programmed = progs[ymd][rid]
        used = o["beforeinfo"].rsplit("_", 1)[1].split(".")[0]
        d = data / "today" / "pages" / "beforeinfo" / ymd
        pages = [
            p
            for p in d.glob(f"{jcd}_*.html")
            if NAME.match(p.name) and NAME.match(p.name).group(3) <= used
        ]
        is_changed = any(
            closesched.close_of(programmed, sched(p, day, jcd), rno) != programmed for p in pages
        )
        if not is_changed:
            if o == n:
                same_ok += 1
            else:
                same_bad += 1
                keys = [k for k in o if o[k] != n.get(k)]
                lines.append(f"{rid}: 締切が同じなのに違う {keys}")
            continue
        kinds = []
        if o["exit"] != n["exit"]:
            kinds.append(f"終了 {o['exit']}→{n['exit']}")
        orow, nrow = o["row"], n["row"]
        if orow and nrow:
            if orow.get("close_time") != nrow.get("close_time"):
                kinds.append("close_time")
            others = [k for k in orow if k != "close_time" and orow.get(k) != nrow.get(k)]
            if others:
                kinds.append(f"他の列 {others}")
        if o["stdout"] != n["stdout"] and not kinds:
            kinds.append("標準出力だけ")
        if o["odds_t5"] != n["odds_t5"]:
            kinds.append("odds_t5")
        key = " / ".join(kinds) or "同じ"
        changed[key] += 1
        lines.append(
            f"{rid}: 変更あり（番組表 {programmed:%H:%M}）: {key}"
            + (
                f"、close_time {orow.get('close_time')}→{nrow.get('close_time')}"
                if orow and nrow and "close_time" in kinds
                else ""
            )
        )
    for x in lines:
        print(x)
    print(f"締切が番組表と同じ：一致 {same_ok}、不一致 {same_bad}")
    print(f"締切が変わったレース：{sum(changed.values())} 件 {dict(changed)}")
    return 0 if same_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
