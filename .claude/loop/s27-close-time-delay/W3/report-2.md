STATUS: DONE（W3 implementer 2 周目、本 worktree。返事を本体が写した。コミット fba7e7f）

## 変更（boatev/autorun.py だけ）
- _apply（745〜748 行）：締切が変わったとき、未試行（attempts == 0）の next_time を動かさない（初回は番組表の締切 − 7 分のまま。plan rev 4）。close は直すので closed・cancelled・not_followed とスナップショットの窓は今の締切。試行済みは max(retry_after, 新しい締切 − 7 分)
- 起動時の①（_startup_closes）も同じ _apply を通る
- run_plan（1276 行）：「初回」は番組表の締切 − 7 分、「締切」は今の締切と「（番組表 HH:MM から変更）」
- モジュールの説明（28〜29 行）と _attempt の注記（643〜644 行）を rev 4 に

## 検証
- ruff 2 本 緑。4 ファイル 310 passed（前の HEAD の 5 件を含む）。全体 1,890 passed / 36 skipped
- 本体の再実行も同じ（logs/w3r2-tests.txt）。砂場 logs/sim-final-3.*：試しの一時コピーと全レース同じ、旧コードで記録したレースを落とさない、12/26 は 10 件増

## 指摘への応答
| 指摘 | 応答 | 根拠 |
|---|---|---|
| [BLOCKER] 未試行の初回を新しい締切 − 7 分に動かしている | 修正 | 6532b9e の 743-747・1273-1277 を確かめた。autorun.py:745-748（_startup_closes も通る）、:1276。注記 643-644。test_attempts_per_race_capped_at_12 は緑のまま。_snap_replan は変えていない |
| [MAJOR] docs/spec.md:266・273 の食い違い | 影響なし（本体が spec を直す） | 実装：終了 2 では読まない（629-631）、締切済みは番組表と違い取得時刻以前（closesched.is_closed）、未試行の初回は番組表の 7 分前、終了 1・タイムアウトは max(retry_after, close − 7 分)（645）、窓の過ぎたラベルは今の締切の no_slot で置き換え（_snap_replace_stale・_snap_replan） |

## 仮決めした点
- run_plan の変更のあるレースは「初回 <番組表 − 7 分>／締切 <今の締切>（番組表 HH:MM から変更）」。spec で「初回」が番組表の 7 分前であることを明記するとよい
- 前の周の仮決め ①〜⑤ は変えていない

## 確認できなかったこと
- --plan は 3 時間を超える変更でも「から変更」と出し、追わないことは出さない
- 結末の付いたレースの締切がその後さらに変わっても、そのレースのスナップショットの予定は古い締切のまま
