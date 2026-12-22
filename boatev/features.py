"""`boatev features`：parse・pageparse の出力と K の履歴から、1 艇 1 行の特徴量表を作る。

入力は `data/processed/` だけ（`data/raw/` は読まない）。日 D について entries(D)・races(D)・
before_info(D) と、窓（D − 365 日 〜 D − 1 日）の各日の results・races を読む。odds_win・
payouts は読まない。入力のデータ行は `boatev.parse.read_processed` で読む（日ごと・表ごとに
start = end = その日、必要な列だけ。`_read_rows`）。ファイルのメタデータ（指紋・飛ばし判定・
k_proxy の元の照合）と対象日の列挙は、日ごとのファイルを直接見る（read_processed は
メタデータを落とすため）。出力は `data/processed/features/<YYYYMMDD>.parquet`（1 日 1 ファイル）、
読み出しは `boatev.parse.read_processed(data_dir, "features")`。

計算部は定数・スキーマと純粋な関数 `build_day`、runner は `run_features`。列の定義は plan
（s05-features）の「特徴量の定義」、spec「特徴量設計」の表の 7 区分（枠・選手の期別成績・
機材・直前情報・レース内相対値・選手の履歴・場の特性）に対応する。

1 行 = entries の 1 行（race_id, boat）。欠場艇・中止レースの行も残す（判定に K の結果を使わない）。
リーク防止の時点ルール（spec「特徴量設計」）との対応：

1. 履歴・場の特性は `boatev.history.HistoryView`（前日までの K だけ）から引く。runner は
   「D の特徴量を作る → D の K を履歴に足す」の順に進む
2. 同日の K から使うのは展示タイム（before_info の k_proxy 経由）と races の気象だけ。
   気象は「そのレースの締切前に公開される観測」に揃える（`_choose_weather`）
3. 展示進入・チルト・部品交換は before_info の値のまま（k_proxy は null）
5. オッズ・払戻と結果の列（`FORBIDDEN_INPUTS`）は読まない

飛ばし：出力のメタデータ `boatev.features_version`（FEATURES_VERSION）と
`boatev.features_inputs`（D の入力と窓の各日の results・races のメタデータの sha256）が今の
値と一致する日は飛ばす（`force` で無視）。エラーは日単位で数えて次の日へ（何も書かず既存の
出力は残す）。窓の日の results・races が読めないときは、以後の日の履歴が正しくならないので
その時点で打ち切る。

終了コード：0 全部成功 / 1 エラーあり / 130 Ctrl-C。
"""

from __future__ import annotations

import bisect
import datetime as dt
import hashlib
import re
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from boatev import pageparse, parse
from boatev.config import Config
from boatev.history import History, HistoryView

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_INTERRUPTED = 130

# 列の定義・計算を変えたら上げる（W4 の指紋に入り、上げると全日がやり直しになる）
FEATURES_VERSION = "2"

_STR = pa.string()
_INT = pa.int32()
_F64 = pa.float64()

KEY_COLUMNS: tuple[str, ...] = ("race_id", "date", "boat")

# レース内相対値にする指標（spec「上記各指標と展示タイム」。風向・風速・波高はレースで共通、
# 展示進入コースはそれ自体が順位なので除く）
REL_METRICS: tuple[str, ...] = (
    "racer_class",
    "nat_win",
    "nat_2r",
    "loc_win",
    "loc_2r",
    "age",
    "weight",
    "motor_2r",
    "boat_2r",
    "exhibition_time",
    "tilt",
)
# 値が小さいほど順位 1 にする指標（展示タイムは小さいほど速い）
_REL_ASCENDING = frozenset({"exhibition_time"})

# 基本 17 列（枠・期別・機材・直前情報）と型
_BASE: tuple[tuple[str, pa.DataType], ...] = (
    ("boat", _INT),
    ("racer_class", _INT),
    ("nat_win", _F64),
    ("nat_2r", _F64),
    ("loc_win", _F64),
    ("loc_2r", _F64),
    ("age", _INT),
    ("weight", _INT),
    ("motor_2r", _F64),
    ("boat_2r", _F64),
    ("exhibition_time", _F64),
    ("exhibition_course", _INT),
    ("tilt", _F64),
    ("parts_changed", _INT),
    ("wind_dir", _INT),
    ("wind_speed", _INT),
    ("wave", _INT),
)
# レース内相対値 22 列
_REL: tuple[tuple[str, pa.DataType], ...] = tuple(
    col for m in REL_METRICS for col in ((f"{m}_rank", _INT), (f"{m}_diff", _F64))
)
# 選手の履歴 4 列
_RACER: tuple[tuple[str, pa.DataType], ...] = (
    ("racer_avg_finish_10", _F64),
    ("racer_avg_st_10", _F64),
    ("racer_f_count_1y", _INT),
    ("racer_boat_win_rate_1y", _F64),
)
# 場の特性 6 列
_VENUE: tuple[tuple[str, pa.DataType], ...] = (
    ("jcd", _INT),
    ("venue_boat_win_rate_1y", _F64),
    ("venue_wind_boat_win_rate_1y", _F64),
    ("nighter", _INT),
    ("rno", _INT),
    ("grade", _INT),  # 開催グレードの順序の符号（GRADE_RANK）。推定不能は null
)
_FEATURE_TYPES: tuple[tuple[str, pa.DataType], ...] = _BASE + _REL + _RACER + _VENUE

FEATURE_COLUMNS: tuple[str, ...] = tuple(name for name, _ in _FEATURE_TYPES)
# 特徴量ではない出典の確認用の列
# （weather_src：page / k_prev / k_self、before_source：page / k_proxy）
META_COLUMNS: tuple[str, ...] = ("weather_src", "before_source")
# 学習（フェーズ 7）でカテゴリとして扱う列のヒント（grade は順序の数値なので含めない）
CATEGORICAL_COLUMNS: tuple[str, ...] = ("jcd", "wind_dir")

SCHEMAS: dict[str, pa.Schema] = {
    "features": pa.schema(
        [("race_id", _STR), ("date", pa.date32()), ("boat", _INT)]
        + [(name, t) for name, t in _FEATURE_TYPES if name not in KEY_COLUMNS]
        + [(name, _STR) for name in META_COLUMNS]
    )
}

# 特徴量の入力にしない列（結果とオッズ・払戻。時点ルール 2・5）。リーク防止テストで使う
FORBIDDEN_INPUTS: dict[str, tuple[str, ...]] = {
    "results": ("course", "st", "finish", "status", "status_code", "race_time"),
    "races": ("canceled",),
    "odds_win": ("odds", "snapshot", "fetched_at"),
    "payouts": ("payout_yen", "popularity", "bet_type", "combo"),
}

# 風向の符号（K・ページとも同じ 9 値）
WIND_CODES: dict[str, int] = {
    "無風": 0,
    "北": 1,
    "北東": 2,
    "東": 3,
    "南東": 4,
    "南": 5,
    "南西": 6,
    "西": 7,
    "北西": 8,
}
# 開催グレードの順序のある符号（大きいほど上位。キーは parse_b.GRADES と同じ 5 値）
# 一般=0 は開催名で一般格と分かるシリーズ（parse_b._IPPAN_RE）だけ。推定できないものは null のまま
GRADE_RANK: dict[str, int] = {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}
# 級別の順序のある符号
CLASS_RANK: dict[str, int] = {"B2": 1, "B1": 2, "A2": 3, "A1": 4}
# 同じ場日の最終締切（B の close_time の最大）がこの時刻以降ならナイター
NIGHTER_LAST_CLOSE = dt.time(18, 0)

_BEFORE_SOURCES = frozenset({"page", "k_proxy"})
_AS_OF_RACE = re.compile(r"^(\d{1,2})R時点$")
_AS_OF_TIME = re.compile(r"^(\d{1,2}):(\d{2})現在$")


class FeatureError(Exception):
    """入力の値が想定外で特徴量を作れない（その日のエラーにする）。"""


def _wind_code(value: str | None) -> int | None:
    if value is None:
        return None
    code = WIND_CODES.get(value)
    if code is None:
        raise FeatureError(f"未知の風向: {value!r}")
    return code


def _grade_rank(value: Any) -> int | None:
    if value is None:
        return None
    rank = GRADE_RANK.get(value)
    if rank is None:
        raise FeatureError(f"未知のグレード: {value!r}")
    return rank


def _class_rank(value: Any) -> int:
    rank = CLASS_RANK.get(value)
    if rank is None:
        raise FeatureError(f"未知の級別: {value!r}")
    return rank


def _parts_flag(row: Mapping[str, Any] | None) -> int | None:
    """部品交換：交換なし `""` → 0、空でない → 1、null（k_proxy・行なし）→ null。"""
    if row is None:
        return None
    value = row.get("parts_changed")
    if value is None:
        return None
    return 0 if value == "" else 1


def _page_before_close(as_of: str | None, rno: int, close_time: dt.time | None) -> bool:
    """ページの気象の時点がそのレースの締切前と確かめられるか（気象の選び方の規則 1）。"""
    if as_of is None:
        return False
    m = _AS_OF_RACE.match(as_of)
    if m:
        return int(m.group(1)) < rno
    m = _AS_OF_TIME.match(as_of)
    if m and close_time is not None:
        observed = (int(m.group(1)), int(m.group(2)), 0)
        return observed <= (close_time.hour, close_time.minute, close_time.second)
    return False


def _choose_weather(
    race: Mapping[str, Any],
    page_row: Mapping[str, Any] | None,
    venue_races: list[Mapping[str, Any]],
) -> tuple[str | None, int | None, int | None, str | None]:
    """そのレースの締切前に公開されている気象を選ぶ。(wind_dir, wind_speed, wave, weather_src)。

    1. page：before_info の page の行で、時点が締切前と確かめられ、風向が null でない
    2. k_prev：同じ場で rno がより小さく K の風向が null でないレースのうち rno が最大のもの
    3. k_self：そのレース自身の K（風向が null でないとき）
    4. どれも無ければすべて null
    """
    rno = race["rno"]
    if (
        page_row is not None
        and page_row.get("wind_dir") is not None
        and _page_before_close(page_row.get("weather_as_of"), rno, race.get("close_time"))
    ):
        return page_row["wind_dir"], page_row.get("wind_speed"), page_row.get("wave"), "page"
    prev = [r for r in venue_races if r["rno"] < rno and r.get("wind_dir") is not None]
    if prev:
        p = max(prev, key=lambda r: r["rno"])
        return p["wind_dir"], p.get("wind_speed"), p.get("wave"), "k_prev"
    if race.get("wind_dir") is not None:
        return race["wind_dir"], race.get("wind_speed"), race.get("wave"), "k_self"
    return None, None, None, None


def _nighter(venue_races: list[Mapping[str, Any]]) -> int | None:
    closes = [r["close_time"] for r in venue_races if r.get("close_time") is not None]
    if not closes:
        return None
    return int(max(closes) >= NIGHTER_LAST_CLOSE)


def _add_relative(rows: list[dict[str, Any]]) -> None:
    """同じレースの行に `<m>_rank`・`<m>_diff` を足す。

    rank は値が null でない艇の中の順位（1 = 最大、展示タイムだけ 1 = 最小。同値は小さい方の順位）。
    diff は値 − null でない値の平均。値が null の艇はどちらも null。
    """
    for m in REL_METRICS:
        values = [r[m] for r in rows if r[m] is not None]
        mean = sum(values) / len(values) if values else None
        ascending = m in _REL_ASCENDING
        for r in rows:
            v = r[m]
            if v is None:
                r[f"{m}_rank"] = None
                r[f"{m}_diff"] = None
                continue
            better = sum(1 for x in values if (x < v if ascending else x > v))
            r[f"{m}_rank"] = 1 + better
            r[f"{m}_diff"] = float(v - mean)


def _check_date(race_id: str, date: dt.date, label: str) -> None:
    if not str(race_id).startswith(f"{date:%Y%m%d}"):
        raise FeatureError(f"{label} の race_id {race_id} が日付 {date} のものでない")


def build_day(
    date: dt.date,
    entries_rows: Iterable[Mapping[str, Any]],
    races_rows: Iterable[Mapping[str, Any]],
    before_rows: Iterable[Mapping[str, Any]],
    view: HistoryView,
) -> list[dict[str, Any]]:
    """1 日分の特徴量の行（キーは `SCHEMAS["features"]` の列名）を (race_id, boat) 順で返す。

    entries_rows・races_rows・before_rows は parse・pageparse の entries・races・before_info の
    その日の行。view はその日を asof にした `History.snapshot`（前日までの K）。
    未知の級別・風向・グレード、entries に対応する races の行が無い、キーの重複は FeatureError。
    """
    if view.asof != date:
        raise ValueError(f"HistoryView の asof {view.asof} が日付 {date} と違う")

    races: dict[str, Mapping[str, Any]] = {}
    by_venue: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in races_rows:
        race_id = r["race_id"]
        _check_date(race_id, date, "races")
        if race_id in races:
            raise FeatureError(f"races の race_id が重複している: {race_id}")
        _wind_code(r.get("wind_dir"))  # 未知の風向は使わない行でもその日のエラーにする
        _grade_rank(r.get("grade"))  # 未知のグレードも同じ
        races[race_id] = r
        by_venue[race_id[8:10]].append(r)

    before: dict[tuple[str, int], Mapping[str, Any]] = {}
    # レースごとの page の行（艇番が最小のもの。気象はレースで共通）
    page_of: dict[str, Mapping[str, Any]] = {}
    for r in before_rows:
        key = (r["race_id"], r["boat"])
        if key in before:
            raise FeatureError(f"before_info のキー (race_id, boat) が重複している: {key}")
        source = r.get("source")
        if source not in _BEFORE_SOURCES:
            raise FeatureError(f"before_info の source が想定外: {source!r}（{key}）")
        _wind_code(r.get("wind_dir"))
        before[key] = r
        if source == "page":
            cur = page_of.get(key[0])
            if cur is None or r["boat"] < cur["boat"]:
                page_of[key[0]] = r

    nighter_of = {jcd: _nighter(rs) for jcd, rs in by_venue.items()}
    weather_of: dict[str, tuple[str | None, int | None, int | None, str | None]] = {}

    by_race: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[tuple[str, int]] = set()
    for e in entries_rows:
        race_id = e["race_id"]
        boat: int = e["boat"]
        key = (race_id, boat)
        _check_date(race_id, date, "entries")
        if key in seen:
            raise FeatureError(f"entries のキー (race_id, boat) が重複している: {key}")
        seen.add(key)
        race = races.get(race_id)
        if race is None:
            raise FeatureError(f"entries のレース {race_id} が races に無い")
        jcd_str = race_id[8:10]
        if not jcd_str.isdigit() or not 1 <= int(jcd_str) <= 24:
            raise FeatureError(f"race_id {race_id} の場コードが想定外: {jcd_str!r}")

        if race_id not in weather_of:
            weather_of[race_id] = _choose_weather(race, page_of.get(race_id), by_venue[jcd_str])
        wind_dir, wind_speed, wave, weather_src = weather_of[race_id]

        b = before.get(key)
        rs = view.racer(e["racer_id"], boat)
        vs = view.venue(jcd_str, boat, wind_dir)
        row: dict[str, Any] = {
            "race_id": race_id,
            "date": date,
            "boat": boat,
            "racer_class": _class_rank(e["class"]),
            "nat_win": e["nat_win"],
            "nat_2r": e["nat_2r"],
            "loc_win": e["loc_win"],
            "loc_2r": e["loc_2r"],
            "age": e["age"],
            "weight": e["weight"],
            "motor_2r": e["motor_2r"],
            "boat_2r": e["boat_2r"],
            "exhibition_time": None if b is None else b.get("exhibition_time"),
            "exhibition_course": None if b is None else b.get("exhibition_course"),
            "tilt": None if b is None else b.get("tilt"),
            "parts_changed": _parts_flag(b),
            "wind_dir": _wind_code(wind_dir),
            "wind_speed": wind_speed,
            "wave": wave,
            "racer_avg_finish_10": rs.avg_finish_10,
            "racer_avg_st_10": rs.avg_st_10,
            "racer_f_count_1y": rs.f_count_1y,
            "racer_boat_win_rate_1y": rs.boat_win_rate_1y,
            "jcd": int(jcd_str),
            "venue_boat_win_rate_1y": vs.boat_win_rate_1y,
            "venue_wind_boat_win_rate_1y": vs.wind_boat_win_rate_1y,
            "nighter": nighter_of[jcd_str],
            "rno": race["rno"],
            "grade": _grade_rank(race.get("grade")),
            "weather_src": weather_src,
            "before_source": None if b is None else b.get("source"),
        }
        by_race[race_id].append(row)

    out: list[dict[str, Any]] = []
    for race_id in sorted(by_race):
        rows = sorted(by_race[race_id], key=lambda r: r["boat"])
        _add_relative(rows)
        out.extend(rows)
    return out


# ---------------------------------------------------------------- runner

_META_VERSION = "boatev.features_version"
_META_INPUTS = "boatev.features_inputs"

# 履歴の窓（日）。History の既定と同じ値を使い、指紋の窓もこれに揃える
HISTORY_DAYS = 365

_DAY_NAME = re.compile(r"^(\d{8})\.parquet$")

# 日 D に読む列（races は build_day が使う列だけ。canceled・weather は読まない）
_RACES_DAY_COLUMNS = ("race_id", "rno", "close_time", "wind_dir", "wind_speed", "wave", "grade")
# 窓の日に読む列（History.add_day が使う列だけ）
_RESULTS_HIST_COLUMNS = ("race_id", "boat", "racer_id", "finish", "st", "status")
_RACES_HIST_COLUMNS = ("race_id", "wind_dir")

# 指紋の中で、ファイルが無い・メタデータが読めないことを表す印
_MISSING = "-"
_UNREADABLE = "!"


class _DayError(Exception):
    """その日だけのエラー（何も書かず次の日へ進む）。"""


class _WindowError(Exception):
    """窓の日の K が読めない（以後の日の履歴が正しくならないので打ち切る）。"""


def _list_table_dates(data_dir: Path, table: str) -> list[dt.date]:
    """`data/processed/<table>/<YYYYMMDD>.parquet` の日付（古い順）。一時ファイルは対象外。"""
    d = Path(data_dir) / "processed" / table
    if not d.is_dir():
        return []
    found: list[dt.date] = []
    for f in d.iterdir():
        m = _DAY_NAME.match(f.name)
        if not m or not f.is_file():
            continue
        try:
            found.append(dt.datetime.strptime(m.group(1), "%Y%m%d").date())
        except ValueError:
            continue
    return sorted(found)


def _meta_text(path: Path) -> str:
    """ファイルのメタデータのうち `boatev.` で始まるキーを並べた文字列。

    ファイルが無ければ `_MISSING`。読めなければ OSError・ArrowException をそのまま投げる。
    """
    if not path.is_file():
        return _MISSING
    md = pq.read_schema(path).metadata or {}
    items = sorted(
        (k.decode("utf-8", "replace"), v.decode("utf-8", "replace"))
        for k, v in md.items()
        if k.startswith(b"boatev.")
    )
    return ";".join(f"{k}={v}" for k, v in items)


def _read_rows(
    data_dir: Path, table: str, date: dt.date, columns: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """data/processed/<table> の date の日の行（columns を渡せばその列だけ）。

    `parse.read_processed`（start = end = date）で読む。read_processed はファイルが無いと
    0 行を返すので、0 行のときだけファイルの有無を確かめ、無ければ FileNotFoundError を投げる
    （消えた入力を 0 行の特徴量や空の履歴にしない）。列の欠けたファイルは pyarrow の例外のまま。
    """
    t = parse.read_processed(data_dir, table, start=date, end=date, columns=columns)
    if t.num_rows == 0:
        p = parse._dest(data_dir, table, date)
        if not p.is_file():
            raise FileNotFoundError(f"{table} のファイルが無い: {p}")
    return t.to_pylist()


@dataclass
class _Plan:
    """1 日分の判定。error が None でなければその日のエラー、skipped なら飛ばす。"""

    date: dt.date
    meta: dict[str, str]
    skipped: bool = False
    error: str | None = None


class _KDays:
    """窓に使う K の日（results・races のどちらかがある日）と、そのメタデータの控え。

    before を渡すと before より前の K の日だけを対象にし、before 以降の日のメタデータは
    開かない（before 以降の日を窓に含まない日だけを判定するとき用）。None は全日。
    """

    def __init__(self, data_dir: Path, *, before: dt.date | None = None) -> None:
        self.data_dir = data_dir
        res = set(_list_table_dates(data_dir, "results"))
        races = set(_list_table_dates(data_dir, "races"))
        if before is not None:
            res = {d for d in res if d < before}
            races = {d for d in races if d < before}
        self.dates = sorted(res | races)
        self._meta: dict[tuple[str, dt.date], str] = {}
        self._errors: dict[tuple[str, dt.date], str] = {}
        for d in self.dates:
            for table, have in (("results", res), ("races", races)):
                key = (table, d)
                if d not in have:
                    self._meta[key] = _MISSING
                    continue
                try:
                    self._meta[key] = _meta_text(parse._dest(data_dir, table, d))
                except (OSError, pa.ArrowException) as e:
                    self._meta[key] = _UNREADABLE
                    self._errors[key] = str(e) or repr(e)

    def window(self, date: dt.date) -> list[dt.date]:
        """date の窓（date − HISTORY_DAYS 日 〜 date − 1 日）に入る K の日。"""
        lo = bisect.bisect_left(self.dates, date - dt.timedelta(days=HISTORY_DAYS))
        hi = bisect.bisect_left(self.dates, date)
        return self.dates[lo:hi]

    def meta(self, table: str, date: dt.date) -> str:
        return self._meta[(table, date)]

    def read(self, date: dt.date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """窓の日の (results の行, races の行)。読めない・片方だけなら _WindowError。"""
        for table in ("results", "races"):
            key = (table, date)
            if self._meta[key] == _MISSING:
                raise _WindowError(
                    f"窓の日 {date} の {table} が無い（results・races の片方だけある）。"
                    "boatev parse をやり直す"
                )
            if key in self._errors:
                raise _WindowError(
                    f"窓の日 {date} の {table} が読めない: {self._errors[key]}。"
                    "boatev parse をやり直す"
                )
        try:
            results = _read_rows(self.data_dir, "results", date, _RESULTS_HIST_COLUMNS)
            races = _read_rows(self.data_dir, "races", date, _RACES_HIST_COLUMNS)
        except (OSError, pa.ArrowException) as e:
            raise _WindowError(
                f"窓の日 {date} の results・races が読めない: {e}。boatev parse をやり直す"
            ) from e
        return results, races


def _inputs_sha(data_dir: Path, date: dt.date, kdays: _KDays) -> str:
    """D の entries・races・before_info と、窓の各日の results・races のメタデータの sha256。

    D の入力のどれかが無い・読めないときは _DayError（races・before_info が無いのも含む）。
    """
    lines: list[str] = []
    for table in ("entries", "races", "before_info"):
        text = _meta_text(parse._dest(data_dir, table, date))
        if text == _MISSING:
            if table == "before_info":
                raise _DayError("before_info が無い。boatev pageparse を先に実行する")
            raise _DayError(f"{table} が無い。boatev parse をやり直す")
        lines.append(f"{date:%Y%m%d}/{table}:{text}")
    for d in kdays.window(date):
        for table in ("results", "races"):
            lines.append(f"{d:%Y%m%d}/{table}:{kdays.meta(table, d)}")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _check_kproxy(data_dir: Path, date: dt.date) -> None:
    """before_info の k_proxy の元（K の sha と PARSE_VERSION）が今の parse の出力と同じか。"""
    try:
        now = pageparse._kproxy_src(data_dir, date)
    except pageparse._DayError as e:
        raise _DayError(str(e)) from e
    md = pq.read_schema(parse._dest(data_dir, "before_info", date)).metadata or {}
    got = md.get(pageparse._META_KPROXY.encode())
    if got is None or got.decode("utf-8", "replace") != now:
        raise _DayError(
            "before_info が今の parse の K から作られていない。boatev pageparse をやり直す"
        )


def _plan_day(data_dir: Path, date: dt.date, kdays: _KDays, force: bool) -> _Plan:
    try:
        meta = {
            _META_VERSION: FEATURES_VERSION,
            _META_INPUTS: _inputs_sha(data_dir, date, kdays),
        }
        _check_kproxy(data_dir, date)
        skipped = not force and parse.tables_up_to_date(data_dir, date, meta, SCHEMAS)
    except (_DayError, OSError, pa.ArrowException) as e:
        return _Plan(date, {}, error=str(e) or repr(e))
    return _Plan(date, meta, skipped=skipped)


def _build_and_write(data_dir: Path, plan: _Plan, view: HistoryView) -> int:
    date = plan.date
    entries = _read_rows(data_dir, "entries", date)
    races = _read_rows(data_dir, "races", date, _RACES_DAY_COLUMNS)
    before_rows = _read_rows(data_dir, "before_info", date)
    try:
        rows = build_day(date, entries, races, before_rows, view)
    except FeatureError as e:
        raise _DayError(str(e)) from e
    except KeyError as e:  # 列の欠けた表（parse・pageparse の出力の形でない）
        raise _DayError(f"入力の表に列 {e} が無い。boatev parse・pageparse をやり直す") from e
    seen: set[tuple[str, int]] = set()
    for r in rows:
        key = (r["race_id"], r["boat"])
        if key in seen:
            raise _DayError(f"features のキー (race_id, boat) が重複している: {key}")
        seen.add(key)
    parse.write_tables(data_dir, date, {"features": rows}, plan.meta, SCHEMAS)
    return len(rows)


def entry_dates(
    data_dir: Path, start: dt.date | None = None, end: dt.date | None = None
) -> list[dt.date]:
    """entries のある日のうち start〜end の日（None は無制限、両端含む、古い順）。"""
    return [
        d
        for d in _list_table_dates(data_dir, "entries")
        if (start is None or d >= start) and (end is None or d <= end)
    ]


def table_dates(
    data_dir: Path, table: str, start: dt.date | None = None, end: dt.date | None = None
) -> list[dt.date]:
    """`data/processed/<table>/<YYYYMMDD>.parquet` のある日のうち start〜end の日。

    None は無制限、両端含む、古い順。名前だけを見て、ファイルは開かない。
    """
    return [
        d
        for d in _list_table_dates(data_dir, table)
        if (start is None or d >= start) and (end is None or d <= end)
    ]


def history_view(data_dir: Path, date: dt.date) -> tuple[HistoryView, list[dt.date]]:
    """date の特徴量に使う履歴（窓 date − HISTORY_DAYS 〜 date − 1 の parse 済み K）。

    run_features と同じ規則で、窓の K の日を古い順に `History(days=HISTORY_DAYS)` に足して
    `snapshot(date)` を返す（today --prepare 用）。戻り値の 2 つ目は results の行が 1 行以上
    あった日（古い順。B だけを parse した日は results が 0 行なので数えない）。
    窓の日の results・races が片方だけ・読めない・履歴に足せないときは FeatureError。
    """
    try:
        kdays = _KDays(Path(data_dir), before=date)
    except OSError as e:
        raise FeatureError(f"data/processed を走査できない: {e}") from e
    history = History(days=HISTORY_DAYS)
    with_results: list[dt.date] = []
    for d in kdays.window(date):
        try:
            results_rows, races_rows = kdays.read(d)
        except _WindowError as e:
            raise FeatureError(str(e)) from e
        try:
            history.add_day(d, results_rows, races_rows)
        except ValueError as e:
            raise FeatureError(
                f"窓の日 {d} の K を履歴に足せない: {e}。boatev parse をやり直す"
            ) from e
        if results_rows:
            with_results.append(d)
    return history.snapshot(date), with_results


def day_inputs(data_dir: Path, date: dt.date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """date の entries の行（全列）と races の行（build_day が使う列）。

    run_features が build_day に渡すのと同じ読み方。ファイルが無ければ FileNotFoundError。
    """
    entries = _read_rows(Path(data_dir), "entries", date)
    races = _read_rows(Path(data_dir), "races", date, _RACES_DAY_COLUMNS)
    return entries, races


STALE_REASON = "features が無いか古い。boatev features を実行する"


def stale_days(data_dir: Path, dates: Iterable[dt.date]) -> list[tuple[dt.date, str]]:
    """dates のうち features が今の入力・版で作られていない日と理由（日付順）。

    run_features の飛ばし判定と同じ規則（`_plan_day`、force なし）で判定する。その日の入力の
    エラー（before_info が無いなど）はその理由、エラーは無いが飛ばしにならない日（features が
    無い・入力の指紋や版が違う）は STALE_REASON。窓の K は max(dates) より前の日しか要らない
    ので、max(dates) より後の日の results・races は開かない（max(dates) 当日の分は
    `_check_kproxy` がメタデータを開く）。dates が空なら []。
    """
    days = sorted(set(dates))
    if not days:
        return []
    kdays = _KDays(data_dir, before=days[-1])
    stale: list[tuple[dt.date, str]] = []
    for d in days:
        plan = _plan_day(data_dir, d, kdays, force=False)
        if plan.error is not None:
            stale.append((d, plan.error))
        elif not plan.skipped:
            stale.append((d, STALE_REASON))
    return stale


def run_features(
    cfg: Config,
    start: dt.date | None = None,
    end: dt.date | None = None,
    *,
    force: bool = False,
) -> int:
    """start〜end（None は無制限、両端含む、古い順）の日の特徴量を作り、終了コードを返す。

    対象日は `data/processed/entries/<YYYYMMDD>.parquet` のある日。先に全対象日の指紋を作り、
    やり直す日が無ければ履歴を読まずに終わる。ある場合は最初にやり直す日の HISTORY_DAYS 日前
    から results・races を 1 日ずつ History に足しながら進む（D を作ってから D を足す）。
    """
    if start is not None and end is not None and start > end:
        raise ValueError(f"start が end より後: {start} > {end}")
    data_dir = cfg.data_dir
    t0 = time.monotonic()
    written = skipped = error_days = 0
    errors: list[str] = []
    stopped: str | None = None
    interrupted = False
    n_dates = 0
    try:
        try:
            dates = [
                d
                for d in _list_table_dates(data_dir, "entries")
                if (start is None or d >= start) and (end is None or d <= end)
            ]
            n_dates = len(dates)
            kdays = _KDays(data_dir) if dates else None
        except OSError as e:
            print(f"data/processed を走査できない: {e}")
            return EXIT_ERRORS
        plans = [_plan_day(data_dir, d, kdays, force) for d in dates] if kdays else []

        history = History(days=HISTORY_DAYS)
        added: dt.date | None = None  # History に最後に足した K の日
        for plan in plans:
            day = plan.date.isoformat()
            if plan.error is not None:
                error_days += 1
                errors.append(f"{day}: {plan.error}")
                print(f"{day} エラー: {plan.error}")
                continue
            if plan.skipped:
                skipped += 1
                print(f"{day} 飛ばし")
                continue
            # 窓の K の日のうちまだ足していないものを足す（D 以降の日は足さない）
            try:
                for d in kdays.window(plan.date):
                    if added is not None and d <= added:
                        continue
                    results_rows, races_rows = kdays.read(d)
                    try:
                        history.add_day(d, results_rows, races_rows)
                    except ValueError as e:  # race_id の日付違いなど
                        raise _WindowError(
                            f"窓の日 {d} の K を履歴に足せない: {e}。boatev parse をやり直す"
                        ) from e
                    added = d
            except _WindowError as e:
                stopped = f"{day}: {e}"
                errors.append(stopped)
                print(f"{day} 打ち切り: {e}（以後の日は処理しない）")
                break
            try:
                n = _build_and_write(data_dir, plan, history.snapshot(plan.date))
            except (_DayError, OSError, pa.ArrowException) as e:
                msg = str(e) or repr(e)
                error_days += 1
                errors.append(f"{day}: {msg}")
                print(f"{day} エラー: {msg}")
                continue
            written += 1
            print(f"{day} 書き出し features {n} 行")
    except KeyboardInterrupt:
        interrupted = True
    print(
        f"対象 {n_dates} 日 / 書き出し {written} / 飛ばし {skipped} / エラー {error_days}"
        + (" / 打ち切り" if stopped else "")
        + f"　経過 {time.monotonic() - t0:.1f} 秒"
    )
    if errors:
        print(f"エラー {len(errors)} 件:")
        for line in errors:
            print(f"  {line}")
    if interrupted:
        print("中断した。同じコマンドを再実行すると続きから再開できる（済みの日は飛ばす）")
        return EXIT_INTERRUPTED
    return EXIT_ERRORS if errors else EXIT_OK
