"""日ごとの確定オッズ・成績の網羅（凍結の条件を決める材料。読むだけ）。

引数: スナップショットのルート。
"""

import sys
from pathlib import Path

import pyarrow.parquet as pq

S = Path(sys.argv[1])
for d in ["20261224", "20261225", "20261226", "20261227"]:
    bets = pq.read_table(S / f"data/today/bets_log/{d}.parquet").to_pylist()
    rids = {r["race_id"] for r in bets}

    def rd(t, d=d):
        p = S / f"data/processed/{t}/{d}.parquet"
        return pq.read_table(p).to_pylist() if p.exists() else []

    fin = {
        r["race_id"] for r in rd("odds_win") if r["snapshot"] == "final" and r["odds"] is not None
    }
    canc = {r["race_id"] for r in rd("races") if r.get("canceled") is True}
    win = {r["race_id"] for r in rd("results") if r["finish"] == 1}
    nc = rids - canc
    print(
        d,
        "races",
        len(rids),
        "canceled",
        len(rids & canc),
        "noncanc",
        len(nc),
        "with_final",
        len(nc & fin),
        "with_winner",
        len(nc & win),
        "missing_final",
        sorted(nc - fin)[:5],
        "missing_winner",
        sorted(nc - win)[:5],
    )
