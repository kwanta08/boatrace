# report — s25-weekly-balance-limit（週次残高連動上限の並行記録、2026-12-24、実行PC）

本判定（月 1 万円上限）はそのまま回し、利用者が 2026-12-24 に決めた「週次残高連動上限」（週上限＝残高の 10%、1 点 1,000 円、入力なしは据え置き・減れば下げる）を、仮想残高で並行記録する `boatev weekly` を作り、自動運用（BoatEvPaperTrade）の一日の最後に組み込んだ。本判定の判定・記録・表示は変えていない。

## 要判断

1. **`balance.csv` の初期値を書く**（記録はこれを書くまで始まらない）：`C:\Users\81901\boatrace\data\today\weekly\balance.csv` に UTF-8 で
   ```
   # ボートレース専用口座の残高（週次方式の並行記録）
   # 日付,残高（円）[,メモ]
   2026-12-24,50000,初期値
   ```
   - 日付を `2026-12-24` にして書けば、記録が始まる前ならいつ書いても、ペーパートレードの初日 12/24 の分から再生される（砂場で、12/29 に `2026-12-23` の行で動かして 12/23 から始まることを確認）。後の日付なら、その日付から始まる。一度始まった後は、開始日より前にさかのぼらない
   - 金額は専用口座に入れる（入れる予定の）残高。システムに既定値は無い。参考値は 50,000 円（ゲート 1 の仮想資金。1 点上限 1,000 円＝資金の 2% が効く下限）
   - 桁区切りのカンマは使わない（`50,000` はエラーになる。`[異常]` で気付ける）
2. **日次損切りの割合（仮決め 0.15＝週上限の 15%）**：本判定と同じく未精算を損失とみなすので、実質「1 日の購入上限」。
   - 0.10（本判定と同じ割合）：7 日でも週上限の 70% しか使えず、週上限が効かない
   - **0.15（仮決め）**：週上限を 7 日で使い切れる最小の 5% 刻み。毎日少しずつ
   - 0.43：本判定の「1 日＝期間の平均の約 3 日分」を週に縮めた値。週の前半で使い切る
   - 実データの砂場（残高 50,000 円 → 週上限 5,000・日次損切り 750 円）では、週次の仮想の買いは 1 日 2〜3 件（12/24：2 件 900 円、日次損切りの見送り 81 件）。本判定は 100 円 × 10 件で日次損切り
   - 変えるなら定数 1 つ（`boatev/weekly.py` の `WEEKLY_DAILY_STOP_FRACTION`）。確定済みの週は確定時の値で固定されるので、早めに決めるほうがよい
3. **ペーパートレード中の入力の仕方（仮決め：最初に一度書き、以後は月曜に写すか書かない）**：口座の実残高は動かない（投票しない）ので、口座の残高を毎週書くと仮想の損益が消える。
   - 仮決め：月曜に `boatev weekly --status` の「週初めの仮想残高（<月曜> の日付で balance.csv に書く値）」を、月曜の最終レースの締切の 10 分前までに月曜の日付で書く。書かなければ「据え置き・減れば下げる」だけが働き、勝っても週上限は上がらない（入力を忘れた週の挙動そのもの）
   - 代わりの案：ペーパートレード中は月曜の仮想残高を自動で「読み取り」とみなす。決定 1（手入力ファイル）と承認済みの方針（入力が無ければ据え置き）から外れるので既定にはしなかった。週次の記録は派生データなので、案を変えたら `weekly/weeks.json` と `weekly/bets/` を退避して `--update` で作り直せる（元の記録と同じにはならない）
4. **読む時刻を「月曜朝の段取り時」から「月曜の夜（autorun の一日の最後）」に変えた**（承認済みの方針からの変更）：朝の段取りに置くと、週次の子が止まったときにタイムアウトまでレースを試行できず、本判定のレースを失う（plan 評価の BLOCKER）。読む行は「月曜の日付まで」で同じ。月曜の日付の行は、月曜の最終レースの締切の 10 分前までに書けばその週に効く（autorun は最後のレースの判定の直後、最終締切の 3〜7 分前に週を確定する）
5. **実弾で週次方式に切り替えるとき**：仮想の週上限の合計は月 1 万円を超えうる（残高 50,000 円なら週 5,000 円）。切り替えには CLAUDE.md の「月の賭け金上限 10,000 円を超える買い目を出さない」・spec「前提と制約」・`config.py` の `MONTHLY_YEN_MAX`・`betting.MONTHLY_BUDGET_HARD_CAP_YEN` を変える別の決定とタスクが要る。並行記録は買い目を出さない（`--status` は締切予定から 15 分たったレースだけ艇と仮想の賭け金を出す）

## 変更

開発は本番ツリーと別の git worktree（`C:/Users/81901/boatev-s25-wt`、ブランチ `s25-weekly-wip`）で行い、当日の autorun の「まとめ」の後に本番ツリーへ取り込んだ（反映の節）。

### W0 受入テスト（implementer opus/medium）— risk high
- `tests/test_weekly.py`（新規、A1〜A15）、`tests/test_autorun.py`（A16〜A18、本物の子のテストに週次の 2 段と `PYTHONPATH`）、`tests/test_cli.py`（A19）。先に書いて赤（新しい 34 本）を確かめ、以後変えていない（8096f13 から差分なし）

### W1a `boatev/weekly.py` の純粋部分（implementer opus/medium）— risk high
- 入力の読み取り（`日付,残高[,メモ]`、メモが数字で始まる行はエラー＝桁区切りの誤読を防ぐ、NFKC、UTF-8・BOM、同日の訂正、未来日付は日付が来るまで使わない）、記録の開始と週の確定（アンカー＝月曜以前の最新の入力＋以降の損益、新しい入力なら 10%、無ければ min(前週, 10%)、古い順に確定・固定）、日の再生（本判定の bets_log の候補に週次の予算で賭け金を付け直す。見送り `no_candidate`・`weekly_budget_exhausted`・`daily_stop_loss`・`below_min_unit`）、損益
- `tests/test_weekly_unit.py`（128 本、性質テストを含む）

### W1b I/O と CLI（implementer opus/medium）— risk high
- `boatev/weekly.py`：`data/today/weekly/` の `weeks.json`（確定した週）・`bets/<日>.parquet`（再生の結果、本判定の 1 行につき 1 行）、ロック `data/today/.locks/weekly.lock`、精算（本判定と同じ `betslog.race_outcomes` → `settle_rows`）、`run_update`（未精算の精算 → 未処理の日を古い順に確定・再生・精算 → 今日の週を確定）、`run_status`（何も書かない。未保存の日もその場で再生。締切予定から 15 分たっていない当日のレースは件数だけ）
- `boatev/cli.py`：`boatev weekly --update|--status [--config]`（排他・必須、終了 0/1/2/130、遅延 import）
- `tests/test_weekly_io.py`（新規）、`tests/test_cli.py` の一覧の期待値に weekly

### W2 autorun への組み込み（implementer sonnet/medium）— risk mid
- `boatev/autorun.py`：`today --status` の後（STOP・打ち切りでないとき）に `weekly --update`（600 秒）→ `weekly --status`（300 秒）。`data/today/weekly/STOP` で週次だけ飛ばす。週次の失敗は `[異常]` だが打ち切らない（終了 2 でも）。本判定の子の順序・引数・時刻・終了コードの意味は不変
- `tests/test_autorun.py`：偽 runner に `main_calls()`。期待値の書き方を変えた既存テスト 3 本（`test_status_runs_at_end`・`test_log_and_jsonl_written`・`test_autorun_makes_no_http_request`）は、見る対象を本判定の子に絞っただけで、本判定の子の並びと時刻の期待値は変えていない

### W3 spec・ROADMAP（implementer sonnet/medium）— risk low
- `docs/spec.md`：「買い目決定と資金管理」に週次方式（並行記録）の小節、「システム構成」に `boatev weekly`、「当日の運用フロー」に手入力ファイルの書き方・入力忘れの挙動・ペーパートレード中の入力・autorun の段・STOP
- `.claude/loop/ROADMAP.md`：フェーズ表の today 行、s25 節、ループ外 2 行

### W4 本体：砂場・全体・反映
- 砂場（`tools/sandbox_check.py`、`logs/sandbox-1.txt`・`sandbox-2.txt`）：一時フォルダに 12/23（s21 スモーク、15 行・成績あり）と 12/24（本番、136 行）の bets_log と processed を写し、`balance.csv` に `2026-12-23,50000` で動かした。週次の行数は両日とも本判定と一致。週 12/21 を start_day 12/23・上限 5,000 円・入力で確定。12/23 は仮想の買い 3 件 1,400 円（全外れ）、12/24 は 2 件 900 円（未精算）。2 回目の `--update` は「進めるものは無かった」で週次のファイルも同じ。未入力の案内も確かめた。本番の `data/` は読むだけ
- 反映：本番ツリーのコードは、12/24 の autorun が「まとめ」を書く（22:43:20、168 R：記録 166・展示前のまま 2、LastTaskResult 1＝既存の展示前の異常）まで変えなかった。22:43 に本番ツリーで `git merge --squash s25-weekly-wip` → 検証 → コミット `cb7e13f`。タスク `BoatEvPaperTrade` は登録し直していない（同じコマンドのまま、新しい autorun が週次の段を回す）。**週次の段が初めて動くのは 2026-12-25 の autorun の一日の最後**（`balance.csv` が無ければ未入力の案内だけで終了 0、`[異常]` なし）。反映の後、本番で `boatev weekly --status` を動かし、終了 0・未入力の案内・`data/today/weekly/` もロックも作らないことを確かめた（`logs/status-after-deploy.txt`）。一時の worktree・wip ブランチ（木は cb7e13f と同一を確認）・砂場の一時フォルダは削除した

## 週次方式の確認方法と止め方

- 見る：`.venv\Scripts\python.exe -m boatev weekly --status --config config.yaml`（何も書かない）。autorun のログ `data\today\autorun\<日>.log` の最後の「開始 weekly」「開始 weekly_status」の後
- 週次だけ止める：`data\today\weekly\STOP` を作る（本判定はそのまま。置いた後に動く週次の段から効く。消せば次の `--update` が追いつく）
- コードを戻す：その日の autorun の「まとめ」の後に、本番ツリーで `git revert <s25 のコミット>`。週次の段は全レースの後に動くので、戻すまでの間も本判定のレースには影響しない
- 週次の失敗は autorun の `[異常]`（「週次の並行記録（weekly --update）が失敗…：本判定には影響しない」）と LastTaskResult 1 で気付ける。未入力・未来の日付の行だけのときは `[異常]` にならない

## 検証

- worktree（9786603）：ruff 2 本緑、pytest 全体 1,557 passed / 65 skipped（skip は worktree に無い `tests/fixtures/real` のテスト）
- 本番ツリー（反映の後、cb7e13f）：ruff 2 本緑、pytest **1,621 passed / 1 skipped**（s24 の 1,419 から新規 202 件。skip は既存の `tests/test_precheck.py:530`。実ファイルのテストと、本物の子で週次の 2 段が終了 0 になる A20 を含む）
- 評価：plan 3 周（R1 REVISE BLOCKER 1・MAJOR 6、R2 REVISE MAJOR 1、R3 APPROVE）、W2 1 周 APPROVE、W1a 1 周 APPROVE、W1b 2 周（R1 MAJOR 1 → R2 APPROVE）、全体差分 2 周（R1 MAJOR 2 → R2 APPROVE）
- 不変：`boatev/today.py`・`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml` は差分なし。`models/`・`reports/gate1_judgment.json`・`config.yaml` の sha256 は開始時と同じ（反映の後 22:45 に確認：a3f5ef56…9875 / f3ff1439…b9bf / 2ac39f55…2dc / 35ad9ce4…fe4d / 7697d558…6baa）。ゲート 1 は再実行していない。ページの取得は足していない（週次は HTTP を出さない）

## 発見

- **残した妥協・既知の制約**
  - 日 d の週次の判定は d+1 の夜に再生され、d−1 の成績（d の朝に取り込み済み）を使う。d−1 の精算が朝に間に合わなかった日だけ、オンラインより後の情報を使う
  - 週次の記録は作り直せる派生データだが、作り直すと全部の週がその時点の `balance.csv` で一度に確定するので、元の記録と同じにはならない。記録の開始日より前の日は、後で入力をさかのぼって書いても対象にしない（記録が始まる前なら、後から書いた行でもその日付から始まる）
  - `close_time` は番組表の締切予定。締切が遅れたレースもあるので、当日のレースの艇・仮想の金額は締切予定から 15 分後まで出さない。autorun の一日の最後の `weekly --status` は最終締切の前に動くので、終盤のレースは件数だけになる（翌日の `--status` では出る）
  - 失敗・展示前が続いてレースを打ち切った日は、autorun が早く週次の段に進むので、月曜の「最終締切の 10 分前まで」に書いた行でも間に合わないことがある（行は翌週から入力として効く。記録は壊れない）
  - `boatev.weekly` の import は betslog → backtest 経由で lightgbm を読む（子の起動が数秒。タイムアウト 600・300 秒には十分）
  - 日中に手で `weekly --status` を打った瞬間に `today --race` が bets_log を書くと、Windows の置き換えが競合しうる（`today --status` と同じ程度。`--race` は 1 回再試行される）
- **plan の誤り（承認済みの plan は直さず、spec・ROADMAP・report を正しく書いた）**
  - plan 2.3・2.6・2.8 の「月曜の autorun の終わり（最終レースの締切の後）」：autorun は最後の `--race` の直後（最終締切の 3〜7 分前）に `weekly --update` を動かす（全体評価 R1 で検出）
  - plan 2.10 の「12/24 の日付で 12/27 までに書けば」：期限は要らない（記録が始まる前ならいつでも。砂場で確認）
- **既存の問題（手を付けていない）**：本番 12/24 は「展示前のまま」2 R（202612240810・0811、締切 3 分前まで 4 回試行）で LastTaskResult 1。s24 からの挙動どおり
- **範囲外で気づいたこと**：spec の構成図ツリー（`boatev/` のコメント）には weekly を足していない
- **Vault に記録したもの**：`vault-notes.md`（ADR 0048 再生で並行記録・0049 一日の最後に置く・0050 週の確定と日次損切り、Gotcha 3：editable install で子が本番ツリーを読む／autorun は最終締切を待たない／参考の指摘を直させたら plan より厳しくなった）。このPCの Vault には `projects/` が無いので、開発PC で転記する
- **通るまでの周回と指摘の行き先**：plan 3 周（R1 BLOCKER 1・MAJOR 6、R2 MAJOR 1、R3 APPROVE）。W2 1 周 APPROVE。W1a 1 周 APPROVE（参考 3 を W1b で直した）。W1b 2 周（R1 MAJOR 1：本体が送った参考 3 の指示が plan より厳しかった → plan どおりに戻した）。全体差分 2 周（R1 MAJOR 2：spec の月曜の期限、未来の日付だけのときの案内 → 直した）。BLOCKER を意見の相違で退けたものは無い。verifier は使っていない（指摘はすべて受け入れて直した）
- **REVIEW.md / lint / CLAUDE.md に足す候補**：CLAUDE.md の「実装の注意」に「稼働中の autorun の子は editable install で本番ツリーを読む。運用中のコード変更は worktree で行い、当日の autorun の『まとめ』の後に反映する」
- **確かめられなかったこと**：週次の段を本物のスケジューラ → autorun の経路で動かすのは 12/25 の夜が最初（テストと本物の子の結合テストでは確かめた）。本物の子の 600 秒タイムアウトでの kill は偽 runner だけ。実データでの精算（的中・返還）は 12/23 の外れ 3 件だけ（的中・返還は合成のテスト）
- **モデル別の呼び出し**（昇格なし）：
  - opus：plan 評価 3 周（high）、W0・W1a・W1b の実装（medium、W1b は続き 3 回）、W2 の評価（high）
  - sonnet：W2・W3 の実装（medium、W3 は続き 1 回）
  - fable：W1a の評価 1 周、W1b の評価 2 周、全体差分の評価 2 周（medium）
  - haiku：使っていない（偵察は本体が直接読んだ）
