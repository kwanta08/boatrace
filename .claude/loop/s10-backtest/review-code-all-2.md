<!-- 全体差分評価 R2（code-reviewer: claude-fable-5-1、Claude Code サブエージェント、2026-12-13）。評価対象は W4 の差分 `git diff 9aedca6856cdc6c818be2c1e5f9a341201b0eac5 f48dbe562c2b7bd127cf13bfb91a0a4364258504 -- boatev tests` と前周 review-code-all-1.md。出力を原文のまま保存。 -->

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 2 件はどちらも解消しています。W4 で新しく入った欠陥（受入基準の不充足、データ破壊、修正が持ち込んだ欠陥）は見つかりませんでした。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 1. 回収率（実払戻ベース）・ベット数・的中率・最大 DD・月別収支・ブートストラップ 95%CI・オッズ帯別を HTML/CSV に出す | `boatev/backtest.py` の `resolve_win_payout_yen`・`_aggregate_strategy`・`bootstrap_return_rate_ci`、`boatev/backtest_report.py` の `render_html`・`write_reports`（L946-975）。W4 ではここを変えていない | `tests/test_backtest.py` の集計系テスト一式、`tests/test_backtest_report.py::test_run_backtest_e2e_generates_html_and_csv_reports`（W4 でテスト期間の実行を既定の 10,000 回に変更） | 充足 |
| 2. 比較対象（均等買い・1 号艇・市場 q）を同じ条件で出す | `simulate_backtest`、`_simulate_fixed_strategy`、`_simulate_budget_strategy(use_market_q=True)`。W4 では変えていない | `test_baselines_fair_comparison`・`test_flat_all_returns_around_75_percent`・`test_market_q_baseline_produces_no_bets_under_takeout` | 充足 |
| 3. テスト期間は一度だけ実行でき、ゲート 1 判定を記録する。ループ内でテスト期間を使わない | `boatev/backtest.py` L1459-1463（回数の固定）、L1488-1492（実行前に記録の有無を確認）、L1515-1524（出力先を先に決める）、L1543-1566（記録の排他作成 → writer → 要約の順）、L1308-1323 `_planned_report_paths`、`boatev/cli.py` L456-463 | `tests/test_backtest.py` の L1930、L2025、L2051、L2086、L2127、L2156、L2185、L2231 の各テスト、`tests/test_cli.py` L534・L689 | 充足 |

## 指摘
なし。

## 確認できなかったこと
- **Ctrl-C の終了コードが plan の文言と違う（件数に数えない）**: 記録を作った後に writer で Ctrl-C が入ると、`boatev/backtest.py` L1566 は 130 を返します。plan 9 節は「失敗・中断しても…終了コード 1」と書いていますが、同じ節で「0/1/2/130 の体系は変えない」とも書いています。中断に 130 を返すほうが既存の体系に合うので、欠陥とはしていません。どちらに揃えるかは plan 側で決めてください。
  - この中断の分岐を確かめるテストはリポジトリにありません。代わりにリポジトリ外の一時テストで確かめました。終了は 130 で、記録は残り、次の実行はデータを開く前に終了 1 で拒否されました。
- **使われなくなった関数（件数に数えない）**: `boatev/backtest.py` L1295 の `_normalize_report_paths` は、W4 の後どこからも呼ばれていません（`boatev` と `tests` を grep して確認）。
- **ヘルプの文言（件数に数えない）**: `boatev/cli.py` L238-243 の `--bootstrap-n` のヘルプは「1 以上」のままで、テスト期間では 10,000 に固定されることが書かれていません。
- **一時テストで確かめたこと**: 指定の basetemp を使い、リポジトリ外に置いた一時テスト 6 件を走らせました。6 件とも通り、作業後に削除済みです。確かめた内容は次のとおりです。
  1. 記録を書いている途中（`os.fsync`）で Ctrl-C が入った場合 → 終了 130。記録は残らず、writer は呼ばれず、標準出力に回収率は出ない。
  2. 既定の writer で `_atomic_write_bytes` が `PermissionError` になった場合 → 終了 1。「判定記録は保存済み」と表示され、記録は残る。
  3. valid 期間の writer の失敗 → `OSError` は終了 1、`RuntimeError` は従来どおり呼び出し元へ例外が上がる、Ctrl-C は 130。W4 の前と同じ挙動です。
  4. valid 期間では `bootstrap_resamples=1` を受け付ける。test 期間では確認フラグが無くても回数 1 を `ValueError` で拒否し、`True` も拒否する。
  5. CLI で `--period test --bootstrap-n 1` を確認フラグ無しで渡した場合と、valid で回数 1 を渡した場合の終了コード。
- **テストの再実行**: スイート全体と lint は再実行していません。`tests/test_backtest.py`・`tests/test_cli.py`・`tests/test_backtest_report.py` を `-k "gate1 or backtest"` で走らせ、83 件すべて通りました。
- **範囲外の変更**: W4 の差分は `tests/test_backtest_report.py` にも 1 行あります（e2e テストのテスト期間の実行から `bootstrap_resamples=80` を外した変更）。plan 9 節の「既存テストが test 期間を 10,000 以外で実行していれば既定値に揃える」に当たるので、範囲内と判断しました。

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 記録をレポートの後に作るので、記録の書き込みが失敗・中断すると結果だけが出て、テスト期間を何度でも実行できる | 解消 | 下の 1〜5 のとおり |
| [MAJOR] ゲート 1 の CI を 10,000 回以外で確定できる | 解消 | 下の 6〜8 のとおり |

**指摘 1（記録の作成順序）の根拠**

1. **順序の入れ替え**: `boatev/backtest.py` L1543-1551 で記録を排他作成し、その後の L1553-1554 で writer を呼び、L1568 で要約を出しています。記録の作成に失敗すると、例外は外側の L1569-1585 まで上がります。このとき writer の呼び出しも要約の表示もありません。
   - 外側の L1569-1585 で受けるもの: `OSError`、`O_EXCL` 競合による `Gate1AlreadyExecutedError`、`KeyboardInterrupt`。
2. **記録の作成後に writer が失敗した場合**: L1555-1566 で記録を残したまま、パスを添えたエラーを stderr に出して終了します。
3. **記録の `reports` 欄**: L1308-1323 で、レポートを出す前に決まる予定パスを入れています。キーは `ReportPaths`（`backtest_report.py` L267・L966-973）と一致します。
4. **plan 9 節が求める追加テスト 4 本**: すべて足されています。
   - `test_gate1_record_failure_emits_no_result`（L2051）
   - `test_gate1_writer_failure_keeps_record_and_blocks_rerun`（L2086）
   - `test_gate1_o_excl_race_loss_does_not_call_writer`（L2127）
   - `test_gate1_record_reports_match_default_writer_output`（L2156）
5. **テストが本体を素通りしていないこと**: L2051 のテストは、旧来の順序なら writer が呼ばれて `calls == []` で落ちます。旧実装と区別できるテストです。L2086 のテストは、2 回目の実行で `_record_opened` の結果が空であることを確かめており、データを開く前に拒否されることを示しています。

**指摘 2（ブートストラップ回数）の根拠**

6. **`run_backtest`**: L1459-1463 で、test 期間の回数が `DEFAULT_BOOTSTRAP_RESAMPLES` 以外なら `ValueError` にします。この検査は、記録の確認、モデルの読み込み、データの読み込みのどれよりも前です。
7. **CLI**: `boatev/cli.py` L456-463 で、`load_config` より前に終了 2 にします。
8. **テスト**:
   - `tests/test_backtest.py` L2025 は回数 1・100・9,999・10,001 を試し、データが開かれないこと、writer が呼ばれないこと、記録が無いことを確かめています。
   - `tests/test_cli.py` L689 は終了 2 で、設定を読まないことを確かめています。
   - 前周で問題にした L1983 の `bootstrap_resamples=100` は外され、既定値（10,000）で実行しています。
   - valid とカスタム期間は従来どおり 1 以上を受け付けます（L1871・L1914 などは 50 で通っています）。
