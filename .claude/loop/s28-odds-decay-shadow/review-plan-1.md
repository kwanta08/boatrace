（plan-reviewer fable/medium、plan revision 1 の評価。返事の全文を本体が写した）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 3 / 既存: 0

不変条件を直接破る箇所は見つかりませんでした。autorun の段の位置・失敗の扱い・HTTP なし・別ファイルへの記録・版を上書きしないことは、plan と api のとおりなら守れます。REVISE の理由は、漏れの検査の穴、凍結の前提になる「精算済み」の弱さ、W0 が先にテストを書くのに決まっていない定義、の 3 点です。ファイルは変更していません（実データの写しは読み取りだけで照合しました）。

## 受入基準の対応

| 受入基準（brief） | work-item | テスト | 判定 |
|---|---|---|---|
| 分布レポート（3 母集団・層別・除外件数・実測の再現） | W1・W2 | C10・C11 | 対応あり。除外の分類に食い違い（MAJOR-3 e） |
| M1/M2 の推定、版つき JSON、凍結 | W1・W2 | C5・C6 | 対応あり |
| 暫定版 → 正式版の段取り | W2・W4 | C7・C12 | 対応あり。精算済みの定義が弱い（MAJOR-2） |
| シャドー選別（EV_hat ≥ 1.10）と採点 | W1・W2 | C4・C8 | 対応あり |
| M0 を同じ母集団・期間で並行集計 | W1 | C4・C9 | 対応あり。指標の定義が未確定（MAJOR-3 a〜c） |
| autorun の一日の最後、失敗で止めない、STOP | W3 | C2 | 対応あり |
| 本判定不変（リプレイ一致） | 全体 | C1・C2・C14 | 代替（MINOR-7） |
| リーク検査（締切前の検査を含む） | W1 | C3 | 検証に穴（MAJOR-1） |
| spec・ROADMAP・昇格条件 | W4 | C12 | 対応あり |
| pytest・ruff | 全体 | C13 | 対応あり |
| 反映と翌日の確認 | 本体 | C14 | 対応あり |

## 指摘

### [MAJOR-1] 「構造で漏れを防ぐ」が成り立たず、C3 のテストでも検出できない
- 該当：plan 2.7 の最後の行（120 行目）、C3（171 行目）、api.md 129–131 の `select_day(date, bets, t5, probs, …)`。
- 理由：`select_day` に渡す `bets` は bets_log の行そのもので、精算後は確定オッズと成績の列を持ちます。`betslog.py:132–145` に `final_odds`・`result`・`finish`・`win_payout_per100`・`payout_yen`・`status`・`race_canceled` があり、`settle_rows`（`betslog.py:718–790`）が買いの行に書きます。後から足した版の select は必ず精算後の bets_log から作るので、「引数に確定オッズ・成績が無い」は事実と違います。
- 示し方：`select_day` の中で `row["final_odds"]` や `row["result"]` を参照する実装を書いても、C3（odds_win・results のファイルを変えて select が同じ）は緑のままです。
- 選択肢：(a) `select_day` の入口で bets_log の列を判定時点の列だけに絞る（race_id・date・close_time・decided_at・decision・skip_reason・boat・candidate_boat・p_final・odds_at_bet・ev・rules_json）。(b) C3 に「精算前の行と `settle_rows` 後の行で `select_day` の結果が同じ」「精算の列を任意の値に変えても同じ」を足す。両方入れるのが確実です。

### [MAJOR-2] 「精算済み = odds_win に final が 1 行以上」は凍結の条件として弱い
- 該当：plan 2.1（39 行目）、2.5（90–92 行目）、api.md 88–89 の `DayRecords.settled`、274–275 の `run_estimate`。
- 理由：朝の段取りは、確定オッズの取得が失敗しても異常の行を書いて先へ進みます（`autorun.py:458–459`）。精算が終わらなくても進みます（`autorun.py:472–475`）。つまり final が一部のレースだけの日や、final はあるが成績が無い日が起こりえます。この日は plan の定義では精算済みで、正式版の自動作成が走ります。版は作り直さない規則なので、欠けたデータで凍結されます。成績が無いと除外の 1・2・4（canceled・tokubarai・absent）も黙って効きません。
- 示し方：写しの 12/27 は final が 0 行なのに `race_outcomes` は 192 件返します（races の番組由来で、results は空）。成績の有無は「outcomes にあるか」では分かりません。合成で、期間の最終日の final を半分のレースだけにして `--update` を回すと official が書かれます。
- 選択肢：凍結（`--estimate` と自動の正式版）にだけ厳しい条件を置く。例：その日の bets_log の全レースが「中止」か「results に 1 着あり」、かつ候補の final_missing が一定割合未満。満たさなければ作らず理由を 1 行出す。少なくとも、日ごとの final のあるレース数 ÷ bets_log のレース数と、成績の無いレース数を版の JSON に入れ、しきい値を plan で固定する。採点と集計は作り直せるので、今の定義のままで構いません。

### [MAJOR-3] W0 が先にテストを書くのに、テストの期待値が一意に決まらない定義がある
- 該当：plan 2.2・2.3・2.6・2.9、api.md 139–157・233–249。
- 理由：W0 と W1 は別の実装役が api.md から書くので、下が決まっていないと食い違って手戻りになります。
  - a) `METRICS.races` の数え方が無い。その期間の bets_log のレース数か、そのモデルの select の行数か。欠測率の分母でもあります。
  - b) `mean_ev_t5`・`mean_ev_hat` の対象行が無い（選別した行か、scored の行か）。キャリブレーションは分子が scored だけなので、分母も scored の行で取ると明記が要ります。
  - c) 期間の「同じ日の集合」の条件が無い。精算済みかつ select のある日か、bets_log のある日か。select の無い日（STOP 後の追いつき前）の扱いも要ります。
  - d) `no_outcome`（2.2 の 6、2.8）の「成績が無い」の判定が無い。12/27 の例のとおり、`betslog._unsettled_reason`（`betslog.py:696–715`）と同じ「中止でなく results が空、または 1 着なし」と書く必要があります。
  - e) 除外の例が順序と合わない。2.6 と api.md 173 は 202612251509 の 5 号艇を `final_missing: 1` としますが、このレースは写しで `canceled=True` です。2.2 の順では `canceled: 1` になり、C10 の実データのテストが例のとおりに書かれると赤になります。件数 262 は変わりません。
  - f) 「全艇」の母集団（2.3「T-5 が priced の全観測」）と `t5_*` の除外（2.2 の 3）の関係が無い。
  - g) M0 の EV が bets_log・probs の `ev` 列（float）か、`Decimal(str(p)) * Decimal(str(odds))` の計算し直しか。`betting.py:386–387・406–413` は後者です。後者と明記してください。
- 選択肢：plan 2.9 と api.md 4 節に 1 行ずつ足す。e は 2.6 と api.md の例を `canceled` に直す。

### MINOR（着手は止めない）
1. 正式版を作った夜の順序：`run_update` は select → scored → 正式版 → summary の順。正式版の作成を select の前に置けば、作った夜の v2 の select が 0 行になる問題が解消します。
2. out_of_sample の起点：過去の期間で手で作った版は、作る時点で結果が見えていた日が推定期間後に入ります。版の JSON に作成時点の最後の精算済みの日を持ち、起点を遅い方にするか、summary に印を付ける案があります。
3. 手動の `--update` は当日のファイルを読む：weekly（`weekly.py:1215`）と同じ露出で、autorun の中では直列なので問題ありません。spec に「手で回すのは `まとめ:` の後」と書いてください。
4. autorun の STOP と decay：`snap_final` の間に置かれた STOP は `day.stopped` を立てません（`autorun.py:889–898`）。`decay()` が自分で `stop_path` を確かめる必要があります。C2 に 1 ケース足してください。
5. 版数の付け方：「既存の最大 + 1」は、検査に落ちたファイルも数えてください。手で消した版を同じ番号で作り直すと select の param_version と中身がずれるので、select に出た版数も最大に含める案があります。`write_params` は排他作成で、`run_estimate` も decay.lock を取ってください。
6. 欠測率の定義：分子の final_missing・stale は選別の行、分母はレース数です。選別が少ないモデルでは、選別の 1 割が採点不能でも 2% を切ります。選別後に欠場した艇も欠測に入ります。
7. リプレイ一致の代替：C1（差分 0 とファイルの hash）と C2 で代えています。妥当ですが、代えた理由を report に明記してください。
8. ロックの置き場：不変条件は「記録は `shadow/decay/` だけ」ですが、ロックは `data/today/.locks/decay.lock` です。state の文言に例外として書いてください。

## 見てほしいと言われた点
1. brief の抜け：ありません。
2. 漏れと凍結：枠組みは守れます。穴は MAJOR-1・MAJOR-2 と MINOR-1・2・5。
3. autorun：位置・`check_stop=False`・`_usage_abort` を通さない・`log.line` だけ、で本判定の子・`[異常]`・終了コード・`まとめ:` は変わりません。600 秒は `まとめ:` を最大 10 分遅らせるだけ。穴は MINOR-4 だけ。
4. 定義：MAJOR-3。M0 と本判定の一致は写しで照合し、12/26 の 130 レース・12/27 の 192 レースで不一致 0。締切以後の判定も 4 日間で 0 件。
5. work-item：妥当。W0 は MAJOR-3 を直してから起動してください。

## 確認できなかったこと
- 設計仕様書（帯の事前固定、6.3 節の昇格条件）— リポジトリに無い。
- brief の実測値のうち中央値・保持・T-2 の再現 — probe_brief.py は読んだが再実行していない。件数と除外の内訳だけ照合。
- タスクスケジューラ側の実行時間の上限、pytest・ruff のベースライン、偽の runner が C2 の比較に足りるか — 見ていない。
