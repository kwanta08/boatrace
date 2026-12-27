# s28 api — `boatev/decay.py`・CLI・autorun の形（plan revision 2 に合わせた。変えた所に【r2】）

受入テスト（W0）と実装（W1〜W3）はこの形に合わせる。ここに無い内部の関数・名前は実装の自由。
変えたくなったら本体に返す（勝手に変えない）。

## 1. 定数（`boatev/decay.py`）

```python
DECAY_SUBDIR = "decay"  # data/today/shadow/decay/
PARAMS_SUBDIR = "params"  # params/v<N>.json
SELECT_SUBDIR = "select"  # select/<YYYYMMDD>.parquet
SCORED_SUBDIR = "scored"  # scored/<YYYYMMDD>.parquet
SUMMARY_JSON = "summary.json"
SUMMARY_TXT = "summary.txt"
STOP_NAME = "STOP"
LOCK_NAME = "decay.lock"  # data/today/.locks/decay.lock

MODEL_M0, MODEL_M1, MODEL_M2 = "M0", "M1", "M2"
STATUS_PROVISIONAL, STATUS_OFFICIAL = "provisional", "official"

M2_EV_EDGES = (1.5, 2.0)  # EV 帯 0:[〜1.5) 1:[1.5,2.0) 2:[2.0〜)
M2_ODDS_EDGES = (5.0, 10.0, 20.0)  # オッズ帯 0:[〜5) 1:[5,10) 2:[10,20) 3:[20〜)
SHRINK_K = 20
KEEP_EV = 1.0

OFFICIAL_FROM = dt.date(2026, 12, 24)
OFFICIAL_DAYS = 14  # 〜2027-01-06
OFFICIAL_MIN_N = 50
FREEZE_MAX_FINAL_MISSING_RATE = (
    0.01  # 【r2】完全な日：中止でないレースのうち確定オッズの無いレースの割合の上限
)

# 【r2】bets_log の判定時点の列（選別・推定・観測はこれだけを読む）
DECISION_COLUMNS = (
    "race_id",
    "date",
    "jcd",
    "rno",
    "close_time",
    "decided_at",
    "decision",
    "skip_reason",
    "boat",
    "candidate_boat",
    "p_model",
    "p_final",
    "q_market",
    "odds_at_bet",
    "ev",
    "rules_json",
)

REPORT_ODDS_EDGES = (2.0, 5.0, 10.0, 20.0, 50.0)
REPORT_EV_EDGES = (1.0, 1.1, 1.5, 2.0, 3.0)
REPORT_P_EDGES = (0.05, 0.1, 0.2, 0.4)

# 昇格条件（案）
PROMO_MIN_EV_FINAL = 1.05
PROMO_MIN_N = 100
PROMO_MIN_SHARE_OF_M0 = 0.30
PROMO_CALIBRATION = (0.90, 1.10)
PROMO_MAX_MISSING = 0.02

# 観測の除外の理由（plan 2.2 の順）
EXCL_CANCELED = "canceled"
EXCL_NO_OUTCOME = "no_outcome"  # 【r2】
EXCL_TOKUBARAI = "tokubarai"
EXCL_T5_ZERO = "t5_zero"
EXCL_T5_ABSENT = "t5_absent"
EXCL_T5_UNLISTED = "t5_unlisted"
EXCL_T5_MISSING = "t5_missing"
EXCL_ABSENT = "absent"
EXCL_FINAL_MISSING = "final_missing"

# 選別
UNIVERSE_ALL = "all"
UNIVERSE_CANDIDATE = "candidate"
SEL_LATE = "late"
SEL_NO_CLOSE_TIME = "no_close_time"
SEL_NO_RULES = "no_rules"

# 採点の状態
SCORE_OK = "scored"
SCORE_STALE = "stale"
SCORE_CANCELED = "canceled"
SCORE_NO_OUTCOME = "no_outcome"
SCORE_TOKUBARAI = "tokubarai"
SCORE_ABSENT = "absent"  # 【r2】確定オッズが無く results の status が K/F/L（欠測に数えない）
SCORE_FINAL_MISSING = "final_missing"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130


class DecayError(Exception): ...
```

## 2. データの形

### 2.1 日の記録（入力）

```python
@dataclass(frozen=True)
class DayRecords:
    date: dt.date
    bets: list[dict]                     # betslog.read_day(…, TABLE_BETS_LOG, date)
    t5: list[dict]                       # betslog.read_day(…, TABLE_ODDS_T5, date)
    probs: list[dict]                    # shadow.read_day(…, TABLE_PROBS, date)（そのまま。今の判定への絞り込みは中で）
    snaps: list[dict]                    # shadow.read_day(…, TABLE_SNAPSHOTS, date)
    final_odds: dict[tuple[str, int], float]   # odds_win の snapshot=final（today._read_final_odds と同じ形）
    outcomes: dict[str, betslog.RaceOutcome]   # betslog.race_outcomes（無ければ {}）

    @property
    def settled(self) -> bool: ...       # final_odds が 1 件以上

def race_has_outcome(outcome: betslog.RaceOutcome | None) -> bool   # 【r2】中止、または results があり 1 着がある
def day_coverage(rec: DayRecords) -> dict    # 【r2】{"races", "canceled", "with_outcome", "with_final", "complete": bool}
    # races = bets_log のレース数、with_outcome・with_final は中止でないレースのうち。complete は plan 2.1 の完全な日
```

`load_day(data_dir: Path, date: dt.date) -> DayRecords`（ファイルが無い表は空。読めなければ DecayError）。

### 2.2 観測

```python
@dataclass(frozen=True)
class Obs:
    date: dt.date
    race_id: str
    boat: int
    role: str | None            # shadow.ROLE_BET / ROLE_CANDIDATE / None
    p_star: float | None
    odds_t5: float | None       # priced だけ
    t5_state: str               # "priced" / "zero_votes" / "absent" / "unlisted" / "missing"
    ev_t5: float | None
    final_odds: float | None    # 0.0 以下は None
    excluded: str | None        # EXCL_*（None なら r・l がある）
    r: float | None
    l: float | None
    ev_final: float | None
    odds_t10: float | None
    odds_t2: float | None

def observations(rec: DayRecords) -> list[Obs]
```

### 2.3 純粋な関数

```python
def band_of(x: float, edges: Sequence[float]) -> int          # 下端を含む。edges[i-1] <= x < edges[i] → i
def m2_cell(ev_t5: float, odds_t5: float) -> tuple[int, int]  # (EV 帯, オッズ帯)
def distribution(obs: Sequence[Obs], *, days: Sequence[dt.date], unsettled: Sequence[dt.date]) -> dict
def report_text(dist: dict) -> str
def estimate(obs: Sequence[Obs], *, version: int, status: str, est_from: dt.date, est_to: dt.date,
             created_at: dt.datetime) -> dict            # 3 節の JSON（候補・除外なしだけを使う）
def validate_params(d: Mapping, *, version: int | None = None) -> dict   # 形が違えば DecayError
def l_hat(params: Mapping, model: str, ev_t5: float, odds_t5: float) -> float  # M1 / M2
def select_day(date: dt.date, bets: Sequence[Mapping], t5: Sequence[Mapping], probs: Sequence[Mapping],
               params_list: Sequence[Mapping], *, selected_at: dt.datetime) -> list[dict]
    # 確定オッズ・成績は引数に無い。【r2】bets の行は入口で DECISION_COLUMNS に絞る（精算の列は読まない）。
    # 全レース × (M0, 版ごとの M1・M2) の select 行。EV_T5 は Decimal(str(p)) * Decimal(str(odds)) で計算し直す
def score_day(rec: DayRecords, select_rows: Sequence[Mapping], *, scored_at: dt.datetime) -> list[dict]
def summarize(select_by_day: Mapping[dt.date, Sequence[Mapping]], scored_by_day: Mapping[dt.date, Sequence[Mapping]],
              bets_by_day: Mapping[dt.date, Sequence[Mapping]], params_list: Sequence[Mapping],
              *, settled_days: Sequence[dt.date], generated_at: dt.datetime, official_note: str | None) -> dict
def summary_text(summary: Mapping) -> str
```

`distribution` の返す dict（JSON にできる）：

```
{"days": ["2026-12-24", …], "unsettled": [...],
 "populations": {
   "all" | "candidates" | "bets": {
     "excluded": {"final_missing": 1, …},          # 理由 → 件数（0 の理由は省いてよい）
     "overall": STATS,
     "by_day": {"2026-12-24": STATS, …},
     "by_odds": {"1-2": STATS, "2-5": …, "5-10", "10-20", "20-50", "50-"},
     "by_ev": {"-1.0", "1.0-1.1", "1.1-1.5", "1.5-2.0", "2.0-3.0", "3.0-", "no_p"},
     "by_p": {"-0.05", "0.05-0.1", "0.1-0.2", "0.2-0.4", "0.4-", "no_p"}}}}
STATS = {"n": int, "r_median": f|None, "r_q1": f|None, "r_q3": f|None, "l_median": f|None, "l_mean": f|None,
         "ev_t5_median": f|None, "ev_final_median": f|None, "keep_n": int, "keep_base": int, "keep_rate": f|None,
         "t10_n": int, "t10_r_median": f|None, "t2_n": int, "t2_r_median": f|None}
```

帯のキーは文字列（上のとおり）。件数 0 の帯は省いてよい。中央値・四分位は `statistics.median` と
`statistics.quantiles(n=4, method="inclusive")`（件数 1 なら q1=q3=その値）。

## 3. 版の JSON（`params/v<N>.json`、UTF-8、`json.dumps(…, ensure_ascii=False, indent=2, sort_keys=True)`）

```json
{
  "format": "boatev-decay-params",
  "format_version": 1,
  "version": 1,
  "status": "provisional",
  "est_from": "2026-12-24",
  "est_to": "2026-12-26",
  "created_at": "2026-12-27T23:00:00+09:00",
  "population": "candidates",
  "n": 262,
  "n_by_day": {"2026-12-24": 80, "...": 0},
  "excluded": {"canceled": 1},
  "inputs_sha256": "<(race_id, boat, l) の並びの sha256>",
  "coverage": {"2026-12-24": {"races": 166, "canceled": 0, "with_outcome": 166, "with_final": 166, "complete": true}},
  "last_settled_at_creation": "2026-12-26",
  "m1": {"l_hat": -1.10, "factor": 0.33},
  "m2": {
    "ev_edges": [1.5, 2.0],
    "odds_edges": [5.0, 10.0, 20.0],
    "shrink_k": 20,
    "cells": [
      {"ev_band": 0, "odds_band": 0, "n": 32, "median_l": -0.43, "l_hat": -0.68}
    ]
  }
}
```

- cells は 12 個（ev_band 0〜2 × odds_band 0〜3、この順）。n=0 のセルは median_l=null、l_hat=m1.l_hat
- factor = exp(l_hat)。n が 0（使える候補が無い）なら推定しない（DecayError）
- `estimate` は coverage・last_settled_at_creation を引数で受けない（`run_estimate`・自動作成が足して書く。【r2】
  `estimate(…)` の返り値に `coverage`・`last_settled_at_creation` が無くてもよい。書く前に足す）
- 【r2.1】書かれた版には coverage（日 → 網羅の dict）と last_settled_at_creation（日付）が必須。`validate_params` は無ければ DecayError
- `validate_params`：format・format_version・version（int ≥ 1、ファイル名と同じ）・status・日付・n・m1.l_hat（有限）・
  m2 の edges・shrink_k・cells 12 個（帯の組が全部・l_hat 有限）を検査する

## 4. 表（parquet）

### select/<YYYYMMDD>.parquet（キー：race_id, model, param_version。書いた行は変えない）

| 列 | 型 | |
|---|---|---|
| race_id | string | |
| date | date32 | |
| model | string | M0/M1/M2 |
| param_version | int32 | M0 は 0 |
| boat | int32 | 選んだ艇。選ばなければ null |
| universe | string | all / candidate |
| excluded | string | late / no_close_time / no_rules / null |
| p_star | float64 | 選んだ艇の（選ばなければ null。以下同じ） |
| odds_t5 | float64 | |
| ev_t5 | float64 | |
| l_hat | float64 | M0 は null |
| ev_hat | float64 | M0 は ev_t5 |
| cell | string | M2 だけ `"e{ev_band}o{odds_band}"` |
| n_eligible | int32 | 資格（p_min・odds）を満たした艇の数 |
| decided_at | timestamp[ms, +09:00] | bets_log の |
| odds_at | timestamp[ms, +09:00] | T-5 の取得時刻（plan 2.7） |
| close_time | time32[ms] | |
| selected_at | timestamp[ms, +09:00] | この行を書いた時刻 |

### scored/<YYYYMMDD>.parquet（select の boat のある行だけ。毎回作り直す）

race_id, date, model, param_version, boat, p_star, odds_t5, ev_t5, l_hat, ev_hat（select と同じ型）＋

| 列 | 型 | |
|---|---|---|
| final_odds | float64 | 0.0 以下・無しは null |
| ev_final | float64 | scored だけ |
| r | float64 | scored だけ |
| l | float64 | scored だけ |
| keep | bool | scored だけ（ev_final ≥ 1.0） |
| result | string | hit / lose / refund（成績のある行） |
| payout_per100 | int32 | 100 円あたりの払戻（成績のある行） |
| score_state | string | SCORE_*（plan 2.8 の順で最初に当たったもの） |
| scored_at | timestamp[ms, +09:00] | |

### summary.json

```
{"generated_at": iso, "selected_days": [...], "settled_days": [...],
 "versions": [{"version": 1, "status": "provisional", "est_from": …, "est_to": …, "n": 262, "m1_l_hat": …}],
 "primary_version": 1 | null,
 "official": {"version": int | null, "note": str | null},
 "consistency": {"races_checked": int, "m0_mismatch": int, "mismatch_races": [...]},   # probs のあるレースの M0 と bets_log の役の艇
 "by_version": {"1": {"in_sample": PERIOD, "out_of_sample": PERIOD, "promotion": {"M1": PROMO, "M2": PROMO}}}}
PERIOD = {"days": [...], "M0": METRICS, "M1": METRICS, "M2": METRICS}
METRICS = {"races": int, "selected": int, "scored": int, "mean_ev_t5": f|None, "mean_ev_hat": f|None,
           "mean_ev_final": f|None, "median_ev_final": f|None, "keep_rate": f|None, "median_r": f|None,
           "roi": f|None, "hits": int, "calibration": f|None, "median_l_resid": f|None,
           "input_missing": int, "final_missing": int, "stale": int, "missing_rate": f|None}
# 【r2】数え方は plan 2.9（races = 日の集合の bets_log のレース数、平均・中央値・保持率・キャリブレーションは scored の行だけ、
#        欠測率 = max(input_missing/races, (final_missing+stale)/selected)）。日の集合も plan 2.9
PROMO = {"provisional": bool, "ev_final_gt_m0": bool, "ev_final_ge_min": bool, "n_ge_min": bool,
         "calibration_ok": bool, "share_ge_min": bool, "missing_ok": bool, "all": bool}
```

## 5. 入出力とコマンド

```python
def decay_dir(data_dir: Path) -> Path            # shadow.shadow_dir(data_dir) / "decay"
def params_path(data_dir: Path, version: int) -> Path
def select_path(data_dir: Path, date: dt.date) -> Path
def scored_path(data_dir: Path, date: dt.date) -> Path
def stop_path(data_dir: Path) -> Path
def lock_path(data_dir: Path) -> Path            # data/today/.locks/decay.lock
def record_days(data_dir: Path) -> list[dt.date] # bets_log のある日（昇順）
def load_params(data_dir: Path) -> tuple[list[dict], list[str]]   # (検査を通った版（版数順）, 使えない版の説明)
def write_params(data_dir: Path, params: Mapping) -> Path         # 同じ版のファイルがあれば DecayError（書かない）

def run_report(cfg: Config, *, start: dt.date | None = None, end: dt.date | None = None,
               json_path: Path | None = None, now: dt.datetime | None = None) -> int
def run_estimate(cfg: Config, *, start: dt.date, end: dt.date, official: bool = False,
                 allow_incomplete: bool = False, now: dt.datetime | None = None) -> int   # 【r2.1】allow_incomplete
def run_update(cfg: Config, *, now: dt.datetime | None = None) -> int
def run_status(cfg: Config) -> int
```

- `run_report`：既定 start = 最初の記録の日、end = now の前日。end ≥ 今日は前日に詰める（今日は読まない）。
  対象の日が無ければ「対象の日が無い」で 0。読めない表があれば 1
- `run_estimate`：end < 今日。【r2】decay.lock を取る。期間内の bets_log のある日がすべて完全な日（plan 2.1）でなければ、その日と理由を出して 1。
  official なら使える候補 ≥ OFFICIAL_MIN_N でなければ 1。次の版数（既存の最大 + 1）で書いて 0。版の要約を出す
- `run_update`：STOP があれば「止めてある」で書かずに 0。ロックが取れなければ 1。【r2】正式版の自動作成（plan 2.5）→
  全記録日の select を書き足し → 精算済みの日の scored を作り直し → summary を書き直す。
  途中の日の失敗は続けて最後に 1（書けたものは残す）。標準出力の最初の行は `シャドー採点 <today>: ` で始まる要約
- `run_status`：`summary.txt` を出すだけ（書かない・記録を読まない）。無ければ案内を出して 0

CLI（`boatev/cli.py`）：`boatev decay (--report [--from D] [--to D] [--json PATH] | --estimate --from D --to D [--official] [--allow-incomplete] | --update | --status) [--config PATH]`。
`--report`・`--estimate`・`--update`・`--status` はどれか 1 つ（argparse の相互排他・必須）。`--estimate` は `--from`・`--to` 必須。
KeyboardInterrupt → 130。`IMPLEMENTED_COMMANDS` と help に `decay` を足す。

## 6. autorun（`boatev/autorun.py`）

```python
KIND_DECAY = "decay"
CHILD_TIMEOUT_SEC[KIND_DECAY] = 600
child_args(KIND_DECAY, cfg_path) == ["decay", "--update", "--config", str(cfg_path)]
def decay_stop_path(data_dir: Path) -> Path      # = decay.stop_path(data_dir) と同じ場所
_Day.decay(self) -> None
run_day(…, snapshots: bool = True, decay: bool = True) -> int
```

ログの行（テストはこの文字列の頭で探す）：
- 飛ばす：`シャドー採点は止めてある: <path>`（【r2】autorun の STOP が段の直前にあるときは、この行も子も無し。何も書かない）
- 失敗：`シャドー採点（decay --update）が失敗（<_shown(res)>）：本判定には影響しない`
- 例外：`シャドー採点（decay --update）を起動できない（<型>: <説明>）：本判定には影響しない`
