"""本番の data/ から再生に要るものを一時フォルダに写す（読むだけ）。

--race の子が bets_log・odds_t5 を置き換える時刻（締切 7 分前〜＋30 秒）を避け、次の開始まで
60 秒以上あるときだけ写す（Windows では読み中のファイルへの os.replace が失敗しうるため）。
"""

import datetime as dt
import shutil
import sys
from pathlib import Path

import pyarrow.parquet as pq

prod = Path(sys.argv[1])
dest = Path(sys.argv[2])
days = sys.argv[3:]
JST = dt.timezone(dt.timedelta(hours=9))
now = dt.datetime.now(JST)
today = f"{now:%Y%m%d}"
if today in days:
    t = pq.read_table(
        prod / "data/processed/races" / f"{today}.parquet", columns=["close_time"]
    ).to_pylist()
    starts = sorted(
        dt.datetime.combine(now.date(), r["close_time"], tzinfo=JST) - dt.timedelta(minutes=7)
        for r in t
        if r["close_time"]
    )
    busy = [
        s for s in starts if s - dt.timedelta(seconds=60) <= now <= s + dt.timedelta(seconds=60)
    ]
    if busy:
        print(f"--race の時刻に近い（{busy[0]:%H:%M:%S}）。写さない")
        sys.exit(3)
if dest.exists():
    print(f"既にある: {dest}")
    sys.exit(2)
d = dest / "data"
for sub in ("bets_log", "odds_t5"):
    for f in (prod / "data/today" / sub).glob("*.parquet"):
        (d / "today" / sub).mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d / "today" / sub / f.name)
for day in days:
    shutil.copytree(prod / "data/today/prepared" / day, d / "today/prepared" / day)
    for kind in ("beforeinfo", "odds"):
        src = prod / "data/today/pages" / kind / day
        if src.is_dir():
            shutil.copytree(src, d / "today/pages" / kind / day)
    for tdir in (prod / "data/processed").iterdir():
        f = tdir / f"{day}.parquet"
        if f.is_file():
            (d / "processed" / tdir.name).mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, d / "processed" / tdir.name / f.name)
shutil.copy2(prod / "config.yaml", dest / "config.yaml")
print(f"写した: {dest}（{now:%H:%M:%S}）")
