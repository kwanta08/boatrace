<!-- 全体差分評価 R1（code-reviewer: claude-fable-5-1、Claude Code サブエージェント、2026-12-13）。評価対象は HEAD 88b5c58 に対する未コミット差分（boatev/backtest.py・boatev/backtest_report.py・boatev/cli.py・tests/test_backtest.py・tests/test_backtest_report.py・tests/test_cli.py）。出力を原文のまま保存。 -->

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 1. 回収率（実払戻ベース）・ベット数・的中率・最大 DD・月別収支・ブートストラップ 95%CI・オッズ帯別を HTML/CSV に出す。同着・返還・中止の扱い、シード固定、出所表示 | `boatev/backtest.py` `resolve_win_payout_yen`・`_aggregate_strategy`・`bootstrap_return_rate_ci`・`_load_races_for_range`、`boatev/backtest_report.py` `render_html`・`write_reports`・`_provenance_dict` | `tests/test_backtest.py` の `test_resolve_win_payout_yen_cases`・`test_payout_integrity_errors`・`test_refund_exclusion_*`・`test_bootstrap_*`・`test_odds_band_boundaries`・`test_monthly_stats_*`・`test_run_backtest_pipeline_integration`、`tests/test_backtest_report.py` | 充足 |
| 2. 比較対象（均等買い ≈75%、1 号艇、市場 q だけ）を同じ条件で出す | `simulate_backtest` L937-978、`_simulate_fixed_strategy`、`_simulate_budget_strategy(use_market_q=True)` | `test_baselines_fair_comparison`・`test_flat_all_returns_around_75_percent`・`test_market_q_baseline_produces_no_bets_under_takeout` | 充足 |
| 3. テスト期間は一度だけ実行できる（ゲート 1 判定の記録）。ループ内でテスト期間のデータを使わない | `run_backtest` L1449-1469（確認フラグ、記録の事前確認）・L1520-1526（記録の作成）、`write_gate1_record_once`、`check_test_period_overlap`、`cli._run_backtest` L424-479 | `test_gate1_confirm_required_and_execute_once`・`test_gate1_corrupted_record_blocks_before_reading_test_data`・`test_gate1_record_io_and_o_excl`・`test_gate1_overlap_detection`・`test_run_backtest_clean_failures`、`tests/test_cli.py::test_backtest_rejects_*` | **部分的**。正常な経路は担保されている。ただし記録を書く前にレポートを出しており、書き込みの失敗・中断・同時実行で「一度だけ」が破れる（指摘 1）。ゲート 1 の CI を spec と違う条件で確定できる（指摘 2） |

受入基準 3 について、依頼された確認の結果です。
- **記録が既にある場合、データやモデルを読む前に拒否されるか**: 拒否される。`load_gate1_record` は `load_fundamental` や `entry_dates` より前に呼ばれる（L1465-1469）。テストは pyarrow の `read_table`・`ParquetFile` などに記録用のラッパーを差し込み、`opened == []` を確かめている。陽性対照（valid では開かれること）もあるので、空振りのテストではない。
- **期間をずらして回避できるか**: できない。テスト期間と 1 日でも重なる `--from/--to` は、CLI（L465）と `run_backtest`（L1436）の両方で `TestPeriodOverlapError` になり、終了 2。期間の定義は `split.DEFAULT_PERIODS` に固定されていて、config から変えられない。
- **自動テストが実データを読まないか**: 読まない。3 ファイルとも設定は `config.example.yaml` を元に `data_dir`・`models_dir`・`reports_dir` を `tmp_path` に差し替えている。テスト期間の日付（2025-07-01/02）は合成データだけで使われる。リポジトリ直下の `models/`・`reports/` には `rglob` と `stat` で前後比較をするだけで、中身は読まない。
- **CLI の警告・確認**: plan 4.4・4.5 のとおり。確認フラグ無しの `--period test` は `load_config` より前に stderr へ警告して終了 2（`cli.py` L448-455）。テストもある。

## 指摘

### [MAJOR] 判定記録をレポートの後に作るので、記録の書き込みが失敗・中断すると結果だけが出てテスト期間を何度でも実行できる
- **ファイル:行**: `boatev/backtest.py` L1520-1526（`writer_fn(result, target_out_dir)` の後で `write_gate1_record_once`）。L1104-1107（`BaseException` のとき記録を unlink）。L1465-1469（実行前の確認は `exists()` だけ）。
- **理由**: 受入基準 3 とブリーフは、記録が既にある場合の再実行拒否を求めている。今の順序は「存在確認 → テストデータ読込 → シミュレーション → レポート出力（HTML にゲート 1 判定と全指標）→ 記録の排他作成」です。そのため次の 3 つの場合に、テスト期間の結果が見えたまま記録が残らない。
  - 記録の書き込みで `OSError` が起きた場合（reports の権限、ディスク不足、Windows でのウイルス対策ソフトのロック）。
  - その間に Ctrl-C が入った場合。`write_gate1_record_once` は `BaseException` で作りかけの記録を消す。
  - 2 プロセスが同時に存在確認を通った場合。後のプロセスは `O_EXCL` で失敗するが、その前にレポートを出し終えている。設定やモデルを変えた 2 本を並べると、両方の結果が見える。

  どの場合も次の実行は存在確認を通る。`O_EXCL` が守っているのは記録ファイルだけで、「実行したこと」そのものは守れていない。このような失敗の経路を確かめるテストも無い（`test_run_backtest_clean_failures` は、レポートを出す前の失敗しか扱っていない）。
- **失敗の示し方**: リポジトリ外の一時ディレクトリで、既存の `bt_env` フィクスチャを import した確認テストを走らせ、3 件とも通った（作業後に削除済み）。
  1. `monkeypatch.setattr(backtest, "write_gate1_record_once", <PermissionError を送出>)` を入れて `run_backtest(cfg, period_name="test", confirm_gate1=True, report_writer=writer)` を呼ぶ。結果は終了 1。writer はゲート 1 判定付きの結果を受け取り、記録は無い。
  2. パッチを外して同じ呼び出しをすると終了 0 になり、writer がもう一度呼ばれる。テスト期間を 2 回実行できた。
  3. 既定の `write_reports` でも、記録の書き込みが失敗した後に `out_dir/report.html` が「ゲート 1」判定付きで残る。
- **取りうる選択肢**:
  - (a) テストデータを読む前に `O_EXCL` で「実行中」の記録を予約して作る（期間、model sha256、設定、開始時刻）。完了時に同じディレクトリの一時ファイルから `os.replace` で確定版に置き換える。予約の記録が残っていれば、破損時と同じく再実行を拒否する。失敗や中断のときも予約は消さない。
  - (b) 最低限の手当てとして、出力先を先に決めてから「記録の作成 → レポート出力」の順に入れ替える。記録の `reports` 欄には予定パスを入れる。

  どちらの場合も、「レポートを出した後に記録の書き込みが失敗しても、次の実行が拒否される」ことを確かめるテストを足す。

### [MAJOR] ゲート 1 の CI を spec の「ブートストラップ 10,000 回」以外の回数で一度きりの判定として確定できる
- **ファイル:行**:
  - `boatev/cli.py` L238（`--bootstrap-n` は期間を問わず 1 以上を受け付ける）
  - `boatev/backtest.py` L1411-1413・L1505-1507（`period_name == "test"` でも `n_res` をそのまま使う）
  - `evaluate_gate1` L522-553（`n_resamples` を見ない）
  - `tests/test_backtest.py` L1983（テスト期間を `bootstrap_resamples=100` で実行し、そのまま正式な記録としている）
- **理由**: spec「検証」L171 は、回収率の 95% 信頼区間を「レース単位のブートストラップ10,000回」と定めている。ゲート 1 の基準「95% 信頼区間の下限 95% 以上」はこの CI が前提。記録を作ると再実行は拒否されるので、`--period test --confirm-gate1 --bootstrap-n 1` のような誤った指定で、spec と違う CI の判定が取り消せない形で残る。回数が少ないと下限が偶然 0.95 を超えることもある。plan 4.5 は `--bootstrap-n` を全期間で許しているが、spec が正であり、取り消しの効かない判定に関わるので挙げる。
- **失敗の示し方**: 上と同じ確認テストで `run_backtest(cfg, period_name="test", confirm_gate1=True, bootstrap_resamples=1, report_writer=...)` を呼ぶと終了 0 になり、`gate1_judgment.json` に `config.bootstrap_resamples == 1` の判定が書かれて確定した。CLI でも `boatev backtest --period test --confirm-gate1 --bootstrap-n 1` は引数検証を通る。
- **取りうる選択肢**:
  - (a) `--period test` のときは回数を `DEFAULT_BOOTSTRAP_RESAMPLES` に固定し、違う値なら終了 2 にする。CLI と `run_backtest` の両方で、データを読む前に拒否する。
  - (b) `evaluate_gate1` の判定項目に `bootstrap_resamples == 10_000` を加え、満たさなければ FAIL とする。

  どちらでも、テスト側の L1983 を既定値の実行にするか、拒否されることを確かめるテストに変える。plan の 4.5 と 4.6 も合わせて直す。

## 確認できなかったこと
- **ブリーフと spec の食い違い（件数に数えない。利用者の判断事項）**: ブリーフ L28 は、バックテストにフェーズ 9 の月予算を適用せよと指示しており、実装もそのとおりになっている。ただ月の購入総額の上限 10,000 円と最小単位 100 円から、`model_blend` は 1 か月に最大 100 件、12 か月で最大 1,200 件しか賭けられない（`betting.py` L464、`MONTHLY_BUDGET_HARD_CAP_YEN`）。返還も月の購入累計に入る。ゲート 1 の「ベット 1,000 件以上」は、ほぼ毎月予算を使い切らないと届かない。一方 spec L183 は「この判定は件数を無制限に増やせるバックテストで行い」としている。一度きりのゲート 1 を実行する前に、利用者がどちらの解釈で判定するか決めておく価値がある。コードとブリーフは一致しているので、マージを止める理由にはしていない。
- **config を替えると記録を回避できる（件数に数えない）**: 記録のパスは `cfg.reports_dir` で決まり、config ファイルの場所を基準に解決される（`config.py` L94-118）。そのため `--config` で `paths.reports_dir` の違う設定を渡すと、記録の無い場所として扱われる。plan 4.4 の「`--out-dir` を変えても `cfg.reports_dir` 直下」という契約どおりで、手で削除する場合と同じく意図した操作による回避にあたる。ROADMAP の手順書に、削除と並べて明記しておくのが望ましい。見た場所は `backtest.py` L1041-1043 と `config.py` L94-118。
- **`backtest_report.py` の HTML 本体**: 中ほど（L1-266 の定数・CSS と L537-768 の各節の描画）は通読していない。W2 で個別に評価済みとして、出所メタデータ、ゲート 1 の表示、CSV の書き出し、`write_reports` だけを読んだ。
- **全体のテストと lint**: 再実行していない（緑の状態で受け取ったものを前提にした）。走らせたのは、上の確認テスト 3 件だけ（指定の basetemp でリポジトリ外に作り、作業後に削除済み）。
- **ROADMAP の状態**: 作業ツリーでは `.claude/loop/ROADMAP.md` も変更されていて、フェーズ 10 が「完了」と書かれている。評価対象の差分には含まれておらず、内容の妥当性は見ていない。全体差分の評価が APPROVE になる前に「完了」と書かれている点は、統括側で確認してください。
