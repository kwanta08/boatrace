---
task: s10-backtest
course: standard
phase: done
commit_gate: observe
plan: max
updated: 2026-12-13 22:01
---

# s10-backtest（ROADMAP フェーズ 10 backtest、spec 実装順序 12・13・検証とゲート 1）

このファイルだけで再開できるように保つ。項目が終わるたびと、役割プロセスを呼ぶ直前に更新する。

## コースの選定
- コース: 通常（standard）
- 見積もり: work-item 4 個（W0 受入テスト・W1 バックテスト本体とゲート 1・W2 HTML/CSV レポート・W3 CLI と結合テスト）、独立した持ち場 1、最大 risk mid、目的 機能追加
- 理由: 先行受入テスト（W0）で契約と境界を固定したあと、`boatev/backtest.py`（W1）→ `boatev/backtest_report.py`（W2）→ `boatev/cli.py`（W3）の直列 3 段に分割でき、単一ツリー直列の通常コースが最も確実。
- 選び直す条件: plan 評価後に work-item が 5 以上または互いに衝突する並列化が必要になった場合。
- plan 後の確かめ直し: 同じ（通常コース、W0・W1・W2・W3 の直列 4 work-item）

## 目標と不変条件（work-item を始めるたびに読み直す）
- 目標:
  - 段階 1（`model.load_fundamental`）・段階 2（`blend.load_blend`）とフェーズ 9（`betting.decide_bet -> apply_bet -> settle_bet`）を用い、過去レースを時系列順に処理するバックテスト（`boatev/backtest.py`）を実装する。
  - 実払戻（`payouts` の `bet_type="win"`）ベースで回収率・ベット数・的中率・最大ドローダウン・月別収支・レース単位ブートストラップ 95%CI（乱数シード固定）・オッズ帯別成績・対数損失比較を算出し、`reports/` 配下に HTML / CSV レポート（`boatev/backtest_report.py`）を出力する。
  - 比較対象（均等買い `flat_all` ≈75%・1 号艇買い `boat1`・市場勝率 q だけ `market_q`）を同評価レース集合・公平条件で算出し、資金管理適用有無を文書化する。
  - テスト期間（`2025-07-01〜2026-06-30`）のゲート 1 判定（回収率 105% 以上、ベット 1,000 件以上、95%CI 下限 95% 以上）を一度だけ実行し判定記録（`gate1_judgment.json`）を残し、記録既存時は再実行を拒否する仕組みと `boatev backtest` CLI を実装する。
  - 実データの検証期間はモデル未学習・データ 0 日のため、安全な `valid` スモークで「データ不足・モデル未学習で未実施」を確認する（実データテスト期間での実行は絶対に行わない）。
  - 全検証ゲート通過・コード評価 APPROVE（W1・W2・W3・全体差分）・ROADMAP 更新・`report.md` 作成・`feature/boatev` コミット＆push・作業ツリークリーンを達成する。
- 不変条件:
  - `boatev` の取得コマンド（download / odds / beforeinfo / precheck）を実行しない。
  - 長期取得 BoatEvFetchLong が実行中なので `data/raw/` を読み書きしない。
  - 長期分の `parse` / `pageparse` / `features` を実行しない。
  - テスト期間（`2025-07-01〜2026-06-30`）の実データで学習・評価・バックテストをしない。テスト期間の `odds_win`・`features` も読まない。すべての自動テストは `tmp_path` 配下の合成データのみを使用する。
  - フェーズ 11（`today`）へ進まない。
  - `pickle` / `joblib` を使わない。`main` へマージしない。`config.yaml` を変更しない。
  - 昇格した端末で git / fetch / pytest を走らせない。pytest は `--basetemp` 回避策コマンドを使う。
- 人が決める判断:
  - 途中で人間の判断が必要になった場合は本ファイルの「要判断」に記録して、独立した作業を続ける。

## パス
- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 `88b5c58`）
- WORK: `.claude/loop/s10-backtest`（`brief.md` / `state.md` / `plan.md` / `review-plan-*.md` / `review-code-*.md` / `report.md`）
- ROLE_TMP: `C:/Users/81901/AppData/Local/Temp/boatev-s10-roles`
- 仕様・前タスク: `docs/spec.md`, `.claude/loop/ROADMAP.md`, `.claude/loop/context.md`, `.claude/loop/s09-betting/state.md`
- ルーブリック: `C:/Users/81901/.gemini/config/plugins/autonomous-dev-loop/skills/autonomous-dev-loop/references/rubric-plan.md`, `rubric-code.md`
- ヘルパー: `C:/Users/81901/.gemini/config/plugins/autonomous-dev-loop/skills/autonomous-dev-loop/scripts/spawn-role.ps1`, `snap.ps1`

## 検証コマンドと前提
- PY: `.venv/Scripts/python.exe`（Python 3.14、非昇格 `Medium Mandatory Level` 確認済み）
- git user: `kwanta08` 設定済み
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s10
```
- basetemp 分離: 本体 `boatev-pytest-base-s10`、implementer `boatev-pytest-impl-s10-<item>`
- 開始時点ベースライン（2026-12-13 確認済み）:
  - `ruff check .` → exit 0（`All checks passed!`）
  - `ruff format --check .` → exit 0（`175 files already formatted`）
  - `pytest`（初回実行）→ `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` で `%TEMP%` 上の `os.replace` による一時的 `PermissionError: [WinError 5]` が 1 件発生（`1 failed, 879 passed, 1 skipped in 67.26s`）。直後に `tests/test_lzh.py` 単体（`48 passed in 0.65s`）と同一 basetemp での全テスト再実行を実施し、**`880 passed, 1 skipped in 51.16s`**（ブリーフのベースラインと一致）を確認した。
  - 実データ検証期間（`2024-07-01〜2025-06-30`）の事前確認: `models/` 不在、valid 期間の `features` 0 日 / `odds_win` 0 日 / `entries` 0 日。
- 再開時検証確認（2026-12-13 19:15、`feature/boatev`、`Medium Mandatory Level`）:
  - `ruff check .` → exit 1（`E501` 4 件のみ：`boatev/backtest.py:617`, `tests/test_backtest.py:636`, `tests/test_backtest.py:797`, `tests/test_backtest.py:812`）
  - `ruff format --check .` → exit 1（`boatev/backtest.py:617` 要フォーマット、他 180 ファイル整形済み）
  - `pytest`（全体）→ exit 2（`tests/test_backtest_report.py:24` の `ImportError: cannot import name 'backtest_report' from 'boatev'` 1 件のみ。W2 未実装のため期待通りの RED）
  - `pytest tests/test_backtest.py` → exit 0（`31 passed in 4.86s`）
  - `pytest --ignore=tests/test_backtest_report.py` → exit 0（`911 passed, 1 skipped in 56.43s`。ベースライン 880 + `test_backtest.py` 31）
- 引き継ぎ再開確認（2026-12-13、Claude Code / Opus 5.5 が agy の週間上限停止後に引き継ぎ、非昇格端末を `IsInRole(Administrator)=False` で確認）:
  - `ruff check .` → exit 0（`All checks passed!`）
  - `ruff format --check .` → exit 0（`186 files already formatted`）
  - `pytest`（basetemp 回避策コマンド）→ exit 0（**`952 passed, 1 skipped in 54.51s`**。W3 完了時の記録と一致）

## valid スモーク結果（2026-12-13、引き継ぎ後）
- 実行: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m boatev backtest --period valid --config config.yaml`
- 結果: exit 1（EXIT_ERRORS）、`エラー: C:\Users\81901\boatrace\models\fundamental.json が無い`。段階 1 モデル読込で停止し、データは読んでいない
- 検証期間（`split.DEFAULT_PERIODS` の valid = 2024-07-01〜2025-06-30）の日数を `features.table_dates`（ファイル名だけを見る）で確認: entries 0 / features 0 / odds_win 0 / races 0 / results 0 / payouts 0
- 実行後も `reports/`・`models/` は作られていない（副作用なし）
- 判定: **データ不足・モデル未学習のため実データでの valid バックテストは未実施**。期間をずらした実行はしていない。`data/raw/` には触れていない。テスト期間（`--period test`、重複する `--from/--to`）の CLI 実行は拒否動作の確認も含めて行っていない（自動テストで担保）

## スナップショット（snap.ps1 の tree id）
- 開始 HEAD: `88b5c58`
- W0: snap `33b8c3755fd572bc3b051c72491bdb751b15709a`
- W1: base `33b8c3755fd572bc3b051c72491bdb751b15709a` / snap-1 `325b1a9acecaa5cf52897d8e04e6387ce2a3d9a6`
- W2: base `46fef28de5f5f17add9c91e46ef94e62774696e4` / snap-1 `55e8e61b8f1a7102694f6c4ee4b39eabb0b6d411` / snap-2 `e316d4d9ed4d0cafc3ac0cc334e77259490919de`
- W3: base `436105ffd0ce5e44cc3e491fdd8d7de456ebb5d2` / snap-1 `ffaecf80a45a0881f8b295495c82d0e673ec1c60`
- 全体: all-snap `9aedca6856cdc6c818be2c1e5f9a341201b0eac5`（全体差分評価 R1 の対象）
- W4: base `9aedca6856cdc6c818be2c1e5f9a341201b0eac5` / snap-1 `f48dbe562c2b7bd127cf13bfb91a0a4364258504`（全体差分評価 R2 の対象）

## 進捗
- [x] ベースライン確認（880 passed / 1 skipped、ruff 2 本クリア、非昇格端末確認）
- [x] `state.md`・`plan.md` 作成
- [x] plan 評価（2/3 周、VERDICT: APPROVE、`review-plan-2.md`、BLOCKER 0 / MAJOR 0）
- [x] W0 受入テスト先行作成（`tests/test_backtest.py` 31 failed・`tests/test_backtest_report.py` ImportError の RED 確認済み、既存 `880 passed / 1 skipped`、`ruff format --check` 通過）
- [x] W1 バックテストエンジン・指標・比較対象・ゲート 1 機構（`boatev/backtest.py`）— 実装 DONE / コード評価 R1 APPROVE（`review-code-W1-1.md`, BLOCKER 0 / MAJOR 0 / 既存 0、911 passed / 1 skipped、ruff 2 本通過）
- [x] W2 HTML / CSV レポート生成と `run_backtest` 連携（`boatev/backtest_report.py`・`boatev/backtest.py`）— 実装 DONE / コード評価 R2 APPROVE（`review-code-W2-2.md`, BLOCKER 0 / MAJOR 0 / 既存 0、全スイート 917 passed / 1 skipped、ruff 2 本通過）
- [x] W3 `boatev backtest` CLI と E2E テスト（`boatev/cli.py`・`tests/test_cli.py`）— 実装 DONE / 異種モデル評価 R1 APPROVE（`review-code-W3-1.md`, BLOCKER 0 / MAJOR 0 / 既存 0、全スイート 952 passed / 1 skipped、ruff 2 本通過）
- [x] 全体テスト（引き継ぎ再開時 952 passed / 1 skipped、ruff 2 本通過）
- [x] 安全な `valid` スモーク確認 — **データ不足・モデル未学習で未実施**（下記「valid スモーク結果」）
- [x] 全体差分評価 R1（code-reviewer `claude-fable-5-1`、結合レベル＋受入基準 3 重点）→ **REVISE（BLOCKER 0 / MAJOR 2）**、`review-code-all-1.md`。本体が両 MAJOR の根拠行を開いて実在を確認（`backtest.py:1520-1526` でレポート出力が記録作成より先、`backtest.py:1104-1107` の unlink、`evaluate_gate1` は回数を見ない、`tests/test_backtest.py:1983` がテスト期間を 100 回で記録確定）
- [x] plan に 9 節「全体差分評価 R1 への対応（W4）」を追記（revision 3）。指摘 1 は選択肢 (b)＋「記録確定まで結果を出さない・確定後は消さない」、指摘 2 は選択肢 (a)（test 期間は 10,000 回固定）
- [x] W4 実装（implementer `claude-opus-5-5`）→ DONE。本体で検証ゲート再実行：ruff 2 本 exit 0（189 files）、pytest **963 passed / 1 skipped in 52.90s**（W4 で +11）
- [x] 全体差分評価 R2（code-reviewer `claude-fable-5-1`、前周評価＋W4 差分 `9aedca6..f48dbe5`）→ **APPROVE（BLOCKER 0 / MAJOR 0）**、`review-code-all-2.md`。件数外の注記：記録確定後の Ctrl-C は 130（plan 9 節の文言を体系に合わせて修正）、`_normalize_report_paths` 未使用、`--bootstrap-n` ヘルプに test 固定の記載なし（後 2 点は動作に影響しないので残した）
- [x] ROADMAP・`report.md`・`vault-notes.md` を W4・R2 の結果に合わせて更新
- [x] 最終検証ゲート（ruff 2 本 exit 0・190 files、pytest 963 passed / 1 skipped in 53.00s）
- [x] `feature/boatev` にコミット＆push（コミット後に作業ツリーのクリーンを確認）

## 次にやること
- ループ内の作業は完了。残りは利用者：「要判断」（ゲート 1 の件数基準と月予算）を決め、長期取得・features・train の後に ROADMAP「ゲート 1 の実行手順」で一度だけ実行する。Vault への転記は `vault-notes.md`。

## 要判断
- **ゲート 1 の「ベット 1,000 件以上」と月予算 1 万円の両立（ゲート 1 実行前に利用者が決める）**：バックテストの提案手法 `model_blend` はブリーフどおりフェーズ 9 の資金管理（月の購入総額 10,000 円上限・100 円単位、返還も購入累計に入る）を通すので、1 か月最大 100 件、テスト期間 12 か月で最大 1,200 件しか賭けられない。ゲート 1 のベット 1,000 件以上はほぼ毎月予算を使い切らないと届かない。一方 spec「検証」L183 は「この判定は件数を無制限に増やせるバックテストで行い」とし、回収率 105% を 100% と区別するには約 7,000 ベットが要るとしている。選択肢：(1) 現状のまま（資金管理込みで判定。件数不足で FAIL になりやすい）(2) ゲート 1 用に月予算を外した（または十分大きくした）設定で判定し、資金管理込みの成績は参考として併記する（コード変更が要る。`config.py` は `monthly_yen <= 10,000` を強制しているので、バックテスト専用の口が必要）(3) 件数基準を読み替える。**コードとブリーフは一致しているので今回は変更せず、ゲート 1 を実行する前に決めること**（実行してから変えると一度だけの意味が無くなる）。出典：`review-code-all-1.md`「確認できなかったこと」1 項目め、`boatev/betting.py:24`。

## 既知の妥協
- 実データの検証期間（`2024-07-01〜2025-06-30`）データおよび学習済み段階 1・2 モデルが未作成のため、実データでの検証期間バックテストは安全な `valid` スモークでデータ不足を確認するにとどめ、合成フィクスチャで全機能を検証する。

## モデル割り当て
- 統括役: Gemini 4 Neon (High)
- plan-reviewer: R1 試行 `claude-opus-5-5-high` は途中出力で終了（ファイル未生成）、R1 再試行 `gemini-4-neon-high` (`--effort high --mode plan`) → REVISE (BLOCKER 0 / MAJOR 4)、R2 `gemini-4-neon-high` (`--effort high --mode plan`) → APPROVE (BLOCKER 0 / MAJOR 0)
- W0 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（`tests/test_backtest.py` 31 failed / `tests/test_backtest_report.py` ImportError の RED 確認、既存 `880 passed / 1 skipped`）
- W1 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → R1 クォータ停止後・再開 R3 で DONE（`boatev/backtest.py` 1,547 行実装、承認済み `tests/test_backtest.py` セットアップ 2 件修正、911 passed / 1 skipped）
- W1 code-reviewer: `gemini-4-neon-high` (`--effort high --mode plan`) → 1 回目コマンド権限拒否後、許可コマンド明記で再試行し R1 APPROVE（`review-code-W1-1.md`, BLOCKER 0 / MAJOR 0 / 既存 0）
- W2 implementer: R1 `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（916 passed / 1 skipped）、R2 `gemini-4-carbon-medium` → DONE（`50.0+` 区間表記修正＋補足テスト追加、全スイート 917 passed / 1 skipped）
- W2 code-reviewer: R1 `gemini-4-neon-high` (`--effort high --mode plan`) → REVISE（`review-code-W2-1.md`, BLOCKER 0 / MAJOR 1 / 既存 0：`50.0+` 区間表記）、R2 `gemini-4-neon-high` (`--effort high --mode plan`) → APPROVE（`review-code-W2-2.md`, BLOCKER 0 / MAJOR 0 / 既存 0）
- W3 implementer: `gemini-4-carbon-medium` (`--effort medium --mode accept-edits`) → DONE（`boatev/cli.py`・`tests/test_cli.py`、全スイート 952 passed / 1 skipped）
- 統括役（引き継ぎ後、2026-12-13 夜〜22:05）: Claude Code `claude-opus-5-5`
- 全体差分 code-reviewer: R1 `claude-fable-5-1`（Claude Code サブエージェント）→ REVISE（MAJOR 2）、R2 `claude-fable-5-1` → APPROVE（BLOCKER 0 / MAJOR 0）
- W4 implementer: `claude-opus-5-5`（Claude Code サブエージェント）→ DONE（963 passed / 1 skipped）
- W3 code-reviewer: R1 試行 `gemini-4-carbon-high` (`--effort high --mode plan`) → クォータ到達により失敗（`Individual quota reached`、`review-code-W3-1.md` 未生成）、異種モデル切替 `claude-sonnet-5-5-high` (`--effort high --mode plan`) → R1 APPROVE（`review-code-W3-1.md`, BLOCKER 0 / MAJOR 0 / 既存 0）

## 発見
- 初回ベースライン pytest 実行時に `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` で Windows の一時的 `PermissionError: [WinError 5]` が 1 回発生したが、単独再実行（48 passed）および全スイート再実行（880 passed, 1 skipped）では再現しなかった（Windows Defender / インデクサ等による一時的なファイルロックが疑われる）。
