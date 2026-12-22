# review-code-W2-3（code-reviewer、2026-12-22、audit_recompute.py 修正 2 回目）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / MINOR: 3

前周の MAJOR（R7 の食い違いの内訳と k_self の内訳）は解消。ruff 2 本（リポジトリ全体）exit 0。reviewer の再実行（PYTHONDONTWRITEBYTECODE=1、出力は Temp、約 4 分）も exit 0 で audit_recompute.txt とバイト単位で同じ。再実行の時点で audit_raw.py の _k_row はすでに W3 の修正後（line[26:29]）で、audit_recompute.py は boat_no・motor_no を参照しない（grep 0 件）。「パースできなかった艇の行 0」も不変 → W2 の出力は W3 の修正に影響されない。

## 解消の根拠
- R7 の内訳（:1091-1104）は R8 と同じ判定（cond[1] and cond[2]）を先に当て、次に中止、最後にその他。txt:170 は 24＋108＋6＝138 で txt:169 の食い違い（k_prev→page 114 ＋ k_self→page 24）と R8 の分類（txt:257-258）に合う
- 中止のレース 6 行は processed/before_info に行が無いことを txt:171 で示す（guard を通して読む :660 → audit_raw.py:541-543）
- k_self の内訳（:1120-1127）は 1122＋24＋0＝1146
- MINOR（風向の循環の注記 txt:60、R4 の注記 txt:90）も解消

## MINOR
1. R7 の内訳の行に「その他=0」が出ない（src_diff_cnt は出てきたキーしか持たない :1103、:1141-1144）。合計で読めるが R8・k_self と書き方が揃わない → report に「その他 0」と書けば足りる
2. ラベル「中止のレース（ページの気象欄あり）」の条件（:1096-1097）は「気象欄が空のページではなく K で中止」で文言より広い。今のデータでは 6 行ともページの気象欄があるので数は正しい
3. 注記の「同じ組」は正確には「当てはめの組を含む組」（txt:196 の 1766 は当てはめの 1639 組より多い。差 127 は無風など当てはめに使わない組と推測、未確認）。注記の主旨は正しい

## 確認できなかったこと
- 1766 と 1639 の差 127 の内訳
- 出力の変更が 4 か所だけか（前回の控えなし。本体は diff で確認済み）
