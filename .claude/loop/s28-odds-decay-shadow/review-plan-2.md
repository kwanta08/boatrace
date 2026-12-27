（plan-reviewer fable/medium、plan revision 2 の評価。返事の要旨を本体が写した）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

revision 2 で R1 の MAJOR 3 件は解消。修正が持ち込んだ着手を止める欠陥なし。

## 指摘（MINOR、r2 の修正に由来）
- MINOR-1 完全でない日が 1 日でも残ると、正式版を作る手段が無くなる（plan 2.4・2.5、api の run_estimate）。成績の無いレースは許容 0 件で、14 日のどこかに 1 着の無いレースが残ると自動でも手動の --official でも書けない。理由の行は [異常] にならない。選択肢：手動の --estimate にだけ完全でない日を承知で作る明示の口（coverage に complete:false が残る）、または版数を上げる改修で対応と spec・要判断に書く。加えて、期間の終わりを過ぎても正式版が無いときは summary.txt の先頭に理由を出す。
- MINOR-2 validate_params が coverage・last_settled_at_creation を必須にするか書いていない。推定期間後の起点は last_settled_at_creation が無いと決まらない。「書かれた版には必須。無ければ DecayError」と 1 行足す。

## 前周指摘の解消状況
MAJOR-1・2・3（a〜g）解消。MINOR-1・2・4・5・6・8 解消。MINOR-3（手動の --update の注意）は W4 の spec で、MINOR-7（リプレイの代替）は report で確認する扱い。
実データの照合：12/24〜26 は中止を除く 166・168・130 レースすべてに 1 着と確定オッズ（v1 は作れる）。v1 を 12/28 朝までに作れば推定期間後の起点は 12/27、自動の v2 は 01/07。

## 確認できなかったこと
設計仕様書、probe の再実行、スケジューラの上限、pytest・ruff のベースライン、偽の runner の十分さ。
