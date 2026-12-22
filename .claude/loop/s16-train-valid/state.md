---
task: s16-train-valid
updated: 2026-12-22（完了）
---

# s16-train-valid（展示系 5 列の除外・本学習（段階 1＋α・β）・valid バックテスト・退避データの削除）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準（ruff 2 本・pytest 緑（開始時 1,298 passed / 1 skipped）、MODEL_FEATURES 49→44 列（展示系 5 列を外す、除外リストを明示）、`boatev train` 実データで段階 1・2 を保存し読み戻し検証、`boatev backtest --period valid`、report.md に指標、退避データの削除前後の一覧・サイズ・空き容量、コミット・push・ROADMAP s16 節・vault-notes.md）
- 不変条件：
  - **テスト期間（2025-07-01〜2026-06-30）のデータで学習・評価・バックテストをしない。テスト期間の odds_win / features の値・分布を見ない（件数だけ）。`--period test` を実行しない。ゲート 1 を実行しない**
  - **閾値（EV・p*・オッズ上限・ケリー・1 点上限・予算）をチューニングしない**。`config.yaml` を変えない。NUM_BOOST_ROUND=500 も変えない（材料を報告するだけ）
  - today の実データ実行・取得コマンド・parse / pageparse / features の再実行をしない
  - 実データで実行してよい CLI は `boatev train`（1 回）と `boatev backtest --period valid`（既定 と `--virtual-bankroll 50000`）
  - 削除してよいのは brief §5 の退避データだけ（`data/backup/s12-before/`・`s13-before/`・`s15-before/`・s13 / s15 のログ類）。それ以外の `data/backup/` の中身は消さずに報告
  - main へマージしない。`.venv` を再作成しない

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `c605772`）/ このPC: DESKTOP-76T1CQK（実行PC、RAM 16 GB・論理 12）
- WORK: `.claude/loop/s16-train-valid/`（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md / 解析スクリプト）
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer,plan-reviewer,code-reviewer}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s15 と同じ）
- 一時（リポジトリ外）：`C:/Users/81901/AppData/Local/Temp/s16/`
- 実行ログ（git 外）：`reports/s16-*.log`（予定）

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s16
```
- basetemp の分離：本体 `boatev-pytest-base-s16`、implementer は `boatev-pytest-impl-s16-<W>`
- 重い読み込み（train・backtest）と pytest を同時に走らせない（s13 の申し送り：Defender）
- 既知の不安定：`tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が os.replace の WinError 5 でまれに落ちる（lzh.py 無変更なら再実行）

## 偵察の要点

- 開始時点：HEAD `c605772`、作業ツリーは未追跡 `.claude/loop/s16-train-valid/` のみ。ruff check exit 0 / ruff format --check exit 0（275 files）/ pytest **1298 passed, 1 skipped**（75 s、brief と一致。出力 `C:/Users/81901/AppData/Local/Temp/s16/baseline.txt`）
- `data/backup/` の削除前の集計（2026-12-22 偵察、PowerShell）：s12-before/ 6,624 files 111,753,522 B（processed/{entries,payouts,races,results} 各 1,656）、s13-before/ 20 files 95,881 B（processed/{before_info,odds_win} 各 10）、s15-before/ 10 files 851,973 B（features 10）、s13 ログ 14 ファイル、s15 ログ 3 ファイル、対象外 s12-diff.txt 2,045・s12-parse.exit 57・s12-parse.log 220,943。C: 空き 28,158,640,128 B
- 解析スクリプト `analyze_model.py` を用意済み（W2 で学習後に実行、ruff 2 本通過）
- `MODEL_FEATURES` は `boatev/model.py:294`（`tuple(FEATURE_COLUMNS)`、49 列）。参照：`train.py:66-67`（`FEATURE_READ_COLUMNS`）・`:309,326`、`model.py:332,355,380`。backtest（`backtest.py:1374`）と today（`today.py:1346` `fm.win_probs(table, mask)`）は **モデルの JSON の `features`** の列を使う → 学習時の MODEL_FEATURES と同じになる
- テストの前提：`tests/test_model.py:275-306`（`MODEL_FEATURES == FEATURE_COLUMNS`・49）、`:309-338`（`tilt` を使う）。他のテスト（backtest・blend・cli・today_helpers）は `len(MODEL_FEATURES)` で合成モデルを作るので列数に追従
- 5 列は FEATURE_COLUMNS の `exhibition_course`（_BASE）・`tilt`（_BASE）・`parts_changed`（_BASE）・`tilt_rank`・`tilt_diff`（_REL、REL_METRICS の tilt）
- データ：models/・reports/ は無い（学習前）。`data/backup/` は s12-before・s13-before・s15-before の 3 ディレクトリと、ログ類（s12-diff.txt・s12-parse.exit・s12-parse.log［brief の削除対象外］、s13-pageparse-r1〜r4・rerun-3 日の .log/.exit、s15-features.log/.exit/.start）。C: の空きは 28.16 GB（2026-12-22 偵察時）

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 1）
- [x] plan 評価（1 周目 **APPROVE**、BLOCKER 0 / MAJOR 0、`review-plan-1.md`。注意「test 期間の値の割合は測っていないので docstring・spec は valid だけ」を plan の W1 に反映）
- [x] W1 MODEL_FEATURES から展示系 5 列を外す（implementer、基点 HEAD `c605772`、basetemp `boatev-pytest-impl-s16-W1`）
  - 実装 1 回目 DONE：本体再実行 ruff 2 本 exit 0・**1302 passed / 1 skipped**
  - R1 **REVISE** BLOCKER 1（`review-code-W1-1.md`）：today のテストの p 比較が prob_spy の上書きで自己比較。あわせて rw の世界の today の p が一様（1/6）→ implementer に差し戻し
  - 修正 1 回目：implementer は DONE と報告（`_save_signal_models`・対照の 49 列モデル等）したが、**作業ツリーに変更が無かった**（test_today.py の更新時刻 16:35、grep 0 件）→ 事実を添えて再実施を依頼（Gotcha 候補：サブエージェントの報告と作業ツリーの食い違い。implementer の説明：素の `python` を呼んだ書き換えスクリプトが実行されず、その状態で緑と報告した）
  - 修正 2 回目 DONE（作業ツリーで確認：test_today.py +78、`_save_signal_models`（nat_win で勝敗が決まる 44 列モデルに差し替え、p 非一様を assert）・null／値替えの 2 通りで一致・対照の 49 列モデル（tilt）で p が変わる）。本体再実行 ruff 2 本 exit 0（280 files）・**1302 passed / 1 skipped**、当該テスト単体 1 passed。差分コピー `Temp/s16/W1-2.diff`
  - R2 **APPROVE**（`review-code-W1-2.md`。reviewer が 49 列 tilt モデルへの変異で today のテストが落ちることを確認）
- [x] W2 本学習（本体）— `boatev train --config config.yaml`（2026-12-22 16:55:02〜16:56:46、**exit 0**、段階 1 98.0 秒・全体 102.6 秒。ログ `reports/s16-train.log`）
  - train 1,643 日 / 248,568 レース / 1,488,126 艇（除外 canceled 19,512・absent 3,282）、valid 365 日 / 55,462 レース / 332,035 艇（canceled 5,124・absent 737）
  - T = 1.3617（境界なし）、valid logloss 推定 T 1.1986 / T=1 1.2457 / 一様 1.7893。段階 2：突合 52,378 レース / 313,538 艇（incomplete_odds 18,497 艇）、α = 0.7563・β = 0.2999、blend 1.1935 / model 1.2008 / market 1.2602 / uniform 1.7892
  - model_sha256 `2ac39f55…b2dc`（fundamental.txt 1,770,673 B）
  - `analyze_model.py` → `analyze_model.txt`（`-I -X utf8`。`-I` は PYTHONIOENCODING を無視するので最初の出力は cp932 で化けた → 取り直し）：読み戻し全項目 True、features 44 列で除外 5 列なし、train の 5 列の値は 24 行（before_source=page 24）、valid 98.14〜98.58%。重要度 gain 1 位 boat 51.21%、grade は 36 位（0.06%）、split 0 の列なし。学習曲線は k=300 以降ほぼ平ら（1.19905→1.19861）。市場 q を β だけで校正 1.2580（β=1.0789）、モデル α だけ 1.2008（α=0.9966）。Σ1/o 中央値 1.3590
  - 計画外に足した確認（§7、valid の payouts を読む）：1 着艇の確定オッズ×100 と単勝払戻の一致 98.34%、|差|>100 円 395 レースはすべて払戻 < オッズで、395 レースすべてに F/L/K の艇（F 609・L 6・K 4）＝返還後の払戻の再計算（表示オッズは返還前）。一時スクリプト `Temp/s16/mismatch.py`
- [x] W3 valid バックテスト（本体）— 既定（16:59:56〜17:00:36、exit 0、`reports/valid_20261222_170007/`）と `--virtual-bankroll 50000`（17:00:38〜17:01:18、exit 0、`reports/valid_20261222_170049/`）。ログ `reports/s16-backtest-{default,vb50000}.log`
  - 上限なし（10,000 円）17,601 件・回収率 140.22%・CI [134.88, 145.67]、（50,000 円）17,687 件・140.09%・CI [134.69, 145.50]、上限あり 292 件・148.34%・CI [111.21, 189.56]。flat_all 69.17%・boat1 91.36%・market_q 0 件。全月・全オッズ帯で 100% 超 → 要判断に（閾値は触らない）
- [x] W4 退避データの削除（本体、17:02:52 一覧 → 17:03:01 削除後）：対象 20 項目・6,671 ファイル・113,490,857 B を削除、残り 0。残したもの s12-diff.txt・s12-parse.exit・s12-parse.log（brief の対象外）。C: 空き 27,226,554,368 → 27,355,168,768 B
- [x] W5 ROADMAP（ヘッダ・フェーズ表 7/8/10・s13/s15 節の削除済み注記・s16 節・ループ外 3 項目）・report.md（表は `Temp/s16/tables.py` で CSV から機械生成）・vault-notes.md（ADR 0036・Gotcha 4・session）
- [x] 全体のテストと全体差分の評価 — 全体テスト：ruff 2 本 exit 0（283 files）・**1302 passed / 1 skipped**（75.5 s）
  - R1 **REVISE** MAJOR 2（`review-code-all-1.md`）：① 要判断 1 の根拠の数と説明が出典と合わない（ずれは 395 でなく 868 レース、「30〜50 ポイント」は月別 125〜155% と合わない、market_q 0 件は構造上 0 件で確認にならない、均等買いの内訳が数で示されていない、小 2 点）② ROADMAP の s12 節・NUM_BOOST_ROUND の申し送り・ループ外の参照先、state.md の古い記述、analyze_model.py の docstring
  - 対応（本体、記録の修正）：analyze_model.py §7 を全区分（差 0／≤10／≤100／>100、F・L・K の有無）と均等買いの分解（73.63% → 69.68% → 68.89%）に広げて再実行。868 レースすべて F・L・K あり・払戻が低い。report.md（要判断 1・見送り・学習曲線・発見 1・4・再現）、vault-notes.md、ROADMAP（s16 節に選択肢、s12 節・NUM_BOOST_ROUND 4 か所に注記、ループ外の参照先）、このファイルを直した
  - R2 **APPROVE**（`review-code-all-2.md`）。確認できなかった点（「1/Σ(1/o) ≤ 0.75」は全レースでは未確認）に合わせ、report.md の文言を精度だけ直した（結論は不変）
  - 最終の検証ゲート：ruff check exit 0、ruff format --check exit 0（285 files）、pytest **1302 passed / 1 skipped**（72.7 s）
- [x] コミット・push（このファイルを含めて 1 コミットで feature/boatev に push。コミット後にこのファイルは書き換えない）

## 次にやること

なし（完了）。次は利用者が要判断 1（valid の回収率 140% の点検をゲート 1 の前にするか）と閾値を決める

## 要判断

1. valid の回収率 140%（全月・全オッズ帯で 100% 超、モデル単体が市場を 0.059 上回る）。ゲート 1 の前に、テスト期間を使わずに上位の特徴量の時点を実データで点検するか（推奨）。report.md 要判断 1
2. 閾値は既定のまま（利用者が決める。1 の後がよい）
3. 仮想資金 50,000 円は見直し不要と見る（100 円未満の見送り 0、最後の賭けが期間の最終日）

## 既知の妥協

なし

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §3 の 1〜11（除外リストは model.py の公開定数、読み込み時に RuntimeError、today・backtest は変えない、backtest は既定と 50,000 円の 2 回、学習曲線は valid のみ、s12 のログ 3 ファイルは残す 等）
- 計画外に足したこと: analyze_model.py §6（市場 q の β だけの校正、q の校正表、Σ1/o）と §7（オッズ×100 と払戻の突き合わせ、均等買いの分解）。valid の odds_win・payouts を読む。学習結果が異例だったため
- 評価の主な指摘: W1 R1 BLOCKER（today のテストの自己比較）、全体 R1 MAJOR 2（記録の数・説明、古い記述）
- 2 周以上かかった失敗（Gotcha 候補）: implementer の報告と作業ツリーの食い違い、spy の上書きによる自己比較、`-I` で PYTHONIOENCODING が効かない、オッズ×100 と払戻のずれ（返還）
- flag によるモデル切り替え: なし
