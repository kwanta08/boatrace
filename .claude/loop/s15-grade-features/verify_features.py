"""s15：features 全期間の実行後の検証（読み取り専用の集計。リポジトリのコードは変えない）。

使い方（リポジトリ直下で）:
    W=.claude/loop/s15-grade-features
    PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe $W/verify_features.py . > $W/verify_features.txt

読むもの:
- 全期間（テスト期間を含む）：features・entries の parquet のフッター（`pq.read_metadata` の
  行数・キー値メタデータ、`pq.read_schema` のスキーマ）だけ。列の値は読まない
- train・valid だけ：features の値（null 率・grade の分布）、races の race_id・grade・event_name
  （grade の突き合わせと「一般」の内訳）
テスト期間（2025-07-01〜2026-06-30）と 2026-07 以降の列の値は読まない。
"""

from __future__ import annotations

import collections
import datetime as dt
import re
import sys
import unicodedata
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

repo = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(repo))

from boatev import features, parse, split  # noqa: E402
from boatev.parse_b import _IPPAN_RE  # noqa: E402

data_dir = repo / "data"
proc = data_dir / "processed"
DAY = re.compile(r"^(\d{8})\.parquet$")
PERIODS = {p.name: p for p in split.DEFAULT_PERIODS}
ORDER = ("train", "valid", "test", "post")
VALUE_PERIODS = ("train", "valid")  # 列の値を読む期間


def period(d: dt.date) -> str:
    return split.period_of(d) or ("post" if d > PERIODS["test"].end else "pre")


def days_of(table: str) -> dict[dt.date, Path]:
    out = {}
    for f in (proc / table).iterdir():
        m = DAY.match(f.name)
        if m and f.is_file():
            out[dt.datetime.strptime(m.group(1), "%Y%m%d").date()] = f
    return dict(sorted(out.items()))


def pct(n: int, total: int) -> str:
    return f"{n / total:7.2%}" if total else "    n/a"


# ------------------------------------------------------------ 1. メタデータ（全期間）
print("== 1. ファイルとメタデータ（全期間。フッターだけを読む）")
feat = days_of("features")
ents = days_of("entries")
tmp_left = [f.name for f in (proc / "features").iterdir() if f.name.startswith(".")]
print(f"features ファイル {len(feat)} / entries ファイル {len(ents)}")
print(f"一時ファイルの残り {len(tmp_left)}")
missing = sorted(set(ents) - set(feat))
extra = sorted(set(feat) - set(ents))
print(f"entries があって features が無い日 {len(missing)} / features だけある日 {len(extra)}")
for d in missing[:20]:
    print(f"  無い: {d}")

schema_ok = features.SCHEMAS["features"]
per = {p: collections.Counter() for p in ORDER}
bad_version: list[tuple[dt.date, str | None]] = []
bad_rows: list[tuple[dt.date, int, int]] = []
bad_schema: list[dt.date] = []
version_count: collections.Counter = collections.Counter()
for d, f in feat.items():
    md = pq.read_metadata(f)
    kv = md.metadata or {}
    v = kv.get(b"boatev.features_version")
    v = None if v is None else v.decode()
    version_count[v] += 1
    if v != features.FEATURES_VERSION:
        bad_version.append((d, v))
    if not pq.read_schema(f).remove_metadata().equals(schema_ok):
        bad_schema.append(d)
    n = md.num_rows
    e = pq.read_metadata(ents[d]).num_rows if d in ents else -1
    if n != e:
        bad_rows.append((d, n, e))
    p = period(d)
    per[p]["days"] += 1
    per[p]["rows"] += n
print(
    f"features_version の内訳 {dict(version_count)}（今のコードの版 {features.FEATURES_VERSION!r}）"
)
print(f"版が違う日 {len(bad_version)} / スキーマが違う日 {len(bad_schema)}")
print(f"行数が entries と違う日 {len(bad_rows)}")
for d, n, e in bad_rows[:20]:
    print(f"  行数違い: {d} features {n} entries {e}")
print()
print("期間ごとの日数と行数（features の行 = entries の行 = 1 艇 1 行）")
print("| 期間 | 範囲 | 日数 | 行数 |")
print("|---|---|---|---|")
for p in ORDER:
    rng = (
        f"{PERIODS[p].start}〜{PERIODS[p].end}"
        if p in PERIODS
        else f"{PERIODS['test'].end + dt.timedelta(days=1)}〜"
    )
    print(f"| {p} | {rng} | {per[p]['days']:,} | {per[p]['rows']:,} |")
all_days = sum(c["days"] for c in per.values())
all_rows = sum(c["rows"] for c in per.values())
print(f"| 計 | | {all_days:,} | {all_rows:,} |")
print()

# ------------------------------------------------------------ 2. 値（train・valid だけ）
tables: dict[str, pa.Table] = {}
races: dict[str, pa.Table] = {}
for p in VALUE_PERIODS:
    pr = PERIODS[p]
    tables[p] = parse.read_processed(data_dir, "features", start=pr.start, end=pr.end)
    races[p] = parse.read_processed(
        data_dir, "races", start=pr.start, end=pr.end, columns=["race_id", "grade", "event_name"]
    )
    print(f"{p}: features {tables[p].num_rows:,} 行 / races {races[p].num_rows:,} 行（値を読んだ）")
print()

print("== 2. 特徴量ごとの null 率（train / valid）")
print("| 列 | train null | train 率 | valid null | valid 率 |")
print("|---|---|---|---|---|")
for c in (*features.FEATURE_COLUMNS, *features.META_COLUMNS):
    cells = []
    for p in VALUE_PERIODS:
        t = tables[p]
        nn = t.column(c).null_count
        cells += [f"{nn:,}", pct(nn, t.num_rows).strip()]
    print(f"| {c} | " + " | ".join(cells) + " |")
print()

print("== 3. grade の分布（train / valid、features の行と races のレース）")
label = {v: k for k, v in features.GRADE_RANK.items()}
print("| grade（符号） | train 行 | train 率 | train レース | valid 行 | valid 率 | valid レース |")
print("|---|---|---|---|---|---|---|")
dist_rows = {}
dist_races = {}
for p in VALUE_PERIODS:
    t = tables[p]
    dist_rows[p] = collections.Counter(t.column("grade").to_pylist())
    per_race = {}
    for rid, g in zip(t.column("race_id").to_pylist(), t.column("grade").to_pylist(), strict=True):
        per_race.setdefault(rid, set()).add(g)
    multi = sum(1 for s in per_race.values() if len(s) != 1)
    print(f"  {p}: レース内で grade が揃わないレース {multi}")
    dist_races[p] = collections.Counter(next(iter(s)) for s in per_race.values() if len(s) == 1)
for code in (*sorted(label), None):
    name = "null" if code is None else f"{label[code]}（{code}）"
    cells = []
    for p in VALUE_PERIODS:
        n = dist_rows[p][code]
        cells += [f"{n:,}", pct(n, tables[p].num_rows).strip(), f"{dist_races[p][code]:,}"]
    print(f"| {name} | " + " | ".join(cells) + " |")
print()

print(
    "== 4. races.grade との突き合わせ（race_id ごとに features.grade == GRADE_RANK[races.grade]）"
)
for p in VALUE_PERIODS:
    g_of = dict(
        zip(
            races[p].column("race_id").to_pylist(),
            races[p].column("grade").to_pylist(),
            strict=True,
        )
    )
    mism = 0
    no_race = 0
    checked = 0
    for rid, g in zip(
        tables[p].column("race_id").to_pylist(), tables[p].column("grade").to_pylist(), strict=True
    ):
        if rid not in g_of:
            no_race += 1
            continue
        src = g_of[rid]
        want = None if src is None else features.GRADE_RANK[src]
        checked += 1
        if g != want:
            mism += 1
    print(f"  {p}: 照合 {checked:,} 行 / 不一致 {mism} / races に無い {no_race}")
print()

print("== 5. 「一般」（0）の内訳：parse_b._IPPAN_RE のどの語に当たったか（races のレース数）")
print(
    "  注：0 は開催名で一般格と分かるシリーズだけ。スポンサー名などの普通の一般戦は推定できず null"
)


def ippan_key(name: str) -> str:
    m = _IPPAN_RE.search(unicodedata.normalize("NFKC", name).strip())
    if m is None:
        return "（当たり無し）"
    s = m.group(0)
    return re.sub(r"第\d+戦", "第N戦", s)


print("| 語 | train レース | valid レース |")
print("|---|---|---|")
kc = {}
for p in VALUE_PERIODS:
    kc[p] = collections.Counter()
    for g, ev in zip(
        races[p].column("grade").to_pylist(), races[p].column("event_name").to_pylist(), strict=True
    ):
        if g == "一般":
            kc[p][ippan_key(ev or "")] += 1
for k in sorted(
    set(kc["train"]) | set(kc["valid"]), key=lambda k: -(kc["train"][k] + kc["valid"][k])
):
    print(f"| {k} | {kc['train'][k]:,} | {kc['valid'][k]:,} |")
print(f"| 計 | {sum(kc['train'].values()):,} | {sum(kc['valid'].values()):,} |")
print()

print("== 6. 直前情報の入り方（train / valid の null 率と出典の内訳）")
BEFORE = (
    "exhibition_time",
    "exhibition_course",
    "tilt",
    "parts_changed",
    "wind_dir",
    "wind_speed",
    "wave",
)
print("| 列 | train null 率 | valid null 率 |")
print("|---|---|---|")
for c in BEFORE:
    cells = [pct(tables[p].column(c).null_count, tables[p].num_rows).strip() for p in VALUE_PERIODS]
    print(f"| {c} | " + " | ".join(cells) + " |")
for c in ("before_source", "weather_src"):
    print(f"\n{c} の内訳")
    print("| 値 | train 行 | train 率 | valid 行 | valid 率 |")
    print("|---|---|---|---|---|")
    cnt = {p: collections.Counter(tables[p].column(c).to_pylist()) for p in VALUE_PERIODS}
    for v in sorted(set(cnt["train"]) | set(cnt["valid"]), key=lambda x: (x is None, str(x))):
        cells = []
        for p in VALUE_PERIODS:
            cells += [f"{cnt[p][v]:,}", pct(cnt[p][v], tables[p].num_rows).strip()]
        print(f"| {'null' if v is None else v} | " + " | ".join(cells) + " |")
print()
print("valid の before_source 別の null 率（page の行と k_proxy の行で分けて）")
print("| 列 | page null 率 | k_proxy null 率 | 出典 null（行なし）の null 率 |")
print("|---|---|---|---|")
t = tables["valid"]
src = t.column("before_source")
masks = {
    "page": pc.equal(src, "page"),
    "k_proxy": pc.equal(src, "k_proxy"),
    "none": pc.is_null(src),
}
for c in BEFORE:
    cells = []
    for name in ("page", "k_proxy", "none"):
        sub = t.filter(pc.fill_null(masks[name], False))
        cells.append(
            pct(sub.column(c).null_count, sub.num_rows).strip() + f"（{sub.num_rows:,} 行）"
        )
    print(f"| {c} | " + " | ".join(cells) + " |")
