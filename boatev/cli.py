"""boatev コマンド。

実装済みは precheck・download・parse・odds・beforeinfo・pageparse・features・train・backtest・
today・autorun・weekly・decay（IMPLEMENTED_COMMANDS）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

COMMANDS: dict[str, str] = {
    "download": "番組表・成績の LZH を取得する",
    "parse": "LZH を解凍・パースして Parquet に保存する",
    "odds": "単勝オッズを取得する",
    "beforeinfo": "直前情報を取得する",
    "pageparse": "保存済みのオッズ・直前情報ページをパースして Parquet に保存する",
    "features": "特徴量テーブルを作成する",
    "train": "勝率モデルを学習し T・α・β を推定する",
    "backtest": "回収率レポートを出力する",
    "today": "当日の買い目候補を表示する",
    "precheck": "取得できるデータの事前確認をする",
    "autorun": "当日運用（朝の段取りと各レースの --race）を 1 日分自動で回す",
    "weekly": "週次残高連動上限の並行記録（仮想）を更新・表示する",
    "decay": "オッズ減衰のシャドー補正（M1/M2 の並行採点。本判定は変えない）",
}

PAGE_COMMANDS = ("odds", "beforeinfo")
# 実装済みのコマンド（ここに無いコマンドは「未実装」で終了 2）
IMPLEMENTED_COMMANDS = (
    "precheck",
    "download",
    "parse",
    "pageparse",
    "features",
    "train",
    "backtest",
    "today",
    "autorun",
    "weekly",
    "decay",
    *PAGE_COMMANDS,
)
EXIT_NOT_IMPLEMENTED = 2
EXIT_USAGE = 2
DEFAULT_CONFIG = Path("config.yaml")  # 既定はカレントディレクトリの config.yaml


def _date(s: str) -> dt.date:
    try:
        return dt.datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"YYYY-MM-DD の形式で指定する: {s!r}") from None


def _csv_ints(s: str, name: str, lo: int, hi: int) -> list[int]:
    try:
        values = [int(x) for x in s.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"{name} は整数のカンマ区切り: {s!r}") from None
    if not values or any(not lo <= v <= hi for v in values):
        raise argparse.ArgumentTypeError(f"{name} は {lo}〜{hi} の整数: {s!r}")
    return list(dict.fromkeys(values))


def _jcds(s: str) -> list[str]:
    return [f"{v:02d}" for v in _csv_ints(s, "--jcd", 1, 24)]


def _rnos(s: str) -> list[int]:
    return _csv_ints(s, "--rno", 1, 12)


def _positive(s: str) -> int:
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"整数で指定する: {s!r}") from None
    if v < 1:
        raise argparse.ArgumentTypeError(f"1 以上で指定する: {s!r}")
    return v


def _non_negative_int(s: str) -> int:
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"整数で指定する: {s!r}") from None
    if v < 0:
        raise argparse.ArgumentTypeError(f"0 以上で指定する: {s!r}")
    return v


def _add_precheck_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--date",
        dest="dates",
        action="append",
        required=True,
        type=_date,
        metavar="YYYY-MM-DD",
        help="確認する過去の日付（複数指定可。今日・未来は不可）",
    )
    p.add_argument(
        "--jcd", type=_jcds, help="場コードをカンマ区切りで（例 01,02）。無ければ B から決める"
    )
    p.add_argument("--rno", type=_rnos, default=[1, 12], help="レース番号（既定 1,12）")
    p.add_argument("--max-venues", type=_positive, default=2, help="B から決める場の数（既定 2）")
    p.add_argument("--force", action="store_true", help="取得済みの LZH も取り直す")
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_download_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="start",
        required=True,
        type=_date,
        metavar="YYYY-MM-DD",
        help="開始日（含む）",
    )
    p.add_argument(
        "--to",
        dest="end",
        required=True,
        type=_date,
        metavar="YYYY-MM-DD",
        help="終了日（含む。今日まで）",
    )
    p.add_argument("--force", action="store_true", help="取得済みの LZH も取り直す")
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_parse_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="start",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="開始日（含む。省略すると data/raw にある最初の日から）",
    )
    p.add_argument(
        "--to",
        dest="end",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="終了日（含む。省略すると data/raw にある最後の日まで）",
    )
    p.add_argument("--force", action="store_true", help="出力済みの日もやり直す")
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_pageparse_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="start",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="開始日（含む。省略すると保存済みページ・parse 済みの results の最初の日から）",
    )
    p.add_argument(
        "--to",
        dest="end",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="終了日（含む。省略すると最後の日まで）",
    )
    p.add_argument("--force", action="store_true", help="出力済みの日もやり直す")
    p.add_argument(
        "--check",
        action="store_true",
        help="書き出さず、パース結果と K の照合レポートを表示する（--from/--to で絞る）",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_features_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="start",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="開始日（含む。省略すると parse 済みの entries の最初の日から）",
    )
    p.add_argument(
        "--to",
        dest="end",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="終了日（含む。省略すると最後の日まで）",
    )
    p.add_argument("--force", action="store_true", help="出力済みの日もやり直す")
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_train_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_backtest_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--period",
        choices=("valid", "train", "test"),
        default=None,
        help="評価期間（既定 valid。--from/--to と併用不可）",
    )
    p.add_argument(
        "--from",
        dest="start",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="開始日（含む。--to と同時指定、--period と併用不可）",
    )
    p.add_argument(
        "--to",
        dest="end",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="終了日（含む。--from と同時指定、--period と併用不可）",
    )
    p.add_argument(
        "--confirm-gate1",
        action="store_true",
        help="テスト期間（ゲート 1）の一度だけ実行を確認する（--period test 専用）",
    )
    p.add_argument(
        "--bankroll",
        type=_non_negative_int,
        default=None,
        metavar="INT",
        help="初期資金（円、0 以上。省略時は月間購入上限）",
    )
    p.add_argument(
        "--virtual-bankroll",
        type=_non_negative_int,
        default=None,
        metavar="INT",
        help=(
            "上限なし戦略（ゲート 1 判定用）の初期の仮想資金（円、0 以上）。"
            "--period test では必須。それ以外で省略時は --bankroll と同じ"
        ),
    )
    p.add_argument(
        "--bootstrap-n",
        type=_positive,
        default=10000,
        metavar="INT",
        help="ブートストラップのリサンプル回数（1 以上、既定 10000）",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=42,
        metavar="INT",
        help="ブートストラップの乱数シード（既定 42）",
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        metavar="PATH",
        help="レポート出力先ディレクトリ（省略時は reports/<period>_<timestamp>）",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _add_page_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--from",
        dest="start",
        required=True,
        type=_date,
        metavar="YYYY-MM-DD",
        help="開始日（含む）",
    )
    p.add_argument(
        "--to",
        dest="end",
        required=True,
        type=_date,
        metavar="YYYY-MM-DD",
        help="終了日（含む。今日は不可）",
    )
    p.add_argument("--jcd", type=_jcds, help="場コードをカンマ区切りで（B にある場だけ取る）")
    p.add_argument("--rno", type=_rnos, default=None, help="レース番号（既定 B の全レース）")
    p.add_argument("--force", action="store_true", help="保存済みのページも取り直す")
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


TODAY_MODES = ("prepare", "race", "record", "status", "settle", "snapshot")
# --date を受けるモード（--prepare・--race・--snapshot は常に当日）
_TODAY_DATE_MODES = ("record", "settle")
SNAPSHOT_LABELS = ("T-10", "T-2")  # shadow.LABELS と同じ（cli の読み込みで shadow を読まない）
_TWO_DIGITS = re.compile(r"[0-9]{1,2}")


def _add_today_args(p: argparse.ArgumentParser) -> None:
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--prepare",
        action="store_true",
        help="朝の準備：当日の番組表を取得し、直前情報以外の特徴量と履歴を用意する",
    )
    mode.add_argument(
        "--race",
        nargs=2,
        metavar=("JCD", "R"),
        help="締切前：直前情報とオッズを 1 回ずつ取得し、p*・EV・賭け金を表示して記録する"
        "（JCD は 1〜24、R は 1〜12。当日のみ、role=exec のみ）",
    )
    mode.add_argument(
        "--record",
        nargs=3,
        metavar=("JCD", "R", "YEN"),
        help="投票したかと実際の購入額（円、買わなかったら 0）を記録する（自動投票はしない）",
    )
    mode.add_argument(
        "--status", action="store_true", help="当月の予算の消化状況と当日の判定一覧を表示する"
    )
    mode.add_argument(
        "--settle",
        action="store_true",
        help="成績で精算し、日次収支と「締切 5 分前オッズ - 確定オッズ」を集計する（既定は前日）",
    )
    mode.add_argument(
        "--snapshot",
        nargs=3,
        metavar=("JCD", "R", "LABEL"),
        help="記録だけ：締切 10 分前（T-10）・2 分前（T-2）の単勝オッズを 1 回取って"
        " data/today/shadow/ に残す（判定しない。LABEL は T-10 か T-2。当日のみ、role=exec のみ。"
        "autorun が起動する）",
    )
    p.add_argument(
        "--date",
        type=_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="--record・--settle の対象日（--record の既定は当日、--settle の既定は前日）",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _today_jcd(s: str) -> str | None:
    """JCD の "1" も "01" も "01" にする。1〜24 でなければ None。"""
    if not _TWO_DIGITS.fullmatch(s):
        return None
    v = int(s)
    return f"{v:02d}" if 1 <= v <= 24 else None


def _today_rno(s: str) -> int | None:
    if not _TWO_DIGITS.fullmatch(s):
        return None
    v = int(s)
    return v if 1 <= v <= 12 else None


def _today_yen(s: str) -> int | None:
    if not re.fullmatch(r"[0-9]+", s):
        return None
    return int(s)


def _today_race_args(values: list[str], mode: str) -> tuple[str, int] | str:
    """--race・--record の JCD と R を検査する。不正なら利用者向けの文を返す。"""
    jcd, rno = _today_jcd(values[0]), _today_rno(values[1])
    if jcd is None:
        return f"--{mode} の JCD は 1〜24 の整数（1 も 01 も可）: {values[0]!r}"
    if rno is None:
        return f"--{mode} の R は 1〜12 の整数: {values[1]!r}"
    return jcd, rno


def _run_today(args: argparse.Namespace) -> int:
    # 遅延 import：today は lightgbm・backtest などを読む。cli の読み込み（長期取得の
    # beforeinfo の段など）で読み込まない（plan §9-4）
    from boatev.config import ConfigError, load_config

    mode = next(m for m in TODAY_MODES if getattr(args, m) not in (None, False))
    name = f"boatev today --{mode}"
    if args.date is not None and mode not in _TODAY_DATE_MODES:
        print(
            f"{name}: --date は --record・--settle だけで使える"
            "（--prepare・--race・--snapshot は常に当日）",
            file=sys.stderr,
        )
        return EXIT_USAGE
    race: tuple[str, int] | None = None
    yen: int | None = None
    label: str | None = None
    if mode in ("race", "record", "snapshot"):
        values = getattr(args, mode)
        checked = _today_race_args(values, mode)
        if isinstance(checked, str):
            print(f"{name}: {checked}", file=sys.stderr)
            return EXIT_USAGE
        race = checked
        if mode == "record":
            yen = _today_yen(values[2])
            if yen is None:
                print(f"{name}: YEN は 0 以上の整数（円）: {values[2]!r}", file=sys.stderr)
                return EXIT_USAGE
        if mode == "snapshot":
            label = values[2]
            if label not in SNAPSHOT_LABELS:
                print(f"{name}: LABEL は T-10 か T-2: {label!r}", file=sys.stderr)
                return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"{name}: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE

    from boatev import today

    if mode == "snapshot":
        from boatev import snapshot

        assert race is not None and label is not None
        try:
            return snapshot.run_snapshot(cfg, race[0], race[1], label)
        except KeyboardInterrupt:
            print(f"{name}: 中断した（記録していない）", file=sys.stderr)
            return today.EXIT_INTERRUPTED

    try:
        if mode == "prepare":
            return today.run_prepare(cfg)
        if mode == "race":
            assert race is not None
            return today.run_race(cfg, race[0], race[1])
        if mode == "record":
            assert race is not None and yen is not None
            return today.run_record(cfg, race[0], race[1], yen, date=args.date)
        if mode == "status":
            return today.run_status(cfg)
        return today.run_settle(cfg, date=args.date)
    except KeyboardInterrupt:
        print(f"{name}: 中断した", file=sys.stderr)
        return today.EXIT_INTERRUPTED


def _add_autorun_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--plan",
        action="store_true",
        help="当日の予定を表示するだけ（子を起動しない・ファイルを書かない・どの role でも可）",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _run_autorun(args: argparse.Namespace) -> int:
    # 遅延 import：autorun は today・fetch などを読むので、他のコマンドの起動では読み込まない
    from boatev.config import ConfigError, load_config

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev autorun: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    from boatev import autorun

    if args.plan:
        return autorun.run_plan(cfg)
    if cfg.role != "exec":
        print(
            f"boatev autorun: role={cfg.role} では実行できない（実行PC＝role: exec のみ）。"
            "予定の表示は --plan",
            file=sys.stderr,
        )
        return EXIT_USAGE
    config_path = args.config.resolve()
    return autorun.run_autorun(
        cfg,
        config_path,
        runner=autorun.subprocess_runner(cwd=config_path.parent),
        snapshots=True,
    )


def _add_weekly_args(p: argparse.ArgumentParser) -> None:
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--update",
        action="store_true",
        help="週次の記録を進める（未処理の日の再生・精算・週の確定。autorun が一日の最後に回す）",
    )
    mode.add_argument(
        "--status",
        action="store_true",
        help="週次の記録（仮想）を表示する（何も書かない）",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _run_weekly(args: argparse.Namespace) -> int:
    # 遅延 import：weekly は betslog などを読むので、他のコマンドの起動では読み込まない。
    # 取得しないので role は見ない
    from boatev.config import ConfigError, load_config

    name = f"boatev weekly --{'update' if args.update else 'status'}"
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"{name}: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    from boatev import weekly

    try:
        if args.update:
            return weekly.run_update(cfg)
        return weekly.run_status(cfg)
    except KeyboardInterrupt:
        print(f"{name}: 中断した", file=sys.stderr)
        return weekly.EXIT_INTERRUPTED


def _add_decay_args(p: argparse.ArgumentParser) -> None:
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--report",
        action="store_true",
        help="全艇・候補・買いの減衰の分布を出す（読むだけ。既定の期間は最初の記録の日〜昨日）",
    )
    mode.add_argument(
        "--estimate",
        action="store_true",
        help="--from〜--to の候補から補正の版を次の版数で書く（既存の版は変えない）",
    )
    mode.add_argument(
        "--update",
        action="store_true",
        help="選別の書き足し・採点・集計を進める（autorun が一日の最後に回す）",
    )
    mode.add_argument(
        "--status", action="store_true", help="集計（summary.txt）を表示する（何も書かない）"
    )
    p.add_argument("--from", dest="start", type=_date, help="期間の始まり YYYY-MM-DD")
    p.add_argument("--to", dest="end", type=_date, help="期間の終わり YYYY-MM-DD")
    p.add_argument("--json", type=Path, help="--report：同じ内容の JSON を書くパス")
    p.add_argument(
        "--official", action="store_true", help="--estimate：正式版（status=official）として書く"
    )
    p.add_argument(
        "--allow-incomplete",
        action="store_true",
        help="--estimate：完全でない日を含む期間でも承知のうえで書く",
    )
    p.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="設定ファイル（既定 ./config.yaml）"
    )


def _run_decay(args: argparse.Namespace) -> int:
    mode = next(m for m in ("report", "estimate", "update", "status") if getattr(args, m))
    name = f"boatev decay --{mode}"

    def usage(msg: str) -> int:
        print(f"{name}: {msg}", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)

    if mode == "estimate" and (args.start is None or args.end is None):
        return usage("--estimate には --from と --to が要る")
    if mode in ("update", "status") and (args.start is not None or args.end is not None):
        return usage("--from・--to は --report・--estimate だけ")
    if mode != "report" and args.json is not None:
        return usage("--json は --report だけ")
    if mode != "estimate" and (args.official or args.allow_incomplete):
        return usage("--official・--allow-incomplete は --estimate だけ")
    # 遅延 import：decay は betslog・shadow などを読むので、他のコマンドの起動では読み込まない。
    # 取得しないので role は見ない
    from boatev.config import ConfigError, load_config

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"{name}: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    from boatev import decay

    try:
        if mode == "report":
            return decay.run_report(cfg, start=args.start, end=args.end, json_path=args.json)
        if mode == "estimate":
            return decay.run_estimate(
                cfg,
                start=args.start,
                end=args.end,
                official=args.official,
                allow_incomplete=args.allow_incomplete,
            )
        if mode == "update":
            return decay.run_update(cfg)
        return decay.run_status(cfg)
    except KeyboardInterrupt:
        print(f"{name}: 中断した", file=sys.stderr)
        return decay.EXIT_INTERRUPTED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="boatev", description="ボートレース単勝の期待値予測")
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)
    for name, help_text in COMMANDS.items():
        p = sub.add_parser(name, help=help_text, description=help_text)
        if name == "precheck":
            _add_precheck_args(p)
        elif name == "download":
            _add_download_args(p)
        elif name == "parse":
            _add_parse_args(p)
        elif name in PAGE_COMMANDS:
            _add_page_args(p)
        elif name == "pageparse":
            _add_pageparse_args(p)
        elif name == "features":
            _add_features_args(p)
        elif name == "train":
            _add_train_args(p)
        elif name == "backtest":
            _add_backtest_args(p)
        elif name == "today":
            _add_today_args(p)
        elif name == "autorun":
            _add_autorun_args(p)
        elif name == "weekly":
            _add_weekly_args(p)
        elif name == "decay":
            _add_decay_args(p)
    return parser


def _run_precheck(args: argparse.Namespace) -> int:
    # 遅延 import：スタブのコマンドや --help で requests などを読み込まない
    from boatev import precheck
    from boatev.config import ConfigError, load_config

    try:
        dates = precheck.check_past_dates(args.dates, dt.date.today())
    except precheck.DateRejected as e:
        print(f"boatev precheck: {e}", file=sys.stderr)
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev precheck: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return precheck.run_precheck(
        cfg,
        dates,
        jcds=args.jcd,
        rnos=args.rno,
        max_venues=args.max_venues,
        force=args.force,
    )


def _run_download(args: argparse.Namespace) -> int:
    from boatev import download
    from boatev.config import ConfigError, load_config

    today = dt.date.today()
    if args.start > args.end:
        print(f"boatev download: --from が --to より後: {args.start} > {args.end}", file=sys.stderr)
        return EXIT_USAGE
    if args.end > today:
        print(f"boatev download: --to が今日（{today}）より後: {args.end}", file=sys.stderr)
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev download: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return download.run_download(cfg, args.start, args.end, force=args.force, today=today)


def _run_parse(args: argparse.Namespace) -> int:
    from boatev import parse
    from boatev.config import ConfigError, load_config

    if args.start is not None and args.end is not None and args.start > args.end:
        print(f"boatev parse: --from が --to より後: {args.start} > {args.end}", file=sys.stderr)
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev parse: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return parse.run_parse(cfg, args.start, args.end, force=args.force)


def _run_pageparse(args: argparse.Namespace) -> int:
    from boatev import pageparse
    from boatev.config import ConfigError, load_config

    if args.start is not None and args.end is not None and args.start > args.end:
        print(
            f"boatev pageparse: --from が --to より後: {args.start} > {args.end}", file=sys.stderr
        )
        return EXIT_USAGE
    if args.check and args.force:
        print(
            "boatev pageparse: --check は書き出さないので --force と併用できない", file=sys.stderr
        )
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev pageparse: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    if args.check:
        from boatev import pagecheck

        return pagecheck.run_check(cfg, args.start, args.end)
    return pageparse.run_pageparse(cfg, args.start, args.end, force=args.force)


def _run_features(args: argparse.Namespace) -> int:
    from boatev import features
    from boatev.config import ConfigError, load_config

    if args.start is not None and args.end is not None and args.start > args.end:
        print(f"boatev features: --from が --to より後: {args.start} > {args.end}", file=sys.stderr)
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev features: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return features.run_features(cfg, args.start, args.end, force=args.force)


def _run_train(args: argparse.Namespace) -> int:
    from boatev import train
    from boatev.config import ConfigError, load_config

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev train: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return train.run_train(cfg)


def _run_backtest(args: argparse.Namespace) -> int:
    from boatev import backtest
    from boatev.config import ConfigError, load_config

    if args.period is not None and (args.start is not None or args.end is not None):
        print("boatev backtest: --period と --from/--to は併用できない", file=sys.stderr)
        return EXIT_USAGE
    if (args.start is None) != (args.end is None):
        print("boatev backtest: --from と --to は両方同時に指定する", file=sys.stderr)
        return EXIT_USAGE
    if args.start is not None and args.end is not None and args.start > args.end:
        print(f"boatev backtest: --from が --to より後: {args.start} > {args.end}", file=sys.stderr)
        return EXIT_USAGE

    period_name: str | None = args.period
    if period_name is None and args.start is None and args.end is None:
        period_name = "valid"

    if args.confirm_gate1 and period_name != "test":
        print(
            "boatev backtest: --confirm-gate1 は --period test のときのみ指定できる",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if period_name == "test" and not args.confirm_gate1:
        print(
            "boatev backtest: 警告: テスト期間（ゲート 1）のバックテストは"
            "最後に一度だけ実行できます。"
            "実行する場合は --confirm-gate1 を明示的に指定してください。",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if period_name == "test" and args.bootstrap_n != backtest.DEFAULT_BOOTSTRAP_RESAMPLES:
        print(
            "boatev backtest: テスト期間（ゲート 1）の --bootstrap-n は "
            f"{backtest.DEFAULT_BOOTSTRAP_RESAMPLES} 固定（spec「検証」）。"
            f"指定値 {args.bootstrap_n} は使えない",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if period_name == "test" and args.virtual_bankroll is None:
        print(
            "boatev backtest: テスト期間（ゲート 1）では --virtual-bankroll"
            "（上限なし戦略の初期の仮想資金、円）の指定が必須。"
            "値は検証期間の結果を見て決める",
            file=sys.stderr,
        )
        return EXIT_USAGE

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev backtest: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE

    try:
        if args.start is not None and args.end is not None:
            backtest.check_test_period_overlap(args.start, args.end)
        return backtest.run_backtest(
            cfg,
            period_name=period_name,
            start=args.start,
            end=args.end,
            confirm_gate1=args.confirm_gate1,
            initial_bankroll_yen=args.bankroll,
            bootstrap_resamples=args.bootstrap_n,
            bootstrap_seed=args.seed,
            out_dir=args.out_dir,
            virtual_bankroll_yen=args.virtual_bankroll,
        )
    except (backtest.TestPeriodOverlapError, ValueError) as e:
        print(f"boatev backtest: {e}", file=sys.stderr)
        return EXIT_USAGE


def _run_pagefetch(args: argparse.Namespace) -> int:
    from boatev import pagefetch
    from boatev.config import ConfigError, load_config

    name = args.command
    today = dt.date.today()
    if args.start > args.end:
        print(f"boatev {name}: --from が --to より後: {args.start} > {args.end}", file=sys.stderr)
        return EXIT_USAGE
    if args.end >= today:
        print(f"boatev {name}: --to が今日（{today}）以降: {args.end}", file=sys.stderr)
        return EXIT_USAGE
    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        print(f"boatev {name}: 設定エラー: {e}", file=sys.stderr)
        return EXIT_USAGE
    return pagefetch.run_pagefetch(
        cfg,
        name,
        args.start,
        args.end,
        jcds=args.jcd,
        rnos=args.rno,
        force=args.force,
        today=today,
    )


def _make_output_lossless() -> None:
    """stdout・stderr を、表せない文字を置換して出す設定にする。

    stdout が cp932 のとき、7z の出力（U+FFFD を含みうる）を含むエラー文の表示で
    UnicodeEncodeError にならないようにする。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _make_output_lossless()
    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)
    if args.command in IMPLEMENTED_COMMANDS:
        if unknown:  # 実装済みのコマンドは未知の引数を黙って捨てない
            parser.error(f"unrecognized arguments: {' '.join(unknown)}")
        if args.command == "precheck":
            return _run_precheck(args)
        if args.command == "download":
            return _run_download(args)
        if args.command == "parse":
            return _run_parse(args)
        if args.command == "pageparse":
            return _run_pageparse(args)
        if args.command == "features":
            return _run_features(args)
        if args.command == "train":
            return _run_train(args)
        if args.command == "backtest":
            return _run_backtest(args)
        if args.command == "today":
            return _run_today(args)
        if args.command == "autorun":
            return _run_autorun(args)
        if args.command == "weekly":
            return _run_weekly(args)
        if args.command == "decay":
            return _run_decay(args)
        return _run_pagefetch(args)
    print(f"boatev {args.command}: 未実装", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED
