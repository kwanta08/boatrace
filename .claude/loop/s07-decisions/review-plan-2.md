VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC-1a（早期打ち切り削除・固定回数 `NUM_BOOST_ROUND = 500`） | W1 | `tests/test_model.py::test_model_features`, `test_train_booster_wiring`, `test_train_learns_signal`（`best == NUM_BOOST_ROUND`・`fit_temperature` 後の損失検証）, `test_training_deterministic` | OK |
| AC-1b（`train.py` メタデータ・標準出力で固定回数と「T のみ検証期間決定」を明示） | W1 | `tests/test_train.py::test_train_writes_model_and_json`, `test_trains_on_train_period_and_fits_t_on_valid` | OK |
| AC-2a（`event_name` → `grade` 推定規則実装・`parse_b` 反映） | W2 | `tests/test_parse_b.py::test_infer_grade_examples`, `test_parse_b_infers_grade_from_event_name` | OK |
| AC-2b（`PARSE_VERSION = "2"`・既存 10 日分 `parse` 再実行・grade 分布を `report.md` 記録） | W2 | `tests/test_parse.py`、10 日分 `boatev parse` 再実行＋Parquet 集計 | OK |
| AC-3a（`boatev` 取得コマンド不使用で 6 ページ直接取得・`looks_like_page` 検査・fixtures 保存） | W3 | 直接取得スクリプト実行（`config.example.yaml` 準拠 UA・timeout 30s・3.5 秒間隔）＋HTTP 200 / `looks_like_page` ログ（＋`tests/test_pages.py::test_real_pages_pass_shape_check`） | OK |
| AC-3b（`test_real_absent_boat_pages` 3 件通過・必要時テストを弱めずパーサー修正） | W3 | `tests/test_parse_pages_real.py`, `tests/test_parse_pages.py` | OK |
| AC-ALL（検証ゲート全通過・skip 4 → 1 件想定） | 全体 | `ruff check .`, `ruff format --check .`, `pytest`（`--basetemp`） | OK |

## 指摘
（なし）

## 確認できなかったこと
- 実データ 10 日分の `event_name` 全 60 種の実物 — `--mode plan` のため Python / Parquet 読み出し不可、また不変条件により `data/raw/` を参照していない（`plan.md` 3.2 節および `.claude/loop/s07-decisions/state.md` の記載を確認）。
- `tests/test_model.py::test_train_learns_signal` の `NUM_BOOST_ROUND = 500`・`fit_temperature` 後の実測通過 — `--mode plan` のため pytest 実行不可（`plan.md` 3.1 節の計測値 `T=5.120`・`loss_T=1.4275 < math.log(6) - 0.1` と `tests/test_model.py:412-427` の整合を確認）。
- W3 の対象 6 ページの実際の HTTP 応答および欠場表記 — 未取得のため未確認（`boatev/pages.py:21-53`・`boatev/__init__.py:3`・`config.example.yaml:20-21`・`tests/test_parse_pages_real.py:80-91` との整合は確認済み）。
- `data/raw/` に既存 10 日分の解凍済み `.TXT` がすべて揃っているか — 不変条件により `data/raw/` を未参照（`boatev/parse.py:160-196` により `.TXT` が揃っていればロック不要、欠損日があれば `fetch_lock("lzh")` を試みる点は前周と同様）。

## 前周指摘の解消状況
1. **[MAJOR] W1: `tests/test_model.py::test_train_learns_signal` の `T=1.0` 損失検証が固定 500 回学習と衝突するおそれがある** — **解消**
   - `plan.md` 2 節（AC-1a）および 5 節 W1（109〜115 行目）に、`test_train_learns_signal` で `trained["best"] == model.NUM_BOOST_ROUND` と `fit_temperature` 後の温度 `T` を用いた `loss < math.log(6) - 0.1`・1 号艇勝率最大を検証する方針、および `trained` fixture・`test_training_deterministic`・`tests/test_train.py` の `rec_tb` の 2 引数化が明記された。`boatev/model.py`・`boatev/train.py`・`tests/test_model.py`・`tests/test_train.py` の実コードおよび呼び出し元（`git grep` で確認）とも矛盾なし。
2. **[MAJOR] W2: `infer_grade` の規則順で SG/G2 併催の「チャレンジカップ」が G2 に誤分類される・施設除外語の境界と大小文字が未指定** — **解消**
   - `plan.md` 3.2 節（58〜60・75〜81 行目）で、SG 規則（規則 3）の `チャレンジカップ` に固定幅負後読み `(?<!レディース)(?<!レディース\s)(?:^|\s|第\d+回|ボートレース)チャレンジカップ` を採用し、`レディースチャレンジカップ` を G2 規則（規則 5）へ移動したことで、併催 `第26回チャレンジカップ/第10回レディースチャレンジカップ` は `"SG"`、単独の `第10回レディースチャレンジカップ`（空白入り含む）は `"G2"` となることを確認した。また PG1/G3 併催の `クイーンズクライマックスシリーズ` / `QCシリーズ` を G3 優先とする意図も明記された。
   - 規則 4（48・79 行目）の ASCII 施設除外語に `(?<![A-Za-z0-9])(?:BTS|MBP|BP|Mooovi)(?![A-Za-z0-9])`（`re.IGNORECASE`）が明記され、`JBP杯 開設71周年記念競走`（`"G1"`）・`MOOOVI浜名湖開設50周年記念`（`None`）および併催例が 5 節 W2 の単体テスト対象に加えられた。
- なお、前周「確認できなかったこと」で触れた W3 の直接取得時の User-Agent・timeout についても、`plan.md` 3.3 節（90 行目）に `config.example.yaml` 準拠（`boatev/0.1.0 (private use)`・30 秒）と明記され、`boatev/__init__.py`・`config.example.yaml` と一致していることを確認した。
