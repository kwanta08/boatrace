STATUS: DONE（W0 implementer opus/medium。報告ファイルへの書き込みは implementer のツールに拒否されたので、返事の全文から本体が写した）

## 変更（worktree C:/Users/81901/boatev-s26-wt、boatev/ は触っていない）
- tests/test_shadow.py（新規、31 件）：C1・C2・C3・C5・C7・C8、plan 2.1・2.2
- tests/test_snapshot.py（新規、25 件）：C4・C5・C9。本物の HTTP 要求を出したら落ちるガード
- tests/test_autorun.py：World に snapshots（既定 False。inspect.signature で受け付けるときだけ渡す、受け付けないのに True なら pytest.fail）。既存の期待値は不変（差分は import 3 行・`_snapshots_kw`・World の 2 メソッドの呼び方）。末尾に s26 の節 58 件
- tests/test_cli.py（末尾に 9 件）：today --snapshot の振り分け・引数の誤り・--date・排他、autorun がスナップショットを有効にして呼ぶ
- tests/today_helpers.py：部品の追加だけ（build_race_base・copy_race_base・snapshot_rows）

## 検証（implementer）
- ruff check / format --check：緑（414 files）
- pytest：58 failed, 1558 passed, 65 skipped, 64 errors（91 秒）。既存はすべて通る。新しいテストで緑は test_real_child_killed_on_timeout_releases_page_lock だけ（今の subprocess_runner で成り立つ回帰テスト）

## 新しいテストと赤の理由
- test_shadow.py：全件 ERROR（autouse fixture が boatev.shadow なしで pytest.fail）
  - test_paths_and_schemas（2.1・2.2）、test_shadow_lock_is_exclusive、test_race_buy_records_all_boats（C1・C2）、test_race_records_all_boats_in_each_case（日次損切りの候補・候補なし・0.0・欠場・0.0 と欠場・全艇 0.0）、test_race_below_min_unit_records_candidate、test_race_rerun_replaces_race_rows、test_race_shadow_failure_does_not_change_main_record（write_raises・lock_held × buy・skip、C7）、test_replay_main_record_identical_with_and_without_shadow（C8、6 レースを shadow あり・no-op・毎回失敗の 3 世界）、test_settle_joins_final_odds_for_all_boats・test_settle_takes_p_final_from_probs・test_settle_without_final_odds_writes_no_join（C3）、test_settle_join_failure_does_not_change_settlement（C7）、test_missing_rows_shape・test_record_snapshot_rules・test_write_probs_replaces_only_that_race（2.1）、test_check_order_accepts_monotonic・test_check_order_detects_violation（5 場面、C5）、test_day_report_counts（2.6）、test_reason_constants
- test_snapshot.py：全件 ERROR（fixture が boatev.shadow・boatev.snapshot なしで pytest.fail）
  - test_snapshot_ok_records_six_boats（T-10・T-2、C4・C9）、test_snapshot_ok_exists_makes_no_request、test_consecutive_snapshots_keep_page_interval、after_close・after_t5・busy・no_race/no_close_time、test_failure_after_request_is_missing_and_waits（http_error・http_status・bad_page・parse_error・closed）・test_save_error_is_missing_and_waits、test_fetched_after_close_is_not_ok・test_t10_fetched_after_t5_written_meanwhile_is_not_ok・test_t2_fetched_before_t5_is_not_ok（C5）、test_missing_replaced_by_later_ok、test_ctrl_c_exits_130_without_waiting、test_dev_role_exits_2_without_request・test_bad_args_exit_2_without_request（4 場面）、test_snapshot_never_writes_main_records
- test_autorun.py（追加分）：test_snapshot_constants_and_child_args（AttributeError）、test_snapshots_on_by_default（KeyError）、test_snapshot_children_around_main_judgement、test_on_off_same_main_fixed_scenes（12 場面）、test_on_off_same_main_random_scripts（30 場面、種 20261225〜20261254）、test_autorun_writes_missing_only_when_child_left_no_rows、test_no_slot_when_window_is_taken_by_main_judgement、test_no_snapshot_rows_after_abort_or_stop（以上 pytest.fail：snapshots の引数なし）、test_shadow_stop_file_skips_snapshot_children_only、test_snapshot_exceptions_do_not_touch_main（corrupt_table・runner_raises・record_snapshot・missing_rows・read_day・day_report・plan_snapshots。pytest.fail：shadow なし）、test_real_child_killed_on_timeout_releases_page_lock（緑）
  - on/off で比べるもの：スナップショット以外の子の (cmd, 開始, 終了, 上限)・[異常] の行（時刻つき）・終了コード・ログの最後の行（行頭の時刻を除く）。on ではさらに：子が重ならない・窓の中で始まる・次の本判定の子まで 40 秒以上・(レース, ラベル) ごとに 1 回・STOP の後は子を起動しない
- test_cli.py（追加分）：test_today_snapshot_dispatch・test_today_snapshot_rejects_bad_args（5）・test_today_snapshot_rejects_date・test_today_snapshot_is_exclusive_with_other_modes（ERROR）、test_cli_autorun_enables_snapshots（KeyError）

## 仮決めした点
1. odds_page・page_file は Path(値).name が保存ファイル名と一致すれば通る
2. 3 表の close_time と missing_rows(close_time=) は dt.time
3. run_snapshot は締切を processed の races だけから読む
4. 取得時刻は now ≤ fetched_at ≤ now+5 秒、ファイル名はその JST の HHMMSS
5. 欠測はどの理由でも終了 0
6. page ロックは fetch.fetch_lock をモジュールの属性として引く。save_error はページの置き場の場所にファイルを置いて起こす
7. autorun は shadow.record_snapshot・shadow.day_report・autorun.plan_snapshots をモジュールの属性として引く。この 3 つと runner の例外では例外の文がログに普通の行で残る。missing_rows・read_day の注入は呼ばれなければ素通り
8. snapshot_skip は autorun が書いた欠測か取らなかった分だけ（集合の一致まで確かめる）
9. final：probs の無い日は役の艇だけ p_final と p_source="bets_log"、他の艇は両方 null。joined_at は精算の時刻。probs のあるレースはそのレースの行だけを見る
10. day_report は (レース, ラベル) を 1 と数える。snap_ok に無いラベルは 0
11. check_order の違反の文に race_id を含める
12. --race の [記録拡張] の行に「本判定」を含める
13. CLI の引数の誤りは return 2 と SystemExit(2) のどちらでも。--date の誤りは標準エラーに --date
14. on/off の STOP：子の最中に当たるときは子の中で、その子の開始時刻に置く
15. 乱数の台本は random.Random(f"{seed}|{cmd}|{n}")（on と off で本判定の子の結果が同じ）
16. test_today の部品（expected_race・run_race・log_rows・settle_tables・place_final_odds など）を import

## 確認できなかったこと
- 状態 unlisted は試していない（合成ページから艇の行を消す部品が無い。定数の値だけ）
- 実装の後に緑になるかは未確認。今のコードと使い捨てのスクリプトで、リプレイの 6 レースの判定（bet・no_qualifying_candidate・bet・bet・bet・daily_stop_loss の候補つき）、別々の 2 世界で --race の出力・bets_log・odds_t5・精算の出力が完全一致、off 同士で固定 12・乱数 30 場面の結果が一致すること、を確かめた
