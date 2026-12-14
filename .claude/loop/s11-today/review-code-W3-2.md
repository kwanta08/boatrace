# review-code-W3-2（code-reviewer、model fable、W3 tree d11d9cc..e39aff4、W3 全体 91691e9..e39aff4）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 2 件と同時修正の所見 3 件はすべて解消。修正が持ち込んだ欠陥なし。W3 の 2 テストファイルを e39aff4 と blob 一致の一時コピーで実行し 82 passed（全スイートは本体の 1076 passed / 1 skipped）。

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| MAJOR 1：fsync なし | 解消 | betslog.py:303-307 で書く → flush → os.fsync → 閉じて os.replace。ミューテーション 4 種（fsync 削除・書く前に fsync・flush 削除・replace の後に fsync）を test_write_fsyncs_temp_before_replace が検出 |
| MAJOR 2：--record の黙った上書き | 解消（(a)） | today.py:798-800 で前の値を控え、保存後 :836-842 で「前の記録：…→ 今回 … に置き換えた」／「前の記録と同じ」。ミューテーション 8 種検出 |
| 所見：write_day の検証が緩い | 解消 | betslog.py:267-290 `_check_log_row`。分岐ごとのミューテーション 13 種検出。decide_bet の見送りは boat=None・stake_yen=0 なので W4 で判定をそのまま行にすれば掛からない |
| 所見：書き込み後の集計失敗の表示 | 解消 | 保存までを try、表示を外に分離（today.py:820-852） |
| 所見：未使用関数 _month_status_now | 解消 | 参照なし |
| 所見：_placed_payout が win_payout_per100 だけを見る | W5 への申し送りのまま | — |
| 所見：run_record(date=datetime) の TypeError | W6 への申し送りのまま | — |

## 確認できなかったこと
- 全スイート・lint の全体再実行（W3 の 5 ファイルに限って実行）
- 停電・OS 異常終了での実ファイル状態（呼び出し順と fsync 対象の inode・サイズをテストとミューテーションで確認しただけ。親ディレクトリの fsync は無い＝model.py と同じ）
- Mac での os.fsync・ロック

## 件数に数えない所見（W4 以降への申し送り）
- W4：write_day は日付が今日より後かを見ない。今日より後の日付のファイルがあると --status は終了 1、--record は保存したうえで終了 1。--race が常に当日で書く限り起きない
- W4：today.py:100 に W2 の `_replace_atomic`（fsync なし、コールバックは Path）が残り、betslog.py の同名関数（fsync あり）と形が違う。odds_t5 と bets_log は必ず betslog.write_day 経由で書く
- W3 の表示（軽微）：today.py:794-797・:815-818 の「警告…（記録はする）」は write_day の前に出る。書き込みが失敗するとその後に「記録していない」が続く（最後の行は正しい）
- W5：_placed_payout と的中行の win_payout_per100 / W6：run_record の date の型 / ROADMAP：見送りや --race を通していない購入が記録できないことと spec「全ベットの収支ログ」の関係
