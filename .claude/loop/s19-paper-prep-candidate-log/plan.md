---
task: s19-paper-prep-candidate-log
status: approved
revision: 2
---

> 2026-12-23 revision 2：review-plan-1（REVISE、BLOCKER 1・MINOR 3）を反映。A15（report.md の「spec との差」）と §9（事後の作業）を追加、A14 の確かめ方を具体化、行番号を修正、検証コマンドの basetemp を明記。 review-plan-2 で APPROVE（指摘なし）。
>
> 訂正（2026-12-23、review-code-all-1 の MAJOR）：§4-1 の「賭け金の上限（資金の 2%・残りの月予算）で見送った」は不正確。100 円未満の主な原因はケリー額そのものが 100 円未満の候補で、資金が満額でも起きる。資金の 2% は資金が 5,000 円を割ったときに効く。残りの月予算は原因にならない（100 円未満なら先に月予算切れ）。設計と実装は変わらない。正しい説明は report.md の要判断 1。

# plan — 上限（月予算・日次損切り）と 100 円未満で見送った行にも候補艇・p*・EV・オッズを bets_log に記録する

## 1. 背景と偵察の結果（plan の前提）

- **利用者の決定（2026-12-15、ROADMAP s11 節 要判断 4）**：日次損切り・月上限で見送った行にも候補の p*・EV・艇を記録する実装を、ペーパートレード開始前に追加する。ゲート 2 の基準 1（締切 5 分前オッズで EV ≥ 1.10 だった買い目のうち、確定オッズでも EV ≥ 1.0 を保つ割合）の分母と、基準 3（1 日あたりの件数）の件数を取るため。後から再計算するには保存ページ・`prepared.json`・当時のモデルが要り、月 1 回の再学習で `models/` を上書きすると再現できない。2026-12-22 に利用者が本タスク（準備①）の開始を決定（`brief.md`）
- **spec の該当箇所（原文、`docs/spec.md`）**：
  - データ仕様の表（`:82`）：`| bets_log | race_id, boat | p_model, p_final, odds_at_bet, ev, stake, placed（実際に投票したか）, finish, payout_yen | システム出力＋本人の記録 |`
  - 買い目（`:152`）：「最小単位｜100円単位で切り捨て、100円未満なら見送り」、（`:153`）「日次の損切り｜当日の損失が月予算の10%に達したら停止」
  - ゲート 2（`:189-194`）：「1. 締切5分前オッズでEV ≥ 1.10だった買い目のうち、確定オッズで計算し直してもEV ≥ 1.0を保つものが80%以上」「3. 1日あたりの買い目の件数が、テスト期間の平均の±30%以内」
- **spec と実装の既知の差（ROADMAP s11 節 要判断 5、未決）**：spec は bets_log のキーを `race_id, boat` とするが、実装は「1 レース 1 行、見送りは boat が null」（キーは `race_id` だけ、`boatev/betslog.py:137-140`）
- **現状のコード（確認済み）**：
  - `betting.decide_bet`（`boatev/betting.py:522-608`）は、`_extract_valid_runners`（入力の検査）の後、日次損切り（`:543-549`）→ 月予算切れ（`:551-558`）を**選別の前に**返す。このとき `BetDecision` の p_star・odds・ev・kelly_f は None。選別（`_select_from_valid_runners`、`:568`）の後の 100 円未満（`:587-597`）は p_star・odds・ev・kelly_f を持つが、boat は None
  - `betting.select_candidate`（`:421-432`）は `decide_bet` と同じ `_extract_valid_runners` → `_select_from_valid_runners` で候補（`CandidateBet`：boat・p_star・odds・ev）か None を返す公開関数。`betting.kelly_fraction`（`:332-334`）は `compute_stake_yen` が `kelly_f` に返す値と同じ `float(_kelly_fraction_decimal(p, o, k))`
  - `today._decide_and_record`（`boatev/today.py:1306-1433`）：bets_log のロックの中で `budget_state` → `decide_bet(boats, [_opt_float(v) for v in ps], odds, mask=mask)` → `apply_bet`（上限の検査）→ `_race_log_row` → `upsert_decision` → odds_t5・bets_log を `write_day`。表示は記録の後に「買い：…」か「見送り（理由）」と予算の行。`--record` の案内は買いのときだけ
  - `today._race_log_row`（`:996-1044`）：見送りは `boat=None`・`stake=0`・`p_model`・`q_market` は None。`p_final`・`odds_at_bet`・`ev`・`kelly_f` は `decision` の値（100 円未満だけ値が入る）
  - `betslog.SCHEMAS["bets_log"]`（`boatev/betslog.py:87-133`）、`_read_file`（`:183-196`）はスキーマの列が 1 つでも無いと `BetsLogError`。`_check_rows`・`_check_log_row`（`:232-310`）は書き込みの前だけの検査で、「買いは stake ≥ 1・boat 1〜6、見送りは stake 0・boat null」を強制。整数の列（`pa.types.is_integer`）は整数だけ許す
  - 下流：`budget_state`・`month_status`（`:478-569`）は decision・stake・payout_yen・placed だけを読み、boat・p_final などを見ない。`settle_rows`（`:663-736`）は見送りの行をそのまま返す。`summarize_day`（`:794-872`）の EV 保持割合・オッズの差は買いの行だけ。`run_record`（`today.py:766-887`）は見送りの行に 0 円より大きい額を拒否。`_decision_line`（`:692-712`）は見送りを「見送り（理由）」と出す
  - backtest は `betting.select_candidate`・`compute_stake_yen` を直接呼び（`boatev/backtest.py:950`）、bets_log を読まない
- **データの状態**：この実行PCに `data/today/` は無い（bets_log はまだ 1 行も無い）。開発PC・テストの一時ディレクトリにある旧形式のファイルとの互換は、テストで確かめる
- **テストの道具（確認済み）**：`tests/today_helpers.py:150-212` `log_row`（全列の dict を明示で作り、未知の列は KeyError）・`write_log`。`tests/test_today.py` の `rw`（`:1104`）・`run_race`（`:1111`）・`prob_spy`（`:1147`）・`expected_race`（`:1188-1230`、公開関数を直接呼んで p・q・p*・`decide_bet` の判定を作る比較の相手）・`FIX_ODDS`/`ALL_EVEN`（`:1085-1086`）・既存の上限のテスト `test_race_respects_monthly_cap`（`:1511`）・`test_race_respects_daily_stop_loss`（`:1527`）・settle の `settle_log`（`:1911`）・`settle`・`no_download`・`no_page_fetch`
- **開始時の検証ゲート**：HEAD `0cc6736`。ruff 2 本 exit 0、pytest **1,302 passed / 1 skipped**（88 秒）

## 2. 設計

### 2-1. 列と意味

bets_log に列 **`candidate_boat`（int32、null 可）** を `boat` の直後に足す。

- 意味：**見送りの行で、選別の条件（EV・最低勝率・オッズ上限）を満たした候補艇**。候補があったのに見送った理由が `below_min_unit`・`daily_stop_loss`・`monthly_budget_exhausted` のどれかのとき値が入る（`betslog.CANDIDATE_SKIP_REASONS`）
- **買いの行は null**（買った艇は従来どおり `boat`）。**`boat` の意味は変えない**（買った艇。見送りは null のまま）
- 候補のある見送りの行では、`p_final`（p*）・`odds_at_bet`（判定に使った T-5 オッズ）・`ev`・`kelly_f`・`p_model`・`q_market` が**候補艇の値**になる。`stake` は 0 のまま、`decision` は `skip` のまま
- 候補の無い見送り（`no_valid_runners`・`no_qualifying_candidate`、および上限で止まったが候補も無かったレース）は従来どおり candidate_boat・p_final・odds_at_bet・ev・kelly_f・p_model・q_market がすべて null
- 「そのレースに候補があったか・その艇」の読み方を `betslog.candidate_boat_of(row) -> int | None` にまとめる：買いは `boat`、見送りは `candidate_boat`（キーが無い旧形式の行は None）。ゲート 2 の基準 1 の分母は「`candidate_boat_of(row)` が null でない行」になる（s19 以降の行。旧形式の 100 円未満の行は p_final などがあっても艇が無いので数えられない）

### 2-2. today での記録（`boatev/today.py`）

`_decide_and_record` で、`decide_bet` に渡す p* のリスト `ps_list = [_opt_float(v) for v in ps]` を変数に置き、`decide_bet` → `apply_bet` の後（ロックの中・書き込みの前）に新しい関数 `_skip_candidate(decision, boats, ps_list, odds, mask, rules) -> betting.CandidateBet | None` で候補を求めて `_race_log_row(..., candidate=...)` に渡す。

- `_skip_candidate`：買いの行、または理由が `CANDIDATE_SKIP_REASONS` に無い見送りは None。3 つの理由のときは `betting.select_candidate(boats, ps_list, odds, rules, mask=mask)`（`decide_bet` と同じ入力・同じ選別の関数）を返す。`below_min_unit` では、候補が None か、候補の (p_star, odds, ev) が `decision` の (p_star, odds, ev) と一致しなければ `ValueError`（`_decide_and_record` の既存の `except ValueError` で「判定を作れない（記録していない）」・終了 1。書き込む前）
- `_race_log_row`：買いの行は従来どおり（candidate_boat は null）。候補のある見送りは `candidate_boat=cand.boat`、`p_model`・`q_market` は候補艇の p・q、`p_final=cand.p_star`・`odds_at_bet=cand.odds`・`ev=cand.ev`。`kelly_f` は `below_min_unit` なら従来どおり `decision.kelly_f`、上限の 2 つは `betting.kelly_fraction(cand.p_star, cand.odds, rules.kelly)`（`decide_bet` が上限の前に返すので計算されていない。式は `compute_stake_yen` の `kelly_f` と同じ）。候補の無い見送りは従来どおり
- **`decision` 自体は変えない**：`apply_bet` に渡す判定・`stake`・`skip_reason`・`bankroll_yen`・`upsert_decision` は従来どおり。予算の状態（`budget_state`）は candidate の列を読まないので変わらない
- **表示は変えない**：`--race` は「見送り（理由）」のまま。候補艇を「買い」や推奨として表示せず、`--record` の案内も出さない（CLAUDE.md「月の賭け金上限 10,000 円を超える買い目を出さない」。各艇の p・q・p*・オッズ・EV の表は従来から全艇を出している）。`--status` の `_decision_line` も変えない
- `betting.py`・`backtest.py` は変えない（ゲート 1 の経路と `decide_bet` の返り値に触れない）

### 2-3. 旧形式の読み込みと書き込み（`boatev/betslog.py`）

- `_ADDED_COLUMNS: dict[str, tuple[str, ...]] = {"bets_log": ("candidate_boat",), "odds_t5": ()}`（後から足した列。旧形式のファイルに無くてもよい）
- `_read_file`：スキーマの列のうち `_ADDED_COLUMNS[table]` に無いものが欠けていれば従来どおり `BetsLogError`。`_ADDED_COLUMNS` の列が欠けていれば、スキーマの型の null の列で補ってから `select`・`cast` する（読んだ行は `candidate_boat=None`）
- 書き込み（`write_day`）は常に今のスキーマ（全列）で書く。旧形式の日のファイルは、その日を書き直したとき（`--race`・`--record`・`--settle`）に candidate_boat が null の列つきの今の形式になる。ほかの列の値は変えない
- `_check_rows` は行の dict に candidate_boat のキーが無くても従来どおり null として扱う（`{c: r.get(c) for c in names}`、既存の動き）

### 2-4. 書き込みの検査（`betslog._check_log_row`）

追加する検査（違えば `BetsLogError`、ファイルは変えない）：

1. `candidate_boat` が null でなければ 1〜6（整数でない値は既存の整数の列の検査で止まる）
2. 買いの行は `candidate_boat` が null
3. 見送りの行で `candidate_boat` が null でなければ、`skip_reason` が `CANDIDATE_SKIP_REASONS` のどれかで、`p_final`・`odds_at_bet`・`ev` がすべて null でない

見送りの行で candidate_boat が null の場合は従来どおり（p_final などの有無は問わない。s11 からの 100 円未満の行がこの形）。

### 2-5. spec の文言

`docs/spec.md` データ仕様の表（`:82`）の下の箇条（`:84-86`）の最後に 1 つ足す（キー・1 レース 1 行の差には触れない。それは s11 要判断 5 で利用者が決める）：

> - bets\_logには見送ったレースの判定も残す。日次の損切り・月予算の上限・100円未満で見送ったレースでも、選別の条件（EV・最低勝率・オッズ上限）を満たした候補艇と、そのp\*・EV・判定に使ったオッズを記録する（賭け金は0のままで、買い目としては表示しない。ゲート2の基準1の分母と基準3の件数を後から数えるため。2026-12-15 決定）

## 3. 受入基準（受入テスト）

| # | 基準 | 担保するテスト | work-item |
|---|---|---|---|
| A1 | 月予算切れで見送った行に、候補艇・p*・EV・判定に使ったオッズ（と p_model・q_market・kelly_f）が記録される。値は、同じ入力で上限の無い状態の `decide_bet` が選ぶ艇・値と一致する。行は decision=skip・skip_reason=monthly_budget_exhausted・stake 0・boat null のまま | 新規 `tests/test_today.py::test_race_monthly_cap_records_candidate`（既存の上限の前提：前の日の 1,000 円 × 10 行。比較の相手は `expected_race(rw, FIX_ODDS, [])` の `dec`（買い）と p・q：`candidate_boat == dec.boat`、`p_final == dec.p_star`、`odds_at_bet == dec.odds == FIX_ODDS[dec.boat]`、`ev == dec.ev`、`kelly_f == dec.kelly_f`、`p_model`・`q_market` は `exp["p"][i]`・`exp["q"][i]`。`candidate_boat_of(row) == dec.boat`） | W2 |
| A2 | 日次損切りで見送った行も A1 と同じ | 新規 `tests/test_today.py::test_race_daily_stop_records_candidate`（既存の前提：当日の未精算 600＋400 円。比較の相手は A1 と同じ） | W2 |
| A3 | 上限で止まっても候補の無いレースは、従来どおり候補の列がすべて null | 新規 `tests/test_today.py::test_race_capped_without_candidate_keeps_nulls`（月予算切れ・日次損切りの 2 通りを parametrize、オッズ `ALL_EVEN`：skip_reason は上限の理由、candidate_boat・p_final・odds_at_bet・ev・kelly_f・p_model・q_market が None、`candidate_boat_of(row) is None`） | W2 |
| A4 | 100 円未満で見送った行にも候補艇が記録される（p_final・odds_at_bet・ev・kelly_f は従来の値のまま、p_model・q_market も入る） | 新規 `tests/test_today.py::test_race_below_min_unit_records_candidate_boat`（`dataclasses.replace(rw, monthly_yen=4000)` で資金 4,000 円 → 1 点上限 80 円 → below_min_unit。`expected_race(cfg4000, FIX_ODDS, [])` の判定が below_min_unit であることを先に確かめ、`p_final`・`odds_at_bet`・`ev`・`kelly_f` がその判定の値と一致、`candidate_boat` は既定設定の `expected_race(rw, FIX_ODDS, [])` の買いの艇と一致、`p_model`・`q_market` はその艇の p・q） | W2 |
| A5 | 上限で見送った候補は表示で買い目にならない（「見送り（理由）」のまま、「買い：」も `--record` の案内も出ない）。予算の表示は従来どおり | A1・A2 のテストの中で `"見送り（monthly_budget_exhausted）"`／`"見送り（daily_stop_loss）"` があり、`"買い："` と `"--record 04 3"` が無いことを確かめる。既存の `"推奨累計 10,000 円"`・`"残り 0 円"`・`"停止中（日次損切り）"` の検査も残す | W2 |
| A6 | 買いの行・候補の無い見送りの行は従来どおり（買いは candidate_boat null で他の列は不変） | 既存 `test_race_computes_pstar_ev_stake_like_backtest` に `row["candidate_boat"] is None`・`candidate_boat_of(row) == dec.boat` を追加。既存 `test_race_skip_prints_miokuri_and_logs` に `candidate_boat`・`p_final`・`odds_at_bet`・`ev`・`kelly_f` が None を追加 | W2 |
| A7 | 候補と判定が食い違えば（100 円未満で候補が無い・値が違う）記録しない | 新規 `tests/test_today.py::test_race_below_min_unit_candidate_mismatch_not_recorded`（monkeypatch で `betting.select_candidate` が None を返す／別の値を返す 2 通り：終了 1、「判定を作れない」、bets_log・odds_t5 のファイルが無い） | W2 |
| A8 | 旧形式（candidate_boat 列の無い）bets_log のファイルを読める。読んだ行は candidate_boat=None で他の値は不変。書き直すと今のスキーマになり、他の値は変わらない。candidate_boat 以外の列が欠けたファイルは従来どおり BetsLogError。odds_t5 は従来どおり全列必須 | 新規 `tests/test_betslog.py::test_read_old_format_without_candidate_boat`（`pq.write_table` で candidate_boat を除いたスキーマのファイルを作る：買い・旧形式の 100 円未満（p_final などあり・艇なし）・候補なしの見送りの 3 行 → `read_day` の値、`write_day` で書き戻した後の `pq.read_schema` が SCHEMAS と一致し値が同じ、旧形式と今の形式の日が混ざった `read_all`）、新規 `test_read_rejects_missing_other_columns`（bets_log から `stake` を除いたファイル・odds_t5 から `odds` を除いたファイルは BetsLogError） | W1 |
| A9 | 旧形式の日のファイルに対して `--race`・`--record`・`--settle` が従来どおり動き、旧形式の行の値を壊さない | 新規 `tests/test_today.py::test_race_on_old_format_day_keeps_old_rows`（同じ日の別レースの旧形式の行 → `run_race` 後もその行の値が同じで candidate_boat None、新しい行が足され、ファイルは今のスキーマ）、`test_record_on_old_format_day`（旧形式の買いの行に `run_record` で 300 円 → placed 等が書かれ他の値は不変）、`test_settle_on_old_format_day_matches_new_format`（`settle_log` と同じ行を旧形式で書いた世界と今の形式で書いた世界で `run_settle` → 終了コード・出力・精算後の行（candidate_boat を除く）が一致） | W2 |
| A10 | 書き込みの検査：candidate_boat は 1〜6、買いの行は null、見送りで値があるなら理由が 3 つのどれかで p_final・odds_at_bet・ev がある。違えばファイルを変えない | 新規 `tests/test_betslog.py::test_write_validates_candidate_boat`（受け入れ：3 つの理由それぞれの候補つき見送り。拒否：candidate_boat 0・7・2.0（float）、買いの行に candidate_boat（boat と同じ値でも）、見送りで理由が no_qualifying_candidate・no_valid_runners・None、p_final・odds_at_bet・ev のどれかが None。拒否のたびに既存のファイルのバイトが変わらない） | W1 |
| A11 | 予算の状態・日次の集計・精算は candidate の列に影響されない | 新規 `tests/test_betslog.py::test_candidate_fields_do_not_change_budget_or_settle`（候補つき見送りを含む 1 か月分の行と、同じ行の候補の列（candidate_boat・p_final・odds_at_bet・ev・kelly_f・p_model・q_market）を null にした行で、`budget_state`・`month_status`・`summarize_day` が等しい。`settle_rows` は候補つき見送りの行をそのまま返す（final_odds も null のまま）） | W1 |
| A12 | `candidate_boat_of` の読み方 | 新規 `tests/test_betslog.py::test_candidate_boat_of`（買い → boat、候補つき見送り → candidate_boat、候補なし見送り → None、キーの無い旧形式の dict → 買いは boat・見送りは None） | W1 |
| A13 | 既存テスト全通過、ruff 2 本緑 | 検証ゲート（`state.md`） | W1・W2 |
| A14 | spec の文言（§2-5）が入り、spec の他の箇所は変わらない | `git diff --numstat docs/spec.md` が「1 行追加・0 行削除」で、足した行が §2-5 の文と一致すること（コード評価で確かめる） | W2 |
| A15 | report.md に節「spec との差」があり、本変更で spec と実装の差がどうなったかを書く：(1) キー `race_id, boat` と 1 レース 1 行・見送りは boat null の差は変わらず残る（s11 要判断 5 は未決のまま）(2) 列 `candidate_boat` が増え、spec の列の表には無い (3) `boat` の意味は変えていない (4) spec に足した箇条（§2-5）とその理由 | 全体差分の評価で report.md を読み、(1)〜(4) がそろい、実装（`betslog.SCHEMAS`・`_check_log_row`）と食い違わないことを確かめる | §9（本体） |

## 4. 仮決めした解釈

1. **100 円未満（below_min_unit）も対象に含める**。brief の対象は月予算切れ・日次損切りだが、100 円未満も「選別を通った候補を賭け金の上限（資金の 2%・残りの月予算）で見送った」行で、ゲート 2 の基準 1 の分母（T-5 で EV ≥ 1.10 だった候補）に入る。s11 から p*・EV・オッズは記録されていて艇だけが無いので、艇を足すだけ。外れた場合（利用者が 100 円未満を対象外と考えていた）の影響：100 円未満の行の candidate_boat・p_model・q_market を null に戻すだけで、他は変わらない
2. **候補艇は新しい列 `candidate_boat` に入れ、`boat` の意味（買った艇、見送りは null）は変えない**。`boat` に入れる案は「見送りは boat が null」という s11 からの不変条件（書き込みの検査・spec との差の説明）と、boat を「買った艇」として読む人・コードの前提を変えるので採らない。spec との差（キー・1 レース 1 行）はそのまま残り、列が 1 つ増える（report.md に書く）
3. **買いの行の candidate_boat は null**（買った艇は boat）。買いの行に boat と同じ値を入れる案は、旧形式の買いの行（null）と新しい行の意味が揃わず、検査に「旧形式なら null も可」の例外が要るので採らない。読み方は `candidate_boat_of` にまとめる
4. **settle と日次の集計は変えない**。settle は見送りの行の `final_odds` を書かず、`summarize_day` の「確定オッズで EV ≥ 1.0 を保つ割合」は買いの行だけのまま。基準 1 の集計（候補つき見送りを分母に入れ、確定オッズは `data/processed/odds_win/<日>.parquet` の final と突き合わせる）はゲート 2 の評価を作るときの別タスク。外れた場合の影響：settle で候補つき見送りの行にも final_odds を書く変更が後で要る（今回の列の形は変えずに足せる）
5. **上限で見送った行の kelly_f は `betting.kelly_fraction` で計算して入れる**（100 円未満の行と同じ列の意味を揃える。賭け金の計算には使わない）
6. **候補は表示しない**。上限を超える買い目を出さない規約のため、「見送り（理由）」の表示は変えない
7. **旧形式のファイルは読むときに null で補い、書き直すときに今の形式になる**（その日を書き直したときだけ。一括の変換はしない）

## 5. 制約

- CLAUDE.md：テストはネットワークに出ない（HTTP はモック）。pickle を使わない。パスは pathlib。自動投票しない。月 1 万円上限を超える買い目を出さない。テスト期間のデータでバックテストしない
- brief・利用者の指示：ゲート 1 を再実行しない、`reports/gate1_judgment.json` を変えない。閾値・モデルを変えない。today の実データ実行・取得コマンドをしない。準備②（T-5 の 0.0 対応）以降に手を付けない
- 既存の判断（ROADMAP s11 節）：bets_log は取り直せない記録で、書き込みは検証 → 一時ファイル → fsync → `os.replace`、排他は `bets_log.lock`。予算の状態は当月の行から作り、過去の行を今のルールで検証し直さない。投票済み（placed=True）の行は判定をやり直さない
- `betting.py`・`backtest.py` を変えない（ゲート 1 の判定の経路）
- 検証ゲート（各 work-item・全体で同じ）：
  ```
  .venv/Scripts/python.exe -m ruff check .
  .venv/Scripts/python.exe -m ruff format --check .
  .venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s19
  ```

## 6. work-item

### W1 betslog：candidate_boat 列・旧形式の読み込み・書き込みの検査・読み方

- 変更：`boatev/betslog.py`（`SCHEMAS["bets_log"]` に `("candidate_boat", _I32)` を `boat` の直後に追加、`CANDIDATE_SKIP_REASONS`、`_ADDED_COLUMNS` と `_read_file` の補い、`_check_log_row` の検査 §2-4、`candidate_boat_of`、モジュール docstring・`write_day` docstring の更新）。`tests/today_helpers.py` の `log_row` に `"candidate_boat": None` を足す（読み戻した行との `==` 比較が今の全列になるため。既定は null で既存のテストの意味は変わらない）。`tests/test_betslog.py` に A8・A10・A11・A12 のテスト
- 満たす受入基準：A8・A10・A11・A12・A13
- 壊しうる既存挙動：bets_log の読み書き（`test_write_read_roundtrip_and_schema` の `back == rows`・スキーマの一致）、書き込みの検査（既存の拒否のテスト）、`log_row` を使う全テスト
- 検証：検証ゲート全体

### W2 today：上限・100 円未満で見送った行に候補を記録・spec の注記

- 変更：`boatev/today.py`（`_decide_and_record` の `ps_list`・`_skip_candidate` の呼び出し、`_skip_candidate` 新設、`_race_log_row` に `candidate` 引数、docstring）。`docs/spec.md`（§2-5 の 1 行）。`tests/test_today.py` に A1〜A7・A9 のテスト（旧形式のファイルを書く小さな補助は `tests/test_today.py` か `tests/today_helpers.py` に置く）
- 満たす受入基準：A1〜A7・A9・A13・A14
- 壊しうる既存挙動：`--race` の記録と表示（既存の上限・見送り・買いのテスト）、`--record`・`--settle`（旧形式のファイル）
- 検証：検証ゲート全体

## 7. スキーマ変更・マイグレーション・ロールバック

- 変更：bets_log に null 可の列 `candidate_boat`（int32）を足すだけ。既存の列の名前・型・意味は変えない
- マイグレーション：一括の変換はしない。読むときに欠けた列を null で補い（§2-3）、その日を書き直したときに今の形式で書く。値は変えないので冪等
- ロールバック：コードを戻すと、新しい形式のファイルは `_read_file` の `select(schema.names)` で candidate_boat を読まずに今までどおり読める（余分な列は無視される）。書き直すと candidate_boat の値は落ちる（記録した候補は失われるが、他の列は残る）
- 実データ：この実行PCには bets_log がまだ無い（`data/today/` が無い）

## 8. やらないこと

- `betting.py`・`backtest.py`・`config.*`・`models/`・`reports/` の変更。ゲート 1 の再実行、テスト期間の評価
- settle で見送りの行に final_odds を書くこと、`summarize_day` や `--settle` の表示に候補つき見送りの集計を足すこと（仮決め 4。ゲート 2 の評価の集計は別タスク）
- 候補を `--race`・`--status` に表示すること
- 旧形式のファイルの一括変換
- spec のキー（`race_id, boat`）と 1 レース 1 行の差の解消（s11 要判断 5、利用者が決める）
- today の実データ実行・取得コマンド、準備②（T-5 の 0.0 対応）以降
- main へのマージ

## 9. 事後の作業（本体、W1・W2 と全体差分の評価の後）

1. 全体のテスト（検証ゲート）を 1 回、全体差分の評価を 1 周（結合レベルの問題と A15 の report.md を見る）
2. 保護するファイルの sha256 が開始時と同じことを確かめる（`reports/gate1_judgment.json`・`models/` の 3 ファイル・`config.yaml`。値は `state.md`）
3. `report.md`（A15 の節「spec との差」を含む、要判断 / 変更 / 発見）・`vault-notes.md`（ADR・Gotcha・session の下書き）をタスクフォルダに書く
4. `.claude/loop/ROADMAP.md` に s19 節を足し、フェーズ表の today の行と「ループ外」のペーパートレードの項を更新する
5. `feature/boatev` にコミットして push（コード・テスト・spec・記録類）。main にはマージしない
