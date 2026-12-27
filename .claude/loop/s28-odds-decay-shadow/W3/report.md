（W3 implementer opus/medium の返事の要旨を本体が写した。コミットは本体：a35db86）

STATUS: DONE

## 変更
- boatev/autorun.py（+49 −2）：KIND_DECAY・CHILD_TIMEOUT_SEC 600・child_args("decay") = ["decay","--update","--config",<path>]・decay_stop_path = shadow.shadow_dir(data_dir)/"decay"/"STOP"（boatev.decay を import しない）・_Day.decay()（① autorun の STOP のファイルがあれば何も書かずに戻る（stop_requested を呼ばない）② shadow/decay/STOP なら「シャドー採点は止めてある: <path>」③ 子を check_stop=False、≠0・タイムアウトは失敗の 1 行（log.line）④ 例外は「起動できない」の 1 行。log.anomaly・_usage_abort を通さない）・run_day(decay=True)：status → weekly → snap_final の枠の中で snap_final の後に day.decay()・run_autorun(decay=True) を run_day に渡す・docstring 3 行。改行は CRLF のまま
- tests/test_autorun.py（+12）：道具だけ。_decay_kw(fn, decay)、World(decay=False) の既定、World.run_day・run_autorun が decay=self.decay を渡す。既存のテストの期待値は不変（段の無い今までの動きを確かめ続ける）

## 検証
- tests/test_autorun*.py 204 passed（本体の再実行も 204 passed）、ruff 2 本 exit 0
- 全体（W1 の前）：1,904 passed・36 skipped・66 errors（errors は test_decay*.py の decay 無しだけ）

## 仮決め
- run_autorun にも decay=True を足した（World.run_autorun で段を切るため。本番の CLI は既定の True）
- World を通さずに run_day を直接呼ぶ既存テスト 3 か所（test_child_config_path_is_absolute・test_run_day_with_real_children・test_autorun_close_change_e2e の run）は段が動くが期待値は変えずに緑。test_run_day_with_real_children は W1 の後に本物の decay の子が一時ディレクトリで走る（W1 の後に確かめる）
- 段の中の順は autorun の STOP → shadow/decay/STOP
