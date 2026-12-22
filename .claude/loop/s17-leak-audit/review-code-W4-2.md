# review-code-W4-2（code-reviewer、2026-12-22、audit_ablation.py 修正 1 回目）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / MINOR: 2

前周の MAJOR 1・MINOR 5 はすべて解消（A0 を先頭に回し 15 項目と sha256 の不一致で rc=1・打ち切り :421-422,:453-458、揺れの幅と差 :380-403、A5/A6 の sha256 :459-461、控えの照合と上書きしない :158-167,:429-431、位置引数 :412、A0 の 12 列の分割回数 :267,:310、stderr 捕捉と保護の raise :232-259）。A7 の受入は本実行で audit_ablation.txt が exit 0 で出ることで閉じる。

## MINOR
- 揺れの幅と A0 との差の計算（:389-392、:399-402）が None を受け止めない。上限なしの件数が 0 の variant で TypeError（例外は finally を通り sha256 は出て exit 1 になるので黙っては壊れない）。実データで件数 0 はまず無い
- 整合の確認に assert が 3 か所残る（:189、:440、:444。python -O で消える。plan の起動は -O を使わない）。docstring の使い方（:3）に位置引数 repo が無い

## 確認できなかったこと
- A1〜A6 の実データでの実行（A5・A6 の sha256 が A0 と違うこと、外した列の分割回数 0）。print_table は合成した行で確認
- A0 不一致時の打ち切り経路はコードを読んで確認しただけ
- LightGBM の C 側の stderr は redirect_stderr で捕まらない（boatev の失敗理由は Python の print(file=sys.stderr) なので捕まる）
