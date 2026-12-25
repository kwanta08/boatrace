"""当日運用の自動化（`boatev autorun`）：朝の段取りと各レースの `today --race` を 1 日分回す。

各段は `python -m boatev …` の子プロセスとして 1 本ずつ実行する（並列にしない）。ページを取るのは
子の `today --race` と `odds` だけで、このモジュール自身は HTTP を出さない。子の起動は注入された
runner（`Callable[[list[str], float], ChildResult]`）に任せ、時計も `now`・`sleep` として注入する
（テストは偽物を使う）。

時刻の規則（spec 当日の運用フロー）：各レースの初回は締切 7 分前、「展示前」（終了 3）は 1 分おき、
開始が締切 3 分前を過ぎる試行はしない。ログと JSONL は `data/today/autorun/` に残す。

終了コード：0 異常なし / 1 異常あり / 2 子の終了 2（設定・role）で打ち切り / 4 二重起動 /
5 内部エラー / 130 中断。STOP ファイルで止めたときは 0。

週次の並行記録（`boatev weekly`）は、一日の最後（`today --status` の後、まとめの前）に
`--update` → `--status` を 1 回ずつ回す。本判定の段より後で、失敗しても `[異常]` にするだけで
打ち切らない。`data/today/weekly/STOP` があれば週次の 2 段だけ飛ばす。

s26：本判定の空きで T-10・T-2 のオッズのスナップショット（`today --snapshot`、記録だけ）を
1 本ずつ取る（`snapshots=True`）。本判定の試行が先で、次の本判定の試行まで `SNAPSHOT_GUARD`
以上あるときだけ始める。スナップショットは本判定の状態を読むだけで書かず、`[異常]` にせず、
例外はその日の残りのスナップショットをやめるだけ（本判定の子・時刻・終了コード・最後の行は
スナップショットを切ったときと同じ）。`data/today/shadow/STOP` があればスナップショットの子だけ
起動しない。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from boatev import betslog, fetch, parse, shadow, today
from boatev.config import Config

JST = today.JST

FIRST_LEAD = dt.timedelta(minutes=7)  # 各レースの初回は締切のこの時間前
RETRY_GAP = dt.timedelta(seconds=60)  # 展示前・失敗の再試行の間隔
LAST_START = dt.timedelta(minutes=3)  # 締切のこの時間より前までに始める
MAX_ERROR_ATTEMPTS = 2  # 終了 1・タイムアウトなどは 1 回だけ再試行（試行は合計 2 回まで）
PREPARE_RETRY_GAP = dt.timedelta(minutes=10)
PREPARE_MAX_ATTEMPTS = 12
SETTLE_RETRY_GAP = dt.timedelta(minutes=10)
SETTLE_MAX_ATTEMPTS = 4  # 精算（`--settle`・`--settle --date`）の試行は朝の合計でこの回数まで
STOP_POLL_SEC = 30  # 待ちの間に STOP ファイルを確かめる間隔
MAX_CONSECUTIVE_BAD_RACES = 5  # pagefetch.MAX_CONSECUTIVE_FAILURES と同じ数

KIND_RACE = "race"
KIND_PREPARE = "prepare"
KIND_SETTLE = "settle"
KIND_ODDS = "odds"
KIND_PAGEPARSE = "pageparse"
KIND_STATUS = "status"
KIND_WEEKLY = "weekly"
KIND_WEEKLY_STATUS = "weekly_status"
KIND_SNAPSHOT = "snapshot"
CHILD_TIMEOUT_SEC: dict[str, float] = {
    KIND_RACE: 300,
    KIND_PREPARE: 3600,
    KIND_SETTLE: 1800,
    KIND_ODDS: 3600,
    KIND_PAGEPARSE: 1800,
    KIND_STATUS: 300,
    KIND_WEEKLY: 600,
    KIND_WEEKLY_STATUS: 300,
    KIND_SNAPSHOT: 35,
}

# s26 スナップショット（T-10・T-2）。窓 = [締切 − リード, 締切 − リード + 窓の長さ]
SNAPSHOT_LEAD: dict[str, dt.timedelta] = dict(shadow.SNAPSHOT_LEAD)
SNAPSHOT_WINDOW: dict[str, dt.timedelta] = {
    shadow.LABEL_T10: dt.timedelta(seconds=120),
    shadow.LABEL_T2: dt.timedelta(seconds=60),
}
# 次の本判定の試行までこれ以上あるときだけスナップショットの子を始める（子の上限 + 5 秒）
SNAPSHOT_GUARD = dt.timedelta(seconds=40)
SNAPSHOT_SKIP = "snapshot_skip"  # jsonl：autorun が取らなかった・欠測を書いたもの
SNAP_SKIP_SHADOW_STOP = "shadow_stop"  # jsonl の理由：shadow/STOP で子を起動しなかった（行なし）

EXIT_OK = 0
EXIT_ANOMALY = 1
EXIT_CHILD_USAGE = 2
EXIT_LOCKED = 4
EXIT_INTERNAL = 5
EXIT_INTERRUPTED = 130

# レースの結末
RECORDED = "recorded"
EXISTING = "existing"
NOT_EXHIBITED = "not_exhibited"
FAILED = "failed"
MISSED = "missed"
BEFORE_START = "before_start"
NO_CLOSE_TIME = "no_close_time"
UNATTEMPTED = "unattempted"  # STOP・打ち切りで試行しなかった
OUTCOMES = (
    RECORDED,
    EXISTING,
    NOT_EXHIBITED,
    FAILED,
    MISSED,
    BEFORE_START,
    NO_CLOSE_TIME,
    UNATTEMPTED,
)
_OUTCOME_LABEL = {
    RECORDED: "記録",
    EXISTING: "記録済み",
    NOT_EXHIBITED: "展示前のまま",
    FAILED: "失敗",
    MISSED: "時間切れ",
    BEFORE_START: "起動前に締切",
    NO_CLOSE_TIME: "締切なし",
    UNATTEMPTED: "未実施",
}

ANOMALY_MARK = "[異常]"


@dataclasses.dataclass(frozen=True)
class ChildResult:
    """子プロセスの結果。exit_code が None ならタイムアウト。output は標準出力・標準エラー。"""

    exit_code: int | None
    output: str


Runner = Callable[[list[str], float], ChildResult]


# ---------------------------------------------------------------- 子の CLI 引数


def child_args(
    kind: str,
    config_path: Path | str,
    *,
    date: dt.date | None = None,
    jcd: str | None = None,
    rno: int | None = None,
    label: str | None = None,
) -> list[str]:
    """子の CLI 引数（`python -m boatev` の後ろ）。autorun が作る引数はここだけで作る。

    settle は date があれば `--date`、odds・pageparse は date の 1 日、race は jcd・rno、
    snapshot は jcd・rno・label を使う。
    """
    cfg = ["--config", str(config_path)]
    if kind == KIND_SETTLE:
        extra = [] if date is None else ["--date", f"{date:%Y-%m-%d}"]
        return ["today", "--settle", *extra, *cfg]
    if kind in (KIND_ODDS, KIND_PAGEPARSE):
        if date is None:
            raise ValueError(f"{kind} には date が要る")
        return [kind, "--from", f"{date:%Y-%m-%d}", "--to", f"{date:%Y-%m-%d}", *cfg]
    if kind == KIND_PREPARE:
        return ["today", "--prepare", *cfg]
    if kind == KIND_RACE:
        if jcd is None or rno is None:
            raise ValueError("race には jcd と rno が要る")
        return ["today", "--race", jcd, str(rno), *cfg]
    if kind == KIND_SNAPSHOT:
        if jcd is None or rno is None or label is None:
            raise ValueError("snapshot には jcd・rno・label が要る")
        return ["today", "--snapshot", jcd, str(rno), label, *cfg]
    if kind == KIND_STATUS:
        return ["today", "--status", *cfg]
    if kind == KIND_WEEKLY:
        return ["weekly", "--update", *cfg]
    if kind == KIND_WEEKLY_STATUS:
        return ["weekly", "--status", *cfg]
    raise ValueError(f"未知の種類: {kind!r}")


# ---------------------------------------------------------------- パス


def autorun_dir(data_dir: Path) -> Path:
    return today.today_dir(data_dir) / "autorun"


def log_path(data_dir: Path, date: dt.date) -> Path:
    return autorun_dir(data_dir) / f"{date:%Y%m%d}.log"


def jsonl_path(data_dir: Path, date: dt.date) -> Path:
    return autorun_dir(data_dir) / f"{date:%Y%m%d}.jsonl"


def stop_path(data_dir: Path) -> Path:
    return autorun_dir(data_dir) / "STOP"


def weekly_stop_path(data_dir: Path) -> Path:
    return today.today_dir(data_dir) / "weekly" / "STOP"


def lock_path(data_dir: Path) -> Path:
    return autorun_dir(data_dir) / ".lock"


# ---------------------------------------------------------------- ログ


class DayLog:
    """日ごとのログ（UTF-8 追記、1 行ごとに閉じて確実に書く）と JSONL。print にも同じ行を出す。"""

    def __init__(self, data_dir: Path, date: dt.date, clock: Callable[[], dt.datetime]) -> None:
        self.path = log_path(data_dir, date)
        self.jsonl = jsonl_path(data_dir, date)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self.anomalies = 0

    def _write(self, text: str) -> None:
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
            f.flush()
        if sys.stdout is not None:
            with contextlib.suppress(OSError, ValueError, UnicodeError):
                print(text, flush=True)

    def line(self, msg: str) -> None:
        self._write(f"{self._clock():%H:%M:%S} {msg}")

    def anomaly(self, msg: str) -> None:
        """行頭 `[異常]` の行（翌朝 Select-String で拾う）。"""
        self.anomalies += 1
        self._write(f"{ANOMALY_MARK} {self._clock():%H:%M:%S} {msg}")

    def output(self, text: str) -> None:
        for ln in text.splitlines():
            self._write(f"    {ln}")

    def record(self, entry: dict) -> None:
        with open(self.jsonl, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 1 日分


@dataclasses.dataclass
class _Race:
    race_id: str
    jcd: str
    rno: int
    close: dt.datetime | None
    next_time: dt.datetime | None = None
    attempts: int = 0
    errors: int = 0
    last: str = FAILED  # 直前の試行の結末（展示前か失敗）
    outcome: str | None = None

    @property
    def last_start(self) -> dt.datetime:
        assert self.close is not None
        return self.close - LAST_START


@dataclasses.dataclass(frozen=True)
class SnapshotSlot:
    """1 つの (レース, ラベル) のスナップショットの予定。窓は [window_start, window_end]。"""

    race_id: str
    jcd: str
    rno: int
    label: str
    close: dt.datetime
    window_start: dt.datetime
    window_end: dt.datetime


def _slot_order(s: SnapshotSlot) -> tuple:
    return (s.window_end, s.close, s.race_id, s.label)


def plan_snapshots(races: list[_Race], start: dt.datetime) -> list[SnapshotSlot]:
    """スナップショットの予定（窓の終わりが早い順、同じなら締切、race_id）。

    締切の無いレース・起動時に結末の決まっていたレース（起動前に締切・記録済み）は対象外。
    起動時（start）に窓が過ぎていたものは入れない。
    """
    slots = []
    for r in races:
        if r.close is None or r.outcome is not None:
            continue
        for label in shadow.LABELS:
            ws = r.close - SNAPSHOT_LEAD[label]
            we = ws + SNAPSHOT_WINDOW[label]
            if we < start:
                continue
            slots.append(SnapshotSlot(r.race_id, r.jcd, r.rno, label, r.close, ws, we))
    slots.sort(key=_slot_order)
    return slots


def _default_now() -> dt.datetime:
    return dt.datetime.now(JST)


def _shown(res: ChildResult) -> str:
    return "タイムアウト" if res.exit_code is None else f"終了コード {res.exit_code}"


class _Day:
    def __init__(
        self,
        cfg: Config,
        config_path: Path,
        runner: Runner,
        now: Callable[[], dt.datetime],
        sleep: Callable[[float], None],
        log: DayLog,
        date: dt.date,
        snapshots: bool = False,
    ) -> None:
        self.cfg = cfg
        self.data_dir = Path(cfg.data_dir)
        self.config_path = config_path
        self.runner = runner
        self.now = now
        self.sleep = sleep
        self.log = log
        self.date = date
        self.abort_code: int | None = None  # 子の終了 2 で打ち切るとき
        self.stopped = False
        self.races: list[_Race] = []
        # s26 スナップショット（本判定の状態は読むだけで、ここにあるものだけを書く）
        self.snapshots = snapshots
        self._snap_todo: list[SnapshotSlot] = []
        self._snap_active = False  # False ならその日の残りのスナップショットはしない
        self._snap_planned = 0
        self._snap_children = 0
        self._snap_missing_written = 0
        self._snap_not_taken = 0
        self._snap_error: str | None = None
        self._snap_stop_logged = False

    # -- 待ち・STOP

    def stop_requested(self) -> bool:
        if stop_path(self.data_dir).exists():
            if not self.stopped:
                self.log.line(f"STOP ファイルがあるので止める: {stop_path(self.data_dir)}")
            self.stopped = True
        return self.stopped

    def wait_until(self, target: dt.datetime) -> bool:
        """target まで待つ（STOP_POLL_SEC ごとに STOP を確かめる）。STOP で止めるなら False。"""
        while True:
            if self.stop_requested():
                return False
            remaining = (target - self.now()).total_seconds()
            if remaining <= 0:
                return True
            self.sleep(min(remaining, STOP_POLL_SEC))

    # -- 子の実行

    def run_child(
        self,
        kind: str,
        args: list[str],
        *,
        race_id: str | None = None,
        attempt: int = 1,
        check_stop: bool = True,
    ) -> ChildResult:
        started = self.now()
        self.log.line(f"開始 {kind}: boatev {' '.join(args)}")
        res = self.runner(args, CHILD_TIMEOUT_SEC[kind])
        elapsed = (self.now() - started).total_seconds()
        self.log.line(f"終了 {kind}: {_shown(res)}（{elapsed:.0f} 秒）")
        self.log.output(res.output)
        self.log.record(
            {
                "ts": started.isoformat(timespec="seconds"),
                "kind": kind,
                "race_id": race_id,
                "attempt": attempt,
                "argv": args,
                "exit_code": res.exit_code,
                "timeout": res.exit_code is None,
                "elapsed_sec": round(elapsed, 1),
            }
        )
        if check_stop:  # 子の実行中に置かれた STOP を、その子の終了後に拾う
            self.stop_requested()
        return res

    def _usage_abort(self, kind: str, res: ChildResult) -> bool:
        """子が終了 2（設定・role の誤り）ならその日を打ち切る印を立てる。"""
        if res.exit_code == today.EXIT_USAGE:
            self.abort_code = EXIT_CHILD_USAGE
            self.log.anomaly(f"{kind} が終了コード 2（設定・role の誤り）: その日を打ち切る")
            return True
        return False

    # -- 朝の段取り

    def morning(self) -> bool:
        """朝の段取り。レースへ進んでよければ True（prepare の失敗・打ち切り・STOP は False）。"""
        yesterday = self.date - dt.timedelta(days=1)
        cfgp = self.config_path
        self.log.line(f"朝の段取り: 前日 {yesterday} の精算・取り込みと prepare")
        settles = 0
        res = self._settle(None)
        settles += 1
        if self.abort_code or self.stopped:
            return False
        last = res
        if betslog.day_path(self.data_dir, betslog.TABLE_BETS_LOG, yesterday).is_file():
            for kind in (KIND_ODDS, KIND_PAGEPARSE):
                r = self.run_child(kind, child_args(kind, cfgp, date=yesterday))
                if self._usage_abort(kind, r) or self.stopped:
                    return False
                if r.exit_code != 0:
                    self.log.anomaly(f"{kind} が失敗（{_shown(r)}）: 確定オッズは手で取り込む")
            last = self._settle(yesterday)
            settles += 1
            if self.abort_code or self.stopped:
                return False
        while last.exit_code != 0 and settles < SETTLE_MAX_ATTEMPTS:
            self.log.line(f"精算が終わらなかった（{_shown(last)}）: 10 分後に再試行")
            if not self.wait_until(self.now() + SETTLE_RETRY_GAP):
                return False
            last = self._settle(yesterday, attempt=settles + 1)
            settles += 1
            if self.abort_code or self.stopped:
                return False
        if last.exit_code != 0:
            self.log.anomaly(
                f"前日 {yesterday} の精算が終わらないまま進む（{settles} 回試行、{_shown(last)}）"
            )
        return self._prepare()

    def _settle(self, date: dt.date | None, attempt: int = 1) -> ChildResult:
        res = self.run_child(
            KIND_SETTLE, child_args(KIND_SETTLE, self.config_path, date=date), attempt=attempt
        )
        self._usage_abort(KIND_SETTLE, res)
        return res

    def _prepare(self) -> bool:
        for n in range(1, PREPARE_MAX_ATTEMPTS + 1):
            res = self.run_child(
                KIND_PREPARE, child_args(KIND_PREPARE, self.config_path), attempt=n
            )
            if self._usage_abort(KIND_PREPARE, res) or self.stopped:
                return False
            if res.exit_code == 0:
                return True
            if n == PREPARE_MAX_ATTEMPTS:
                break
            self.log.line(f"prepare が終わらなかった（{_shown(res)}）: 10 分後に再試行")
            if not self.wait_until(self.now() + PREPARE_RETRY_GAP):
                return False
        self.log.anomaly(
            f"prepare が {PREPARE_MAX_ATTEMPTS} 回続けて失敗: その日のレースは実行しない"
        )
        return False

    # -- レース

    def load_races(self) -> list[_Race] | None:
        """当日の races（締切順）。読めない・0 行なら異常を書いて None。"""
        try:
            table = parse.read_processed(
                self.data_dir,
                "races",
                start=self.date,
                end=self.date,
                columns=["race_id", "jcd", "rno", "close_time"],
            )
            rows = table.to_pylist()
        except Exception as e:
            self.log.anomaly(f"races が読めない（{type(e).__name__}: {e}）: レースは実行しない")
            return None
        if not rows:
            self.log.anomaly(f"当日 {self.date} の races が無い: レースは実行しない")
            return None
        races = []
        for r in rows:
            ct = r["close_time"]
            close = None if ct is None else dt.datetime.combine(self.date, ct, tzinfo=JST)
            race = _Race(r["race_id"], r["jcd"], int(r["rno"]), close)
            if close is None:
                race.outcome = NO_CLOSE_TIME
            else:
                race.next_time = close - FIRST_LEAD
            races.append(race)
        races.sort(key=lambda x: (x.close is None, x.close, x.race_id))
        return races

    def _recorded_ids(self) -> set[str]:
        rows = betslog.read_day(self.data_dir, betslog.TABLE_BETS_LOG, self.date)
        return {r["race_id"] for r in rows}

    def run_races(self, races: list[_Race]) -> None:
        no_close = [r for r in races if r.outcome == NO_CLOSE_TIME]
        if no_close:
            ids = ", ".join(r.race_id for r in no_close)
            self.log.anomaly(f"締切時刻が無いレース {len(no_close)} 件は対象外: {ids}")
        # 起動時点で最後の試行時刻を過ぎたレース（記録済みは除く）
        try:
            known = self._recorded_ids()
        except Exception as e:
            self.log.anomaly(
                f"起動時に bets_log が読めない（{type(e).__name__}: {e}）: 記録済みは判定できない"
            )
            known = set()
        start = self.now()
        for r in races:
            if r.outcome is None and start > r.last_start:
                r.outcome = EXISTING if r.race_id in known else BEFORE_START
        before = [r for r in races if r.outcome == BEFORE_START]
        if before:
            ids = ", ".join(r.race_id for r in before[:3])
            more = " …" if len(before) > 3 else ""
            self.log.anomaly(f"起動前に締切: {len(before)} レースは試行しない（{ids}{more}）")

        pending = [r for r in races if r.outcome is None]
        self.log.line(f"レース: {len(races)} 件中 {len(pending)} 件を実行する")
        self.snap_plan(races, start)
        bad = 0
        while pending:
            r = min(pending, key=lambda x: (x.next_time, x.close))
            # 次の本判定の試行（pending の next_time の最小）までの空きでスナップショットを取る
            self.snap_until(r.next_time)
            if not self.wait_until(r.next_time):
                break
            if self.now() > r.last_start:  # 前のレースに時間を取られて間に合わない
                r.outcome = r.last if r.attempts else MISSED
                self.log.anomaly(f"{r.race_id} は最後の試行時刻（締切 3 分前）に間に合わない")
            else:
                try:
                    self._attempt(r)
                except Exception:
                    self.log.anomaly(f"{r.race_id} の試行中に内部エラー\n{traceback.format_exc()}")
                    r.outcome = FAILED
            if self.abort_code:
                break
            if r.outcome is None:
                continue
            pending.remove(r)
            if r.outcome == RECORDED:
                bad = 0
            elif r.outcome in (FAILED, NOT_EXHIBITED):
                bad += 1
                if bad >= MAX_CONSECUTIVE_BAD_RACES and pending:
                    self.log.anomaly(
                        f"{bad} レース続けて失敗か展示前のまま: その日のレースを打ち切る"
                    )
                    self._snap_active = False  # 打ち切りの後はスナップショットもしない
                    break
        for r in pending:
            if r.outcome is None:
                r.outcome = UNATTEMPTED
        self.races = races

    def _attempt(self, r: _Race) -> None:
        r.attempts += 1
        started = self.now()
        try:
            known = self._recorded_ids()
        except Exception as e:  # 確かめられないので実行しない（二重記録を避ける）
            self.log.anomaly(
                f"{r.race_id}: bets_log が読めないので実行しない（{type(e).__name__}: {e}）"
            )
            r.outcome = FAILED
            return
        if r.race_id in known:
            self.log.line(f"{r.race_id}: bets_log に記録済み: 実行しない")
            r.outcome = EXISTING
            return
        args = child_args(KIND_RACE, self.config_path, jcd=r.jcd, rno=r.rno)
        res = self.run_child(KIND_RACE, args, race_id=r.race_id, attempt=r.attempts)
        code = res.exit_code
        if code == 0:
            r.outcome = RECORDED
            return
        if self._usage_abort(KIND_RACE, res):
            r.outcome = FAILED
            return
        r.next_time = started + RETRY_GAP
        if code == today.EXIT_NOT_EXHIBITED:
            r.last = NOT_EXHIBITED
            if r.next_time > r.last_start:
                self.log.anomaly(f"{r.race_id}: 締切 3 分前まで展示前のまま（{r.attempts} 回試行）")
                r.outcome = NOT_EXHIBITED
            return
        r.last = FAILED
        r.errors += 1
        if r.errors >= MAX_ERROR_ATTEMPTS or r.next_time > r.last_start:
            self.log.anomaly(f"{r.race_id}: 失敗（{_shown(res)}、{r.attempts} 回試行）")
            r.outcome = FAILED

    # -- s26 スナップショット（T-10・T-2）
    #
    # 本判定の状態（pending・next_time・attempts・errors・last・outcome・bad）は読むだけで書かない。
    # day.stopped は立てない（autorun の STOP は見るだけで、待ちをやめて本判定の
    # wait_until に戻る）。
    # 例外はすべてここで受けて、その日の残りのスナップショットをやめる（[異常] にしない）。

    def _snap_give_up(self, where: str, e: BaseException) -> None:
        self._snap_active = False
        self._snap_error = f"{type(e).__name__}: {e}"
        with contextlib.suppress(Exception):
            self.log.line(
                f"スナップショット: {where}で例外（{self._snap_error}）: "
                "その日の残りのスナップショットはしない（本判定はそのまま）"
            )

    def snap_plan(self, races: list[_Race], start: dt.datetime) -> None:
        if not self.snapshots:
            return
        try:
            self._snap_todo = list(plan_snapshots(races, start))
            self._snap_planned = len(self._snap_todo)
            self._snap_active = True
            self.log.line(f"スナップショット: {self._snap_planned} 件を予定（T-10・T-2）")
        except Exception as e:
            self._snap_todo = []
            self._snap_give_up("予定の組み立て", e)

    def snap_until(self, deadline: dt.datetime | None) -> None:
        """窓の来たスナップショットを 1 本ずつ取る。deadline（次の本判定の試行）があれば、
        そこまで SNAPSHOT_GUARD 以上あるときだけ始める。None は一日の最後の段（本判定なし）。
        autorun の STOP があれば何もせずに戻る。"""
        if not (self.snapshots and self._snap_active):
            return
        try:
            self._snap_until(deadline)
        except Exception as e:
            self._snap_give_up("スナップショットの段", e)

    def _snap_stop(self) -> bool:
        return self.stopped or stop_path(self.data_dir).exists()

    def _snap_until(self, deadline: dt.datetime | None) -> None:
        # 1 回の処理（欠測の書き込み 1 件・子 1 本・待ち）ごとに now を読み直し、次の本判定まで
        # GUARD 未満（時刻が来ている場合を含む）なら何も書かず・何も起動せずに戻る。
        # 書けなかった no_slot は次の空きか一日の最後の段で書く。
        while self._snap_active and self._snap_todo:
            if self._snap_stop():
                return
            now = self.now()
            if deadline is not None and deadline - now < SNAPSHOT_GUARD:
                return
            expired = [s for s in self._snap_todo if s.window_end < now]
            if expired:
                s = min(expired, key=_slot_order)
                self._snap_todo.remove(s)
                self._snap_not_taken += 1
                self._snap_write_missing(s, shadow.REASON_NO_SLOT, skip_always=True)
                continue
            ready = [s for s in self._snap_todo if s.window_start <= now]
            if ready:
                slot = min(ready, key=_slot_order)
                self._snap_todo.remove(slot)
                self._snap_take(slot)
                continue
            nxt = min(s.window_start for s in self._snap_todo)
            if deadline is not None and deadline - nxt < SNAPSHOT_GUARD:
                return
            self._snap_wait(nxt)

    def _snap_wait(self, target: dt.datetime) -> None:
        """target まで待つ（STOP_POLL_SEC ごとに autorun の STOP を見るだけ。あれば戻る）。"""
        while not self._snap_stop():
            remaining = (target - self.now()).total_seconds()
            if remaining <= 0:
                return
            self.sleep(min(remaining, STOP_POLL_SEC))

    def _snap_skip_record(self, slot: SnapshotSlot, reason: str) -> None:
        self.log.record(
            {
                "ts": self.now().isoformat(timespec="seconds"),
                "kind": SNAPSHOT_SKIP,
                "race_id": slot.race_id,
                "label": slot.label,
                "reason": reason,
            }
        )

    def _snap_take(self, slot: SnapshotSlot) -> None:
        """1 つの (レース, ラベル) を 1 回だけ試す（再試行しない）。"""
        if shadow.stop_path(self.data_dir).exists():
            if not self._snap_stop_logged:
                self._snap_stop_logged = True
                self.log.line(
                    f"スナップショットは止めてある: {shadow.stop_path(self.data_dir)}"
                    "（子を起動しない。本判定はそのまま）"
                )
            self._snap_not_taken += 1
            self._snap_skip_record(slot, SNAP_SKIP_SHADOW_STOP)
            return
        args = child_args(
            KIND_SNAPSHOT, self.config_path, jcd=slot.jcd, rno=slot.rno, label=slot.label
        )
        self._snap_children += 1
        res = self.run_child(KIND_SNAPSHOT, args, race_id=slot.race_id, check_stop=False)
        if res.exit_code == 0:  # 子を信じる（行を書いたか ok が既にある）
            return
        reason = shadow.REASON_TIMEOUT if res.exit_code is None else shadow.REASON_CHILD_ERROR
        rows = shadow.read_day(self.data_dir, shadow.TABLE_SNAPSHOTS, self.date)
        if any(r["race_id"] == slot.race_id and r["label"] == slot.label for r in rows):
            self.log.line(
                f"スナップショット {slot.race_id} {slot.label}: 子が{_shown(res)}だが行はある"
            )
            return
        self._snap_write_missing(slot, reason, skip_always=False)

    def _snap_write_missing(self, slot: SnapshotSlot, reason: str, *, skip_always: bool) -> None:
        rows = shadow.missing_rows(
            race_id=slot.race_id,
            date=self.date,
            jcd=slot.jcd,
            rno=slot.rno,
            close_time=slot.close.time(),
            label=slot.label,
            reason=reason,
            source=shadow.SOURCE_AUTORUN,
            recorded_at=self.now(),
        )
        wrote = shadow.record_snapshot(self.data_dir, self.date, rows)
        if wrote:
            self._snap_missing_written += 1
        if wrote or skip_always:
            self._snap_skip_record(slot, reason)
        self.log.line(
            f"スナップショット {slot.race_id} {slot.label}: 欠測 {reason}"
            + ("" if wrote else "（行が既にあるので書かない）")
        )

    def snap_final(self) -> None:
        """一日の最後の段（status・週次の後）の残りのスナップショット。STOP なら残りをやめる。"""
        self.snap_until(None)

    def snap_report(self) -> None:
        """まとめの前の 1 行（shadow.day_report と autorun の数）。"""
        if not self.snapshots:
            return
        try:
            try:
                text = shadow.day_report(self.data_dir, self.date).text()
            except Exception as e:
                text = (
                    f"スナップショット {self.date.isoformat()}: "
                    f"まとめを作れない（{type(e).__name__}: {e}）"
                )
            left = len(self._snap_todo)
            note = f"・例外で中止（{self._snap_error}）" if self._snap_error else ""
            self.log.line(
                f"{text}（autorun: 予定 {self._snap_planned}・子 {self._snap_children}・"
                f"欠測を書いた {self._snap_missing_written}・取らなかった {self._snap_not_taken}・"
                f"未実施 {left}{note}）"
            )
        except Exception:
            pass

    # -- 最後

    def status(self) -> None:
        res = self.run_child(
            KIND_STATUS, child_args(KIND_STATUS, self.config_path), check_stop=False
        )
        if res.exit_code != 0:
            self.log.anomaly(f"today --status が失敗（{_shown(res)}）")

    def weekly(self) -> None:
        """週次の並行記録（一日の最後）。失敗は異常の行だけで、その日を打ち切らない。"""
        stop = weekly_stop_path(self.data_dir)
        if stop.exists():
            self.log.line(f"週次は止めてある: {stop}")
            return
        for kind, name in (
            (KIND_WEEKLY, "weekly --update"),
            (KIND_WEEKLY_STATUS, "weekly --status"),
        ):
            res = self.run_child(kind, child_args(kind, self.config_path), check_stop=False)
            if res.exit_code != 0:
                self.log.anomaly(
                    f"週次の並行記録（{name}）が失敗（{_shown(res)}）：本判定には影響しない"
                )

    def summary(self, races: list[_Race]) -> None:
        ts = self.now().isoformat(timespec="seconds")
        for r in races:
            self.log.record(
                {
                    "ts": ts,
                    "kind": "race_outcome",
                    "race_id": r.race_id,
                    "outcome": r.outcome,
                    "attempts": r.attempts,
                    "close": None if r.close is None else f"{r.close:%H:%M}",
                }
            )
        counts = {o: sum(1 for r in races if r.outcome == o) for o in OUTCOMES}
        parts = " / ".join(f"{_OUTCOME_LABEL[o]} {n}" for o, n in counts.items() if n)
        self.log.line(
            f"まとめ: {self.date} レース {len(races)} 件（{parts or 'なし'}）、"
            f"異常 {self.log.anomalies} 行"
        )


def run_day(
    cfg: Config,
    config_path: Path | str,
    *,
    runner: Runner,
    now: Callable[[], dt.datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    log: DayLog | None = None,
    snapshots: bool = True,
) -> int:
    """1 日分（朝の段取り → レース → status → 週次 → 残りのスナップショット → まとめ）。
    終了コードを返す。snapshots=False ならスナップショット（s26）を取らない。"""
    now = now or _default_now
    sleep = sleep or time.sleep
    date = now().date()
    if log is None:
        log = DayLog(Path(cfg.data_dir), date, now)
    day = _Day(cfg, Path(config_path).resolve(), runner, now, sleep, log, date, snapshots)
    log.line(f"autorun 開始: {date}")
    if day.stop_requested():
        return EXIT_OK
    ready = True
    if today.prepared_json_path(day.data_dir, date).exists():
        log.line("当日の prepared.json があるので朝の段取りは飛ばす")
    else:
        ready = day.morning()
    if ready and not (day.stopped or day.abort_code):
        races = day.load_races()
        if races is not None:
            day.run_races(races)
    if day.abort_code is None and not day.stopped:
        day.status()
        day.weekly()
        day.snap_final()
    day.snap_report()
    if day.stopped:
        day.summary(day.races)
        log.line("STOP で止めた")
        return EXIT_OK
    day.summary(day.races)
    if day.abort_code is not None:
        return day.abort_code
    return EXIT_ANOMALY if log.anomalies else EXIT_OK


# ---------------------------------------------------------------- 本物の子プロセス


def child_python(executable: Path | str | None = None) -> str:
    """子に使う python。`pythonw.exe`（大文字小文字不問）なら同じ場所の `python.exe` を優先する。

    pythonw は標準入出力が無いので、子には console 版を `CREATE_NO_WINDOW` で起動する。
    """
    exe = Path(sys.executable if executable is None else executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return str(console)
    return str(exe)


def subprocess_runner(
    *,
    cwd: Path | str,
    python: Path | str | None = None,
    prefix: tuple[str, ...] = ("-m", "boatev"),
) -> Runner:
    """`[python, *prefix, *args]` を 1 本ずつ起動して終わるまで待つ runner を作る。

    python の既定は `child_python()`。prefix はテストで差し替える（本番は `-m boatev`）。
    標準出力と標準エラーはまとめて UTF-8（不正なバイトは置換）で受ける。タイムアウトでは
    `subprocess.run` が子を kill し、`exit_code=None` を返す。起動できなければ終了 1 相当。
    """

    def runner(args: list[str], timeout: float) -> ChildResult:
        exe = child_python() if python is None else str(python)
        argv = [exe, *prefix, *args]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
                **kwargs,
            )
        except subprocess.TimeoutExpired as e:
            partial = _decode(e.output)
            return ChildResult(None, f"{partial}\nタイムアウト（{timeout:g} 秒で子を止めた）")
        except OSError as e:
            return ChildResult(1, f"子を起動できない（{type(e).__name__}: {e}）: {argv[0]}")
        return ChildResult(proc.returncode, _decode(proc.stdout))

    return runner


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- --plan


def run_plan(cfg: Config, *, now: Callable[[], dt.datetime] | None = None) -> int:
    """当日の予定を表示するだけ（子を起動しない・ファイルを書かない・HTTP なし）。"""
    from boatev import parse_b

    date = (now or _default_now)().date()
    data_dir = Path(cfg.data_dir)
    try:
        rows = parse.read_processed(
            data_dir,
            "races",
            start=date,
            end=date,
            columns=["race_id", "jcd", "rno", "close_time"],
        ).to_pylist()
    except Exception as e:
        print(f"boatev autorun --plan: races が読めない（{type(e).__name__}: {e}）")
        return EXIT_ANOMALY
    prepared = "済み" if today.prepared_json_path(data_dir, date).exists() else "未"
    stop = "あり" if stop_path(data_dir).exists() else "なし"
    if not rows:
        print(
            f"boatev autorun --plan：{date}（番組表が未取得（--prepare の前）、"
            f"準備 {prepared}、STOP {stop}）"
        )
        return EXIT_OK
    rows.sort(key=lambda r: (r["close_time"] is None, r["close_time"], r["race_id"]))
    venues = {r["jcd"] for r in rows}
    print(
        f"boatev autorun --plan：{date}（{len(venues)} 場 {len(rows)} R、"
        f"準備 {prepared}、STOP {stop}）"
    )
    for r in rows:
        name = parse_b.VENUES.get(r["jcd"], "?")
        ct = r["close_time"]
        if ct is None:
            times = "初回 なし／締切なし"
        else:
            close = dt.datetime.combine(date, ct)
            times = f"初回 {close - FIRST_LEAD:%H:%M}／締切 {close:%H:%M}"
        print(f"{times}　{r['jcd']} {name} {int(r['rno'])}R")
    return EXIT_OK


def _write_crash(started: dt.datetime, text: str) -> None:
    """day ログを開けないときの退避先（それも書けなければ黙る）。"""
    with contextlib.suppress(Exception):
        path = Path(tempfile.gettempdir()) / f"boatev-autorun-crash-{started:%Y%m%d-%H%M%S}.txt"
        path.write_text(text, encoding="utf-8")


def run_autorun(
    cfg: Config,
    config_path: Path | str,
    *,
    runner: Runner,
    now: Callable[[], dt.datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    snapshots: bool = True,
) -> int:
    """二重起動の防止・ログを開く・内部エラーと中断の捕捉を含む外側。終了コードを返す。"""
    now = now or _default_now
    started = now()
    log: DayLog | None = None
    try:
        data_dir = Path(cfg.data_dir)
        autorun_dir(data_dir).mkdir(parents=True, exist_ok=True)
        log = DayLog(data_dir, started.date(), now)
        with open(lock_path(data_dir), "a+b") as lock_file:
            if not fetch._try_lock(lock_file):
                log.anomaly(f"別の autorun が動いている: ロックファイル {lock_path(data_dir)}")
                return EXIT_LOCKED
            try:
                return run_day(
                    cfg,
                    config_path,
                    runner=runner,
                    now=now,
                    sleep=sleep,
                    log=log,
                    snapshots=snapshots,
                )
            finally:
                with contextlib.suppress(OSError):
                    fetch._unlock(lock_file)
    except KeyboardInterrupt:
        if log is not None:
            with contextlib.suppress(Exception):
                log.anomaly("中断（Ctrl-C）")
        return EXIT_INTERRUPTED
    except Exception:
        text = f"内部エラー\n{traceback.format_exc()}"
        if log is None:
            _write_crash(started, f"{ANOMALY_MARK} {text}")
        else:
            try:
                log.anomaly(text)
            except Exception:
                _write_crash(started, f"{ANOMALY_MARK} {text}")
        return EXIT_INTERNAL
