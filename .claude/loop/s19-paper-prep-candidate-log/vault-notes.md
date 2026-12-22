# Vault 記録の下書き（s19-paper-prep-candidate-log、2026-12-23）

このPC（実行PC、DESKTOP-76T1CQK）の Vault には `projects/` が無い。リポジトリ外への変更を避けるため、下書きをここに置く（s02〜s18 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する。

- ADR 番号は、s18 の 0039 の続きを仮に振った。転記するときに Vault 側の最新番号を確かめて振り直す
- 秘密情報・選手名・実 ID は含めていない

---

## ADR 0040 — 上限・100 円未満で見送った候補は bets_log の新しい列 candidate_boat に残し、boat の意味と decide_bet は変えない

- status: accepted
- date: 2026-12-23
- task: s19-paper-prep-candidate-log
- 文脈：
  - ゲート 2 の基準 1（T-5 で EV ≥ 1.10 だった買い目のうち、確定オッズでも EV ≥ 1.0 を保つ割合）の分母と、基準 3（1 日あたりの件数）を取るため、上限で見送った行にも候補を残すと利用者が決めた（2026-12-15）
  - `betting.decide_bet` は日次損切り・月予算切れを選別の前に返すので、上限の見送りには候補の情報が無い。100 円未満の見送りには p\*・EV・オッズはあるが、艇が無い
  - 後から計算し直すには、保存ページ・`prepared.json`・当時のモデルが要る。月 1 回の再学習で `models/` を上書きすると再現できない
  - bets_log は 1 レース 1 行で、見送りは `boat` が null（s11 からの不変条件。spec のキー `race_id, boat` との差は未決）
- 決定：
  - bets_log に列 `candidate_boat`（int32、null 可）を足す。値が入るのは見送りの理由が `below_min_unit`・`daily_stop_loss`・`monthly_budget_exhausted` のときだけ。そのとき p\*・EV・オッズ・p・q・kelly_f は候補艇の値にする。買いの行は null
  - 候補は today 側で、`decide_bet` の後に `betting.select_candidate` を同じ入力で呼んで求める。`decide_bet`・`betting.py`・`backtest.py` は変えない
  - 「そのレースの候補艇」は `betslog.candidate_boat_of(row)` で読む（買いは boat、見送りは candidate_boat）
  - 旧形式のファイルは、読むときに欠けた列を null で補う。その日を書き直したときに今の形式になる。一括の変換はしない
  - 候補は表示しない（月 1 万円上限を超える買い目を出さない規約）
- 却下した案：
  - 見送りの行の `boat` に候補艇を入れる：「見送りは boat が null」の不変条件と、boat を「買った艇」として読む前提が崩れる
  - `decide_bet` が上限の見送りでも候補を返すようにする：ゲート 1 の判定の経路（backtest）に触れる
  - 買いの行の `candidate_boat` に boat と同じ値を入れる：旧形式の買いの行（null）と意味が揃わず、書き込みの検査に「旧形式なら null も可」の例外が要る
- 覆す条件：
  - spec のキーを `race_id, boat` に揃える（1 レースに複数行）と決めたら、候補の行の持ち方を見直す（s11 要判断 5）
  - `decide_bet` を変える別の理由ができたら、候補を判定の返り値に含める形に寄せる

## Gotcha — 100 円未満（below_min_unit）の見送りは、資金が満額でも出る

- 症状：100 円未満の見送りを「資金が減ったとき（5,000 円を割って 2% が 100 円未満）だけに起きる」と説明してしまった（plan の仮決めと report の初稿。全体差分の評価で MAJOR）
- 再現条件：資金 10,000 円、EV がしきい値に近く、オッズが高い候補。例：p\* 0.22・オッズ 5.0（EV 1.10）はケリー額が 62.5 円で、0 円になる
- 原因：
  - 賭け金は min(ケリー額, 資金の 2%, 1 点上限 1,000 円, 残りの月予算) を 100 円単位で切り捨てたもの（`betting.compute_stake_yen`）
  - ケリー額 = 資金 × k × (EV − 1)/(オッズ − 1) は、EV が 1.10 付近でオッズが高いと小さい
  - 残りの月予算は原因にならない。100 円未満なら、選別の前に月予算切れになる
- 対処：
  - 見送りの理由を説明するときは、`compute_stake_yen` の 4 つの上限を並べて確かめる
  - 件数は valid の `summary.csv` の `skip_below_min_unit` で見る。上限ありの実行で 52 件。賭けた行 293 件と合わせた、賭け金の計算まで進んだ候補の約 15%。この実行は資金を期間通しで持ち越し、資金が 36,370 円前後（中央値）に増えている。today は毎月 10,000 円から始めるので、これより多くなりうる（確かめていない）。上限なしの実行は資金が複利で増えるので少なく（初期資金 10,000 円で 86 件、50,000 円で 0 件）、運用での頻度の目安にしない
- 次回最初に見る場所：`boatev/betting.py` の `compute_stake_yen`・`decide_bet`、`reports/valid_*/summary.csv` の `skip_*`

## session — 2026-12-23 s19-paper-prep-candidate-log（実行PC）

- 目的：ペーパートレード準備①。上限（月予算・日次損切り）で見送った行にも、候補艇・p\*・EV・判定に使ったオッズを bets_log に記録する（利用者決定 2026-12-15、開始決定 2026-12-22）
- 結果：
  - `boatev/betslog.py`：列 `candidate_boat`、旧形式の補い、書き込みの検査、`candidate_boat_of`
  - `boatev/today.py`：`_skip_candidate`、`_race_log_row` の候補の記録
  - `docs/spec.md`：1 行追加
  - テスト 15 本を新規、既存 2 本に検査を追加
  - pytest 1,302 → 1,317 passed / 1 skipped、ruff 2 本 exit 0
  - `betting.py`・`backtest.py`・閾値・モデル・`reports/gate1_judgment.json` は変えていない（sha256 一致）
  - 100 円未満の見送りも対象に含めた（仮決め）
  - settle と日次の集計は変えていない（基準 1 の集計は、ゲート 2 の評価のときに別タスク）
  - spec との差（キー・1 レース 1 行）は変わらず残る
- 要判断：
  - 100 円未満を対象に含めてよいか
  - 基準 1 の集計を作る時期
  - spec のキーの差（s11 要判断 5）
- ループの実績：
  - plan 評価 2 周。R1 は BLOCKER 1：brief の受入基準「report.md に spec との差を明記」に対応する基準が plan に無かった
  - W1・W2 のコード評価は各 1 周で APPROVE（MINOR 各 2 は修正済み）
  - 全体差分の評価は 3 周。R1 は MAJOR 1：report の要判断で、100 円未満の原因の説明が事実と違った（上の Gotcha）。R2 は MAJOR 1：直しで足した件数の目安が、資金が複利で増える上限なしの実行から取られていた。上限ありの実行の数に替えた。R3 で APPROVE。コードの変更は無く、どちらも記録の直し
- 本体が確かめたこと：
  - 各 work-item の後に、検証ゲートを再実行した
  - 保護ファイル 5 つの sha256 が開始時と同じこと
  - `betting.py`・`backtest.py`・`config.example.yaml` に差分が無いこと
  - spec の numstat が `1 0` であること
  - 100 円未満の原因を `compute_stake_yen` で再現し、valid の件数を `summary.csv` から読んだこと
  - ruff format の対象数の増加は、タスクフォルダの Markdown によること
