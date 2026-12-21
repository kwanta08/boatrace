"""s12 V1：修正前の parse 出力（バックアップ）と修正後の出力を 4 テーブル × 日で比べる。

使い方（リポジトリの直下で）:
    .venv/Scripts/python.exe -I .claude/loop/s12-parse-k-fix/diff_processed.py \
        data/backup/s12-before/processed data/processed

読むだけで書き込まない。結果は標準出力（UTF-8）に出す。
"""

from __future__ import annotations

import collections
import sys
from pathlib import Path

import pyarrow.parquet as pq

TABLES = ("races", "entries", "results", "payouts")
VERSION_KEY = b"boatev.parse_version"
TOKUBARAI_BETS = ("win", "place", "exacta", "quinella")
ALL_BETS = ("win", "place", "exacta", "quinella", "wide", "trifecta", "trio")


def _days(root: Path, table: str) -> dict[str, Path]:
    d = root / table
    return {p.stem: p for p in sorted(d.glob("*.parquet")) if not p.name.startswith(".")}


def _version(path: Path) -> bytes | None:
    md = pq.read_schema(path).metadata or {}
    return md.get(VERSION_KEY)


def _compare(before: Path, after: Path) -> list[str]:
    out: list[str] = []
    versions: dict[str, collections.Counter[bytes | None]] = {}
    for table in TABLES:
        b_days, a_days = _days(before, table), _days(after, table)
        common = sorted(set(b_days) & set(a_days))
        same = 0
        diff_days: list[str] = []
        for day in common:
            tb = pq.read_table(b_days[day]).replace_schema_metadata(None)
            ta = pq.read_table(a_days[day]).replace_schema_metadata(None)
            if tb.equals(ta):
                same += 1
            else:
                diff_days.append(day)
        versions[f"{table}/before"] = collections.Counter(_version(p) for p in b_days.values())
        versions[f"{table}/after"] = collections.Counter(_version(p) for p in a_days.values())
        missing = sorted(set(b_days) - set(a_days))
        new = sorted(set(a_days) - set(b_days))
        out.append(
            f"| {table} | {len(b_days)} | {len(a_days)} | {len(common)} | {same} | "
            f"{len(diff_days)} | {len(missing)} | {len(new)} |"
        )
        if diff_days:
            out.append(f"  食い違う日（{table}）: {', '.join(diff_days[:20])}")
        if missing:
            out.append(f"  修正後に無い日（{table}）: {', '.join(missing[:20])}")
    head = [
        "| table | 修正前の日 | 修正後の日 | 共通 | 一致 | 食い違い | 修正後に無い | 新しい日 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    tail = ["", "parse_version（メタデータ）:"]
    for k, c in versions.items():
        tail.append(f"  {k}: {dict(c)}")
    return head + out + tail


def _new_day_counts(before: Path, after: Path) -> list[str]:
    """新しく書き出された日の、新しい表記に由来する行を数える。"""
    new_days = sorted(set(_days(after, "races")) - set(_days(before, "races")))
    a = {t: _days(after, t) for t in TABLES}
    c: collections.Counter[str] = collections.Counter()
    for day in new_days:
        races = pq.read_table(a["races"][day]).to_pylist()
        results = pq.read_table(a["results"][day]).to_pylist()
        pays = pq.read_table(a["payouts"][day]).to_pylist()
        with_results = {r["race_id"] for r in results}
        for r in races:
            if r["canceled"] is True:
                has = r["race_id"] in with_results
                c["races canceled=True（results あり＝レース不成立）"] += has
                c["races canceled=True（results なし＝中止）"] += not has
            if r["canceled"] is None:
                c["races canceled=None（K の無いレース）"] += 1
        for r in results:
            if r["status_code"] == "00":
                c["results 着 00"] += 1
                c["results 着 00 で finish・status とも null"] += (
                    r["finish"] is None and r["status"] is None
                )
            if r["status"] == "L" and r["course"] is None:
                c["results L で course null"] += 1
            if r["status"] == "K" and r["exhibition_time"] is not None:
                c["results K で展示タイムあり"] += 1
        by_race: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
        for p in pays:
            by_race[p["race_id"]][p["bet_type"]] += 1
            if p["payout_yen"] == 70 and p["bet_type"] in TOKUBARAI_BETS:
                c[f"payouts {p['bet_type']} 70 円（特払い）"] += 1
                c[f"payouts {p['bet_type']} 70 円で popularity null"] += p["popularity"] is None
        for rid in with_results:
            counts = by_race.get(rid, collections.Counter())
            if counts["win"] >= 2:
                c["レース 単勝 2 行以上（1 着同着）"] += 1
            for bet in ALL_BETS:
                if counts[bet] == 0:
                    c[f"レース（results あり）で {bet} の行が無い"] += 1
    out = [f"新しい日 {len(new_days)} 日", "", "| 項目 | 件数 |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in sorted(c.items())]
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    before, after = Path(argv[1]), Path(argv[2])
    lines = ["## 修正前の日との比較（メタデータを除いた表の一致）", ""]
    lines += _compare(before, after)
    lines += ["", "## 新しい日の新しい表記の行", ""]
    lines += _new_day_counts(before, after)
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
