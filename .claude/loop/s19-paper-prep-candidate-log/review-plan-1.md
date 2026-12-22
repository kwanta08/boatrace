# review-plan-1（plan revision 1、plan-reviewer）

VERDICT: REVISE（BLOCKER 1 / MAJOR 0 / MINOR 3）

- [BLOCKER] brief の受入基準「spec と実装の差が本変更でどうなるかを report.md に明記する」に対応する基準・work-item・確かめ方が無い（plan §3 は spec 側 A14 だけ。report.md は §4 仮決め 2 の括弧書きのみ）。A15 を足し、report.md の節「spec との差」に (1) キーと 1 レース 1 行の差は残る (2) candidate_boat が増えた (3) boat の意味は不変 (4) spec に足した箇条、を書く。brief 手順 4（ROADMAP・vault-notes・コミット push）の置き場所も書く
- [MINOR-1] `test_race_respects_monthly_cap` の行番号は `tests/test_today.py:1511`（plan は :1507）
- [MINOR-2] A14 の確かめ方を `git diff --stat docs/spec.md` で足した 1 行だけと確かめる形に
- [MINOR-3] basetemp（boatev-pytest-base-s19）と事後の作業（ROADMAP・vault-notes・コミット push）が plan に無い

確認できたこと（要約）：betting の decide_bet の早期 return・select_candidate と decide_bet が同じ選別の関数を通ること・kelly_fraction と compute_stake_yen の kelly_f が同じ式で資金に依存しないこと、today の _race_log_row の呼び出し元が 1 か所・ValueError が書き込みの前に捕まること、betslog の _read_file（余分な列は無視）・_check_rows（欠けたキーは null・整数の列は型から自動）・下流（budget_state・settle_rows・summarize_day）が candidate を読まないこと、テストの道具の実在、A4 の前提（資金 4,000 円で 1 点上限 80 円）、既存の 100 円未満の行が新しい検査を通ること、spec の行番号、ROADMAP s11 要判断 4・5 との整合。
