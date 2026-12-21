# review-code-W1-2（code-reviewer、2026-12-21）

対象：W1 全体 `git diff bd6bbee 03867264f8816d887b6272f90b22f07250cb24e7 -- . ':!.claude'`、修正分 `486f0d9..0386726`

VERDICT: APPROVE

BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 要約表の `不成立`・`特払い` を受け、summary_payouts に行を作らない | 要約表のトークン処理 | `test_summary_special_tokens` | 満たす |
| 帯を表示幅で決める（仮決め 9） | 帯の判定 | `test_summary_band_uses_display_width` | 満たす |
| 詳細の `<券種> 不成立` は行を作らない | `parse_k.py:447-459` | `test_detail_fuseiritsu_makes_no_rows` | 満たす |
| 特払いの組番を着順から導く（仮決め 4） | 導く処理と `finish()` | `test_tokubarai_derived_combos` | 満たす |
| 単勝 不成立は ParseError（仮決め 5） | `parse_k.py:448-449` | 違反 case 0 | 満たす |
| 単勝の同着が 1 行に 2 艇（仮決め 6） | `parse_k.py:466-469` | `test_win_dead_heat_on_one_line`、違反 14・15 | 満たす |
| 要約表と詳細の突き合わせ（仮決め 10） | `parse_k.py:490-501` | 違反 18〜21 | 満たす |
| 同じ券種の重複を両方向で弾く | `parse_k.py:452-453`・`:460-461` | `test_special_payout_violations_raise`（22 ケース） | 満たす |
| §4 の制約 | 2 ファイルだけ、スキーマ不変 | 既存テスト緑 | 満たす |

## 指摘

なし。

## 確認できなかったこと

- 特払いで導いた行はレースの payouts の末尾に足される（ラベルの順にならない）。下流が行の順に依存していないかは網羅的に見ていない
- 確認したこと：前周版 `486f0d9` の `parse_k.py` を別モジュールで読み込み、違反 22 ケースを新旧で流した。今回足した 4 ケース（10〜13）は前周版では通り、修正版では `:461` で ParseError（テストは修正の有無を見分ける）。テストは文言まで照合しないが、ケースごとに意図した箇所で落ちることを確認。実データ全 2,535 ファイルを新旧の `parse_k` で読み、どちらも 2,315 ファイルが通り、エラーの文言も同じ、通るファイルの races・results・payouts・summary_payouts もすべて一致（退行 0）。`tests/test_parse_k.py` 48 件通過

## 前周指摘の解消状況

| 前周指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] 同じ券種の行の重複検査が一方向だけ | 解消 | `parse_k.py:460-461` で通常の払戻行が `specials` にある券種なら ParseError。継続行は `last_bet=None` で `:444-445` の「未知の行」。逆順は `:452`。再現例 4 つは違反テストに入った |
