# review-code-W3-1（W3 1 日分の特徴量の組み立て、code-reviewer opus/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 受入基準の対応（要旨）
- ① 枠・期別・機材・直前（展示・展示進入・チルト・部品交換、風向・風速・波高と気象の 4 規則）・相対値 22 列・履歴 4 列・場の特性 6 列：すべて実装箇所とテストあり → 充足
- ① spec の表の各項目に列が対応：`test_feature_columns_cover_spec_table`・`test_schema_order_and_types`・`test_rows_fit_schema` → 充足
- ② のうち W3 分：build_day が読むのは races の rno・close_time・wind_dir・wind_speed・wave・grade と before_info の展示情報だけ（canceled・weather は読まず、results・odds・payouts は引数に無い）→ 充足（端から端までは W4 の L1・L6・L7）
- ② のうち W3 分：気象は締切前の観測。「HH:MM現在」＝締切は page、締切後・締切 null は k_self、「12R時点」の 12R は k_prev、N−1 中止なら N−2、前がすべて中止なら k_self。後ろのレースの K と違う値で作ってあり先読みする実装は落ちる → 充足

## 評価役の独自確認
- 相対値・履歴の列の期待値を手で計算して一致
- data/processed の 10 日分に空の履歴で build_day を通し、8,856 行・例外なし・各日 from_pylist が通る。2026-12-02 の 72 行（びわこ全 R 中止）は気象・展示とも出典 null

## 指摘
なし

## 確認できなかったこと（W4 へ）
- 想定外の入力を弾く分岐にテストが無い：races の race_id の重複（269-270 行）、before_info のキーの重複と想定外の source（280-284 行）、他の日の race_id（243-245 行）、範囲外の場コード（309-310 行）
- 気象の規則 1 に plan に無い条件（page の wind_dir が null でない）がありテストが無い（202 行）
