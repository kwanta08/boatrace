STATUS: DONE（implementer opus/medium。返事の全文の要点を本体が写した。コミット 24c8ac3）

## 変更（すべて新規。boatev/・既存のテスト・ヘルパー・フィクスチャは無変更）
- tests/test_closesched.py（C1〜C3）：合成ページの部品（page・table_html・save_before・times_of・swap。他の 3 ファイルも使う）、実ページ 16 枚（表 12 個・注記・タブ・day_cancelled、見出しの場・日付違い → None。大村 12R 20:54＋注記、宮島 6R 12:36・7R 13:05、三国「順延」、場 03 は番組表と同じ・注記なし、T-10 のオッズ 6R 12:26、大村 12/25 18:39 で 6〜9R が is_closed・10〜12R と 1〜5R は番組表）、合成の None の場面（表なし・セル不足・R の重複や逆順・場や日付の混在・空・壊れた表）、時刻でないセル、後ろ N 個、タブの日付違い、venue_schedule（最新の読めるページ・壊れた最新を飛ばす・他の場/日/名前/shadow/pages/odds を無視・フォルダなし）、close_of・is_closed の表、CHANGED_NOTICE
- tests/test_today_close_change.py（C4〜C6）：04 3R（番組表 11:44、変更後 12:04）。11:57 に記録し close_time・見出しが 12:04（取得したページに表が無い場合も）、取得前の検査で 12:04 を過ぎていれば終了 1・要求 0、終了 4 は要求 1・ページ保存・記録なし、境目 11:56:00、縮んで過ぎていれば終了 1 でオッズを取らない、展示前の文「締切 12:04。」、C6 の両端 3 秒。C5：4 場面（記録・10 分前の警告・展示前・締切後）× 基準と 5 つの世界（表＝番組表・表なし・読めない・番組表より早い時刻だけ・closesched が例外）で終了コード・標準出力・bets_log・odds_t5・probs・要求の URL と時刻が一致
- tests/test_snapshot_close_change.py（C7）：変更後の T-10（close_time 12:04・target_at 11:54）、after_close、close_changed の 3 通り（さらに遅れた・オッズの表が番組表のまま・保存ページが無いのにオッズの表で遅れ）、古い締切の ok を取り直して置き換え、同じ締切の ok は要求なし、record_snapshot の規則 8 通り、変更なし・例外の世界
- tests/test_autorun_close_change.py（C8〜C12）：偽の runner が --race のたびに合成ページを保存（取得時刻は子の開始 + 3 秒）。C8 宮島型（12:19 終了 4 → 12:29 記録、7R 12:58、ログと jsonl）・大村型（約 1 時間）・縮む 2 通り・展示前の後に遅れ（試行 7 回）・12:25 の再起動。C9 ①順延・中止 × 試行したレースの終了 3/0 の 4 通り ②締切済み 2 レース＋後で 1 レース、6 レース続いても打ち切らない ③3 時間の境目 18:17/18:18 ④12 回 ⑤締切を直せない 2 通り。C10：世界（ページなし・表＝番組表・番組表より早い未来の時刻・例外）× 既存の決まった場面 12・乱数 10・再起動（記録済み・展示前のまま 5 回・未試行・保存ページ）、変更のある 4 場面の on/off。C11：組み直しの時刻、順延のレースの予定を外し snapshot_skip に cancelled、取り直しの子の失敗で新しい締切の child_error、窓が過ぎていれば no_slot で置き換え。C12：--plan の変更なし・早い時刻だけ・例外は全文一致、変更後の締切・順延・締切済みの表示、ファイルを書かない

## 検証（本体の再実行も同じ：logs/w0-red.txt）
- ruff check・format --check 緑（454 files）
- 全体：44 failed・1,780 passed・36 skipped・57 errors。赤は新しい 4 ファイルだけ（test_closesched 57 errors＝モジュールが無い、test_autorun_close_change 24・test_snapshot_close_change 10・test_today_close_change 10 failed＝属性が無い・挙動が違う）。1,780 = 既存 1,739 + 今のコードで緑の性質テスト 41（today C5 4、snapshot の変更なし・例外 3＋同じ締切 1＋record_snapshot 同じ締切 4＋欠測→ok 1、autorun C10 12＋10＋再起動 1＋on/off 4、C12 変更なし 1）

## 仮決めした点
1. 実ページは 16 枚（フォルダの全部）。期待値は context.md の番組表とページの表で確かめ一致
2. 文言を見るのは plan・api の文だけ（`締切が HH:MM に変更`・`（締切 HH:MM）`・`締切 HH:MM。`・`締切変更: `…`HH:MM → HH:MM`・まとめの `中止 N`・`締切済み（一覧） N`・--plan の 3 つの表示）。`[異常]` 行は行数だけ
3. 試行したレース自身が順延の読み取りで終了 0 の場合、venue_cancelled.race_ids に入るかは決めない
4. 再起動のテストで 5R の表を 12:03（記録済みが締切済みの形でも existing が優先）。起動時の `締切変更:` の行数は見ない
5. ④12 回の結末は last（最後の終了 4 → missed）。⑤も missed で試行 5 回
6. C11 の no_slot は plan 仮決め 3 のとおり（小さな遅れで取れていた T-10 の ok が今の締切の no_slot に置き換わる）
7. 共用部品は `import test_closesched as tc`

## 確認できなかったこと / 範囲外
- 合成ページの表（04・20260115 の 1R 10:45・2R 11:14）は合成 B（B260115.TXT）と同じ。既存の --race・スナップショットのテストは 04 3R・4R と 20 で表は効かない。既存の autorun のテストは 04 1R・2R を別の締切で置くが偽の runner がページを保存しないので読まれない。今後、偽の runner に合成フィクスチャのページを保存させると 04 1R・2R が遅れとして読まれる
