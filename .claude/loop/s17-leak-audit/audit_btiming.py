"""s17 W3 番組表（B）の時点の点検（T1〜T5）。

boatev を import しない。audit_raw.py の read_b・read_k（日付の番人つき）だけで生 B・生 K を読む。
対象は valid の全日（2024-07-01〜2025-06-30）。T4 だけ valid のサンプル 12 日（と、その前の節の日）。

使い方: python audit_btiming.py <リポジトリのルート>
"""

# ruff: noqa: E501
# 日本語の出力文字列が多く、ruff は全角を 2 桁で数えるため行長（E501）はこのファイルでは見ない。

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_raw as ar  # noqa: E402

VALID_START = date(2024, 7, 1)
VALID_END = date(2025, 6, 30)
EDGES = (VALID_START, VALID_END)
SAMPLE_VALID = [
    date(2024, 7, 1),
    date(2024, 8, 24),
    date(2024, 9, 5),
    date(2024, 10, 14),
    date(2024, 11, 20),
    date(2024, 12, 29),
    date(2025, 1, 8),
    date(2025, 2, 16),
    date(2025, 3, 27),
    date(2025, 4, 30),
    date(2025, 5, 18),
    date(2025, 6, 12),
]
POINTS = {1: 10, 2: 8, 3: 6, 4: 4, 5: 2, 6: 1}
ONE_DAY = timedelta(days=1)
EPS = 1e-9
KNOWN_FINISH = {"01", "02", "03", "04", "05", "06", "F", "L0", "L1", "S0", "S1", "S2", "00"}


def p(*args) -> None:
    print(*args)


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.2f}%" if b else "n/a"


def sign(x: float) -> int:
    return 1 if x > 0 else -1


# ------------------------------------------------------------------ 読み込み


class Data:
    def __init__(self) -> None:
        # B
        self.racer_day: dict[tuple, dict] = {}  # (date, racer) -> 値の dict
        self.motor_day: dict[tuple, float] = {}  # (date, jcd, motor_no) -> motor_2r
        self.boat_day: dict[tuple, float] = {}  # (date, jcd, boat_no) -> boat_2r
        self.b_rows: dict[date, list] = {}  # T4 用（サンプル日だけ）
        self.b_dayno: dict[tuple, int | None] = {}  # (date, jcd) -> 第N日
        self.b_missing: list[date] = []
        self.b_mb: dict[tuple, tuple] = {}  # (race_id, boat) -> (motor_no, boat_no)
        self.k_mb: dict[tuple, tuple] = {}
        self.sess: dict[tuple, list] = {}  # (date, racer, jcd) -> [session_raw, 行数, 食い違い行数]
        self.b_stats = Counter()
        # K
        self.racer_res: dict[tuple, list] = {}  # (date, racer, jcd) -> [n, pts, top2, n_k]
        self.motor_res: dict[tuple, list] = {}  # (date, jcd, motor_no) -> [n, top2]
        self.boat_res: dict[tuple, list] = {}
        self.venue_days: dict[str, set] = defaultdict(set)  # jcd -> K のある日
        self.k_missing: list[date] = []
        self.k_stats = Counter()
        self.unknown_finish: Counter = Counter()
        self.k_loaded: set[date] = set()


def load_b(data: Data, d: date, keep_rows: bool) -> None:
    b = ar.read_b(d)
    if not b["exists"]:
        data.b_missing.append(d)
        return
    data.b_stats["bad_rows"] += len(b["bad_rows"])
    data.b_stats["fallback_rows"] += b["n_fallback_rows"]
    data.b_stats["races_not_6"] += len(b["races_not_6_boats"])
    rows = []
    for r in b["races"].values():
        jcd = r["jcd"]
        data.b_dayno.setdefault((d, jcd), r["day_no"])
        for x in r["boats"]:
            data.b_stats["rows"] += 1
            rec = {
                "jcd": jcd,
                "class": ar.CLASS_CODE[x["class"]],
                "age": x["age"],
                "weight": x["weight"],
                "nat_win": x["nat_win"],
                "nat_2r": x["nat_2r"],
                "loc_win": x["loc_win"],
                "loc_2r": x["loc_2r"],
            }
            data.b_mb[(r["race_id"], x["boat"])] = (x["motor_no"], x["boat_no"])
            sk = (d, x["racer_id"], jcd)
            se = data.sess.get(sk)
            if se is None:
                data.sess[sk] = [x["session_raw"], 1, 0]
            else:
                se[1] += 1
                se[2] += se[0] != x["session_raw"]
            key = (d, x["racer_id"])
            old = data.racer_day.get(key)
            if old is None:
                data.racer_day[key] = rec
            elif old != rec:
                data.b_stats["racer_inconsistent_in_day"] += 1
            for store, k, v, name in (
                (data.motor_day, (d, jcd, x["motor_no"]), x["motor_2r"], "motor"),
                (data.boat_day, (d, jcd, x["boat_no"]), x["boat_2r"], "boat"),
            ):
                if k not in store:
                    store[k] = v
                elif abs(store[k] - v) > EPS:
                    data.b_stats[f"{name}_inconsistent_in_day"] += 1
            if keep_rows:
                rows.append((jcd, r["rno"], x["racer_id"], x["session_raw"]))
    if keep_rows:
        data.b_rows[d] = rows


def load_k(data: Data, d: date) -> None:
    if d in data.k_loaded:
        return
    data.k_loaded.add(d)
    k = ar.read_k(d)
    if not k["exists"]:
        data.k_missing.append(d)
        return
    data.k_stats["bad_rows"] += len(k["bad_rows"])
    data.k_stats["races_not_6"] += len(k["races_not_6_boats"])
    for r in k["races"].values():
        jcd = r["jcd"]
        if not r["canceled"]:
            data.venue_days[jcd].add(
                d
            )  # 全レース中止の日は開催日に数えない（B の第N日に数えられていない）
        for x in r["boats"]:
            data.k_mb[(r["race_id"], x["boat"])] = (x["motor_no"], x["boat_no"])
            f = x["finish_raw"]
            rr = data.racer_res.setdefault((d, x["racer_id"], jcd), [0, 0, 0, 0])
            if f.startswith("K"):
                rr[3] += 1  # 欠場は走に数えない
                continue
            if f not in KNOWN_FINISH:
                data.unknown_finish[f] += 1
            rank = int(f) if f in ("01", "02", "03", "04", "05", "06") else 0
            pts = POINTS.get(rank, 0)
            top2 = 1 if rank in (1, 2) else 0
            rr[0] += 1
            rr[1] += pts
            rr[2] += top2
            for store, no in ((data.motor_res, x["motor_no"]), (data.boat_res, x["boat_no"])):
                m = store.setdefault((d, jcd, no), [0, 0])
                m[0] += 1
                m[1] += top2


# ------------------------------------------------------------------ T1


def t1(dates: list[date]) -> None:
    p("## T1 ファイルの mtime（Path.stat().st_mtime、ローカル時刻）とレース日の差")
    p("  注記: mtime は LZH の中に入っている時刻が解凍で残ったもの（取得した時刻ではない）。")
    p(
        "  前提: 実行機のタイムゾーンは JST（datetime.fromtimestamp はローカル時刻）。解凍は 7-Zip の x（依頼側から伝えられた前提で、実装は読んでいない）。"
    )
    p(
        "  mtime は LZH 内の時刻（MS-DOS 形式のローカル時刻）が 7-Zip の解凍で残ったもの。本体と reviewer が `7z l -slt` で 6 件の LZH の Modified と解凍後の mtime の一致を確かめた（この点検スクリプトでは LZH を開かない）。実行機は JST。"
    )
    p("  レース日との差 = mtime の日付 − レース日（日）。-1 = 前日、0 = 当日、+1 以上 = 翌日以降。")
    root = ar.get_root()
    for kind, sub, pre in (("B（番組表）", "B", "B"), ("K（成績）", "K", "K")):
        cells: Counter = Counter()
        missing = 0
        total = 0
        for d in dates:
            ar._guard(f"{sub}:mtime", d)  # stat も日付の番人を通す
            path = (
                root
                / "data"
                / "raw"
                / sub
                / d.strftime("%Y%m")
                / f"{pre}{d.strftime('%y%m%d')}.TXT"
            )
            if not path.exists():
                missing += 1
                continue
            mt = datetime.fromtimestamp(path.stat().st_mtime)
            delta = (mt.date() - d).days
            total += 1
            cells[(delta, mt.hour)] += 1
        p(f"  {kind}: 対象 {len(dates)} 日、ファイル {total}、無い {missing}")
        by_delta: dict[int, Counter] = defaultdict(Counter)
        for (delta, h), n in cells.items():
            by_delta[delta][h] += n
        n_prev = sum(by_delta[x].total() for x in by_delta if x < 0)
        n_same = by_delta[0].total() if 0 in by_delta else 0
        n_next = sum(by_delta[x].total() for x in by_delta if x > 0)
        p(
            f"    前日 {n_prev} ({pct(n_prev, total)})、当日 {n_same} ({pct(n_same, total)})、翌日以降 {n_next} ({pct(n_next, total)})"
        )
        for delta in sorted(by_delta):
            label = "前日" if delta == -1 else "当日" if delta == 0 else f"差 {delta:+d} 日"
            hours = " ".join(f"{h:02d}時:{n}" for h, n in sorted(by_delta[delta].items()))
            p(f"    {label} (n={by_delta[delta].total()}): {hours}")
    p()


# ------------------------------------------------------------------ T2・T5


def t2_t5(data: Data, dates: list[date]) -> None:
    p("## T2 節の中で固定か（連続日 = 前日にも載っている組）")
    p(
        f"  B の読み取り: 行 {data.b_stats['rows']}、パースできない行 {data.b_stats['bad_rows']}、代替の正規表現で読んだ行 {data.b_stats['fallback_rows']}、6 艇でないレース {data.b_stats['races_not_6']}"
    )
    p(f"  B ファイルの無い日: {len(data.b_missing)} 日 {[str(x) for x in data.b_missing[:10]]}")
    p(
        f"  同じ日の中で同じ選手の値が食い違う行: {data.b_stats['racer_inconsistent_in_day']}、同じ日の同じモーター／ボートの値の食い違い: "
        f"{data.b_stats['motor_inconsistent_in_day']}／{data.b_stats['boat_inconsistent_in_day']}"
    )
    fields = ["nat_win", "nat_2r", "class", "age", "weight"]
    res = {f"{f}|{scope}": [0, 0] for f in fields for scope in ("連続日", "同じ場の連続日")}
    for f in ("loc_win", "loc_2r"):
        res[f"{f}|同じ場の連続日"] = [0, 0]
    res["motor_2r|同じ場×NO の連続日"] = [0, 0]
    res["boat_2r|同じ場×NO の連続日"] = [0, 0]
    changed_examples: dict[str, list] = defaultdict(list)
    weight_by_dj: Counter = Counter()
    weight_old: Counter = Counter()
    class_changes: list[tuple[date, bool]] = []
    dayset = set(dates)
    # 効率のため日付ごとの索引を作る
    by_date: dict[date, list] = defaultdict(list)
    for (dd, racer), rec in data.racer_day.items():
        by_date[dd].append((racer, rec))
    for d in dates:
        prev = d - ONE_DAY
        if prev not in dayset:
            continue
        for racer, rec in by_date[d]:
            old = data.racer_day.get((prev, racer))
            if old is None:
                continue
            same_venue = old["jcd"] == rec["jcd"]
            for f in fields:
                ch = abs(rec[f] - old[f]) > EPS
                for scope, ok in (("連続日", True), ("同じ場の連続日", same_venue)):
                    if ok:
                        res[f"{f}|{scope}"][0] += 1
                        res[f"{f}|{scope}"][1] += ch
                if ch and len(changed_examples[f]) < 3:
                    changed_examples[f].append((str(d), old["jcd"], rec["jcd"], old[f], rec[f]))
                if ch and f == "weight":
                    weight_by_dj[(str(d), rec["jcd"])] += 1
                    weight_old[old[f]] += 1
            if rec["class"] != old["class"]:
                class_changes.append((d, same_venue))
            if same_venue:
                for f in ("loc_win", "loc_2r"):
                    ch = abs(rec[f] - old[f]) > EPS
                    res[f"{f}|同じ場の連続日"][0] += 1
                    res[f"{f}|同じ場の連続日"][1] += ch
                    if ch and len(changed_examples[f]) < 3:
                        changed_examples[f].append((str(d), rec["jcd"], rec["jcd"], old[f], rec[f]))
    for store, name in ((data.motor_day, "motor_2r"), (data.boat_day, "boat_2r")):
        for (d, jcd, no), v in store.items():
            old = store.get((d - ONE_DAY, jcd, no))
            if old is None or (d - ONE_DAY) not in dayset:
                continue
            ch = abs(v - old) > EPS
            key = f"{name}|同じ場×NO の連続日"
            res[key][0] += 1
            res[key][1] += ch
            if ch and len(changed_examples[name]) < 3:
                changed_examples[name].append((str(d), jcd, jcd, old, v))
    p("  指標|範囲                      連続日の組  変わった組")
    for key, (n, ch) in res.items():
        p(f"  {key:<34s} {n:>9d} {ch:>9d}")
    for f, ex in changed_examples.items():
        p(f"  変わった組の例 {f}（日付, 前日の場, 当日の場, 前日の値, 当日の値）: {ex}")
    p(
        "  weight の変化の (日付/場) 別の件数: "
        + str({f"{a}/{b}": n for (a, b), n in sorted(weight_by_dj.items())})
    )
    p("  weight の変化の、前日の値の分布: " + str(dict(sorted(weight_old.items()))))
    p()
    p("## T5 級別（class）が変わった組（T2 の「連続日」の組）の日付の分布")
    p(
        f"  級別が変わった組: {len(class_changes)}（同じ場で続く = 節の途中: {sum(1 for _, s in class_changes if s)}、場が替わる: {sum(1 for _, s in class_changes if not s)}）"
    )
    by_month = Counter((d.year, d.month) for d, _ in class_changes)
    p(
        "  月別（変わった側の日付の年月: 組の数）: "
        + ", ".join(f"{y}-{m:02d}:{n}" for (y, m), n in sorted(by_month.items()))
    )
    by_date_c = Counter(d for d, _ in class_changes)
    p("  日付別（1 組以上の日）: " + ", ".join(f"{d}:{n}" for d, n in sorted(by_date_c.items())))
    first_of_month = sum(n for d, n in by_date_c.items() if d.day == 1)
    p(
        f"  月初（1 日）に変わった組: {first_of_month}、1 日以外: {len(class_changes) - first_of_month}"
    )
    mid = [(d, s) for d, s in class_changes if s]
    p(
        f"  同じ場で続く組（節の途中）の日付: {', '.join(f'{d}' for d, _ in mid[:40])}{' ...' if len(mid) > 40 else ''}"
    )
    p()


# ------------------------------------------------------------------ T3


def split_runs(dates: list[date]) -> list[list[date]]:
    runs: list[list[date]] = []
    for d in sorted(dates):
        if runs and d - runs[-1][-1] == ONE_DAY:
            runs[-1].append(d)
        else:
            runs.append([d])
    return runs


def is_edge(run: list[date]) -> bool:
    return any(d in EDGES for d in run)


class T3Result:
    def __init__(self) -> None:
        self.pairs = 0
        self.edge = 0
        self.norun = 0
        self.zero = 0
        self.d0 = 0
        self.eq = 0
        self.used = 0
        self.m_prev = 0
        self.m_self = 0
        self.split = 0
        self.split_prev = 0
        self.split_self = 0


def t3_run(chains: list[list[tuple]], value_fn, result_fn, zero_excl: str) -> T3Result:
    """chains: 各要素は時間順の run（(キー, 日付のリスト)）の並び。

    value_fn(key, run) -> 節の開始日の値。result_fn(key, run) -> 成績（無ければ None）。
    zero_excl: "none" | "either"（どちらかの節の値が 0.00 の組を除く）| "k"（節 k の値が 0.00 の組だけ除く）
    """
    r = T3Result()
    for chain in chains:
        for i in range(len(chain) - 1):
            (key_a, run_a), (key_b, run_b) = chain[i], chain[i + 1]
            r.pairs += 1
            if is_edge(run_a) or is_edge(run_b):
                r.edge += 1
                continue
            ra, rb = result_fn(key_a, run_a), result_fn(key_b, run_b)
            if ra is None or rb is None:
                r.norun += 1
                continue
            va, vb = value_fn(key_a, run_a), value_fn(key_b, run_b)
            if zero_excl == "either" and (abs(va) < EPS or abs(vb) < EPS):
                r.zero += 1
                continue
            if zero_excl == "k" and abs(va) < EPS:
                r.zero += 1
                continue
            delta = vb - va
            if abs(delta) < EPS:
                r.d0 += 1
                continue
            dp, da = ra - va, rb - va
            if abs(dp) < EPS or abs(da) < EPS:
                r.eq += 1
                continue
            r.used += 1
            mp = sign(delta) == sign(dp)
            ms = sign(delta) == sign(da)
            r.m_prev += mp
            r.m_self += ms
            if sign(dp) != sign(da):
                r.split += 1
                r.split_prev += mp
                r.split_self += ms
    return r


def t3(data: Data, dates: list[date]) -> list[tuple[str, T3Result]]:
    p("## T3 節の替わり目の変化と成績の連動")
    p(
        "  節 = 同じ選手が同じ場に（モーター・ボートは同じ場×番号が）1 日以内の間隔（連続する日）で続けて載っている日の並び。"
    )
    p(
        f"  端の節（{VALID_START}・{VALID_END} に載っている節）は組から除く。成績の点: 1 着 10・2 着 8・3 着 6・4 着 4・5 着 2・6 着 1、着の無い走（F・L・S・00 等）0、欠場（K*）は走に数えない。"
    )
    p(
        "  Δ = 値_{k+1} − 値_k（節の開始日の値）。(前) = sign(成績_k − 値_k) と sign(Δ) の一致率、(自) = sign(成績_{k+1} − 値_k) と sign(Δ) の一致率。"
    )
    p(
        "  使う組 = 端でない・両方の節に走がある・(モーター／ボートは 0.00 の節でない)・Δ≠0・成績_k≠値_k・成績_{k+1}≠値_k。"
    )
    p(
        "  成績 = 値 は 1e-9 以内で判定（値は小数 2 桁に丸めてあるので、近い値は等しくならず使う組に入る）。"
    )

    # 選手×場の run
    racer_dates: dict[tuple, list] = defaultdict(list)
    for (d, racer), rec in data.racer_day.items():
        racer_dates[(racer, rec["jcd"])].append(d)
    racer_runs: dict[tuple, list] = {k: split_runs(v) for k, v in racer_dates.items()}

    def chain_racer_all() -> list[list[tuple]]:
        per: dict[int, list] = defaultdict(list)
        for (racer, jcd), runs in racer_runs.items():
            for run in runs:
                per[racer].append(((racer, jcd), run))
        return [sorted(v, key=lambda t: t[1][0]) for v in per.values()]

    def chain_racer_venue() -> list[list[tuple]]:
        return [[((racer, jcd), run) for run in runs] for (racer, jcd), runs in racer_runs.items()]

    def chain_machine(store: dict) -> list[list[tuple]]:
        dd: dict[tuple, list] = defaultdict(list)
        for d, jcd, no in store:
            dd[(jcd, no)].append(d)
        return [[((jcd, no), run) for run in split_runs(v)] for (jcd, no), v in dd.items()]

    def racer_val(field):
        def fn(key, run):
            return data.racer_day[(run[0], key[0])][field]

        return fn

    def racer_res(kind):
        def fn(key, run):
            n = pts = top2 = 0
            for d in run:
                rr = data.racer_res.get((d, key[0], key[1]))
                if rr:
                    n += rr[0]
                    pts += rr[1]
                    top2 += rr[2]
            if n == 0:
                return None
            return pts / n if kind == "pts" else 100.0 * top2 / n

        return fn

    def machine_val(store):
        def fn(key, run):
            return store[(run[0], key[0], key[1])]

        return fn

    def machine_res(store):
        def fn(key, run):
            n = top2 = 0
            for d in run:
                rr = store.get((d, key[0], key[1]))
                if rr:
                    n += rr[0]
                    top2 += rr[1]
            return None if n == 0 else 100.0 * top2 / n

        return fn

    ca, cv = chain_racer_all(), chain_racer_venue()
    # T5（続き）: 節の替わり目（隣り合う節）で級別が変わった組
    boundary = 0
    ch_dates: list[tuple[date, int]] = []
    ch_starts: list[tuple[date, date]] = []
    for chain in ca:
        for i in range(len(chain) - 1):
            (ka, ra), (kb, rb) = chain[i], chain[i + 1]
            if is_edge(ra) or is_edge(rb):
                continue
            boundary += 1
            if data.racer_day[(ra[0], ka[0])]["class"] != data.racer_day[(rb[0], kb[0])]["class"]:
                ch_dates.append((rb[0], (rb[0] - ra[-1]).days))
                ch_starts.append((ra[0], rb[0]))
    out: list[tuple[str, T3Result]] = []
    out.append(
        (
            "nat_win ↔ 得点の平均（選手の全場の節を時間順）",
            t3_run(ca, racer_val("nat_win"), racer_res("pts"), "none"),
        )
    )
    out.append(
        (
            "nat_2r ↔ 2 着以内の率%（選手の全場の節を時間順）",
            t3_run(ca, racer_val("nat_2r"), racer_res("top2"), "none"),
        )
    )
    out.append(
        (
            "loc_win ↔ 得点の平均（選手×場の前回→今回の節）",
            t3_run(cv, racer_val("loc_win"), racer_res("pts"), "none"),
        )
    )
    out.append(
        (
            "loc_2r ↔ 2 着以内の率%（選手×場の前回→今回の節）",
            t3_run(cv, racer_val("loc_2r"), racer_res("top2"), "none"),
        )
    )
    out.append(
        (
            "loc_win（節 k の値が 0.00 を除く: 当地の記録なしでない）",
            t3_run(cv, racer_val("loc_win"), racer_res("pts"), "k"),
        )
    )
    out.append(
        (
            "loc_2r（節 k の値が 0.00 を除く）",
            t3_run(cv, racer_val("loc_2r"), racer_res("top2"), "k"),
        )
    )
    cm, cb = chain_machine(data.motor_day), chain_machine(data.boat_day)
    out.append(
        (
            "motor_2r ↔ そのモーターの 2 着以内の率%（0.00 の節を除く）",
            t3_run(cm, machine_val(data.motor_day), machine_res(data.motor_res), "either"),
        )
    )
    out.append(
        (
            "boat_2r ↔ そのボートの 2 着以内の率%（0.00 の節を除く）",
            t3_run(cb, machine_val(data.boat_day), machine_res(data.boat_res), "either"),
        )
    )

    for name, r in out:
        p()
        p(f"  [{name}]")
        p(f"    隣り合う節の組 {r.pairs}")
        p(
            f"    除いた組: 端 {r.edge}、走なし（どちらかの節の走が 0）{r.norun}、値 0.00 {r.zero}、Δ=0 {r.d0}、成績=値 {r.eq}"
        )
        p(f"    使った組 {r.used}")
        p(
            f"    (前) 一致率 {pct(r.m_prev, r.used)} ({r.m_prev}/{r.used})    (自) 一致率 {pct(r.m_self, r.used)} ({r.m_self}/{r.used})"
        )
        p(
            f"    成績_k と成績_{{k+1}} の向き（値_k に対して）が分かれる組 {r.split}: (前) {pct(r.split_prev, r.split)}、(自) {pct(r.split_self, r.split)}"
        )
        if r.used == 0:
            verdict = "組なし（判定不能）"
        elif r.m_self > r.m_prev:
            verdict = "リークの疑い（(自) > (前)）"
        elif r.m_prev > r.m_self:
            verdict = "節の開始前の値（(前) > (自)）"
        else:
            verdict = "差なし（(前) = (自)）"
        p(f"    判定: {verdict}")
    p()
    p("## T5（続き）節の替わり目（選手の隣り合う節。端の節を除く）で級別が変わった組")
    p(f"  隣り合う節の組 {boundary}、級別が変わった組 {len(ch_dates)}（次の節の開始日で数える）")
    bm = Counter((d.year, d.month) for d, _ in ch_dates)
    p(
        "  月別（次の節の開始日の年月: 組の数）: "
        + ", ".join(f"{y}-{m:02d}:{n}" for (y, m), n in sorted(bm.items()))
    )
    bd = Counter(d for d, _ in ch_dates)
    p("  日付別の上位 15 日: " + ", ".join(f"{d}:{n}" for d, n in bd.most_common(15)))
    p(
        "  変わった組の、前の節の最終日から次の節の開始日までの間隔（日）の分布: "
        + str(dict(sorted(Counter(g for _, g in ch_dates).items())))
    )
    jan1 = date(2025, 1, 1)
    across = sum(1 for a, b in ch_starts if a < jan1 <= b)
    both_after = sum(1 for a, b in ch_starts if a >= jan1)
    both_before = sum(1 for a, b in ch_starts if b < jan1)
    p(
        f"  前の節の開始 < 2025-01-01 ≤ 次の節の開始: {across}、両方 2025-01-01 以降の開始: {both_after}、"
        f"両方 2025-01-01 より前の開始: {both_before}、計 {len(ch_starts)}"
    )
    p(
        "  注記: 7 月の期の替わり目（2024-07-01 前後）は、valid の端の節（2024-07-01 に載る節）を組から除き、"
        "2024-06 以前の B を読んでいないため、この点検では観測できない。"
    )

    # T3 の陽性対照: 値を「次の節の開始値」（自分の節の結果を含む値）に差し替える
    def shifted(chains, value_fn):
        sh = {}
        trimmed = []
        for chain in chains:
            for i in range(len(chain) - 1):
                sh[(chain[i][0], chain[i][1][0])] = value_fn(*chain[i + 1])
            trimmed.append(chain[:-1])

        def fn(key, run):
            return sh[(key, run[0])]

        return trimmed, fn

    pos: list[tuple[str, T3Result]] = []
    for name, chains, vfn, rfn, ze in (
        (
            "nat_win（値を次の節の開始値に差し替え）",
            ca,
            racer_val("nat_win"),
            racer_res("pts"),
            "none",
        ),
        (
            "motor_2r（値を次の節の開始値に差し替え）",
            cm,
            machine_val(data.motor_day),
            machine_res(data.motor_res),
            "either",
        ),
        (
            "boat_2r（値を次の節の開始値に差し替え）",
            cb,
            machine_val(data.boat_day),
            machine_res(data.boat_res),
            "either",
        ),
    ):
        tc, fn = shifted(chains, vfn)
        pos.append((name, t3_run(tc, fn, rfn, ze)))
    p()
    p(
        "## T3 の陽性対照（値_k を節 k+1 の開始値に差し替えると、自分の節の結果を含む値になる。リークがあればこうなるはず）"
    )
    p(
        "  差し替え後は (自) > (前) になることを期待する。本検定で (前) > (自) だったのが検定の構造の偏りでないことを示す。"
    )
    for name, r in pos:
        p(
            f"  [{name}] 使った組 {r.used}: (前) {pct(r.m_prev, r.used)}、(自) {pct(r.m_self, r.used)} → "
            + ("(自) > (前)" if r.m_self > r.m_prev else "(前) ≥ (自)")
        )
    p()
    return out


# ------------------------------------------------------------------ T4


def t4(data: Data) -> None:
    p("## T4 今節成績欄の時点（valid のサンプル 12 日）")
    p("  欄の読み方（生 B と生 K を見比べて決めた）:")
    p(
        "    今節成績欄は 12 文字（NFKC 後、行の 60〜71 桁目）。1 日 2 走ぶんの 2 文字を 1 日目〜6 日目の順に並べる（日ごとの枠）。"
    )
    p(
        "    1 文字 = 1 走。数字 1〜6 = 着順、F = フライング、S = 失格・転覆等（K の S0〜S2）、K = 欠場（K の K0・K1。1 文字を占める）。走が無い枠は空白。"
    )
    p("    1 日 1 走だけの日は 2 文字目が空白（例: 3 日目に 1 走だけなら「1 」）。")
    p(
        "    着の数 = 欄の空白でも K でもない文字の数（K は走に数えない）。比べる相手は、同じ節（その場の第N日の開催）の D より前の N−1 開催日の K のその選手の走数（欠場を除く）、"
    )
    p(
        "    および D を含めた走数（D 当日の K の走数を足したもの）。「同じ節の前の日」は、その場の K に中止でないレースがある日を D から遡って N−1 日ぶん取る（休催日をまたいでよい。全レース中止の日は数えない）。"
    )
    cnt = Counter()
    neither_diffs: Counter = Counter()
    neither_ex: list = []
    slot_rows = 0
    slot_nonblank_today = 0
    for d in SAMPLE_VALID:
        seen = set()
        for jcd, _rno, racer, sraw in data.b_rows.get(d, []):
            key = (jcd, racer)
            if key in seen:
                continue
            seen.add(key)
            dayno = data.b_dayno.get((d, jcd))
            if dayno is None:
                cnt["第N日が読めない"] += 1
                continue
            prior_days = (
                sorted(x for x in data.venue_days[jcd] if x < d)[-(dayno - 1) :]
                if dayno > 1
                else []
            )
            if len(prior_days) < dayno - 1:
                cnt["前の日が足りない（K 不足）"] += 1
                continue
            nb = sum(1 for ch in sraw if ch not in " K")
            nk_b = sraw.count("K")
            n_prev = sum(data.racer_res.get((x, racer, jcd), [0, 0, 0, 0])[0] for x in prior_days)
            k_prev = sum(data.racer_res.get((x, racer, jcd), [0, 0, 0, 0])[3] for x in prior_days)
            n_d = data.racer_res.get((d, racer, jcd), [0, 0, 0, 0])[0]
            cnt["行（選手×場×日）"] += 1
            slot_rows += 1
            cnt["欄の K の数 = D より前の K の欠場の数"] += nk_b == k_prev
            cnt["欄の K の数 ≠ D より前の K の欠場の数"] += nk_b != k_prev
            if any(ch != " " for ch in sraw[2 * (dayno - 1) :]):
                slot_nonblank_today += 1
            if n_d == 0:
                cnt["D に走が無い（欠場等）"] += 1
                cnt[
                    "D に走が無い: 欄 = D より前の走数"
                    if nb == n_prev
                    else "D に走が無い: 欄 ≠ D より前の走数"
                ] += 1
                continue
            cnt["D に走がある（区別できる行）"] += 1
            if nb == n_prev and nb != n_prev + n_d:
                cnt["区別: D より前の走数だけと一致"] += 1
            elif nb == n_prev + n_d and nb != n_prev:
                cnt["区別: D を含む走数だけと一致"] += 1
            else:
                cnt["区別: どちらとも不一致"] += 1
                diff = nb - n_prev
                neither_diffs[diff] += 1
                if len(neither_ex) < 8:
                    neither_ex.append((str(d), jcd, dayno, nb, n_prev, n_d))
    for k in (
        "行（選手×場×日）",
        "第N日が読めない",
        "前の日が足りない（K 不足）",
        "D に走が無い（欠場等）",
        "D に走が無い: 欄 = D より前の走数",
        "D に走が無い: 欄 ≠ D より前の走数",
        "D に走がある（区別できる行）",
        "区別: D より前の走数だけと一致",
        "区別: D を含む走数だけと一致",
        "区別: どちらとも不一致",
        "欄の K の数 = D より前の K の欠場の数",
        "欄の K の数 ≠ D より前の K の欠場の数",
    ):
        p(f"  {k}: {cnt.get(k, 0)}")
    p(
        f"  （参考）今日以降の枠（第N日の枠から後ろ）に空白でない文字がある行: {slot_nonblank_today} / {slot_rows}"
    )
    if neither_diffs:
        p(
            f"  どちらとも不一致の行の（欄の着の数 − D より前の走数）の分布: {dict(sorted(neither_diffs.items()))}"
        )
        p(f"  例（日付, 場, 第N日, 欄の着の数, D より前の走数, D の走数）: {neither_ex}")
    multi = sum(1 for v in data.sess.values() if v[1] >= 2)
    multi_diff = sum(1 for v in data.sess.values() if v[2] > 0)
    p(
        f"  （全 valid 日）選手×場×日のうち、B に 2 行以上ある件数 {multi}（全 {len(data.sess)} 件）、"
        f"その中で今節成績欄が行によって食い違う件数 {multi_diff}"
    )
    p(
        f"  K の読み取り（対象の全日）: パースできない行 {data.k_stats['bad_rows']}、6 艇でないレース {data.k_stats['races_not_6']}、K ファイルの無い日 {len(data.k_missing)}"
    )
    p()


# ------------------------------------------------------------------ main


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    ar.set_root(root)
    dates = list(ar.daterange(VALID_START, VALID_END))
    p("# s17 W3 番組表（B）の時点の点検 (audit_btiming.py)")
    p(
        f"対象: valid の全日 {VALID_START}〜{VALID_END}（{len(dates)} 日）。T4 だけ valid のサンプル 12 日（{', '.join(str(x) for x in SAMPLE_VALID)}）"
    )
    p(f"日付の番人 TEST_START = {ar.TEST_START}（以降のファイルを開こうとしたら例外）")
    p()
    data = Data()
    sample = set(SAMPLE_VALID)
    for i, d in enumerate(dates):
        load_b(data, d, keep_rows=d in sample)
        load_k(data, d)
        if i % 60 == 0:
            print(f"loading {d}", file=sys.stderr)
    # T4 用: サンプル日の前の節の日（D−14〜D−1）の K（valid より前の日も含む。TEST_START より前だけ）
    for d in SAMPLE_VALID:
        for k in range(1, 15):
            load_k(data, d - timedelta(days=k))
    p(
        f"B ファイルの無い日 {len(data.b_missing)}、K ファイルの無い日（valid 内）{len([x for x in data.k_missing if VALID_START <= x <= VALID_END])}"
    )
    p(f"K の着の表記で未知のもの: {dict(data.unknown_finish) or 'なし'}")
    p()
    nm = nb_ = nboth = 0
    for k, (m, b) in data.b_mb.items():
        kk = data.k_mb.get(k)
        if kk is None:
            continue
        nboth += 1
        nm += kk[0] == m
        nb_ += kk[1] == b
    p("## B と K のモーター番号・ボート番号の一致（race_id×艇番で突き合わせ、valid の全日）")
    p(f"  両方にある行 {nboth}: モーター番号の一致 {nm}、ボート番号の一致 {nb_}")
    p()
    t1(dates)
    t2_t5(data, dates)
    t3(data, dates)
    t4(data)
    p("## 開いたファイルの日付の最大値（種類別）と開いた数")
    mx, oc = ar.max_opened(), ar.open_counts()
    for kind in sorted(mx):
        p(f"  {kind}: 最大 {mx[kind]}（開いた数 {oc.get(kind, 0)}）")
    p(
        f"  TEST_START {ar.TEST_START} 以降を開いたもの: {'なし' if all(v < ar.TEST_START for v in mx.values()) else 'あり'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
