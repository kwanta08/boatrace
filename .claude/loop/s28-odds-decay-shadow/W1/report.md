（W1 implementer opus/medium の 1 周目の返事の要旨を本体が写した。plan の W1＋W2 をまとめた work-item）

STATUS: BLOCKED（実装はコミット eb6c2ac。受入テスト 1 件 test_decay.py:497 が plan 2.4 の縮小と食い違う → 本体が計算で確かめてテストの誤りと判断、作者が 074c8e2 で直した）

## 変更
- boatev/decay.py（新規 1,858 行）：api.md の定数・データの形・純粋な関数・入出力・run_report/run_estimate/run_update/run_status。選別は DECISION_COLUMNS に絞り EV_T5 は Decimal で計算し直し、M0 は本判定と同じ規則。書いた版は上書きしない（一時ファイルを os.link）。次の版数は v<N>.json の名前（検査落ちを含む）と select の版数。select は無いキーの行だけ足し、scored・summary は毎回作り直す。書き込みは betslog._replace_atomic、ロックは data/today/.locks/decay.lock。正式版の自動作成は select より前、完全でない日があれば作らず理由を summary.txt の先頭と標準出力に、候補 50 件未満なら日単位で延ばす
- boatev/cli.py：decay を COMMANDS・IMPLEMENTED_COMMANDS・parser に。モードは相互排他・必須、遅延 import、Ctrl-C は 130、--estimate に --from/--to が無いと終了 2
- tests/test_cli.py：固定のコマンド一覧 NAMES と IMPLEMENTED に "decay"（足さないと既存のテストが落ちる）

## 検証（実装役）
新しい 3 ファイル 65 passed・1 failed（上の 1 件）、実データ 4 件緑。ruff 2 本 exit 0。全体 1,969 passed・36 skipped・1 failed。写しで estimate v1（262 件、canceled 1、M1 l̂ −1.104）、update 終了 0、整合の不一致 0/130

## 仮決め
1. scored の stale・no_outcome の行は result・payout_per100 を null
2. 整合の検査は bets_log と select の decided_at が同じレースだけ
3. 昇格条件の件数・M0 の 3 割は selected で数え、all は provisional を除く 6 条件の論理積。暫定版は「参考」
4. 正式版の自動作成は名目の終わり（OFFICIAL_FROM + 13 日）より後の日にだけ試し、延ばすのは昨日まで
5. last_settled_at_creation は今日より前の記録の日のうち最後の精算済みの日（無ければ est_to）
6. decided_at か T-5 の取得時刻が無いレースは late
7. 外したレースの n_eligible は null
8. M2 の帯は版の JSON の edges で引く
9. モードに合わない引数（--update --from）は終了 2
