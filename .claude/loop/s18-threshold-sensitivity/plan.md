---
task: s18-threshold-sensitivity
status: approved
revision: 2
---

# plan — valid での閾値感度分析（ゲート 1 前の判断材料）。既定の閾値が崖の縁にいないかを、valid だけで、モデル・T・α・β を固定して確かめる

## 1. 背景と偵察の結果（plan の前提）

- **背景（brief.md）**：s16 の valid バックテスト（既定閾値）は上限なし 17,687 件・回収率 140.09%。s17 の時点点検でリークなしと判定。ゲート 1（テスト期間は一度だけ）の前に、2026-12-22 利用者決定：**valid の範囲で閾値の感度分析をしてから閾値を決める**。目的は最適化ではなく「既定値が崖の縁にいないか」の確認。valid でピークを拾うチューニングはしない
- **brief.md「承認済みの方針」（原文の要約。全文は `.claude/loop/s18-threshold-sensitivity/brief.md`）**：
  1. valid 期間（2024-07-01〜2025-06-30）のみで、閾値を 1 つずつ振ってバックテスト結果を比べる。モデル・α・β・T は s16 の本番のまま固定
     - EV 閾値：1.00 / 1.05 / 1.10（既定）/ 1.15 / 1.20 / 1.30
     - p* 下限：0.00 / 0.03 / 0.05（既定）/ 0.08 / 0.10
     - オッズ上限：20 / 30 / 50（既定）/ 100 / 上限なし
     - ケリー係数：0.10 / 0.25（既定）/ 0.50（上限なし評価では主に賭け金配分に効く）
     - 閾値を振る手段が無ければ、タスクフォルダ内の分析スクリプトで既存の backtest 部品を呼ぶ。本番コードの閾値既定値は変えない
  2. 各条件の指標：ベット数、回収率、95%CI、的中率、純利益、最大 DD。評価は上限なし・仮想資金 50,000 円（ゲート 1 判定と同じ形）を主とし、月 1 万円上限ありの件数・回収率も併記
  3. あわせて：EV 帯別（1.10-1.20 / 1.20-1.50 / 1.50-2.00 / 2.00 以上）の件数と回収率（既定閾値のベット集合の中で）、月別回収率のばらつき（既定値）、ゲート 1 の 3 条件（回収率 105% 以上・1,000 件以上・CI 下限 95% 以上）に対する各条件の余裕
  4. 結論：既定値のままか、変えるならどの値が妥当かの推奨と理由を report.md に書く（最終決定は利用者）。推奨は「崖の縁でないこと」と「件数の確保」を根拠にし、valid 回収率の最大化を根拠にしない
  5. コード変更は原則なし。ROADMAP に s18 節、vault-notes.md。コミット・push は記録類のみ
- **受入基準（brief.md 原文）**：① 上記 4 種の感度表と EV 帯別・月別の数値が report.md にある ② 既定値の条件で s16 の結果（上限なし 17,687 件・140.09%）が再現できること（再現しない場合は理由を明記）③ 既存テストが壊れていないこと（コード変更が無ければ pytest は省略可。変更したら ruff 緑・pytest 全通過、basetemp は boatev-pytest-base-s18）
- **やらないこと（brief.md 原文）**：テスト期間（2025-07〜2026-06）のデータでの評価・バックテスト・値の分布確認。ゲート 1 の実行。本番の閾値既定値・モデルの変更。再学習。today の実データ実行、取得コマンド、parse / pageparse / features の再実行。main へのマージ
- **偵察で確かめた事実**：
  - 閾値を振る口は CLI にも設定にも無い。`boatev/backtest.py:1688` `run_backtest` は `betting.BettingRules.from_config(cfg)`（`:1772`）でしか rules を作らない
  - `run_backtest` の中身は、`model.load_fundamental(cfg.models_dir)`・`blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)`（`:1798-1799`）→ `_load_races_for_range(cfg, *, period_label, start_date, end_date, fm, bm) -> (list[RaceData], data_summary)`（`:1347`）→ `simulate_backtest(races, *, rules, initial_bankroll_yen, virtual_bankroll_yen, period_name, start_date, end_date, executed_at, model_sha256, temperature, alpha, beta, data_summary, bootstrap_resamples, bootstrap_seed, include_gate1)`（`:1042`、呼び出しは `:1823-1840`）→ report_writer。`simulate_backtest` はファイルを書かず、rules 以外の入力が同じなら結果は決定的（ブートストラップは seed 固定）
  - `simulate_backtest` は 5 戦略を全部回す。上限なし `model_blend_uncapped`（`_simulate_uncapped_strategy`、`:921`：`betting.select_candidate` → `compute_stake_yen(remaining_monthly_yen なし)` → 単位未満は見送り → 実払戻、仮想資金は `max(0, 資金+払戻−賭け金)`）と上限あり `model_blend`（`_simulate_budget_strategy`、`:849`：`decide_bet → apply_bet → settle_bet`、初期資金 = `initial_bankroll_yen` 省略時 `rules.effective_monthly_yen` = 10,000 円）。`flat_all`・`boat1` は rules の閾値に依らない
  - `betting.BettingRules`（`boatev/betting.py:126`、frozen dataclass、`__post_init__` で値域検証）：`ev_min >= 1.0`、`0 <= p_min <= 1`、`odds_max` は有限で `> 1.0`（`:149-151`、**無限大は不可**）、`0 < kelly <= 1`。`dataclasses.replace(base, ev_min=...)` で検証付きの複製を作れる
  - 買い目の選び方（`betting.py:397-418`）：`p* >= p_min`・`1 < o <= odds_max`・`EV = p*×o >= ev_min`（Decimal）を満たす艇のうち EV 最大の 1 艇。**p_min・odds_max を変えると、同じレースで選ばれる艇が替わりうる**（EV 最大の艇が条件から外れたら次の艇）。ev_min だけを変えたときは、賭けるレースの集合だけが変わる（選ぶ艇は同じ）
  - 賭け金（`betting.py:435-470`）：`min(資金×k×(p*o−1)/(o−1), 資金×0.02, 1,000 円)` を 100 円単位で切り捨て
  - **偵察の気づき**：s16 の上限なし 50,000 円は 17,687 件で賭け金合計 17,576,200 円＝平均 994 円。仮想資金が増えるので、ほぼ全件が 1 点上限 1,000 円で頭打ち → ケリー係数は上限なし評価ではほとんど効かない見込み。上限ありでは初期 10,000 円・月 1 万円の予算の中で効く
  - `backtest.evaluate_gate1(strategy) -> Gate1Result`（`:595`）は StrategyResult だけを見る純粋関数（`checks`・`actuals`・`passed`）。ゲート 1 の記録（`gate1_judgment.json`）は `run_backtest` の test 期間でしか書かれず、`simulate_backtest` は書かない
  - `backtest.bootstrap_return_rate_ci(pairs, *, n_resamples, seed, ci_level)`（`:518`）は (賭け金, 払戻) の列から回収率の CI を出す（帯別の CI に使える）
  - `StrategyResult`（`:254`）：`bet_count`（返還を除く）・`hit_count`・`refund_count`・`total_stake_yen`・`total_payout_yen`・`net_profit_yen`・`return_rate`（賭け金加重＝払戻合計／賭け金合計）・`hit_rate`・`max_drawdown_yen`・`max_drawdown_rate`・`bootstrap_ci`・`monthly`（`MonthlyStats` の列）・`bets`（`BetRecord`：`race_id`・`boat`・`p_star`・`odds`・`ev`・`stake_yen`・`payout_yen`・`is_hit`・`is_refund`・`bankroll_after_yen` など）・`skip_counts`
  - `parse.read_processed`（`boatev/parse.py:369`）は start・end の両方を渡すと各日の `<YYYYMMDD>.parquet` を直接組んで読む（走査しない）。boatev の parquet の読み出しは `pq.read_table`・`pq.read_schema` だけ（s17 の W4 と同じ。`parse.py:215,433`、`features.py:457,580`、`pageparse.py:229,248`）
  - s17 の `audit_ablation.py` に日付の番人（`pq.read_table`・`read_schema` を包み、ファイル名の日付が 2025-07-01 以降なら `BaseException` 直下の例外）の実装例がある
  - pandas は venv に無い。ruff はリポジトリ全体（`.claude/loop/*.py` を含む、line-length 100、select E,F,I,UP,B）を見る。pytest は `testpaths = ["tests"]`

## 2. 受入基準（受入テスト）

分析タスクなので、受入テストは「分析スクリプトが ruff 2 本を通り、実データで exit 0 で走り、下の項目を出力ファイルに出す。自己検査（再現・番人・本番の sha256・設定の既定値・I1〜I5）に 1 つでも失敗したら exit 1。集計と判定の関数は `--selftest`（S1〜S4）で合成入力に対して確かめる」。数そのものの良し悪しは判定の材料で、合格条件ではない。

| # | 基準 | 担保する検証 | work-item |
|---|---|---|---|
| A1 | 4 種の感度表（EV 6 値・p* 5 値・オッズ上限 5 値・ケリー 3 値）。各条件で上限なし 50,000 円の件数・回収率・95%CI・的中率・純利益・最大 DD（円と率）、上限ありの件数・回収率・CI・純利益 | `sensitivity.py` → `sensitivity.txt` の §2（表）と `sensitivity.json`。本体が report.md に転記 | W1・W2 |
| A2 | 既定値で s16 を再現：上限なし・上限ありの全項目が §5 の s16 の値と一致（整数は完全一致、率は 1e-12 以内） | `sensitivity.txt` の §1（項目ごとの一致／不一致）。1 つでも不一致なら exit 1（出力は最後まで書く） | W1 |
| A3 | ゲート 1 の 3 条件に対する各条件の余裕（回収率 −105pt、件数 ÷1,000、CI 下限 −95pt、PASS/FAIL） | `sensitivity.txt` の §2 の列。自己検査 I5（PASS/FAIL が `evaluate_gate1` と一致） | W1 |
| A4 | 既定との差分ベット（各条件で既定に無いベット・既定にあって消えたベットの件数・的中率・回収率・定額換算回収率） | `sensitivity.txt` の §3。自己検査 I3・I4、`--selftest` の S2 | W1 |
| A5 | EV 帯別（既定のベット集合、上限なし）：4 帯の件数・的中率・回収率（賭け金加重）・定額換算回収率・CI、全体に占める賭け金と純利益の割合 | `sensitivity.txt` の §4。自己検査 I1、`--selftest` の S1 | W1 |
| A6 | 月別（既定）：12 か月の上限なしの件数・回収率・純利益、上限ありの件数・回収率。ばらつきの要約（平均・標本標準偏差・最小・最大・105% 未満と 100% 未満の月数） | `sensitivity.txt` の §5。自己検査 I2、`--selftest` の S3 | W1 |
| A7 | plan §3 の判定の規則を全条件に機械的に当てはめた結果（各値の G・C・N1・N2・安定・候補になれる、掃引ごとの結論） | `sensitivity.txt` の §6。自己検査 I5、`--selftest` の S4 | W1 |
| A8 | テスト期間の値を読まない：日付の番人と、開いた parquet の数・表ごとの日付の最大値の出力（最大が 2025-06-30 以下） | `sensitivity.txt` の §8。番人の例外で止まれば exit 1 | W1 |
| A9 | 本番のモデル・設定を変えない：models/ の 3 ファイルと config.yaml の sha256 が実行の前後で §5 の値と一致。config.yaml の betting・budget が既定値 | `sensitivity.txt` の §0・§8。不一致なら exit 1 | W1 |
| A10 | 推奨と理由（既定のままか、変えるならどの値か。根拠は崖の縁でないことと件数の確保）、140% の読みの注意 | `report.md` | W2 |
| A11 | 既存の検証ゲートが緑 | ruff check・ruff format --check（新しいスクリプトを含む）exit 0。`boatev/`・`tests/` は変えない。最後に pytest を 1 回（basetemp `boatev-pytest-base-s18`、brief では省略可だが安価なので回す） | 全体 |

## 3. 判定の基準（走らせる前に決めておく。valid の数を見てから変えない）

各掃引の**すべての値 v** に同じ規則を当てはめる（既定だけでなく、候補になりうる値も同じ表で判定できるようにする）。数値はすべて上限なし・仮想資金 50,000 円の結果。

- **隣**：掃引の並び（§1 の値の順）で v のすぐ前後の値。端の値（EV 1.00・1.30、p* 0.00・0.10、オッズ 20・上限なし、ケリー 0.10・0.50）は隣が 1 つだけ
- **G(v)（ゲート 1 の 3 条件）**：v が valid で回収率 ≥ 105%・件数 ≥ 1,000・CI 下限 ≥ 95% をすべて満たす。`backtest.evaluate_gate1(v の上限なし StrategyResult).passed` と同じ
- **C(v)（件数の確保）**：v の件数 ≥ 2,000（ゲート 1 の基準の 2 倍。テスト期間で件数が半分になっても 1,000 件を割らない目安）
- **N1(v)**：v のすべての隣 u で G(u)
- **N2(v)（滑らかさ）**：v のすべての隣 u で |回収率(u) − 回収率(v)| ≤ h(v)。h(v) は **v 自身の** 95%CI の半幅（(上限 − 下限)/2。s16 の既定では 5.40pt）
- **安定(v)**：G(v) ∧ C(v) ∧ N1(v) ∧ N2(v)
- **候補になれる(v)**：安定(v) ∧ v が端でない（両側の隣で確かめられた値だけを候補にする）
- **崖の縁でない**：4 種すべての掃引で、既定が安定（既定はどの掃引でも端でないので、両隣で確かめられる）
- **推奨の決め方**：
  - 既定が 4 種すべてで安定なら、**既定のまま**を推奨する。valid の回収率がより高い値があっても、それを理由に変えない
  - ある掃引で既定が安定でなければ、その掃引の「候補になれる値」のうち、並びの位置で既定に最も近い値を推奨候補とする（等距離で 2 つあれば両方を挙げる）。候補になれる値が無ければ「その掃引に安定した値が無い」とする。どちらも理由と件数（上限なし・上限あり）を添えて要判断に積み、自分では決めない
- **読みの補助（判定には使わない）**：差分ベット（出力 §3）の回収率、EV 帯別、月別のばらつき、上限ありの数。崖の縁の判定は上の規則だけで決め、補助の数は report の説明に使う
- **ケリー係数の読み**：上限なし 50,000 円では賭け金がほぼ 1 点上限で頭打ちになる見込みなので、上限なしの回収率の差は小さいはず。上限ありの件数・回収率（予算の消化のされ方）を主に読む。判定は他と同じく上限なしで当てはめる

## 4. 仮決めした解釈（外れた場合の影響）

1. **「上限なし」のオッズ上限は `odds_max = 1e9`**（`BettingRules` は有限値を要求するため）。valid のオッズの最大値が 1e9 未満であることをスクリプトで確かめて出力する（外れたら：実際は上限がかかる。最大値の出力で分かる）
2. **振るのは 1 つずつ、他は既定**（brief どおり）。組み合わせ（2 次元の格子）は作らない（外れたら：交互作用を見落とす。brief が求めていない）
3. **上限あり（`model_blend`）の初期資金は 10,000 円**（`initial_bankroll_yen` 省略時の `rules.effective_monthly_yen`。s16 の 2 回の実行と同じ）。仮想資金 50,000 円は上限なし戦略だけに渡す（s16 の `--virtual-bankroll 50000` と同じ）
4. **ブートストラップは 10,000 回・seed 42・95%**（s16・spec と同じ）。帯別の CI も同じ設定で、帯ごとに `bootstrap_return_rate_ci` を呼ぶ（1 レース 1 点なのでベット単位＝レース単位）
5. **回収率は賭け金加重（払戻合計 ÷ 賭け金合計）が主**（backtest の定義）。EV 帯別と差分ベットには「定額換算回収率」（ベットごとの払戻 ÷ 賭け金の平均。100 円ずつ賭けた場合に相当）も併記し、ケリーの配分の影響を分けて見る
6. **差分ベットのキーは (race_id, boat)**。既定に無いベットはその条件の賭け金・払戻で、既定から消えたベットは既定の賭け金・払戻で数える。返還（is_refund）は件数から除き、別に返還件数を出す
7. **EV 帯の境界は下端を含み上端を含まない**（1.10 ≤ EV < 1.20 など。2.00 以上は上端なし）。EV は `BetRecord.ev`（`float(p*×o)`。上限なしでは `float(cand.ev)`）。既定のベットに EV < 1.10 の確定ベットがあれば exit 1（選別の前提が崩れている）
8. **N2 の尺度は v 自身の CI の半幅**（v の回収率の推定の誤差の大きさ）。隣の条件は v とベットの大半を共有するので、差の CI は半幅より狭いはずで、N2 は甘めの基準になる。だから補助として差分ベットの回収率を併記する（外れたら：小さな急変を見逃す。差分ベットで補う）
9. **valid の数は楽観を含む**：T・α・β は valid で推定している（s16）。感度は条件間の相対比較として読み、絶対値の見込みにしない（report に書く）
10. **端の値は候補にしない**：片側の隣しか無い値は、台地の上にあるかを両側で確かめられないため（外れたら：端の値が本当は安定でも推奨に上がらない。表には安定かどうかを出すので利用者は見られる）

## 5. 制約・参照値

- **本番の sha256（開始時。スクリプトの定数）**：
  - `models/fundamental.txt` `2ac39f5561066fa30eae1dc494662bf7d429c08cc9509ac9fa7f7f47b57ab2dc`
  - `models/fundamental.json` `f3ff1439fa7636b1f82c23955738b895da1b83899dc77b91e51a5654b9afb9bf`
  - `models/blend.json` `a3f5ef5627df6f735141642f515510f3d5be95c2c024ce63dcd82e19997c9875`
  - `config.yaml` `7697d558e8a7071de1ebf8a1f9e36ab11b6aa361af070dead6f5427c49b96baa`
- **s16 の参照値**（`reports/valid_20261222_170049/summary.csv`、既定・`--virtual-bankroll 50000`。スクリプトの定数にする）：
  - `model_blend_uncapped`：race_count 52378、bet_count 17687、hit_count 5065、refund_count 82、total_stake_yen 17576200、total_payout_yen 24621670、net_profit_yen 7045470、return_rate 1.4008528578418544、hit_rate 0.2863685192514276、max_drawdown_yen 55700、max_drawdown_rate 0.2789213668176204、ci_lower 1.346913982588205、ci_upper 1.4549909428329473、skip_no_valid_runners 0、skip_no_qualifying_candidate 34609、skip_below_min_unit 0、last_bet_date 2025-06-30
  - `model_blend`：bet_count 292、hit_count 83、refund_count 1、total_stake_yen 119600、total_payout_yen 177410、net_profit_yen 57810、return_rate 1.483361204013378、hit_rate 0.2842465753424658、max_drawdown_yen 11090、max_drawdown_rate 0.18144633507853403、ci_lower 1.1121251178937923、ci_upper 1.8955857800690976、skip_daily_stop_loss 1980、skip_monthly_budget_exhausted 49430、skip_no_valid_runners 0、skip_no_qualifying_candidate 623、skip_below_min_unit 52
  - 段階 1・2：temperature 1.3617393769882413、alpha 0.756281365554796、beta 0.2999007063137518、log_loss blend 1.1935058992589398・model_only 1.200849681241218・market_only 1.2601578399851328
  - 比較対象（参考の照合）：flat_all bet_count 312232・return_rate 0.6917436393451024、boat1 bet_count 51921・return_rate 0.9136206929758672、market_q bet_count 0
- 既定の閾値（`config.yaml`、スクリプトで確かめる）：ev_min 1.10、p_min 0.05、odds_max 50.0、kelly 0.25、bet_cap_fraction 0.02、bet_cap_yen 1000、unit_yen 100、monthly_yen 10000、daily_stop_fraction 0.10
- 既存 ADR・決定：ゲート 1 は上限なし（`model_blend_uncapped`）で判定し、上限ありは参考（2026-12-14 利用者決定、s11）。閾値は検証期間だけで決め、テスト期間では動かさない（spec「検証」）。ゲート 1 の記録を作る経路（`run_backtest` の test 期間）を通らない
- Gotcha（s17）：boatev の中の parquet 読み出しにはスクリプト側の日付の番人が効かない → `pq.read_table`・`pq.read_schema` を包む。番人の例外は `BaseException` 直下の独自の型（boatev の `except Exception`・`except (… OSError, ValueError)` で握りつぶされない）
- リポジトリ規約：パスは pathlib、pickle 不使用、ネットワークに出ない、`data/`・`models/`・`reports/` に書かない

## 6. work-item

### W1 分析スクリプト `sensitivity.py`（implementer）

- 置き場所：`.claude/loop/s18-threshold-sensitivity/sensitivity.py`。使い方：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -X utf8 .claude/loop/s18-threshold-sensitivity/sensitivity.py [repo] [--sweeps ev,pmin,odds,kelly|none] > sensitivity.txt`
  - `repo` は位置引数（既定 `.`）。`--sweeps` の既定は全部。`none` なら既定の条件だけ（再現の確認用の短い実行）
  - 標準出力＝報告本文（markdown の表）。経過時間などの揺れる値は標準エラーにだけ出し、標準出力は同じ入力なら毎回バイト単位で同じにする
  - 標準出力の表に出す集計値をすべて `sensitivity.json`（スクリプトと同じフォルダ。UTF-8・`ensure_ascii=False`・`indent=1`）にも書く。**集計値だけ**で、ベット単位・レース単位の明細（race_id・個々のオッズ・払戻）は入れない（json と txt はコミットする記録類なので、公式データそのものを入れない）。書くのはこの 1 ファイルだけ（パスがスクリプトのフォルダの下であることを assert）
  - `--selftest`：データ・モデル・設定を読まずに、下の S1〜S4 を小さな合成入力で確かめて exit 0/1（`tests/` は変えない）
- 手順：
  1. **番人**：s17 と同じ方式で `pyarrow.parquet.read_table`・`read_schema` を包む。ファイル名が `YYYYMMDD.parquet` で日付が 2025-07-01 以降なら `TestPeriodAccess(BaseException)` を送出。開いた回数と（表名, 日付）を記録
  2. **本番の確認（前）**：§5 の 4 ファイルの sha256 を計算し定数と照合。不一致なら何も読まずに exit 1
  3. **設定**：`config.load_config(repo/"config.yaml")` → `base = betting.BettingRules.from_config(cfg)`。§5 の既定の閾値と全項目を照合（不一致なら exit 1）
  4. **期間**：`split.DEFAULT_PERIODS` の `valid` を使い、2024-07-01〜2025-06-30 であること・終わりが 2025-07-01 より前であることを assert
  5. **モデル**：`model.load_fundamental(cfg.models_dir)`、`blend.load_blend(cfg.models_dir, fundamental=fm, verify_fundamental=True)`。`fm.meta["model_sha256"]` が §5 の fundamental.txt の sha256 と一致することを確かめる
  6. **データ**：`backtest._load_races_for_range(cfg, period_label="valid", start_date=..., end_date=..., fm=fm, bm=bm)` を **1 回だけ**呼ぶ。races の件数・data_summary・全艇のオッズの最大値（NaN・None を除いて取る）を出す。最大値 < `ODDS_MAX_NONE`（1e9）を assert
  7. **条件**：既定（base）と、§1 の各掃引の既定以外の値（EV 5・p* 4・オッズ 4・ケリー 2 ＝ 15 条件）。rules は `dataclasses.replace(base, <項目>=<値>)`。各条件で `backtest.simulate_backtest(races, rules=rules, virtual_bankroll_yen=50_000, period_name="valid", start_date=..., end_date=..., executed_at="s18", model_sha256=..., temperature=fm.temperature, alpha=bm.alpha, beta=bm.beta, data_summary=..., bootstrap_resamples=10_000, bootstrap_seed=42, include_gate1=False)`（`initial_bankroll_yen` は渡さない＝10,000 円）。既定の結果は 1 回だけ計算して各掃引の既定の行に使い回す
     - **メモリ**：`flat_all` は 1 条件で約 31 万件の `BetRecord` を持つので、`BacktestResult` を条件をまたいで持たない。条件ごとに、表に要る集計値（上限なし・上限ありの `StrategyResult` の数、`evaluate_gate1` の結果）と、上限なしの確定・返還ベットの軽い明細（race_id, boat, stake_yen, payout_yen, is_hit, is_refund, ev, odds, p_star）だけを残して結果を捨てる。既定の条件だけは §1 の照合（flat_all 等を含む）・§4・§5 を済ませてから捨てる
  8. **出力**（標準出力、この順）：
     - §0 実行条件：期間、model_sha256、T・α・β、races・rows・days、既定の閾値、仮想資金 50,000 円・上限ありの初期資金 10,000 円、ブートストラップの設定、valid のオッズの最大値と `ODDS_MAX_NONE`、開始時の sha256 照合の結果
     - §1 再現：§5 の s16 の各項目について「今回 / s16 / 一致」。整数は `==`、率は `abs(差) <= 1e-12`。対数損失（`result.log_loss`）と T・α・β、flat_all・boat1・market_q の件数と回収率も照合する
     - §2 感度表（掃引ごとに 1 表、既定の行に印）：列＝値、上限なし｛件数、回収率%、CI 下限%、CI 上限%、的中率%、純利益円、最大 DD 円、最大 DD 率%、返還件数、平均賭け金円、賭け金が 1 点上限（`bet_cap_yen`）ちょうどの割合%、見送り（候補なし・100 円未満）｝、ゲート 1 の余裕｛回収率 −105（pt）、件数 ÷1,000（倍）、CI 下限 −95（pt）、PASS/FAIL（`evaluate_gate1`）｝、上限あり｛件数、回収率%、CI 下限%、CI 上限%、純利益円、見送り（月予算切れ・日次損切り）｝。1 行が長ければ、上限なし＋余裕の表と上限ありの表に分けてよい
     - §3 既定との差分ベット（既定以外の 15 条件）：キー (race_id, boat) で、既定に無い確定ベット｛件数、的中率%、回収率%（その条件の賭け金）、定額換算回収率%｝、既定から消えた確定ベット｛同、既定の賭け金｝、両方に共通する件数、同じレースで艇が替わったレース数
     - §4 EV 帯別（既定・上限なし）：帯 1.10-1.20 / 1.20-1.50 / 1.50-2.00 / 2.00+ ごとに｛件数、的中数、的中率%、平均オッズ、平均 p*、賭け金合計、払戻合計、回収率%（賭け金加重）、定額換算回収率%、CI 下限%・上限%（`bootstrap_return_rate_ci`、10,000 回・seed 42）、賭け金の割合%、純利益の割合%、返還件数｝と合計行。EV < 1.10 の確定ベットがあれば exit 1
     - §5 月別（既定）：12 か月の上限なし｛件数、回収率%、純利益円｝と上限あり｛件数、回収率%｝。上限なしの月別回収率の平均・標本標準偏差・最小（月）・最大（月）・105% 未満の月数・100% 未満の月数（件数 0 の月は回収率なしとして除外し、その数も出す）
     - §6 判定（plan §3 の規則）：掃引ごとに全値の表｛値、端か、件数、回収率%、CI 半幅 h(v)（pt）、G、C、隣ごとの |Δ回収率|（pt）、N1、N2、安定、候補になれる｝と、掃引ごとの結論（既定が安定か。安定でなければ推奨候補（候補になれる値のうち並びの位置で既定に最も近い値、等距離なら両方）または「安定した値が無い」）、最後に全体の「崖の縁でない：はい／いいえ」と推奨（既定のまま／要判断）
     - §7 自己検査の結果（I1〜I5 の各項目の 成立／不成立）
     - §8 番人と本番の確認（後）：read_table・read_schema の回数、表ごとの日付の最大値と全体の最大値、4 ファイルの sha256 の再照合
  9. **自己検査（本実行で毎回。外れたら exit 1）**：
     - I1：EV 帯 4 つの件数・的中数・返還件数・賭け金合計・払戻合計の和が、既定の上限なし `StrategyResult` の `bet_count`・`hit_count`・`refund_count`・`total_stake_yen`・`total_payout_yen` と一致。EV < 1.10 の確定ベットが 0 件
     - I2：月別（上限なし・上限ありとも）の件数・賭け金・払戻の和が全体と一致し、月が 2024-07〜2025-06 の 12 か月そろっている
     - I3：各条件の差分で「共通 + 追加 = その条件の bet_count」かつ「共通 + 消失 = 既定の bet_count」
     - I4：ev_min だけを振った条件では「艇が替わったレース数 = 0」（`betting.py:408-416` から導ける性質。条件を満たす艇の中の EV 最大は、ev_min を動かしても同じ艇）。あわせて、EV を下げた条件の「消失」はその条件の 100 円未満の見送り件数以下、EV を上げた条件の「追加」は既定の 100 円未満の見送り件数以下（仮想資金の推移が条件で違うので、選ばれる艇が同じでも 100 円未満の見送りだけは条件ごとに変わりうる。それ以外の理由で集合がずれたら誤り）。いずれも返還を除いた確定ベットで数える
     - I5：全条件で G(v)（スクリプトの計算）が `evaluate_gate1(...).passed` と一致。既定の行の値が §2 の各掃引で同じ
  10. **`--selftest`（合成入力。データを読まない）**：
     - S1：EV 帯の振り分けと集計（境界 1.10・1.20・1.50・2.00 ちょうどの値がどの帯に入るか、返還の除き方、賭け金加重と定額換算の回収率）を手計算の期待値と照合
     - S2：差分ベット（追加・消失・共通・艇が替わったレース）を手で作った 2 つのベット集合で照合
     - S3：月別の要約（平均・標本標準偏差・最小・最大・105% 未満と 100% 未満の月数、件数 0 の月の除外）を手計算と照合
     - S4：plan §3 の判定（端の値の隣が 1 つ、N2 が v 自身の半幅で判定されること、候補の選び方の等距離の場合、安定した値が無い場合）を合成の (件数, 回収率, CI) の並びで照合
  11. **終了コード**：自己検査（sha256 前後・設定・期間・モデル sha・オッズ最大値・§1 の再現・I1〜I5）がすべて通れば 0、どれかが失敗すれば 1（§1・I1〜I5・sha256 の後の不一致は、出力を最後まで書いてから 1）。番人の例外は捕まえずに落とす（exit 1 相当）
- 満たす受入基準：A1〜A9
- 担保する検証：
  - ruff check・ruff format --check がリポジトリ全体で exit 0
  - `--selftest` が exit 0（S1〜S4 がすべて成立）
  - `--sweeps none` の短い実行が exit 0 で、§1 が全項目一致、I1・I2 が成立、§8 の日付の最大が 2025-06-30 以下、sha256 が前後一致（implementer が実行して報告。本体が再実行して確かめる）
  - `--sweeps ev` の実行で I3・I4・I5 が成立（implementer が時間の許す範囲で実行。全条件の本実行は W2 で本体が行う）
- 壊しうる既存挙動：なし（`boatev/`・`tests/` を変えない。書くのは sensitivity.json だけ）
- 書き方の注意：boatev の非公開関数（`_load_races_for_range`）を使う理由を docstring に書く（閾値を振る公開の口が無い。`run_backtest` は rules を cfg からしか作らない）。選手名などの個人の情報は出力しない（race_id・艇番・数値だけ）

### W2 本実行と記録（本体）

- `sensitivity.py` を全条件で実行 → `sensitivity.txt`・`sensitivity.json`。exit 0 と §1 の全一致・§7（I1〜I5）・§8 の確認を見る
- **§1 が一致しなかったとき**：どの項目がずれたかで原因を切り分ける（T・α・β・対数損失がずれた → モデルや features が s16 の後に変わった：models/ と processed の更新時刻を見る。上限なし・上限ありの件数や賭け金だけがずれた → 閾値・設定・シミュレーションの差：config.yaml と rules の出力を見る。CI だけがずれた → ブートストラップの設定）。原因が分かり感度の比較に影響しない（条件間の相対比較が同じ入力で行われている）なら、理由を report.md に明記して記録を続ける。分からなければ要判断に積み、感度の結論は出さない
- **コミット対象**：`.claude/loop/s18-threshold-sensitivity/` の brief.md・plan.md・review-*.md・state.md・sensitivity.py・sensitivity.txt・sensitivity.json（集計値のみ）・report.md・vault-notes.md と `.claude/loop/ROADMAP.md`。`__pycache__/` はコミットしない。`data/`・`models/`・`reports/`・`config.yaml` は .gitignore のまま
- `report.md`：要判断 / 変更 / 発見。4 種の感度表・差分ベット・EV 帯別・月別・ゲート 1 の余裕を転記し、§3 の判定の当てはめと推奨（既定のまま、または候補と理由）を書く。valid の数の楽観（§4 の 9）と、確定オッズでの判定（s16・s17 からの既知）に触れる
- `vault-notes.md`（ADR・Gotcha の下書き）、ROADMAP（ヘッダ、s18 節、ループ外の「閾値」項目の更新）、`state.md`
- 担保する検証：全体差分の評価（code-reviewer に report.md と sensitivity.txt・json を照合させる）。ruff 2 本と pytest 1 回

## 7. スキーマ変更

なし（データ・モデル・設定・コードのどれも変えない）

## 8. やらないこと

- テスト期間（2025-07-01〜2026-06-30）のデータでの評価・バックテスト・値の分布確認。ゲート 1 の実行（`run_backtest` を呼ばない）
- 本番の閾値既定値（config.yaml・config.example.yaml・`betting.BettingRules` の既定）・モデルの変更。再学習。T・α・β の再推定
- 閾値の組み合わせ（多次元の格子）や、valid の回収率を最大にする値の探索
- 仮想資金（50,000 円）や 1 点上限額（bet_cap_fraction・bet_cap_yen）・月予算・日次損切りの感度（brief の 4 種に含まれない）
- today の実データ実行、取得コマンド、parse / pageparse / features の再実行
- `boatev/`・`tests/`・`docs/spec.md` の変更、main へのマージ

## 9. 改訂履歴

- revision 2（2026-12-22、`review-plan-1.md` への対応）：
  - MAJOR-1 → 自己検査 I1〜I5（帯・月・差分の和の一致、ev_min だけの性質、G と `evaluate_gate1` の一致）と `--selftest`（S1〜S4）を W1 に追加。受入基準 A3〜A7 の検証欄に対応を書いた
  - MAJOR-2 → §3 を「全値に同じ規則（G・C・N1・N2、h(v) は v 自身の CI 半幅、端は隣 1 つで候補にしない）」に一般化し、§6 で全値に当てはめて出す。候補の選び方（並びの位置で最も近い、等距離なら両方、無ければ「安定した値が無い」）を明記
  - MINOR → 半幅 5.40pt、`from_config` の行 `:1772`、§1 不一致時の W2 の分岐、メモリ（結果を条件ごとに捨てる）、オッズ最大値の NaN 除外、json は集計値のみでコミット対象を明記、件数の確保を C(v) に一本化
- revision 2 の承認（`review-plan-2.md`、APPROVE、MINOR 2）：§4 の番号の並びを 9 → 10 に、§2 冒頭の要約に I1〜I5 と `--selftest` を足した（内容の変更なし）
