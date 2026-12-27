VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| C1 締切一覧の読み取り | W1 | test_closesched.py（合成＋実ページ 15 枚） | 対応あり |
| C2 venue_schedule | W1 | test_closesched.py | 対応あり |
| C3 今の締切の規則（close_of・is_closed） | W1 | test_closesched.py | 対応あり |
| C4 today --race（今の締切 ≠ 番組表） | W2 | test_today_close_change.py | 対応あり |
| C5 today --race（今の締切 = 番組表は同じ） | W2 | test_today_close_change.py（5 つの世界で全文一致）＋既存テスト | 対応あり |
| C6 終了 4 の間隔 | W2 | test_today_close_change.py | 対応あり |
| C7 today --snapshot と置き換え | W2 | test_snapshot_close_change.py | 対応あり |
| C8 autorun の組み直し | W3 | test_autorun_close_change.py | 対応あり |
| C9 打ち切り①〜⑤ | W3 | test_autorun_close_change.py | 対応あり |
| C10 変更の無い日は同じ（再起動を含む）・on/off 一致 | W3 | 性質テスト＋既存テスト | 対応あり |
| C11 スナップショットの組み直し | W3 | test_autorun_close_change.py | 対応あり |
| C12 autorun --plan | W3 | test_autorun_close_change.py | 対応あり |
| C13 spec・ROADMAP | W4 | 差分 | 対応あり |
| C14 実データの読み取り・リプレイ | 本体のツール | close_parse_check.py・replay_check.py・replay_compare.py | 対応あり（動かす検証） |

## 指摘
なし。

## 確認できなかったこと
- 番組表と同じ時刻のまま中止になったレース（12/25 大村 5R、表は 17:22 のまま）は `closed` にならず、既存の規則（展示前の再試行、最大 5 回、bad に数える）で終わる。今のコードと同じ動きなので指摘にしない。見た場所：`data/today/pages/beforeinfo/20261225/24_08_183913.html` の表と context.md の番組表の締切。
- 小さな遅れで T-10 の ok が `no_slot` に置き換わる件数 — 仮決め 3 に「砂場で数えて report に書く」と代わりの案が入った。件数そのものは未確認。
- W0 のテストの一覧（plan 117 行）の C10 は「4 つの世界、on/off」のままで、再起動の場面は C10 の基準の行にだけ書かれている。W0 への指示で再起動の場面を落とさないこと。
- 合成ページの表（04 の 1R・2R）と既存テストの関係、通常日の表と番組表の 1 分単位の一致、変更前のコードとのバイト単位の一致そのものは、R1・R2 と同じく未確認（W0・C10・C14 に任されている）。テストは走らせていない。
- 本番ツリーの当日（20261227）のファイル、bets_log、odds_t5 は開いていない。

## 前周指摘の解消状況
- [BLOCKER] 変更の無い日の再起動で `is_closed` が「起動前に締切」「記録済み」を `closed` に変える — 解消。`is_closed` は表の時刻が番組表と違うときだけ True（plan 2.1・C9②、api.md 17 行）。起動時は ①締切だけ直す ②今の締切で既存の `existing`／`before_start` の判定 ③結末が無く bets_log に無いレースにだけ `cancelled`・`closed`・`not_followed`、の 3 段（2.4）。表＝番組表の日の再起動では ① で締切は動かず、② は今のコードと同じ、③ は `is_closed` が False で、旧コードと同じ結末になる。C10 に再起動の場面が入った。
