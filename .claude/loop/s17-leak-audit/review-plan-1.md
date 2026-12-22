# review-plan-1（plan-reviewer、2026-12-22、plan revision 1 に対する評価）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

## 受入基準の対応

| 受入基準（brief.md:47-51） | work-item | 担保する検証 | 判定 |
|---|---|---|---|
| ① 44 列すべての出典・時点一覧 | W1・W5 | inventory.md（44 行＋file:line）、report.md に転記 | 対応あり。44 列と名前が一致するかの機械的な確認は無い（MINOR-6） |
| ② 上位特徴量の独立再計算と照合 | W2（W3 が補強） | audit_recompute.txt の R1〜R8（14 日の全行） | 対応あり |
| ③ リーク有無の判定と根拠を report.md に | W5 | report.md。判定基準は §3 で実行前に決めてある | 対応あり |
| ④ 既存テストが壊れない | 全体（A10） | ruff 2 本、pytest 1 回 | 対応あり |
| （plan 独自）A9 テスト期間を読まない | W2〜W4 | 日付の番人と、開いたファイルの日付の最大値 | W2・W3 は成立。W4 は成立しない（MAJOR-1） |

## [MAJOR] MAJOR-1：W4 では A9（テスト期間を読まない）の検証が実行できない
- 該当：plan.md:47（A9 の担保）、:59（番人の形）、:102-106（W4 は boatev.train・boatev.backtest を呼ぶ）
- 理由：W4 のファイル読み込みは boatev の中で起きる（train._load_period → parse.read_processed ×3 train.py:256-265、_train_and_save_blend → odds_win train.py:507-513、run_backtest → _load_races_for_range：features.entry_dates・stale_days・read_processed ×5 backtest.py:1357-1389）。番人を通らないので例外も最大日付も出せない。run_backtest は int しか返さない。features.entry_dates（features.py:622-629）は entries のディレクトリを全部たどりテスト期間のファイル名も列挙する（値は読まない）→ plan §9「ファイルの有無も見ない」と文字どおりには食い違う。実際に値を読む範囲は valid に限られる（parse.py:411-414、features.py:701）ので現実的なリスクは低い
- 選択肢：(a) W4 スクリプトで pyarrow の読み出し関数（pq.read_table parse.py:433、pq.read_schema parse.py:215・features.py:457・580 など）を包み、開いたパスを記録、2025-07-01 以降なら例外、最大日付を出力（s05 L6 と同じ方式）(b) file:line で論証し §9 を直す。(a) のほうが確かで手間も小さい

## MINOR
- MINOR-1：W4 の差のうち乱数の揺れの分が測れない（仮決め 5）。寄与がほぼ 0 の列（nighter・grade）だけを null にする variant などで揺れを測るとよい
- MINOR-2：run_backtest の返り値は int、レポートは CSV と HTML（backtest_report.py:1051-1065）で JSON は無い。out_dir を明示するか report_writer で BacktestResult を受け取る。対数損失・α・β は一時の fundamental.json・blend.json から読む。_load_period の n_days（train.py:255）の出し方も書く
- MINOR-3：本番の保護が事後の検出だけ。cfg_tmp.models_dir が Temp/s17 の下にあることを assert し、models/ の 3 ファイルを Temp/s17 に控える
- MINOR-4：W3 T3 で valid 末日をまたぐ節は 2025-07 以降の K が要る。またぐ節は除外して数を出す
- MINOR-5：対照の期待値は率の比較（当該レース ≈100% 対 隣のレース＝偶然の水準）と書く（A4）
- MINOR-6：grade が §5 と R1 から抜けている。「grade は対象外（W1 の一覧だけ）」と書き、inventory の行の集合が MODEL_FEATURES と一致することを機械的に確かめる
- MINOR-7：plan.md:28 に生の B の行（選手名を含む）。txt の例も生の行になりうる。CLAUDE.md の「公式データはリポジトリに入れない」との兼ね合いで、伏せ字か git の外に置くかを決める

## 依頼された観点の確認結果
- 検出力：あり（R4 の C1〜C3 と区別できる行の数、R5 の隣のレースの対照、T3 の前／自の比較）。History の窓は D−365〜D−1（history.py:205-207）で C0 と合う
- §5 の写し間違い：s05 plan と今のコード（features.py:168・214-260・263-281、history.py）と一致。grade が抜けている点だけ（MINOR-6）
- W4 の「全部 null の列で外す」：成り立つ。feature_matrix は null を NaN に（model.py:363-380）、label_rows は race_id・boat だけ（train.py:265-266）、backtest は fm.features の列で読む（backtest.py:1374-1377）。実機（LightGBM 4.6.0）で全部 NaN の数値列・カテゴリ列は split 0 回、読み戻し後も同じ、null の列に実値を入れても予測は完全一致
- 本番の保存物と config.yaml：書き込みは渡された models_dir（model.py:545、blend.py:542）と reports_dir / out_dir（backtest.py:1808-1815）だけ。gate1 記録は test 期間のときだけ（backtest.py:1782-1786）。config.yaml に書くコードは無い

## 確認できなかったこと
- valid の before_source の内訳と train の k_proxy 98.72%（再集計していない）
- 偵察の数字（nat_win の連続日での変化 0 / 168,518、85.9% / 53.8%）
- A0 が s16 の値を再現できるか（決定論のパラメータ、HEAD ed24dd4、bootstrap seed 42 は確認）
- 生 B・K の mtime の意味（7-Zip が LZH 内の時刻を残すか）
