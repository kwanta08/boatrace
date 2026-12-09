# review-plan-1（plan rev 1、plan-reviewer fable/high）

VERDICT: REVISE（BLOCKER 0 / MAJOR 2）

## [MAJOR-1] リーク防止テスト L4・L6 が、指紋による飛ばしで素通りになりうる
- 該当: L4 `test_future_days_do_not_change_features`、L6 `test_odds_and_payouts_are_not_read`、W4 の指紋の定義
- 理由: D の指紋は D の entries・races・before_info と窓の results・races のメタデータだけで決まる。D＋1 の K を足しても、odds_win・payouts に壊れたファイルを置いても D の指紋は変わらず、同じ data_dir で force なしに 2 回目を走らせると D は飛ばされ「一致」は計算し直さずに成立する。L6 の開いたパスの記録も飛ばす実行では空になる。陽性対照も L2 しかない
- 示し方: `parse.tables_up_to_date`（parse.py 206〜220 行）は渡したキーの一致だけで判定する
- 選択肢: 比較する実行は force=True か別の tmp ディレクトリで作り直し、「書き出し」件数で D を実際に計算したことを assert する。L6 は壊れたファイルを最初の実行の前に置き、記録したパスに entries・races・before_info・results が含まれることも確かめる。L8 の「変わらない」側も同じ

## [MAJOR-2] History の増分更新（窓から出る走を引く経路）を、素朴な再計算と突き合わせるテストが無い
- 該当: W2 の設計（両端キュー＋カウンタ、日ごとの寄与を引く）とテスト一覧
- 理由: 値が黙って狂うのは snapshot を日ごとに進めて一部の走だけが窓から出る経路。一覧は単発の例と境界 1 点で、どの集計値を境界で確かめるかも書かれていない。L1〜L9 でも捕まらない
- 反例: 窓から出るとき F 回数・艇番別 1 着・場×風向のカウンタのどれかを引き忘れる実装。実データ 10 日分でも出ない
- 選択肢: 決定的な合成データで snapshot を 1 日ずつ進め、6 つの集計値すべてを素朴な全走査と比べるテスト。`test_window_boundary` は 6 値すべて。W4 に途中の日だけやり直した出力が全日 --force と一致するテスト

## 重大度なし
- 「FEATURE_COLUMNS（48 列）」は表を数えると 49（基本 17＋相対 22＋履歴 4＋場 6）

## 確認できなかったこと（要旨）
- K の wind_dir が全期間で 9 値に収まるか（parse_k は `\S+`。未知の値は FeatureError なので黙って通らない）
- 2R〜11R・当日ページの weather_as_of の形（合成データでしか確かめられない）
- ナイターの閾値 18:00（11〜12 月の 10 日分だけ。薄暮・サマータイム開催は未確認）
- 全期間の所要時間とメモリ
- 仮決め 5（直近 10 走も 1 年の窓）は spec に期間の指定がなく、利用者の判断に回す項目。plan が要判断への積み先を書いていない
