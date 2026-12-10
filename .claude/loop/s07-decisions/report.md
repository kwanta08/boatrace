---
task: s07-decisions
date: 2026-12-10
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 e36bae2）
---

# 完了報告 — s07-decisions（利用者決定 7 件のうちコード変更 3 件）

## プロンプト

`.claude/loop/s07-decisions/brief.md` および起動指示に基づき、`autonomous-dev-loop` スキル（通常コース、plan 評価・実装・コード評価を別プロセス `agy -p`、評価役 `--mode plan` で実行）に従って以下を完了する。

- 事前確認：`.venv/Scripts/python.exe` で `ruff check .`、`ruff format --check .`、`pytest`（`--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s07`）を再実行し、開始ベースライン `616 passed / 4 skipped` を確認する。
- **W1（決定 1-(b)）**：`boatev/model.py` の検証期間による早期打ち切り（`EARLY_STOPPING_ROUNDS`・`valid_sets`・コールバック）を廃止し、名前付き定数 `NUM_BOOST_ROUND` による固定回数学習へ変更する。`boatev/train.py` のメタデータ・docstring・標準出力で「固定回数（`best_iteration == NUM_BOOST_ROUND`）」と「検証対数損失は温度 T のみ検証期間で決めた値」であることを明示し、固定回数根拠と「実データ学習後に見直す」旨を `plan.md`・`state.md` に記録する。
- **W2（決定 2-(a)）**：実データ 10 日分の `event_name` 実例とボートレース公式グレード命名を根拠に、`event_name` から `grade`（`SG` / `G1` / `G2` / `G3` / `一般`、判定不能は `None`）を推定する規則を `parse_b` に実装し、単体テストで固定する。`PARSE_VERSION` を上げて既存実データ 10 日分で `parse` を再実行し、grade 分布（件数・`null` 割合）を記録する。`features` への `grade` 追加は対象外とし `ROADMAP.md` へ申し送る。
- **W3（決定 7）**：`boatev` の取得コマンドを実行せず、`boatev/pages.py` の URL 構成に従って欠場レース 3 件（`20231209/21_10` 欠場 1、`20231209/19_08` 欠場 2、`20261109/02_07` 欠場 3 の `odds`・`beforeinfo` 計 6 ページ）を 3 秒以上間隔で直接ダウンロードし、`looks_like_page` 検査後に `tests/fixtures/real/pages/` へ保存する。受け口テスト 3 件を実行し、仮定と異なる場合はパーサーを実表記に合わせて修正する。
- 不変条件：`boatev` 取得コマンド不実行、`data/raw/` 読み書き禁止、長期分の `parse`/`pageparse`/`features` 不実行（W3 直接取得と W2 既存 10 日分 `parse` 再実行のみ例外）、テスト期間未使用、フェーズ 8 未着手、pickle 不使用、非昇格端末での実行、main マージ禁止。
- 完了条件：W1〜W3 の実装・コード評価 APPROVE、全体差分評価 APPROVE、検証ゲート全通過、`.claude/loop/ROADMAP.md` 更新、本レポート作成、`feature/boatev` へのコミット＆push（作業ツリークリーン）。

## 変更

plan は評価 2 周（`review-plan-1.md` REVISE［MAJOR 2］→ `review-plan-2.md` APPROVE［BLOCKER 0 / MAJOR 0］）を経て承認し、W1〜W3 を直列で実装・検証・評価したあと、全体差分の結合評価（`review-code-all-1.md` APPROVE）を通した。

- **W1: 早期打ち切りを固定回数にする**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で `review-code-W1-1.md` APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］。`claude-opus-5-5-high` は headless `--mode plan` コマンド権限制約で 2 回拒否されたため計画どおりフォールバック）
  - **固定回数とその根拠**：`NUM_BOOST_ROUND = 500` を採用（変更前の上限 `2000` は `EARLY_STOPPING_ROUNDS = 100` を前提とした上限値であり、そのまま固定すると `learning_rate = 0.05`・`num_leaves = 31` に対して木数が過大になりやすく学習時間も約 2 倍［合成 300 レース比較：2000 回 3.91s / `loss_T=1.4457` vs 500 回 1.96s / `loss_T=1.4275`］となるため、表形式 GBDT の標準的固定回数として `500` を設定）。実データ学習が未実施のため実測根拠は無く、**実データ学習後に見直す**前提を `plan.md`・`state.md`・`ROADMAP.md` に記録した。
  - [`boatev/model.py`](file:///C:/Users/81901/boatrace/boatev/model.py)：`NUM_BOOST_ROUND = 500` へ変更、`EARLY_STOPPING_ROUNDS` を削除、`train_booster(x_train, y_train)` から検証引数・`dvalid`・`valid_sets`・`callbacks` を取り除き `current_iteration()`（`== 500`）を返すように更新。docstring を固定回数学習（早期打ち切りなし、温度 T のみ検証期間で決定）へ更新。
  - [`boatev/train.py`](file:///C:/Users/81901/boatrace/boatev/train.py)：`_train_and_save` から `x_valid`・`y_valid` 構築を除いて `model.train_booster(x_train, y_train)` を呼び出すように変更。`fundamental.json` メタデータから `early_stopping_rounds` を削除して `"early_stopping": False` と `valid["tuned_on_valid"] = ["temperature"]` を追加し、標準出力を `学習回数（固定）: {best_iter}` および `検証期間の対数損失（レース単位の平均、温度 T のみ検証期間で決定）: ...` に更新。
  - [`tests/test_model.py`](file:///C:/Users/81901/boatrace/tests/test_model.py)・[`tests/test_train.py`](file:///C:/Users/81901/boatrace/tests/test_train.py)：`NUM_BOOST_ROUND == 500` と `EARLY_STOPPING_ROUNDS` 非存在、`lgb.train` に `valid_sets`/`callbacks` が渡らず `lgb.early_stopping` が呼ばれないこと、固定 500 回学習＋`fit_temperature` 後の対数損失・1 号艇勝率最大、およびメタデータ・標準出力の固定回数／T のみ検証期間決定表示を検証。

- **W2: `grade` を開催名から推定する**（implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で `review-code-W2-1.md` APPROVE［BLOCKER 0 / MAJOR 0 / 既存 2］）
  - **推定規則と根拠**：既存実データ 10 日分（123 場日・全 60 種の `event_name`）とボートレース公式グレード体系から規則を設計（NFKC 正規化後、①明示表記 `SG` / `PG1` / `G1`〜`G3` / ローマ数字・英数字境界 → ②上位語を含む下位大会名 `クイーンズクライマックスシリーズ`・`QCシリーズ` [`G3`] / `レディースオールスター` [`G2`] / `ヤングダービー` [`G1`] / `スピードクイーンメモリアル` [`G1`] → ③SG 固定大会名［併催 `チャレンジカップ` 優先かつ単独 `レディースチャレンジカップ` を除く否定後読み・境界付き `グランプリ`・`全日本選手権`］→ ④G1 固定大会名・地区選手権および場外/附帯施設語［`ボートピア`/`ミニボートピア`/`オラレ`/`チケットショップ`/`外向発売所` と ASCII 単語境界・大小文字無視の `BTS`/`MBP`/`BP`/`Mooovi`］を含まず `開設(\d{2,3})周年記念` が 50 周年以上のもの → ⑤G2 固定大会名［`レディースチャレンジカップ`・`モーターボート大賞` 等］→ ⑥G3 固定大会名［`オールレディース`・`マスターズリーグ`・`マスターズ第\d+戦`・`イースタン/ウエスタンヤング`・`企業杯`］→ ⑦一般と確定できるシリーズ［`ルーキーシリーズ`・`ヴィーナスシリーズ`・`ヴィーナスS第\d+戦`・`にっぽん未来プロジェクト競走`・`ミッドナイトボートレース`・`MNBR`・`一般戦`］→ ⑧それ以外の企業冠大会・不明開催名は推測で埋めず `None`）。
  - [`boatev/parse_b.py`](file:///C:/Users/81901/boatrace/boatev/parse_b.py)：`GRADES` 定数と `infer_grade(event_name)` を実装し、`_parse_block` で `races.grade` に設定。
  - [`boatev/parse.py`](file:///C:/Users/81901/boatrace/boatev/parse.py)：`PARSE_VERSION = "2"` へ更新、`SCHEMAS["races"]` の `grade` コメント更新（K のみレースの `grade=None` は維持）。
  - [`tests/test_parse_b.py`](file:///C:/Users/81901/boatrace/tests/test_parse_b.py)・[`tests/test_parse.py`](file:///C:/Users/81901/boatrace/tests/test_parse.py)：131 ケースの `test_infer_grade_examples`、`parse_b` 統合テスト、`PARSE_VERSION == "2"` および `run_parse` 出力確認を追加（既存合成フィクスチャ `NAME_04`/`NAME_20` は `None` 互換）。

- **W3: 欠場レースの実ページ取得と受け口テスト・補強**（直接取得は統括役、テスト補強は implementer `gemini-4-carbon-medium`、code-reviewer `gemini-4-neon-high` 1 周で `review-code-W3-1.md` APPROVE［BLOCKER 0 / MAJOR 0 / 既存 0］）
  - **実 HTML 表記の確認結果**：6 ページすべてでオッズ欠場セルは `<td class="oddsPoint is-miss is-fColor1">欠場</td>`、直前情報欠場艇は `<tbody class="is-fs12 is-miss">`（展示タイム・チルト・プロペラ `&nbsp;`、部品交換 `<ul class="labelGroup1">` 空、スタート展示除外）であり、既存の `boatev/parse_pages.py` の仮定（「欠場」表記・空欄許容）と完全一致したためパーサー本体および `PAGEPARSE_VERSION` の修正は不要であった。
  - [`tests/test_parse_pages_real.py`](file:///C:/Users/81901/boatrace/tests/test_parse_pages_real.py)・[`tests/test_parse_pages.py`](file:///C:/Users/81901/boatrace/tests/test_parse_pages.py)：陳腐化していた未保存コメントを更新し、`o.absent == (boat,)`・欠場艇の `exhibition_time`/`exhibition_course`/`tilt` が `None` であること、ならびに実 HTML と同一の `class="oddsPoint is-miss is-fColor1"` および `tbody.is-fs12.is-miss` の合成テストを追加。

- **全体記録**：[`ROADMAP.md`](file:///C:/Users/81901/boatrace/.claude/loop/ROADMAP.md)・[`state.md`](file:///C:/Users/81901/boatrace/.claude/loop/s07-decisions/state.md) を更新し、全体差分評価（`gemini-4-neon-xhigh`、`review-code-all-1.md`）で `APPROVE` を取得。

## 検証

### 1. ベースライン確認（変更前）
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `144 files already formatted`（exit 0）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s07` → `616 passed, 4 skipped in 31.78s`（exit 0、期待どおり一致）

### 2. W2 実データ 10 日分 `parse` 再実行と grade 分布（`PARSE_VERSION = "2"`）
- 既存処理済み 10 日分に限定して 4 回実行（`--from 2023-12-09 --to 2023-12-09`、`2025-12-09`、`2026-11-09`、`2026-12-02 --to 2026-12-08`）：全 10 日書き出し・エラー 0・計 1,476 レース（`data/raw/` 内既存 `.TXT` のみ使用、所要約 0.8 秒）。
- `data/processed/races/*.parquet`（10 日分）の集計結果（全 60 種の `event_name` で誤分類 0 を目視確認）：
  - `G1`: **168** レース（**11.38%**）— 周年記念 6 種（`開設71〜73周年記念`）＋ `第54回高松宮記念特別競走`
  - `G3`: **96** レース（**6.50%**）— `オールレディース` 2 種 ＋ `日本モーターボート選手会会長賞 マスターズ第10戦`
  - `一般`: **216** レース（**14.63%**）— `にっぽん未来プロジェクト競走` 4 場・`ルーキーシリーズ` 2 種・`ヴィーナスシリーズ`/`ヴィーナスS第17戦` 3 種・`MNBR`・`ミッドナイトボートレース`
  - `null`（`None`）: **996** レース（**67.48%**）— BTS 開設記念 7 種・Mooovi 浜名湖 7 周年記念・三国ボートレース大賞・企業冠杯等
  - `SG`: **0** レース（**0.00%**） / `G2`: **0** レース（**0.00%**）

### 3. W3 欠場レース 6 ページの直接取得・受け口テスト結果
- `boatev.pages.page_url` / `looks_like_page` / `save_atomic` と標準 `urllib.request`（UA `boatev/0.1.0 (private use)`、timeout 30s、リクエスト間隔 3.5 秒）で取得（`boatev` 取得コマンド・`data/raw/` 不使用）：
  - `odds/20231209/21_10.html`: HTTP 200 / 35,598 B / `looks_like_page=True`
  - `beforeinfo/20231209/21_10.html`: HTTP 200 / 48,655 B / `looks_like_page=True`
  - `odds/20231209/19_08.html`: HTTP 200 / 35,261 B / `looks_like_page=True`
  - `beforeinfo/20231209/19_08.html`: HTTP 200 / 48,282 B / `looks_like_page=True`
  - `odds/20261109/02_07.html`: HTTP 200 / 34,892 B / `looks_like_page=True`
  - `beforeinfo/20261109/02_07.html`: HTTP 200 / 47,994 B / `looks_like_page=True`
- `.venv/Scripts/python.exe -m pytest tests/test_parse_pages_real.py -v -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s07` → `9 passed in 1.50s`（欠場 3 件含む全実ページ通過）

### 4. 最終検証ゲート・レビュー結果（コード変更完了後）
- `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`（exit 0）
- `.venv/Scripts/python.exe -m ruff format --check .` → `150 files already formatted`（exit 0）
- `.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s07` → **`752 passed, 1 skipped in 41.53s`**（exit 0。ベースライン比 +136 passed、skip は 4 → 1 件へ 3 件解消。残り 1 件の skip は `tests/test_precheck.py::test_real_b_file_venue_detection` の `b261001.lzh` 不在）
- コード評価：
  - `review-code-W1-1.md`: APPROVE（BLOCKER 0 / MAJOR 0 / 既存 0）
  - `review-code-W2-1.md`: APPROVE（BLOCKER 0 / MAJOR 0 / 既存 2：`features.py:123` と `model.py:297` の `grade` 全行 null 記述がスコープ外のため残存）
  - `review-code-W3-1.md`: APPROVE（BLOCKER 0 / MAJOR 0 / 既存 0）
  - `review-code-all-1.md`: APPROVE（BLOCKER 0 / MAJOR 0 / 既存 2）
