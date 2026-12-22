# Vault 記録の下書き（s15-grade-features、2026-12-22）

このPC（実行PC、DESKTOP-76T1CQK）の Vault には `projects/` が無いため、リポジトリ外への変更を避けてここに下書きを置く（s02〜s14 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する。ADR 番号は s14 の 0033・0034 の続きを仮に振った（転記時に Vault 側の最新番号を確かめて振り直す）。秘密情報・選手名・実 ID は含まない。

---

## ADR 0035 — grade（開催グレード）は順序の整数（一般=0, G3=1, G2=2, G1=3, SG=4）で勝率モデルの特徴量に入れ、推定できないものは欠損値のまま渡す

- status: accepted / date: 2026-12-22（grade を features 全期間の前に入れることは 2026-12-22 利用者決定）/ task: s15-grade-features
- 文脈：grade は s07 から parse が B の開催名から推定している（`parse_b.infer_grade`、値は SG・G1・G2・G3・一般・null）が、features では文字列のまま `MODEL_FEATURES` から外していた。後から入れると features 再実行と再学習になるので、全期間の features の前に入れる。実データ（races）の null は学習期間 80.76%・検証期間 75.64%
- 決定：
  - `features.GRADE_RANK = {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}`（大きいほど上位。級別の `CLASS_RANK` と同じ向き）。features の `grade` 列は int32。`MODEL_FEATURES` は `FEATURE_COLUMNS` と同じ 49 列。grade は数値（順序あり）で、`MODEL_CATEGORICAL`・`CATEGORICAL_COLUMNS` には入れない
  - 推定できない（null）は null のまま → `feature_matrix` で NaN → LightGBM の欠損値（分割ごとに送る側を学習）
  - GRADES 以外の文字列はその日のエラー（`FeatureError`。級別・風向の未知の値と同じ）
  - `FEATURES_VERSION` "2"。today は `build_day` の中の符号化をそのまま使う（today.py は変えていない）
- 却下した案：
  - null → 0（一般に寄せる）：符号 0 は `parse_b._IPPAN_RE`（ルーキーシリーズ・ヴィーナスシリーズ・ミッドナイトなど）に当たる名前の決まったシリーズだけで、普通の一般戦（スポンサー杯など）の大半は null 側にある。混ぜるとこの区別が消え、`infer_grade` の規則に無い G3 なども一般に固定される
  - null → -1（番兵）：順序の符号の下端に「一般より下」という意味のない位置を与える。他の特徴量の null の扱い（spec 時点ルール 3「欠損値のままLightGBMに渡す」）とも揃わない
  - grade をカテゴリ特徴量にする：brief が順序尺度を指定。順序を捨てる理由が無い
- 覆す条件：null と一般を同じに扱いたくなったとき、`infer_grade` の規則を広げて null が大きく減ったとき（符号の関数か parse を変えて `FEATURES_VERSION` を上げ、features を全日作り直し、再学習）

## Gotcha — grade=0（一般）の行が少なく、一般戦の大半が grade null になっている

- 症状：ボートレースの開催の大半は一般戦なのに、features の grade が 0（一般）の行は学習期間で 1 割未満で、8 割前後が null。null を「不明なグレード」と読むと実態とずれ、0 を「一般戦全体」と読むのも誤り
- 再現条件：`parse_b.infer_grade` は開催名に SG〜G3 の手がかりか、`_IPPAN_RE` の語（ルーキーシリーズ・ヴィーナスシリーズ・ヴィーナスS第N戦・にっぽん未来プロジェクト競走・ミッドナイトボートレース・MNBR・一般戦）がある開催だけに値を返す。スポンサー名の冠の一般戦（「〇〇スポーツ杯」「〇〇会長杯」など）はどれにも当たらない
- 原因：B の番組表には開催のグレードの欄が無く、開催名から推定するしかない。普通の一般戦の名前には格の手がかりが無い
- 対処：null は null のまま（ADR 0035）。spec の特徴量設計の表と `features.GRADE_RANK` のコメントに「0 は名前で一般格と分かるシリーズだけ」と書いた。学習後の特徴量の重要度や分布を見るときは「null ≒ 普通の一般戦が大半」と読む
- 次回最初に見る場所：`boatev/parse_b.py` の `_IPPAN_RE`・`infer_grade`、`.claude/loop/s15-grade-features/report.md` の grade の分布と「一般」の内訳

## session 2026-12-22 — s15-grade-features

- 目的：grade（開催グレード）を順序の数値符号で features と `MODEL_FEATURES` に入れ（`FEATURES_VERSION` "2"、today も同じ符号）、`boatev features` を全期間（2,535 日）で実行して検証する（2026-12-22 利用者決定：後から入れると features 再実行と再学習になるので先に入れる）。train / backtest / today・取得は実行しない。テスト期間の値は見ない
- 偵察：races.grade の値は全期間で GRADES ∪ null だけ（テスト期間は件数と GRADES 以外 0 件だけ数えた）。null は train 80.76%・valid 75.64% で、上位はスポンサー杯の名前。today は `day_inputs` → `build_day` を通るので、build_day で符号化すれば today もそろう。features の出力は日ごとに独立（History は窓から作る）なので並行は安全だが、単一プロセスで実行することにした
- 結果：pytest 1,282 → 1,298 passed / 1 skipped。features 全期間は 318.9 秒で 2,535 日書き出し・エラー 0・全部版 "2"。races.grade との突き合わせ不一致 0。「一般」の valid での増加は主ににっぽん未来プロジェクト競走とミッドナイト系
- 見つけたこと：学習期間に直前情報ページ由来の行が 2023-12-09 の 4 レース 24 行（s02 の事前確認のページ）だけあり、展示進入・チルト・部品交換は train でこの 24 行にしか値が無い → 要判断（推奨：学習の段階でこの列を外す）
- ループ実績：plan 評価 2 周（rev1 REVISE MAJOR 1：「一般=0」とだけ書くと普通の一般戦も 0 と読めるが、実際は `_IPPAN_RE` のシリーズだけ → spec・理由・report に書いて rev2 APPROVE）。コード評価 W1 1 周 APPROVE。全体差分の評価は 1 周目 REVISE MAJOR 2（report の相対値の列数の誤記 20 → 18、vault-notes に session が無い）→ 2 周目 REVISE MAJOR 1（足した session 節の「見積もりが外れた原因」が plan の前提と食い違う）→ 直して 3 周目 APPROVE。implementer は sonnet、評価は opus（プロジェクト定義）
- 要判断として残したもの：学習期間の page の 24 行の扱い（上記）
- 改善の材料：report に転記する数は、手で数え直さず検証スクリプトの出力から写す（列のまとめ書きで数を誤った）。session 節は全体差分の評価の前に書いておく（評価が記録の欠落として拾う）。重い実行の所要の見積もりが 10 倍以上外れた（見込み 1 時間程度、実測 5 分 19 秒）。偵察の速さ（parquet 約 57 ファイル/秒）なら約 9 分の計算だったが、s13 の Defender の冷えた読み込み（毎秒 10〜12 ファイル、HTML ページで観測）を当てはめて多めに置いた。parquet ではその遅れは出なかった。見積もりには計算の式と、どの速さを前提にしたかを残す
