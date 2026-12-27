STATUS: DONE（implementer opus/medium。返事の要点を本体が写した。コミット 18d8663）

## 変更
- boatev/today.py：EXIT_TOO_EARLY = 4・CHANGED_CLOSE_LEAD = 8 分、docstring。補助関数 _changed_text・_known_close・_page_close・_check_changed_close・_check_reverted_close。取得前は保存ページからの今の締切（例外は番組表、表示なし）。取得後は decode 直後に表を当て、今の締切 ≠ 番組表のときだけ ≥ 今の締切 → 終了 1、< 今の締切 − 8 分 → 終了 4、間 → 「〜は締切が HH:MM に変更（番組表 HH:MM）。変更後の締切で判定する」1 行と以後の close_time。終了 4 は _race_locked の中（finally の間隔）
  - 変更の無いレースの経路と分かれる行：取得前 1242 行 known_close → 1245 行 `elif known_close != close_time:`（変更なしは else 以下が変更前のコード）。取得後 1488 行 close_now → 1489 行 `if close_now != programmed:`・1505 行 `elif known_close != programmed`（変更なしはどちらも通らない）。増えるのは保存ページの読み取りと取得ページの表のパースだけ
- boatev/snapshot.py：ctx.programmed、ctx.close_time = 今の締切（318 行、例外は番組表）。「既に取得済み」は ok の close_time が今の締切と同じときだけ（328 行）。締切時オッズの検査の後にオッズページの表で違えば close_changed（418 行、ページは保存）
- boatev/shadow.py：REASON_CLOSE_CHANGED。record_snapshot は既存の行の close_time が新しい行と 1 つでも違えば置き換える（344 行）。同じなら s26 の規則
- boatev/cli.py：終了コードの説明が無いので変更なし

## 検証
- ruff 2 本 緑。指定 7 ファイル 264 passed。全体 1 回目 25 failed（24 は W3 の範囲、1 は tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it：単独と 2 回目の全体では緑。同時刻に W1 の評価役・W3 も pytest を回していた）
- 「戻った」経路は作業ツリー外の一時テストで確認（終了 1・要求 1・記録なし）
- 本体の再実行：24 failed（すべて test_autorun_close_change＝W3 の範囲）/ 1,860 passed / 36 skipped（logs/w2-tests.txt）

## 仮決めした点
1. 終了 4・変更後の締切での終了 1・取得前の警告の文言（テストが求める「締切が HH:MM に変更」を含む）。判定に進むときだけ案内を 1 行
2. plan に無い場合を足した：保存ページでは遅れていたが取得したページでは番組表に戻っていた → 今の締切は番組表なので plan では検査を飛ばすが、取得前の検査は遅れた締切で通しているため番組表の締切後の判定・記録がありうる → 取得時刻が番組表の締切以後なら終了 1（_check_reverted_close。known_close != programmed のときだけ通る）。まだ早いの検査はかけない
3. record_snapshot は close_time が「1 つでも違う」とき置き換え（同じ ctx から作るので実際は全行同じ）

## 確認できなかったこと
- test_lzh の 1 回だけの失敗の原因（並行の pytest の干渉の可能性）
