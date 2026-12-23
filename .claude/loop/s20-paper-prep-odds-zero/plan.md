---
task: s20-paper-prep-odds-zero
status: approved
revision: 3
---

> 2026-12-23 revision 2：review-plan-1（REVISE、MAJOR 1）を反映。revision 1 の p\* の扱い（出走艇で合成し 0.0 の艇は q=0）は、`P_FLOOR` の下限で 0.0 の艇の p\* が実質 0 になり、その艇のモデルの勝率が数値のある艇に配り直される。0.0 が複数艇のレースでは EV の偽の超過が出る（実モデルで 0.0 が 4 艇のとき EV 1.19・1.42。本体も再現）。案 (D)（数値のある艇の中の配分は spec の式、数値のある艇と 0.0 の艇の間の配分はモデルの p）に替えた。0.0 の艇の q は NaN にした。§2-1・§2-2・§3（A3・A4・A4b・A7）・§4-1〜2・§9 を書き直し、0.0 のあるレースを後から分ける方法を §4-5 と §9 に足した。
>
> 2026-12-23 revision 3：review-plan-2（APPROVE、指摘なし・補足 2）を反映。§2-1 の (A) の試算に数値のある艇のオッズを明記し、review-plan-2 の条件（1:1.8・2:3.9 で A 1.11）を併記。A4・A7 の最終の p\* の観測点（`decide_bet` に渡る `p_star` の spy）を明記。設計は変えていない。

# plan — today の T-5 で単勝 0.0（票数 0）の艇を候補から外し、p は出走艇で計算して判定する

## 1. 背景と偵察の結果（plan の前提）

- **利用者の決定（2026-12-22、ROADMAP s13 節 要判断 2 の選択肢 (b)、原文）**：「0.0 の艇は買い目の候補から外し、p は出走艇（欠場を除く）で計算して判定する」。今の today は「読めない」で終了 1・記録しない。2026-12-23 に利用者が本タスク（ペーパートレード準備②）を指示（`brief.md`）
- **brief の承認済みの方針（要約ではなく条件）**：
  1. today の T-5 オッズ取得・判定経路で、単勝オッズが 0.0 の艇を候補から除外する。p は出走艇全体で計算する（0.0 艇も分母に含める）。q・p*・EV で 0.0 艇をどう扱うかは決定の趣旨に沿って設計し、根拠を report.md に書く
  2. 全艇 0.0・候補が残らない場合は、エラー終了ではなく見送りとして記録する。bets_log への記録形は s19 の候補記録と整合させる
  3. 欠場艇の扱い（odds_win が無いことで判別）は変えない。backtest 経路の 0.0 扱い（incomplete_odds でレースごと除外）も変えない
  4. テストを追加し、ruff 緑・pytest 全通過（basetemp は boatev-pytest-base-s20）
  5. ROADMAP に s20 節と s19 要判断 3 件の決定を記録し、vault-notes.md を残す。コミット・push
- **spec の該当箇所（原文、`docs/spec.md`）**：
  - `:84`「欠場艇はentriesに残す。過去データではresults.status=Kで判別し、当日（締切前）はオッズページの「欠場」表記で判別する（オッズのある艇だけを買い目の対象にする）。odds_winの行が無いのは欠場艇と単勝の票数0（オッズ表示0.0）の艇（2026-12-22 訂正）」
  - `:127-133` 段階 2：`q_i = (1/o_i) / Σ_j 1/o_j`、`p*_i = exp(α log p_i + β log q_i) / Σ_j exp(α log p_j + β log q_j)`、「欠場艇は除いて残りの艇で正規化し直す」
  - `:230`「`boatev today --race <場> <R>` で直前情報とオッズを1回ずつ取得し、勝率 p を出し直したうえで合成勝率 p*・EV・賭け金を表示する。条件を満たす艇がなければ「見送り」と出す」
- **現状のコード（確認済み）**：
  - `parse_pages.parse_odds_page(page, date, jcd, rno, *, accept_zero_votes=False)`（`boatev/parse_pages.py:215-280`）：単勝の表示がちょうど `0.0` の艇は、True なら `OddsPage.zero_votes` に入れ（`odds`・`absent` に入れない）、False なら ParseError（`:259-262`）。True でも数値のオッズが 1 艇も無い（`zero and not odds`）と ParseError（`:278-279`）。`0.0` 以外の 1.0 未満はどちらでもエラー。pageparse は True で呼ぶ（`boatev/pageparse.py:269`）
  - `today._race_locked`（`boatev/today.py:1262-1355`）：オッズページを `parse_pages.parse_odds_page(text, date, jcd, rno)`（既定の False）で読み（`:1319`）、ParseError は「読めない」で終了 1・記録しない（`:1320-1325`）。締切時オッズは終了 1（`:1326-1328`）
  - `today._decide_and_record`（`:1358-1488`）：`mask = [b in op.odds for b in boats]`・`odds = [op.odds.get(b, nan) ...]`（`:1392-1393`）。`p = fm.win_probs(table, mask)`・`q = blend.market_probs(odds, groups, mask)`・`ps = bm.predict_probs(p, q, groups, mask)`（`:1398-1400`）。ロックの中で `decide_bet(..., mask=mask)`（`:1420-1428`）→ `apply_bet` → `_skip_candidate(decision, boats, ps_list, odds, mask, rules)`（s19、`:1070-1096`）→ `_race_log_row` → odds_t5（`op.odds` の艇だけ、`:1405-1414`）と bets_log を `write_day`。表示 `_print_race_table`（`:1099-1120`。mask が False の艇は「欠場」）→「買い：…」か「見送り（理由）」→ 予算
  - `blend.market_probs`（`boatev/blend.py:100-125`）：mask の艇の odds は 1.0 以上の有限値（違えば ValueError）、mask 外は NaN。`blend_probs`（`:128-169`）：mask の艇の p・q は [0, 1] の有限値、`log(max(q, model.P_FLOOR))`（`P_FLOOR = 1e-15`、`boatev/model.py:41`）。mask が全部 False なら全部 NaN を返す
  - `model.softmax_by_race`（`boatev/model.py:87-116`）：mask の艇だけで softmax、mask 外は NaN
  - `betting.decide_bet`（`boatev/betting.py:522-608`）：`_extract_valid_runners` は mask が False か p*・odds が欠けた艇を飛ばす（`:362-373`）。日次損切り → 月予算切れ → 有効艇なしで `no_valid_runners`（`:560-566`）→ 選別。`select_candidate`（`:421-432`）も同じ `_extract_valid_runners`
  - s19 の記録形（`today._race_log_row`・`betslog._check_log_row`）：見送りは boat null・stake 0。候補（candidate_boat と候補艇の p_model・q_market・p_final・odds_at_bet・ev・kelly_f）が入るのは理由が `below_min_unit`・`daily_stop_loss`・`monthly_budget_exhausted` で候補があるときだけ。候補の無い見送りはそれらがすべて null
  - settle・集計（`betslog.summarize_day`、`:850-` 付近）は odds_t5 の行と確定オッズを (race_id, 艇) で突き合わせるだけで、行の無い艇は数えない
- **実モデルの値（`models/blend.json`、読むだけ）**：α 0.756、β 0.300。テストの合成モデルは α 0.9・β 0.2（`tests/today_helpers.py:249` 付近の `save_synth_models`）
- **s13 の集計（ROADMAP s13 節。全期間の確定オッズ）**：0.0 の艇 8,373 はすべて出走（欠場ではない）、単勝特払い 68 レースはすべて 1 着艇が 0.0、0.0 のあるレースは約 5.5%（最大 5 艇）、数値のオッズが 1 艇も無いページは 0
- **テストの道具（確認済み）**：`tests/today_helpers.py:301-320` `odds_page(odds=...)`（値 None は「欠場」、`0.0` は `f"{v:.1f}"` で `0.0` の表示になる）・`PageSession(odds=...)`。`tests/test_today.py` の `rw`（`:1104`）・`run_race`（`:1112`）・`prob_spy`（`:1147`、win_probs の table・mask・p と predict_probs の q・ps を残す）・`expected_race`（`:1189-1231`、公開関数を直接呼ぶ比較の相手。今は mask = オッズのある艇）・`FIX_ODDS`/`ALL_EVEN`（`:1086-1087`）・`CAP_PRIOR`（`:1545`）・`assert_candidate_row_matches_uncapped`（`:1558`）・`no_log`（`:1183`）・`test_race_parse_error`（`:1806-1817`、`_zero_odds` が今は終了 1 を固定）・`test_race_absent_boat_masked`（`:1496`）。`tests/test_parse_pages.py:338-377`（0.0 の受け・既定の拒否・全艇 0.0 のエラー）、`tests/test_pageparse.py:202`（`test_zero_votes_only_page_is_day_error`）
- **開始時の検証ゲート**：HEAD `a17389a`。ruff 2 本 exit 0、pytest **1,317 passed / 1 skipped**（93 秒）

## 2. 設計

### 2-1. 艇の 3 区分（today の T-5 だけ）

オッズページの単勝の表示で、出走表の各艇を 3 つに分ける（parser が 1〜6 号艇を 1 行ずつ、どれか 1 つに入れることを既に保証している）。

| 区分 | オッズページの表示 | p（段階 1） | q（市場） | p*（合成） | EV | 買い目の候補 | odds_t5 の行 |
|---|---|---|---|---|---|---|---|
| 数値のある艇（priced） | 1.0 以上の数値 | 計算（出走艇で softmax） | `(1/o_i)/Σ_priced 1/o_j` | `c_i × (1 − Z)`（下の式） | `p* × o` | 対象 | 作る（従来どおり） |
| 票数 0 の艇（zero） | `0.0` | 計算（出走艇で softmax、分母に入る） | **無し**（NaN、表示は「-」） | **p のまま**（`p*_i = p_i`） | **無し**（NaN、表示は「-」） | **外す** | 作らない（pageparse の odds_win と同じ） |
| 欠場艇（absent） | `欠場` | NaN（従来どおり） | NaN | NaN | NaN | 外す | 作らない（従来どおり） |

- **出走艇（running）= priced ∪ zero**。p は出走艇で softmax（`fm.win_probs(table, running)`）。決定「p は出走艇（欠場を除く）で計算」をそのまま実装する
- **q**：`blend.market_probs(odds, groups, priced)`（priced だけで正規化。zero と absent は NaN）。0.0 の艇には q を作らない（spec の式の `1/o_i` は o=0.0 では定義できない）
- **p\***：0.0 の艇の p の合計を `Z = Σ_zero p_i`（0.0 の艇が無ければ 0）として、
  - 数値のある艇：`c = bm.predict_probs(p, q, groups, priced)`（spec の Benter の式を priced だけで使う。softmax なので、priced の p の和が 1 でなくても、priced の中で正規化し直した p で合成したのと同じ）、`p*_i = c_i × (1 − Z)`
  - 0.0 の艇：`p*_i = p_i`
  - 欠場艇：NaN（従来どおり）
  - 出走艇の p\* の和は `(1 − Z) + Z = 1`。確率の分解で言えば「1 着が数値のある艇の中から出る確率（1 − Z）はモデルの p、その中でどの艇かは spec の合成（モデルと市場）」
  - 数値のある艇が 1 艇も無い（全艇 0.0、0.0 と欠場だけ）ときは `Z = 1` で、0.0 の艇の p\* = p、`predict_probs` は呼ばない
- **EV と候補**：`decide_bet` と `_skip_candidate`（→ `select_candidate`）の mask は **priced**（従来の mask と同じ意味：オッズのある艇）。`odds` のリストは従来どおり priced 以外が NaN なので、zero の艇の EV は NaN で候補にならない
- 0.0 の艇が無いレースでは running = priced・Z = 0 なので、p・q・p\*・判定・記録・表示は**従来と 1 ビットも変わらない**。実装は 0.0 の艇が無いとき掛け算をせず従来の式のまま通す（既存テストで担保）
- **根拠**（report.md に転記する。§4 の仮決め 1〜3）：
  - q は単勝の売上の中での票数の割合の推定（`1/o_i ∝ 票数_i`）。0.0 は「倍率が出ていない」表示で、spec の式に入れられない。数値のある艇の間の比は従来どおり意味があるので、priced だけで正規化する
  - p\* の合成は、市場の情報がある艇の間でだけ使う。0.0 の艇について市場が言えるのは「締切 5 分前の時点で誰も買っていない」だけで、売上の総額はページから取らないので、その艇の割合を数にできない。そこで「数値のある艇の組と 0.0 の艇の間の配分」はモデルの p で決め、「数値のある艇の中の配分」だけを spec の式で決める。数値のある艇の p\* の合計はモデルの p の合計（1 − Z）を超えない。0.0 の艇の勝率が、市場の合成を通して数値のある艇に配り直されることはない。これが「p は出走艇で計算」（0.0 の艇がいる分、ほかの艇の勝率を膨らませない）を p\* まで通した形
  - EV は配当の見込みで、0.0 は倍率ではない（その艇が勝てば特払い 70 円か締切時のオッズで、締切 5 分前には分からない）。EV が無いので候補にしない（spec:84「オッズのある艇だけを買い目の対象にする」と一致）
  - **偏りの向き**：市場の「誰も買っていない」を 0.0 の艇の勝率に反映しないので、0.0 の艇の p\* は実際より大きめになる。その分、数値のある艇の p\* と EV は小さめになり、買いが減る側に偏る（保守的）。0.0 の艇は勝ちうる：s13 の全期間の確定オッズで、単勝特払い 68 レースはすべて 1 着艇が 0.0 だった
  - **却下した案 (A)**（revision 1）：出走艇で合成し、0.0 の艇は q=0。`blend_probs` の下限 `log(max(q, P_FLOOR=1e-15))` で、0.0 の艇の p\* は実質 0 になる（β 0.300 で重みが約 3e-5 倍）。その艇のモデルの勝率 Z は、数値のある艇に配り直される。実モデルの α 0.756・β 0.300 での試算（p `[0.40, 0.20, 0.15, 0.12, 0.08, 0.05]`）では、0.0 が 4・5・6 号艇（Z 0.25）で数値のある艇のオッズが 1:1.6・2:3.0・3:6.0 だと、3 号艇の EV は A で 1.06・D で 0.80（p だけなら 0.90）。オッズが 1:1.8・2:3.9・3:6.0 だと A で 1.11（閾値 1.10 を超える）・D で 0.83（review-plan-2 の再計算）。0.0 が 1・4・5・6 号艇（Z 0.65）でオッズが 2:2.0・3:3.5 だと、2 号艇は A で EV 1.19・D で 0.42、3 号艇は A で 1.42・D で 0.50（p だけなら 0.40・0.53）。A は閾値 1.10 を超える偽の買いを出す。D の数値のある艇の EV は A の (1 − Z) 倍
  - 段階 2 の α・β は、0.0 の艇のあるレースを `incomplete_odds` で除いて推定されている（s13 要判断 1 (a)）。today でそのレースを判定するのは、推定の範囲の外への延長になる。効果はペーパートレードで測る（申し送り。0.0 のあるレースを分ける方法は §4-5）

### 2-2. 全艇 0.0（数値のオッズが 1 艇も無い）

- parser に口を足す（§2-3）。today はそれで全艇 0.0 のページを ParseError にせず受ける
- p は出走艇（0.0 の艇）で softmax、q は全艇 NaN、p\* は 0.0 の艇で p のまま（§2-1 の式で Z = 1）
- 判定は既存の経路のまま：priced が全部 False なので `decide_bet` は、日次損切り → 月予算切れの検査の後に `no_valid_runners`（既存の理由。新しい理由は足さない）。上限で止まったときはその理由で、`_skip_candidate` → `select_candidate`（mask 全 False）は None なので候補は null（s19 の「上限で止まったが候補も無かったレース」と同じ形）
- 記録：bets_log に見送りの行（boat・candidate_boat・p_model・q_market・p_final・odds_at_bet・ev・kelly_f は null、stake 0）。odds_t5 はそのレースの行が 0 行（同じ日の別レースの行は残す。その日の最初のレースなら 0 行のファイルになる）
- 表示：表（0.0 の艇は「0.0」）→「見送り（no_valid_runners）」→ 予算。`--record` の案内は出さない（従来どおり買いのときだけ）
- 終了コード 0

### 2-3. parser（`boatev/parse_pages.py`）

- `parse_odds_page(page, date, jcd, rno, *, accept_zero_votes=False, accept_all_zero_votes=False)`
- `accept_all_zero_votes=True` かつ `accept_zero_votes=True` なら、`zero and not odds`（数値のオッズが 1 艇も無い）を ParseError にせず、`OddsPage(odds={}, absent=..., zero_votes=...)` を返す
- `accept_all_zero_votes=True` で `accept_zero_votes=False` は ValueError（呼び出しの誤り）
- 既定（どちらも False）と pageparse の呼び方（`accept_zero_votes=True` だけ）の挙動は変えない。`pageparse.py` は変えない

### 2-4. today（`boatev/today.py`）

- `_race_locked`：オッズページを `parse_odds_page(text, date, jcd, rno, accept_zero_votes=True, accept_all_zero_votes=True)` で読む。それ以外の ParseError（`0.5`・`00.0` などの 1.0 未満、未知の表示、艇番の欠け）は従来どおり「読めない」で終了 1・記録しない。締切時オッズの検査は従来どおり（パースの後）
- `_decide_and_record`：§2-1 の running・priced・Z で p・q・p\* を作る。`decide_bet` と `_skip_candidate` には priced を渡す。odds_t5 の行は従来どおり `op.odds` から作る
- `_print_race_table`：0.0 の艇の行は p・p\*（数値）、q は「-」、オッズの欄に「0.0」、EV は「-」、行末に「票数 0・候補外」の注記。欠場の行は従来どおり「欠場」。0.0 の艇があれば表の後に「単勝 0.0（票数 0）の N 号艇は買い目の候補から外した」の 1 行。0.0 の艇の無いレースの表示は変えない
- docstring とコメント（`run_race` の手順 3・4、`_decide_and_record` の mask のコメント、`parse_pages.OddsPage.zero_votes`）を今の挙動に合わせる
- bets_log の列・検査（`betslog.py`）は変えない。0.0 の艇は bets_log の値にならない（買い・候補は priced の艇だけ）

## 3. 受入基準（受入テスト）

brief の受入基準と、§2 から出る条件。テスト名は目安（同じことを確かめれば名前は変えてよい）。

| # | 基準 | テスト |
|---|---|---|
| A1 | 0.0 の艇を含むレースで today 判定が終了 1 にならず、bets_log と odds_t5 に記録される | `tests/test_today.py::test_race_zero_vote_boat_excluded_from_candidates` |
| A2 | 0.0 の艇が候補に入らない：FIX_ODDS で買いになる艇（`expected_race(FIX_ODDS)` の `dec.boat`）を 0.0 にすると、判定の艇（買いなら boat、見送りなら candidate_boat）はその艇でない。判定・行の値（boat・stake・p_model・q_market・p_final・odds_at_bet・ev・kelly_f・skip_reason）は、§2-1 の規則で公開関数を直接呼んだ期待値と一致する（`expected_race` を 0.0 の艇を渡せるように広げる） | A1 と同じテスト |
| A3 | p は出走艇で計算：`win_probs` に渡る mask が running（0.0 の艇が True）、0.0 の艇の p は有限、出走艇の p の和は 1。対照として、priced で計算した p とは値が違う（0.0 の艇が分母に入っていることの確認） | `test_race_zero_vote_probabilities` |
| A4 | q：0.0 の艇は NaN、priced の q は `market_probs(odds, groups, priced)` と一致し和は 1。p\*：0.0 の艇は p と一致、priced は `predict_probs(p, q, groups, priced)` × (1 − Z) と一致（Z = 0.0 の艇の p の和）、出走艇の p\* の和は 1、priced の p\* の和は 1 − Z（= priced の p の和）。EV：0.0 の艇の表の行の q と EV は「-」、オッズの欄は「0.0」、注記「票数 0・候補外」がある。最終の p\*（× (1 − Z) の後・0.0 の艇は p）は `prob_spy` の `ps`（`predict_probs` の出力＝掛ける前）では見えないので、`betting.decide_bet` に渡る `p_star` を残す spy で確かめる | `test_race_zero_vote_probabilities` |
| A4b | 0.0 が複数艇（例：3 艇が 0.0、数値のある艇が 3 艇）でも A3・A4 の式が成り立ち、priced の p\* の和が priced の p の和を超えない。判定・行の値は §2-1 の規則で公開関数を直接呼んだ期待値と一致し、候補は priced の艇だけ | `test_race_multiple_zero_vote_boats` |
| A5 | 0.0 の艇の T-5 の行は odds_t5 に作らない（priced の艇だけ） | `test_race_zero_vote_probabilities` |
| A6 | 0.0 と欠場が同じレースにある：欠場艇は p・q・p\* とも NaN・表は「欠場」（従来どおり）、0.0 の艇は p が有限 | `test_race_zero_vote_and_absent` |
| A7 | 全艇 0.0（6 艇とも 0.0）と、0.0 と欠場だけ（数値なし）のどちらも、終了 0・bets_log に見送り `no_valid_runners`・候補と値の列はすべて null・stake 0・odds_t5 にそのレースの行が無い（同じ日の別レースの行は残る。その日の最初のレースなら 0 行のファイルを `read_day` で読み戻せる）・q は全艇 NaN・0.0 の艇の p\* は p と一致（`decide_bet` に渡る `p_star` の spy で確かめる）・`predict_probs` を呼ばない・「見送り（no_valid_runners）」を表示し `--record` の案内を出さない | `test_race_all_zero_votes_records_skip`（parametrize 2 通り） |
| A8 | 全艇 0.0 で上限（月予算切れ・日次損切り）に当たると、その理由の見送りで候補は null（s19 の形） | `test_race_all_zero_votes_under_cap_keeps_nulls`（`CAP_PRIOR` で parametrize） |
| A9 | 上限で見送るレースに 0.0 の艇があると、candidate_boat は priced の艇から選ばれ、0.0 の艇にならない（FIX_ODDS で買いになる艇を 0.0 にして、期待値と一致） | `test_race_cap_with_zero_vote_boat_records_priced_candidate` |
| A10 | 0.0 以外の 1.0 未満（例 `0.5`）は従来どおり「読めない」で終了 1・記録しない。既存の `test_race_parse_error` から `_zero_odds` を外し、代わりにこの場合を入れる | `test_race_parse_error`（修正） |
| A11 | parser：`accept_zero_votes=True, accept_all_zero_votes=True` で全艇 0.0 → `odds == {}`・`zero_votes == (1..6)`、0.0 と欠場だけ → `odds == {}`・zero と absent に分かれる。`accept_all_zero_votes=True` だけは ValueError。既定と `accept_zero_votes=True` だけの全艇 0.0 は従来どおり ParseError（既存 `test_odds_all_zero_is_error`・`test_pageparse.py::test_zero_votes_only_page_is_day_error` が無変更で通る） | `tests/test_parse_pages.py::test_odds_all_zero_accepted_when_allowed`・`test_odds_all_zero_flag_requires_accept_zero_votes` |
| A12 | 0.0 の艇の無いレースの挙動は変わらない（既存の today・betslog・betting・backtest・pageparse のテストが無変更で通る。とくに `test_race_computes_pstar_ev_stake_like_backtest`・`test_race_absent_boat_masked`・s19 の候補のテスト） | 既存テスト全体 |
| A13 | ゲート 1・長期の経路に触れない：`betting.py`・`backtest.py`・`blend.py`・`model.py`・`pageparse.py`・`betslog.py`・`config.example.yaml`・`docs/spec.md` の差分が無い。`reports/gate1_judgment.json`・`models/*`・`config.yaml` の sha256 が開始時と同じ | 本体が `git diff --stat a17389a` と sha256 で確かめる（state.md に記録） |
| A14 | report.md に、q・p\*・EV での 0.0 艇の扱いとその根拠（§2-1 の根拠と偏りの計算、却下した案）がある | 本体が書き、全体差分の評価で確かめる |
| A15 | 検証ゲート：ruff 2 本 exit 0、pytest 全通過（basetemp `boatev-pytest-base-s20`） | 検証コマンド |

## 4. 仮決めした解釈

1. **q は 0.0 の艇で作らない（NaN）、ほかは数値のある艇だけで正規化**（§2-1 の根拠）。外れた場合（利用者が別の扱いを望む）の影響：`_decide_and_record` の q の計算と A4 のテストだけ。記録の形は変わらない（0.0 の艇は bets_log の値にならない）
2. **p\* は案 (D)：数値のある艇の中の配分は spec の式（priced だけで合成）、数値のある艇の組と 0.0 の艇の間の配分はモデルの p（0.0 の艇の p\* = p、数値のある艇は (1 − Z) 倍）**。spec の式は 0.0 の艇を含めては使えない（o=0.0 で q が定義できない）ので、式を数値のある艇の中の条件付きの配分として使う延長。却下した案：(A) 出走艇で合成し 0.0 の艇は q=0（revision 1。`P_FLOOR` で 0.0 の艇の p\* が実質 0 になり、Z が数値のある艇に配り直される。0.0 が複数艇で偽の買い。§2-1 の試算）、(B) 0.0 の艇を合成から外して数値のある艇だけで正規化（数値上 (A) と同じ）、(E) 0.0 の艇の q を「1 票ぶん」と仮定する（売上の総額はページから取らないので、仮定の値が要る。売上の小さいレースでは 1 票が大きな割合になる）、(F) 0.0 の艇を欠場と同じに扱う（決定「p は出走艇で計算」に反する）、(G) Z や 0.0 の艇数が閾値を超えたら見送る（新しい閾値と見送りの理由が要り、betting・betslog の変更になる。(D) は偽の買いを構造的に出さないので不要）。外れた場合の影響：`_decide_and_record` の p\* の計算だけで、記録の形は変わらない
3. **EV は 0.0 の艇で無し（NaN）**。候補にしない（決定どおり）
4. **全艇 0.0 は既存の理由 `no_valid_runners`**（「有効な出走艇（p\* とオッズのある艇）が無い」の意味のまま）。新しい理由を足すと `betting.SKIP_REASONS`（ゲート 1 の経路のモジュール）か betslog の検査を変えることになる。全艇 0.0 だったことは、保存したページ（`data/today/pages/odds/<日>/`）と odds_t5 にそのレースの行が無いことで後から分かる。外れた場合（別の理由で区別したい）の影響：betting または betslog の変更が要る
5. **odds_t5 に 0.0 の艇の行を作らない**（pageparse の odds_win と同じ「行を作らない」。odds_t5 の odds に 0.0 を入れると、odds_win と同じ列の意味「1.0 以上の倍率」が崩れる）。0.0 のあるレースは、ペーパートレードの集計で次の 2 つで分けられる（bets_log の列は足さない）：(a) 確実な方法：保存したオッズページ（`data/today/pages/odds/<日>/<場>_<R>_<時刻>.html`）を `parse_odds_page(..., accept_zero_votes=True, accept_all_zero_votes=True)` で読み直し `zero_votes` を見る、(b) 簡便な方法：番組表の艇のうち、odds_t5 に行が無く成績で欠場（K）でもない艇（s13 で見た「欠場」表記なのに成績が L の 2 艇のような、ページと成績の食い違いは 0.0 の艇に見えてしまうので、(a) で確かめる）。どちらも report.md と ROADMAP の申し送りに書く
6. **全艇 0.0 は parser の新しい口で受ける**（pageparse の「数値が 1 艇も無いページはエラー」は変えない。s13 で観測 0 の形を pageparse では広く受けない方針のまま）

## 5. 制約

- CLAUDE.md：Python 3.14 の venv を直接呼ぶ。テストはネットワークに出ない（HTTP はモック、today の `PageSession`）。開発PCからページにアクセスしない（このPCは実行PCだが、ループでは today の実データ実行と取得コマンドをしない）。オッズは勝率モデルの特徴量に入れない（`fm.win_probs` の入力は従来どおり特徴量表だけ。running の mask は softmax の対象を決めるだけ）。月の賭け金上限 10,000 円を超える買い目を出さない（上限の判定 `decide_bet`・`apply_bet` は変えない）
- brief：ゲート 1 の再実行・判定記録への変更をしない。テスト期間の再評価をしない。閾値・モデルを変えない。backtest 経路の 0.0 の扱いと欠場の扱いを変えない。準備③に手を付けない。main へマージしない
- 既存の決定（vault-notes の ADR の代わり、ROADMAP）：s13「0.0 は odds_win の行を作らない」「未観測の空欄は実物で見た形だけを狭く受ける」→ parser の新しい口は today だけが使い、既定は変えない。s19「候補は新しい列に残す。`boat` の意味と `decide_bet` は変えない」→ 0.0 の艇の扱いは today の mask だけで行い、betting・betslog は変えない
- Gotcha（ROADMAP s11 節）：「−」「≥」は cp932 に無い → 新しい表示の文字列に使わない

## 6. work-item

### W1 parse_pages：全艇 0.0 を受ける口

- 変更：`boatev/parse_pages.py`（`parse_odds_page` に `accept_all_zero_votes`、`OddsPage.zero_votes` のコメント）、`tests/test_parse_pages.py`（A11 の 2 本）
- 満たす基準：A11（と A12 の parser・pageparse 部分）
- 壊しうる既存挙動：pageparse の全艇 0.0 のエラー（既存 `test_odds_all_zero_is_error`・`test_zero_votes_only_page_is_day_error` が無変更で通ることで担保）

### W2 today：0.0 の艇を候補から外して判定・全艇 0.0 は見送りで記録

- 変更：`boatev/today.py`（`_race_locked` のパースの呼び方、`_decide_and_record` の running・priced と q・p\*、`_print_race_table` の 0.0 の行と注記、docstring・コメント）、`tests/test_today.py`（A1〜A10・A4b。`expected_race` を 0.0 の艇を渡せるように広げ、§2-1 の式（running・priced・Z）で期待値を作る。`_zero_odds` を `test_race_parse_error` から外し、`0.5` の場合を入れる）
- 満たす基準：A1〜A10・A4b、A12（today 部分）、A13（today 以外を変えない）
- 壊しうる既存挙動：0.0 の無いレースの p・q・p\*・判定・記録・表示（既存の today のテストで担保。`prob_spy` の mask の比較を含む）、s19 の候補記録（既存の上限・100 円未満のテストで担保）

## 7. スキーマ変更・マイグレーション・ロールバック

なし。bets_log・odds_t5 の列と検査、prepared.json の形式、`PAGEPARSE_VERSION`・`FEATURES_VERSION` は変えない。odds_t5 のそのレースの行が 0 行になりうるのはスキーマの変更ではない（`write_day` は 0 行を受ける）。ロールバックはコミットを戻すだけ

## 8. やらないこと

- ゲート 1 の再実行・`reports/gate1_judgment.json` の変更。テスト期間の評価・バックテスト
- 閾値・モデル（`config.yaml`・`config.example.yaml`・`BettingRules` の既定・`models/`）の変更、再学習
- backtest・train・pageparse の 0.0 の扱い（odds_win の行なし → `incomplete_odds`）の変更。欠場の扱いの変更
- `betting.py`・`backtest.py`・`blend.py`・`model.py`・`pageparse.py`・`betslog.py` の変更。新しい見送りの理由・bets_log の列の追加
- `docs/spec.md` の変更（spec:84「オッズのある艇だけを買い目の対象にする」は今回の挙動と一致し、q の式の 0.0 への延長は report.md と ROADMAP に書く。spec に書くかは利用者の判断に回す）
- today の実データ実行（準備③）・取得コマンド。ゲート 2 の集計（s19 要判断 2 の決定どおり別タスク）
- main へのマージ

## 9. 事後の作業（本体、W1・W2 と全体差分の評価の後）

- `report.md`：要判断 / 変更 / 発見。q・p\*・EV の扱いと根拠（§2-1・§4。偏りの向き、却下した案 (A) との試算の比較を 0.0 の艇数と Z を軸に複数ケース）、spec との関係、申し送り（ペーパートレードで 0.0 のあるレースを分けて見る。分け方は §4-5 の (a)(b)）
- `vault-notes.md`：ADR 相当（0.0 の艇の q・p\* の扱い、却下した案）と Gotcha 候補（`P_FLOOR` の下限で q=0 の艇の勝率が配り直される）
- ROADMAP：s20 節を追加。s19 節の要判断 3 件に 2026-12-23 の利用者の決定を書く。「ループ外」の s13 要判断 2 とペーパートレードの準備②を実施済みに。s11 節の「実行PCで最初に確かめること」の 0.0 の注記に s20 で対応済みと書き足す
- `state.md` を最終に更新、コミット（`feature/boatev`）・push
