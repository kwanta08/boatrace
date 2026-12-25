VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

対象：worktree C:/Users/81901/boatev-s26-wt の `git diff fda093f d64569d`（boatev/shadow.py +37/-5：final_rows・day_report の中だけ、tests/test_shadow_rerun.py 新規 175 行）。boatev/today.py・tests/test_shadow.py の差分は無い（承認済みの受入テストは変えていない）。
評価時の worktree の HEAD は fccc8ed で、d64569d との違いは W2 のファイル（boatev/cli.py・boatev/snapshot.py・tests/test_snapshot_extra.py）だけ。shadow.py と test_shadow_rerun.py は d64569d と同じ中身で回した。

自分で回した検証：
- tests/test_shadow.py・tests/test_shadow_rerun.py・tests/test_today.py：185 passed
- ruff check / format --check（shadow.py・test_shadow_rerun.py）：緑
- 1 周目の再現（C:/Users/81901/AppData/Local/Temp/s26-rv1-exp/test_rv1_exp.py の test_D_stale_probs・test_K_settle_corrupt_probs・test_A_corrupt_probs）を同じ手順で再実行

## 受入基準の対応
1 周目の表から変わったのは次の 2 行だけ。ほかは 1 周目のまま（満たす）。

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C2 買い・候補艇の値と decided_at が bets_log と一致 | shadow.py:480-485（前の判定の probs を final に使わない）、day_report の `current`（数えない） | test_rerun_with_failed_probs_is_not_joined_as_probs、test_rerun_with_written_probs_is_joined_as_probs | 満たす |
| 2.6 check_order・day_report | day_report の `extra_t5`（全艇 0.0 のレースの T-5 を probs の odds_at で補う） | test_all_zero_race_uses_probs_odds_at_as_t5（3 場面）、既存の test_day_report_counts | 満たす |

## 指摘
なし

## 前周指摘の解消状況
### MAJOR 1（再実行で write_probs が失敗すると前の判定の probs が final に p_source=probs で結合される）— 解消
- final_rows：そのレースの probs のどれかの行の decided_at が null か bets_log の行の decided_at より前なら、probs の無いレースと同じ扱いにする（shadow.py:480-485）。day_report の probs_races も同じ条件で数える
- 1 周目の再現を同じ手順で回した結果：final の 6 行は decision=skip・role=None・odds_t5=1.0 で、p_final・p_source は null（1 周目は古い判定の p_final と p_source=probs）。追加されたテストはこの手順を見ていて、`p_source != probs`・`(p_final, p_source, role) == (None, None, None)`・`odds_t5 == 1.0`・`(bets_races, probs_races) == (1, 0)` を確かめる。1 周目のコードではこの最初の assert が落ちる（1 周目の実測と同じ値を見ている）
- 再実行が成功した場合に probs を使い続けること（修正のやり過ぎで無いこと）は test_rerun_with_written_probs_is_joined_as_probs が見ている

### implementer の応答「案 (a) の条件を変えた」の根拠 — 正しい
- 「承認済みのテスト 2 件と食い違う」は事実。tests/test_shadow.py の `_probs_row` は decided_at を 10:24 に固定し、bets_log の行は today_helpers.log_row の既定（09:00 + 10 分 × rno + jcd 分）なので、test_settle_takes_p_final_from_probs は probs 10:24 / bets_log 09:14（04 1R）、test_day_report_counts は probs 10:24 / bets_log 09:34（04 3R）。「同じときだけ」にすると、どちらも承認済みの期待値（p_source=probs、probs_races=1）と合わない
- 「より前なら使わない」で前の判定の残りを取りこぼさないか：probs の decided_at は bets_log に書いた行の値そのもの（today.py:1545 の `log_row=row`）で、bets_log の decided_at を後から変えるのは `--race` の再実行（upsert）だけ。再実行はロックの両端で 3 秒以上待つので decided_at（秒に切り捨て）は必ず後になる。精算は decided_at を変えない。したがって実際の流れで「probs が bets_log より後」は起きず、「前」は前の判定の残りだけに当たる。残る抜けは、再実行の間に PC の時計が戻された場合だけ（確かめていない。下に書いた）

### 1 周目の「確認できなかったこと」3 点目（全艇 0.0 のレースの T-5）— 修正されている
- day_report が、odds_t5 に行の無いレースについて今の判定の probs の odds_at を T-5 として check_order に渡す。odds_t5 に行のあるレースには足さないので、既存の検査の結果は変わらない（test_day_report_counts が通る）

## 修正が持ち込んだ欠陥
見つからなかった。確かめたこと：
- final_rows・day_report の比較は、どちらも parquet から読んだ時刻（タイムゾーンつき）どうし。run_settle の呼び出しは `except Exception` の中のまま（today.py は変えていない）。probs が壊れている場合の `--settle` の実測は 1 周目と同じ（`[記録拡張]` の 1 行、final は作らない、終了コードは壊れていない世界と同じ）
- day_report は bets_log に無いレースの probs を数えなくなった。bets_log が読めない日は probs_races が 0 になり、text() に「読めない: bets_log」が出る（数え方の変更で、まとめの 1 行だけに影響する）
- docs/spec.md の shadow の記述（252・272・275 行）は p_source や数え方に触れていないので、古くなった行は無い

## 確認できなかったこと
- 再実行の間に時計が戻った場合（新しい判定の decided_at が前の判定より前になる）— 試していない。そのときは前の判定の probs が使われる
- 本番の記録のリプレイ（C8 の後半）— 本体の作業。1 周目と同じく見ていない
- W2 の `after_t5`・`before_t5` は odds_t5 の表だけを見るはずなので、全艇 0.0 のレースでは W2 が ok と書いた回を day_report が順序の違反と数えることがありうる（検出する側に倒れる）— W2 の範囲。ここでは見ていない
