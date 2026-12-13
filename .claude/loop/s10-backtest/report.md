---
task: s10-backtest
date: 2026-12-13
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 88b5c58）
---

# 完了報告 — s10-backtest（フェーズ 10：バックテストとゲート 1 の一度だけ実行の仕組み）

## プロンプト

`.claude/loop/s10-backtest/brief.md` に基づき、`autonomous-dev-loop` スキル（通常コース）でフェーズ 10（`backtest`、spec 実装順序 12・13 の仕組み部分、spec「検証」）を実装する。

- 受入基準（brief 原文）：
  1. 回収率（控除込み＝実払戻ベース）・ベット数・的中率・最大 DD・月別収支・ブートストラップ 95%CI・オッズ帯別をレポート（HTML/CSV）に出す
  2. 比較対象（均等買い ≈75%、1 号艇、市場 q だけ）を同じ条件で出す
  3. テスト期間は一度だけ実行できる仕組み（ゲート 1 判定の記録）。ループ内ではテスト期間のデータで実行しない
- 経緯：W0〜W3 は Gemini（agy、統括 `Gemini 4 Neon (High)`）が実装・評価し、各コード評価 APPROVE（pytest 952 passed / 1 skipped）まで完了。2026-12-13 19:59 に agy の週間使用量上限（exit code 3）で停止した。
- 引き継ぎ指示（2026-12-13、Claude Code / Opus 5.5）：未コミット変更を捨てず、まず `state.md` を読んで検証ゲート（ruff check / ruff format --check / pytest の basetemp 回避策コマンド）を再実行し 952 passed / 1 skipped との一致を確かめる（不一致なら記録して停止）。そのうえで残作業を完了する：
  1. 全体差分評価（受入基準 1〜3。特に「テスト期間は一度だけ実行できる仕組み」と「ループ内ではテスト期間のデータで実行しない」の担保）
  2. valid スモーク（検証期間の実データと学習済みモデルが無ければ「データ不足で未実施」と明示し、期間をずらして実行しない）
  3. ROADMAP 更新（フェーズ 10 完了、実データ実行の可否、フェーズ 11 への申し送り、ゲート 1 の実行手順）と本 report.md
  4. コミット（kwanta08）と `feature/boatev` への push、作業ツリーをクリーンに
- 不変条件：main へマージしない／取得コマンド（download / odds / beforeinfo）を実行しない、BoatEvFetchLong 実行中のため `data/raw/` を読み書きしない、長期分の parse / pageparse / features を実行しない／テスト期間（2025-07〜2026-06）で学習・評価・バックテストをせず、テスト期間の odds_win・features も読まない（ゲート 1 は利用者が一度だけ）／フェーズ 11 へ進まない／pickle 不使用／昇格した端末で pytest 等を走らせない／判断が要る点は `state.md` の要判断に記録して続ける。

## 変更

plan は評価 2 周（`review-plan-1.md` REVISE［BLOCKER 0 / MAJOR 4］→ `review-plan-2.md` APPROVE）で承認。W0 → W1 → W2 → W3 を直列で実施し、全体差分評価 R1 の MAJOR 2 件を W4 で直して、R2 で APPROVE を得た。

- **W0：受入テストの先行作成（RED 確認）**（implementer `gemini-4-carbon-medium`）
  - `tests/test_backtest.py`（新規、31 本）：時系列順（`close_time=None` は末尾）、実払戻（通常・同着・F/L 返還・S 外れ・欠場 K 返還・中止返還・同着片側払戻欠落エラー）、資金管理連携（日次損切り・月 1 万円上限・月替わり）、レース決済単位の最大 DD、0 ベット月を含む月別集計、ブートストラップ（シード再現性・0 件/1 件・チャンク境界）、オッズ帯境界（`50.0` と `50.0+`）、対数損失比較、比較対象（`flat_all` ≈75%・`boat1`・`market_q` 0 件）、ゲート 1 判定境界、一度だけ実行（確認フラグ無しで 2、既存・破損記録でデータ読込前に 1、`O_EXCL` 排他、カスタム期間の重複で 2、valid は回数無制限）、パイプライン統合（データ不足・stale・モデル不在で 1、valid で test 期間のファイルを開かない）、pickle/joblib 不使用。
  - `tests/test_backtest_report.py`（新規、6 本）：HTML 単体完結・エスケープ・全戦略・公平性注記・対数損失・月別・オッズ帯・ゲート 1 バナー・出所、CSV 4 本、既定 `report_writer` での `run_backtest` E2E。
- **W1：バックテスト本体・指標・比較対象・ゲート 1 機構**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` で `review-code-W1-1.md` APPROVE）
  - `boatev/backtest.py`（スタブから 1,547 行）：`resolve_win_payout_yen`、`sort_races_chronologically`、`odds_band_label`、`compute_max_drawdown`、`bootstrap_return_rate_ci`（チャンク分割）、`evaluate_gate1`、`simulate_backtest`（4 戦略）、`check_test_period_overlap`、`gate1_record_path` / `load_gate1_record` / `write_gate1_record_once`（`O_CREAT | O_EXCL`、`allow_nan=False`）、Parquet 読込と突合（`train.label_rows`・`train.align_valid_odds` を再利用、`payouts` win の整合検証）、`run_backtest`（終了コード 0/1/2/130）。
  - W1 の実装者が、承認済み `tests/test_backtest.py` のセットアップ 2 件を修正（`state.md` の記録どおり。評価で APPROVE）。
- **W2：HTML / CSV レポート**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 2 周：`review-code-W2-1.md` REVISE［MAJOR 1：HTML のオッズ帯表記 `50.0+` が区間定義と矛盾］→ `review-code-W2-2.md` APPROVE）
  - `boatev/backtest_report.py`（新規 980 行）：`write_reports(result, out_dir) -> ReportPaths` が `report.html`・`summary.csv`・`monthly.csv`・`odds_bands.csv`・`bets.csv` を UTF-8 LF で原子的に書く。期間・`model_sha256`・T・α・β・ルールの出所、比較対象の公平性注記、ゲート 1 バナーを含む。
- **W3：`boatev backtest` CLI と E2E**（implementer `gemini-4-carbon-medium`、code-reviewer は `gemini-4-carbon-high` がクォータで失敗したため異種モデル `claude-sonnet-5-5-high` に切り替え、`review-code-W3-1.md` APPROVE）
  - `boatev/cli.py`：`backtest` サブコマンド（`--period`・`--from/--to`・`--confirm-gate1`・`--bankroll`・`--bootstrap-n`・`--seed`・`--out-dir`・`--config`）。`--period test` で確認フラグが無ければ設定も読まずに終了 2、テスト期間と重なる `--from/--to` は終了 2。
  - `tests/test_cli.py`：35 本追加（48 → 83）。
- **引き継ぎ後（Claude Code / Opus 5.5 が統括。本体はコードを書かず、評価役 `claude-fable-5-1`、implementer `claude-opus-5-5`）**
  - 全体差分評価 R1（`review-code-all-1.md`）：REVISE（BLOCKER 0 / MAJOR 2）。本体が根拠行を開いて 2 件とも実在を確認し、plan に 9 節（W4、revision 3）を追記して implementer に戻した。
    - 指摘 1：判定記録をレポート出力の後に作っていたため、記録の書き込み失敗・Ctrl-C・同時実行で、結果が見えたまま記録が残らずテスト期間を再実行できた。
    - 指摘 2：テスト期間でもブートストラップ回数を任意に指定でき、spec「ブートストラップ 10,000 回」と違う CI でゲート 1 の判定が取り消せない形で確定できた。
  - **W4：ゲート 1 記録の作成順序とブートストラップ回数の固定**（implementer `claude-opus-5-5`）
    - `boatev/backtest.py`：test 期間の順序を「出力先の決定 → 判定記録の排他作成 → レポート出力 → 要約表示」に入れ替え、記録が確定するまで結果を一切出さないようにした。記録確定後にレポート出力が失敗・中断しても記録は消さず、終了 1（Ctrl-C は 130）で「判定記録は保存済み・再実行不可」と記録のパスを出す。記録の `reports` 欄は予定パス（`out_dir`、既定 writer なら 5 ファイル）にした（`_planned_report_paths` 新設）。test 期間で `bootstrap_resamples != 10_000` なら、記録・モデル・データを読む前に `ValueError`。
    - `boatev/cli.py`：`--period test` で `--bootstrap-n` が 10,000 以外なら、設定を読む前に終了 2。
    - テスト：`tests/test_backtest.py` に `test_gate1_rejects_non_default_bootstrap_resamples`（4 値）・`test_gate1_record_failure_emits_no_result`・`test_gate1_writer_failure_keeps_record_and_blocks_rerun`・`test_gate1_o_excl_race_loss_does_not_call_writer`・`test_gate1_record_reports_match_default_writer_output` を追加、`tests/test_cli.py` に `test_backtest_rejects_test_with_non_default_bootstrap_n_before_loading_config`（3 値）を追加。test 期間を 10,000 回以外で実行していた既存テスト（`test_backtest.py`・`test_backtest_report.py`・`test_cli.py`）を既定値に揃え、`doc["reports"] == {}` の期待を `{"out_dir": ...}` に変えた（plan 9 節が明示した変更）。
    - 退けた案：予約記録をデータ読込前に作る案（評価の選択肢 (a)）は、結果と無関係な失敗でもテスト期間を使い切った扱いになり、記録の手動削除を促すため採らなかった。ゲート 1 の判定に回数を加えて FAIL にする案は、誤指定で一度きりのテスト期間を使い切るため採らなかった（plan 9 節）。
  - 全体差分評価 R2（`review-code-all-2.md`）：APPROVE（BLOCKER 0 / MAJOR 0）。前周の 2 件とも解消。件数外の注記 3 点：(1) 記録確定後の Ctrl-C は 130（plan 9 節の文言を既存の終了コード体系に合わせて直した）(2) `_normalize_report_paths` が W4 後に未使用 (3) `--bootstrap-n` のヘルプに「test 期間は 10,000 固定」が無い。(2)(3) は動作に影響しないので直さずに残した。
  - `.claude/loop/ROADMAP.md`：フェーズ 10 を完了に更新し、「s10-backtest で済んだこと・後続への申し送り」節（ゲート 1 の仕組みと既知の制約、実データ実行の可否、ゲート 1 の実行手順、フェーズ 11 への申し送り）とループ外のゲート 1 項目を追加。
  - `state.md`・本 `report.md`・`vault-notes.md`（Vault 転記用の下書き）。

## 検証

### 1. 引き継ぎ時の検証ゲート再実行（2026-12-13、非昇格端末 `IsInRole(Administrator)=False`）
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `186 files already formatted`（exit 0）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s10` → **`952 passed, 1 skipped in 54.51s`**（exit 0、agy の W3 完了時の記録と一致）
- 推移：開始ベースライン 880 passed / 1 skipped → W1 後 911 → W2 後 917 → W3 後 952（増分 72 = `test_backtest.py` 31 + `test_backtest_report.py` 6 + `test_cli.py` 35）。1 skipped は既存の `tests/test_precheck.py`（`b261001.lzh` 不在）。

### 2. valid スモーク（実データ）
- `.venv/Scripts/python.exe -m boatev backtest --period valid --config config.yaml` → exit 1、`エラー: C:\Users\81901\boatrace\models\fundamental.json が無い`（段階 1 モデル読込で停止、データは読んでいない）。
- 検証期間（2024-07-01〜2025-06-30）の日数（`features.table_dates`、ファイル名だけを見る）：entries 0 / features 0 / odds_win 0 / races 0 / results 0 / payouts 0。
- 実行後も `reports/`・`models/` は作られていない。
- 結論：**データ不足・モデル未学習のため、実データでの valid バックテストは未実施**。期間をずらした実行、テスト期間の実行（拒否動作の確認を含む）はしていない。

### 3. 評価結果
- `review-plan-1.md`：REVISE（BLOCKER 0 / MAJOR 4）→ `review-plan-2.md`：APPROVE
- `review-code-W1-1.md`：APPROVE（BLOCKER 0 / MAJOR 0）
- `review-code-W2-1.md`：REVISE（MAJOR 1）→ `review-code-W2-2.md`：APPROVE
- `review-code-W3-1.md`：APPROVE（BLOCKER 0 / MAJOR 0）
- `review-code-all-1.md`：REVISE（BLOCKER 0 / MAJOR 2）→ W4
- W4 後の検証ゲート（本体で再実行）：`ruff check .` exit 0、`ruff format --check .` `189 files already formatted`、pytest **`963 passed, 1 skipped in 52.90s`**（implementer の報告と一致。増分 11 = `test_backtest.py` +8・`test_cli.py` +3）
- `review-code-all-2.md`：APPROVE（BLOCKER 0 / MAJOR 0）。評価役はリポジトリ外の一時テスト 6 件で、記録書き込み中の Ctrl-C（130・記録なし・結果なし）、既定 writer の失敗（1・記録あり）、valid の writer 失敗が W4 前と同じ挙動であることなども確かめた（作業後に削除）

### 4. 最終検証ゲート（記録更新後・コミット前、2026-12-13 22:00 頃、非昇格端末）
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `190 files already formatted`（exit 0。186 → 190 の増分は追加した Markdown 4 本で、Python ファイルは `boatev/`・`tests/` のみ）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s10` → **`963 passed, 1 skipped in 53.00s`**（exit 0。開始ベースライン 880 から +83：`test_backtest.py` 39・`test_backtest_report.py` 6・`test_cli.py` +38）
- このあと `feature/boatev` にコミットして push し、作業ツリーがクリーンであることを確かめる（結果は `state.md` の進捗に記録）。

### 5. 不変条件の遵守
- 取得コマンド（download / odds / beforeinfo / precheck）は実行していない。`data/raw/` は読み書きしていない（`data/processed/` はファイル名の列挙だけ）。長期分の parse / pageparse / features は実行していない。
- テスト期間（2025-07〜2026-06）の学習・評価・バックテスト、テスト期間の odds_win・features の読込はしていない。`--period test` の CLI 実行も、拒否動作の確認を含めてしていない（自動テストは `tmp_path` の合成データだけ）。
- フェーズ 11 には進んでいない。pickle は使っていない。`config.yaml` は変更していない。main へのマージはしていない。pytest は非昇格端末（`IsInRole(Administrator)=False`）で basetemp 回避策コマンドを使って実行した。
