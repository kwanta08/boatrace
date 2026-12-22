"""bets_log と締切前オッズ（odds_t5）の保存と、bets_log からの予算の状態（spec「データ仕様」
「買い目決定と資金管理」、plan s11 §2-5・§2-10・§2-11）。

保存先は `data/today/` の下（`boatev.today.today_dir` と同じ起点。today がこのモジュールを
読み込むので、循環を避けて起点の名前だけをここにも持つ）：

- `data/today/bets_log/<YYYYMMDD>.parquet`：1 行 = 1 レースの判定（買い・見送りとも）。
  見送りの行には、上限（日次損切り・月予算）と 100 円未満で見送った候補の艇を
  `candidate_boat` に残す（買いの行は null。`candidate_boat_of` で読む）。
  `candidate_boat` の無い旧形式のファイルは null で補って読み、書き直すと今の形式になる
- `data/today/odds_t5/<YYYYMMDD>.parquet`：締切前に取ったオッズ（`pageparse.SCHEMAS["odds_win"]`
  と同じ列、`snapshot="T-5"`）
- `data/today/.locks/bets_log.lock`：bets_log の読み・更新・書き込みの排他

bets_log は取り直せない記録。書き込みは同じディレクトリの一時ファイル → `os.replace`
（途中で落ちても前の版が残る）。pickle は使わない。

予算の状態（`budget_state`）は当月の行から作る。過去の行は判定したときのルールで
`decide_bet`・`apply_bet` を通っているので、今のルールで検証し直さない（設定を途中で変えても
止まらない）。上限・単位・停止の検査は今の判定（`decide_bet`・`apply_bet`）にだけ掛かる。

翌日の照合（`--settle`）の純粋部分：`race_outcomes`（parse の races・results・payouts →
レースごとの成績）、`settle_rows`（払戻は `backtest.resolve_win_payout_yen` をそのまま使う）、
`summarize_day`（日次収支と「T-5 − 確定」のオッズの差）。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import math
import numbers
import os
import re
import secrets
import statistics
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import pyarrow as pa
import pyarrow.parquet as pq

# fetch.py は実行中の長期取得が次の段で読み込むので変えない（plan §3）。OS ファイルロックは
# 汎用化せずに fetch の既存の非公開関数 `_try_lock`・`_unlock` をそのまま呼ぶ
from boatev import backtest, betting, fetch, pageparse
from boatev.betting import BettingRules, BudgetState

TODAY_SUBDIR = "today"  # boatev.today.today_dir と同じ（tests で一致を確かめる）
LOCK_NAME = "bets_log.lock"

TABLE_BETS_LOG = "bets_log"
TABLE_ODDS_T5 = "odds_t5"

DECISION_BET = "bet"
DECISION_SKIP = "skip"
DECISIONS: tuple[str, ...] = (DECISION_BET, DECISION_SKIP)

RESULT_HIT = "hit"
RESULT_LOSE = "lose"
RESULT_REFUND = "refund"
RESULTS: tuple[str, ...] = (RESULT_HIT, RESULT_LOSE, RESULT_REFUND)

UNSETTLED_NO_RESULTS = "no_results"  # K にそのレースの結果が無い（中止でもない）
UNSETTLED_NO_WINNER = "no_winner"  # 結果はあるが 1 着の艇が無い（不成立など、中止でもない）
UNSETTLED_NO_RESULT_ROW = "no_result_row"  # 結果はあるが買った艇の行が無い
UNSETTLED_NO_PAYOUT = "no_payout"  # 買った艇が 1 着なのに単勝払戻が無い
UNSETTLED_REASONS: tuple[str, ...] = (
    UNSETTLED_NO_RESULTS,
    UNSETTLED_NO_WINNER,
    UNSETTLED_NO_RESULT_ROW,
    UNSETTLED_NO_PAYOUT,
)

SNAPSHOT_FINAL = "final"
EV_KEEP_THRESHOLD = 1.0  # 確定オッズで計算し直した EV がこれ以上を保つ割合を集計する

SNAPSHOT_T5 = "T-5"

# candidate_boat を持てる見送りの理由（選別を通った候補があったのに、上限・単位で見送った）
CANDIDATE_SKIP_REASONS: tuple[str, ...] = (
    betting.SKIP_BELOW_MIN_UNIT,
    betting.SKIP_DAILY_STOP_LOSS,
    betting.SKIP_MONTHLY_BUDGET_EXHAUSTED,
)

TS_TYPE = pageparse.FETCHED_AT_TYPE  # timestamp[ms, tz=+09:00]
_STR = pa.string()
_I32 = pa.int32()
_I64 = pa.int64()
_F64 = pa.float64()
_BOOL = pa.bool_()

SCHEMAS: dict[str, pa.Schema] = {
    TABLE_BETS_LOG: pa.schema(
        [
            # レース
            ("race_id", _STR),  # YYYYMMDD + jcd 2 桁 + rno 2 桁
            ("date", pa.date32()),
            ("jcd", _STR),
            ("rno", _I32),
            ("close_time", pa.time32("ms")),
            # 判定（システムの出力）
            ("decided_at", TS_TYPE),
            ("decision", _STR),  # bet / skip
            ("skip_reason", _STR),  # betting.SKIP_* など（買いは null）
            ("boat", _I32),  # 買った艇。見送りは null
            # 見送りの行で、選別（EV・最低勝率・オッズ上限）を通った候補艇。買いの行は null。
            # 値があるとき p_model・p_final・q_market・odds_at_bet・ev・kelly_f は候補艇の値
            ("candidate_boat", _I32),
            ("p_model", _F64),
            ("p_final", _F64),  # p*
            ("q_market", _F64),
            ("odds_at_bet", _F64),
            ("ev", _F64),
            ("kelly_f", _F64),
            ("stake", _I64),  # システムの推奨額（見送りは 0）
            ("bankroll_yen", _I64),  # 判定時の資金
            ("rules_json", _STR),  # 判定時の BettingRules（dataclasses.asdict の JSON）
            ("model_sha256", _STR),
            ("temperature", _F64),
            ("alpha", _F64),
            ("beta", _F64),
            # 本人の記録（--record）
            ("placed", _BOOL),  # null = 未記録
            ("placed_stake_yen", _I64),
            ("placed_at", TS_TYPE),
            # 精算（--settle）
            ("status", _STR),  # 買った艇の results.status（K/F/L/S、無ければ null）
            ("race_canceled", _BOOL),
            ("finish", _I32),
            # 買った艇の単勝払戻（100 円あたり、無ければ null）。単勝特払いのレースは艇によらず 70
            ("win_payout_per100", _I64),
            ("result", _STR),  # hit / lose / refund（未精算は null）
            ("payout_yen", _I64),  # 推奨額での払戻
            ("placed_payout_yen", _I64),  # 実購入額での払戻
            ("final_odds", _F64),
            ("settled_at", TS_TYPE),
            # 未精算の理由 UNSETTLED_REASONS（no_results / no_winner / no_result_row / no_payout）。
            # 精算済みは null
            ("unsettled_reason", _STR),
        ]
    ),
    TABLE_ODDS_T5: pageparse.SCHEMAS["odds_win"],
}

_KEYS: dict[str, tuple[str, ...]] = {
    TABLE_BETS_LOG: ("race_id",),
    TABLE_ODDS_T5: ("race_id", "boat"),
}

# 後から足した列（旧形式のファイルに無くてもよい。読むときに null で補う）
_ADDED_COLUMNS: dict[str, tuple[str, ...]] = {
    TABLE_BETS_LOG: ("candidate_boat",),
    TABLE_ODDS_T5: (),
}

_FILE_NAME = re.compile(r"^(\d{8})\.parquet$")
_RACE_ID = re.compile(r"^(\d{8})(\d{2})(\d{2})$")


class BetsLogError(Exception):
    """bets_log・odds_t5 の行が不正、ファイルが読めない、ロックが取れない。"""


# ---------------------------------------------------------------- パス


def table_dir(data_dir: Path, table: str) -> Path:
    _check_table(table)
    return Path(data_dir) / TODAY_SUBDIR / table


def day_path(data_dir: Path, table: str, date: dt.date) -> Path:
    return table_dir(data_dir, table) / f"{date:%Y%m%d}.parquet"


def lock_path(data_dir: Path) -> Path:
    return Path(data_dir) / TODAY_SUBDIR / ".locks" / LOCK_NAME


def race_id_of(date: dt.date, jcd: str, rno: int) -> str:
    return f"{date:%Y%m%d}{jcd}{rno:02d}"


def rules_json(rules: BettingRules) -> str:
    """判定時の買い目ルールを行に残す形（キー順を固定した JSON 文字列）。"""
    return json.dumps(dataclasses.asdict(rules), sort_keys=True, allow_nan=False)


def _check_table(table: str) -> None:
    if table not in SCHEMAS:
        raise ValueError(f"table は {tuple(SCHEMAS)} のどれか: {table!r}")


# ---------------------------------------------------------------- 読み書き


def _read_file(path: Path, table: str) -> list[dict[str, Any]]:
    schema = SCHEMAS[table]
    try:
        t = pq.read_table(path)
    except (OSError, pa.ArrowException) as e:
        raise BetsLogError(f"{table} のファイルが読めない: {path}（{e}）") from e
    added = _ADDED_COLUMNS[table]
    missing = [c for c in schema.names if c not in t.column_names and c not in added]
    if missing:
        raise BetsLogError(f"{table} のファイルに列が無い: {path}（{missing}）")
    try:
        for c in added:
            if c not in t.column_names:
                t = t.append_column(schema.field(c), pa.nulls(t.num_rows, schema.field(c).type))
        t = t.select(schema.names).cast(schema)
    except (pa.ArrowException, ValueError) as e:
        raise BetsLogError(f"{table} のファイルの型が違う: {path}（{e}）") from e
    return t.to_pylist()


def read_day(data_dir: Path, table: str, date: dt.date) -> list[dict[str, Any]]:
    """date の行（ファイルが無ければ空のリスト）。"""
    path = day_path(data_dir, table, date)
    if not path.is_file():
        return []
    return _read_file(path, table)


def list_days(data_dir: Path, table: str) -> list[dt.date]:
    """ファイルのある日（古い順）。名前が `<YYYYMMDD>.parquet` でないファイルは無視する。"""
    d = table_dir(data_dir, table)
    if not d.is_dir():
        return []
    out: list[dt.date] = []
    for p in d.iterdir():
        m = _FILE_NAME.match(p.name)
        if not m or not p.is_file():
            continue
        try:
            out.append(dt.datetime.strptime(m.group(1), "%Y%m%d").date())
        except ValueError:
            continue
    return sorted(out)


def read_all(data_dir: Path, table: str) -> list[dict[str, Any]]:
    """全日の行（日の古い順、日の中はファイルの順）。"""
    rows: list[dict[str, Any]] = []
    for day in list_days(data_dir, table):
        rows.extend(read_day(data_dir, table, day))
    return rows


def _check_rows(table: str, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> list[dict]:
    schema = SCHEMAS[table]
    names = schema.names
    int_cols = [f.name for f in schema if pa.types.is_integer(f.type)]
    ymd = f"{date:%Y%m%d}"
    keys = _KEYS[table]
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for i, r in enumerate(rows):
        if not isinstance(r, Mapping):
            raise BetsLogError(f"{table} の行 {i} が dict でない: {r!r}")
        extra = sorted(set(r) - set(names))
        if extra:
            raise BetsLogError(f"{table} の行 {i} にスキーマに無い列がある: {extra}")
        row = {c: r.get(c) for c in names}
        for c in int_cols:
            v = row[c]
            # pyarrow は float を整数の列へ黙って切り捨てるので、円・艇・着は整数だけを許す
            if v is not None and (isinstance(v, bool) or not isinstance(v, numbers.Integral)):
                raise BetsLogError(f"{table} の行 {i} の {c} が整数でない: {v!r}")
        rid = row["race_id"]
        m = _RACE_ID.match(rid) if isinstance(rid, str) else None
        if m is None:
            raise BetsLogError(f"{table} の行 {i} の race_id が YYYYMMDD+場+R の形でない: {rid!r}")
        if m.group(1) != ymd:
            raise BetsLogError(f"{table} の行 {i} の race_id {rid} がファイルの日付 {ymd} と違う")
        key = tuple(row[k] for k in keys)
        if any(v is None for v in key):
            raise BetsLogError(f"{table} の行 {i} のキー {keys} に null がある: {key}")
        if key in seen:
            raise BetsLogError(f"{table} のキー {keys} が重複している: {key}")
        seen.add(key)
        if table == TABLE_BETS_LOG:
            if row["date"] != date:
                raise BetsLogError(
                    f"bets_log の行 {i}（{rid}）の date {row['date']!r} がファイルの日付と違う"
                )
            if row["decision"] not in DECISIONS:
                raise BetsLogError(
                    f"bets_log の行 {i}（{rid}）の decision が {DECISIONS} でない: "
                    f"{row['decision']!r}"
                )
            _check_log_row(row, i, m)
        elif row["snapshot"] != SNAPSHOT_T5:
            raise BetsLogError(
                f"odds_t5 の行 {i}（{rid}）の snapshot が {SNAPSHOT_T5!r} でない: "
                f"{row['snapshot']!r}"
            )
        out.append(row)
    return sorted(out, key=lambda r: tuple(r[k] for k in keys))


_NONNEG_YEN = ("stake", "placed_stake_yen", "payout_yen", "placed_payout_yen")


def _check_log_row(row: Mapping[str, Any], i: int, m: re.Match[str]) -> None:
    """bets_log の行が budget_state などの読む側の前提を満たすか（入口で止め、記録済みの月を
    読めなくしない）。買いは stake ≥ 1・boat 1〜6・candidate_boat null、見送りは stake = 0・
    boat null、円は 0 以上、jcd・rno は race_id の場・R と一致。candidate_boat は null か 1〜6、
    見送りで値があるなら skip_reason が `CANDIDATE_SKIP_REASONS` のどれかで p_final・
    odds_at_bet・ev がすべてある（null なら従来どおり問わない）。
    """
    rid = row["race_id"]
    what = f"bets_log の行 {i}（{rid}）"
    if row["jcd"] != m.group(2):
        raise BetsLogError(f"{what} の jcd {row['jcd']!r} が race_id の場と違う")
    if row["rno"] != int(m.group(3)):
        raise BetsLogError(f"{what} の rno {row['rno']!r} が race_id の R と違う")
    for c in _NONNEG_YEN:
        if row[c] is not None and row[c] < 0:
            raise BetsLogError(f"{what} の {c} が負: {row[c]}")
    if row["decision"] == DECISION_BET:
        if row["stake"] is None or row["stake"] < 1:
            raise BetsLogError(f"{what} は買いの行なのに stake が 1 以上でない: {row['stake']!r}")
        if row["boat"] not in betting.VALID_BOATS:
            raise BetsLogError(f"{what} は買いの行なのに boat が 1〜6 でない: {row['boat']!r}")
        if row["candidate_boat"] is not None:
            raise BetsLogError(
                f"{what} は買いの行なのに candidate_boat がある: {row['candidate_boat']!r}"
            )
    else:
        if row["stake"] != 0:
            raise BetsLogError(f"{what} は見送りの行なのに stake が 0 でない: {row['stake']!r}")
        if row["boat"] is not None:
            raise BetsLogError(f"{what} は見送りの行なのに boat がある: {row['boat']!r}")
    cand = row["candidate_boat"]
    if cand is not None:
        if cand not in betting.VALID_BOATS:
            raise BetsLogError(f"{what} の candidate_boat が 1〜6 でない: {cand!r}")
        if row["decision"] != DECISION_BET:
            if row["skip_reason"] not in CANDIDATE_SKIP_REASONS:
                raise BetsLogError(
                    f"{what} は candidate_boat があるのに skip_reason が "
                    f"{CANDIDATE_SKIP_REASONS} でない: {row['skip_reason']!r}"
                )
            for c in ("p_final", "odds_at_bet", "ev"):
                if row[c] is None:
                    raise BetsLogError(f"{what} は candidate_boat があるのに {c} が null")


def candidate_boat_of(row: Mapping[str, Any]) -> int | None:
    """そのレースの候補艇。買いは買った艇（boat）、見送りは candidate_boat（無ければ None。
    キーの無い旧形式の行も None）。
    """
    if row.get("decision") == DECISION_BET:
        return row.get("boat")
    return row.get("candidate_boat")


def _replace_atomic(dest: Path, write: Callable[[BinaryIO], None]) -> None:
    """dest と同じディレクトリの一時ファイルに書き、fsync してから `os.replace` で置き換える。

    bets_log は取り直せない記録なので、OS の異常終了でも前の版か新しい版のどちらかが残るよう
    一時ファイルの中身をディスクに書いてから置き換える（model.py などの消せない出力と同じ）。
    失敗しても一時ファイルは消し、既存の dest は残す。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{dest.name}.{secrets.token_hex(4)}.tmp"
    try:
        with open(tmp, "wb") as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def write_day(data_dir: Path, table: str, date: dt.date, rows: Sequence[Mapping[str, Any]]) -> Path:
    """date のファイルを rows で置き換える（キーの順に並べる）。

    スキーマで表にできない・整数の列に整数でない値・スキーマに無い列・キーの重複や null・
    行の日付（race_id の先頭 8 桁、bets_log は date 列も）がファイルの日付と違う・
    bets_log の decision が bet/skip でない・買い／見送りと stake・boat が合わない・円が負・
    jcd・rno が race_id と合わない・candidate_boat が 1〜6 でない／買いの行にある／見送りで
    理由が `CANDIDATE_SKIP_REASONS` 外か p_final・odds_at_bet・ev が null・odds_t5 の
    snapshot が T-5 でない、は
    BetsLogError（ファイルは変えない）。一時ファイルは fsync してから置き換える。
    常に今のスキーマ（全列）で書く。candidate_boat の無い旧形式の日を書き直すと、その列は
    null で補われた今の形式になる（ほかの列の値は変わらない）。
    """
    _check_table(table)
    checked = _check_rows(table, date, rows)
    schema = SCHEMAS[table]
    try:
        t = pa.Table.from_pylist(checked, schema=schema)
    except (pa.ArrowException, TypeError, ValueError, OverflowError) as e:
        raise BetsLogError(f"{table} の行をスキーマで表にできない: {e}") from e
    path = day_path(data_dir, table, date)
    _replace_atomic(path, lambda f: pq.write_table(t, f))
    return path


@contextlib.contextmanager
def log_lock(data_dir: Path) -> Iterator[Path]:
    """bets_log の読み・更新・書き込みの排他（`data/today/.locks/bets_log.lock`）。

    取れなければ BetsLogError。ロックファイルは消さない。
    """
    path = lock_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")  # noqa: SIM115
    try:
        if not fetch._try_lock(f):
            raise BetsLogError(
                f"別の boatev today が bets_log を書いている: ロックファイル {path}。"
                "終わってから再実行する"
            )
        try:
            yield path
        finally:
            with contextlib.suppress(OSError):
                fetch._unlock(f)
    finally:
        f.close()


def upsert_decision(
    rows: Sequence[Mapping[str, Any]], new_row: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """同じ race_id の行を new_row で置き換える（無ければ足す）。新しいリストを返す。

    既存の行が `placed=True`（投票済みと記録した）なら BetsLogError（記録を消さない）。
    """
    rid = new_row.get("race_id")
    out: list[dict[str, Any]] = []
    replaced = False
    for r in rows:
        if r.get("race_id") == rid:
            if r.get("placed") is True:
                raise BetsLogError(
                    f"{rid} は投票済み（placed=True）と記録されているので判定を置き換えない"
                )
            out.append(dict(new_row))
            replaced = True
        else:
            out.append(dict(r))
    if not replaced:
        out.append(dict(new_row))
    return out


# ---------------------------------------------------------------- 予算の状態


def _yen(value: Any, what: str) -> int:
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BetsLogError(f"{what} が 0 以上の整数でない: {value!r}")
    return value


def _same_month(a: dt.date, b: dt.date) -> bool:
    return (a.year, a.month) == (b.year, b.month)


def _order_key(r: Mapping[str, Any]) -> tuple[Any, ...]:
    at = r.get("decided_at")
    return (r["date"], at is None, at.timestamp() if at is not None else 0.0, r["race_id"])


def _month_rows(
    rows: Iterable[Mapping[str, Any]], today: dt.date, exclude_race_id: str | None = None
) -> list[Mapping[str, Any]]:
    """today と同じ年月の行（exclude_race_id を除く）を (date, decided_at) の順に。

    today より後の日付の行があれば BetsLogError。
    """
    if not isinstance(today, dt.date) or isinstance(today, dt.datetime):
        raise ValueError(f"today は datetime.date: {today!r}")
    out: list[Mapping[str, Any]] = []
    for r in rows:
        d = r.get("date")
        if not isinstance(d, dt.date) or isinstance(d, dt.datetime):
            raise BetsLogError(f"bets_log の行 {r.get('race_id')!r} の date が日付でない: {d!r}")
        if d > today:
            raise BetsLogError(
                f"bets_log に {today} より後の日付（{d}、{r.get('race_id')}）の行がある"
            )
        if not _same_month(d, today) or r.get("race_id") == exclude_race_id:
            continue
        out.append(r)
    return sorted(out, key=_order_key)


def _row_stake(r: Mapping[str, Any]) -> int:
    stake = _yen(r.get("stake"), f"{r.get('race_id')} の stake")
    decision = r.get("decision")
    if decision == DECISION_BET:
        if stake <= 0:
            raise BetsLogError(f"{r.get('race_id')} は買いの行なのに stake が 0")
    elif decision == DECISION_SKIP:
        if stake != 0:
            raise BetsLogError(f"{r.get('race_id')} は見送りの行なのに stake が {stake}")
    else:
        raise BetsLogError(f"{r.get('race_id')} の decision が {DECISIONS} でない: {decision!r}")
    return stake


def _placed_total(rows: Iterable[Mapping[str, Any]]) -> int:
    return sum(
        _yen(r.get("placed_stake_yen"), f"{r.get('race_id')} の placed_stake_yen")
        for r in rows
        if r.get("placed") is True
    )


def month_placed_yen(rows: Iterable[Mapping[str, Any]], year: int, month: int) -> int:
    """year 年 month 月の実購入累計（`placed=True` の `placed_stake_yen` の和）。"""
    return _placed_total(
        r
        for r in rows
        if isinstance(r.get("date"), dt.date) and (r["date"].year, r["date"].month) == (year, month)
    )


def budget_state(
    rows: Iterable[Mapping[str, Any]],
    rules: BettingRules,
    today: dt.date,
    *,
    exclude_race_id: str | None = None,
) -> BudgetState:
    """bets_log の当月の行から、today の判定の前の予算の状態を作る（plan §2-11）。

    資金は月初に実効月予算から始め（前月までの損益は持ち越さない）、当月の行を
    (date, decided_at) の順に `advance_date` → 月の推奨累計に `stake` を足す →
    買いの行は `settle_bet`（精算済みなら `payout_yen`、未精算なら 0＝損失とみなす）と進め、
    最後に today へ `advance_date` する。過去の行を今のルールで `apply_bet` に通さない。
    当月の実購入累計が推奨累計を超えていれば `monthly_spent_yen` を実購入累計にする（安全柵）。
    `exclude_race_id` の行は数えない（同じレースの判定をやり直すとき）。
    """
    month = _month_rows(rows, today, exclude_race_id)
    state = BudgetState(bankroll_yen=rules.effective_monthly_yen)
    for r in month:
        d = r["date"]
        stake = _row_stake(r)
        state = betting.advance_date(state, d, rules)
        state = dataclasses.replace(state, monthly_spent_yen=state.monthly_spent_yen + stake)
        if r["decision"] == DECISION_BET:
            payout = _yen(r.get("payout_yen"), f"{r.get('race_id')} の payout_yen")
            state = betting.settle_bet(state, d, stake, payout, rules)
    state = betting.advance_date(state, today, rules)
    placed = _placed_total(month)
    if placed > state.monthly_spent_yen:
        state = dataclasses.replace(state, monthly_spent_yen=placed)
    return state


@dataclass(frozen=True)
class MonthStatus:
    """当月の予算の消化状況（表示用）。"""

    today: dt.date
    monthly_budget_yen: int  # 実効月予算
    recommended_yen: int  # 当月の推奨累計（買いの行の stake の和）
    placed_yen: int  # 当月の実購入累計（placed=True の placed_stake_yen の和）
    unrecorded_bets: int  # 当月の買いの行で placed が未記録の件数
    remaining_yen: int  # 残り（安全柵を入れた remaining_monthly_yen）
    bankroll_yen: int  # 今の資金（月初に実効月予算から）
    today_pnl_yen: int  # 当日の損益（未精算は損失扱い）
    today_unsettled_bets: int  # 当日の買いの行で未精算の件数
    daily_stopped: bool  # 日次損切りで停止中か
    today_bets: int  # 当日の判定のうち買い
    today_skips: int  # 当日の判定のうち見送り
    previous_unsettled_bets: int  # 前月以前の買いの行で未精算の件数
    # 当月の過去日（today より前）の買いの行で未精算の件数と、その日付（昇順、重複なし）。
    # settle を飛ばした日に気付けるように（未精算は損失扱いなので資金が低く出続ける）
    past_unsettled_bets: int
    past_unsettled_dates: tuple[dt.date, ...]


def month_status(
    rows: Iterable[Mapping[str, Any]], rules: BettingRules, today: dt.date
) -> MonthStatus:
    """bets_log の行から today 時点の当月の消化状況を集計する（書き込まない）。"""
    rows = list(rows)
    state = budget_state(rows, rules, today)
    month = _month_rows(rows, today)
    bets = [r for r in month if r["decision"] == DECISION_BET]
    day = [r for r in month if r["date"] == today]
    month_start = today.replace(day=1)
    past_unsettled = [r for r in bets if r["date"] < today and r.get("result") is None]
    return MonthStatus(
        today=today,
        monthly_budget_yen=rules.effective_monthly_yen,
        recommended_yen=sum(_row_stake(r) for r in bets),
        placed_yen=_placed_total(month),
        unrecorded_bets=sum(1 for r in bets if r.get("placed") is None),
        remaining_yen=betting.remaining_monthly_yen(state, rules),
        bankroll_yen=state.bankroll_yen,
        today_pnl_yen=state.daily_pnl_yen,
        today_unsettled_bets=sum(
            1 for r in day if r["decision"] == DECISION_BET and r.get("result") is None
        ),
        daily_stopped=betting.is_daily_stopped(state, rules),
        today_bets=sum(1 for r in day if r["decision"] == DECISION_BET),
        today_skips=sum(1 for r in day if r["decision"] == DECISION_SKIP),
        previous_unsettled_bets=sum(
            1
            for r in rows
            if r["date"] < month_start
            and r.get("decision") == DECISION_BET
            and r.get("result") is None
        ),
        past_unsettled_bets=len(past_unsettled),
        past_unsettled_dates=tuple(sorted({r["date"] for r in past_unsettled})),
    )


# ---------------------------------------------------------------- 精算と日次の集計（--settle）


@dataclass(frozen=True)
class RaceOutcome:
    """1 レースの成績（parse の races・results・payouts から作る）。

    results は艇 → (finish, status)。K にそのレースの行が無ければ空。
    win_payouts は単勝の払戻（艇 → 100 円あたりの円。同着なら複数）。
    """

    canceled: bool
    results: Mapping[int, tuple[int | None, str | None]]
    win_payouts: Mapping[int, int]


def race_outcomes(races: pa.Table, results: pa.Table, payouts: pa.Table) -> dict[str, RaceOutcome]:
    """parse の races（race_id・canceled）・results（race_id・boat・finish・status）・
    payouts（race_id・bet_type・combo・payout_yen）からレースごとの成績を作る。

    単勝払戻の取り出しは backtest と同じ `backtest._extract_win_payouts`（不正な値は
    `backtest.BacktestDataError`）。results の (race_id, boat) の重複は BetsLogError。
    """
    canceled = {
        r: c is True
        for r, c in zip(
            races.column("race_id").to_pylist(),
            races.column("canceled").to_pylist(),
            strict=True,
        )
    }
    res: dict[str, dict[int, tuple[int | None, str | None]]] = {}
    for r, b, fin, st in zip(
        results.column("race_id").to_pylist(),
        results.column("boat").to_pylist(),
        results.column("finish").to_pylist(),
        results.column("status").to_pylist(),
        strict=True,
    ):
        by_boat = res.setdefault(r, {})
        if b in by_boat:
            raise BetsLogError(f"results のキー (race_id, boat) が重複している: {(r, b)}")
        by_boat[b] = (fin, st)
    pays = backtest._extract_win_payouts(payouts)
    out: dict[str, RaceOutcome] = {}
    for rid in sorted(set(canceled) | set(res) | set(pays)):
        out[rid] = RaceOutcome(
            canceled=canceled.get(rid, False),
            results=res.get(rid, {}),
            win_payouts=pays.get(rid, {}),
        )
    return out


def _clear_settlement(row: dict[str, Any], reason: str) -> None:
    for c in (
        "status",
        "race_canceled",
        "finish",
        "win_payout_per100",
        "result",
        "payout_yen",
        "placed_payout_yen",
        "settled_at",
    ):
        row[c] = None
    row["unsettled_reason"] = reason


def _unsettled_reason(row: Mapping[str, Any], outcome: RaceOutcome | None) -> str | None:
    if outcome is None:
        return UNSETTLED_NO_RESULTS
    if outcome.canceled:
        return None  # 中止は返還（成績の有無によらない）
    if not outcome.results:
        return UNSETTLED_NO_RESULTS
    if not any(fin == 1 for fin, _ in outcome.results.values()):
        # 1 着の無い中止でないレース。backtest は train.label_rows の no_winner として評価から
        # 外している。レース不成立は s12 で races.canceled=True になり、上の中止と同じ返還の
        # 経路に乗るのでここには来ない
        return UNSETTLED_NO_WINNER
    boat = row["boat"]
    got = outcome.results.get(boat)
    if got is None:
        return UNSETTLED_NO_RESULT_ROW
    fin, status = got
    if fin == 1 and status not in backtest._REFUND_STATUSES and boat not in outcome.win_payouts:
        return UNSETTLED_NO_PAYOUT
    return None


def settle_rows(
    rows: Sequence[Mapping[str, Any]],
    outcomes: Mapping[str, RaceOutcome],
    final_odds: Mapping[tuple[str, int], float],
    settled_at: dt.datetime,
) -> list[dict[str, Any]]:
    """bets_log の 1 日分の行を成績で精算した新しい行のリストを返す（rows は変えない）。

    買いの行ごとに、払戻を `backtest.resolve_win_payout_yen` で推奨額（`payout_yen`）と
    実購入額（`placed_payout_yen`。placed=True は `placed_stake_yen`、False は 0、未記録は null）
    の 2 回出す（`race_canceled=races.canceled is True`、`boat_status=results.status`、
    単勝払戻は payouts の win の全体）。的中の行には必ず `win_payout_per100` を書く。
    単勝特払い（`backtest.is_win_tokubarai`）のレースは、艇によらず（1 着艇・他艇・S も）
    `win_payout_per100` は 70 で、払戻は stake*70//100（K/F/L・中止は従来どおり返還）。

    成績が無い（中止でもない）・1 着が無い・買った艇の行が無い・1 着なのに単勝払戻が無い行は
    精算せず、精算の列を null にして `unsettled_reason` を書く。

    `final_odds`（(race_id, 艇) → 確定オッズ）にあれば買いの行の `final_odds` に書く（無ければ
    null）。見送りの行は変えない。何度呼んでも同じ結果になる（settled_at を除く）。
    """
    out: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        if row.get("decision") != DECISION_BET:
            out.append(row)
            continue
        rid = row["race_id"]
        boat = row["boat"]
        row["final_odds"] = final_odds.get((rid, boat))
        outcome = outcomes.get(rid)
        reason = _unsettled_reason(row, outcome)
        if reason is not None:
            _clear_settlement(row, reason)
            out.append(row)
            continue
        assert outcome is not None
        fin, status = outcome.results.get(boat, (None, None))
        tokubarai = backtest.is_win_tokubarai(outcome.win_payouts)
        per100 = backtest.WIN_TOKUBARAI_PER100 if tokubarai else outcome.win_payouts.get(boat)
        pays = outcome.win_payouts
        stake = _yen(row.get("stake"), f"{rid} の stake")
        pay, hit, refund = backtest.resolve_win_payout_yen(
            stake,
            boat,
            win_payouts_by_boat=pays,
            race_canceled=outcome.canceled,
            boat_status=status,
        )
        placed = row.get("placed")
        placed_pay: int | None = None
        if placed is True:
            placed_pay, _, _ = backtest.resolve_win_payout_yen(
                _yen(row.get("placed_stake_yen"), f"{rid} の placed_stake_yen"),
                boat,
                win_payouts_by_boat=pays,
                race_canceled=outcome.canceled,
                boat_status=status,
            )
        elif placed is False:
            placed_pay = 0
        row.update(
            status=status,
            race_canceled=outcome.canceled,
            finish=fin,
            win_payout_per100=per100,
            result=RESULT_REFUND if refund else (RESULT_HIT if hit else RESULT_LOSE),
            payout_yen=pay,
            placed_payout_yen=placed_pay,
            settled_at=settled_at,
            unsettled_reason=None,
        )
        out.append(row)
    return out


def _median(values: Sequence[float]) -> float | None:
    return statistics.median(values) if values else None


def _mean(values: Sequence[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _roi(payout: int, stake: int) -> float | None:
    return payout / stake if stake else None


def _valid_odds(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    f = float(v)
    return f if math.isfinite(f) and f > 0 else None


@dataclass(frozen=True)
class DaySummary:
    """1 日の照合の集計（`summarize_day`）。比率は分母が 0 なら None。"""

    bets: int  # 買いの行
    skips: int  # 見送りの行
    settled_bets: int  # 買いの行のうち精算済み
    unsettled_bets: int  # 買いの行のうち未精算
    hits: int
    refunds: int
    loses: int
    # 推奨額ベース（精算済みの買いの行）
    stake_yen: int
    payout_yen: int
    pnl_yen: int
    roi: float | None
    # 実購入ベース（精算済みで placed=True の行）
    placed_bets: int
    placed_stake_yen: int
    placed_payout_yen: int
    placed_pnl_yen: int
    placed_roi: float | None
    unrecorded_bets: int  # 買いの行で placed が未記録
    # 買い目の艇の「T-5 − 確定」（T-5 は bets_log の odds_at_bet）
    odds_compared: int  # T-5 と確定の両方がある買いの行
    odds_missing_final: int  # 確定オッズの無い買いの行
    odds_diff_mean: float | None
    odds_diff_median: float | None
    odds_change_median: float | None  # 確定 ÷ T-5 − 1 の中央値
    ev_kept_share: float | None  # p_final × 確定オッズ ≥ 1.0 の割合
    # 全艇（odds_t5 × 確定）
    all_compared: int
    all_missing_final: int
    all_change_median: float | None


def summarize_day(
    rows: Sequence[Mapping[str, Any]],
    t5_rows: Sequence[Mapping[str, Any]],
    final_odds: Mapping[tuple[str, int], float],
) -> DaySummary:
    """精算後の 1 日分の bets_log の行と odds_t5 の行から日次の収支とオッズの差を集計する。

    買い目の艇の T-5 オッズは bets_log の `odds_at_bet`（odds_t5 → bets_log の書き込みは 1 つの
    取引でないため、判定に使った値そのもの）、確定オッズは行の `final_odds`。全艇の変化率は
    odds_t5 と final_odds（(race_id, 艇) → 確定オッズ）で出す。確定オッズの無い行は数から除き、
    その件数を出す。
    """
    bets = [r for r in rows if r.get("decision") == DECISION_BET]
    skips = sum(1 for r in rows if r.get("decision") == DECISION_SKIP)
    settled = [r for r in bets if r.get("result") in RESULTS]
    stake = sum(_yen(r.get("stake"), "stake") for r in settled)
    payout = sum(_yen(r.get("payout_yen"), "payout_yen") for r in settled)
    placed = [r for r in settled if r.get("placed") is True]
    p_stake = sum(_yen(r.get("placed_stake_yen"), "placed_stake_yen") for r in placed)
    p_payout = sum(_yen(r.get("placed_payout_yen"), "placed_payout_yen") for r in placed)

    diffs: list[float] = []
    changes: list[float] = []
    kept: list[bool] = []
    missing = 0
    for r in bets:
        t5 = _valid_odds(r.get("odds_at_bet"))
        fin = _valid_odds(r.get("final_odds"))
        if fin is None:
            missing += 1
            continue
        if t5 is None:
            continue
        diffs.append(t5 - fin)
        changes.append(fin / t5 - 1.0)
        p = r.get("p_final")
        if p is not None and math.isfinite(p):
            kept.append(float(p) * fin >= EV_KEEP_THRESHOLD)

    all_changes: list[float] = []
    all_missing = 0
    for r in t5_rows:
        t5 = _valid_odds(r.get("odds"))
        fin = _valid_odds(final_odds.get((r.get("race_id"), r.get("boat"))))
        if fin is None:
            all_missing += 1
            continue
        if t5 is None:
            continue
        all_changes.append(fin / t5 - 1.0)

    return DaySummary(
        bets=len(bets),
        skips=skips,
        settled_bets=len(settled),
        unsettled_bets=len(bets) - len(settled),
        hits=sum(1 for r in settled if r.get("result") == RESULT_HIT),
        refunds=sum(1 for r in settled if r.get("result") == RESULT_REFUND),
        loses=sum(1 for r in settled if r.get("result") == RESULT_LOSE),
        stake_yen=stake,
        payout_yen=payout,
        pnl_yen=payout - stake,
        roi=_roi(payout, stake),
        placed_bets=len(placed),
        placed_stake_yen=p_stake,
        placed_payout_yen=p_payout,
        placed_pnl_yen=p_payout - p_stake,
        placed_roi=_roi(p_payout, p_stake),
        unrecorded_bets=sum(1 for r in bets if r.get("placed") is None),
        odds_compared=len(diffs),
        odds_missing_final=missing,
        odds_diff_mean=_mean(diffs),
        odds_diff_median=_median(diffs),
        odds_change_median=_median(changes),
        ev_kept_share=(sum(kept) / len(kept)) if kept else None,
        all_compared=len(all_changes),
        all_missing_final=all_missing,
        all_change_median=_median(all_changes),
    )
