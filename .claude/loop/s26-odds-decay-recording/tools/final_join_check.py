"""本番の写しの 12/24 で、確定オッズの全艇結合を一時フォルダに作って数える。

shadow.final_rows → write_final を通す。
"""

import datetime as dt
import shutil
import statistics
import sys
from collections import Counter
from pathlib import Path

code, snap, replay, work = (Path(a) for a in sys.argv[1:5])
sys.path.insert(0, str(code))
from boatev import betslog, shadow, today  # noqa: E402

day = dt.date(2026, 12, 24)
ymd = "20261224"
data = work / "data"
for sub in ("bets_log", "odds_t5"):
    (data / "today" / sub).mkdir(parents=True)
    shutil.copy2(
        (replay if len(sys.argv) > 5 else snap) / "data/today" / sub / f"{ymd}.parquet",
        data / "today" / sub / f"{ymd}.parquet",
    )
(data / "today/shadow/probs").mkdir(parents=True)
shutil.copy2(
    replay / "data/today/shadow/probs" / f"{ymd}.parquet",
    data / "today/shadow/probs" / f"{ymd}.parquet",
)
(data / "processed/odds_win").mkdir(parents=True)
shutil.copy2(
    Path("C:/Users/81901/boatrace/data/processed/odds_win") / f"{ymd}.parquet",
    data / "processed/odds_win" / f"{ymd}.parquet",
)
final = today._read_final_odds(data, day)
rows = shadow.final_rows(
    log_rows=betslog.read_day(data, "bets_log", day),
    t5_rows=betslog.read_day(data, "odds_t5", day),
    probs=shadow.read_day(data, shadow.TABLE_PROBS, day),
    final_odds=final,
    joined_at=dt.datetime(2026, 12, 25, 12, 0, tzinfo=today.JST),
)
shadow.write_final(data, day, rows)
back = shadow.read_day(data, shadow.TABLE_FINAL, day)
print(
    "final odds entries", len(final), "rows", len(back), "races", len({r["race_id"] for r in back})
)
print(
    "final_state",
    dict(Counter(r["final_state"] for r in back)),
    "p_source",
    dict(Counter(r["p_source"] for r in back)),
)
for role in ("bet", "candidate"):
    sel = [r for r in back if r["role"] == role]
    ch = [r["final_odds"] / r["odds_t5"] - 1 for r in sel if r["final_odds"] and r["odds_t5"]]
    keep = [
        r
        for r in sel
        if r["final_odds"] and r["p_final"] is not None and r["p_final"] * r["final_odds"] >= 1.0
    ]
    print(
        f"{role}: {len(sel)} 艇、確定あり {sum(1 for r in sel if r['final_odds'])}、"
        f"変化率の中央値 {statistics.median(ch) * 100:+.1f}%（{len(ch)} 件）、"
        f"確定で EV>=1.0 {len(keep)}"
    )
allch = [r["final_odds"] / r["odds_t5"] - 1 for r in back if r["final_odds"] and r["odds_t5"]]
print(f"全艇: 変化率の中央値 {statistics.median(allch) * 100:+.1f}%（{len(allch)} 艇）")
