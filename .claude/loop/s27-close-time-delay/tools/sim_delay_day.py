"""12/25・12/26 の実ページの時刻の並びで autorun.run_day を偽の子・偽の時計で回す（s27 砂場）。

ネットワーク・本物の子は使わない。races と保存ページは写し（tools/snap_prod.py）から読む。

偽の `today --race JCD R`（開始 t0、取得 ft = t0 + 15 秒）：
- その場の「ft 以前に保存された実際の直前情報ページ（どの R でも）」の最新を、砂場の
  `data/today/pages/beforeinfo/<日>/<JCD>_<RR>_<HHMMSS(ft)>.html` に写す（新コードの子だけ。
  旧コードは保存ページを読まないので写さない）
- 子の規則（コードの木に `today.EXIT_TOO_EARLY` があれば新、無ければ旧）：
  - 旧：t0 ≥ 番組表の締切 → 終了 1（取得なし）。展示あり → 0、なし → 3
  - 新：保存ページからの今の締切 known（表の時刻 ≥ 番組表ならその時刻）で
    t0 ≥ known → 1（取得なし）。写したページでの今の締切 close_now ≠ 番組表なら、
    ft ≥ close_now → 1、ft < close_now − 8 分 → 4。
    それ以外は 展示あり → 0、なし → 3
- 展示あり：そのレースが開催（写しの processed の results にある、または本番で記録された）で、
  ft が「その場のその日の最後のページの表でのそのレースの締切」の 9 分前（本番で記録できた
  レースは、その判定時刻の 20 秒前のほうが早ければそこ）から締切まで
- 所要：記録 18 秒、取得あり 16 秒、取得なし 8 秒。その他の子は 2 秒・終了 0

表の読み取りはこのツールの中の小さな正規表現で行う（テスト対象のコードと別に読む）。

使い方：python -I sim_delay_day.py --code <木> --snap <写し> --work <一時フォルダ>
    --days 20261225 20261226
"""

from __future__ import annotations

import argparse
import bisect
import dataclasses
import datetime as dt
import json
import re
import shutil
import socket
import sys
from collections import Counter, defaultdict
from pathlib import Path

JST = dt.timezone(dt.timedelta(hours=9))
NAME = re.compile(r"^(\d{2})_(\d{2})_(\d{6})\.html$")
FETCH_AFTER = 15  # 子の開始から直前情報の取得まで（本番の 12/24〜12/26 は 13〜16 秒）
TIME = re.compile(r"^(\d{1,2}):(\d{2})$")


def _no_network(*a, **k):
    raise RuntimeError("sim_delay_day: ネットワークへの接続は禁止")


def read_table(path: Path) -> tuple[dict[int, dt.time], bool]:
    """(R → 表の時刻, タブが順延・中止)。読めなければ ({}, False)。"""
    raw = path.read_bytes()
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        t = raw.decode("cp932", errors="replace")
    i = t.find("締切予定時刻")
    if i < 0:
        return {}, False
    j = t.rfind("<table", 0, i)
    k = t.find("</table>", i)
    head = t[j:i]
    rnos = [int(m) for m in re.findall(r"rno=(\d+)&amp;jcd=", head)]
    cells = [
        re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", t[i:k], re.S)
    ]
    cells = cells[-len(rnos) :] if rnos else []
    times = {}
    for r, c in zip(rnos, cells, strict=False):
        m = TIME.match(c)
        if m:
            times[r] = dt.time(int(m.group(1)), int(m.group(2)))
    tab = re.search(r'is-active2"><span class="tab2_inner">[^<]*<span>([^<]*)</span>', t)
    cancelled = bool(tab and ("順延" in tab.group(1) or "中止" in tab.group(1)))
    return times, cancelled


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--snap", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--out", type=Path, help="レースごとの結果を JSON で書く")
    args = ap.parse_args()
    sys.path.insert(0, str(args.code.resolve()))
    socket.socket.connect = _no_network  # type: ignore[method-assign]
    socket.create_connection = _no_network  # type: ignore[assignment]

    import pyarrow.parquet as pq

    import boatev
    from boatev import autorun, today
    from boatev.config import load_config

    new = hasattr(today, "EXIT_TOO_EARLY")
    print(f"boatev: {boatev.__file__}（子の規則: {'新' if new else '旧'}）")
    if args.work.exists():
        print(f"--work が既にある: {args.work}")
        return 2
    cfg0 = load_config(args.snap / "config.yaml")
    sdata = args.snap / "data"
    out: dict[str, dict] = {}
    for ymd in args.days:
        day = dt.datetime.strptime(ymd, "%Y%m%d").date()
        races = pq.read_table(sdata / "processed" / "races" / f"{ymd}.parquet").to_pylist()
        prog = {
            (r["jcd"], int(r["rno"])): dt.datetime.combine(day, r["close_time"], tzinfo=JST)
            for r in races
            if r["close_time"] is not None
        }
        results = pq.read_table(sdata / "processed" / "results" / f"{ymd}.parquet")
        held = {r["race_id"] for r in results.to_pylist()}
        real_dec = {
            r["race_id"]: r["decided_at"].astimezone(JST)
            for r in pq.read_table(sdata / "today" / "bets_log" / f"{ymd}.parquet").to_pylist()
        }
        held |= set(real_dec)
        # 実ページ：場ごとに (取得時刻, パス)
        real: dict[str, list[tuple[dt.datetime, Path]]] = defaultdict(list)
        for p in sorted((sdata / "today" / "pages" / "beforeinfo" / ymd).iterdir()):
            m = NAME.match(p.name)
            if m:
                at = dt.datetime.combine(
                    day, dt.datetime.strptime(m.group(3), "%H%M%S").time(), tzinfo=JST
                )
                real[m.group(1)].append((at, p))
        for v in real.values():
            v.sort()
        final: dict[tuple[str, int], dt.datetime] = {}
        for jcd, lst in real.items():
            times, _ = read_table(lst[-1][1])
            for rno, t in times.items():
                final[(jcd, rno)] = dt.datetime.combine(day, t, tzinfo=JST)

        root = args.work / f"{ymd}-{'new' if new else 'old'}"
        data = root / "data"
        (data / "processed" / "races").mkdir(parents=True)
        shutil.copy2(
            sdata / "processed" / "races" / f"{ymd}.parquet",
            data / "processed" / "races" / f"{ymd}.parquet",
        )
        prep = data / "today" / "prepared" / ymd / "prepared.json"
        prep.parent.mkdir(parents=True)
        prep.write_text("{}", encoding="utf-8")
        cfg = dataclasses.replace(cfg0, data_dir=data, role="exec")
        clock = {"t": dt.datetime.combine(day, dt.time(7, 30), tzinfo=JST)}
        saved = data / "today" / "pages" / "beforeinfo" / ymd
        calls: list[tuple[str, dt.datetime, int]] = []

        def now(_c=clock):
            return _c["t"]

        def sleep(sec, _c=clock):
            assert sec >= 0
            _c["t"] += dt.timedelta(seconds=sec)

        def known_close(jcd, rno, programmed, saved=saved, day=day):
            if not saved.is_dir():
                return programmed
            mine = sorted(
                (p for p in saved.iterdir() if p.name.startswith(f"{jcd}_")),
                key=lambda p: (p.stem.rsplit("_", 1)[1], p.name),
            )
            for p in reversed(mine):
                times, _ = read_table(p)
                if times:
                    t = times.get(rno)
                    if t is None:
                        return programmed
                    c = dt.datetime.combine(day, t, tzinfo=JST)
                    return c if c >= programmed else programmed
            return programmed

        def runner(
            argv,
            timeout,
            _c=clock,
            _calls=calls,
            _ymd=ymd,
            prog=prog,
            real=real,
            saved=saved,
            day=day,
            final=final,
            held=held,
            real_dec=real_dec,
            known_close=known_close,
        ):
            t0 = _c["t"]
            if argv[:2] != ["today", "--race"]:
                _c["t"] = t0 + dt.timedelta(seconds=2)
                return autorun.ChildResult(0, "")
            jcd, rno = argv[2], int(argv[3])
            rid = f"{_ymd}{jcd}{rno:02d}"
            programmed = prog[(jcd, rno)]
            ft = t0 + dt.timedelta(seconds=FETCH_AFTER)
            known = known_close(jcd, rno, programmed) if new else programmed
            if t0 >= known:
                code, dur = 1, 8
            else:
                close_now = known
                if new:
                    lst = real.get(jcd, [])
                    i = bisect.bisect_right([a for a, _ in lst], ft)
                    if i > 0:
                        src = lst[i - 1][1]
                        saved.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, saved / f"{jcd}_{rno:02d}_{ft:%H%M%S}.html")
                        times, _ = read_table(src)
                        t = times.get(rno)
                        if t is not None:
                            c = dt.datetime.combine(day, t, tzinfo=JST)
                            close_now = c if c >= programmed else programmed
                code, dur = None, 16
                if new and close_now != programmed:
                    if ft >= close_now:
                        code = 1
                    elif ft < close_now - dt.timedelta(minutes=8):
                        code = 4
                if code is None:
                    fc = final.get((jcd, rno), programmed)
                    start = fc - dt.timedelta(minutes=9)
                    if rid in real_dec:  # 本番で記録できた時刻には展示があった
                        start = min(start, real_dec[rid] - dt.timedelta(seconds=20))
                    exhibited = rid in held and start <= ft < fc
                    code, dur = (0, 18) if exhibited else (3, 16)
            _c["t"] = t0 + dt.timedelta(seconds=dur)
            _calls.append((rid, t0, code))
            return autorun.ChildResult(code, f"偽の子 {rid} 終了 {code}")

        code = autorun.run_day(
            cfg, root / "config.yaml", runner=runner, now=now, sleep=sleep, snapshots=False
        )
        jl = [
            json.loads(x)
            for x in autorun.jsonl_path(data, day).read_text(encoding="utf-8").splitlines()
        ]
        log = autorun.log_path(data, day).read_text(encoding="utf-8").splitlines()
        outcomes = {x["race_id"]: x for x in jl if x.get("kind") == "race_outcome"}
        by_race: dict[str, list[tuple[dt.datetime, int]]] = defaultdict(list)
        for rid, t0, c in calls:
            by_race[rid].append((t0, c))
        for rid, o in outcomes.items():
            jcd, rno = rid[8:10], int(rid[10:12])
            att = by_race.get(rid, [])
            rec = [t for t, c in att if c == 0]
            fc = final.get((jcd, rno))
            out[f"{rid}"] = {
                "outcome": o["outcome"],
                "attempts": len(att),
                "first": att[0][0].strftime("%H:%M:%S") if att else None,
                "decided": rec[0].strftime("%H:%M:%S") if rec else None,
                "min_before_final": round((fc - rec[0]).total_seconds() / 60, 1)
                if rec and fc
                else None,
                "programmed": prog[(jcd, rno)].strftime("%H:%M"),
                "final": fc.strftime("%H:%M") if fc else None,
                "held": rid in held,
            }
        cnt = Counter(o["outcome"] for o in outcomes.values())
        print(
            f"{ymd}: 終了 {code}、レース {len(outcomes)}、結末 {dict(cnt)}、"
            f"--race の子 {len(calls)} 本、"
            f"[異常] {sum(1 for x in log if x.startswith('[異常]'))} 行"
        )
        print(f"   最後の行: {log[-1][:200]}")
        for x in log:
            if "締切変更:" in x or "順延" in x or "締切済み" in x or "追わない" in x:
                print(f"   {x[:180]}")
    if args.out:
        args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
