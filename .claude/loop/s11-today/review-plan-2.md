# review-plan-2（plan-reviewer、model fable、plan revision 2 に対して）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

（コードを読んだだけの評価。前周の 3 件はすべて解消、新しい BLOCKER・MAJOR なし）

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| BLOCKER 起動をまたぐ 3 秒間隔 | 解消 | §2-8 で page ロックを取った直後と放す前に待つ。ページを取る経路（pagefetch・precheck・today）はすべて page ロックを取るので両端の待ちで間隔が保たれる。LZH も pace_edges で同じ形 |
| MAJOR 1 仮想資金が黙って 10,000 円 | 解消 | --period test は --virtual-bankroll 必須、skip_counts と last_bet_date を出す |
| MAJOR 2 全期間の再生が設定変更に弱く資金が戻らない | 解消 | 当月の行だけを検証し直さず集計、資金は月ごと、行に bankroll_yen と rules_json |
| 1 着なしのレース | 解消 | unsettled_reason="no_winner" |

## 付帯（着手は止めない。plan の文言とコード評価で固定してほしい点）
1. 放す前の待ちを失敗の終了にも掛ける（要求を 1 件でも出したら finally で待つ）。test_race_http_or_title_error にも「放すまで 3.0 秒以上」を足す。pace_edges も同じ
2. run_prepare／run_settle が pace_edges=True を渡していることをテストで固定する
3. 既存のテスト期間のテスト（tests/test_backtest.py の confirm_gate1=True の呼び出し 12 か所、tests/test_cli.py の --period test --confirm-gate1 を通すテスト）に仮想資金の引数を足す必要がある。更新の列挙に含める（検査を弱める変更ではない）
4. cli.py の _run_today は遅延 import にする（先頭で boatev.today を読むと beforeinfo の段が読み込むモジュールが増える）

## 確認できなかったこと
- 締切前のオッズページの形、当日の気象の時点表記、K(D−1) の公開時刻（実データでしか確かめられない）
- no_winner の行の後始末（手で確定する口は無い。今回は妥当）
- 長期取得が odds を保持している間の --race は毎回終了 1（意図どおり）。ペーパートレード開始手順に「長期取得を止めてから」と書くこと
- odds の段が実装中に終われば beforeinfo は編集途中の cli.py を読みうる
