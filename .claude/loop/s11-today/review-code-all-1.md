# review-code-all-1（code-reviewer、model fable、全体差分 9dfcbb0..b3b5be3、結合レベル）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

作業ツリーが b3b5be3 と一致することを確認。ruff 2 本（--no-cache）緑、全スイート 1157 passed / 1 skipped（skip は既存の test_precheck.py:530、実サンプル E2E は実行されて通過）。

## 受入基準の対応（要約）
- 1a 判定は上限なしの仮想資金／1b 上限ありは参考として併記／1c 上限外しが運用に漏れない（betting.py・config.py は 9dfcbb0 と同一、today は decide_bet -> apply_bet を budget_state の状態で呼ぶだけ）／1d 一度だけ実行（否定アサーションは 3 語に増え、弱まっていない）／2 --prepare／3 --race／4 bets_log・予算の消化／5 翌日の照合 → すべて可

## 結合の観点ごとの確認結果
- W1 と運用側の分離：today 側に uncapped・virtual_bankroll・compute_stake_yen・select_candidate の参照なし。model_blend（backtest.py:820-843）と --race（today.py:1364-1374、精算は betslog.py:498-502）は同じ betting 関数を同じ順で通る
- 欠場艇：backtest は行を落とし、today は mask を渡すが、win_probs・market_probs・blend_probs はいずれも対象艇だけで正規化するので結果は同じ
- bets_log の行の意味：合成データで prepare → race 7 本 → record → status → settle → settle やり直し → 翌日の status を本物の run_* と run_parse で通した。race の行を settle がそのまま精算（lose 3・refund 3）、翌日の budget_state は「10,000 ＋ Σ(払戻 − 推奨額)」と一致、settle のやり直しは settled_at 以外同一、odds_t5 は全レース分が残る
- --prepare と --race の整合、pace_edges=True の受け渡し → テストで固定
- CLI と today.run_* のシグネチャ：cli.py:420-436 の 5 つの呼び出しを inspect.signature(...).bind で束縛でき、main() から本物の run_status・run_record・run_settle・run_race（role=dev で終了 2）に入って想定の終了コード
- docs/spec.md：変更 2 行は実装と一致
- 実行中の長期取得：__init__・config・fetch・pages・pagefetch・schedule・lzh は 9dfcbb0 と同一。import boatev.cli で読まれるモジュールは新旧とも boatev・boatev.cli だけ。odds・beforeinfo・download・parse・pageparse・features・train・precheck の help と引数の解釈は一致。差は backtest の --virtual-bankroll だけ

## W6 所見（main() から本物の run_* に入るテストが無い）の判断
件数に数えない（今の tree で継ぎ目は正しい）。ただし穴は実在：tests/test_cli.py:1079-1098 の偽関数は何でも受けるので、today.py 側でキーワード名を変えると CLI のテストは緑のまま毎日使うコマンドが TypeError になる。偽関数の中で本物に inspect.signature(real).bind(*args, **kwargs) する形を勧める（5 モード全部を固定できる）

## 確認できなかったこと
- CLI 経由の --prepare・--race（取得まで）・--settle（取得あり）の実行（取得禁止）
- 締切前の実ページの形と K(D−1) の公開時刻
- BoatEvFetchLong の次段の実際の起動（Temp での新旧比較まで）
- 別プロセス間の OS ロック、Windows でのロック外の読みと os.replace の衝突、Mac
- W1〜W6 の内部の再評価、ROADMAP・report.md（未作成）

## 件数に数えない所見
今回のコミットに入れると安い（テストだけ）：
- 上の CLI の束縛の検査
- 常時走るテストに「run_race が書いた行を run_settle が精算する」ものが無い（通しは実サンプルが無いと skip する test_today_real.py だけ）。合成の通しを `C:/Users/81901/AppData/Local/Temp/boatev-review-s11-all/chain/test_chain_scratch.py` に置いた

ROADMAP への申し送り：
- 日次損切り・月上限で見送った行には候補の p*・EV・艇が残らない（betting.py:543-558 が選別の前に返し、today.py:1026-1032 はその値をそのまま書く）。月の推奨累計が 1 万円に達した後・当日の未精算が 1,000 円に達した後の --race は「EV ≥ 1.10 だったか」が記録されない。ゲート 2 基準 1 の分母と基準 3 の件数に効く。後から再計算するには保存ページ・prepared.json・当時のモデルが要り、月 1 回の再学習で models/ を上書きすると再現できなくなる
- 当日中は未精算が損失扱いで資金が減るため、資金 10,000 円・2% 上限では 1 本目が 200 円、2 本目以降は 100 円に落ちる（合成の通しで確認）。backtest の model_blend はすぐ精算するので賭け金の分布が違う（要判断 3 の補足）
- docs/spec.md:81-82 のデータ仕様は「odds_win に T-5」「bets_log のキーは race_id, boat」のまま。実装は plan §2-5・§2-10 のとおり data/today/odds_t5/ の別ファイルと「1 レース 1 行、見送りは boat が null」。仕様に反映するかは利用者の判断
- --prepare が取るのは D−1 と D だけ。朝の時点で K(D−1) が未公開で、その日の bets_log も無い（settle が取りに行かない）と、その K は翌日以降も自動では入らない（today.py:371-398 の警告と取り込みコマンドの表示で気付ける）
- 既存の申し送りは有効：長期取得の実行中は --race が常にロック中で終了 1、この PC の config.yaml は role: exec、恒久的に精算できない行を手動で確定する口が無い、ゲート 1 手順の --virtual-bankroll 反映

## 本体の判断
- APPROVE。テストだけの 2 点（CLI の束縛の検査、run_race → run_settle の合成の通し）を今回のコミットに入れる（implementer、W6 の続き）
- ROADMAP の申し送りは ROADMAP と report へ。「見送り行に候補が残らない」は要判断 4 に、「spec のデータ仕様と実装の差」は新しい要判断として載せる
