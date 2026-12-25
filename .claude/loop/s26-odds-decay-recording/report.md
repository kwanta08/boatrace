# report — s26-odds-decay-recording（オッズ減衰のシャドー記録、2026-12-25、実行PC）

本判定（ゲート 2）を凍結したまま、オッズ減衰の分析（別タスク）に要る記録を足した。判定・閾値・モデル・config・月 1 万円上限・週次の並行記録には触れていない。投票・実購入はしていない。ゲート 1 は再実行していない。

## 要判断

どれも取り消しやすい仮決めで、推奨のまま反映した。変えたいものがあれば別タスクで直す。

1. **置き場と表の形**：`data/today/shadow/` に `probs`（レース × 艇）・`snapshots`（レース × T-10/T-2 × 艇 1〜6）・`final`（レース × 艇 1〜6）の日ごとの parquet と、スナップショットの生 HTML（`pages/`）。縦持ち。本判定・週次からは読まれない。**バックアップの対象に足す**（s24 要判断 1 の手動コピーに `data/today/shadow/` を含める）
2. **スナップショットの時刻の規則**：窓は T-10 が締切 10 分前から 120 秒、T-2 が 2 分前から 60 秒。子の上限 35 秒、ガード 40 秒（次の本判定の試行まで 40 秒以上空いているときだけ始める）。再試行しない
3. **T-2 は本判定が記録されなかったレース（展示前のまま・失敗）でも取る**（オッズの推移として使える。要らなければ取らないように変えられる）
4. **最後のレースの T-2 は `today --status`・週次の後に取る**。週次の時刻は変わらない。そのぶん `まとめ:` の行は最終締切の約 1 分前まで遅れる（反映の待ち合わせは `まとめ:` の行で判断するので、手順は同じ）
5. **12/24・12/25 の全艇の記録（probs）は作らない**（再計算しない）。`final` はこの 2 日は bets_log の買い・候補艇の p だけ。12/25 の `final` は 12/26 朝の `--settle --date 12/25` で自動で作られる。12/24 の `final` は自動では作られない（必要なら `boatev today --settle --date 2026-12-24` を手で。精算の結果は同じだが bets_log の settled_at が更新される）
6. **ページの要求が増える**：1 レースあたり 2 件（直前情報・T-5 のオッズ）から最大 4 件（＋T-10・T-2 のオッズ）。1 日およそ 170 R × 2 = 340 件増。間隔の規則（直列・3 秒以上）は同じ。止めるときは `data/today/shadow/STOP`
7. 票数（brief の 5）は対象外：単勝オッズのページに艇ごとの票数の表示が無い（保存ページ 172 件を UTF-8 で読むと「票」はすべてメニューの「投票」）

## 変更

### W0 受入テスト（implementer opus/medium）— risk mid
- `tests/test_shadow.py`（31 件）・`tests/test_snapshot.py`（25 件）新規、`tests/test_autorun.py` の末尾に s26 の節（on/off の比較：固定 12 場面・乱数 30 場面、例外の注入 7 場面、本物の子のロックの解放など）、`tests/test_cli.py` に 9 件、`tests/today_helpers.py` に部品。赤で書いて以後無変更（d5d41d0 から差分 0 行）。既存の期待値は 1 文字も変えていない（`World` は既定で snapshots=False）

### W1 `boatev/shadow.py`・`today.py` の差し込み（implementer opus/medium）— risk high
- `shadow.py`（新規）：表・置き場・ロック・書き方の規則（ok は上書きしない）・probs_rows・final_rows・missing_rows・check_order・day_report
- `today.py`：`_decide_and_record` で bets_log・odds_t5 を書いた後に全艇の記録、`run_settle` で精算を書いた後に確定オッズの結合。どちらも `except Exception` で `[記録拡張]` の 1 行を出すだけ。判定の計算・記録・表示・終了コードは変えない
- 2 周目：手での再実行＋全艇の記録の失敗で古い probs が結合に混ざる → probs の decided_at が bets_log より前なら使わない（`tests/test_shadow_rerun.py`）。全艇 0.0 のレースの T-5 の時刻を probs の odds_at で補う

### W2 `boatev/snapshot.py`・CLI `today --snapshot`（implementer opus/medium）— risk high
- オッズページだけを 1 回取り、艇 1〜6 を記録する。判定はしない。page ロックの両端で間隔を待つ（要求の後のすべての経路で）、取得前に分かる欠測では要求を出さない、T-5 の有無は odds_t5 → probs → bets_log の順で決める
- 2 周目：終了 1 の経路のテスト 12 件（`tests/test_snapshot_extra.py`）

### W3 autorun への組み込み（implementer opus/medium）— risk high
- `plan_snapshots`・`_snap_until`・`_snap_take` など。本判定が先、次の本判定まで 40 秒以上のときだけ子を 1 本ずつ、`day.stopped` を立てる場所は今と同じ、スナップショットの処理はすべて例外を囲う、失敗は `[異常]` にしない。cli の `autorun` は snapshots=True
- 2 周目：時刻の来た本判定の前に欠測を上限なしに書いていた → 毎周 now を読み直し、ガード未満なら何もしない（`tests/test_autorun_snapshot_plan.py`）

### W4 spec・ROADMAP（implementer sonnet/medium）— risk low
- spec：コマンド表、システム構成の `data/today/shadow/`、当日の運用フローの小節「オッズ減衰の記録」（窓・最後の T-2・未実施の 1 文は本体が足した）。ROADMAP：フェーズ表 12 行目・s26 節・ループ外の 1 行

## 確認方法と止め方

- 記録の確認：autorun のログの `まとめ:` の直前の 1 行（`スナップショット <日付>: 全艇の記録 n/m レース / T-10 取得 a・欠測 b（理由別）/ T-2 … / 順序の違反 k（autorun: 予定・子・欠測を書いた・取らなかった・未実施）`）。`--race` の出力に `[記録拡張]` の行があれば、そのレースの全艇の記録は書けていない（本判定は記録済み）
- スナップショットだけ止める：`data\today\shadow\STOP` を置く（実行中の autorun でも次のスナップショットから。本判定・全艇の記録・確定オッズの結合は止まらない）
- 全部戻す：本番ツリーで、その日の autorun の `まとめ:` の後に `git revert <s26 のコードのコミット>`。`data/today/shadow/` は残しても本判定に影響しない

## 反映

- 12/25 の autorun の `まとめ:`（20:41:22、180 R：記録 170・展示前のまま 10、異常 10 行、LastTaskResult 1）の後、22:50 に本番ツリーで squash merge → 検証ゲート → コミット `1e63188`（feature/boatev）。タスク `BoatEvPaperTrade` は登録し直していない
- 新しい記録が初めて動くのは **2026-12-26 05:40 の autorun**：朝の `--settle --date 12/25` で `shadow/final/20261225.parquet`、各レースの `--race` で `shadow/probs`、T-10・T-2 の子で `shadow/snapshots`。確認は 12/26 のログの `まとめ:` の直前の「スナップショット …」の行と `[記録拡張]` の有無

## 検証

- **検証ゲート（本番ツリー、反映の後）**：`ruff check .`・`ruff format --check .` とも exit 0、pytest **1,774 passed / 1 skipped**（skip は既存の `tests/test_precheck.py:530`。s25 の 1,621 から新規 153 件。`logs/deploy-pytest.txt`）
- **本判定の不変（C6〜C8）**：
  - 既存記録のリプレイ（`tools/replay_check.py`）：本番の 12/24・12/25 の 172 レースを、保存した直前情報・T-5 のオッズページから `today.run_race` で再生。旧コード（aeb72c0）と新コード（fda093f・7dfade8）で、bets_log の decided_at 以外の全列・odds_t5・レースごとの標準出力が**バイト単位で一致**（`logs/replay-old-5.sig.jsonl` = `replay-new-2.sig.jsonl`）。新コードでは全レースに probs があり、買い・候補艇の p_model・q_market・p_final・オッズ・ev・decided_at が bets_log と一致
  - 本番の行との一致は 170/172。違う 2 行（12/24 徳山 7R・11R の p など、判定は同じ）は、processed の races・entries が 12/25 05:40 の `--settle` の parse で上書きされたため（入力の違い。旧コードでも同じ 2 行が違う）
  - 受入テストで autorun の on/off（固定 12 場面・乱数 30 場面、STOP・打ち切り・遅い起動・本判定のタイムアウトを含む）の本判定の子（cmd・開始・終了コード）・status と週次の開始・[異常]・最後の行が一致。評価役の密な乱数 400 場面でも一致
  - 本番の締切での砂場（`tools/sandbox_autorun.py`、反映の後のコードでも）：12/24・12/25 × ふつう（本判定 18 秒・子 10 秒）／最悪（本判定 26 秒・子が毎回 35 秒でタイムアウト）の 4 場面とも on/off 一致、子の重なり 0・ガード違反 0。ふつうの場面は T-10・T-2 とも全レースで子が動いた（`logs/sandbox-2-summary.txt`）
- **失敗の注入（C7）**：全艇の記録・結合・スナップショットの書き込みの例外、壊れた表、ロック、runner の例外、予定の組み立ての例外で、本判定の記録・標準出力（`[記録拡張]` の 1 行を除く）・終了コードが同じ
- **アクセス間隔（C9）**：スナップショットの子は page ロックの直後と最後の応答の後に 3 秒以上待つ（失敗・例外のすべての経路で）、要求は 1 回、取得前に分かる欠測では要求を出さない。本物の子の起動は role=dev の設定で 0.72〜0.78 秒（取得の前に終了 2、ファイルを作らない）
- **確定オッズの結合（C3）**：本番の 12/24 の写しで一時フォルダに作り（`tools/final_join_check.py`）、996 行（166 R × 6）・final_state priced 989・none 7、p_source probs 995（12/24 だけを再生した記録を使った場合）
- **既存の記録を変えない（C10）**：反映の前後で `data/today/` の既存ファイル 737 件と `models/` 3 件・`reports/gate1_judgment.json`・`config.yaml` の sha256 が同じ（`logs/hash-before.txt` = `hash-after.txt`）。保護ファイルの sha256 は開始時とも同じ。`betslog.py`・`betting.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py` は差分なし。ゲート 1 は再実行していない。投票・実購入はしていない
- **評価**：plan 2 周（R1 MAJOR 4）、W1 2 周（R1 MAJOR 1）、W2 2 周（R1 MAJOR 1）、W3 2 周（R1 MAJOR 1）、全体差分 1 周 APPROVE。承認済みの受入テストは W0（d5d41d0）から 0 行の差分
- **確かめられなかったこと**：本物の公式サイトに対するスナップショットの子（開発・テストからはページを取らない決まり）。初めて動くのは 12/26 05:40 の autorun。子が 35 秒の上限に当たった後の 5 秒で欠測の書き込みまで終わるかは本番でしか分からない（この PC の書き込みは 1 回最大 40 ms）

## 発見

- **初日の減衰の様子（参考、分析は別タスク）**：12/24 の写しの結合で、買い 10 艇の T-5 → 確定の変化率の中央値 −63.3%・確定で EV ≥ 1.0 を保ったのは 0/10、候補 82 艇は −62.6%・11/82、全艇 820 艇は +0.0%（`logs/final-join-2.txt`）。s24 のスモーク（買いの中央値 −72.6%）と同じ向き
- **12/25 の本判定の展示前のまま 10 件**：24 大村の 6R〜11R・15 丸亀の 10R・11R など、締切 3 分前まで展示前のままのレースが 10 件（12/24 は 2 件）。旧コードの本判定で起きていることで s26 とは関係ない。同じ場の後半で続いているので、直前情報ページの展示の載り方（ナイターの場の掲載の遅れ、ページの形の変化など）を別に調べる価値がある（範囲外、手を付けていない）
- **Windows の os.replace の揺れ**：読み中のファイルへの置き換えが失敗する（WinError 32・PermissionError）。一時フォルダでの再生で 1 回、テストの全体で 8 回に 1 回（2 件、名前を残せていない。W3 の評価役が同じ種類を `test_morning_order_with_yesterday_rows` で見た）。既存の betslog の性質で、本番の 12/24・12/25 の `--race` に終了 1 は無い。本番の当日のファイルを autorun の稼働中に読まないこと（`tools/snap_prod.py` は `--race` の時刻を避けて写す）
- **過去日の再生は本番と完全には一致しない**：翌朝の `--settle` の parse で processed の races・entries が上書きされるため（12/24 は 2/166 行で p が違う）。判定時点の全艇の値を残す今回の記録の動機の裏づけ
- **票数の確認の誤り**：最初に「保存ページを cp932 で読んで『票』が無い」と書いたが、ページは UTF-8 で読み方が誤っていた。全体評価が UTF-8 で 172 ページを読み直して結論（艇ごとの票数は無い）を確かめた。plan・state は訂正済み
- **サブエージェントは `.claude/` の下に書けない**：implementer・一部の評価役は報告を返事に入れ、本体が写した（W0〜W4 の report.md、all/review-1.md）
- **本番ツリーの ruff**：タスクフォルダのツール（未追跡）が ruff に拾われて反映の直後に落ちた。プロダクトのコードは緑で、ツールを直して緑にした（worktree にはツールが無いので気づかなかった）
- **Vault**：このPCには無いので `vault-notes.md` に ADR 3 件（0051〜0053、番号は仮）・Gotcha 3 件・session を書いた。転記は利用者
- **通るまでの周回と指摘の行き先**：plan R1 MAJOR 4（STOP の拾い方・例外の囲い・表示の比較・W2 の risk）→ plan を直した／W1 R1 MAJOR（再実行＋失敗で古い probs が結合に混ざる）→ 実装／W2 R1 MAJOR（終了 1 の経路のテスト）→ テスト／W3 R1 MAJOR（時刻の来た本判定の前の欠測の書き込み）→ 実装とテスト。REVIEW.md の候補：「偽の時計は子と sleep でしか進まない。I/O に時間のかかる部品を on の側だけに入れた場面で本判定の時刻を比べる」
- **モデル別の呼び出し**：fable 9（plan 評価 2・コード評価 W1 2・W2 2・W3 2・全体 1）、opus 7（W0・W1×2・W2×2・W3×2）、sonnet 1（W4）。昇格なし
- **後片付け**：worktree `C:/Users/81901/boatev-s26-wt` と一時の worktree 2 つ（`AppData/Local/Temp/s26-code-*`）は外した。ローカルのブランチ `s26-odds-decay-wip`（work-item ごとの 10 コミット、push していない）は経過の記録として残した（消してよい：`git branch -D s26-odds-decay-wip`）。一時フォルダの再生・砂場の作業ディレクトリ（`AppData/Local/Temp/s26-*`、本番の data の写しを含む）も残してある（消してよい）
