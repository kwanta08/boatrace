# review-plan-6（plan revision 6 に対する評価）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準（brief） | work-item | テスト・確認 | 判定 |
|---|---|---|---|
| ruff・pytest 緑 | W1〜W3・W5・W6 | A9 | 対応あり |
| 全期間 pageparse がエラー 0 日、2,535 日分 | W4＋W6（2 日）＋再実行 | A10a・A10、W6 の A5e〜A5g | 対応あり（r4 の残りは W4 の分岐で拾う） |
| 0.0 と results.status の突き合わせを report に | W4 | A11 | 対応あり |
| コミット・push・ROADMAP・vault-notes | 本体 | A12 | 対応あり |
| 天候「その他」 | W6 | test_beforeinfo_weather_other | 対応あり |
| day_canceled | W6 | test_day_canceled | 対応あり |
| K 未登録で日付タブが中止のページを飛ばす | W6 | test_pageparse.py に 3 件 | 対応あり（ただし下の MAJOR の経路はテストに無い） |

## 指摘

### [MAJOR] W6 の飛ばし判定で except 節の中から decode_page を呼ぶので、UTF-8 として読めないページだと run 全体が traceback で止まる

- 該当：§5 W6「canceled が null で `day_canceled(decode_page(page.raw))` が True なら…」、A5g
- 理由：_parse_page の ParseError には decode_page の復号失敗も含まれる（parse_pages.py:132-137、pageparse.py:266）。canceled が null のレースだと except 節（pageparse.py:342）の中で decode_page をもう一度呼び、同じ ParseError がもう一度出る。ParseError は Exception 直系（textnorm.py:8）で、run_pageparse が受けるのは _DayError・OSError・pa.ArrowException だけ（pageparse.py:417）、cli.main も受けない（cli.py:706-707）。その日をエラーの日にせず run 全体が落ち、集計行もエラーの一覧も出ない（データは壊れない）。既存の canceled=True の経路には無い、今回の改訂で入る欠陥
- 示し方：races に canceled=None の行、そのレースのページを b"\xff" にして run_pageparse を呼ぶと、戻り値 1 ではなく ParseError が上がる。plan の 3 件のテストはこの経路を通らない
- 選択肢：(a) 復号の失敗は「中止とは確かめられない」とみなしてその日をエラーに（day_canceled(raw: bytes) が復号に失敗したら False など）(b) _parse_page が復号済みの文字列を返し二重の復号をやめる。どちらも A5g のテストに「canceled=null・UTF-8 として読めないページ → エラーの日（終了 1）、traceback にならない」を足す

## 確認できなかったこと

- 2026-05-16 尼崎のオッズページのタブが「中止」であること（テスト期間のオッズページは開いていない）。オッズページにもタブがあることは期間外の odds/20240723/14_10.html:394-396 で確認、直前情報 beforeinfo/20260516/13_01.html:388-393 は「5月16日 中止」。外れていれば再実行がエラーのままで A10 で見つかる。なお §1-d の「オッズページはタブの行だけを見た」は revision 5 の W4 分岐（テスト期間のオッズページしか例が無ければ伏せたエラー文だけで判断）に手順としては沿っていない（オッズの値を見ていないなら brief の約束には反しないので指摘にしない）
- r4 の伏せたログは 0 バイト（バッファ）。仮決め 12 の照合は r4 の完了が前提
- r4 の残りの日に別のエラーの日があるか

## 確認したこと（plan の記述と一致）

- races 20260516：尼崎 13 の 12 レースはすべて canceled=None、他の 144 行は False
- beforeinfo/20250827/11_01.html:785-808：「その他」（is-weather7）、0:00現在、気温・風速など空、風向の画像も空。タブは「２日目」
- beforeinfo/20240705/11_12.html:390：タブ「２日目」
- r1〜r3 の「中止レースのページを飛ばした」行は tab4_time 系とスタート展示の並びが不正 [] の 2 種類だけ（r1 288＋279、r2 561＋522、r3 375＋358）。成功した日に「その他」は無い。r3 のエラーは 2025-08-27 の 1 件だけ
- features は天候を使わない（features.py:401、_choose_weather は風向・風速・波高だけ）
- 既存の飛ばしの仕組み pageparse.py:329-349、テスト test_canceled_race_bad_page_is_skipped（410）・test_canceled_race_good_page_is_kept（437）、helper race(..., canceled=...) で null も作れる

## 前周指摘の解消状況

revision 5 は APPROVE で引き継ぎの指摘なし。今回の改訂は revision 4 の指摘の解消状態（伏せ字フィルタ、仮決め 9 の照合、版の据え置き）を崩していない
