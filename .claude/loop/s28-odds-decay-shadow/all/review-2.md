（code-reviewer fable/medium、全体評価 R2：git diff 05414fc ec1c736（docs/spec.md +4 −4、新規 tests/test_decay_guards.py 151 行）。返事の要旨を本体が写した）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

- 指摘 1（守りの分岐にテストが無い）解消：評価役が ec1c736 を一時フォルダに書き出し、報告の 5 個に境界の変異 3 個（a' today < end、b' min(rates)、c' end > today）を足した 8 個が全部赤。テストの中身も R1 で示した場面どおり（a は D1 だけ精算済み・D2 の記録なし・now=D2 23 時、b は期待値を直接 assert、c は当日の bets_log を壊して「読めない」が出ない、e は本判定側も 5 号艇を先に確認）
- 指摘 2（spec の食い違い）解消：285 行（probs の無いレースの観測）、288・290 行（--allow-incomplete と手動の手順。cli.py:578-582・decay.py:1664・1676・1733 と一致）、295 行（朝の精算の間は手で回さない）
- C4・C6・C7・C9・C11 満たす、C12 は spec を満たす（ROADMAP は差分に無い）、C13：評価役が ruff 2 本緑・pytest 1,983 passed / 36 skipped を自分で回した。新しい差分の欠陥なし
- boatev/ と保護ファイルを含む既存の decay 系テスト 6 ファイルは 05414fc から差分なし

## 確認できなかったこと
- ROADMAP（APPROVE はコード・テスト・spec に対するもの）。反映後に入れるとき、文案の revision 2 → 2.1、W1 R1 の 2 点、--allow-incomplete、spec の 3 か所（特に朝の精算の間は手で回さない）が入っているかを確かめる
- 朝の精算との衝突そのもの、本物の子のタイムアウト、成績が不正な日の毎晩の終了 1、本番ボリュームでの os.link、翌日の autorun、C14
