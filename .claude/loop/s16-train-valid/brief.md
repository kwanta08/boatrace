---
task: s16-train-valid
date: 2026-12-22
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev
---

# s16 展示系5列の除外・本学習（段階1＋α・β）・valid バックテスト

## 背景

features 全期間（2,535日、版 "2"、grade 追加済み）が s15 で完了した。
s15 の要判断1について、2026-12-22 に利用者が決定：
**(b) 学習時に展示系5列を MODEL_FEATURES から外す。退避データも削除する。**

train 期間で before_source="page" は 2023-12-09 の4レース・24行だけで、
展示系5列（exhibition_course・tilt・tilt_rank・tilt_diff・parts_changed）の値は
train ではこの24行にしかない。valid では98%前後に値がある。

## 承認済みの方針

1. `model.py` の `MODEL_FEATURES` から上記5列を外す（49列→44列）。
   features の再実行はしない（出力列はそのまま）。`MODEL_FEATURES == FEATURE_COLUMNS`
   を前提にしたテストは、除外リストを明示する形に直す。除外の理由と
   「学習期間がページ期間（2024-07以降）にかかるようになったら戻す」条件を
   コードと spec / ROADMAP に記録する。today 側も同じ MODEL_FEATURES を使うことを確認する。
2. 本学習を実行する：
   - 段階1：`boatev train`（fundamental。LightGBM、NUM_BOOST_ROUND=500 は仮採用のまま。
     温度Tは valid の対数損失最小で決定、既存実装どおり）
   - 段階2：α・β推定（train-blend、valid の条件付き最尤、既存実装どおり）
   - モデルとパラメータの保存形式・sha256 紐付けは既存実装どおり。
3. valid バックテストを実行する（`boatev backtest --period valid`、既定の閾値・資金設定。
   月予算上限あり／なしの両方の結果がレポートに出る形ならそのまま）。
   テスト期間には触れない（`--period test` は実行しない。ゲート1は利用者が一度だけ実行する）。
4. 検証を report.md にまとめる：
   - 学習データの行数・レース数（train / valid）、除外した5列の確認
   - 段階1の valid 対数損失（温度T適用前後）、市場 q との比較があれば併記
   - α・β の推定値と、その解釈（市場とモデルの重み）
   - valid バックテストの指標：回収率、ベット数、的中率、純利益、最大DD、月別収支、
     95%CI、オッズ帯別。月予算上限あり／なしの両方。仮想資金50,000円での見送り内訳
     （上限で見送った件数）も分かる範囲で
   - 特徴量の重要度上位（grade の位置も含む）
   - NUM_BOOST_ROUND=500 の妥当性に触れる材料があれば（学習曲線など。無理に作らない）
5. 退避データを削除する：`data/backup/s12-before/`、`data/backup/s13-before/`、
   `data/backup/s15-before/` と、s13 / s15 の実行ログ類（`data/backup/s13-pageparse-*.log`・
   `.exit`、`data/backup/s15-features.log`・`.exit`・`.start` 等）。
   削除前に一覧とサイズを記録し、削除後に空き容量を確認する。
   `data/backup/` 配下に上記以外のものがあれば、消さずに報告する。
6. コミットして feature/boatev へ push。ROADMAP に s16 節と決定を記録。vault-notes.md を残す。

## 受入基準

- ruff check / format 緑、pytest 全通過（開始時 1,298 passed / 1 skipped が基準。
  pytest は basetemp 回避策 `--basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s16`）。
- モデルファイルと α・β が保存され、読み戻し検証（sha256・features・T）が通る。
- valid バックテストのレポート（report.html 等）が出力され、指標が report.md にある。
- 退避データの削除前後の一覧・サイズ・空き容量が report.md にある。

## やらないこと

- テスト期間（2025-07〜2026-06）のデータでの学習・評価・バックテスト。
  odds_win / features の値の分布も見ない（件数だけ）。ゲート1の実行。
- 閾値（EV・p*・オッズ上限等）のチューニング。valid の結果を見て閾値を変える判断は
  利用者が行う（今回は既定値の結果を報告するまで）。
- today の実データ実行、取得コマンド、parse / pageparse / features の再実行。
- main へのマージ。
