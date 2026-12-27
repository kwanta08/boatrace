"""本番の data/ から、過去日の再生に要るものを一時フォルダに写す（読むだけ）。

s26 の snap_prod.py を元に、当日（実行時の日付）以降のファイルは一切開かない形にした
（稼働中の autorun の `--race` が当日の bets_log・odds_t5 を os.replace で置き換えるため。
Windows では読み中のファイルの置き換えが失敗しうる）。

使い方：python -I snap_prod.py <本番の木> <写し先> <YYYYMMDD> [...]
"""

import datetime as dt
import shutil
import sys
from pathlib import Path

prod = Path(sys.argv[1])
dest = Path(sys.argv[2])
days = sys.argv[3:]
JST = dt.timezone(dt.timedelta(hours=9))
today = f"{dt.datetime.now(JST):%Y%m%d}"
if any(d >= today for d in days):
    print(f"当日以降の日（{today}〜）は写さない: {days}")
    sys.exit(3)
if dest.exists():
    print(f"既にある: {dest}")
    sys.exit(2)
d = dest / "data"
for sub in ("bets_log", "odds_t5"):
    for f in (prod / "data/today" / sub).glob("*.parquet"):
        if f.stem >= today:
            continue
        (d / "today" / sub).mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d / "today" / sub / f.name)
for day in days:
    shutil.copytree(prod / "data/today/prepared" / day, d / "today/prepared" / day)
    for kind in ("beforeinfo", "odds"):
        src = prod / "data/today/pages" / kind / day
        if src.is_dir():
            shutil.copytree(src, d / "today/pages" / kind / day)
    snap = prod / "data/today/shadow/pages" / day
    if snap.is_dir():
        shutil.copytree(snap, d / "today/shadow/pages" / day)
    for tdir in (prod / "data/processed").iterdir():
        f = tdir / f"{day}.parquet"
        if f.is_file():
            (d / "processed" / tdir.name).mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, d / "processed" / tdir.name / f.name)
shutil.copy2(prod / "config.yaml", dest / "config.yaml")
print(f"写した: {dest}（{dt.datetime.now(JST):%H:%M:%S}）")
