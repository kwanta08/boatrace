# s17 W1 — MODEL_FEATURES 44 列の出典・時点一覧

作成 2026-12-22（本体。コードの追跡は Explore エージェント、上位列の行は本体が開いて確かめた）。
照合結果の欄は W2〜W4 の後に report.md で埋める。W2・W3 の実装役にはこのファイルを渡さない（独立性のため）。

## 凡例（時点の区分）

| 記号 | 意味 | 締切前に分かるか |
|---|---|---|
| B | 番組表（B ファイル）の値。本来は前日までに公開される。ただし生ファイルの LZH 内時刻は valid 365 日中 350 日がレース当日（偵察の発見 A）→ 中身の時点は W3 で確かめる | 番組表の値が節の開始時点で固定なら可 |
| PG | 直前情報ページの展示航走の値（valid の 98.6%、train は 2023-12-09 の 24 行だけ） | 可（展示は締切前に終わる）。ページは後日の取得なので取得時刻の検査は無い |
| KP | k_proxy：同日の K の「展示」欄（train の 98.7%、valid は 0 行）。K の着が欠場（status=K）なら null にする | 値は可（展示の値）。null にする判定に同日の結果（欠場）を使う |
| KH | 前日までの K（D−365〜D−1） | 可 |
| W | 気象：page（「NR時点」で N < rno、または「HH:MM現在」が締切予定以前）→ k_prev（同じ場で rno が小さい最後のレースの K）→ k_self（そのレース自身の K）→ null | page・k_prev は可。**k_self は締切後（発走時）の観測**（1R と前が全部中止のレース） |
| S | 静的（race_id・番組表の見出し） | 可 |

## 44 列

行番号は `boatev/` の下。相対値 20 列は `features._add_relative`（`features.py:263-281`、`:399` でレースごとに呼ぶ。rank は大きいほど 1、exhibition_time だけ小さいほど 1（`_REL_ASCENDING` `:83`）、同値は小さい方の順位、null の艇は順位にも平均にも入れない（`:270`）、母集団は entries の 6 艇）。

| # | 列 | 生データの出典 | parse → processed | features | 時点 | 時点を守る仕組み |
|---|---|---|---|---|---|---|
| 1 | boat | B 選手行の「艇」 | `parse_b.py:163,204` → entries.boat | `features.py:341,364` | S | — |
| 2 | racer_class | B「級別」A1/A2/B1/B2 | `parse_b.py:164,210` → entries.class | `_class_rank` `:197-201` → `:365` | B | — |
| 3 | nat_win | B「全国勝率」 | `parse_b.py:165,211` → entries.nat_win | `:366` | B | コードには無い（B の時点の検査なし）→ W3 |
| 4 | nat_2r | B「全国2率」 | `parse_b.py:165,212` → entries.nat_2r | `:367` | B | 同上 |
| 5 | loc_win | B「当地勝率」 | `parse_b.py:165,213` → entries.loc_win | `:368` | B | 同上 |
| 6 | loc_2r | B「当地2率」 | `parse_b.py:165,214` → entries.loc_2r | `:369` | B | 同上 |
| 7 | age | B「年齢」 | `parse_b.py:163,207` → entries.age | `:370` | B | — |
| 8 | weight | B「体重」 | `parse_b.py:164,209` → entries.weight | `:371` | B | — |
| 9 | motor_2r | B「モーター2率」 | `parse_b.py:166,216` → entries.motor_2r | `:372` | B | 同上 → W3 |
| 10 | boat_2r | B「ボート2率」 | `parse_b.py:166,218` → entries.boat_2r | `:373` | B | 同上 → W3 |
| 11 | exhibition_time | PG：ページ本体の表「展示タイム」／KP：K 結果行「展示」 | PG `parse_pages.py:430` → `pageparse.beforeinfo_rows:300`（source=page）／KP `parse_k.py:66,153` → results.exhibition_time → `pageparse.k_proxy_rows:138`（status=K なら null）。レース単位でページが読めれば page（`pageparse.py:363,368-370`） | `features.py:358,374` | PG（valid）／KP（train） | ページは時点の検査なし（展示は締切前に確定）。KP の null は同日の欠場で決まる |
| 12 | wind_dir | W：ページ「水面気象情報」の風向／K レース見出し「風 方位」 | `parse_pages._parse_weather:345-397` → before_info.wind_dir・weather_as_of／`parse_k.py:449` → races.wind_dir | `_choose_weather` `:228-253` → `:354-356`、`_wind_code` `:378` | W | page は `_page_before_close` `:214-225`（NR時点 N<rno、HH:MM現在 ≤ 締切予定）。k_prev は rno の順だけ（時刻の検査なし）。k_self は締切後の観測 |
| 13 | wind_speed | W：ページ「Nm」／K 見出し | `parse_pages.py:375`／`parse_k.py:450` → races.wind_speed | `:379` | W | 同上 |
| 14 | wave | W：ページ「Ncm」／K 見出し「波」 | `parse_pages.py:376`／`parse_k.py:451` → races.wave | `:380` | W | 同上 |
| 15-16 | racer_class_rank / _diff | #2 | #2 | `_add_relative` | B | 同じレースの 6 艇だけ |
| 17-18 | nat_win_rank / _diff | #3 | #3 | 同上 | B | 同上 |
| 19-20 | nat_2r_rank / _diff | #4 | #4 | 同上 | B | 同上 |
| 21-22 | loc_win_rank / _diff | #5 | #5 | 同上 | B | 同上 |
| 23-24 | loc_2r_rank / _diff | #6 | #6 | 同上 | B | 同上 |
| 25-26 | age_rank / _diff | #7 | #7 | 同上 | B | 同上 |
| 27-28 | weight_rank / _diff | #8 | #8 | 同上 | B | 同上 |
| 29-30 | motor_2r_rank / _diff | #9 | #9 | 同上 | B | 同上 |
| 31-32 | boat_2r_rank / _diff | #10 | #10 | 同上 | B | 同上 |
| 33-34 | exhibition_time_rank / _diff | #11 | #11 | 同上（小さいほど 1） | PG／KP | KP では欠場艇の null が他艇の順位・差を変える（同日の結果の間接の経路、train だけ） |
| 35 | racer_avg_finish_10 | K 結果行「着」（01〜06・F・L・K・S 等） | `parse_k.py:65,117-128,149-150` → results.finish・status | `History.add_day` `history.py:131-189`（欠場を除く `:144`、着 null は 6 `:169`）→ `HistoryView.racer:238-259`（最後の 10 走 `:248`）→ `features.py:359,381` | KH | 窓 `_KDays.window` `features.py:522-526`（D−365 以上 D 未満）、`History.snapshot` `history.py:198-206`（D 以降が足されていれば ValueError、古い日を捨てる）、runner `features.py:762-781`（窓の日を足してから snapshot(D)）。テスト L1・L3・L4・L5 |
| 36 | racer_avg_st_10 | K「ST」（F は負） | `parse_k.py:67,100-106,154` → results.st | `add_day:167-170`（F・L を除く）→ `racer:251-256` → `:382` | KH | 同上 |
| 37 | racer_f_count_1y | K「着」の F | `parse_k.py:75-76,126` → results.status | `add_day:173,179` → `racer:257` → `:383` | KH | 同上 |
| 38 | racer_boat_win_rate_1y | K「艇」「着」 | `parse_k.py:147,149` → results.boat・finish | `add_day:157,180` → `racer:258` → `:384` | KH | 同上 |
| 39 | jcd | B 場ブロック開始行「NNBBGN」 | `parse_b.py:149,251` → race_id | `features.py:350-352,385` | S | — |
| 40 | venue_boat_win_rate_1y | K の場・艇・着 | `parse_k.py:306-307,147,149` → results | `add_day:158-159,183-184` → `HistoryView.venue:261-268` → `:360,386` | KH | #35 と同じ |
| 41 | venue_wind_boat_win_rate_1y | 集計は窓の日の K の風向と着、引くキーは当日の #12 | 窓の日の races.wind_dir（`features.py:418`） | `add_day:141-143,160-162` → `venue:264` → `:360,387` | KH（集計）＋W（キー） | 集計は #35 と同じ。キーは #12 の選び方（k_self なら締切後の観測） |
| 42 | nighter | B レース見出し「電話投票締切予定HH:MM」 | `parse_b.py:156-159,325-327,341` → races.close_time | `_nighter` `:256-260`（18:00 以降、`:168`）→ `:334,388` | B（予定時刻） | 同じ場日の後のレースの予定時刻も使うが、予定なので前もって分かる |
| 43 | rno | B レース見出し「NR」 | `parse_b.py:319,337` → races.rno | `:389` | S | — |
| 44 | grade | B「番組表」見出しの次の行（開催名） | `parse_b._parse_block:284-294` → `infer_grade:117-146` → races.grade | `_grade_rank` `:188-194` → `:313,390` | B（開催名） | — |

## 結果・オッズ・払戻の経路（時点ルール 2・5）

- 同日の finish・course・st・race_time は features に届かない。features が読む同日の表は entries・races の 7 列（canceled を含まない、`features.py:415`）・before_info だけ（`:603-605`）
- 同日の status は 2 本だけ届く：(1) k_proxy の展示タイムを欠場（K）で null にする（`pageparse.py:138`）→ #11・#33-34（train だけ。valid は k_proxy 0 行）(2) results の行が無い（中止）と展示が 6 艇とも null → 学習・評価では canceled・no_results で外れる（`train.py:154-159`）
- 前日までの finish・st・status は履歴 6 列（#35-38・#40-41）に入る（意図どおり、時点ルール 1）。course・race_time は読まない（`features.py:417`）
- odds_win・payouts は features に届かない（L6 テスト `tests/test_features_leak.py:305-351` が開いたファイルを記録して確かめる）。train が odds_win を読むのは段階 2 だけ（`train.py:71,507-512`）

## コードから分かった時点の懸念（W2〜W4 で数を確かめる）

1. **k_self は締切後の観測**（`features.py:251-252`）。1R はページの「HH:MM現在」が締切より後なので k_self になる → #12-14・#41 のキー。valid のサンプル日では 1 日 72〜96 行（各場の 1R × 6 艇）
2. **欠場で k_proxy の展示を消す**（train だけ）→ #11・#33-34。valid の page で欠場艇の展示が空欄になるかは W2 の R6 で確かめる
3. **k_prev は rno の順だけで時刻を見ない**（`features.py:247-250`）。前のレースの K の観測は前のレースの発走時なので、通常は締切前
4. **ページの取得時刻を見ない**。展示は締切前に確定する値なので危険は小さい。W2 の R5 で当該レースの K の展示と一致するかを見る
5. **B の時点を確かめる仕組みが無い**（parse_b は日付行も取得時刻も照合しない）。B の書き直しが当日なら #2-10・#15-32・#42 は書き直し後の値 → W3。B の「今節成績」欄は読んでいない（`parse_b.py:162-167,350`、正規表現は boat_2r で終わる）
6. 文書との食い違い（リークではない）：spec の表は nighter・rno・grade を「前日までの成績から計算」とするが、実装は B から作る（`docs/spec.md:100`）
