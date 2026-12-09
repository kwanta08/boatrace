# ブリーフ: s04-pageparse（ROADMAP フェーズ5 pageparse）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`（開始時点の最新コミットは `7fe289b`）。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md`、`.claude/loop/ROADMAP.md`、前タスクの申し送り（`.claude/loop/s02-download-pagefetch/state.md`、`.claude/loop/s03-parse/state.md`、ROADMAP の「s02 で済んだこと」「s03 で済んだこと」）に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s04-pageparse/`（state.md / plan.md / review-*.md）に残す。

## 環境（このPC固有。前タスクから引き継ぎ）
- venv 作成済み: `.venv\Scripts\python.exe`（Python 3.14.6）。再作成しない。`config.yaml` は作成済み（role: exec、sevenzip は変更しない）。
- **取得・解凍・pytest を昇格した端末で走らせない**（保護 DACL の残骸問題）。
- pytest の判定は回避策コマンドで行う（残骸は要判断のまま）:
  `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s04`
  （並行実行時は basetemp をプロセスごとに分ける）
- 開始時点のゲート状態: ruff 2 本クリア、pytest 379 passed / 1 skipped（回避策付き）。
- git の user.name / user.email は未設定。設定は変えず、前回同様 `git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットする。

## やること（ROADMAP フェーズ5 pageparse の受入基準どおり。spec 実装順序 7）
保存済み HTML をパースして Parquet を出す。出力先・形式はフェーズ4（parse）の流儀（`data/processed/<table>/<YYYYMMDD>.parquet`、読み出しは `boatev.parse.read_processed`）に揃える。

1. **odds_win**: 保存オッズページ（UTF-8、title は「オッズ（単勝・複勝）｜…」）→ 6艇分の単勝オッズ。列は spec「データ仕様」（race_id, boat, snapshot, odds, fetched_at）。
   - snapshot / fetched_at の決め: 過去ページは確定オッズとして snapshot=final とし、fetched_at はファイルの保存時刻を使う案を第一候補に、plan で決めて記録する。
   - CLI の形（`boatev parse` の拡張か、別サブコマンドか）は plan で決めて記録する。既存の `boatev parse`（B・K）の挙動は壊さない。
2. **before_info（source=page）**: 保存直前情報ページ（title は「直前情報｜…」）→ 展示タイム、展示進入、チルト、部品交換、気象。列は spec「データ仕様」。
3. **before_info（source=k_proxy）**: ページが無い期間の代用として、K 由来の parse 結果（results.exhibition_time と races の気象 weather・wind_dir・wind_speed・wave）から作る。K の欠場（K0/K1）は results に行があり status=K・展示と進入は null（s03 申し送り）。
4. **欠場艇を判別できる**こと（odds_win に行が無い、または明示の方法で）。
5. **形が違うページを弾く**: precheck が保存したメンテナンス画面など、title や中身が合わないページはエラーとして扱い、黙って空データを書かない（s02 申し送り）。

## テストと照合
- 合成フィクスチャで値を照合する。実サンプルは `tests/fixtures/real/pages/`（odds/beforeinfo の 20261208/03_01・03_12、20231209/01_01。git 管理外）を使い、実ファイルのテストを skip させずに通す。
- 実データでの照合（ネットワークなし）: `data/raw/pages/` の保存ページ（2023-12-09、2025-12-09、2026-11-09、2026-12-07・08 等）に対して実行し、次を確かめる。
  - odds_win の単勝オッズと、同じ race_id の payouts（win）の払戻が整合する（確定オッズと払戻の関係として説明できる範囲か）。
  - before_info（source=page）の展示タイムと、同じ race_id の results.exhibition_time が一致する（spec のリーク防止ルール4の確認に相当）。
  - k_proxy と page が両方そろうレースで、代用値と実値の一致度を数値で報告する。

## やらないこと
- フェーズ6（features）以降には進まない。新規の取得（LZH・ページとも）もしない。保存済みファイルの処理のみ。
- 長期取得（ステップ5）は開始しない。学習期間の確定（ステップ8）もしない。
- テスト期間のデータでバックテストしない。自動投票は実装しない。
- main へマージしない。races.grade の出典（要判断）には手を付けない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / pytest（回避策コマンドで全通過。real フィクスチャ不在による skip は可とし件数を報告する。実行PCにある実ページ分は skip させない）。
- ROADMAP のフェーズ5の状態欄と申し送りを更新する。
- `feature/boatev` にコミットして push する（作成者は上記の `git -c` 方式）。push が認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。要判断事項は state.md の要判断に積む（既存の要判断：grade 出典、1点の上限額は仮1000円、Vault転記先、git user設定、pytest残骸の削除、長期取得の開始可否）。
