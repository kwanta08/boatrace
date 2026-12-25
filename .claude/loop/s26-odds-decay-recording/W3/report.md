STATUS: DONE（W3 implementer opus/medium。返事の全文から本体が写した。コミット e942880）

## 変更
- boatev/autorun.py：KIND_SNAPSHOT・CHILD_TIMEOUT_SEC["snapshot"]=35・SNAPSHOT_LEAD（shadow の値）・SNAPSHOT_WINDOW・SNAPSHOT_GUARD=40 秒・SNAPSHOT_SKIP="snapshot_skip"、child_args("snapshot", …)、SnapshotSlot と純粋な plan_snapshots(races, start)（窓の終わり → 締切 → race_id）、run_day・run_autorun に snapshots=True、_Day に snap_* のメソッド
  - run_races への差し込みは 3 か所：起動時の結末を決めた後に snap_plan／各周の wait_until の前に snap_until(r.next_time)／5 連続の打ち切りの break の前に _snap_active=False
  - 一日の最後：status → 週次 → snap_final → snap_report（「スナップショット …」の 1 行）→ まとめ:
  - 規則 1・2：本判定が先、始めるのは deadline − now ≥ GUARD、待つのは deadline − 窓の始まり ≥ GUARD のときだけ／3：窓の終わりが早い順に 1 本ずつ／4：1 回だけ、窓が過ぎたら no_slot／5：終了 0 以外・タイムアウトで行が無ければ child_error / timeout／6：打ち切り・STOP の後は何もしない、shadow/STOP なら子を起動せず jsonl に shadow_stop（行は書かない）／7：[異常] にしない／8：子は check_stop=False、窓までの待ちは STOP を見るだけ、day.stopped は書かない／9：予定・段・まとめをそれぞれ except Exception、例外なら普通の行に要約を残して残りをやめる。本判定の状態は読むだけ
- boatev/cli.py：_run_autorun が run_autorun(..., snapshots=True)
- tests/test_autorun_snapshot_plan.py（新規 2 件）：plan_snapshots の窓・並び・除外（締切なし・起動前に締切・記録済み・起動時に過ぎた窓）

## 検証
- ruff 2 本緑、pytest 1708 passed, 65 skipped（本体の再実行も同じ）。受入テストは書き換えていない
- 使い捨てのスクリプトで：乱数の 30 場面で子 215 本・snapshot_skip 165・STOP の場面 4 が実際に通る、最後の T-2 が週次の後・まとめの前の 1 行

## 仮決めした点
1. 予定は run_races の開始時（朝の段の後）に組む。基準は本判定が「起動前に締切」を決めるのと同じ start
2. 起動時に結末が決まっていたレース（起動前に締切・記録済み・締切なし）は予定に入れない
3. snapshot_skip：no_slot は常に、shadow_stop は jsonl だけ、子の失敗は autorun が欠測を書けたときだけ
4. まとめの行は day_report の文の後に（autorun: 予定・子・欠測を書いた・取らなかった・未実施[・例外で中止]）。STOP・打ち切りの日も まとめ: の前に出す
5. スナップショットの子の終了 2 は child_error（その日を打ち切らない）

## 確認できなかったこと
- 本物の子で Windows の起動の重さを含めて 35 秒の上限と 5 秒の余裕が足りるか
