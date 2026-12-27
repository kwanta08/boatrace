"""s26 シャドー記録：オッズ減衰の分析に要る記録を、本判定（ゲート 2）を変えずに足す。

置き場は `data/today/shadow/`（既存の `data/today/` の表は変えない）：

- `probs/<YYYYMMDD>.parquet`：`today --race` が bets_log・odds_t5 を書いた直後に、そのレースの
  出走表の全艇の p_model・q_market・p_final・ev・T-5 オッズとその状態・モデル版数
  （1 行 = レース × 艇）。
  同じレースの行は置き換える（`--race` の手での再実行に追従）
- `snapshots/<YYYYMMDD>.parquet`：T-10・T-2 のオッズ（1 行 = レース × ラベル × 艇 1〜6）。
  (race_id, label) ごとに、行が無ければ書く・既存が欠測で新しいのが ok なら置き換える・それ以外は
  書かない（ok は上書きしない）
- `final/<YYYYMMDD>.parquet`：確定オッズの全艇結合（1 行 = bets_log のレース × 艇 1〜6）。
  確定オッズのある `--settle` のたびに日のファイルを作り直す（派生）
- `pages/<YYYYMMDD>/`：スナップショットの生 HTML、`STOP`：あればスナップショットの子を起動しない

排他は `data/today/.locks/shadow.lock`（`betslog.log_lock` と同じ作り。取れなければ ShadowError）。
書き込みは一時ファイル → fsync → `os.replace`（`betslog._replace_atomic`）。pickle は使わない。
数値の NaN は null で書く。このモジュールの失敗は呼ぶ側（today・autorun）が受けて、本判定の記録・
終了コードを変えない。
"""

from __future__ import annotations

import contextlib
import datetime as dt
import math
import numbers
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

# betslog・fetch は変えない。原子的な置き換えと OS ファイルロックは既存の非公開関数を呼ぶ
from boatev import betslog, fetch, pageparse

JST = pageparse.JST

SHADOW_SUBDIR = "shadow"
LOCK_NAME = "shadow.lock"
STOP_NAME = "STOP"
PAGES_SUBDIR = "pages"

TABLE_PROBS = "probs"
TABLE_SNAPSHOTS = "snapshots"
TABLE_FINAL = "final"

LABEL_T10 = "T-10"
LABEL_T2 = "T-2"
LABELS: tuple[str, ...] = (LABEL_T10, LABEL_T2)
SNAPSHOT_LEAD: dict[str, dt.timedelta] = {
    LABEL_T10: dt.timedelta(minutes=10),
    LABEL_T2: dt.timedelta(minutes=2),
}

STATUS_OK = "ok"
STATUS_MISSING = "missing"
SOURCE_SNAPSHOT = "snapshot"
SOURCE_AUTORUN = "autorun"

ODDS_PRICED = "priced"  # 数値のオッズ
ODDS_ZERO = "zero_votes"  # 単勝 0.0（票数 0。候補外）
ODDS_ABSENT = "absent"  # 欠場
ODDS_UNLISTED = "unlisted"  # ページに無い
FINAL_PRICED = "priced"
FINAL_NONE = "none"  # 0.0・欠場・未取得

ROLE_BET = "bet"
ROLE_CANDIDATE = "candidate"

P_SOURCE_PROBS = "probs"
P_SOURCE_BETS_LOG = "bets_log"

REASON_AFTER_CLOSE = "after_close"
REASON_AFTER_T5 = "after_t5"
REASON_BEFORE_T5 = "before_t5"
REASON_CLOSED = "closed"
REASON_BUSY = "busy"
REASON_HTTP_ERROR = "http_error"
REASON_HTTP_STATUS = "http_status"
REASON_BAD_PAGE = "bad_page"
REASON_PARSE_ERROR = "parse_error"
REASON_SAVE_ERROR = "save_error"
REASON_NO_RACE = "no_race"
REASON_NO_CLOSE_TIME = "no_close_time"
REASON_NO_SLOT = "no_slot"
REASON_TIMEOUT = "timeout"
REASON_CHILD_ERROR = "child_error"
# 取得したページの締切予定時刻の表で、使った締切から変わっていた（s27。ok と書かない）
REASON_CLOSE_CHANGED = "close_changed"

BOATS: tuple[int, ...] = (1, 2, 3, 4, 5, 6)

TS_TYPE = betslog.TS_TYPE  # timestamp[ms, tz=+09:00]
_STR = pa.string()
_I32 = pa.int32()
_F64 = pa.float64()
_DATE = pa.date32()
_TIME = pa.time32("ms")

SCHEMAS: dict[str, pa.Schema] = {
    TABLE_PROBS: pa.schema(
        [
            ("race_id", _STR),
            ("date", _DATE),
            ("jcd", _STR),
            ("rno", _I32),
            ("close_time", _TIME),
            ("boat", _I32),
            ("decided_at", TS_TYPE),  # bets_log の行と同じ値
            ("odds_at", TS_TYPE),  # T-5 のオッズページの取得時刻（odds_t5 の fetched_at）
            ("odds_state", _STR),  # ODDS_*
            ("odds_t5", _F64),  # priced だけ
            ("p_model", _F64),
            ("q_market", _F64),  # priced だけ
            ("p_final", _F64),
            ("ev", _F64),  # priced だけ。betting と同じ Decimal(str(p)) * Decimal(str(odds))
            ("decision", _STR),
            ("skip_reason", _STR),
            ("role", _STR),  # ROLE_BET / ROLE_CANDIDATE / null
            ("model_sha256", _STR),
            ("temperature", _F64),
            ("alpha", _F64),
            ("beta", _F64),
            ("features_version", _STR),
            ("odds_page", _STR),  # 保存した T-5 のオッズページのファイル名
        ]
    ),
    TABLE_SNAPSHOTS: pa.schema(
        [
            ("race_id", _STR),
            ("date", _DATE),
            ("jcd", _STR),
            ("rno", _I32),
            ("close_time", _TIME),
            ("label", _STR),  # LABELS
            ("boat", _I32),
            ("target_at", TS_TYPE),  # 締切 − 10 分 / − 2 分
            ("fetched_at", TS_TYPE),  # 欠測は null
            ("status", _STR),  # STATUS_*
            ("reason", _STR),  # REASON_*（ok は null）
            ("odds_state", _STR),  # ok だけ
            ("odds", _F64),  # priced だけ
            ("page_file", _STR),
            ("recorded_at", TS_TYPE),
            ("source", _STR),  # SOURCE_*
        ]
    ),
    TABLE_FINAL: pa.schema(
        [
            ("race_id", _STR),
            ("date", _DATE),
            ("boat", _I32),
            ("decision", _STR),
            ("skip_reason", _STR),
            ("role", _STR),
            ("odds_t5", _F64),  # odds_t5 の表から
            ("p_final", _F64),  # probs から（無い日は bets_log の買い・候補艇だけ）
            ("p_source", _STR),  # P_SOURCE_* / null
            ("final_odds", _F64),  # processed odds_win の final
            ("final_state", _STR),  # FINAL_*
            ("joined_at", TS_TYPE),
        ]
    ),
}

_KEYS: dict[str, tuple[str, ...]] = {
    TABLE_PROBS: ("race_id", "boat"),
    TABLE_SNAPSHOTS: ("race_id", "label", "boat"),
    TABLE_FINAL: ("race_id", "boat"),
}

_RACE_ID = re.compile(r"^(\d{8})(\d{2})(\d{2})$")


class ShadowError(Exception):
    """シャドー記録の行が不正、ファイルが読めない、ロックが取れない。"""


# ---------------------------------------------------------------- パス


def shadow_dir(data_dir: Path) -> Path:
    return Path(data_dir) / betslog.TODAY_SUBDIR / SHADOW_SUBDIR


def _check_table(table: str) -> None:
    if table not in SCHEMAS:
        raise ValueError(f"table は {tuple(SCHEMAS)} のどれか: {table!r}")


def day_path(data_dir: Path, table: str, date: dt.date) -> Path:
    _check_table(table)
    return shadow_dir(data_dir) / table / f"{date:%Y%m%d}.parquet"


def pages_dir(data_dir: Path, date: dt.date) -> Path:
    return shadow_dir(data_dir) / PAGES_SUBDIR / f"{date:%Y%m%d}"


def stop_path(data_dir: Path) -> Path:
    return shadow_dir(data_dir) / STOP_NAME


def lock_path(data_dir: Path) -> Path:
    return Path(data_dir) / betslog.TODAY_SUBDIR / ".locks" / LOCK_NAME


@contextlib.contextmanager
def shadow_lock(data_dir: Path) -> Iterator[Path]:
    """shadow の読み・更新・書き込みの排他。取れなければ ShadowError。ロックファイルは消さない。"""
    path = lock_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")  # noqa: SIM115
    try:
        if not fetch._try_lock(f):
            raise ShadowError(f"別の boatev が shadow を書いている: ロックファイル {path}")
        try:
            yield path
        finally:
            with contextlib.suppress(OSError):
                fetch._unlock(f)
    finally:
        f.close()


# ---------------------------------------------------------------- 読み書き


def read_day(data_dir: Path, table: str, date: dt.date) -> list[dict[str, Any]]:
    """date の行（ファイルが無ければ空のリスト。読めない・列や型が違えば ShadowError）。"""
    path = day_path(data_dir, table, date)
    if not path.is_file():
        return []
    schema = SCHEMAS[table]
    try:
        t = pq.read_table(path)
    except (OSError, pa.ArrowException) as e:
        raise ShadowError(f"shadow の {table} のファイルが読めない: {path}（{e}）") from e
    missing = [c for c in schema.names if c not in t.column_names]
    if missing:
        raise ShadowError(f"shadow の {table} のファイルに列が無い: {path}（{missing}）")
    try:
        t = t.select(schema.names).cast(schema)
    except (pa.ArrowException, ValueError) as e:
        raise ShadowError(f"shadow の {table} のファイルの型が違う: {path}（{e}）") from e
    return t.to_pylist()


def _check_rows(table: str, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> list[dict]:
    schema = SCHEMAS[table]
    names = schema.names
    int_cols = [f.name for f in schema if pa.types.is_integer(f.type)]
    float_cols = [f.name for f in schema if pa.types.is_floating(f.type)]
    ymd = f"{date:%Y%m%d}"
    keys = _KEYS[table]
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        if not isinstance(r, Mapping):
            raise ShadowError(f"shadow の {table} の行 {i} が dict でない: {r!r}")
        extra = sorted(set(r) - set(names))
        if extra:
            raise ShadowError(f"shadow の {table} の行 {i} にスキーマに無い列がある: {extra}")
        row = {c: r.get(c) for c in names}
        for c in int_cols:
            v = row[c]
            if v is not None and (isinstance(v, bool) or not isinstance(v, numbers.Integral)):
                raise ShadowError(f"shadow の {table} の行 {i} の {c} が整数でない: {v!r}")
        for c in float_cols:
            row[c] = _opt_float(row[c])
        rid = row["race_id"]
        m = _RACE_ID.match(rid) if isinstance(rid, str) else None
        if m is None or m.group(1) != ymd:
            raise ShadowError(
                f"shadow の {table} の行 {i} の race_id が {ymd}+場+R の形でない: {rid!r}"
            )
        key = tuple(row[k] for k in keys)
        if any(v is None for v in key):
            raise ShadowError(f"shadow の {table} の行 {i} のキー {keys} に null がある: {key}")
        if key in seen:
            raise ShadowError(f"shadow の {table} のキー {keys} が重複している: {key}")
        seen.add(key)
        out.append(row)
    return sorted(out, key=lambda r: tuple(r[k] for k in keys))


def _write_day(
    data_dir: Path, table: str, date: dt.date, rows: Sequence[Mapping[str, Any]]
) -> Path:
    checked = _check_rows(table, date, rows)
    try:
        t = pa.Table.from_pylist(checked, schema=SCHEMAS[table])
    except (pa.ArrowException, TypeError, ValueError, OverflowError) as e:
        raise ShadowError(f"shadow の {table} の行をスキーマで表にできない: {e}") from e
    path = day_path(data_dir, table, date)
    betslog._replace_atomic(path, lambda f: pq.write_table(t, f))
    return path


def write_probs(
    data_dir: Path, date: dt.date, race_id: str, rows: Sequence[Mapping[str, Any]]
) -> Path:
    """そのレースの全艇の行を置き換える（ほかのレースの行は変えない。ロックの中）。"""
    other = [r for r in rows if r.get("race_id") != race_id]
    if other:
        raise ShadowError(f"probs の行に {race_id} 以外のレースがある: {other[0].get('race_id')}")
    with shadow_lock(data_dir):
        old = read_day(data_dir, TABLE_PROBS, date)
        new = [r for r in old if r["race_id"] != race_id] + [dict(r) for r in rows]
        return _write_day(data_dir, TABLE_PROBS, date, new)


def _group_key(rows: Sequence[Mapping[str, Any]]) -> tuple[str, str, str]:
    if not rows:
        raise ShadowError("スナップショットの行が空")
    keys = {(r.get("race_id"), r.get("label"), r.get("status")) for r in rows}
    if len(keys) != 1:
        raise ShadowError(f"スナップショットの行が 1 つの (race_id, label, status) でない: {keys}")
    rid, label, status = next(iter(keys))
    if label not in LABELS:
        raise ShadowError(f"スナップショットの label は {LABELS} のどれか: {label!r}")
    if status not in (STATUS_OK, STATUS_MISSING):
        raise ShadowError(f"スナップショットの status が不正: {status!r}")
    return rid, label, status


def record_snapshot(data_dir: Path, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> bool:
    """1 つの (race_id, label) の艇 1〜6 の行を書き方の規則で書く。書いたら True。

    行が無い → 書く / 新しい行の close_time が None でなく、既存の行（ok・欠測）の close_time と
    違う（締切が変わる前の行。s27）→ 置き換える / 既存が欠測で新しいのが ok → 置き換える /
    それ以外 → 書かない（ok は上書きしない。欠測は欠測を置き換えない）。
    """
    rid, label, status = _group_key(rows)
    new_close = rows[0].get("close_time")
    with shadow_lock(data_dir):
        old = read_day(data_dir, TABLE_SNAPSHOTS, date)
        mine = [r for r in old if r["race_id"] == rid and r["label"] == label]
        # 締切の分からない行（no_race・no_close_time の欠測。close_time が None）は締切の変更と
        # みなさず、s26 の規則のまま（取れていた ok を置き換えない）
        if mine and (new_close is None or all(r.get("close_time") == new_close for r in mine)):
            if status != STATUS_OK or any(r["status"] == STATUS_OK for r in mine):
                return False
        rest = [r for r in old if not (r["race_id"] == rid and r["label"] == label)]
        _write_day(data_dir, TABLE_SNAPSHOTS, date, rest + [dict(r) for r in rows])
        return True


def write_final(data_dir: Path, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> Path:
    """確定オッズの結合の日のファイルを rows で作り直す（ロックの中）。"""
    with shadow_lock(data_dir):
        return _write_day(data_dir, TABLE_FINAL, date, rows)


# ---------------------------------------------------------------- 行を作る（純粋）


def _opt_float(v: Any) -> float | None:
    if v is None:
        return None
    f = float(v)
    return None if math.isnan(f) else f


def ev_of(p: float | None, odds: float | None) -> float | None:
    """betting と同じ EV（Decimal(str(p)) * Decimal(str(odds)) を float に）。

    どちらか無ければ None。
    """
    if p is None or odds is None:
        return None
    return float(Decimal(str(p)) * Decimal(str(odds)))


def close_at_of(date: dt.date, close_time: dt.time | None) -> dt.datetime | None:
    return None if close_time is None else dt.datetime.combine(date, close_time, tzinfo=JST)


def role_boats(log_row: Mapping[str, Any]) -> dict[int, str]:
    """bets_log の行の役の艇（買い → {艇: bet}、候補つき見送り → {艇: candidate}、無ければ {}）。"""
    if log_row.get("decision") == betslog.DECISION_BET:
        b = log_row.get("boat")
        return {} if b is None else {int(b): ROLE_BET}
    c = log_row.get("candidate_boat")
    return {} if c is None else {int(c): ROLE_CANDIDATE}


def probs_rows(
    *,
    log_row: Mapping[str, Any],
    boats: Sequence[int],
    p: Sequence[float],
    q: Sequence[float],
    ps: Sequence[float],
    odds: Mapping[int, float],
    zero_votes: Iterable[int],
    absent: Iterable[int],
    odds_at: dt.datetime,
    features_version: str,
    odds_page: str | None,
) -> list[dict[str, Any]]:
    """`today --race` の判定の全艇の行（probs）。渡された配列は読むだけ（書き換えない）。

    レース・判定・モデル版数・decided_at は bets_log の行（log_row）から取る。odds は
    数値のオッズのある艇（OddsPage.odds）、zero_votes は単勝 0.0 の艇、absent は欠場艇。
    q_market・odds_t5・ev は priced の艇だけ、NaN は null。
    """
    zero = set(zero_votes)
    absent_set = set(absent)
    roles = role_boats(log_row)
    out: list[dict[str, Any]] = []
    for i, b in enumerate(boats):
        b = int(b)
        if b in odds:
            state = ODDS_PRICED
        elif b in zero:
            state = ODDS_ZERO
        elif b in absent_set:
            state = ODDS_ABSENT
        else:
            state = ODDS_UNLISTED
        priced = state == ODDS_PRICED
        o = _opt_float(odds[b]) if priced else None
        p_final = _opt_float(ps[i])
        out.append(
            {
                "race_id": log_row["race_id"],
                "date": log_row["date"],
                "jcd": log_row["jcd"],
                "rno": log_row["rno"],
                "close_time": log_row["close_time"],
                "boat": b,
                "decided_at": log_row["decided_at"],
                "odds_at": odds_at,
                "odds_state": state,
                "odds_t5": o,
                "p_model": _opt_float(p[i]),
                "q_market": _opt_float(q[i]) if priced else None,
                "p_final": p_final,
                "ev": ev_of(p_final, o) if priced else None,
                "decision": log_row["decision"],
                "skip_reason": log_row["skip_reason"],
                "role": roles.get(b),
                "model_sha256": log_row["model_sha256"],
                "temperature": log_row["temperature"],
                "alpha": log_row["alpha"],
                "beta": log_row["beta"],
                "features_version": features_version,
                "odds_page": odds_page,
            }
        )
    return out


def final_rows(
    *,
    log_rows: Iterable[Mapping[str, Any]],
    t5_rows: Iterable[Mapping[str, Any]],
    probs: Iterable[Mapping[str, Any]],
    final_odds: Mapping[tuple[str, int], float],
    joined_at: dt.datetime,
) -> list[dict[str, Any]]:
    """確定オッズの全艇結合（bets_log のその日の全レース × 艇 1〜6）。

    p_final は probs にそのレースの今の判定の行があればその行から（p_source=probs）、無ければ
    bets_log の買い・候補艇だけ（p_source=bets_log）、ほかは null。probs の decided_at が bets_log
    の行の decided_at より前なら、前の判定の行が残ったもの（`--race` の再実行で probs を
    書けなかった）なので使わない（probs は bets_log を書いた後に同じ decided_at で書くので、
    今の判定なら同じ）。
    確定オッズが無い・0.0 は final_state=none で final_odds は null。
    """
    t5 = {(r["race_id"], r["boat"]): _opt_float(r.get("odds")) for r in t5_rows}
    by_race: dict[str, dict[int, Mapping[str, Any]]] = {}
    for r in probs:
        by_race.setdefault(r["race_id"], {})[r["boat"]] = r
    out: list[dict[str, Any]] = []
    for lr in log_rows:
        rid = lr["race_id"]
        roles = role_boats(lr)
        race_probs = by_race.get(rid)
        decided = lr.get("decided_at")
        if race_probs is not None and any(
            pr.get("decided_at") is None or (decided is not None and pr["decided_at"] < decided)
            for pr in race_probs.values()
        ):
            race_probs = None  # 前の判定の probs（古い）
        for b in BOATS:
            if race_probs is not None:
                pr = race_probs.get(b)
                p_final = None if pr is None else _opt_float(pr.get("p_final"))
                p_source = P_SOURCE_PROBS if p_final is not None else None
            elif b in roles:
                p_final = _opt_float(lr.get("p_final"))
                p_source = P_SOURCE_BETS_LOG if p_final is not None else None
            else:
                p_final = p_source = None
            fo = _opt_float(final_odds.get((rid, b)))
            if fo is not None and fo <= 0.0:
                fo = None
            out.append(
                {
                    "race_id": rid,
                    "date": lr["date"],
                    "boat": b,
                    "decision": lr.get("decision"),
                    "skip_reason": lr.get("skip_reason"),
                    "role": roles.get(b),
                    "odds_t5": t5.get((rid, b)),
                    "p_final": p_final,
                    "p_source": p_source,
                    "final_odds": fo,
                    "final_state": FINAL_PRICED if fo is not None else FINAL_NONE,
                    "joined_at": joined_at,
                }
            )
    return out


def missing_rows(
    *,
    race_id: str,
    date: dt.date,
    jcd: str,
    rno: int,
    close_time: dt.time | None,
    label: str,
    reason: str,
    source: str,
    recorded_at: dt.datetime,
) -> list[dict[str, Any]]:
    """(race_id, label) の艇 1〜6 の欠測の行（target_at は締切から。締切が無ければ null）。"""
    if label not in LABELS:
        raise ValueError(f"label は {LABELS} のどれか: {label!r}")
    close_at = close_at_of(date, close_time)
    target = None if close_at is None else close_at - SNAPSHOT_LEAD[label]
    return [
        {
            "race_id": race_id,
            "date": date,
            "jcd": jcd,
            "rno": rno,
            "close_time": close_time,
            "label": label,
            "boat": b,
            "target_at": target,
            "fetched_at": None,
            "status": STATUS_MISSING,
            "reason": reason,
            "odds_state": None,
            "odds": None,
            "page_file": None,
            "recorded_at": recorded_at,
            "source": source,
        }
        for b in BOATS
    ]


# ---------------------------------------------------------------- 検査・まとめ


def check_order(
    snap_rows: Iterable[Mapping[str, Any]],
    t5_rows: Iterable[Mapping[str, Any]],
    closes: Mapping[str, dt.datetime],
) -> list[str]:
    """レースごとに ok の T-10 < T-5（odds_t5 の fetched_at）< ok の T-2 < 締切、すべての取得時刻
    < 締切を検査する。違反の説明（race_id を含む）のリスト。欠測の行は時刻が無いので検査の外。
    """
    times: dict[str, dict[str, set[dt.datetime]]] = {}
    for r in snap_rows:
        if r.get("status") != STATUS_OK or r.get("fetched_at") is None:
            continue
        times.setdefault(r["race_id"], {}).setdefault(r["label"], set()).add(r["fetched_at"])
    for r in t5_rows:
        if r.get("fetched_at") is None:
            continue
        times.setdefault(r["race_id"], {}).setdefault("T-5", set()).add(r["fetched_at"])
    order = (LABEL_T10, "T-5", LABEL_T2)
    out: list[str] = []
    for rid in sorted(times):
        by = times[rid]
        for ai, a in enumerate(order):
            for b in order[ai + 1 :]:
                for ta in sorted(by.get(a, ())):
                    for tb in sorted(by.get(b, ())):
                        if not ta < tb:
                            out.append(
                                f"{rid}: {a} の取得 {ta.isoformat()} が {b} の取得 "
                                f"{tb.isoformat()} より前でない"
                            )
        close = closes.get(rid)
        if close is not None:
            for a in order:
                for ta in sorted(by.get(a, ())):
                    if not ta < close:
                        out.append(
                            f"{rid}: {a} の取得 {ta.isoformat()} が締切 {close.isoformat()} "
                            "より前でない"
                        )
    return out


@dataclass
class DayReport:
    date: dt.date
    bets_races: int = 0
    probs_races: int = 0
    snap_ok: dict[str, int] = field(default_factory=dict)
    snap_missing: dict[str, dict[str, int]] = field(default_factory=dict)
    order_violations: int = 0
    errors: list[str] = field(default_factory=list)

    def text(self) -> str:
        parts = [f"全艇の記録 {self.probs_races}/{self.bets_races} レース"]
        for label in LABELS:
            miss = self.snap_missing.get(label, {})
            n_miss = sum(miss.values())
            detail = "・".join(f"{k} {v}" for k, v in sorted(miss.items()))
            parts.append(
                f"{label} 取得 {self.snap_ok.get(label, 0)}・欠測 {n_miss}"
                + (f"（{detail}）" if detail else "")
            )
        parts.append(f"順序の違反 {self.order_violations}")
        if self.errors:
            parts.append("読めない: " + "・".join(self.errors))
        return f"スナップショット {self.date.isoformat()}: " + " / ".join(parts)


def day_report(data_dir: Path, date: dt.date) -> DayReport:
    """その日の記録のまとめ（bets_log・probs のレース数、ラベルごとの ok・欠測（理由別）、
    順序の違反の数）。(レース, ラベル) を 1 と数える。読めない表は空として数え、errors に残す。
    """
    rep = DayReport(date=date)

    def rd(what: str, fn) -> list[dict[str, Any]]:
        try:
            return fn()
        except (ShadowError, betslog.BetsLogError, OSError, pa.ArrowException) as e:
            rep.errors.append(f"{what}（{e}）")
            return []

    bets = rd("bets_log", lambda: betslog.read_day(data_dir, betslog.TABLE_BETS_LOG, date))
    t5 = rd("odds_t5", lambda: betslog.read_day(data_dir, betslog.TABLE_ODDS_T5, date))
    probs = rd(TABLE_PROBS, lambda: read_day(data_dir, TABLE_PROBS, date))
    snaps = rd(TABLE_SNAPSHOTS, lambda: read_day(data_dir, TABLE_SNAPSHOTS, date))

    rep.bets_races = len({r["race_id"] for r in bets})
    # 今の判定の probs だけを数える（decided_at が bets_log の行より前の probs は前の判定の残り。
    # final_rows と同じ条件）
    decided = {r["race_id"]: r.get("decided_at") for r in bets}
    current: dict[str, list[dict[str, Any]]] = {}
    stale: set[str] = set()
    for r in probs:
        rid = r["race_id"]
        if rid not in decided:
            continue
        d = decided[rid]
        if r.get("decided_at") is None or (d is not None and r["decided_at"] < d):
            stale.add(rid)
        current.setdefault(rid, []).append(r)
    for rid in stale:
        current.pop(rid, None)
    rep.probs_races = len(current)
    status: dict[tuple[str, str], tuple[str, str | None]] = {}
    for r in snaps:
        key = (r["race_id"], r["label"])
        if r["status"] == STATUS_OK or key not in status:
            status[key] = (r["status"], r["reason"])
    for (_, label), (st, reason) in sorted(status.items()):
        if st == STATUS_OK:
            rep.snap_ok[label] = rep.snap_ok.get(label, 0) + 1
        else:
            m = rep.snap_missing.setdefault(label, {})
            k = str(reason)
            m[k] = m.get(k, 0) + 1
    closes: dict[str, dt.datetime] = {}
    for r in [*bets, *snaps]:
        c = close_at_of(date, r.get("close_time"))
        if c is not None:
            closes.setdefault(r["race_id"], c)
    # odds_t5 に行の無いレース（全艇 0.0 の見送り）は、今の判定の probs の odds_at（T-5 のオッズ
    # ページの取得時刻）を T-5 の時刻として補う
    t5_races = {r["race_id"] for r in t5}
    extra_t5 = [
        {"race_id": rid, "fetched_at": rows[0].get("odds_at")}
        for rid, rows in sorted(current.items())
        if rid not in t5_races and rows[0].get("odds_at") is not None
    ]
    rep.order_violations = len(check_order(snaps, [*t5, *extra_t5], closes))
    return rep
