# Vault 記録の下書き（s03-parse、2026-12-09）

このPC（実行PC）の Vault `C:/Users/81901/ClaudeVault/ClaudeVault` には boatrace プロジェクトが無く、リポジトリ外への書き込みになるので、ここに下書きを置く（s02 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する（ADR 番号は s02 の 0003〜0005 の続き）。秘密情報・実 ID・選手名は含まない。

---

## ADR 0006 — parse の出力は「テーブルごとに 1 日 1 Parquet」、入力の指紋で飛ばす

- status: accepted / date: 2026-12-09 / task: s03-parse
- 文脈：spec は「Parquet で保存」「同じ日を再取得したら上書き」とだけ決めている。10 年分（約 3,650 日）を扱い、当日・前日の LZH は取り直されうる
- 決定：`data/processed/<table>/<YYYYMMDD>.parquet`（races / entries / results / payouts）。読み出しは `boatev.parse.read_processed(data_dir, table)`（`*.parquet` だけを名前順に読んで連結）を正とする。書き出しは `.` で始まる一時ファイル（`.<dest名>.<乱数>.tmp`）に 4 テーブル分書いてから順に置き換える。各ファイルの Parquet メタデータに指紋（B・K の TXT の sha256、無ければ `none`、と `PARSE_VERSION`）を入れ、4 ファイルすべての指紋が今の入力と一致する日は飛ばす。`--force` で全部やり直す。パーサーの出力を変えたら `PARSE_VERSION` を上げる
- 却下した案：(a) テーブルごとに 1 ファイル（1 日の再パースが全期間の読み直し・書き直しになる）(b) TXT の mtime で新旧を判定（7z は LZH 内の時刻を付けるので、取り直した LZH の時刻が出力より古いことがありうる）(c) 毎回全日をやり直す（単純だが日々の運用で無駄。実測 10 日で 0.5 秒なので、規模によっては再検討してよい）(d) 一時ファイルを `pages.save_atomic` の `.part` 名で書く（強制終了で残ると pyarrow のディレクトリ読みが Parquet として開いて失敗する。plan 評価で再現）
- 覆す条件：日数が増えてファイル数が問題になったとき（月単位にまとめる）、下流が別の置き方を要求したとき

## ADR 0007 — 公式 TXT の未知の形はその日のエラーにして推測で埋めない（構造検査つき）

- status: accepted / date: 2026-12-09
- 文脈：parse は長期取得した全期間に走る。10 日分の実データには特払・不成立・返還などの表記が無く、形が分からない。黙って欠けたデータで上書きすると、下流（features・backtest）で気づけない
- 決定：B・K のパーサーは、未知の行・未知の着の記号・6 艇そろわないレース・払戻行の形違い・キー重複・要約表と詳細の食い違い、さらにファイル全体の構造（先頭 STARTB/STARTK、FINALB/FINALK が 1 回だけで末尾、NNxBGN と同じ jcd の NNxEND の対応、jcd 重複、レース 0 件の場）が崩れていれば ParseError（行番号つき）。エラーは日単位：その日は 1 ファイルも書かず既存の出力を残し、次の日へ進んで終了コード 1。TXT が読めず LZH も無い日もエラー（「無い」扱いにすると指紋が変わって既存の results / payouts を 0 行で上書きする）
- 却下した案：(a) 未知の行を読み飛ばす（途中で切れた TXT や重複を黙って通す。コード評価で再現）(b) レース単位でスキップして他を書く（日の中で欠けがあることを下流が知る手段が無い）
- 覆す条件：長期取得のデータで未知の形が頻発し、日単位のエラーで止まる日が多すぎるとき（その形を実ファイルで見て対応を足すのが先）

## ADR 0008 — races.grade は null のまま出し、開催名を event_name に残す

- status: accepted / date: 2026-12-09
- 文脈：spec の races には grade（出典 B）があるが、B にも K にもグレードの明示列が無い。10 日分・のべ 123 場の開催名にも SG/G1 等の文字は 0 件
- 決定：grade は常に null。開催名の全文（B の `*** 番組表 ***` の次の非空行）を event_name 列に残す。出典は要判断
- 却下した案：(a) 開催名に SG/G1 等の文字があれば拾う（実データで 0 件、全部 null と同じ）(b) 「周年記念」→ G1 などの推定規則（BTS の周年記念は一般戦など例外が多く、利用者の判断が要る）
- 覆す条件：グレードの出典（推定規則か公式ページ）が決まったとき。parse に足して PARSE_VERSION を上げ、全期間を再実行（ローカル処理のみ）

---

## Gotcha — 並行して走らせた pytest が test_cli などで PermissionError / FileNotFoundError の ERROR になる

- 症状：単独では通るテストが、別のエージェント（や端末）が pytest を走らせている間だけ ERROR / FAILED（`PermissionError: [WinError 5]`、`FileNotFoundError`、test_lzh の `os.replace` の WinError 5 など）
- 再現条件：2 つの pytest を同じ `--basetemp` で同時に走らせる。pytest は開始時に basetemp を消して作り直す
- 原因：片方が使っている一時ディレクトリをもう片方が消す
- 対処：並行するプロセスごとに `--basetemp` を分ける（例：本体 `boatev-pytest-main`、実装役 `boatev-pytest-impl-<W>`、評価役 `boatev-pytest-rev-<W>`）
- 次回最初に見る場所：同時に走っている pytest のコマンドライン（`--basetemp` が同じか）

## Gotcha — K のレース数が同じ日の B より少ない／払戻の照合で 3連複の行が 3連単に混ざる

- 症状 1：K の詳細ブロックの数が B のレース数より 12 少ない日がある（2026-12-02）
- 原因 1：場全体の中止。K の要約表（`[払戻金]`）が全 R `中　止` で、詳細ブロックが 0 個のまま `NNKEND`。1 レースだけの中止も要約表に `NR  中　止` とあり詳細が無い。偵察で見落とし、plan 評価で判明
- 症状 2：要約表と詳細の払戻を突き合わせると、同着のレースだけ合わない
- 原因 2：同着では要約表に R 番号の無い継続行（2連単・2連複の欄は空白）が入り、詳細の券種にも券種名の無い継続行が増える。また NFKC 後の券種名 `3連単`・`3連複` は数字で始まるので、「数字で始まる行は継続行」とみなす素朴な判定だと 3連複の継続行を 3連単として拾う（本体の照合スクリプトで実際に起きた）
- 対処：要約表は R 番号のある行でレースの一覧を作り、継続行は直前のレースに属させる。券種の切り替えは券種名の一覧（単勝・複勝・2連単・2連複・拡連複・3連単・3連複）で判定する
- 次回最初に見る場所：`boatev/parse_k.py` の要約表と払戻の読み取り、実例は K231209 の宮島 5R（同着）、K261202 のびわこ（場全体の中止）、K261206 の福岡 12R

## Gotcha — CRLF 前提の合成フィクスチャのテストが、別の PC でチェックアウトすると落ちる

- 症状：作成した PC では緑なのに、別の PC（Mac など）で clone すると、改行を前提にしたテスト（行番号の照合、`
` での切り出し）が落ちる
- 再現条件：Windows の Git（`core.autocrlf=true`）で、cp932・CRLF のテキストフィクスチャを `.gitattributes` 無しでコミットする。cp932 には NUL が無いので git はテキストと判定し、LF で保存する。autocrlf が false / input の PC では LF のまま展開される
- 原因：改行の正規化。`git hash-object` と `git hash-object --no-filters` の値が違えば、コミットでバイト列が変わる
- 対処：`.gitattributes` に `tests/fixtures/parse/*.TXT -text`。回帰テストで規則の存在と CRLF だけの改行を確かめる（`tests/test_parse.py::test_fixture_txt_kept_byte_exact`）
- 次回最初に見る場所：`git check-attr text -- <file>`、`git hash-object <file>` と `--no-filters` の比較

---

## session 2026-12-09（実行PC）— s03-parse

- 目的：ROADMAP フェーズ 4（spec 実装順序 6）`boatev parse`。B → races / entries、K → races（気象）/ results / payouts を Parquet で data/processed へ
- 結果：`boatev/textnorm.py`・`parse_b.py`・`parse_k.py`・`parse.py`（組み立て・指紋・Parquet・解凍）、`boatev parse [--from] [--to] [--force]`、依存に pyarrow==26.0.1。テスト 275 → 379 passed / 1 skipped。実データ 10 日分を parse してエラー 0、行数・キー・払戻（単勝・3連単の全レース）が元ファイルと一致
- ループ実績：plan 評価 3 周（R1 MAJOR 5：LZH だけの日の取りこぼし・spec の「解凍」との食い違い・grade の根拠なし・.part 残骸でまとめ読みが失敗・場全体の中止と要約表の継続行が合成に無い → R2 MAJOR 1：読めない TXT＋LZH なしの扱い漏れ → R3 APPROVE）。コード評価 W1 2 周（R1 MAJOR 2：壊れた構造を黙って通す・cp932 をテストが確かめない）、W2 2 周（R1 MAJOR 1：中止なのに詳細ありの検査をテストが通っていない）、W3 1 周、全体 2 周（R1 MAJOR 1：合成フィクスチャの CRLF が autocrlf で LF に変わる → `.gitattributes` → R2 APPROVE）
- 新規 ADR：0006（出力の置き方と指紋）、0007（未知の形は日単位のエラー）、0008（grade は null）。Gotcha 3 件
- 要判断に積んだもの：grade の出典
