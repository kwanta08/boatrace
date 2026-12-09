# Vault 記録の下書き（s02-download-pagefetch、2026-12-09）

このPC（実行PC）の Vault `C:/Users/81901/ClaudeVault/ClaudeVault` には boatrace プロジェクトが無く、リポジトリ外への書き込みになるので、ここに下書きを置く。開発PC の Vault `projects/boatrace/` に転記する（ADR 番号は s01 の 0001・0002 の続き）。秘密情報・実 ID は含まない。

---

## ADR 0003 — ページの保存名を `<jcd>_<rno 2 桁>.html` にそろえ、旧名を自動で移行する

- status: accepted / date: 2026-12-09 / task: s02-download-pagefetch
- 文脈：s01 の precheck は `data/raw/pages/<kind>/YYYYMMDD/<jcd>_<rno>.html`（rno 0 埋めなし）で保存していた。spec の race_id は日付 8 桁＋jcd 2 桁＋rno 2 桁。長期取得（spec ステップ 5）で 1 年 10 万件規模になる前に決める必要があった
- 決定：`<jcd>_<rno:02d>.html`（例 `03_01.html`）。race_id = ディレクトリ名＋ファイル名の数字。`odds` / `beforeinfo` / `precheck` の開始時（ロックを取った後、最初のリクエストの前）に `migrate_legacy_names` が `^\d{2}_[1-9]\.html$` を新名へ改名する。新名が既にあれば旧名を残して衝突として表示、改名の OSError は結果に集めて続行し、終了コード 1
- 却下した案：(a) 現行維持（移行は不要だが ls の順がレース順にならず、10 万件規模になってからの変更は重い）(b) `<race_id>.html`（日付がディレクトリ名と二重）(c) 移行を手作業の一回きりにする（開発PC・実行PC のどちらにも同じ仕組みが要る、関数を呼ばないと死にコードになる）
- 結果：実データの precheck 分 32 件のうち rno 1 の 16 件を改名（実行は実地確認で）。ロールバックは逆の改名
- 覆す条件：パーサー（フェーズ 5）が別の命名を要求する、または移行の走査コスト（全日付ディレクトリの一覧）が問題になる規模になったとき

## ADR 0004 — 取得コマンドは経路ごとのプロセス間排他ロックを取る

- status: accepted / date: 2026-12-09
- 文脈：間隔の強制（LZH 2 秒・ページ 3 秒）は RateLimiter でプロセス内だけ（s01）。`odds` と `beforeinfo` を別端末で同時に走らせると同じホストに 3 秒あたり 2 件になり、spec「並列化しない」に反する
- 決定：`fetch_lock(data_dir, "lzh" | "page")`。`data/raw/.locks/<channel>.lock` を Windows は `msvcrt.locking`、それ以外は `fcntl.flock` で非ブロッキングに取る。取れなければリクエスト・保存・移行をせずに終了コード 1。download は lzh、odds / beforeinfo は page、precheck は両方を最初に取る。プロセス終了で OS が外すので古いロックの掃除は不要、ファイルは消さない
- 却下した案：(a) プロセス内だけ（同時実行を止められない）(b) 最後のリクエスト時刻をファイルに残してプロセスをまたいで待つ（実装と検証が重い。同時実行そのものを止めれば足りる）(c) odds と beforeinfo を 1 コマンドにまとめる（spec のコマンド表と食い違う）
- 注意：Windows ではロックを持つプロセスを kill した直後の約 50 ms はまだ取れない（OS が非同期に外す）。Mac の flock は未確認
- 覆す条件：複数ホストを並行して取りたくなったとき（ロックの粒度をホスト単位に）

## ADR 0005 — ページは HTTP 200 かつ `<title>` が種別に合うときだけ保存する

- status: accepted / date: 2026-12-09
- 文脈：保存済みは飛ばす設計なので、メンテナンス画面などを保存すると以後ずっと取り直されず穴になる。パーサーはフェーズ 5
- 決定：title に単勝は「オッズ」、直前情報は「直前情報」を含むかだけを見る。違えば保存せずエラー（次回取り直される）。precheck は確認が目的なので従来どおり 200 なら形を見ずに保存
- 却下した案：(a) 何も見ない（穴が残る）(b) 6 艇のオッズがあるかまで見る（パーサーの先取り。中止レースなど正当な「データなし」ページを弾きかねない）
- 未確認：存在しないレース・保存期間外の日付のページが同じ title で返るか（返るなら保存される）
- 覆す条件：フェーズ 5 のパーサーで「データなし」ページの形が分かったとき

---

## Gotcha — 解凍した TXT が通常権限のプロセスから PermissionError で読めない

- 症状：`data/raw/{B,K}/YYYYMM/[BK]YYMMDD.TXT` を開くと PermissionError。`icacls` も「アクセスが拒否されました」。LZH は読める
- 再現条件：Python 3.13 以降の Windows で、`tempfile.TemporaryDirectory` / `mkdtemp` の中でファイルを作り（7z の解凍先にした）、`os.replace` で外へ移す。そのプロセスが昇格（管理者）で動いていた
- 原因：3.13 以降の Windows は `mkdir(mode=0o700)`（mkdtemp）に保護 DACL `D:P(A;;FA;;;OW)(A;;FA;;;SY)(A;;FA;;;BA)` を付ける。中のファイルは移動してもその DACL のまま。昇格プロセスが作ると所有者が BUILTIN\Administrators になり、OWNER RIGHTS が通常権限の同じ利用者に効かない
- 対処：作業ディレクトリは素の `mkdir`（mode 指定なし）で作り、finally で消す（`boatev/lzh.py` の `_make_stage`）。壊れた実データは `boatev download --from D --to D` が「TXT が読めない」を検出して解凍し直す（通常権限での上書きは成功した）。取得・解凍は昇格した端末で走らせない
- 次回最初に見る場所：`(Get-Acl <file>).Sddl` が `D:P` で始まるか、所有者が `O:BA` か。`tempfile.mkdtemp` / `TemporaryDirectory` を使っている箇所（`rg "mkdtemp|TemporaryDirectory" boatev`）
- テストの落とし穴：pytest の `tmp_path` は基準ディレクトリ自体が mode 0o700（保護 DACL）なので、その下では修正前のコードでも継承 ACE が付いて見分けられない。out_dir に目印の継承 ACE（`icacls <dir> /grant *S-1-5-32-545:(OI)(CI)(R)`）を付けて、それが `ID` 付きで入るかを見る

## Gotcha — 素の pytest が全テスト通過後に PermissionError で終了コード 1 になる

- 症状：テストは全部 passed なのに、終了処理で `PermissionError: [WinError 5] ... pytest-of-<user>\pytest-current` のトレースバック。`.pytest_cache` の書き込み警告も出る
- 再現条件：一度昇格した端末で pytest を走らせ、その後に通常権限で走らせる
- 原因：上の Gotcha と同じ。pytest は basetemp（`%TEMP%\pytest-of-<user>`）と `.pytest_cache` を 0o700 / TemporaryDirectory 経由で作るので、昇格実行の残骸は所有者が Administrators の保護 DACL になり、通常権限から消せない・読めない
- 対処：昇格した端末で `%TEMP%\pytest-of-<user>` と `<repo>\.pytest_cache` を削除する。消すまでは `-p no:cacheprovider --basetemp=<新しいディレクトリ>` で回避できる（テスト内容は同じ）
- 次回最初に見る場所：`icacls %TEMP%\pytest-of-<user>`、`ls .pytest_cache`

## Gotcha — 番組表 B から 1R〜9R が拾えず 10R〜12R だけになる

- 症状：B から開催レースを読むと各場 `[10, 11, 12]` だけになる
- 原因：実 B の 1R〜9R の見出し行は全角スペース＋全角数字（生バイト `　１Ｒ`、NFKC 後 ` 1R`）で、行頭に空白が残る。10R〜12R は行頭から `10R`。行頭の `\d{1,2}R` だけで拾うと 1R〜9R が抜ける
- 対処：NFKC 後に `^[ \t]*(\d{1,2})R\s`（`\s*` だと改行をまたいで行頭がずれる）。実ファイルのテストは「1 から連続（`list(range(1, n + 1))`）」で見る（「空でない・1〜12・昇順」では `[10, 11, 12]` を検出できない）
- 次回最初に見る場所：`boatev/schedule.py` の `_RACE_HEADER`、`tests/test_schedule.py::test_real_b_races_consecutive_from_1`

---

## session 2026-12-09（実行PC）— s02-download-pagefetch

- ROADMAP フェーズ 2 `download` とフェーズ 3 `pagefetch` を実装（spec 実装順序 3・4）。コマンド：`boatev download --from --to [--force]`、`boatev odds|beforeinfo --from --to [--jcd] [--rno] [--force]`
- 偵察で既存の不具合（解凍 TXT が読めない、上の Gotcha）を見つけ、W1 で修正
- ループ実績：plan 評価 3 周（MAJOR 2 → BLOCKER 1 → APPROVE）、コード評価 W1 1 周 / W2 2 周 / W3 2 周 / W4 2 周 / 全体 1 周。主な指摘はテストの検出力（修正前のコードでも緑になる、空振りの assert、配線の未検証）。評価役が一時コピーで本体を壊してテストが落ちるかを確かめる運用が効いた
- implementer は全 work-item で sonnet のまま（BLOCKED 0）。評価中に次の work-item の実装を並行させた
- 実サイト確認：download 1 週間 14 リクエスト（約 2.4 秒/件）、ページ 2026-12-07 の 2 場 × R1・R12 を odds・beforeinfo で各 4 件（平均 3.6〜4.1 秒/件）。本体の操作ミスで 2026-12-08 の場 07 の R1・R12 を 4 件余分に取得（上限超過、間隔は順守）
- 新規 ADR 0003〜0005、Gotcha 3 件（上）
