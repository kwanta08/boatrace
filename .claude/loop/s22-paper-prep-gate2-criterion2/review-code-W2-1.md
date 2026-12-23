# review-code-W2-1（W2 today の展示前、code-reviewer）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

関係するテスト 17 件を実行してすべて通過（-k "exhibit or exit_3 or parse_error or before_exhibition or canceled"）。

## 受入基準
- A5 満たす（today.py:70 EXIT_NOT_EXHIBITED、:1284-1294 _not_exhibited、:1362-1363 で ParseError より先に BeforeExhibitionError）。test_race_before_exhibition_exit3_no_record
- A5b 満たす（today.py:1370-1371）。test_race_exhibition_times_blank_is_before_exhibition
- A6 満たす（:1364-1369 は無変更）。A5 のテストの後半、既存 test_race_parse_error
- A7 満たす（cli.py:426 は無変更）。test_today_race_passes_through_exit_3
- A8 満たす（:1230-1233）。test_race_warns_before_exhibition_window
- docstring（モジュール :22-23、run_race :1171-1173）
- W1 の MINOR 1・2 は test_pageparse.py に反映済み
- 2 つの判別のどちらを外してもテストが落ちる。RACE_NOW（締切 8 分前）は 10 分の窓の内側で、警告の文言で「展示前」が通ってしまうことはない
- 差分は W2 の対象と test_pageparse.py だけ。ネットワーク・秘密情報・pickle なし。保存した today ページを読むコードは無い

## 参考（MINOR）
1. today.py:539 の `--prepare` の案内「次の手順：各レースの締切 10〜5 分前に boatev today --race <場> <R>」と :919 のコメントが旧手順のまま。s21 決定②の読み替え（展示の掲載後、締切 7〜5 分前が目安）と食い違い、10 分前の実行で展示前に当たりやすい
2. `_not_exhibited` の close_time is None の分岐と、A6 の後半のロック解放はテストで見ていない（表示だけの違い・既存 test_race_parse_error が見ている）
3. 展示前の合成ページを作る処理が 3 か所に重複（test_parse_pages.py・test_pageparse.py・today_helpers.py）
4. 全艇空の判定は欠場艇も含めて見る（plan どおり。記録として）

## 確認できなかったこと
- 全体の pytest・ruff の再実行（本体が実行済み：1,349 passed / 1 skipped、ruff 緑）
- 実際の HTTP 経路での終了 3（W3）
- 終了コードを解釈する箇所は cli.py:426・:436 だけ（boatev/・docs/ を grep）。ROADMAP:228 は W4
