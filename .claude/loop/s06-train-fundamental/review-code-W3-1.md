---
task: s06-train-fundamental
review: code W3 R1
reviewer: code-reviewer（fable）
date: 2026-12-10
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A5（W3 分）鮮度確認が max(dates) より後の日（テスト期間を含む）の results・races を開かない | `boatev/features.py:487-493`（`_KDays` の `before`）、`:634`（`before=days[-1]`） | `test_stale_days_does_not_open_later_k_days`（後の日を壊して記録係で確認、窓の日が記録される陽性対照つき） | 満たす |
| A8（W3 分）features が今の入力・版で作られていない日を、エラーの日・ファイルの無い日も含めて検出 | `boatev/features.py:623-642`（`stale_days`、`_plan_day(..., force=False)`） | `test_stale_days_fresh_after_run`・`test_stale_days_detects_changed_input`・`test_stale_days_missing_features`・`test_stale_days_error_day` | 満たす |
| 仮決め 12：`entry_dates(data_dir, start, end)` | `boatev/features.py:609-617` | `test_entry_dates_range` | 満たす |
| 仮決め 12／W3：dates が空なら `[]`、エラーは理由、飛ばしにならない日は定型文 | `boatev/features.py:620`、`:631-641` | `test_stale_days_fresh_after_run`、`test_stale_days_error_day` | 満たす |
| 制約：`_KDays(data_dir)` の既定の挙動を変えない | `boatev/features.py:487`（既定 None）、`:675`（run_features の呼び出しは無変更） | 既存の features テストを変更せずに通過、`test_stale_days_does_not_open_later_k_days` の後半 | 満たす |
| 制約：features の出力・`FEATURES_VERSION` を変えない／W3 の範囲に収まる | features.py の差分は `_KDays` の引数と新しい関数・定数だけ、test_features.py は末尾への追加だけ | 既存テスト | 満たす |

確認のために実行したこと：
- 全体を再実行し 595 passed / 4 skipped、対象 2 ファイルの ruff 2 本クリア
- 一時コピーで 13 個の変異を当て 12 個が落ちた（`before` を渡さない・`days[0]`・`<=`・races 側だけ絞らない・既定を絞る・`force=True`・エラー分岐や非飛ばし分岐の削除・`entry_dates` の両端を排他、など）。生き残りは補足 1 の 1 個
- 8 日の合成データに 25 回の乱択操作（K の再 parse・before_info の書き換えと削除・features の削除）をかけ、`stale_days(entry_dates(lo, hi))` が毎回「`run_features(lo, hi)` が飛ばさない日」と一致
- 窓の日の results を壊す・races を消す場合、打ち切りで古い出力が残る後続日も含めて全日が検出された
- `stale_days`・`entry_dates` の前後で data_dir 配下のファイル一覧・mtime・サイズは不変
- 400 日で 3.9 秒（1 日あたり約 10 ms）
- `_KDays`・`_plan_day` を使うのは features.py と test_features.py だけ

## 指摘

なし。

### 補足（マージを止めない）

1. 並べ替え・重複除去を固定するテストが無い：`features.py:631` の `days = sorted(set(dates))` を `list(dates)` に変えても全テストが通る。実装は正しい（`[R3, R1, R2, R2]` やイテレータでも正しい）。変異後の誤りは「古い」と誤報する側。固定するなら `stale_days(dd, [R3, R1, R2, R2]) == []` の 1 行
2. docstring の「max(dates) 以降の日の results・races は開かない」は 1 日ずれている（`features.py:628-629`）。max(dates) 当日の results・races のメタデータは `_check_kproxy` → `pageparse._kproxy_src` が開く。開かないのは max(dates) より後の日。A5 には影響しない

## 確認できなかったこと

- entries の無い日に features だけ残る場合（W4 への申し送り）：R1〜R3 を作ったあと R2 の entries を消すと、`entry_dates(R1, R3)` は `[R1, R3]`、`stale_days(その結果)` は `[]`、`run_features` も終了 0。一方 `read_processed("features", start=R1, end=R3)` は R2 の行も返す。`stale_days(dd, [R2])` と直接聞けば「entries が無い。boatev parse をやり直す」を返す。parse は 4 テーブルを常に一緒に書くので手で消さない限り起きない見込み。W4 側で期間内の features のある日も検査対象に足すかは W4 の評価で見てほしい
- 実データ・実規模での所要時間（外挿で学習＋検証の約 2,000 日は 20 秒前後、未計測）
- parse・pageparse・features の書き込みと `stale_days` の同時実行（未試行。stale_days は読むだけ）
- `stale_days` から漏れる例外：`_list_table_dates` の OSError は外に出る。W4 の手順 7 が OSError を終了 1 にする前提
