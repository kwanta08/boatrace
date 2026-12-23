# Vault 記録の下書き（s24-paper-trade-ops、2026-12-23〜24）

このPC（実行PC、DESKTOP-76T1CQK）の Vault には `projects/` が無い。リポジトリ外への変更を避けるため、下書きをここに置く（s02〜s23 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する。

- ADR 番号は、s23 の 0045 の続きを仮に振った。転記するときに Vault 側の最新番号を確かめて振り直す
- 秘密情報・選手名・実 ID は含めていない（パスは実行PCのユーザー名を含むので、転記のときに `<USER>` に置き換えてよい）

---

## ADR 0046 — ペーパートレードの当日運用は、1 日 1 プロセスの `boatev autorun` が CLI を子プロセスで 1 本ずつ実行する形で自動化する

- status: accepted
- date: 2026-12-23
- task: s24-paper-trade-ops
- 文脈：
  - 毎日全レース（1 日 150〜170 R）の `today --race` を締切 7〜5 分前に手で実行するのは現実的でない（brief 方針 1）
  - spec はページ 3 秒に 1 件以上・並列化しないを求める。既存の `today --race` は page ロックの中で、ロックを取った直後と最後の応答の後に 3 秒待つ（起動をまたいでも間隔が保たれる）
  - 締切は同じ分に 2 レース以上重ならない（12/15〜12/23 の実データ。5 分の窓で最大 4）。1 回の `--race` は 15〜18 秒（s21）
- 決定：
  - タスクスケジューラ（`BoatEvPaperTrade`、毎日 05:40、pythonw）が `boatev autorun` を 1 回起動し、autorun が朝の段取り → 各レースの `today --race` → `today --status` を、`python -m boatev …` の子プロセスとして 1 本ずつ実行する。autorun 自身は HTTP を出さない
  - 子プロセスにする理由：各段の終了コードの意味が CLI で決まっている（0/1/2/3）、1 本が落ちても autorun は続く、タイムアウトで止められる、ロックと 3 秒の待ちが既存の実装のまま効く
  - 同じレースを 2 度記録しない（`--race` の再実行は行を置き換える）ため、試行の直前に bets_log を読んで記録済みなら飛ばす
- 却下した案：
  - レースごとにタスクを登録する：毎日 150〜170 個の登録・削除が要り、壊れたときに追えない
  - PowerShell のループで `--race` を呼ぶ：時刻の規則・再試行・記録済みの判定をテストできない
  - autorun の中で `today.run_race` を直接呼ぶ：1 レースの例外やハングで全体が止まり、タイムアウトで止められない
- 覆す条件：
  - 子の起動の重さ（3 秒前後）で締切に間に合わないレースが出る（ログの「時間切れ」が続く）とき
  - Interactive ログオンのタスクが夜間の再起動で動かない日が続くとき（S4U などに替える。ADR は同じでよい）

## ADR 0047 — autorun の時刻の規則：初回は締切 7 分前、「展示前」は 1 分おきに締切 3 分前まで、失敗は 1 回だけ再試行、5 レース連続で打ち切り

- status: accepted
- date: 2026-12-23
- task: s24-paper-trade-ops
- 文脈：
  - spec「当日の運用フロー」は `--race` を「展示の掲載後、締切 7〜5 分前が目安」、「展示前」（終了 3）なら時間をおいて再実行、と書く。brief は「展示前なら締切前に再試行」「無限リトライしない」
  - ゲート 2 基準 2 は「`--race` を実行した締切までの分数の目安」を測定期間の値と一緒に固定し、時刻を変えたら測り直す（ADR 0044）
  - 終了 1 には一時的なもの（ロック中・HTTP エラー）と恒久的なもの（パースエラー・締切後）が混ざり、終了コードだけでは分けられない
- 決定：
  - 初回は締切 7 分前（目安の早い側。展示の掲載を待つ余地と、締切までの時間を残す）
  - 「展示前」は 60 秒後に再試行し、開始が締切 3 分前を過ぎる試行はしない（最大 5 回：−7〜−3 分）
  - 終了 1・タイムアウト・想定外の終了コードは 1 回だけ再試行（最大でもページ 2 件の追加）
  - 5 レース続けて「失敗」か「展示前のまま」で終わったらその日のレースを打ち切る（`pagefetch.MAX_CONSECUTIVE_FAILURES` と同じ数。サイトが 403/429 を返し続けるときに要求を出し続けない）
  - 朝の精算は 10 分おきに合計 4 回まで再試行してから prepare へ（spec「精算はその日の最初の `--race` より前に」。一時的な取得失敗を拾い、恒久的に精算できない行は損失のまま進む）
  - 定数は `boatev/autorun.py` の 1 か所（`FIRST_LEAD`・`RETRY_GAP`・`LAST_START`・`MAX_ERROR_ATTEMPTS`・`MAX_CONSECUTIVE_BAD_RACES`・`SETTLE_*`・`PREPARE_*`）。spec の当日の運用フローにも書いた
- 却下した案：
  - 締切 10 分前から始める：s21 で締切 9 分前に展示が未掲載の場があった
  - 「展示前」を締切まで再試行し続ける：締切直前は T-5 から離れ、基準 2 の分数の目安がばらつく
  - 終了 1 を再試行しない：一時的なロック中・通信エラーでそのレースを失う
- 覆す条件：
  - 測定期間（12/24〜）の分数の分布で、「展示前」の再試行が多い（−4・−3 分の判定が目立つ）とき：初回を遅らせる（変えたら基準 2 の測定期間からやり直す）
  - 締切の変更（直前情報ページの「締切予定時刻が変更されております」）で「展示前のまま」が増えるとき：ページの締切時刻を読む

## Gotcha — STOP ファイルを置いたのに朝の段取り（odds・prepare）が止まらない

- 症状：autorun の実行中に `data/today/autorun/STOP` を置いても、朝の段取りの間は `odds`（約 9 分のページ取得）や `prepare`（LZH）が最後まで走る
- 再現条件：朝の段取りの子（settle・odds・pageparse・settle --date・prepare）の実行中に STOP を置く
- 原因：止める印（`self.stopped`）は STOP を確かめる関数を呼んだときだけ更新され、その呼び出しが「待ち」の中にしか無かった。朝の段は子を続けて起動し、待ちに入らない
- 対処：子の終了直後に毎回 STOP を確かめ、朝の各段の後で止まる（s24 の W1 コード評価 R1 で BLOCKER、R2 で解消。`test_stop_file_during_morning_child`）
- 次回最初に見る場所：`boatev/autorun.py` の `run_child`・`morning`・`_prepare`

## Gotcha — pythonw で起動したプロセスの例外・print がどこにも残らない

- 症状：タスクスケジューラから pythonw で起動したプログラムが失敗しても、トレースバックも出力も見当たらない。タスクの「前回の実行結果」に終了コードだけが残る
- 原因：pythonw では `sys.stdout`・`sys.stderr` が None。`print` は何もせず返り、捕まえていない例外の表示は消える
- 対処：autorun は自分でログファイルを開き、外側で例外を捕まえてトレースバックを書く（開けなければ `%TEMP%\boatev-autorun-crash-*.txt`）。子は pythonw でなく同じ場所の python.exe を `CREATE_NO_WINDOW` で起動し、出力をパイプで受ける（`PYTHONIOENCODING=utf-8`）
- 次回最初に見る場所：`data\today\autorun\<日>.log` の `[異常]`、`%TEMP%\boatev-autorun-crash-*.txt`、`Get-ScheduledTaskInfo` の LastTaskResult（5 は内部エラー）

## Gotcha — 標準出力をリダイレクトすると UnicodeEncodeError で落ちる（使い捨てのツール）

- 症状：`python tool.py > out.txt` で、表示の途中に `UnicodeEncodeError: 'cp932' codec can't encode character '≥'`。結果ファイルも書かれない
- 原因：このPCの既定のエンコーディングは cp932。`today._print_settle_summary` などが「≥」「−」を出す。`boatev` の CLI は `cli._make_output_lossless` で避けているが、CLI を通らないスクリプトは避けない
- 対処：スクリプトの先頭で `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`、結果ファイルを先に書く、実行例に `PYTHONIOENCODING=utf-8`（s24 W4a の評価で判明）
- 次回最初に見る場所：スクリプトの先頭の出力設定

## Gotcha — 記録の Windows のパスが壊れて、ファイルに制御文字（TAB・BEL・NUL など）が入る

- 症状：ROADMAP の `data\today\autorun\…` が「data＋TAB＋oday＋BEL＋utorun…」になる。表示では気付きにくい。Python で `[c for c in text if ord(c) < 32 and c not in "\r\n"]` を数えると見つかる
- 再現条件：Markdown の置き換えを、heredoc の中の Python の通常の文字列リテラルで書き、パスや正規表現のバックスラッシュを 1 つだけ書いた（バックスラッシュ＋t が TAB、＋a が BEL、＋x00 が NUL になる）。s24 では ROADMAP のパスと、この Gotcha の本文の grep の例で 2 回起きた
- 原因：Python の文字列のエスケープ。シェルの heredoc を `'EOF'` で囲んでも、Python 側で解釈される
- 対処：パスや正規表現を含む文は Edit ツールで書く（Python で置き換えるなら raw 文字列か `chr(92)`）。書いた後に、上の数え方で 0 件を確かめる（s24 の記録の確認で MAJOR、直した）
- 次回最初に見る場所：記録を書いた直後の `.claude/loop/ROADMAP.md` と、そのタスクの report・vault-notes

## session — 2026-12-23〜24 s24-paper-trade-ops（実行PC）

- 目的：ペーパートレード（2026-12-24 開始）の当日運用を自動化し、12/24 朝から回る状態にする。s21 スモークの買い 5 件の答え合わせを本番と混ぜずに行う
- 結果：
  - `boatev/autorun.py`（新規）・CLI `boatev autorun [--plan]`・`ops/register_autorun_task.ps1`（新規）・spec のコマンド表と運用フローに 1 文ずつ・`today.py:922` のコメント・`tests/test_autorun.py`（新規 70 件）・`tests/test_cli.py` の一覧
  - タスク `BoatEvPaperTrade` を登録（毎日 05:40、初回 2026-12-24）
  - 開始前の確認：`today --status` 0 行・残り 10,000 円、`data/today/` なし、スモークは `data/smoke/` に分離
  - 本番データでの実行モードの通し（12/23 22:55、全レースの最後の試行時刻の後）：精算は前日の記録なしで終了 0、prepare 終了 0（LZH 4 件・64 秒）、168 R すべて「起動前に締切」（`--race` 0）、終了 1（期待どおり）。作られた `data/today/` は `data/smoke/s24-20261223/today/` に移した
  - スモークの答え合わせ（12/24 0 時台、12/23 の K と確定オッズ 168 ページを取り込み）：買い 5 件は的中 2・外れ 3、推奨 600 円 → 払戻 380 円。買いの T-5 → 確定の変化率の中央値 −72.6%、確定オッズで EV ≥ 1.0 を保ったのは買い 1/5、候補艇を含めると 1/8（基準 1 は 80% 以上。候補を分母に入れるかは評価のときに決める）。5 件なので結論は出さず、測定期間（12/24〜）で測る（s21 要判断 1 の決定 (a) のまま）
  - ruff 2 本 exit 0、pytest 1,419 passed / 1 skipped。モデル・閾値・`config.yaml`・`reports/gate1_judgment.json` は不変
- 要判断：バックアップ先、ログオンの種類（どちらも開始を止めない）
- 発見：締切 9〜2 分前のオッズは確定までに大きく下がる（スモーク 5 件で中央値 −73%）。開始 1 週ほどで `--settle` の出力を見て、`--race` の時刻（`FIRST_LEAD`）や薄いオッズの見送り規則を比べるか決める。朝の段取りは prepare 64 秒・前日分の odds 523 秒・pageparse 35 秒
- ループの実績：
  - plan 評価 2 周。R1 MAJOR 3：内部エラーの記録と終了コードの区別（pythonw では例外が消える）、実行モードを開始前に一度も通していない（本物の CLI の子の結合テストも無い）、朝の精算の再試行が無い（spec「精算は最初の `--race` より前に」）→ R2 APPROVE（MINOR 5 を反映）
  - W1 2 周（R1 BLOCKER：朝の段取りの STOP）、W2 2 周（R1 MAJOR：`CREATE_NO_WINDOW`・`DEVNULL`・不正なバイトの置換のテストが無い）、W4a 2 周（R1 MAJOR 2：回収率の分母、cp932 のリダイレクト）、全体差分 1 周 APPROVE
  - 偽の runner と偽の時計のテストは「1 本ずつ」を自明に満たす。本当の担保は本物の runner が子の終了まで待つことのテスト（W2 で足した）。評価役はそこを突いてきた
  - 本番データで実行モードを開始前に通す時刻（全レースの最後の試行時刻の後）を選ぶと、`--race` を起動せずに朝の段取りと LZH の経路まで確かめられる
