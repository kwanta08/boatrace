# review-code-W3-2（code-reviewer、2026-12-22、audit_btiming.py 修正 1 回目）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / MINOR: 2

前周の MAJOR 1・MINOR 6 はすべて解消。ruff 2 本（302 files）exit 0、reviewer の再実行も exit 0 で出力はバイト単位で同じ。

## 依頼の重点の確認
- audit_raw._k_row の変更（:320）は W2 に影響しない：audit_recompute.py が K の行から参照するのは finish_raw・boat・racer_id・st_raw・ex_raw だけ（boat_no・motor_no は 0 件）。テスト期間より前の K の全ファイル（1,824,432 行）で旧 [27:29] と新 [26:29] を比べ、行の採否は全行で同じ、値が変わるのは 3 桁ボートの 81,648 行だけ（26 桁目は空白か「1」）。モーター欄の 21 桁目は全行で空白で [22:24] で切り詰めは起きない。boatev/parse_k.py:66 も motor・bno を \d{1,3} で読む
- 陽性対照（:576-614）：差し替え後の値_k は v_{k+1} で節 k の結果を含み、Δ = v_{k+2} − v_{k+1} は節 k+1 の結果を反映 → リークのある値を正しく模している。端の扱いも本検定と同じ
- __pycache__ は .gitignore:3 で除外

## MINOR
- MINOR-a：T1 の注記（:182-184、txt:14）「LZH ヘッダの時刻の種類…と mtime が LZH 内の時刻であることは確かめていない（LZH は data/raw に残っていない）」は事実と違う。data/raw/B・K に LZH が 5,070 件あり、reviewer が 7z l -slt で 5 件（b240701・b240808・k241015・k250418・b250108）の LZH 内の Modified（Host OS MS-DOS）が解凍後の mtime と秒まで同じことを確認。report.md は「確かめた」と正しく書いており txt と食い違う
- MINOR-b：T3 の本検定 8 指標の結果（txt:78-140）が「## T3 の陽性対照」の見出しの下に字下げされている（:615-649）。本検定の結果を「## T3」の直下に、陽性対照を後ろに

## 確認できなかったこと
- MS-DOS 形式の時刻を 7-Zip が mtime に戻すときの解釈（JST 以外での再現はしていない）
- weight の 46 件が前日の B の仮の値かどうか（生 B の当該日の行は開いていない）
