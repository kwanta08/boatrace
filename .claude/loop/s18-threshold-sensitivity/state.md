---
task: s18-threshold-sensitivity
updated: 2026-12-22 23:20
---

# s18-threshold-sensitivity（valid での閾値感度分析）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準（4 種の感度表と EV 帯別・月別の数値が report.md にある。既定値で s16 の結果（上限なし 17,687 件・140.09%）が再現する。既存テストが壊れていない）。記録類のコミット・push、ROADMAP s18 節、vault-notes.md
- 不変条件：
  - **テスト期間（2025-07-01〜2026-06-30）と 2026-07 以降のデータで評価・バックテスト・値の分布確認をしない。値も読まない**（分析スクリプトは日付の番人で 2025-07-01 以降の parquet を開かない）。ゲート 1 を実行しない
  - **本番の閾値既定値（config.yaml・config.example.yaml・betting.py の既定）とモデル（`models/`）を変えない。再学習しない**。閾値はスクリプトの中で `BettingRules` の複製を作って振る
  - `boatev/`・`tests/` を変えない（分析スクリプトはタスクフォルダ内）。`reports/`・`models/`・`data/` に書かない
  - today の実データ実行・取得コマンド・parse / pageparse / features の再実行をしない
  - main へマージしない。`.venv` を再作成しない。コミットは記録類のみ
  - valid の回収率の最大化を推奨の根拠にしない（目的は「既定値が崖の縁にいないか」の確認）

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `f4eccd2`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s18-threshold-sensitivity/`
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer(sonnet),plan-reviewer(opus),code-reviewer(opus)}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認（21:52）
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s17 と同じ）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14）。pandas は入っていない（pyarrow・numpy と標準ライブラリで書く）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s18
```
- スクリプトの実行は `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -X utf8 .claude/loop/s18-threshold-sensitivity/sensitivity.py . > .claude/loop/s18-threshold-sensitivity/sensitivity.txt`
- 重い読み込み（バックテスト）と pytest を同時に走らせない

## 偵察の要点

- 開始時点：HEAD `f4eccd2`、作業ツリーは未追跡 `.claude/loop/s18-threshold-sensitivity/`（brief.md のみ）
- 本番の sha256（開始時、s17 の開始時と同じ）：models/fundamental.txt `2ac39f55…b2dc`、fundamental.json `f3ff1439…b9bf`、blend.json `a3f5ef56…9875`、config.yaml `7697d558…6baa`（全桁は plan §5）
- config.yaml の betting は既定どおり（ev_min 1.10・p_min 0.05・odds_max 50・kelly 0.25・bet_cap_fraction 0.02・bet_cap_yen 1000・unit_yen 100、budget monthly_yen 10000・daily_stop_fraction 0.10）
- 閾値を振る手段は CLI・設定に無い（`run_backtest` は cfg からしか rules を作らない）→ スクリプトで `backtest._load_races_for_range` を 1 回、`backtest.simulate_backtest(races, rules=dataclasses.replace(base, ...))` を条件ごとに呼ぶ
- `BettingRules` は `odds_max` に有限値を要求（`betting.py:149`）→「上限なし」は十分大きい有限値で表す
- s16 の 50,000 円の結果は `reports/valid_20261222_170049/summary.csv` に全桁で残っている（plan §5 に写した）
- **偵察の気づき**：上限なし 50,000 円の既定は 17,687 件で賭け金合計 17,576,200 円＝平均 994 円。仮想資金が増えるので、ほぼ全件が 1 点上限 1,000 円で頭打ち → ケリー係数は上限なし評価ではほとんど効かない見込み（上限ありの件数・予算の消化で読む）

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 2）
- [x] plan 評価（2/3 周、APPROVE）
  - R1 **REVISE** MAJOR 2（`review-plan-1.md`）：① 新しく計算する数値（差分・EV 帯・月別・判定）に検査が無い → 自己検査 I1〜I5 と `--selftest` S1〜S4 ② 崖の縁だったときの推奨ルールが当てはめられない（端の値・半幅の取り方・§6 の出力範囲）→ §3 を全値に一般化。MINOR 7 も反映 → revision 2
  - R2 **APPROVE**（`review-plan-2.md`、MINOR 2：§4 の番号の並び、§2 冒頭の要約 → 反映）→ plan status approved
- [ ] W1 分析スクリプト sensitivity.py — implementer 完了（1,404 行）。本体の再検証（セッション再開後）：ruff 2 本 exit 0、`--selftest` 57/57 成立、`--sweeps none` は §1 の 45 項目全一致・I1/I2 成立・§8 日付最大 2025-06-30・sha256 前後一致（implementer の一時出力 `C:/Users/81901/AppData/Local/Temp/s18/none.txt`）。`--sweeps ev` を本体が再実行（22:25〜22:28、149 秒、exit 0、`C:/Users/81901/AppData/Local/Temp/s18/ev.txt`）：I1〜I5 成立、§8 日付最大 2025-06-30、sha256 前後一致 / コード評価 1 周目 **APPROVE**（MINOR 3：I5 後半が構造上必ず成立・平均賭け金の切り捨て・「安定した値が無い」の文言。`review-code-1.md`）→ MINOR を implementer が修正（I5 後半を「既定の行が 1 行・値が既定・`base_rec` と同一」の検査に、平均賭け金は `yen_round` で四捨五入、結論の文言を「候補になれる値（端を除く安定値）が無い」＋端の安定値、json キー `no_stable` → `no_candidate`・`edge_stable` 追加、S4 に 2 件）。本体の再検証：ruff 2 本 exit 0、selftest 59/59、`--sweeps none` の出力は修正前と I5 の 1 行だけ違う（none2.txt）。修正差分は最後の全体差分の評価で見る
- [x] W1 完了（コード評価 1 周 APPROVE）
- [x] W2 本実行 → sensitivity.txt / sensitivity.json（22:34〜22:40、365 秒、exit 0。§1 45 項目一致、I1〜I5 成立（I3 15 条件・I5 19 行）、§8 日付最大 2025-06-30、sha256 前後一致。§6：pmin・odds・kelly は既定が安定、ev は既定が安定でなく候補なし → 崖の縁でない：いいえ → 要判断）。report.md（表は sensitivity.txt から機械的に差し込み、23 表）・vault-notes.md（ADR 0039・Gotcha N2）・ROADMAP（s18 節・ループ外）
- [x] 全体のテストと全体差分の評価 — pytest 1,302 passed / 1 skipped（76 秒）。全体差分の評価 R1 **REVISE**（MAJOR 2：結論欄で補助の数から「崖ではない」と断定・spec の初期値の言い方・選択肢に上限ありの件数なし／N2 の落ち方を「構造上」と一般化。MINOR 7。`review-code-all-1.md`）→ 記録類を本体が修正（report.md・vault-notes.md・ROADMAP）→ R2 **APPROVE**（MINOR 2：vault-notes の「崖の縁と判定された」・上限ありの件数の因果の主張 → 本体が修正。`review-code-all-2.md`）
- [x] コミット・push（記録類のみ、feature/boatev）

## 次にやること

なし（完了）。利用者の要判断待ち：EV 閾値を 1.10 のままにするか、残り 3 つの確認、ゲート 1 に進むか

## 要判断

1. EV 閾値を 1.10 のままにするか（規則上は安定でない。report.md 要判断 1。本体の見立ては (a) 据え置き）
2. p* 下限・オッズ上限・ケリー係数は既定のままでよいかの確認
3. ゲート 1 に進むか（s17 から持ち越し）

## 既知の妥協

## 発見（完了報告と session ログに転記する）
- **EV 掃引の機械的な判定（ev 単独実行の結果、W2 の本実行で再確認する）**：G は全 6 値で PASS（CI 下限 124.9〜159.3%）だが、回収率が EV 閾値とともに単調に上がり（128.91 / 134.49 / 140.09 / 147.27 / 155.67 / 168.80%）、隣との差（5.58〜13.14pt）が毎段 h(v) を超えるため N2 が全値で ×。§3 の規則どおり「既定 1.10 は安定でなく、この掃引に安定した値が無い」→ 要判断。規則は走らせる前に固定したので変えない。差分ベット：1.05〜1.10 の追加分 3,745 件 107.85%、1.10〜1.15 の消失分 3,214 件 107.51%（周辺の買い目も 105% 超）。I4 で ev_min だけの変更は艇の入れ替え 0
- 仮決めした解釈: plan §4 のとおり（上限なしのオッズ上限は 1e9、1 つずつ振る、上限ありの初期資金 10,000 円、ブートストラップ 10,000 回・seed 42、EV 帯の境界は下端を含む、差分のキーは (race_id, boat)）。report の周辺帯の概算（1.00〜1.05・1.15〜1.20・1.20〜1.30）は別々の条件の賭け金の差し引き
- 評価の主な指摘: plan R1 MAJOR 2（検査の欠如・推奨の規則）。W1 R1 APPROVE（MINOR 3）。全体 R1 MAJOR 2（結論欄で補助の数から「崖ではない」と断定、N2 の落ち方の一般化）→ R2 APPROVE（MINOR 2）
- 2 周以上かかった失敗（Gotcha 候補）: N2（隣との差 ≤ 自分の CI 半幅）は入れ子の掃引（ev_min）で刻みが粗いと坂でも落ちる（vault-notes の Gotcha）。記録で、規則の外の解釈を規則の結論と同じ欄に断定で書いてしまう（全体 R1 MAJOR-1）
- flag によるモデル切り替え: なし。セッションの中断で implementer の `--sweeps ev` が切れていた（再開後に本体が再実行）
