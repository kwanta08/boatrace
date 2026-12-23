# review-plan-1（plan revision 1、plan-reviewer）

VERDICT: REVISE（BLOCKER 0 / MAJOR 1）

## [MAJOR] 推奨案 A の判定式が、brief の「大きくずれていないこと」を見ていない。合否がずれの大きさではなく件数で決まる
- 該当：plan.md:76（案 A「…差の 95% 信頼区間…が 0 を含むこと」）、:81（推奨は A）
- 理由：brief 方針 1 は「大きく」ずれていないこと。案 A は許容幅を持たない「差が 0 と区別できるか」の検定で、件数が少なければ大きなずれでも通り、件数が増えるほど実害のない小さなずれでも落ちる。測定期間の「四分位」を補正値として記録するのに判定式で使っておらず、spec :194 の「補正値の範囲内」ともつながらない
- 示し方：中央値の差の区間の半幅は約 1/√n で縮む。真の差 δ≠0 なら件数が多いと必ず「0 を含まない」。許容幅 δ が文言に無い
- 選択肢：(i) 等価性の形（差の 95% 区間が ±X に収まる、X の決め方も書く。例：EV の余裕 9.1% に結びつける）(ii) 後の期間の中央値が測定期間の四分位範囲の中（補正値と判定式がそろい、spec の「範囲内」の字義に近い）(iii) 案 A を残し短所を書き足して推奨を見直す。補足：手順の時刻を変えたら測定をやり直す、の一文

## 参考（MINOR）
- A1 の分岐位置は元と同じで挙動は変わらない。「それ以外で order が空」の分岐は実際には到達しない（slots が空でなければ :481-488 で order が埋まるか ParseError）
- 終了 3 を足しても today.py:21 のモジュール docstring と ROADMAP.md:228（s11 W6「終了コード 0 / 1 / 2 / 130」）が古いまま
- pageparse の中止レースのログが「…: 展示前（…）」になり紛らわしい。例外の文言を中立に
- brief 方針 4（コミット・push、basetemp boatev-pytest-base-s22）が plan の WI・A12 に無い
- 仮決め 3 の「安全側」は一部の形にしか当てはまらない：スタート展示があり展示タイムが全艇空の形は今も受け付けられ、判定・記録まで進む（parse_pages.py:489-494）

## 確認できなかったこと
- 「スタート展示はあるが展示タイムが全艇空」の形が実在するか（実ページ 3 件と test_parse_pages_real には無い）。出るなら展示タイムが無いまま判定・記録する（今の挙動、範囲外）。report の発見に書く価値あり
- W3 が今日できるか（分岐があるので止める理由にはならない）。data/today/ は存在しない

## 裏付けを取った前提
- 実ページ 3 件の形（span 0 個・「スタート展示の並びが不正: []」、行と枠の検査は通る）
- parse_beforeinfo_page の呼び出しは pageparse.py:287 と today.py:1336 だけ、どちらも except ParseError（:344、:1346）
- テスト基盤（lock_spy・assert_released_after_interval・no_log・_bad_beforeinfo）
- cli._run_today は run_race の戻り値をそのまま返す（cli.py:426、既存 test_today_race_dispatch_and_validation）
- 基準 1・2 の記録（betslog.py:97-150、EV_KEEP_THRESHOLD :79）。s19 決定②と矛盾しない
