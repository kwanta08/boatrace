VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-1（W2 範囲: 単体完結 HTML5・外部リソース非依存・`html.escape` 徹底・全指標/月別/オッズ帯/対数損失/出所メタデータ） | `boatev/backtest_report.py:150-263, 281-282, 414-764` | `tests/test_backtest_report.py::test_render_html_self_contained_japanese_and_all_sections`, `test_render_html_escapes_xss_and_handles_gate1_variants` | 一部不整合あり（指摘 #1: `50.0+` オッズ帯の区間表記） |
| AC-1（W2 範囲: CSV 4 本 `summary.csv` / `monthly.csv` / `odds_bands.csv` / `bets.csv`、UTF-8 LF・原子的書き込み・出所メタデータ・`None`/`bool` 表現・`ReportPaths` API 契約） | `boatev/backtest_report.py:25-133, 266-275, 326-359, 770-980` | `tests/test_backtest_report.py::test_report_paths_frozen_and_no_pickle`, `test_write_reports_csv_schemas_values_provenance_and_utf8_lf`, `test_run_backtest_e2e_generates_html_and_csv_reports` | 充足 |
| AC-2（W2 範囲: 全 4 戦略の資金管理適用有無・定義・比較の公平性注記・定額戦略の `max_drawdown_rate=None` ハイフン表記） | `boatev/backtest_report.py:285-324, 462-534, 804-859` | `tests/test_backtest_report.py::test_render_html_self_contained_japanese_and_all_sections`, `test_write_reports_csv_schemas_values_provenance_and_utf8_lf` | 充足 |
| AC-3（W2 範囲: ゲート 1 PASS/FAIL バナー描画・`run_backtest` 連携で `ReportPaths` が `gate1_judgment.json["reports"]` に記録されること） | `boatev/backtest_report.py:266-275, 365-411, 739, 855-856` | `tests/test_backtest_report.py::test_render_html_escapes_xss_and_handles_gate1_variants`, `test_run_backtest_e2e_generates_html_and_csv_reports` | 充足 |
| AC-4 / 制約（`pickle`/`joblib` 非使用、既存 `boatev/*.py`・`tests/*` 無改変、不変条件遵守） | `boatev/backtest_report.py`（新規 1 ファイルのみ追加、`git diff --name-status` で確認） | `tests/test_backtest_report.py::test_report_paths_frozen_and_no_pickle`, `test_run_backtest_e2e_generates_html_and_csv_reports` | 充足 |

## 指摘
### [MAJOR] HTML オッズ帯別テーブルの `"50.0+"` 区間表記が仕様 `(50.0, inf)` および前段 `[20.0, 50.0]` と矛盾している
- ファイル:行: `boatev/backtest_report.py:620-628`（特に L621）
- 問題の種類と同じ種類の全箇所: 境界条件の文言・区間表記（`以上|以下|未満|超` を `Select-String` で差分全体から検索）。
  - `boatev/backtest_report.py:382` — `return_rate >= 1.05`, `ci_lower >= 0.95` に対する `以上`（閉境界であり妥当）
  - `boatev/backtest_report.py:385` — `bet_count >= 1000` に対する `件以上`（閉境界であり妥当）
  - `boatev/backtest_report.py:621` — `ob.upper is None`（`"50.0+"`）に対する `f"{ob.lower:.1f} 以上"`（**不整合**）
- 理由: `plan.md` 4.2（L105）は `"20.0-50.0"` を `[20.0, 50.0]`（上限 `50.0` を含む閉区間）、`"50.0+"` を `(50.0, inf)`（`50.0` を含まない開区間）と定義しており、`boatev/backtest.py:372-391`（`odds_band_label`）も `o <= 50.0` を `"20.0-50.0"`、`o > 50.0` のみを `"50.0+"` に分類している。にもかかわらず、`_render_odds_bands_section` は L624 で `"20.0-50.0"` を `[20.0, 50.0]` と閉区間で出しつつ、直後の L621 で `"50.0+"` を `50.0 以上`（`>= 50.0`、閉境界）と描画している。`odds_max = 50.0` は買い目判定の境界値（50.0 倍は購入対象・50.0 超は対象外）であり、HTML レポート上で `50.0` が両区間に含まれるような誤った定義を提示してしまう。
- 失敗の示し方: `backtest_report.render_html(_sample_backtest_result())` の出力 HTML では、オッズ帯別テーブルの連続する 2 行が `<td><code>20.0-50.0</code></td><td>[20.0, 50.0]</td>` と `<td><code>50.0+</code></td><td>50.0 以上</td>` になる。`backtest.odds_band_label(50.0) == "20.0-50.0"` であるのに `"50.0 以上"` と表示されており、`"50.0 以上" not in html_text` または `"(50.0, ∞)" in html_text`（あるいは `"50.0 超" in html_text`）を検証するテストが失敗する。
- 取りうる選択肢:
  1. 同一列の数学区間表記（`[1.0, 2.0)`・`[20.0, 50.0]`）と揃えて L621 を `f"({ob.lower:.1f}, ∞)"` に変更する（推奨）。
  2. 日本語表記にする場合は `f"{ob.lower:.1f} 超"` に変更する。

## チェックリスト
- 単体完結 HTML5（外部 URL・`<link rel=`・`<script src=`・`url(`・`@import` 非依存、インライン `<style>`） — 確かめた（`boatev/backtest_report.py:150-263, 741-764`、`Select-String` で 0 件）
- `html.escape(..., quote=True)` の徹底 — 確かめた（`boatev/backtest_report.py:281-282` および全 HTML 生成関数で動的文字列をすべて `_esc` 経由で出力）
- CSV 4 本（`summary.csv` / `monthly.csv` / `odds_bands.csv` / `bets.csv`）の UTF-8 LF・原子的書き込み・出所メタデータ・`None -> ""`・`bool -> "true"/"false"`・非有限浮動小数点拒否 — 確かめた（`boatev/backtest_report.py:31-133, 326-359, 770-801, 946-980`。全 5 本のバイト列をメモリ上で生成完了してから `mkdir` と `.` 始まり一時ファイル＋`fsync`＋`os.replace` を行う）
- 4 戦略の資金管理適用有無と公平性注記・ゲート 1 PASS/FAIL バナー — 確かめた（`boatev/backtest_report.py:365-411, 462-534`）
- オッズ帯全 6 区分の区間表記整合 — 問題あり（指摘 #1）
- `pickle` / `joblib` 非使用・新規外部依存なし — 確かめた（`Select-String` で 0 件、標準ライブラリと `boatev.backtest` のみ import）
- `tests/test_backtest_report.py`・`tests/test_backtest.py`・既存 `boatev/*.py` の無改変（W2 範囲内） — 確かめた（`git diff --name-status 46fef28de5f5f17add9c91e46ef94e62774696e4 55e8e61b8f1a7102694f6c4ee4b39eabb0b6d411 -- boatev/ tests/` は `A boatev/backtest_report.py` のみ）
- `state.md` / `brief.md` / `CLAUDE.md` の不変条件（`data/raw/`・`models/`・`reports/`・`config.yaml` 非変更、テスト期間実データ不読、Python 3.14 互換） — 確かめた

## 既存
- なし

## 確認できなかったこと
- テスト（`pytest`）および lint（`ruff check .` / `ruff format --check .`）の自前実行 — `--mode plan` の制約により未実行（統括役が全検証ゲート 916 passed / 1 skipped および ruff 2 本の通過を確認済みと `state.md`・プロンプトで確認）。
- リポジトリルートに `AGENTS.md`・`REVIEW.md` が存在するか — `git show 46fef28de5f5f17add9c91e46ef94e62774696e4:AGENTS.md` および `REVIEW.md` を確認し、いずれも不在であることを確かめた（規約は `CLAUDE.md` を参照）。
