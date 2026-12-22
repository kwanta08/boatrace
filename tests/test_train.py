"""boatev.train（`boatev train` 段階 1・段階 2）のテスト。

前半は label_rows・align_valid_odds を合成の表で直接呼ぶ。後半は tmp_path に parse・pageparse の形で
合成の表を書き、run_features → run_train を通す（パイプライン）。設定の data_dir・models_dir・
reports_dir はすべて tmp_path 配下に差し替える（リポジトリ直下の models/・reports/ には書かない）。

合成データ：学習期間の終わり（2024-06-11〜06-30 の 20 日、1 日 6 レース）と検証期間の始め
（2024-07-01〜07-10 の 10 日、1 日 4 レース）。1 号艇が約 2/3 のレースで 1 着。どの日も
2R に欠場艇（6 号艇、status K）、3R は中止（races.canceled True、results なし）、4R は同着
（1・2 号艇が 1 着）、1R の 6 号艇は F。学習期間の 5R は 6 号艇の results の行が無い。
検証期間の日は snapshot="final" の単勝オッズ（odds_win）も置く（学習期間は 0 行のまま）。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import io
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_features import WINDS, _record_opened, entry, place_before, place_day

from boatev import blend, features, model, pageparse, parse, split, train
from boatev.cli import main
from boatev.config import load_config

ROOT = Path(__file__).resolve().parent.parent
JCD = "01"

TRAIN_DAYS = [dt.date(2024, 6, 11) + dt.timedelta(days=i) for i in range(20)]
VALID_DAYS = [dt.date(2024, 7, 1) + dt.timedelta(days=i) for i in range(10)]
TRAIN_RACES = 6
VALID_RACES = 4
R_F = 1  # 6 号艇が F（対象に残りラベル 0）
R_ABSENT = 2  # 6 号艇が欠場（status K）
R_CANCELED = 3  # 中止
R_TIE = 4  # 1・2 号艇が同着 1 着
R_NOROW = 5  # 6 号艇の results の行が無い（学習期間だけ）
TEST_DAYS = [dt.date(2025, 7, 1), dt.date(2025, 7, 2)]

TRAIN_P = next(p for p in split.DEFAULT_PERIODS if p.name == "train")
VALID_P = next(p for p in split.DEFAULT_PERIODS if p.name == "valid")
TEST_P = next(p for p in split.DEFAULT_PERIODS if p.name == "test")


def make_cfg(base: Path):
    """data_dir・models_dir・reports_dir を base 配下にした設定。"""
    cfg = load_config(ROOT / "config.example.yaml")
    cfg = dataclasses.replace(
        cfg,
        role="exec",
        data_dir=base / "data",
        models_dir=base / "models",
        reports_dir=base / "reports",
    )
    for p in (cfg.data_dir, cfg.models_dir, cfg.reports_dir):
        assert p.resolve().is_relative_to(base.resolve()), p
    return cfg


def rid(date: dt.date, rno: int) -> str:
    return f"{date:%Y%m%d}{JCD}{rno:02d}"


def signal_day(date: dt.date, n_races: int) -> dict:
    """1 日分の parse の 4 テーブルの行（1 号艇が勝ちやすい着順）。"""
    races, entries, results, payouts = [], [], [], []
    for rno in range(1, n_races + 1):
        r = rid(date, rno)
        k = date.toordinal() + rno
        canceled = rno == R_CANCELED
        races.append(
            {
                "race_id": r,
                "date": date,
                "jcd": JCD,
                "venue": "場",
                "rno": rno,
                "race_name": "一般",
                "grade": None,
                "event_name": "開催",
                "distance": 1800,
                "close_time": dt.time(10 + rno, 30),
                "entry_fixed": False,
                "weather": "晴",
                "wind_dir": WINDS[k % 9],
                "wind_speed": k % 5,
                "wave": k % 4,
                "canceled": canceled,
            }
        )
        for b in range(1, 7):
            entries.append(entry(r, b, racer_id=5001 + (b + rno) % 6))
        if canceled:
            continue
        winner = 1 if k % 3 else k % 4 + 2  # 2〜5
        order = [winner] + [b for b in range(1, 7) if b != winner]
        finish_of = {b: i + 1 for i, b in enumerate(order)}
        if rno == R_TIE:
            finish_of = {1: 1, 2: 1, 3: 3, 4: 4, 5: 5, 6: 6}
        for b in range(1, 7):
            if rno == R_NOROW and b == 6:
                continue
            row = {
                "race_id": r,
                "boat": b,
                "racer_id": 5001 + (b + rno) % 6,
                "course": b,
                "exhibition_time": 6.70 + b / 100,
                "st": 0.10 + b / 100,
                "finish": finish_of[b],
                "status": None,
                "status_code": None,
                "race_time": 110.0 + finish_of[b],
            }
            if rno == R_ABSENT and b == 6:
                row.update(
                    course=None,
                    exhibition_time=None,
                    st=None,
                    finish=None,
                    status="K",
                    race_time=None,
                )
            if rno == R_F and b == 6:
                row.update(finish=None, status="F", race_time=None)
            results.append(row)
            if row["finish"] == 1:
                payouts.append(
                    {
                        "race_id": r,
                        "bet_type": "単勝",
                        "combo": str(b),
                        "payout_yen": 150,
                        "popularity": 1,
                    }
                )
    return {"races": races, "entries": entries, "results": results, "payouts": payouts}


def make_world() -> dict:
    world = {d: signal_day(d, TRAIN_RACES) for d in TRAIN_DAYS}
    world.update({d: signal_day(d, VALID_RACES) for d in VALID_DAYS})
    return world


@dataclasses.dataclass
class Expected:
    keys: list[tuple[str, int]]  # 対象の艇（日付順・race_id・boat 順）
    wins: int
    races: set[str]


def expected(world: dict, days: list[dt.date]) -> Expected:
    """合成データから（train の実装を使わずに）対象の艇・勝ち数・対象レースを数える。"""
    keys: list[tuple[str, int]] = []
    wins = 0
    races: set[str] = set()
    for d in sorted(days):
        t = world[d]
        canceled = {r["race_id"] for r in t["races"] if r["canceled"]}
        res = {(r["race_id"], r["boat"]): r for r in t["results"]}
        with_results = {r for r, _ in res}
        by_race: dict[str, list[tuple[int, bool]]] = defaultdict(list)
        for e in t["entries"]:
            key = (e["race_id"], e["boat"])
            if e["race_id"] in canceled or e["race_id"] not in with_results:
                continue
            if key not in res or res[key]["status"] == "K":
                continue
            by_race[e["race_id"]].append((e["boat"], res[key]["finish"] == 1))
        for r in sorted(by_race):
            ws = by_race[r]
            if not any(w for _, w in ws):
                continue
            races.add(r)
            wins += sum(w for _, w in ws)
            keys.extend((r, b) for b, _ in sorted(ws))
    return Expected(keys, wins, races)


def target_table(cfg, days: list[dt.date], keys: list[tuple[str, int]]) -> pa.Table:
    """features を読み、keys の艇の行だけを読んだ順のまま返す。"""
    t = parse.read_processed(cfg.data_dir, "features", start=min(days), end=max(days))
    want = set(keys)
    sel = [
        (r, b) in want
        for r, b in zip(t.column("race_id").to_pylist(), t.column("boat").to_pylist(), strict=True)
    ]
    out = t.filter(pa.array(sel, type=pa.bool_()))
    got = list(zip(out.column("race_id").to_pylist(), out.column("boat").to_pylist(), strict=True))
    assert got == keys
    return out


def run_quiet(cfg, **kw) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = train.run_train(cfg, **kw)
    return code, buf.getvalue()


def tree_state(path: Path) -> tuple | None:
    """ディレクトリの有無と、中のファイルの一覧・mtime・サイズ。"""
    if not path.exists():
        return None
    return tuple(
        sorted(
            (str(p.relative_to(path)), p.stat().st_mtime_ns, p.stat().st_size)
            for p in path.rglob("*")
        )
    )


# ---------------------------------------------------------------- label_rows


def _ft(rows: list[tuple[str, int]]) -> pa.Table:
    return pa.table(
        {
            "race_id": pa.array([r for r, _ in rows], pa.string()),
            "boat": pa.array([b for _, b in rows], pa.int32()),
        }
    )


def _res(rows: list[tuple[str, int, int | None, str | None]]) -> pa.Table:
    return pa.table(
        {
            "race_id": pa.array([r[0] for r in rows], pa.string()),
            "boat": pa.array([r[1] for r in rows], pa.int32()),
            "finish": pa.array([r[2] for r in rows], pa.int32()),
            "status": pa.array([r[3] for r in rows], pa.string()),
        }
    )


def _races(rows: list[tuple[str, bool | None]]) -> pa.Table:
    return pa.table(
        {
            "race_id": pa.array([r for r, _ in rows], pa.string()),
            "canceled": pa.array([c for _, c in rows], pa.bool_()),
        }
    )


def test_label_rows():
    a, b, c, d, e, g = (f"2024060101{n:02d}" for n in range(1, 7))
    feats = [(x, boat) for x in (a, b, c, d, e, g) for boat in range(1, 7)]
    res = []
    # a：2 号艇が 1 着、4 号艇は F（対象に残りラベル 0）
    res += [(a, 1, 2, None), (a, 2, 1, None), (a, 3, 3, None), (a, 4, None, "F")]
    res += [(a, 5, 4, None), (a, 6, 5, None)]
    # b：3 号艇が欠場、1・2 号艇が同着
    res += [(b, 1, 1, None), (b, 2, 1, None), (b, 3, None, "K"), (b, 4, 3, None)]
    res += [(b, 5, 4, None), (b, 6, 5, None)]
    # c：中止（results なし）、d：results が 1 行も無い
    # e：6 号艇の results の行が無い
    res += [(e, boat, boat, None) for boat in range(1, 6)]
    # g：1 着が無い（全艇 L・S）
    res += [(g, boat, None, "S" if boat % 2 else "L") for boat in range(1, 7)]
    res += [("2024060101" + "12", 1, 1, None)]  # features に無いレースの行は無視
    races = [(a, False), (b, False), (c, True), (d, None), (e, False), (g, False)]

    lab = train.label_rows(_ft(feats), _res(res), _races(races))
    assert lab.excluded == {
        "canceled": 6,
        "no_results": 6,
        "no_result_row": 1,
        "absent": 1,
        "no_winner": 6,
    }
    assert set(lab.excluded) == set(train.EXCLUDE_REASONS)
    want_mask = [x in (a, b, e) and not (x == b and boat == 3) for x, boat in feats]
    want_mask = [
        m and not (x == e and boat == 6) for m, (x, boat) in zip(want_mask, feats, strict=True)
    ]
    assert lab.mask.tolist() == want_mask
    want_won = [(x, boat) in {(a, 2), (b, 1), (b, 2), (e, 1)} for x, boat in feats]
    assert lab.won.tolist() == want_won
    assert lab.rows == 6 + 5 + 5
    assert lab.races == 3
    # groups：同じレースは同じ番号、違うレースは違う番号
    gid = {}
    for (x, _), gnum in zip(feats, lab.groups.tolist(), strict=True):
        gid.setdefault(x, set()).add(gnum)
    assert all(len(v) == 1 for v in gid.values())
    assert len({next(iter(v)) for v in gid.values()}) == 6
    # 目標の重み：同着は両艇 1/2、対象外は 0
    y = model.race_targets(lab.won, lab.groups, lab.mask)
    w = dict(zip(feats, y.tolist(), strict=True))
    assert w[(a, 2)] == 1.0 and w[(a, 4)] == 0.0
    assert w[(b, 1)] == 0.5 and w[(b, 2)] == 0.5 and w[(b, 3)] == 0.0
    assert w[(e, 1)] == 1.0 and w[(c, 1)] == 0.0 and w[(g, 1)] == 0.0


def test_label_rows_duplicate_and_empty():
    r = "202406010101"
    with pytest.raises(train.TrainDataError, match="重複"):
        train.label_rows(_ft([(r, 1)]), _res([(r, 1, 1, None), (r, 1, 2, None)]), _races([]))
    lab = train.label_rows(_ft([]), _res([]), _races([]))
    assert lab.mask.shape == (0,) and lab.rows == 0 and lab.races == 0


# ---------------------------------------------------------------- align_valid_odds


def _make_period_data(rows: list[tuple[str, int, bool]], days: int = 3) -> train._PeriodData:
    tbl = pa.table(
        {
            "race_id": pa.array([r[0] for r in rows], pa.string()),
            "boat": pa.array([r[1] for r in rows], pa.int32()),
        }
    )
    won = np.array([r[2] for r in rows], dtype=bool)
    if rows:
        groups = model.race_groups(np.asarray([r[0] for r in rows], dtype=object))
    else:
        groups = np.zeros(0, dtype=np.int64)
    return train._PeriodData(
        period=VALID_P,
        days=days,
        table=tbl,
        won=won,
        groups=groups,
        excluded=dict.fromkeys(train.EXCLUDE_REASONS, 0),
    )


def _odds_tbl(rows: list[tuple[str, int, str, float | None]]) -> pa.Table:
    return pa.table(
        {
            "race_id": pa.array([r[0] for r in rows], pa.string()),
            "boat": pa.array([r[1] for r in rows], pa.int32()),
            "snapshot": pa.array([r[2] for r in rows], pa.string()),
            "odds": pa.array([r[3] for r in rows], pa.float64()),
        }
    )


def test_stage2_align_valid_odds():
    r1, r2 = "202407010101", "202407010102"
    # r1: 3 艇、r2: 6 号艇欠場で対象艇は 1・2 の 2 艇
    va = _make_period_data(
        [
            (r1, 1, True),
            (r1, 2, False),
            (r1, 3, False),
            (r2, 1, False),
            (r2, 2, True),
        ]
    )
    # r2 の欠場艇（boat 6）の余分なオッズ行が odds_win に残り、値が 0.0 等でも無視されること
    # また features に存在しないレースのオッズ行も無視されること
    odds_rows = [
        (r1, 1, "final", 1.8),
        (r1, 2, "final", 4.0),
        (r1, 3, "final", 5.0),
        (r2, 1, "final", 2.0),
        (r2, 2, "final", 2.5),
        (r2, 6, "final", 0.0),  # 欠場艇の余分な行 -> 無視
        ("202407010199", 1, "final", 3.0),  # 対象外レース -> 無視
    ]
    aligned = train.align_valid_odds(va, _odds_tbl(odds_rows))
    assert aligned.races == 2
    assert aligned.rows == 5
    assert aligned.excluded == {"no_odds": 0, "incomplete_odds": 0}
    assert aligned.table.column("race_id").to_pylist() == [r1, r1, r1, r2, r2]
    assert aligned.table.column("boat").to_pylist() == [1, 2, 3, 1, 2]
    assert aligned.won.tolist() == [True, False, False, False, True]
    np.testing.assert_allclose(aligned.odds, [1.8, 4.0, 5.0, 2.0, 2.5], rtol=1e-12)
    assert np.unique(aligned.groups).size == 2

    # 同一 snapshot 内で (race_id, boat) が重複 -> TrainDataError
    dup_rows = [*odds_rows, (r1, 1, "final", 1.9)]
    with pytest.raises(train.TrainDataError, match="重複"):
        train.align_valid_odds(va, _odds_tbl(dup_rows))

    # 対象艇のオッズが None / NaN / inf / < 1.0 -> TrainDataError（incomplete_odds に隠さない）
    for bad_val in (None, float("nan"), float("inf"), 0.99, 0.0, -1.5):
        bad_rows = [
            (r1, 1, "final", bad_val),
            (r1, 2, "final", 4.0),
            # r1 の boat 3 が欠けていても不正オッズエラーが優先される
        ]
        with pytest.raises(train.TrainDataError):
            train.align_valid_odds(va, _odds_tbl(bad_rows))


def test_stage2_skips_non_final_and_incomplete_odds():
    r_ok, r_inc, r_no, r_t5_only = (f"2024070101{n:02d}" for n in range(1, 5))
    va = _make_period_data(
        [
            (r_ok, 1, True),
            (r_ok, 2, False),
            (r_ok, 3, False),
            (r_inc, 1, True),
            (r_inc, 2, False),
            (r_inc, 3, False),
            (r_no, 1, False),
            (r_no, 2, True),
            (r_t5_only, 1, True),
            (r_t5_only, 2, False),
        ]
    )
    odds_rows = [
        # r_ok: T-5 と final が混在（T-5 に不正値や重複相当があっても final のみ見る）
        (r_ok, 1, "T-5", 9.9),
        (r_ok, 2, "T-5", 0.5),
        (r_ok, 1, "final", 1.5),
        (r_ok, 2, "final", 3.5),
        (r_ok, 3, "final", 6.0),
        # r_inc: 3 艇中 2 艇しか final オッズが無い -> incomplete_odds (3 艇除外)
        (r_inc, 1, "final", 2.0),
        (r_inc, 2, "final", 3.0),
        (r_inc, 3, "T-5", 4.0),  # final でないので欠損扱い
        # r_no: オッズ行が 1 行も無い -> no_odds (2 艇除外)
        # r_t5_only: T-5 のみで final が 1 行も無い -> no_odds (2 艇除外)
        (r_t5_only, 1, "T-5", 2.0),
        (r_t5_only, 2, "T-5", 2.0),
    ]
    aligned = train.align_valid_odds(va, _odds_tbl(odds_rows))
    assert aligned.races == 1
    assert aligned.rows == 3
    assert aligned.excluded == {
        "no_odds": 2 + 2,
        "incomplete_odds": 3,
    }
    assert aligned.table.column("race_id").to_pylist() == [r_ok, r_ok, r_ok]
    np.testing.assert_allclose(aligned.odds, [1.5, 3.5, 6.0], rtol=1e-12)


# ---------------------------------------------------------------- パイプライン


def signal_odds(date: dt.date, tables: dict) -> list[dict]:
    """1 日分の検証期間用 odds_win 行（snapshot="final"）。

    中止レースには書かず、欠場艇（status="K"）を除いた対象艇に 1.0 以上の妥当なオッズを振る。
    R_ABSENT の 6 号艇（欠場）には pagecheck (d) 相当の余分な行を混ぜ、無視されることも確かめる。
    """
    canceled = {r["race_id"] for r in tables["races"] if r["canceled"]}
    res = {(r["race_id"], r["boat"]): r for r in tables["results"]}
    fetched = dt.datetime(date.year, date.month, date.day, 17, 0, tzinfo=pageparse.JST)
    rows: list[dict] = []
    for e in tables["entries"]:
        r, b = e["race_id"], e["boat"]
        if r in canceled:
            continue
        got = res.get((r, b))
        if got is None:
            continue
        if got["status"] == "K":
            # 欠場艇の余分な行（0.0 でも対象外なので無視される）
            rows.append(
                {
                    "race_id": r,
                    "boat": b,
                    "snapshot": "final",
                    "odds": 0.0,
                    "fetched_at": fetched,
                }
            )
            continue
        rno = int(r[-2:])
        k = date.toordinal() + rno
        # 1 号艇および勝ち艇を低めオッズにしつつ、日・艇ごとにばらつかせる
        base_prob = 0.42 if b == 1 else 0.14 - 0.015 * (b - 2)
        if got["finish"] == 1:
            base_prob += 0.12
        noise = ((k * 7 + b * 13) % 11 - 5) * 0.006
        prob = max(0.03, base_prob + noise)
        odds = round(max(1.1, 0.75 / prob), 1)
        rows.append(
            {
                "race_id": r,
                "boat": b,
                "snapshot": "final",
                "odds": odds,
                "fetched_at": fetched,
            }
        )
    return rows


def place_odds(cfg, date: dt.date, rows: list[dict]) -> None:
    """指定日の odds_win Parquet のみを書き換える（before_info や features 指紋には影響しない）。"""
    dest = parse._dest(cfg.data_dir, "odds_win", date)
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        pageparse._META_PAGES: "p1",
        pageparse._META_KPROXY: pageparse._kproxy_src(cfg.data_dir, date),
        pageparse._META_VERSION: pageparse.PAGEPARSE_VERSION,
    }
    schema = pageparse.SCHEMAS["odds_win"].with_metadata(meta)
    data = [{c: r.get(c) for c in schema.names} for r in rows]
    pq.write_table(pa.Table.from_pylist(data, schema=schema), dest)


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> tuple[Path, dict]:
    """合成の表を書いて run_features を通したデータ（各テストは data/ を写して使う）。"""
    root = tmp_path_factory.mktemp("train-base")
    cfg = make_cfg(root)
    world = make_world()
    for d in sorted(world):
        place_day(cfg, d, world[d])
    for d in VALID_DAYS:
        place_odds(cfg, d, signal_odds(d, world[d]))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert features.run_features(cfg) == 0, buf.getvalue()
    assert features.stale_days(cfg.data_dir, sorted(world)) == []
    return root, world


@pytest.fixture
def env(base, tmp_path):
    root, world = base
    shutil.copytree(root / "data", tmp_path / "data")
    cfg = make_cfg(tmp_path)
    return cfg, world


@pytest.fixture(scope="module")
def trained(base, tmp_path_factory):
    """記録係つきで run_train を 1 回通した結果（前後のリポジトリ直下の状態も控える）。"""
    root, world = base
    work = tmp_path_factory.mktemp("train-run")
    shutil.copytree(root / "data", work / "data")
    cfg = make_cfg(work)
    calls: dict[str, list] = {"train_booster": [], "fit_temperature": []}
    orig_tb = model.train_booster
    orig_ft = model.fit_temperature

    def rec_tb(*args, **kwargs):
        out = orig_tb(*args, **kwargs)
        calls["train_booster"].append({"args": args, "kwargs": kwargs})
        return out

    def rec_ft(scores, y, groups, mask, **kw):
        out = orig_ft(scores, y, groups, mask, **kw)
        calls["fit_temperature"].append(
            {"scores": np.array(scores), "y": np.array(y), "groups": np.array(groups),
             "mask": mask, "out": out}
        )  # fmt: skip
        return out

    repo_before = {n: tree_state(ROOT / n) for n in ("models", "reports")}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(model, "train_booster", rec_tb)
        mp.setattr(model, "fit_temperature", rec_ft)
        code, out = run_quiet(cfg)
    repo_after = {n: tree_state(ROOT / n) for n in ("models", "reports")}
    return {
        "cfg": cfg,
        "world": world,
        "code": code,
        "out": out,
        "calls": calls,
        "repo": (repo_before, repo_after),
    }


def _load_json(path: Path) -> dict:
    def reject(name):
        raise AssertionError(f"JSON に {name}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


def test_feature_read_columns_exclude_model_excluded():
    assert not set(train.FEATURE_READ_COLUMNS) & set(model.MODEL_EXCLUDED_FEATURES)
    assert train.FEATURE_READ_COLUMNS == tuple(
        dict.fromkeys(("race_id", "boat", *model.MODEL_FEATURES))
    )


def test_train_writes_model_and_json(trained):
    cfg, world, out = trained["cfg"], trained["world"], trained["out"]
    assert trained["code"] == 0, out
    model_path = cfg.models_dir / "fundamental.txt"
    meta_path = cfg.models_dir / "fundamental.json"
    assert model_path.read_bytes().startswith(b"tree")
    meta = _load_json(meta_path)
    assert meta["format"] == "boatev.fundamental/1"
    assert meta["model_file"] == "fundamental.txt"
    assert meta["features"] == list(model.MODEL_FEATURES)
    assert len(meta["features"]) == 44
    assert not set(meta["features"]) & set(model.MODEL_EXCLUDED_FEATURES)
    assert meta["categorical_features"] == ["jcd", "wind_dir"]
    assert meta["features_version"] == features.FEATURES_VERSION
    assert meta["score"] == "raw"
    assert meta["params"] == dict(model.LGB_PARAMS)
    assert meta["periods"] == {
        "train": [TRAIN_P.start.isoformat(), TRAIN_P.end.isoformat()],
        "valid": [VALID_P.start.isoformat(), VALID_P.end.isoformat()],
    }
    assert meta["num_boost_round"] == model.NUM_BOOST_ROUND
    assert meta["early_stopping"] is False
    assert "early_stopping_rounds" not in meta
    assert meta["best_iteration"] == model.NUM_BOOST_ROUND
    assert meta["valid"]["tuned_on_valid"] == ["temperature"]
    dt.datetime.fromisoformat(meta["created_at"])
    # 件数
    ex_tr = expected(world, TRAIN_DAYS)
    ex_va = expected(world, VALID_DAYS)
    assert meta["data"]["train"]["days"] == len(TRAIN_DAYS)
    assert meta["data"]["train"]["rows"] == len(ex_tr.keys)
    assert meta["data"]["train"]["races"] == len(ex_tr.races)
    assert meta["data"]["valid"]["days"] == len(VALID_DAYS)
    assert meta["valid"]["rows"] == meta["data"]["valid"]["rows"] == len(ex_va.keys)
    assert meta["valid"]["races"] == meta["data"]["valid"]["races"] == len(ex_va.races)

    # 読み戻し → JSON の T で検証の対数損失を計算し直すと JSON の値と一致
    fm = model.load_fundamental(cfg.models_dir)
    assert fm.temperature == meta["temperature"]
    tbl = target_table(cfg, VALID_DAYS, ex_va.keys)
    groups = model.race_groups(np.asarray(tbl.column("race_id").to_pylist(), dtype=object))
    won = np.array([world_won(world, k) for k in ex_va.keys])
    y = model.race_targets(won, groups, None)
    p = fm.win_probs(tbl)
    assert model.race_log_loss(p, y, groups, None) == pytest.approx(
        meta["valid"]["logloss"], rel=1e-12, abs=1e-12
    )
    p1 = model.softmax_by_race(fm.scores(tbl), groups, 1.0)
    assert model.race_log_loss(p1, y, groups, None) == pytest.approx(
        meta["valid"]["logloss_t1"], rel=1e-12
    )
    uniform = float(np.mean([np.log(len(np.flatnonzero(groups == g))) for g in set(groups)]))
    assert meta["valid"]["logloss_uniform"] == pytest.approx(uniform, rel=1e-12)
    # 校正表：10 区分、件数の合計 = 検証の対象艇数
    cal = meta["valid"]["calibration"]
    assert len(cal) == 10
    assert sum(r["n"] for r in cal) == len(ex_va.keys)
    assert cal == model.calibration_table(p, won, None)

    # 標準出力（段階 1）
    assert "検証期間の対数損失（レース単位の平均、温度 T のみ検証期間で決定）:" in out
    assert f"{meta['valid']['logloss']:.4f}" in out
    assert f"{meta['valid']['logloss_uniform']:.4f}" in out
    cal_lines = re.findall(r"^  \[\d\.\d, \d\.\d[)\]] +\d+ ", out, flags=re.M)
    assert len(cal_lines) == 10
    assert f"温度 T: {meta['temperature']:.4f}" in out
    assert f"学習回数（固定）: {meta['best_iteration']}" in out
    assert "最良の回数:" not in out
    assert str(meta_path) in out
    assert "段階 2（α・β）は未実装" not in out

    # 段階 2：blend.json の中身と段階 1 照合・比較表・再計算の一致
    blend_path = cfg.models_dir / "blend.json"
    assert blend_path.is_file()
    bmeta = _load_json(blend_path)
    assert bmeta["format"] == blend.BLEND_FORMAT
    assert bmeta["fundamental_file"] == "fundamental.txt"
    assert bmeta["fundamental_meta_file"] == "fundamental.json"
    assert bmeta["model_sha256"] == meta["model_sha256"]
    assert bmeta["temperature"] == meta["temperature"]
    assert 0.0 <= bmeta["alpha"] <= blend.ALPHA_MAX
    assert 0.0 <= bmeta["beta"] <= blend.BETA_MAX
    assert bmeta["alpha_near_zero"] == (bmeta["alpha"] < blend.ALPHA_NEAR_ZERO)
    assert bmeta["alpha_near_zero_threshold"] == blend.ALPHA_NEAR_ZERO
    assert isinstance(bmeta["at_upper_bound"], bool)
    assert bmeta["bounds"] == {
        "alpha": [blend.ALPHA_MIN, blend.ALPHA_MAX],
        "beta": [blend.BETA_MIN, blend.BETA_MAX],
    }
    assert bmeta["init"] == list(blend.INIT_PARAMS)
    assert bmeta["method"] == "L-BFGS-B"
    assert bmeta["snapshot"] == "final"
    assert bmeta["periods"] == {
        "valid": [VALID_P.start.isoformat(), VALID_P.end.isoformat()],
    }
    assert bmeta["data"]["valid"] == {
        "days": len(VALID_DAYS),
        "races": len(ex_va.races),
        "rows": len(ex_va.keys),
        "excluded": {"no_odds": 0, "incomplete_odds": 0},
    }
    assert bmeta["valid"]["tuned_on_valid"] == ["temperature", "alpha", "beta"]
    assert "楽観側に偏る" in bmeta["valid"]["optimistic_bias_note"]
    assert bmeta["valid"]["races"] == len(ex_va.races)
    assert bmeta["valid"]["rows"] == len(ex_va.keys)
    dt.datetime.fromisoformat(bmeta["created_at"])

    # load_blend で段階 1 との sha256・temperature 照合が通り、予測確率と損失比較表が再計算と一致
    bm = blend.load_blend(cfg.models_dir)
    assert (bm.alpha, bm.beta) == (bmeta["alpha"], bmeta["beta"])
    odds_map = {
        (row["race_id"], row["boat"]): row["odds"]
        for d in VALID_DAYS
        for row in signal_odds(d, world[d])
        if row["odds"] >= 1.0
    }
    odds_arr = np.array([odds_map[k] for k in ex_va.keys], dtype=np.float64)
    q = blend.market_probs(odds_arr, groups)
    p_blend = bm.predict_probs(p, q, groups)
    expected_comp = blend.compare_log_loss(p, q, p_blend, y, groups)
    comp = bmeta["valid"]["comparison"]
    assert set(comp.keys()) == set(expected_comp.keys())
    for k, val in expected_comp.items():
        assert comp[k] == pytest.approx(val, rel=1e-12, abs=1e-12), k
    assert comp["blend"] <= min(comp["model_only"], comp["market_only"], comp["uniform"]) + 1e-12

    # 標準出力（段階 2：重み・比較表・楽観バイアス明示・保存パス）
    assert f"段階 2 重み: α = {bm.alpha:.4f}, β = {bm.beta:.4f}" in out
    assert "検証期間の対数損失の比較表" in out
    assert "楽観側に偏る" in out
    assert f"{comp['blend']:.4f}" in out
    assert f"{comp['model_only']:.4f}" in out
    assert f"{comp['market_only']:.4f}" in out
    assert str(blend_path) in out


def world_won(world: dict, key: tuple[str, int]) -> bool:
    date = dt.datetime.strptime(key[0][:8], "%Y%m%d").date()
    for r in world[date]["results"]:
        if (r["race_id"], r["boat"]) == key:
            return r["finish"] == 1
    raise KeyError(key)


def test_trains_on_train_period_and_fits_t_on_valid(trained):
    cfg, world, calls = trained["cfg"], trained["world"], trained["calls"]
    assert trained["code"] == 0, trained["out"]
    ex_tr = expected(world, TRAIN_DAYS)
    ex_va = expected(world, VALID_DAYS)
    # 学習期間と検証期間の件数が違う（件数で期間を見分けられる）
    assert len(ex_tr.keys) != len(ex_va.keys)

    (tb,) = calls["train_booster"]
    assert tb["kwargs"] == {}
    assert len(tb["args"]) == 2
    x_train, y_train = tb["args"]
    assert x_train.shape == (len(ex_tr.keys), len(model.MODEL_FEATURES))
    assert float(np.sum(y_train)) == ex_tr.wins
    # 学習の行列は学習期間の対象艇の特徴量そのもの（検証期間は train_booster に渡さない）
    tr_tbl = target_table(cfg, TRAIN_DAYS, ex_tr.keys)
    np.testing.assert_array_equal(x_train, model.feature_matrix(tr_tbl))

    (ft,) = calls["fit_temperature"]
    fm = model.load_fundamental(cfg.models_dir)
    va_tbl = target_table(cfg, VALID_DAYS, ex_va.keys)
    np.testing.assert_array_equal(ft["scores"], fm.scores(va_tbl))
    assert np.unique(ft["groups"]).size == len(ex_va.races)
    if ft["mask"] is not None:
        assert np.all(np.asarray(ft["mask"]))
    assert fm.temperature == ft["out"][0]

    # JSON の T は T の格子 0.1〜10 のどの値よりも対数損失が小さいか等しい
    s, y, g = ft["scores"], ft["y"], ft["groups"]

    def loss(t: float) -> float:
        return model.race_log_loss(model.softmax_by_race(s, g, t), y, g, None)

    best = loss(fm.temperature)
    for t in np.linspace(0.1, 10.0, 100):
        assert best <= loss(float(t)) + 1e-9, t


def test_absent_and_canceled_excluded(trained):
    cfg, world, calls = trained["cfg"], trained["world"], trained["calls"]
    assert trained["code"] == 0, trained["out"]
    meta = _load_json(cfg.models_dir / "fundamental.json")
    n_tr, n_va = len(TRAIN_DAYS), len(VALID_DAYS)
    assert meta["data"]["train"]["excluded"] == {
        "canceled": 6 * n_tr,
        "no_results": 0,
        "no_result_row": n_tr,
        "absent": n_tr,
        "no_winner": 0,
    }
    assert meta["data"]["valid"]["excluded"] == {
        "canceled": 6 * n_va,
        "no_results": 0,
        "no_result_row": 0,
        "absent": n_va,
        "no_winner": 0,
    }
    # softmax の正規化：検証の各レースの艇数と目標の重み
    ex_va = expected(world, VALID_DAYS)
    (ft,) = calls["fit_temperature"]
    race_of = [r for r, _ in ex_va.keys]
    g = ft["groups"]
    by_race: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(race_of):
        by_race[r].append(i)
    # 同じレースは同じ番号
    assert all(len({int(g[i]) for i in idx}) == 1 for idx in by_race.values())
    p = model.softmax_by_race(ft["scores"], g, meta["temperature"])
    for d in VALID_DAYS:
        assert rid(d, R_CANCELED) not in by_race  # 中止レースは入らない
        idx = by_race[rid(d, R_ABSENT)]
        assert len(idx) == 5  # 欠場艇を除いた 5 艇で正規化
        assert [ex_va.keys[i][1] for i in idx] == [1, 2, 3, 4, 5]
        assert sum(p[i] for i in idx) == pytest.approx(1.0, abs=1e-12)
        tie = by_race[rid(d, R_TIE)]
        assert [float(ft["y"][i]) for i in tie] == [0.5, 0.5, 0.0, 0.0, 0.0, 0.0]
        f_race = by_race[rid(d, R_F)]
        assert len(f_race) == 6 and float(ft["y"][f_race[-1]]) == 0.0  # F は対象・ラベル 0
    # 学習の行にも入らない（件数は欠場・中止・行の無い艇を除いた数）
    (tb,) = calls["train_booster"]
    n_rows_all = sum(len(world[d]["entries"]) for d in TRAIN_DAYS)
    assert tb["args"][0].shape[0] == n_rows_all - 6 * n_tr - n_tr - n_tr


def test_repo_models_dir_untouched(trained):
    assert trained["code"] == 0, trained["out"]
    before, after = trained["repo"]
    assert before == after
    cfg = trained["cfg"]
    # 書いたのは tmp_path 配下の models_dir
    assert (cfg.models_dir / "fundamental.json").is_file()
    assert (cfg.models_dir / "blend.json").is_file()
    assert not cfg.models_dir.resolve().is_relative_to((ROOT / "models").resolve())
    assert not cfg.reports_dir.exists()


# ---------------------------------------------------------------- 読まないファイル


@pytest.fixture(scope="module")
def recorded_run(base, tmp_path_factory):
    """テスト期間の全テーブルと学習期間の odds_win / payouts に壊したファイルを置き、
    開いたパスを記録しながら run_train を通す。"""
    root, world = base
    work = tmp_path_factory.mktemp("train-opened")
    shutil.copytree(root / "data", work / "data")
    cfg = make_cfg(work)
    tables = ("entries", "races", "results", "payouts", "before_info", "odds_win", "features")
    planted = set()
    for d in TEST_DAYS:
        for t in tables:
            p = parse._dest(cfg.data_dir, t, d)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"not a parquet file")
            planted.add(p.resolve())
    # 学習期間の odds_win と全期間の payouts にも壊したファイルを置く（読んだら即座に失敗する）
    for d in TRAIN_DAYS:
        for t in ("odds_win", "payouts"):
            p = parse._dest(cfg.data_dir, t, d)
            p.write_bytes(b"not a parquet file")
            planted.add(p.resolve())
    for d in VALID_DAYS:
        p = parse._dest(cfg.data_dir, "payouts", d)
        p.write_bytes(b"not a parquet file")
        planted.add(p.resolve())
    with pytest.MonkeyPatch.context() as mp:
        opened = _record_opened(mp)
        code, out = run_quiet(cfg)
    return {"cfg": cfg, "code": code, "out": out, "opened": opened, "planted": planted}


def _name_date(p: Path) -> dt.date | None:
    m = re.fullmatch(r"(\d{8})\.parquet", p.name)
    return dt.datetime.strptime(m.group(1), "%Y%m%d").date() if m else None


def test_test_period_never_opened(recorded_run):
    assert recorded_run["code"] == 0, recorded_run["out"]
    opened = recorded_run["opened"]
    assert recorded_run["planted"].isdisjoint(opened)
    for p in opened:
        d = _name_date(p)
        assert d is None or not TEST_P.start <= d <= TEST_P.end, p
    # 陽性対照：学習・検証期間の features・results・races は記録される
    dd = recorded_run["cfg"].data_dir
    for d in (TRAIN_DAYS[0], TRAIN_DAYS[-1], VALID_DAYS[0], VALID_DAYS[-1]):
        for t in ("features", "results", "races"):
            assert parse._dest(dd, t, d).resolve() in opened, (t, d)


def test_odds_and_payouts_not_read(recorded_run):
    assert recorded_run["code"] == 0, recorded_run["out"]
    opened = recorded_run["opened"]
    tables = {p.parent.name for p in opened}
    assert "payouts" not in tables
    # odds_win は検証期間の日のみ開かれ、学習期間・テスト期間の odds_win は一切開かれない
    odds_opened = {p for p in opened if p.parent.name == "odds_win"}
    dd = recorded_run["cfg"].data_dir
    expected_odds = {parse._dest(dd, "odds_win", d).resolve() for d in VALID_DAYS}
    assert odds_opened == expected_odds
    for p in odds_opened:
        d = _name_date(p)
        assert d is not None and VALID_P.start <= d <= VALID_P.end, p
    # 陽性対照：学習期間の odds_win や検証期間の payouts も実在するが opened に含まれない
    assert parse._dest(dd, "odds_win", TRAIN_DAYS[0]).is_file()
    assert parse._dest(dd, "payouts", VALID_DAYS[0]).is_file()
    assert {"features", "results", "races", "odds_win"} <= tables


# ---------------------------------------------------------------- 失敗


@pytest.mark.parametrize("how", ["before_info", "entries", "features"])
def test_stale_features_refused(env, how):
    cfg, world = env
    day = VALID_DAYS[3] if how != "features" else TRAIN_DAYS[5]
    if how == "before_info":
        # features の後で、検証期間の日の before_info を書き換える
        place_before(cfg, day, world[day], pages_sha="p2")
    elif how == "entries":
        # entries を消して features だけ残る
        parse._dest(cfg.data_dir, "entries", day).unlink()
        assert parse._dest(cfg.data_dir, "features", day).is_file()
    else:
        parse._dest(cfg.data_dir, "features", day).unlink()
    code, out = run_quiet(cfg)
    assert code == 1
    lines = [ln for ln in out.splitlines() if ln.strip().startswith(day.isoformat())]
    assert len(lines) == 1, out
    if how == "entries":
        assert "entries が無い" in lines[0]
    else:
        assert features.STALE_REASON in lines[0]
    assert "boatev features --from" in out
    assert not cfg.models_dir.exists()


@pytest.mark.parametrize("how", ["no_valid_days", "no_train_days", "no_target_races"])
def test_data_shortage(env, how):
    cfg, world = env
    if how == "no_valid_days":
        for d in VALID_DAYS:
            parse._dest(cfg.data_dir, "entries", d).unlink()
    elif how == "no_train_days":
        for d in TRAIN_DAYS:
            parse._dest(cfg.data_dir, "entries", d).unlink()
    else:
        # 検証期間の全艇を欠場にして features を作り直す（対象レースが 0）
        for d in VALID_DAYS:
            tables = dict(world[d])
            tables["results"] = [
                {**r, "finish": None, "status": "K", "exhibition_time": None}
                for r in world[d]["results"]
            ]
            tables["payouts"] = []
            place_day(cfg, d, tables, k_sha="k2")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert features.run_features(cfg) == 0, buf.getvalue()
    code, out = run_quiet(cfg)
    assert code == 1
    assert "データ不足" in out
    name = "train" if how == "no_train_days" else "valid"
    assert f"データ不足：{name}（" in out
    assert not cfg.models_dir.exists()
    assert "段階 2" not in out


OLD_MODEL = b"old model\n"
OLD_JSON = b'{"old": true}\n'


def _plant_old(cfg) -> None:
    cfg.models_dir.mkdir(parents=True)
    (cfg.models_dir / "fundamental.txt").write_bytes(OLD_MODEL)
    (cfg.models_dir / "fundamental.json").write_bytes(OLD_JSON)


def _assert_old_kept(cfg) -> None:
    assert sorted(p.name for p in cfg.models_dir.iterdir()) == [
        "fundamental.json",
        "fundamental.txt",
    ]
    assert (cfg.models_dir / "fundamental.txt").read_bytes() == OLD_MODEL
    assert (cfg.models_dir / "fundamental.json").read_bytes() == OLD_JSON


@pytest.mark.parametrize("how", ["stale", "after_training", "unreadable"])
def test_existing_model_kept_on_failure(env, monkeypatch, how):
    cfg, world = env
    _plant_old(cfg)
    if how == "stale":
        parse._dest(cfg.data_dir, "features", VALID_DAYS[0]).unlink()
    elif how == "after_training":

        def boom(*a, **k):
            raise model.FundamentalModelError("校正表で失敗")

        monkeypatch.setattr(model, "calibration_table", boom)
    else:
        # 鮮度の確認の後で results が読めなくなる
        orig = features.stale_days

        def stale_then_break(data_dir, dates):
            out = orig(data_dir, dates)
            parse._dest(data_dir, "results", VALID_DAYS[1]).write_bytes(b"broken")
            return out

        monkeypatch.setattr(features, "stale_days", stale_then_break)
    code, out = run_quiet(cfg)
    assert code == 1, out
    if how == "after_training":
        assert "校正表で失敗" in out
    if how == "unreadable":
        assert "エラー" in out
    _assert_old_kept(cfg)


OLD_BLEND = b'{"old_blend": true}\n'


@pytest.mark.parametrize("how", ["empty_odds", "incomplete_only", "existing_blend_kept"])
def test_stage2_data_shortage_preserves_stage1(env, how):
    cfg, world = env
    if how in ("empty_odds", "existing_blend_kept"):
        for d in VALID_DAYS:
            place_odds(cfg, d, [])
    else:
        # 全検証レースで 1 号艇のオッズを欠落させる -> 全レース incomplete_odds で対象 0 レース
        for d in VALID_DAYS:
            rows = [r for r in signal_odds(d, world[d]) if r["boat"] != 1]
            place_odds(cfg, d, rows)
    if how == "existing_blend_kept":
        cfg.models_dir.mkdir(parents=True, exist_ok=True)
        (cfg.models_dir / "blend.json").write_bytes(OLD_BLEND)

    code, out = run_quiet(cfg)
    assert code == 1, out
    assert "データ不足" in out
    assert "段階 1 は保存済み" in out
    # 段階 1 の成果物は正常に保存され load_fundamental で読み戻せる
    fm = model.load_fundamental(cfg.models_dir)
    assert fm.temperature > 0.0
    if how == "existing_blend_kept":
        assert (cfg.models_dir / "blend.json").read_bytes() == OLD_BLEND
    else:
        assert not (cfg.models_dir / "blend.json").exists()


@pytest.mark.parametrize("how", ["bad_odds", "broken_parquet", "save_blend_fail"])
def test_stage2_invalid_odds_preserves_stage1(env, monkeypatch, how):
    cfg, world = env
    cfg.models_dir.mkdir(parents=True, exist_ok=True)
    (cfg.models_dir / "blend.json").write_bytes(OLD_BLEND)

    if how == "bad_odds":
        d0 = VALID_DAYS[0]
        rows = signal_odds(d0, world[d0])
        for r in rows:
            if r["boat"] == 1:
                r["odds"] = 0.8  # 1.0 未満の不正オッズ
                break
        place_odds(cfg, d0, rows)
    elif how == "broken_parquet":
        parse._dest(cfg.data_dir, "odds_win", VALID_DAYS[0]).write_bytes(b"broken parquet")
    else:

        def fail_save(*a, **k):
            raise blend.BlendModelError("blend 保存失敗")

        monkeypatch.setattr(blend, "save_blend", fail_save)

    code, out = run_quiet(cfg)
    assert code == 1, out
    assert "段階 2 エラー" in out
    assert "段階 1 は保存済み" in out
    # 段階 1 は保存済みで正常に読み戻せ、既存の blend.json も壊されない
    fm = model.load_fundamental(cfg.models_dir)
    assert fm.temperature > 0.0
    assert (cfg.models_dir / "blend.json").read_bytes() == OLD_BLEND


@pytest.mark.parametrize("where", ["stale_days", "train_booster"])
def test_interrupt_returns_130(env, monkeypatch, where):
    cfg, _ = env
    _plant_old(cfg)

    def interrupt(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(features if where == "stale_days" else model, where, interrupt)
    try:
        code, out = run_quiet(cfg)
    except KeyboardInterrupt:  # 漏れたらテスト全体を止めずにこのテストの失敗にする
        pytest.fail("run_train が KeyboardInterrupt を終了コードにしていない")
    assert code == 130
    assert "中断" in out
    _assert_old_kept(cfg)


def test_periods_must_have_train_and_valid(tmp_path):
    cfg = make_cfg(tmp_path)
    with pytest.raises(ValueError, match="valid"):
        train.run_train(cfg, periods=(TRAIN_P, TEST_P))
    bad = (split.Period("train", TRAIN_P.start, VALID_P.start), VALID_P)
    with pytest.raises(ValueError, match="重なって"):
        train.run_train(cfg, periods=bad)


# ---------------------------------------------------------------- CLI


@pytest.fixture
def train_config(tmp_path) -> Path:
    """config.example.yaml を写し、data_dir・models_dir・reports_dir を tmp_path 配下にした設定。"""
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    for key in ("data_dir", "models_dir", "reports_dir"):
        value = (tmp_path / key.removesuffix("_dir")).as_posix()
        text, n = re.subn(rf"(?m)^(\s*{key}:).*$", lambda m, v=value: f"{m.group(1)} {v}", text)
        assert n == 1
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_cli_train(train_config, tmp_path, monkeypatch, capsys):
    calls = []

    def fake(cfg, **kw):
        calls.append((cfg, kw))
        return 7

    monkeypatch.setattr("boatev.train.run_train", fake)
    assert main(["train", "--config", str(train_config)]) == 7
    ((cfg, kw),) = calls
    assert kw == {}
    assert cfg.data_dir == tmp_path / "data"
    assert cfg.models_dir == tmp_path / "models"
    assert cfg.reports_dir == tmp_path / "reports"

    # 設定エラー → 2（run_train は呼ばない）
    assert main(["train", "--config", str(tmp_path / "no-such-config.yaml")]) == 2
    assert "設定エラー" in capsys.readouterr().err
    assert len(calls) == 1
    # 未知の引数 → SystemExit 2
    with pytest.raises(SystemExit) as e:
        main(["train", "--config", str(train_config), "--bogus"])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        main(["train", "--from", "2024-01-01"])
    assert e.value.code == 2
    assert len(calls) == 1
    # --help に --config
    with pytest.raises(SystemExit) as e:
        main(["train", "--help"])
    assert e.value.code == 0
    assert "--config" in capsys.readouterr().out


def test_cli_train_runs_on_empty_data_dir(train_config, tmp_path, capsys):
    assert main(["train", "--config", str(train_config)]) == 1
    out = capsys.readouterr().out
    assert "データ不足：train（" in out
    assert not (tmp_path / "models").exists()
