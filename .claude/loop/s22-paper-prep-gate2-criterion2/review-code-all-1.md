# review-code-all-1（タスク全体の差分、code-reviewer）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 受入基準
A1〜A12 満たす（A3 は実ページのテストを自分で実行して 10 passed・skip 0、写しは s21 の保存ページと sha256 一致。A9 は logs/race-20-12.log の exit=3、保存ページはスパン 0 個・展示タイム全艇空、data/today は無く退避先は 3 ファイルだけ。A12 の sha256 5 件は state.md と一致）。A13（コミット・push）はこの評価の後。

## 事実確認
- report.md の基準 1 の表：列名・candidate_boat_of（betslog.py:355）・rules_json の ev_min（betting.py:130。plan §2-1 の ev_threshold は report で正しく直っている）・settle_rows は買いの行だけ final_odds（:742-747）・odds_change_median（:883）・ev_kept_share（:886）・odds_t5 の fetched_at（pageparse.py:56-63）が一致
- 案 A′ の数値（0.085〜0.142）と案 C の −0.0909 は正しい
- 過去の決定の引用（ROADMAP:214、:251-252、:485、:522、:546）は原文どおり
- 展示前の表示の例は _not_exhibited（today.py:1287-1297）と一致。W3 の表は logs/ と data/smoke/s22-20261223/ の中身と一致。新規テスト 8 件（1,341 + 8 = 1,349）
- ROADMAP：s21 節の決定（:546）、s11 手順 3（:237、spec :231 の範囲内）、W6 の終了コード（:228）、表のフェーズ 11、s22 節、ループ外（:583）が report・コードと食い違わない。cli.py に終了コードの一覧・「10〜5」の文言は無い
- 結合：parse_beforeinfo_page の呼び出しは pageparse.py:287 と today.py:1355 だけ。旧文言に依存するコード・テストなし。--settle・--status・--record は直前情報ページを読まない。tests/test_pages.py:207 は odds・beforeinfo のフォルダだけを見る
- vault-notes：ADR 0043・0044 は実装と report に一致。秘密情報・選手名なし

## 参考（MINOR）
1. 書きかけの欄：report.md の「全体差分の評価（後で書く）」、vault-notes.md の session の「（後で書く）」、ROADMAP の s22 節が挙げる review-code-all-*.md（未作成）→ コミット前に埋める
2. tests/test_today.py:2153-2155：`events = lock_spy(clock); events.clear()` の後に assert_released_after_interval が無い（ロックの解放は既存の test_race_parse_error が見ているので害なし）
3. report.md:75「早すぎた試行を保存ページで数えられる」は条件つき：保存ページだけでは終了 3 と終了 1・再実行して判定まで進んだ試行を区別できず、ページを読み直す必要がある

## 確認できなかったこと
- 全体の pytest・ruff の再実行（展示前と中止に関わる 10 件だけ実行）
- data/raw/pages/beforeinfo/ 全件での例外の型だけの変化（W1 評価の 40 件とコードの同値性で判断）
- test_race_exhibition_times_blank_is_before_exhibition の 2 回目のオッズページの既定の動き（PageSession は読んでいない）
