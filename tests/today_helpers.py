"""today のテストの共有部品（合成データだけ。実データは使わない）。

当日 D は合成の番組表 `tests/fixtures/parse/B260115.TXT`（架空杯、2026-01-15、平和島 04・
若松 20 の 24 レース。実データではない）。過去の K は parse の出力の形で直接書く。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from boatev import parse
from boatev.config import load_config
from boatev.features import WIND_CODES
from boatev.parse_b import parse_b
from boatev.textnorm import decode_official

# 締切後（確定）オッズページの時点の表示と、締切前の実ページの形（2026-12-23 に観測した
# tab4_refresh。tab4_time は無く、改行・タブを挟んで「オッズ更新時間」と HH:MM が入る）
FINAL_MARK = '<p class="tab4_time">締切時オッズ</p>'
PRE_CLOSE_MARK = (
    '<div class="tab4_refresh">\n\t<p class="tab4_refreshText">\n'
    "\t\tオッズ更新時間\n\t\t11:30\n\t</p>\n"
    "\t</div>"
)


ROOT = Path(__file__).resolve().parent.parent
FIX_B = ROOT / "tests" / "fixtures" / "parse" / "B260115.TXT"
D = dt.date(2026, 1, 15)
JCDS = ("04", "20")
WINDS = tuple(WIND_CODES)


def now_at(date: dt.date = D, hour: int = 8, minute: int = 0) -> dt.datetime:
    from boatev.today import JST

    return dt.datetime(date.year, date.month, date.day, hour, minute, tzinfo=JST)


def make_cfg(tmp_path: Path):
    cfg = load_config(ROOT / "config.example.yaml")
    return dataclasses.replace(
        cfg,
        role="exec",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        reports_dir=tmp_path / "reports",
        sevenzip=Path("unused-7z"),
        lzh_base="https://lzh.example.invalid/od2",
    )


def b_racer_ids() -> list[int]:
    """合成 B の出走選手の登録番号（重複なし、昇順）。"""
    b = parse_b(decode_official(FIX_B.read_bytes()), D)
    return sorted({e["racer_id"] for e in b.entries})


def place_b(cfg, date: dt.date = D) -> Path:
    """合成 B の TXT を `data/raw/B/<YYYYMM>/B<YYMMDD>.TXT` に置く（7-Zip を呼ばない）。"""
    dest = Path(cfg.data_dir) / "raw" / "B" / f"{date:%Y%m}" / f"B{date:%y%m%d}.TXT"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(FIX_B.read_bytes())
    return dest


def past_k_tables(
    date: dt.date,
    racer_ids: list[int],
    *,
    jcds: Iterable[str] = JCDS,
    rnos: Iterable[int] = (1, 2, 3),
    shift: int = 0,
) -> dict[str, list[dict[str, Any]]]:
    """過去の 1 日分の parse の 4 テーブル（entries・payouts は空）。

    選手は racer_ids を順に回して当てる。F・欠場 K・風向 null のレースも混ぜる。
    """
    races: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    n = date.toordinal() + shift
    i = 0
    for jcd in jcds:
        for rno in rnos:
            rid = f"{date:%Y%m%d}{jcd}{rno:02d}"
            k = n + rno + int(jcd)
            wind = None if k % 7 == 0 else WINDS[k % len(WINDS)]
            races.append(
                {
                    "race_id": rid,
                    "date": date,
                    "jcd": jcd,
                    "venue": "場",
                    "rno": rno,
                    "race_name": "一般",
                    "grade": None,
                    "event_name": "合成開催",
                    "distance": 1800,
                    "close_time": dt.time(10 + rno, 30),
                    "entry_fixed": False,
                    "weather": "晴",
                    "wind_dir": wind,
                    "wind_speed": k % 5,
                    "wave": k % 4,
                    "canceled": False,
                }
            )
            for b in range(1, 7):
                racer = racer_ids[(n + i) % len(racer_ids)]
                i += 1
                fin: int | None = (b + k) % 6 + 1
                status = None
                st: float | None = 0.10 + (b + k) % 5 / 100
                if (b + k) % 11 == 0:
                    fin, status, st = None, "F", -0.01
                elif (b + k) % 13 == 0:
                    fin, status, st = None, "K", None
                results.append(
                    {
                        "race_id": rid,
                        "boat": b,
                        "racer_id": racer,
                        "course": b,
                        "exhibition_time": 6.70 + b / 100,
                        "st": st,
                        "finish": fin,
                        "status": status,
                        "status_code": None if status is None else f"{status}0",
                        "race_time": None if fin is None else 110.0 + fin,
                    }
                )
    return {"races": races, "entries": [], "results": results, "payouts": []}


def place_tables(cfg, date: dt.date, tables: dict[str, list[dict[str, Any]]]) -> None:
    meta = {
        parse._META_B: "b",
        parse._META_K: f"k{date:%Y%m%d}",
        parse._META_VERSION: parse.PARSE_VERSION,
    }
    parse.write_tables(cfg.data_dir, date, tables, meta, parse.SCHEMAS)


def place_history(cfg, days_before: Iterable[int] = (1, 2, 3, 5, 10), date: dt.date = D) -> list:
    """date の days_before 日前に過去の K を置き、置いた日（古い順）を返す。"""
    ids = b_racer_ids()
    placed = sorted(date - dt.timedelta(days=n) for n in days_before)
    for d in placed:
        place_tables(cfg, d, past_k_tables(d, ids))
    return placed


# ---------------------------------------------------------------- bets_log の行（W3〜W5 で共用）


def log_row(
    date: dt.date,
    jcd: str = "04",
    rno: int = 1,
    *,
    decision: str = "bet",
    boat: int | None = 1,
    stake: int = 100,
    decided_at: dt.datetime | None = None,
    rules=None,
    **fields: Any,
) -> dict[str, Any]:
    """bets_log の 1 行（全列）。見送りは boat・p・オッズ・EV を null、stake を 0 にする。
    candidate_boat は既定で null（候補つきの見送りは fields で candidate_boat・skip_reason・
    p_final・odds_at_bet・ev を渡す）。

    fields で任意の列を上書きする（`placed`・`payout_yen`・`result` など）。
    """
    from boatev import betslog
    from boatev.betting import BettingRules

    rid = f"{date:%Y%m%d}{jcd}{rno:02d}"
    if decided_at is None:
        decided_at = now_at(date, 9, 0) + dt.timedelta(minutes=10 * rno + int(jcd))
    bet = decision == "bet"
    row: dict[str, Any] = {
        "race_id": rid,
        "date": date,
        "jcd": jcd,
        "rno": rno,
        "close_time": dt.time(10 + rno // 2, 30 * (rno % 2)),
        "decided_at": decided_at,
        "decision": decision,
        "skip_reason": None if bet else "no_qualifying_candidate",
        "boat": boat if bet else None,
        "candidate_boat": None,
        "p_model": 0.28 if bet else None,
        "p_final": 0.30 if bet else None,
        "q_market": 0.25 if bet else None,
        "odds_at_bet": 4.0 if bet else None,
        "ev": 1.2 if bet else None,
        "kelly_f": 0.0166 if bet else None,
        "stake": stake if bet else 0,
        "bankroll_yen": 10_000,
        "rules_json": betslog.rules_json(rules if rules is not None else BettingRules()),
        "model_sha256": "0" * 64,
        "temperature": 1.0,
        "alpha": 1.0,
        "beta": 1.0,
        "placed": None,
        "placed_stake_yen": None,
        "placed_at": None,
        "status": None,
        "race_canceled": None,
        "finish": None,
        "win_payout_per100": None,
        "result": None,
        "payout_yen": None,
        "placed_payout_yen": None,
        "final_odds": None,
        "settled_at": None,
        "unsettled_reason": None,
    }
    unknown = set(fields) - set(row)
    if unknown:
        raise KeyError(f"bets_log に無い列: {sorted(unknown)}")
    row.update(fields)
    return row


def write_log(cfg, rows: list[dict[str, Any]]) -> None:
    """rows を日ごとに bets_log のファイルへ書く。"""
    from boatev import betslog

    by_day: dict[dt.date, list[dict[str, Any]]] = {}
    for r in rows:
        by_day.setdefault(r["date"], []).append(r)
    for day, day_rows in by_day.items():
        betslog.write_day(cfg.data_dir, "bets_log", day, day_rows)


# ---------------------------------------------------------------- --race（W4）の部品

PAGE_BASE = "https://page.example.invalid/owpc/pc/race"  # 実在しないホスト（HTTP はモックだけ）
FIX_PAGES = ROOT / "tests" / "fixtures" / "pages"
_FIX_LINK = "racelist?rno=3&amp;jcd=04&amp;hd=20260115"  # 合成ページのレース
# 合成オッズページの単勝の表の値（1〜6 号艇、締切時オッズ）
FIX_WIN_ODDS = {1: "2.5", 2: "3.4", 3: "10.0", 4: "7.7", 5: "25.3", 6: "99.9"}


def race_cfg(tmp_path: Path, **kw):
    """--race 用の設定（role=exec、ページの起点は実在しないホスト）。"""
    return dataclasses.replace(make_cfg(tmp_path), race_page_base=PAGE_BASE, **kw)


def save_synth_models(
    models_dir: Path,
    *,
    temperature: float = 0.8,
    alpha: float = 0.9,
    beta: float = 0.2,
    seed: int = 202612,
) -> str:
    """1 号艇選好の軽量な段階 1・2 モデルを保存し、model_sha256 を返す。

    `tests/test_backtest.py::save_synth_models` と同じ作り方（LightGBM のテキスト形式と JSON）。
    """
    import lightgbm as lgb
    import numpy as np

    from boatev import blend, model

    rng = np.random.default_rng(seed)
    n_rows = 180
    x = rng.normal(size=(n_rows, len(model.MODEL_FEATURES)))
    boats = np.tile(np.arange(1, 7), n_rows // 6)
    x[:, model.MODEL_FEATURES.index("boat")] = boats
    x[:, model.MODEL_FEATURES.index("nat_win")] = 7.5 - 0.5 * boats
    for col_name in model.MODEL_CATEGORICAL:
        x[:, model.MODEL_FEATURES.index(col_name)] = rng.integers(1, 5, size=n_rows)
    y = (boats == 1).astype(np.float64)
    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(model.MODEL_FEATURES),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=5)
    model.save_fundamental(
        models_dir,
        booster.model_to_string(num_iteration=5),
        {"temperature": temperature, "features": list(model.MODEL_FEATURES)},
    )
    sha = model.load_fundamental(models_dir).meta["model_sha256"]
    blend.save_blend(models_dir, alpha, beta, sha, {"temperature": temperature})
    return sha


def _for_race(text: str, date: dt.date, jcd: str, rno: int) -> str:
    assert _FIX_LINK in text
    return text.replace(_FIX_LINK, f"racelist?rno={rno}&amp;jcd={jcd}&amp;hd={date:%Y%m%d}")


def beforeinfo_page(date: dt.date = D, jcd: str = "04", rno: int = 3) -> bytes:
    """合成の直前情報ページ（展示 6.70〜6.90、曇り・西 3m・波 7cm、10:45現在）。"""
    text = (FIX_PAGES / "beforeinfo.html").read_text(encoding="utf-8")
    return _for_race(text, date, jcd, rno).encode("utf-8")


_EXH_TIMES = ("6.70", "6.81", "6.75", "6.77", "6.90", "6.66")  # 1〜6 号艇の展示タイム
_START_EXH_SPANS = tuple(
    f'<span class="table1_boatImage1Number is-type{n}">{n}</span>' for n in (2, 1, 3, 5, 4, 6)
)


def blank_beforeinfo_page(
    *, blank_times: int = 6, start_exhibition: bool = False, jcd: str = "04", rno: int = 3
) -> bytes:
    """展示が載る前の合成の直前情報ページ。

    展示タイムを先頭から blank_times 艇ぶん空（&nbsp;）にする。
    start_exhibition=False ならスタート展示の艇番のスパンも消す（6・False が展示前の形）。
    """
    text = (FIX_PAGES / "beforeinfo.html").read_text(encoding="utf-8")
    for t in _EXH_TIMES[:blank_times]:
        old = f'<td rowspan="4">{t}</td>'
        assert text.count(old) == 1, old
        text = text.replace(old, '<td rowspan="4">&nbsp;</td>')
    if not start_exhibition:
        for old in _START_EXH_SPANS:
            assert text.count(old) == 1, old
            text = text.replace(old, "")
    return _for_race(text, D, jcd, rno).encode("utf-8")


def odds_page(
    date: dt.date = D,
    jcd: str = "04",
    rno: int = 3,
    odds: dict[int, float | None] | None = None,
    *,
    final: bool = False,
) -> bytes:
    """合成の単勝オッズページ。odds の値 None は欠場。final=False は締切前の表示。"""
    text = (FIX_PAGES / "odds.html").read_text(encoding="utf-8")
    for boat, v in (odds or {}).items():
        old = f'<td class="oddsPoint ">{FIX_WIN_ODDS[boat]}</td>'
        assert text.count(old) == 1, old
        new_v = "欠場" if v is None else f"{v:.1f}"
        text = text.replace(old, f'<td class="oddsPoint ">{new_v}</td>')
    if not final:
        assert text.count(FINAL_MARK) == 1
        text = text.replace(FINAL_MARK, PRE_CLOSE_MARK)
    return _for_race(text, date, jcd, rno).encode("utf-8")


class FakeClock:
    """偽の単調時計と sleep（sleep は時計を進めるだけ）。"""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        assert sec >= 0
        self.now += sec


class FakeResponse:
    def __init__(self, url: str, status_code: int = 200, content: bytes = b"") -> None:
        self.url = url
        self.status_code = status_code
        self.content = content


class PageSession:
    """URL からページを作って返す偽のセッション（ネットワークに出ない）。

    要求の (URL, 開始時刻) を残し、1 件ごとに偽の時計を duration 秒進める。
    odds は艇 → オッズ（None は欠場）、final は締切時オッズのページを返すか。
    handler(url, kind, n) が None 以外を返せばそれを応答にする（例外を投げてもよい）。
    """

    def __init__(
        self,
        clock: FakeClock,
        *,
        odds: dict[int, float | None] | None = None,
        final: bool = False,
        duration: float = 0.5,
        handler=None,
    ) -> None:
        self.clock = clock
        self.odds = odds
        self.final = final
        self.duration = duration
        self.handler = handler
        self.calls: list[tuple[str, float]] = []
        self.bodies: list[bytes] = []

    def get(self, url, **kwargs):
        from urllib.parse import parse_qs, urlsplit

        n = len(self.calls)
        self.calls.append((url, self.clock.now))
        self.clock.now += self.duration
        parts = urlsplit(url)
        kind = "odds" if parts.path.endswith("/oddstf") else "beforeinfo"
        q = parse_qs(parts.query)
        date = dt.datetime.strptime(q["hd"][0], "%Y%m%d").date()
        jcd, rno = q["jcd"][0], int(q["rno"][0])
        if self.handler is not None:
            resp = self.handler(url, kind, n)
            if resp is not None:
                return resp
        if kind == "odds":
            body = odds_page(date, jcd, rno, self.odds, final=self.final)
        else:
            body = beforeinfo_page(date, jcd, rno)
        self.bodies.append(body)
        return FakeResponse(url, content=body)

    @property
    def urls(self) -> list[str]:
        return [u for u, _ in self.calls]

    @property
    def starts(self) -> list[float]:
        return [t for _, t in self.calls]


# ---------------------------------------------------------------- s26 シャドー記録の部品


def build_race_base(root: Path) -> None:
    """root に --race の世界（準備済みの当日＝合成 B と過去 K、合成モデル）を作る。

    `tests/test_today.py::race_base` と同じ作り方（取得はしない。run_download は 0 を返す偽物）。
    """
    import contextlib

    import pytest

    from boatev import download, today

    cfg = race_cfg(root)
    place_b(cfg)
    place_history(cfg)
    with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(None):
        mp.setattr(download, "run_download", lambda *a, **k: 0)
        assert today.run_prepare(cfg, now=now_at()) == 0
    save_synth_models(cfg.models_dir)


def copy_race_base(base: Path, dest: Path, **kw):
    """build_race_base で作った世界を dest に写し、その設定を返す。"""
    import shutil

    shutil.copytree(base / "data", dest / "data")
    shutil.copytree(base / "models", dest / "models")
    return race_cfg(dest, **kw)


SNAPSHOT_LEAD_MIN = {"T-10": 10, "T-2": 2}


def snapshot_rows(
    *,
    date: dt.date,
    jcd: str,
    rno: int,
    close: dt.time,
    label: str,
    fetched_at: dt.datetime,
    odds: dict[int, float | None] | None = None,
    source: str = "snapshot",
    page_file: str | None = None,
) -> list[dict[str, Any]]:
    """取れたスナップショット（status ok）の艇 1〜6 の行（plan 2.2 の snapshots の全列）。

    odds は艇 → オッズ（既定は合成ページの値、0.0 は票数 0、None は欠場）。
    """
    from boatev.today import JST

    vals: dict[int, float | None] = {b: float(v) for b, v in FIX_WIN_ODDS.items()}
    vals.update(odds or {})
    close_at = dt.datetime.combine(date, close, tzinfo=JST)
    target = close_at - dt.timedelta(minutes=SNAPSHOT_LEAD_MIN[label])
    tag = label.replace("-", "")
    page = page_file or f"{jcd}_{rno:02d}_{tag}_{fetched_at:%H%M%S}.html"
    rows = []
    for b in range(1, 7):
        v = vals.get(b)
        state = "absent" if v is None else ("zero_votes" if v == 0.0 else "priced")
        rows.append(
            {
                "race_id": f"{date:%Y%m%d}{jcd}{rno:02d}",
                "date": date,
                "jcd": jcd,
                "rno": rno,
                "close_time": close,
                "label": label,
                "boat": b,
                "target_at": target,
                "fetched_at": fetched_at,
                "status": "ok",
                "reason": None,
                "odds_state": state,
                "odds": v if state == "priced" else None,
                "page_file": page,
                "recorded_at": fetched_at,
                "source": source,
            }
        )
    return rows
