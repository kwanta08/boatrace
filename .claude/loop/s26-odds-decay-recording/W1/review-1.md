VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

対象：worktree C:/Users/81901/boatev-s26-wt の `git diff d5d41d0 fda093f`（boatev/shadow.py 新規 658 行・boatev/today.py +51 行）。tests/ の差分は無い（`git diff d5d41d0 fda093f --stat -- tests` が空）。REVIEW.md は分岐元に無い（`git show d5d41d0:REVIEW.md` が fatal）ので rubric-code.md で見た。
評価中の worktree には W2 の未コミットの変更（boatev/cli.py の変更・boatev/snapshot.py の新規）があった。shadow.py・today.py は fda093f と同じ（`git diff fda093f --stat -- boatev/shadow.py boatev/today.py tests` が空）。

自分で回した検証：
- 指定のコマンド（tests/test_shadow.py・tests/test_today.py）：180 passed
- ruff check / format --check（shadow.py・today.py）：緑
- 追加の実験（worktree の外 C:/Users/81901/AppData/Local/Temp/s26-rv1-exp/test_rv1_exp.py・test_rv1_exp2.py。worktree のファイルは変えていない）：結果は下の各節

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C1 全艇の p・q・p*・ev・T-5 オッズと状態・版数を判定時点で記録（候補なし・全艇 0.0 も） | today.py:1537-1560、shadow.py:387-451（probs_rows）・303-313（write_probs） | test_race_buy_records_all_boats、test_race_records_all_boats_in_each_case（日次損切り・候補なし・0.0・欠場・0.0+欠場・全艇 0.0）、test_race_below_min_unit_records_candidate | 満たす |
| C2 買い・候補艇の値と decided_at が bets_log と完全一致、priced のオッズが odds_t5 と一致 | probs_rows が bets_log に書いた行（row）からレース・判定・decided_at・版数を取り、p_final は `_opt_float(ps[i])`、ev は `Decimal(str(p)) * Decimal(str(odds))`（betting.py:390-391・416 と同じ式・同じ float） | assert_probs_match_log（上の全テスト＋リプレイ）、test_race_rerun_replaces_race_rows | 正常系は満たす。再実行＋ shadow の失敗で破れる（指摘 1） |
| C3 候補見送りの艇を含む全艇の確定オッズを `--settle` で別ファイルに結合 | today.py:1767-1787、shadow.py:454-506・348-351 | test_settle_joins_final_odds_for_all_boats、test_settle_takes_p_final_from_probs、test_settle_without_final_odds_writes_no_join | 満たす（古い probs を結合する場合は指摘 1） |
| C5 順序を検査する関数（W1 の分） | shadow.py:552-591 | test_check_order_accepts_monotonic、test_check_order_detects_violation | 満たす |
| C7 拡張記録の失敗で bets_log・odds_t5・精算・終了コード・表示が変わらない（W1 の分） | today.py:1558-1560・1782-1787（`except Exception`） | test_race_shadow_failure_does_not_change_main_record（write が例外・ロック保持 × 買い・見送り）、test_settle_join_failure_does_not_change_settlement、リプレイの failing の世界 | 満たす |
| C8 拡張前後で bets_log の判定の列と `--race` の標準出力が完全一致（合成のリプレイ） | 差し込みは記録の後・表示の前、成功時は無出力 | test_replay_main_record_identical_with_and_without_shadow | 満たす（本番の記録のリプレイは本体の作業。ここでは見ていない） |
| 2.1 置き場・書き方・ロック・原子的な置き換え | shadow.py:185-226・290-351 | test_paths_and_schemas、test_shadow_lock_is_exclusive、test_record_snapshot_rules、test_write_probs_replaces_only_that_race | 満たす |
| 2.2 表の列 | shadow.py:103-167 | test_paths_and_schemas、test_missing_rows_shape、test_reason_constants | 満たす |
| 2.3 today への差し込み | today.py:1398-1400・1431・1537-1560・1767-1787 | 上の C1・C3・C7・C8 | 満たす |
| 2.6 check_order・day_report | shadow.py:552-658 | test_check_order_*、test_day_report_counts | 満たす |

## 指摘
### [MAJOR] 1. `--race` の再実行で write_probs が失敗すると、前の判定の probs がそのレースの行として残り、final に `p_source=probs` で結合される
- ファイル:行：boatev/shadow.py:476-481（final_rows が probs の行を、bets_log の行と同じ判定のものか確かめずに使う）。原因の側は boatev/today.py:1539-1560（bets_log は upsert 済みで、shadow の失敗は 1 行だけ出して終わる。古い行はそのまま）
- 問題の種類：失敗時の扱いの欠落（本判定の記録と食い違ったシャドー記録を、食い違いの印なしで使う）。同じ種類の全箇所：
  - shadow.py:476-481 — final の p_final・p_source
  - shadow.py:639 — day_report の `probs_races` が古い行のレースも「全艇の記録あり」と数える（下の再現で `全艇の記録 1/1 レース`）
  - snapshots・final には同じ種類は無い（snapshots は bets_log と値を合わせる関係が無い。final は確定オッズのある `--settle` のたびに作り直す）
- 理由：plan 2.1 は probs を「`--race` の手での再実行に追従」、C2 は買い・候補艇の値と decided_at が bets_log と完全一致、としている。再実行の write_probs が失敗する（shadow ロック・Windows の os.replace の失敗・壊れた日のファイル）か、bets_log を書いてから probs を書くまでの間にプロセスが止まると、probs には前の判定の 6 行（別のオッズページから計算した p_final・ev、古い role）が残る。final には decided_at の列が無いので、final だけを読む分析では odds_t5（新しい判定のオッズ）と p_final（古い判定の値）の組み合わせを見分けられない
- 起きる条件：記録済みのレースを手で `today --race` し直したときだけ。autorun は記録済みのレースを実行しない（boatev/autorun.py:504-507）。頻度は低いが、起きたときに何も表示されない（再実行の時点の `[記録拡張]` の 1 行だけ）
- 失敗の示し方（実測。test_rv1_exp.py の test_D_stale_probs・test_rv1_exp2.py の test_D2）：合成の 04 3R を `run_race`（買い 5 号艇、decided_at 11:36:06）→ `shadow.write_probs` を OSError にして `run_race(odds=ALL_EVEN, now=RACE_NOW+1 分)`（終了 0、bets_log は skip / no_qualifying_candidate、decided_at 11:37:06、odds_t5 は全艇 1.0）。この時点で probs の 6 行は decision=bet・decided_at 11:36:06・role=bet（5 号艇）・odds_t5 2.5〜99.9 のまま。翌日の `run_settle`（確定オッズあり）は `[記録拡張]` を出さずに終了 0 で、final の 6 行は decision=skip・role=None・odds_t5=1.0 に、古い判定の p_final（1 号艇 0.2172 など）と p_source=probs が付く。落ちるはずのテスト：この手順の後で「final の p_source=probs の行は probs の decided_at が bets_log の decided_at と同じ」または「probs の RID の行の decided_at == bets_log の decided_at」
- 取りうる選択肢：
  - (a) final_rows で、probs の行の decided_at が bets_log の行の decided_at と同じレースだけ probs を使い、違えば probs の無い日と同じ扱い（買い・候補艇だけ bets_log、p_source=bets_log）にする。day_report の probs_races も同じ条件で数える。today.py は変えずに済む
  - (b) 仕様として受け入れ、spec と ROADMAP に「probs は decided_at で bets_log と突き合わせてから使う。final の p_source=probs は再実行＋失敗のとき古い判定の値になりうる」と書く（final に見分ける列が無いままになる）
  - どちらでも、上の手順のテストを足す

## チェックリスト
brief に信頼性チェックリストの項目は挙がっていない。起動の指示の観点 5 つの結果：

- 観点 1 本判定の不変 — 確かめた。問題なし
  - today.py の差分は 4 か所（import、`_race_locked` の `odds_page=` の引数、`_decide_and_record` の引数と差し込み、`run_settle` の差し込み）。判定の計算・bets_log と odds_t5 の書き込み・表示の行は変えていない
  - 囲いの外に出る経路：`today_page_path(...).name`（today.py:1398-1400）は囲いの外で評価されるが、同じ引数でループの中（1347 行）で既に成功している純粋な関数（932-942 行。kind の検査と文字列の整形だけ）なので、新しい例外の経路にならない。`shadow.probs_rows(...)`・`features.FEATURES_VERSION`・`shadow.read_day(...)`・`shadow.final_rows(...)` は引数の評価も try の中
  - 成功時は何も出さない（test_race_buy_records_all_boats の `mark_lines(out) == []`、リプレイで標準出力が完全一致）
  - 失敗の注入（実測）：probs の日のファイルが壊れている／`data/today/shadow` がファイル／probs_rows が KeyError のどれでも、終了 0、bets_log・odds_t5 の全行が失敗なしの世界と一致、標準出力は `[記録拡張]` の 1 行を除いて一致、壊れたファイルは変えない。`--settle` で probs が壊れている場合も、終了コード・標準出力（1 行を除く）・bets_log が壊れていない世界と一致し、final は作らない
  - KeyboardInterrupt：write_probs の中で起こすと `except Exception` を素通りし、`_race_locked` の `interrupted = True` → run_race の「中断した（判定は bets_log・odds_t5 に記録済み…）」で終了 130、bets_log に行がある（実測）。記録の後の表示中の中断と同じ経路。run_settle では外側の `except KeyboardInterrupt` が受けて 130（精算は書いた後。再実行で同じ結果）
  - 渡した配列を書き換えない：probs_rows の前後で p・q・ps が同じ（実測）。`_check_rows` は行を写してから直す
  - `data/today/` を走査する既存のコード（betslog.py:236、weekly.py:973、pages.py:75・83）は表ごと・種類ごとのフォルダだけを見るので、`shadow/` を拾わない
- 観点 2 probs の値と状態 — 確かめた。正常系は問題なし（再実行＋失敗は指摘 1）
  - レース・判定・decided_at・版数は bets_log に書いた行そのものから。p_final は判定に渡した `ps_list` と同じ `_opt_float(ps[i])`、オッズは判定に渡した `op.odds` の同じ float、ev は betting.py:390-391・416 と同じ `float(Decimal(str(p)) * Decimal(str(odds)))`
  - 状態の振り分けは today.py:1448-1450 と同じ順（`op.odds` にある → priced、`op.zero_votes` → zero_votes、`op.absent` → absent、どれでもない → unlisted）。unlisted は合成ページのテストに無いので probs_rows を直接呼んで確かめた：priced は 4 値とも数値、zero_votes は p_model・p_final だけ、absent・unlisted は全部 null、NaN は null で parquet を往復しても同じ
- 観点 3 書き込みの安全性 — 確かめた。問題なし
  - shadow_lock は betslog.log_lock（betslog.py:409-430）と同じ作り。write_probs・record_snapshot は読み・判断・書きを 1 つのロックの中で行う。置き換えは `betslog._replace_atomic`（fsync → os.replace、一時ファイルは残らない：実測でフォルダに日のファイルだけ）
  - record_snapshot の規則（shadow.py:339-345）：既存があり、新しいのが欠測か既存に ok があれば書かない。test_record_snapshot_rules が 3 つの規則を見ている
  - 壊れた日のファイル：write_probs・record_snapshot は ShadowError で、壊れたファイルを上書きしない（実測）。その日の残りのレースは毎回 `[記録拡張]` を出して probs を書けないままになる（本判定には波及しない。plan 2.1 のとおり失敗扱い）。day_report は読めない表を空として数え、text() に「読めない: …」を出す（実測）
- 観点 4 final_rows — 確かめた。指摘 1 のほかは問題なし
  - 候補見送りの艇に role=candidate と確定オッズ、確定オッズが無い・0.0 以下は final_state=none で final_odds は null、probs の無い日は買い・候補艇だけ bets_log の p_final（test_settle_joins_final_odds_for_all_boats）、probs のあるレースは全艇 probs から（test_settle_takes_p_final_from_probs）。確定オッズ 0 件は呼ばない（today.py:1769）
- 観点 5 check_order・day_report の境界 — 確かめた。問題なし（実測）
  - T-10 = T-5、T-5 = T-2、T-2 = 締切、T-5 = 締切はどれも違反。T-5 が無くても T-10 ≥ T-2 は違反。順序どおりは `[]`
  - closes にレースが無いと締切の検査はしない（違反にもならない）。day_report は bets_log と snapshots の close_time から締切を作る

## 既存
なし

## 確認できなかったこと
- 本番の記録（12/24・12/25）のリプレイで旧コードと新コードの行・標準出力が一致すること（C8 の後半）— 本体の作業。ここでは合成のリプレイのテストだけを見た
- Windows で os.replace が一時的に失敗する頻度（state.md の発見にある WinError 32）— 測っていない。shadow では失敗したレースの probs は再試行されずに欠ける（`[記録拡張]` の 1 行と day_report の n/m に出る）。plan 2.3 のとおりの扱いなので指摘にしていない
- 全艇 0.0 のレースは odds_t5 に行が無いので、check_order・day_report はそのレースの T-5 の時刻を知らない（T-10 < T-5 < T-2 を検査できない。probs の odds_at には残る）— plan 2.6 が T-5 を「odds_t5 の fetched_at」と決めているので指摘にしていない。W2 の `after_t5`・`before_t5` の判断も同じ表を見るはずなので、W2 の評価で見るとよい
- autorun から呼ぶ側（day_report・record_snapshot の例外の囲い）— W3 の範囲。shadow.day_report は ShadowError・BetsLogError・OSError・ArrowException 以外をそのまま上げる（shadow.py:629）
- tests/fixtures/real を使うテスト — worktree に無いので skip
