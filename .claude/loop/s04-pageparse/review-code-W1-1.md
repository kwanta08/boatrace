# review-code-W1-1（code-reviewer opus、W1 ページのパーサー）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 | parse_pages.py:184-232（「単勝オッズ」見出しの直後の table だけ。見出しが 1 個でなければ ParseError） | test_odds_synthetic_values、test_odds_win_table_missing_is_error | 満たす |
| A2 | parse_pages.py:258-267（風向）、297-337（気象）、340-397（本体） | test_beforeinfo_synthetic_values、test_parts_changed_normalized、test_wind_direction、test_weather_blank_is_null_and_nr_as_of | 満たす |
| A3（W1 分） | parse_pages.py:226-227、270-275、391/395 | test_odds_absent_boat、test_beforeinfo_absent_boat、test_real_absent_boat_pages（3 件 skip、仕様どおり） | 満たす |
| A4（W1 分） | parse_pages.py:133-160、189-231、345-390、300-337 | test_rejects_wrong_title、test_rejects_wrong_race、test_rejects_broken_shape、test_rejects_unknown_value、test_odds_not_final | 満たす（final=False → ParseError は仮決め 2 で W2） |
| A14 | tests/test_parse_pages_real.py:27-77 | test_real_odds×3、test_real_beforeinfo×3（skip されず通過） | 満たす |

評価役が確かめたこと：
- ゲート緑（399 passed / 4 skipped）。新規 20 passed / 3 skipped（skip は欠場の受け口 3 件）
- 実ページ 44 件すべてエラーなし、22 件 final=True、absent 空。単勝オッズ×100 と単勝払戻 21/22（残り 202312090101 は F）。展示タイム 22 レース全艇一致。気象 4 項目は時点の合う K と 22/22（仮決め 8 の確認）。展示進入は全件 1..6。部品交換の正規化も想定どおり
- 実ページ 44 件を 60 か所ずつ途中で切った 2,640 個で、出た例外は ParseError だけ
- 既存モジュールは無変更。合成フィクスチャは架空

## 指摘
なし

## 確認できなかったこと
- 入れ子が極端に深いページで RecursionError（_walk・_raw_text が再帰、parse_pages.py:96-107。`"<div>"*5000` で再現）。実ページは最大 18 段。W2 で ParseError 以外の例外も日のエラーにするか確かめる
- 実例の無い形（オッズ欄の「欠場」、欠場艇の td の並び、気象未更新の風向画像の有無（いまは画像が無いと ParseError）、スタート展示 0 艇（ParseError）、1000 倍以上のオッズの書式）。いずれも ParseError でその日のエラー
- final=False を ParseError にする処理は W2 の担当
- 天候の語彙（晴・曇り・雨・雪・霧）の「雪」「霧」の実際の表示は未確認（K 10 日分は 3 種類と null）
- tests/test_parse_pages.py:167 の `sub(BEFORE, "<th>調整重量</th>", "<th>調整重量</th>")` は何も置き換えない（無害）
