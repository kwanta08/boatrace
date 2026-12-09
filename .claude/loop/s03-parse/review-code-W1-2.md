# review-code-W1-2（code-reviewer、opus/high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 2 件はどちらも解消。実 B 10 日分を今回のコードで読み直すと全日 ParseError なし、schedule.races_from_b_text とレースの集合が全日一致、race_id も全日一意。W1 のテスト 30 件は通る。全体は 324 passed / 1 skipped / 1 failed（既知の test_pins_match_installed）。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 cp932＋NFKC | textnorm.py:17-22、parse_b.py:106-108 | test_fullwidth_header_and_digits、test_decode_official_uses_cp932、test_cp932_only_characters_in_fixture | 充足（shift_jis に替えると落ちる） |
| A2 races・entries の全列 | parse_b.py:78-97、204-217 | test_synthetic_b_values、test_event_name_and_null_grade | 充足 |
| A4 連結列 | parse_b.py:52-61 | test_concatenated_columns、フィクスチャの 04 5R | 充足 |
| A5（B 側） | parse_b.py:172-181 | test_missing_boat_raises | 充足 |
| A8 race_id | parse_b.py:205 | test_synthetic_b_values | 充足 |

仮決め 3・4・5・7（実データの進入固定 43 件すべて True、race_name から末尾の「進入固定」が外れる）・12・14 を実装とテストで確認。

## 指摘
なし。

## 確認できなかったこと
- lint：`ruff check .` が tests/test_parse_k.py:321 の E501 で赤（W2 の範囲）
- FINALB より後ろの行も読み進める（余分に読む向き。実 B は FINALB が末尾なので影響なし。指摘に数えない）
- 場ブロックの外のレース見出しや選手行は黙って読み飛ばす（parse_b.py:122-124。実データでこの形は見ていない。指摘に数えない）
- レースの無い日の B の正規の形、10 日分より外の形、W3 との結合

## 前周指摘の解消状況
| 前周指摘 | 判定 |
|---|---|
| MAJOR 1：途中で切れた B・場ブロックの重複・空の入力 | 解消（parse_b.py:111-150、test_structure_errors_raise 14 ケース、前周の再現入力はすべて ParseError） |
| MAJOR 2：cp932 をテストが確かめていない | 解消 |

## 本体の確認
- E501 は再現しなかった（評価の後に本体で `ruff check` を W1・W2 の 5 ファイルと全体にかけて All checks passed）。W2 の implementer が作業を終える直前の一時的な状態を見たものと判断
