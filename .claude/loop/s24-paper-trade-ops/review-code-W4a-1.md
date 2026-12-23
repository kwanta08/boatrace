# review-code-W4a-1（W4a：tools/smoke_settle_check.py）

VERDICT: REVISE（BLOCKER 0 / MAJOR 2）

## 受入基準
- スモークの bets_log・odds_t5 を read_day(smoke_dir)、成績・確定オッズを today._read_outcomes・_read_final_odds、精算・集計を settle_rows・summarize_day：満たす
- data/today・スモークのファイルに書かない：満たす（reviewer が試し実行の前後で data/smoke/s21-20261223 の全ファイルの sha256 一致、data/today 無しを確認）
- 未精算が残れば終了 1：満たす
- 集計：一部満たさない（MAJOR-1）。実行ログを logs/ に残す：リダイレクトで落ちる（MAJOR-2）

## MAJOR-1 独自の集計の推奨額・回収率が未精算の買いを分母に入れ、summarize_day と食い違う
- tools/smoke_settle_check.py:131-141（stake は全部の買い、payout は未精算なら 0）。betslog.summarize_day（betslog.py:863-865）は精算済みの買いだけ
- 試し実行（K は一部）で同じ出力に「推奨額ベース：賭け金 100 円 / 払戻 120 円 / 回収率 1.200」と「買い 5 件 / 推奨額 600円 / 払戻 120円 / 回収率 0.200」が並ぶ。JSON の aggregate も roi 0.2
- 直し方：summary.stake_yen・payout_yen・roi をそのまま使う／自前なら result is not None に絞り「精算済み n 件」を添える

## MAJOR-2 標準出力が cp932 だと書き出しの前に UnicodeEncodeError で落ち、結果ファイルが残らず終了 1（未精算と見分けられない）
- :222 の sys.stdout.write(text) がファイルの書き出し（:224-230）より前。_print_settle_summary が「≥」を出す
- 再現：環境変数なしでリダイレクト → UnicodeEncodeError、--out は作られない
- 直し方：先頭で sys.stdout.reconfigure(encoding="utf-8", errors="replace") など／ファイルを先に書く／docstring の例に PYTHONIOENCODING

## MINOR
- 着の列が finish == 1 だけで決まり、返還・中止・行の無い艇を区別しない（:79-81・:108-112）。TXT に result（hit/lose/refund）か着順を
- 「p*×確定 ≥ 1.0 を保った買い k / n」の分母が確定オッズの無い買いを含む（:189-192）。summarize_day の ev_kept_share と揃えるか、無い件数を併記
- --smoke-dir に本番の data_dir を渡しても止めない（:152-155）。resolve() が cfg.data_dir と同じなら終了 1
- 例外の表示にトレースバックが無い（:218-220）。:224-230 の書き出しの OSError を捕まえていない

## 確認できなかったこと
- 確定オッズがあるときの値（12/23 の final が未取り込み）。式は summarize_day と同じことをコードで確認
- 中止・単勝特払いを含む合成データでの実行
