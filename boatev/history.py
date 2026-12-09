"""K（競走成績）の履歴を日ごとに足していき、選手の履歴・場の特性の集計値を返す。

時点ルール 1（spec「特徴量設計」）：履歴・場の特性は、そのレース日 D の前日までの成績だけで
計算する。窓は `D − days 日 ≤ d ≤ D − 1 日`（既定 365 日）。使い方は「D の特徴量を作る
（`snapshot(D)` で参照）→ D の K を `add_day` で足す」の順。

「走」は results の行で status が K（欠場）でないもの（F・L・S・完走）。選手の走の順序は
(日付, race_id)。集計値の定義は plan（s05-features）の「履歴の定義」：

- avg_finish_10：窓の中の最後の last_n 走の着順の平均（finish が null の走は 6）
- avg_st_10：同じ last_n 走のうち status が F・L でなく st が null でない走の st の平均
- f_count_1y：窓の中の status=F の数（走が 0 なら null）
- boat_win_rate_1y：窓の中の同じ艇番の走のうち finish=1 の割合
- 場×艇番・場×風向×艇番の 1 着率（同着の 1 着は両艇とも 1 着）

計算量：1 走の追加・削除は償却 O(1)（選手ごとの両端キュー＋件数のカウンタ、場の集計は
日ごとの寄与を持って窓から出るときに引く）。参照は O(last_n)。依存は標準ライブラリだけ。
"""

from __future__ import annotations

import datetime as dt
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

# finish が null の走（F・L・S）の着順として数える値
NULL_FINISH = 6
# 走に数えない status（欠場）
ABSENT_STATUS = "K"
# 平均 ST から除く status（F は st が負、L は出遅れで大きい）
ST_EXCLUDED_STATUS = frozenset({"F", "L"})


@dataclass(frozen=True)
class RacerStats:
    """選手の履歴の集計値。該当する走が無い項目は None。"""

    avg_finish_10: float | None
    avg_st_10: float | None
    f_count_1y: int | None
    boat_win_rate_1y: float | None


@dataclass(frozen=True)
class VenueStats:
    """場の特性の集計値。該当する走が無い項目は None。"""

    boat_win_rate_1y: float | None
    wind_boat_win_rate_1y: float | None


@dataclass(frozen=True)
class _Run:
    """選手の 1 走。着順は null を 6 に置き換えた値、st は平均 ST に使えないとき None。"""

    finish: int
    st: float | None
    boat: int
    win: bool
    is_f: bool


@dataclass
class _RacerState:
    """1 人の選手の窓の中の走（古い順）と件数のカウンタ。"""

    runs: deque[_Run] = field(default_factory=deque)
    f_count: int = 0
    # 艇番 → [走の数, 1 着の数]
    by_boat: dict[int, list[int]] = field(default_factory=dict)


@dataclass
class _Day:
    """1 日分の寄与。窓から出るときにこれを引く。"""

    date: dt.date
    # その日に走った選手（走の順に。選手のキューの左端から同じ数だけ取り除く）
    racer_ids: list[int]
    # (jcd, boat) → [走の数, 1 着の数]
    venue: dict[tuple[str, int], list[int]]
    # (jcd, wind_dir, boat) → [走の数, 1 着の数]
    venue_wind: dict[tuple[str, str, int], list[int]]


def _rate(counts: list[int] | None) -> float | None:
    if not counts or counts[0] == 0:
        return None
    return counts[1] / counts[0]


def _add_counts(target: dict[Any, list[int]], key: Any, runs: int, wins: int) -> None:
    c = target.get(key)
    if c is None:
        target[key] = [runs, wins]
    else:
        c[0] += runs
        c[1] += wins


def _sub_counts(target: dict[Any, list[int]], key: Any, runs: int, wins: int) -> None:
    c = target[key]
    c[0] -= runs
    c[1] -= wins
    if c[0] == 0:
        del target[key]


class History:
    """K の履歴。日付の昇順に 1 日ずつ `add_day` で足し、`snapshot(asof)` で参照する。"""

    def __init__(self, days: int = 365, last_n: int = 10) -> None:
        if days < 1:
            raise ValueError(f"days は 1 以上: {days}")
        if last_n < 1:
            raise ValueError(f"last_n は 1 以上: {last_n}")
        self.days = days
        self.last_n = last_n
        self._days: deque[_Day] = deque()
        self._racers: dict[int, _RacerState] = {}
        self._venue: dict[tuple[str, int], list[int]] = {}
        self._venue_wind: dict[tuple[str, str, int], list[int]] = {}
        self._last_added: dt.date | None = None
        self._last_asof: dt.date | None = None
        # add_day・snapshot のたびに上げる。古い HistoryView の参照を拒むのに使う
        self._generation = 0

    def add_day(
        self,
        date: dt.date,
        results_rows: Iterable[Mapping[str, Any]],
        races_rows: Iterable[Mapping[str, Any]],
    ) -> None:
        """その日の K（results の行・races の行）を足す。日付は前に足した日より厳密に後。"""
        if self._last_added is not None and date <= self._last_added:
            raise ValueError(f"add_day の日付が増えていない: {date}（前回 {self._last_added}）")
        prefix = f"{date:%Y%m%d}"
        wind_of: dict[str, str | None] = {}
        for r in races_rows:
            wind_of[r["race_id"]] = r.get("wind_dir")
        rows = [r for r in results_rows if r.get("status") != ABSENT_STATUS]
        for r in rows:
            if not str(r["race_id"]).startswith(prefix):
                raise ValueError(f"race_id {r['race_id']} が日付 {date} のものでない")
        # 同じ日の走は race_id 順（同じレースの中は艇番順。選手は 1 レースに 1 回だけ）
        rows.sort(key=lambda r: (r["race_id"], r["boat"]))

        day = _Day(date=date, racer_ids=[], venue={}, venue_wind={})
        for r in rows:
            race_id: str = r["race_id"]
            boat: int = r["boat"]
            finish = r.get("finish")
            status = r.get("status")
            win = finish == 1
            jcd = race_id[8:10]
            _add_counts(day.venue, (jcd, boat), 1, int(win))
            wind = wind_of.get(race_id)
            if wind is not None:
                _add_counts(day.venue_wind, (jcd, wind, boat), 1, int(win))

            racer_id = r.get("racer_id")
            if racer_id is None:
                continue
            st = r.get("st")
            run = _Run(
                finish=NULL_FINISH if finish is None else finish,
                st=None if status in ST_EXCLUDED_STATUS or st is None else st,
                boat=boat,
                win=win,
                is_f=status == "F",
            )
            state = self._racers.get(racer_id)
            if state is None:
                state = self._racers[racer_id] = _RacerState()
            state.runs.append(run)
            state.f_count += int(run.is_f)
            _add_counts(state.by_boat, boat, 1, int(win))
            day.racer_ids.append(racer_id)

        for key, (n, w) in day.venue.items():
            _add_counts(self._venue, key, n, w)
        for key, (n, w) in day.venue_wind.items():
            _add_counts(self._venue_wind, key, n, w)
        self._days.append(day)
        self._last_added = date
        self._generation += 1

    def snapshot(self, asof: dt.date) -> HistoryView:
        """asof の日の特徴量に使う参照を返す。

        窓（asof − days 日 〜 asof − 1 日）より前の日はここで捨てる。
        足した日のどれかが asof 以降、または asof が前回の snapshot より前なら ValueError。
        返した HistoryView は、次に add_day か snapshot を呼ぶと使えなくなる。
        """
        if self._last_added is not None and self._last_added >= asof:
            raise ValueError(
                f"asof {asof} 以降の日（{self._last_added}）が足されている（時点ルール 1）"
            )
        if self._last_asof is not None and asof < self._last_asof:
            raise ValueError(f"snapshot の asof が戻っている: {asof}（前回 {self._last_asof}）")
        cutoff = asof - dt.timedelta(days=self.days)
        while self._days and self._days[0].date < cutoff:
            self._drop(self._days.popleft())
        self._last_asof = asof
        self._generation += 1
        return HistoryView(self, self._generation, asof)

    def _drop(self, day: _Day) -> None:
        for racer_id in day.racer_ids:
            state = self._racers[racer_id]
            run = state.runs.popleft()
            state.f_count -= int(run.is_f)
            _sub_counts(state.by_boat, run.boat, 1, int(run.win))
            if not state.runs:
                del self._racers[racer_id]
        for key, (n, w) in day.venue.items():
            _sub_counts(self._venue, key, n, w)
        for key, (n, w) in day.venue_wind.items():
            _sub_counts(self._venue_wind, key, n, w)


class HistoryView:
    """`History.snapshot` の結果。asof の前日までの窓の集計値を返す。"""

    def __init__(self, history: History, generation: int, asof: dt.date) -> None:
        self._history = history
        self._generation = generation
        self.asof = asof

    def _check(self) -> History:
        if self._history._generation != self._generation:
            raise RuntimeError("この HistoryView の後に History が変わった（snapshot をやり直す）")
        return self._history

    def racer(self, racer_id: int, boat: int) -> RacerStats:
        """選手の履歴。走が 0 なら 4 項目とも None。"""
        h = self._check()
        state = h._racers.get(racer_id)
        if state is None or not state.runs:
            return RacerStats(None, None, None, None)
        finish_sum = 0
        n = 0
        st_sum = 0.0
        st_n = 0
        for run in islice(reversed(state.runs), h.last_n):
            finish_sum += run.finish
            n += 1
            if run.st is not None:
                st_sum += run.st
                st_n += 1
        return RacerStats(
            avg_finish_10=finish_sum / n,
            avg_st_10=st_sum / st_n if st_n else None,
            f_count_1y=state.f_count,
            boat_win_rate_1y=_rate(state.by_boat.get(boat)),
        )

    def venue(self, jcd: str, boat: int, wind_dir: str | None) -> VenueStats:
        """場の特性。jcd は race_id の場コード（2 桁の文字列）、wind_dir は K の文字列か None。"""
        h = self._check()
        wind_rate = None if wind_dir is None else _rate(h._venue_wind.get((jcd, wind_dir, boat)))
        return VenueStats(
            boat_win_rate_1y=_rate(h._venue.get((jcd, boat))),
            wind_boat_win_rate_1y=wind_rate,
        )
