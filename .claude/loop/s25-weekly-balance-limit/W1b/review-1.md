# W1b 評価 R1（code-reviewer fable/medium。評価役はファイルを書かない設定だったので、返事の全文を本体が写した）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

対象：git diff 4fe686e 87158c8。検証コマンドで 378 passed。自作の探りで run_update / run_status を 9 場面。

受入基準 A1 は一部満たさない（指摘 1）。A2〜A15・A19・A20 は満たす（本判定の記録を書く・止める経路なし、--status は書かない・ロックも作らない、--update の順序・冪等・精算・締切前の金額の非表示・終了コードを確認）。

## [MAJOR] 1. メモが「符号＋数字」で始まる行を拒否し、plan 2.3 と spec の書き方に合う入力で --update が終了 1 になる
- boatev/weekly.py:156（_MEMO_DIGIT_RE = r"^[-+]?\d"）、:196-197。文書側 docs/spec.md:276、plan 2.3
- `+5000 入金`・`-5000 出金` が桁区切りの誤りになる。エラー文「メモは数字以外で始める」では原因が読めない。W1a 評価の参考 3 は修正を求めていない（本体が W1b に送った指示が原因）
- 選択肢：(a) plan どおり ^\d に戻す（`50,-000` は残高 50 円＋メモのまま）(b) 拒否を残し spec・plan・エラー文・テストを変える

## 参考（件数に数えない）
- weekly.py:1414：status_lines の WeeklyDataError を run_status が受けない（手で壊した bets/ で traceback）。_check_day_rows は金額の欄を見ていない
- weekly.py:908・935・1172：書き込みの OSError を受けていない（traceback で終了 1、整合は崩れない）
- weeks.json だけ消して bets/ を残すと、残った日は古い上限のまま（案内どおりなら起きない）
- 精算の時点で確定オッズが無かった行の final_odds は null のまま（損益には使わない）
- 入力に誤りがあるとき要約に「（使える行なし）」も出る

## 確認できなかったこと
- 実データでの動作（W4 の砂場）、日中の手の --status と本判定の os.replace の競合、weekly の子の起動時間（lightgbm を読む）、仮決め 1 と spec.md:281 の言い回しの差（W3 の評価に委ねる）、ruff は自分で回していない
