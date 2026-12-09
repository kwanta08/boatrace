# review-code-W4-1（W4 features コマンドとリーク防止テスト、code-reviewer opus/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 受入基準の対応（要旨）
- ① 書き出し・飛ばし・CLI：run_features・_plan_day・_inputs_sha・_build_and_write、read_processed、cli → 満たす
- ① 日ごとのエラー・打ち切り：before_info 無し・古い before_info・races 無し・窓の日が読めない（3 通り）・想定外の入力（7 通り）→ 満たす
- ② 履歴・場は前日までの K だけ：`_KDays.window`（bisect_left(date) で D を除く）、「D を作ってから D を足す」、snapshot の拒否／L1〜L5 → 満たす
- ② 結果列とオッズを使わない：races は canceled を読まない列指定、odds_win・payouts はどこからも開かない／L1・L6（開いたパスの記録と陽性対照）・L7 → 満たす
- ② 気象は締切前の観測だけ／L8 → 満たす
- ② 展示進入・チルト・部品交換は page の期間だけ／L9 → 満たす
- L1〜L9 はどれも別の tmp ディレクトリで初めて run_features を回し、書き出しと終了 0 を確かめてから比べている（飛ばしで素通りしない）

## 評価役が一時コピーで壊した実装（20 通り、すべてテストが落とした）
同日の K を履歴に入れる／窓 366・364 日／気象で自分のレースの K を先に使う・後のレースを見る／page の時刻条件なし／k_proxy の気象を使う／payouts を読む・odds_win のメタデータを指紋に読む／canceled を反映／部品交換 null→0・k_proxy のチルトを埋める／指紋から before_info・窓の日・メタデータ・FEATURES_VERSION を外す、窓を 30 日に縮める／kproxy_src の照合を外す／履歴を窓の最後の 3 日しか足さない

## 指摘
なし

## 確認できなかったこと
- 想定外の例外の素通り：`History.add_day` の ValueError（窓の日の results の race_id がその日付のものでない）と、列の欠けた entries での build_day の KeyError を捕まえておらず、終了 1 の集計を出さずトレースバックで落ちる（features.py 642〜643 行、_build_and_write）
- Ctrl-C で一時ファイルが残らない経路：test_exit_codes は pq.write_table の前に KeyboardInterrupt を投げるので write_tables の finally は通らない（共有部品で test_parse・test_pageparse が担保）
- 全期間での経過時間（_KDays は範囲にかかわらず全期間の K のメタデータを最初に読む）
