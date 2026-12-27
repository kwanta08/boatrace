STATUS: DONE（W1 implementer 2 周目。返事を本体が写した。コミット bc62ec7）

## 変更
- boatev/closesched.py：ラベル「締切予定時刻」を含む <tr> の中のセルだけを使う（ラベルの行が無ければ None）。見出しの <th> の数 − 1（先頭の「レース」）が R のリンクの数と等しいことを要求、違えば None
- tests/test_closesched_unit.py（新規 3 件）：本体 2 行でラベルの行の値、ラベルの行が 2 行目でもその行の値、2R の見出しにリンクが無いページは None

## 検証
- ruff 2 本 緑（456 files）。test_closesched + test_closesched_unit 60 passed（受入テストは無変更）
- 本体：bc62ec7 で保存ページ 1,397 枚を読み直し、f6a8f22 と同じ結果（logs/close-parse-2.txt）

## 指摘への応答
| 指摘 | 応答 | 根拠 |
|---|---|---|
| [MAJOR] 1 本体の行を <tr> で切っていない（旧 92-99 行） | 修正 | _TR_RE でラベルを含む行を選び、その行のセルだけを _TD_RE で取る。test_second_body_row_is_not_read・test_label_row_after_other_row |
| [MAJOR] 2 見出しの th の数と照合していない（旧 84-99 行） | 修正 | len(_TH_RE.findall(head)) - 1 != len(rnos) なら None。test_heading_without_link_is_none。実ページ 16 枚・合成フィクスチャ（th 3、リンク 2）は緑のまま |

## 確認できなかったこと
- 評価が挙げた「閉じない <thead が多数あると遅くなる」は、評価がマージを止める問題ではないとしているので触っていない
