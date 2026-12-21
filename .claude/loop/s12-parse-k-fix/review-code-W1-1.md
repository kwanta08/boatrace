# review-code-W1-1（code-reviewer、2026-12-21）

対象：`git diff bd6bbee 486f0d97a46c7eb729d715e04d4b9c830c3c1b67 -- . ':!.claude'`（`boatev/parse_k.py`・`tests/test_parse_k.py`）

VERDICT: REVISE

BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 要約表の `不成立`・`特払い` を受け、summary_payouts に行を作らない | `parse_k.py:32-34`・`:217-242`・`:377-390` | `test_summary_special_tokens` | 満たす |
| 帯を表示幅で決める（仮決め 9） | `parse_k.py:213-214`・`:227` | `test_summary_band_uses_display_width` | 満たす |
| 詳細の `<券種> 不成立` は行を作らない | `parse_k.py:447-459` | `test_detail_fuseiritsu_makes_no_rows` | 満たす |
| 特払いの組番を着順から導く（仮決め 4） | `parse_k.py:245-277`・`:329` | `test_tokubarai_derived_combos` | 満たす |
| 単勝の同着が 1 行に 2 艇（仮決め 6） | `parse_k.py:464-467`・`:255-259` | `test_win_dead_heat_on_one_line` | 満たす |
| 違反は ParseError | `parse_k.py:228-234`・`:447-458`・`:465`・`:488-499` | `test_special_payout_violations_raise`（18 ケース） | 満たす |
| §4 の制約 | 差分は 2 ファイルだけ | 既存テスト緑 | 満たす |

## 指摘

### [MAJOR] 同じ券種の行の重複検査が一方向だけ。`不成立`／`特払い` の行の後に同じ券種のラベル付き払戻行があると、エラーにならずに通る

- ファイル:行：`boatev/parse_k.py:452` は「通常の払戻行 → 不成立／特払い」の順だけを弾く（`bet in specials or any(p["bet_type"] == bet for p in pays)`）。逆順で通常の行が来たときに通る `:460-475` には `bet in specials` の検査がない
- 理由：`specials[bet] = "fuseiritsu"` と、その券種の payouts 行が同じレースに並ぶ矛盾した状態ができる。`:488-499` の要約表と詳細の突き合わせは `specials` だけを見るので見逃す。単勝では 1 着以外の艇に単勝の払戻が付き、backtest の `resolve_win_payout_yen` がその艇を当たりとして扱う
- 失敗の示し方（テストのヘルパー `_one` で組み立てると、どれも通る）：
  - `pays={"win": ["        単勝     特払い   70", "        単勝     2          110"]}` → `("win","2",110)` と `("win","4",70)` の 2 行
  - `pays={"place": ["        複勝     不成立", "        複勝     4          120"]}` → place の行が残る
  - `pays={"wide": ["        拡連複   不成立", "        拡連複   2-4        210  人気     3"]}` → wide の行が残る
  - `sums=[..., "不成立"]` かつ `pays={"quinella": ["        2連複   不成立", "        2連複   2-4        600  人気     6"]}` → 要約表との突き合わせも通る
  - 逆順（`複勝 4 120` の後に `複勝 不成立`）は `:453` で ParseError
- 実データへの影響：全 2,535 ファイルで 1 レースに同じ券種のラベルが 2 回出る例は 0 件（守りの穴）
- 選択肢：(a) `:460` の前で `if lab and bet in specials: raise ParseError(...)` を足し、`test_special_payout_violations_raise` に上の例を 1〜2 例加える。(b) 片側で十分なら理由を plan に書く

## 確認できなかったこと

- 確認できたこと：全 2,535 ファイルを修正前（`bd6bbee` の `parse_k.py`）と修正後で読んで比べた。修正前に通っていた 1,656 日は races・results・payouts・summary_payouts がすべて一致（退行 0）。新しく通るのは 659 日。残るエラー 220 日はすべて W2・W3 の分類（L の進入が空 107、データ未登録で要約表が無い 59、着 00 が 36、`レース不成立` の行 14、K の展示タイムあり 4）。W1 の 6 レースの payouts と summary_payouts は plan の表と一致
- 確認しなかったこと：特払いで導いた行はレースの payouts の末尾に足される（ラベルの順ではない）。下流が payouts の行の順に依存していないかは網羅的に見ていない。pytest は走らせていない

## 本体の確認（2026-12-21）

- `boatev/parse_k.py:447-475` を読んだ：`:452` の重複検査は不成立・特払いの行の側だけで、`:460` 以降の通常の払戻行は `specials` を見ない → 事実どおり。選択肢 (a) で implementer に戻す
