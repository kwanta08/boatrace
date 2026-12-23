"""Lower-bound ticket estimate on saved FINAL win-odds pages for given days.

Use only days outside the test period.
"""

import datetime as dt
import statistics
import sys
from pathlib import Path

from boatev import parse_pages

root = Path(sys.argv[1])
vals, zeros, n = [], 0, 0
for day in sys.argv[2:]:
    d = dt.date(int(day[:4]), int(day[4:6]), int(day[6:]))
    for f in sorted((root / "raw/pages/odds" / day).glob("*.html")):
        jcd, rno = f.stem.split("_")
        try:
            p = parse_pages.parse_odds_page(
                f.read_text(encoding="utf-8"), d, jcd, int(rno), accept_zero_votes=True
            )
        except parse_pages.ParseError:
            continue
        if not p.final or not p.odds:
            continue
        n += 1
        zeros += bool(p.zero_votes)
        vals.append(max(p.odds.values()) / 0.75)
vals.sort()


def q(x: float) -> float:
    return vals[int(x * (len(vals) - 1))]


print(f"final pages {n}  races with any 0.0: {zeros}")
print(
    f"ticket lower bound (odds_max/0.75): min {vals[0]:.0f} p10 {q(0.1):.0f}"
    f" median {statistics.median(vals):.0f} p90 {q(0.9):.0f} max {vals[-1]:.0f}"
)
