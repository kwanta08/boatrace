# review-code-W1-1（snap-W1-1 `af96ef6` に対する評価、基点 `dcdcda2`）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 True のとき 0.0 は zero_votes、odds・absent に入らない | parse_pages.py:194・241-244・257 | test_odds_zero_votes_accepted | 満たす（実ページ 22_01・17_11 でも確認） |
| A2 既定（False）では 0.0 を ParseError、today も変えない | parse_pages.py:242-243（today.py:1264 不変） | test_odds_zero_votes_rejected_by_default・test_rejects_unknown_value・test_race_parse_error[_zero_odds] | 満たす |
| A3 0.0 以外の 1.0 未満と未知は True でも ParseError | parse_pages.py:236-252 | test_odds_zero_votes_only_exact_0_0 | 満たす |
| A4 数値のオッズが 1 艇も無いのに 0.0 は ParseError、欠場だけは通す | parse_pages.py:255-256 | test_odds_all_zero_is_error | 満たす |
| A5 is-windN が無く風速も空なら None、他の食い違いは ParseError | parse_pages.py:357-358 | test_beforeinfo_wind_image_blank | 一部（指摘 1） |
| A5b スタート展示が空で展示タイムありなら全艇 None、全艇空なら ParseError | parse_pages.py:416-421 | test_beforeinfo_start_exhibition_blank | 満たす（実ページ 24_01・11_12 でも確認） |

## 指摘

### [MAJOR] 風速が空のとき、未知の風向・会場の向きの画像番号を見逃して wind_dir=None で通す

- 場所：boatev/parse_pages.py:355-358
- 理由：w_imgs・d_imgs は `_class_number(p, _WIND_IMG)` が真の要素だけを残すので、`is-wind0`（0 が偽）と `is-wind9999`（`\d{1,3}$` に合わず None）は「is-windN が無い」と同じ扱いになる。早期 return は wind_direction(w, d) を通らないので `is-direction99` も検査されない。基点ではどれも ParseError。モジュールの原則（parse_pages.py:3「未知の値を黙って通さない」）、A5 の文言（クラス自体が無い実ページの形）、既存の test_hostile_input_is_parse_error の意図と食い違う
- 失敗の示し方：合成 beforeinfo で `>3m<` を `><` にし、`is-wind8` → `is-wind0` / `is-wind9999`、または `is-wind8` を消して `is-direction4` → `is-direction99` にすると、どれも wind_dir=None が返る（実行して確認）
- 選択肢：(a) 空と判定するのは is-windDirection の中の p に `^is-wind` で始まるクラスが 1 つも無いときだけにし、空のときも d が 1〜16 かを検査する (b) `_class_number` の結果を `is not None` で判定（桁数の多い値は (a) でないと防げない）。どちらも test_beforeinfo_wind_image_blank に「風速が空＋is-wind0 / is-wind9999 / is-direction99 は ParseError」を足す

## 確認できなかったこと

- 全体の pytest は再実行していない（test_parse_pages.py 30 passed、test_race_parse_error 3 passed）
- 呼び出し元：pageparse.py:264 は既定の False（W2 で変える）。OddsPage の生成は 1 か所。today の wind_dir=None は today.py:77 の VENUE_WIND_DIRS が None を含み TodayError にならない。exhibition_course=None は features.py:362 にそのまま渡る
- 範囲は W1 の 3 ファイルに収まる。秘密情報なし
