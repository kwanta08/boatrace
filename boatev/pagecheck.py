"""`boatev pageparse --check`：ページのパース結果と K（parse の出力）の照合レポート。

書き出しはしない。data/processed の odds_win・before_info・results・races・payouts を読み、
race_id の日付で `--from`/`--to` に絞って次を数える（数値は `PageCheck` の dataclass が持つ）。

(a) 単勝オッズ×100 と単勝払戻の一致、不一致の内訳（同着／返還あり／説明なし／払戻なし）
(b) 展示タイムのページと K の一致
(c1) 気象のページと「時点の合う K のレース」の一致（風向の換算式の検証）
(c2) 気象のページと同じレースの k_proxy の一致率・平均差（代用値のずれ）
(d) 欠場：results.status=K の艇と odds_win の行の有無の突き合わせ

終了コード：表を読めれば 0（不一致があっても 0）、読めなければ 1。
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from boatev.pageparse import absent_boats, k_proxy_rows

EXIT_OK = 0
EXIT_ERRORS = 1

MAX_EXAMPLES = 10
TIME_EPS = 1e-9
REFUND_STATUS = ("F", "L", "K")
WEATHER_ITEMS = ("weather", "wind_dir", "wind_speed", "wave")
ITEM_LABEL = {"weather": "天候", "wind_dir": "風向", "wind_speed": "風速", "wave": "波高"}
AS_OF_GROUPS = ("現在", "時点", "その他")

_AS_OF_R = re.compile(r"^(\d{1,2})R時点$")


# ------------------------------------------------------------------ 結果の入れ物


@dataclass
class OddsCheck:
    """(a) 単勝オッズ×100 と単勝払戻。races = odds_win（final）のあるレース数。"""

    races: int = 0
    matched: int = 0
    dead_heat: int = 0  # 同着（単勝の払戻が 2 行以上）
    refund: int = 0  # 返還あり（results に F/L/K）
    unexplained: int = 0
    no_payout: int = 0  # 単勝の払戻行が無い
    examples: list[str] = field(default_factory=list)  # 説明なしの例


@dataclass
class ExhibitionCheck:
    """(b) 展示タイム（source=page）と results.exhibition_time。単位は艇。"""

    boats: int = 0  # page の艇数
    both: int = 0  # 両方 non-null
    matched: int = 0
    mismatched: int = 0
    page_only: int = 0  # ページだけ non-null（K が null か results に行なし）
    k_only: int = 0  # K だけ non-null
    no_results: int = 0  # results に行が無い艇
    examples: list[str] = field(default_factory=list)


@dataclass
class AlignedCheck:
    """(c1) ページの気象と時点の合う K のレース。単位はレース。"""

    page_races: int = 0
    no_counterpart: int = 0  # 相手が見つからず比べなかった
    compared: int = 0
    matched: dict[str, int] = field(default_factory=lambda: dict.fromkeys(WEATHER_ITEMS, 0))
    all_matched: int = 0
    examples: list[str] = field(default_factory=list)


@dataclass
class ProxyGroup:
    """(c2) weather_as_of の群ごとの、ページと同じレースの k_proxy の比較。"""

    races: int = 0  # 比べたレース数
    equal: dict[str, int] = field(default_factory=lambda: dict.fromkeys(WEATHER_ITEMS, 0))
    all_equal: int = 0
    diff_n: dict[str, int] = field(default_factory=lambda: dict.fromkeys(("wind_speed", "wave"), 0))
    diff_sum: dict[str, float] = field(
        default_factory=lambda: dict.fromkeys(("wind_speed", "wave"), 0.0)
    )

    def mean_diff(self, item: str) -> float | None:
        n = self.diff_n[item]
        return self.diff_sum[item] / n if n else None


@dataclass
class ProxyCheck:
    page_races: int = 0
    no_proxy: int = 0  # 同じレースの results が無く k_proxy を作れない
    groups: dict[str, ProxyGroup] = field(
        default_factory=lambda: {g: ProxyGroup() for g in AS_OF_GROUPS}
    )


@dataclass
class AbsentCheck:
    """(d) 欠場。単位は艇。odds_win に行のあるレースだけが対象。"""

    races: int = 0
    k_no_row: int = 0  # K で odds_win にも行が無い（想定どおり）
    k_with_row: int = 0  # K なのに odds_win に行がある（数値が残る場合）
    notk_no_row: int = 0  # K でないのに odds_win に行が無い
    k_with_row_examples: list[str] = field(default_factory=list)
    notk_no_row_examples: list[str] = field(default_factory=list)


@dataclass
class PageCheck:
    start: dt.date | None = None
    end: dt.date | None = None
    odds: OddsCheck = field(default_factory=OddsCheck)
    exhibition: ExhibitionCheck = field(default_factory=ExhibitionCheck)
    aligned: AlignedCheck = field(default_factory=AlignedCheck)
    proxy: ProxyCheck = field(default_factory=ProxyCheck)
    absent: AbsentCheck = field(default_factory=AbsentCheck)


# ------------------------------------------------------------------ 読み込み


def _in_range(race_id: str, start: dt.date | None, end: dt.date | None) -> bool:
    d = race_id[:8]
    return (start is None or d >= f"{start:%Y%m%d}") and (end is None or d <= f"{end:%Y%m%d}")


def _file_date(path: Path) -> dt.date | None:
    try:
        return dt.datetime.strptime(path.stem, "%Y%m%d").date()
    except ValueError:
        return None


def _load(
    data_dir: Path, table: str, start: dt.date | None, end: dt.date | None
) -> list[dict[str, Any]]:
    """範囲内の日のファイルだけを読む（read_processed と同じ規則：`*.parquet`、`.` 始まりは除く）。

    ファイル名の日付が読めないものは、範囲指定が無いときだけ読む。
    """
    d = Path(data_dir) / "processed" / table
    if not d.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for p in sorted(d.glob("*.parquet")):
        if not p.is_file() or p.name.startswith("."):
            continue
        day = _file_date(p)
        if day is None:
            if start is not None or end is not None:
                continue
        elif (start is not None and day < start) or (end is not None and day > end):
            continue
        rows.extend(r for r in pq.read_table(p).to_pylist() if _in_range(r["race_id"], start, end))
    return rows


def _group_by_race(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["race_id"], []).append(r)
    return out


def _label(race_id: str) -> str:
    return f"{race_id[:8]} 場{race_id[8:10]} {int(race_id[10:12])}R"


def _add_example(lst: list[str], text: str) -> None:
    if len(lst) < MAX_EXAMPLES:
        lst.append(text)


# ------------------------------------------------------------------ 各照合


def _check_odds(
    odds_rows: list[dict[str, Any]],
    payouts: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> OddsCheck:
    out = OddsCheck()
    odds_by = _group_by_race([r for r in odds_rows if r["snapshot"] == "final"])
    win_by = _group_by_race([p for p in payouts if p["bet_type"] == "win"])
    refunded = {r["race_id"] for r in results if r.get("status") in REFUND_STATUS}
    for rid in sorted(odds_by):
        out.races += 1
        odds = {r["boat"]: r["odds"] for r in odds_by[rid]}
        pays = win_by.get(rid, [])
        if not pays:
            out.no_payout += 1
            continue
        ok = True
        for p in pays:
            try:
                boat = int(p["combo"])
            except TypeError, ValueError:
                ok = False
                break
            if boat not in odds or p["payout_yen"] != round(odds[boat] * 100):
                ok = False
                break
        if ok:
            out.matched += 1
        elif len(pays) >= 2:
            out.dead_heat += 1
        elif rid in refunded:
            out.refund += 1
        else:
            out.unexplained += 1
            pay = ", ".join(f"{p['combo']}号艇 {p['payout_yen']}円" for p in pays)
            od = ", ".join(f"{b}号艇 {o}" for b, o in sorted(odds.items()))
            _add_example(out.examples, f"{_label(rid)}: 払戻 {pay} / オッズ {od}")
    return out


def _check_exhibition(
    before: list[dict[str, Any]], results: list[dict[str, Any]]
) -> ExhibitionCheck:
    out = ExhibitionCheck()
    k_time = {(r["race_id"], r["boat"]): r.get("exhibition_time") for r in results}
    for r in before:
        if r["source"] != "page":
            continue
        out.boats += 1
        key = (r["race_id"], r["boat"])
        if key not in k_time:
            out.no_results += 1
        p, k = r["exhibition_time"], k_time.get(key)
        if p is not None and k is not None:
            out.both += 1
            if abs(p - k) < TIME_EPS:
                out.matched += 1
            else:
                out.mismatched += 1
                _add_example(out.examples, f"{_label(key[0])} {key[1]}号艇: ページ {p} / K {k}")
        elif p is not None:
            out.page_only += 1
        elif k is not None:
            out.k_only += 1
    return out


def _page_weather_by_race(before: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """source=page の行から、レースごとの気象（全艇同じ値なので最初の行）。"""
    out: dict[str, dict[str, Any]] = {}
    for r in before:
        if r["source"] == "page":
            out.setdefault(r["race_id"], r)
    return out


def _aligned_race(
    race_id: str, as_of: str | None, races_by_id: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """仮決め 20：「NR時点」は同じ場・日の N レース、「…現在」は気象が null でない最大の rno。"""
    if not as_of:
        return None
    prefix = race_id[:10]
    m = _AS_OF_R.match(as_of)
    if m:
        return races_by_id.get(f"{prefix}{int(m.group(1)):02d}")
    if as_of.endswith("現在"):
        cands = [
            (rid, r)
            for rid, r in races_by_id.items()
            if rid[:10] == prefix and r.get("weather") is not None
        ]
        return max(cands)[1] if cands else None
    return None


def _fmt(v: Any) -> str:
    return "なし" if v is None else str(v)


def _check_aligned(
    pages: dict[str, dict[str, Any]], races_by_id: dict[str, dict[str, Any]]
) -> AlignedCheck:
    out = AlignedCheck()
    for rid in sorted(pages):
        out.page_races += 1
        page = pages[rid]
        k = _aligned_race(rid, page.get("weather_as_of"), races_by_id)
        if k is None:
            out.no_counterpart += 1
            continue
        out.compared += 1
        bad = []
        for item in WEATHER_ITEMS:
            if page[item] == k.get(item):
                out.matched[item] += 1
            else:
                bad.append(f"{ITEM_LABEL[item]} ページ {_fmt(page[item])} / K {_fmt(k.get(item))}")
        if bad:
            _add_example(
                out.examples,
                f"{_label(rid)}（{page['weather_as_of']}、K {_label(k['race_id'])}）: "
                + "、".join(bad),
            )
        else:
            out.all_matched += 1
    return out


def _as_of_group(as_of: str | None) -> str:
    if as_of and as_of.endswith("現在"):
        return "現在"
    if as_of and as_of.endswith("時点"):
        return "時点"
    return "その他"


def _check_proxy(
    pages: dict[str, dict[str, Any]],
    results: list[dict[str, Any]],
    races_by_id: dict[str, dict[str, Any]],
) -> ProxyCheck:
    out = ProxyCheck()
    res_by = _group_by_race([r for r in results if r["race_id"] in pages])
    for rid in sorted(pages):
        out.page_races += 1
        if rid not in res_by:
            out.no_proxy += 1
            continue
        proxy = k_proxy_rows(res_by[rid], races_by_id)[0]
        page = pages[rid]
        g = out.groups[_as_of_group(page.get("weather_as_of"))]
        g.races += 1
        all_eq = True
        for item in WEATHER_ITEMS:
            if page[item] == proxy[item]:
                g.equal[item] += 1
            else:
                all_eq = False
            if item in g.diff_n and page[item] is not None and proxy[item] is not None:
                g.diff_n[item] += 1
                g.diff_sum[item] += abs(page[item] - proxy[item])
        if all_eq:
            g.all_equal += 1
    return out


def _check_absent(odds_rows: list[dict[str, Any]], results: list[dict[str, Any]]) -> AbsentCheck:
    out = AbsentCheck()
    final = [r for r in odds_rows if r["snapshot"] == "final"]
    odds_boats: dict[str, set[int]] = {}
    for r in final:
        odds_boats.setdefault(r["race_id"], set()).add(r["boat"])
    out.races = len(odds_boats)
    k_boats: dict[str, set[int]] = {}
    for r in results:
        if r["race_id"] in odds_boats and r.get("status") == "K":
            k_boats.setdefault(r["race_id"], set()).add(r["boat"])
    absent = absent_boats(
        pa.table(
            {
                "race_id": pa.array([r["race_id"] for r in final], pa.string()),
                "boat": pa.array([r["boat"] for r in final], pa.int32()),
            }
        )
    )
    for rid in sorted(odds_boats):
        ks = k_boats.get(rid, set())
        for b in sorted(ks):
            if b in odds_boats[rid]:
                out.k_with_row += 1
                _add_example(out.k_with_row_examples, f"{_label(rid)} {b}号艇")
            else:
                out.k_no_row += 1
        for b in absent.get(rid, []):
            if b not in ks:
                out.notk_no_row += 1
                _add_example(out.notk_no_row_examples, f"{_label(rid)} {b}号艇")
    return out


def check_pages(
    data_dir: Path, start: dt.date | None = None, end: dt.date | None = None
) -> PageCheck:
    """照合の数値を作る。表が読めなければ OSError・pyarrow の例外がそのまま出る。"""
    data_dir = Path(data_dir)
    odds_rows = _load(data_dir, "odds_win", start, end)
    before = _load(data_dir, "before_info", start, end)
    results = _load(data_dir, "results", start, end)
    races = _load(data_dir, "races", start, end)
    payouts = _load(data_dir, "payouts", start, end)
    races_by_id = {r["race_id"]: r for r in races}
    pages = _page_weather_by_race(before)
    pc = PageCheck(start, end)
    pc.odds = _check_odds(odds_rows, payouts, results)
    pc.exhibition = _check_exhibition(before, results)
    pc.aligned = _check_aligned(pages, races_by_id)
    pc.proxy = _check_proxy(pages, results, races_by_id)
    pc.absent = _check_absent(odds_rows, results)
    return pc


# ------------------------------------------------------------------ 表示


def _pct(n: int, d: int) -> str:
    return f"{n}/{d}（{n / d * 100:.1f}%）" if d else f"{n}/0"


def format_check(pc: PageCheck) -> list[str]:
    lo = pc.start.isoformat() if pc.start else "最初"
    hi = pc.end.isoformat() if pc.end else "最後"
    lines = [f"照合レポート（{lo} 〜 {hi}。書き出しはしない）"]

    a = pc.odds
    lines += [
        "",
        "(a) 単勝オッズ×100 と単勝払戻",
        f"  オッズのあるレース {a.races}",
        f"  一致 {a.matched}",
        f"  不一致の内訳: 同着 {a.dead_heat} / 返還あり {a.refund} / 説明なし {a.unexplained}",
        f"  払戻なし（単勝の払戻行が無い） {a.no_payout}",
    ]
    lines += [f"    例 {e}" for e in a.examples]

    b = pc.exhibition
    lines += [
        "",
        "(b) 展示タイム（ページと K）",
        f"  ページの艇 {b.boats} / 両方に値あり {b.both}",
        f"  一致 {b.matched} / 不一致 {b.mismatched}",
        f"  ページだけ値あり {b.page_only} / K だけ値あり {b.k_only}"
        f" / results に行なし {b.no_results}",
    ]
    lines += [f"    例 {e}" for e in b.examples]

    c = pc.aligned
    lines += [
        "",
        "(c1) 気象（ページと時点の合う K のレース。風向の換算式の検証）",
        f"  ページのレース {c.page_races} / 比べた {c.compared} / 相手が見つからず比べなかった "
        f"{c.no_counterpart}",
        "  項目ごとの一致: "
        + " / ".join(f"{ITEM_LABEL[i]} {_pct(c.matched[i], c.compared)}" for i in WEATHER_ITEMS),
        f"  4 項目とも一致 {_pct(c.all_matched, c.compared)}",
    ]
    lines += [f"    例 {e}" for e in c.examples]

    p = pc.proxy
    lines += [
        "",
        "(c2) 気象（ページと同じレースの k_proxy。代用値のずれ。式の判定には使わない）",
        f"  ページのレース {p.page_races} / k_proxy を作れず比べなかった {p.no_proxy}",
    ]
    for name in AS_OF_GROUPS:
        g = p.groups[name]
        lines.append(f"  [{name}] レース {g.races}")
        if not g.races:
            continue
        lines.append(
            "    一致率: "
            + " / ".join(f"{ITEM_LABEL[i]} {_pct(g.equal[i], g.races)}" for i in WEATHER_ITEMS)
            + f" / 4 項目とも {_pct(g.all_equal, g.races)}"
        )
        diffs = []
        for item in ("wind_speed", "wave"):
            m = g.mean_diff(item)
            diffs.append(
                f"{ITEM_LABEL[item]} {'なし' if m is None else f'{m:.2f}'}（{g.diff_n[item]} 件）"
            )
        lines.append("    平均絶対差（両方に値のあるものだけ）: " + " / ".join(diffs))

    d = pc.absent
    lines += [
        "",
        "(d) 欠場（results.status=K と odds_win の行の有無。オッズのあるレースだけ）",
        f"  対象レース {d.races}",
        f"  K で odds_win にも行なし（想定どおり） {d.k_no_row} 艇",
        f"  K なのに odds_win に行あり（数値が残る場合） {d.k_with_row} 艇",
    ]
    lines += [f"    例 {e}" for e in d.k_with_row_examples]
    lines.append(f"  K でないのに odds_win に行なし（単勝 0.0＝票数 0 を含む） {d.notk_no_row} 艇")
    lines += [f"    例 {e}" for e in d.notk_no_row_examples]
    return lines


def run_check(cfg: Any, start: dt.date | None = None, end: dt.date | None = None) -> int:
    """照合して表示する。表を読めれば 0、読めなければ 1。"""
    try:
        pc = check_pages(cfg.data_dir, start, end)
    except (OSError, pa.ArrowException, KeyError) as e:
        print(f"照合できない（data/processed の表を読めない・列が足りない）: {e!r}")
        return EXIT_ERRORS
    for line in format_check(pc):
        print(line)
    return EXIT_OK
