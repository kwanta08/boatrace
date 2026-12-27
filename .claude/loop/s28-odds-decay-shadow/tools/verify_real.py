"""s28 本体の実データ確認（読むだけの写しで、decay の全コマンドを通しで回す）。

使い方: python -I verify_real.py <コードのツリー> <写しのルート> <作業フォルダ（空）>
（写しのルートには data/ と config.yaml がある）

写しのルートの data/ を作業フォルダに写し、config.yaml の data_dir を作業フォルダに向けて、
`boatev decay --report`（12/24〜12/26）→ `--estimate`（v1 暫定）→ `--update` →
`--update`（2 回目）→ `--status` を子プロセスで回す。decay/ の外のファイルの sha256 が
前後で同じか、v1 のバイトが 2 回目の --update で変わらないか、
select の行が 2 回目で変わらないか、summary の M0 の不一致を確かめて出す。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def sha_tree(root: Path, skip: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and skip not in p.parents and ".locks" not in p.parts:
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def run(code: Path, cfg: Path, *args: str) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=str(code), PYTHONIOENCODING="utf-8")
    py = Path(r"C:/Users/81901/boatrace/.venv/Scripts/python.exe")
    p = subprocess.run(
        [str(py), "-m", "boatev", "decay", *args, "--config", str(cfg)],
        capture_output=True,
        env=env,
        cwd=str(cfg.parent),
        timeout=600,
    )
    text = (p.stdout + p.stderr).decode("utf-8", "replace")
    return p.returncode, text


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    code, snap, work = (Path(a) for a in sys.argv[1:4])
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        print(f"作業フォルダが空でない: {work}")
        return 1
    shutil.copytree(snap / "data", work / "data")
    cfg_text = (snap / "config.yaml").read_text(encoding="utf-8")
    cfg_text = re.sub(
        r"(?m)^  data_dir: .*$", f"  data_dir: {(work / 'data').as_posix()}", cfg_text
    )
    cfg_text = re.sub(
        r"(?m)^  reports_dir: .*$", f"  reports_dir: {(work / 'reports').as_posix()}", cfg_text
    )
    cfg = work / "config.yaml"
    cfg.write_text(cfg_text, encoding="utf-8")
    data = work / "data"
    decay_dir = data / "today" / "shadow" / "decay"
    before = sha_tree(data, decay_dir)

    steps = [
        (
            "report",
            [
                "--report",
                "--from",
                "2026-12-24",
                "--to",
                "2026-12-26",
                "--json",
                str(work / "report.json"),
            ],
        ),
        ("estimate", ["--estimate", "--from", "2026-12-24", "--to", "2026-12-26"]),
        ("update1", ["--update"]),
    ]
    for name, args in steps:
        rc, text = run(code, cfg, *args)
        (work / f"{name}.txt").write_text(text, encoding="utf-8")
        print(f"== {name}: 終了 {rc}")
        print(text if name != "report" else "\n".join(text.splitlines()[:60]))
    v1 = decay_dir / "params" / "v1.json"
    v1_bytes = v1.read_bytes() if v1.exists() else b""
    sel = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((decay_dir / "select").glob("*.parquet"))
    }
    rc, text = run(code, cfg, "--update")
    (work / "update2.txt").write_text(text, encoding="utf-8")
    print(f"== update2: 終了 {rc}")
    sel2 = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((decay_dir / "select").glob("*.parquet"))
    }
    rc, text = run(code, cfg, "--status")
    (work / "status.txt").write_text(text, encoding="utf-8")
    print(f"== status: 終了 {rc}")
    print(text)

    after = sha_tree(data, decay_dir)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    print(f"decay/ の外で変わったファイル: {changed or 'なし'}（{len(before)} 件）")
    print(
        "v1 のバイトが 2 回目の --update の前後で同じ: "
        f"{v1.read_bytes() == v1_bytes if v1.exists() else 'v1 なし'}"
    )
    print(f"select の各日のファイルが 2 回目の --update で同じ: {sel == sel2}（{list(sel)}）")
    sj = decay_dir / "summary.json"
    if sj.exists():
        s = json.loads(sj.read_text(encoding="utf-8"))
        print("consistency:", json.dumps(s.get("consistency"), ensure_ascii=False))
        print("versions:", json.dumps(s.get("versions"), ensure_ascii=False))
    v1j = json.loads(v1_bytes) if v1_bytes else {}
    if v1j:
        print("v1 m1:", v1j.get("m1"), "n:", v1j.get("n"), "excluded:", v1j.get("excluded"))
        for c in v1j.get("m2", {}).get("cells", []):
            print("  cell", c)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
