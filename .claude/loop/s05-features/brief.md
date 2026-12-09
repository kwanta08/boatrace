# ブリーフ: s05-features（ROADMAP フェーズ6 features）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`（開始時点の最新コミットは `e1715d0`）。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md`、`.claude/loop/ROADMAP.md`、前タスクの申し送り（`.claude/loop/s03-parse/state.md`、`.claude/loop/s04-pageparse/state.md`、ROADMAP の「s03 で済んだこと」「s04 で済んだこと」のフェーズ6向け項目）に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s05-features/`（state.md / plan.md / review-*.md）に残す。

## 環境（このPC固有。前タスクから引き継ぎ）
- venv 作成済み: `.venv\Scripts\python.exe`（Python 3.14.6）。再作成しない。`config.yaml` は作成済み（role: exec、sevenzip は変更しない）。
- **取得・解凍・pytest を昇格した端末で走らせない**（保護 DACL の残骸問題）。
- pytest の判定は回避策コマンドで行う:
  `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s05`
  （並行実行時は basetemp をプロセスごとに分ける）
- 開始時点のゲート状態: ruff 2 本クリア、pytest 456 passed / 4 skipped（回避策付き）。
- git の user.name / user.email は未設定。設定は変えず、前回同様 `git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットする。

## 同時実行中の長期取得に触れない（重要）
- いまこのPCではタスクスケジューラ `BoatEvFetchLong` が長期取得を実行中（download 2020-01-01〜2026-12-09 → odds → beforeinfo 2024-07-01〜2026-12-08、ログ `C:\Users\81901\boatev-loop\fetch-long.log`）。
- このタスクでは取得コマンド（download / odds / beforeinfo）を実行しない。`data/raw/` は読みも書きもしない（フィクスチャは `tests/fixtures/` と既存の `data/processed/` を使う）。
- 長期分の `boatev parse` / `pageparse` も実行しない。特徴量の実装とテストは、既に parse・pageparse 済みの10日分（2023-12-09、2025-12-09、2026-11-09、2026-12-02〜08）と合成フィクスチャで行う。

## やること（ROADMAP フェーズ6 features の受入基準どおり。spec 実装順序 9）
特徴量表（spec「特徴量設計」）を Parquet から作る。読み出しは `boatev.parse.read_processed` を正とする。

1. **特徴量の各区分を作る**: 枠（枠番・コース想定）、期別（勝率・2連率など期別成績）、機材（モーター・ボートの期別成績）、直前（展示タイム・展示進入・チルト・部品交換・気象）、相対値（レース内での差・順位・z-score など）、履歴（選手・モーター等の過去成績の集計）、場の特性（場ごとの集計）。区分の正確な定義は spec「特徴量設計」に従う。
2. **リーク防止（時点ルール 1〜6、受入基準②）**:
   - 履歴・場の特性は**前日までの K だけ**から作る。同日の前レースも使わない。
   - 結果列（本番進入・ST・レースタイム・着順など）とオッズは特徴量に使わない。
   - 上記を**テストで機械的に確かめる**（例: 同日の結果を改変してもその日の特徴量が変わらない、前日の結果を改変すると変わる、禁止列が入力に含まれない）。
3. **日付単位の分割ユーティリティ（受入基準③）**: 同じ日が学習・検証・テストの期間をまたがない分割（spec「検証」の期間定義と整合させる）。

## 前タスクの申し送りで決めるべき点（plan で決めて記録する）
- レースの集合を B 基準にするか（K にだけあるレースは entries が無い。s03 申し送り）。
- 直前情報の気象の扱い（s04 申し送り）: (1) 1R の page の気象は締切より後の値 → 使わない／K の値に置き換える等を決める。(2) k_proxy の気象は page より後の観測で、両者の4項目一致は 5/22 → page と k_proxy が混ざる期間の扱い（出典で分ける・片方に寄せる等）を決める。(3) 展示タイムは page と K で一致済み。(4) 展示進入・チルト・部品交換は page の期間だけ存在し k_proxy では null。
- 特徴量の出力形式（テーブル名・1行の単位・保存先）は parse / pageparse の流儀（`data/processed/<table>/<YYYYMMDD>.parquet`、1日1ファイル）に揃えるか、plan で決める。

## やらないこと
- フェーズ7（train-fundamental）以降には進まない。学習・モデル作成はしない。
- 上記のとおり、取得・長期分の parse / pageparse はしない。テスト期間のデータでバックテストしない。自動投票は実装しない。
- main へマージしない。races.grade の出典（要判断）には手を付けない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / pytest（回避策コマンドで全通過。real フィクスチャ不在による skip は可とし件数を報告する）。
- リーク防止テストが受入基準②の内容をカバーしていることを報告に明記する。
- ROADMAP のフェーズ6の状態欄と申し送りを更新する。
- `feature/boatev` にコミットして push する（作成者は上記の `git -c` 方式）。push が認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。要判断事項は state.md の要判断に積む（既存の要判断：grade 出典、1点の上限額は仮1000円、Vault転記先、git user設定、pytest残骸の削除、欠場の表記確認）。
