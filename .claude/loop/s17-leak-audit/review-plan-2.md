# review-plan-2（plan-reviewer、2026-12-22、plan revision 2 に対する評価）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / MINOR: 3

## 依頼された 3 点の確認
1. W4 の読み出しを包めば boatev の中の読み込みを漏れなく捕まえられる。boatev で parquet を読むのは `pq.read_table`（parse.py:433、pageparse.py:248、betslog.py:186、pagecheck.py:167）と `pq.read_schema`（parse.py:215、features.py:457・580、pageparse.py:229）だけ。`pq.read_metadata`・`pq.ParquetFile`・`pyarrow.dataset`・`from pyarrow.parquet import` は無い。どのモジュールも `import pyarrow.parquet as pq` で呼ぶ時に属性を引くので差し替えが効く。run_backtest → _load_races_for_range（backtest.py:1357-1389）→ stale_days の `_KDays(before=days[-1])`（features.py:702）は valid の最終日より前だけを開く。番人が誤って止める経路はない
2. A5・A6 の LGB_PARAMS 差し替えは効く（model.py:410 で呼ぶ度に読む、:413-416 で Dataset と train に渡す）。meta の params（train.py:330）に差し替えた seed が残り、load_fundamental は params を確かめない（model.py:557-602）
3. report_writer で BacktestResult を控えられる（backtest.py:1852 `writer_fn(result, target_out_dir)`、型 :1700）。strategies は名前をキーにした表（:295-312）、"model_blend_uncapped"・"model_blend"（:72-73）、StrategyResult に bet_count・return_rate・hit_rate・bootstrap_ci（:254-279）

## MINOR
- MINOR-a：番人の例外が boatev の中で握りつぶされうる（parse.py:214-217 は False、features.py:518 は読めないと記録、:596 は古い日扱い、backtest.py:1867-1880 は ValueError も捕まえ終了 1）。選択肢：それらの型を継承しない独自の型にする、開く前にパスを記録、run_backtest が 0・_train_and_save_blend が True を返したことを assert
- MINOR-b：LGB_PARAMS の戻し方と確かめ方が無い。try/finally で戻し、variant ごとに一時の fundamental.json の params.seed を出力
- MINOR-c：A9 の欄の呼び出し元一覧に pageparse.py:229 が抜けている（stale_days → _check_kproxy → pageparse._kproxy_src → _read_meta で W4 の経路に入る）。関数ごと包むので実害はない

## 前周指摘の解消状況
MAJOR-1・MINOR-1〜7 すべて解消（plan.md:47・104・167、:112・150、:105・114、:103、:95、:42、:141・120、:28・142）

## 確認できなかったこと
- A0 で fundamental.txt の sha256 が本番と完全一致するか（決定論の設定と出力に時刻が入らないことはコードで確認、実行はしていない）
- seed を替えたときの揺れの幅の妥当性（LightGBM の seed は data_random_seed も変えるので、ビンの切り方の揺れも混ざり、目安としては広めに出るはず）
- 偵察の数字の再集計
