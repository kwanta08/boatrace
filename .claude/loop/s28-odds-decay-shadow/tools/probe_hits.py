"""候補（買い＋候補つき見送り）の 1 着の数と払戻を成績から独立に数える（読むだけ）。"""

import sys
from pathlib import Path

import pyarrow.parquet as pq

S = Path(sys.argv[1])
hits = n = pay = 0
for d in ["20261224", "20261225", "20261226"]:
    res = {
        (r["race_id"], r["boat"]): r
        for r in pq.read_table(S / f"data/processed/results/{d}.parquet").to_pylist()
    }
    canc = {
        r["race_id"]
        for r in pq.read_table(S / f"data/processed/races/{d}.parquet").to_pylist()
        if r.get("canceled")
    }
    pays = {}
    for r in pq.read_table(S / f"data/processed/payouts/{d}.parquet").to_pylist():
        if r["bet_type"] in ("win", "単勝", "tansho"):
            pays.setdefault(r["race_id"], {})[r["combo"]] = r["payout_yen"]
    bt = {
        r["bet_type"] for r in pq.read_table(S / f"data/processed/payouts/{d}.parquet").to_pylist()
    }
    for r in pq.read_table(S / f"data/today/bets_log/{d}.parquet").to_pylist():
        b = r["boat"] if r["decision"] == "bet" else r["candidate_boat"]
        if b is None or r["race_id"] in canc:
            continue
        n += 1
        x = res.get((r["race_id"], b))
        if x and x["finish"] == 1:
            hits += 1
            pay += pays.get(r["race_id"], {}).get(str(b), 0)
print("bet types", sorted(bt))
print("candidates", n, "hits", hits, "sum payout per100", pay, "roi", round(pay / (100 * n), 3))
