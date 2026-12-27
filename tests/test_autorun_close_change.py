"""s27 autorun の締切の変更への追随（C8〜C12）の受入テスト。

基準は .claude/loop/s27-close-time-delay/plan.md の C8〜C12（2.4〜2.6）、名前は api.md。
偽の runner（`test_autorun` の World）が `today --race` のたびに合成の直前情報ページ（表つき、
`test_closesched.page`）を本判定の置き場（`today.today_page_path` の名前、取得時刻は子の開始
+ 3 秒）に保存し、台本の終了コードを返す。時計は偽物で、ネットワーク・本物の子は使わない。
日付は合成の当日 D（2026-01-15）に置き換え、時刻と場は 12/25・12/26 の実例（宮島・大村・三国）。

C10 は「変更前と同じ」を表す性質のテストで、今のコードでも緑になる。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections.abc import Callable
from pathlib import Path

import pytest
import test_autorun as ta
import test_closesched as tc
from today_helpers import D, log_row, now_at, snapshot_rows, write_log

from boatev import autorun, shadow, today
from boatev.config import load_config

try:
    from boatev import closesched
except ImportError:  # W1 の前
    closesched = None

hm = ta.hm
at = ta.at


# ---------------------------------------------------------------- 偽の子が保存するページ


@dataclasses.dataclass(frozen=True)
class Pg:
    """偽の子が保存する直前情報ページ。times は R → 'HH:MM'、day は当日のタブの表示。"""

    times: dict[int, str]
    day: str | None = None
    table: bool = True

    def body(self, jcd: str, rno: int) -> bytes:
        return tc.page(jcd=jcd, rno=rno, times=self.times, day=self.day, table=self.table)


Pages = Callable[
    [str, dt.datetime], "Pg | None"
]  # (場, 子の開始時刻) → ページ（None は保存しない）


def fixed(times: dict[int, str], day: str | None = None) -> Pages:
    pg = Pg(times, day)
    return lambda jcd, t: pg


def steps(*items: tuple[dt.datetime, Pg]) -> Pages:
    """時刻ごとに変わるページ（その時刻以降は次のページ）。"""

    def f(jcd: str, t: dt.datetime) -> Pg | None:
        cur = None
        for since, pg in items:
            if t >= since:
                cur = pg
        return cur

    return f


def save_page(w: ta.World, jcd: str, rno: int, fetched: dt.datetime, pg: Pg) -> Path:
    p = today.today_page_path(w.cfg.data_dir, "beforeinfo", jcd, rno, D, fetched)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(pg.body(jcd, rno))
    return p


def install(w: ta.World, pages: Pages | None, codes: Callable[[str, int], object] | None = None):
    """runner の台本を「--race ならページを保存してから台本の終了コード」に包む。

    codes が None なら World に入っていた台本（scene_world の台本など）をそのまま使う。
    """
    inner = w.runner.script
    counts: dict[str, int] = {}

    def script(call: ta.Call):
        if call.is_race and pages is not None:
            jcd, rno = call.argv[2], int(call.argv[3])
            pg = pages(jcd, call.start)
            if pg is not None:
                save_page(w, jcd, rno, call.start + dt.timedelta(seconds=3), pg)
        if codes is not None:
            n = counts.get(call.cmd, 0)
            counts[call.cmd] = n + 1
            return codes(call.cmd, n)
        return 0 if inner is None else inner(call)

    w.runner.script = script
    return w


def world(tmp_path: Path, races, pages: Pages | None, codes=None, **kw) -> ta.World:
    return install(ta.World(tmp_path, races=races, **kw), pages, ta.by_cmd(codes or {}))


def race_starts(w: ta.World) -> list[tuple[int, dt.datetime]]:
    return [(int(c.argv[3]), c.start) for c in w.runner.races()]


def outcomes(w: ta.World) -> dict[int, dict]:
    return {int(r["race_id"][-2:]): r for r in w.jsonl() if r["kind"] == "race_outcome"}


def change_lines(w: ta.World) -> list[str]:
    lines = [ta.strip_ts(ln) for ln in w.log_text.splitlines()]
    return [ln for ln in lines if ln.startswith("締切変更: ")]


def jsonl_of(w: ta.World, kind: str) -> list[dict]:
    return [r for r in w.jsonl() if r["kind"] == kind]


def rid(jcd: str, rno: int) -> str:
    return f"{D:%Y%m%d}{jcd}{rno:02d}"


def test_constants() -> None:
    assert autorun.MAX_CLOSE_DELAY == dt.timedelta(hours=3)
    assert autorun.MAX_RACE_ATTEMPTS == 12
    assert (autorun.CANCELLED, autorun.CLOSED, autorun.NOT_FOLLOWED) == (
        "cancelled",
        "closed",
        "not_followed",
    )
    assert autorun.OUTCOMES[-3:] == ("cancelled", "closed", "not_followed")
    assert autorun.OUTCOMES[:-3] == (
        "recorded",
        "existing",
        "not_exhibited",
        "failed",
        "missed",
        "before_start",
        "no_close_time",
        "unattempted",
    )


# ---------------------------------------------------------------- C8 締切の変更に追随する

MIYAJIMA = [("17", 6, hm(12, 26)), ("17", 7, hm(12, 55))]
MIYAJIMA_DELAYED = {6: "12:36", 7: "13:05"}  # 12/26 の 12:19 のページ


def test_miyajima_delay_found_on_first_attempt(tmp_path: Path) -> None:
    """宮島 12/26 型：6R の初回（12:19）で 6R 12:36・7R 13:05 と分かる。6R はまだ早い（終了 4）→
    新しい締切の 7 分前（12:29）に再試行して記録。未試行の 7R の初回は番組表の 7 分前（12:48）の
    まま（plan rev 4）で、まだ早い（終了 4）→ 新しい締切の 7 分前（12:58）に再試行して記録。"""
    codes = {"today --race 17 6": [4, 0], "today --race 17 7": [4, 0]}
    w = world(tmp_path, MIYAJIMA, fixed(MIYAJIMA_DELAYED), codes)
    assert w.run_day() == 0
    assert race_starts(w) == [(6, at(12, 19)), (6, at(12, 29)), (7, at(12, 48)), (7, at(12, 58))]
    assert w.anomaly_lines() == []  # 締切の変更は異常ではない
    lines = change_lines(w)
    assert len(lines) == 2
    assert any(rid("17", 6) in ln and "12:26 → 12:36" in ln for ln in lines)
    assert any(rid("17", 7) in ln and "12:55 → 13:05" in ln for ln in lines)
    got = sorted(
        (
            {k: r[k] for k in ("race_id", "programmed", "from", "to", "source")}
            for r in jsonl_of(w, "close_change")
        ),
        key=lambda r: r["race_id"],
    )
    assert got == [
        {
            "race_id": rid("17", 6),
            "programmed": "12:26",
            "from": "12:26",
            "to": "12:36",
            "source": "17_06_121903.html",
        },
        {
            "race_id": rid("17", 7),
            "programmed": "12:55",
            "from": "12:55",
            "to": "13:05",
            "source": "17_06_121903.html",
        },
    ]
    out = outcomes(w)
    assert (out[6]["outcome"], out[6]["attempts"], out[6]["close"]) == ("recorded", 2, "12:36")
    assert out[6]["programmed"] == "12:26"
    assert (out[7]["outcome"], out[7]["attempts"], out[7]["close"]) == ("recorded", 2, "13:05")
    assert out[7]["programmed"] == "12:55"


def test_omura_one_hour_delay_moves_all_races(tmp_path: Path) -> None:
    """大村 12/26 型：1R の初回（15:10）で 1R 16:16・2R 16:38・3R 17:00（約 1 時間の遅れ）。
    未試行の 2R・3R の初回は番組表の 7 分前（15:34・16:19）のまま（plan rev 4）で、そのページで
    まだ早い（終了 4）→ 新しい締切の 7 分前（16:31・16:53）に再試行して記録。"""
    races = [("24", 1, hm(15, 17)), ("24", 2, hm(15, 41)), ("24", 3, hm(16, 26))]
    pages = fixed({1: "16:16", 2: "16:38", 3: "17:00"})
    codes = {f"today --race 24 {r}": [4, 0] for r in (1, 2, 3)}
    w = world(tmp_path, races, pages, codes)
    assert w.run_day() == 0
    assert race_starts(w) == [
        (1, at(15, 10)),
        (2, at(15, 34)),
        (1, at(16, 9)),
        (3, at(16, 19)),
        (2, at(16, 31)),
        (3, at(16, 53)),
    ]
    assert w.anomaly_lines() == []
    assert {r: o["close"] for r, o in outcomes(w).items()} == {1: "16:16", 2: "16:38", 3: "17:00"}


@pytest.mark.parametrize(
    ("later", "close7", "codes7", "starts7"),
    [
        # 遅れが縮む：7R の初回（番組表の 7 分前 12:48）はまだ早い（終了 4）→ 13:05 の 7 分前
        ("13:05", "13:05", [4, 0], [at(12, 48), at(12, 58)]),
        # 番組表より前の時刻 → 番組表に戻す（それより前には出さない）：初回 12:48 で記録
        ("12:50", "12:55", [0], [at(12, 48)]),
    ],
)
def test_delay_shrinks(tmp_path: Path, later: str, close7: str, codes7, starts7) -> None:
    pages = steps(
        (at(0, 0), Pg({6: "12:36", 7: "13:15"})),
        (at(12, 25), Pg({6: "12:36", 7: later})),
    )
    codes = {"today --race 17 6": [4, 0], "today --race 17 7": codes7}
    w = world(tmp_path, MIYAJIMA, pages, codes)
    assert w.run_day() == 0
    assert race_starts(w) == [(6, at(12, 19)), (6, at(12, 29))] + [(7, s) for s in starts7]
    sevens = [
        (r["from"], r["to"]) for r in jsonl_of(w, "close_change") if r["race_id"].endswith("07")
    ]
    assert sevens == [("12:55", "13:15"), ("13:15", close7)]
    assert outcomes(w)[7]["close"] == close7


def test_delay_found_after_not_exhibited_attempt(tmp_path: Path) -> None:
    """展示前（終了 3）の 2 回目で遅れ（12:36）が分かる：試行済みは max(前の試行 + 60 秒,
    新しい締切 − 7 分) に次の試行、新しい締切 − 3 分まで展示前の再試行を続ける。"""
    pages = steps((at(0, 0), Pg({6: "12:26"})), (at(12, 20), Pg({6: "12:36"})))
    w = world(tmp_path, MIYAJIMA[:1], pages, {"today --race 17 6": [3] * 20})
    assert w.run_day() == 1
    starts = [s for _, s in race_starts(w)]
    assert starts == [at(12, 19), at(12, 20)] + [at(12, m) for m in range(29, 34)]
    (line,) = w.anomaly_lines()
    assert "展示前" in line
    out = outcomes(w)[6]
    assert (out["outcome"], out["attempts"], out["close"]) == ("not_exhibited", 7, "12:36")


def test_restart_applies_known_changes_from_saved_pages(tmp_path: Path) -> None:
    """途中で再起動（12:25）：保存ページの既知の変更を起動時に当てる。番組表では 6R（12:26）は
    起動前に締切だが、今の締切 12:36 なので試行する。記録済みの 5R は締切済みの表示でも記録済み。
    この起動では未試行なので初回は番組表の 7 分前（6R 12:19 → 起動直後の 12:25、7R 12:48）の
    まま（plan rev 4）。どちらもまだ早い（終了 4）→ 新しい締切の 7 分前に再試行して記録。"""
    races = [("17", 5, hm(12, 1)), *MIYAJIMA]
    table = {5: "12:03", **MIYAJIMA_DELAYED}
    codes = {"today --race 17 6": [4, 0], "today --race 17 7": [4, 0]}
    w = world(tmp_path, races, fixed(table), codes, start=(12, 25))
    write_log(w.cfg, [log_row(D, "17", 5)])
    save_page(w, "17", 6, at(12, 19, 3), Pg(table))  # 再起動の前の 6R の試行
    assert w.run_day() == 0
    assert race_starts(w) == [(6, at(12, 25)), (6, at(12, 29)), (7, at(12, 48)), (7, at(12, 58))]
    assert w.anomaly_lines() == []  # 「起動前に締切」にしない
    out = outcomes(w)
    assert out[5]["outcome"] == "existing"
    assert (out[6]["outcome"], out[6]["close"]) == ("recorded", "12:36")
    assert (out[7]["outcome"], out[7]["close"]) == ("recorded", "13:05")
    assert any("12:26 → 12:36" in ln for ln in change_lines(w))


# ---------------------------------------------------------------- C9 打ち切り

MIKUNI = [("10", 1, hm(8, 47)), ("10", 2, hm(9, 13)), ("10", 3, hm(9, 39))]
MIKUNI_TIMES = {1: "08:47", 2: "09:13", 3: "09:39"}


@pytest.mark.parametrize("label", ["順延", "中止"])
@pytest.mark.parametrize("code2", [3, 0])
def test_venue_postponed_cancels_rest(tmp_path: Path, label: str, code2: int) -> None:
    """三国 12/26 型：当日のタブが「順延」「中止」になったら、その場のまだ結末の無いレースは
    試行しない（cancelled）。今試行したレースにも当てるが、終了 0 なら記録が優先。"""
    pages = steps(
        (at(0, 0), Pg(MIKUNI_TIMES, day="３日目")), (at(9, 0), Pg(MIKUNI_TIMES, day=label))
    )
    w = world(tmp_path, MIKUNI, pages, {"today --race 10 2": [code2]})
    assert w.run_day() == 1
    assert race_starts(w) == [(1, at(8, 40)), (2, at(9, 6))]
    out = outcomes(w)
    assert out[1]["outcome"] == "recorded"
    assert out[2]["outcome"] == ("cancelled" if code2 == 3 else "recorded")
    assert (out[3]["outcome"], out[3]["attempts"]) == ("cancelled", 0)
    assert len(w.anomaly_lines()) == 1  # 1 回の読み取りで付いた分は 1 行
    (vc,) = jsonl_of(w, "venue_cancelled")
    assert vc["jcd"] == "10" and vc["source"] == "10_02_090603.html"
    assert rid("10", 3) in vc["race_ids"]
    if code2 == 3:
        assert sorted(vc["race_ids"]) == [rid("10", 2), rid("10", 3)]
    n = 2 if code2 == 3 else 1
    assert f"中止 {n}" in ta.last_line(w)


def test_cancelled_races_in_list_are_closed(tmp_path: Path) -> None:
    """大村 12/25 型（途中の中止）：表の時刻が番組表と違い、ページの取得時刻以前になったレースは
    締切済み（closed）。番組表より早い未来の時刻（8R の 17:50）は追わない。"""
    races = [
        ("24", 6, hm(17, 51)),
        ("24", 7, hm(18, 18)),
        ("24", 8, hm(18, 46)),
        ("24", 9, hm(19, 16)),
    ]
    pages = steps(
        (at(0, 0), Pg({6: "17:40", 7: "17:42", 8: "17:50", 9: "19:16"})),
        (at(18, 30), Pg({6: "17:40", 7: "17:42", 8: "18:30", 9: "19:16"})),
    )
    w = world(tmp_path, races, pages, {"today --race 24 6": [3], "today --race 24 8": [3]})
    assert w.run_day() == 1
    assert race_starts(w) == [(6, at(17, 44)), (8, at(18, 39)), (9, at(19, 9))]
    out = outcomes(w)
    assert {r: (o["outcome"], o["attempts"]) for r, o in out.items()} == {
        6: ("closed", 1),
        7: ("closed", 0),
        8: ("closed", 1),
        9: ("recorded", 1),
    }
    assert len(w.anomaly_lines()) == 2  # 読み取り 2 回分
    assert "締切済み（一覧） 3" in ta.last_line(w)


def test_closed_races_do_not_count_as_consecutive_failures(tmp_path: Path) -> None:
    """締切済みが 6 レース続いても「5 レース続けて失敗」で打ち切らない。"""
    races = [("24", k, dt.time(10 + (k - 1) // 2, 30 * ((k - 1) % 2))) for k in range(1, 8)]
    prog = {k: ct for _, k, ct in races}

    def pages(jcd: str, t: dt.datetime) -> Pg:
        # 各レースの初回の時刻（締切 7 分前）に「その時刻で中止を処理した」表。7R は番組表のまま
        times = {
            k: (dt.datetime.combine(D, ct) - dt.timedelta(minutes=7)).strftime("%H:%M")
            for k, ct in prog.items()
        }
        times[7] = prog[7].strftime("%H:%M")
        return Pg(times)

    codes = {f"today --race 24 {k}": [3] * 5 for k in range(1, 7)}
    w = world(tmp_path, races, pages, codes)
    assert w.run_day() == 1
    assert [r for r, _ in race_starts(w)] == [1, 2, 3, 4, 5, 6, 7]
    out = outcomes(w)
    assert [out[k]["outcome"] for k in range(1, 8)] == ["closed"] * 6 + ["recorded"]
    assert "打ち切る" not in w.log_text
    assert len(w.anomaly_lines()) == 6


@pytest.mark.parametrize(("close", "followed"), [("18:18", False), ("18:17", True)])
def test_delay_over_three_hours_not_followed(tmp_path: Path, close: str, followed: bool) -> None:
    w = world(tmp_path, [("24", 1, hm(15, 17))], fixed({1: close}), {"today --race 24 1": [4, 0]})
    code = w.run_day()
    out = outcomes(w)[1]
    if followed:  # ちょうど 3 時間は追う
        assert code == 0
        assert race_starts(w) == [(1, at(15, 10)), (1, at(18, 10))]
        assert (out["outcome"], out["close"]) == ("recorded", "18:17")
    else:
        assert code == 1
        assert race_starts(w) == [(1, at(15, 10))]
        assert out["outcome"] == "not_followed"
        assert len(w.anomaly_lines()) == 1


def test_attempts_per_race_capped_at_12(tmp_path: Path) -> None:
    """締切が試行のたびに先へ延びる（毎回まだ早い）レースは 12 回で止める。"""

    def pages(jcd: str, t: dt.datetime) -> Pg:
        return Pg({6: (t + dt.timedelta(minutes=9)).strftime("%H:%M")})

    w = world(tmp_path, MIYAJIMA[:1], pages, {"today --race 17 6": [4] * 30})
    assert w.run_day() == 1
    starts = [s for _, s in race_starts(w)]
    assert len(starts) == autorun.MAX_RACE_ATTEMPTS == 12
    assert starts == [at(12, 19) + dt.timedelta(minutes=2 * k) for k in range(12)]
    out = outcomes(w)[6]
    assert (out["outcome"], out["attempts"]) == ("missed", 12)
    assert len(w.anomaly_lines()) == 1


@pytest.mark.parametrize("saved", ["no-table", "no-page"])
def test_too_early_without_readable_close_gives_up_at_programmed(
    tmp_path: Path, saved: str
) -> None:
    """終了 4 の後に締切を直せない（保存ページが読めない・無い）：番組表の締切 3 分前を過ぎたら
    missed（[異常] 1 行）。"""
    pages = None if saved == "no-page" else (lambda j, t: Pg({}, table=False))
    w = world(tmp_path, MIYAJIMA[:1], pages, {"today --race 17 6": [4] * 30})
    assert w.run_day() == 1
    assert [s for _, s in race_starts(w)] == [at(12, m) for m in range(19, 24)]
    out = outcomes(w)[6]
    assert (out["outcome"], out["attempts"]) == ("missed", 5)
    assert len(w.anomaly_lines()) == 1


# ---------------------------------------------------------------- C10 変更の無い日は変更前と同じ
#
# 同じ台本を「ページなし」（基準）・「表 = 番組表」・「番組表より早い未来の時刻だけ」・
# 「closesched.venue_schedule が例外（ページは遅れの形）」の世界で回し、子（引数・開始・終了・
# 上限）・[異常] 行・最後の行（まとめ）・終了コードが同じこと。

UNCHANGED_WORLDS = ("same", "early", "raises")


def world_pages(world_name: str, races) -> Pages | None:
    prog = {(j, r): ct for j, r, ct in races if ct is not None}

    def table(jcd: str, t: dt.datetime) -> Pg:
        times = {}
        for (j, r), ct in prog.items():
            if j != jcd:
                continue
            p = dt.datetime.combine(D, ct, tzinfo=today.JST)
            if world_name == "same":
                v = p
            elif world_name == "early":  # 取得時刻より後で番組表より前（無ければ番組表と同じ）
                v = (t + dt.timedelta(minutes=2)).replace(second=0, microsecond=0)
                v = v if v < p else p
            else:  # raises：遅れの形（読めれば変わってしまう）
                v = p + dt.timedelta(minutes=10)
            times[r] = f"{v:%H:%M}"
        return Pg(times)

    return None if world_name == "nopage" else table


def run_world(
    tmp_path: Path, scene: ta.Scene, world_name: str, monkeypatch, *, snapshots=False, before=None
):
    w = ta.scene_world(tmp_path / world_name, scene, snapshots, scene.stop_at)
    pages = world_pages(world_name, scene.races)
    install(w, pages)
    if before is not None:
        before(w, pages)
    with monkeypatch.context() as mp:
        if world_name == "raises" and closesched is not None:

            def boom(*a, **k):
                raise RuntimeError("注入した失敗")

            mp.setattr(closesched, "venue_schedule", boom)
        code = w.run_autorun()
    return w, code


def main_view(w: ta.World, code: int):
    calls = [(c.cmd, c.start, c.end, c.timeout) for c in w.runner.calls if not ta.is_snap(c)]
    return calls, w.anomaly_lines(), ta.last_line(w), code


def assert_same_in_unchanged_worlds(tmp_path, scene, monkeypatch, before=None) -> None:
    ref = main_view(*run_world(tmp_path, scene, "nopage", monkeypatch, before=before))
    for name in UNCHANGED_WORLDS:
        got = main_view(*run_world(tmp_path, scene, name, monkeypatch, before=before))
        assert got == ref, name


@pytest.mark.parametrize("name", list(ta._fixed_scenes()))
def test_unchanged_worlds_fixed_scenes(tmp_path: Path, monkeypatch, name: str) -> None:
    assert_same_in_unchanged_worlds(tmp_path, ta._fixed_scenes()[name], monkeypatch)


@pytest.mark.parametrize("seed", range(10))
def test_unchanged_worlds_random_scripts(tmp_path: Path, monkeypatch, seed: int) -> None:
    assert_same_in_unchanged_worlds(tmp_path, ta._random_scene(20261227 + seed), monkeypatch)


def test_unchanged_worlds_restart_with_saved_pages(tmp_path: Path, monkeypatch) -> None:
    """10:40 に再起動：1R は記録済み、2R は展示前のまま 5 回で終わった（起動前に締切）、3R・4R は
    未試行。各世界の保存ページ（1R・2R の試行の時刻）がある。"""
    races = [("04", 1, hm(10)), ("04", 2, hm(10, 30)), ("04", 3, hm(11)), ("04", 4, hm(11, 30))]
    scene = ta.Scene(races, start=(10, 40), main=ta.by_cmd({"today --race 04 3": [3, 0]}))

    def before(w: ta.World, pages: Pages | None) -> None:
        write_log(w.cfg, [log_row(D, "04", 1)])
        if pages is None:
            return
        for rno, t in [(1, at(9, 53))] + [(2, at(10, m)) for m in range(23, 28)]:
            save_page(w, "04", rno, t + dt.timedelta(seconds=3), pages("04", t))

    assert_same_in_unchanged_worlds(tmp_path, scene, monkeypatch, before=before)
    ref = main_view(*run_world(tmp_path / "check", scene, "nopage", monkeypatch, before=before))
    assert any("起動前に締切" in ln for ln in ref[1])  # 比べる意味のある場面


CHANGED_SCENES = {
    "miyajima": (MIYAJIMA, fixed(MIYAJIMA_DELAYED), {"today --race 17 6": [4, 0]}),
    "omura": (
        [("24", 1, hm(15, 17)), ("24", 2, hm(15, 41)), ("24", 3, hm(16, 26))],
        fixed({1: "16:16", 2: "16:38", 3: "17:00"}),
        {"today --race 24 1": [4, 3, 3, 0], "today --race 24 2": [3, 1, 1]},
    ),
    "mikuni": (
        MIKUNI,
        steps((at(0, 0), Pg(MIKUNI_TIMES, day="３日目")), (at(9, 0), Pg(MIKUNI_TIMES, day="順延"))),
        {"today --race 10 2": [3]},
    ),
    "closed": (
        [("24", 6, hm(17, 51)), ("24", 7, hm(18, 18)), ("24", 8, hm(18, 46))],
        fixed({6: "17:40", 7: "18:28", 8: "18:56"}),
        {"today --race 24 6": [3], "today --race 24 7": [4, 3, 3, 0]},
    ),
}


@pytest.mark.parametrize("name", list(CHANGED_SCENES))
def test_on_off_same_main_with_close_changes(tmp_path: Path, name: str) -> None:
    """締切の変更がある場面でも、スナップショットの on/off で本判定の子が同じ。"""
    races, pages, codes = CHANGED_SCENES[name]
    views = []
    for on in (True, False):
        w = world(tmp_path / ("on" if on else "off"), races, pages, codes, snapshots=on)
        code = w.run_autorun()
        views.append(main_view(w, code))
        if not on:
            assert ta.snap_calls(w) == []
    assert views[0] == views[1]


# ---------------------------------------------------------------- C11 スナップショットの組み直し


def snap_starts(w: ta.World) -> list[tuple[str, dt.datetime]]:
    return [(c.cmd, c.start) for c in ta.snap_calls(w)]


def test_snapshots_follow_new_close(tmp_path: Path) -> None:
    """宮島型：6R の T-10 は 12:16 に取った後、締切 12:36 の窓（12:26）で取り直す。6R の T-2 と
    7R の T-10・T-2 は新しい締切の窓へ動かす。"""
    w = world(
        tmp_path, MIYAJIMA, fixed(MIYAJIMA_DELAYED), {"today --race 17 6": [4, 0]}, snapshots=True
    )
    assert w.run_autorun() == 0
    assert snap_starts(w) == [
        ("today --snapshot 17 6 T-10", at(12, 16)),
        ("today --snapshot 17 6 T-10", at(12, 26)),
        ("today --snapshot 17 6 T-2", at(12, 34)),
        ("today --snapshot 17 7 T-10", at(12, 55)),
        ("today --snapshot 17 7 T-2", at(13, 3)),
    ]


def test_snapshots_of_cancelled_races_are_dropped(tmp_path: Path) -> None:
    pages = steps(
        (at(0, 0), Pg(MIKUNI_TIMES, day="３日目")), (at(9, 0), Pg(MIKUNI_TIMES, day="順延"))
    )
    w = world(tmp_path, MIKUNI, pages, {"today --race 10 2": [3]}, snapshots=True)
    w.run_autorun()
    assert snap_starts(w) == [
        ("today --snapshot 10 1 T-10", at(8, 37)),
        ("today --snapshot 10 1 T-2", at(8, 45)),
        ("today --snapshot 10 2 T-10", at(9, 3)),
    ]
    skips = {(r["race_id"], r["label"], r["reason"]) for r in jsonl_of(w, autorun.SNAPSHOT_SKIP)}
    assert skips == {
        (rid("10", 2), "T-2", "cancelled"),
        (rid("10", 3), "T-10", "cancelled"),
        (rid("10", 3), "T-2", "cancelled"),
    }
    keys = set(ta.snap_rows_by_key(w))
    assert not any(k[0] == rid("10", 3) or k == (rid("10", 2), "T-2") for k in keys)  # 行は書かない


def _snap_writer(w: ta.World, plan: dict[str, list]) -> None:
    """スナップショットの子の台本。'ok:HH:MM' はその締切の ok の行を書いて終了 0、
    数はその終了コード（行は書かない）。"""
    inner = w.runner.script
    counts: dict[str, int] = {}

    def script(call: ta.Call):
        if not ta.is_snap(call):
            return inner(call)
        n = counts.get(call.cmd, 0)
        counts[call.cmd] = n + 1
        todo = plan.get(call.cmd, [])
        act = todo[n] if n < len(todo) else 0
        if isinstance(act, str):
            jcd, rno, label = ta.snap_key(call)
            close = dt.datetime.strptime(act[3:], "%H:%M").time()
            rows = snapshot_rows(
                date=D, jcd=jcd, rno=rno, close=close, label=label, fetched_at=w.clock.t
            )
            shadow.record_snapshot(w.cfg.data_dir, D, rows)
            return 0, 5
        return act, 5

    w.runner.script = script


def test_failed_retake_writes_missing_with_new_close(tmp_path: Path) -> None:
    """古い締切（12:26）の ok がある T-10 を取り直す子が行を書かずに失敗：今の締切（12:36）の行が
    無いので、autorun が 12:36 の欠測（child_error）で置き換える。"""
    w = world(
        tmp_path, MIYAJIMA, fixed(MIYAJIMA_DELAYED), {"today --race 17 6": [4, 0]}, snapshots=True
    )
    _snap_writer(w, {"today --snapshot 17 6 T-10": ["ok:12:26", 1]})
    w.run_autorun()
    rows = ta.snap_rows_by_key(w)[(rid("17", 6), "T-10")]
    assert len(rows) == 6
    assert {(r["status"], r["reason"], r["close_time"], r["source"]) for r in rows} == {
        ("missing", "child_error", hm(12, 36), "autorun")
    }


def test_passed_new_window_replaces_old_ok_with_no_slot(tmp_path: Path) -> None:
    """1 分の遅れ（12:27）が 12:19 の初回で分かり記録した：新しい T-10 の窓（12:17〜12:19）は
    過ぎているので取り直さず、古い締切の ok を今の締切の no_slot で置き換える。
    T-2 は新しい窓で取る。"""
    w = world(tmp_path, MIYAJIMA[:1], fixed({6: "12:27"}), snapshots=True)
    _snap_writer(w, {"today --snapshot 17 6 T-10": ["ok:12:26"]})
    w.run_autorun()
    assert snap_starts(w) == [
        ("today --snapshot 17 6 T-10", at(12, 16)),
        ("today --snapshot 17 6 T-2", at(12, 25)),
    ]
    rows = ta.snap_rows_by_key(w)[(rid("17", 6), "T-10")]
    assert {(r["status"], r["reason"], r["close_time"], r["source"]) for r in rows} == {
        ("missing", "no_slot", hm(12, 27), "autorun")
    }
    assert outcomes(w)[6]["close"] == "12:27"


# ---------------------------------------------------------------- C12 --plan


def plan_out(
    tmp_path: Path, capsys, races, saved=(), *, raises=False, monkeypatch=None
) -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    cfg = load_config(ta.write_config(tmp_path, role="dev"))
    ta.place_races(cfg, races)
    ta.place_prepared(cfg)
    for name, pg in saved:
        jcd, rno = name.split("_")[:2]
        tc.save_before(cfg.data_dir, D, name, pg.body(jcd, int(rno)))
    if raises and closesched is not None:

        def boom(*a, **k):
            raise RuntimeError("注入した失敗")

        monkeypatch.setattr(closesched, "venue_schedule", boom)
    before = ta._files(tmp_path)
    capsys.readouterr()
    assert autorun.run_plan(cfg, now=lambda: now_at(D, 6, 0)) == 0
    assert ta._files(tmp_path) == before  # ファイルを書かない
    return capsys.readouterr().out.splitlines()


def test_plan_unchanged_day_same_output(tmp_path: Path, capsys, monkeypatch) -> None:
    races = [("04", 2, hm(10, 30)), ("20", 1, hm(9, 5)), ("04", 1, hm(9, 0)), ("20", 3, None)]
    ref = plan_out(tmp_path / "ref", capsys, races)
    same = [("04_01_085303.html", Pg({1: "09:00", 2: "10:30"}))]
    early = [("04_01_085303.html", Pg({1: "09:00", 2: "10:00"}))]  # 番組表より早い未来の時刻
    delayed = [("04_01_085303.html", Pg({1: "09:10", 2: "10:40"}))]
    assert plan_out(tmp_path / "same", capsys, races, same) == ref
    assert plan_out(tmp_path / "early", capsys, races, early) == ref
    assert (
        plan_out(tmp_path / "raises", capsys, races, delayed, raises=True, monkeypatch=monkeypatch)
        == ref
    )


def test_plan_shows_changed_close(tmp_path: Path, capsys) -> None:
    races = [("17", 5, hm(12, 1)), *MIYAJIMA]
    lines = plan_out(
        tmp_path, capsys, races, [("17_06_121903.html", Pg({5: "12:01", **MIYAJIMA_DELAYED}))]
    )
    assert lines[1:] == [
        "初回 11:54／締切 12:01　17 宮島 5R",
        # 初回は番組表の締切 − 7 分のまま（plan rev 4）
        "初回 12:19／締切 12:36（番組表 12:26 から変更）　17 宮島 6R",
        "初回 12:48／締切 13:05（番組表 12:55 から変更）　17 宮島 7R",
    ]


def test_plan_shows_postponed_and_closed(tmp_path: Path, capsys) -> None:
    races = [*MIKUNI[:2], ("24", 6, hm(17, 51)), ("24", 7, hm(18, 18))]
    saved = [
        ("10_02_090603.html", Pg(MIKUNI_TIMES, day="順延")),
        ("24_06_174403.html", Pg({6: "17:40", 7: "18:18"})),
    ]
    lines = plan_out(tmp_path, capsys, races, saved)
    assert lines[1].startswith("初回 08:40／締切 08:47　10 三国 1R")
    assert lines[1].endswith("（場に順延・中止の表示）")
    assert lines[2].startswith("初回 09:06／締切 09:13　10 三国 2R")
    assert lines[2].endswith("（場に順延・中止の表示）")
    assert lines[3].startswith("初回 17:44／締切 17:51　24 大村 6R") and lines[3].endswith(
        "（締切済み）"
    )
    assert lines[4] == "初回 18:11／締切 18:18　24 大村 7R"
    assert len(lines) == 5
