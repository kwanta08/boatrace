"""s17 W2: 保存済み features を、生データ（B・K・直前情報ページ）から独立に再計算して照合する。

boatev を import しない。定義は plan §5。使い方:
    python audit_recompute.py <リポジトリのルート>
出力は標準出力のテキスト。選手名と生データの行は出さない（例は race_id・艇番・列名・値だけ）。
"""

# ruff: noqa: E501
# 日本語の出力文字列が多く、ruff は全角を 2 桁で数えるため行長（E501）はこのファイルでは見ない。

from __future__ import annotations

import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import audit_raw as R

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
SAMPLE_TRAIN = [date(2023, 12, 9), date(2024, 6, 30)]
SAMPLE_DAYS = sorted(SAMPLE_TRAIN + SAMPLE_VALID)
SWITCH_DAYS = [date(2023, 12, 9), date(2024, 6, 30), date(2024, 7, 1)]

BASE_COLS = [
    "racer_class",
    "nat_win",
    "nat_2r",
    "loc_win",
    "loc_2r",
    "age",
    "weight",
    "motor_2r",
    "boat_2r",
]
REL_METRICS = [*BASE_COLS, "exhibition_time"]
HIST_COLS = [
    "racer_avg_finish_10",
    "racer_avg_st_10",
    "racer_f_count_1y",
    "racer_boat_win_rate_1y",
    "venue_boat_win_rate_1y",
    "venue_wind_boat_win_rate_1y",
]
SIMPLE_COLS = ["boat", *BASE_COLS, "jcd", "rno", "nighter"]
REL_COLS = [f"{m}_{s}" for m in REL_METRICS for s in ("rank", "diff")]
WEATHER_COLS = ["wind_dir", "wind_speed", "wave"]
ALL_COLS = [*SIMPLE_COLS, "exhibition_time", *REL_COLS, *HIST_COLS, *WEATHER_COLS]
EPS = 1e-9


def out(s: str = "") -> None:
    print(s)


# ------------------------------------------------------------------ 照合の集計


class Stat:
    def __init__(self) -> None:
        self.days: set[date] = set()
        self.rows = 0
        self.match = 0
        self.mismatch = 0
        self.both_null = 0
        self.one_null = 0
        self.causes: Counter = Counter()
        self.examples: list[tuple] = []

    def add(self, d: date, key: str, stored, mine, cause: str) -> bool:
        self.days.add(d)
        self.rows += 1
        if stored is None and mine is None:
            self.both_null += 1
            return True
        if stored is None or mine is None:
            self.one_null += 1
            self._bad(key, stored, mine, cause, "片方だけnull")
            return False
        if isinstance(stored, float) or isinstance(mine, float):
            same = abs(float(stored) - float(mine)) <= EPS
        else:
            same = stored == mine
        if same:
            self.match += 1
            return True
        self.mismatch += 1
        if (
            isinstance(stored, float | int)
            and isinstance(mine, float | int)
            and abs(float(stored) - float(mine)) < 1e-6
        ):
            cause = "表記の違い(丸め)"
        self._bad(key, stored, mine, cause, "不一致")
        return False

    def _bad(self, key, stored, mine, cause, kind) -> None:
        self.causes[(kind, cause)] += 1
        if len(self.examples) < 5:
            self.examples.append((key, stored, mine, kind, cause))


STATS: dict[str, Stat] = defaultdict(Stat)


def eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= EPS


# ------------------------------------------------------------------ 着の表記・ST の表記の分類


def classify_token(tok: str) -> tuple[bool, int | None, str]:
    """(走か, 着順(1-6 か None), 区分)。plan §5 と processed の突き合わせで決めた対応。"""
    if tok.isdigit() and tok != "00":
        return True, int(tok), "完走"
    if tok == "00":
        return True, None, "着なし(00)"
    if tok == "F":
        return True, None, "F"
    if tok[0] == "L":
        return True, None, "L"
    if tok[0] == "S":
        return True, None, "S"
    if tok[0] == "K":
        return False, None, "欠場(K)"
    return True, None, "不明:" + tok


# ------------------------------------------------------------------ K の読み込みと履歴の索引


class KStore:
    def __init__(self) -> None:
        self.days: dict[date, dict] = {}
        self.missing_days: list[date] = []
        self.n_bad_rows = 0
        self.n_bad_races = 0
        self.n_name_mismatch = 0
        self.n_not6 = 0
        self.unknown_tokens: Counter = Counter()
        self.n_races = 0
        self.n_canceled = 0
        self.bad_examples: list = []
        # racer_id -> [(ord, race_id, jcd, rno, boat, token, st_raw)]
        self.racer_runs: dict[int, list[tuple]] = defaultdict(list)
        self.racer_keys: dict[int, list[int]] = {}
        # (jcd, boat) -> ords, cum_win ; (jcd, boat, wind) -> ords, cum_win
        self.vb: dict[tuple, tuple[list[int], list[int]]] = {}
        self.vbw: dict[tuple, tuple[list[int], list[int]]] = {}
        # 当日の同場同艇番の走 (ord, jcd, boat) -> [(rno, win, wind)]
        self.day_vb: dict[tuple, list[tuple]] = defaultdict(list)

    def load(self, lo: date, hi: date) -> None:
        vb_raw: dict[tuple, list[tuple]] = defaultdict(list)
        vbw_raw: dict[tuple, list[tuple]] = defaultdict(list)
        for d in R.daterange(lo, hi):
            k = R.read_k(d)
            self.days[d] = k
            if not k["exists"]:
                self.missing_days.append(d)
                continue
            self.n_bad_rows += len(k["bad_rows"])
            self.n_bad_races += len(k["bad_races"])
            self.n_name_mismatch += k["venue_name_mismatch"]
            self.n_not6 += len(k["races_not_6_boats"])
            if k["bad_rows"] and len(self.bad_examples) < 5:
                self.bad_examples.append((d, k["bad_rows"][:2]))
            o = d.toordinal()
            for rid, race in k["races"].items():
                self.n_races += 1
                if race["canceled"]:
                    self.n_canceled += 1
                    continue
                for b in race["boats"]:
                    run_ok, fin, kind = classify_token(b["finish_raw"])
                    if kind.startswith("不明"):
                        self.unknown_tokens[b["finish_raw"]] += 1
                    if not run_ok:
                        continue
                    win = 1 if b["finish_raw"] == "01" else 0
                    self.racer_runs[b["racer_id"]].append(
                        (
                            o,
                            rid,
                            race["jcd"],
                            race["rno"],
                            b["boat"],
                            b["finish_raw"],
                            b["st_raw"],
                        )
                    )
                    vb_raw[(race["jcd"], b["boat"])].append((o, win))
                    vbw_raw[(race["jcd"], b["boat"], race["wind_dir"])].append((o, win))
                    self.day_vb[(o, race["jcd"], b["boat"])].append(
                        (race["rno"], win, race["wind_dir"])
                    )
        for r, lst in self.racer_runs.items():
            lst.sort(key=lambda x: (x[0], x[1]))
            self.racer_keys[r] = [x[0] for x in lst]
        for raw, dst in ((vb_raw, self.vb), (vbw_raw, self.vbw)):
            for key, lst in raw.items():
                lst.sort()
                ords = [x[0] for x in lst]
                cum = [0]
                for _, w in lst:
                    cum.append(cum[-1] + w)
                dst[key] = (ords, cum)

    @staticmethod
    def _count(table: tuple[list[int], list[int]] | None, lo: int, hi: int) -> tuple[int, int]:
        """(走数, 1着数)。ords は日付の序数（昇順）、cum は 1 着の累積。"""
        if table is None:
            return 0, 0
        ords, cum = table
        i = bisect_left(ords, lo)
        j = bisect_right(ords, hi)
        return j - i, cum[j] - cum[i]

    # --- 選手の履歴
    def racer_window(self, rid: int, lo: int, hi: int, before: str | None = None) -> list[tuple]:
        """ord が lo..hi の走（(ord, race_id) 昇順）。before を渡すと key < (hi, before) まで。"""
        lst = self.racer_runs.get(rid, [])
        keys = self.racer_keys.get(rid, [])
        i = bisect_left(keys, lo)
        j = bisect_right(keys, hi)
        sub = lst[i:j]
        if before is not None:
            sub = [x for x in sub if not (x[0] == hi and x[1] >= before)]
        return sub

    @staticmethod
    def racer_feats(runs: list[tuple], boat: int) -> dict:
        if not runs:
            return {
                "racer_avg_finish_10": None,
                "racer_avg_st_10": None,
                "racer_f_count_1y": None,
                "racer_boat_win_rate_1y": None,
            }
        last = runs[-10:]
        fins = []
        for r in last:
            _, fin, _ = classify_token(r[5])
            fins.append(fin if fin is not None else 6)
        sts = []
        for r in last:
            if r[5] == "F" or r[5][0] == "L":
                continue
            v = R.k_st_value(r[6])
            if v is not None:
                sts.append(v)
        f_count = sum(1 for r in runs if r[5] == "F")
        same = [r for r in runs if r[4] == boat]
        wr = (sum(1 for r in same if r[5] == "01") / len(same)) if same else None
        return {
            "racer_avg_finish_10": sum(fins) / len(fins),
            "racer_avg_st_10": (sum(sts) / len(sts)) if sts else None,
            "racer_f_count_1y": float(f_count),
            "racer_boat_win_rate_1y": wr,
        }

    # --- 場の特性
    def venue_feats(
        self, jcd: str, boat: int, wind, lo: int, hi: int, today: tuple[int, int] | None
    ) -> dict:
        """lo..hi（日付の序数）。today=(D の序数, rno) なら、その日の rno 未満の走を足す。"""
        n, w = self._count(self.vb.get((jcd, boat)), lo, hi)
        if wind is None:
            nw, ww = 0, 0
        else:
            nw, ww = self._count(self.vbw.get((jcd, boat, wind)), lo, hi)
        if today is not None:
            od, rno = today
            for r, win, wd in self.day_vb.get((od, jcd, boat), []):
                if r < rno:
                    n += 1
                    w += win
                    if wind is not None and wd == wind:
                        nw += 1
                        ww += win
        return {
            "venue_boat_win_rate_1y": (w / n) if n else None,
            "venue_wind_boat_win_rate_1y": (ww / nw) if (wind is not None and nw) else None,
        }


# ------------------------------------------------------------------ ページの風向画像の対応


COMPASS_TEXT = ["北", "北東", "東", "南東", "南", "南西", "西", "北西"]


def _wind_pairs(days: list[date], ks: KStore) -> list[tuple[int, str, int, int]]:
    """(日の番号, 場, 画像番号, 向き(北0…北西7))。時点が NR時点 のページと、生 K の N レースの風向の組。"""
    pairs = []
    for i, d in enumerate(days):
        kday = ks.days[d]
        for jcd, rno in R.list_pages(d):
            p = R.read_beforeinfo(d, jcd, rno)
            if not p.get("exists") or p["asof_kind"] != "N" or p["wind_img"] in (None, 17):
                continue
            kr = kday["races"].get(f"{d.strftime('%Y%m%d')}{jcd}{p['asof_n']:02d}")
            if kr is None or kr["canceled"] or kr["wind_dir_text"] not in COMPASS_TEXT:
                continue
            pairs.append((i, jcd, p["wind_img"], COMPASS_TEXT.index(kr["wind_dir_text"])))
    return pairs


def _fit_offsets(pairs) -> tuple[dict, Counter, Counter, dict]:
    votes: dict[str, Counter] = defaultdict(Counter)
    n_pairs: Counter = Counter()
    for _, jcd, img, c in pairs:
        votes[jcd][(img - 2 * c) % 16] += 1
        n_pairs[jcd] += 1
    offset = {j: v.most_common(1)[0][0] for j, v in votes.items()}
    conflicts = {j: n_pairs[j] - votes[j][offset[j]] for j in votes}
    return offset, n_pairs, conflicts, votes


def build_wind_img_map(days: list[date], ks: KStore) -> dict:
    """ページの風向画像番号 is-windN → 風向。

    画像は場ごとに向きが回転している（16 方向の画像で、場の水面の向きに依存）。
    生データだけから、時点が NR時点 のページの風向画像と、生 K の N レースの風向の組を使い、
    場ごとに「画像番号 = 向き×2 + オフセット（16 を法とする）」の形で当てはめる。無風は is-wind17。
    あわせて、サンプル日を偶数番・奇数番に分けた交差確認（片方で当てはめ、もう片方で試す）を行う。
    """
    pairs = _wind_pairs(days, ks)
    offset, n_pairs, conflicts, votes = _fit_offsets(pairs)
    hold = Counter()
    for fit_parity in (0, 1):
        off_h, _, _, _ = _fit_offsets([x for x in pairs if x[0] % 2 == fit_parity])
        for i, jcd, img, c in pairs:
            if i % 2 == fit_parity:
                continue
            o = off_h.get(jcd)
            if o is None or (img - o) % 2:
                hold["当てはめ側に場の対応なし"] += 1
            elif ((img - o) // 2) % 8 == c:
                hold["一致"] += 1
            else:
                hold["不一致"] += 1
    return {
        "offset": offset,
        "conflicts": conflicts,
        "pairs": n_pairs,
        "votes": votes,
        "holdout": hold,
        "n_pairs_total": len(pairs),
    }


def wind_code(img_map: dict, jcd: str, img: int | None) -> int | None:
    """ページの風向画像 → 風向の整数（0 無風 / 1 北 ... 8 北西）。対応が決まらなければ None。"""
    if img is None:
        return None
    if img == 17:
        return 0
    o = img_map["offset"].get(jcd)
    if o is None or (img - o) % 2:
        return None
    return ((img - o) // 2) % 8 + 1


# ------------------------------------------------------------------ メイン


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    R.set_root(root)
    out("# s17 W2 独立再計算と照合 (audit_recompute.py)")
    out(
        f"サンプル {len(SAMPLE_DAYS)} 日: valid {len(SAMPLE_VALID)} 日 + train {len(SAMPLE_TRAIN)} 日"
    )
    out("  valid: " + ", ".join(d.isoformat() for d in SAMPLE_VALID))
    out("  train: " + ", ".join(d.isoformat() for d in SAMPLE_TRAIN))
    out(f"日付の番人 TEST_START = {R.TEST_START}（以降のファイルを開こうとしたら例外）")
    out()

    # ---- 先に生データを読む
    lo = min(SAMPLE_DAYS) - timedelta(days=366)
    hi = max(SAMPLE_DAYS)
    ks = KStore()
    ks.load(lo, hi)

    img_code = build_wind_img_map(SAMPLE_DAYS, ks)

    # ---- 冒頭: 表記の対応
    section_notation(ks, img_code)

    # ---- K 読み取りの集計
    out("## K の読み取り集計（履歴の窓 D-366〜D の全日）")
    out(
        f"  読んだ日 {len(ks.days)} 日 / ファイル無し {len(ks.missing_days)} 日 "
        f"/ レース {ks.n_races}（中止 {ks.n_canceled}）"
    )
    out(
        f"  パースできなかった艇の行 {ks.n_bad_rows} / 見出しの異常 {ks.n_bad_races} "
        f"/ 6 艇でないレース {ks.n_not6} / 場名と場コードの不一致 {ks.n_name_mismatch}"
    )
    out(
        f"  classify_token が知らない着の表記: {sum(ks.unknown_tokens.values())} 件"
        + (f" {dict(ks.unknown_tokens)}" if ks.unknown_tokens else "")
    )
    if ks.missing_days:
        out("  ファイル無しの日(最大5): " + ", ".join(d.isoformat() for d in ks.missing_days[:5]))
    for d, rows in ks.bad_examples:
        out(f"  例 {d}: {rows}")
    out()

    day_summ: list[str] = []
    race_info: dict[str, dict] = {}
    per_day: dict[date, dict] = {}
    for d in SAMPLE_DAYS:
        per_day[d] = process_day(d, ks, img_code, race_info)
        day_summ.append(per_day[d]["summary"])

    out("## 日ごとの読み取りと結合")
    for s in day_summ:
        out("  " + s)
    out()

    section_r1_r2_r3(per_day)
    section_r4(per_day)
    section_r5(per_day)
    section_r6(per_day)
    section_r7(per_day)
    section_r8()

    out()
    out("## 開いたファイルの日付の最大値（種類別）")
    mx = R.max_opened()
    cn = R.open_counts()
    for kind in sorted(mx):
        out(f"  {kind}: 最大 {mx[kind].isoformat()}（開いた回数 {cn[kind]}）")
    over = [k for k, v in mx.items() if v >= R.TEST_START]
    out(f"  テスト期間（{R.TEST_START} 以降）のファイル: " + ("あり" if over else "開いていない"))
    return 0


# ------------------------------------------------------------------ 冒頭の表記の対応


def section_notation(ks: KStore, img_map: dict) -> None:
    out("## 決めた着の表記の対応（生 K の表記と data/processed/results の値を見比べて決めた）")
    cross: dict[str, Counter] = defaultdict(Counter)
    st_chk = Counter()
    ex_chk = Counter()
    for d in SAMPLE_DAYS:
        res = {(r["race_id"], r["boat"]): r for r in R.read_processed("results", d)}
        for rid, race in ks.days[d]["races"].items():
            for b in race["boats"]:
                r = res.get((rid, b["boat"]))
                tok = b["finish_raw"]
                if r is None:
                    cross[tok]["processed に行なし"] += 1
                    continue
                cross[tok][(r["finish"], r["status"], r["status_code"])] += 1
                v = R.k_st_value(b["st_raw"])
                if b["st_raw"].startswith("F") and r["st"] is not None:
                    try:
                        fv = -float(b["st_raw"][1:])
                    except ValueError:
                        fv = None
                    st_chk[
                        "F表記=負のST"
                        if fv is not None and abs(fv - r["st"]) < 1e-9
                        else "F表記不一致"
                    ] += 1
                elif v is not None:
                    st_chk[
                        "数値ST一致"
                        if r["st"] is not None and abs(v - r["st"]) < 1e-9
                        else "数値ST不一致"
                    ] += 1
                else:
                    st_chk[
                        "ST非数値→processed None"
                        if r["st"] is None
                        else "ST非数値だが processed に値"
                    ] += 1
                ev = R.k_ex_value(b["ex_raw"])
                ex_chk[
                    "展示一致"
                    if (ev is None and r["exhibition_time"] is None)
                    or (
                        ev is not None
                        and r["exhibition_time"] is not None
                        and abs(ev - r["exhibition_time"]) < 1e-9
                    )
                    else "展示不一致"
                ] += 1
    out("  生 K の着の表記 → processed (finish, status, status_code) の件数（サンプル 14 日）")
    for tok in sorted(cross):
        out(f"    {tok!r:6} → " + ", ".join(f"{k}:{v}" for k, v in cross[tok].most_common(4)))
    out("  採用した対応:")
    out("    01〜06 → 完走の着順 1〜6（走に数える。01 を 1 着、同着は各艇の表記 01 で両方 1 着）")
    out(
        "    F → フライング（走に数える。着順の無い走なので平均着順では 6。F の数に数える。ST 表記 F0.xx は数値でない）"
    )
    out("    L0・L1 → 出遅れ（走に数える。着順の無い走＝6。ST は数値でない）")
    out(
        "    S0・S1・S2 → 失格・転覆など（走に数える。着順の無い走＝6。ST は数値なので平均 ST に入れる）"
    )
    out("    K0・K1 → 欠場（走に数えない。展示タイムも null）")
    out(
        "    00 → 着の無い走（processed は finish・status とも None）。走に数える。着順の無い走＝6。ST は数値"
    )
    out(
        "  ST の表記の確認（processed の値との一致）: "
        + ", ".join(f"{k}:{v}" for k, v in sorted(st_chk.items()))
    )
    out(
        "  展示タイムの表記（'K .' や空欄は None）の確認: "
        + ", ".join(f"{k}:{v}" for k, v in sorted(ex_chk.items()))
    )
    out(
        "  ページの風向画像 is-windN → 風向（生データの NR時点のページと生 K の N レースの風向の組から当てはめた）"
    )
    out(
        "    画像は場ごとに回転している。場ごとに 画像番号 = 2×向き(北0 北東1 東2 … 北西7) + オフセット(mod 16)"
    )
    out("    で当てはめた（無風は is-wind17）。場ごとのオフセットと、当てはまらなかったページ数:")
    for j in sorted(img_map["offset"]):
        out(
            f"      場{j}: オフセット {img_map['offset'][j]:>2}  当てはめに使ったページ {img_map['pairs'][j]:>4}"
            f"  当てはまらない {img_map['conflicts'][j]}"
        )
    out(f"    当てはまらないページの合計 {sum(img_map['conflicts'].values())}")
    out(f"    当てはめに使った組 {img_map['n_pairs_total']}")
    out(
        "    注: 「NR時点のページと K の N レースの風向一致」は、オフセットを当てはめたのと同じ組で"
        "数えているので、風向の独立の根拠は次の交差確認（当てはめに使っていない日の組）"
    )
    out(
        "    交差確認（サンプル日を偶数番・奇数番に分け、片方で当てはめてもう片方で試す）: "
        + ", ".join(f"{k}={v}" for k, v in img_map["holdout"].items())
    )
    out(
        "  風向の整数: 無風=0 北=1 北東=2 東=3 南東=4 南=5 南西=6 西=7 北西=8 / 級別 B2=1 B1=2 A2=3 A1=4"
    )
    out(
        "  ページの欠場の表記: tbody の class に is-miss（または本文に「欠場」）。展示・チルト・プロペラが空欄の行も数える"
    )
    out()


# ------------------------------------------------------------------ 日ごとの処理


def wx_mine(rid, jcd, rno, kday, page, close_hm, img_code, skip_empty=False):
    """plan §5 の気象の選び方。 (src, dir, speed, wave, page_cond) を返す。

    既定は §5 どおり（時点の条件を満たすページがあれば、気象欄が空でも page を選ぶ）。
    skip_empty=True は参考用で、気象欄が空のページを飛ばして k_prev へ進む。
    """
    cond = None
    if page.get("exists"):
        ok = False
        if page["asof_kind"] == "N":
            ok = page["asof_n"] < rno
            cond = ("N", ok)
        elif page["asof_kind"] == "T":
            ok = close_hm is not None and page["asof_hm"] <= close_hm
            cond = ("T", ok)
        else:
            cond = ("?", False)
        empty = page["wind_img"] is None and page["wind_speed"] is None and page["wave"] is None
        cond = (cond[0], ok, empty)
        if ok and not (skip_empty and empty):
            code = wind_code(img_code, jcd, page["wind_img"])
            return "page", code, page["wind_speed"], page["wave"], cond
    # k_prev
    best = None
    for r2 in kday["races"].values():
        if (
            r2["jcd"] == jcd
            and r2["rno"] < rno
            and not r2["canceled"]
            and r2["wind_speed"] is not None
        ):
            if best is None or r2["rno"] > best["rno"]:
                best = r2
    if best is not None:
        return "k_prev", best["wind_dir"], best["wind_speed"], best["wave"], cond
    own = kday["races"].get(rid)
    if own is not None and not own["canceled"] and own["wind_speed"] is not None:
        return "k_self", own["wind_dir"], own["wind_speed"], own["wave"], cond
    return None, None, None, None, cond


def process_day(d: date, ks: KStore, img_code: dict, race_info: dict) -> dict:
    b = R.read_b(d)
    kday = ks.days[d]
    stored = R.read_processed("features", d)
    pages: dict[tuple[str, int], dict] = {}
    for jcd, rno in R.list_pages(d):
        pages[(jcd, rno)] = R.read_beforeinfo(d, jcd, rno)
    n_page_bad = sum(
        1 for p in pages.values() if p.get("exists") and (len(p["boats"]) != 6 or p["bad_tbody"])
    )

    # nighter
    max_close: dict[str, tuple[int, int]] = {}
    for race in b["races"].values():
        j = race["jcd"]
        if j not in max_close or race["close_hm"] > max_close[j]:
            max_close[j] = race["close_hm"]

    st_rows = defaultdict(dict)
    for r in stored:
        st_rows[r["race_id"]][r["boat"]] = r
    n_stored = len(stored)
    n_join = 0
    n_b_only = 0
    n_st_only = 0
    for rid, race in b["races"].items():
        for bb in race["boats"]:
            if bb["boat"] in st_rows.get(rid, {}):
                n_join += 1
            else:
                n_b_only += 1
    for rid, rows in st_rows.items():
        for bt in rows:
            race = b["races"].get(rid)
            if race is None or bt not in [x["boat"] for x in race["boats"]]:
                n_st_only += 1

    summary = (
        f"{d} (B レース {len(b['races'])} / B 読めない行 {len(b['bad_rows'])} / B 固定幅外 {b['n_fallback_rows']} "
        f"/ B 6 艇でない {len(b['races_not_6_boats'])}; features 行 {n_stored}, 結合 {n_join}, "
        f"B のみ {n_b_only}, features のみ {n_st_only}; ページ {len(pages)} 件 (6 艇でない {n_page_bad}))"
    )
    return {
        "date": d,
        "b": b,
        "k": kday,
        "ks": ks,
        "stored": st_rows,
        "pages": pages,
        "max_close": max_close,
        "img_code": img_code,
        "bi_races": {r["race_id"] for r in R.read_processed("before_info", d)},
        "summary": summary,
    }


# ------------------------------------------------------------------ 行ごとの再計算（R1〜R3, R4）

R4: dict[tuple[str, str], Counter] = defaultdict(Counter)


def rank_of(values: list, v, smaller_better: bool) -> int:
    if smaller_better:
        return 1 + sum(1 for x in values if x < v - EPS)
    return 1 + sum(1 for x in values if x > v + EPS)


def my_ex(per_day_d: dict, race, bb, srow) -> tuple[float | None, str]:
    """保存値の before_source に従って、生データから展示タイムを読む。"""
    src = srow.get("before_source") if srow else None
    if src == "page":
        p = per_day_d["pages"].get((race["jcd"], race["rno"]))
        if p and p.get("exists"):
            bt = p["boats"].get(bb["boat"])
            return (bt["ex"] if bt else None), "page"
        return None, "page_missing"
    if src == "k_proxy":
        kr = per_day_d["k"]["races"].get(race["race_id"])
        if kr:
            for x in kr["boats"]:
                if x["boat"] == bb["boat"]:
                    return R.k_ex_value(x["ex_raw"]), "k_proxy"
        return None, "k_missing"
    return None, "none"


def section_r1_r2_r3(per_day: dict[date, dict]) -> None:
    for d, pd in per_day.items():
        b, kday, ks = pd["b"], pd["k"], pd["ks"]
        od = d.toordinal()
        for rid, race in b["races"].items():
            srows = pd["stored"].get(rid, {})
            kr = kday["races"].get(rid)
            canceled = bool(kr and kr["canceled"]) or kr is None
            kboat = {x["boat"]: x for x in kr["boats"]} if kr else {}
            boats = sorted(race["boats"], key=lambda x: x["boat"])
            jcd, rno = race["jcd"], race["rno"]
            mc = pd["max_close"].get(jcd)
            nighter = None if mc is None else (1 if mc >= (18, 0) else 0)
            wsrc, wdir, wspd, wwave, _cond = wx_mine(
                rid,
                jcd,
                rno,
                kday,
                pd["pages"].get((jcd, rno), {"exists": False}),
                race["close_hm"],
                pd["img_code"],
            )

            # 基本値と展示
            vals: dict[str, dict[int, float | None]] = {m: {} for m in REL_METRICS}
            ex_info: dict[int, tuple] = {}
            for bb in boats:
                srow = srows.get(bb["boat"])
                for m in BASE_COLS:
                    vals[m][bb["boat"]] = (
                        float(R.CLASS_CODE[bb["class"]]) if m == "racer_class" else float(bb[m])
                    )
                ev, esrc = my_ex(pd, race, bb, srow)
                vals["exhibition_time"][bb["boat"]] = ev
                ex_info[bb["boat"]] = (ev, esrc)

            # 入力の不一致由来の判定のため、まず基本値の一致を調べる
            base_bad: dict[str, bool] = {m: False for m in REL_METRICS}
            for bb in boats:
                srow = srows.get(bb["boat"])
                if not srow:
                    continue
                for m in REL_METRICS:
                    if not eq(srow.get(m), vals[m][bb["boat"]]):
                        base_bad[m] = True

            for bb in boats:
                bt = bb["boat"]
                srow = srows.get(bt)
                if srow is None:
                    continue
                key = f"{rid}/{bt}"
                absent = bool(kboat.get(bt) and kboat[bt]["finish_raw"][0] == "K")
                ctx_cause = "中止" if canceled else ("欠場" if absent else "その他")

                S = STATS
                S["boat"].add(d, key, srow["boat"], bt, ctx_cause)
                for m in BASE_COLS:
                    S[m].add(d, key, srow[m], vals[m][bt], ctx_cause)
                S["jcd"].add(d, key, srow["jcd"], int(jcd), ctx_cause)
                S["rno"].add(d, key, srow["rno"], rno, ctx_cause)
                S["nighter"].add(d, key, srow["nighter"], nighter, ctx_cause)

                # R2: レース内相対値
                for m in REL_METRICS:
                    xs = [v for v in vals[m].values() if v is not None]
                    v = vals[m][bt]
                    smaller = m == "exhibition_time"
                    if v is None or not xs:
                        mr, md = None, None
                    else:
                        mr = rank_of(xs, v, smaller)
                        md = v - sum(xs) / len(xs)
                    cause = "入力列の不一致由来" if base_bad[m] else ctx_cause
                    S[f"{m}_rank"].add(d, key, srow[f"{m}_rank"], mr, cause)
                    S[f"{m}_diff"].add(d, key, srow[f"{m}_diff"], md, cause)

                # 展示 (R5 の集計もここで)
                ev, esrc = ex_info[bt]
                ecause = ctx_cause
                if esrc.endswith("missing"):
                    ecause = "元データ無し"
                S["exhibition_time"].add(d, key, srow["exhibition_time"], ev, ecause)

                # R3/R4: 履歴
                rid_r = bb["racer_id"]
                wnow = wdir
                lo0, hi0 = od - 365, od - 1
                c0r = ks.racer_window(rid_r, lo0, hi0)
                c1r = ks.racer_window(rid_r, lo0, od, before=rid)
                c2r = ks.racer_window(rid_r, lo0, od)
                c3r = ks.racer_window(rid_r, od - 366, od - 2)
                cands = {
                    "C0": (ks.racer_feats(c0r, bt), ks.venue_feats(jcd, bt, wnow, lo0, hi0, None)),
                    "C1": (
                        ks.racer_feats(c1r, bt),
                        ks.venue_feats(jcd, bt, wnow, lo0, hi0, (od, rno)),
                    ),
                    "C2": (ks.racer_feats(c2r, bt), ks.venue_feats(jcd, bt, wnow, lo0, od, None)),
                    "C3": (
                        ks.racer_feats(c3r, bt),
                        ks.venue_feats(jcd, bt, wnow, od - 366, od - 2, None),
                    ),
                }
                merged = {c: {**a, **v} for c, (a, v) in cands.items()}
                # 保存された wind_dir で場×風向を作った場合（風向の差由来の切り分け）
                alt_wind = None
                if srow["wind_dir"] is not None:
                    alt_wind = ks.venue_feats(jcd, bt, int(srow["wind_dir"]), lo0, hi0, None)[
                        "venue_wind_boat_win_rate_1y"
                    ]
                for col in HIST_COLS:
                    cause = ctx_cause
                    mine = merged["C0"][col]
                    if (
                        col == "venue_wind_boat_win_rate_1y"
                        and not eq(srow[col], mine)
                        and eq(srow[col], alt_wind)
                    ):
                        cause = "風向の差由来"
                        if _cond and _cond[1] and _cond[2]:
                            cause = "ページの気象欄が空（風向が null のため）"
                    S[col].add(d, key, srow[col], mine, cause)
                    for c in ("C1", "C2", "C3"):
                        cv = merged[c][col]
                        if eq(cv, mine):
                            continue
                        R4[(col, c)]["distinguishable"] += 1
                        st_ = srow[col]
                        if eq(st_, mine):
                            R4[(col, c)]["stored==C0"] += 1
                        elif eq(st_, cv):
                            R4[(col, c)]["stored==candidate"] += 1
                        else:
                            R4[(col, c)]["neither"] += 1
                    R4[(col, "all")]["rows"] += 1

            # R7（気象）
            for bb in boats:
                srow = srows.get(bb["boat"])
                if srow is None:
                    continue
                key = f"{rid}/{bb['boat']}"
                cause = "中止" if canceled else "その他"
                if srow["weather_src"] != wsrc:
                    cause = "出典の選択の違い"
                    if _cond and _cond[1] and _cond[2]:
                        kind_lbl = "NR時点" if _cond[0] == "N" else "HH:MM現在"
                        cause = (
                            f"ページの気象欄が空（{kind_lbl}・保存の出典={srow['weather_src']}）"
                        )
                STATS["wind_dir"].add(d, key, srow["wind_dir"], wdir, cause)
                STATS["wind_speed"].add(d, key, srow["wind_speed"], wspd, cause)
                STATS["wave"].add(d, key, srow["wave"], wwave, cause)


# ------------------------------------------------------------------ 出力 R4〜R8


def section_r4(per_day: dict[date, dict]) -> None:
    out("## R4 窓の候補との区別（R3 の 6 列）")
    out(
        "  C0 = D-365〜D-1（正）/ C1 = C0 + 当日 D の rno が小さいレース（選手の列は同じ選手、場の列は同じ場・艇番）"
    )
    out("  C2 = D-365〜D（当日全部）/ C3 = D-366〜D-2（1 日ずれ）")
    out("  区別できる行 = 候補の値が C0 の値と違う行（null と値も違いに数える）")
    out(
        "  注: venue_wind_boat_win_rate_1y は、ページの気象欄が空の 132 行で風向が null になり、"
        "C0〜C3 とも null なので区別できる行に入らない"
    )
    for col in HIST_COLS:
        tot = R4[(col, "all")]["rows"]
        out(f"  [{col}] 行数 {tot}")
        for c in ("C1", "C2", "C3"):
            x = R4[(col, c)]
            n = x["distinguishable"]
            out(
                f"    {c}: 区別できる行 {n:>6}  保存値==C0 {x['stored==C0']:>6}  "
                f"保存値==候補 {x['stored==candidate']:>6}  どちらでもない {x['neither']:>6}"
            )
    out()


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.2f}%" if b else "n/a"


def section_r5(per_day: dict[date, dict]) -> None:
    out("## R5 exhibition_time の出典と照合")
    agg: dict[str, Counter] = defaultdict(Counter)
    ctrl: dict[tuple[str, str], Counter] = defaultdict(Counter)
    daily: dict[tuple[date, str], Counter] = defaultdict(Counter)
    none_why: Counter = Counter()
    for d, pd in per_day.items():
        kday = pd["k"]
        for rid, rows in pd["stored"].items():
            race = pd["b"]["races"].get(rid)
            if race is None:
                continue
            jcd, rno = race["jcd"], race["rno"]
            kmap = {}
            for off in (-1, 0, 1):
                kr = kday["races"].get(f"{d.strftime('%Y%m%d')}{jcd}{rno + off:02d}")
                kmap[off] = (
                    {x["boat"]: R.k_ex_value(x["ex_raw"]) for x in kr["boats"]} if kr else None
                )
            page = pd["pages"].get((jcd, rno))
            for bt, srow in rows.items():
                src = srow["before_source"] or "null"
                st_v = srow["exhibition_time"]
                # 出典どおりの値
                if src == "page":
                    own = None
                    if page and page.get("exists") and bt in page["boats"]:
                        own = page["boats"][bt]["ex"]
                elif src == "k_proxy":
                    own = kmap[0].get(bt) if kmap[0] else None
                else:
                    own = None
                for tgt in (agg[src], daily[(d, src)]):
                    tgt["rows"] += 1
                    if st_v is None and own is None:
                        tgt["both_null"] += 1
                    elif st_v is None or own is None:
                        tgt["one_null"] += 1
                    elif abs(st_v - own) <= EPS:
                        tgt["match"] += 1
                    else:
                        tgt["mismatch"] += 1
                # 対照（保存値が非 null の行のみ）
                if st_v is not None and src in ("page", "k_proxy"):
                    for name, m in (
                        ("K 当該レース", kmap[0]),
                        ("K R-1", kmap[-1]),
                        ("K R+1", kmap[1]),
                    ):
                        c = ctrl[(src, name)]
                        if m is None or m.get(bt) is None:
                            c["比較不能"] += 1
                            if name == "K 当該レース":
                                kr0 = kday["races"].get(rid)
                                why = "K でレース中止" if kr0 and kr0["canceled"] else "その他"
                                none_why[(src, why)] += 1
                        elif abs(m[bt] - st_v) <= EPS:
                            c["一致"] += 1
                        else:
                            c["不一致"] += 1
    out("  出典どおりの値（page → 当該レースの HTML、k_proxy → 当該レースの生 K）との照合")
    for src in ("page", "k_proxy", "null"):
        a = agg[src]
        out(
            f"    before_source={src}: 行 {a['rows']} 一致 {a['match']} 不一致 {a['mismatch']} "
            f"両方null {a['both_null']} 片方だけnull {a['one_null']}"
        )
    out("  対照: 保存値（非 null）と K の展示タイムの一致率（比較できた行に対する率）")
    for src in ("page", "k_proxy"):
        for name in ("K 当該レース", "K R-1", "K R+1"):
            c = ctrl[(src, name)]
            n = c["一致"] + c["不一致"]
            out(
                f"    {src:8} vs {name:8}: 一致 {c['一致']} / 比較できた {n} = {pct(c['一致'], n)}"
                f"（比較不能 {c['比較不能']}）"
            )
    out(
        "  「K 当該レース」で比較不能だった行の内訳（保存値は非 null）: "
        + (", ".join(f"{a}/{b}={n}" for (a, b), n in sorted(none_why.items())) or "なし")
        + "（K でレース中止でも展示は実施済みで、ページに展示タイムが残る）"
    )
    out("  出典の切り替わり（日別）")
    for d in SWITCH_DAYS:
        for src in ("page", "k_proxy", "null"):
            a = daily[(d, src)]
            if a["rows"]:
                out(
                    f"    {d} {src:8}: 行 {a['rows']} 一致 {a['match']} 不一致 {a['mismatch']} "
                    f"両方null {a['both_null']} 片方だけnull {a['one_null']}"
                )
    out("  サンプル全日の出典別の行数（日別）")
    for d in SAMPLE_DAYS:
        out(
            f"    {d}: "
            + ", ".join(f"{s}={daily[(d, s)]['rows']}" for s in ("page", "k_proxy", "null"))
        )
    out()


def section_r6(per_day: dict[date, dict]) -> None:
    out("## R6 exhibition_time が null の行の内訳（保存値が null の行を排他的に分類）")
    out("  優先順: レース中止 → K の着が欠場 → ページに欠場の表記 → before_source が null → その他")
    cat = Counter()
    flags = Counter()
    others: list[str] = []
    nonnull_absent = 0
    src_null_page_has = 0
    total_null = 0
    for pd in per_day.values():
        kday = pd["k"]
        for rid, rows in pd["stored"].items():
            race = pd["b"]["races"].get(rid)
            kr = kday["races"].get(rid)
            for bt, srow in rows.items():
                kb = None
                if kr:
                    for x in kr["boats"]:
                        if x["boat"] == bt:
                            kb = x
                is_k_absent = bool(kb and kb["finish_raw"][0] == "K")
                if srow["exhibition_time"] is not None:
                    if is_k_absent:
                        nonnull_absent += 1
                    continue
                total_null += 1
                canceled = kr is None or kr["canceled"] or not kr["boats"]
                page = pd["pages"].get((race["jcd"], race["rno"])) if race else None
                pb = page["boats"].get(bt) if page and page.get("exists") else None
                page_absent = bool(
                    pb and (pb["tbody_extra_class"] != "" or pb["absent_text"] or pb["blank_row"])
                )
                src_null = srow["before_source"] is None
                for name, f in (
                    ("レース中止", canceled),
                    ("K の着が欠場", is_k_absent),
                    ("ページに欠場の表記", page_absent),
                    ("before_source が null", src_null),
                ):
                    if f:
                        flags[name] += 1
                if src_null and pb is not None and pb["ex"] is not None:
                    src_null_page_has += 1
                if canceled:
                    cat["レース中止（K に結果なし）"] += 1
                elif is_k_absent:
                    cat["K の着の表記が欠場（K）"] += 1
                elif page_absent:
                    cat["ページに欠場の表記"] += 1
                elif src_null:
                    cat["before_source が null"] += 1
                else:
                    cat["その他"] += 1
                    if len(others) < 10:
                        others.append(
                            f"{rid}/{bt} src={srow['before_source']} k_token={kb['finish_raw'] if kb else None}"
                        )
    out(f"  null の行 {total_null}")
    for name in (
        "K の着の表記が欠場（K）",
        "ページに欠場の表記",
        "レース中止（K に結果なし）",
        "before_source が null",
        "その他",
    ):
        out(f"    {name}: {cat[name]}")
    out("  （重なりを含む各条件の該当行数）" + ", ".join(f"{k}={v}" for k, v in flags.items()))
    out(f"  K が欠場なのに保存値が非 null の行: {nonnull_absent}")
    out(f"  before_source が null なのにページに展示タイムがある行: {src_null_page_has}")
    if others:
        out("  「その他」の例（最大 10）:")
        for e in others:
            out("    " + e)
    out()


def section_r7(per_day: dict[date, dict]) -> None:
    out("## R7 気象 3 列（wind_dir・wind_speed・wave）")
    out("  保存された weather_src ごとの行数と、出典の値との一致（3 列すべて一致を 1 行と数える）")
    src_rows: Counter = Counter()
    full_match: Counter = Counter()
    mism: dict[str, list] = defaultdict(list)
    my_vs_stored: Counter = Counter()
    page_cond: Counter = Counter()
    empty_rows: Counter = Counter()
    src_diff: list[str] = []
    src_diff_cnt: Counter = Counter()
    bi_cnt: Counter = Counter()
    kself_by_rno: Counter = Counter()
    kself_reason: Counter = Counter()
    ctrl_own: dict[str, Counter] = defaultdict(Counter)
    for pd in per_day.values():
        kday = pd["k"]
        for rid, rows in pd["stored"].items():
            race = pd["b"]["races"].get(rid)
            if race is None:
                continue
            jcd, rno = race["jcd"], race["rno"]
            page = pd["pages"].get((jcd, rno), {"exists": False})
            msrc, mdir, mspd, mwave, cond = wx_mine(
                rid, jcd, rno, kday, page, race["close_hm"], pd["img_code"]
            )
            kown = kday["races"].get(rid)
            for bt, srow in rows.items():
                s = srow["weather_src"] or "null"
                src_rows[s] += 1
                my_vs_stored[(s, msrc or "null")] += 1
                st3 = (srow["wind_dir"], srow["wind_speed"], srow["wave"])
                my3 = (mdir, mspd, mwave)
                ok = all(eq(a, b) for a, b in zip(st3, my3, strict=True))
                empty_page = bool(cond and cond[1] and cond[2])
                if s != (msrc or "null"):
                    if empty_page:
                        kind_lbl = "NR時点" if cond[0] == "N" else "HH:MM現在"
                        lbl = f"ページの気象欄が空（{kind_lbl}・保存の出典={s}）"
                    elif kown and kown["canceled"]:
                        lbl = "中止のレース（ページの気象欄あり）・" + (
                            "値は一致" if ok else "値は不一致"
                        )
                        has_bi = rid in pd["bi_races"]
                        bi_cnt["before_info に行あり" if has_bi else "before_info に行なし"] += 1
                    else:
                        lbl = "その他"
                    src_diff_cnt[lbl] += 1
                if s != (msrc or "null") and bt == min(rows) and len(src_diff) < 5:
                    src_diff.append(
                        f"{rid} 保存の出典={s} 再計算の出典={msrc} ページの時点={page.get('asof_raw')}"
                        f" 条件={cond} 保存値={(srow['wind_dir'], srow['wind_speed'], srow['wave'])}"
                        f" 再計算値={(mdir, mspd, mwave)}"
                    )
                # 出典ごとの照合は「保存された出典で選んだ値」に対して行う
                if s == msrc:
                    full_match[s] += int(ok)
                    if not ok and len(mism[s]) < 5:
                        mism[s].append((rid, bt, st3, my3))
                if cond and cond[1] and cond[2]:
                    empty_rows[("NR時点" if cond[0] == "N" else "HH:MM現在", s)] += 1
                if s == "page" and page.get("exists"):
                    page_cond[("page行", page["asof_kind"], bool(cond and cond[1]))] += 1
                if s == "k_self":
                    kself_by_rno[rno] += 1
                    if msrc == "k_self":
                        kself_reason["規則どおり（rno 1 または先行 K 気象なし）"] += 1
                    elif empty_page and msrc == "page":
                        kself_reason["気象欄が空のページで §5 なら page になる"] += 1
                    else:
                        kself_reason["その他"] += 1
                if s in ("page", "k_prev", "k_self") and kown and not kown["canceled"]:
                    own3 = (kown["wind_dir"], kown["wind_speed"], kown["wave"])
                    same = all(eq(a, b) for a, b in zip(st3, own3, strict=True))
                    ctrl_own[s]["一致" if same else "不一致"] += 1
    for s in ("page", "k_prev", "k_self", "null"):
        n = src_rows[s]
        agree = sum(c for (a, b), c in my_vs_stored.items() if a == s and b == s)
        out(
            f"    weather_src={s}: 行 {n} / 私の選び方も同じ出典 {agree} "
            f"/ 同じ出典の行で値が 3 列一致 {full_match[s]}"
        )
    diffs = ", ".join(f"{a}→{b}:{c}" for (a, b), c in sorted(my_vs_stored.items()) if a != b)
    out("  出典の選択の食い違い（保存値の出典→私の選択:行数）: " + (diffs or "なし"))
    out(
        "    食い違い行の内訳: "
        + (", ".join(f"{k}={v}" for k, v in src_diff_cnt.items()) or "なし")
    )
    if bi_cnt:
        out(
            "    中止のレース（ページの気象欄あり）の行を processed/before_info で確かめた: "
            + ", ".join(f"{k}={v}" for k, v in bi_cnt.items())
        )
    for e in src_diff:
        out("    例 " + e)
    for s, ex in mism.items():
        for e in ex:
            out(f"    出典 {s} の不一致例: race/boat={e[0]}/{e[1]} 保存={e[2]} 再計算={e[3]}")
    out("  page 行の時点の条件（ページの時点の表記と rno / 締切）")
    for (_, kind, ok), n in sorted(page_cond.items(), key=lambda x: str(x[0])):
        label = "NR時点: N<rno" if kind == "N" else "HH:MM現在: 時刻<=締切予定"
        out(f"    {label}: {'満たす' if ok else '満たさない'} {n} 行")
    out(
        "  時点の条件を満たすが気象の欄が空のページ（§5 どおりなら page を選ぶ）の行数"
        "（時点の表記の種類, 保存値の出典）: "
        + (", ".join(f"{k}={v}" for k, v in sorted(empty_rows.items())) or "なし")
    )
    out(
        "    → R8 の気象 3 列は §5 どおりに数える。これらの行は再計算値が null になり、"
        "「片方だけ null」の原因『ページの気象欄が空』に分類される"
    )
    out("  k_self の行（そのレース自身の K の気象＝発走時の観測。締切後の観測として数える）")
    out(
        f"    行数 {src_rows['k_self']}（rno ごと: "
        + ", ".join(f"R{r}={c}" for r, c in sorted(kself_by_rno.items()))
        + "）"
    )
    for k_ in (
        "規則どおり（rno 1 または先行 K 気象なし）",
        "気象欄が空のページで §5 なら page になる",
        "その他",
    ):
        out(f"    {k_}: {kself_reason[k_]}")
    out("  対照: page・k_prev・k_self 行の保存値と当該レース自身の K の気象との一致")
    for s in ("page", "k_prev", "k_self"):
        c = ctrl_own[s]
        n = c["一致"] + c["不一致"]
        out(f"    {s}: 当該レース自身の K と 3 列一致 {c['一致']} / {n} = {pct(c['一致'], n)}")

    # 参考: 気象欄が空のページを飛ばした場合（§5 にない条件。保存値に合わせた読み方）
    out("  参考: 気象欄が空のページを飛ばして k_prev・k_self へ進んだ場合（§5 にない読み方）の照合")
    ref: dict[str, Counter] = {c: Counter() for c in WEATHER_COLS}
    ref_src = Counter()
    for pd in per_day.values():
        for rid, rows in pd["stored"].items():
            race = pd["b"]["races"].get(rid)
            if race is None:
                continue
            jcd, rno = race["jcd"], race["rno"]
            page = pd["pages"].get((jcd, rno), {"exists": False})
            m = wx_mine(
                rid, jcd, rno, pd["k"], page, race["close_hm"], pd["img_code"], skip_empty=True
            )
            for srow in rows.values():
                ref_src["出典一致" if (srow["weather_src"] or None) == m[0] else "出典違い"] += 1
                for col, mv in zip(WEATHER_COLS, m[1:4], strict=True):
                    sv = srow[col]
                    if sv is None and mv is None:
                        ref[col]["両方null"] += 1
                    elif sv is None or mv is None:
                        ref[col]["片方だけnull"] += 1
                    elif eq(sv, mv):
                        ref[col]["一致"] += 1
                    else:
                        ref[col]["不一致"] += 1
    out("    出典の選択: " + ", ".join(f"{k}={v}" for k, v in ref_src.items()))
    for col in WEATHER_COLS:
        out(f"    {col}: " + ", ".join(f"{k}={v}" for k, v in ref[col].items()))

    # ページの NR時点 と K の N レースの気象の一致
    out(
        "  ページ「NR時点」の気象と、生 K の N レース（同じ場）の気象の一致（サンプル日のページ全件）"
    )
    pc = Counter()
    pc_ex: list = []
    for d, pd in per_day.items():
        kday = pd["k"]
        for (jcd, rno), page in pd["pages"].items():
            if not page.get("exists") or page["asof_kind"] != "N":
                continue
            kr = kday["races"].get(f"{d.strftime('%Y%m%d')}{jcd}{page['asof_n']:02d}")
            if kr is None or kr["canceled"]:
                pc["K の N レースなし"] += 1
                continue
            pdir = wind_code(pd["img_code"], jcd, page["wind_img"])
            a = (pdir, page["wind_speed"], page["wave"])
            bq = (kr["wind_dir"], kr["wind_speed"], kr["wave"])
            for nm, x, y in zip(("風向", "風速", "波高"), a, bq, strict=True):
                pc[nm + ("一致" if eq(x, y) else "不一致")] += 1
            allm = all(eq(x, y) for x, y in zip(a, bq, strict=True))
            pc["3列一致" if allm else "3列のどれか不一致"] += 1
            if not allm and len(pc_ex) < 3:
                pc_ex.append(f"{d} {jcd}_{rno:02d} N={page['asof_n']} page={a} K={bq}")
    out("    " + ", ".join(f"{k}:{v}" for k, v in sorted(pc.items())))
    for e in pc_ex:
        out("    例 " + e)
    out("  ページの時点の表記の種類（サンプル日のページ全件）")
    kinds = Counter()
    for pd in per_day.values():
        for (jcd, rno), page in pd["pages"].items():
            if page.get("exists"):
                b = pd["b"]["races"].get(f"{pd['date'].strftime('%Y%m%d')}{jcd}{rno:02d}")
                if page["asof_kind"] == "N":
                    kinds["NR時点: N<rno" if page["asof_n"] < rno else "NR時点: N>=rno"] += 1
                elif page["asof_kind"] == "T":
                    okk = bool(b and page["asof_hm"] <= b["close_hm"])
                    kinds["HH:MM現在: <=締切" if okk else "HH:MM現在: >締切"] += 1
                else:
                    kinds["時点の表記なし"] += 1
    out("    " + ", ".join(f"{k}:{v}" for k, v in sorted(kinds.items())))
    out()


def section_r8() -> None:
    out("## R8 まとめ（列ごとの日数・照合した行数・一致・不一致・両方 null・片方だけ null）")
    out(
        "  行数 = 保存済み features の行（B と結合できた行）。一致 = 両方非 null で値が等しい（1e-9）"
    )
    hdr = f"  {'列':32} {'日数':>4} {'行数':>7} {'一致':>7} {'不一致':>6} {'両方null':>8} {'片方だけnull':>10}"
    out(hdr)
    for col in ALL_COLS:
        s = STATS[col]
        out(
            f"  {col:32} {len(s.days):>4} {s.rows:>7} {s.match:>7} {s.mismatch:>6} "
            f"{s.both_null:>8} {s.one_null:>10}"
        )
    out()
    out(
        "  不一致・片方だけ null がある列の原因の分類と例（最大 5 件。例は race_id/艇番・保存値・再計算値）"
    )
    any_bad = False
    for col in ALL_COLS:
        s = STATS[col]
        if s.mismatch + s.one_null == 0:
            continue
        any_bad = True
        out(f"  [{col}] 不一致 {s.mismatch} / 片方だけnull {s.one_null}")
        tot_other = 0
        for (kind, cause), n in sorted(s.causes.items()):
            out(f"      {kind} / {cause}: {n}")
            if cause == "その他":
                tot_other += n
        out(f"      分類できなかった数（その他）: {tot_other}")
        for key, st_, mi, kind, cause in s.examples:
            out(f"      例 {key}: 保存={st_} 再計算={mi} ({kind}, {cause})")
    if not any_bad:
        out("  不一致・片方だけ null のある列はなし")


if __name__ == "__main__":
    sys.exit(main())
