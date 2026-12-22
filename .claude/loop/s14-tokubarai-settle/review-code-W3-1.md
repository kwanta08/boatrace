# review-code-W3-1（W3、差分 b64d01d..045c20d、code-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

差分は新規 tests/test_tokubarai_real.py（148 行）だけで A8 を満たす。新テスト 3 件はこのPCで skip されずに通り、W1・W2 の精算を外したコードでは落ちる。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A8 backtest 経路（{4: 70}、艇 1〜6 × stake 100・300 → 70・210、4 号艇だけ is_hit、is_refund 全部 False） | test_tokubarai_real.py:57-63（module scope で parse）、:66-108 | test_real_s14_backtest_tokubarai_all_boats_70（results の着順・status なし、is_win_tokubarai True、同日 2R の通常レースが従来どおり） | 満たす |
| A8 today 経路（run_settle 後に 210・350・70・lose／hit） | :111-143（log_row、write_day、run_download を monkeypatch し (D, D) の呼び出しを記録） | test_real_s14_today_settle_tokubarai[1]・[4]（unsettled_reason null、run_record(200) で 140） | 満たす |
| A8 実ファイルが無ければ skip | _need（:31-35）を fixture とテストの両方で。sevenzip_exe は 7-Zip が無ければ skip | 同上 | 満たす |
| A1（W3 分）新テストが skip しない | — | 3 passed | 満たす |
| 仮決め 1 | — | :89（boat == 4）、:140 | 満たす |
| 仮決め 4 | — | :139（1 号艇でも 70）、run_record の 140 で _placed_payout が行の per100 を使う経路まで通る | 満たす |
| §4 制約 | _cfg は data・models・reports を tmp に、日付 2020-01-06 | — | 満たす |

### 検証が効いているかの確認（リポジトリ外の一時ディレクトリ、片付け済み）
- 018ee7f のコード：backtest のテストは AttributeError: is_win_tokubarai、today[1] は assert 0 == 210 で落ちる。today[4] は通る（1 着艇は前から 70 円）
- 045c20d で resolve の特払いの分岐だけ外す：backtest のテストは (1, 100) で 0 != 70、today[1] は 0 == 210 で落ちる
- settle_rows が per100 を get(boat) のまま書けば :139・:147 で落ちる（コードを読んでの判断）
- モックは run_download だけで、run_settle の中の parse.run_parse（7-Zip で解凍）→ _read_outcomes → settle_rows → write_day の本体を通る（today.py:1513-1607）

## 指摘
なし。

## 確認できなかったこと
- 全体の pytest は未実行（渡された 1282 / 1 を前提）。新テストのファイルだけ実行
- 7-Zip の解決は config.yaml の tools.sevenzip 頼み（conftest.py）。config.yaml の無い一時コピーでは 3 件とも skip（規約どおり。ただし config.yaml が無いと skipped 1 のままは保てない）
- 同日 2R の検査（:97）は払戻の辞書が 1 艇だけと決めつけている。同着なら assert が落ちるので黙って通ることはない
