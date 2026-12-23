VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

（plan-reviewer の返答の要約ではなく要点の転記。2026-12-23、plan revision 1 に対する評価）

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| A6 today が実データで最後まで動き記録される | W3（前提 W1） | 合格の条件が書かれていない（MAJOR-2） | 部分的 |
| A7 実ページの形・公開時刻を report に | W3 | report.md | 対応あり |
| A8 spec 追記と決定記録 | W2 | spec 1 行（s20 report.md:25 と一字一句同じ）・ROADMAP | 対応あり |
| A1 締切前の実ページを final=False | W1 | test_odds_pre_close_refresh_text・test_odds_pre_close_real_sample | 対応あり |
| A2 締切後は final=True | W1 | 「無変更で通る」は誤り（MAJOR-1） | 不十分 |
| A3 形違いは ParseError | W1 | test_odds_time_marker_errors | 対応あり |
| A4 pageparse は締切前ページを拒否・出力不変 | W1 | 「既存 pageparse テスト無変更」は誤り（MAJOR-1） | 不十分 |
| A5 today の合成の通し | W1 | 既存 test_today*（helper 変更後） | 対応あり |
| A9 検証ゲート | W1 | ruff 2 本・pytest | 対応あり |

## 指摘

### [MAJOR] 1. 判定を締めると既存テスト 2 本が落ちる。plan は「無変更で通る」と書き、直す対象として挙げていない
- `tests/test_parse_pages.py:73-76` `test_odds_not_final`：「オッズ締切前」で final is False を確かめる（s04 plan:52 の契約「final 判定は呼び出し側」）。A3 と真正面から衝突
- `tests/test_pageparse.py:220-226` `test_odds_not_final_is_error`：同じ置換で「締切時オッズではない」を期待。新判定では parse_odds_page の中で「tab4_time の表示が未知」になり pageparse.py:270-271 に届かず落ちる
- 選択肢：(a) 2 本の書き換え先を W1 に明記、A2・A4 の担保欄を直す (b) s04 契約の変更を仮決めと決定に残す
- 参考：test_pageparse.py:404・:453 は新文言にも「tab4_time が 0 個」が含まれるので通る。:420・:431（発売中止）は中止の飛ばしがどの ParseError でも効くので通る

### [MAJOR] 2. W3（A6）の合格条件と、スモーク後半で別の形が出たときの分岐が無い
- A6 の担保が「report に記録」だけで合否の条件が無い。W1 は実物 1 件からの帰納なのに、W3 で新しい表示が出て全レース終了 1 になった場合の扱い（W1 に戻る／要判断・A6 未達）が無い。手順 6 で data/today/ を移すので証拠の置き場所も変わる
- 選択肢：A6 の合格条件を具体化（終了 0 が 1 件以上、bets_log の decision・candidate_boat、odds_t5 の行数を report に転記）。ParseError 再発時の分岐を書く

### 参考（重大度なし）
- §1-1「1,695 件は parse_odds_page に届く前に別処理」は事実と違う。parse_odds_page で「tab4_time が 0 個」になり中止として飛ばされている（pageparse.py:344-354、s13 plan:57 の 1,645 件）。新判定でも同じく飛ばされ、データは不変、ログの文言だけ変わる

## 確認できなかったこと
- 確認した前提：保存済み確定ページで tab4_refresh を含むファイル 0、tab4_time を含む 135,289 件はすべて `<p class="tab4_time">締切時オッズ</p>` に完全一致。実ページ 09_05.html の refreshText の `_text` は `'オッズ更新時間\n\t…\t12:17'` で plan の正規表現に合い、時点の表示以外は現行 parse_odds_page で読める（odds {1:1.3, 2:14.2, 3:7.1, 4:2.8, 6:28.5}、zero_votes (5,)）。today.py:1303-1381 の両端 3 秒待ち、--record・--status は実在。page ロックは data/raw/.locks/ の下で data/today/ の移動に影響しない
- 未確認：全件 grep はテスト期間のページの markup も数えている（値は見ていない）。s13 plan:55 はテスト期間のページを伏せたエラー文だけで判断する手順からの逸脱を report に書いていた。report にどう書くか
- 未確認：締切 1〜2 分前・発売直後の締切前ページの表示（実データ 1 件のみ）
