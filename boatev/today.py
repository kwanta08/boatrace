"""`boatev today`：当日の運用（spec「当日の運用フロー」）。

共通部品（時刻・終了コード・パス・凍結した履歴）、`--prepare`（W2）、
bets_log への投票の記録 `--record` と予算の状態の表示 `--status`（W3。保存と集計は `betslog`）、
締切前の判定 `--race`（W4。直前情報とオッズを 1 回ずつ取り、p・q・p*・EV・賭け金を出して
bets_log と odds_t5 に書く）、翌日の照合 `--settle`（W5。成績 K で精算し、日次収支と
「締切 5 分前オッズ − 確定オッズ」の差を集計する。精算と集計の純粋部分は `betslog`）。

当日の運用データは `data/today/` の下にまとめる（取り直せない記録をバックアップしやすくする）。
朝の準備の出力は `data/today/prepared/<YYYYMMDD>/` の 2 つ：

- `features_base.parquet`：直前情報なし（before_rows = []）で `features.build_day` を呼んだ結果
  （`features.SCHEMAS["features"]`、確認用）
- `prepared.json`：凍結した履歴の値（出走表の全選手 (racer_id, boat) の `RacerStats` と、
  当日の全場 × 1〜6 号艇 × 風向 10 値の `VenueStats`）。締切前は `load_prepared` でこれを
  `FrozenHistoryView`（`HistoryView` と同じ `asof`・`racer()`・`venue()`）として読み、
  `features.build_day` をそのまま呼ぶ。pickle は使わない

prepared.json は features_base.parquet の後に書く（prepared.json があれば準備済みの合図）。
書き込みはどちらも同じディレクトリの一時ファイル → `os.replace`。

時刻は日本時間（`pageparse.JST`）。
終了コード：0 成功 / 1 エラー / 2 使い方・設定 / 3 展示前（--race のみ）/
4 まだ早い（--race のみ。締切が変更され、変更後の締切の 8 分前より前）/ 130 Ctrl-C。
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import math
import os
import secrets
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from boatev import (
    backtest,
    betslog,
    betting,
    blend,
    closesched,
    download,
    features,
    fetch,
    lzh,
    model,
    pageparse,
    pages,
    parse,
    parse_pages,
    shadow,
)
from boatev.betting import BettingRules
from boatev.config import PAGE_INTERVAL_MIN, Config
from boatev.history import HistoryView, RacerStats, VenueStats
from boatev.parse_b import VENUES
from boatev.textnorm import ParseError

JST = pageparse.JST

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_USAGE = 2
EXIT_NOT_EXHIBITED = 3  # 展示前（何も記録していない。展示の後に再実行する）
# まだ早い（--race のみ。締切が変更され、変更後の締切の CHANGED_CLOSE_LEAD より前に取得した。
# オッズは取らず何も記録しない。s27）
EXIT_TOO_EARLY = 4
EXIT_INTERRUPTED = 130

PREPARED_FORMAT = "boatev.today_prepared/1"
PREPARED_JSON = "prepared.json"
FEATURES_BASE = "features_base.parquet"

BOATS: tuple[int, ...] = (1, 2, 3, 4, 5, 6)
# 場×風向の 1 着率を凍結する風向（K・ページの 9 値と、風向が無いときの None）
VENUE_WIND_DIRS: tuple[str | None, ...] = (*features.WIND_CODES, None)

_REDO = "boatev today --prepare をやり直す"
_RACER_FIELDS = ("avg_finish_10", "avg_st_10", "f_count_1y", "boat_win_rate_1y")
_VENUE_FIELDS = ("boat_win_rate_1y", "wind_boat_win_rate_1y")


class TodayError(Exception):
    """today の入力（準備の出力など）が無い・壊れている・合わない。"""


def _now() -> dt.datetime:
    """今の日本時間（テストは monkeypatch か各関数の引数 now で固定する）。"""
    return dt.datetime.now(JST)


def _jst(now: dt.datetime | None) -> dt.datetime:
    if now is None:
        now = _now()
    if now.tzinfo is None:
        return now.replace(tzinfo=JST)
    return now.astimezone(JST)


# ---------------------------------------------------------------- パス


def today_dir(data_dir: Path) -> Path:
    """当日の運用データの起点 `data/today/`。"""
    return Path(data_dir) / "today"


def prepared_dir(data_dir: Path, date: dt.date) -> Path:
    return today_dir(data_dir) / "prepared" / f"{date:%Y%m%d}"


def prepared_json_path(data_dir: Path, date: dt.date) -> Path:
    return prepared_dir(data_dir, date) / PREPARED_JSON


def features_base_path(data_dir: Path, date: dt.date) -> Path:
    return prepared_dir(data_dir, date) / FEATURES_BASE


def _replace_atomic(dest: Path, write: Callable[[Path], None]) -> None:
    """dest と同じディレクトリの一時ファイルに write で書き、`os.replace` で置き換える。

    途中で失敗しても一時ファイルは消し、既存の dest は残す。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{dest.name}.{secrets.token_hex(4)}.tmp"
    try:
        write(tmp)
        os.replace(tmp, dest)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


# ---------------------------------------------------------------- 凍結した履歴


def _check_float(value: Any, what: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TodayError(f"{what} が数値でない: {value!r}")
    if not math.isfinite(value):
        raise TodayError(f"{what} が有限の数でない: {value!r}")
    return float(value)


def _require_int(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TodayError(f"{what} が整数でない: {value!r}")
    return value


def _check_int(value: Any, what: str) -> int | None:
    return None if value is None else _require_int(value, what)


def _check_keys(item: Any, keys: Iterable[str], what: str) -> Mapping[str, Any]:
    if not isinstance(item, dict):
        raise TodayError(f"{what} の要素がオブジェクトでない: {item!r}")
    want = set(keys)
    if set(item) != want:
        raise TodayError(f"{what} の要素のキーが違う: {sorted(item)}（期待 {sorted(want)}）")
    return item


class FrozenHistoryView:
    """朝に凍結した履歴の値。`HistoryView` と同じ `asof`・`racer()`・`venue()` を持つ。

    凍結していないキーを引くと TodayError（準備の後に出走表が変わったなど。prepare をやり直す）。
    `missing_ranges` は履歴の窓のうち K の無い日の範囲（`load_prepared` が prepared.json の
    history から入れる。表示用で、値の参照には使わない）。
    """

    def __init__(
        self,
        asof: dt.date,
        racers: Mapping[tuple[int | None, int], RacerStats],
        venues: Mapping[tuple[str, int, str | None], VenueStats],
        *,
        missing_ranges: Iterable[tuple[dt.date, dt.date]] = (),
    ) -> None:
        self.asof = asof
        self._racers = dict(racers)
        self._venues = dict(venues)
        self.missing_ranges: tuple[tuple[dt.date, dt.date], ...] = tuple(missing_ranges)

    @property
    def missing_days(self) -> int:
        return sum((b - a).days + 1 for a, b in self.missing_ranges)

    @classmethod
    def freeze(
        cls,
        view: HistoryView,
        entries_rows: Iterable[Mapping[str, Any]],
        races_rows: Iterable[Mapping[str, Any]],
    ) -> FrozenHistoryView:
        """view から、出走表の全 (racer_id, boat) と当日の全場 × 6 艇 × 風向 10 値を凍結する。"""
        racers: dict[tuple[int | None, int], RacerStats] = {}
        jcds: set[str] = set()
        for e in entries_rows:
            key = (e["racer_id"], e["boat"])
            if key not in racers:
                racers[key] = view.racer(*key)
            jcds.add(str(e["race_id"])[8:10])
        for r in races_rows:
            jcds.add(str(r["race_id"])[8:10])
        venues = {
            (jcd, boat, wind): view.venue(jcd, boat, wind)
            for jcd in sorted(jcds)
            for boat in BOATS
            for wind in VENUE_WIND_DIRS
        }
        return cls(view.asof, racers, venues)

    def racer(self, racer_id: int, boat: int) -> RacerStats:
        stats = self._racers.get((racer_id, boat))
        if stats is None:
            raise TodayError(f"選手 {racer_id}（{boat} 号艇）の履歴が準備に無い。{_REDO}")
        return stats

    def venue(self, jcd: str, boat: int, wind_dir: str | None) -> VenueStats:
        stats = self._venues.get((jcd, boat, wind_dir))
        if stats is None:
            raise TodayError(
                f"場 {jcd}・{boat} 号艇・風向 {wind_dir!r} の場の特性が準備に無い。{_REDO}"
            )
        return stats

    def racer_keys(self) -> list[tuple[int | None, int]]:
        return list(self._racers)

    def venue_keys(self) -> list[tuple[str, int, str | None]]:
        return list(self._venues)

    def to_payload(self) -> dict[str, Any]:
        """JSON にできる dict（`racers`・`venues`、キーの順）。"""
        racers = [
            {"racer_id": rid, "boat": boat, **{f: getattr(s, f) for f in _RACER_FIELDS}}
            for (rid, boat), s in sorted(
                self._racers.items(), key=lambda kv: (kv[0][0] is None, kv[0][0] or 0, kv[0][1])
            )
        ]
        venues = [
            {
                "jcd": jcd,
                "boat": boat,
                "wind_dir": wind,
                **{f: getattr(s, f) for f in _VENUE_FIELDS},
            }
            for (jcd, boat, wind), s in self._venues.items()
        ]
        return {"racers": racers, "venues": venues}

    @classmethod
    def from_payload(cls, asof: dt.date, payload: Mapping[str, Any]) -> FrozenHistoryView:
        """to_payload の形を検証して読む。形違いは TodayError。"""
        racers_in = payload.get("racers")
        venues_in = payload.get("venues")
        if not isinstance(racers_in, list) or not isinstance(venues_in, list):
            raise TodayError("racers・venues が配列でない")
        racers: dict[tuple[int | None, int], RacerStats] = {}
        for item in racers_in:
            r = _check_keys(item, ("racer_id", "boat", *_RACER_FIELDS), "racers")
            racer_id = _check_int(r["racer_id"], "racers.racer_id")
            boat = _require_int(r["boat"], "racers.boat")
            key = (racer_id, boat)
            if key in racers:
                raise TodayError(f"racers のキーが重複している: {key}")
            racers[key] = RacerStats(
                avg_finish_10=_check_float(r["avg_finish_10"], "racers.avg_finish_10"),
                avg_st_10=_check_float(r["avg_st_10"], "racers.avg_st_10"),
                f_count_1y=_check_int(r["f_count_1y"], "racers.f_count_1y"),
                boat_win_rate_1y=_check_float(r["boat_win_rate_1y"], "racers.boat_win_rate_1y"),
            )
        venues: dict[tuple[str, int, str | None], VenueStats] = {}
        for item in venues_in:
            v = _check_keys(item, ("jcd", "boat", "wind_dir", *_VENUE_FIELDS), "venues")
            jcd = v["jcd"]
            if not isinstance(jcd, str) or jcd not in VENUES:
                raise TodayError(f"venues.jcd が場コードでない: {jcd!r}")
            boat = _require_int(v["boat"], "venues.boat")
            wind = v["wind_dir"]
            if wind not in VENUE_WIND_DIRS:
                raise TodayError(f"venues.wind_dir が想定外: {wind!r}")
            vkey = (jcd, boat, wind)
            if vkey in venues:
                raise TodayError(f"venues のキーが重複している: {vkey}")
            venues[vkey] = VenueStats(
                boat_win_rate_1y=_check_float(v["boat_win_rate_1y"], "venues.boat_win_rate_1y"),
                wind_boat_win_rate_1y=_check_float(
                    v["wind_boat_win_rate_1y"], "venues.wind_boat_win_rate_1y"
                ),
            )
        return cls(asof, racers, venues)

    def to_json(self) -> str:
        """`asof` と to_payload を JSON の文字列にする（NaN は ValueError、LF、末尾に改行）。"""
        return _dumps({"asof": self.asof.isoformat(), **self.to_payload()})

    @classmethod
    def from_json(cls, text: str) -> FrozenHistoryView:
        data = _loads(text)
        if not isinstance(data, dict):
            raise TodayError("JSON の最上位がオブジェクトでない")
        return cls.from_payload(_parse_date(data.get("asof"), "asof"), data)


def _dumps(obj: Any) -> str:
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, indent=1) + "\n"


def _reject_constant(name: str) -> Any:
    raise TodayError(f"JSON に {name} がある（有限の数だけを許す）")


def _loads(text: str) -> Any:
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as e:
        raise TodayError(f"JSON が読めない: {e}") from e


def _parse_date(value: Any, what: str) -> dt.date:
    if not isinstance(value, str):
        raise TodayError(f"{what} が日付の文字列でない: {value!r}")
    try:
        return dt.date.fromisoformat(value)
    except ValueError as e:
        raise TodayError(f"{what} が日付でない: {value!r}") from e


# ---------------------------------------------------------------- prepared の読み書き


def history_window(date: dt.date) -> tuple[dt.date, dt.date]:
    """date の履歴の窓（両端含む）：date − HISTORY_DAYS 〜 date − 1。"""
    return date - dt.timedelta(days=features.HISTORY_DAYS), date - dt.timedelta(days=1)


def missing_ranges(date: dt.date, k_days: Iterable[dt.date]) -> list[tuple[dt.date, dt.date]]:
    """窓の暦日のうち k_days に無い日を、連続する日の範囲 (開始, 終了)（両端含む）にまとめる。"""
    lo, hi = history_window(date)
    have = set(k_days)
    out: list[tuple[dt.date, dt.date]] = []
    start: dt.date | None = None
    d = lo
    while d <= hi:
        if d in have:
            if start is not None:
                out.append((start, d - dt.timedelta(days=1)))
                start = None
        elif start is None:
            start = d
        d += dt.timedelta(days=1)
    if start is not None:
        out.append((start, hi))
    return out


def _range_text(a: dt.date, b: dt.date) -> str:
    return a.isoformat() if a == b else f"{a.isoformat()}〜{b.isoformat()}"


# 範囲の警告で先頭・末尾に表示する数
_SHOW_RANGES = 3


def _warn_missing(date: dt.date, ranges: list[tuple[dt.date, dt.date]]) -> None:
    """窓の途中の K の無い日を警告する。前日は別の警告（未公開の可能性）にするので除く。"""
    yesterday = date - dt.timedelta(days=1)
    shown: list[tuple[dt.date, dt.date]] = []
    for a, b in ranges:
        if b == yesterday:
            b = yesterday - dt.timedelta(days=1)
        if a <= b:
            shown.append((a, b))
    if not shown:
        return
    n_days = sum((b - a).days + 1 for a, b in shown)
    print(
        f"警告：履歴の窓に成績 K の無い日が {n_days} 日（{len(shown)} 範囲）ある"
        "（開催の無い日か取り逃し。取り逃しなら学習と違う履歴で特徴量を作る）"
    )
    if len(shown) <= 2 * _SHOW_RANGES:
        parts = [_range_text(a, b) for a, b in shown]
    else:
        parts = [_range_text(a, b) for a, b in shown[:_SHOW_RANGES]]
        parts.append(f"ほか {len(shown) - 2 * _SHOW_RANGES} 範囲")
        parts += [_range_text(a, b) for a, b in shown[-_SHOW_RANGES:]]
    print(f"  欠けた日：{'、'.join(parts)}")
    first, last = shown[0][0].isoformat(), shown[-1][1].isoformat()
    print("  取り込むなら（取得の後に parse）：")
    print(f"    boatev download --from {first} --to {last}")
    print(f"    boatev parse --from {first} --to {last}")
    print("  その後 boatev today --prepare を再実行する")


def _prepared_document(
    view: FrozenHistoryView, created_at: dt.datetime, k_days: list[dt.date]
) -> dict[str, Any]:
    date = view.asof
    lo, hi = history_window(date)
    ranges = missing_ranges(date, k_days)
    return {
        "format": PREPARED_FORMAT,
        "date": date.isoformat(),
        "created_at": created_at.isoformat(timespec="seconds"),
        "features_version": features.FEATURES_VERSION,
        "history": {
            "days": len(k_days),
            "first": k_days[0].isoformat() if k_days else None,
            "last": k_days[-1].isoformat() if k_days else None,
            "window_start": lo.isoformat(),
            "window_end": hi.isoformat(),
            "missing_days": sum((b - a).days + 1 for a, b in ranges),
            "missing_ranges": [[a.isoformat(), b.isoformat()] for a, b in ranges],
        },
        **view.to_payload(),
    }


def _check_history(history: Any, date: dt.date) -> list[tuple[dt.date, dt.date]]:
    """prepared.json の history の missing_days・missing_ranges を検証し、範囲を返す。

    範囲は窓の中・開始 ≤ 終了・昇順で重ならない・連続しない、件数は範囲の日数の和。
    """
    if not isinstance(history, dict):
        raise TodayError("history がオブジェクトでない")
    n = history.get("missing_days")
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise TodayError(f"history.missing_days が 0 以上の整数でない: {n!r}")
    raw = history.get("missing_ranges")
    if not isinstance(raw, list):
        raise TodayError("history.missing_ranges が配列でない")
    lo, hi = history_window(date)
    ranges: list[tuple[dt.date, dt.date]] = []
    for item in raw:
        if not isinstance(item, list) or len(item) != 2:
            raise TodayError(f"history.missing_ranges の要素が [開始, 終了] でない: {item!r}")
        a = _parse_date(item[0], "history.missing_ranges の開始")
        b = _parse_date(item[1], "history.missing_ranges の終了")
        if not lo <= a <= b <= hi:
            raise TodayError(f"history.missing_ranges の範囲が窓の中でない: {item!r}")
        if ranges and a <= ranges[-1][1] + dt.timedelta(days=1):
            raise TodayError(f"history.missing_ranges が昇順で離れていない: {item!r}")
        ranges.append((a, b))
    if sum((b - a).days + 1 for a, b in ranges) != n:
        raise TodayError("history.missing_days が missing_ranges の日数と合わない")
    return ranges


def load_prepared(cfg: Config, date: dt.date) -> FrozenHistoryView:
    """date の prepared.json を読んで凍結ビューにする。

    無い・読めない・壊れた JSON・NaN・形式違い・日付違い・features_version 違い・
    history の欠けた日の形違いは TodayError。
    """
    path = prepared_json_path(cfg.data_dir, date)
    if not path.is_file():
        raise TodayError(f"{date} の準備が無い（{path}）。boatev today --prepare を先に実行する")
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise TodayError(f"準備のファイルが読めない: {path}（{e}）。{_REDO}") from e
    try:
        data = _loads(text)
        if not isinstance(data, dict):
            raise TodayError("JSON の最上位がオブジェクトでない")
        if data.get("format") != PREPARED_FORMAT:
            raise TodayError(f"形式が {PREPARED_FORMAT} でない: {data.get('format')!r}")
        got = _parse_date(data.get("date"), "date")
        if got != date:
            raise TodayError(f"準備の日付 {got} が {date} と違う")
        if data.get("features_version") != features.FEATURES_VERSION:
            raise TodayError(
                f"準備の features_version {data.get('features_version')!r} が今の "
                f"{features.FEATURES_VERSION!r} と違う"
            )
        ranges = _check_history(data.get("history"), date)
        view = FrozenHistoryView.from_payload(date, data)
        view.missing_ranges = tuple(ranges)
        return view
    except TodayError as e:
        raise TodayError(f"準備のファイルが使えない: {path}: {e}。{_REDO}") from e


def _write_features_base(path: Path, rows: list[dict[str, Any]], date: dt.date) -> None:
    schema = features.SCHEMAS["features"].with_metadata(
        {
            "boatev.features_version": features.FEATURES_VERSION,
            "boatev.today_prepared": date.isoformat(),
        }
    )
    data = [{c: r.get(c) for c in schema.names} for r in rows]
    table = pa.Table.from_pylist(data, schema=schema)
    _replace_atomic(path, lambda tmp: pq.write_table(table, tmp))


def _write_text(path: Path, text: str) -> None:
    data = text.encode("utf-8")
    _replace_atomic(path, lambda tmp: tmp.write_bytes(data))


# ---------------------------------------------------------------- --prepare


def _fmt_time(t: dt.time | None) -> str:
    return "--:--" if t is None else f"{t:%H:%M}"


def _print_summary(
    date: dt.date,
    races: list[dict[str, Any]],
    entries: list[dict[str, Any]],
    k_days: list[dt.date],
    out_dir: Path,
) -> None:
    by_jcd: dict[str, list[dict[str, Any]]] = {}
    for r in races:
        by_jcd.setdefault(str(r["race_id"])[8:10], []).append(r)
    print(f"{date.isoformat()} の準備：{len(by_jcd)} 場 / {len(races)} レース / {len(entries)} 艇")
    for jcd in sorted(by_jcd):
        rs = by_jcd[jcd]
        closes = [r["close_time"] for r in rs if r.get("close_time") is not None]
        span = f"{_fmt_time(min(closes))}〜{_fmt_time(max(closes))}" if closes else "締切不明"
        print(f"  {jcd} {VENUES.get(jcd, '?')}：{len(rs)} R　締切 {span}")
    lo = date - dt.timedelta(days=features.HISTORY_DAYS)
    hi = date - dt.timedelta(days=1)
    print(
        f"履歴：K のある日 {len(k_days)} 日（{k_days[0].isoformat()}〜{k_days[-1].isoformat()}、"
        f"窓 {lo.isoformat()}〜{hi.isoformat()}）"
    )
    print(f"出力：{out_dir}")
    print(
        "次の手順：各レースの展示の掲載後（締切 7〜5 分前が目安）に boatev today --race <場> <R>"
        "（展示前と出たら時間をおいて再実行）"
    )


def run_prepare(
    cfg: Config,
    *,
    now: dt.datetime | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """当日（now の日本時間の日付）の番組表を取得し、直前情報以外の特徴量と凍結した履歴を書く。

    1. `download.run_download(cfg, D−1, D, today=D, pace_edges=True)`（既存の取得基盤。130・2 は
       そのまま返し、1 は警告して続ける）
    2. B(D) の TXT が無ければ終了 1（未公開）
    3. `parse.run_parse(cfg, D−1, D)`（130 はそのまま。その他の非 0 は当日の entries が読めれば
       警告して続ける）
    4. `features.history_view(data_dir, D)`（窓の K が 0 日なら終了 1。前日の K が無ければ警告）
    5〜7. 凍結ビュー → features_base.parquet → prepared.json
    8. 概要と次の手順を表示
    """
    data_dir = cfg.data_dir
    date = _jst(now).date()
    yesterday = date - dt.timedelta(days=1)
    try:
        print(f"boatev today --prepare：{date.isoformat()}（番組表 B と前日の成績 K を取得）")
        code = download.run_download(
            cfg,
            yesterday,
            date,
            today=date,
            pace_edges=True,
            session=session,
            clock=clock,
            sleep=sleep,
        )
        if code in (download.EXIT_INTERRUPTED, download.EXIT_NO_SEVENZIP):
            return code
        if code != download.EXIT_OK:
            print("警告：取得にエラーがあった（上の一覧）。取得済みのファイルで続ける")

        if lzh.extracted_txt(data_dir, "B", date) is None:
            print(
                f"{date.isoformat()} の番組表 B が無い（未公開の可能性）。"
                "時間をおいて boatev today --prepare を再実行する"
            )
            return EXIT_ERRORS

        pcode = parse.run_parse(cfg, yesterday, date)
        if pcode == parse.EXIT_INTERRUPTED:
            return EXIT_INTERRUPTED
        try:
            entries, races = features.day_inputs(data_dir, date)
        except (OSError, pa.ArrowException) as e:
            print(f"{date.isoformat()} の出走表が読めない: {e}")
            return EXIT_ERRORS
        if pcode != parse.EXIT_OK:
            print("警告：parse にエラーがあった（上の一覧）。当日の出走表は読めたので続ける")
        if not entries:
            print(f"{date.isoformat()} の出走表が 0 行。B を確かめて再実行する")
            return EXIT_ERRORS

        try:
            view, k_days = features.history_view(data_dir, date)
        except features.FeatureError as e:
            print(f"履歴を作れない: {e}")
            return EXIT_ERRORS
        if not k_days:
            print(
                f"履歴の窓（{features.HISTORY_DAYS} 日）に成績 K のある日が無い。"
                "boatev download・parse で過去の K を取り込む"
            )
            return EXIT_ERRORS
        if yesterday not in k_days:
            print(
                f"警告：前日（{yesterday.isoformat()}）の成績 K がまだ無い（未公開の可能性）。"
                f"履歴は {k_days[-1].isoformat()} までで作る"
            )
        _warn_missing(date, missing_ranges(date, k_days))

        frozen = FrozenHistoryView.freeze(view, entries, races)
        try:
            rows = features.build_day(date, entries, races, [], frozen)
        except (features.FeatureError, TodayError) as e:
            print(f"特徴量を作れない: {e}")
            return EXIT_ERRORS
        except KeyError as e:
            print(f"入力の表に列 {e} が無い。boatev parse をやり直す")
            return EXIT_ERRORS

        created_at = _jst(now)
        try:
            _write_features_base(features_base_path(data_dir, date), rows, date)
            _write_text(
                prepared_json_path(data_dir, date),
                _dumps(_prepared_document(frozen, created_at, k_days)),
            )
        except (OSError, pa.ArrowException, ValueError) as e:
            print(f"準備のファイルを書けない: {e}")
            return EXIT_ERRORS

        _print_summary(date, races, entries, k_days, prepared_dir(data_dir, date))
        return EXIT_OK
    except KeyboardInterrupt:
        print("中断した。boatev today --prepare を再実行すると続きから再開できる")
        return EXIT_INTERRUPTED


# ---------------------------------------------------------------- 予算の表示
# --race・--record・--status の最後で共通に使う


def _yen_text(v: int) -> str:
    return f"{v:,} 円"


def _signed_yen(v: int) -> str:
    return f"{v:+,} 円"


def print_budget(ms: betslog.MonthStatus) -> None:
    """当月の予算の行（推奨累計・実購入累計・残り）と当日の損益・停止を表示する。"""
    t = ms.today
    print(
        f"予算 {t:%Y-%m}：推奨累計 {_yen_text(ms.recommended_yen)} / "
        f"実購入累計 {_yen_text(ms.placed_yen)} / "
        f"残り {_yen_text(ms.remaining_yen)}（月予算 {_yen_text(ms.monthly_budget_yen)}）"
    )
    stop = "停止中（日次損切り）" if ms.daily_stopped else "停止なし"
    unsettled = (
        f"、未精算 {ms.today_unsettled_bets} 件は損失扱い" if ms.today_unsettled_bets else ""
    )
    print(
        f"当日 {t.isoformat()}：損益 {_signed_yen(ms.today_pnl_yen)}{unsettled} / {stop} / "
        f"資金 {_yen_text(ms.bankroll_yen)}"
    )
    if ms.unrecorded_bets:
        print(
            f"投票の未記録 {ms.unrecorded_bets} 件"
            "（boatev today --record <場> <R> <購入額>。買わなかったら 0）"
        )
    if ms.past_unsettled_bets:
        days = "・".join(d.isoformat() for d in ms.past_unsettled_dates)
        print(
            f"当月の過去日の未精算 {ms.past_unsettled_bets} 件（{days}）。損失扱いのまま。"
            "boatev today --settle --date YYYY-MM-DD で精算する"
        )
    if ms.previous_unsettled_bets:
        print(
            f"前月以前の未精算 {ms.previous_unsettled_bets} 件"
            "（boatev today --settle --date YYYY-MM-DD で精算する）"
        )


def _decision_line(r: Mapping[str, Any]) -> str:
    rid = str(r["race_id"])
    jcd, rno = rid[8:10], int(rid[10:12])
    head = f"  {jcd} {VENUES.get(jcd, '?')} {rno:>2}R {_fmt_time(r.get('close_time'))}"
    if r["decision"] == betslog.DECISION_SKIP:
        return f"{head}  見送り（{r.get('skip_reason') or '理由なし'}）"
    text = f"{head}  買い {r['boat']} 号艇 推奨 {_yen_text(r['stake'])}"
    placed = r.get("placed")
    if placed is None:
        text += " / 投票 未記録"
    elif placed:
        text += f" / 投票 {_yen_text(r.get('placed_stake_yen') or 0)}"
    else:
        text += " / 投票せず"
    result = r.get("result")
    if result is None:
        reason = r.get("unsettled_reason")
        text += " / 未精算" + (f"（{reason}）" if reason else "")
    else:
        text += f" / {result} 払戻 {_yen_text(r.get('payout_yen') or 0)}"
    return text


def print_day_decisions(date: dt.date, rows: Iterable[Mapping[str, Any]]) -> None:
    day = sorted(
        (r for r in rows if r.get("date") == date),
        key=lambda r: (
            r.get("close_time") is None,
            r.get("close_time") or dt.time.min,
            r["race_id"],
        ),
    )
    n_bet = sum(1 for r in day if r["decision"] == betslog.DECISION_BET)
    print(f"{date.isoformat()} の判定：買い {n_bet} 件 / 見送り {len(day) - n_bet} 件")
    for r in day:
        print(_decision_line(r))


# ---------------------------------------------------------------- --record


def _placed_text(placed: bool | None, yen: int | None) -> str:
    if placed is None:
        return "未記録"
    return f"投票 {_yen_text(yen or 0)}" if placed else "投票せず（0 円）"


def _recorded_at_text(at: Any, now: dt.datetime) -> str:
    if not isinstance(at, dt.datetime):
        return "記録時刻不明"
    at = at.astimezone(JST)
    stamp = f"{at:%H:%M}" if at.date() == now.date() else f"{at:%Y-%m-%d %H:%M}"
    return f"{stamp} 記録"


def _placed_payout(row: Mapping[str, Any], yen: int) -> int:
    """精算済みの行の実購入額での払戻（`backtest.resolve_win_payout_yen` の規則）。

    単勝特払いのレースの行は per100=70（艇によらず）なので、全艇 70 円/100 で計算される。
    """
    if yen == 0 or row.get("decision") != betslog.DECISION_BET:
        return 0
    boat = row["boat"]
    per100 = row.get("win_payout_per100")
    pay, _hit, _refund = backtest.resolve_win_payout_yen(
        yen,
        boat,
        win_payouts_by_boat={} if per100 is None else {boat: per100},
        race_canceled=row.get("race_canceled") is True,
        boat_status=row.get("status"),
    )
    return pay


def run_record(
    cfg: Config,
    jcd: str,
    rno: int,
    yen: int,
    *,
    date: dt.date | None = None,
    now: dt.datetime | None = None,
) -> int:
    """投票したか（`placed`）と実際の購入額を bets_log のそのレースの行に記録する（plan §2-12）。

    jcd は "01"〜"24"、rno は 1〜12、yen は 0 以上の unit_yen の倍数、date は今日以前
    （違えば終了 2。date の既定は今日＝日本時間）。
    0 は「買わなかった」（placed=False）。行が無い・見送りの行に 0 より大きい額は終了 1。
    推奨額より多い・当月の実購入累計が実効月予算を超える場合は警告して記録する（終了 0）。
    精算済みの行なら実購入額での払戻を計算し直す。最後に予算の行を表示する。
    自動投票はしない（記録だけ）。
    """
    rules = BettingRules.from_config(cfg)
    if not isinstance(jcd, str) or jcd not in VENUES:
        print(f"場コードは 01〜24: {jcd!r}")
        return EXIT_USAGE
    if isinstance(rno, bool) or not isinstance(rno, int) or not 1 <= rno <= 12:
        print(f"レース番号は 1〜12: {rno!r}")
        return EXIT_USAGE
    if isinstance(yen, bool) or not isinstance(yen, int) or yen < 0:
        print(f"購入額は 0 以上の整数（円）: {yen!r}")
        return EXIT_USAGE
    if yen % rules.unit_yen != 0:
        print(f"購入額は {rules.unit_yen} 円単位: {yen}")
        return EXIT_USAGE

    at = _jst(now)
    today = at.date()
    if isinstance(date, dt.datetime):
        date = date.date()
    day = today if date is None else date
    if not isinstance(day, dt.date):
        print(f"記録する日は日付: {date!r}")
        return EXIT_USAGE
    if day > today:
        print(f"記録する日 {day.isoformat()} が今日 {today.isoformat()} より後")
        return EXIT_USAGE
    rid = betslog.race_id_of(day, jcd, rno)
    label = f"{day.isoformat()} {jcd} {VENUES[jcd]} {rno}R"
    data_dir = cfg.data_dir
    try:
        with betslog.log_lock(data_dir):
            rows = betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, day)
            idx = next((i for i, r in enumerate(rows) if r["race_id"] == rid), None)
            if idx is None:
                print(
                    f"{label} の判定が bets_log に無い。"
                    f"先に boatev today --race {jcd} {rno} を実行する"
                )
                return EXIT_ERRORS
            row = dict(rows[idx])
            if row["decision"] == betslog.DECISION_SKIP and yen > 0:
                print(f"{label} は見送りの判定。購入額 {yen} 円は記録しない（買っていなければ 0）")
                return EXIT_ERRORS

            stake = row.get("stake") or 0
            if yen > stake:
                print(
                    f"警告：購入額 {_yen_text(yen)} が推奨額 {_yen_text(stake)} より多い"
                    "（記録はする）"
                )
            prev_placed = row.get("placed")
            prev_yen = row.get("placed_stake_yen")
            prev_at = row.get("placed_at")
            row["placed"] = yen > 0
            row["placed_stake_yen"] = yen
            row["placed_at"] = at
            if row.get("result") is not None:
                row["placed_payout_yen"] = _placed_payout(row, yen)
            rows[idx] = row

            all_rows = [
                r
                for r in betslog.read_all(data_dir, betslog.TABLE_BETS_LOG)
                if r.get("date") != day
            ] + rows
            placed_month = betslog.month_placed_yen(all_rows, day.year, day.month)
            if placed_month > rules.effective_monthly_yen:
                print(
                    f"警告：{day:%Y-%m} の実購入累計 {_yen_text(placed_month)} が月予算 "
                    f"{_yen_text(rules.effective_monthly_yen)} を超えた（記録はする）"
                )
            betslog.write_day(data_dir, betslog.TABLE_BETS_LOG, day, rows)
    except betslog.BetsLogError as e:
        print(f"bets_log を更新できない（記録していない）: {e}")
        return EXIT_ERRORS
    except (ValueError, backtest.BacktestDataError) as e:
        print(f"bets_log の行の精算の値が不正で払戻を計算できない（記録していない）: {e}")
        return EXIT_ERRORS
    except (OSError, pa.ArrowException) as e:
        print(f"bets_log を読み書きできない（記録していない）: {e}")
        return EXIT_ERRORS
    except KeyboardInterrupt:
        print("中断した。boatev today --record を再実行する")
        return EXIT_INTERRUPTED

    # ここからは記録を保存した後（失敗しても記録は残っていると分かるように表示する）
    new_text = _placed_text(row["placed"], yen)
    print(f"記録した：{label} {new_text}")
    if prev_placed is not None:
        prev_text = _placed_text(prev_placed, prev_yen)
        when = _recorded_at_text(prev_at, at)
        if prev_placed == row["placed"] and (prev_yen or 0) == yen:
            print(f"  前の記録と同じ：{prev_text}（{when}）")
        else:
            print(f"  前の記録：{prev_text}（{when}）→ 今回 {new_text} に置き換えた")
    if row.get("result") is not None:
        print(f"  精算済み：実購入での払戻 {_yen_text(row['placed_payout_yen'])}")
    try:
        print_budget(betslog.month_status(all_rows, rules, today))
    except (betslog.BetsLogError, ValueError) as e:
        print(
            f"記録は保存した。予算の集計・表示ができない: {e}（boatev today --status で確かめる）"
        )
        return EXIT_ERRORS
    return EXIT_OK


# ---------------------------------------------------------------- --status


def run_status(cfg: Config, *, now: dt.datetime | None = None) -> int:
    """当月の予算の消化状況と当日の判定一覧を表示する（書き込まない。plan §2-13）。"""
    rules = BettingRules.from_config(cfg)
    today = _jst(now).date()
    try:
        rows = betslog.read_all(cfg.data_dir, betslog.TABLE_BETS_LOG)
        ms = betslog.month_status(rows, rules, today)
    except betslog.BetsLogError as e:
        print(f"bets_log を集計できない: {e}")
        return EXIT_ERRORS
    except (OSError, pa.ArrowException) as e:
        print(f"bets_log を読めない: {e}")
        return EXIT_ERRORS
    print(f"boatev today --status：{today.isoformat()}（bets_log {len(rows)} 行）")
    print_budget(ms)
    print_day_decisions(today, rows)
    return EXIT_OK


# ---------------------------------------------------------------- --race
# 締切前に取ったページの置き場は data/today/pages/<kind>/<YYYYMMDD>/ （長期取得の保存先
# data/raw/pages/ には置かない。置くと boatev odds が確定オッズを取らず、pageparse が締切前の
# オッズをその日のエラーにする。plan §2-5）

# 締切のこの時間より前は「展示前の可能性」と警告する（spec：展示の掲載後、締切 7〜5 分前が目安）
EXHIBITION_WINDOW = dt.timedelta(minutes=10)
# 締切が変更されたレースで判定してよい最も早い時刻（変更後の締切の 8 分前。autorun の初回
# 締切 7 分前 + 1 分の余裕。s27）
CHANGED_CLOSE_LEAD = dt.timedelta(minutes=8)
_RACE_KINDS = ("beforeinfo", "odds")  # 取る順（オッズを判断の直前に）


class _RaceFail(Exception):
    """--race を終了 1 で止める（理由を表示済みにするための内部の例外）。"""


def today_page_path(
    data_dir: Path, kind: str, jcd: str, rno: int, date: dt.date, at: dt.datetime
) -> Path:
    """締切前に取ったページの保存先。

    `data/today/pages/<kind>/<YYYYMMDD>/<jcd>_<rno 2 桁>_<HHMMSS>.html`（at は取得時刻）。
    """
    if kind not in pages.PAGE_KINDS:
        raise ValueError(f"kind は {pages.PAGE_KINDS} のどちらか: {kind!r}")
    name = f"{jcd}_{rno:02d}_{at.astimezone(JST):%H%M%S}.html"
    return today_dir(data_dir) / "pages" / kind / f"{date:%Y%m%d}" / name


def _page_interval(cfg: Config) -> float:
    """ページの間隔（設定が下限未満・nan でも下限を割らない。fetch.RateLimiter と同じ規則）。"""
    v = cfg.page_interval_sec
    return v if v >= PAGE_INTERVAL_MIN else PAGE_INTERVAL_MIN


def _wait_until(clock: Callable[[], float], sleep: Callable[[float], None], t: float) -> None:
    while True:
        remaining = t - clock()
        if remaining <= 0:
            return
        sleep(remaining)


def _fmt_num(v: Any, digits: int) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    return f"{v:.{digits}f}"


def _opt_float(v: Any) -> float | None:
    if v is None:
        return None
    f = float(v)
    return None if math.isnan(f) else f


class _RaceClock:
    """取得の時刻（日本時間）を、開始時の now と単調時計の経過から作る（テストで固定できる）。

    start（壁時計）と mono0（単調時計）は同じ時点で取った値を渡す。
    """

    def __init__(self, start: dt.datetime, clock: Callable[[], float], mono0: float) -> None:
        self._start = start
        self._clock = clock
        self._mono0 = mono0

    def wall(self) -> dt.datetime:
        at = self._start + dt.timedelta(seconds=self._clock() - self._mono0)
        return at.replace(microsecond=0)


def _check_race_page(kind: str, resp: Any, label: str) -> bytes:
    if resp.status_code != 200:
        print(f"{label} の{_KIND_TEXT[kind]}ページが HTTP {resp.status_code}（記録していない）")
        raise _RaceFail
    body = resp.content
    if not pages.looks_like_page(kind, body):
        print(f"{label} の{_KIND_TEXT[kind]}ページの形が想定と違う（title。記録していない）")
        raise _RaceFail
    return body


_KIND_TEXT = {"beforeinfo": "直前情報", "odds": "オッズ"}


def _race_log_row(
    *,
    rid: str,
    date: dt.date,
    jcd: str,
    rno: int,
    close_time: dt.time | None,
    decided_at: dt.datetime,
    decision: betting.BetDecision,
    boats: list[int],
    p: np.ndarray,
    q: np.ndarray,
    state: betting.BudgetState,
    rules: BettingRules,
    fm: model.FundamentalModel,
    bm: blend.BlendModel,
    candidate: betting.CandidateBet | None = None,
) -> dict[str, Any]:
    """decide_bet の判定（と候補つき見送りの候補）を bets_log の 1 行にする。

    見送りは boat=None・stake=0。
    候補つきの見送り（candidate。上限・100 円未満で見送った行）は、candidate_boat と
    p_model・q_market・p_final・odds_at_bet・ev・kelly_f に候補艇の値を入れる（boat・stake・
    decision は見送りのまま）。買いの行の candidate_boat は null。
    """
    bet = decision.should_bet
    p_model = q_market = None
    candidate_boat = None
    p_final, odds_at_bet, ev, kelly_f = (
        decision.p_star,
        decision.odds,
        decision.ev,
        decision.kelly_f,
    )
    if bet:
        i = boats.index(decision.boat)
        p_model, q_market = _opt_float(p[i]), _opt_float(q[i])
    elif candidate is not None:
        i = boats.index(candidate.boat)
        p_model, q_market = _opt_float(p[i]), _opt_float(q[i])
        candidate_boat = candidate.boat
        p_final, odds_at_bet, ev = candidate.p_star, candidate.odds, candidate.ev
        if decision.reason != betting.SKIP_BELOW_MIN_UNIT:
            # 上限で止まった判定は選別の前に返るので kelly_f が無い。compute_stake_yen と同じ式
            kelly_f = betting.kelly_fraction(candidate.p_star, candidate.odds, rules.kelly)
    row: dict[str, Any] = dict.fromkeys(betslog.SCHEMAS[betslog.TABLE_BETS_LOG].names)
    row.update(
        race_id=rid,
        date=date,
        jcd=jcd,
        rno=rno,
        close_time=close_time,
        decided_at=decided_at,
        decision=betslog.DECISION_BET if bet else betslog.DECISION_SKIP,
        skip_reason=None if bet else decision.reason,
        boat=decision.boat if bet else None,
        candidate_boat=candidate_boat,
        p_model=p_model,
        p_final=_opt_float(p_final),
        q_market=q_market,
        odds_at_bet=_opt_float(odds_at_bet),
        ev=_opt_float(ev),
        kelly_f=_opt_float(kelly_f),
        stake=int(decision.stake_yen) if bet else 0,
        bankroll_yen=state.bankroll_yen,
        rules_json=betslog.rules_json(rules),
        model_sha256=fm.meta.get("model_sha256"),
        temperature=float(fm.temperature),
        alpha=float(bm.alpha),
        beta=float(bm.beta),
    )
    return row


def _skip_candidate(
    decision: betting.BetDecision,
    boats: list[int],
    ps_list: list[float | None],
    odds: list[float],
    mask: list[bool],
    rules: BettingRules,
) -> betting.CandidateBet | None:
    """上限（日次損切り・月予算）・100 円未満で見送った行に残す候補艇（無ければ None）。

    買い、または理由が `betslog.CANDIDATE_SKIP_REASONS` 以外の見送りは None。それ以外は
    decide_bet と同じ入力・同じ選別の `betting.select_candidate` で求める。100 円未満は
    decide_bet が選別を通っているので、候補が無い・(p*, オッズ, EV) が判定と違えば ValueError
    （記録しない）。
    """
    if decision.should_bet or decision.reason not in betslog.CANDIDATE_SKIP_REASONS:
        return None
    cand = betting.select_candidate(boats, ps_list, odds, rules, mask=mask)
    if decision.reason == betting.SKIP_BELOW_MIN_UNIT and (
        cand is None
        or (cand.p_star, cand.odds, cand.ev) != (decision.p_star, decision.odds, decision.ev)
    ):
        raise ValueError(
            f"100 円未満の見送りの候補が判定と合わない: 判定 "
            f"({decision.p_star}, {decision.odds}, {decision.ev}) / 候補 {cand}"
        )
    return cand


def _print_race_table(
    label: str,
    race_entries: list[dict[str, Any]],
    boats: list[int],
    mask: list[bool],
    p: np.ndarray,
    q: np.ndarray,
    ps: np.ndarray,
    odds: list[float],
    *,
    zero: list[bool] | None = None,
) -> None:
    """p・q・p*・オッズ・EV の表。mask は数値のオッズのある艇、zero は単勝 0.0（票数 0）の艇。"""
    names = {e["boat"]: e.get("name") or "" for e in race_entries}
    zero = zero if zero is not None else [False] * len(boats)
    print(f"{label}")
    print("  艇  選手            p      q      p*     オッズ  EV")
    for i, b in enumerate(boats):
        if zero[i]:
            print(
                f"  {b}   {names.get(b, ''):<12}  {_fmt_num(p[i], 3)}  {_fmt_num(None, 3)}  "
                f"{_fmt_num(ps[i], 3)}  {'0.0':>6}  {_fmt_num(None, 2)}  票数 0・候補外"
            )
            continue
        if not mask[i]:
            print(f"  {b}   {names.get(b, ''):<12}  欠場")
            continue
        ev = ps[i] * odds[i]
        print(
            f"  {b}   {names.get(b, ''):<12}  {_fmt_num(p[i], 3)}  {_fmt_num(q[i], 3)}  "
            f"{_fmt_num(ps[i], 3)}  {_fmt_num(odds[i], 1):>6}  {_fmt_num(ev, 2)}"
        )
    zero_boats = [b for i, b in enumerate(boats) if zero[i]]
    if zero_boats:
        names_text = "・".join(str(b) for b in zero_boats)
        print(f"単勝 0.0（票数 0）の {names_text} 号艇は買い目の候補から外した")


def run_race(
    cfg: Config,
    jcd: str,
    rno: int,
    *,
    now: dt.datetime | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """締切前に直前情報とオッズを 1 回ずつ取り、p・q・p*・EV・賭け金を表示して記録する。

    日付は常に当日（now の日本時間。過去日で動かす口は作らない）。plan §2-7〜11：

    1. 引数の検査（jcd 01〜24・rno 1〜12、違えば終了 2）→ role が exec でなければ取得前に終了 2
    2. 段階 1・2 のモデル（model_sha256 で組を照合）→ 当日の準備 → そのレースの出走表・締切の検査
       （締切後は取得せずに終了 1、締切 10 分より前・締切不明は警告）→ 投票済みの行があれば終了 1
       （ここまで失敗はすべて取得前）
    3. page ロック（取れなければ終了 1）の中で、ロックを取った直後に page_interval_sec 待ち、
       `Fetcher.get_page` で直前情報 → オッズを 1 回ずつ取得・検査・保存・パース
       （HTTP 200 以外・title 違い・パースエラー・締切時オッズは終了 1、記録しない。単勝 0.0 の艇
       と全艇 0.0 のページは読める。0.0 以外の 1.0 未満の表示は読めない）
    4. `features.build_day`（凍結した履歴）→ priced（数値のオッズのある艇。買い目の候補）・
       zero（単勝 0.0 = 票数 0 の艇。候補外）・欠場艇に分ける。p は出走艇（priced + zero）で
       softmax、q は priced だけで正規化（zero・欠場は NaN）、p* は priced が spec の式 × (1 − Z)
       （Z = zero の艇の p の和）、zero の艇は p のまま。priced が無ければ全艇 0.0 で
       `no_valid_runners` の見送り →
       bets_log のロックの中で `budget_state` → `decide_bet` → `apply_bet` → odds_t5・bets_log に
       書く（`betslog.write_day`）→ 表と判定・予算の行を表示
    5. 要求を 1 件でも出していれば、成功・失敗のどちらでも最後の応答から page_interval_sec 待って
       から page ロックを放す（Ctrl-C のときは待たない）。起動をまたいでもページの間隔を保つため

    自動投票はしない（表示と記録だけ）。終了コード：0 買い・見送り / 1 エラー / 2 使い方・role /
    3 展示前（直前情報に展示タイムが無い。オッズは取らず何も記録しない。展示の後に再実行）/
    4 まだ早い（締切が変更され、変更後の締切の CHANGED_CLOSE_LEAD より前に直前情報を取った。
    オッズは取らず何も記録しない）/ 130 Ctrl-C。

    締切の変更（s27）：取得前の検査は、本判定が保存した直前情報ページの「締切予定時刻」の表からの
    今の締切（`closesched.close_of`）で行う。取得した直前情報の表も当て、今の締切が番組表と違う
    ときだけ、取得時刻が今の締切以後 → 終了 1、今の締切 − CHANGED_CLOSE_LEAD より前 → 終了 4、
    その間は今の締切で判定・記録する。今の締切が番組表と同じ（表が無い・読めない・例外を含む）
    なら今までと同じ動き・同じ出力。
    """
    if not isinstance(jcd, str) or jcd not in VENUES:
        print(f"場コードは 01〜24: {jcd!r}")
        return EXIT_USAGE
    if isinstance(rno, bool) or not isinstance(rno, int) or not 1 <= rno <= 12:
        print(f"レース番号は 1〜12: {rno!r}")
        return EXIT_USAGE
    if cfg.role != "exec":
        print(
            f"machine.role={cfg.role!r} ではページを取得しない"
            "（開発PCからオッズ・直前情報ページにはアクセスしない）"
        )
        return EXIT_USAGE
    rules = BettingRules.from_config(cfg)
    clock_fn = clock if clock is not None else time.monotonic
    sleep_fn = sleep if sleep is not None else time.sleep
    # 壁時計と単調時計の基準を同じ時点で取る（取得・判定の時刻はこの 2 つから作る）
    mono0 = clock_fn()
    at = _jst(now)
    wall = _RaceClock(at, clock_fn, mono0)
    progress: dict[str, bool] = {"recorded": False}
    date = at.date()
    rid = betslog.race_id_of(date, jcd, rno)
    label = f"{date.isoformat()} {jcd} {VENUES[jcd]} {rno}R"
    data_dir = cfg.data_dir
    try:
        try:
            fm = model.load_fundamental(cfg.models_dir)
            bm = blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)
        except (model.FundamentalModelError, blend.BlendModelError) as e:
            print(f"モデルを読み込めない: {e}（boatev train を先に実行する）")
            return EXIT_ERRORS
        try:
            frozen = load_prepared(cfg, date)
        except TodayError as e:
            print(str(e))
            return EXIT_ERRORS
        try:
            entries, races = features.day_inputs(data_dir, date)
        except (OSError, pa.ArrowException) as e:
            print(f"{date.isoformat()} の出走表が読めない: {e}。{_REDO}")
            return EXIT_ERRORS
        race = next((r for r in races if r["race_id"] == rid), None)
        race_entries = [e for e in entries if e["race_id"] == rid]
        if race is None or not race_entries:
            print(f"{label} は当日の番組表に無い（場・R を確かめる）")
            return EXIT_ERRORS
        close_time = race.get("close_time")
        # 保存済みの直前情報ページからの今の締切（s27。読めない・例外は番組表の締切）
        known_close = _known_close(data_dir, date, jcd, rno, close_time)
        if close_time is None:
            print(f"警告：{label} の締切時刻が番組表に無い。締切前か自分で確かめる")
        elif known_close != close_time:
            # 締切が変更されている（s27）：変更後の締切で検査する
            assert known_close is not None
            changed = _changed_text(known_close, close_time)
            close_at = dt.datetime.combine(date, known_close, tzinfo=JST)
            if at >= close_at:
                print(
                    f"{label} は締切 {_fmt_time(known_close)} を過ぎている（{changed}）。取得しない"
                )
                return EXIT_ERRORS
            if at < close_at - EXHIBITION_WINDOW:
                print(
                    f"警告：締切 {_fmt_time(known_close)}（{changed}）の 10 分より前"
                    "（展示前の可能性）。展示の掲載後（締切 7〜5 分前が目安）に実行するのが"
                    "本来の手順"
                )
        else:
            close_at = dt.datetime.combine(date, close_time, tzinfo=JST)
            if at >= close_at:
                print(f"{label} は締切（{_fmt_time(close_time)}）を過ぎている。取得しない")
                return EXIT_ERRORS
            if at < close_at - EXHIBITION_WINDOW:
                print(
                    f"警告：締切 {_fmt_time(close_time)} の 10 分より前（展示前の可能性）。"
                    "展示の掲載後（締切 7〜5 分前が目安）に実行するのが本来の手順"
                )
        # bets_log の異常（読めない日・今日より後の行など）は取得の前に止める
        try:
            prior = betslog.read_all(data_dir, betslog.TABLE_BETS_LOG)
            betslog.budget_state(prior, rules, date, exclude_race_id=rid)
        except (betslog.BetsLogError, ValueError) as e:
            print(f"bets_log を集計できない（取得していない）: {e}")
            return EXIT_ERRORS
        except (OSError, pa.ArrowException) as e:
            print(f"bets_log を読めない（取得していない）: {e}")
            return EXIT_ERRORS
        if any(r["race_id"] == rid and r.get("placed") is True for r in prior):
            print(f"{label} は投票済み（placed=True）と記録されている。判定をやり直さない")
            return EXIT_ERRORS

        try:
            with fetch.fetch_lock(data_dir, "page"):
                return _race_locked(
                    cfg,
                    jcd,
                    rno,
                    date=date,
                    rid=rid,
                    label=label,
                    close_time=close_time,
                    known_close=known_close,
                    race_entries=race_entries,
                    races=races,
                    frozen=frozen,
                    fm=fm,
                    bm=bm,
                    rules=rules,
                    wall=wall,
                    progress=progress,
                    session=session,
                    clock=clock_fn,
                    sleep=sleep_fn,
                )
        except fetch.FetchBusy as e:
            print(f"ページを取得できない: {e}（長期の取得か別の today --race の終了を待つ）")
            return EXIT_ERRORS
    except KeyboardInterrupt:
        if progress["recorded"]:
            print(
                "中断した（判定は bets_log・odds_t5 に記録済み。再実行は不要。"
                "boatev today --status で確かめる）"
            )
        else:
            print("中断した（記録していない）。締切前なら boatev today --race を再実行する")
        return EXIT_INTERRUPTED


def _not_exhibited(label: str, jcd: str, rno: int, close_time: dt.time | None, path: Path) -> int:
    """直前情報に展示タイムがまだ無い。オッズは取らず、何も記録せず、再実行を促す。"""
    close = f"締切 {_fmt_time(close_time)}。" if close_time is not None else ""
    print(
        f"{label} は展示前（直前情報に展示タイムがまだ無い）。"
        "オッズは取っていない・記録していない。"
        f"展示の掲載後（締切 7〜5 分前が目安）に boatev today --race {jcd} {rno} を"
        "もう一度実行する。締切まで変わらなければ中止・展示なしのレースの可能性"
        f"（{close}保存した {path}）"
    )
    return EXIT_NOT_EXHIBITED


def _changed_text(close: dt.time, programmed: dt.time) -> str:
    return f"締切が {_fmt_time(close)} に変更（番組表 {_fmt_time(programmed)}）"


def _known_close(
    data_dir: Path, date: dt.date, jcd: str, rno: int, programmed: dt.time | None
) -> dt.time | None:
    """本判定が保存した直前情報ページの表からの今の締切（s27）。読めない・例外は番組表の締切。"""
    if programmed is None:
        return None
    try:
        got = closesched.close_of(programmed, closesched.venue_schedule(data_dir, date, jcd), rno)
    except Exception:
        return programmed
    return got if isinstance(got, dt.time) else programmed


def _page_close(
    text: str,
    date: dt.date,
    jcd: str,
    rno: int,
    programmed: dt.time | None,
    known: dt.time | None,
) -> dt.time | None:
    """取得した直前情報ページの表からの今の締切（s27）。表が無い・読めない・例外は known。"""
    if programmed is None:
        return programmed
    try:
        sched = closesched.parse_close_schedule(text, date, jcd)
        if sched is None:
            return known
        got = closesched.close_of(programmed, sched, rno)
    except Exception:
        return known
    return got if isinstance(got, dt.time) else known


def _check_changed_close(
    label: str,
    jcd: str,
    rno: int,
    *,
    date: dt.date,
    close_now: dt.time,
    programmed: dt.time,
    fetched_at: dt.datetime,
    path: Path,
) -> int | None:
    """締切が変更されたレースの取得後の検査（s27）。続けてよければ None、止めるなら終了コード。"""
    changed = _changed_text(close_now, programmed)
    close_at = dt.datetime.combine(date, close_now, tzinfo=JST)
    got = f"{fetched_at.astimezone(JST):%H:%M:%S}"
    if fetched_at >= close_at:
        print(
            f"{label} は締切 {_fmt_time(close_now)} を過ぎている（{changed}。取得 {got}）。"
            f"オッズは取っていない・記録していない（保存した {path}）"
        )
        return EXIT_ERRORS
    if fetched_at < close_at - CHANGED_CLOSE_LEAD:
        lead = int(CHANGED_CLOSE_LEAD.total_seconds() // 60)
        print(
            f"{label} はまだ早い（{changed}。取得 {got} が変更後の締切の {lead} 分前より前）。"
            "オッズは取っていない・記録していない。"
            f"締切 7〜5 分前に boatev today --race {jcd} {rno} をもう一度実行する"
            f"（保存した {path}）"
        )
        return EXIT_TOO_EARLY
    print(f"{label} は{changed}。変更後の締切で判定する")
    return None


def _check_reverted_close(
    label: str,
    *,
    date: dt.date,
    programmed: dt.time,
    fetched_at: dt.datetime,
    path: Path,
) -> int | None:
    """保存ページの変更が取得したページで番組表の締切に戻ったときの検査（s27）。"""
    close_at = dt.datetime.combine(date, programmed, tzinfo=JST)
    if fetched_at < close_at:
        return None
    print(
        f"{label} は締切 {_fmt_time(programmed)} を過ぎている（取得したページでは番組表の締切。"
        f"取得 {fetched_at.astimezone(JST):%H:%M:%S}）。"
        f"オッズは取っていない・記録していない（保存した {path}）"
    )
    return EXIT_ERRORS


def _race_locked(
    cfg: Config,
    jcd: str,
    rno: int,
    *,
    date: dt.date,
    rid: str,
    label: str,
    close_time: dt.time | None,
    known_close: dt.time | None,
    race_entries: list[dict[str, Any]],
    races: list[dict[str, Any]],
    frozen: FrozenHistoryView,
    fm: model.FundamentalModel,
    bm: blend.BlendModel,
    rules: BettingRules,
    wall: _RaceClock,
    progress: dict[str, bool],
    session: Any,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> int:
    """page ロックの中：両端の待ち・取得・判定・記録。

    close_time は番組表の締切、known_close は保存ページからの今の締切（s27）。取得した直前情報の
    表での今の締切が番組表と違うときだけ、その締切で検査し、以後の表示・記録に使う。
    """
    programmed = close_time
    interval = _page_interval(cfg)
    last_response: float | None = None
    interrupted = False
    try:
        # 前の保持者（長期の取得・別の --race）の最後の要求から間隔を空ける
        _wait_until(clock, sleep, clock() + interval)
        fetcher = fetch.Fetcher.from_config(cfg, session=session, clock=clock, sleep=sleep)
        parsed: dict[str, Any] = {}
        fetched_at: dict[str, dt.datetime] = {}
        for kind in _RACE_KINDS:
            url = pages.page_url(cfg.race_page_base, kind, jcd, rno, date)
            try:
                try:
                    resp = fetcher.get_page(url)
                finally:
                    last_response = clock()
            except requests.RequestException as e:
                print(f"{label} の{_KIND_TEXT[kind]}ページを取得できない: {type(e).__name__}: {e}")
                return EXIT_ERRORS
            fetched_at[kind] = wall.wall()
            try:
                body = _check_race_page(kind, resp, label)
            except _RaceFail:
                return EXIT_ERRORS
            path = today_page_path(cfg.data_dir, kind, jcd, rno, date, fetched_at[kind])
            try:
                pages.save_atomic(path, body)
            except OSError as e:
                print(f"{label} の{_KIND_TEXT[kind]}ページを保存できない: {e}（記録していない）")
                return EXIT_ERRORS
            try:
                text = parse_pages.decode_page(body)
                if kind == "beforeinfo":
                    close_now = _page_close(text, date, jcd, rno, programmed, known_close)
                    if close_now != programmed:
                        # 締切が変更されている（s27）。変更が無ければここを通らない
                        assert close_now is not None and programmed is not None
                        stop = _check_changed_close(
                            label,
                            jcd,
                            rno,
                            date=date,
                            close_now=close_now,
                            programmed=programmed,
                            fetched_at=fetched_at[kind],
                            path=path,
                        )
                        if stop is not None:
                            return stop
                        close_time = close_now
                    elif known_close != programmed and programmed is not None:
                        # 保存ページでは変更されていたが、取得したページでは番組表の締切に
                        # 戻っていた（s27）。取得前の検査は変更後の締切で通したので、番組表の
                        # 締切を過ぎた取得はここで止める（締切後の記録を作らない）
                        stop = _check_reverted_close(
                            label,
                            date=date,
                            programmed=programmed,
                            fetched_at=fetched_at[kind],
                            path=path,
                        )
                        if stop is not None:
                            return stop
                    parsed[kind] = parse_pages.parse_beforeinfo_page(text, date, jcd, rno)
                else:
                    parsed[kind] = parse_pages.parse_odds_page(
                        text,
                        date,
                        jcd,
                        rno,
                        accept_zero_votes=True,
                        accept_all_zero_votes=True,
                    )
            except parse_pages.BeforeExhibitionError:
                return _not_exhibited(label, jcd, rno, close_time, path)
            except ParseError as e:
                print(
                    f"{label} の{_KIND_TEXT[kind]}ページを読めない: {e}"
                    f"（保存した {path}。記録していない）"
                )
                return EXIT_ERRORS
            if kind == "beforeinfo" and all(b.exhibition_time is None for b in parsed[kind].boats):
                return _not_exhibited(label, jcd, rno, close_time, path)
            if kind == "odds" and parsed[kind].final:
                print(f"{label} のオッズは締切時オッズ（締切後）。記録しない")
                return EXIT_ERRORS
            if kind == "odds" and close_time != programmed and close_time is not None:
                assert programmed is not None
                # 締切が変更されたレース（s27）だけ：オッズの取得が変更後の締切以後なら記録しない。
                # 変更が無ければここを通らない
                close_at = dt.datetime.combine(date, close_time, tzinfo=JST)
                if fetched_at[kind] >= close_at:
                    print(
                        f"{label} のオッズの取得（{fetched_at[kind].astimezone(JST):%H:%M:%S}）が"
                        f"締切 {_fmt_time(close_time)} の後（"
                        f"{_changed_text(close_time, programmed)}）。"
                        f"記録しない（保存した {path}）"
                    )
                    return EXIT_ERRORS
        return _decide_and_record(
            cfg,
            jcd,
            rno,
            date=date,
            rid=rid,
            label=label,
            close_time=close_time,
            race_entries=race_entries,
            races=races,
            frozen=frozen,
            fm=fm,
            bm=bm,
            rules=rules,
            wall=wall,
            progress=progress,
            bp=parsed["beforeinfo"],
            op=parsed["odds"],
            odds_at=fetched_at["odds"],
            odds_page=today_page_path(
                cfg.data_dir, "odds", jcd, rno, date, fetched_at["odds"]
            ).name,
        )
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        # 次の保持者（待たずに始める長期の取得を含む）との間隔を、失敗の終了でも保つ
        if last_response is not None and not interrupted:
            _wait_until(clock, sleep, last_response + interval)


def _decide_and_record(
    cfg: Config,
    jcd: str,
    rno: int,
    *,
    date: dt.date,
    rid: str,
    label: str,
    close_time: dt.time | None,
    race_entries: list[dict[str, Any]],
    races: list[dict[str, Any]],
    frozen: FrozenHistoryView,
    fm: model.FundamentalModel,
    bm: blend.BlendModel,
    rules: BettingRules,
    wall: _RaceClock,
    progress: dict[str, bool],
    bp: parse_pages.BeforeInfoPage,
    op: parse_pages.OddsPage,
    odds_at: dt.datetime,
    odds_page: str | None = None,
) -> int:
    data_dir = cfg.data_dir
    before_rows = pageparse.beforeinfo_rows(bp)
    try:
        rows = features.build_day(date, race_entries, races, before_rows, frozen)
    except (features.FeatureError, TodayError, ValueError) as e:
        print(f"特徴量を作れない: {e}（記録していない）")
        return EXIT_ERRORS
    except KeyError as e:
        print(f"入力の表に列 {e} が無い。{_REDO}（記録していない）")
        return EXIT_ERRORS
    rows = [r for r in rows if r["race_id"] == rid]
    boats = [int(r["boat"]) for r in rows]
    # 艇は 3 区分：priced（数値のオッズがある艇。買い目の候補）・zero（単勝 0.0 = 票数 0 の艇。
    # 出走しているので p の分母に入るが、q・EV は無く候補にならない）・欠場艇（p・q・p* とも NaN）。
    # mask は priced（decide_bet・_skip_candidate に渡す。zero の艇は候補外）、running は出走艇
    priced = [b in op.odds for b in boats]
    zero = [b in op.zero_votes for b in boats]
    running = [a or z for a, z in zip(priced, zero, strict=True)]
    mask = priced
    odds = [op.odds.get(b, math.nan) for b in boats]
    try:
        schema = features.SCHEMAS["features"]
        table = pa.Table.from_pylist([{c: r.get(c) for c in schema.names} for r in rows], schema)
        groups = model.race_groups(np.asarray([r["race_id"] for r in rows], dtype=object))
        p = fm.win_probs(table, running)
        q = blend.market_probs(odds, groups, priced)
        if not any(zero):
            ps = bm.predict_probs(p, q, groups, priced)
        else:
            # 0.0 の艇の p* は p のまま。数値のある艇は、その中の配分を spec の式で決め、
            # 0.0 の艇の p の合計 Z を除いた (1 - Z) 倍にする（出走艇の p* の和は 1）
            z_sum = float(sum(p[i] for i, z in enumerate(zero) if z))
            ps = np.full(len(boats), np.nan)
            if any(priced):
                ps = bm.predict_probs(p, q, groups, priced) * (1.0 - z_sum)
            for i, z in enumerate(zero):
                if z:
                    ps[i] = p[i]
    except (model.FundamentalModelError, ValueError, pa.ArrowException) as e:
        print(f"勝率を計算できない: {e}（記録していない）")
        return EXIT_ERRORS

    t5_rows = [
        {
            "race_id": rid,
            "boat": b,
            "snapshot": betslog.SNAPSHOT_T5,
            "odds": v,
            "fetched_at": odds_at,
        }
        for b, v in sorted(op.odds.items())
    ]
    try:
        with betslog.log_lock(data_dir):
            all_rows = betslog.read_all(data_dir, betslog.TABLE_BETS_LOG)
            state = betslog.budget_state(all_rows, rules, date, exclude_race_id=rid)
            ps_list = [_opt_float(v) for v in ps]
            decision = betting.decide_bet(
                boats,
                ps_list,
                odds,
                rules=rules,
                state=state,
                race_date=date,
                mask=mask,
            )
            # 上限・単位・停止の検査（運用側は s09 の上限のまま。上限外しの口は無い）
            betting.apply_bet(state, date, decision, rules)
            candidate = _skip_candidate(decision, boats, ps_list, odds, mask, rules)
            row = _race_log_row(
                rid=rid,
                date=date,
                jcd=jcd,
                rno=rno,
                close_time=close_time,
                decided_at=wall.wall(),
                decision=decision,
                boats=boats,
                p=p,
                q=q,
                state=state,
                rules=rules,
                fm=fm,
                bm=bm,
                candidate=candidate,
            )
            day_rows = [r for r in all_rows if r["date"] == date]
            new_day = betslog.upsert_decision(day_rows, row)
            old_t5 = betslog.read_day(data_dir, betslog.TABLE_ODDS_T5, date)
            new_t5 = [r for r in old_t5 if r["race_id"] != rid] + t5_rows
            betslog.write_day(data_dir, betslog.TABLE_ODDS_T5, date, new_t5)
            betslog.write_day(data_dir, betslog.TABLE_BETS_LOG, date, new_day)
            progress["recorded"] = True
            all_after = [r for r in all_rows if r["date"] != date] + new_day
    except betslog.BetsLogError as e:
        print(f"bets_log に記録できない: {e}")
        return EXIT_ERRORS
    except ValueError as e:
        print(f"判定を作れない: {e}（記録していない）")
        return EXIT_ERRORS
    except (OSError, pa.ArrowException) as e:
        print(f"bets_log・odds_t5 を読み書きできない: {e}")
        return EXIT_ERRORS

    # s26 シャドー記録：全艇の p・q・p*・EV・T-5 オッズ（本判定の記録の後。配列は読むだけ）。
    # 失敗しても判定・記録・表示・終了コードは変えない（1 行だけ出す）
    try:
        shadow.write_probs(
            data_dir,
            date,
            rid,
            shadow.probs_rows(
                log_row=row,
                boats=boats,
                p=p,
                q=q,
                ps=ps,
                odds=op.odds,
                zero_votes=op.zero_votes,
                absent=op.absent,
                odds_at=odds_at,
                features_version=features.FEATURES_VERSION,
                odds_page=odds_page,
            ),
        )
    except Exception as e:
        why = " ".join(f"{type(e).__name__}: {e}".split())  # 1 行に
        print(f"[記録拡張] 全艇の記録を書けなかった（本判定は記録済み）: {why}")

    # ここからは記録の後
    _print_race_table(
        f"{label}（締切 {_fmt_time(close_time)}）",
        race_entries,
        boats,
        mask,
        p,
        q,
        ps,
        odds,
        zero=zero,
    )
    if decision.should_bet:
        print(
            f"買い：{decision.boat} 号艇 {_yen_text(decision.stake_yen)}"
            f"（EV {_fmt_num(decision.ev, 2)}・p* {_fmt_num(decision.p_star, 3)}・"
            f"オッズ {_fmt_num(decision.odds, 1)}）"
        )
    else:
        print(f"見送り（{decision.reason}）")
    try:
        print_budget(betslog.month_status(all_after, rules, date))
    except (betslog.BetsLogError, ValueError) as e:
        print(
            f"判定は記録した。予算の集計・表示ができない: {e}（boatev today --status で確かめる）"
        )
        return EXIT_ERRORS
    if decision.should_bet:
        print(f"投票したら boatev today --record {jcd} {rno} <購入額>（買わなかったら 0）")
    return EXIT_OK


# ---------------------------------------------------------------- --settle
# 翌日の照合（spec「当日の運用フロー」4、plan §2-14）。成績 K は既存の取得基盤（run_download・
# run_parse）で取り込み、確定オッズは長期の boatev odds → pageparse の出力を読むだけ
# （settle はオッズ・直前情報ページを取りに行かない）


def _ratio_text(v: float | None) -> str:
    return "-" if v is None else f"{v:.3f}"


def _pct_text(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:+.1f}%"


def _read_final_odds(data_dir: Path, date: dt.date) -> dict[tuple[str, int], float]:
    """確定オッズ（odds_win の snapshot="final"）。(race_id, 艇) → オッズ。"""
    t = parse.read_processed(
        data_dir,
        "odds_win",
        start=date,
        end=date,
        columns=("race_id", "boat", "snapshot", "odds"),
    )
    out: dict[tuple[str, int], float] = {}
    for rid, b, snap, o in zip(
        t.column("race_id").to_pylist(),
        t.column("boat").to_pylist(),
        t.column("snapshot").to_pylist(),
        t.column("odds").to_pylist(),
        strict=True,
    ):
        if snap == betslog.SNAPSHOT_FINAL and o is not None:
            out[(rid, b)] = float(o)
    return out


def _read_outcomes(data_dir: Path, date: dt.date) -> dict[str, betslog.RaceOutcome]:
    def rd(table: str, cols: tuple[str, ...]) -> pa.Table:
        return parse.read_processed(data_dir, table, start=date, end=date, columns=cols)

    return betslog.race_outcomes(
        rd("races", ("race_id", "canceled")),
        rd("results", ("race_id", "boat", "finish", "status")),
        rd("payouts", ("race_id", "bet_type", "combo", "payout_yen")),
    )


def _print_settle_summary(date: dt.date, s: betslog.DaySummary) -> None:
    print(
        f"{date.isoformat()} の照合：買い {s.bets} 件（精算 {s.settled_bets} / "
        f"未精算 {s.unsettled_bets}）/ 見送り {s.skips} 件 / "
        f"的中 {s.hits}・外れ {s.loses}・返還 {s.refunds}"
    )
    print(
        f"  推奨額ベース：賭け金 {_yen_text(s.stake_yen)} / 払戻 {_yen_text(s.payout_yen)} / "
        f"収支 {_signed_yen(s.pnl_yen)} / 回収率 {_ratio_text(s.roi)}"
    )
    print(
        f"  実購入ベース（{s.placed_bets} 件）：賭け金 {_yen_text(s.placed_stake_yen)} / "
        f"払戻 {_yen_text(s.placed_payout_yen)} / 収支 {_signed_yen(s.placed_pnl_yen)} / "
        f"回収率 {_ratio_text(s.placed_roi)}"
        + (f"（投票の未記録 {s.unrecorded_bets} 件）" if s.unrecorded_bets else "")
    )
    print(
        f"  買い目の艇の T-5 − 確定（{s.odds_compared} 件、確定オッズなし "
        f"{s.odds_missing_final} 件）：平均 {_fmt_num(s.odds_diff_mean, 2)} / "
        f"中央値 {_fmt_num(s.odds_diff_median, 2)} / "
        f"変化率（確定 ÷ T-5 − 1）の中央値 {_pct_text(s.odds_change_median)} / "
        f"確定オッズで EV ≥ {betslog.EV_KEEP_THRESHOLD:.1f} を保つ割合 "
        f"{_pct_text(s.ev_kept_share).lstrip('+')}"
    )
    print(
        f"  全艇（{s.all_compared} 艇、確定オッズなし {s.all_missing_final} 艇）："
        f"変化率の中央値 {_pct_text(s.all_change_median)}"
    )


def run_settle(
    cfg: Config,
    *,
    date: dt.date | None = None,
    now: dt.datetime | None = None,
    session: Any = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """date（既定は前日＝日本時間）の bets_log を成績で精算し、日次の収支とオッズの差を表示する。

    plan §2-14：
    1. date が今日以降なら終了 2。bets_log にその日の行が無ければ何も取らずに終了 0
    2. `download.run_download(cfg, D, D, today=今日, pace_edges=True)`（130・2 はそのまま返し、
       1 は警告して続ける）→ `parse.run_parse(cfg, D, D)`（130 はそのまま、その他は警告）
    3. results・races・payouts（`parse.read_processed`）と確定オッズ（odds_win の final）を読む
    4. bets_log のロックの中で `betslog.settle_rows` → `betslog.write_day`（その日のファイルだけ）
    5. 判定一覧・集計（`betslog.summarize_day`）を表示。確定オッズが無ければ取るためのコマンドを表示

    未精算の買いの行が残れば終了 1（再実行で精算できる）。何度でもやり直せる。
    オッズ・直前情報ページは取りに行かない。
    """
    at = _jst(now)
    today = at.date()
    if isinstance(date, dt.datetime):
        date = date.date()
    day = today - dt.timedelta(days=1) if date is None else date
    if not isinstance(day, dt.date):
        print(f"精算する日は日付: {date!r}")
        return EXIT_USAGE
    if day >= today:
        print(
            f"精算する日 {day.isoformat()} が今日 {today.isoformat()} 以降。"
            "結果は翌日に照合する（当日中の結果は取り込まない）"
        )
        return EXIT_USAGE
    data_dir = cfg.data_dir
    label = day.isoformat()
    try:
        try:
            first = betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, day)
        except (betslog.BetsLogError, OSError, pa.ArrowException) as e:
            print(f"bets_log を読めない: {e}")
            return EXIT_ERRORS
        if not first:
            print(f"{label} の判定は bets_log に無い。精算するものが無い")
            return EXIT_OK

        print(f"boatev today --settle：{label}（成績 K を取得して照合）")
        code = download.run_download(
            cfg,
            day,
            day,
            today=today,
            pace_edges=True,
            session=session,
            clock=clock,
            sleep=sleep,
        )
        if code in (download.EXIT_INTERRUPTED, download.EXIT_NO_SEVENZIP):
            return code
        if code != download.EXIT_OK:
            print("警告：取得にエラーがあった（上の一覧）。取得済みのファイルで続ける")
        pcode = parse.run_parse(cfg, day, day)
        if pcode == parse.EXIT_INTERRUPTED:
            return EXIT_INTERRUPTED
        if pcode != parse.EXIT_OK:
            print("警告：parse にエラーがあった（上の一覧）。読めた成績で照合する")

        try:
            outcomes = _read_outcomes(data_dir, day)
            final_odds = _read_final_odds(data_dir, day)
        except (OSError, pa.ArrowException, ValueError) as e:
            print(f"{label} の成績・確定オッズを読めない: {e}（boatev parse をやり直す）")
            return EXIT_ERRORS
        except (betslog.BetsLogError, backtest.BacktestDataError) as e:
            print(f"{label} の成績が不正: {e}")
            return EXIT_ERRORS

        settled_at = at.replace(microsecond=0)
        try:
            with betslog.log_lock(data_dir):
                rows = betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, day)
                t5_rows = betslog.read_day(data_dir, betslog.TABLE_ODDS_T5, day)
                new_rows = betslog.settle_rows(rows, outcomes, final_odds, settled_at)
                summary = betslog.summarize_day(new_rows, t5_rows, final_odds)
                betslog.write_day(data_dir, betslog.TABLE_BETS_LOG, day, new_rows)
        except betslog.BetsLogError as e:
            print(f"bets_log を精算できない（書いていない）: {e}")
            return EXIT_ERRORS
        except (ValueError, backtest.BacktestDataError) as e:
            print(f"払戻を計算できない（書いていない）: {e}")
            return EXIT_ERRORS
        except (OSError, pa.ArrowException) as e:
            print(f"bets_log・odds_t5 を読み書きできない（書いていない）: {e}")
            return EXIT_ERRORS
        # s26 シャドー記録：確定オッズの全艇結合（確定オッズが 1 件以上のときだけ）。
        # 失敗しても精算の結果・表示・終了コードは変えない（1 行だけ出す）
        if final_odds:
            try:
                shadow.write_final(
                    data_dir,
                    day,
                    shadow.final_rows(
                        log_rows=new_rows,
                        t5_rows=t5_rows,
                        probs=shadow.read_day(data_dir, shadow.TABLE_PROBS, day),
                        final_odds=final_odds,
                        joined_at=settled_at,
                    ),
                )
            except Exception as e:
                why = " ".join(f"{type(e).__name__}: {e}".split())  # 1 行に
                print(
                    "[記録拡張] 確定オッズの全艇結合を書けなかった（本判定の精算は記録済み）: "
                    + why
                )
    except KeyboardInterrupt:
        print("中断した。boatev today --settle を再実行する（何度でもやり直せる）")
        return EXIT_INTERRUPTED

    # ここからは精算を保存した後
    print_day_decisions(day, new_rows)
    _print_settle_summary(day, summary)
    if summary.odds_missing_final or summary.all_missing_final:
        print(
            f"確定オッズが無い（data/processed/odds_win/{day:%Y%m%d}.parquet の final）。"
            "実行PCで長期の取得が終わった後に "
            f"boatev odds --from {label} --to {label} → "
            f"boatev pageparse --from {label} --to {label} → "
            f"boatev today --settle --date {label} で集計し直す"
        )
    unsettled = [
        r for r in new_rows if r.get("decision") == betslog.DECISION_BET and r.get("result") is None
    ]
    if unsettled:
        reasons: dict[str, int] = {}
        for r in unsettled:
            key = str(r.get("unsettled_reason"))
            reasons[key] = reasons.get(key, 0) + 1
        text = "・".join(f"{k} {v} 件" for k, v in sorted(reasons.items()))
        print(
            f"未精算 {len(unsettled)} 件（{text}）。成績 K の公開・中身を確かめて "
            f"boatev today --settle --date {label} を再実行する（推測では精算しない）"
        )
        return EXIT_ERRORS
    return EXIT_OK
