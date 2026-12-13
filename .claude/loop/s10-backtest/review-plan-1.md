VERDICT: REVISE
BLOCKER: 0 / MAJOR: 4

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1（時系列バックテスト・実払戻・全指標・HTML/CSV レポート） | W0・W1・W2 | `tests/test_backtest.py`, `tests/test_backtest_report.py` | 要修正（MAJOR 1, 2, 4） |
| AC-2（比較対象の公平計算: `flat_all` / `boat1` / `market_q`） | W0・W1・W2 | `tests/test_backtest.py`, `tests/test_backtest_report.py` | 要修正（MAJOR 1, 2, 4） |
| AC-3（ゲート 1 一度だけ実行機構・判定記録・重複拒否） | W0・W1・W3 | `tests/test_backtest.py`, `tests/test_cli.py` | 要修正（MAJOR 3） |
| AC-4（CLI・データ分離・安全性・非 pickle・`valid` スモーク） | W0・W1・W3 | `tests/test_backtest.py`, `tests/test_cli.py` + 本体 `valid` スモーク | 要修正（MAJOR 3） |
| AC-ALL（検証ゲート・レビュー・ROADMAP・`report.md`・commit/push） | 全体 | `ruff` / `pytest` / 別プロセス評価 | 対応済み |

## 指摘

### [MAJOR] 最大ドローダウンと資産推移の定義が曖昧であり、`flat_all` でレース内擬似 DD と破綻した DD 率を生む
- 該当: `plan.md` 4.2 節（L80-81）、4.6 節 `compute_max_drawdown`（L177）
- 理由:
  1. 4.2 節に「各ベット後の残高系列**または**累積損益ピークからの落ち込みで測る」と 2 つの定義が併記されており、一意に決まっていない。W0（受入テスト）と W1（実装）は別プロセスで作成されるため、解釈の食い違いによる手戻りが確実に起きる。
  2. `flat_all`（1 レース最大 6 点・`uses_budget_rules=False`）を「ベット 1 件決済ごと」に艇番 1→6 の順で更新すると、同時精算である 1 レースの途中で擬似的なピーク・落ち込みが計上される。
  3. `uses_budget_rules=False`（`flat_all`・`boat1`）は月上限もケリーも掛けずに全レースへ 100 円固定投資するため、既定の `initial_bankroll_yen = 10_000` から始めると年間約 5 万レースで累積損益が大きく負（`flat_all` で約 −750 万円）になる。`max(0, ...)` でクランプすると DD が 10,000 円で頭打ちになり実損失を隠し、クランプせずに `dd_yen / peak` を計算すると `max_drawdown_rate` が 751.0（75,100%）のような破綻した値になる。また `--bankroll 0`（L233 で許可）時に `peak_t == 0` となるケースの `max_drawdown_rate` も未定義。
- 示し方:
  - 反例 1（レース内擬似 DD）: 1 レース、`initial_bankroll_yen = 10_000`、`flat_all` で 1〜6 号艇に各 100 円賭け、6 号艇が単勝 1,000 円で 1 着（レース純損益 +400 円、真の DD は 0 円）。艇番 1→6 のベット単位更新では `10,000 → 9,900 → 9,800 → 9,700 → 9,600 → 9,500 → 10,400` となり、`max_drawdown_yen = 500` が誤計上される（1 号艇が勝った場合も `10,900 → 10,400` で 500 円の擬似 DD が発生する）。
  - 反例 2（定額戦略の DD 率破綻）: `flat_all` が 100 レース連続で毎回 600 円投資・450 円払戻（各レース −150 円、総損益 −15,000 円）のとき、初期資金 10,000 円から非クランプで測ると `dd_yen = 15,000`、`dd_rate = 1.5`（150%）。クランプすると `dd_yen = 10,000` で真の落ち込み −15,000 円を失う。
  - 既存コード参照: `boatev/betting.py` L682（`settle_bet` は `max(0, advanced.bankroll_yen + net_pnl)` でクランプするが、資金管理適用時は `bet_cap_fraction <= 1.0` のため `stake <= bankroll` が常に成り立ち負にはならない）。
- 取りうる選択肢:
  - (A) 資産推移の更新単位を **レース決済単位**（同レース内ベットの純損益合計で 1 ステップ更新。1R1 点戦略ではベット単位と一致）に統一する。そのうえで `uses_budget_rules=True` の戦略は残高ベースで `(max_drawdown_yen, max_drawdown_rate)` を算出（`peak_t == 0` のステップは `dd_rate = 0.0`）、`uses_budget_rules=False` の定額戦略は非クランプ累積損益（`equity_0 = 0` または `initial_bankroll_yen`）のピークからの落ち込み `max_drawdown_yen` のみを算出し、`max_drawdown_rate: float | None = None` とする（`BetRecord.bankroll_after_yen` もレース決済後残高／累積損益のどちらかを明記）。
  - (B) 全戦略でレース決済単位・非クランプ累積損益を採用し、`max_drawdown_rate` は `uses_budget_rules=True` かつ `peak_t > 0` のときのみ算出、`uses_budget_rules=False` では `None` とする。

### [MAJOR] F・L 艇を「通常外れ（0 円）」とする前提が ROADMAP の実データ確認結果と矛盾し、実払戻ベースで二重減額となる（同着払戻検証・返還集計規則も未確定）
- 該当: `plan.md` 4.1 節 1〜2（L64-70）、4.2 節（L77）、4.6 節 `RaceData`（L165）
- 理由:
  1. `plan.md` L70 は「単勝ではレース成立後の F/L/S 艇自体への投票は通常外れとなり、返還になる場合は K 側摘要や特別事象となるため、保守的に 0 円払戻とする」と記しているが、実際のボートレースでは F（フライング）・L（出遅れ）は**常に返還欠場**（外れはスタート後失格の S のみ）であり、`.claude/loop/ROADMAP.md` L93 でも実データ検証の結果として「単勝オッズ×100 と単勝払戻は 22 中 21 一致、残り 1 件は F の返還で払戻が再計算された」と明記されている。
  2. 実払戻（`payouts`）の 1 着艇の払戻額は既に F/L 返還分を差し引いて再計算されているため、F/L 艇への賭けを返還せず 0 円扱いにすると**二重のマイナス評価**になる（`flat_all` が理論値 75% から下方へずれ、ゲート 1 の回収率 105% 判定にも実運用と異なる系統バイアスが入る）。
  3. `RaceData`（L165）に各艇の `status` が無いため、バックテストのシミュレーション本体で `resolve_win_payout_yen` の `boat_status` を渡すこともできない。
  4. L77 は返還（`is_refund=True`）が発生したときに `bet_count`・`total_stake_yen`・`total_payout_yen`・`hit_rate` に含めるか除外するかが曖昧（「万一あれば記録する」のみ）。また L64 の `payouts` 整合チェックは「`win` 行が 1 行も無い場合のみ `BacktestDataError`」となっており、同着 1 着（2 艇とも `finish == 1`）で片方の払戻行だけ欠落したデータ破損を検知できない。
- 示し方:
  - 矛盾する記録: `.claude/loop/ROADMAP.md` L93（「残り 1 件は F の返還で払戻が再計算された（ページ注記『レース開始後の返還欠場等によるオッズの変動は反映されません』）」）、`boatev/train.py` L120（F/L/S は締切後事象のため対象艇 `mask=True` に残る）。
  - 反例（同着払戻欠落）: 1 号艇・2 号艇が同着 1 着（`won = (True, True, False, ...)`）なのに `payouts` に `("win", "1", 120)` しか無く `"2"` が欠落している場合、L64 の条件「1 行も無い場合」をすり抜け、2 号艇への的中ベットが 0 円外れになる。
- 取りうる選択肢:
  - (A) `RaceData` に `boat_status: tuple[str | None, ...]` を追加し、`resolve_win_payout_yen` で `race_canceled=True` または `boat_status in ("K", "F", "L")` を返還（`payout_yen = stake_yen`, `is_hit = False`, `is_refund = True`）、`boat_status == "S"` と 2 着以下を外れ（0 円）とする。返還ベットの集計規則（例: 返還は `refund_count` に計上し、回収率の分母分子・`bet_count`・`hit_rate` に含めるか除外するか。`betting.settle_bet` では `net_pnl=0`・月購入累計は戻さない既存仕様と整合）および「`won=True` の全艇が `win_payouts_by_boat` に存在し、`payout_yen > 0`・重複キーなしを検証（違反は `BacktestDataError`）」を明記する。
  - (B) 保守的近似として F/L を意図的に 0 円扱いとするなら、誤った根拠文（「通常外れ」）を訂正して二重減額になる旨と `ROADMAP.md` L93 との関係を明記し、返還集計規則と同着 `payouts` 全勝者チェックを確定させる。

### [MAJOR] `run_backtest`・`load_gate1_record`・`cli.py`・`MonthlyStats` の公開契約が未確定で、別プロセス先行テスト（W0）と実装（W1/W3）の衝突が必至
- 該当: `plan.md` 4.2 節（L82）、4.4 節（L110, L113, L116, L123）、4.5 節（L137-138, L145）、4.6 節（L152, L160-163, L183-186）、W0（L215-216）、W3（L233）
- 理由:
  W0（受入テスト）は W1・W3 とは別プロセスで先行作成されるため、以下の契約の曖昧さがそのままテストと実装の不一致・手戻りになる。
  1. **`run_backtest` の異常系（送出 vs 終了コード返却）**:
     - `period_name="test", confirm_gate1=False` のとき、`run_backtest` が終了コード `2` を返すのか例外を送出するのか不明（L152 の定数に `EXIT_USAGE = 2` は無い）。
     - `gate1_judgment.json` 既存時に `run_backtest` が `Gate1AlreadyExecutedError` を**捕捉して `1` を返す**のか、**呼び出し元へ送出する**のか不明（L116 は「`Gate1AlreadyExecutedError` を送出し、終了コード 1 で終了する」と書く一方、W3 L233 は `cli.py` 側で `TestPeriodOverlapError` を終了 2 にする点のみ列挙し `Gate1AlreadyExecutedError` に触れていない）。
     - `start`/`end` が `test` 期間と重複したとき、`run_backtest` が `TestPeriodOverlapError` を送出するのか終了 `2` を返すのかも明記されていない。
  2. **`load_gate1_record(reports_dir)` の破損 JSON 時の契約**:
     - 返り値型が `dict[str, Any] | None`（L183）のため、ファイルが「不在」のときと「存在して破損」のときの区別が書かれていない。破損時に `None` を返すと事前拒否チェックから漏れる危険がある。
  3. **CLI の `--period` 既定値と `--from`/`--to` 併用拒否の矛盾**:
     - L137 は `--period` の既定を `"valid"`、L138・L233 は `--period` と `--from`/`--to` の併用を終了 2 で拒否としている。`argparse` 上で `--period` に `default="valid"` を付けると、`boatev backtest --from 2024-07-01 --to 2024-07-31` でも `args.period == "valid"` になり全カスタム期間指定が併用エラーで拒否される。
  4. **周辺契約の未確定点**:
     - `MonthlyStats`（L82, L168）に 0 ベット月（例: `market_q` の全月）を含めるか否か、および 1 号艇欠場レースがあるときの `boat1.race_count` が「評価対象全レース数」か「1 号艇有効レース数」かが未定義。
     - `write_gate1_record_once`（L123）の `reports` 項目について、W1 単体テストでスタブ `report_writer`（L186）を注入した際の戻り値の扱い（`ReportPaths` / `None` 等）が未定義。また Windows で `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY)` を使う際は、JSON 化（`allow_nan=False`）を `os.open` より前に済ませて失敗時に空ファイルを残さないことと、`os.O_BINARY` を付けて LF 改行を守ることが重要。
- 示し方:
  - 参照箇所: `plan.md` L113 vs L152 vs L185、L116 vs L233、L137-138 vs `boatev/cli.py` L217-236（`argparse` の既定値処理）、`boatev/train.py` L592-642（既存 `run_train` は呼び出しエラーは `ValueError` 送出、実行時データ不足・エラーは捕捉して `EXIT_ERRORS = 1` 返却という規約）。
- 取りうる選択肢:
  - 4.6 節に「関数ごとの返却／送出契約表」を追加して一意化する。推奨案：
    - `check_test_period_overlap` → 重複時 `TestPeriodOverlapError` 送出
    - `load_gate1_record` → ファイル不在のみ `None`、破損・非オブジェクト JSON 時は `Gate1AlreadyExecutedError(record_path, existing=None)`（または専用例外）を送出、かつ `run_backtest` の事前検査では `record_path.exists()` で即拒否
    - `write_gate1_record_once` → 事前シリアライズ（`allow_nan=False`）のうえ `O_CREAT | O_EXCL | O_WRONLY | O_BINARY` で作成、既存時 `Gate1AlreadyExecutedError` 送出
    - `run_backtest` → `confirm_gate1=False`・`TestPeriodOverlapError`・引数不正の扱い（例: `EXIT_USAGE = 2` を返すか例外送出にして `cli.py` で 2 に変換するか）および `Gate1AlreadyExecutedError`（`run_backtest` 内で捕捉して `EXIT_ERRORS = 1` を返す）を明記し、W0 と W3 の期待を完全に一致させる
    - `cli.py` の `--period` は `default=None` として受け、未指定かつ `--from`/`--to` も未指定のときだけ `"valid"` に補完する
    - `MonthlyStats` は「評価対象レースが 1 件以上ある全月を時系列順で出力（0 ベット月も含む）」、`StrategyResult.race_count` は「全戦略共通で評価対象レース総数（または `boat1` は 1 号艇有効レース数）」、`report_writer` の戻り値が `ReportPaths` のときのみパス辞書を `reports` に記録（`None` 等は `{}`）と 1 行ずつ確定する。

### [MAJOR] ブートストラップ 10,000 回のメモリ設計が欠落しており、実データ 1 年分（約 5 万レース）でメモリ枯渇（約 12 GB）するリスクがある
- 該当: `plan.md` 4.2 節（L83-87）、4.6 節 `bootstrap_return_rate_ci`（L178）
- 理由:
  - `docs/spec.md` L65-68 は年間レース数を全 24 場で約 5 万レースと見積もっており、`valid`・`test` の各 12 か月では `flat_all`・`boat1` の賭け対象レース数 $M$ は約 50,000 になる。
  - `plan.md` L86 は「サイズ $M$ のインデックスを `n_resamples` 回（既定 10,000 回）復元抽出」とのみ記載し、チャンク分割やメモリ上限に触れていない。素直に NumPy の 2 次元配列 `rng.integers(0, M, size=(10_000, M))` で実装すると、インデックス配列（`int64`）だけで $10{,}000 \times 50{,}000 \times 8\text{ B} = 4.0\text{ GB}$、`stakes[idx]`・`payouts[idx]` の一時配列と合わせて約 12 GB の RAM を消費し、個人 Windows PC（`docs/spec.md` L17）での実データバックテスト時に `MemoryError` や激しいスワップで失敗する恐れがある。
- 示し方:
  - 試算: $M = 50{,}000$, `n_resamples = 10_000` のとき、`int64` 配列 `(10_000, 50_000)` = `4.0 GB`、`float64`/`int64` の参照配列 2 本で `+8.0 GB` = 計 `12.0 GB`（4 戦略連続実行）。
  - 仕様参照: `docs/spec.md` L17（個人の Windows PC で動かす）、L65（年間約 5 万レース）、L171（ブートストラップ 10,000 回）。
- 取りうる選択肢:
  - `bootstrap_return_rate_ci` にチャンク処理（例: 1 チャンクあたりの要素数上限を `~2_000_000`〜`5_000_000` 程度に抑える動的 `chunk_size = max(1, target_elems // M)` でループ、メモリ数十 MB 以内）を必須設計として明記し、W0/W1 にチャンク境界を跨ぐ決定論的再現性テストを追加する。

## 確認できなかったこと
- 実データの `data/processed/` および `models/` の実ファイル中身 — 不変条件（`data/raw/` 読み書き禁止、`test` 期間データ読込禁止）および本タスク前提（合成フィクスチャ検証）に従い、既存コードの契約と `state.md` 記載のみを確認した。
- 実データ 1 年分（約 5 万レース）規模での `boatev/backtest.py` 全体の所要時間・ピークメモリ — 実装前の計画評価段階のため実測は未実施。
