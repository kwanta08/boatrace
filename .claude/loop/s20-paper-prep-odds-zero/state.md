---
task: s20-paper-prep-odds-zero
updated: 2026-12-23 14:35
---

# s20-paper-prep-odds-zero（today T-5 の単勝オッズ「0.0」対応）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準。today の T-5 で単勝 0.0（票数 0）の艇を候補から外し、p は出走艇（0.0 艇を含む、欠場を除く）で計算して判定する。全艇 0.0 で候補が残らなければ終了 1 にせず見送りとして記録する。q・p*・EV での 0.0 艇の扱いと根拠を report.md に書く。既存テスト全通過・ruff 緑。ROADMAP に s20 節と s19 要判断 3 件の決定、vault-notes.md、コミット・push
- 不変条件：
  - **ゲート 1 を再実行しない。`reports/gate1_judgment.json` を変えない・消さない**（開始時 sha256 `35ad9ce4…fe4d`）
  - **閾値・モデルを変えない**（`config.yaml`・`config.example.yaml`・`betting.BettingRules` の既定・`models/`）。`betting.py`・`backtest.py`・`blend.py`・`model.py`・`pageparse.py` は変えない（ゲート 1 と長期の経路に触れない）
  - backtest 経路の 0.0 扱い（odds_win の行なし → `incomplete_odds` でレースごと除外）と、欠場艇の扱い（オッズページの「欠場」＝ odds が無い）は変えない
  - テスト期間のデータで評価・バックテストをしない。today の実データ実行・取得コマンドをしない（実行PCだがループでは取得しない）
  - 準備③（today の実データのスモーク）以降に手を付けない。main へマージしない。`.venv` を再作成しない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `a17389a`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s20-paper-prep-odds-zero/`
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer(sonnet),plan-reviewer(opus),code-reviewer(opus)}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認（11:20）
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s19 と同じ）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14.6）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s20
```
- 開始時：ruff 2 本 exit 0（330 files already formatted）、pytest 1,317 passed / 1 skipped（93 秒）

## 偵察の要点

- 開始時点：HEAD `a17389a`、作業ツリーは未追跡 `.claude/loop/s20-paper-prep-odds-zero/`（brief.md のみ）
- 保護するファイルの sha256（開始時。s19 と同じ）：reports/gate1_judgment.json `35ad9ce46f2733b87f428241a3782890cabb2ca7018fe63fd5f526104609fe4d`、models/fundamental.txt `2ac39f5561066fa30eae1dc494662bf7d429c08cc9509ac9fa7f7f47b57ab2dc`、models/fundamental.json `f3ff1439fa7636b1f82c23955738b895da1b83899dc77b91e51a5654b9afb9bf`、models/blend.json `a3f5ef5627df6f735141642f515510f3d5be95c2c024ce63dcd82e19997c9875`、config.yaml `7697d558e8a7071de1ebf8a1f9e36ab11b6aa361af070dead6f5427c49b96baa`、config.example.yaml `0d836f1e48da247d92c0166637253b4f28b1695f83adae5443feb0932eaa9ad8`
- 現状：today は `parse_pages.parse_odds_page(text, date, jcd, rno)`（`accept_zero_votes=False` の既定）で 0.0 を ParseError → 「読めない」で終了 1・記録しない（`today.py:1314-1325`、テスト `test_race_parse_error` の `_zero_odds`）。parser は `accept_zero_votes=True` でも数値のオッズが 1 艇も無ければ ParseError（`parse_pages.py:278-279`）
- `_decide_and_record`（`today.py:1389-1403`）：mask = オッズのある艇。p = `fm.win_probs(table, mask)`、q = `blend.market_probs(odds, groups, mask)`、p* = `bm.predict_probs(p, q, groups, mask)`。`decide_bet`・`_skip_candidate`（s19）も同じ mask
- 実モデル：α 0.756・β 0.300（models/blend.json、読むだけ）。`model.P_FLOOR` 1e-15（blend は log(max(q, P_FLOOR))）
- `decide_bet` は mask が全部 False なら（上限の検査の後）`no_valid_runners`。新しい理由は要らない
- spec:84「当日（締切前）はオッズページの「欠場」表記で判別する（オッズのある艇だけを買い目の対象にする）。odds_win の行が無いのは欠場艇と単勝の票数 0（オッズ表示 0.0）の艇」、spec:133「欠場艇は除いて残りの艇で正規化し直す」
- s13 の集計（ROADMAP s13 節、全期間の確定オッズ）：0.0 の艇 8,373 はすべて出走、単勝特払い 68 レースはすべて 1 着艇が 0.0

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 3、approved）
- [x] plan 評価（2/3 周、APPROVE）
  - R1 **REVISE**（MAJOR 1：revision 1 の p* の扱い（出走艇で合成・0.0 の艇は q=0）は `P_FLOOR` で 0.0 の艇の p* が実質 0 になり、その艇の p が数値のある艇に配り直される。0.0 が複数艇で偽の買い。`review-plan-1.md`）→ 本体が実モデルの α・β で再現（0.0 が 4 艇で EV 1.19・1.42）→ revision 2 で案 (D)（数値のある艇の中は spec の式、数値のある艇と 0.0 の艇の間はモデルの p。q は 0.0 の艇で NaN）に替えた
  - R2 **APPROVE**（指摘なし・補足 2：(A) の試算の条件の記載漏れ、最終の p* の観測点。`review-plan-2.md`）→ revision 3 で反映（設計は不変）、status approved
- [x] W1 parse_pages：全艇 0.0 を受ける口 — implementer 完了。本体の再検証：ruff 2 本 exit 0、関連 3 ファイル 216 passed（implementer の全体 1,319 passed / 1 skipped）。コード評価 1 周目 **APPROVE**（指摘なし。軽微：ValueError のテストに `match=` なし。`review-code-W1-1.md`）→ W2 の修正の機会に `match=` を足した
- [x] W2 today：0.0 艇を候補から外して判定・全艇 0.0 は見送りで記録 — implementer 完了（W1 評価と並行）。本体の再検証：ruff 2 本 exit 0、pytest 1,329 passed / 1 skipped、sha256 6 つ一致、範囲外モジュールの差分なし。コード評価 1 周目 **APPROVE**（指摘なし。参考：合成モデルの p が一様で添字の取り違え・Z の数え違いが捕まらない。`review-code-W2-1.md`）→ implementer が p の違うモデルのテスト（`test_race_multiple_zero_vote_boats_nonuniform_p`）・コメントの誤り・W1 の `match=` を直した。本体の再検証：pytest 1,330 passed / 1 skipped
- [x] 全体のテストと全体差分の評価 — R1 **APPROVE**（MINOR 2：`test_race_zero_vote_probabilities` が再計算で上書きされた `prob_spy["ps"]` を読む・ROADMAP の空欄。`review-code-all-1.md`）→ implementer が spy の値を run の直後に取り出すよう直し、本体が空欄を埋めた。最終の検証（14:30）：ruff 2 本 exit 0（339 files）、pytest 1,330 passed / 1 skipped、sha256 6 つ一致、`betting.py`・`backtest.py`・`blend.py`・`model.py`・`pageparse.py`・`betslog.py`・`config.example.yaml`・`docs/spec.md` の差分なし
- [x] 記録（report.md・vault-notes.md・ROADMAP s20 節と s19 要判断 3 件の決定・s11・s13 節の注記・「ループ外」）・コミット・push

## 次にやること

なし（完了）。利用者の確認待ち（report.md の要判断 1〜3）。次のタスクは準備③（today の実データのスモーク、利用者）

## 要判断

1. p* の扱い（案 (D)）の確認（brief で本体に任された設計。本体の推奨はこのまま）
2. ゲート 2 の集計で、0.0 のあるレースを分けて併記するか（本体の推奨は評価のときの集計タスクで併記）
3. spec の段階 2 に 0.0 の艇の扱いを 1 行書くか（本体の推奨は書く。案文は report.md）

## 既知の妥協

なし

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §4（q は 0.0 の艇で NaN・p* は案 (D)・EV は 0.0 の艇で無し・全艇 0.0 は no_valid_runners・odds_t5 に 0.0 の艇の行を作らない・parser の新しい口）
- 評価の主な指摘: plan R1 MAJOR（q=0 の合成で 0.0 の艇の勝率が配り直され、0.0 が複数艇で偽の買い）。W2 参考（合成モデルの p が一様）。全体 R1 MINOR（spy の読み順）
- 2 周以上かかった失敗（Gotcha 候補）: blend の P_FLOOR で q=0 の艇の p* が実質 0 になり、その艇の p がほかの艇に配り直される（plan R1）
- flag によるモデル切り替え: なし
- その他: 全艇 0.0 のページは実物未観測（合成のみ）。1 − Z が負になる端の場合は decide_bet の範囲検査で終了 1（握りつぶさない）
