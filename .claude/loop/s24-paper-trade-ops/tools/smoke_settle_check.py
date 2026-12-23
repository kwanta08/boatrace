"""s21 のスモーク（2026-12-23）で退避した bets_log・odds_t5 を、成績 K と確定オッズで
精算して答え合わせする使い捨てのツール。

前提：12/23 の成績 K と確定オッズを先に data/processed に取り込む
（12/24 0 時以降。本体が実行する）。
    boatev download --from 2026-12-23 --to 2026-12-23
    boatev parse    --from 2026-12-23 --to 2026-12-23
    boatev odds     --from 2026-12-23 --to 2026-12-23
    boatev pageparse --from 2026-12-23 --to 2026-12-23
リポジトリのルートで実行する（相対パスはカレントディレクトリ基準）。

    PYTHONIOENCODING=utf-8 .venv/Scripts/python
        .claude/loop/s24-paper-trade-ops/tools/smoke_settle_check.py

本番の記録（<data_dir>/today）は読まない・書かない。スモークのファイルも書き換えず、結果は --out に
別ファイル（settle-check-<YYYYMMDD>.json / .txt）で書く。ネットワークには出ない。

終了コード：0 = 買いの行がすべて精算できた /
1 = 成績が無い・スモークの行が無い・未精算の買いが残った・書き出しに失敗 /
2 = --smoke-dir が本番の data_dir と同じ。
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import statistics
import sys
import traceback
from pathlib import Path
from typing import Any

from boatev import betslog, today
from boatev.config import load_config

DEFAULT_SMOKE_DIR = "data/smoke/s21-20261223"
DEFAULT_DATE = "2026-12-23"


def _jst_now() -> dt.datetime:
    return dt.datetime.now(today.JST).replace(microsecond=0)


def _fmt(v: float | None, nd: int = 2) -> str:
    return "-" if v is None else f"{v:.{nd}f}"


def _jsonable(v: Any) -> Any:
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    raise TypeError(f"JSON にできない値: {v!r}")


def build_table(
    rows: list[dict[str, Any]],
    outcomes: dict[str, betslog.RaceOutcome],
    final_odds: dict[tuple[str, int], float],
) -> list[dict[str, Any]]:
    """1 行 1 レースの表（close_time・race_id 順）。"""
    out: list[dict[str, Any]] = []
    order = sorted(
        rows,
        key=lambda r: (
            r.get("close_time") is None,
            r.get("close_time") or dt.time.min,
            r["race_id"],
        ),
    )
    for r in order:
        rid = r["race_id"]
        is_bet = r.get("decision") == betslog.DECISION_BET
        boat = betslog.candidate_boat_of(r)
        t5 = r.get("odds_at_bet") if boat is not None else None
        fin = final_odds.get((rid, boat)) if boat is not None else None
        p = r.get("p_final") if boat is not None else None
        change = (fin / t5 - 1.0) if (fin and t5) else None
        ev_final = (p * fin) if (p is not None and fin is not None) else None
        oc = outcomes.get(rid)
        finish: int | None = None
        if boat is not None and oc is not None and oc.results:
            finish = oc.results.get(boat, (None, None))[0]
        out.append(
            {
                "race_id": rid,
                "jcd": r.get("jcd"),
                "rno": r.get("rno"),
                "decision": r.get("decision"),
                "skip_reason": r.get("skip_reason"),
                "boat": boat,
                "odds_t5": t5,
                "odds_final": fin,
                "change": change,
                "ev_t5": r.get("ev") if boat is not None else None,
                "p_final": p,
                "ev_final": ev_final,
                "finish": finish,
                "stake": r.get("stake") if is_bet else None,
                "payout_yen": r.get("payout_yen") if is_bet else None,
                "result": r.get("result") if is_bet else None,
                "unsettled_reason": r.get("unsettled_reason") if is_bet else None,
            }
        )
    return out


def _table_line(t: dict[str, Any]) -> str:
    judge = "買い" if t["decision"] == betslog.DECISION_BET else f"見送り({t['skip_reason']})"
    finish = "-" if t["finish"] is None else f"{t['finish']}着"
    result = "-" if t["decision"] != betslog.DECISION_BET else (t["result"] or "未")
    pct = "-" if t["change"] is None else f"{t['change'] * 100:+.1f}%"
    stake = "-" if t["stake"] is None else f"{t['stake']}円"
    pay = (
        "-"
        if t["stake"] is None
        else ("未精算" if t["payout_yen"] is None else f"{t['payout_yen']}円")
    )
    boat = "-" if t["boat"] is None else t["boat"]
    return (
        f"{t['race_id']} 場{t['jcd']} {t['rno']}R {judge} 艇{boat}"
        f" / T-5 {_fmt(t['odds_t5'])} 確定 {_fmt(t['odds_final'])} 変化 {pct}"
        f" / EV(T-5) {_fmt(t['ev_t5'], 3)} p*×確定 {_fmt(t['ev_final'], 3)}"
        f" / 着順 {finish} 結果 {result} / 推奨額 {stake} 払戻 {pay}"
    )


def build_aggregate(table: list[dict[str, Any]], summary: betslog.DaySummary) -> dict[str, Any]:
    """金額・回収率は summarize_day の値（精算済みの買いだけ）。"""
    bets = [t for t in table if t["decision"] == betslog.DECISION_BET]
    with_final = [t for t in bets if t["ev_final"] is not None]
    kept = sum(1 for t in with_final if t["ev_final"] >= betslog.EV_KEEP_THRESHOLD)
    changes = [t["change"] for t in table if t["change"] is not None]
    return {
        "bets": summary.bets,
        "settled_bets": summary.settled_bets,
        "unsettled_bets": summary.unsettled_bets,
        "stake_yen": summary.stake_yen,
        "payout_yen": summary.payout_yen,
        "roi": summary.roi,
        "ev_kept": kept,
        "ev_kept_denominator": len(with_final),
        "bets_without_final": len(bets) - len(with_final),
        "change_median": statistics.median(changes) if changes else None,
        "change_n": len(changes),
    }


def _run(args: argparse.Namespace) -> tuple[int, dict[str, Any] | None]:
    day = dt.date.fromisoformat(args.date)
    cfg = load_config(args.config)
    smoke = Path(args.smoke_dir)
    if smoke.resolve() == Path(cfg.data_dir).resolve():
        print(f"--smoke-dir {smoke} が本番の data_dir と同じ。本番の記録は読まない")
        return 2, None

    rows = betslog.read_day(smoke, betslog.TABLE_BETS_LOG, day)
    t5_rows = betslog.read_day(smoke, betslog.TABLE_ODDS_T5, day)
    if not rows:
        print(
            f"{smoke / betslog.TODAY_SUBDIR} に {day.isoformat()} の bets_log が無い。"
            "--smoke-dir を確かめる"
        )
        return 1, None

    outcomes = today._read_outcomes(cfg.data_dir, day)
    final_odds = today._read_final_odds(cfg.data_dir, day)
    if not any(o.results or o.canceled for o in outcomes.values()):
        print(f"成績が無い（{day.month}/{day.day} の K を取り込んでから）")
        return 1, None
    if not final_odds:
        print(
            "警告：確定オッズが無い（boatev odds → pageparse を取り込む）。オッズの列は「-」になる"
        )

    new_rows = betslog.settle_rows(rows, outcomes, final_odds, _jst_now())
    summary = betslog.summarize_day(new_rows, t5_rows, final_odds)
    today.print_day_decisions(day, new_rows)
    today._print_settle_summary(day, summary)

    table = build_table(new_rows, outcomes, final_odds)
    agg = build_aggregate(table, summary)
    print()
    print(f"{day.isoformat()} のレース別（{len(table)} レース）")
    for t in table:
        print(_table_line(t))
    print()
    print(
        f"買い {agg['bets']} 件（精算済み {agg['settled_bets']} 件）/ 推奨額（精算済み）"
        f"{agg['stake_yen']}円 / 払戻 {agg['payout_yen']}円 / 回収率 {_fmt(agg['roi'], 3)}"
    )
    print(
        f"確定オッズで p*×確定 ≥ {betslog.EV_KEEP_THRESHOLD:.1f} を保った買い "
        f"{agg['ev_kept']} / {agg['ev_kept_denominator']} 件"
        f"（確定オッズの無い買い {agg['bets_without_final']} 件は除く）"
    )
    cm = agg["change_median"]
    print(
        "買い＋候補艇の変化率（確定 ÷ T-5 − 1）の中央値 "
        f"{'-' if cm is None else f'{cm * 100:+.1f}%'}（{agg['change_n']} 件）"
    )
    code = 0
    if agg["unsettled_bets"]:
        print(f"未精算の買いが {agg['unsettled_bets']} 件残っている（unsettled_reason を見る）")
        code = 1
    return code, {"date": day, "rows": table, "aggregate": agg}


def main(argv: list[str] | None = None) -> int:
    with contextlib.suppress(AttributeError, ValueError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="s21 スモークの bets_log を精算して答え合わせする")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--smoke-dir", default=DEFAULT_SMOKE_DIR)
    ap.add_argument("--date", default=DEFAULT_DATE)
    ap.add_argument("--out", default=None, help="既定は <smoke-dir>/settle-check")
    args = ap.parse_args(argv)
    out_dir = Path(args.out) if args.out else Path(args.smoke_dir) / "settle-check"

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            code, payload = _run(args)
        except Exception as e:  # 使い捨てのツール。原因を表示して 1 で終わる
            print(f"失敗：{type(e).__name__}: {e}")
            print(traceback.format_exc())
            code, payload = 1, None
    text = buf.getvalue()

    note = ""
    if payload is not None:  # 結果ファイルを先に書く（標準出力が失敗しても残す）
        stamp = payload["date"].strftime("%Y%m%d")
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"settle-check-{stamp}.txt").write_text(text, encoding="utf-8")
            (out_dir / f"settle-check-{stamp}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, default=_jsonable),
                encoding="utf-8",
            )
            note = f"書き出し：{out_dir}" + chr(10)
        except OSError as e:
            note = f"結果ファイルを書き出せない: {e}" + chr(10)
            code = 1
    sys.stdout.write(text + note)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
