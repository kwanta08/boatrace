"""s25 W4 の砂場確認：実データの bets_log で週次の並行記録を動かす（ネットワークなし）。

本番の data/ は読むだけ。一時フォルダに必要なファイルだけを写し、一時の Config で
`weekly.run_status` と `weekly.run_update` を呼ぶ。試験対象のコードは PYTHONPATH で渡す。

使い方（Git Bash）:
  PYTHONIOENCODING=utf-8 PYTHONPATH=<試験対象のツリー> \
    C:/Users/81901/boatrace/.venv/Scripts/python tools/sandbox_check.py <本番ツリー> <一時フォルダ>

場面：12/23 は s21 スモークの bets_log（15 行、成績・確定オッズあり）、12/24 は本番の bets_log
（成績は翌朝）。balance.csv は `2026-12-23,50000`。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import shutil
import sys
from pathlib import Path

import boatev
from boatev import betslog, weekly
from boatev.config import load_config

JST = dt.timezone(dt.timedelta(hours=9))


def main() -> int:
    repo = Path(sys.argv[1]).resolve()
    sandbox = Path(sys.argv[2]).resolve()
    print(f"boatev: {boatev.__file__}")
    if sandbox.exists():
        shutil.rmtree(sandbox)
    data = sandbox / "data"
    src = repo / "data"
    copies = [
        (
            src / "smoke/s21-20261223/today/bets_log/20261223.parquet",
            data / "today/bets_log/20261223.parquet",
        ),
        (src / "today/bets_log/20261224.parquet", data / "today/bets_log/20261224.parquet"),
    ]
    for table in ("races", "results", "payouts", "odds_win"):
        for day in ("20261223", "20261224"):
            p = src / "processed" / table / f"{day}.parquet"
            if p.is_file():
                copies.append((p, data / "processed" / table / f"{day}.parquet"))
    for a, b in copies:
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a, b)
        print(f"写した: {a.relative_to(repo)}")
    cfg = dataclasses.replace(
        load_config(repo / "config.example.yaml"),
        role="exec",
        data_dir=data,
        models_dir=sandbox / "models",
        reports_dir=sandbox / "reports",
    )

    print("\n== 未入力の --status（12/24 23:30）")
    code = weekly.run_status(cfg, now=dt.datetime(2026, 12, 24, 23, 30, tzinfo=JST))
    print(f"終了コード {code}")

    inp = weekly.input_path(data)
    inp.parent.mkdir(parents=True, exist_ok=True)
    inp.write_text("# 砂場\n2026-12-23,50000,砂場の初期値\n", encoding="utf-8")

    print("\n== --status（12/24 23:30、その場の再生）")
    code = weekly.run_status(cfg, now=dt.datetime(2026, 12, 24, 23, 30, tzinfo=JST))
    print(f"終了コード {code}")

    print("\n== --update（12/25 23:30）")
    code = weekly.run_update(cfg, now=dt.datetime(2026, 12, 25, 23, 30, tzinfo=JST))
    print(f"終了コード {code}")

    print("\n== 結果")
    for w in weekly.read_weeks(data):
        print(
            {
                k: w[k]
                for k in (
                    "week_start",
                    "start_day",
                    "cap_yen",
                    "basis",
                    "start_balance_yen",
                    "daily_stop_yen",
                )
            }
        )
    for day in (dt.date(2026, 12, 23), dt.date(2026, 12, 24)):
        main = betslog.read_day(data, betslog.TABLE_BETS_LOG, day)
        rows = weekly.read_day(data, day)
        bets = [r for r in rows if r["decision"] == "bet"]
        reasons: dict[str, int] = {}
        for r in rows:
            if r["decision"] != "bet":
                reasons[r["skip_reason"]] = reasons.get(r["skip_reason"], 0) + 1
        settled = [r for r in bets if r["result"] is not None]
        print(
            f"{day}: 本判定 {len(main)} 行 / 週次 {len(rows)} 行（一致 {len(main) == len(rows)}）"
            f" / 週次の買い {len(bets)} 件 {sum(r['stake'] for r in bets):,} 円"
            f" / 精算 {len(settled)} 件 払戻 {sum(r['payout_yen'] or 0 for r in settled):,} 円"
            f" / 見送り {reasons}"
        )
        mains = {r["race_id"]: r for r in main}
        assert [r["race_id"] for r in rows] == sorted(
            mains, key=lambda rid: betslog._order_key(mains[rid])
        ) or set(r["race_id"] for r in rows) == set(mains)

    print("\n== 2 回目の --update（12/25 23:30、冪等）")
    before = {p: p.read_bytes() for p in (data / "today/weekly").rglob("*") if p.is_file()}
    code = weekly.run_update(cfg, now=dt.datetime(2026, 12, 25, 23, 30, tzinfo=JST))
    after = {p: p.read_bytes() for p in (data / "today/weekly").rglob("*") if p.is_file()}
    print(f"終了コード {code} / 週次のファイルが同じ {before == after}")

    print("\n== --status（12/25 23:30）")
    code = weekly.run_status(cfg, now=dt.datetime(2026, 12, 25, 23, 30, tzinfo=JST))
    print(f"終了コード {code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
