"""反映の前後の比較用：本番ツリーの保護ファイルと data/today の全ファイルの sha256。

shadow/decay と .locks は除く。

使い方: python -I hash_tree.py <リポジトリのルート> <出力の JSON>
         python -I hash_tree.py --compare <前の JSON> <後の JSON>
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

PROTECTED = (
    "models/blend.json",
    "models/fundamental.json",
    "models/fundamental.txt",
    "reports/gate1_judgment.json",
    "config.yaml",
)


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    out = {name: sha(root / name) for name in PROTECTED if (root / name).is_file()}
    today = root / "data" / "today"
    skip = today / "shadow" / "decay"
    for p in sorted(today.rglob("*")):
        if not p.is_file() or ".locks" in p.parts or skip in p.parents:
            continue
        out[str(p.relative_to(root)).replace("\\", "/")] = sha(p)
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "--compare":
        a = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        b = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        gone = sorted(set(a) - set(b))
        new = sorted(set(b) - set(a))
        print(
            f"前 {len(a)} 件・後 {len(b)} 件：変わった {len(changed)}・"
            f"消えた {len(gone)}・増えた {len(new)}"
        )
        for k in changed + gone + new:
            print("  ", k)
        return 0 if not (changed or gone) else 1
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    snap = snapshot(root)
    out.write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(snap)} 件 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
