---
task: s24-paper-trade-ops
updated: 2026-12-23 18:12
---

# s24-paper-trade-ops

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## パス
- REPO: C:/Users/81901/boatrace（実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev
- WORK: .claude/loop/s24-paper-trade-ops/（brief.md・state.md・plan.md・review-*.md・report.md・vault-notes.md・logs/・tools/）
- ROADMAP: .claude/loop/ROADMAP.md
- VAULT: このPCには無い（記録は vault-notes.md に書き、利用者が Vault に転記。s19〜s23 と同じ）
- 既存のタスクスケジューラの登録スクリプトはリポジトリ外 C:/Users/81901/boatev-loop/（今回の新しい登録はリポジトリ内の ops/ に置く予定）

## 検証コマンドと前提
```
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s24
```
- 実行コマンドの出力は `PYTHONIOENCODING=utf-8` を付けて Git Bash で読む（cp932 化け回避）
- 禁止：ゲート 1 の再実行、reports/gate1_judgment.json の変更、閾値・モデル（models/）・config.yaml の変更、投票・実購入、テスト期間の再評価、main へのマージ、ページの並列取得・3 秒未満の間隔。2026-12-23 中に本番の `--race` を動かさない（data/today/ に 12/23 の bets_log を作らない）
- 保護ファイルの sha256（開始時 17:00、s23 と同じ）：
  - models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc
  - reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa
- 開始時の pytest：1,349 passed / 1 skipped（s23 の記録）
- 開始時の本番記録：data/today/ は存在しない。`today --status` は bets_log 0 行・残り 10,000 円（17:00 確認）。スモークは data/smoke/s21-20261223/・s22-20261223/
- 電源：AC のスリープ・休止は「なし」（powercfg 確認 17:00）。既存タスクの Principal は Interactive・Limited

## 進捗
- [x] 偵察（brief・ROADMAP 共通の前提/s11/s19〜s23/ループ外・spec 前提と制約/システム構成/当日の運用フロー・today.py の run_prepare/run_race/run_settle・fetch.py・pagefetch.py・pageparse.py・cli.py・betslog の読み書き・既存タスクの設定・電源・12/15〜12/23 の締切の分布）
- [x] plan → plan.md（revision 3、approved）
- [x] plan 評価（2/3 周。R1 REVISE MAJOR 3：内部エラーの記録・実行モードの通し・朝の精算の再試行 → R2 APPROVE、MINOR 5 は revision 3 に反映）
- [x] W1 autorun の本体 — implementer DONE → 本体再実行で緑（1,403 passed / 1 skipped）/ コード評価 2/3 周（R1 REVISE BLOCKER 1：朝の子の実行中の STOP → R2 APPROVE）
- [x] W2 CLI・子プロセス・--plan・spec・登録スクリプト — implementer DONE → 本体再実行で緑（1,419 passed / 1 skipped）/ コード評価 2/3 周（R1 REVISE MAJOR 1：CREATE_NO_WINDOW・DEVNULL・置換のテスト無し → R2 APPROVE）
- [ ] W3 タスク登録と起動の確認（本体）— W3-1 登録済み（17:58、次回 2026-12-24 05:40、logs/task-registered.txt）、W3-2 --plan（logs/plan-20261223.txt）、追加の確認：一時フォルダの config でスケジューラ→pythonw→子の経路（18:04、LastTaskResult 1 想定どおり、logs/sandbox-check-20261223.txt、一時タスクと一時フォルダは削除）。残り W3-3（22:55 以降、本番データでの実行モードの通し）・W3-4（退避と確認）
- [ ] W5 記録（ROADMAP・report・vault-notes）→ 全体テスト → 全体差分の評価 → コミット・push
- [ ] W4 スモークの答え合わせ — W4a ツール implementer DONE / コード評価 2/3 周（R1 MAJOR 2：回収率の分母・cp932 のリダイレクト → R2 APPROVE）。W4b（2026-12-24 0 時以降）：download → parse → odds → pageparse（12/23）→ ツール → report 追記 → コミット・push

## 次にやること
全体差分の評価 1 周 APPROVE（MINOR 4 は記録側で直した）→ コミット #1・push。report・ROADMAP s24 節・vault-notes は下書き済み（W3-3・W4b の欄は後で埋める）。W3-3 の実行モードの通しは 22:55 以降。W4b は 2026-12-24 0 時以降。

## 要判断

## 既知の妥協

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §3（子プロセス方式・初回 7 分前・展示前は 1 分おきに 3 分前まで・終了 1 は 1 回再試行・精算は合計 4 回まで・再起動は prepared.json で朝を飛ばす・展示前のままも異常・5 レース連続で打ち切り・ログは data/today/autorun・pythonw・Interactive・バックアップは自動化しない・締切変更に追従しない）
- 評価の主な指摘: plan R1 MAJOR 3（内部エラーの記録と終了コードの区別／実行モードを開始前に通していない・本物の子の結合テスト無し／朝の精算の再試行）、R2 MINOR 5（朝の段のタイムアウト・ツールの自動テスト・前々日の未精算・A11 の欄・レース単位の例外）
- 2 周以上かかった失敗（Gotcha 候補）:
- flag によるモデル切り替え:
