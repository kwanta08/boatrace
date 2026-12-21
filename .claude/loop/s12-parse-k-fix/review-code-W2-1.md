# review-code-W2-1（code-reviewer、2026-12-21。原文は英語、本体が要約して日本語で保存）

対象：W2 `git diff 03867264f8816d887b6272f90b22f07250cb24e7 2d7bd10eccefb54306dd793ddf8b8ca3ec62f42a -- . ':!.claude'`（`boatev/parse_k.py`・`tests/test_parse_k.py`）

VERDICT: APPROVE

BLOCKER: 0 / MAJOR: 0

## 実データでの確認（全 2,535 ファイル、W1 版と現在版）

- 退行なし：W1 版で読めた全ファイルで races・results・payouts・summary_payouts が一致
- 残るエラー：61 ファイル、すべて「場 N に払戻金の要約表（レースの行）が無い」＝データ未登録の場（W3）
- その検査だけを一時コピーで外すと全ファイルが通る。レース不成立 56（00＋F×5 40、F×6 13、S・00＋S 3）、すべて payouts 0。着 00 41 行（course・st あり）。L で進入なし 114 行（展示あり）。K で展示あり 4 行（進入・ST なし）
- plan §2 の表の K200222 3R・K210223 1R・K200121 5R・K200122 10R・K200410 9R・K201205 9R は値が一致
- `tests/test_parse_k.py`・`tests/test_parse_real.py`・`tests/test_parse.py` は 116 件通過

## 受入基準の対応

| 受入基準 | 実装 | テスト | 判定 |
|---|---|---|---|
| 仮決め 7（L0/L1 で進入空・ST `L .` → course・st null、展示は保持） | `parse_k.py:132-137・149` | `test_late_start_without_course`、違反「L で進入空なのに ST が数値」 | 満たす |
| 仮決め 8（K の数値の展示は保持、進入空・ST `K .` は必須、K 以外の `K .` はエラー） | `parse_k.py:127-134・150` | `test_absent_with_exhibition_time`、違反「K で進入あり」「K 以外で `K .`」 | 満たす |
| 仮決め 2（着 00 → finish・status null、status_code "00"、course・st は保持。不成立でないレースの 00 はエラー） | `parse_k.py:73・120-121・340-344` | `test_race_not_established`、違反「普通のレースの着 00」 | 満たす |
| 仮決め 3（レース不成立 → canceled=True、見出しの値と 6 行の results、payouts 0。F×6 も同じ） | `parse_k.py:61・345-356・456-463・472-473` | `test_race_not_established`（races の行全体を照合） | 満たす |
| plan の違反ケース | 同上 | `test_race_status_violations_raise` 13 ケース | 満たす |
| W1 の仮決め 10 との整合（不成立のレースは要約表の 4 券種とも不成立扱い） | `parse_k.py:352-356` | 間接（`test_race_not_established` が突き合わせで落ちる） | 満たす |
| 既存挙動の不変 | — | 既存テスト緑・実データで退行 0 | 満たす |

## 指摘

なし。

## 軽微な所見（マージは止めない）

1. 違反ケース「見出しの前の `レース不成立`」は `match=None` で、実際には別の検査（「払戻金の要約表の行の形が違う」）で落ちている。構造上この行が見出しの前に来うるのは要約表の直後だけなので、ガードとしては効いている
2. `parse_k.py:473` の文言「払戻の行がある」は、`レース不成立` の後の未知の行すべてに出る（ParseError なので挙動は正しい、文言が広いだけ）
3. `parse_k.py:459` の `pays or specials` の `specials` 側（`不成立`・`特払い` の行の後に `レース不成立`）には専用のテストが無い

## 確認できなかったこと

- ロジックを外したときにテストが落ちるかは、実際に変異させて流してはいない（読んだ限り、canceled=True の代入・00 の検査・01〜06 の検査・前の払戻行の検査は外せばテストが落ちる。上の 3 だけ専用テストが無い）
- 実データでの run_parse・history・train・backtest の通しは W2 の範囲外（W3 の実サンプルのテストと V1）

## 本体の対応（2026-12-21）

- 所見 1〜3 は W3 で同時に入れる（plan §5 W3 に追記）：3 のテストを `test_race_status_violations_raise` に足す、2 の文言を実態に合わせる、1 のケースに `match` を付けて意図した検査で落ちることを固定する（見出しの前の `レース不成立` が要約表の検査で落ちるのが正しいなら、その文言で固定）
