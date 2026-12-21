# review-code-all-2（全体差分 `dcdcda2..eea88ee`（W1〜W5）の結合レベルの評価）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 | parse_pages.py:242-249・263 | test_odds_zero_votes_accepted | 満たす |
| A2 | parse_pages.py:243-244、today.py:1264（不変） | test_rejects_unknown_value・test_odds_zero_votes_rejected_by_default・test_race_parse_error[_zero_odds] | 満たす |
| A3 | parse_pages.py:246-247・257 | test_odds_zero_votes_only_exact_0_0 | 満たす |
| A4 | parse_pages.py:261-262 | test_odds_all_zero_is_error・test_zero_votes_only_page_is_day_error | 満たす |
| A5 | parse_pages.py:361-374 | test_beforeinfo_wind_image_blank・test_real_s13_wind_blank | 満たす |
| A5b | parse_pages.py:441-444 | test_beforeinfo_start_exhibition_blank・test_real_s13_start_exhibition_blank・test_real_s13_canceled_beforeinfo_still_error | 満たす |
| A5c | parse_pages.py:27・250-254 | test_odds_four_digit_integer・test_real_s13_four_digit_odds | 満たす |
| A5d | parse_pages.py:427-440 | test_beforeinfo_start_exhibition_empty_slot | 満たす |
| A6 | pageparse.py:261-287・336-383・428-449 | test_zero_votes_boat_has_no_odds_row・test_zero_votes_count_printed・test_real_s13_pageparse_zero_votes | 満たす |
| A7 | pageparse.py:43 | test_pageparse_version_is_2 | 満たす |
| A8 | 同上 | test_parse_pages_real.py の s13 テスト群 | 満たす |
| A9 | — | 本体の確認 1266 passed / 1 skipped | 満たす |

## 結合レベルで確かめたこと

- 0.0 と 4 桁の整数が同じページ：4 桁は odds に入るので「数値のオッズが 1 艇も無い」にならない。4 桁の判定は accept_zero_votes と無関係
- 空きの行と「丸ごと空」の分岐：空きの行を読み飛ばすのは艇番入りが 1 つ以上のときだけなので、並びが空になるのはスタート展示の行が 0 個のときに限られる。全行が空きは「未知の値: ''」のエラー
- today の T-5 の 4 桁：op.odds に 1035.0 が入るだけで、以前の小数付きと同じ経路（blend.py:114-117、betting.py:410 の 50 倍で除外）
- today の直前情報の空きの行：その艇は exhibition_course が None、features は null をそのまま渡す（features.py:361-362）
- 呼び出し元は pageparse.py と today.py だけ。差分は plan の 7 ファイル。テストは置き換えの空振りで素通りしない（sub の assert、_zero_text の assert、today は置き換えが効かなければ終了 0 で落ちる）

## 指摘

なし。

## 確認できなかったこと

- 実行時の挙動（pytest、全期間 pageparse）はコードを読んで判断
- 参考：pagecheck (a)（pagecheck.py:209）は払戻と round(odds*100) を比べるので、1000 倍以上の艇が 1 着だと小数の切り捨て分だけ合わず「説明なし」になりうる（診断用、終了コード不変。report に書く）
- 参考：today の T-5 の 4 桁、0.0 と 4 桁が同じページの合成テストは無い（plan が求めていない）
- テスト期間の 4 桁の表記が _ODDS_INT に合うかは W4 のログで分かる
