# ブリーフ: s05-features-fix（フェーズ6 features の要判断2件の確定対応）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`（開始時点の最新コミットは `ca746b3`）。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md`、`.claude/loop/ROADMAP.md`、前タスク `.claude/loop/s05-features/state.md` に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s05-features-fix/`（state.md / plan.md / review-*.md）に残す。

## 利用者の決定（2026-12-10。この2件が今回の対象）
フェーズ6完了時に積んだ要判断2件について、利用者が次のとおり決めた。

1. **「直近10走」の期間は現状でよい**: 直近1年の中の最後の10走で計算する（s05 の仮決めを正式決定とする）。コードは変えない。要判断から外し、ROADMAP と s05-features の申し送り／state の該当箇所に「2026-12-10 利用者決定」と記録する。
2. **読み出し方は文言どおりに直す**: features の入力読み出しを、現状の日ごとファイル直接読みから、`boatev.parse.read_processed` 経由に変更する（s05 ブリーフの文言「読み出しは `boatev.parse.read_processed` を正とする」どおり）。

## 環境（このPC固有。前タスクから引き継ぎ）
- venv 作成済み: `.venv\Scripts\python.exe`（Python 3.14.6）。再作成しない。`config.yaml` は作成済み（role: exec、sevenzip は変更しない）。
- **取得・解凍・pytest を昇格した端末で走らせない**。
- pytest の判定は回避策コマンドで行う:
  `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s05fix`
  （並行実行時は basetemp をプロセスごとに分ける）
- 開始時点のゲート状態: ruff 2 本クリア、pytest 558 passed / 4 skipped（回避策付き）。
- git の user.name / user.email は未設定。設定は変えず、前回同様 `git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットする。

## 同時実行中の長期取得に触れない（重要）
- タスクスケジューラ `BoatEvFetchLong` が長期取得を実行中。取得コマンド（download / odds / beforeinfo）は実行しない。`data/raw/` は読みも書きもしない。
- 長期分の `boatev parse` / `pageparse` / `features` の実データ実行もしない。実データでの確認は、既に処理済みの10日分（従来どおり）で行う。

## やること
1. **読み出し経路の変更**: features が入力（races / entries / results / payouts / odds_win / before_info のうち実際に読んでいるもの）を `read_processed` 経由で読むようにする。
   - **出力は変えない**: 変更前後で、既存の実データ10日分の features 出力がバイト単位で一致することを確認する（変更前に出力を退避して比較する）。
   - `read_processed` に日付範囲の絞り込みが無く、全期間読みが非効率になる場合は、後方互換な任意引数（from / to 等）の追加で対応してよい。その場合も既存の呼び出し（parse / pageparse 系のテストを含む）の挙動は変えない。
   - リーク防止テスト L1〜L9 を含め、既存テストはすべて通すこと。読み出し経路の変更に合わせてテスト側の前提が変わる場合は、テストの意図を弱めない形で直す。
2. **決定の記録**: 上記1（直近10走）と2（読み出し）の決定と対応結果を、ROADMAP（フェーズ6の申し送り・要判断まわり）と s05-features の state／申し送りに反映する。s05-features-fix の state.md の要判断からはこの2件を外す。

## やらないこと
- 特徴量の定義・計算方法は変えない（直近10走を含む）。出力スキーマも変えない。
- フェーズ7（train-fundamental）以降には進まない。学習はしない。
- main へマージしない。他の要判断（grade 出典、1点の上限額は仮1000円、Vault転記先、git user設定、pytest残骸の削除、欠場の表記確認）には手を付けない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / pytest（回避策コマンドで全通過。開始時点 558 passed / 4 skipped を下回らない）。
- 実データ10日分で、変更前後の features 出力がバイト一致したことを報告に明記する。
- ROADMAP を更新する。
- `feature/boatev` にコミットして push する（作成者は上記の `git -c` 方式）。push が認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。
