# review-code-W4-1（code-reviewer、2026-12-22、audit_ablation.py 実装 1 回目）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / MINOR: 5

本番の models/・reports/・config.yaml に書き込む経路は無い。テスト期間の parquet を開く経路は番人が漏れなく捕まえ、boatev の中で例外が握りつぶされる箇所も無い。列を null にする処理と seed の差し替えも正しく動く。

## [MAJOR] A0 が s16 を再現しなくても止まらず、終了コードも 0 のまま
- 場所：audit_ablation.py:375-384（全 variant を回してから print_a0_check）、:298-321（一致／不一致を表示するだけ）
- 理由：plan.md:107「再現しなければ以降を止めて原因を調べる」、A7「本番の再現が s16 の値と一致すること」。rc = 1 は seed・分割回数（:380）、番人（:387）、本番 sha256（:398）だけで、A0 の不一致は含まれない。全体の実行で A0 が再現しなくても A1〜A6 を回して exit 0 になる
- 選択肢：(a) A0 を必ず最初に回し、照合か sha256 の一致が崩れたら rc = 1 にして残りを打ち切る (b) 打ち切らずに不一致の数を rc に反映

## MINOR
- MINOR-1（:324-337）：乱数の揺れの幅（A0・A5・A6 の最大−最小）と A1〜A4 の A0 との差を計算して出していない。A5・A6 の一時 fundamental.txt の sha256 が A0 と違うこと（seed が実際にモデルを変えたこと）も確かめていない
- MINOR-2（:147-151、:358-360）：開始前の sha256 が plan の値と違っても注意だけで prod_backup/ を上書きする。控えがあれば上書きしない、または prod_sha256_before.txt と違えば止める
- MINOR-3（:344-346）：plan.md:59 の共通の起動 `<script> . > out.txt` で argparse が位置引数を受けず exit 2
- MINOR-4（:239、:277-280）：A0 で G_BAND+G_WEATHER+G_HISTORY の分割回数を出していないので、数える仕組みが使われた列を検出できることが txt だけでは示せない
- MINOR-5（:215-229、:153-159）：run_backtest の失敗理由は stderr（backtest.py:1879）で txt に残らない。保護を assert に頼っているので python -O で消える → stderr も捕まえる、保護は if ...: raise SystemExit に

## 確認結果（要点）
- 本番への書き込み経路：無し（dataclasses.replace は models_dir・reports_dir だけ、rmtree は ABL_ROOT / name で name は VARIANTS のキー、消す前に assert_tmp_cfg）
- 番人：boatev の except BaseException 5 か所はすべて再送出。TestPeriodAccess は通り抜ける（parse.py:216、features.py:518,596、backtest.py:1853,1867）
- null の型と効き方：pa.nulls(n, type=元の型) で型を保つ。T・α・β の推定にも null の表が渡る。LightGBM 4.6.0 の合成データで、null の列の分割回数 0・実値を入れても生スコア完全一致を確認（Temp/s17rev/chk.py）
- seed：train_booster は呼ぶ度に dict(LGB_PARAMS)、meta も model.LGB_PARAMS。try/finally で正しく戻す
- 数の取り出し元：A0 で全項目一致。CI の None も受け止める
