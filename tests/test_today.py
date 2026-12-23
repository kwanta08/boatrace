"""boatev.today（W2：共通部品と --prepare、W3：--record・--status、W4：--race）のテスト。

ネットワークに出ない（run_download は monkeypatch か偽のセッション、7-Zip は呼ばない。
--race のページは偽のセッション `today_helpers.PageSession`、時計と sleep は偽物）。
データは tmp_path の中だけ（合成 B `tests/fixtures/parse/B260115.TXT` と合成の過去 K）。
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import math
import os
import shutil
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import requests
from test_features import page6, place_day, synth_day
from today_helpers import (
    FIX_B,
    JCDS,
    D,
    FakeClock,
    FakeResponse,
    PageSession,
    beforeinfo_page,
    blank_beforeinfo_page,
    log_row,
    make_cfg,
    now_at,
    past_k_tables,
    place_b,
    place_history,
    place_tables,
    race_cfg,
    save_synth_models,
    write_log,
)

from boatev import (
    backtest,
    betslog,
    betting,
    blend,
    download,
    features,
    fetch,
    model,
    pagefetch,
    pageparse,
    pages,
    parse,
    parse_pages,
    today,
)
from boatev.betting import BettingRules
from boatev.features import FEATURES_VERSION, build_day, day_inputs, history_view, run_features
from boatev.fetch import Fetcher
from boatev.history import RacerStats, VenueStats
from boatev.parse import read_processed
from boatev.today import (
    PREPARED_FORMAT,
    VENUE_WIND_DIRS,
    FrozenHistoryView,
    TodayError,
    features_base_path,
    load_prepared,
    prepared_json_path,
    run_prepare,
)

YESTERDAY = D - dt.timedelta(days=1)


class DownloadSpy:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[tuple, dict]] = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.code


@pytest.fixture
def no_download(monkeypatch):
    spy = DownloadSpy()
    monkeypatch.setattr(download, "run_download", spy)
    return spy


@pytest.fixture
def no_page_fetch(monkeypatch):
    calls: list[str] = []

    def forbidden(self, url):
        calls.append(url)
        raise AssertionError(f"ページを取得しようとした: {url}")

    monkeypatch.setattr(Fetcher, "get_page", forbidden)
    return calls


def prepared_world(tmp_path, days_before=(1, 2, 3, 5, 10)):
    cfg = make_cfg(tmp_path)
    place_b(cfg)
    place_history(cfg, days_before)
    return cfg


def prepare(cfg, capsys=None, **kw) -> tuple[int, str]:
    if capsys is not None:
        capsys.readouterr()
    code = run_prepare(cfg, now=now_at(), **kw)
    out = capsys.readouterr().out if capsys is not None else ""
    return code, out


def read_json(cfg) -> dict:
    return json.loads(prepared_json_path(cfg.data_dir, D).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- --prepare


def test_prepare_uses_download_and_parse_for_yesterday_and_today(
    tmp_path, monkeypatch, no_download, no_page_fetch, capsys
):
    cfg = prepared_world(tmp_path)
    parse_calls: list[tuple] = []
    orig_parse = parse.run_parse

    def parse_spy(cfg_, start=None, end=None, **kw):
        parse_calls.append((start, end, kw))
        return orig_parse(cfg_, start, end, **kw)

    monkeypatch.setattr(parse, "run_parse", parse_spy)
    session, clock, sleep = object(), (lambda: 0.0), (lambda s: None)
    code, _ = prepare(cfg, capsys, session=session, clock=clock, sleep=sleep)
    assert code == 0
    assert len(no_download.calls) == 1
    args, kwargs = no_download.calls[0]
    assert args == (cfg, YESTERDAY, D)
    assert kwargs["today"] == D
    assert kwargs["pace_edges"] is True
    assert kwargs.get("force", False) is False
    assert kwargs["session"] is session
    assert kwargs["clock"] is clock
    assert kwargs["sleep"] is sleep
    assert parse_calls == [(YESTERDAY, D, {})]
    assert no_page_fetch == []


def test_prepare_end_to_end_with_mocked_http(tmp_path, monkeypatch, no_page_fetch, capsys):
    """本物の run_download（偽のセッション・偽の解凍）→ 本物の run_parse で準備が通る。"""
    from test_download import FakeClock, FakeResponse, FakeSession
    from today_helpers import FIX_B

    cfg = make_cfg(tmp_path)
    place_history(cfg)

    def fake_extract(sevenzip, lzh_file, out_dir):
        name = lzh_file.name
        txt = Path(out_dir) / f"{name[0].upper()}{name[1:7]}.TXT"
        txt.write_bytes(FIX_B.read_bytes())
        return [txt]

    monkeypatch.setattr(download, "extract_lzh", fake_extract)
    monkeypatch.setattr(download, "find_sevenzip", lambda p: Path("7z"))
    clock = FakeClock()
    b_today = f"/B/{D:%Y%m}/b{D:%y%m%d}.lzh"
    # 当日の B だけ公開、ほかは 404（前日以降の 404 は未公開でエラーでない）
    session = FakeSession(
        clock, 0.2, handler=lambda u, n: None if u.endswith(b_today) else FakeResponse(u, 404)
    )
    code, out = prepare(cfg, capsys, session=session, clock=clock.monotonic, sleep=clock.sleep)
    assert code == 0, out
    assert len(session.calls) == 4  # B・K(D−1)、B・K(D)
    starts = [t for _, t in session.calls]
    assert starts[0] - 1000.0 >= 2.0  # ロック直後の待ち
    assert all(b - a >= 2.0 for a, b in zip(starts, starts[1:], strict=False))
    assert prepared_json_path(cfg.data_dir, D).is_file()
    assert "未公開 3" in out


def test_prepare_writes_prepared_and_base_features(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    code, out = prepare(cfg, capsys)
    assert code == 0, out
    entries, races = day_inputs(cfg.data_dir, D)
    assert len(entries) == 144

    doc = read_json(cfg)
    assert doc["format"] == PREPARED_FORMAT
    assert doc["date"] == D.isoformat()
    assert doc["features_version"] == FEATURES_VERSION
    assert doc["created_at"].startswith("2026-01-15T08:00:00+09:00")
    assert doc["history"]["days"] == 5
    assert doc["history"]["first"] == (D - dt.timedelta(days=10)).isoformat()
    assert doc["history"]["last"] == YESTERDAY.isoformat()
    assert doc["history"]["window_end"] == YESTERDAY.isoformat()

    racer_keys = {(r["racer_id"], r["boat"]) for r in doc["racers"]}
    assert racer_keys == {(e["racer_id"], e["boat"]) for e in entries}
    venue_keys = {(v["jcd"], v["boat"], v["wind_dir"]) for v in doc["venues"]}
    assert venue_keys == {(j, b, w) for j in JCDS for b in range(1, 7) for w in VENUE_WIND_DIRS}
    assert len(doc["venues"]) == 2 * 6 * 10
    assert None in {v["wind_dir"] for v in doc["venues"]}
    # 履歴の値が入っている（全部 None ではない）
    assert any(r["avg_finish_10"] is not None for r in doc["racers"])
    assert any(v["wind_boat_win_rate_1y"] is not None for v in doc["venues"])

    raw = prepared_json_path(cfg.data_dir, D).read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    assert b"NaN" not in raw
    assert "平和島" not in raw.decode("utf-8")  # 選手名などの余計な値は入れない

    t = pq.read_table(features_base_path(cfg.data_dir, D))
    assert t.num_rows == len(entries)
    assert t.schema.remove_metadata().equals(features.SCHEMAS["features"])
    rows = t.to_pylist()
    assert all(r["exhibition_time"] is None and r["before_source"] is None for r in rows)
    assert "2 場 / 24 レース / 144 艇" in out
    assert "04 平和島" in out and "10:45〜16:30" in out
    assert "boatev today --race" in out
    assert not list(prepared_json_path(cfg.data_dir, D).parent.glob(".*.tmp"))


def test_prepare_base_features_match_build_day(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    entries, races = day_inputs(cfg.data_dir, D)
    view, _ = history_view(cfg.data_dir, D)
    expected = build_day(D, entries, races, [], view)
    got = pq.read_table(features_base_path(cfg.data_dir, D)).to_pylist()
    assert got == expected


def test_prepare_features_base_encodes_grade(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    # 場ごとに開催名を変える（04：G1 の記念、20：ルーキーシリーズ＝一般格）。
    # 元の合成 B の開催名は推定できず null
    src_04 = "架空杯争奪戦".encode("cp932")
    src_20 = "テスト記念　特別選抜競走".encode("cp932")
    raw = FIX_B.read_bytes()
    assert src_04 in raw and src_20 in raw
    graded = raw.replace(src_04, "開設71周年記念 海響王決定戦".encode("cp932")).replace(
        src_20, "スカパー!・JLC杯ルーキーシリーズ第23戦".encode("cp932")
    )
    place_b(cfg).write_bytes(graded)
    assert prepare(cfg, capsys)[0] == 0
    entries, races = day_inputs(cfg.data_dir, D)
    assert {r["grade"] for r in races if r["race_id"][8:10] == "04"} == {"G1"}
    assert {r["grade"] for r in races if r["race_id"][8:10] == "20"} == {"一般"}
    got = pq.read_table(features_base_path(cfg.data_dir, D)).to_pylist()
    assert len(got) == len(entries)
    assert {r["grade"] for r in got if r["jcd"] == 4} == {features.GRADE_RANK["G1"]} == {3}
    assert {r["grade"] for r in got if r["jcd"] == 20} == {0}
    view, _ = history_view(cfg.data_dir, D)
    assert got == build_day(D, entries, races, [], view)


def test_prepare_does_not_touch_longterm_outputs(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert "締切 7〜5 分前" in out
    processed = cfg.data_dir / "processed"
    assert not (processed / "features").exists()
    assert not (processed / "before_info").exists()
    assert not (processed / "odds_win").exists()


def test_prepare_rerun_overwrites(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    first = read_json(cfg)
    assert run_prepare(cfg, now=now_at(hour=9)) == 0
    second = read_json(cfg)
    assert second["created_at"].startswith("2026-01-15T09:00")
    assert second["racers"] == first["racers"]


def test_prepare_date_from_now_in_jst(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    utc_now = dt.datetime(2026, 1, 14, 23, 30, tzinfo=dt.UTC)  # JST 1/15 08:30
    assert run_prepare(cfg, now=utc_now) == 0
    args, _ = no_download.calls[0]
    assert args[1:] == (YESTERDAY, D)


def test_prepare_uses_now_monkeypatch(tmp_path, no_download, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)
    monkeypatch.setattr(today, "_now", lambda: now_at(hour=7))
    assert run_prepare(cfg) == 0
    assert read_json(cfg)["created_at"].startswith("2026-01-15T07:00")


def test_prepare_fails_without_b(tmp_path, no_download, capsys):
    cfg = make_cfg(tmp_path)
    place_history(cfg)
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "番組表 B が無い" in out
    assert not prepared_json_path(cfg.data_dir, D).exists()
    assert not features_base_path(cfg.data_dir, D).exists()


def test_prepare_fails_when_only_yesterday_b_exists(tmp_path, no_download, capsys):
    cfg = make_cfg(tmp_path)
    place_b(cfg, YESTERDAY)  # 前日の B はあるが当日の B は未公開
    place_history(cfg, (2, 3))
    code, _ = prepare(cfg, capsys)
    assert code == 1
    assert not prepared_json_path(cfg.data_dir, D).exists()


def test_prepare_fails_without_history(tmp_path, no_download, capsys):
    cfg = make_cfg(tmp_path)
    place_b(cfg)
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "K のある日が無い" in out
    assert not prepared_json_path(cfg.data_dir, D).exists()


def test_prepare_fails_when_window_has_only_b_days(tmp_path, no_download, capsys):
    """窓に results が 0 行の日（B だけを parse した日）しか無ければ履歴 0 日として終了 1。"""
    cfg = make_cfg(tmp_path)
    place_b(cfg)
    tables = past_k_tables(YESTERDAY, [1])
    place_tables(cfg, YESTERDAY, {**tables, "results": []})
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "K のある日が無い" in out


def test_prepare_fails_on_one_sided_window_day(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    (cfg.data_dir / "processed" / "races" / f"{D - dt.timedelta(days=3):%Y%m%d}.parquet").unlink()
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "履歴を作れない" in out
    assert not prepared_json_path(cfg.data_dir, D).exists()


def test_prepare_ignores_history_outside_window(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path, days_before=(366, 400))
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "K のある日が無い" in out


def test_prepare_warns_when_yesterday_k_missing(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path, days_before=(2, 3))
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert "前日" in out and "まだ無い" in out
    assert read_json(cfg)["history"]["last"] == (D - dt.timedelta(days=2)).isoformat()


@pytest.mark.parametrize("code", [2, 130])
def test_prepare_propagates_download_exit(tmp_path, monkeypatch, code, capsys):
    cfg = prepared_world(tmp_path)
    monkeypatch.setattr(download, "run_download", DownloadSpy(code))
    parse_called = []
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: parse_called.append(a) or 0)
    assert prepare(cfg, capsys)[0] == code
    assert parse_called == []
    assert not prepared_json_path(cfg.data_dir, D).exists()


def test_prepare_continues_after_download_error(tmp_path, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)
    monkeypatch.setattr(download, "run_download", DownloadSpy(1))
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert "警告：取得にエラー" in out


def test_prepare_parse_interrupt_returns_130(tmp_path, no_download, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: 130)
    assert prepare(cfg, capsys)[0] == 130


def test_prepare_parse_error_without_entries_fails(tmp_path, no_download, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: 1)  # 当日の entries を書かない
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "出走表が読めない" in out


def test_prepare_keyboard_interrupt_returns_130(tmp_path, no_download, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)

    def interrupt(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(features, "history_view", interrupt)
    assert prepare(cfg, capsys)[0] == 130
    assert not prepared_json_path(cfg.data_dir, D).exists()


def test_prepare_write_failure_leaves_no_prepared(tmp_path, no_download, monkeypatch, capsys):
    cfg = prepared_world(tmp_path)
    orig = os.replace

    def failing(src, dst, *a, **k):
        if Path(dst).name == "prepared.json":
            raise OSError("書けない")
        return orig(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", failing)
    code, out = prepare(cfg, capsys)
    assert code == 1
    assert "書けない" in out
    d = prepared_json_path(cfg.data_dir, D).parent
    assert not (d / "prepared.json").exists()
    assert not list(d.glob(".*.tmp"))


def test_prepare_keeps_previous_prepared_on_write_failure(
    tmp_path, no_download, monkeypatch, capsys
):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    before = prepared_json_path(cfg.data_dir, D).read_bytes()
    orig = os.replace

    def failing(src, dst, *a, **k):
        if Path(dst).name == "prepared.json":
            raise OSError("書けない")
        return orig(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", failing)
    assert run_prepare(cfg, now=now_at(hour=9)) == 1
    assert prepared_json_path(cfg.data_dir, D).read_bytes() == before


# ---------------------------------------------------------------- 凍結ビュー


def _page_rows(entries, races):
    """レースごとに風向を変えた直前情報ページの行（展示・チルト・部品交換・気象）。"""
    winds = [w for w in VENUE_WIND_DIRS if w is not None]
    rows = []
    for i, r in enumerate(sorted(races, key=lambda r: r["race_id"])):
        if i % 3 == 2:
            continue  # ページの無いレース（k_prev・k_self・なしの経路）
        for row in page6(r["race_id"], "09:00現在", wind_dir=winds[i % len(winds)]):
            row["exhibition_time"] = 6.60 + ((i + row["boat"]) % 7) / 100
            row["tilt"] = -0.5 + (row["boat"] % 3) * 0.5
            rows.append(row)
    boats = {(e["race_id"], e["boat"]) for e in entries}
    return [r for r in rows if (r["race_id"], r["boat"]) in boats]


def test_frozen_view_matches_history_view(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    frozen = load_prepared(cfg, D)
    view, _ = history_view(cfg.data_dir, D)
    entries, races = day_inputs(cfg.data_dir, D)

    assert frozen.asof == view.asof == D
    keys = frozen.racer_keys()
    assert set(keys) == {(e["racer_id"], e["boat"]) for e in entries}
    for rid, boat in keys:
        assert frozen.racer(rid, boat) == view.racer(rid, boat)
    vkeys = frozen.venue_keys()
    assert len(vkeys) == 120
    for jcd, boat, wind in vkeys:
        assert frozen.venue(jcd, boat, wind) == view.venue(jcd, boat, wind)

    befores = _page_rows(entries, races)
    assert len({r["wind_dir"] for r in befores}) >= 3
    got = build_day(D, entries, races, befores, frozen)
    expected = build_day(D, entries, races, befores, view)
    assert got == expected
    assert {r["weather_src"] for r in got} >= {"page"}
    assert {r["before_source"] for r in got} == {"page", None}


def test_frozen_view_unknown_key_raises(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    frozen = load_prepared(cfg, D)
    with pytest.raises(TodayError, match="prepare"):
        frozen.racer(999999, 1)
    with pytest.raises(TodayError, match="prepare"):
        frozen.venue("01", 1, None)
    with pytest.raises(TodayError, match="prepare"):
        frozen.venue("04", 7, "北")


def test_frozen_view_json_roundtrip():
    racers = {
        (4001, 1): RacerStats(2.5, 0.15, 1, 0.5),
        (4002, 2): RacerStats(None, None, None, None),
        (None, 3): RacerStats(6.0, None, 0, None),
    }
    venues = {
        ("04", 1, "北"): VenueStats(0.5, 0.6),
        ("04", 1, None): VenueStats(0.5, None),
    }
    v = FrozenHistoryView(D, racers, venues)
    text = v.to_json()
    assert "\r" not in text
    back = FrozenHistoryView.from_json(text)
    assert back.asof == D
    assert {k: back.racer(*k) for k in racers} == racers
    assert {k: back.venue(*k) for k in venues} == venues
    with pytest.raises(ValueError):
        FrozenHistoryView(D, {(1, 1): RacerStats(float("nan"), None, None, None)}, {}).to_json()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["racers"].append(dict(d["racers"][0])),  # 重複
        lambda d: d["racers"][0].update(boat=True),
        lambda d: d["racers"][0].update(avg_finish_10="2.0"),
        lambda d: d["racers"][0].pop("avg_st_10"),
        lambda d: d["venues"][0].update(jcd="99"),
        lambda d: d["venues"][0].update(wind_dir="東北東"),
        lambda d: d.update(racers={}),
    ],
)
def test_frozen_view_from_payload_rejects_bad_shape(mutate):
    v = FrozenHistoryView(D, {(4001, 1): RacerStats(2.5, 0.15, 1, 0.5)}, {})
    v2 = FrozenHistoryView(D, {}, {("04", 1, "北"): VenueStats(0.5, 0.6)})
    d = {"racers": v.to_payload()["racers"], "venues": v2.to_payload()["venues"]}
    mutate(d)
    with pytest.raises(TodayError):
        FrozenHistoryView.from_payload(D, d)


# ---------------------------------------------------------------- load_prepared


def _write_prepared(cfg, text: str | bytes) -> Path:
    p = prepared_json_path(cfg.data_dir, D)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return p


def test_load_prepared_rejects_bad_json(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    with pytest.raises(TodayError, match="--prepare"):
        load_prepared(cfg, D)  # 無い
    assert prepare(cfg, capsys)[0] == 0
    good = read_json(cfg)
    assert load_prepared(cfg, D).asof == D

    def bad(doc_or_text, match):
        text = doc_or_text if isinstance(doc_or_text, (str, bytes)) else json.dumps(doc_or_text)
        _write_prepared(cfg, text)
        with pytest.raises(TodayError, match=match):
            load_prepared(cfg, D)

    bad("{ 壊れた", "JSON が読めない")
    bad(b"\xff\xfe\x00", "読めない")
    bad("[]", "オブジェクトでない")
    bad({**good, "format": "boatev.today_prepared/0"}, "形式")
    bad({**good, "date": "2026-01-16"}, "日付")
    bad({**good, "date": "昨日"}, "日付でない")
    bad({**good, "features_version": "0"}, "features_version")
    nan_doc = json.loads(json.dumps(good))
    nan_doc["racers"][0]["avg_finish_10"] = float("nan")
    bad(json.dumps(nan_doc), "NaN")
    inf_doc = json.loads(json.dumps(good))
    inf_doc["venues"][0]["boat_win_rate_1y"] = float("inf")
    bad(json.dumps(inf_doc), "Infinity")
    no_racers = {k: v for k, v in good.items() if k != "racers"}
    bad(no_racers, "racers")


def test_load_prepared_rejects_other_day_file(tmp_path, no_download, capsys):
    cfg = prepared_world(tmp_path)
    assert prepare(cfg, capsys)[0] == 0
    with pytest.raises(TodayError):
        load_prepared(cfg, D + dt.timedelta(days=1))


# ---------------------------------------------------------------- 学習の経路との一致


def test_history_view_parity_with_run_features(tmp_path, capsys):
    """run_features が書いた D の features と、当日の経路（day_inputs・history_view・凍結ビュー）で
    build_day を呼んだ結果が一致する。"""
    cfg = make_cfg(tmp_path)
    days = [dt.date(2024, 5, 1) + dt.timedelta(days=i) for i in range(5)]
    days.remove(dt.date(2024, 5, 3))  # 開催の無い日を挟む
    target = days[-1]
    for i, d in enumerate(days):
        tables = synth_day(d, rnos=(1, 2, 3), shift=i)
        pages = []
        if d == target:
            pages = page6(f"{d:%Y%m%d}0102", "1R時点", wind_dir="北西") + page6(
                f"{d:%Y%m%d}0103", "10:00現在", wind_dir="無風"
            )
        place_day(cfg, d, tables, pages=pages)
    assert run_features(cfg) == 0
    capsys.readouterr()
    written = read_processed(cfg.data_dir, "features", start=target, end=target).to_pylist()

    entries, races = day_inputs(cfg.data_dir, target)
    befores = read_processed(cfg.data_dir, "before_info", start=target, end=target).to_pylist()
    view, k_days = history_view(cfg.data_dir, target)
    assert k_days == days[:-1]
    assert build_day(target, entries, races, befores, view) == written
    frozen = FrozenHistoryView.freeze(view, entries, races)
    assert build_day(target, entries, races, befores, frozen) == written
    assert {r["weather_src"] for r in written} >= {"page"}


# ---------------------------------------------------------------- 履歴の窓の欠けた日


def _days_ago(*ns: int) -> list[dt.date]:
    return [D - dt.timedelta(days=n) for n in ns]


def test_missing_ranges_groups_consecutive_days(monkeypatch):
    monkeypatch.setattr(features, "HISTORY_DAYS", 10)
    k_days = _days_ago(1, 4, 5, 9)
    assert today.missing_ranges(D, k_days) == [
        (D - dt.timedelta(days=10), D - dt.timedelta(days=10)),
        (D - dt.timedelta(days=8), D - dt.timedelta(days=6)),
        (D - dt.timedelta(days=3), D - dt.timedelta(days=2)),
    ]
    assert today.missing_ranges(D, _days_ago(*range(1, 11))) == []
    assert today.missing_ranges(D, []) == [(D - dt.timedelta(days=10), YESTERDAY)]


def test_prepare_warns_missing_days_in_window(tmp_path, no_download, monkeypatch, capsys):
    monkeypatch.setattr(features, "HISTORY_DAYS", 8)
    cfg = prepared_world(tmp_path, days_before=(1, 4, 5, 6, 7, 8))
    code, out = prepare(cfg, capsys)
    assert code == 0
    a, b = (D - dt.timedelta(days=3)).isoformat(), (D - dt.timedelta(days=2)).isoformat()
    assert "成績 K の無い日が 2 日（1 範囲）" in out
    assert f"{a}〜{b}" in out
    assert f"boatev download --from {a} --to {b}" in out
    assert f"boatev parse --from {a} --to {b}" in out
    assert "まだ無い" not in out
    hist = read_json(cfg)["history"]
    assert hist["missing_days"] == 2
    assert hist["missing_ranges"] == [[a, b]]
    view = load_prepared(cfg, D)
    assert view.missing_ranges == ((D - dt.timedelta(days=3), D - dt.timedelta(days=2)),)
    assert view.missing_days == 2


def test_prepare_reviewer_world_with_gap_warns(tmp_path, no_download, capsys):
    """評価の示し方：place_history(1, 4, 5, 6)（既定の 365 日の窓）は警告が出て終了 0。"""
    cfg = prepared_world(tmp_path, days_before=(1, 4, 5, 6))
    code, out = prepare(cfg, capsys)
    assert code == 0
    a, b = (D - dt.timedelta(days=3)).isoformat(), (D - dt.timedelta(days=2)).isoformat()
    assert "成績 K の無い日が 361 日（2 範囲）" in out
    assert f"{a}〜{b}" in out
    lo = (D - dt.timedelta(days=features.HISTORY_DAYS)).isoformat()
    assert f"boatev download --from {lo} --to {b}" in out
    hist = read_json(cfg)["history"]
    assert hist["missing_days"] == 361
    assert hist["missing_ranges"][-1] == [a, b]


def test_prepare_no_warning_without_gaps(tmp_path, no_download, monkeypatch, capsys):
    monkeypatch.setattr(features, "HISTORY_DAYS", 8)
    cfg = prepared_world(tmp_path, days_before=range(1, 9))
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert "警告" not in out
    hist = read_json(cfg)["history"]
    assert hist["missing_days"] == 0
    assert hist["missing_ranges"] == []
    assert load_prepared(cfg, D).missing_ranges == ()


def test_prepare_only_yesterday_missing_warns_once(tmp_path, no_download, monkeypatch, capsys):
    monkeypatch.setattr(features, "HISTORY_DAYS", 8)
    cfg = prepared_world(tmp_path, days_before=range(2, 9))
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert out.count("警告") == 1
    assert "前日" in out and "まだ無い" in out
    assert "成績 K の無い日" not in out
    hist = read_json(cfg)["history"]
    assert hist["missing_days"] == 1
    assert hist["missing_ranges"] == [[YESTERDAY.isoformat(), YESTERDAY.isoformat()]]


def test_prepare_gap_ending_at_yesterday_excludes_yesterday_from_range(
    tmp_path, no_download, monkeypatch, capsys
):
    monkeypatch.setattr(features, "HISTORY_DAYS", 8)
    cfg = prepared_world(tmp_path, days_before=(4, 5, 6, 7, 8))
    code, out = prepare(cfg, capsys)
    assert code == 0
    a, b = (D - dt.timedelta(days=3)).isoformat(), (D - dt.timedelta(days=2)).isoformat()
    assert "まだ無い" in out
    assert "成績 K の無い日が 2 日（1 範囲）" in out
    assert f"boatev download --from {a} --to {b}" in out
    assert read_json(cfg)["history"]["missing_ranges"] == [[a, YESTERDAY.isoformat()]]


def test_prepare_many_gaps_are_abbreviated(tmp_path, no_download, monkeypatch, capsys):
    monkeypatch.setattr(features, "HISTORY_DAYS", 20)
    cfg = prepared_world(tmp_path, days_before=range(1, 21, 2))  # 1 日おきに欠け
    code, out = prepare(cfg, capsys)
    assert code == 0
    assert "成績 K の無い日が 10 日（10 範囲）" in out
    assert "ほか 4 範囲" in out
    assert read_json(cfg)["history"]["missing_days"] == 10
    assert len(read_json(cfg)["history"]["missing_ranges"]) == 10


def test_load_prepared_rejects_bad_missing_history(tmp_path, no_download, monkeypatch, capsys):
    monkeypatch.setattr(features, "HISTORY_DAYS", 8)
    cfg = prepared_world(tmp_path, days_before=(1, 4, 5, 6, 7, 8))
    assert prepare(cfg, capsys)[0] == 0
    good = read_json(cfg)

    def with_history(**kw):
        h = {**good["history"], **kw}
        return {**good, "history": h}

    a = (D - dt.timedelta(days=3)).isoformat()
    b = (D - dt.timedelta(days=2)).isoformat()
    outside = (D - dt.timedelta(days=9)).isoformat()
    cases = [
        ({k: v for k, v in good.items() if k != "history"}, "history"),
        (with_history(missing_days=3), "合わない"),
        (with_history(missing_days=-1), "missing_days"),
        (with_history(missing_days=True), "missing_days"),
        (with_history(missing_ranges="x"), "missing_ranges"),
        (with_history(missing_ranges=[[a]]), "missing_ranges"),
        (with_history(missing_ranges=[[b, a]]), "窓の中"),
        (with_history(missing_ranges=[[outside, outside]], missing_days=1), "窓の中"),
        (with_history(missing_ranges=[[a, a], [b, b]]), "離れていない"),
        (with_history(missing_ranges=[["x", b]]), "日付でない"),
    ]
    for doc, match in cases:
        _write_prepared(cfg, json.dumps(doc))
        with pytest.raises(TodayError, match=match):
            load_prepared(cfg, D)


# ---------------------------------------------------------------- W3：--record・--status

NOON = now_at(D, 12, 0)


def log_rows(cfg, date=D) -> dict[str, dict]:
    return {r["race_id"]: r for r in betslog.read_day(cfg.data_dir, "bets_log", date)}


def log_bytes(cfg, date=D) -> bytes:
    return betslog.day_path(cfg.data_dir, "bets_log", date).read_bytes()


def record(cfg, capsys, *args, **kw) -> tuple[int, str]:
    kw.setdefault("now", NOON)
    code = today.run_record(cfg, *args, **kw)
    return code, capsys.readouterr().out


def test_record_sets_placed_and_amount(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300), log_row(D, "20", 1, decision="skip")])
    code, out = record(cfg, capsys, "04", 5, 300)
    assert code == 0
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is True
    assert row["placed_stake_yen"] == 300
    assert row["placed_at"] == NOON
    assert row["placed_payout_yen"] is None  # 未精算
    assert row["stake"] == 300 and row["decision"] == "bet"  # 判定は変えない
    assert log_rows(cfg)["202601152001"]["placed"] is None  # 他のレースは変えない
    assert "記録した" in out
    assert "推奨累計 300 円" in out and "実購入累計 300 円" in out and "残り 9,700 円" in out
    assert "警告" not in out

    # --date で過去日（当月の別の日）にも記録できる
    past = D - dt.timedelta(days=2)
    write_log(cfg, [log_row(past, "04", 1, stake=200)])
    code, out = record(cfg, capsys, "04", 1, 200, date=past)
    assert code == 0
    assert log_rows(cfg, past)["202601130401"]["placed_stake_yen"] == 200
    assert "推奨累計 500 円" in out and "実購入累計 500 円" in out
    # 未来の日は使い方の誤り
    code, _ = record(cfg, capsys, "04", 5, 300, date=D + dt.timedelta(days=1))
    assert code == 2


def test_record_zero_means_not_placed(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300), log_row(D, "04", 6, decision="skip")])
    code, out = record(cfg, capsys, "04", 5, 0)
    assert code == 0
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is False and row["placed_stake_yen"] == 0
    assert "投票せず" in out
    assert "実購入累計 0 円" in out and "推奨累計 300 円" in out
    # 見送りの行に 0 は記録できる
    code, _ = record(cfg, capsys, "04", 6, 0)
    assert code == 0
    assert log_rows(cfg)["202601150406"]["placed"] is False
    # 投票済みを 0 に直すこともできる（訂正）
    record(cfg, capsys, "04", 5, 200)
    record(cfg, capsys, "04", 5, 0)
    assert log_rows(cfg)["202601150405"]["placed"] is False


def test_record_rejects_unknown_race(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    code, out = record(cfg, capsys, "04", 5, 100)  # bets_log が無い
    assert code == 1 and "boatev today --race 04 5" in out
    assert not betslog.day_path(cfg.data_dir, "bets_log", D).exists()

    write_log(cfg, [log_row(D, "04", 1)])
    before = log_bytes(cfg)
    code, _ = record(cfg, capsys, "04", 5, 100)
    assert code == 1
    assert log_bytes(cfg) == before
    # 別の日の行とは取り違えない
    code, _ = record(cfg, capsys, "04", 1, 100, date=D - dt.timedelta(days=1))
    assert code == 1


def test_record_rejects_stake_on_skip(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, decision="skip")])
    before = log_bytes(cfg)
    code, out = record(cfg, capsys, "04", 5, 100)
    assert code == 1 and "見送り" in out
    assert log_bytes(cfg) == before


@pytest.mark.parametrize(
    ("jcd", "rno", "yen"),
    [
        ("04", 5, -100),
        ("04", 5, 150),  # unit_yen（100）の倍数でない
        ("04", 5, 1.0),
        ("04", 5, True),
        ("25", 5, 100),
        ("00", 5, 100),
        ("4", 5, 100),  # CLI での正規化は W6。ここは 2 桁だけ
        ("04", 0, 100),
        ("04", 13, 100),
    ],
)
def test_record_rejects_bad_amount(tmp_path, capsys, jcd, rno, yen):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300)])
    before = log_bytes(cfg)
    code, _ = record(cfg, capsys, jcd, rno, yen)
    assert code == 2
    assert log_bytes(cfg) == before


def test_record_warns_over_recommended_and_monthly_cap(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    past = D - dt.timedelta(days=3)
    write_log(
        cfg,
        [
            log_row(past, "04", r, stake=1000, placed=True, placed_stake_yen=1000)
            for r in range(1, 10)
        ]
        + [
            log_row(past, "20", 1, stake=800, placed=True, placed_stake_yen=800),
            log_row(D, "04", 5, stake=100),
        ],
    )
    code, out = record(cfg, capsys, "04", 5, 500)
    assert code == 0
    assert "推奨額 100 円 より多い" in out
    assert "実購入累計 10,300 円 が月予算 10,000 円 を超えた" in out
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is True and row["placed_stake_yen"] == 500
    assert "残り 0 円" in out


def test_record_recomputes_payout_when_settled(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    settled = {"result": "hit", "finish": 1, "race_canceled": False, "settled_at": NOON}
    write_log(
        cfg,
        [
            log_row(
                D, "04", 1, boat=2, stake=200, win_payout_per100=350, payout_yen=700, **settled
            ),
            log_row(D, "04", 2, boat=3, stake=200, status="K", **{**settled, "result": "refund"}),
            log_row(
                D, "04", 3, boat=1, stake=200, payout_yen=200, race_canceled=True, result="refund"
            ),
            log_row(D, "04", 4, boat=4, stake=200, status="S", result="lose", payout_yen=0),
            log_row(D, "04", 5, boat=5, stake=200),  # 未精算
        ],
    )
    yesterday_now = now_at(D + dt.timedelta(days=1), 9)
    cases = {1: (300, 1050), 2: (300, 300), 3: (400, 400), 4: (300, 0)}
    for rno, (yen, want) in cases.items():
        code, _ = record(cfg, capsys, "04", rno, yen, date=D, now=yesterday_now)
        assert code == 0
        row = log_rows(cfg)[f"2026011504{rno:02d}"]
        expect, _, _ = backtest.resolve_win_payout_yen(
            yen,
            row["boat"],
            win_payouts_by_boat={}
            if row["win_payout_per100"] is None
            else {row["boat"]: row["win_payout_per100"]},
            race_canceled=row["race_canceled"] is True,
            boat_status=row["status"],
        )
        assert row["placed_payout_yen"] == want == expect, rno
    assert log_rows(cfg)["202601150401"]["payout_yen"] == 700  # 推奨額の払戻は変えない

    code, out = record(cfg, capsys, "04", 1, 0, date=D, now=yesterday_now)
    assert code == 0
    row = log_rows(cfg)["202601150401"]
    assert row["placed"] is False and row["placed_payout_yen"] == 0

    record(cfg, capsys, "04", 5, 200, date=D, now=yesterday_now)
    assert log_rows(cfg)["202601150405"]["placed_payout_yen"] is None


def test_record_shows_previous_record_when_replacing(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300)])

    code, out = record(cfg, capsys, "04", 5, 300, now=now_at(D, 12, 0))  # 未記録 → 300
    assert code == 0
    assert "前の記録" not in out

    code, out = record(cfg, capsys, "04", 5, 300, now=now_at(D, 12, 5))  # 同じ値
    assert code == 0
    assert "前の記録と同じ：投票 300 円（12:00 記録）" in out
    assert "置き換えた" not in out

    code, out = record(cfg, capsys, "04", 5, 0, now=now_at(D, 12, 10))  # 300 → 0
    assert code == 0
    assert "前の記録：投票 300 円（12:05 記録）→ 今回 投票せず（0 円） に置き換えた" in out
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is False and row["placed_stake_yen"] == 0

    record(cfg, capsys, "04", 5, 300, now=now_at(D, 12, 15))
    code, out = record(cfg, capsys, "04", 5, 200, now=now_at(D, 12, 20))  # 300 → 200
    assert code == 0
    assert "前の記録：投票 300 円（12:15 記録）→ 今回 投票 200 円 に置き換えた" in out
    assert log_rows(cfg)["202601150405"]["placed_stake_yen"] == 200

    # 前の記録が別の日なら日付も出す
    code, out = record(cfg, capsys, "04", 5, 100, date=D, now=now_at(D + dt.timedelta(days=1), 9))
    assert code == 0
    assert "前の記録：投票 200 円（2026-01-15 12:20 記録）→ 今回 投票 100 円 に置き換えた" in out


def test_record_reports_saved_when_status_fails_after_write(tmp_path, capsys, monkeypatch):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300)])

    def boom(*a, **k):
        raise betslog.BetsLogError("集計の失敗")

    monkeypatch.setattr(betslog, "month_status", boom)
    code, out = record(cfg, capsys, "04", 5, 300)
    assert code == 1
    assert "記録は保存した" in out and "集計の失敗" in out
    assert "更新できない" not in out
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is True and row["placed_stake_yen"] == 300


def test_record_lock_busy(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300)])
    before = log_bytes(cfg)
    with betslog.log_lock(cfg.data_dir):
        code, out = record(cfg, capsys, "04", 5, 300)
    assert code == 1 and "別の boatev today" in out
    assert log_bytes(cfg) == before


def status(cfg, capsys, now=NOON) -> tuple[int, str]:
    code = today.run_status(cfg, now=now)
    return code, capsys.readouterr().out


def test_status_shows_month_budget(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    d10 = dt.date(2026, 1, 10)
    write_log(
        cfg,
        [
            log_row(
                d10,
                "04",
                1,
                stake=500,
                placed=True,
                placed_stake_yen=500,
                result="hit",
                payout_yen=1500,
            ),
            log_row(
                d10,
                "04",
                2,
                stake=300,
                placed=False,
                placed_stake_yen=0,
                result="lose",
                payout_yen=0,
            ),
            log_row(D, "04", 1, stake=200),
            log_row(
                D,
                "20",
                2,
                stake=100,
                placed=True,
                placed_stake_yen=200,
                result="lose",
                payout_yen=0,
            ),
            log_row(D, "20", 3, decision="skip", skip_reason="below_min_unit"),
            log_row(dt.date(2025, 12, 28), "20", 1, stake=400),  # 前月の未精算
        ],
    )
    files = {p: p.stat().st_mtime_ns for p in (tmp_path / "data").rglob("*") if p.is_file()}
    code, out = status(cfg, capsys)
    assert code == 0
    assert "予算 2026-01" in out
    assert "推奨累計 1,100 円" in out
    assert "実購入累計 700 円" in out
    assert "残り 8,900 円" in out
    assert "月予算 10,000 円" in out
    assert "損益 -300 円" in out and "未精算 1 件は損失扱い" in out
    assert "停止なし" in out
    assert "買い 2 件 / 見送り 1 件" in out
    assert "見送り（below_min_unit）" in out
    assert "投票の未記録 1 件" in out
    assert "前月以前の未精算 1 件" in out
    # 書き込まない
    after = {p: p.stat().st_mtime_ns for p in (tmp_path / "data").rglob("*") if p.is_file()}
    assert after == files

    # 当日の未精算が 1,000 円に達すると停止と出る
    write_log(cfg, [log_row(D, "04", 1, stake=1000), log_row(D, "04", 2, stake=100)])
    code, out = status(cfg, capsys)
    assert code == 0 and "停止中（日次損切り）" in out


def test_status_without_log(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    code, out = status(cfg, capsys)
    assert code == 0
    assert "推奨累計 0 円" in out and "実購入累計 0 円" in out and "残り 10,000 円" in out
    assert "買い 0 件 / 見送り 0 件" in out
    assert not (tmp_path / "data").exists()


def test_status_rejects_log_after_today(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D + dt.timedelta(days=1), "04", 1)])
    code, out = status(cfg, capsys)
    assert code == 1 and "より後" in out


# ---------------------------------------------------------------- W4：--race

RACE_NOW = now_at(D, 11, 36)  # 04 3R の締切 11:44 の 8 分前
RID = "202601150403"
INTERVAL = 3.0  # config.example.yaml の page_interval_sec（下限）
FIX_ODDS = {1: 2.5, 2: 3.4, 3: 10.0, 4: 7.7, 5: 25.3, 6: 99.9}
ALL_EVEN = dict.fromkeys(range(1, 7), 1.0)  # 元返しだけ → 条件を満たす艇が無い


@pytest.fixture(scope="module")
def race_base(tmp_path_factory) -> Path:
    """準備済みの当日（合成 B と過去 K）と合成モデルを一度だけ作る。"""
    root = tmp_path_factory.mktemp("race-base")
    cfg = race_cfg(root)
    place_b(cfg)
    place_history(cfg)
    with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(None):
        mp.setattr(download, "run_download", DownloadSpy())
        assert run_prepare(cfg, now=now_at()) == 0
    save_synth_models(cfg.models_dir)
    return root


@pytest.fixture
def rw(tmp_path, race_base):
    """race_base の写しを tmp_path に置いた設定。"""
    shutil.copytree(race_base / "data", tmp_path / "data")
    shutil.copytree(race_base / "models", tmp_path / "models")
    return race_cfg(tmp_path)


def run_race(cfg, capsys, jcd="04", rno=3, *, clock=None, session=None, now=RACE_NOW, **kw):
    """run_race を偽の時計・セッションで呼ぶ。(終了コード, 出力, セッション) を返す。"""
    if clock is None:
        clock = FakeClock()
    if session is None:
        session = PageSession(clock, **kw)
    capsys.readouterr()
    code = today.run_race(
        cfg, jcd, rno, now=now, session=session, clock=clock.monotonic, sleep=clock.sleep
    )
    return code, capsys.readouterr().out, session


@pytest.fixture
def lock_spy(monkeypatch):
    """today が取る page ロックの取得・解放の時刻（偽の時計）を残す。"""
    events: list[tuple[str, str, float]] = []
    orig = fetch.fetch_lock

    def install(clock: FakeClock):
        @contextlib.contextmanager
        def spy(data_dir, channel):
            with orig(data_dir, channel) as path:
                events.append(("acquire", channel, clock.now))
                try:
                    yield path
                finally:
                    events.append(("release", channel, clock.now))

        monkeypatch.setattr(fetch, "fetch_lock", spy)
        return events

    return install


@pytest.fixture
def prob_spy(monkeypatch):
    """--race が計算した特徴量表・mask・p・q・p* を残す。"""
    got: dict = {}
    orig_win = model.FundamentalModel.win_probs
    orig_pred = blend.BlendModel.predict_probs

    def win(self, table, mask=None):
        out = orig_win(self, table, mask)
        got.update(table=table, mask=list(mask), p=out)
        return out

    def pred(self, p, q, groups, mask=None):
        out = orig_pred(self, p, q, groups, mask)
        got.update(q=np.asarray(q, dtype=float), ps=out)
        return out

    monkeypatch.setattr(model.FundamentalModel, "win_probs", win)
    monkeypatch.setattr(blend.BlendModel, "predict_probs", pred)
    return got


def assert_released_after_interval(events, session):
    """最後の応答から page ロックを放すまで page_interval_sec 以上。"""
    release = [t for ev, ch, t in events if ev == "release" and ch == "page"]
    assert len(release) == 1
    last_response = session.starts[-1] + session.duration
    assert release[0] - last_response >= INTERVAL


def assert_spaced(starts: list[float]) -> None:
    ordered = sorted(starts)
    gaps = [b - a for a, b in zip(ordered, ordered[1:], strict=False)]
    assert all(g >= INTERVAL for g in gaps), gaps


def no_log(cfg) -> bool:
    return not betslog.day_path(cfg.data_dir, "bets_log", D).exists() and not (
        betslog.day_path(cfg.data_dir, "odds_t5", D).exists()
    )


def expected_race(cfg, odds_map, prior_rows):
    """--race と同じ入力から、公開関数を直接呼んで p・q・p*・判定を作る（比べる相手）。

    odds_map の値：数値は priced（買い目の候補）、0.0 は票数 0 の艇（zero）、None と無い艇は欠場。
    p は出走艇（priced + zero）で計算し、q は priced だけで正規化する。p* は 0.0 の艇が無ければ
    従来の predict_probs、あれば priced は predict_probs × (1 - Z)（Z = zero の艇の p の和）、
    zero の艇は p（priced が無ければ predict_probs を呼ばない）。decide_bet の mask は priced。
    """
    fm = model.load_fundamental(cfg.models_dir)
    bm = blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)
    view = load_prepared(cfg, D)
    entries, races = day_inputs(cfg.data_dir, D)
    bp = parse_pages.parse_beforeinfo_page(beforeinfo_page().decode("utf-8"), D, "04", 3)
    rows = build_day(
        D,
        [e for e in entries if e["race_id"] == RID],
        races,
        pageparse.beforeinfo_rows(bp),
        view,
    )
    table = pa.Table.from_pylist(rows, schema=features.SCHEMAS["features"])
    boats = [r["boat"] for r in rows]
    zero = [odds_map.get(b) == 0.0 for b in boats]
    mask = [odds_map.get(b) is not None and not z for b, z in zip(boats, zero, strict=True)]
    running = [m or z for m, z in zip(mask, zero, strict=True)]
    odds = [odds_map[b] if m else math.nan for b, m in zip(boats, mask, strict=True)]
    groups = model.race_groups(np.asarray([r["race_id"] for r in rows], dtype=object))
    p = fm.win_probs(table, running)
    q = blend.market_probs(odds, groups, mask)
    z_sum = float(sum(p[i] for i, z in enumerate(zero) if z))
    if not any(zero):
        ps = bm.predict_probs(p, q, groups, mask)
    else:
        ps = np.full(len(boats), np.nan)
        if any(mask):
            ps = bm.predict_probs(p, q, groups, mask) * (1.0 - z_sum)
        for i, z in enumerate(zero):
            if z:
                ps[i] = p[i]
    rules = BettingRules.from_config(cfg)
    state = betslog.budget_state(prior_rows, rules, D)
    dec = betting.decide_bet(
        boats,
        [None if math.isnan(v) else float(v) for v in ps],
        odds,
        rules=rules,
        state=state,
        race_date=D,
        mask=mask,
    )
    return {
        "fm": fm,
        "bm": bm,
        "boats": boats,
        "mask": mask,
        "running": running,
        "zero": zero,
        "z": z_sum,
        "groups": groups,
        "table": table,
        "odds": odds,
        "p": p,
        "q": q,
        "ps": ps,
        "dec": dec,
        "state": state,
    }


def test_race_fetches_each_page_once_with_interval(rw, capsys, lock_spy):
    clock = FakeClock()
    events = lock_spy(clock)
    code, out, s = run_race(rw, capsys, clock=clock)
    assert code == 0, out
    assert s.urls == [
        pages.page_url(rw.race_page_base, "beforeinfo", "04", 3, D),
        pages.page_url(rw.race_page_base, "odds", "04", 3, D),
    ]
    assert s.starts[1] - s.starts[0] >= INTERVAL
    acquire = [t for ev, ch, t in events if ev == "acquire" and ch == "page"]
    assert len(acquire) == 1
    assert s.starts[0] - acquire[0] >= INTERVAL
    assert_released_after_interval(events, s)


def test_consecutive_races_keep_page_interval(rw, capsys):
    clock = FakeClock()
    session = PageSession(clock)
    code1, out1, _ = run_race(rw, capsys, "04", 3, clock=clock, session=session)
    code2, out2, _ = run_race(rw, capsys, "20", 3, clock=clock, session=session)
    assert (code1, code2) == (0, 0), out1 + out2
    assert len(session.calls) == 4
    assert_spaced(session.starts)
    assert {"202601150403", "202601152003"} <= set(log_rows(rw))
    # 2 レース目の書き込みで 1 レース目の T-5 オッズを消さない
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert {r["race_id"] for r in t5} == {"202601150403", "202601152003"}
    assert len(t5) == 12


def test_race_after_other_page_fetcher_keeps_interval(rw, capsys):
    place_b(rw, YESTERDAY)  # 長期の取得（odds）の対象日の番組表
    clock = FakeClock()
    session = PageSession(clock)

    def longterm(rno: int) -> int:
        return pagefetch.run_pagefetch(
            rw,
            "odds",
            YESTERDAY,
            YESTERDAY,
            jcds=["04"],
            rnos=[rno],
            today=D,
            session=session,
            clock=clock.monotonic,
            sleep=clock.sleep,
        )

    # 長期の取得（1 件）→ 直後に --race
    assert longterm(1) == 0
    code, out, _ = run_race(rw, capsys, clock=clock, session=session)
    assert code == 0, out
    assert len(session.calls) == 3
    assert_spaced(session.starts)
    # 逆順：--race → 直後に長期の取得（ロックを取ってすぐ要求を出す側）
    code, out, _ = run_race(rw, capsys, "20", 3, clock=clock, session=session)
    assert code == 0, out
    assert longterm(2) == 0
    assert len(session.calls) == 6
    assert_spaced(session.starts)


def test_race_saves_pages_outside_longterm_store(rw, capsys):
    code, out, s = run_race(rw, capsys)
    assert code == 0, out
    base = rw.data_dir / "today" / "pages"
    before = sorted((base / "beforeinfo" / "20260115").iterdir())
    odds = sorted((base / "odds" / "20260115").iterdir())
    # 時刻は偽の時計：ロック後 3 秒で直前情報（応答 3.5 秒）、6 秒でオッズ（応答 6.5 秒）
    assert [p.name for p in before] == ["04_03_113603.html"]
    assert [p.name for p in odds] == ["04_03_113606.html"]
    assert before[0].read_bytes() == s.bodies[0]
    assert odds[0].read_bytes() == s.bodies[1]
    for kind in ("beforeinfo", "odds"):
        assert not pages.page_path(rw.data_dir, kind, "04", 3, D).exists()
    assert not (rw.data_dir / "raw" / "pages").exists()


def test_race_computes_pstar_ev_stake_like_backtest(rw, capsys, prob_spy):
    prior = [
        log_row(
            dt.date(2026, 1, 10),
            "04",
            1,
            stake=500,
            placed=True,
            placed_stake_yen=500,
            result="hit",
            payout_yen=1500,
        ),
        log_row(D, "20", 1, stake=300),  # 当日の未精算
    ]
    write_log(rw, prior)
    exp = expected_race(rw, FIX_ODDS, prior)
    dec = exp["dec"]
    assert dec.should_bet  # 合成モデルと合成オッズで買いになる組（比べる意味のある形）

    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    np.testing.assert_array_equal(prob_spy["p"], exp["p"])
    np.testing.assert_array_equal(prob_spy["q"], exp["q"])
    np.testing.assert_array_equal(prob_spy["ps"], exp["ps"])

    row = log_rows(rw)[RID]
    i = exp["boats"].index(dec.boat)
    assert row["decision"] == "bet" and row["skip_reason"] is None
    assert row["boat"] == dec.boat
    assert row["candidate_boat"] is None
    assert betslog.candidate_boat_of(row) == dec.boat
    assert row["stake"] == dec.stake_yen
    assert row["p_model"] == exp["p"][i]
    assert row["q_market"] == exp["q"][i]
    assert row["p_final"] == dec.p_star == exp["ps"][i]
    assert row["odds_at_bet"] == dec.odds == FIX_ODDS[dec.boat]
    assert row["ev"] == dec.ev
    assert row["kelly_f"] == dec.kelly_f
    assert row["bankroll_yen"] == exp["state"].bankroll_yen == 10_700
    assert row["rules_json"] == betslog.rules_json(BettingRules.from_config(rw))
    assert row["model_sha256"] == exp["fm"].meta["model_sha256"]
    assert row["temperature"] == exp["fm"].temperature
    assert (row["alpha"], row["beta"]) == (exp["bm"].alpha, exp["bm"].beta)
    assert row["close_time"] == dt.time(11, 44)
    assert row["decided_at"] == RACE_NOW + dt.timedelta(seconds=6)
    assert row["placed"] is None and row["result"] is None
    # 他の行は変えない
    assert log_rows(rw)["202601152001"]["stake"] == 300

    assert f"買い：{dec.boat} 号艇 {dec.stake_yen:,} 円" in out
    assert f"EV {dec.ev:.2f}" in out and f"p* {dec.p_star:.3f}" in out
    assert f"{exp['ps'][i]:.3f}" in out and f"{exp['p'][i]:.3f}" in out
    assert "予算 2026-01" in out
    assert f"推奨累計 {800 + dec.stake_yen:,} 円" in out
    assert "boatev today --record 04 3 <購入額>" in out


def _save_signal_models(models_dir, names, signal, lo, hi):
    """signal 列の値で勝ち負けが決まる軽量な段階 1・2 モデルを保存する（p が艇ごとに違う）。"""
    import lightgbm as lgb

    rng = np.random.default_rng(7)
    n = 600
    x = rng.normal(size=(n, len(names)))
    x[:, names.index(signal)] = rng.uniform(lo, hi, size=n)
    for c in model.MODEL_CATEGORICAL:
        x[:, names.index(c)] = rng.integers(1, 5, size=n)
    y = (x[:, names.index(signal)] > (lo + hi) / 2).astype(np.float64)
    params = dict(model.LGB_PARAMS)
    dtrain = lgb.Dataset(
        x,
        label=y,
        feature_name=list(names),
        categorical_feature=list(model.MODEL_CATEGORICAL),
        params=params,
    )
    booster = lgb.train(params, dtrain, num_boost_round=10)
    model.save_fundamental(
        models_dir,
        booster.model_to_string(num_iteration=10),
        {"temperature": 0.8, "features": list(names)},
    )
    sha = model.load_fundamental(models_dir).meta["model_sha256"]
    blend.save_blend(models_dir, 0.9, 0.2, sha, {"temperature": 0.8})


def _null_columns(table, names):
    for c in names:
        i = table.column_names.index(c)
        table = table.set_column(i, c, pa.nulls(table.num_rows, type=table.schema.field(c).type))
    return table


def _shift_columns(table, names):
    """値のある数値列を別の値に替える（型はそのまま）。"""
    for c in names:
        i = table.column_names.index(c)
        typ = table.schema.field(c).type
        arr = pa.array(np.arange(table.num_rows)[::-1] * 3 + 11, type=pa.float64()).cast(typ)
        table = table.set_column(i, c, arr)
    return table


def test_race_model_features_exclude_exhibition_columns(rw, capsys, prob_spy):
    excluded = model.MODEL_EXCLUDED_FEATURES
    # 艇ごとに p が違う（一様でない）モデルに差し替える。nat_win は今日の表で艇ごとに違う
    _save_signal_models(rw.models_dir, list(model.MODEL_FEATURES), "nat_win", 3.0, 6.5)
    fm = model.load_fundamental(rw.models_dir)
    assert tuple(fm.features) == tuple(model.MODEL_FEATURES)
    assert not set(fm.features) & set(excluded)

    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    # spy は win_probs の呼び出しごとに上書きされるので、先に取り出す
    p_today = np.array(prob_spy["p"])
    table = prob_spy["table"]
    mask = list(prob_spy["mask"])
    assert np.ptp(p_today) > 0.01  # 一様でない
    # 直前情報ページ由来の除外列には値が入っている（比べる意味のある形）
    assert all(table.column(c).null_count < table.num_rows for c in excluded)

    for changed in (_null_columns(table, excluded), _shift_columns(table, excluded)):
        p_other = fm.win_probs(changed, mask)  # prob_spy を上書きしても p_today は別の配列
        np.testing.assert_array_equal(p_today, p_other)

    # 対照：除外列を特徴量に含むモデルなら、除外列の値で p が変わる（比較が区別できる）
    ctrl_dir = rw.models_dir.parent / "ctrl_models"
    _save_signal_models(ctrl_dir, list(features.FEATURE_COLUMNS), "tilt", -1.0, 3.5)
    ctrl = model.load_fundamental(ctrl_dir)
    assert set(excluded) <= set(ctrl.features)
    p_with = ctrl.win_probs(table, mask)
    p_without = ctrl.win_probs(_null_columns(table, excluded), mask)
    assert not np.array_equal(p_with, p_without)


def test_race_skip_prints_miokuri_and_logs(rw, capsys):
    code, out, _ = run_race(rw, capsys, odds=ALL_EVEN)
    assert code == 0, out
    assert "見送り（no_qualifying_candidate）" in out
    assert "--record 04 3" not in out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip"
    assert row["skip_reason"] == betting.SKIP_NO_QUALIFYING_CANDIDATE
    assert row["stake"] == 0 and row["boat"] is None
    assert row["p_model"] is None and row["q_market"] is None
    for c in ("candidate_boat", "p_final", "odds_at_bet", "ev", "kelly_f"):
        assert row[c] is None, c
    assert "推奨累計 0 円" in out and "残り 10,000 円" in out


def test_race_records_t5_odds(rw, capsys):
    # 同じ日の別レースの T-5 オッズ（先に記録済み）は残す
    other = [
        {
            "race_id": "202601152001",
            "boat": b,
            "snapshot": "T-5",
            "odds": 1.5 + b,
            "fetched_at": now_at(D, 10, 42),
        }
        for b in range(1, 7)
    ]
    betslog.write_day(rw.data_dir, "odds_t5", D, other)
    code, out, s = run_race(rw, capsys)
    assert code == 0, out
    all_t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert [r for r in all_t5 if r["race_id"] == "202601152001"] == other
    t5 = [r for r in all_t5 if r["race_id"] == RID]
    assert [(r["race_id"], r["boat"]) for r in t5] == [(RID, b) for b in range(1, 7)]
    assert {r["snapshot"] for r in t5} == {"T-5"}
    assert {r["boat"]: r["odds"] for r in t5} == FIX_ODDS
    # 取得時刻 = 開始時刻 + オッズの応答までの経過（偽の時計で 6.5 秒、秒に切り捨て）、日本時間
    odds_response = s.starts[1] + s.duration - 1000.0
    want = (RACE_NOW + dt.timedelta(seconds=odds_response)).replace(microsecond=0)
    for r in t5:
        assert r["fetched_at"] == want
        assert r["fetched_at"].utcoffset() == dt.timedelta(hours=9)
    # pageparse の odds_win と同じ列
    t = pq.read_table(betslog.day_path(rw.data_dir, "odds_t5", D))
    assert t.schema.names == pageparse.SCHEMAS["odds_win"].names


def test_race_absent_boat_masked(rw, capsys, prob_spy):
    odds = dict(FIX_ODDS)
    odds[4] = None  # 欠場
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    i = 3  # 4 号艇（艇番順）
    assert prob_spy["mask"] == [True, True, True, False, True, True]
    assert math.isnan(prob_spy["p"][i])
    assert math.isnan(prob_spy["q"][i])
    assert math.isnan(prob_spy["ps"][i])
    others = [j for j in range(6) if j != i]
    assert np.nansum(prob_spy["ps"][others]) == pytest.approx(1.0)
    row = log_rows(rw)[RID]
    assert row["boat"] != 4
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert sorted(r["boat"] for r in t5) == [1, 2, 3, 5, 6]
    line4 = next(line for line in out.splitlines() if line.startswith("  4 "))
    assert "欠場" in line4


def test_race_respects_monthly_cap(rw, capsys):
    # 当月の推奨累計 10,000 円（前の日の 1,000 円 × 10）
    write_log(rw, [log_row(D - dt.timedelta(days=k), "04", 1, stake=1000) for k in range(1, 11)])
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip"
    assert row["skip_reason"] == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED
    assert row["stake"] == 0
    assert "見送り（monthly_budget_exhausted）" in out
    assert "推奨累計 10,000 円" in out and "残り 0 円" in out
    # 同じオッズで当月の記録が無ければ買いになる（上限で止まったことの確認）
    exp = expected_race(rw, FIX_ODDS, [])
    assert exp["dec"].should_bet


def test_race_respects_daily_stop_loss(rw, capsys):
    # 当日の未精算の推奨累計 1,000 円（損失とみなす）→ 日次損切り
    write_log(rw, [log_row(D, "04", 1, stake=600), log_row(D, "20", 1, stake=400)])
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip"
    assert row["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS
    assert row["stake"] == 0
    assert "見送り（daily_stop_loss）" in out
    assert "停止中（日次損切り）" in out


CAP_PRIOR = {
    # 当月の推奨累計 10,000 円（前の日の 1,000 円 × 10）
    betting.SKIP_MONTHLY_BUDGET_EXHAUSTED: lambda: [
        log_row(D - dt.timedelta(days=k), "04", 1, stake=1000) for k in range(1, 11)
    ],
    # 当日の未精算の推奨累計 1,000 円（損失とみなす）
    betting.SKIP_DAILY_STOP_LOSS: lambda: [
        log_row(D, "04", 1, stake=600),
        log_row(D, "20", 1, stake=400),
    ],
}


def assert_candidate_row_matches_uncapped(rw, row, exp_cfg=None, odds_map=FIX_ODDS):
    """上限の無い状態の decide_bet（expected_race）が選ぶ艇・値と候補の行が一致する。"""
    exp = expected_race(exp_cfg or rw, odds_map, [])
    dec = exp["dec"]
    assert dec.should_bet
    i = exp["boats"].index(dec.boat)
    assert row["decision"] == "skip" and row["stake"] == 0 and row["boat"] is None
    assert row["candidate_boat"] == dec.boat
    assert betslog.candidate_boat_of(row) == dec.boat
    assert row["p_final"] == dec.p_star == exp["ps"][i]
    assert row["odds_at_bet"] == dec.odds == odds_map[dec.boat]
    assert row["ev"] == dec.ev
    assert row["kelly_f"] == dec.kelly_f
    assert row["p_model"] == exp["p"][i]
    assert row["q_market"] == exp["q"][i]
    return dec


def test_race_monthly_cap_records_candidate(rw, capsys):
    write_log(rw, CAP_PRIOR[betting.SKIP_MONTHLY_BUDGET_EXHAUSTED]())
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["skip_reason"] == betting.SKIP_MONTHLY_BUDGET_EXHAUSTED
    assert_candidate_row_matches_uncapped(rw, row)
    # 表示は従来どおり（候補は買い目として出さない）
    assert "見送り（monthly_budget_exhausted）" in out
    assert "買い：" not in out and "--record 04 3" not in out
    assert "推奨累計 10,000 円" in out and "残り 0 円" in out


def test_race_daily_stop_records_candidate(rw, capsys):
    write_log(rw, CAP_PRIOR[betting.SKIP_DAILY_STOP_LOSS]())
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["skip_reason"] == betting.SKIP_DAILY_STOP_LOSS
    assert_candidate_row_matches_uncapped(rw, row)
    assert "見送り（daily_stop_loss）" in out
    assert "買い：" not in out and "--record 04 3" not in out
    assert "停止中（日次損切り）" in out


@pytest.mark.parametrize("reason", sorted(CAP_PRIOR))
def test_race_capped_without_candidate_keeps_nulls(rw, capsys, reason):
    write_log(rw, CAP_PRIOR[reason]())
    code, out, _ = run_race(rw, capsys, odds=ALL_EVEN)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip" and row["skip_reason"] == reason
    for c in ("candidate_boat", "p_final", "odds_at_bet", "ev", "kelly_f", "p_model", "q_market"):
        assert row[c] is None, c
    assert betslog.candidate_boat_of(row) is None


def small_cfg(rw):
    """資金 4,000 円 → 1 点上限 80 円 → 100 円未満で見送りになる設定。"""
    return dataclasses.replace(rw, monthly_yen=4000)


def test_race_below_min_unit_records_candidate_boat(rw, capsys):
    cfg4000 = small_cfg(rw)
    below = expected_race(cfg4000, FIX_ODDS, [])["dec"]
    assert not below.should_bet and below.reason == betting.SKIP_BELOW_MIN_UNIT
    code, out, _ = run_race(cfg4000, capsys)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["skip_reason"] == betting.SKIP_BELOW_MIN_UNIT
    # p_final・オッズ・EV・kelly_f は従来どおり判定の値
    assert row["p_final"] == below.p_star
    assert row["odds_at_bet"] == below.odds
    assert row["ev"] == below.ev
    assert row["kelly_f"] == below.kelly_f
    # 艇・p・q は既定設定で買いになる艇（同じ選別）
    exp = expected_race(rw, FIX_ODDS, [])
    dec = exp["dec"]
    i = exp["boats"].index(dec.boat)
    assert row["candidate_boat"] == dec.boat and row["boat"] is None and row["stake"] == 0
    assert row["p_model"] == exp["p"][i] and row["q_market"] == exp["q"][i]
    assert "見送り（below_min_unit）" in out
    assert "買い：" not in out and "--record 04 3" not in out


@pytest.mark.parametrize("mode", ["none", "other_value"])
def test_race_below_min_unit_candidate_mismatch_not_recorded(rw, capsys, monkeypatch, mode):
    cfg4000 = small_cfg(rw)
    real = betting.select_candidate

    def fake(*a, **kw):
        cand = real(*a, **kw)
        if mode == "none":
            return None
        return dataclasses.replace(cand, ev=cand.ev + 0.5)

    monkeypatch.setattr(betting, "select_candidate", fake)
    code, out, _ = run_race(cfg4000, capsys)
    assert code == 1
    assert "判定を作れない" in out and "記録していない" in out
    assert no_log(cfg4000)


# ---------------------------------------------------------------- 単勝 0.0（票数 0）の艇


@pytest.fixture
def final_spy(monkeypatch):
    """decide_bet に渡る p*（× (1 - Z) の後）・mask と、market_probs の出力 q を残す。"""
    got: dict = {"decide": [], "q": []}
    orig_decide = betting.decide_bet
    orig_q = blend.market_probs

    def decide(boats, p_star, odds, **kw):
        got["decide"].append({"p_star": list(p_star), "mask": list(kw["mask"])})
        return orig_decide(boats, p_star, odds, **kw)

    def market(odds, groups, mask=None):
        out = orig_q(odds, groups, mask)
        got["q"].append(out)
        return out

    monkeypatch.setattr(betting, "decide_bet", decide)
    monkeypatch.setattr(blend, "market_probs", market)
    return got


def zero_odds(*zero_boats, absent=()):
    """FIX_ODDS の zero_boats を 0.0（票数 0）、absent を欠場（None）にしたオッズ。"""
    odds = dict(FIX_ODDS)
    odds.update(dict.fromkeys(zero_boats, 0.0))
    odds.update(dict.fromkeys(absent))
    return odds


def assert_row_matches_expected(row, exp):
    """bets_log の行が expected_race の判定・値と一致する（買い・候補つき見送り・候補なし）。"""
    dec = exp["dec"]
    assert row["decision"] == ("bet" if dec.should_bet else "skip")
    if dec.should_bet:
        i = exp["boats"].index(dec.boat)
        assert row["boat"] == dec.boat and row["candidate_boat"] is None
        assert row["stake"] == dec.stake_yen
        assert row["skip_reason"] is None
        assert row["p_model"] == exp["p"][i] and row["q_market"] == exp["q"][i]
        assert row["p_final"] == dec.p_star == exp["ps"][i]
        assert row["odds_at_bet"] == dec.odds == exp["odds"][i]
        assert row["ev"] == dec.ev and row["kelly_f"] == dec.kelly_f
        return dec.boat
    assert row["skip_reason"] == dec.reason and row["stake"] == 0 and row["boat"] is None
    return None


def test_race_zero_vote_boat_excluded_from_candidates(rw, capsys):
    base = expected_race(rw, FIX_ODDS, [])["dec"]
    assert base.should_bet
    odds = zero_odds(base.boat)
    exp = expected_race(rw, odds, [])
    dec = exp["dec"]
    # 買いになる艇を 0.0 にすると判定は別の艇になる（0.0 の艇は候補に入らない）
    assert dec.should_bet and dec.boat != base.boat
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert assert_row_matches_expected(row, exp) == dec.boat
    assert row["boat"] != base.boat
    assert f"買い：{dec.boat} 号艇" in out
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert sorted(r["boat"] for r in t5 if r["race_id"] == RID) == [
        b for b in range(1, 7) if b != base.boat
    ]


def test_race_zero_vote_probabilities(rw, capsys, prob_spy, final_spy):
    zb = expected_race(rw, FIX_ODDS, [])["dec"].boat
    odds = zero_odds(zb)
    exp = expected_race(rw, odds, [])
    final_spy["decide"].clear()  # expected_race の呼び出しの記録を捨てる
    final_spy["q"].clear()
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    # 再計算（expected_race・exp の関数）が spy の記録を上書きする前に、run の値を取り出す
    ps_run = np.array(prob_spy["ps"])
    zi = exp["boats"].index(zb)
    zero = np.asarray(exp["zero"])
    priced = ~zero
    # A3：p は出走艇（0.0 の艇を含む）で計算。priced だけで計算した p とは違う
    assert prob_spy["mask"] == [True] * 6
    p = prob_spy["p"]
    assert np.all(np.isfinite(p)) and p.sum() == pytest.approx(1.0)
    assert np.array_equal(p, exp["p"])
    p_priced_only = exp["fm"].win_probs(exp["table"], exp["mask"])
    assert not np.allclose(p[priced], p_priced_only[priced])
    # A4：q は priced だけで正規化、0.0 の艇は NaN
    q = prob_spy["q"]
    assert math.isnan(q[zi])
    assert np.array_equal(
        q[priced], blend.market_probs(exp["odds"], exp["groups"], exp["mask"])[priced]
    )
    assert q[priced].sum() == pytest.approx(1.0)
    assert np.isnan(final_spy["q"][0][zi])
    # A4：最終の p*（decide_bet に渡る値）。0.0 の艇は p、priced は predict_probs × (1 - Z)
    assert len(final_spy["decide"]) == 1
    fin = np.asarray(final_spy["decide"][0]["p_star"], dtype=float)
    assert final_spy["decide"][0]["mask"] == [bool(x) for x in priced]
    z = float(p[zero].sum())
    assert fin[zi] == p[zi]
    want = exp["bm"].predict_probs(p, q, exp["groups"], exp["mask"]) * (1.0 - z)
    assert np.array_equal(fin[priced], want[priced])
    assert fin.sum() == pytest.approx(1.0)
    assert fin[priced].sum() == pytest.approx(1.0 - z) == pytest.approx(p[priced].sum())
    # prob_spy の ps は掛ける前の predict_probs の出力：0.0 の艇は NaN、priced の和は 1
    assert np.isnan(ps_run[zero]).all()
    assert ps_run[priced].sum() == pytest.approx(1.0)
    # 表：q と EV は「-」、オッズの欄は 0.0、注記と 1 行の説明
    tokens = next(line for line in out.splitlines() if line.startswith(f"  {zb} ")).split()
    assert tokens[-7] == f"{p[zi]:.3f}"
    assert tokens[-6:] == ["-", f"{fin[zi]:.3f}", "0.0", "-", "票数", "0・候補外"]
    assert f"単勝 0.0（票数 0）の {zb} 号艇は買い目の候補から外した" in out
    # A5：odds_t5 に 0.0 の艇の行は作らない
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert sorted(r["boat"] for r in t5) == [b for b in range(1, 7) if b != zb]


def test_race_multiple_zero_vote_boats(rw, capsys, prob_spy, final_spy):
    odds = zero_odds(1, 2, 3)
    exp = expected_race(rw, odds, [])
    final_spy["decide"].clear()  # expected_race の呼び出しの記録を捨てる
    final_spy["q"].clear()
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    zero = np.asarray(exp["zero"])
    assert zero.tolist() == [True, True, True, False, False, False]
    p = prob_spy["p"]
    assert p.sum() == pytest.approx(1.0)
    z = float(p[zero].sum())
    assert z == pytest.approx(exp["z"])
    fin = np.asarray(final_spy["decide"][0]["p_star"], dtype=float)
    assert np.array_equal(fin[zero], p[zero])
    assert np.array_equal(fin[~zero], (prob_spy["ps"] * (1.0 - z))[~zero])
    assert fin.sum() == pytest.approx(1.0)
    # priced の p* の和は priced の p の和（1 - Z）を超えない（0.0 の艇の勝率は配り直されない）
    assert fin[~zero].sum() <= p[~zero].sum() + 1e-12
    assert final_spy["decide"][0]["mask"] == [False, False, False, True, True, True]
    row = log_rows(rw)[RID]
    boat = assert_row_matches_expected(row, exp)
    assert boat is None or boat in (4, 5, 6)
    assert row["candidate_boat"] in (None, 4, 5, 6)
    assert "単勝 0.0（票数 0）の 1・2・3 号艇は買い目の候補から外した" in out
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert sorted(r["boat"] for r in t5) == [4, 5, 6]


def test_race_multiple_zero_vote_boats_nonuniform_p(rw, capsys, prob_spy, final_spy):
    # 艇ごとに p が違うモデル（添字の取り違えや Z の数え違いが一様な p では見えない）
    _save_signal_models(rw.models_dir, list(model.MODEL_FEATURES), "nat_win", 3.0, 6.5)
    odds = zero_odds(1, 4)
    exp = expected_race(rw, odds, [])
    final_spy["decide"].clear()
    final_spy["q"].clear()
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    zero = np.asarray(exp["zero"])
    assert zero.tolist() == [True, False, False, True, False, False]
    p = prob_spy["p"]
    assert np.array_equal(p, exp["p"])
    assert np.ptp(p) > 0.01
    assert len(set(np.round(p[zero], 6))) == 2  # 0.0 の艇どうしで p が違う（低い艇と高い艇）
    z = float(p[zero].sum())
    assert z == pytest.approx(exp["z"])
    fin = np.asarray(final_spy["decide"][0]["p_star"], dtype=float)
    for i in np.flatnonzero(zero):
        assert fin[i] == p[i]
    q = prob_spy["q"]
    want = exp["bm"].predict_probs(p, q, exp["groups"], exp["mask"]) * (1.0 - z)
    assert np.array_equal(fin[~zero], want[~zero])
    assert fin.sum() == pytest.approx(1.0)
    assert fin[~zero].sum() == pytest.approx(1.0 - z)
    boat = assert_row_matches_expected(log_rows(rw)[RID], exp)
    assert boat is None or boat in (2, 3, 5, 6)


def test_race_zero_vote_and_absent(rw, capsys, prob_spy, final_spy):
    odds = zero_odds(5, absent=(4,))
    exp = expected_race(rw, odds, [])
    final_spy["decide"].clear()  # expected_race の呼び出しの記録を捨てる
    final_spy["q"].clear()
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    assert prob_spy["mask"] == [True, True, True, False, True, True]
    p, q = prob_spy["p"], prob_spy["q"]
    assert math.isnan(p[3]) and math.isnan(q[3])
    assert math.isfinite(p[4]) and math.isnan(q[4])
    fin = final_spy["decide"][0]["p_star"]
    assert fin[3] is None  # 欠場艇の p* は NaN
    assert fin[4] == p[4]
    assert final_spy["decide"][0]["mask"] == [True, True, True, False, False, True]
    line4 = next(line for line in out.splitlines() if line.startswith("  4 "))
    assert "欠場" in line4 and "票数" not in line4
    line5 = next(line for line in out.splitlines() if line.startswith("  5 "))
    assert "票数 0・候補外" in line5
    assert assert_row_matches_expected(log_rows(rw)[RID], exp) not in (4, 5)
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert sorted(r["boat"] for r in t5) == [1, 2, 3, 6]


NULL_COLS = ("boat", "candidate_boat", "p_model", "p_final", "q_market", "odds_at_bet", "ev")


@pytest.mark.parametrize(
    ("odds", "other"),
    [
        (dict.fromkeys(range(1, 7), 0.0), False),
        ({1: 0.0, 2: 0.0, 3: None, 4: 0.0, 5: None, 6: 0.0}, True),
    ],
    ids=["all_zero", "zero_and_absent"],
)
def test_race_all_zero_votes_records_skip(rw, capsys, prob_spy, final_spy, odds, other):
    other_rows = [
        {
            "race_id": "202601152001",
            "boat": b,
            "snapshot": "T-5",
            "odds": 1.5 + b,
            "fetched_at": now_at(D, 10, 42),
        }
        for b in range(1, 7)
    ]
    if other:
        betslog.write_day(rw.data_dir, "odds_t5", D, other_rows)
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip" and row["skip_reason"] == betting.SKIP_NO_VALID_RUNNERS
    assert row["stake"] == 0
    for c in (*NULL_COLS, "kelly_f"):
        assert row[c] is None, c
    # odds_t5 にそのレースの行は無い（別レースの行は残る。無ければ 0 行のファイル）
    assert betslog.day_path(rw.data_dir, "odds_t5", D).is_file()
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert t5 == (other_rows if other else [])
    # predict_probs は呼ばない。q は全艇 NaN、0.0 の艇の p* は p
    assert "ps" not in prob_spy and "q" not in prob_spy
    assert np.all(np.isnan(final_spy["q"][0]))
    p = prob_spy["p"]
    running = [v is not None for v in (odds.get(b) for b in range(1, 7))]
    assert prob_spy["mask"] == running
    fin = final_spy["decide"][0]["p_star"]
    assert final_spy["decide"][0]["mask"] == [False] * 6
    for i, r in enumerate(running):
        if r:
            assert fin[i] == p[i]
        else:
            assert fin[i] is None
    assert p[running].sum() == pytest.approx(1.0)
    assert "見送り（no_valid_runners）" in out
    assert "--record" not in out and "買い：" not in out
    assert "票数 0・候補外" in out


@pytest.mark.parametrize("reason", sorted(CAP_PRIOR))
def test_race_all_zero_votes_under_cap_keeps_nulls(rw, capsys, reason):
    write_log(rw, CAP_PRIOR[reason]())
    code, out, _ = run_race(rw, capsys, odds=dict.fromkeys(range(1, 7), 0.0))
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["decision"] == "skip" and row["skip_reason"] == reason
    for c in (*NULL_COLS, "kelly_f"):
        assert row[c] is None, c
    assert betslog.candidate_boat_of(row) is None


@pytest.mark.parametrize("reason", sorted(CAP_PRIOR))
def test_race_cap_with_zero_vote_boat_records_priced_candidate(rw, capsys, reason):
    zb = expected_race(rw, FIX_ODDS, [])["dec"].boat
    odds = zero_odds(zb)
    write_log(rw, CAP_PRIOR[reason]())
    code, out, _ = run_race(rw, capsys, odds=odds)
    assert code == 0, out
    row = log_rows(rw)[RID]
    assert row["skip_reason"] == reason
    dec = assert_candidate_row_matches_uncapped(rw, row, odds_map=odds)
    assert dec.boat != zb and row["candidate_boat"] != zb


def test_race_rejects_non_exec_role(rw, capsys):
    cfg = race_cfg(rw.data_dir.parent, role="dev")
    code, out, s = run_race(cfg, capsys)
    assert code == 2
    assert s.calls == []
    assert "machine.role" in out
    assert no_log(cfg)


@pytest.mark.parametrize(("jcd", "rno"), [("25", 1), ("00", 1), ("4", 1), ("04", 0), ("04", 13)])
def test_race_rejects_bad_args(rw, capsys, jcd, rno):
    code, _, s = run_race(rw, capsys, jcd, rno)
    assert code == 2 and s.calls == []


def test_race_requires_models(rw, capsys):
    shutil.rmtree(rw.models_dir)
    code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "モデルを読み込めない" in out
    assert no_log(rw)


def test_race_rejects_mismatched_blend(rw, capsys):
    blend.save_blend(rw.models_dir, 0.9, 0.2, "f" * 64, {"temperature": 0.8})
    code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "model_sha256" in out
    assert no_log(rw)


def test_race_requires_prepare(rw, capsys):
    prepared_json_path(rw.data_dir, D).unlink()
    code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "--prepare" in out
    assert no_log(rw)


def test_race_unknown_race(rw, capsys):
    code, out, s = run_race(rw, capsys, "01", 3)  # 合成 B に 01 は無い
    assert code == 1 and s.calls == []
    assert "番組表に無い" in out
    assert no_log(rw)


@pytest.mark.parametrize("now", [now_at(D, 11, 44), now_at(D, 12, 30)])
def test_race_after_close_time(rw, capsys, now):
    code, out, s = run_race(rw, capsys, now=now)
    assert code == 1 and s.calls == []
    assert "締切" in out and "過ぎている" in out
    assert no_log(rw)


def test_race_warns_before_exhibition_window(rw, capsys):
    code, out, s = run_race(rw, capsys, now=now_at(D, 11, 33))
    assert code == 0, out
    assert "展示前の可能性" in out
    assert "締切 7〜5 分前" in out
    assert len(s.calls) == 2
    # 締切 10 分以内なら警告しない
    code, out, _ = run_race(rw, capsys, now=now_at(D, 11, 34))
    assert code == 0 and "展示前の可能性" not in out


def test_race_lock_busy(rw, capsys):
    with fetch.fetch_lock(rw.data_dir, "page"):
        code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "別の boatev が取得中" in out
    assert no_log(rw)


def test_race_final_odds_page_is_rejected(rw, capsys, lock_spy):
    clock = FakeClock()
    events = lock_spy(clock)
    code, out, s = run_race(rw, capsys, clock=clock, final=True)
    assert code == 1
    assert "締切時オッズ" in out
    assert len(s.calls) == 2
    assert no_log(rw)
    assert_released_after_interval(events, s)


def _title_error(url, kind, n):
    if kind == "odds":
        return FakeResponse(url, content="<html><head><title>エラー</title></head></html>".encode())
    return None


def _http_500(url, kind, n):
    return FakeResponse(url, status_code=500) if kind == "beforeinfo" else None


def _conn_error(url, kind, n):
    if kind == "odds":
        raise requests.ConnectionError("接続できない")
    return None


@pytest.mark.parametrize(
    ("handler", "n_calls", "message"),
    [
        (_http_500, 1, "HTTP 500"),
        (_title_error, 2, "title"),
        (_conn_error, 2, "ConnectionError"),
    ],
)
def test_race_http_or_title_error(rw, capsys, lock_spy, handler, n_calls, message):
    clock = FakeClock()
    events = lock_spy(clock)
    code, out, s = run_race(rw, capsys, clock=clock, handler=handler)
    assert code == 1
    assert message in out
    assert len(s.calls) == n_calls
    assert no_log(rw)
    assert_released_after_interval(events, s)


def _bad_beforeinfo(url, kind, n):
    if kind == "beforeinfo":
        body = beforeinfo_page().replace("スタート展示".encode(), b"")
        return FakeResponse(url, content=body)
    return None


def _bad_odds(url, kind, n):
    if kind == "odds":
        from today_helpers import odds_page

        body = odds_page().replace(
            b'<td class="oddsPoint ">2.5</td>', b'<td class="oddsPoint ">x</td>'
        )
        return FakeResponse(url, content=body)
    return None


def _sub_one_odds(url, kind, n):
    """0.0 以外の 1.0 未満の表示（0.5）。0.0（票数 0）と違い読めない。"""
    if kind == "odds":
        from today_helpers import odds_page

        body = odds_page().replace(
            b'<td class="oddsPoint ">2.5</td>', b'<td class="oddsPoint ">0.5</td>'
        )
        return FakeResponse(url, content=body)
    return None


@pytest.mark.parametrize(
    ("handler", "n_calls"), [(_bad_beforeinfo, 1), (_bad_odds, 2), (_sub_one_odds, 2)]
)
def test_race_parse_error(rw, capsys, lock_spy, handler, n_calls):
    clock = FakeClock()
    events = lock_spy(clock)
    code, out, s = run_race(rw, capsys, clock=clock, handler=handler)
    assert code == 1
    assert "読めない" in out
    assert len(s.calls) == n_calls
    assert no_log(rw)
    assert_released_after_interval(events, s)


def _beforeinfo_handler(body: bytes):
    def handler(url, kind, n):
        return FakeResponse(url, content=body) if kind == "beforeinfo" else None

    return handler


def _saved_beforeinfo(cfg) -> list[Path]:
    return sorted((cfg.data_dir / "today" / "pages" / "beforeinfo").rglob("*.html"))


def test_race_before_exhibition_exit3_no_record(rw, capsys, lock_spy):
    """スタート展示も展示タイムも無い直前情報：終了 3、オッズは取らず、何も記録しない。"""
    clock = FakeClock()
    events = lock_spy(clock)
    handler = _beforeinfo_handler(blank_beforeinfo_page())
    code, out, s = run_race(rw, capsys, clock=clock, handler=handler)
    assert code == today.EXIT_NOT_EXHIBITED == 3
    assert "展示前" in out
    assert "boatev today --race 04 3" in out
    assert len(s.calls) == 1 and "oddstf" not in s.calls[0][0]
    assert no_log(rw)
    assert len(_saved_beforeinfo(rw)) == 1
    assert_released_after_interval(events, s)

    # 展示前でない壊れた直前情報（スタート展示の見出しが無い）は従来どおり終了 1「読めない」
    clock = FakeClock()
    events = lock_spy(clock)
    events.clear()
    code, out, s = run_race(rw, capsys, clock=clock, handler=_bad_beforeinfo)
    assert code == 1
    assert "読めない" in out and "展示前" not in out
    assert len(s.calls) == 1
    assert no_log(rw)


def test_race_exhibition_times_blank_is_before_exhibition(rw, capsys, lock_spy):
    """スタート展示はあるが展示タイムが全艇空：展示前。1 艇でも展示タイムがあれば従来どおり。"""
    clock = FakeClock()
    events = lock_spy(clock)
    body = blank_beforeinfo_page(start_exhibition=True)
    code, out, s = run_race(rw, capsys, clock=clock, handler=_beforeinfo_handler(body))
    assert code == 3
    assert "展示前" in out and "boatev today --race 04 3" in out
    assert len(s.calls) == 1
    assert no_log(rw)
    assert len(_saved_beforeinfo(rw)) == 1
    assert_released_after_interval(events, s)

    # 5 艇だけ空（1 艇に展示タイムがある）なら従来どおり判定する
    body = blank_beforeinfo_page(blank_times=5, start_exhibition=True)
    code, out, s = run_race(rw, capsys, handler=_beforeinfo_handler(body))
    assert code == 0, out
    assert "展示前（" not in out
    assert len(s.calls) == 2
    assert log_rows(rw)[RID]["decision"] in ("bet", "skip")


def test_race_rerun_replaces_unplaced_and_keeps_placed(rw, capsys):
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    first = log_rows(rw)[RID]
    assert first["decision"] == "bet"
    # やり直し（未記録）：判定と T-5 オッズを置き換える
    code, out, _ = run_race(rw, capsys, odds=ALL_EVEN)
    assert code == 0, out
    rows = betslog.read_day(rw.data_dir, "bets_log", D)
    assert [r["race_id"] for r in rows] == [RID]
    assert rows[0]["decision"] == "skip"
    t5 = betslog.read_day(rw.data_dir, "odds_t5", D)
    assert len(t5) == 6 and {r["odds"] for r in t5} == {1.0}
    # 「買わなかった」（placed=False）もやり直せる
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    assert today.run_record(rw, "04", 3, 0, now=RACE_NOW) == 0
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    assert log_rows(rw)[RID]["decision"] == "bet"

    # 投票済み（placed=True）なら取得せずに終了 1、行は残す
    stake = log_rows(rw)[RID]["stake"]
    assert today.run_record(rw, "04", 3, stake, now=RACE_NOW) == 0
    before_log, before_t5 = log_bytes(rw), betslog.day_path(rw.data_dir, "odds_t5", D).read_bytes()
    code, out, s = run_race(rw, capsys, odds=ALL_EVEN)
    assert code == 1 and s.calls == []
    assert "投票済み" in out
    assert log_bytes(rw) == before_log
    assert betslog.day_path(rw.data_dir, "odds_t5", D).read_bytes() == before_t5


def test_race_rerun_does_not_count_own_previous_decision(rw, capsys):
    """やり直しでは自分の前の判定を月の累計・当日の損失に数えない（exclude_race_id）。"""
    write_log(rw, [log_row(D, "20", 1, stake=800)])  # 当日の別レースの未精算（損失扱い）
    keys = ("decision", "stake", "bankroll_yen", "skip_reason")
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    first = {k: log_rows(rw)[RID][k] for k in keys}
    assert first["decision"] == "bet"
    assert first["bankroll_yen"] == 9_200
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    second = {k: log_rows(rw)[RID][k] for k in keys}
    assert second == first
    assert f"推奨累計 {800 + first['stake']:,} 円" in out


def test_race_checks_whole_log_before_fetch_future_row(rw, capsys):
    write_log(rw, [log_row(D + dt.timedelta(days=1), "04", 1)])  # 今日より後の日付の行
    code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "取得していない" in out and "より後" in out
    assert not betslog.day_path(rw.data_dir, "bets_log", D).exists()


def test_race_checks_whole_log_before_fetch_broken_past_file(rw, capsys):
    past = D - dt.timedelta(days=2)
    write_log(rw, [log_row(past, "04", 1)])
    betslog.day_path(rw.data_dir, "bets_log", past).write_bytes(b"not a parquet file")
    code, out, s = run_race(rw, capsys)
    assert code == 1 and s.calls == []
    assert "取得していない" in out
    assert no_log(rw)


def test_race_interrupt_during_fetch(rw, capsys, lock_spy):
    """取得中の Ctrl-C：130・記録しない・待たずにロックを放す。"""
    clock = FakeClock()
    events = lock_spy(clock)

    def interrupt(url, kind, n):
        if kind == "odds":
            raise KeyboardInterrupt
        return None

    code, out, s = run_race(rw, capsys, clock=clock, handler=interrupt)
    assert code == 130
    assert "記録していない" in out and "再実行" in out
    assert len(s.calls) == 2
    assert no_log(rw)
    release = [t for ev, ch, t in events if ev == "release" and ch == "page"]
    assert release == [s.starts[-1] + s.duration]  # 待たずに放した
    with fetch.fetch_lock(rw.data_dir, "page"):  # ロックは放されている
        pass


class _InterruptAfterRecord(FakeClock):
    """bets_log が書かれた後の sleep（放す前の待ち）で Ctrl-C を起こす偽の時計。"""

    def __init__(self, log_path: Path) -> None:
        super().__init__()
        self.log_path = log_path

    def sleep(self, sec: float) -> None:
        if self.log_path.exists():
            raise KeyboardInterrupt
        super().sleep(sec)


def test_race_interrupt_after_record(rw, capsys):
    """記録の後（放す前の待ち）の Ctrl-C：130・記録は残る・記録済みと表示（再実行を促さない）。"""
    clock = _InterruptAfterRecord(betslog.day_path(rw.data_dir, "bets_log", D))
    code, out, s = run_race(rw, capsys, clock=clock)
    assert code == 130
    assert len(s.calls) == 2
    assert "記録済み" in out and "再実行は不要" in out
    assert "--race を再実行" not in out
    assert log_rows(rw)[RID]["decision"] == "bet"
    assert len(betslog.read_day(rw.data_dir, "odds_t5", D)) == 6
    with fetch.fetch_lock(rw.data_dir, "page"):
        pass


def test_race_rerun_rejects_placed_recorded_during_fetch(rw, capsys):
    """取得中に別の端末で --record された（placed=True）なら、判定で上書きせず終了 1。"""
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    stake = log_rows(rw)[RID]["stake"]

    def record_during_fetch(url, kind, n):
        if kind == "odds":
            assert today.run_record(rw, "04", 3, stake, now=RACE_NOW) == 0
        return None

    code, out, _ = run_race(rw, capsys, handler=record_during_fetch, odds=ALL_EVEN)
    assert code == 1
    assert "投票済み" in out
    row = log_rows(rw)[RID]
    assert row["placed"] is True and row["decision"] == "bet" and row["stake"] == stake
    assert {r["odds"] for r in betslog.read_day(rw.data_dir, "odds_t5", D)} != {1.0}


def test_race_uses_page_weather_and_exhibition_in_features(rw, capsys, prob_spy):
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    t = prob_spy["table"].to_pylist()
    assert [r["race_id"] for r in t] == [RID] * 6
    assert [r["boat"] for r in t] == [1, 2, 3, 4, 5, 6]
    assert [r["exhibition_time"] for r in t] == [6.70, 6.81, 6.75, 6.77, 6.90, 6.66]
    assert [r["exhibition_course"] for r in t] == [2, 1, 3, 5, 4, 6]
    assert [r["tilt"] for r in t] == [-0.5, 0.0, 0.5, 1.0, 1.5, 3.0]
    assert [r["parts_changed"] for r in t] == [0, 1, 1, 0, 0, 1]
    assert {r["wind_dir"] for r in t} == {features.WIND_CODES["西"]}
    assert {r["wind_speed"] for r in t} == {3}
    assert {r["wave"] for r in t} == {7}
    assert {r["weather_src"] for r in t} == {"page"}
    assert {r["before_source"] for r in t} == {"page"}


# ---------------------------------------------------------------- --settle（W5）

SETTLE_NOW = now_at(D + dt.timedelta(days=1), 9, 0)  # 翌日の朝（既定の精算日は D）


def settle_tables(date: dt.date, spec: dict[tuple[str, int], dict]) -> dict[str, list[dict]]:
    """(jcd, rno) → {"canceled", "results": {艇: (finish, status)}, "win": {艇: 払戻}} から
    parse の 4 テーブル（entries は空）。"""
    races, results, payouts = [], [], []
    for (jcd, rno), s in spec.items():
        rid = f"{date:%Y%m%d}{jcd}{rno:02d}"
        races.append(
            {"race_id": rid, "date": date, "jcd": jcd, "rno": rno, "canceled": s.get("canceled")}
        )
        for b, (fin, st) in s.get("results", {}).items():
            results.append({"race_id": rid, "boat": b, "finish": fin, "status": st})
        for b, pay in s.get("win", {}).items():
            payouts.append({"race_id": rid, "bet_type": "win", "combo": str(b), "payout_yen": pay})
    return {"races": races, "entries": [], "results": results, "payouts": payouts}


def finishes(*order: int, **status: str) -> dict[int, tuple]:
    """order の順に 1 着・2 着…、status で艇ごとに K/F/L/S（着なし）。"""
    out = {b: (i + 1, None) for i, b in enumerate(order)}
    for k, st in status.items():
        out[int(k[1:])] = (None, st)
    return out


def place_final_odds(cfg, date: dt.date, odds: dict[tuple[str, int], float]) -> None:
    rows = [
        {
            "race_id": f"{date:%Y%m%d}{jcd}{rno:02d}",
            "boat": b,
            "snapshot": "final",
            "odds": o,
            "fetched_at": now_at(date, 23),
        }
        for (jcd, rno, b), o in odds.items()
    ]
    parse.write_tables(
        cfg.data_dir, date, {"odds_win": rows}, {}, {"odds_win": pageparse.SCHEMAS["odds_win"]}
    )


def settle(cfg, capsys, **kw) -> tuple[int, str]:
    capsys.readouterr()
    kw.setdefault("now", SETTLE_NOW)
    code = today.run_settle(cfg, **kw)
    return code, capsys.readouterr().out


SETTLE_SPEC = {
    ("04", 1): {"canceled": False, "results": finishes(2, 1, 3, 4, 5, 6), "win": {2: 350}},
    ("04", 2): {"canceled": False, "results": finishes(1, 2, 3, 4, 5, 6), "win": {1: 150}},
    ("20", 1): {"canceled": False, "results": finishes(1, 2, 3, 5, 6, b4="K"), "win": {1: 210}},
    ("20", 2): {"canceled": False, "results": finishes(1, 2, 3, 4, 5, 6), "win": {1: 120}},
}


def settle_log(cfg) -> None:
    """D の bets_log（買い 3・見送り 1）と odds_t5。"""
    write_log(
        cfg,
        [
            # 的中（推奨 200・投票 300）
            log_row(
                D,
                "04",
                1,
                boat=2,
                stake=200,
                odds_at_bet=4.0,
                p_final=0.30,
                placed=True,
                placed_stake_yen=300,
                placed_at=NOON,
            ),
            # 外れ（推奨 100・投票せず）
            log_row(
                D,
                "04",
                2,
                boat=3,
                stake=100,
                odds_at_bet=5.0,
                p_final=0.25,
                placed=False,
                placed_stake_yen=0,
                placed_at=NOON,
            ),
            # 欠場 K で返還（推奨 100・未記録）
            log_row(D, "20", 1, boat=4, stake=100, odds_at_bet=10.0, p_final=0.12),
            log_row(D, "20", 2, decision="skip"),
        ],
    )
    t5 = [
        {
            "race_id": f"20260115{j}{r:02d}",
            "boat": b,
            "snapshot": "T-5",
            "odds": o,
            "fetched_at": now_at(D, 10, 25),
        }
        for (j, r, b), o in {
            ("04", 1, 1): 2.0,
            ("04", 1, 2): 4.0,
            ("04", 2, 3): 5.0,
            ("20", 1, 4): 10.0,
            ("20", 2, 1): 1.5,
        }.items()
    ]
    betslog.write_day(cfg.data_dir, "odds_t5", D, t5)


FINAL_ODDS = {
    ("04", 1, 1): 2.2,
    ("04", 1, 2): 3.5,
    ("04", 2, 3): 6.0,
    ("20", 1, 4): 8.0,
    ("20", 2, 1): 1.5,
}


def test_settle_downloads_and_parses_target_day(
    tmp_path, monkeypatch, no_download, no_page_fetch, capsys
):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    parse_calls: list[tuple] = []

    def parse_spy(cfg_, start=None, end=None, **kw):
        parse_calls.append((start, end, kw))
        return 0

    monkeypatch.setattr(parse, "run_parse", parse_spy)
    session, clock, sleep = object(), (lambda: 0.0), (lambda s: None)
    # 既定の精算日は前日（now の日本時間の日付 − 1）
    code, out = settle(cfg, capsys, session=session, clock=clock, sleep=sleep)
    assert code == 0, out
    assert len(no_download.calls) == 1
    args, kwargs = no_download.calls[0]
    assert args == (cfg, D, D)
    assert kwargs["today"] == D + dt.timedelta(days=1)
    assert kwargs["pace_edges"] is True
    assert kwargs.get("force", False) is False
    assert kwargs["session"] is session
    assert kwargs["clock"] is clock
    assert kwargs["sleep"] is sleep
    assert parse_calls == [(D, D, {})]
    assert no_page_fetch == []  # オッズ・直前情報ページは取りに行かない

    # --date でも同じ（2 日後に前々日を精算）
    no_download.calls.clear()
    parse_calls.clear()
    code, _ = settle(cfg, capsys, date=D, now=now_at(D + dt.timedelta(days=2), 9))
    assert code == 0
    assert no_download.calls[0][0] == (cfg, D, D)
    assert no_download.calls[0][1]["pace_edges"] is True
    assert parse_calls == [(D, D, {})]


def test_settle_updates_log_and_prints_summary(tmp_path, no_download, no_page_fetch, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    place_final_odds(cfg, D, FINAL_ODDS)
    code, out = settle(cfg, capsys)
    assert code == 0, out
    rows = log_rows(cfg)
    hit, lose, refund, skip = (
        rows["202601150401"],
        rows["202601150402"],
        rows["202601152001"],
        rows["202601152002"],
    )
    assert (hit["result"], hit["payout_yen"], hit["placed_payout_yen"]) == ("hit", 700, 1050)
    assert (hit["finish"], hit["win_payout_per100"], hit["final_odds"]) == (1, 350, 3.5)
    assert hit["race_canceled"] is False and hit["status"] is None
    assert hit["settled_at"] == SETTLE_NOW and hit["unsettled_reason"] is None
    assert (lose["result"], lose["payout_yen"], lose["placed_payout_yen"]) == ("lose", 0, 0)
    assert (lose["finish"], lose["win_payout_per100"], lose["final_odds"]) == (3, None, 6.0)
    assert (refund["result"], refund["payout_yen"], refund["placed_payout_yen"]) == (
        "refund",
        100,
        None,
    )
    assert refund["status"] == "K" and refund["final_odds"] == 8.0
    assert skip["result"] is None and skip["settled_at"] is None  # 見送りは変えない

    # 推奨：賭け金 400・払戻 800、実購入（placed=True の 1 件）：300・1050
    assert "買い 3 件（精算 3 / 未精算 0）/ 見送り 1 件 / 的中 1・外れ 1・返還 1" in out
    assert "推奨額ベース：賭け金 400 円 / 払戻 800 円 / 収支 +400 円 / 回収率 2.000" in out
    assert "実購入ベース（1 件）：賭け金 300 円 / 払戻 1,050 円 / 収支 +750 円" in out
    assert "投票の未記録 1 件" in out
    # T-5 − 確定：0.5, -1.0, 2.0 → 平均 0.50・中央値 0.50、変化率 -12.5%, +20%, -20% → -12.5%
    # EV：0.30×3.5=1.05, 0.25×6=1.5, 0.12×8=0.96 → 2/3
    assert "（3 件、確定オッズなし 0 件）：平均 0.50 / 中央値 0.50" in out
    assert "変化率（確定 ÷ T-5 − 1）の中央値 -12.5%" in out
    assert "保つ割合 66.7%" in out
    # 全艇：+10%, -12.5%, +20%, -20%, 0% → +0.0%
    assert "全艇（5 艇、確定オッズなし 0 艇）：変化率の中央値 +0.0%" in out
    assert "boatev odds" not in out

    # --record を settle の後に実行したときの払戻の再計算が settle と同じ値になる
    next_day = SETTLE_NOW
    assert today.run_record(cfg, "04", 1, 300, date=D, now=next_day) == 0
    assert log_rows(cfg)["202601150401"]["placed_payout_yen"] == 1050
    assert today.run_record(cfg, "20", 1, 200, date=D, now=next_day) == 0
    after_record = log_rows(cfg)["202601152001"]["placed_payout_yen"]
    capsys.readouterr()
    code, _ = settle(cfg, capsys)  # settle をやり直しても同じ値
    assert code == 0
    assert log_rows(cfg)["202601152001"]["placed_payout_yen"] == after_record == 200
    assert log_rows(cfg)["202601150401"]["placed_payout_yen"] == 1050


def test_settle_and_record_tokubarai_other_boat_pays_70(
    tmp_path, no_download, no_page_fetch, capsys
):
    cfg = make_cfg(tmp_path)
    write_log(
        cfg,
        [
            # 特払いのレースの 1 着でない艇（投票 500）
            log_row(
                D, "04", 1, boat=1, stake=300, placed=True, placed_stake_yen=500, placed_at=NOON
            ),
            # 特払いのレースの 1 着艇
            log_row(D, "04", 2, boat=4, stake=200),
        ],
    )
    # 単勝特払い：4 号艇 1 着、払戻 70 円（艇によらず）
    spec = {
        ("04", 1): {"canceled": False, "results": finishes(4, 1, 2, 3, 5, 6), "win": {4: 70}},
        ("04", 2): {"canceled": False, "results": finishes(4, 1, 2, 3, 5, 6), "win": {4: 70}},
    }
    place_tables(cfg, D, settle_tables(D, spec))
    code, out = settle(cfg, capsys)
    assert code == 0, out
    rows = log_rows(cfg)
    other, win = rows["202601150401"], rows["202601150402"]
    assert (other["result"], other["finish"], other["win_payout_per100"]) == ("lose", 2, 70)
    assert (other["payout_yen"], other["placed_payout_yen"]) == (210, 350)
    assert other["unsettled_reason"] is None
    assert (win["result"], win["win_payout_per100"], win["payout_yen"]) == ("hit", 70, 140)

    # 購入額を記録し直すと 70 円/100 で計算し直す
    assert today.run_record(cfg, "04", 1, 200, date=D, now=SETTLE_NOW) == 0
    assert log_rows(cfg)["202601150401"]["placed_payout_yen"] == 200 * 70 // 100
    assert today.run_record(cfg, "04", 2, 300, date=D, now=SETTLE_NOW) == 0
    assert log_rows(cfg)["202601150402"]["placed_payout_yen"] == 300 * 70 // 100


def test_settle_missing_results_keeps_unsettled_exit_1_then_rerun(
    tmp_path, no_download, no_page_fetch, capsys
):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    # K がまだ：races（B 由来、canceled は null）だけで results・payouts が無い
    no_k = {k: {"canceled": None} for k in SETTLE_SPEC}
    place_tables(cfg, D, settle_tables(D, no_k))
    code, out = settle(cfg, capsys)
    assert code == 1
    rows = log_rows(cfg)
    for rid in ("202601150401", "202601150402", "202601152001"):
        assert rows[rid]["result"] is None
        assert rows[rid]["unsettled_reason"] == "no_results"
        assert rows[rid]["payout_yen"] is None and rows[rid]["settled_at"] is None
    assert "未精算 3 件（no_results 3 件）" in out
    assert "--settle --date 2026-01-15" in out
    # 未精算は損失扱いのまま（--status の当日の損益）
    ms = betslog.month_status(betslog.read_all(cfg.data_dir, "bets_log"), BettingRules(), D)
    assert ms.today_pnl_yen == -400 and ms.today_unsettled_bets == 3

    # K が入った後に再実行すると精算できる
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    code, out = settle(cfg, capsys)
    assert code == 0, out
    rows = log_rows(cfg)
    assert [rows[r]["result"] for r in ("202601150401", "202601150402", "202601152001")] == [
        "hit",
        "lose",
        "refund",
    ]
    assert all(r["unsettled_reason"] is None for r in rows.values())


def test_settle_no_winner_keeps_unsettled(tmp_path, no_download, no_page_fetch, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    spec = dict(SETTLE_SPEC)
    # 結果はあるが 1 着の艇が無い（不成立など、中止でもない）
    spec[("04", 1)] = {"canceled": False, "results": {b: (None, "S") for b in range(1, 7)}}
    place_tables(cfg, D, settle_tables(D, spec))
    code, out = settle(cfg, capsys)
    assert code == 1
    rows = log_rows(cfg)
    assert rows["202601150401"]["unsettled_reason"] == "no_winner"
    assert rows["202601150401"]["result"] is None
    assert rows["202601150402"]["result"] == "lose"  # 他のレースは精算する
    assert "未精算 1 件（no_winner 1 件）" in out


def test_settle_without_final_odds_prints_commands(tmp_path, no_download, no_page_fetch, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    code, out = settle(cfg, capsys)
    assert code == 0, out
    rows = log_rows(cfg)
    assert all(r["final_odds"] is None for r in rows.values())
    assert rows["202601150401"]["result"] == "hit"
    assert "（0 件、確定オッズなし 3 件）" in out
    assert "boatev odds --from 2026-01-15 --to 2026-01-15" in out
    assert "boatev pageparse --from 2026-01-15 --to 2026-01-15" in out
    assert "boatev today --settle --date 2026-01-15" in out
    assert no_page_fetch == []


def test_settle_rejects_today_or_future(tmp_path, no_download, no_page_fetch, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    before = log_bytes(cfg)
    for day in (D, D + dt.timedelta(days=1)):
        code, out = settle(cfg, capsys, date=day, now=now_at(D, 23, 59))
        assert code == 2, day
        assert "当日中の結果は取り込まない" in out
    assert no_download.calls == []
    assert log_bytes(cfg) == before


def test_settle_does_not_touch_other_days(tmp_path, no_download, no_page_fetch, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    prev = D - dt.timedelta(days=1)
    write_log(cfg, [log_row(prev, "04", 1, boat=1, stake=100)])  # 前日の未精算
    place_tables(cfg, prev, settle_tables(prev, {("04", 1): SETTLE_SPEC[("04", 2)]}))
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    prev_bytes = log_bytes(cfg, prev)
    t5_bytes = betslog.day_path(cfg.data_dir, "odds_t5", D).read_bytes()
    code, out = settle(cfg, capsys)
    assert code == 0, out
    assert log_bytes(cfg, prev) == prev_bytes
    assert betslog.day_path(cfg.data_dir, "odds_t5", D).read_bytes() == t5_bytes
    assert log_rows(cfg, prev)["202601140401"]["result"] is None
    assert betslog.list_days(cfg.data_dir, "bets_log") == [prev, D]


def test_settle_without_log_rows_does_nothing(tmp_path, no_download, capsys):
    cfg = make_cfg(tmp_path)
    code, out = settle(cfg, capsys)
    assert code == 0
    assert "判定は bets_log に無い" in out
    assert no_download.calls == []
    assert betslog.list_days(cfg.data_dir, "bets_log") == []


@pytest.mark.parametrize("dl_code", [130, 2])
def test_settle_propagates_download_interrupt(tmp_path, monkeypatch, capsys, dl_code):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    spy = DownloadSpy(dl_code)
    monkeypatch.setattr(download, "run_download", spy)
    parse_calls: list = []
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: parse_calls.append(a) or 0)
    before = log_bytes(cfg)
    code, _ = settle(cfg, capsys)
    assert code == dl_code
    assert parse_calls == []
    assert log_bytes(cfg) == before


def test_settle_interrupt_during_parse_and_ctrl_c(tmp_path, monkeypatch, no_download, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    before = log_bytes(cfg)
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: parse.EXIT_INTERRUPTED)
    code, _ = settle(cfg, capsys)
    assert code == 130
    assert log_bytes(cfg) == before

    def raise_ctrl_c(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(parse, "run_parse", raise_ctrl_c)
    code, out = settle(cfg, capsys)
    assert code == 130
    assert "再実行" in out
    assert log_bytes(cfg) == before


def test_settle_lock_busy_does_not_write(tmp_path, no_download, capsys):
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    before = log_bytes(cfg)
    with betslog.log_lock(cfg.data_dir):
        code, out = settle(cfg, capsys)
    assert code == 1
    assert "書いていない" in out
    assert log_bytes(cfg) == before


# ---------------------------------------------------------------- W6：申し送り（W3・W5）


def test_record_accepts_datetime_as_date(tmp_path, capsys):
    """--date に datetime が来ても date として扱う（run_settle と同じ。W3 の申し送り）。"""
    cfg = make_cfg(tmp_path)
    write_log(cfg, [log_row(D, "04", 5, stake=300)])
    code = today.run_record(
        cfg, "04", 5, 300, date=dt.datetime(2026, 1, 15, 23, 59), now=SETTLE_NOW
    )
    assert code == 0, capsys.readouterr().out
    row = log_rows(cfg)["202601150405"]
    assert row["placed"] is True and row["placed_stake_yen"] == 300
    code = today.run_record(cfg, "04", 5, 300, date="2026-01-15", now=SETTLE_NOW)
    assert code == 2


def test_status_shows_past_unsettled_in_month(tmp_path, capsys):
    """当月の過去日（今日より前）の未精算の買いは件数と日付を出す（settle の飛ばしに気付く）。"""
    cfg = make_cfg(tmp_path)
    d10, d12 = dt.date(2026, 1, 10), dt.date(2026, 1, 12)
    write_log(
        cfg,
        [
            log_row(d10, "04", 1, stake=100),  # 未精算
            log_row(d10, "04", 2, stake=100, result="lose", payout_yen=0),
            log_row(d12, "04", 1, stake=100, unsettled_reason="no_results"),  # 未精算
            log_row(d12, "04", 2, stake=100),  # 未精算
            log_row(d12, "04", 3, decision="skip"),  # 見送りは数えない
            log_row(D, "04", 1, stake=100),  # 当日の未精算は別の行に出る
            log_row(dt.date(2025, 12, 28), "20", 1, stake=400),  # 前月の未精算
        ],
    )
    code, out = status(cfg, capsys)
    assert code == 0
    assert "当月の過去日の未精算 3 件（2026-01-10・2026-01-12）" in out
    assert "boatev today --settle --date" in out
    assert "前月以前の未精算 1 件" in out
    assert "未精算 1 件は損失扱い" in out  # 当日
    ms = betslog.month_status(
        betslog.read_all(cfg.data_dir, "bets_log"), BettingRules.from_config(cfg), D
    )
    assert ms.past_unsettled_bets == 3
    assert ms.past_unsettled_dates == (d10, d12)

    # 精算済みだけなら出ない
    write_log(
        cfg,
        [
            log_row(d10, "04", 1, stake=100, result="hit", payout_yen=400),
            log_row(d10, "04", 2, stake=100, result="lose", payout_yen=0),
            log_row(d12, "04", 1, stake=100, result="refund", payout_yen=100),
            log_row(d12, "04", 2, stake=100, result="lose", payout_yen=0),
            log_row(d12, "04", 3, decision="skip"),
        ],
    )
    code, out = status(cfg, capsys)
    assert code == 0 and "当月の過去日の未精算" not in out


def test_settle_continues_after_download_errors(tmp_path, monkeypatch, capsys):
    """取得が終了 1（一部エラー）でも警告して、取得済みの成績で精算を続ける。"""
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    place_final_odds(cfg, D, FINAL_ODDS)
    spy = DownloadSpy(download.EXIT_ERRORS)
    monkeypatch.setattr(download, "run_download", spy)
    parse_calls: list = []
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: parse_calls.append(a[1:]) or 0)
    code, out = settle(cfg, capsys)
    assert code == 0, out
    assert len(spy.calls) == 1 and parse_calls == [(D, D)]
    assert "警告：取得にエラーがあった" in out
    rows = log_rows(cfg)
    assert rows["202601150401"]["result"] == "hit"
    assert rows["202601150402"]["result"] == "lose"
    assert rows["202601152001"]["result"] == "refund"


def test_settle_continues_after_parse_errors(tmp_path, monkeypatch, no_download, capsys):
    """parse がエラー（終了 1）でも警告して、読めた成績で精算を続ける。"""
    cfg = make_cfg(tmp_path)
    settle_log(cfg)
    place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
    place_final_odds(cfg, D, FINAL_ODDS)
    monkeypatch.setattr(parse, "run_parse", lambda *a, **k: parse.EXIT_ERRORS)
    code, out = settle(cfg, capsys)
    assert code == 0, out
    assert "警告：parse にエラーがあった" in out
    rows = log_rows(cfg)
    assert rows["202601150401"]["result"] == "hit"
    assert rows["202601152001"]["result"] == "refund"
    assert "買い 3 件（精算 3 / 未精算 0）" in out


FIX_K = Path(__file__).resolve().parent / "fixtures" / "parse" / "K260115.TXT"


def test_settle_e2e_with_synthetic_b_k_through_parse(tmp_path, no_download, no_page_fetch, capsys):
    """合成 B/K（架空杯）の TXT を実際の run_parse に通して精算する（7-Zip・実データ不要）。

    K の前（B だけ）は races.canceled が null で、買いは全部 no_results の未精算・終了 1。
    K を置いて再実行すると、的中・外れ・欠場（K/L）の返還・中止（成績行なし）の返還が決まる。
    """
    cfg = make_cfg(tmp_path)
    place_b(cfg)
    bets = {  # (jcd, rno) → 買った艇
        ("04", 1): 4,  # 1 着 → 的中（単勝 110）
        ("04", 2): 1,  # 2 着 → 外れ
        ("04", 4): 6,  # 欠場 K → 返還
        ("04", 5): 1,  # 欠場 L → 返還
        ("04", 7): 3,  # S（失格）→ 外れ
        ("04", 8): 2,  # 中止（成績行なし）→ 返還
        ("20", 1): 1,  # 中止（全 R 中止の場）→ 返還
    }
    rows = [
        log_row(D, jcd, rno, boat=b, stake=200, placed=True, placed_stake_yen=300, placed_at=NOON)
        for (jcd, rno), b in bets.items()
    ]
    rows.append(log_row(D, "04", 9, decision="skip"))
    write_log(cfg, rows)

    # K がまだ無い：B だけを parse → canceled は null、results・payouts なし
    code, out = settle(cfg, capsys)
    assert code == 1, out
    races = {r["race_id"]: r for r in read_processed(cfg.data_dir, "races").to_pylist()}
    assert {races[f"20260115{j}{r:02d}"]["canceled"] for j, r in bets} == {None}
    assert read_processed(cfg.data_dir, "results").num_rows == 0
    after = log_rows(cfg)
    assert {after[f"20260115{j}{r:02d}"]["unsettled_reason"] for j, r in bets} == {"no_results"}
    assert {after[f"20260115{j}{r:02d}"]["result"] for j, r in bets} == {None}
    assert "未精算 7 件（no_results 7 件）" in out

    # K を置いて再実行
    k_dest = Path(cfg.data_dir) / "raw" / "K" / f"{D:%Y%m}" / f"K{D:%y%m%d}.TXT"
    k_dest.parent.mkdir(parents=True, exist_ok=True)
    k_dest.write_bytes(FIX_K.read_bytes())
    code, out = settle(cfg, capsys)
    assert code == 0, out
    races = {r["race_id"]: r for r in read_processed(cfg.data_dir, "races").to_pylist()}
    results = read_processed(cfg.data_dir, "results").to_pylist()
    assert races["202601150408"]["canceled"] is True
    assert races["202601152001"]["canceled"] is True
    assert races["202601150401"]["canceled"] is False
    assert not [r for r in results if r["race_id"] in ("202601150408", "202601152001")]

    got = log_rows(cfg)
    view = {
        rid[8:]: (
            r["result"],
            r["status"],
            r["race_canceled"],
            r["finish"],
            r["win_payout_per100"],
            r["payout_yen"],
            r["placed_payout_yen"],
            r["unsettled_reason"],
        )
        for rid, r in got.items()
        if r["decision"] == "bet"
    }
    assert view == {
        "0401": ("hit", None, False, 1, 110, 220, 330, None),
        "0402": ("lose", None, False, 2, None, 0, 0, None),
        "0404": ("refund", "K", False, None, None, 200, 300, None),
        "0405": ("refund", "L", False, None, None, 200, 300, None),
        "0407": ("lose", "S", False, None, None, 0, 0, None),
        "0408": ("refund", None, True, None, None, 200, 300, None),
        "2001": ("refund", None, True, None, None, 200, 300, None),
    }
    skip = got["202601150409"]
    assert skip["result"] is None and skip["settled_at"] is None
    assert "買い 7 件（精算 7 / 未精算 0）/ 見送り 1 件 / 的中 1・外れ 2・返還 4" in out
    assert no_page_fetch == []


def test_race_rows_settled_by_settle_synthetic_chain(tmp_path, monkeypatch, no_download, capsys):
    """run_race が書いた行を run_settle がそのまま精算する（合成の通し、実サンプル不要）。

    合成 B と過去 K で --prepare → 04 場の 7 レースを本物の run_race（合成モデル・合成ページ）→
    --record → 翌日に合成 K の TXT を置き、本物の run_parse を通して --settle。
    翌日の予算は「月予算 + Σ(払戻 − 推奨額)」、月の推奨累計は Σ 推奨額。
    """
    cfg = race_cfg(tmp_path)
    place_b(cfg)
    place_history(cfg)
    assert run_prepare(cfg, now=now_at()) == 0, capsys.readouterr().out
    save_synth_models(cfg.models_dir)
    races = {r["race_id"]: r for r in day_inputs(cfg.data_dir, D)[1]}

    rnos = (1, 2, 3, 4, 5, 7, 8)  # 8R は K で中止
    for rno in rnos:
        rid = f"{D:%Y%m%d}04{rno:02d}"
        close_at = dt.datetime.combine(D, races[rid]["close_time"], tzinfo=today.JST)
        fc = FakeClock()
        session = PageSession(fc)
        code = today.run_race(
            cfg,
            "04",
            rno,
            now=close_at - dt.timedelta(minutes=7),
            session=session,
            clock=fc.monotonic,
            sleep=fc.sleep,
        )
        assert code == 0, capsys.readouterr().out
        assert len(session.calls) == 2
    before = log_rows(cfg)
    assert set(before) == {f"{D:%Y%m%d}04{r:02d}" for r in rnos}
    bets = [r for r in before.values() if r["decision"] == "bet"]
    assert bets and all(r["result"] is None for r in bets)

    # 1 本目は推奨額どおり買い、2 本目は買わなかった
    first = bets[0]
    assert today.run_record(cfg, "04", first["rno"], first["stake"], now=now_at(D, 20)) == 0
    if len(bets) > 1:
        assert today.run_record(cfg, "04", bets[1]["rno"], 0, now=now_at(D, 20)) == 0
    before = log_rows(cfg)

    # 翌日：K が公開された（合成の TXT）→ 本物の run_parse を通して精算
    k_dest = Path(cfg.data_dir) / "raw" / "K" / f"{D:%Y%m}" / f"K{D:%y%m%d}.TXT"
    k_dest.parent.mkdir(parents=True, exist_ok=True)
    k_dest.write_bytes(FIX_K.read_bytes())
    code, out = settle(cfg, capsys)
    assert code == 0, out
    after = log_rows(cfg)
    assert set(after) == set(before)
    settle_cols = {
        "status",
        "race_canceled",
        "finish",
        "win_payout_per100",
        "result",
        "payout_yen",
        "placed_payout_yen",
        "final_odds",
        "settled_at",
        "unsettled_reason",
    }
    results = {
        (r["race_id"], r["boat"]): r for r in read_processed(cfg.data_dir, "results").to_pylist()
    }
    for rid, row in after.items():
        old = before[rid]
        # race・record が書いた列はそのまま（精算の列だけが変わる）
        assert {k: v for k, v in row.items() if k not in settle_cols} == {
            k: v for k, v in old.items() if k not in settle_cols
        }, rid
        if row["decision"] == "skip":
            assert row["result"] is None and row["settled_at"] is None
            continue
        assert row["result"] in ("hit", "lose", "refund") and row["unsettled_reason"] is None
        res = results.get((rid, row["boat"]))
        if rid == "202601150408":  # 中止：成績行なし → 返還
            assert res is None and row["race_canceled"] is True
            assert row["result"] == "refund"
        else:
            assert row["finish"] == res["finish"] and row["status"] == res["status"]
        refund = row["stake"] if row["result"] == "refund" else 0
        hit = row["stake"] * (row["win_payout_per100"] or 0) // 100
        assert row["payout_yen"] == (hit if row["result"] == "hit" else refund)
        if row["placed"] is True:
            assert row["placed_stake_yen"] == row["stake"]
            assert row["placed_payout_yen"] == row["payout_yen"]

    rules = BettingRules.from_config(cfg)
    next_day = SETTLE_NOW.date()
    st = betslog.budget_state(betslog.read_all(cfg.data_dir, "bets_log"), rules, next_day)
    settled_bets = [r for r in after.values() if r["decision"] == "bet"]
    assert st.bankroll_yen == rules.effective_monthly_yen + sum(
        r["payout_yen"] - r["stake"] for r in settled_bets
    )
    assert st.monthly_spent_yen == sum(r["stake"] for r in settled_bets)
    assert st.daily_pnl_yen == 0 and not betting.is_daily_stopped(st, rules)
    assert {r["race_id"] for r in betslog.read_day(cfg.data_dir, "odds_t5", D)} == set(after)


# ---------------------------------------------------------------- データ未登録の場（s12）


def _with_unpublished_block(raw: bytes, kind: str, jcd: str) -> bytes:
    """合成の B・K の末尾（FINAL の前）に、公式の「データ未登録」の表示だけの場ブロックを足す。"""
    notice = (
        "この場のデータ更新は、いましばらくお待ちください。"
        if kind == "B"
        else "データは、この場の全レース終了後に登録されます。"
    )
    name = {"17": "宮島", "13": "尼崎"}[jcd]
    block = "\r\n".join(
        [
            f"{jcd}{kind}BGN",
            "",
            "",
            f"ボートレース{name[0]}　{name[1:]}",
            notice,
            "",
            "",
            f"{jcd}{kind}END",
            "",
        ]
    ).encode("cp932")
    final = f"FINAL{kind}".encode("ascii")
    assert raw.count(final) == 1
    head, tail = raw.split(final)
    return head + block + final + tail


def test_prepare_with_unpublished_venues_pins_current_behavior(
    tmp_path, no_download, no_page_fetch, capsys
):
    """今の挙動の固定（変えるかは要判断、s12 plan 仮決め 1）。未登録の場はその場を除いて終了 0、
    警告の行は最初に書き出した回だけ、2 回目の prepare は飛ばしで警告が出ない。"""
    cfg = prepared_world(tmp_path, days_before=(2, 3, 5, 10))
    place_b(cfg).write_bytes(_with_unpublished_block(FIX_B.read_bytes(), "B", "17"))
    k_raw = FIX_K.read_bytes().replace(b"2026/ 1/15", b"2026/ 1/14")
    assert k_raw != FIX_K.read_bytes()
    k_path = cfg.data_dir / "raw" / "K" / f"{YESTERDAY:%Y%m}" / f"K{YESTERDAY:%y%m%d}.TXT"
    k_path.parent.mkdir(parents=True, exist_ok=True)
    k_path.write_bytes(_with_unpublished_block(k_raw, "K", "13"))

    code, out = prepare(cfg, capsys)
    assert code == 0, out
    assert "警告：データ未登録の場（その場の行は作らない） B: 17 宮島" in out
    assert "警告：データ未登録の場（その場の行は作らない） K: 13 尼崎" in out
    assert "データ未登録の場 2 場日" in out
    # 前日の K は履歴に入る（「前日の成績 K がまだ無い」の警告は出ない）
    assert "まだ無い" not in out
    assert read_json(cfg)["history"]["last"] == YESTERDAY.isoformat()
    # 未登録の場のレースは当日の特徴量に入らない（他の場は通常どおり）
    got = pq.read_table(features_base_path(cfg.data_dir, D)).to_pylist()
    assert len(got) == 144
    assert {r["race_id"][8:10] for r in got} == set(JCDS)

    # 同じ raw・同じ now での 2 回目は parse が両日とも飛ばしで、警告は出ない
    code, out = prepare(cfg, capsys)
    assert code == 0, out
    assert out.count("飛ばし") >= 2
    assert "2026-01-14 B:なし K:TXT 飛ばし" in out and "2026-01-15 B:TXT K:なし 飛ばし" in out
    assert "データ未登録" not in out


# ---------------------------------------------------------------- 旧形式の日


def write_old_format_day(cfg, rows: list[dict], date: dt.date = D) -> Path:
    """candidate_boat の列が無い旧形式の bets_log のファイルを書く。"""
    old = pa.schema([f for f in betslog.SCHEMAS["bets_log"] if f.name != "candidate_boat"])
    t = pa.Table.from_pylist([{c: r[c] for c in old.names} for r in rows], schema=old)
    path = betslog.day_path(cfg.data_dir, "bets_log", date)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, path)
    return path


def test_race_on_old_format_day_keeps_old_rows(rw, capsys):
    old_row = log_row(D, "20", 1, stake=300)
    path = write_old_format_day(rw, [old_row])
    assert "candidate_boat" not in pq.read_schema(path).names
    code, out, _ = run_race(rw, capsys)
    assert code == 0, out
    rows = log_rows(rw)
    assert rows["202601152001"] == old_row  # candidate_boat None で他の値は同じ
    assert rows[RID]["decision"] == "bet"
    assert pq.read_schema(path).remove_metadata().equals(betslog.SCHEMAS["bets_log"])


def test_record_on_old_format_day(tmp_path, capsys):
    cfg = make_cfg(tmp_path)
    bought = log_row(D, "04", 5, stake=300)
    other = log_row(D, "20", 1, decision="skip")
    path = write_old_format_day(cfg, [bought, other])
    code, _ = record(cfg, capsys, "04", 5, 300)
    assert code == 0
    rows = log_rows(cfg)
    assert rows["202601150405"] == {
        **bought,
        "placed": True,
        "placed_stake_yen": 300,
        "placed_at": NOON,
    }
    assert rows["202601152001"] == other
    assert pq.read_schema(path).remove_metadata().equals(betslog.SCHEMAS["bets_log"])


def test_settle_on_old_format_day_matches_new_format(tmp_path, no_download, no_page_fetch, capsys):
    results = {}
    for name, old in (("new", False), ("old", True)):
        cfg = make_cfg(tmp_path / name)
        settle_log(cfg)
        if old:
            path = write_old_format_day(cfg, betslog.read_day(cfg.data_dir, "bets_log", D))
            assert "candidate_boat" not in pq.read_schema(path).names
        place_tables(cfg, D, settle_tables(D, SETTLE_SPEC))
        place_final_odds(cfg, D, FINAL_ODDS)
        code, out = settle(cfg, capsys)
        day_path = betslog.day_path(cfg.data_dir, "bets_log", D)
        assert pq.read_schema(day_path).remove_metadata().equals(betslog.SCHEMAS["bets_log"])
        results[name] = (code, out, list(betslog.read_day(cfg.data_dir, "bets_log", D)))
    assert results["old"][0] == results["new"][0] == 0
    assert results["old"][1] == results["new"][1]
    assert results["old"][2] == results["new"][2]
    assert all(r["candidate_boat"] is None for r in results["old"][2])
