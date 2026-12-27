"""保存ページ全部の締切一覧を読み、番組表と比べる（s27 C14 前半）。読むだけ。

写し（tools/snap_prod.py の出力）の直前情報・本判定のオッズ・スナップショットのページを
`closesched.parse_close_schedule` で読み、次を数える：
- 読めないページ（None）の数
- 表の時刻と番組表の締切の違い（後ろ・前）があるページを、場・種類ごとに最初と最後の取得時刻で
- 当日のタブが順延・中止のページ
- 記録済みのレース（bets_log）で、判定に使った直前情報ページの表での今の締切（close_of）が
  番組表と違うもの：判定時刻が今の締切の何分前だったか

使い方：python -I close_parse_check.py --code <木> --snap <写し> --days 20261224 ...
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

NAME = re.compile(r"^(\d{2})_(\d{2})_(?:(T10|T2)_)?(\d{6})\.html$")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--snap", required=True, type=Path)
    ap.add_argument("--days", nargs="+", required=True)
    args = ap.parse_args()
    sys.path.insert(0, str(args.code.resolve()))

    import pyarrow.parquet as pq

    import boatev
    from boatev import closesched, parse_pages, today

    print(f"boatev: {boatev.__file__}")
    data = args.snap / "data"
    bad_total = 0
    for ymd in args.days:
        day = dt.datetime.strptime(ymd, "%Y%m%d").date()
        races = pq.read_table(data / "processed" / "races" / f"{ymd}.parquet").to_pylist()
        prog = {(r["jcd"], int(r["rno"])): r["close_time"] for r in races}
        dirs = {
            "beforeinfo": data / "today" / "pages" / "beforeinfo" / ymd,
            "odds": data / "today" / "pages" / "odds" / ymd,
            "snapshot": data / "today" / "shadow" / "pages" / ymd,
        }
        counts: Counter = Counter()
        changed: dict[tuple[str, str], list[str]] = defaultdict(list)
        notice_only: Counter = Counter()
        cancelled: dict[str, list[str]] = defaultdict(list)
        for kind, d in dirs.items():
            if not d.is_dir():
                continue
            for p in sorted(d.iterdir()):
                m = NAME.match(p.name)
                if not m:
                    counts[(kind, "name?")] += 1
                    continue
                jcd, hhmmss = m.group(1), m.group(4)
                sched = closesched.parse_close_schedule(
                    parse_pages.decode_page(p.read_bytes()), day, jcd
                )
                counts[(kind, "pages")] += 1
                if sched is None:
                    counts[(kind, "None")] += 1
                    bad_total += 1
                    print(f"読めない: {kind} {ymd}/{p.name}")
                    continue
                if sched.day_cancelled:
                    cancelled[jcd].append(f"{kind}:{hhmmss}")
                diffs = []
                for rno, t in sorted(sched.times.items()):
                    pt = prog.get((jcd, rno))
                    if pt is None:
                        diffs.append(f"{rno}R 番組表なし")
                    elif t != pt:
                        sign = "+" if t > pt else "-"
                        diffs.append(f"{rno}R {pt:%H:%M}{sign}{t:%H:%M}")
                if diffs:
                    counts[(kind, "changed")] += 1
                    changed[(jcd, kind)].append(
                        f"{hhmmss}{'(注記)' if sched.changed_notice else ''}"
                    )
                elif sched.changed_notice:
                    notice_only[(jcd, kind)] += 1
        print(f"== {ymd}")
        for k in sorted(counts):
            print(f"  {k[0]} {k[1]}: {counts[k]}")
        for (jcd, kind), lst in sorted(changed.items()):
            notes = sum(1 for x in lst if "注記" in x)
            print(
                f"  変更あり {jcd} {kind}: {len(lst)} 枚（注記つき {notes}）"
                f" {lst[0][:6]}〜{lst[-1][:6]}"
            )
        for (jcd, kind), n in sorted(notice_only.items()):
            print(f"  注記だけ（表は番組表と同じ）{jcd} {kind}: {n} 枚")
        for jcd, lst in sorted(cancelled.items()):
            print(f"  タブ順延・中止 {jcd}: {len(lst)} 枚 {lst[0]}〜{lst[-1]}")
        # 記録済みのレース：判定に使った直前情報ページでの今の締切
        logs = pq.read_table(data / "today" / "bets_log" / f"{ymd}.parquet").to_pylist()
        early = []
        for r in logs:
            jcd, rno = r["jcd"], int(r["rno"])
            dec = r["decided_at"].astimezone(today.JST)
            cands = sorted(
                p
                for p in dirs["beforeinfo"].glob(f"{jcd}_{rno:02d}_*.html")
                if p.stem.rsplit("_", 1)[1] <= f"{dec:%H%M%S}"
            )
            if not cands:
                continue
            sched = closesched.parse_close_schedule(
                parse_pages.decode_page(cands[-1].read_bytes()), day, jcd
            )
            now_close = closesched.close_of(r["close_time"], sched, rno)
            if now_close != r["close_time"]:
                c = dt.datetime.combine(day, now_close, tzinfo=today.JST)
                early.append(
                    f"{r['race_id']} 番組表 {r['close_time']:%H:%M} → {now_close:%H:%M}、"
                    f"判定 {dec:%H:%M:%S}（今の締切の {(c - dec).total_seconds() / 60:.1f} 分前）"
                    f" {r['decision']}"
                )
        print(
            f"  記録済み {len(logs)} 件のうち、判定時のページで締切が変わっていた {len(early)} 件"
        )
        for x in early:
            print(f"    {x}")
    print(f"読めないページ 合計 {bad_total}")
    return 0 if bad_total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
