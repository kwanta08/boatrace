"""12/24 などの締切時刻で、T-10/T-2 のスナップショットがどれだけ取れるかを粗く見積もる（読むだけ）。

本判定：締切 7 分前に開始、所要 MAIN 秒（逐次）。スナップショット：窓 [開始, 終わり] の中で、
次の本判定の開始まで BUDGET 秒以上あるときだけ始める。所要 SNAP 秒。締切の早い窓から。
"""

import datetime as dt
import sys

import pyarrow.parquet as pq

day = sys.argv[1]
t = pq.read_table(
    f"data/processed/races/{day}.parquet", columns=["race_id", "close_time"]
).to_pylist()
base = dt.datetime(2000, 1, 1)
closes = sorted(
    (base.combine(base.date(), r["close_time"]), r["race_id"]) for r in t if r["close_time"]
)
MAIN, SNAP = 18, 10
for BUDGET in (30, 40, 45, 60):
    for t10_end, t2_end in ((120, 60), (150, 60)):
        mains = [(c - dt.timedelta(minutes=7), rid) for c, rid in closes]
        snaps = []
        for c, rid in closes:
            s10 = c - dt.timedelta(minutes=10)
            snaps.append([s10, s10 + dt.timedelta(seconds=t10_end), "T-10", rid])
            s2 = c - dt.timedelta(minutes=2)
            snaps.append([s2, s2 + dt.timedelta(seconds=t2_end), "T-2", rid])
        now = min(m[0] for m in mains) - dt.timedelta(minutes=15)
        pend_m = sorted(mains)
        pend_s = sorted(snaps, key=lambda s: (s[1], s[0]))
        ok = {"T-10": 0, "T-2": 0}
        late = {"T-10": 0, "T-2": 0}
        delays = 0
        while pend_m or pend_s:
            # expire
            for s in list(pend_s):
                if s[1] < now:
                    late[s[2]] += 1
                    pend_s.remove(s)
            if pend_m and pend_m[0][0] <= now:
                m = pend_m.pop(0)
                if now > m[0]:
                    delays += 1
                now += dt.timedelta(seconds=MAIN)
                continue
            nxt = pend_m[0][0] if pend_m else None
            due = [s for s in pend_s if s[0] <= now <= s[1]]
            ran = False
            for s in due:
                if nxt is None or now + dt.timedelta(seconds=BUDGET) <= nxt:
                    pend_s.remove(s)
                    ok[s[2]] += 1
                    now += dt.timedelta(seconds=SNAP)
                    ran = True
                    break
            if ran:
                continue
            cands = [x for x in [nxt] + [s[0] for s in pend_s if s[0] > now] if x is not None]
            if due and nxt is not None:
                cands.append(nxt)
            if not cands:
                # due snaps blocked with no main: shouldn't happen
                now += dt.timedelta(seconds=1)
                continue
            now = (
                max(now + dt.timedelta(seconds=1), min(cands)) if min(cands) <= now else min(cands)
            )
        n = len(closes)
        print(
            f"BUDGET {BUDGET}s T-10窓 {t10_end}s T-2窓 {t2_end}s: races {n} "
            f"T-10 ok {ok['T-10']} late {late['T-10']} / T-2 ok {ok['T-2']} late {late['T-2']} / "
            f"main delays {delays}"
        )
