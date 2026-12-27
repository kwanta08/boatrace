VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| plan C4（取得前の検査は保存ページの今の締切。まだ早いは終了 4、記録なし、bets_log の close_time は今の締切） | boatev/today.py run_race（_known_close、_page_close、1245-1260 行） | tests/test_today_real.py（1 回目 終了 4 と bets_log 空、2 回目 終了 0 と close_time == page_close） | 満たす |
| plan C8 / 2.4（未試行の初回は番組表の 7 分前のまま） | autorun（本差分の外） | テストの 1 回目を番組表 - 7 分に置いて再現 | 満たす |
| 実サンプルで prepare → race → record → settle の通し | 既存 | 同テストの後半は無変更 | 満たす |

## 指摘
なし。

## チェックリスト
brief にチェックリストの項目は無い。

## 確認した点（見てほしい点への回答）
- テストの意図：prepare・record・settle・pageparse・確定オッズ照合の後半は無変更。race の部分だけを autorun の実際の呼び方（番組表 - 7 分で 1 回目、今の締切 - 7 分で 2 回目）に合わせている。
- 検査を弱めていない：削除された assert は無い（22 行追加・3 行削除のうち削除は URL 列と race_now の改名のみ）。
  - 1 回目：終了 4 と bets_log が空であること。
  - 2 回目：終了 0 と URL 列 [beforeinfo, beforeinfo, odds]。1 回目は直前情報だけ取り、オッズは 2 回目に 1 回だけ。要求の数を厳密に確かめている。
  - 追加：row["close_time"] == page_close。bets_log の締切が番組表のままに戻る退行はここで落ちる。
  - odds_t5 の中身、買いの判定、精算以降は従来どおり。
- 実装の不具合の吸収ではない：2 回目の時刻 11:00 は取得前の検査で保存ページの 11:07 を使って通る。保存ページが無ければ番組表 10:59 を過ぎて終了 1 になる。plan 2.2・C4 の設計どおりで、テストのコメントにも理由がある。1 回目の時刻 10:52 は close_now - 8 分（10:59）より前なので終了 4。これも C4 どおり。
- 本番ツリー（7-Zip あり）で自分でも実行：tests/test_today_real.py 1 passed。

## 既存
- なし

## 確認できなかったこと
- 全体のゲート（pytest 全件・ruff）— 回し直し中と聞いたので見ていない。この差分は 1 ファイルのテストだけ。
- 実サンプルの HTML の表そのものは開いていない。テスト内の assert（page_close > close）と 1 回目が終了 4 になることから、番組表との差は成り立っている。
- 本番ツリーの tests/test_today_real.py は全行が diff に出た。改行コードの違いと思われるが原因は調べていない。内容は worktree 73f5a52 と同じテストが通っている。

## 軽微（指摘ではない）
- 実サンプルの直前情報ページに表が無くなった場合、skip ではなく assert page_close is not None で落ちる。実サンプルは手で持ってくる前提なので許容できる。
