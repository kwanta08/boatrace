---
task: s02-download-pagefetch
date: 2026-12-09
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev
---

# 完了報告 — s02-download-pagefetch（ROADMAP フェーズ 2 `download` ＋ フェーズ 3 `pagefetch`）

## 要判断

1. **昇格した端末で pytest の残骸を消す**：`%TEMP%\pytest-of-81901` と `C:\Users\81901\boatrace\.pytest_cache`。13:09 の昇格実行で作られ、所有者が Administrators の保護 DACL になっていて、通常権限からは消せない。消すまでは、素の `.venv\Scripts\python.exe -m pytest` は全テストが通ったあと、終了処理の PermissionError で終了コード 1 になる。回避策は `-p no:cacheprovider --basetemp=<新しいディレクトリ>` で、テスト内容は同じ。今後、取得・解凍・pytest は昇格した端末で走らせない
2. **Vault への転記**：このPCの Vault（`C:\Users\81901\ClaudeVault\ClaudeVault`）には boatrace プロジェクトが無い。リポジトリ外への書き込みも避けたので、ADR 0003〜0005・Gotcha 3 件・session の下書きを `vault-notes.md` に置いた。開発PC の Vault `projects/boatrace/` に転記してほしい
3. **1 点の上限額**（spec「決めること」、s01 から継続）：`betting.bet_cap_yen` は仮置きの 1000 のまま
4. **長期取得（spec ステップ 5）を始める時期と期間**：このループでは始めていない。手順は下の「検証」の最後と ROADMAP の申し送りに書いた
5. **このPCの git の作成者情報**：`user.name` / `user.email` が未設定で、コミットが拒否された。設定は変えず、`git -c` で既存コミットと同じ作成者（kwanta08）をこのコミットだけに指定した。恒久的に設定するか（`git config user.name` / `user.email`）は利用者が決める

## プロンプト

`.claude/loop/s02-download-pagefetch/brief.md` を、autonomous-dev-loop、CLAUDE.md、ROADMAP の規則に沿って最後までやる。依頼の中身は次のとおり。
- フェーズ 2：`boatev download --from --to`。LZH を 2 秒間隔・直列で取得し、取得済みは飛ばし、当日・前日だけ取り直し、中断しても再開でき、1 プロセスで Fetcher は 1 つ
- フェーズ 3：`boatev odds` / `beforeinfo`。日付範囲と場・R の絞り込みでページを 3 秒間隔で取得・保存し、保存済みは飛ばし、`page_url` / `page_path` は共通化し、保存名を決めて移行し、PageFetchForbidden は維持
- 進め方：ブランチ `feature/boatev` で作業し、検証ゲート（ruff check・ruff format --check・pytest）を通してからコミットする。push は認証で詰まったら速やかに諦める。報告と state を作業フォルダに残す。フェーズ 4 と長期取得には進まない
- 実サイトでの確認の上限：LZH は 1 週間分、ページは 1 日分・2 場・R1 と R12

## 変更

plan は評価 3 周で承認（`plan.md`）。work-item ごとに implementer（sonnet）→ 本体がテストを再実行 → code-reviewer（opus）の順で回した。

- **W1 基盤**（評価 1 周で APPROVE）
  - `boatev/lzh.py`
    - `extract_lzh` の作業ディレクトリを `tempfile.TemporaryDirectory` から、素の `mkdir` で作る `.extract-<乱数>` に変え、finally で消すようにした
    - 理由：Python 3.13 以降の Windows では、`mkdtemp` で作ったディレクトリに保護 DACL が付き、解凍した TXT に引き継がれる。昇格して実行すると、通常権限から読めなくなっていた。この不具合は偵察で見つけた
    - `extracted_txt(data_dir, kind, date)` を追加した。大文字小文字を区別せずに探す
  - `boatev/fetch.py`：`fetch_lock(data_dir, "lzh"|"page")` と `FetchBusy` を追加した。ロックファイルは `data/raw/.locks/<channel>.lock` で、Windows は `msvcrt.locking`、それ以外は `fcntl.flock`。プロセスをまたいで同時取得を止める
  - テスト（`tests/test_lzh.py`、`tests/test_fetch.py`）：目印 ACE を使って ACL の継承を確かめるテスト（修正前のコードでは落ちることを確認済み）と、別プロセスのロックを確かめるテスト
- **W2 `boatev download`**（評価 2 周。R1 は BLOCKER 1・MAJOR 2 で、いずれもテストの検出力の不足）
  - `boatev/download.py`：`run_download` を追加した
    - 範囲は古い日付から順に、1 日の中は B → K の順に処理する
    - 取得済みは飛ばす。TXT が無いか読めない日は、解凍だけやり直す
    - 当日・前日は取り直す。当日・前日の 404 は「未公開」として扱う
    - 通信例外と 403/429/5xx が 5 件続いたら打ち切る
    - 7z が無ければ、リクエストの前に終了コード 2 で止める
    - Ctrl-C では、途中の LZH を残さずに終了コード 130 で止める
  - `boatev/cli.py`：`download` サブコマンドと日付の検証を追加した
  - テスト：`tests/test_download.py`（新規）、`tests/test_cli.py`
- **W3 ページの共通化と保存名**（評価 2 周。R1 は MAJOR 1）
  - `boatev/pages.py`（新規）：`page_url` と `page_path` を precheck から移した。保存名は `<jcd>_<rno 2 桁>.html` に変えた。ほかに `save_atomic`、`looks_like_page`（title で判定）、`migrate_legacy_names` を置いた。`migrate_legacy_names` は旧名を改名し、衝突した旧名は残し、エラーは集めて続行する
  - `boatev/schedule.py`（新規）：`venues_from_b_text` を precheck から移した。`races_from_b_text` を追加した（NFKC 正規化のあと `^[ \t]*(\d{1,2})R\s` で拾う。実 B では 1R〜9R の見出しが全角スペースで始まるため）。`read_b_races` も追加した
  - `boatev/precheck.py`
    - pages と schedule を使うようにし、保存は一時ファイルに書いてから置き換える形にした
    - 開始時に lzh と page の両方のロックを取り、そのあと旧名を移行する
    - 移行エラーは終了コード 1 にし、要約 JSON に `migration` として入れる
  - テスト：`tests/test_pages.py`、`tests/test_schedule.py`（新規）、`tests/test_precheck.py`
- **W4 `boatev odds` / `beforeinfo`**（評価 2 周。R1 は MAJOR 1）
  - `boatev/pagefetch.py`（新規）：`run_pagefetch` を追加した。処理は次の順で進む
    - role が exec でなければ終了コード 2。次に page ロックを取り、旧名を移行し、Fetcher を 1 つ作る
    - 日付は新しい順に処理する。対象レースは B から決め、`--jcd` / `--rno` で絞る
    - 保存済みは飛ばす。HTTP 200 で title が合うときだけ保存する
    - 通信の失敗が 5 件続いたら打ち切る
    - 最後に件数、経過時間、1 リクエストあたりの平均秒を出す
    - 次の日はエラーとして扱う：B が無い日、読めない日、B に開催場が無い日、レース見出しが 0 件の場
  - `boatev/cli.py`：`odds` と `beforeinfo` のサブコマンドを追加した。`--to` は今日より前に限る
  - テスト：`tests/test_pagefetch.py`（新規）、`tests/test_cli.py`、`tests/test_download.py`（連続失敗の分類のテストを強化）
- **全体差分の評価**：1 周で APPROVE。補足にあった ROADMAP の記述のずれは直した
- **記録**
  - `.claude/loop/ROADMAP.md`：フェーズ 2・3 を完了にし、s02 の申し送り節を追加した
  - `.claude/loop/s02-download-pagefetch/`：`state.md`、`plan.md`、`review-*.md`（plan 3 本、コード 8 本）、`vault-notes.md`、この `report.md`

## 検証

- 検証ゲート（2026-12-09、コミット前の最終状態）
  - `.venv\Scripts\python.exe -m ruff check .`：All checks passed（終了コード 0）
  - `.venv\Scripts\python.exe -m ruff format --check .`：59 files already formatted（終了コード 0）
  - `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base`：**275 passed, 1 skipped**（終了コード 0）
    - skip の 1 件は、s01 の既存テスト `test_real_b_file_venue_detection` です。開発PC にしか無い `tests/fixtures/real/lzh/b261001.lzh` を名指ししています
  - 素の `.venv\Scripts\python.exe -m pytest -q`：276 件の進捗はすべて `.` か `s` で、失敗はありません。ただし終了処理で `PermissionError: ...pytest-of-81901\pytest-current` が出て、終了コード 1 になります（要判断 1）
  - 開始時点は 149 passed / 2 skipped でした。このPCの `tests/fixtures/real/`（git 管理外）に実サンプルを置いたので、次の 3 件が skip されずに緑になっています：実 LZH の解凍、実 B のレース番号が 1 から連続すること、実ページの title による判定
- 実サイトでの確認（実行PC、間隔を守り直列で実行）
  - `boatev download --from 2026-12-02 --to 2026-12-08`：14 リクエスト、エラー 0、33.6 秒（1 件あたり約 2.4 秒、解凍込み）、終了コード 0。12-08 は前日なので取り直し、読めなかった TXT も通常権限で上書きできた
  - `download` を 2023-12-09・2025-12-09・2026-11-09 について 1 日ずつ実行：解凍のみ、リクエスト 0。precheck で作られて読めなかった TXT 計 8 件が、すべて読めるようになった
  - 12-02〜12-07 を再実行：12 件とも飛ばし、リクエスト 0
  - `boatev odds` / `beforeinfo --from 2026-12-08 --to 2026-12-08 --jcd 03,05 --rno 1,12`：旧名の移行で改名 16、衝突 0、エラー 0（ファイルは 32 件のまま、旧名は 0）。4 件とも飛ばし、リクエスト 0
  - `boatev odds --from 2026-12-07 --to 2026-12-07 --jcd 03,07 --rno 1,12`：ちょうど 4 リクエスト・4 保存、14.4 秒（平均 3.6 秒）
  - `beforeinfo`（同じ範囲）：4 リクエスト・4 保存、16.4 秒（平均 4.1 秒）。合格条件を満たした
  - 同じコマンドを再実行：odds・beforeinfo ともリクエスト 0、4 件とも飛ばし
  - `.part` と `.extract-*` は残っていない
- 長期取得の手順（利用者が実行する。このループでは始めていない）
  1. `boatev download --from <開始日> --to <今日>`
  2. `boatev odds --from <開始日> --to <昨日>`
  3. `boatev beforeinfo --from <開始日> --to <昨日>`

  2 と 3 は順番に実行する（ロックがあるので同時には走らない）。止めても同じコマンドを実行すれば続きから再開する

## コミット

- `f1bbdb4` LZH の日付範囲取得 download とページ取得 odds / beforeinfo を追加（spec ステップ 3・4）。`feature/boatev` に push 済み（f6aad34..f1bbdb4）。続けて、この報告に push 結果を追記するコミットを積んでいる。main への merge は利用者が行う

## 発見

- **ページ取得が上限を 4 件超えた（本体の操作ミス）**
  - 再実行の確認で、範囲を誤って `--from 2026-12-07 --to 2026-12-08 --jcd 03,07` にした。その結果、12-08 で未保存だった場 07 の R1・R12 を、odds と beforeinfo で 2 件ずつ取得した
  - このセッションのページ取得は計 12 リクエストになった。ブリーフの上限は「1 日分・2 場」
  - 3 秒以上の間隔と直列は守っていた（平均 4.7〜5.2 秒）。その後、実サイトへのリクエストは出していない
- **偵察で見つけた不具合（Gotcha 候補）**
  - 解凍した TXT が通常権限から読めなかった。原因は tempfile の保護 DACL と、昇格プロセスでの実行
  - pytest の残骸（`.pytest_cache`、basetemp）も同じ原因
- **仮決めした解釈**（plan.md、ADR 下書き 0003〜0005）
  - 保存名は 2 桁にし、自動で移行する
  - プロセスをまたぐロックは経路ごとに取る
  - ページを保存する前の確認は title だけにする
  - ページの対象日は今日より前に限る。当日・前日の取り直しは LZH だけ
  - download は古い日付から、ページは新しい日付から処理する
  - 対象レースは B から決める
  - 連続 5 件の失敗で打ち切る（404 と形違いは数えない）
  - 終了コードは 0 / 1 / 2 / 130
- **本体判断で plan に足したこと**（評価の「確認できなかったこと」から）
  - 移行の OSError は結果に集め、終了コード 1 にする
  - 移行中の Ctrl-C も終了コード 130 にする
  - B に開催場が無い日と、見出しが 0 件の場はエラーにする
- **既知の妥協・注意**
  - `tests/test_cli.py` の日付境界のテスト 3 本は、0 時をまたぐ瞬間に実行すると落ちることがある
  - 実 B に見出しの無い場（当日中止など）があると、正しい B でもその場はエラー（終了 1）になる
  - precheck が保存したメンテナンス画面は、odds / beforeinfo が保存済みとして飛ばす
  - precheck は Ctrl-C を捕まえない（s01 のまま）
  - 連続失敗の判定などが 3 モジュールに重複している（技術的負債）
  - Windows ではロックを持つプロセスを kill した直後、約 50 ms はまだロックが取れない
  - Mac の flock は確認していない
- **評価の周回数**
  - plan：3 周（MAJOR 2 → BLOCKER 1 → APPROVE）
  - コード：W1 1 周、W2 2 周、W3 2 周、W4 2 周、全体 1 周
  - 主な指摘はテストの検出力だった。修正前のコードでも緑になる、assert が空振りしている、配線を検証していない、分類を検証していない、など
  - 評価役が一時コピーで本体を壊し、テストが落ちるか確かめる運用が効いた
- **モデル**
  - implementer は全 work-item で sonnet のままで、BLOCKED は 0
  - flag によるモデル切り替えはなかった
  - 評価と次の work-item の実装を並行させた
- **このPCに置いたもの（git 管理外）**
  - `tests/fixtures/real/lzh/`：b231209、b261208、k261208
  - `tests/fixtures/real/pages/{odds,beforeinfo}/`：20261208 の 03_01 と 03_12、20231209 の 01_01
  - `data/raw/.locks/`
