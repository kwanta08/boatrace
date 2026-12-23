# review-code-all-2（結果の記録の確認：W3-3・W4b の後の report・ROADMAP・vault-notes・state・logs）

VERDICT: REVISE（BLOCKER 0 / MAJOR 1 / MINOR 4）→ 本体が記録を直した（コードの変更なし）

## 照合の結果（問題なし）
- W3-3：check-run-20261223.txt と一致（LastRunTime 22:55:51・LastTaskResult 1、settle 2 秒・終了 0、prepare 64 秒・終了 0・LZH 4・若松は未登録、[異常] 1 行・起動前に締切 168、status 0 行、JSONL 171 行で --race の行なし）
- W3-4：status-before-start.txt と一致
- W4b：download・parse・odds（168/168・エラー 0・522.8 秒・平均 3.1 秒）・pageparse（odds_win 987・0.0 が 20・k_proxy 1,008）と一致。答え合わせの表 8 行・的中 2 外れ 3・600 → 380 円・中央値 −72.6% / −70.4%（reviewer が再計算）、締切 9〜2 分前（decided_at と close_time の差）も一致
- review-code-all-1 の MINOR 4 件は反映済み。新しいログ 7 件に SID・メール・トークン・選手名・登番なし。data/today なし・--status 0 行・--plan 終了 0。保護ファイルの sha256 一致、3da7f82 以降にコードの変更なし

## MAJOR
- ROADMAP.md:630 にバックスラッシュが制御文字（TAB・BEL・U+0082）として入り、data\today\autorun\20261224.log が壊れていた → 直した（grep で制御文字 0 件）

## MINOR（すべて直した）
1. state.md が W4b の完了を反映していない
2. 「EV ≥ 1.0 を保った買い 1/5」を基準 1 の 80% と並べるなら、候補艇を含めた 1/8 も（候補を分母に入れるかは評価のときに決める）。--settle の保持割合は買いだけで数え、基準 1 そのものではない
3. 実機で通っていない経路：12/24 05:40 も前日の記録なしの分岐、--race が動くのは 12/24 08:28 ごろが最初、確定オッズの段を通すのは 12/25 05:40 が最初。「約 12 分」は各段の和の見積もり（約 10.5 分）で autorun での実測ではない
4. vault-notes の移動先のパス（…/s24-20261223/today/）、W3-3 の終了時刻（ログの最後は 22:57:07）

## 確認できなかったこと
- コミット #2 の前の pytest（本体が 00:17 に実行：1,419 passed / 1 skipped）
