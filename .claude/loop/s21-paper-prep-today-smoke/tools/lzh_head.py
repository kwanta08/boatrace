"""One-off: HEAD a few LZH files to read Last-Modified.

Sequential, >=2.5 s apart, under the lzh lock.
"""

import sys
import time

import requests

from boatev import config, fetch

cfg = config.load_config("config.yaml")
names = sys.argv[1:]
with fetch.fetch_lock(cfg.data_dir, "lzh"):
    time.sleep(2.5)
    for name in names:
        kind = name[0].upper()
        url = f"{cfg.lzh_base}/{kind}/20{name[1:5]}/{name}"
        r = requests.head(url, headers={"User-Agent": cfg.user_agent}, timeout=30)
        print(name, r.status_code, r.headers.get("Last-Modified"), r.headers.get("Content-Length"))
        time.sleep(2.5)
