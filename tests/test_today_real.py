"""実サンプル（tests/fixtures/real/、git 管理外）での today の通し確認。無ければ skip する。

`prepare` → `race 03 1` → `record` → `settle --date 2026-12-08` を tmp_path の中だけで通す
（リポジトリの data/ には触れない。日付はどれもテスト期間 2025-07-01〜2026-06-30 の外）。
取得はモック：`run_download` は HTTP に出ず、置いてある LZH を解凍するだけ（download の
「取得済みなら解凍のみ」の段と同じ）、ページは保存済みの実ページのバイト列を偽のセッションで
返す（ネットワークに出ない）。LZH の解凍に 7-Zip を使う（無ければ skip）。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import shutil
from pathlib import Path

import pytest
from today_helpers import (
    FINAL_MARK,
    PRE_CLOSE_MARK,
    FakeClock,
    FakeResponse,
    PageSession,
    now_at,
    race_cfg,
    save_synth_models,
)

from boatev import betslog, closesched, download, pageparse, pages, parse, parse_pages, today
from boatev.lzh import extract_lzh, lzh_path

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "real"
D = dt.date(2026, 12, 8)
HISTORY_DAYS = (dt.date(2026, 12, 2), dt.date(2026, 12, 6))
JCD, RNO = "03", 1
RID = f"{D:%Y%m%d}{JCD}{RNO:02d}"


def _lzh_name(kind: str, date: dt.date) -> str:
    return f"{kind.lower()}{date:%y%m%d}.lzh"


def _page(kind: str) -> Path:
    return REAL / "pages" / kind / f"{D:%Y%m%d}" / f"{JCD}_{RNO:02d}.html"


def _need() -> None:
    files = [REAL / "lzh" / _lzh_name("B", D), REAL / "lzh" / _lzh_name("K", D)]
    files += [REAL / "lzh" / _lzh_name("K", d) for d in HISTORY_DAYS]
    files += [_page("beforeinfo"), _page("odds")]
    missing = [str(p.relative_to(ROOT)) for p in files if not p.is_file()]
    if missing:
        pytest.skip(f"実サンプルが無い: {', '.join(missing)}")


def _place_lzh(cfg, kind: str, date: dt.date) -> None:
    dest = lzh_path(cfg.data_dir, kind, date)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(REAL / "lzh" / dest.name, dest)


def _pre_close_odds(body: bytes) -> bytes:
    """締切時オッズのページの時点の表示だけを、締切前の実ページの形に置き換える。"""
    text = body.decode("utf-8")
    assert text.count(FINAL_MARK) == 1
    return text.replace(FINAL_MARK, PRE_CLOSE_MARK).encode("utf-8")


def test_real_sample_prepare_race_record_settle(tmp_path, monkeypatch, sevenzip_exe, capsys):
    _need()
    cfg = dataclasses.replace(race_cfg(tmp_path), sevenzip=sevenzip_exe)
    dl_calls: list[tuple] = []

    def no_download(cfg_, start, end, **kwargs):
        """取得しない。置いてある LZH（取得済みの扱い）を解凍するだけ（download の解凍の段）。"""
        dl_calls.append((start, end))
        d = start
        while d <= end:
            for kind in ("B", "K"):
                src = lzh_path(cfg_.data_dir, kind, d)
                if src.is_file():
                    extract_lzh(cfg_.sevenzip, src, src.parent)
            d += dt.timedelta(days=1)
        return download.EXIT_OK

    monkeypatch.setattr(download, "run_download", no_download)

    # 過去の K（長期の取得・parse 済みの状態）。K だけで履歴の窓に入る
    for d in HISTORY_DAYS:
        _place_lzh(cfg, "K", d)
    assert parse.run_parse(cfg, HISTORY_DAYS[0], HISTORY_DAYS[-1]) == parse.EXIT_OK
    save_synth_models(cfg.models_dir)

    # --prepare（当日の朝。K(D) はまだ無い）
    _place_lzh(cfg, "B", D)
    assert today.run_prepare(cfg, now=now_at(D, 8, 0)) == today.EXIT_OK, capsys.readouterr().out
    assert dl_calls == [(D - dt.timedelta(days=1), D)]
    assert today.prepared_json_path(cfg.data_dir, D).is_file()
    races = {r["race_id"]: r for r in parse.read_processed(cfg.data_dir, "races").to_pylist()}
    close = races[RID]["close_time"]
    assert close is not None

    # --race 03 1（締切 7 分前。ページは実サンプル、オッズは締切前の表記に）
    bodies = {
        "beforeinfo": _page("beforeinfo").read_bytes(),
        "odds": _pre_close_odds(_page("odds").read_bytes()),
    }
    # s27：実サンプルの直前情報ページの締切予定時刻の表では 1R が番組表より遅れている
    # （番組表 10:59 → 11:07）。autorun と同じく、番組表の 7 分前の 1 回目は「まだ早い」
    # （終了 4。直前情報だけ取って保存し、記録しない）、今の締切（変更後）の 7 分前の 2 回目で
    # 判定・記録する（2 回目の取得前の検査は 1 回目に保存したページの変更後の締切で行う）
    page_close = closesched.close_of(
        close,
        closesched.parse_close_schedule(parse_pages.decode_page(bodies["beforeinfo"]), D, JCD),
        RNO,
    )
    assert page_close is not None and page_close > close
    fc = FakeClock()
    session = PageSession(fc, handler=lambda url, kind, n: FakeResponse(url, content=bodies[kind]))
    early_now = dt.datetime.combine(D, close, tzinfo=today.JST) - dt.timedelta(minutes=7)
    capsys.readouterr()
    code = today.run_race(
        cfg, JCD, RNO, now=early_now, session=session, clock=fc.monotonic, sleep=fc.sleep
    )
    out = capsys.readouterr().out
    assert code == today.EXIT_TOO_EARLY, out
    assert betslog.read_day(cfg.data_dir, "bets_log", D) == []
    race_now = dt.datetime.combine(D, page_close, tzinfo=today.JST) - dt.timedelta(minutes=7)
    code = today.run_race(
        cfg, JCD, RNO, now=race_now, session=session, clock=fc.monotonic, sleep=fc.sleep
    )
    out = capsys.readouterr().out
    assert code == today.EXIT_OK, out
    assert session.urls == [
        pages.page_url(cfg.race_page_base, k, JCD, RNO, D)
        for k in ("beforeinfo", "beforeinfo", "odds")
    ]
    assert not pages.page_path(cfg.data_dir, "odds", JCD, RNO, D).exists()  # 長期の保存先に置かない
    (row,) = betslog.read_day(cfg.data_dir, "bets_log", D)
    assert row["race_id"] == RID
    assert row["close_time"] == page_close  # bets_log の締切は変更後の締切
    t5 = {r["boat"]: r["odds"] for r in betslog.read_day(cfg.data_dir, "odds_t5", D)}
    assert t5 and {r for r in t5.values()} != {None}
    # 合成モデル（固定シード）では買いになる。精算の経路を通すため見送りは失敗にする
    assert row["decision"] == "bet", out
    assert row["stake"] > 0 and row["odds_at_bet"] == t5[row["boat"]]

    # --record（推奨額どおり買った）。--date は date で渡す
    yen = row["stake"]
    code = today.run_record(cfg, JCD, RNO, yen, date=D, now=race_now + dt.timedelta(minutes=3))
    assert code == today.EXIT_OK, capsys.readouterr().out
    (row,) = betslog.read_day(cfg.data_dir, "bets_log", D)
    assert row["placed"] is (yen > 0) and row["placed_stake_yen"] == yen

    # 翌日：K(D) と、長期の取得が保存した確定オッズのページ（同じ実ページ）を pageparse に通す
    _place_lzh(cfg, "K", D)
    assert parse.run_parse(cfg, D, D) == parse.EXIT_OK
    for kind in ("beforeinfo", "odds"):
        dest = pages.page_path(cfg.data_dir, kind, JCD, RNO, D)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_page(kind), dest)
    assert pageparse.run_pageparse(cfg, D, D) == pageparse.EXIT_OK, capsys.readouterr().out
    finals = {
        r["boat"]: r["odds"]
        for r in parse.read_processed(cfg.data_dir, "odds_win").to_pylist()
        if r["race_id"] == RID and r["snapshot"] == "final"
    }
    assert finals == t5  # 同じページなので T-5 と確定が一致

    # --settle --date 2026-12-08
    capsys.readouterr()
    dl_calls.clear()
    code = today.run_settle(cfg, date=D, now=now_at(D + dt.timedelta(days=1), 9, 0))
    out = capsys.readouterr().out
    assert code == today.EXIT_OK, out
    assert dl_calls == [(D, D)]
    (row,) = betslog.read_day(cfg.data_dir, "bets_log", D)
    results = [
        r for r in parse.read_processed(cfg.data_dir, "results").to_pylist() if r["race_id"] == RID
    ]
    assert len(results) == 6
    boat_res = next(r for r in results if r["boat"] == row["boat"])
    if boat_res["finish"] == 1:
        expected = "hit"
    elif boat_res["status"] in ("K", "F", "L"):
        expected = "refund"
    else:
        expected = "lose"
    assert row["result"] == expected
    assert row["unsettled_reason"] is None and row["settled_at"] is not None
    assert row["finish"] == boat_res["finish"] and row["status"] == boat_res["status"]
    assert row["final_odds"] == row["odds_at_bet"] == t5[row["boat"]]
    if expected == "hit":
        assert row["payout_yen"] == row["stake"] * row["win_payout_per100"] // 100
        assert row["placed_payout_yen"] == row["payout_yen"]
    elif expected == "lose":
        assert row["payout_yen"] == row["placed_payout_yen"] == 0
    assert "買い 1 件（精算 1 / 未精算 0）" in out
    assert "平均 0.00 / 中央値 0.00" in out  # 買い目の艇：T-5 − 確定 = 0
    assert "変化率の中央値 +0.0%" in out  # 全艇：T-5 と確定が同じ
    assert "boatev odds" not in out  # 確定オッズがある
