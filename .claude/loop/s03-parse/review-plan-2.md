# review-plan-2（plan-reviewer、opus/high）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 指摘

### [MAJOR] 「TXT はあるが読めない、LZH は無い」場合の扱いが書かれておらず、rev 1 にあったテストが消えた
- 該当: 仮決め 13 の 3 つの箇条、W3 の担保するテスト。rev 1 の `test_unreadable_txt_is_error` が rev 2 で消えた
- 理由: 決まっているのは「TXT が読める」「TXT が無い/読めない＋LZH あり」「TXT も LZH も無い」だけ。「TXT が読めない＋LZH なし」がどれにも当たらず、`else: 無い扱い` と書かれやすい。K がこれに当たると指紋が `none` に変わり、正しい results / payouts を 0 行で上書きして終了 0 になる。読めない TXT は s02 で 8 件出ている
- 取りうる選択肢: (a) 「TXT が読めず LZH も無ければその日はエラー（何も書かない・終了 1）」を足し、`test_unreadable_txt_without_lzh_is_error`（既存の出力が残ること）を戻す (b) 仮決め 12 に明示

## 確認できなかったこと
- Mac（開発PC）で pyarrow 26.0.1 の cp314 wheel が入るか
- download と同時に走ったとき、parse が古い TXT で上書きする可能性：parse が古い LZH を解凍中に download が当日・前日分を取り直して解凍し、その後 parse の os.replace が古い TXT を置き直す順序。TXT が無い/読めない日に限られ起きにくい。parse が解凍するときだけ `fetch_lock(cfg.data_dir, "lzh")` を取れば消える
- 10 日分より外の期間の形

## 前周指摘の解消状況
| 前周の指摘 | 判定 |
|---|---|
| 1. LZH だけの日が抜ける | 解消 |
| 2. 「parse は解凍しない」が spec と食い違う | 解消（読めない TXT＋LZH なしの抜けは新しい指摘 1） |
| 3. grade の推定 | 解消 |
| 4. `.part` でまとめ読みが失敗 | 解消（`.` 始まりの `.tmp` なら `pq.read_table(dir)` も失敗しないことを実際に確認） |
| 5. 合成 K に実データの形が 2 つ無い | 解消（K231209 17 場 5R の 3連複 2 行も実ファイルで確認） |

## 本体の対応（rev 3）
- 指摘 1：選択肢 (a)。仮決め 13 に 4 つ目の箇条を足し、`test_unreadable_txt_without_lzh_is_error` を W3 に戻した
- 確認できなかったことの 2 点目：parse が解凍するときだけ `fetch_lock(data_dir, "lzh")` を取り、取れなければその日はエラー（download 実行中）にした。`test_extract_lock_busy_is_error` を追加
