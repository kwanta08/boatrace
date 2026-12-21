# review-plan-2（plan-reviewer、2026-12-21）

VERDICT: REVISE

BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC1 | W1・W2・W3 | 合成 W1 6 本・W2 4 本・W3 7 本、実サンプル `test_real_s12_*` | 対応あり。住之江 9R（`K200410.TXT` 1682 行目 12KBGN、1885 行目 K0 展示 6.94）と平和島 3R（3061 行目 04KBGN、3130 行目以降 F×5・着 00 ST 0.12・レース不成立）を確認 |
| AC2 | W3 | `test_parse_version_is_3`＋既存 3 か所の書き換え | 対応あり（`tests/test_parse.py:530・537・541`） |
| AC3 | V1 | ログの最終行と終了コード | 対応あり |
| AC4 | V1 | 差分スクリプト | 対応あり |
| AC5 | 全部 | 再実行 | 対応あり |
| AC6 | 最後 | — | 対応あり |

## 指摘

### [MAJOR] 未登録の場の警告は、その日を書き出した回にしか出ない。仮決め 1 の当日運用の分析と、現挙動を固定するテストは、この点を前提にしていない

- 該当：plan §3 仮決め 1 の当日運用への影響（「後で `--prepare` を再実行すれば入る」「気付く手掛かりは警告の行だけ」）、§2 W3 の `test_run_parse_reports_unpublished_venues` と `test_prepare_with_unpublished_venues_pins_current_behavior`、要判断の選択肢「今のまま（警告の行だけ）」
- 理由：`_process_day` は B・K の sha256 と版が一致する日を parse せずに `_DayResult(True, sources, {})` で返す（`boatev/parse.py:323-329`）。このとき `run_parse` は「飛ばし」の 1 行だけ。(i) B(D) が未登録のまま prepare を再実行すると、download は D を取り直すが中身が同じなら parse は飛ばし、警告なしで終了 0 になる。(ii) K(D−1) の部分欠けの警告は最初に書き出した 1 回だけで、再実行・翌日以降・`boatev parse` では出ない
- 示し方：合成 B(D) に未登録ブロックを置き、`no_download` で `run_prepare` を同じ now で 2 回呼ぶ。2 回目の出力に警告は無く「飛ばし」だけ（`parse.py:328` の `tables_up_to_date`）
- 選択肢：(a) 仮決め 1 に「警告は書き出した実行でだけ出る」と明記し、pin テストに「同じ raw で 2 回目の prepare は警告なしで終了 0」を足す。(b) 未登録の場を parquet のメタデータに残し、飛ばしたときも警告（設計が広がるので要判断に積む方が範囲に合う）

## 確認できなかったこと

- 合成 K(D−1) を作るには K260115.TXT の各場ブロックの日付行を D−1 に書き換える必要がある（`parse_k.py:286`）。implementer が気付ける範囲
- K(D) に未登録の場がある日の `today --settle` は、その場のレースを `UNSETTLED_NO_RESULTS` で未精算として表示すると読める（`betslog.py:64`、`today.py:1573`）。テストは走らせていない
- `--race` の挙動は追っていない。pytest は実行していない

## 前周指摘の解消状況

- [MAJOR] 未登録の場の扱いを要判断に回していない／today への影響の分析とテストが足りない — 解消（ただし今回の修正の警告の行に上の新しい MAJOR）
- 既存テストの `"2"` 固定 3 か所 — 解消

## 本体の確認（2026-12-21）

- `boatev/parse.py:323-329`：`if not force and tables_up_to_date(cfg.data_dir, date, meta, SCHEMAS): return _DayResult(True, sources, {})` → 事実どおり
- 対応：選択肢 (a)（plan revision 3）。(b) は要判断の選択肢に載せる
