# review-code-W1-1（code-reviewer、opus/high）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

W1 のパーサーは data/raw の実 B 10 日分を 1 件もエラーなく読め、schedule との一致や件数の対応も取れている。止める理由は、壊れた形の入力を ParseError にせず黙って通すことと、A1 の「cp932 で復号する」をテストが確かめていないこと。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 cp932＋NFKC | textnorm.py:17-22、parse_b.py:103-105 | test_fullwidth_header_and_digits、test_synthetic_b_values | 部分的（cp932 をテストが確かめていない） |
| A2 races・entries の全列 | parse_b.py:76-95、176-189 | test_synthetic_b_values、test_event_name_and_null_grade | 充足 |
| A4 連結列を固定幅で | parse_b.py:51-59 | test_concatenated_columns（6 ケース） | 充足（`  5100.00 12` はケースに無いが同じ処理） |
| A5（B 側）6 艇そろわない | parse_b.py:144-153 | test_missing_boat_raises | 充足（場ブロック単位の壊れは通る：MAJOR 1） |
| A8 race_id | parse_b.py:177 | test_synthetic_b_values | 充足 |

## 指摘

### [MAJOR] 途中で切れた B・場ブロックの重複・空の入力を ParseError にせず、欠けた結果や重複した結果を黙って返す
- parse_b.py:109-123（NNBEND が無くてもファイル末尾までを 1 ブロック）、:119（場コードが開始と違う NNBEND も受け入れる）、jcd の重複を調べない、レース 0 件のブロック・STARTB/FINALB の有無を調べない
- 仮決め 12「未知の形は ParseError、推測で埋めない」に反する。W3 は日単位で上書きするので、欠けた TXT で既存の完全な出力が置き換わる。重複 race_id は一意性の前提を崩す
- 示し方：`parse_b("")` は races 0、4R の手前で切ると races 3、04 の場ブロックを 2 回並べると races 36（重複 12）、`04BBGN x` は 04 を丸ごと落として races 12（schedule は 24）
- 実 B 10 日分はどれも STARTB・FINALB を持ち、NNBBGN と NNBEND の数も同じ。厳しくしても誤って止まる日は出ない
- 選択肢：(a) 閉じていない場・jcd 重複・レース 0 件の場・FINALB なしを ParseError にしてテストを足す (b) 正規に空の B がありうるなら規則を plan に書く

### [MAJOR] A1 の「cp932 で復号する」をテストが確かめていない。コーデックを shift_jis に替えても全テストが通る
- textnorm.py:22、B260115.TXT、test_parse_b.py:96-107
- 合成フィクスチャは cp932 でも shift_jis でも同じ文字列に復号される。実 B には読み方の違う `～`・`－` があり（`ふく~る 戦`）、IBM 拡張文字（`髙﨑`）は shift_jis だと U+FFFD になって ParseError
- 選択肢：decode_official の単体テスト（`b"\x81\x60"` → `"~"`、`b"\xfb\xfc"` → `"髙"`、不正なバイト → `"�"`）と、合成フィクスチャに cp932 固有の文字を入れる

## 確認できなかったこと
- レースの無い日に空や場 0 個の B が正規に配られるか
- 10 日分より外の実データの形
- 合成フィクスチャの登番：144 件中 43 件が実 B に出てくる番号と同じ（範囲 3011〜3706）。行の写しではなく氏名も架空なので指摘に数えない。範囲外（9xxx など）にすれば避けられる
- W3 との結合（未実装）

## 本体の確認と判断（2026-12-09）
- MAJOR 1：`parse_b("")` → 0、4R の手前で切った入力 → races 3 を再現。実 B 10 日分・実 K 10 日分はすべて先頭 STARTB/STARTK、末尾 FINALB/FINALK、開始と終了の目印の数が一致
- MAJOR 2：合成 B が cp932 と shift_jis で同じ復号結果になることを再現
- 方針：(a) を採る。STARTB が無い・FINALB が無い・NNBBGN が同じ jcd の NNBEND で閉じていない・jcd の重複・レース 0 件の場・NNBBGN/NNBEND 行に余計な文字 → ParseError。STARTB と FINALB の間に場が 0 個の B は空の結果（正規の休催日の形は未確認なので、空は許すが目印は必須）
- 登番の重なり：式で作った架空の番号で、氏名・成績と結びつかないので変えない（W2 の合成 K も同じ式を使っている）。発見に記録する
- 同じ構造検査を K（STARTK/FINALK、NNKBGN/NNKEND）にも入れるよう、実行中の W2 implementer に伝えた
