# review-plan-3（plan-reviewer、opus/high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 指摘
なし。rev 3 の追加 2 項目（読めない TXT＋LZH なしはその日のエラー、解凍時だけ lzh ロック）は既存コードの形（fetch.py:71 の fetch_lock、download.py:94 のロック保持）と矛盾せず、テストも既存の形（test_fetch.py:327、test_download.py:338）で書ける。

## 確認できなかったこと
- Mac（開発PC）で pyarrow 26.0.1 の cp314 wheel が入るか
- parse が解凍のためにロックを持つ短い間に download を始めると、download は終了 1（データは壊れない、再実行で済む）
- extract_lzh が LzhError 以外の OSError（既存 TXT を os.replace で置き換えられない PermissionError など）を投げたとき、その日だけのエラーで済むか plan に書かれていない。download は `(LzhError, OSError)` をまとめて捕まえている（download.py:202）。実装時にテストを 1 本足すとよい
- 10 日分より外の期間の形

## 前周指摘の解消状況
| 前周の指摘 | 判定 |
|---|---|
| review-plan-2 MAJOR 1（読めない TXT＋LZH なし） | 解消 |
| review-plan-2 確認できなかったこと（download と同時の解凍） | 解消 |
| review-plan-1 の 1〜5 | 解消のまま |

## 本体の対応
- 「extract_lzh の OSError」を仮決め 13 に明記し、`test_extract_oserror_is_error` を W3 に追加。plan を status: approved にした
