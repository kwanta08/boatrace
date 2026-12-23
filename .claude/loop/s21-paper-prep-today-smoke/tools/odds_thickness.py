"""Summarize saved pre-close win-odds pages.

Minutes before close, 0.0 boats, and a lower bound on tickets.

Lower bound: the win payout rate is 75%, so a boat with k tickets out of N shows odds ~= 0.75*N/k.
With k >= 1 for the longest-priced boat, N >= odds_max / 0.75 (in 100-yen tickets).
"""

import datetime as dt
import re
import sys
from pathlib import Path

import pyarrow.parquet as pq

from boatev import parse_pages

root = Path(sys.argv[1])  # data dir
day = sys.argv[2]  # YYYYMMDD
# today dir (default <data>/today; after the s21 move: data/smoke/s21-20261223/today)
today_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else root / "today"
d = dt.date(int(day[:4]), int(day[4:6]), int(day[6:]))
races = {
    r["race_id"]: r for r in pq.read_table(root / "processed/races" / f"{day}.parquet").to_pylist()
}
rows = []
for f in sorted((today_dir / "pages/odds" / day).glob("*.html")):
    jcd, rno, hms = f.stem.split("_")
    text = f.read_text(encoding="utf-8")
    m = re.search(r"オッズ更新時間\s+(\d{1,2}:\d{2})", text)
    try:
        p = parse_pages.parse_odds_page(
            text, d, jcd, int(rno), accept_zero_votes=True, accept_all_zero_votes=True
        )
    except parse_pages.ParseError as e:
        print(f"{f.name}: ParseError {e}")
        continue
    close = races[f"{day}{jcd}{int(rno):02d}"]["close_time"]
    fetched = dt.datetime.combine(d, dt.time(int(hms[:2]), int(hms[2:4]), int(hms[4:])))
    mins = (dt.datetime.combine(d, close) - fetched).total_seconds() / 60
    omax = max(p.odds.values()) if p.odds else float("nan")
    n_min = omax / 0.75
    ratios = [omax / v for v in p.odds.values()]
    dev = max(abs(r - round(r)) / r for r in ratios) if ratios else float("nan")
    odds_txt = " ".join(
        f"{b}:{p.odds[b]:.1f}"
        if b in p.odds
        else (f"{b}:0.0" if b in p.zero_votes else f"{b}:欠場")
        for b in range(1, 7)
    )
    print(
        f"{jcd} {int(rno):2d}R 取得 {fetched:%H:%M:%S} 締切 {close:%H:%M} (T-{mins:4.1f})"
        f" 更新 {m.group(1) if m else '-'} final={p.final} 0.0={len(p.zero_votes)}"
        f" 欠場={len(p.absent)} 票数下限≈{n_min:6.0f} 整数比のずれ={dev:.3f} | {odds_txt}"
    )
