# s19-paper-prep-candidate-log 報告（ペーパートレード準備①：上限で見送った行への候補記録）

- 日付：2026-12-23（実行PC DESKTOP-76T1CQK、ブランチ `feature/boatev`、開始 HEAD `0cc6736`）
- 作業記録：`brief.md`・`plan.md`（revision 2、approved）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1〜3.md`・`state.md`・`vault-notes.md`

## 要判断

止めるものは無い。次の 3 点は、ペーパートレードの開始（準備②・③の後）までに確かめてほしい点。

1. **100 円未満（`below_min_unit`）も候補艇を記録する対象に入れた（仮決め）**。
   - brief の対象は月予算切れ・日次損切りの 2 つ。
   - 100 円未満も、選別（EV ≥ 1.10・p\* ≥ 0.05・オッズ ≤ 50）を通った候補を、賭け金の計算で見送った行になる。ゲート 2 の基準 1 の分母（T-5 で EV ≥ 1.10 だった候補）に入りうるので含めた。
   - **起きる場面**：賭け金はケリー額・資金の 2%・1 点上限 1,000 円・残りの月予算のうち最も小さい値を 100 円単位で切り捨てたもの（`betting.compute_stake_yen`）。
     - 主な原因は、ケリー額そのものが 100 円未満の候補。資金が満額の 10,000 円でも起きる。EV がしきい値に近く、オッズが高い候補で起きやすい。例：p\* 0.22・オッズ 5.0（EV 1.10）はケリー額 62.5 円で 0 円になる（本体が `compute_stake_yen` で確かめた）。
     - 資金が 5,000 円を割ると、資金の 2% が 100 円未満になるので、候補はすべてこの理由で見送りになる。
     - 残りの月予算は原因にならない。100 円未満なら先に月予算切れになり、100 円以上なら切り捨てても 100 円が残る。
   - **件数の目安（valid のバックテスト、s16 の記録 `reports/valid_20261222_170007`）**：今の運用に近い条件（初期資金 10,000 円・月 1 万円上限・日次損切りあり）の上限ありの実行で、100 円未満 52 件に対して賭けた行 293 件（返還 1 件を含む。`summary.csv` の `bet_count` 292 は返還を除いた数）。賭け金の計算まで進んだ候補（52＋293＝345 件）の約 15%。ただしこの実行は資金を期間を通して持ち越すので、資金は 9,660〜70,060 円（賭けた後の中央値 36,370 円）に増えている。today は毎月 10,000 円から始める（s11 要判断 2）のでケリー額が小さく、100 円未満はこれより多くなりうる（確かめていない）。上限なしの実行は資金が複利で増える（74 件目で 20,000 円を超える）ので、100 円未満は少ない。初期資金 10,000 円で 86 件（賭けた行 17,683 件の約 0.5%）、50,000 円で 0 件。これは資金が増えると減ることを示すだけで、運用での頻度の目安にはならない
   - **バックテストとの関係**：基準 3 の比べる相手（2026-12-15 決定）は、上限ありのシミュレーション（`backtest._simulate_budget_strategy`、`decide_bet` を呼ぶ）。これも 100 円未満の候補を買い目に数えず見送りにする。today も `decision=skip`・`stake=0` のままなので、100 円未満の扱いは揃っている（日次損切りの扱いの違い（today は未精算を損失とみなす）は s11 要判断 3 のとおり残る）。基準 1 の分母にこの行を入れるかどうかは、集計のときに `skip_reason` で選べる
   - s11 から p\*・EV・オッズは記録されていて、艇だけが無かった。今回は艇と p・q を足しただけ。
   - 外すなら、`_skip_candidate` の対象から 100 円未満を除くだけで済む（他は変わらない）。
   - 本体の推奨：このまま記録する。valid の上限ありの実行では、賭け金の計算まで進んだ候補の約 15% がこの理由で見送りになった。資金を毎月 10,000 円に戻す today では、これより多くなりうる。基準 1 の分母に入れるかで数が変わるので、記録しておいて集計のときに選べるようにする。記録しないと、後から作れない
2. **ゲート 2 の基準 1 の集計はまだ無い（記録だけ）**。
   - `--settle` は見送りの行の確定オッズ（`final_odds`）を書かない。日次の集計（「確定オッズで EV ≥ 1.0 を保つ割合」）も、従来どおり買いの行だけで数える。
   - 候補つきの見送りを分母に入れた集計は、2 か月後のゲート 2 の評価を作るときに別タスクで足す。そのときは `betslog.candidate_boat_of(row)` で候補艇を引き、`data/processed/odds_win/<日>.parquet` の final と突き合わせる。
   - 記録に要る値（候補艇・p\*・T-5 オッズ）は今回から bets_log に残る。確定オッズは、s11 の手順 6（`boatev odds` → `pageparse`）で日ごとに取り込んでおけば、後から突き合わせられる。
   - 本体の推奨：ペーパートレード中に s11 手順 6 で確定オッズを取り込み続ける。集計は評価のときに作る。
3. **spec のキー（`race_id, boat`）と実装（1 レース 1 行、見送りは boat が null）の差は、決まらないまま残っている**（s11 要判断 5）。
   - 今回の変更で差は広がっていない。詳しくは下の「spec との差」。
   - 本体の推奨：spec のデータ仕様の表のキーを「race\_id（1 レース 1 行。見送りは boat が null）」に直す。列名（`candidate_boat`）は実装の細部なので、表には入れない（下の「spec との差」の理由と同じ）。ただし決めるのは利用者。

## spec との差（本変更でどうなったか）

| 項目 | 変更前（s11〜s18） | 変更後（s19） |
|---|---|---|
| (1) キーと行の単位 | spec は `race_id, boat`。実装は 1 レース 1 行で、キーは `race_id` だけ。見送りの行は `boat` が null | **変わらない**。1 レース 1 行・キー `race_id`・見送りは `boat` が null のまま。s11 要判断 5 は未決のまま |
| (2) 列 | spec の主な列（`p_model, p_final, odds_at_bet, ev, stake, placed, finish, payout_yen`）はすべて実装にある。実装にはこのほかの列もある | **列 `candidate_boat`（int32、null 可）が増えた**（`boat` の直後）。spec の列の表には載せていない |
| (3) `boat` の意味 | 買った艇。見送りは null | **変わらない**。候補艇は `boat` ではなく `candidate_boat` に入れる |
| (4) spec の文言 | 見送りの行の記録について記述なし | データ仕様の箇条の最後に 1 行足した（下の引用）。キー・1 レース 1 行には触れていない |

足した箇条（`docs/spec.md:87`、`git diff --numstat` は 1 行追加・0 行削除）：

> - bets\_logには見送ったレースの判定も残す。日次の損切り・月予算の上限・100円未満で見送ったレースでも、選別の条件（EV・最低勝率・オッズ上限）を満たした候補艇と、そのp\*・EV・判定に使ったオッズを記録する（賭け金は0のままで、買い目としては表示しない。ゲート2の基準1の分母と基準3の件数を後から数えるため。2026-12-15 決定）

理由：

- 2026-12-15 の利用者の決定（記録の目的と対象）は、spec に書いておくべき運用の決まり。
- 列名（`candidate_boat`）は実装の細部なので、spec の表には入れなかった。
- キーと行の単位は、利用者が s11 要判断 5 で決める事項なので、触れなかった。

`candidate_boat` の意味（`boatev/betslog.py` の SCHEMAS と書き込みの検査 `_check_log_row`）：

- 見送りの行で、選別を通った候補艇。理由が `below_min_unit`・`daily_stop_loss`・`monthly_budget_exhausted`（`betslog.CANDIDATE_SKIP_REASONS`）のときだけ値が入る。そのとき `p_final`・`odds_at_bet`・`ev` は必ずある。
- 候補つきの見送りでは、`p_model`・`q_market`・`p_final`・`odds_at_bet`・`ev`・`kelly_f` は候補艇の値。`stake` は 0、`decision` は `skip`。
- 買いの行では常に null（買った艇は `boat`）。
- 候補の無い見送り（`no_valid_runners`・`no_qualifying_candidate`、上限で止まったが候補も無かったレース）は、従来どおり候補の列がすべて null。
- 「そのレースの候補艇」は `betslog.candidate_boat_of(row)` で読む（買いは `boat`、見送りは `candidate_boat`、旧形式の行も読める）。

## 変更

### W1 betslog（`boatev/betslog.py`・`tests/today_helpers.py`・`tests/test_betslog.py`）

- `SCHEMAS["bets_log"]` に `candidate_boat`（int32、null 可）を足した。
- `CANDIDATE_SKIP_REASONS` と `candidate_boat_of` を足した。
- **旧形式の互換**：`_ADDED_COLUMNS` に後から足した列を登録した。`_read_file` は、`candidate_boat` の無いファイルを null で補って読む。
  - それ以外の列が欠けたファイルは従来どおり `BetsLogError`。odds_t5 は全列必須のまま。
  - 書き込みは常に今のスキーマ（全列）。旧形式の日は、その日を書き直したとき（`--race`・`--record`・`--settle`）に今の形式になる。ほかの列の値は変わらない。一括の変換はしない。
- **書き込みの検査**（`_check_log_row`。違えば `BetsLogError` で、ファイルは変えない）：
  - `candidate_boat` は 1〜6。
  - 買いの行では null。
  - 見送りで値があるなら、理由が 3 つのどれかで、`p_final`・`odds_at_bet`・`ev` がある。
- テスト `log_row` に `"candidate_boat": None` を足した（読み戻した行との比較が全列になるため）。
- 新規テスト 5 本：
  - `test_read_old_format_without_candidate_boat`
  - `test_read_rejects_missing_other_columns`
  - `test_write_validates_candidate_boat`（拒否 11 通り、毎回ファイルのバイトが不変）
  - `test_candidate_fields_do_not_change_budget_or_settle`（候補の列の有無で `budget_state`・`month_status`・settle 後の `summarize_day` が同じ。settle は候補つき見送りの行を変えない）
  - `test_candidate_boat_of`

### W2 today（`boatev/today.py`・`docs/spec.md`・`tests/test_today.py`）

- `_decide_and_record`：`decide_bet` に渡す p\* のリスト（`ps_list`）を変数にした。`decide_bet` → `apply_bet`（上限の検査）の後、書き込みの前に `_skip_candidate` で候補を求め、`_race_log_row` に渡す。
- `_skip_candidate`（新設）：
  - 買い、または理由が 3 つ以外の見送りは None。
  - 3 つの理由では `betting.select_candidate` で候補を求める。`decide_bet` と同じ入力・同じ選別の関数を使う。
  - 100 円未満で候補が無い、または (p\*, オッズ, EV) が判定と違う場合は `ValueError` を出す。「判定を作れない（記録していない）」と表示して終了 1、何も書かない。
- `_race_log_row`：候補つき見送りに、候補艇・p・q・p\*・オッズ・EV・kelly\_f を入れる。kelly\_f は、100 円未満なら従来どおり判定の値。上限の 2 つでは `betting.kelly_fraction`（`compute_stake_yen` の kelly\_f と同じ式）。
- **変えていないもの**：
  - 判定（`decision`）・`apply_bet`・`stake`・`skip_reason`・`bankroll_yen`・予算の状態。
  - 表示：`--race` は「見送り（理由）」のまま。候補を「買い：」や `--record` の案内として出さない（月 1 万円上限を超える買い目を出さない）。`--status`・`--settle`・`--record` の表示も変えていない。
  - `betting.py`・`backtest.py`（ゲート 1 の経路）。
- `docs/spec.md`：上の 1 行。
- 新規テスト 10 本（parametrize を含む）：
  - 月予算切れ・日次損切りの候補の記録（`expected_race` の上限なしの `decide_bet` の艇・値と一致。表示に「買い：」・`--record` が出ない）
  - 上限で止まり候補も無いときは null（2 通り）
  - 100 円未満の候補艇
  - 候補と判定の食い違いは記録しない（2 通り）
  - 旧形式の日での `--race`・`--record`・`--settle`（settle は今の形式の世界と終了コード・出力・精算後の行が一致）
- 既存テスト 2 本に検査を足した：
  - 買いの行の `candidate_boat` が null
  - 候補の無い見送りの候補の列が null

### 記録類（本体）

- `.claude/loop/ROADMAP.md`：
  - s19 節を足した
  - フェーズ表の today の行に s19 を追記した
  - 「ループ外」のペーパートレードの項に、準備①の実施済みと準備②・③の未着手を書いた
  - 「ループ外」のゲート 1 の 3 行（判定・進むか・閾値）が実行前のままだったので、実施済み・PASS に直した（数値は brief より。判定記録の `executed_at`・`config.rules`・`judgment.passed` だけを読んで確かめた。記録は変えていない）
- タスクフォルダ：`report.md`・`vault-notes.md`（ADR 0040・Gotcha 1・session）・`state.md`、評価の記録。plan に、§4-1 の説明の訂正の注記を入れた

### 検証

- ruff check・ruff format --check：exit 0。
- pytest：**1,317 passed / 1 skipped**（開始時 1,302 passed / 1 skipped。新規 15 本。skip は既存の `tests/test_precheck.py:530`（実サンプルの LZH が無い））。
- `betting.py`・`backtest.py`・`config.example.yaml` は差分なし。
- 保護するファイルの sha256 は開始時と同じ：`reports/gate1_judgment.json`・`models/` の 3 ファイル・`config.yaml`（値は `state.md`）。
- ゲート 1 は再実行していない。`reports/gate1_judgment.json` は変えていない。テスト期間の評価・バックテスト、today の実データ実行・取得コマンドもしていない。

## 発見

- **偵察**：
  - `betting.decide_bet` は日次損切り → 月予算切れを選別の前に返す（`betting.py:543-558`）。そのため上限で見送った行は、p\*・EV・艇がすべて null だった。
  - 100 円未満は選別の後なので、p\*・EV・オッズ・kelly\_f は残っていた。ただし艇は記録されていなかった。旧形式の 100 円未満の行は、艇が分からないので基準 1 の分母に数えられない。実行PCには bets\_log がまだ無い（`data/today/` が無い）ので、実害はない。
- **仮決めした解釈**（plan §4）：
  - 100 円未満も対象に含めた（要判断 1）。
  - 候補艇は新しい列に入れ、`boat` の意味は変えない。
  - 買いの行の `candidate_boat` は null。
  - settle と日次の集計は変えない（要判断 2）。
  - 上限で見送った行の kelly\_f は `kelly_fraction` で計算する。
  - 候補は表示しない。
  - 旧形式のファイルは、読むときに補い、書き直すときに今の形式にする。
- **採らなかった案**：
  - 候補艇を `boat` に入れる案。「見送りは boat が null」という s11 からの不変条件と、boat を「買った艇」として読む前提を変えるため。
  - `decide_bet` が上限の見送りでも候補を返すように変える案。ゲート 1 の経路（backtest）に触れるため。
  - 買いの行の `candidate_boat` に boat と同じ値を入れる案。旧形式の買いの行と意味が揃わず、検査に例外が要るため。
- **評価の周回**：
  - plan 評価 2 周。R1 は BLOCKER 1：brief の受入基準「report.md に spec との差」に対応する基準が plan に無い → A15 と §9 を追加。R2 で APPROVE。
  - W1・W2 のコード評価は各 1 周で APPROVE（MINOR 各 2 は implementer が修正し、本体が再検証した）。
  - 全体差分の評価：R1 は MAJOR 1。report の要判断 1 で、100 円未満の見送りの原因を「資金の 2%・残りの月予算」と書いていた。実際の主な原因は「ケリー額そのものが 100 円未満」で、資金が満額でも起きる。残りの月予算は原因にならない（`review-code-all-1.md`）。
    - 本体が `compute_stake_yen` で再現した。valid の件数を添えて要判断 1 を書き直し、plan に訂正の注記を入れた。MINOR 2 も直した
    - R2 は MAJOR 1：R1 の直しで足した件数の目安（上限なし・初期資金 10,000 円で約 0.5%）が、資金が複利で増える実行から取られていて、今の運用（毎月 10,000 円から）と条件が違う。上限ありの実行（約 15%）に替えた。MINOR 3（買いの件数が返還を除いた数、基準 3 の根拠の経路、ROADMAP に評価の結果を先に書いた）も直した（`review-code-all-2.md`）
    - R3 で APPROVE（MINOR 1：ROADMAP の作業記録の一覧を更新、`review-code-all-3.md`）
    - コードの変更は無い（記録の誤り）
- **ruff format の対象数の増加**：`ruff format --check` の件数が 318 → 325 に増えた。増えたのはこのタスクフォルダの Markdown（plan・state・review・report）で、この版の ruff は `.md` も数える。コードの変化ではない
- **作業ツリーの改行**：implementer の編集で、`tests/test_today.py` の作業ツリーだけ改行が LF になった（他のファイルは CRLF、`core.autocrlf=true`）。コミットされる内容は同じなので直していない。
- **flag によるモデル切り替え**：なし。

## 次の手順（ペーパートレード準備の残り）

- 準備②：today の T-5 で 0.0 の艇を候補から外して判定する（s13 要判断 2 の決定どおり。未着手）。
- 準備③：today の実データのスモーク（実行PC、利用者）。
- 開始：ROADMAP s11 節「ペーパートレード（ゲート 2）の開始手順」。候補つきの見送りは bets\_log に自動で残るので、運用の手順は変わらない。
