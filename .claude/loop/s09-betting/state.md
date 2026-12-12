---
task: s09-betting
course: standard
phase: done
commit_gate: observe
plan: max
updated: 2026-12-12 17:13
---

# s09-betting（ROADMAP フェーズ 9 betting、spec 実装順序 12・買い目決定と資金管理）

このファイルだけで再開できるように保つ。項目が終わるたびと、役割プロセスを呼ぶ直前に更新する。

## コースの選定
- コース: 通常（standard）
- 見積もり: work-item 3 個（W1・W0 受入テスト・W2）、独立した持ち場 1〜2、最大 risk mid、目的 機能追加
- 理由: 設定検証の補強（W1）、境界値を含む受入テスト先行作成（W0）、および純粋計算モジュール `boatev/betting.py` 実装（W2）の直列 3 段階に分割でき、単一ツリー直列の通常コースが最も確実。
- 選び直す条件: plan 評価後に work-item が 5 以上または互いに衝突する並列化が必要になった場合。

## 目標と不変条件（work-item を始めるたびに読み直す）
- 目標:
  - 合成勝率 $p^*$ とオッズ $o$ から、期待値 $\mathrm{EV} = p^* o \ge 1.10$・最低勝率 $p^* \ge 0.05$・オッズ上限 $o \le 50$・1 レース最大 1 点（EV 最大の艇）で買い目を選別する。
  - ケリー基準 $k = 0.25$（$f = k (p^* o - 1)/(o - 1)$）、1 点上限（資金の 2% かつ 1,000 円）、100 円単位切り捨て・100 円未満見送りを実装する。
  - 月 1 万円の上限（カレンダー月の購入総額が 10,000 円を超えない。`config.py` と `betting.py` の双方で強制）と、日次損切り（当日の実現損失が月予算の 10% に達したら当日停止）を純粋な計算と状態の受け渡しとして実装する。
  - `config.example.yaml` の `bet_cap_yen: 1000` の「仮置き」コメントを確定表記へ更新し、`config.py` に betting/budget 設定の検証を追加する。
  - 境界値テストを網羅し、全検証ゲート通過・コード評価 APPROVE（W1・W2・全体差分）・ROADMAP 更新・`report.md` 作成・`feature/boatev` へコミット＆push（作業ツリークリーン）を達成する。
- 不変条件:
  - `boatev` の取得コマンド（download / odds / beforeinfo / precheck）を実行しない。
  - 長期取得 BoatEvFetchLong が実行中なので `data/raw/` を読み書きしない。
  - 長期分の `parse` / `pageparse` / `features` を実行しない。
  - テスト期間（2025-07-01〜2026-06-30）で学習・評価・バックテストをしない。
  - フェーズ 10（backtest）・フェーズ 11（today）へ進まない。
  - pickle / joblib を使わない。main へマージしない。`config.yaml` を変更しない。
  - 昇格した端末で git / fetch / pytest を走らせない。pytest は `--basetemp` 回避策コマンドを使う。
- 人が決める判断:
  - 途中で人間の判断が必要になった場合は本ファイルの「要判断」に記録して、独立した作業を続ける。

## パス
- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 `759853b`）
- WORK: `.claude/loop/s09-betting`（`brief.md` / `state.md` / `plan.md` / `review-plan-*.md` / `review-code-*.md` / `report.md`）
- ROLE_TMP: `C:/Users/81901/AppData/Local/Temp/boatev-s09-roles`（役割プロセスのプロンプト・brief・impl 報告・stdout ログ）
- 仕様・前タスク: `docs/spec.md`, `.claude/loop/ROADMAP.md`, `.claude/loop/context.md`, `.claude/loop/s08-train-blend/state.md`
- ルーブリック: `C:/Users/81901/.gemini/config/plugins/autonomous-dev-loop/skills/autonomous-dev-loop/references/rubric-plan.md`, `rubric-code.md`
- ヘルパー: `C:/Users/81901/.gemini/config/plugins/autonomous-dev-loop/skills/autonomous-dev-loop/scripts/spawn-role.ps1`, `snap.ps1`

## 検証コマンドと前提
- PY: `.venv/Scripts/python.exe`（Python 3.14.6、非昇格 Medium Mandatory Level 確認済み）
- git user: `kwanta08` 設定済み
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s09
```
- basetemp 分離: 本体 `boatev-pytest-base-s09`、implementer `boatev-pytest-impl-s09-<item>`
- 開始時点ベースライン（2026-12-11 確認済み）:
  - `ruff check .` → exit 0（All checks passed!）
  - `ruff format --check .` → exit 0（165 files already formatted）
  - `pytest` → exit 0、**775 passed, 1 skipped in 54.17s**（ブリーフ記載のベースラインと一致）

## スナップショット（snap.ps1 の tree id）
- 開始 HEAD: `759853b`
- W1: base `19938a8fb7b21c313f010eec6a25bb77a66c5677` / snap-1 `72bcac9bfd5b55e45a061b7baf7d5565fe22a5ab`
- W0: snap `6bbdcbbd5e624689d5c1ba0481366877441e8845`
- W2: base `09a3e6bd8fca695b234876d9d4b31e8ad981fce2` / snap-1 `1974304c82e2be31afa6562356455b9c2323c751`
- 全体: all-snap `e3f88fc21ab4d67d4d987c6a5373cd37b1310dfd`

## 進捗
- [x] ベースライン確認（775 passed / 1 skipped、ruff 2 本クリア、非昇格端末確認）
- [x] `state.md`・`plan.md` 作成
- [x] plan 評価（1/3 周、VERDICT: APPROVE、`review-plan-1.md`、BLOCKER 0 / MAJOR 0）
- [x] W1 設定検証と `config.example.yaml` コメント確定 — 実装 DONE / コード評価 R1 APPROVE（`review-code-W1-1.md`, BLOCKER 0 / MAJOR 0 / 既存 1）
- [x] W0 受入テスト先行作成（`tests/test_betting.py` 21 本作成・RED 確認済み：既存スイート 858 passed / 1 skipped、`tests/test_betting.py` は `ModuleNotFoundError: No module named 'boatev.betting'`、`ruff format --check` 170 files formatted、`ruff check` は未作成モジュールに伴う `I001` 1 件のみ）
- [x] W2 `boatev/betting.py` 実装と境界値テスト緑化 — 実装 DONE / コード評価 R1 APPROVE（`review-code-W2-1.md`, BLOCKER 0 / MAJOR 0 / 既存 0、880 passed / 1 skipped）
- [x] 全体のテストと全体差分の評価 — R1 APPROVE（`review-code-all-1.md`, BLOCKER 0 / MAJOR 0 / 既存 1、880 passed / 1 skipped）
- [x] ROADMAP 更新・`report.md` 作成・最終検証・コミット＆push

## 次にやること
- 完了（フェーズ 9 完了。実データでの買い目生成は段階 1・2 モデル未学習のため未実施。次はフェーズ 10 `backtest`）

## 要判断
- （なし：現時点で進行を止める判断事項はない）

## 既知の妥協
- 実データでの買い目生成は行わない（段階 1・2 のモデルが未学習のため、合成フィクスチャでのテストが主目的）。

## モデル割り当て
- 統括役: Gemini 4 Neon (High)
- plan-reviewer: R1 `gemini-4-neon-high` (`--effort high --mode plan`) → APPROVE (BLOCKER 0 / MAJOR 0)
- W1 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（858 passed / 1 skipped）
- W1 code-reviewer: R1 `gemini-4-neon-high` (`--effort high --mode plan`) → APPROVE (BLOCKER 0 / MAJOR 0 / 既存 1)
- W0 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（`tests/test_betting.py` 21 本作成・RED 確認済み。前回クォータ到達前にファイル出力完了）
- W2 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（`boatev/betting.py` 691 行・`tests/test_betting.py` 補足テスト 1 本追加。`spawn-role.ps1` は末尾の stderr 捕捉で終了 1 となったが成果物と 880 passed / 1 skipped を統括役で確認済み）
- W2 code-reviewer: R1 `gemini-4-neon-high` (`--effort high --mode plan`) → APPROVE (BLOCKER 0 / MAJOR 0 / 既存 0)
- 全体 code-reviewer: R1 `gemini-4-neon-xhigh` (`--effort xhigh --mode plan`) → APPROVE (BLOCKER 0 / MAJOR 0 / 既存 1)
- 呼び出し回数集計（全区間）: 統括役 2（中断前・再開後） / `plan-reviewer` 1 (`gemini-4-neon-high`) / `implementer` 3 (`gemini-4-carbon-medium`: W1・W0・W2) / `code-reviewer` 3（`gemini-4-neon-high` 2、`gemini-4-neon-xhigh` 1；うち権限拒否プロンプト調整による再試行あり） / 昇格なし

## 発見
- 仮決めした解釈: `plan.md` 4 節 1〜4（資金 `bankroll_yen` は現在運用残高・既定 `effective_monthly_yen`、月 1 万円上限はカレンダー月ごとの購入総額累計・返還非減算・`config.py` と `betting.py` の二重強制、日次損切りは `Decimal` 厳密計算と当日ラッチ、日付逆行拒否、`boatev/betting.py` 公開 API）。
- 差分の規模（`git diff --numstat 759853b e3f88fc -- boatev/ config.example.yaml tests/`）: 5 ファイル（`boatev/betting.py` 691 行新設、`boatev/config.py` +67/-16 行、`config.example.yaml` +1/-1 行、`tests/test_betting.py` 1,140 行新設、`tests/test_config.py` +134/-1 行、計 +2,033/-18 行）。
- 通るまでの周回と指摘の行き先: plan 1 周（APPROVE: 0/0）、W1 1 周（APPROVE: 0/0/既存1）、W0 RED 確認済み、W2 1 周（APPROVE: 0/0/0）、全体差分 1 周（APPROVE: 0/0/既存1）。コード修正の手戻りなし。
- 既存の問題（このループでは直さない）:
  - `docs/spec.md:246` — 「決めること」の `- [ ] 1点の上限額（月の上限は1万円に決定）」が未チェックのまま残っている（2026-12-10 決定・s07 完了時点から存在、本タスクスコープ外）。
