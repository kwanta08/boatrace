"""autorun の jsonl から --race 子の所要秒と、締切までの分布を数える（読むだけ）。"""

import json
import statistics
import sys
from pathlib import Path

p = Path(sys.argv[1])
rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
races = [r for r in rows if r.get("kind") == "race"]
el = [r["elapsed_sec"] for r in races]
print(
    "race children",
    len(races),
    "elapsed median",
    statistics.median(el),
    "max",
    max(el),
    "min",
    min(el),
)
codes = {}
for r in races:
    codes[r["exit_code"]] = codes.get(r["exit_code"], 0) + 1
print("exit codes", codes)
others = {}
for r in rows:
    k = r.get("kind")
    if k not in ("race", "race_outcome"):
        others.setdefault(k, []).append(r.get("elapsed_sec"))
for k, v in others.items():
    print(k, v)
