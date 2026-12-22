# review-code-all-1（全体差分＋report.md、code-reviewer）

VERDICT: REVISE（BLOCKER 0 / MAJOR 1 / MINOR 2）

結合（today が書く行が _check_log_row を必ず通る、--race → --record → --settle → --status、budget_state、旧形式の互換・ロールバック）・禁止事項（betting.py・backtest.py・config.example.yaml 差分なし、保護ファイル sha256 5 つ一致、候補を表示しない、テストはネットワークに出ない）・A1〜A15 はすべて満たす。A14 は numstat `1 0` で plan §2-5 と完全一致。

- [MAJOR] report.md 要判断 1（:12・:15、plan §4-1 も同じ）の「100 円未満で見送る原因」が事実と違う。賭け金は min(ケリー額, 資金 2%, 1,000 円, 残り月予算) の切り捨てで、残り月予算は原因にならない（100 円未満なら先に月予算切れ）。主な原因はケリー額そのものが 100 円未満の候補で、資金満額でも起きる（compute_stake_yen(0.22, 5.0, 10000) → (0, 0.00625)）。利用者の判断の根拠を過小に見せる。ゲート 1 のバックテストもこの候補を見送りに数える（backtest.py:956-959）ことも添える
- [MINOR] report.md 要判断 3 の推奨（spec の表に candidate_boat）と「spec との差」の理由（列名は実装の細部なので表に入れない）が食い違う
- [MINOR] report.md:4 の作業記録に、まだ無い review-code-all-*.md・vault-notes.md が挙がっている（コミットまでに作ること）

本体の対応：MAJOR は本体が compute_stake_yen で再現（EV 1.10・オッズ 5.0 / EV 1.2・オッズ 10 / EV 1.2・オッズ 20 はいずれも 0 円）し、valid の summary.csv の件数（上限なし 10,000 円 86 件・50,000 円 0 件・上限あり 52 件）を添えて要判断 1 を書き直した。plan に訂正の注記。MINOR 1 は推奨から列名を外して揃えた。MINOR 2 は vault-notes.md・ROADMAP s19 節を R2 の前に作った（review-code-all-2.md は R2 で作られる）。
