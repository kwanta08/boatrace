---
task: s14-tokubarai-settle
status: approved
revision: 2
---

# plan — 単勝特払いのレースは買った艇によらず 100 円あたり 70 円で精算する

> revision 2（2026-12-22）：revision 1 の評価（`review-plan-1.md`：BLOCKER 1。brief の受入基準「コミット・push・vault-notes.md」に対応する行と work-item が無い）に対応し、A11 と W5 を足した。あわせて W4 の spec.md:84 の文言を、過去データ（results.status=K）と当日（オッズページの「欠場」表記）の両方が読める形にした（評価の「確認できなかったこと」の注意）。

## 1. 背景と偵察の結果（plan の前提）

- **利用者の決定（2026-12-21、ROADMAP「ループ外」の「特払いの backtest・today での扱い（s12 要判断 2）」）**：単勝特払いのレースは全艇 70 円として精算する（s12 の選択肢 (b)）。判別は payouts の win 行 `payout_yen == 70`（通常の単勝の最低は 100 円）。
- **brief.md「承認済みの方針」**（原文の要約。全文は `.claude/loop/s14-tokubarai-settle/brief.md`）：
  1. 精算（backtest の `resolve_win_payout_yen` と today の照合・精算まわり）で、単勝特払いのレースは買った艇によらず 70 円（100 円あたり。賭け金に比例）を返す
  2. 判別は payouts の win 行 `payout_yen == 70`。通常単勝の最低 100 円と重ならないことをコードとテストで固定する。複勝・2連複等の特払いは触らない
  3. 特払いレースのベットは返還（refund）ではなく通常の精算として数える（ベット数・回収率・ブートストラップに含める）
  4. 実サンプル（特払いレースの実データ）を含む単体テストを追加し、backtest と today の両経路で 70 円精算を確認する。既存テストが壊れないこと
  5. spec.md:84 の「欠場艇は odds_win が無いことで判別する」を実態に直す。ROADMAP に s13 要判断の決定（2026-12-22）を記録する
- **s12 の parse の出力（変えない）**：単勝「特払い 70」は payouts に 1 着艇の 1 行（`bet_type="win"`・`combo=<1 着艇>`・`payout_yen=70`・`popularity=None`）。1 着が 1 艇に決まらない特払いは ParseError（`boatev/parse_k.py:269-283`）。
- **精算の経路（コードで確認）**：
  - backtest：`boatev/backtest.py:355-390` `resolve_win_payout_yen(stake_yen, boat, *, win_payouts_by_boat, race_canceled=False, boat_status=None) -> (payout_yen, is_hit, is_refund)`。返還（中止・K/F/L）→ `boat in win_payouts_by_boat` なら `stake * pay // 100` で的中 → それ以外 0 円。3 戦略（`_simulate_budget_strategy` :836、`_simulate_uncapped_strategy` :920、`_simulate_fixed_strategy` :965）とも **レースの win 払戻の全体** `race.win_payouts_by_boat` を渡す。払戻の辞書は `_extract_win_payouts`（:1267-1296、`payout_yen` が正の整数か・(race_id, boat) の重複を検査）で payouts から作り、`_validate_race_data`（:635-666）が RaceData の払戻を検査する
  - today：`boatev/betslog.py:661-731` `settle_rows` は `per100 = outcome.win_payouts.get(boat)`、**買った艇の分だけ** `{boat: per100}` を `resolve_win_payout_yen` に渡し、行の `win_payout_per100` に per100 を書く。`boatev/today.py:747-760` `_placed_payout`（`--record` で精算済みの行の実購入払戻を計算し直す）は**行の** `win_payout_per100` から `{boat: per100}` を作って `resolve_win_payout_yen` に渡す。`betslog.race_outcomes`（:587-622）は `backtest._extract_win_payouts` で payouts を読む
  - したがって今は、特払いのレースで 1 着艇を買うと 70 円（的中）、他艇を買うと 0 円（外れ）。backtest は辞書の全体を見るので resolve の中だけ直せば足りるが、today は辞書を買った艇の分に絞ってから渡し、`--record` は行の `win_payout_per100` だけから計算し直すので、settle_rows と行に書く値も直す必要がある
- **実データの件数**（`data/processed/payouts/` 全 2,535 日。テスト期間は件数だけ数え値は見ていない。スクリプトはリポジトリ外 `C:/Users/81901/AppData/Local/Temp/s14/check_pay.py`）：単勝特払い（win 70）282 レース（2024-07-01 前 214・検証期間 28・テスト期間 28・2026-07 以降 12）。**70 の win 行と他の win 行が同じレースにある例 0、70 以外で 100 円未満の win 払戻 0、null 0**、テスト期間以外の 70 以外の最小は 100
- **実際の数値への影響**：2024-07-01 以降の特払い 68 レースはすべて 1 着艇の単勝が 0.0（s13 の突き合わせ）で odds_win の行が無い → backtest では `train.align_valid_odds` の `incomplete_odds` で除外される（s13 要判断 1 は「今のまま」と決定済み）。today は T-5 の 0.0 で「読めない」（s13 要判断 2 の別タスクで 0.0 の艇を候補から外すようになれば効く）。よって **valid / test のバックテストの数値は本修正では変わらない見込み**。修正は精算の規則を正しくしておくためのもの
- **実サンプル**：`tests/fixtures/real/lzh/k200106.lzh`・`b200106.lzh`（git 管理外、既存。2020-01-06 児島 1R `202001061601`：canceled False、1 着 4 号艇・2 着 1 号艇・3 着 5・4 着 6・5 着 2・6 着 3、全艇 status なし、win 行は `("4", 70, None)` だけ）。`tests/test_parse_real.py::test_real_s12_tokubarai_win` で parse の出力は確認済み
- 既存テストの単勝払戻はすべて 100 以上（`tests/` を `win_payouts_by_boat`・`"win": {` で確認。70 や 1〜99 を使うものは無い）。このPCに bets_log（`data/today/`）は無い

## 2. 受入基準（受入テスト）

| # | 基準 | 担保するテスト | work-item |
|---|---|---|---|
| A1 | 検証ゲート：`ruff check .`・`ruff format --check .` exit 0、pytest 全通過（開始時 1,273 passed / 1 skipped。passed は増え、skipped は 1 のまま＝実サンプルの新テストはこのPCで skip しない） | 検証コマンド（§6） | 全部 |
| A2 | backtest：`resolve_win_payout_yen` は、単勝特払いのレース（`win_payouts_by_boat == {1 着艇: 70}`）で、1 着艇・他艇・失格 S の艇のどれを買っても `(stake * 70 // 100, is_hit, False)`。`is_hit` は 1 着艇（辞書にある艇）だけ True。賭け金に比例し 1 円未満は切り捨て（100→70、300→210、150→105、110→77、0→0） | `tests/test_backtest.py::test_resolve_win_payout_tokubarai_pays_70_for_every_boat` | W1 |
| A3 | 返還が特払いより優先：特払いのレースでも中止（`race_canceled=True`）・K/F/L の艇は `(stake, False, True)` | `tests/test_backtest.py::test_resolve_win_payout_tokubarai_refund_precedence` | W1 |
| A4 | 判別の固定：特払いは「win 払戻の辞書が 1 艇だけで値が 70」。辞書に 70 と他の艇が混ざる（`{1: 70, 2: 150}`・`{1: 70, 2: 70}`）、70 以外で 1〜99 の値（`{1: 99}`・`{1: 69}`・`{1: 71}`）は `BacktestDataError`。100 は通常の払戻（`{1: 100}` で 1 号艇 100 円・的中、2 号艇 0 円・外れ）。同じ検査を `resolve_win_payout_yen`・`_extract_win_payouts`（payouts の表から：上の 3 種を `BacktestDataError`、win 70 の 1 行のレースは `{艇: 70}` で通す）・`_validate_race_data`（`simulate_backtest` 経由）の 3 か所で同じ helper で行う | `tests/test_backtest.py::test_win_tokubarai_detection_rejects_ambiguous_payouts`（resolve・`_extract_win_payouts`・`simulate_backtest` の 3 経路） | W1 |
| A5 | backtest の集計：`simulate_backtest` に特払いのレースを含めると、均等買い（`flat_all`。全艇）の 6 艇とも 70 円/100 で `is_refund=False`、その戦略の `bet_count` に 6 件入り `refund_count` は増えない、`total_payout_yen` に 6 × 70 が入る。`model_blend`（予算あり）で特払いのレースの他艇を買うと `payout_yen = stake*70//100`・`bankroll_after_yen` が払戻の分だけ戻る | `tests/test_backtest.py::test_simulate_backtest_tokubarai_race_counts_as_settled` | W1 |
| A6 | today の精算：`betslog.settle_rows` は特払いのレースの買いの行を、1 着艇・他艇（S を含む）とも `payout_yen = stake*70//100`・`placed_payout_yen = placed_stake_yen*70//100`（placed=True のとき。False は 0、未記録は null で従来どおり）・`win_payout_per100 = 70`・`result` は 1 着艇 `hit`／他艇 `lose`・`unsettled_reason` null で精算する。K/F/L・中止は `refund`（従来どおり）。同じ入力で 2 回呼んでも同じ結果 | `tests/test_betslog.py::test_settle_rows_tokubarai_pays_70_for_every_boat` | W2 |
| A7 | today の通し（合成）：`today.run_settle` で特払いのレースの他艇の買いの行が 70 円/100 で精算されて bets_log に書かれ、終了 0。その後 `today.run_record` で購入額を記録し直すと `placed_payout_yen = yen*70//100` に計算し直される | `tests/test_today.py::test_settle_and_record_tokubarai_other_boat_pays_70` | W2 |
| A8 | 実サンプル（2020-01-06 児島 1R）：backtest 経路＝実 LZH から `run_parse` した payouts を `backtest._extract_win_payouts` に通すと `{4: 70}`、艇 1〜6 の `resolve_win_payout_yen`（stake 100・300）がすべて 70・210（4 号艇だけ is_hit）。today 経路＝同じ data_dir に bets_log の買いの行（1 号艇＝2 着、stake 300、placed True・500 円）を書いて `today.run_settle`（download はモック）→ 行が `payout_yen 210`・`placed_payout_yen 350`・`win_payout_per100 70`・`result "lose"`、4 号艇（1 着）なら `210`・`350`・`70`・`"hit"`。実ファイルが無ければ skip | `tests/test_tokubarai_real.py::test_real_s14_backtest_tokubarai_all_boats_70`、`::test_real_s14_today_settle_tokubarai`（1 号艇・4 号艇で parametrize） | W3 |
| A9 | 通常レースの精算は不変：既存の `tests/test_backtest.py`・`test_betslog.py`・`test_today.py`・`test_today_real.py`・`test_backtest_report.py` の精算テストを**期待値を書き換えずに**通す（既存テストの assert の変更は不可。追加のみ） | 既存テスト（`git diff` で既存の assert が変わっていないことをコード評価で確認） | W1・W2 |
| A10 | 文書：`docs/spec.md:84` を実態（欠場の判別は過去データでは results.status=K、当日はオッズページの「欠場」表記。odds_win の行が無いのは欠場艇と単勝 0.0＝票数 0 の艇）に直し、単勝特払いの精算規則を 1 行足す。ROADMAP に s14 節（結果・決定・申し送り）と s13 要判断 1〜3 と退避データの決定（2026-12-22）を記録 | 全体差分のコード評価で原文を確認 | W4 |
| A11 | 記録とコミット：`report.md`・`vault-notes.md` をタスクフォルダに残し、変更（コード・テスト・spec・ROADMAP・タスクフォルダ）を 1 コミットにして `feature/boatev` へ push する（main へは merge しない。`tests/fixtures/real/`・`data/` はコミットしない） | push 後に `git status`（クリーン）・`git log -1 origin/feature/boatev`（コミットが origin にある）・`ls .claude/loop/s14-tokubarai-settle/`（report.md・vault-notes.md がある）で確かめる | W5 |

## 3. 仮決めした解釈

1. **`is_hit` は 1 着艇だけ True**（s12 以降の現挙動を保つ）。他艇は `is_hit=False`・払戻 70 円（today の `result` は `lose`）。理由：的中率は「買った艇が 1 着だったか」の指標として既存の意味のまま。brief は払戻額と「返還ではなく通常の精算」だけを決めている。外れた場合の影響：的中率・today の的中／外れの件数が特払いのレースの分だけ変わる。valid / test の backtest では特払いのレースは `incomplete_odds` で除外されるので 0 件、today も現状は 0 件（§1）
2. **判別は「win 払戻の辞書が 1 艇だけで値が 70」**。parse（s12）は単勝特払いを 1 着艇の 1 行で書き、1 着が 1 艇に決まらない特払いは ParseError にしているので、70 が 2 行以上や他の行と混ざるのは parse の想定外 → 推測で精算せず `BacktestDataError`。70 以外の 1〜99 も同じ（通常の最低 100 と特払い 70 の間の値は無いはずなので、入れば上流の誤り）。全期間の実データで混在 0・70 以外の 100 未満 0（§1）なので、既存データで止まらない
3. **返還（中止・K/F/L）は特払いより優先**。返還の券は払戻の対象ではなく返される（現行の resolve の順序のまま）
4. **bets_log の `win_payout_per100` は、特払いのレースでは買った艇によらず 70 を書く**（返還の艇も 70）。理由：列の意味「買った艇の単勝払戻（100 円あたり）」は特払いのレースでは 70。`today._placed_payout` は行の `win_payout_per100` から `{boat: 70}` を作るので、resolve の判別（1 艇だけで 70）で特払いとして 70 で計算し直される（is_hit は使わない）。返還の艇は resolve が返還を先に返すので 70 を書いても払戻は変わらない。返還の艇だけ null にする案は、返還の判定を settle_rows に重複して持つことになるので採らない。外れた場合の影響：bets_log を読む人が返還の行の 70 を払戻と誤読しうる（`result="refund"` で区別できる）。スキーマと列の型は変えない
5. **settle_rows は resolve にレースの win 払戻の全体（`outcome.win_payouts`）を渡す**（今は買った艇の分だけ）。通常のレースでは「買った艇が辞書にあるか」の結果は全体を渡しても同じ（同着 2 艇の辞書でも買った艇の値で計算）なので通常レースの精算は変わらない（A9）。行の `win_payout_per100` は、特払いのレースは 70、それ以外は従来どおり `outcome.win_payouts.get(boat)`
6. **特払いのレースのベットは通常の精算として数える**（brief 方針 3）：backtest の bet_count・回収率・月別・オッズ帯・ブートストラップの (賭け金, 払戻) に入り、refund_count には入らない。today の日次集計（`summarize_day`）でも精算済み・外れ（他艇）として数え、払戻 70 円が入る。予算の状態（`betslog.budget_state` の `settle_bet`）にも `payout_yen` がそのまま入る

## 4. 制約

- CLAUDE.md：テストはネットワークに出ない（`today.run_settle` の download は monkeypatch でモック）。features / train / backtest / today / 取得コマンドを実データで実行しない。テスト期間の odds_win の値を読まない。pickle を使わない。パスは pathlib
- s12 の parse の出力と `PARSE_VERSION` は変えない。`pagecheck`（診断）は変えない（単勝特払いが「説明なし」に数えられうるのは s13 の申し送りどおり）。複勝・2連複等の特払いは単勝の精算に関係しないので触らない
- `resolve_win_payout_yen` の引数と戻り値の形は変えない（呼び出し元：backtest の 3 戦略、`betslog.settle_rows`、`today._placed_payout`、テスト）
- bets_log のスキーマと `result` の語彙（hit / lose / refund）は変えない
- 既存テストの assert は変えない（A9）。テストの追加のみ
- s12 の申し送り「`boatev/betslog.py:648-649` のコメント（不成立の返還の表記は実データで未確認）は古い。次に betslog を触るときに直す」→ W2 で betslog を触るのでコメントだけ直す（レース不成立は s12 で `races.canceled=True` になり中止と同じ返還の経路に乗る。no_winner に来るのは 1 着の無い中止でないレース）

## 5. work-item

### W1 backtest：特払いの判別と精算（`boatev/backtest.py`、`tests/test_backtest.py`）

- 変更：
  - 定数 `WIN_TOKUBARAI_PER100 = 70`・`MIN_WIN_PAYOUT_PER100 = 100`（モジュールの定数の並びに、意味のコメント付き）
  - 判別 helper `is_win_tokubarai(win_payouts_by_boat: Mapping[int, int]) -> bool`（公開。today 側も使う）：値に 70 があり辞書が 1 艇だけなら True、70 が無く全値が 100 以上なら False。それ以外（70 と他の艇の混在、70 以外の 1〜99）は `BacktestDataError`。値が正の整数でないものの検査は既存の各所に任せる（helper は整数として比べられる値だけを前提にせず、正の整数でない値は既存と同じく `BacktestDataError`）
  - `resolve_win_payout_yen`：返還の判定の後、`is_win_tokubarai(win_payouts_by_boat)` なら `(stake * 70 // 100, b in win_payouts_by_boat, False)`。それ以外は従来どおり。docstring に特払いの規則を足す
  - `_extract_win_payouts`：レースごとの辞書を作った後に `is_win_tokubarai` で検査（混在・1〜99 の 70 以外は `BacktestDataError`、メッセージに race_id）
  - `_validate_race_data`：払戻の値の検査の後に `is_win_tokubarai` で検査（`simulate_backtest` に直接渡された RaceData も同じ規則）
- 満たす受入基準：A2・A3・A4・A5・A9（backtest 側）
- 担保するテスト：`test_resolve_win_payout_tokubarai_pays_70_for_every_boat`・`test_resolve_win_payout_tokubarai_refund_precedence`・`test_win_tokubarai_detection_rejects_ambiguous_payouts`・`test_simulate_backtest_tokubarai_race_counts_as_settled`（既存の `make_race` などの helper を使う）
- 壊しうる既存挙動：通常レースの精算（100 以上の値だけなら helper は False で従来の分岐）。`_extract_win_payouts` は betslog.race_outcomes からも呼ばれる（混在・1〜99 で today の照合が `BacktestDataError` → run_settle は「成績が不正」で終了 1。`boatev/today.py:1584-1586` で捕まえる既存の経路）

### W2 today 経路：settle_rows と `--record` の再計算（`boatev/betslog.py`、`boatev/today.py`、`tests/test_betslog.py`、`tests/test_today.py`）

- 変更：
  - `betslog.settle_rows`：`tok = backtest.is_win_tokubarai(outcome.win_payouts)`。resolve には `win_payouts_by_boat=outcome.win_payouts`（全体）を渡す（推奨額・実購入額の 2 回とも）。行の `win_payout_per100` は `tok` なら `backtest.WIN_TOKUBARAI_PER100`、そうでなければ従来どおり `outcome.win_payouts.get(boat)`。docstring に特払いの規則を足す
  - `betslog._unsettled_reason`：挙動は変えない（特払いのレースは 1 着艇の win 行があるので NO_PAYOUT にならない）。:648-649 の古いコメントを直す（§4）
  - `today._placed_payout`：コードは変えない見込み（行の `win_payout_per100=70` から `{boat: 70}` → resolve が特払いとして計算）。docstring に「特払いの行は per100=70 で全艇 70 円」と一言足す
  - スキーマの列コメント（`betslog.py:122` の `win_payout_per100`）に「単勝特払いのレースは艇によらず 70」を足す
- 満たす受入基準：A6・A7・A9（today 側）
- 担保するテスト：`tests/test_betslog.py::test_settle_rows_tokubarai_pays_70_for_every_boat`（既存の `outcomes` 組み立て helper（`test_betslog.py:546-560` 付近）で特払いのレース：results は 4 号艇 1 着・2 号艇 S など、win `{4: 70}`。買いの艇 4（hit）・1（lose）・2（S、lose）・5（K、refund）・中止のレース（refund）、placed True / False / None。冪等も確認）、`tests/test_today.py::test_settle_and_record_tokubarai_other_boat_pays_70`（既存の合成の run_settle のテスト（`test_today.py:1755-1810` 付近の payouts 組み立て）に倣う）
- 壊しうる既存挙動：通常レースの today 精算（同着 2 艇の辞書を全体で渡しても、買った艇の値で計算されるので同じ。既存テストで担保）

### W3 実サンプルテスト（`tests/test_tokubarai_real.py`、新規）

- 変更：新規ファイル。`tests/test_parse_real.py` の `_need`・`_cfg`・`_place` と同じやり方（`REAL / "lzh"` の `b200106.lzh`・`k200106.lzh` を tmp の data_dir に置いて `run_parse(cfg, D, D)`、`sevenzip_exe` fixture）。module scope の fixture で 1 回 parse
  - `test_real_s14_backtest_tokubarai_all_boats_70`：`parse.read_processed(data_dir, "payouts")` を `backtest._extract_win_payouts` に通して `202001061601` が `{4: 70}`、`is_win_tokubarai` が True、艇 1〜6 を stake 100・300 で resolve（results の status を渡す）→ 70・210、is_hit は 4 号艇だけ、is_refund はすべて False。同じ日の特払いでないレース（例：`202001061602`）の 1 着艇は従来どおりの払戻（`payout_yen` × stake / 100）で、他艇は 0
  - `test_real_s14_today_settle_tokubarai`（boat 1・4 で parametrize）：tmp の data_dir に bets_log（`today_helpers.log_row` で `date=2020-01-06`、`jcd="16"`、`rno=1`、boat、stake 300、placed True・placed_stake_yen 500）を `betslog.write_day` で書き、`download.run_download` を monkeypatch（何もせず 0 を返す。LZH は置いてあり run_settle の中の `parse.run_parse` が解凍・parse する）して `today.run_settle(cfg, date=2020-01-06, now=2020-01-07 09:00 JST)` → 終了 0、bets_log の行が A8 の値。続けて `today.run_record(cfg, "16", 1, 200, date=2020-01-06, now=...)` → `placed_payout_yen 140`
  - 実ファイルが無ければ skip（`_need`）。日付はテスト期間の外
- 満たす受入基準：A8
- 壊しうる既存挙動：なし（テストの追加のみ。tmp_path の中だけで動く）

### W4 文書（本体が書く。全体差分の評価で確認）

- `docs/spec.md:84`：「欠場艇はentriesに残し、odds_winが無いことで判別する」→「欠場艇はentriesに残す。過去データではresults.status=Kで判別し、当日（締切前）はオッズページの「欠場」表記で判別する（オッズのある艇だけを買い目の対象にする）。odds_winの行が無いのは欠場艇と単勝の票数0（オッズ表示0.0）の艇」（当日の判別は `boatev/today.py:1336-1338` の「オッズのある艇だけが対象」と `parse_pages.OddsPage.absent`）。その次に「単勝の特払い（payoutsのwinの行が70円）のレースは、どの艇の単勝も100円あたり70円で精算する（返還の艇を除く。2026-12-21 決定）」を足す
- ROADMAP：フェーズ表の更新日、s14 節（結果・決定・要判断・申し送り）、「ループ外」の特払い（実施済み）、s13 要判断 1〜3（決定 2026-12-22：①0.0 の下流は除外のまま ②today T-5 の 0.0 はペーパートレード前の別タスクで「0.0 艇を候補から外して判定」に直す（未実施）③Defender の除外はしない）と退避データ（features 確認後に削除）
- 満たす受入基準：A10

### W5 記録とコミット（本体）

- 全 work-item と全体差分の評価の後に、`report.md`（要判断 / 変更 / 発見）と `vault-notes.md`（ADR 相当の決定・Gotcha 候補・session の要約。s13 と同じ形）を書き、最終の検証ゲート（§6）を通してから 1 コミットにまとめて `git push origin feature/boatev`。コミットの後は state.md を書き換えない（s13 と同じ）
- 満たす受入基準：A11
- 壊しうる既存挙動：なし（main へは merge しない。`.gitignore` の `data/`・`tests/fixtures/real/` はコミットに入らないことを `git status` で確かめる）

## 6. 検証

```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s14
```

## 7. スキーマ変更

なし（bets_log・payouts の列と型、`result` の語彙、`PARSE_VERSION`・`PAGEPARSE_VERSION`・`FEATURES_VERSION` は変えない）。このPCに bets_log は無く、実行済みの精算の書き直しは不要（今後 `today --settle` を再実行すれば新しい規則で精算し直される。`settle_rows` は何度呼んでも同じ結果）。

## 8. やらないこと

- features / train / backtest（valid 含む）/ today の実データ実行、取得コマンド
- today T-5 の 0.0 対応（別タスク）、`PAGEPARSE_VERSION` の変更と pageparse 再実行
- テスト期間の odds_win の値を読むこと
- 単勝 0.0 の艇の下流での扱いの変更（s13 要判断 1 は「今のまま」と決定）
- pagecheck の (a) の特払いの「説明なし」の扱い（診断用、s13 の申し送りのまま）
- 複勝・2連複などの特払いの精算（単勝しか買わない）
- main へのマージ、退避データの削除
