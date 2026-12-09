# ブリーフ: s02-download-pagefetch（ROADMAP フェーズ2 download + フェーズ3 pagefetch）

このPC（DESKTOP-76T1CQK）は boatev の実行PC。リポジトリは `C:\Users\81901\boatrace`、ブランチ `feature/boatev`。
仕様の正は `docs/spec.md`、進め方はリポジトリの `CLAUDE.md` と `.claude/loop/ROADMAP.md` に従い、autonomous-dev-loop スキルで回すこと。
作業記録は `.claude/loop/s02-download-pagefetch/`（state.md / plan.md / review-*.md）に残す。

## 環境（2026-12-09 セットアップ済み。このPC固有の値。context.md のノートPC前提とは異なる）
- venv は作成済み: `.venv\Scripts\python.exe` = Python 3.14.6。依存（requirements-dev.txt）と `pip install -e . --no-deps` も導入済み。再作成しない。
- `config.yaml` は作成済み: `machine.role: exec`、`tools.sevenzip: C:/Users/81901/AppData/Local/boatev/full/7z.exe`（公式単体版フル7z。Lzh対応を確認済み）。config.yaml の role と sevenzip は変更しない。
- 現在の検証ゲート状態: ruff check / ruff format --check クリア、pytest 149 passed / 2 skipped（skip は tests/fixtures/real の実LZHが無い分）。
- git はクリーン（data/・config.yaml・.venv は gitignore 済み）。

## フェーズ0の結果（2026-12-09 実施済み。前提として使う）
- `boatev precheck` を実行PCで実施し、2026-12-08 / 2026-11-09 / 2025-12-09 / 2023-12-09 の4日分すべて成功（要約: `data/raw/precheck/precheck_20261209_130958.json`、ok: true、エラー0）。
- 過去のオッズ・直前情報ページは少なくとも2023年まで遡って取得できる（32ページ全て HTTP 200）。保存済みHTMLが `data/raw/pages/{odds,beforeinfo}/<YYYYMMDD>/` にある。フェーズ3の実サンプルとして参照してよい（パーサーは次フェーズなので、今回は保存形式の確定まで）。
- 直前情報ページの展示タイム等はHTML内に数値として含まれている（JS描画のみではない見込み）。

## やること（ROADMAP フェーズ2・3の受入基準どおり）
### フェーズ2 download
- `boatev download --from <date> --to <date>` の日付範囲ループを実装する。B/K のLZHを2秒間隔・直列で取得し `data/raw/` に保存。取得済みはスキップ、当日・前日分のみ再取得。中断後の再開ができること。
- 間隔の強制はプロセス内のみ有効な前提で、再開は「コマンドを繰り返し呼ぶ」形にせず、1プロセスで Fetcher を1つ使い回す設計にする（s01申し送り）。
- 7-Zip解凍は既存 `boatev/lzh.py` で済んでいるので再実装しない。②③は済み扱い。
- テストはネットワークに出ない（HTTPモック）。2秒間隔の強制をテストで確かめる。合成した小さなB/Kフィクスチャを使う。

### フェーズ3 pagefetch
- `boatev odds` / `boatev beforeinfo`（CLIスタブ済み）に、日付範囲（と場・Rの絞り込み）を指定して単勝オッズ・直前情報ページを3秒間隔で取得し生HTMLを保存する実装をする。中断後の再開（保存済みはスキップ）ができること。
- `page_url` / `page_path` は precheck.py から共通モジュールへ移し、precheck と共用する（s01申し送り）。
- 保存ファイル名は現行 `<jcd>_<rno>.html`（rno 0埋めなし）。race_id（rno 2桁）に合わせるか現行維持かを、このフェーズで決めて state.md と（必要なら）ADR 相当の記録に残す。既に data/raw/pages/ に保存済みの precheck 分と形式を揃えること（形式を変えるなら移行も含める）。
- role が exec 以外ではページ取得を禁止する既存ガード（PageFetchForbidden）を維持する。
- テストはネットワークに出ない（HTTPモック）。3秒間隔の強制をテストで確かめる。

## 実サイトでの動作確認の上限（このPCは実行PCなので可。ただし最小限）
- download: LZH 最大1週間分まで。
- pagefetch: 1日分・最大2場・Rは 1 と 12 のみ（precheck と同規模）。
- 間隔（LZH 2秒 / ページ 3秒）を必ず守り、並列化しない。

## やらないこと
- フェーズ4（parse）以降には進まない。
- 長期取得（ステップ5）は開始しない。学習期間の確定（ステップ8）もしない。
- テスト期間のデータでバックテストしない。自動投票は実装しない。
- main へマージしない。

## 完了条件
- 検証ゲート全通過: `.venv\Scripts\python.exe -m ruff check .` / `-m ruff format --check .` / `-m pytest`（全て緑。real フィクスチャ不在による skip は可とし、件数を報告する）。
- ROADMAP のフェーズ2・3の状態欄と申し送りを更新する。
- `feature/boatev` にコミットする。push は試みてよいが、認証で詰まる場合は GIT_TERMINAL_PROMPT=0 で速やかに失敗させ、コミットをローカルに残して報告する（対話プロンプトでハングしない）。
- 最後に CLAUDE.md の流儀どおり「プロンプト / 変更 / 検証」の3つで報告する。要判断事項（1点の上限額など）は state.md の要判断に積む。
