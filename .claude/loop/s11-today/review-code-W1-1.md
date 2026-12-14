# review-code-W1-1（code-reviewer、model fable、W1 tree 9777dec..a45865b）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 3

計算は正しい（model_blend・flat_all・boat1・market_q の全フィールドと log_loss が基点と一致、上限なしは独立の参照実装と全件一致、ミューテーション 22 件中 19 件検出）。

## 指摘
### [MAJOR] 1. 一度だけ実行の既存テスト 2 本で否定アサーションが空振り
- boatev/backtest.py:1590 の判定行が「ゲート 1 判定（model_blend_uncapped）: PASS」に変わり、tests/test_backtest.py:2131（test_gate1_writer_failure_keeps_record_and_blocks_rerun）・:2192（test_gate1_o_excl_race_loss_does_not_call_writer）の `assert "ゲート 1 判定:" not in captured.out` が部分一致しない
- 示し方：排他作成に負けたのに _print_summary を呼ぶ改変、レポート出力失敗の except 内で _print_summary を呼ぶ改変が、基点では FAILED、W1 では緑
- 選択肢：:2192 は "ゲート 1 判定" と "回収率" の不在、:2131 は "ゲート 1 判定（" と "回収率" の不在にする

### [MAJOR] 2. 判定する戦略の返還規則がテストで担保されていない
- backtest.py:918-926、tests の _uncapped_race は boat_status がすべて None・同着なし。既存の返還テスト（:614）は model_blend だけ
- 示し方：_simulate_uncapped_strategy の boat_status を None に変えても全緑
- 選択肢：上限が効かない入力で F・L・K・S・同着を含むレース列の model_blend_uncapped.bets が model_blend.bets と賭け金・払戻・is_refund・決済後残高まで一致することを確かめる。併せて initial_bankroll_yen != virtual_bankroll_yen のケースで上限なしの最大 DD の初期資金（:1122-1124 の eff_virtual）を確かめる

### [MAJOR] 3. テスト期間で 1 件も賭けられない仮想資金を受け付けてゲート 1 を消費する
- cli.py:238-246（_non_negative_int）、backtest.py:1625-1626、:1671-1676
- 仮想資金 × bet_cap_fraction が unit_yen 未満（既定 5,000 円未満、0 を含む）だと全レース below_min_unit で 0 件 FAIL が確定し、記録が作られ再実行不可
- 選択肢：(a) run_backtest で rules を作った直後（記録・モデル・データを読む前）、テスト期間に限り min(仮想資金 × bet_cap_fraction, bet_cap_yen) を unit_yen で切り捨てた額が unit_yen 未満なら ValueError（CLI は終了 2）。テストを足す (b) 既知の妥協として明記

## 確認できなかったこと
- 実データ規模での処理時間・skip_counts の分布
- 全スイートの再実行（一時コピーで関連 276 件だけ緑を確認）
- ROADMAP のゲート 1 実行手順が --virtual-bankroll に未対応（フェーズ完了時の ROADMAP 更新で直す）
- HTML の見た目

## 本体による根拠の確認
- 1：backtest.py:1590 の print 文と tests/test_backtest.py:2131・2192 の assert を確認。事実どおり
- 2：tests の _uncapped_race（2387 行〜）に boat_status の指定が無いこと、backtest.py:918-926 の resolve 呼び出しを確認。事実どおり
- 3：backtest.py:1625-1626 は _as_nonneg_int だけ。事実どおり。対応は選択肢 (a) を採る（取り消せない経路は入口で止める。CLI は ValueError → 既存の except で終了 2）
