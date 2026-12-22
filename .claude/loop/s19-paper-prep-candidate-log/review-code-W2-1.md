# review-code-W2-1（W2 差分、code-reviewer）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0 / MINOR 2）

受入基準 A1〜A7・A9・A13・A14 をすべて満たす。比較相手は today の内部を通らない `expected_race`（decide_bet を直接呼ぶ）。A5 の「--record 04 3 が出ない」の否定の検査は、買いのときに出ることが別テスト（:1368）で示されているので意味がある。A7 の patch は decide_bet が select_candidate を呼ばないので `_skip_candidate` にだけ効く。A14 は numstat `1 0`、足した行は plan §2-5 と完全一致。betting.py・backtest.py は無変更。差分の外の呼び出し元（_race_log_row・_skip_candidate は 1 か所、select_candidate の他の呼び出し元、_decision_line、summarize_day、upsert_decision）を壊していない。W1 の API の使い方も正しい。規約（候補を買い目として出さない、ネットワークに出ない、pickle 不使用）に沿う。

- [MINOR] `tests/test_today.py:2761-2775` settle の旧形式テストが、上書き後に candidate_boat が無いこと（本当に旧形式）を確かめていない（--race のテスト :2733 にはある）
- [MINOR] `boatev/today.py:1014` `_race_log_row` の docstring 1 行目「decide_bet の結果をそのまま」が、候補つき見送りの行（p_final などが候補艇の値）と食い違う
