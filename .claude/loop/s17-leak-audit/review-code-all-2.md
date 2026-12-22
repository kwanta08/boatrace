# review-code-all-2（code-reviewer、2026-12-22、s17 全体差分・結合レベル 2 周目）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / MINOR: 4

前周の MAJOR 3・MINOR 8 はすべて解消。本体が足した主張 3 つ（0:00現在 の 4 ページの日と場、NR時点の 18 ページが中止のレース、inventory の列名と MODEL_FEATURES の照合）を reviewer が processed とコードで確かめ、正しいと確認（テスト期間のファイルは開いていない）。
- 0:00現在：before_info の source=page で wind_dir が null は 202501081101・202503270301・202503271701・202505180301 の 4 レースだけ（どれも 1R）
- NR時点の 18 ページ：before_info に行が無い features のレースは 19（2025-01-08 が 5、03-27 が 3、05-18 が 11、すべて weather_src=k_prev・before_source=null）。抜き出した 8 件の results は行 0。19 から 202505180302 を除いて 18。「本体の推定」は事実として書いてよい水準
- inventory の列名：44 列で差 0

## MINOR
1. (d) の「status は 1 本だけ」と inventory の「2 本（欠場・中止）」の数え方が揃っていない。中止の経路は学習・評価で外れる（train.py:154-159）。(d) に「中止の経路は対象外の行だけ」と 1 行
2. ROADMAP の W1 の項「同日の K から届くのは…2 本だけ」は広すぎる（k_proxy の展示の値、k_prev の気象、中止の経路も同日の K から届く）。「結果や締切後の観測として届く経路」の意図に
3. ruff のファイル数が report（302）と state（304）で違う
4. 全体評価のループ実績が report と vault-notes に無い

## 確認できなかったこと
- 「市場 q と同じ集合で比べたモデル単体 1.2227」の集合が市場 q と同じこと（ablation のコードまでは追っていない。A3 の 1.2079 ≠ 1.2057 が傍証）
- b240905.lzh の Modified 18:10:40 は本体の記録だけ（audit_btiming.txt:14 に 6 件で一致の記述あり）
