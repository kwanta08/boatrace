（code-reviewer fable/medium、W1 R1：git diff a35db86 eb6c2ac（boatev/decay.py 新規・cli.py・test_cli.py）。返事の要旨を本体が写した）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2 / 既存: 0

## 受入基準
C1・C3・C4（写しの 12/26・12/27 で不一致 0/322）・C5・C6・C8・C9・C10・C11 は満たす。C7 は部分的（指摘 2）。api 5 節「途中の日の失敗は続けて最後に 1（書けたものは残す）」は満たさない（指摘 1）。

## 指摘
1. [MAJOR] 書き込みの OSError を受けておらず、--update が途中の日で丸ごと落ちる（担保するテストも無い）。run_update の日ごとの except DecayError（decay.py:1798）、_write_parquet（1503–1508）、_write_text（1511–1513）、write_params の os.link（1494–1496、FileExistsError だけ）、_official_step を包む except DecayError（1769）、run_estimate の except DecayError（1675）。betslog._replace_atomic（betslog.py:364–381）は os.replace の失敗を素の OSError で上げる。Windows では読み手がファイルを開いていると os.replace が PermissionError。日は古い順で当日が最後なので、古い日の 1 回の書き込み失敗で当日の select も summary も書かれない。scored は毎晩全日を書き直すので当たる機会は日数に比例。示し方：写しの複製で _replace_atomic を select/20261225.parquet のときだけ PermissionError → PermissionError が外へ出て、残ったのは select/20261224・scored/20261224 だけ。bets_log 12/25 を壊した場合（DecayError）は続行して終了 1・summary あり。os.link を OSError にすると run_estimate も例外のまま外へ（残骸なし）。選択肢：(a) 書き込みで OSError を DecayError に包む (b) 日ごとの except を (DecayError, OSError)。どちらでも「1 日分の select（または scored）の書き込みが PermissionError でも、ほかの日の select・scored と summary が書かれ、終了 1」のテストを足す
2. [MAJOR] 既存の正式版が一時的に読めないだけで、正式版がもう 1 つ作られる（C7「1 回だけ」）。load_params（1425–1430、OSError も「使わない」に落とす）→ _official_step の判定（1695、検査を通った版だけを見る）→ write_params（1730）。自動作成は取り消せない書き込みで、読めなかった晩に同じ期間の正式版が次の版数で増え、主の版が移り、推定期間後の起点が後ろへずれる。その晩は終了 0。壊れたままの正式版ファイルでも同じ。示し方：OFFICIAL_DAYS=3 で run_update(now=12/27) → v1 official、次に v1.json の read_text を 1 回だけ PermissionError にして run_update(now=12/28) → 「v1.json は使わない」「正式版を作った: v2」、終了 0、v1・v2 とも official、翌晩の primary_version 2。選択肢：(a) params/ に検査を通らなかった v<N>.json が 1 つでもあれば自動作成を見送り、待っている理由として出す（手動は従来どおり）(b) 意図なら plan・spec に明記して要判断

## 確かめたこと
漏れ（select_day は DECISION_COLUMNS・odds_t5・probs だけ、推定は end < 今日と完全な日、--estimate・--report が開く日は昨日まで）、凍結（update 2 回で v1 のバイト・mtime・select の全行が同じ、版数、os.link は既存なら FileExistsError、途中で落ちても残るのは .v<N>.json.<hex>.tmp だけで版として読まれず版数にも数えない）、plan 2.1〜2.9 の定義（除外の順 440–457、完全な日 247–275、資格・同点・Decimal 953–992、EV_hat 993–1023、採点の状態の順 1048–1061、日の集合 1243–1247、欠測率 1151–1157、昇格条件 1181–1197）、仮決め 9 点は plan・api と矛盾しない（3・5 は要判断に残すのが妥当）、自動作成の順序、時間（写しの 4 日で update 0.21〜0.26 秒、1 年分でも 600 秒に遠い）、当日のファイルを開くのは --update だけ、HTTP・pickle なし、ruff 緑、decay 系＋test_cli.py 186 passed

## 確認できなかったこと
本番の data/ のボリュームで os.link が通るか、2027-01-07 の実際の日付での自動作成、途中の日が失敗した晩の summary（その日は日の集合から黙って抜け、summary.txt に印が無い。plan に定めが無いので指摘にしていない）、同じ晩に精算済みの日（_last_settled は今日より前だけ）、C2・C12・C14
