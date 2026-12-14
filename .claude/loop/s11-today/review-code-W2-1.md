# review-code-W2-1（code-reviewer、model fable、W2 tree 1ab70e0..f719f81）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

確認済み：学習の経路との一致（窓が揃っていれば一致、K(D) を置いても変わらない）、pace_edges（既定 False は従来どおり、True は両端の待ちをテストで固定）、pageparse・features の既存挙動不変、長期取得が読み込むモジュール無変更、原子性、テストの実質（本物の run_download・run_parse を通す E2E あり）。

## 指摘
### [MAJOR] 履歴の窓の途中に K の無い日があっても --prepare は警告なしで成功し、学習と違う特徴量を作る
- today.py:472-482（検査は「K が 0 日」と「前日が無い」だけ）、today.py:397-402（表示は日数と最初・最後の日だけ）、features.py:648-661（ある日だけを足す）
- 1 日運用を休む、または長期取得（〜2026-12-08）の後に download・parse を挟まず初回の --prepare を走らせると窓に穴ができるが、K(D-1) があれば警告なしで終了 0。plan §2-6 の「影響は 1 日分」をコードが守っていない
- 示し方：place_history(1..6) と (1,4,5,6) の 2 つの世界で、後者は終了 0・警告 0 件、features_base は 144 行中 125 行が違う
- 選択肢：(a) 欠けた暦日を警告で列挙し prepared.json の history に残す（開催の無い日と取り逃しは区別できないので警告） (b) 最後に K のある日の翌日から D までを download・parse の範囲にする (c) 穴があれば終了 1

## 確認できなかったこと
- 全スイート（関連 4 ファイル 175 passed のみ）
- 実プロセス間の間隔（コードを読んだだけ）、Ctrl-C の後の間隔（plan §9-1 で承認済み）
- 実データでの挙動（公開時刻、実 7-Zip、history_view の所要時間）
- 気象の出どころ：当日の races は K の気象が null なので page か null になる（学習は k_prev が多い）。W4 と実スモークで見る点

## 本体による根拠の確認
- today.py:472-482 の検査が 2 つだけ、features.history_view が足せた日だけを返すことを確認。事実どおり
- 対応は (a) を採る：窓（D−365〜D−1）の暦日のうち K（results 1 行以上）の無い日を範囲にまとめて警告し、prepared.json の history に `missing_days`（件数）と `missing_ranges` を残す。取り込み方（boatev download --from … --to … → boatev parse --from … --to …）を表示する。終了 0 のまま（開催の無い日と区別できないため）。(b) は取得範囲が大きくなりうるので採らない（初回の数日〜数週間分の取り込みは利用者のコマンドで）
- 気象の出どころ：学習期間（2020-01〜2024-06）はページが無く k_prev（前のレースの K の気象）、当日はページの「(N−1)R時点」＝K の N−1 レースの値（s04 で 22/22 一致）なので意味は揃う。展示進入・チルト・部品交換は学習期間の大半が null で当日は値が入る（spec 時点ルール 3 の設計上の性質）→ 発見に記録
