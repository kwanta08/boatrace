---
task: s19-paper-prep-candidate-log
updated: 2026-12-23 03:45
---

# s19-paper-prep-candidate-log（上限で見送った行への候補記録）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準。上限（月予算切れ・日次損切り）で見送った行に候補艇・p*・EV・判定に使ったオッズを記録し、テストで確認する。既存テスト全通過・ruff 緑。spec と実装の差（1 レース 1 行・見送りは boat null）がどうなるかを report.md に書く。ROADMAP の s19 節、vault-notes.md、コミット・push
- 不変条件：
  - **ゲート 1 を再実行しない。`reports/gate1_judgment.json` を変えない・消さない**（開始時 sha256 `35ad9ce4…fe4d`）
  - **閾値・モデルを変えない**（`config.yaml`・`config.example.yaml`・`betting.BettingRules` の既定・`models/`）。`betting.py`・`backtest.py` は変えない（ゲート 1 の経路に触れない）
  - テスト期間のデータで評価・バックテストをしない。today の実データ実行・取得コマンドをしない
  - 準備②（T-5 の 0.0 対応）以降に手を付けない
  - 運用の表示で上限を超える買い目を出さない（候補は記録だけ。「買い：」や `--record` の案内を出さない）
  - main へマージしない。`.venv` を再作成しない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `0cc6736`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s19-paper-prep-candidate-log/`
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer(sonnet),plan-reviewer(opus),code-reviewer(opus)}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認（00:10）
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s18 と同じ）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14.6）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s19
```
- 開始時：ruff 2 本 exit 0、pytest 1,302 passed / 1 skipped（88 秒）

## 偵察の要点

- 開始時点：HEAD `0cc6736`、作業ツリーは未追跡 `.claude/loop/s19-paper-prep-candidate-log/`（brief.md のみ）
- 保護するファイルの sha256（開始時）：reports/gate1_judgment.json `35ad9ce46f2733b87f428241a3782890cabb2ca7018fe63fd5f526104609fe4d`、models/fundamental.txt `2ac39f5561066fa30eae1dc494662bf7d429c08cc9509ac9fa7f7f47b57ab2dc`、models/fundamental.json `f3ff1439fa7636b1f82c23955738b895da1b83899dc77b91e51a5654b9afb9bf`、models/blend.json `a3f5ef5627df6f735141642f515510f3d5be95c2c024ce63dcd82e19997c9875`、config.yaml `7697d558e8a7071de1ebf8a1f9e36ab11b6aa361af070dead6f5427c49b96baa`（s18 と同じ）
- 実行PCに `data/today/` は無い（bets_log はまだ 1 行も無い）。旧形式の互換はテストで確かめる
- 現状（s11 実装）：
  - `betting.decide_bet` は日次損切り → 月予算切れの検査を選別の前に返す（`betting.py:543-558`）→ p*・オッズ・EV・艇は null
  - `below_min_unit`（100 円未満）は選別の後なので p*・オッズ・EV・kelly_f は残るが、艇は null（`today._race_log_row` は見送りの boat を null、p_model・q_market も null）
  - bets_log の書き込みの検査 `betslog._check_log_row` は「見送りは stake 0・boat null」を強制。読み込み `_read_file` はスキーマの列が 1 つでも無いと BetsLogError
  - settle（`settle_rows`）は見送りの行を変えない。`summarize_day` の EV 保持割合は買いの行だけ。`budget_state` は boat を見ない
  - 表示：`--race` は「見送り（理由）」、`--status` の `_decision_line` も同じ

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 2）
- [x] plan 評価（2/3 周、APPROVE）
  - R1 **REVISE**（BLOCKER 1：brief の受入基準「report.md に spec との差」が plan に無い。MINOR 3。`review-plan-1.md`）→ revision 2 で A15・§9 を追加
  - R2 **APPROVE**（指摘なし。`review-plan-2.md`）→ plan status approved
- [x] W1 betslog：candidate_boat 列・旧形式の読み込み・書き込みの検査 — implementer 完了（agentId a1110039bd9de157e）。本体の再検証：ruff 2 本 exit 0、pytest 1,307 passed / 1 skipped（+5）。コード評価 1 周目 **APPROVE**（MINOR 2：odds_t5 の match がパスに当たる・A11 の summarize_day が確定オッズの経路を通らない。`review-code-W1-1.md`）→ MINOR を implementer が修正（match を欠けた列まで絞る・A11 を settle_rows の出力と確定オッズで比べる）。本体の再検証：ruff 2 本 exit 0、test_betslog 28 passed。修正差分は全体差分の評価で見る
- [x] W2 today：上限・単位で見送った行に候補を記録・spec の注記 — implementer 完了。本体の再検証：ruff 2 本 exit 0、pytest 1,317 passed / 1 skipped（+10）、spec numstat `1 0`。コード評価 1 周目 **APPROVE**（MINOR 2：settle の旧形式テストが旧形式であることを確かめていない・`_race_log_row` の docstring 1 行目。`review-code-W2-1.md`）→ MINOR を implementer が修正（settle の旧形式テストに旧形式・今の形式のスキーマの assert、docstring 1 行目）。本体の再検証：ruff 2 本 exit 0、pytest 1,317 passed / 1 skipped、sha256 5 つ一致、betting・backtest・config.example 差分なし
- [x] 全体のテストと全体差分の評価 — pytest 1,317 passed / 1 skipped・ruff 2 本 exit 0・sha256 5 つ一致（02:20）。R1 **REVISE**（MAJOR 1：report 要判断 1 の 100 円未満の原因の説明が事実と違う。MINOR 2。`review-code-all-1.md`）→ 本体が report・plan 注記を修正、vault-notes・ROADMAP を作成 → R2 **REVISE**（MAJOR 1：件数の目安が資金の増える上限なしの実行から。MINOR 3。`review-code-all-2.md`）→ 本体が上限ありの実行の約 15%（today ではより多くなりうる）に直した → R3 **APPROVE**（MINOR 1：ROADMAP の一覧。`review-code-all-3.md`）→ 本体が一覧を更新。最終の検証（03:40）：ruff 2 本 exit 0、pytest 1,317 passed / 1 skipped、sha256 5 つ一致、betting・backtest・config.example 差分なし
- [x] 記録（report.md・vault-notes.md・ROADMAP s19 節）・コミット・push

## 次にやること

なし（完了）。利用者の要判断待ち（report.md の要判断 1〜3）。次のタスクは準備②（today の T-5 の 0.0 対応）

## 要判断

1. 100 円未満も候補を記録する対象に入れた（仮決め。本体の推奨はこのまま）
2. ゲート 2 の基準 1 の集計（候補つき見送りを分母に入れる）は別タスク。ペーパートレード中は確定オッズを取り込み続ける
3. spec のキーの差（s11 要判断 5）は未決のまま

## 既知の妥協

なし

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §4（100 円未満も対象・新しい列 candidate_boat・買いの行は null・settle と集計は変えない・上限の kelly_f は kelly_fraction・候補は表示しない・旧形式は読むときに補う）
- 評価の主な指摘: plan R1 BLOCKER（report.md の spec との差が plan に無い）。W1・W2 は各 1 周 APPROVE（MINOR 各 2）。全体 R1 MAJOR（100 円未満の原因の説明の誤り）
- 2 周以上かかった失敗（Gotcha 候補）: 100 円未満の見送りを資金減少のせいと読む（vault-notes の Gotcha）
- flag によるモデル切り替え: なし
- その他: tests/test_today.py の作業ツリーが LF（コミット内容は同じ）。ruff format の件数の増加はタスクフォルダの .md。ROADMAP のゲート 1 の 3 行を実施済み・PASS に更新（判定記録は読むだけ）
