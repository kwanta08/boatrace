"""本番の data/today/ の既存ファイル（shadow を含む、ロックを除く）と保護ファイルの sha256 の一覧。

読むだけ。s26 の hash_today.py を元に、shadow も対象にした（s27 は shadow の書き方の規則に触れる）。

反映の前後で同じ一覧になることを確かめる。autorun の「まとめ」の後に動かす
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
    if "/.locks/" in rel or rel.endswith("/.lock"):
        continue
    lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"{len(lines)} 件を書いた: {out}")
