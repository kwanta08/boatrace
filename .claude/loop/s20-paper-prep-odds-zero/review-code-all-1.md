---
task: s20-paper-prep-odds-zero
review: code
work-item: all（結合レベルと記録）
round: 1
target: git diff a17389a（boatev/・tests/・.claude/loop/ROADMAP.md）と report.md・vault-notes.md
reviewer: code-reviewer（agentId aee42f5d8c88a4d49）
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

W1 の parser と W2 の today は結合しても正しく動いています。today の下流も、0.0 の艇がいるレースの記録で壊れません。記録の数値と件数はコードと再計算に合いました。マージを止める問題はありません。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 0.0 の艇がいるレースで today が終了 1 にならず、0.0 の艇は候補に入らない | `boatev/parse_pages.py:216-227,288`、`boatev/today.py:1338-1345`、`:1417-1442`、`:1462-1473`（mask=priced） | `test_race_zero_vote_boat_excluded_from_candidates`、`test_race_multiple_zero_vote_boats`、`test_race_multiple_zero_vote_boats_nonuniform_p`、`test_race_zero_vote_and_absent`、`test_race_all_zero_votes_records_skip`（2）、`test_race_all_zero_votes_under_cap_keeps_nulls`（2）、`test_race_cap_with_zero_vote_boat_records_priced_candidate`（2）、parser 側 2 本 | 満たす。どのテストも `today_helpers.odds_page` の `0.0` の HTML から実際の `parse_odds_page` を通る。関連 36 件を再実行し通過 |
| 既存テスト全通過、ruff 緑 | — | 1,330 passed / 1 skipped。範囲外の 8 モジュールと spec・config.example に差分なし。保護する 6 ファイルの sha256 は開始時と一致 | 満たす |
| q・p\*・EV での 0.0 の艇の扱いと、その根拠が report.md にある | `report.md` の「q・p\*・EV での 0.0 艇の扱いと根拠」 | 全体評価で確かめる（plan A14） | 満たす |
| 方針 5：ROADMAP の s20 節と s19 要判断 3 件の決定、vault-notes | `ROADMAP.md` の s20 節・s19 節の決定・s11・s13 節の注記・「ループ外」2 項目、`vault-notes.md` | — | 満たす。s19 の 3 件の決定は brief の文言と一致 |

### 結合と下流で確かめたこと
- 「0.0 の艇の無いレースは 1 ビットも変わらない」は正しい（parser は 0.0 が無ければ新しい分岐に入らない。today は `running == priced`・`not any(zero)` の枝で従来と同じ `predict_probs`。表は追加の行も注記も出ない）
- 下流は壊れない：`summarize_day`（`betslog.py:851-907`）は odds_t5 の行を回すだけで、0.0 の艇の行が無い・0 行でも空のループ。`settle_rows`（`:718-744`）は見送りの行をそのまま返し、買いの行の艇は priced に限られる。`budget_state`・`month_status`・`--status` は bets_log だけを読み、全艇 0.0 の行は既存の `no_valid_runners` の行と同じ形で `_check_log_row` も通る
- `1 − Z` が負になる端の場合は握りつぶしていない（`decide_bet` の `_extract_valid_runners` → ValueError → `today.py:1503`「判定を作れない（記録していない）」→ 終了 1）

### 記録の正しさ
- 試算の表は 6 行とも再計算と合った（α 0.756281・β 0.299901、`P_FLOOR` 1e-15、架空の p `[0.40, 0.20, 0.15, 0.12, 0.08, 0.05]`）

  | ケース | p だけ | 案 (A) | 採用 (D) | p\* の和 A / D |
  |---|---|---|---|---|
  | Z 0.05 | 0.90 | 0.899 | 0.854 | 1.000 / 0.950 |
  | Z 0.13 | 0.84 | 0.897 | 0.780 | 1.000 / 0.870 |
  | Z 0.25（1:1.6・2:3.0） | 0.90 | 1.062 | 0.796 | 1.000 / 0.750 |
  | Z 0.25（1:1.8・2:3.9） | 0.90 | 1.106 | 0.829 | 1.000 / 0.750 |
  | Z 0.65、2 号艇 | 0.40 | 1.190 | 0.417 | 0.9999 / 0.350 |
  | Z 0.65、3 号艇 | 0.525 | 1.417 | 0.496 | 0.9999 / 0.350 |

- 件数と事実：0.0 の艇 8,373・特払い 68・数値のオッズが 1 艇も無いレース 0 は ROADMAP s13 節と s13 report に一致。新規テスト 13 件（W1 2、W2 8 本 11 件）。`ev_min` 1.10 は `config.example.yaml:28`。spec の :84・:127-133。`(1e-15)^0.3 ≈ 3.2e-5`。保存ページのパスは `today_page_path` の形式
- 却下した案の理由はコードと矛盾しない

## 指摘
なし。

参考（MINOR、マージは止めない）：
- `tests/test_today.py:1789-1791` のコメントと assert は run の出力を見ていない。`prob_spy` は `blend.BlendModel.predict_probs` をクラスごと差し替えているので、1785 行の `exp["bm"].predict_probs(...)` が `prob_spy["ps"]` を上書きする。値は同じで通り、A4 は 1786 行で run の値で担保されている。直すなら `ps` を 1785 行より前に読んでおく
- `ROADMAP.md:518`「全体差分 S20_ALL」はコミットの前に埋める空欄

## 確認できなかったこと
- 0.0 の艇がいるレースを記録したあとに `--settle` を実際に流すことは実行していない（コードを読んで判断）
- 全艇 0.0 のページの実物は無い
- report の「0.0 の艇が 1 艇の場合 p 0.02〜0.05」は、実際の p の分布を確かめていない（前提として書かれた値）

## 本体の対応

- MINOR 1：`tests/test_today.py:1785` の呼び直しで `prob_spy["ps"]` が上書きされることを実物で確認。implementer に戻して直させる（run の直後に取り出す）。検証が欠けているわけではないので、直した後は本体の検証の再実行で受ける
- MINOR 2：空欄を埋める（本体）
- 「p 0.02〜0.05」：report では架空の例の値であることを明記する
