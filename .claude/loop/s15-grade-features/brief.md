---
task: s15-grade-features
date: 2026-12-22
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev
---

# s15 grade 特徴量の追加と features 全期間実行

## 背景

parse / pageparse 全期間（2,535日、エラー0）と特払い精算修正（s14）まで完了した。
次工程は features 全期間実行。その前に、2026-12-22 に利用者が決定：
**grade（開催グレード）を特徴量に追加してから features を回す**（後から入れると
features 再実行＋再学習になるため）。

grade 推定は s07 で parse まで実装済み（`boatev/parse_b.py` の `infer_grade`、
実データ10日分で誤判定0、推定不能は null）。features と `MODEL_FEATURES` への
追加が申し送りとして残っていた。

## 承認済みの方針

1. grade を数値符号化して features の出力と `MODEL_FEATURES` に追加する。
   符号化は順序尺度（例：一般=0, G3=1, G2=2, G1=3, SG=4 のような単調な対応。
   実際の grade 値の集合はコードとデータで確認し、対応表を spec / コードに明記する）。
   推定不能（null）の扱いは、他の特徴量の null 扱いに揃えるか、明示的な欠損値に
   するか、偵察して決め、理由を記録する。
2. `FEATURES_VERSION` を "1" → "2" に上げる。旧コメント・docstring の grade に関する
   記述を実態に合わせて更新する。today 側の特徴量生成（当日レースの grade の取り方）も
   同じ符号化で揃える（today の実データ実行はしない）。
3. テスト：grade 符号化・null 扱い・MODEL_FEATURES 整合の単体テストを追加。
   リーク防止テスト L1〜L9 が通ること。既存テストが壊れないこと
   （開始時 1,282 passed / 1 skipped が基準。pytest は basetemp 回避策
   `--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s15`）。
4. `boatev features` を全期間（既定範囲、2020-01-01〜2026-12-09 の 2,535 日）で実行する。
   既存の古い 10 日分は版が違うので作り直しになる想定。範囲を分けた並行実行は、
   出力が日単位で独立で安全だと確認できた場合のみ可（ローリング集計が日を跨ぐ場合は
   並行の可否を偵察で判断し、記録する）。
5. 実行後の検証を report.md にまとめる：
   - 期間ごとの日数と行数（train / valid / test。テスト期間 2025-07〜2026-06 は
     件数だけ。特徴量の値の分布もテスト期間については見ない）
   - 特徴量ごとの null 率（train / valid のみ）
   - grade の分布と null 件数（train / valid のみ）
   - 直前情報（展示進入・チルト・部品交換・気象）の入り方：学習期間と valid で
     null 率がどう違うか（既知の分布差の確認）
   - エラーの日があればその内容
6. コミットして feature/boatev へ push。ROADMAP に s15 節を記録。vault-notes.md を残す。

## 受入基準

- ruff check / format 緑、pytest 全通過。
- features 出力が 2,535 日分（メタデータの features_version がすべて "2"）。
  エラーの日は 0 が目標（出たら原因を報告し、勝手に握りつぶさない）。
- 上記検証の数値が report.md にある。

## やらないこと

- train / backtest / today の実データ実行。取得コマンド。parse / pageparse の再実行。
- テスト期間の odds_win の値・features の値の分布を見ること（件数・エラー有無は可）。
- 退避データ（data/backup/s12-before/ 等）の削除（features 確認後に別途判断）。
- main へのマージ。
