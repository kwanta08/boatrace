"""boatev.backtest_report：単勝バックテストの HTML / CSV レポート生成。

``boatev.backtest.BacktestResult`` を受け取り、外部ネットワークや外部リソースに依存しない
単体完結の HTML5 レポート（``report.html``）と出所メタデータ付きの CSV 4 本
（``summary.csv`` / ``monthly.csv`` / ``odds_bands.csv`` / ``bets.csv``）を
UTF-8・LF 改行のみで原子的に書き出す。
"""

from __future__ import annotations

import csv
import datetime as dt
import html
import io
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from boatev import backtest, betting

REPORT_HTML_FILE: str = "report.html"
SUMMARY_CSV_FILE: str = "summary.csv"
MONTHLY_CSV_FILE: str = "monthly.csv"
ODDS_BANDS_CSV_FILE: str = "odds_bands.csv"
BETS_CSV_FILE: str = "bets.csv"

_PROVENANCE_COLUMNS: tuple[str, ...] = (
    "period_name",
    "start_date",
    "end_date",
    "executed_at",
    "model_sha256",
    "temperature",
    "alpha",
    "beta",
)

_SUMMARY_COLUMNS: tuple[str, ...] = (
    *_PROVENANCE_COLUMNS,
    "strategy",
    "label",
    "uses_budget_rules",
    "race_count",
    "bet_count",
    "hit_count",
    "refund_count",
    "total_stake_yen",
    "total_payout_yen",
    "net_profit_yen",
    "return_rate",
    "hit_rate",
    "max_drawdown_yen",
    "max_drawdown_rate",
    "ci_lower",
    "ci_upper",
    "ci_level",
    "ci_n_resamples",
    "ci_seed",
    "ci_n_races_used",
    *(f"skip_{reason}" for reason in betting.SKIP_REASONS),
    "last_bet_date",
    "strategy_initial_bankroll_yen",
    "initial_bankroll_yen",
    "virtual_bankroll_yen",
    "ev_min",
    "p_min",
    "odds_max",
    "kelly",
    "bet_cap_fraction",
    "bet_cap_yen",
    "unit_yen",
    "monthly_yen",
    "daily_stop_fraction",
    "log_loss_blend",
    "log_loss_model_only",
    "log_loss_market_only",
    "log_loss_uniform",
    "log_loss_blend_minus_market",
    "log_loss_model_minus_market",
    "gate1_verdict",
    "gate1_passed",
)

_MONTHLY_COLUMNS: tuple[str, ...] = (
    *_PROVENANCE_COLUMNS,
    "strategy",
    "month",
    "race_count",
    "bet_count",
    "hit_count",
    "refund_count",
    "total_stake_yen",
    "total_payout_yen",
    "net_profit_yen",
    "return_rate",
    "hit_rate",
)

_ODDS_BANDS_COLUMNS: tuple[str, ...] = (
    *_PROVENANCE_COLUMNS,
    "strategy",
    "band",
    "lower",
    "upper",
    "bet_count",
    "hit_count",
    "total_stake_yen",
    "total_payout_yen",
    "net_profit_yen",
    "return_rate",
    "hit_rate",
)

_BETS_COLUMNS: tuple[str, ...] = (
    *_PROVENANCE_COLUMNS,
    "strategy",
    "race_id",
    "race_date",
    "close_time",
    "boat",
    "p_model",
    "q_market",
    "p_star",
    "odds",
    "ev",
    "kelly_f",
    "stake_yen",
    "payout_yen",
    "net_profit_yen",
    "is_hit",
    "is_refund",
    "bankroll_after_yen",
)

_LOG_LOSS_ITEMS: tuple[tuple[str, str], ...] = (
    ("blend", "合成後（段階 1 + 段階 2）"),
    ("model_only", "モデル単体（段階 1）"),
    ("market_only", "市場の勝率のみ（q）"),
    ("uniform", "一様分布（1 / 有効艇数）"),
    ("blend_minus_market", "合成後 − 市場の勝率のみ"),
    ("model_minus_market", "モデル単体 − 市場の勝率のみ"),
)

_GATE1_CHECK_LABELS: tuple[tuple[str, str], ...] = (
    ("return_rate", "回収率（return_rate）"),
    ("bet_count", "確定ベット数（bet_count）"),
    ("ci_lower", "95% 信頼区間下限（ci_lower）"),
)

_INLINE_CSS: str = """
:root {
  --bg: #f8fafc;
  --card: #ffffff;
  --ink: #0f172a;
  --muted: #475569;
  --line: #cbd5e1;
  --accent: #1d4ed8;
  --pass-bg: #dcfce7;
  --pass-ink: #14532d;
  --pass-border: #16a34a;
  --fail-bg: #fee2e2;
  --fail-ink: #7f1d1d;
  --fail-border: #dc2626;
  --pos: #15803d;
  --neg: #b91c1c;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 24px;
  font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "Meiryo", sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.55;
}
main { max-width: 1280px; margin: 0 auto; }
h1 { font-size: 1.55rem; margin: 0 0 8px; }
h2 {
  font-size: 1.18rem;
  margin: 28px 0 10px;
  padding-bottom: 6px;
  border-bottom: 2px solid var(--line);
}
h3 { font-size: 1.02rem; margin: 18px 0 8px; color: var(--muted); }
p, li { font-size: 0.93rem; }
.card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 16px 18px;
  margin-bottom: 18px;
}
.gate-banner {
  border-radius: 8px;
  padding: 16px 20px;
  margin: 14px 0 20px;
  border: 2px solid;
}
.gate-pass {
  background: var(--pass-bg);
  color: var(--pass-ink);
  border-color: var(--pass-border);
}
.gate-fail {
  background: var(--fail-bg);
  color: var(--fail-ink);
  border-color: var(--fail-border);
}
.gate-title { font-size: 1.25rem; font-weight: 700; margin-bottom: 8px; }
.meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 8px 18px;
  font-size: 0.9rem;
}
.meta-item {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  border-bottom: 1px dashed #e2e8f0;
  padding: 3px 0;
}
.meta-key { color: var(--muted); font-weight: 600; }
.meta-val {
  font-family: Consolas, "Courier New", monospace;
  word-break: break-all;
  text-align: right;
}
.table-wrap { overflow-x: auto; }
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
  background: var(--card);
}
th, td {
  border: 1px solid var(--line);
  padding: 6px 9px;
  vertical-align: middle;
}
th {
  background: #f1f5f9;
  font-weight: 700;
  text-align: left;
  white-space: nowrap;
}
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 700;
}
.badge-on { background: #dbeafe; color: #1e3a8a; }
.badge-off { background: #e2e8f0; color: #334155; }
.pnl-pos { color: var(--pos); font-weight: 600; }
.pnl-neg { color: var(--neg); font-weight: 600; }
.note-list { margin: 8px 0 0; padding-left: 20px; color: var(--muted); }
code { font-family: Consolas, "Courier New", monospace; font-size: 0.86rem; }
details { margin-top: 10px; }
summary { cursor: pointer; font-weight: 600; color: var(--accent); padding: 4px 0; }
""".strip()


@dataclass(frozen=True)
class ReportPaths:
    """``write_reports`` が出力したレポート一式のファイルパス群。"""

    out_dir: Path
    html: Path
    summary_csv: Path
    monthly_csv: Path
    odds_bands_csv: Path
    bets_csv: Path


# ---------------------------------------------------------------- 整形・エスケープヘルパー


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _ordered_strategies(
    strategies: Mapping[str, backtest.StrategyResult],
) -> list[tuple[str, backtest.StrategyResult]]:
    ordered: list[tuple[str, backtest.StrategyResult]] = []
    seen: set[str] = set()
    for name in backtest.STRATEGY_ORDER:
        if name in strategies:
            ordered.append((name, strategies[name]))
            seen.add(name)
    for name, st in strategies.items():
        if name not in seen:
            ordered.append((name, st))
    return ordered


def _fmt_pct(rate: float | None) -> str:
    if rate is None:
        return "-"
    return f"{rate * 100.0:.2f}%"


def _fmt_yen(yen: int | None, *, signed: bool = False) -> str:
    if yen is None:
        return "-"
    return f"{yen:+,d} 円" if signed else f"{yen:,d} 円"


def _fmt_ci(ci: backtest.BootstrapCI) -> str:
    if ci.lower is None or ci.upper is None:
        return "-"
    return f"[{ci.lower * 100.0:.2f}%, {ci.upper * 100.0:.2f}%]"


def _pnl_class(yen: int) -> str:
    if yen > 0:
        return "num pnl-pos"
    if yen < 0:
        return "num pnl-neg"
    return "num"


def _csv_val(value: object) -> str:
    if value is None:
        return ""
    if backtest._is_bool(value):
        return "true" if bool(value) else "false"
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.isoformat()
    if isinstance(value, float) or (
        type(value).__module__.startswith("numpy") and hasattr(value, "item")
    ):
        item_val = value.item() if hasattr(value, "item") else value
        if isinstance(item_val, float):
            if not math.isfinite(item_val):
                raise backtest.BacktestDataError(
                    f"CSV に非有限浮動小数点数は出力できません: {value!r}"
                )
            return repr(item_val)
        return str(item_val)
    return str(value)


def _provenance_dict(result: backtest.BacktestResult) -> dict[str, Any]:
    return {
        "period_name": result.period_name,
        "start_date": result.start_date,
        "end_date": result.end_date,
        "executed_at": result.executed_at,
        "model_sha256": result.model_sha256,
        "temperature": result.temperature,
        "alpha": result.alpha,
        "beta": result.beta,
    }


# ---------------------------------------------------------------- HTML 生成


def _render_gate1_reference(result: backtest.BacktestResult) -> str:
    """判定に使わない参考（月 1 万円上限ありの model_blend）の指標を表示する。"""
    ref_name = backtest.STRATEGY_MODEL_BLEND
    head = (
        f"<p>月 1 万円上限ありの <code>{_esc(ref_name)}</code> は参考（判定に使わない）。"
        "月予算上限・日次損切りで件数が頭打ちになるため、"
        "判定は上限なしの仮想資金で行う。</p>"
    )
    ref = result.strategies.get(ref_name)
    if ref is None:
        return head
    last = "-" if ref.last_bet_date is None else ref.last_bet_date.isoformat()
    return (
        head + '<div class="table-wrap"><table>'
        "<thead><tr><th>参考の戦略</th>"
        '<th class="num">確定ベット数</th><th class="num">回収率</th>'
        '<th class="num">回収率 95%CI</th><th class="num">純利益</th>'
        "<th>最後の賭け</th></tr></thead><tbody><tr>"
        f"<td><code>{_esc(ref_name)}</code>（参考）</td>"
        f'<td class="num">{ref.bet_count:,d}</td>'
        f'<td class="num">{_esc(_fmt_pct(ref.return_rate))}</td>'
        f'<td class="num">{_esc(_fmt_ci(ref.bootstrap_ci))}</td>'
        f'<td class="{_pnl_class(ref.net_profit_yen)}">'
        f"{_esc(_fmt_yen(ref.net_profit_yen, signed=True))}</td>"
        f"<td>{_esc(last)}</td>"
        "</tr></tbody></table></div>"
    )


def _render_gate1_section(
    gate1: backtest.Gate1Result,
    result: backtest.BacktestResult | None = None,
) -> str:
    banner_cls = "gate-banner gate-pass" if gate1.passed else "gate-banner gate-fail"
    rows: list[str] = []

    known_keys = {k for k, _ in _GATE1_CHECK_LABELS}
    items: list[tuple[str, str]] = list(_GATE1_CHECK_LABELS)
    for k in gate1.checks:
        if k not in known_keys:
            items.append((str(k), str(k)))

    for key, label in items:
        if key not in gate1.checks and key not in gate1.thresholds and key not in gate1.actuals:
            continue
        ok = bool(gate1.checks.get(key, False))
        thr = gate1.thresholds.get(key)
        act = gate1.actuals.get(key)
        if key in ("return_rate", "ci_lower"):
            thr_str = "-" if thr is None else f"{float(thr) * 100.0:.2f}% ({float(thr):.2f}) 以上"
            act_str = "-" if act is None else f"{float(act) * 100.0:.2f}% ({float(act):.4f})"
        elif key == "bet_count":
            thr_str = "-" if thr is None else f"{int(thr):,d} 件以上"
            act_str = "-" if act is None else f"{int(act):,d} 件"
        else:
            thr_str = "-" if thr is None else str(thr)
            act_str = "-" if act is None else str(act)
        mark = "達成 (PASS)" if ok else "未達 (FAIL)"
        rows.append(
            "<tr>"
            f"<td>{_esc(label)}</td>"
            f'<td class="num">{_esc(thr_str)}</td>'
            f'<td class="num">{_esc(act_str)}</td>'
            f"<td><strong>{_esc(mark)}</strong></td>"
            "</tr>"
        )

    judged_note = (
        f"<p>判定した戦略: <code>{_esc(gate1.strategy)}</code>"
        "（月予算上限・日次損切りなしの仮想資金"
        + (f"、初期 {_esc(_fmt_yen(result.virtual_bankroll_yen))}" if result is not None else "")
        + "）</p>"
    )
    reference_html = _render_gate1_reference(result) if result is not None else ""
    return (
        f'<section class="{banner_cls}">'
        '<div class="gate-title">'
        f"ゲート 1（テスト期間一度だけ実行）判定: {_esc(gate1.verdict)}"
        "</div>"
        f"{judged_note}"
        '<div class="table-wrap"><table>'
        '<thead><tr><th>判定項目</th><th class="num">基準（閾値）</th>'
        '<th class="num">実績（判定値）</th><th>合否</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div>"
        f"{reference_html}"
        "</section>"
    )


def _render_provenance_section(result: backtest.BacktestResult) -> str:
    rules = result.rules
    ds = result.data_summary
    meta_pairs: list[tuple[str, str]] = [
        ("期間名 (period_name)", result.period_name),
        (
            "対象期間 (start_date〜end_date)",
            f"{result.start_date.isoformat()} 〜 {result.end_date.isoformat()}",
        ),
        ("実行日時 (executed_at)", result.executed_at),
        ("段階 1 モデル SHA-256 (model_sha256)", result.model_sha256 or "-"),
        ("温度 (temperature)", f"{result.temperature:g}"),
        ("段階 2 重み (alpha / beta)", f"alpha={result.alpha:g}, beta={result.beta:g}"),
        (
            "初期資金 (initial_bankroll_yen)",
            f"{result.initial_bankroll_yen:,d} 円 ({result.initial_bankroll_yen})",
        ),
        (
            "上限なし戦略の初期の仮想資金 (virtual_bankroll_yen)",
            f"{result.virtual_bankroll_yen:,d} 円 ({result.virtual_bankroll_yen})",
        ),
        ("最小期待値 (ev_min)", f"{rules.ev_min:g}"),
        ("最小勝率 (p_min)", f"{rules.p_min:g}"),
        ("最大オッズ (odds_max)", f"{rules.odds_max:g}"),
        ("ケリー係数 (kelly)", f"{rules.kelly:g}"),
        (
            "1 点上限 (bet_cap)",
            f"資金比 {rules.bet_cap_fraction:g} / 上限 {rules.bet_cap_yen:,d} 円",
        ),
        ("購入単位 (unit_yen)", f"{rules.unit_yen:,d} 円"),
        ("月間購入上限 (monthly_yen)", f"{rules.monthly_yen:,d} 円"),
        ("日次損切り率 (daily_stop_fraction)", f"{rules.daily_stop_fraction:g}"),
    ]
    for ds_key in ("days", "races", "rows"):
        if ds_key in ds:
            meta_pairs.append((f"データ件数 ({ds_key})", str(ds[ds_key])))

    items_html = "".join(
        '<div class="meta-item">'
        f'<span class="meta-key">{_esc(k)}</span>'
        f'<span class="meta-val">{_esc(v)}</span>'
        "</div>"
        for k, v in meta_pairs
    )
    return (
        '<section class="card">'
        "<h2>出所メタデータ・実行設定</h2>"
        f'<div class="meta-grid">{items_html}</div>'
        "</section>"
    )


def _render_summary_section(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
) -> str:
    rows: list[str] = []
    for s_name, st in ordered:
        if s_name == backtest.STRATEGY_MODEL_BLEND_UNCAPPED:
            budget_badge = (
                '<span class="badge badge-on">上限なし（EV選別・ケリー・仮想資金。'
                "月予算上限・日次損切りなし。ゲート 1 判定用）</span>"
            )
        elif s_name == backtest.STRATEGY_MODEL_BLEND:
            budget_badge = (
                '<span class="badge badge-on">あり（EV選別・ケリー・予算上限）</span>'
                "<br>参考：月 1 万円上限・日次損切りあり"
            )
        elif st.uses_budget_rules:
            budget_badge = '<span class="badge badge-on">あり（EV選別・ケリー・予算上限）</span>'
        else:
            budget_badge = '<span class="badge badge-off">なし（定額ベースライン）</span>'
        if st.skip_counts:
            skip_str = " / ".join(f"{k}: {int(v):,d}" for k, v in st.skip_counts.items())
        else:
            skip_str = "-"
        last_str = "-" if st.last_bet_date is None else st.last_bet_date.isoformat()
        ci = st.bootstrap_ci
        rows.append(
            "<tr>"
            f"<td><code>{_esc(s_name)}</code><br><strong>{_esc(st.label)}</strong></td>"
            f"<td>{budget_badge}</td>"
            f'<td class="num">{st.race_count:,d}</td>'
            f'<td class="num">{st.bet_count:,d}</td>'
            f'<td class="num">{st.hit_count:,d}</td>'
            f'<td class="num">{st.refund_count:,d}</td>'
            f'<td class="num">{_esc(_fmt_yen(st.total_stake_yen))}</td>'
            f'<td class="num">{_esc(_fmt_yen(st.total_payout_yen))}</td>'
            f'<td class="{_pnl_class(st.net_profit_yen)}">'
            f"{_esc(_fmt_yen(st.net_profit_yen, signed=True))}</td>"
            f'<td class="num"><strong>{_esc(_fmt_pct(st.return_rate))}</strong></td>'
            f'<td class="num">{_esc(_fmt_ci(ci))}</td>'
            f'<td class="num">{_esc(_fmt_pct(st.hit_rate))}</td>'
            f'<td class="num">{_esc(_fmt_yen(st.max_drawdown_yen))}</td>'
            f'<td class="num">{_esc(_fmt_pct(st.max_drawdown_rate))}</td>'
            f"<td>{_esc(skip_str)}</td>"
            f"<td>{_esc(last_str)}</td>"
            f"<td>{_esc(st.description)}</td>"
            "</tr>"
        )

    ci_note = ""
    if ordered:
        ci0 = ordered[0][1].bootstrap_ci
        ci_note = (
            f"ブートストラップ信頼区間: レース単位リサンプル {ci0.n_resamples:,d} 回 "
            f"(信頼水準 {ci0.ci_level * 100.0:.0f}%, seed={ci0.seed})。"
        )

    return (
        '<section class="card">'
        "<h2>戦略別サマリー（回収率・ベット数・的中率・最大ドローダウン）</h2>"
        '<div class="table-wrap"><table>'
        "<thead><tr>"
        '<th>戦略</th><th>資金管理</th><th class="num">評価レース数</th>'
        '<th class="num">確定ベット数</th><th class="num">的中数</th><th class="num">返還数</th>'
        '<th class="num">総賭け金</th><th class="num">総払戻金</th><th class="num">純利益</th>'
        '<th class="num">回収率</th><th class="num">回収率 95%CI</th><th class="num">的中率</th>'
        '<th class="num">最大ドローダウン（円）</th><th class="num">最大ドローダウン率</th>'
        "<th>見送り（理由: 件数）</th><th>最後の賭け</th>"
        "<th>定義・説明</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div>"
        '<ul class="note-list">'
        "<li><strong>比較の公平性注記</strong>: "
        "全戦略は同一の評価対象レース集合・同一時系列順・同一の実払戻規則"
        "（同着 1 着払戻・欠場 K / フライング F / 出遅れ L 返還・スタート後失格 S 外れ）で"
        "算出しています。</li>"
        "<li><strong>ゲート 1 の判定対象</strong>: "
        "<code>model_blend_uncapped</code>（月予算上限・日次損切りなしの仮想資金）で判定します。"
        "月 1 万円上限ありの <code>model_blend</code> は参考（判定に使わない）です。"
        "両者の p*・買い目選別・分数ケリー・1 点上限は同じです。</li>"
        "<li><strong>資金管理とドローダウン表記</strong>: "
        "<code>model_blend</code> と <code>market_q</code> は"
        "同一の買い目選別・分数ケリー・月間購入上限・日次損切りを適用し、"
        "<code>model_blend_uncapped</code> は月間購入上限・日次損切りを外した仮想資金で、"
        "いずれも最大ドローダウン率（ピーク残高比）を表示します。"
        "<code>flat_all</code> と <code>boat1</code> は資金管理なしの定額購入基準のため"
        "非クランプ累積損益から円額のみ算出し、"
        "最大ドローダウン率およびベットが 0 件の指標は <code>-</code> と表記します。</li>"
        "<li><strong>返還ベットの扱い</strong>: 返還（不成立返金）は返還数に計上し、"
        "確定ベット数・賭け金・払戻金・回収率・的中率・ブートストラップからは"
        "除外しています。</li>"
        f"<li>{_esc(ci_note)}</li>"
        "</ul>"
        "</section>"
    )


def _render_log_loss_section(log_loss: Mapping[str, float]) -> str:
    rows: list[str] = []
    known = {k for k, _ in _LOG_LOSS_ITEMS}
    items: list[tuple[str, str]] = [(k, label) for k, label in _LOG_LOSS_ITEMS if k in log_loss]
    for k in log_loss:
        if k not in known:
            items.append((str(k), str(k)))

    for key, label in items:
        val = float(log_loss[key])
        fmt_val = f"{val:+.6f}" if "minus" in key else f"{val:.6f}"
        short_val = f"{val:+.4f}" if "minus" in key else f"{val:.4f}"
        rows.append(
            "<tr>"
            f"<td><code>{_esc(key)}</code></td>"
            f"<td>{_esc(label)}</td>"
            f'<td class="num">{_esc(short_val)}</td>'
            f'<td class="num">{_esc(fmt_val)}</td>'
            "</tr>"
        )
    return (
        '<section class="card">'
        "<h2>対数損失（Log Loss）比較</h2>"
        '<div class="table-wrap"><table>'
        "<thead><tr><th>指標キー</th><th>モデル・予測分布</th>"
        '<th class="num">対数損失（小数4桁）</th>'
        '<th class="num">対数損失（小数6桁）</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div>"
        "</section>"
    )


def _render_monthly_section(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
) -> str:
    blocks: list[str] = []
    for s_name, st in ordered:
        rows: list[str] = []
        for m in st.monthly:
            rows.append(
                "<tr>"
                f"<td>{_esc(m.month)}</td>"
                f'<td class="num">{m.race_count:,d}</td>'
                f'<td class="num">{m.bet_count:,d}</td>'
                f'<td class="num">{m.hit_count:,d}</td>'
                f'<td class="num">{m.refund_count:,d}</td>'
                f'<td class="num">{_esc(_fmt_yen(m.total_stake_yen))}</td>'
                f'<td class="num">{_esc(_fmt_yen(m.total_payout_yen))}</td>'
                f'<td class="{_pnl_class(m.net_profit_yen)}">'
                f"{_esc(_fmt_yen(m.net_profit_yen, signed=True))}</td>"
                f'<td class="num">{_esc(_fmt_pct(m.return_rate))}</td>'
                f'<td class="num">{_esc(_fmt_pct(m.hit_rate))}</td>'
                "</tr>"
            )
        blocks.append(
            f"<h3>{_esc(st.label)} (<code>{_esc(s_name)}</code>)</h3>"
            '<div class="table-wrap"><table>'
            "<thead><tr>"
            '<th>月 (YYYY-MM)</th><th class="num">評価レース数</th>'
            '<th class="num">確定ベット数</th>'
            '<th class="num">的中数</th><th class="num">返還数</th>'
            '<th class="num">賭け金</th><th class="num">払戻金</th><th class="num">月別収支</th>'
            '<th class="num">回収率</th><th class="num">的中率</th>'
            "</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            "</table></div>"
        )
    return (
        '<section class="card">'
        "<h2>月別収支テーブル（0 ベット月を含む全評価月）</h2>"
        f"{''.join(blocks)}"
        "</section>"
    )


def _render_odds_bands_section(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
) -> str:
    blocks: list[str] = []
    for s_name, st in ordered:
        rows: list[str] = []
        for ob in st.odds_bands:
            range_str = (
                f"({ob.lower:.1f}, ∞)"
                if ob.upper is None
                else (
                    f"[{ob.lower:.1f}, {ob.upper:.1f}]"
                    if ob.band == "20.0-50.0"
                    else f"[{ob.lower:.1f}, {ob.upper:.1f})"
                )
            )
            rows.append(
                "<tr>"
                f"<td><code>{_esc(ob.band)}</code></td>"
                f"<td>{_esc(range_str)}</td>"
                f'<td class="num">{ob.bet_count:,d}</td>'
                f'<td class="num">{ob.hit_count:,d}</td>'
                f'<td class="num">{_esc(_fmt_yen(ob.total_stake_yen))}</td>'
                f'<td class="num">{_esc(_fmt_yen(ob.total_payout_yen))}</td>'
                f'<td class="{_pnl_class(ob.net_profit_yen)}">'
                f"{_esc(_fmt_yen(ob.net_profit_yen, signed=True))}</td>"
                f'<td class="num">{_esc(_fmt_pct(ob.return_rate))}</td>'
                f'<td class="num">{_esc(_fmt_pct(ob.hit_rate))}</td>'
                "</tr>"
            )
        blocks.append(
            f"<h3>{_esc(st.label)} (<code>{_esc(s_name)}</code>)</h3>"
            '<div class="table-wrap"><table>'
            "<thead><tr>"
            '<th>オッズ帯</th><th>区間</th><th class="num">確定ベット数</th>'
            '<th class="num">的中数</th>'
            '<th class="num">賭け金</th><th class="num">払戻金</th><th class="num">純利益</th>'
            '<th class="num">回収率</th><th class="num">的中率</th>'
            "</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            "</table></div>"
        )
    return (
        '<section class="card">'
        "<h2>オッズ帯別成績テーブル（全 6 区分）</h2>"
        f"{''.join(blocks)}"
        "</section>"
    )


def _render_primary_bets_section(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
    *,
    max_rows: int = 200,
) -> str:
    if not ordered:
        return ""
    primary_name, primary_st = ordered[0]
    bets = primary_st.bets
    if not bets:
        return (
            '<section class="card">'
            f"<h2>投票明細プレビュー（<code>{_esc(primary_name)}</code>）</h2>"
            "<p>投票レコードは 0 件です（全明細は <code>bets.csv</code> を参照）。</p>"
            "</section>"
        )

    shown = bets[:max_rows]
    rows: list[str] = []
    for b in shown:
        ct_str = "-" if b.close_time is None else b.close_time.strftime("%H:%M")
        status_str = "返還" if b.is_refund else ("的中" if b.is_hit else "外れ")
        bank_str = "-" if b.bankroll_after_yen is None else _fmt_yen(b.bankroll_after_yen)
        rows.append(
            "<tr>"
            f"<td>{_esc(b.race_date.isoformat())}</td>"
            f"<td>{_esc(ct_str)}</td>"
            f"<td><code>{_esc(b.race_id)}</code></td>"
            f'<td class="num">{b.boat}</td>'
            f'<td class="num">{b.p_model:.4f}</td>'
            f'<td class="num">{b.q_market:.4f}</td>'
            f'<td class="num">{b.p_star:.4f}</td>'
            f'<td class="num">{b.odds:.1f}</td>'
            f'<td class="num">{b.ev:.4f}</td>'
            f'<td class="num">{_esc(_fmt_yen(b.stake_yen))}</td>'
            f'<td class="num">{_esc(_fmt_yen(b.payout_yen))}</td>'
            f'<td class="{_pnl_class(b.net_profit_yen)}">'
            f"{_esc(_fmt_yen(b.net_profit_yen, signed=True))}</td>"
            f"<td>{_esc(status_str)}</td>"
            f'<td class="num">{_esc(bank_str)}</td>'
            "</tr>"
        )

    trunc_note = (
        f"（先頭 {len(shown):,d} / 全 {len(bets):,d} 件を表示。全戦略の全明細は bets.csv に出力）"
        if len(bets) > max_rows
        else f"（全 {len(bets):,d} 件）"
    )
    return (
        '<section class="card">'
        f"<h2>投票明細（{_esc(primary_st.label)} <code>{_esc(primary_name)}</code>）</h2>"
        f"<details open><summary>投票明細を表示 {_esc(trunc_note)}</summary>"
        '<div class="table-wrap"><table>'
        "<thead><tr>"
        '<th>日付</th><th>締切</th><th>レースID</th><th class="num">艇番</th>'
        '<th class="num">p (段階1)</th><th class="num">q (市場)</th><th class="num">p* (合成)</th>'
        '<th class="num">オッズ</th><th class="num">EV</th>'
        '<th class="num">賭け金</th><th class="num">払戻金</th><th class="num">損益</th>'
        '<th>結果</th><th class="num">決済後残高</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table></div></details>"
        "</section>"
    )


def render_html(result: backtest.BacktestResult) -> str:
    """``BacktestResult`` から外部リソース非依存の単体完結 HTML5 文字列を生成する。"""
    if not isinstance(result, backtest.BacktestResult):
        raise ValueError(f"result は BacktestResult である必要があります: {result!r}")

    ordered = _ordered_strategies(result.strategies)
    title = (
        f"単勝バックテスト回収率レポート — {result.period_name} "
        f"({result.start_date.isoformat()}〜{result.end_date.isoformat()})"
    )
    gate1_html = _render_gate1_section(result.gate1, result) if result.gate1 is not None else ""

    parts = [
        "<!doctype html>",
        '<html lang="ja">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(title)}</title>",
        f"<style>\n{_INLINE_CSS}\n</style>",
        "</head>",
        "<body>",
        "<main>",
        f"<h1>{_esc(title)}</h1>",
        gate1_html,
        _render_provenance_section(result),
        _render_summary_section(ordered),
        _render_log_loss_section(result.log_loss),
        _render_monthly_section(ordered),
        _render_odds_bands_section(ordered),
        _render_primary_bets_section(ordered),
        "</main>",
        "</body>",
        "</html>\n",
    ]
    return "\n".join(p for p in parts if p != "")


# ---------------------------------------------------------------- CSV シリアライズと原子的書き込み


def _serialize_csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(
        buf,
        fieldnames=list(columns),
        lineterminator="\n",
        extrasaction="raise",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({col: _csv_val(row.get(col)) for col in columns})
    text = buf.getvalue()
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        text += "\n"
    return text.encode("utf-8")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """同一ディレクトリ内の ``.`` 始まり一時ファイルへ書き込み、fsync 後に ``os.replace`` する。"""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _build_summary_rows(
    result: backtest.BacktestResult,
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
    prov: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rules = result.rules
    ll = result.log_loss
    g1 = result.gate1
    rows: list[dict[str, Any]] = []
    judged_name = g1.strategy if g1 is not None else backtest.STRATEGY_GATE1
    for s_name, st in ordered:
        ci = st.bootstrap_ci
        is_primary = s_name == judged_name
        uses_skips = bool(st.skip_counts)
        skip_cols = {
            f"skip_{reason}": (st.skip_counts.get(reason) if uses_skips else None)
            for reason in betting.SKIP_REASONS
        }
        strategy_bankroll = (
            result.virtual_bankroll_yen
            if s_name == backtest.STRATEGY_MODEL_BLEND_UNCAPPED
            else result.initial_bankroll_yen
        )
        rows.append(
            {
                **prov,
                "strategy": s_name,
                "label": st.label,
                "uses_budget_rules": st.uses_budget_rules,
                "race_count": st.race_count,
                "bet_count": st.bet_count,
                "hit_count": st.hit_count,
                "refund_count": st.refund_count,
                "total_stake_yen": st.total_stake_yen,
                "total_payout_yen": st.total_payout_yen,
                "net_profit_yen": st.net_profit_yen,
                "return_rate": st.return_rate,
                "hit_rate": st.hit_rate,
                "max_drawdown_yen": st.max_drawdown_yen,
                "max_drawdown_rate": st.max_drawdown_rate,
                "ci_lower": ci.lower,
                "ci_upper": ci.upper,
                "ci_level": ci.ci_level,
                "ci_n_resamples": ci.n_resamples,
                "ci_seed": ci.seed,
                "ci_n_races_used": ci.n_races_used,
                **skip_cols,
                "last_bet_date": st.last_bet_date,
                "strategy_initial_bankroll_yen": strategy_bankroll,
                "initial_bankroll_yen": result.initial_bankroll_yen,
                "virtual_bankroll_yen": result.virtual_bankroll_yen,
                "ev_min": rules.ev_min,
                "p_min": rules.p_min,
                "odds_max": rules.odds_max,
                "kelly": rules.kelly,
                "bet_cap_fraction": rules.bet_cap_fraction,
                "bet_cap_yen": rules.bet_cap_yen,
                "unit_yen": rules.unit_yen,
                "monthly_yen": rules.monthly_yen,
                "daily_stop_fraction": rules.daily_stop_fraction,
                "log_loss_blend": ll.get("blend"),
                "log_loss_model_only": ll.get("model_only"),
                "log_loss_market_only": ll.get("market_only"),
                "log_loss_uniform": ll.get("uniform"),
                "log_loss_blend_minus_market": ll.get("blend_minus_market"),
                "log_loss_model_minus_market": ll.get("model_minus_market"),
                "gate1_verdict": g1.verdict if (g1 is not None and is_primary) else None,
                "gate1_passed": g1.passed if (g1 is not None and is_primary) else None,
            }
        )
    return rows


def _build_monthly_rows(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
    prov: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for s_name, st in ordered:
        for m in st.monthly:
            rows.append(
                {
                    **prov,
                    "strategy": s_name,
                    "month": m.month,
                    "race_count": m.race_count,
                    "bet_count": m.bet_count,
                    "hit_count": m.hit_count,
                    "refund_count": m.refund_count,
                    "total_stake_yen": m.total_stake_yen,
                    "total_payout_yen": m.total_payout_yen,
                    "net_profit_yen": m.net_profit_yen,
                    "return_rate": m.return_rate,
                    "hit_rate": m.hit_rate,
                }
            )
    return rows


def _build_odds_bands_rows(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
    prov: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for s_name, st in ordered:
        for ob in st.odds_bands:
            rows.append(
                {
                    **prov,
                    "strategy": s_name,
                    "band": ob.band,
                    "lower": ob.lower,
                    "upper": ob.upper,
                    "bet_count": ob.bet_count,
                    "hit_count": ob.hit_count,
                    "total_stake_yen": ob.total_stake_yen,
                    "total_payout_yen": ob.total_payout_yen,
                    "net_profit_yen": ob.net_profit_yen,
                    "return_rate": ob.return_rate,
                    "hit_rate": ob.hit_rate,
                }
            )
    return rows


def _build_bets_rows(
    ordered: Sequence[tuple[str, backtest.StrategyResult]],
    prov: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for s_name, st in ordered:
        for b in st.bets:
            rows.append(
                {
                    **prov,
                    "strategy": b.strategy if b.strategy else s_name,
                    "race_id": b.race_id,
                    "race_date": b.race_date,
                    "close_time": b.close_time,
                    "boat": b.boat,
                    "p_model": b.p_model,
                    "q_market": b.q_market,
                    "p_star": b.p_star,
                    "odds": b.odds,
                    "ev": b.ev,
                    "kelly_f": b.kelly_f,
                    "stake_yen": b.stake_yen,
                    "payout_yen": b.payout_yen,
                    "net_profit_yen": b.net_profit_yen,
                    "is_hit": b.is_hit,
                    "is_refund": b.is_refund,
                    "bankroll_after_yen": b.bankroll_after_yen,
                }
            )
    return rows


def write_reports(result: backtest.BacktestResult, out_dir: Path) -> ReportPaths:
    """``out_dir`` に HTML 1 本と CSV 4 本を UTF-8・LF 改行で原子的に書き出す。"""
    if not isinstance(result, backtest.BacktestResult):
        raise ValueError(f"result は BacktestResult である必要があります: {result!r}")

    target_dir = Path(out_dir)
    html_text = render_html(result).replace("\r\n", "\n").replace("\r", "\n")
    if not html_text.endswith("\n"):
        html_text += "\n"
    html_bytes = html_text.encode("utf-8")

    ordered = _ordered_strategies(result.strategies)
    prov = _provenance_dict(result)

    summary_bytes = _serialize_csv(_SUMMARY_COLUMNS, _build_summary_rows(result, ordered, prov))
    monthly_bytes = _serialize_csv(_MONTHLY_COLUMNS, _build_monthly_rows(ordered, prov))
    odds_bands_bytes = _serialize_csv(_ODDS_BANDS_COLUMNS, _build_odds_bands_rows(ordered, prov))
    bets_bytes = _serialize_csv(_BETS_COLUMNS, _build_bets_rows(ordered, prov))

    target_dir.mkdir(parents=True, exist_ok=True)
    paths = ReportPaths(
        out_dir=target_dir,
        html=target_dir / REPORT_HTML_FILE,
        summary_csv=target_dir / SUMMARY_CSV_FILE,
        monthly_csv=target_dir / MONTHLY_CSV_FILE,
        odds_bands_csv=target_dir / ODDS_BANDS_CSV_FILE,
        bets_csv=target_dir / BETS_CSV_FILE,
    )

    _atomic_write_bytes(paths.html, html_bytes)
    _atomic_write_bytes(paths.summary_csv, summary_bytes)
    _atomic_write_bytes(paths.monthly_csv, monthly_bytes)
    _atomic_write_bytes(paths.odds_bands_csv, odds_bands_bytes)
    _atomic_write_bytes(paths.bets_csv, bets_bytes)
    return paths
