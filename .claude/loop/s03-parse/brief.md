# ブリーフ: s03-parse（ROADMAP フェーズ4 parse）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`（開始時点の最新コミットは `936931e`）。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md`、`.claude/loop/ROADMAP.md`、前タスクの申し送り（`.claude/loop/s02-download-pagefetch/state.md` と ROADMAP の「s02 で済んだこと」）に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s03-parse/`（state.md / plan.md / review-*.md）に残す。

## 環境（このPC固有。前タスクから引き継ぎ）
- venv 作成済み: `.venv\Scripts\python.exe`（Python 3.14.6）。再作成しない。`config.yaml` は作成済み（role: exec、sevenzip: C:/Users/81901/AppData/Local/boatev/full/7z.exe）。role と sevenzip は変更しない。
- **取得・解凍・pytest を昇格した端末で走らせない**（保護 DACL の残骸問題。s02 の発見）。
- pytest は素の実行だと既存の残骸（%TEMP%\pytest-of-81901 と .pytest_cache、削除には昇格が要る＝要判断のまま）で終了処理が終了コード 1 になる既知の問題がある。判定は回避策コマンドで行う:
  `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base`
- 開始時点のゲート状態: ruff 2 本クリア、pytest 275 passed / 1 skipped（回避策付き）。
- git の user.name / user.email は未設定。設定は変えず、前回同様 `git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットする。

## やること（ROADMAP フェーズ4 parse の受入基準どおり。spec 実装順序 6）
- `boatev parse` を実装する。Shift_JIS・全角数字・全角スペースを正規化し、B → races / entries、K → races（気象）/ results / payouts を Parquet で `data/processed/` に出す（テーブル定義は spec「データ仕様」）。
- 連結列（モーター2連率とボート番号が `57.14158` と連結する等）は桁数指定の正規表現で切り出す。
- 入力ファイルは `[BK]YYMMDD.TXT` の形だけを対象にする。場所は `lzh.extracted_txt(data_dir, kind, date)` で引く。`data/raw/` 内の `.extract-*`・`.part` の残骸、`data/raw/precheck/` の要約 JSON、`data/raw/.locks/`、`data/raw/pages/` は走査対象外。
- B の場マーカーは `NNBBGN`、K は `NNKBGN`。B のレース見出しは NFKC 後 `^[ \t]*(\d{1,2})R\s`（1R〜9R は生で全角スペース＋全角数字）。
- テスト: 合成フィクスチャで値を照合する（払戻金、欠場・失格・F/L の扱いを含む）。`tests/fixtures/real/lzh/` には実ファイル（b231209・b261208・k261208）があるので、実ファイルでの照合テストも skip させずに通す。
- Parquet の書き出しに新しい依存が要る場合は、pyproject.toml と requirements.txt / requirements-dev.txt の両方に `==` 固定で追加し、両PCで同じ環境になる形を保つ（CLAUDE.md の依存ルール）。

## 実データでの確認（ネットワークアクセスは一切なし）
- 取得は行わない。既に `data/raw/` にある実データ（2026-12-02〜08 の1週間分、2023-12-09、2025-12-09、2026-11-09 など）に対して parse を実行し、出力 Parquet の行数・キー（race_id = 日付8桁＋場コード2桁＋レース番号2桁）・払戻の数件照合まで確認してよい。

## やらないこと
- フェーズ5（pageparse）以降には進まない。オッズ・直前情報ページや LZH の新規取得もしない（parse はローカル処理のみ）。
- 長期取得（ステップ5）は開始しない。学習期間の確定（ステップ8）もしない。
- テスト期間のデータでバックテストしない。自動投票は実装しない。
- main へマージしない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / pytest（回避策コマンドで全通過。real フィクスチャ不在による skip は可とし件数を報告する。ただし実行PCには実LZHがある分は skip させない）。
- ROADMAP のフェーズ4の状態欄と申し送りを更新する。
- `feature/boatev` にコミットして push する（作成者は上記の `git -c` 方式）。push が認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。要判断事項は state.md の要判断に積む（既存の要判断：1点の上限額は仮1000円、Vault転記先、git user設定、pytest残骸の削除、長期取得の開始可否）。
