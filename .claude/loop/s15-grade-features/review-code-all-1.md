# review-code-all-1（全体差分 `6fff3d8..388ab8a`＝snap-all-1 の評価、code-reviewer）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2

数値はほぼすべて元データと一致。直す必要があるのは report.md の列数の書き間違い 1 か所と、vault-notes.md の session ログの欠落 1 つ。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A10 文書 | `docs/spec.md:100`、`boatev/features.py:123,131,173-175`、`boatev/model.py:294-299` | 全体差分で原文を確認。`parse_b.py:106-146` と突き合わせた | 満たす。符号表・出典・欠損値のまま渡すこと・「0 は `_IPPAN_RE` に当たるシリーズだけ」・約 8 割（races の train では 80.76%）が `infer_grade` の実際の動き（NFKC → SG〜G3 の規則 → `_IPPAN_RE` → None）と合っている |
| A11 features 全期間 | `data/backup/s15-features.log` の最後の行：`対象 2535 日 / 書き出し 2535 / 飛ばし 0 / エラー 0　経過 318.9 秒`、`.exit`＝0、`.start`＝14:06:00〜14:11:20 | `verify_features.txt` §1。版 "2" が 2,535 件、スキーマ違い 0、行数違い 0、一時ファイル 0 | 満たす。verify を実行し直し（標準出力を一時ファイルへ）、保存済みの txt とバイト単位で一致 |
| A12 report の検証の数値 | `report.md:52-162` | `verify_features.txt` | 部分的。表・grade の分布・突き合わせ・一般の内訳・直前情報の数値は一致。`report.md:77` に誤記が 1 か所（指摘 1） |
| A13 記録（コミット・push は対象外） | `ROADMAP.md` の :32、s15 節 :348-386、ループ外 :374・:379・:385-386、注記 :74・:104・:109・:130・:143・:164・:216・:261。`vault-notes.md` | 目で確認 | 部分的。plan が挙げた注記の場所はすべて入っていて履歴の本文も消していない。vault-notes に session ログが無い（指摘 2） |

## 指摘

### [MAJOR] report.md の「null 0 のレース内相対値」の列数が verify_features.txt と合わない
- 場所：`.claude/loop/s15-grade-features/report.md:77`「これらのレース内相対値（`*_rank`・`*_diff` の 20 列）」
- 理由：A12 は検証の数値を report に転記することを求めている。転記した値が元の出力と食い違っている
- 失敗の示し方：`verify_features.txt:41-58` で null 0 の相対値は 9 指標 × rank/diff の 18 列。残る 4 列（`exhibition_time_rank/_diff`・`tilt_rank/_diff`）には null がある。相対値は計 22 列なので 22 − 4 = 18
- 取りうる選択肢：「18 列」に直す

### [MAJOR] vault-notes.md に session ログが無い（report の記載とスキルの規約に反する）
- 場所：`.claude/loop/s15-grade-features/vault-notes.md`（ADR 0035 と Gotcha の 2 節だけ）
- 理由：`report.md:189-192` は vault-notes.md に記録するものとして「session ログ」を挙げているが、ファイルに無い。スキルの規約 `references/vault.md:32-33` は session にループ実績を残すよう求めている。これまでのタスクはどれも session 節を持っている（`s14-tokubarai-settle/vault-notes.md:37`、`s13-pageparse-odds-zero/vault-notes.md:39`）
- 失敗の示し方：`grep -n "^## session" .claude/loop/s15-grade-features/vault-notes.md` が 0 件
- 取りうる選択肢：`## session 2026-12-22 — s15-grade-features` を足す（plan 2 周・コード W1 1 周・全体 N 周、主な指摘、features 318.9 秒、要判断 1）

## 確認できなかったこと
- 要判断 1 の「24 行で分割を作れてしまう」という見立て（`report.md:18`）— LightGBM は実行していない。`model.py:304-317` の `LGB_PARAMS` は `min_data_in_leaf=20` だけで、`feature_pre_filter` と `bin_construct_sample_cnt` は既定値のまま。既定値（ビン作りに使う標本 20 万行）だと、150 万行中 24 行しか値の無い列は事前の絞り込みで分割できない列として外される可能性がある。そうなら選択肢 (a) の懸念は実害が小さい。どちらになるかは確かめていない
- 要判断 1 の事実関係 — すべて確認（train の features と `data/raw/pages/beforeinfo/20231209/` を読んだ）。train の `before_source="page"` は 24 行で全部 2023-12-09、race_id は `202312090101`・`0112`・`0301`・`0312`。展示進入・チルト・部品交換・tilt の順位・差の train の値はその 24 行にしかない。`weather_src="page"` は 12 行（0112・0312）。その日の生ページは 01_01・01_12・03_01・03_12 の 4 件。valid の `before_source` が null の 4,806 行は全部 `races.canceled=True`
- 選択肢 (b) の「train の変更だけで済む」（`report.md:21`）— 実際に変えるのは `model.py:294` の `MODEL_FEATURES` と A6 のテスト（`MODEL_FEATURES == FEATURE_COLUMNS`）。features の再実行が要らない点は正しい。表現が少し大づかみなだけで指摘にはしていない
- spec.md:100 の「場の特性」行の出典欄 —「前日までの成績から計算」のまま。同じ食い違いは jcd・nighter・rno にも以前からあり、grade の欄の本文に出典を書いているので指摘にはしていない
- report と ROADMAP が参照する `review-code-all-1.md`・「全体差分 1 周」— 今回が REVISE なので、修正後に周回数を直す必要がある
- verify_features.py の読み方 — テスト期間と 2026-07 以降には `pq.read_metadata`・`pq.read_schema` しか呼んでいない（:78-91）。値を読むのは train・valid だけで `read_processed(start, end)` で期間を絞っている（:121-126）。集計の誤りは見つからなかった
- 検証ゲート（参考に再実行）— ruff check・ruff format 通過、pytest 1,298 passed / 1 skipped

## 本体の対応（2 周目へ）
- 指摘 1：report.md の該当行を「9 指標のレース内相対値（18 列。相対値 22 列のうち展示タイム・チルトの 4 列は下の表）」に直した
- 指摘 2：vault-notes.md に session 節を足した
- 確認できなかったことの 1 点目（feature_pre_filter）：report の要判断 1 と ROADMAP の s15 節に「事前に外れる可能性もあるが未確認」と書き、推奨 (b) の理由に「どちらでも train で学べることは無く、外せば結果が LightGBM の内部の扱いによらず決まる」を足した。3 点目（(b) の変更範囲）も「`model.py` の `MODEL_FEATURES` とそのテスト」に直した
