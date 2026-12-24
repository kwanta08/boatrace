VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

対象：worktree `C:/Users/81901/boatev-s25-wt` のスナップショット 4fe686e（`git diff 72bb895 4fe686e` = `boatev/weekly.py` 621 行・`tests/test_weekly_unit.py` 817 行の新規 2 ファイルだけ）。作業ツリーのファイルは読んでいない（`git show 4fe686e:...` と、4fe686e を切り出した一時 worktree で確認。一時 worktree は削除済み）。
実行して確かめたこと：`tests/test_weekly_unit.py` 128 passed、ruff check / format --check 緑（2 ファイル）。自作の探り（入力 40 行、6 週×300 seed の通し再生）は下の各節に書いた。`REVIEW.md` は分岐元に無い。

## 受入基準の対応
W1a の範囲は「A1・A2 の読み取り部分、A4〜A10 の規則部分」。受入テスト（`tests/test_weekly.py`@8096f13）は `run_update` 待ちで赤のまま（W1b）。期待値は手で W1a の関数に当てて突き合わせた。

| 受入基準 | 実装箇所（weekly.py@4fe686e） | 担保するテスト（test_weekly_unit.py） | 判定 |
|---|---|---|---|
| A1 書き方どおり読める（コメント・空行・見出し・BOM・全角・`/`・`円`・同日の訂正・未来日付） | `_parse_line` 163-190、`parse_balance_text` 193-214、`decode_balance` 155-160、`usable_entries` 222-229 | `test_parse_accepts_documented_forms`、`test_parse_empty_and_comment_only`、`test_decode_balance_bom_and_utf8_error`、`test_usable_entries_last_line_wins_and_future_ignored` | 満たす |
| A2（読み取り部分）形の誤り・範囲外・桁区切り 3 種は行番号つきのエラー、1 件でもあれば全体がエラー | `_parse_line` 173-189（日付 → 桁区切り → 残高の順）、`BalanceInputError` 119-129 | `test_parse_rejects_thousands_separator`（7 例）、`test_parse_rejects_bad_lines_with_line_number`（14 例）、`test_parse_collects_all_errors`、`test_parse_range_bounds` | 満たす（「確定しない」は W1b） |
| A4 最初の週（月曜以前 → 月曜から、週の途中 → その日から） | `start_record` 374-417、`record_start` 482-484、`_check_week_day` 499-504 | `test_start_record_monday_or_before`、`..._monday_dated_row_counts_for_that_week`、`..._latest_before_monday_and_correction`、`..._midweek`、`..._midweek_row_after_today_not_used`、`..._oldest_week_with_logs_first`、`..._none`、`test_day_start_state`（開始より前は ValueError） | 満たす（2 回目の --update で対象外は W1b） |
| A5 入力なし：増えた → held、減った → lowered | `determine_week` 451-467 | `test_determine_held_when_balance_rose`、`..._lowered_when_balance_fell`、`..._lower_cap_never_above_prev_without_input`（300 回）、`..._anchor_older_than_prev_uses_prev` | 満たす |
| A6 新しい入力：入力の残高＋その日以降の損益の 10% | `determine_week` 452-463、`pnl_between` 309-311 | `test_determine_new_input_resets_up_and_down`、`..._correction_of_same_anchor_date_is_new_input`、`..._rows_after_monday_not_used`、`..._unsettled_counts_as_loss` | 満たす |
| A7 賭け金（同じ関数・2% かつ 1,000 円・100 円・週の残り・below_min_unit） | `replay_day` 601-618、`week_rules` 322-329 | `test_replay_stake_caps`、`..._weekly_remaining_caps_stake_and_exhausts`、`..._matches_compute_stake_yen`（200 回）、`..._uses_week_rules`、`test_replay_properties` | 満たす |
| A8 日次損切り 15%、翌日は戻る | `daily_stop_yen` 264-270、`replay_day` 565・599-600 | `test_cap_and_daily_stop`、`test_replay_daily_stop_at_threshold`、`..._loss_exactly_at_threshold_stops`、`test_replay_properties`（閾値以上の後に買い無し） | 満たす |
| A9 週の stake の和 ≤ 上限、使い切りで weekly_budget_exhausted、月曜に戻る | `replay_day` 594-598、`day_start_state` 507-521 | `test_replay_weekly_remaining_caps_stake_and_exhausts`、`..._exhausted_checked_before_daily_stop`、`..._zero_cap_and_zero_bankroll`、`test_replay_properties`、`test_day_start_state`（前の週の行を数えない） | 満たす |
| A10 候補（買い・候補つき見送り 3 種は候補、無ければ no_candidate、月上限で止まっていても判定） | `replay_day` 568-570・595-596 | `test_replay_candidates_from_main_rows`、`..._candidate_with_null_values_is_no_candidate` | 満たす |

plan との突き合わせ（特に頼まれた点）：
- 決定 2（週上限 10%）：`weekly_cap_yen` は `Decimal(残高) × Decimal("0.10")` を `ROUND_FLOOR` で単位に切り捨て。49,999 → 4,900、999 → 0 をテストで確認。float を通らない
- 決定 3（据え置き・下げ）：462-467 行は plan 2.4 の「新しい入力＝アンカーの (日付, 残高) が P と違う → input」「無ければ c < P.cap → lowered、そうでなければ held」と同じ。通し再生 300 seed × 6 週で、basis が input でない週は `cap ≤ 前週 cap` かつ `cap = min(前週 cap, floor100(残高×0.1))`、アンカーが前週と同じ、を独立の式で確かめた（違反 0）
- 2.4 記録の開始：候補の週＝「today より前の log_days の週」＋「today の週」を古い順（390-392）。M 以前の最新 → `start_day = M`、無ければ `M < d ≤ min(T, M+6)` の最も早い行 → `start_day = d0`。plan の文と 1 対 1
- 境界
  - 月曜：月曜の日付の行はその週のアンカー（`d <= m`、393・452 行）。アンカーが M のとき損益の範囲 `[M, M)` は空で、残高そのもの
  - 日曜：前週の日曜の日付の行は、最初の週なら「その週の日曜から」（report 仮決め 6。plan 2.4 の文どおり）、2 週目以降なら日曜の損益を足したものが週初めの残高（「その日のレースより前の残高」と合う）
  - 同じ日付の訂正：`usable_entries` が行番号の順で後勝ち。確定後に同じ日付で残高だけ直すと次の週は input（`anchor != prev_anchor`）
  - アンカーが古くなる：`before[-1] >= prev["anchor_date"]` を満たさなければ P のアンカー（行が 0 件でも）
  - 未精算を損失に数える範囲：`pnl_between(rows, アンカーの日付, M)`（以上・未満）。`payout_yen is None` → `−stake`。M 以降の行は数えない
  - start_day より前：`day_start_state`・`replay_day` とも `_check_week_day` で ValueError
- 再生の順序と 4 つの理由：no_candidate → 週の残り < 単位 → 当日損失 ≥ 閾値 → `compute_stake_yen(..., remaining_monthly_yen=None)` を `floor100(残り)` で抑える → 単位未満は below_min_unit。plan 2.2 の 1〜5 と同じ順。並びは `betslog._order_key`、入力のリストは書き換えない
- 金額：`compute_stake_yen` は本判定のものをそのまま呼ぶ（月上限は渡さないので `MONTHLY_BUDGET_HARD_CAP_YEN` は効かない）。通し再生で、買いは 100 の倍数・100〜1,000 円・資金の 2% 以下・週の和 ≤ 上限・閾値以上の後に買い無し、を確認
- 受入テストの期待値との手計算：A9（35,000 → 700/600/600/600/600/400/0、翌週 31,500 → 上限 3,100 lowered・600）、A5（53,000 held / 49,000 lowered 4,900・900）、A6（59,000 → 5,900 input）、A8（600×3 の後 daily_stop_loss）は W1a の関数で同じ値になる
- 行番号の表記「N 行目: …」と「桁区切り」の文字は W0 の仮決め 1 の正規表現に合う

## 指摘
なし（BLOCKER 0 / MAJOR 0）。

### 参考（件数に数えない。マージを止めない。W1b で同じファイルを触るついでに直せる）
1. `boatev/weekly.py:141-142`（`_DATE_RE`・`_AMOUNT_RE` の `\d`）と `:182`（メモの検査は `[0-9]`）で数字の範囲が食い違う。種類＝「NFKC で半角にならない Unicode の数字の扱い」。同じ種類の箇所は `rg '\\d' boatev/weekly.py` でこの 2 行だけ。
   - 示し方：`parse_balance_text("2026-01-05,٥٠,٠٠٠\n")` は `[(2026-01-05, 50)]` を返す（アラビア・インド数字の桁区切りが「残高 50 円＋メモ」で通る。実行して確認）。`"2026-01-05,¹²³"` は NFKC で 123
   - 日本語の環境で手入力される文字ではないので止めない。plan 2.3 の「NFKC の後に数字で始まる」を文字どおり取るなら、3 つの正規表現を `re.ASCII` に揃えると経路ごと消える
2. `boatev/weekly.py:187` `int(a.group(1))`：残高が 4,301 桁以上の数字だと `ValueError: Exceeds the limit (4300 digits)` が `BalanceInputError` にならずに抜ける（`"2026-01-05," + "9"*5000` で確認）。手入力では起きない長さ。桁数を先に見る（`\d{1,9}` など）と「範囲外」のエラーに落ちる。W1b が `BalanceInputError` だけを受ける作りなら、この場合は traceback になる
3. plan 2.3 の規則どおりだが利用者が驚きうる読み：`2026-01-05,50,-000` は残高 50 円（メモが `-` で始まる）。`2026-01-05,50000,-1000 出金` を通すための仕様の帰結で、桁区切りの現実の書き方ではない。挙動の記録として残す

## チェックリスト
brief に信頼性チェックリストの項目は渡されていない（当てはまらない）。

ルーブリックの各項目：
- 不変条件 — 確かめた。差分は新規 2 ファイルだけ。`git diff --stat 9c99c53 4fe686e -- boatev/today.py boatev/betting.py boatev/betslog.py boatev/backtest.py boatev/config.py config.example.yaml` は空。weekly.py の純粋部分は open・時計・設定・HTTP に触れない（import は標準ライブラリと `betslog`・`betting` だけ）
- 自分の検査を変えていない — 確かめた。`git diff --stat 8096f13 4fe686e -- tests/test_weekly.py` は空。lint・pytest の設定の変更なし。単体テストは保護対象の `tests/test_weekly.py` ではなく新しい `tests/test_weekly_unit.py` に置いてある（plan の W1a は「test_weekly.py に足す」と書くが、state.md の protect がファイルごとなので、こちらの置き方が protect と両立する）
- テストが実質を検証している — 確かめた。期待値は手計算の具体値、性質テストは独立の式（Decimal の 2%・週の和・閾値）で見ている。モックなし
- 境界と失敗 — 確かめた（上の境界の一覧、残高 0・上限 0・資金 0・週の残りが負・負の資金は探りで確認：それぞれ weekly_budget_exhausted / below_min_unit）
- 対象の Python — 確かめた（3.14 の venv で実行。非推奨 API なし）
- 規約と文書 — 確かめた（pickle なし、ネットワークなし、pathlib は該当なし）。spec の記述は W3 の持ち場で、この差分で古くなる CLAUDE.md の行は無い
- 範囲 — 確かめた（W1a の 2 ファイルだけ）

## 既存
なし

## 確認できなかったこと
- 受入テスト A1〜A12 が実際に緑になるか — `run_update`・`read_weeks`・`read_day` が無い（W1b）。W1a の関数に期待値を手で当てた範囲（A1・A5・A6・A8・A9）しか見ていない
- 週の記録の JSON 往復（`kelly`・`bet_cap_fraction` の float、日付、`determined_at`）で `week_rules` が同じ `BettingRules` に戻るか — W1b の読み書きが無い。`week_rules` 322-329 は値をそのまま `BettingRules` に渡すだけ
- 実データの bets_log（`betslog.read_day` が返す行の null が None か NaN か、`decided_at` の型）での `replay_day` — worktree に実データ無し。`_missing` は None と NaN の両方を候補なしに倒すのを単体テストで確認しただけ。W4 の砂場で確かめる項目
- `determine_week` に「入力の誤りがあるときは呼ばない」前提（report の引き継ぎ）が守られるか — 呼び出し側（W1b）が無い。関数自体は入力の誤りを知る手段を持たない
- verifier（並行）の結果は見ていない。判定の根拠にしていない
