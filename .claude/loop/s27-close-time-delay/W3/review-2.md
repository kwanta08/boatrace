VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

対象: worktree C:/Users/81901/boatev-s27-wt の `git diff 6532b9e fba7e7f -- boatev/autorun.py`（+7 −7 の 4 か所）。基準は plan revision 4 の C8〜C12・2.4〜2.7、受入テストは 59618ff 版。

## 受入基準の対応
| 受入基準 | 実装箇所（autorun.py、fba7e7f） | 担保するテスト | 判定 |
|---|---|---|---|
| C8（rev 4：未試行の初回は番組表の締切 − 7 分のまま、試行済みは max(前の試行 + 60 秒, 新しい締切 − 7 分)） | `_apply` 744-748（起動時①の `_startup_closes` も同じ箇所を通る）、`_attempt` 643-645 | test_miyajima_delay_found_on_first_attempt、test_omura_one_hour_delay_moves_all_races、test_delay_shrinks、test_delay_found_after_not_exhibited_attempt、test_restart_applies_known_changes_from_saved_pages | 満たす |
| C9 | 前周から変更なし | 前周と同じ | 満たす |
| C10 | 前周から変更なし（変更の無い世界では `_apply` の changes が空で、直した行を通らない） | test_unchanged_worlds_*、test_on_off_same_main_with_close_changes、既存 2 ファイル | 満たす |
| C11 | 前周から変更なし（`_snap_replan` は触っていない。窓は今の締切） | 前周と同じ | 満たす |
| C12（rev 4：「初回」は番組表の締切 − 7 分、「締切」は今の締切） | `run_plan` 1276 | test_plan_unchanged_day_same_output、test_plan_shows_changed_close、test_plan_shows_postponed_and_closed | 満たす |

自分で確かめたこと（fba7e7f の autorun.py）:
- tests/test_autorun_close_change.py・test_autorun.py・test_autorun_snapshot_plan.py と確認用テスト（リポジトリ外）を合わせて 610 passed。前周に落ちていた 5 件は緑。この 3 ファイルは 59618ff から変わっていない（`git diff --stat 59618ff fba7e7f` で tests の差分は W2 の test_today_close_change_extra.py だけ）
- 旧コード（18d8663 の autorun.py）との比較：変更の無い 3 世界 × 60 場面 × スナップショット on/off の 120 件で、子の全部・ログ全文・jsonl・終了コードが一致（前周と同じ確認を fba7e7f で回し直した）
- 締切が変わる乱数の 300 場面：スナップショット on/off で本判定の子・`[異常]`・まとめ・終了コードが一致、1 レースの試行 ≤ 12、どの `--race` の開始も「その時点の保存ページでの今の締切」の 3 分前以前で、番組表の締切 − 7 分以後、今の締切 − 番組表 ≤ 3 時間、全レースに結末、「内部エラー」なし。前周の「開始 ≥ 今の締切 − 7 分」は rev 4 では成り立たないので「開始 ≥ 番組表の締切 − 7 分」に替えた

## 指摘
なし。

差分の 4 か所を読んだ結果：
- 744-748：未試行（`attempts == 0`）は `next_time` を触らず、`close` だけ直す。`last_start`（最後の試行時刻）・`closed`・`not_followed`・スナップショットの窓は今の締切で動く。試行済みの式は前周と同じ
- 未試行の初回が今の締切 − 7 分より前になっても、子が終了 4 を返せば `_attempt` 645 の `max(retry_after, close − 7 分)` で新しい締切の 7 分前へ送られ、一覧を読めなければ番組表の締切 3 分前で `missed`（C9⑤、既存のテスト）。試行の上限 12 回はそのまま効く（遅れたレース 1 件につき終了 4 が 1 回増えるだけ）
- 1276：表示だけの変更。変更の無い日は通らない行
- 28-29・643-644：説明と注記が rev 4 の動きと合っている

## チェックリスト
- brief.md に信頼性チェックリストの項目は挙がっていない

## 既存
- なし（前周も 0 件）

## 確認できなかったこと
- 実ページの砂場（logs/sim-final-3.*）は自分では回していないし、結果のファイルも読んでいない。本体の数字（12/26 記録 130 → 140、12/25 170 のまま）は判定の根拠にしていない
- 前周の「確認できなかったこと」のうち、`--plan` が 3 時間超の変更でも「から変更」と出す点、結末の付いたレースのスナップショットの予定が古い締切のまま残る点、`_apply` の書き込み失敗の経路は、今回の差分で変わっていない（実装役の報告にも同じ 2 点がある）

## 前周指摘の解消状況
| 前周の指摘 | 実装役の応答 | 判定 | 根拠 |
|---|---|---|---|
| [BLOCKER] 1. 未試行の初回を新しい締切 − 7 分に動かしている | 修正 | 解消 | autorun.py:744-748・1276。前周に落ちていた 5 件が緑。前周に挙げた確かめる点 (a) 注記 643-644 を直してある (b) 12 回の上限は test_attempts_per_race_capped_at_12 と乱数 300 場面で確認 (c) `_snap_replan` は無変更 |
| [MAJOR] 2. docs/spec.md:266・273 の食い違い | 影響なし（本体が spec を直す） | 解消（応答の根拠は正しい：W3 の範囲は autorun.py だけ） | worktree の 800576d で spec 266・273 が直っている。挙げた 5 点（終了 2 を除く／番組表と違い、かつ取得時刻以前／未試行の初回は番組表の 7 分前で `--plan` も同じ／終了 1・タイムアウト・4 は 60 秒後か今の締切の 7 分前の遅いほう／新しい窓が過ぎたラベルは今の締切の `no_slot` で置き換え）をすべて文面で確かめた |
