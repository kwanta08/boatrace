# ブリーフ: s06-train-fundamental（ROADMAP フェーズ7 train-fundamental）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`（開始時点の最新コミットは s05-features-fix の完了コミット）。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md`、`.claude/loop/ROADMAP.md`、前タスクの申し送り（`.claude/loop/s05-features/state.md` と `.claude/loop/s05-features-fix/state.md`）に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s06-train-fundamental/`（state.md / plan.md / review-*.md）に残す。

## 環境（このPC固有。前タスクから引き継ぎ）
- venv 作成済み: `.venv\Scripts\python.exe`（Python 3.14.6）。再作成しない。`config.yaml` は作成済み（role: exec、sevenzip は変更しない）。
- **取得・解凍・pytest を昇格した端末で走らせない**。
- pytest の判定は回避策コマンドで行う:
  `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s06`
  （並行実行時は basetemp をプロセスごとに分ける）
- 開始時点のゲート状態は、s05-features-fix 完了時点のもの（ruff 2 本クリア、pytest はその最終件数を引き継ぐ）。
- git の user.name / user.email は未設定。設定は変えず、前回同様 `git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットする。
- 依存の追加: LightGBM が未導入なら、バージョンを固定して requirements に追加し venv に入れてよい（LightGBM の依存で numpy / scipy が要る場合も同様）。それ以外の新規依存は入れない。

## 同時実行中の長期取得に触れない（重要）
- タスクスケジューラ `BoatEvFetchLong` が長期取得を実行中（または直前まで実行されていた）。取得コマンド（download / odds / beforeinfo）は実行しない。`data/raw/` は読みも書きもしない。
- 長期分の `boatev parse` / `pageparse` / `features` の実行もしない。使える特徴量は既に features 済みの10日分のみ。

## やること（ROADMAP フェーズ7 train-fundamental の受入基準どおり。spec 実装順序 10・モデル段階 1）
1. **学習コマンド**: フェーズ6の特徴量表と日付分割ユーティリティを使い、学習期間で LightGBM 二値分類（1着かどうか）を学習する。CLI の形は spec の CLI 仕様と既存コマンドの流儀に合わせ、plan で決めて記録する。
2. **レース内 softmax と温度 T**: 予測スコアをレース内で softmax 化し、温度 T は**検証期間の対数損失が最小**になる値に決める。
3. **保存形式**: モデルはテキスト形式（LightGBM のテキスト保存）、T は JSON で保存する。**pickle は使わない**。保存先は `models/`（git 管理外）。
4. **評価の出力**: 検証期間の対数損失と、10区分の校正表（予測確率の区分ごとの実績1着率）を出す。

## データの現実と扱い（重要）
- 現在 features 済みなのは10日分だけで、spec の学習期間（2020-01〜2024-06）・検証期間（2024-07〜2025-06）のデータはまだ揃っていない（長期取得と長期分の parse / pageparse / features は未実施）。
- このフェーズは**実装と合成フィクスチャでのテスト**が主目的。実データでの学習は、期間にデータがあればスモークとして実行し、無ければ「データ不足で未実施」と明示して報告する（無理に期間をずらして学習しない）。
- **テスト期間（2025-07〜2026-06）のデータでは学習・評価・バックテストを一切しない**（ゲート1は利用者が実行PCで一度だけ行うもの）。

## やらないこと
- フェーズ8（train-blend）以降には進まない。市場オッズとの合成（α・β）はしない。
- 上記のとおり取得・長期分の処理はしない。自動投票は実装しない。
- main へマージしない。既存の要判断（grade 出典、1点の上限額は仮1000円、Vault転記先、git user設定、pytest残骸の削除、欠場の表記確認）には手を付けない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / pytest（回避策コマンドで全通過。開始時点の件数を下回らない）。
- モデルの保存・読み戻し（テキスト形式＋T の JSON）と、softmax・対数損失・校正表の計算がテストで確かめられていることを報告に明記する。
- ROADMAP のフェーズ7の状態欄と申し送りを更新する。
- `feature/boatev` にコミットして push する（作成者は上記の `git -c` 方式）。push が認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。要判断事項は state.md の要判断に積む。
