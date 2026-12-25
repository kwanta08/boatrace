"""本番の bets_log を、保存したページから `today.run_race` で再生して判定の列を比べる（s26 C8）。

本番の `data/` は読むだけ。一時フォルダ（--work）に必要な入力を写し、そこで再生する。
ネットワークには出ない（偽の session、socket の接続を禁止）。

使い方（コードの木を --code で選ぶ。-I なので PYTHONPATH は効かない）：
    .venv/Scripts/python -I tools/replay_check.py --code <木> --prod C:/Users/81901/boatrace \
        --work <一時フォルダ> --days 20261224 20261225 [--expect-shadow]

各日について、本番の bets_log の行を decided_at の順に再生する。各レースの直前情報は
T-5 のオッズページより前で最後に保存したもの、オッズは odds_t5 の fetched_at の時刻の
ファイル。判定の列が本番の行と一致するかを数え、違えば列と値を出す。--expect-shadow のときは
新しい記録（data/today/shadow/probs）がレースごとにあり、買い艇・候補艇の値が bets_log の行と
一致するかも見る。
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import shutil
import socket
import sys
from pathlib import Path

COMPARE = (
    "date",
    "jcd",
    "rno",
    "close_time",
    "decision",
    "skip_reason",
    "boat",
    "candidate_boat",
    "p_model",
    "p_final",
    "q_market",
    "odds_at_bet",
    "ev",
    "kelly_f",
    "stake",
    "bankroll_yen",
    "rules_json",
    "model_sha256",
    "temperature",
    "alpha",
    "beta",
)


def _no_network(*a, **k):
    raise RuntimeError("replay_check: ネットワークへの接続は禁止")


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, sec: float) -> None:
        assert sec >= 0
        self.t += sec


class Resp:
    def __init__(self, url: str, body: bytes) -> None:
        self.url = url
        self.status_code = 200
        self.content = body


class Session:
    def __init__(self, clock: Clock, pages: dict[str, bytes]) -> None:
        self.clock = clock
        self.pages = pages
        self.calls: list[str] = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        self.clock.t += 0.5
        kind = "odds" if "/oddstf" in url else "beforeinfo"
        return Resp(url, self.pages[kind])


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, type=Path)
    ap.add_argument("--prod", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--models", required=True, type=Path, help="モデルのフォルダ（読むだけ）")
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--expect-shadow", action="store_true")
    ap.add_argument(
        "--signature", type=Path, help="再生した行（decided_at を除く全列）を JSONL で書く"
    )
    args = ap.parse_args()

    sys.path.insert(0, str(args.code.resolve()))
    socket.socket.connect = _no_network  # type: ignore[method-assign]
    socket.create_connection = _no_network  # type: ignore[assignment]

    import pyarrow.parquet as pq

    import boatev
    from boatev import betslog, today
    from boatev.config import load_config

    code_file = Path(boatev.__file__).resolve()
    print(f"boatev: {code_file}")
    if args.code.resolve() not in code_file.parents:
        print("boatev が --code の木から読まれていない")
        return 2

    prod_data = args.prod / "data"
    cfg0 = load_config(args.prod / "config.yaml")
    if args.work.exists():
        print(f"--work が既にある: {args.work}")
        return 2
    work_data = args.work / "data"
    cfg = dataclasses.replace(cfg0, data_dir=work_data, models_dir=args.models, role="exec")

    days = [dt.datetime.strptime(d, "%Y%m%d").date() for d in args.days]
    # 入力を写す：processed の当日分・prepared・比べる日より前の bets_log
    for d in days:
        ymd = f"{d:%Y%m%d}"
        for table_dir in (prod_data / "processed").iterdir():
            f = table_dir / f"{ymd}.parquet"
            if f.is_file():
                _copy(f, work_data / "processed" / table_dir.name / f.name)
        src = prod_data / "today" / "prepared" / ymd
        shutil.copytree(src, work_data / "today" / "prepared" / ymd)
    total = mismatched = shadow_bad = 0
    sig_lines: list[str] = []
    for d in days:
        ymd = f"{d:%Y%m%d}"
        # 前の日の bets_log は本番のもの（精算済み＝その日の判定の時点と同じ）で置き換える
        for f in (prod_data / "today" / "bets_log").glob("*.parquet"):
            if f.stem < ymd:
                _copy(f, work_data / "today" / "bets_log" / f.name)
        prod_rows = pq.read_table(prod_data / "today" / "bets_log" / f"{ymd}.parquet").to_pylist()
        t5 = pq.read_table(prod_data / "today" / "odds_t5" / f"{ymd}.parquet").to_pylist()
        t5_at = {}
        for r in t5:
            t5_at.setdefault(r["race_id"], r["fetched_at"])
        prod_rows.sort(key=lambda r: (r["decided_at"], r["race_id"]))
        pages_dir = prod_data / "today" / "pages"
        day_mismatch = 0
        for row in prod_rows:
            rid, jcd, rno = row["race_id"], row["jcd"], row["rno"]
            fa = t5_at.get(rid)
            if fa is None:
                print(f"{rid}: odds_t5 に行が無い（全艇 0.0 の可能性）。オッズページを時刻で探す")
                cands = sorted((pages_dir / "odds" / ymd).glob(f"{jcd}_{rno:02d}_*.html"))
                if not cands:
                    print(f"{rid}: オッズページが無い。飛ばす")
                    continue
                odds_file = cands[-1]
            else:
                hhmmss = fa.astimezone(today.JST).strftime("%H%M%S")
                odds_file = pages_dir / "odds" / ymd / f"{jcd}_{rno:02d}_{hhmmss}.html"
            if not odds_file.is_file():
                print(f"{rid}: オッズページ {odds_file.name} が無い。飛ばす")
                continue
            bi = sorted(
                p
                for p in (pages_dir / "beforeinfo" / ymd).glob(f"{jcd}_{rno:02d}_*.html")
                if p.stem.rsplit("_", 1)[1] <= odds_file.stem.rsplit("_", 1)[1]
            )
            if not bi:
                print(f"{rid}: 直前情報ページが無い。飛ばす")
                continue
            pages = {"odds": odds_file.read_bytes(), "beforeinfo": bi[-1].read_bytes()}
            clock = Clock()
            session = Session(clock, pages)
            at = row["decided_at"].astimezone(today.JST) - dt.timedelta(seconds=15)
            import contextlib
            import io

            for _try in range(3):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = today.run_race(
                        cfg,
                        jcd,
                        rno,
                        now=at,
                        session=session,
                        clock=clock.monotonic,
                        sleep=clock.sleep,
                    )
                # 一時フォルダのファイルの置き換えが他のプロセス（ウイルス対策など）に一瞬つかまる
                if code == 0 or "WinError 32" not in buf.getvalue():
                    break
                print(f"{rid}: WinError 32 で失敗。やり直す（{_try + 1}）")
            total += 1
            got = {r["race_id"]: r for r in betslog.read_day(work_data, "bets_log", d)}.get(rid)
            if code != 0 or got is None:
                mismatched += 1
                day_mismatch += 1
                print(f"{rid}: 終了 {code}、行 {'なし' if got is None else 'あり'}")
                print(buf.getvalue()[-800:])
                continue
            sig = {
                k: (v.isoformat() if hasattr(v, "isoformat") else v)
                for k, v in got.items()
                if k != "decided_at"
            }
            t5_got = [
                (r["boat"], r["odds"], r["snapshot"])
                for r in betslog.read_day(work_data, "odds_t5", d)
                if r["race_id"] == rid
            ]
            sig["_odds_t5"] = t5_got
            sig["_stdout"] = buf.getvalue()
            import json

            sig_lines.append(json.dumps(sig, ensure_ascii=False, sort_keys=True))
            diffs = [c for c in COMPARE if got[c] != row[c]]
            if diffs:
                mismatched += 1
                day_mismatch += 1
                print(
                    f"{rid}: 不一致 "
                    + ", ".join(f"{c}: 本番 {row[c]!r} / 再生 {got[c]!r}" for c in diffs)
                )
            if "[記録拡張]" in buf.getvalue():
                print(f"{rid}: 出力に [記録拡張]: {buf.getvalue()[-400:]}")
            if args.expect_shadow:
                p = work_data / "today" / "shadow" / "probs" / f"{ymd}.parquet"
                probs = (
                    [r for r in pq.read_table(p).to_pylist() if r["race_id"] == rid]
                    if p.is_file()
                    else []
                )
                bad = []
                if not probs:
                    bad.append("probs の行なし")
                else:
                    sel = got["boat"] if got["decision"] == "bet" else got["candidate_boat"]
                    if sel is not None:
                        pr = next((r for r in probs if r["boat"] == sel), None)
                        if pr is None:
                            bad.append(f"艇 {sel} の行なし")
                        else:
                            for a, b in (
                                ("p_model", "p_model"),
                                ("q_market", "q_market"),
                                ("p_final", "p_final"),
                                ("odds_t5", "odds_at_bet"),
                                ("ev", "ev"),
                                ("decided_at", "decided_at"),
                            ):
                                if pr[a] != got[b]:
                                    bad.append(f"{a} {pr[a]!r} != bets_log {b} {got[b]!r}")
                if bad:
                    shadow_bad += 1
                    print(f"{rid}: shadow {bad}")
        print(f"{ymd}: 再生 {len(prod_rows)} 行、不一致 {day_mismatch}")
    if args.signature is not None:
        args.signature.write_text("\n".join(sig_lines) + "\n", encoding="utf-8")
    print(f"合計：再生 {total}、判定の列の不一致 {mismatched}、shadow の不備 {shadow_bad}")
    return 0 if mismatched == 0 and shadow_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
