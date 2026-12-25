"""本番の締切時刻で autorun.run_day を偽の runner・偽の時計で on/off に回す。

本判定の子が on と off で同じかを比べる。

ネットワーク・本物の子は使わない。races は本番の写し（snap_prod.py）から一時フォルダに置く。

    python -I tools/sandbox_autorun.py --code <木> --snap <写し> --work <一時フォルダ>
        --days 20261224 20261225

場面：
  base   本判定 18 秒・スナップショット 10 秒・本判定は 12/24 の実績に近い割合で展示前（終了 3）
  slow   本判定 26 秒（12/24 の最大）・スナップショットは上限いっぱい（35 秒でタイムアウト）
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import random
import shutil
import socket
import sys
from collections import Counter
from pathlib import Path


def _no_network(*a, **k):
    raise RuntimeError("sandbox_autorun: ネットワークへの接続は禁止")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--snap", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--days", nargs="+", required=True)
    args = ap.parse_args()
    sys.path.insert(0, str(args.code.resolve()))
    socket.socket.connect = _no_network  # type: ignore[method-assign]
    socket.create_connection = _no_network  # type: ignore[assignment]

    import boatev
    from boatev import autorun
    from boatev.config import load_config

    print(f"boatev: {boatev.__file__}")
    if args.work.exists():
        print(f"--work が既にある: {args.work}")
        return 2
    cfg0 = load_config(args.snap / "config.yaml")
    JST = autorun.JST
    bad = 0
    for ymd in args.days:
        day = dt.datetime.strptime(ymd, "%Y%m%d").date()
        for scene in ("base", "slow"):
            results = {}
            for on in (False, True):
                root = args.work / f"{ymd}-{scene}-{'on' if on else 'off'}"
                data = root / "data"
                (data / "processed" / "races").mkdir(parents=True)
                shutil.copy2(
                    args.snap / "data" / "processed" / "races" / f"{ymd}.parquet",
                    data / "processed" / "races" / f"{ymd}.parquet",
                )
                prep = data / "today" / "prepared" / ymd / "prepared.json"
                prep.parent.mkdir(parents=True)
                prep.write_text("{}", encoding="utf-8")
                cfg = dataclasses.replace(cfg0, data_dir=data, role="exec")
                clock = {"t": dt.datetime.combine(day, dt.time(5, 40), tzinfo=JST)}
                calls = []
                attempts: Counter = Counter()

                def now(_c=clock):
                    return _c["t"]

                def sleep(sec, _c=clock):
                    assert sec >= 0
                    _c["t"] += dt.timedelta(seconds=sec)

                def runner(
                    argv,
                    timeout,
                    _scene=scene,
                    _calls=calls,
                    _att=attempts,
                    _c=clock,
                    _ymd=ymd,
                ):
                    start = _c["t"]
                    cmd = " ".join(argv[:-2])
                    if argv[:2] == ["today", "--snapshot"]:
                        if _scene == "slow":
                            dur, code = timeout, None
                        else:
                            dur, code = 10.0, 0
                    elif argv[:2] == ["today", "--race"]:
                        _att[cmd] += 1
                        rnd = random.Random(f"{_ymd}|{cmd}|{_att[cmd]}")
                        dur = 26.0 if _scene == "slow" else 18.0
                        # 12/24 は 174 本中 8 本が展示前。1 回目だけ 5% で展示前
                        code = 3 if (_att[cmd] == 1 and rnd.random() < 0.05) else 0
                    else:
                        dur, code = 2.0, 0
                    _c["t"] = start + dt.timedelta(seconds=dur)
                    _calls.append((cmd, start, _c["t"], code))
                    return autorun.ChildResult(code, f"出力 {cmd}")

                code = autorun.run_day(
                    cfg, root / "config.yaml", runner=runner, now=now, sleep=sleep, snapshots=on
                )
                log = autorun.log_path(data, day).read_text(encoding="utf-8").splitlines()
                jl = [
                    json.loads(x)
                    for x in autorun.jsonl_path(data, day).read_text(encoding="utf-8").splitlines()
                ]
                main = [(c, s) for c, s, e, k in calls if not c.startswith("today --snapshot")]
                snaps = [(c, s, e) for c, s, e, k in calls if c.startswith("today --snapshot")]
                anomalies = [x for x in log if x.startswith("[異常]")]
                results[on] = dict(
                    code=code,
                    main=main,
                    snaps=snaps,
                    anomalies=anomalies,
                    log=log,
                    jl=jl,
                    calls=calls,
                )
            off, on_ = results[False], results[True]
            same_main = off["main"] == on_["main"]
            same_code = off["code"] == on_["code"]
            same_anom = off["anomalies"] == on_["anomalies"]
            last_off = off["log"][-1].split(" ", 1)[1]
            last_on = on_["log"][-1].split(" ", 1)[1]
            # 重なりとガード
            overlaps = sum(
                1 for a, b in zip(on_["calls"], on_["calls"][1:], strict=False) if b[1] < a[2]
            )
            main_starts = sorted(s for c, s in on_["main"] if c.startswith("today --race"))
            guard_bad = 0
            for _c, s, _e in on_["snaps"]:
                nxt = [m for m in main_starts if m >= s]
                if nxt and (nxt[0] - s).total_seconds() < autorun.SNAPSHOT_GUARD.total_seconds():
                    guard_bad += 1
            labels = Counter(c.split()[-1] for c, s, e in on_["snaps"])
            skips = Counter(
                (x.get("label"), x.get("reason"))
                for x in on_["jl"]
                if x.get("kind") == autorun.SNAPSHOT_SKIP
            )
            n_races = len({x["race_id"] for x in on_["jl"] if x.get("kind") == "race_outcome"})
            ok = (
                same_main
                and same_code
                and same_anom
                and last_off == last_on
                and overlaps == 0
                and guard_bad == 0
            )
            bad += 0 if ok else 1
            print(
                f"{ymd} {scene}: races {n_races} 本判定の子 {len(off['main'])} 一致 {same_main} / "
                f"終了 {off['code']}={on_['code']} / "
                f"[異常] 一致 {same_anom} / 最後の行一致 {last_off == last_on} / "
                f"重なり {overlaps} / ガード違反 {guard_bad} / "
                f"子 T-10 {labels.get('T-10', 0)} T-2 {labels.get('T-2', 0)} / skip {dict(skips)}"
            )
            print(f"   on の最後の 2 行: {on_['log'][-2][:160]} | {on_['log'][-1][:120]}")
    print("結果:", "すべて一致" if bad == 0 else f"{bad} 場面で不一致")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
