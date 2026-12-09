# review-code-W2-1（W2 K の履歴、code-reviewer opus/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 受入基準の対応
- ① 選手の履歴 4 項目：`add_day`（131-189 行）・`HistoryView.racer`（238-259 行）／単発のテスト 8 本＋`test_matches_brute_force` → 満たす
- ① 場の特性 2 項目：`add_day`（151-162・183-186 行）・`HistoryView.venue`／`test_venue_*`＋brute force → 満たす
- ② 窓（D−365 は入り D−366 は入らない）：`snapshot` の cutoff（204-206 行）／`test_window_boundary`（6 値すべて）＋brute force → 満たす
- ② 同日以降の K が入った状態での参照の拒否：snapshot・add_day・古い View の RuntimeError／4 本 → 満たす
- 仮決め 5〜8 → 満たす（5 は要判断に積み済み）

## 評価役の独自確認
- ばらばらの日にだけ snapshot を取り一度に複数日を窓から出す形（30 種×days 3/7/30×last_n 1/3/10）で素朴な計算と 557 回突き合わせ、食い違い 0
- ミューテーション 13 通り（cutoff を <=、同日の sort を外す、L を平均 ST から除かない、各カウンタの引き忘れ、最初の N 走、popleft→pop、null 着順を 5、欠場を走に数える、同日の拒否を外す など）はすべてテストで落ちる
- `_naive`（テスト内の素朴な計算）は boatev.history を import せず独立に定義を実装
- 7 年分（2,391,480 走、1 日 156 レース、選手 1,600 人）を足して全走で参照：tracemalloc 有効の遅い条件で 78.5 秒、ピーク 96MB

## 指摘
なし

## 確認できなかったこと（要旨）
- 窓の走が 0 になった選手を消して作り直す経路の網羅が薄い（brute force の days=7 で 1 回だけ）。コードと 557 回の突き合わせでは正しい
- 2 場の生成器は場ごとに 0〜3 レース（plan の「1 日 1〜3 レース」と少し違う。弱まる方向ではない）
- status=K の行は race_id の日付の確認を通らない（集計に入らないので値への影響なし）
