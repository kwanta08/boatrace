"""brief の実測値の定義を確かめる使い捨ての集計（読むだけ）。引数: スナップショットのルート。"""

import math
import statistics as st
import sys
from pathlib import Path

import pyarrow.parquet as pq

S = Path(sys.argv[1])
days = ["20261224", "20261225", "20261226"]


def final_odds(day):
    t = pq.read_table(S / f"data/processed/odds_win/{day}.parquet").to_pylist()
    return {(r["race_id"], r["boat"]): r["odds"] for r in t if r["snapshot"] == "final"}


buys, cands = [], []
for d in days:
    fo = final_odds(d)
    for r in pq.read_table(S / f"data/today/bets_log/{d}.parquet").to_pylist():
        boat = r["boat"] if r["decision"] == "bet" else r["candidate_boat"]
        if boat is None:
            continue
        o5 = r["odds_at_bet"]
        f = fo.get((r["race_id"], boat))
        rec = dict(
            day=d,
            rid=r["race_id"],
            boat=boat,
            o5=o5,
            f=f,
            ev=r["ev"],
            p=r["p_final"],
            dec=r["decision"],
            skip=r["skip_reason"],
        )
        cands.append(rec)
        if r["decision"] == "bet":
            buys.append(rec)


def summarize(name, rows):
    ok = [x for x in rows if x["f"] and x["f"] > 0 and x["o5"]]
    r = [x["f"] / x["o5"] - 1 for x in ok]
    evf = [x["p"] * x["f"] for x in ok]
    keep = sum(1 for v in evf if v >= 1.0)
    print(
        name,
        "n",
        len(rows),
        "usable",
        len(ok),
        "median r %.1f%%" % (100 * st.median(r)),
        f"EV med {st.median([x['ev'] for x in ok]):.2f} -> {st.median(evf):.2f}",
        "keep",
        keep,
        "/",
        len(ok),
    )
    from collections import Counter

    print("  skip reasons", Counter(x["skip"] for x in rows))
    print("  excluded f", Counter(repr(x["f"]) for x in rows if not (x["f"] and x["f"] > 0)))
    bands = [(1, 2), (2, 5), (5, 10), (10, 20), (20, 50)]
    for lo, hi in bands:
        rr = [x["f"] / x["o5"] - 1 for x in ok if lo <= x["o5"] < hi]
        if rr:
            print(f"  odds {lo}-{hi} n {len(rr)} med {100 * st.median(rr):.1f}%")


summarize("buys", buys)
summarize("cands", cands)

# EV の中央値の精密な値と T-2 の変化率（12/26 の候補）
ok = [x for x in buys if x["f"] and x["f"] > 0]
print(
    "buy EV median exact",
    st.median([x["ev"] for x in ok]),
    st.median([x["p"] * x["o5"] for x in ok]),
)
snaps = pq.read_table(S / "data/today/shadow/snapshots/20261226.parquet").to_pylist()
t2 = {
    (r["race_id"], r["boat"]): r["odds"]
    for r in snaps
    if r["label"] == "T-2" and r["status"] == "ok" and r["odds"]
}
t10 = {
    (r["race_id"], r["boat"]): r["odds"]
    for r in snaps
    if r["label"] == "T-10" and r["status"] == "ok" and r["odds"]
}
c26 = [x for x in cands if x["day"] == "20261226" and x["f"]]
r2 = [x["f"] / t2[(x["rid"], x["boat"])] - 1 for x in c26 if (x["rid"], x["boat"]) in t2]
r10 = [x["f"] / t10[(x["rid"], x["boat"])] - 1 for x in c26 if (x["rid"], x["boat"]) in t10]
print(
    "cands 12/26 n",
    len(c26),
    "T-2 n",
    len(r2),
    "med %.1f%%" % (100 * st.median(r2)),
    "T-10 n",
    len(r10),
    "med %.1f%%" % (100 * st.median(r10)),
)
miss = [x for x in cands if not x["f"]]
print("missing final", miss)
# EV 帯の分布（候補）
evs = sorted(x["ev"] for x in cands if x["f"])
print(
    "EV quantiles",
    [round(evs[int(len(evs) * q)], 2) for q in (0.1, 0.25, 0.33, 0.5, 0.67, 0.75, 0.9)],
)
for lo, hi in [(1.1, 1.5), (1.5, 2.0), (2.0, 99)]:
    for olo, ohi in [(1, 5), (5, 10), (10, 20), (20, 50.01)]:
        g = [
            math.log(x["f"] / x["o5"])
            for x in cands
            if x["f"] and lo <= x["ev"] < hi and olo <= x["o5"] < ohi
        ]
        print(
            f"  EV[{lo},{hi}) odds[{olo},{ohi}) n={len(g)} "
            f"med_l={st.median(g) if g else float('nan'):.3f}"
        )
