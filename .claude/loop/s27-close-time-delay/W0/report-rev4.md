STATUS: DONE（W0 の作者に plan revision 4 の受入テストの書き直しを頼んだ返事。本体が写した。コミット 59618ff）

変えたのは tests/test_autorun_close_change.py だけ。期待値が変わった 5 件（今の revision 3 の実装ではその 5 件だけが赤、他の 47 件は緑）：
| テスト | 旧の期待値 | 新の期待値 |
|---|---|---|
| test_miyajima_delay_found_on_first_attempt | [6R 12:19, 6R 12:29, 7R 12:58]、7R 1 回 | 7R の台本に [4, 0]。[6R 12:19, 6R 12:29, 7R 12:48, 7R 12:58]、7R 2 回。締切変更の 2 行・jsonl・close・programmed は同じ |
| test_omura_one_hour_delay_moves_all_races | [1R 15:10, 1R 16:09, 2R 16:31, 3R 16:53]、2R の番組表の初回 15:34 に試行しない | 2R・3R に [4, 0]。[1R 15:10, 2R 15:34, 1R 16:09, 3R 16:19, 2R 16:31, 3R 16:53] |
| test_delay_shrinks（13:05） | 7R [12:58] | 7R [4, 0]、[12:48, 12:58] |
| test_delay_shrinks（12:50 → 番組表に戻る） | 7R [12:48] | 同じ（引数の形だけ揃えた） |
| test_restart_applies_known_changes_from_saved_pages | [6R 12:29, 7R 12:58] | 6R・7R に [4, 0]。[6R 12:25（番組表の初回 12:19 は起動前なので起動直後）, 6R 12:29, 7R 12:48, 7R 12:58] |
| test_plan_shows_changed_close | 6R「初回 12:29／締切 12:36（番組表 12:26 から変更）」、7R「初回 12:58／…」 | 6R「初回 12:19／締切 12:36（番組表 12:26 から変更）」、7R「初回 12:48／締切 13:05（番組表 12:55 から変更）」 |

検証：ruff 2 本 緑（457 files）、tests/test_autorun_close_change.py 5 failed / 47 passed（赤は上の 5 件）

仮決め：再起動の場面では、その起動の中でまだ試行していないレースを「未試行」として扱う（番組表の初回が起動前なら起動直後に試し、まだ早ければ終了 4）。偽の子は遅れたページに当たる試行で終了 4 を返すよう台本に足した
見直したが変わらないもの：C11 test_snapshots_follow_new_close（スナップショットの時刻は同じ）、C10 の on/off、C9 の場面（初回はもともと番組表の 7 分前、または 1 レースだけ）
