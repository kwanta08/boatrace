"""本番の data/today/ の既存ファイル（shadow を除く）と保護ファイルの sha256 を一覧にする。

読むだけ。

反映の前後で同じ一覧になることを確かめる（s26 C10）。autorun の「まとめ」の後に動かす
（稼働中に bets_log・odds_t5 を読むと、Windows では書き込み側の os.replace が失敗しうるため）。

    python -I tools/hash_today.py <repo> <出力ファイル>
"""

import hashlib
import sys
from pathlib import Path

repo = Path(sys.argv[1])
out = Path(sys.argv[2])
lines = []
for rel in (
    "models/blend.json",
    "models/fundamental.json",
    "models/fundamental.txt",
    "reports/gate1_judgment.json",
    "config.yaml",
):
    lines.append(f"{hashlib.sha256((repo / rel).read_bytes()).hexdigest()}  {rel}")
today = repo / "data" / "today"
for p in sorted(today.rglob("*")):
    if not p.is_file():
        continue
    rel = p.relative_to(repo).as_posix()
    if rel.startswith("data/today/shadow/") or "/.locks/" in rel:
        continue
    lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"{len(lines)} 件を書いた: {out}")
