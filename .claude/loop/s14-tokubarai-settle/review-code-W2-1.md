# review-code-W2-1（W2、差分 b64a1aa..b64d01d、code-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

作業ツリーと b64d01d の差分が無いことを確認してから評価。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A6 today の精算（settle_rows） | betslog.py:701-703（is_win_tokubarai で判定、特払いなら per100=70、resolve には辞書全体を推奨額・実購入額の両方で） | test_betslog.py::test_settle_rows_tokubarai_pays_70_for_every_boat | 満たす |
| A7 today の通し（run_settle → run_record） | settle_rows と行の per100=70 から計算し直す today._placed_payout（docstring のみ） | test_today.py::test_settle_and_record_tokubarai_other_boat_pays_70 | 満たす |
| A9 通常レースの精算は不変（today 側） | 辞書全体を渡しても resolve は b in 辞書のときだけ買った艇の値を使う | 既存テスト。テストの変更は追加だけ | 満たす |
| 仮決め 4（K の艇も per100=70） | betslog.py:702。返還は resolve が先 | A6 テストの ("04", 1, 5): ("refund", 70)、placed=True で 500 | 満たす |
| 仮決め 5（辞書全体を渡す） | betslog.py:703 | A6・A7（入れ替えで検出を確認） | 満たす |
| §4 の古いコメント（:648-649） | betslog.py:649-651（parse_k.py:352-357 と一致） | なし（コメント） | 満たす |
| スキーマの列コメント | betslog.py:122-123（列と型は不変） | なし（コメント） | 満たす |

## 指摘
なし。

## 確かめたこと
- テストが変更を検出するか：git archive b64d01d を Temp に展開して W2 の変更を 1 つずつ戻した。辞書を買った艇の分だけに戻すと 0 == 210 等で、per100 を get(boat) に戻すと None == 70 で、新テスト 2 本とも落ちる。戻さないコピーは 147 passed。リポジトリ本体は変更なし
- 差分の外の呼び出し元（summarize_day、budget_state、month_placed_yen、today.py:706 の表示、today.py:1625）：payout_yen と result の値だけで集計し「外れなら払戻 0」を前提にしていない → 他艇の 70 円は外れ・払戻ありとして集計（仮決め 6 のとおり）
- 失敗時：is_win_tokubarai の BacktestDataError は race_outcomes の時点で同じ検査が通っており、settle_rows で出ても today.py:1603-1605 で捕まえて終了 1、bets_log は書かない
- 範囲：W2 の 4 ファイルだけ。today.py は docstring だけ
- data/today/ は無く、書き直しが要る bets_log は無い
- test_betslog・test_today・test_backtest・test_today_real で 205 passed

## 確認できなかったこと
- 全体の件数（1279 / 1）は渡された値。全体は再実行していない
- 実データでの today 経路は W3（A8）の範囲
