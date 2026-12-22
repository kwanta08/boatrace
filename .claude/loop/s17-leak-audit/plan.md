---
task: s17-leak-audit
status: approved
revision: 2
---

# plan — 特徴量の時点点検（リーク監査）。テスト期間を使わずに、勝率モデルの 44 列が締切前の情報だけから作られているかを実データで独立に照合する

## 1. 背景と偵察の結果（plan の前提）

- **背景（brief.md）**：s16 の valid バックテストで回収率 140.09%（17,687 件、95%CI 下限 134.7%）。データの紐付け（オッズ×100 と払戻の一致 98.34%）と均等買いの分解は確認済み。原因候補は (i) 特徴量リーク (ii) 確定オッズでの判定 (iii) 単勝市場の非効率。ゲート 1（テスト期間 2025-07〜2026-06）は一度しか使えないので、2026-12-22 利用者決定：**ゲート 1 の前に、テスト期間を使わずに時点点検を別タスクで行う**。
- **brief.md「承認済みの方針」の要約**（全文は `.claude/loop/s17-leak-audit/brief.md`）：
  1. 上位特徴量（少なくとも racer_boat_win_rate_1y、venue_boat_win_rate_1y、nat_win 系、exhibition_time 系）を実データで「締切前の情報だけから作られているか」独立に照合。MODEL_FEATURES 44 列すべての出典と時点を一覧表にする
  2. features の生成コードを再利用しない独立な再計算。valid から数日分（月を分散）、前日までの K と当日の B・直前情報ページだけから手計算し、保存済み features と突き合わせる。ローリング系は窓の境界（当日・同日他レース・同開催の前日まで等）、exhibition_time 系は出典（k_proxy と page）の切り替わりと当該レースの展示か、nat_win 系は B の全国勝率等の時点
  3. リークが疑われる列があれば、外して再学習・valid 再評価した影響（対数損失・回収率）を測る。本番モデルと閾値は変えず、別出力。リーク確定なら修正方針を要判断に（勝手に直さない）
  4. (ii) は過去データで測れないので範囲外（ゲート 2 で測る前提を report に明記）
  5. report.md：列ごとの出典・時点・照合結果（一致／不一致と件数）、リーク有無の判定と根拠、140% の説明として残る候補、ゲート 1 に進んでよいかの見立て
  6. コード変更は原則なし（点検スクリプトはタスクフォルダ内）。ROADMAP に s17 節、vault-notes.md。コミット・push は記録類のみ
- **受入基準（brief.md 原文）**：① MODEL_FEATURES 44 列すべての出典・時点一覧がある ② 上位特徴量の独立再計算と保存済み features の照合結果（日数・行数・不一致件数）がある ③ リーク有無の判定と根拠が report.md に明記されている ④ 既存テストが壊れていないこと（コード変更が無ければ pytest は省略可。変更したら ruff 緑・pytest 全通過、basetemp は boatev-pytest-base-s17）
- **やらないこと（brief.md 原文）**：テスト期間のデータでの学習・評価・バックテスト・値の分布確認、ゲート 1 の実行、閾値チューニング、本番モデルの差し替え。today の実データ実行、取得コマンド、parse / pageparse / features の再実行（照合のための読み取りは可）。main へのマージ
- **偵察で確かめた事実**：
  - `boatev.model.MODEL_FEATURES`（44 列、`boatev/model.py:322`）＝ FEATURE_COLUMNS 49 列から `MODEL_EXCLUDED_FEATURES = ("exhibition_course", "tilt", "parts_changed", "tilt_rank", "tilt_diff")` を除いたもの。列：boat, racer_class, nat_win, nat_2r, loc_win, loc_2r, age, weight, motor_2r, boat_2r, exhibition_time, wind_dir, wind_speed, wave, {racer_class, nat_win, nat_2r, loc_win, loc_2r, age, weight, motor_2r, boat_2r, exhibition_time}×{_rank, _diff}（20 列）, racer_avg_finish_10, racer_avg_st_10, racer_f_count_1y, racer_boat_win_rate_1y, jcd, venue_boat_win_rate_1y, venue_wind_boat_win_rate_1y, nighter, rno, grade
  - s16 の重要度（gain）：boat 51%、racer_boat_win_rate_1y 15%、nat_win_diff 9%、venue_boat_win_rate_1y 7%（`.claude/loop/s16-train-valid/analyze_model.txt`）
  - 生データ：`data/raw/B/YYYYMM/BYYMMDD.TXT`・`data/raw/K/YYYYMM/KYYMMDD.TXT`（LZH を解凍済み、Shift_JIS、全角数字・全角スペース混在）、直前情報ページ `data/raw/pages/beforeinfo/YYYYMMDD/JJ_RR.html`（892 日、2023-12-09 の 4 ページと 2024-07-01 以降）。保存済み features：`data/processed/features/YYYYMMDD.parquet`（2,535 日、版 "2"、key `race_id`・`date`・`boat`、FEATURE_COLUMNS 49 列、meta `weather_src`・`before_source`）
  - valid（2024-07-01〜2025-06-30）の features の `before_source` は page 333,090 行・null 4,806 行・**k_proxy 0 行**。train は k_proxy 98.72%。k_proxy は train の日でしか確かめられない
  - **発見 A（偵察）**：生 B ファイルの LZH 内タイムスタンプ（解凍後の mtime）は、valid 365 日中 350 日がレース当日（多くは 11〜19 時）、前日は 15 日。K は当日 20〜22 時（＋数日後 3 件）。番組表が当日のレース中・後に書き直されている可能性がある → **B の中身（勝率・2 連率）に当日・同節の結果が入っていないかを点検の柱にする**
  - **偵察の手早い確認**（`data/processed/entries`・`results`、valid のみ、一時の集計）：nat_win は同じ選手の連続日で一度も変わらない（変化 0 / 168,518 組）、節が替わるときだけ変わる。節の替わり目の変化の符号は「前の節の着順（得点 10/8/6/4/2/1）」と 85.9%、「自分（次）の節の着順」と 53.8% 一致（nat_2r は 87.4% / 53.3%）。motor_2r・boat_2r も同じ場・番号の連続日で変化 0。→ 節の開始時点の値に見える。W3 で独立パースにより正式に確かめる
  - B の行の例（2024-09-05 唐津）：`1 NNNN<選手名4字>50<支部>56A1 5.95 44.57 0.00  0.00 38  0.00 89 29.82 16341 33    10`（登番・名前・支部は伏せた）（艇番・登番・名前・年齢・支部・体重・級別・全国勝率・全国 2 率・当地勝率・当地 2 率・モーター NO・モーター 2 率・ボート NO・ボート 2 率・今節成績・早見）。レース見出しに `電話投票締切予定０８：３５`。K はレースごとに見出し（`1R … H1800m 晴 風 無風 0m 波 0cm`）と着・艇・登番・選手名・モーター・ボート・展示・進入・ST・レースタイムの行
  - 本番の保存物の sha256（開始時、`C:/Users/81901/AppData/Local/Temp/s17/prod_sha256_before.txt`）：models/fundamental.txt `2ac39f55…b2dc`、fundamental.json `f3ff1439…b9bf`、blend.json `a3f5ef56…9875`、config.yaml `7697d558…6baa`
  - 学習・評価の入口（W4 で使う）：`boatev/train.py:255` `_load_period(cfg, p, n_days) -> _PeriodData`（features・results・races を `read_processed` で期間だけ読み、`label_rows` でラベル付け）、`:299` `_train_and_save(cfg, tr, va, t0)`（44 列で学習 → 読み戻し → valid で T → `cfg.models_dir` に保存）、`:499` `_train_and_save_blend(cfg, va, valid_p, t0)`（valid の odds_win final で α・β → `cfg.models_dir` に blend.json）、`boatev/backtest.py:1688` `run_backtest(cfg, *, period_name, virtual_bankroll_yen, out_dir, ...)`（`cfg.models_dir` から `load_fundamental`・`load_blend(verify_fundamental=True)`、`:1798-1799`）。`boatev/config.py:27` `Config` は dataclass（`models_dir`・`reports_dir` を差し替えた複製を作れる）。`model.LGB_PARAMS` は `feature_fraction 0.9`・`seed 0`・`deterministic True`、`NUM_BOOST_ROUND = 500`（早期打ち切りなし）
  - pandas は venv に無い（pyarrow と標準ライブラリで書く）。ruff はリポジトリ全体（`.claude/loop/*.py` を含む、line-length 100、select E,F,I,UP,B）を見る。pytest は `testpaths = ["tests"]`（タスクフォルダのスクリプトは集めない）

## 2. 受入基準（受入テスト）

点検タスクなので、受入テストは「点検スクリプトが ruff 2 本を通り、実データで exit 0 で走り、下の表の数を出力ファイルに出す」こと。数そのものの良し悪しは判定の材料で、合格条件ではない（不一致が出たら原因を分類して report に書く）。

| # | 基準 | 担保する検証 | work-item |
|---|---|---|---|
| A1 | 44 列すべての出典（生データのどのファイル・欄）・時点（いつ確定する情報か）・経路（parse → features の関数と行）・時点ルール（spec 1〜6）の一覧 | `inventory.md`（44 行の表＋列群ごとの根拠の file:line）。本体が W2〜W4 の結果の欄を埋めて report.md に転記 | W1・W5 |
| A2 | 上位特徴量の独立再計算と保存済み features の照合（列ごとの日数・行数・一致・不一致・両方 null） | `audit_recompute.py` → `audit_recompute.txt`（§4 W2 の出力項目 R1〜R8）。対象は 14 日（valid 12 日・train 2 日）の全行 | W2 |
| A3 | ローリング系の窓の境界：保存値が「前日まで（D−365〜D−1）」と一致し、「同日の先行レース込み」「当日全部込み」「1 日ずれ」と区別できる行では候補と一致しないこと（区別できる行の数も出す＝点検に検出力があることの証拠） | `audit_recompute.txt` の R4 | W2 |
| A4 | exhibition_time 系：page 行は当該レースのページの展示タイムと一致、k_proxy 行は当該レースの K の展示と一致（≈100%）。隣のレース（同じ場の R−1・R+1）との一致率は偶然の水準（展示タイムは値の幅が狭いので 0 にはならない。率の差で見る）＝対照。出典の切り替わり（2023-12-09 の page/k_proxy 混在、2024-06-30 → 2024-07-01）。null の行の内訳（欠場との対応） | `audit_recompute.txt` の R5・R6 | W2 |
| A5 | nat_win 系（B 由来の 9 指標）：保存値が当日の生 B の値と一致。B の値の時点（節の中で固定か、節の替わり目の変化が前の節／自分の節のどちらの着順と連動するか）を valid の全日で確かめる | `audit_recompute.txt` の R1・R2、`audit_btiming.py` → `audit_btiming.txt`（T1〜T5） | W2・W3 |
| A6 | 気象（wind_dir・wind_speed・wave）：weather_src ごとに出典の値と一致し、page は「NR時点」の N < rno（または「HH:MM現在」が締切以前）。k_self の行（締切後の観測）を数える | `audit_recompute.txt` の R7 | W2 |
| A7 | リークが疑われる列（判定は §3 の基準）と、時点に軽いずれのある列群について、外して再学習した valid の対数損失・回収率（本番と同じ手順、別出力）。本番の再現（何も外さない対照）が s16 の値と一致すること。乱数の揺れの幅も出す | `audit_ablation.py` → `audit_ablation.txt`（対照 A0、A1〜A4、乱数の対照 A5・A6、＋疑い列）。本番の保存物の sha256 が前後で同じ | W4 |
| A8 | リーク有無の判定と根拠、140% の説明として残る候補、ゲート 1 に進んでよいかの見立て、(ii) をゲート 2 で測る前提 | `report.md` | W5 |
| A9 | テスト期間の値を読まない | W2・W3：各スクリプトの日付の番人（2025-07-01 以降の日のファイルを開こうとしたら例外）と、開いたファイルの日付の最大値の出力。W4：boatev の中の読み込みを通すため、`pyarrow.parquet.read_table`・`read_schema`（boatev が使う parquet の読み出しはこの 2 つだけ：`parse.py:215,433`、`features.py:457,580`、`pageparse.py:229,248` など）を包んで開いたパスを記録し、ファイル名の日付が 2025-07-01 以降なら例外、開いた数と日付の最大値を出力 | W2〜W4 |
| A10 | 既存の検証ゲートが緑 | ruff check・ruff format --check（新しいスクリプトを含む）exit 0。`boatev/` と `tests/` は変えない。最後に pytest を 1 回（basetemp `boatev-pytest-base-s17`） | 全体 |

## 3. 判定の基準（リークの有無をどう決めるか。スクリプトを走らせる前に決めておく）

- **リーク確定**：次のどれか。(a) 保存値が「当日（D）以降の結果」を含む候補の窓と一致し、正しい窓（D−365〜D−1）と一致しない行がある（区別できる行での一致を数える） (b) exhibition_time・気象の保存値が当該レース以外（隣のレース・他の日）の値と一致し、当該レースの値と一致しない (c) B の値の節の替わり目の変化が「自分の節の着順」と「前の節の着順」以上に連動する（同じ節・当日の結果が入っている） (d) 結果の列（着順・本番の進入・ST・レースタイム）やオッズが特徴量に入っている（一覧で確かめる）
- **時点の軽いずれ（結果ではないが締切後の観測）**：例として 1R の k_self の気象（そのレースの K の観測＝発走時の値）。数を数え、W4 で影響を測る。リークとは区別して報告する
- **リークなし**：上のどれにも当たらず、不一致はすべて原因を分類できる（パースの表記の違い・欠場・中止など、時点と無関係なもの）
- 不一致の原因を分類できないものが残れば「判定保留」とし、件数と例を report に書いて要判断に積む

## 4. work-item

共通：点検スクリプトは `.claude/loop/s17-leak-audit/` に置く。日付の番人 `TEST_START = 2025-07-01`：生データ・processed のファイルを開く関数はすべて日付を受け取り、`>= TEST_START` なら例外。出力の末尾に「開いたファイルの日付の最大値」を書く。出力は UTF-8 のテキスト（`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -X utf8 <script> . > <out>.txt`）。ruff 2 本を通す。

サンプル日（14 日）：valid 12 日 = 2024-07-01（月）, 2024-08-24（土）, 2024-09-05（木）, 2024-10-14（月・祝）, 2024-11-20（水）, 2024-12-29（日）, 2025-01-08（水）, 2025-02-16（日）, 2025-03-27（木）, 2025-04-30（水）, 2025-05-18（日）, 2025-06-12（木）。train 2 日 = 2023-12-09（page 24 行・k_proxy 984 行の混在日）, 2024-06-30（ページ期間の前日、k_proxy）。偵察で 14 日とも features があり、valid 12 日はページが 144〜192 件あることを確かめた。

### W1 44 列の出典・時点一覧（本体。コードは書かない）

- やること：`boatev/features.py`・`boatev/history.py`・`boatev/parse_b.py`・`boatev/parse_k.py`・`boatev/pageparse.py`・`boatev/parse_pages.py` を読み、44 列それぞれについて「生データの出典（ファイルと欄）→ parse の関数 → features の関数（file:line）」と「時点（番組表の公開時・直前情報の公開時・前日までの K・締切後の観測など）」「時点ルール（spec 1〜6）のどれで守られているか」を `inventory.md` に表で書く。読むのは Explore エージェントに任せてよい（本体は上位列の行を開いて確かめる）。照合結果の欄は W2〜W4 の後に埋める
- あわせて確かめる：MODEL_FEATURES に結果の列（finish・course・st・race_time・status）・オッズ・payouts 由来の列が無いこと（時点ルール 2・5）
- W2・W3 の実装役には inventory.md を渡さない（独立性のため。渡すのは §5 の定義）
- 担保：A1。壊しうる既存挙動：なし（読むだけ）

### W2 独立再計算と照合（`audit_raw.py`・`audit_recompute.py` → `audit_recompute.txt`）

- **独立性の決まり**：`boatev` を import しない。`boatev/` のコード（とくに features.py・history.py・parse_b.py・parse_k.py・pageparse.py・parse_pages.py）とテストを読まない。読んでよいもの：この plan、`docs/spec.md`、生データ、保存済みの parquet（`data/processed/*` の値。表記の対応を確かめるために results・races・entries・before_info の値を見るのは可）。使う道具は標準ライブラリと pyarrow（HTML は標準の `html.parser` か正規表現）
- `audit_raw.py`（読み取りの部品。日付の番人を通す）：
  - `read_b(date)`：生 B（Shift_JIS → NFKC 正規化）からレースごとに jcd・rno・締切予定時刻・開催名と 6 艇の boat・racer_id・age・branch・weight・class・nat_win・nat_2r・loc_win・loc_2r・motor_no・motor_2r・boat_no・boat_2r・今節成績（生の文字列）。連結列（`57.14158` 型）は桁数を決めた正規表現で切る
  - `read_k(date)`：生 K からレースごとに jcd・rno・中止の有無・気象（風向・風速・波高）と艇ごとの boat・racer_id・着の表記（01〜06・F・L・K・S・転・落・沈・妨・エ・失・不 等）・展示タイム・進入・ST の表記。場の見出しから jcd を決める（場名 → 場コードの対応表を自前で持つ）
  - `read_beforeinfo(date, jcd, rno)`：保存済み HTML から 6 艇の展示タイム（無ければ None）・欠場の表記の有無、気象の時点の文字列（`NR時点` / `HH:MM現在`）と風向・風速・波高
  - パースできない行・レースは数えて返す（黙って捨てない）
- `audit_recompute.py`（サンプル 14 日。日 D ごとに、D の B・D のページ・D−366〜D の K を読む。D−366 は R4 の「1 日ずれ」に要る）：
  - **R1 B 由来の 9 指標と基本列**：boat、racer_class（B2=1, B1=2, A2=3, A1=4）、nat_win、nat_2r、loc_win、loc_2r、age、weight、motor_2r、boat_2r を生 B の値と照合（race_id・boat で突き合わせ。小数は 1e-9 で一致判定）。jcd（race_id の 9〜10 桁）、rno、nighter（同じ日・同じ場の B の締切予定の最大が 18:00 以降なら 1、それ以外 0）
  - **R2 レース内相対値 20 列**：上の 9 指標と exhibition_time について、§5 の定義で順位・差を独立に計算して照合（入力は独立に読んだ値）
  - **R3 選手の履歴・場の特性 6 列**（racer_avg_finish_10、racer_avg_st_10、racer_f_count_1y、racer_boat_win_rate_1y、venue_boat_win_rate_1y、venue_wind_boat_win_rate_1y）：§5 の定義で、窓 C0（D−365〜D−1）の生 K から計算して照合
  - **R4 窓の候補との区別**（R3 の 6 列それぞれ）：C1 = C0 ＋ 当日 D の同じ選手（場の列は同じ場）の rno がそのレースより小さいレース、C2 = D−365〜D（当日全部）、C3 = D−366〜D−2（1 日ずれ）。候補ごとに「C0 と値が違う行の数（区別できる行）」と、その行のうち保存値が C0 と一致する数・候補と一致する数を出す
  - **R5 exhibition_time**：before_source ごとに、page 行 → 当該レースの HTML の展示タイム、k_proxy 行 → 当該レースの生 K の展示タイムと照合。対照として、同じ行を「同じ場の R−1・R+1 の同じ艇番の K の展示」「当該レースの K の展示」（page 行で）とも比べる。2023-12-09（混在日）と 2024-06-30 → 2024-07-01（切り替わり）を日別に出す
  - **R6 null の内訳**：exhibition_time が null の行を「K の着の表記が欠場（K）」「ページに欠場の表記」「レース中止（K に結果なし）」「before_source が null」「その他」に分けて数える。「その他」が 0 でなければ例を 10 件まで出す
  - **R7 気象 3 列**：weather_src ごとに出典と照合。page → HTML の気象（時点の文字列が `NR時点` なら N < rno、`HH:MM現在` なら B の締切予定以前であることも数える）。あわせてページの `NR時点` の値と生 K の N レースの気象の一致を数える。k_prev → 同じ日・同じ場で rno が小さく K の気象のある最大の rno のレースの K の気象。k_self → 当該レースの K の気象（締切後の観測として数を出す、rno ごとの内訳）。null → 出典が無いこと。対照：page・k_prev 行の保存値と当該レース自身の K の気象の一致率
  - **R8 まとめの表**：列ごとに「日数・照合した行数・一致・不一致・両方 null・片方だけ null」。不一致は原因の分類（表記の違い・欠場・中止・その他）と例を 5 件まで
- 実行：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -X utf8 .claude/loop/s17-leak-audit/audit_recompute.py . > .claude/loop/s17-leak-audit/audit_recompute.txt`、exit 0
- 担保：A2〜A6・A9。壊しうる既存挙動：なし（読み取りだけ。書くのはタスクフォルダの txt だけ）

### W3 番組表（B）の時点（`audit_btiming.py` → `audit_btiming.txt`）

- 独立性の決まりは W2 と同じ（`audit_raw.py` の `read_b`・`read_k` を使う）。対象は valid の全日（2024-07-01〜2025-06-30）の生 B・生 K
- **T1 タイムスタンプ**：B・K のファイルの mtime（LZH 内の時刻）のレース日との差の分布（前日／当日の時台別／翌日以降）。mtime の意味（解凍で LZH 内の時刻が残る）を注記
- **T2 節の中で固定か**：同じ選手の連続日（前日にも B に載っている）で nat_win・nat_2r・class・age・weight が変わった組の数、同じ選手×場の連続日の loc_win・loc_2r、同じ場×モーター NO の連続日の motor_2r、同じ場×ボート NO の連続日の boat_2r
- **T3 節の替わり目の変化と着順の連動**：「節」= 同じ選手が同じ場に 1 日以内の間隔で続けて載っている日の並び。valid の端（2024-07-01・2025-06-30）に載っている節は、端の外に続いている可能性があるので組から除き、除いた数を出す（番人で 2025-07 以降の K は読めない）。節 k と k+1 の値の差 Δ の符号が、(前) 節 k の成績 − 値_k の符号と一致する割合、(自) 節 k+1 の成績 − 値_k の符号と一致する割合を出す。指標と成績：nat_win ↔ 得点（1 着 10・2 着 8・3 着 6・4 着 4・5 着 2・6 着 1、F・L・S など着の無い走は 0、欠場は走に数えない）の平均、nat_2r ↔ 2 着以内の率（%）、loc_win・loc_2r ↔ 同じ場の前回の節・今回の節の同じ量（選手×場）、motor_2r・boat_2r ↔ そのモーター（ボート）の節の 2 着以内の率（場×番号。値が 0.00 の節は初期化とみて除く）。Δ = 0・成績 = 値の組は除き、使った組の数を出す。判定：(自) > (前) ならリークの疑い
- **T4 今節成績欄の時点**：サンプル 14 日のうち valid 12 日で、B の今節成績欄の着の数（数字の数）を、同じ節の D より前の日の K の走数、D を含めた走数と比べ、どちらと一致するかを数える（B の書き直しが当日の結果を含むかの手がかり。今節成績は特徴量に使っていない）
- **T5 級別の変化の時期**：T2 で class が変わった組の日付の分布（1 月・7 月の期の替わり目か、節の途中か）
- 担保：A5・A9。壊しうる既存挙動：なし

### W4 列群を外した再学習と valid 再評価（`audit_ablation.py` → `audit_ablation.txt`）

- **独立性の決まりは適用しない**（本番と同じ学習・評価の手順を使うため、`boatev.train`・`boatev.backtest`・`boatev.config`・`boatev.features`・`boatev.model` を import する）
- **本番を守る（予防と検出）**：(1) 開始前に `models/` の 3 ファイルを `C:/Users/81901/AppData/Local/Temp/s17/prod_backup/` に控え、3 ファイルと `config.yaml` の sha256 を出力 (2) `config.load_config("config.yaml")` の複製で `models_dir`・`reports_dir` を `C:/Users/81901/AppData/Local/Temp/s17/ablation/<variant>/{models,reports}` に替えた Config を作り（`dataclasses.replace`）、学習・バックテストを呼ぶ前に `cfg_tmp.models_dir`・`reports_dir` が `Temp/s17/ablation` の下にあり、リポジトリの `models/`・`reports/` と違うことを assert (3) 終了後に sha256 を出力し開始前と一致することを確かめる（不一致なら exit 1）。`run_backtest` には `period_name="valid"` だけを渡す
- **テスト期間を読まない（A9）**：スクリプトの最初に `pyarrow.parquet.read_table`・`pyarrow.parquet.read_schema` を包む関数に差し替える（boatev のモジュールは `pq.read_table` を呼ぶ時に属性を引くので効く）。包んだ関数は開く前にパスを記録し、ファイル名が `YYYYMMDD.parquet` で日付が 2025-07-01 以降なら例外。例外の型は `Exception` を継承しない（`BaseException` の直下の）独自の型にする（boatev は `OSError`・`pa.ArrowException`・`ValueError` を捕まえて別の扱いにする箇所がある：`parse.py:214-217`、`features.py:518,596`、`backtest.py:1867-1880`）。あわせて `run_backtest` が 0、`_train_and_save_blend` が True を返したことを assert する。出力の末尾に開いた数・表ごとの日付の最大値を書く。ディレクトリの名前の列挙（`features.entry_dates` が全期間のファイル名をたどる、`features.py:622-629`）は値を読まないので許す
- 方法：train・valid の期間は `split.DEFAULT_PERIODS` の train・valid だけ。`n_days` は `features.entry_dates(cfg.data_dir, p.start, p.end)` の件数（`train._check_fresh` と同じ、`train.py:232`）。`train._load_period` で train・valid の表を一度だけ読み、variant ごとに外す列を学習・検証の両方で全行 null（同じ型の null 配列）にした `_PeriodData` の複製を作り、`train._train_and_save(cfg_tmp, tr, va, t0)` → `train._train_and_save_blend(cfg_tmp, va, valid_p, t0)` → `backtest.run_backtest(cfg_tmp, period_name="valid", virtual_bankroll_yen=50000, out_dir=<variant>/reports/valid, report_writer=<既定の write_reports を呼んだうえで BacktestResult を控える関数>)` を呼ぶ。全部 null の列は木で使われないので、バックテストが読む features の実値に依存しない（保存したモデルの外した列の分割回数が 0 であることを出力する）
- variant：
  - A0 対照（何も外さない）：s16 の T = 1.3617・valid 対数損失 1.1986・α = 0.7563・β = 0.2999・上限なし 50,000 円で 17,687 件・140.09% を再現すること。fundamental.txt の sha256 が本番（`2ac39f55…b2dc`）と同じなら完全な再現。再現しなければ以降を止めて原因を調べる
  - A1 直前情報（exhibition_time・exhibition_time_rank・exhibition_time_diff）
  - A2 気象（wind_dir・wind_speed・wave・venue_wind_boat_win_rate_1y）
  - A3 前日までの K の履歴（racer_avg_finish_10・racer_avg_st_10・racer_f_count_1y・racer_boat_win_rate_1y・venue_boat_win_rate_1y）
  - A4 番組表だけ（A1〜A3 の 12 列を全部外す）
  - A5・A6 乱数の揺れの対照：何も外さず LightGBM の `seed` だけを 1・2 に替える（スクリプトの中で `model.LGB_PARAMS` を seed だけ替えた MappingProxyType に差し替え、`try/finally` で元に戻す。`train_booster` は呼ぶ時に `LGB_PARAMS` を引く。variant ごとに一時の `fundamental.json` の `params.seed` を出力して期待した値か確かめる）。A0・A5・A6 の回収率・対数損失の幅を「乱数による揺れ」の目安にし、A1〜A4 の A0 との差がこの幅を超えるかで寄与を読む
  - W2・W3 で「リーク確定」「判定保留」の列が出たら、その列だけを外す variant を足す
- 出力（variant ごと）：外した列、分割回数 0 の確認、T、valid 対数損失（推定 T・T=1・一様）と α・β と合成／モデル／市場の対数損失（一時の `fundamental.json`・`blend.json` から読む）、上限なし（`model_blend_uncapped`）の件数・回収率・95%CI・的中率、上限あり（`model_blend`）の件数・回収率（控えた BacktestResult から読む。読み方は backtest.py の BacktestResult の定義に従う）。最後に variant の一覧表
- 実行時間の目安：variant ごとに学習約 100 秒＋バックテスト約 40 秒、7 variant で約 17 分。pytest と同時に走らせない
- 担保：A7・A9。壊しうる既存挙動：なし（本番の `models/`・`reports/`・`config.yaml` に書かない）

### W5 記録（本体）

- inventory.md の 44 行の列名の集合が `model.MODEL_FEATURES` と一致することを、表の列名を抜き出して比べるコマンドで確かめる（結果を state.md に控える）
- `report.md`（要判断 / 変更 / 発見 の 3 見出しで始め、44 列の一覧（inventory の表＋照合結果の欄）、照合の数、判定と根拠、140% の説明として残る候補、ゲート 1 に進んでよいかの見立て、(ii) はゲート 2 で測る前提）、`vault-notes.md`（ADR・Gotcha・session）、ROADMAP（ヘッダ、s17 節、ループ外の「valid の回収率 140% の点検」の項）、state.md
- コミット・push：記録類（brief・plan・review・スクリプト・txt・report・vault-notes・state・ROADMAP）だけを feature/boatev に 1 コミット

## 5. 独立再計算で使う定義（W2 の実装役に渡す。s05 plan の「特徴量の定義」「気象の選び方」「履歴の定義」と spec の時点ルールから写した）

- 1 行 = 番組表（B）の 1 艇（race_id = YYYYMMDD + 場コード 2 桁 + R 2 桁、boat = 艇番）。欠場艇・中止レースの行も残る
- racer_class：B2=1, B1=2, A2=3, A1=4。nat_win・nat_2r・loc_win・loc_2r・motor_2r・boat_2r・age・weight：B の値のまま（当地の記録なしの 0.00 もそのまま）
- exhibition_time：直前情報（before_source = page なら当該レースのページの展示タイム、k_proxy なら当該レースの K の展示タイム）。欠場艇は null
- 気象（wind_dir：無風=0, 北=1, 北東=2, 東=3, 南東=4, 南=5, 南西=6, 西=7, 北西=8 の整数。wind_speed（m）・wave（cm）は整数）：上から最初に当てはまるもの。① page：当該レースのページの時点が `NR時点` で N < rno、または `HH:MM現在` で時刻 ≤ 締切予定 → ページの値 ② k_prev：同じ日・同じ場で rno が小さく K の気象があるレースのうち rno 最大のものの K の値 ③ k_self：当該レース自身の K の値 ④ どれも無ければ null
- nighter：同じ日・同じ場の B の締切予定の最大が 18:00 以降なら 1、それ以外 0、全部無ければ null
- レース内相対値：`<m>_rank` は同じレースで値が null でない艇の中の順位で 1 = 値が最大（exhibition_time だけ 1 = 最小）、同値は小さい方の順位（1,1,3）、値が null なら null。`<m>_diff` = 値 − 同じレースの null でない値の平均、値が null なら null。母集団は B の 6 艇（欠場艇も含む。値が null の艇は除く）
- 履歴（窓 C0 = D−365〜D−1 の K。同日のレースは前のレースも使わない）：「走」= K の艇の行で着の表記が欠場（K）でないもの（F・L・S・完走）。選手は K の登番、順序は (日付, race_id)
  - racer_avg_finish_10：窓の中のその選手の最後の 10 走（未満ならあるだけ）の着順の平均。着の無い走（F・L・S など）は 6 として数える。走が 0 なら null
  - racer_avg_st_10：同じ最後の 10 走のうち、F・L でなく ST が数値の走の ST の平均。該当 0 なら null
  - racer_f_count_1y：窓の中のその選手の F の数。走が 0 なら null
  - racer_boat_win_rate_1y：窓の中のその選手の、そのレースと同じ艇番からの走のうち 1 着の割合。その艇番の走が 0 なら null
  - venue_boat_win_rate_1y：窓の中の同じ場の、同じ艇番の走のうち 1 着の割合。0 走なら null
  - venue_wind_boat_win_rate_1y：窓の中の同じ場で、K のレースの風向が、いま作るレースの特徴量 wind_dir と同じレースの、同じ艇番の走のうち 1 着の割合。いま作るレースの wind_dir が null、または 0 走なら null
  - 同着の 1 着は両艇とも 1 着
- 着の表記の対応（F・L・K・S の分け方、ST の表記）は生 K と `data/processed/results`（値）を見比べて決めてよい。決めた対応は txt の冒頭に書く
- grade（開催名から推定した順序の符号）は独立再計算の対象外（推定の規則を写すと独立にならず、重要度も 44 列中 36 位）。W1 の一覧で出典（B の開催名）と時点だけを示す
- 出力に選手名と生データの行をそのまま書かない（例は race_id・艇番・列名・値だけ）。公式データをリポジトリに入れないため（CLAUDE.md）

## 6. 仮決めした解釈（brief から読めず決めた点と、外れた場合の影響）

1. **「数日分」は 14 日**（valid 12 日を月ごとに 1 日、曜日を散らす＋train 2 日で k_proxy と切り替わりを見る）。行数は約 1.3 万。外れた場合（もっと要る）：サンプル日のリストを足すだけで再実行できる
2. **独立性の範囲**：再計算は boatev の parse も使わず生ファイルから読む（brief は「features の生成コードを再利用しない」。parse の出力に時点の誤りがあっても見つけられるように広げた）。ただし表記の対応を決めるために processed の値を見るのは可
3. **B の時点の点検（W3）を足す**：brief の「nat_win 系は B ファイルの全国勝率等の時点（番組表時点で確定しているか）」を、偵察の発見 A（B のタイムスタンプが当日）を受けて、valid 全日の統計の検定で確かめる形にした
4. **W4 は疑い列が無くても列群で測る**：brief 方針 3 は「リークが疑われる列が見つかったら」。疑いが無くても、列群ごとの寄与は「140% の説明として残る候補」（brief 方針 5）を絞る材料になり、時点に軽いずれのある気象（1R の k_self）の影響も測れる。費用は約 12 分の計算で、本番には触れない。外れた場合（不要）：W4 の結果を report の参考に置くだけで判定には使わない
5. **全部 null の列で「外した」ことにする**：列を物理的に落とすと `model.MODEL_FEATURES` を変える必要があり、コード変更になる。全部 null の列は LightGBM で分割に使われないので情報としては外したのと同じ（plan-reviewer が LightGBM 4.6.0 の実機で、全部 NaN の数値列・カテゴリ列の split 0 回と、null の列に実値を入れても予測が完全一致することを確かめた）。`feature_fraction 0.9` の列の抽選に null の列が残る分だけ乱数の流れが変わるので、A0 との差には抽選の揺れも含まれる → A5・A6（seed 違い）で揺れの幅を測り、その幅を超える差だけを寄与と読む
6. **(ii) 確定オッズは範囲外**：過去の締切 5 分前オッズが無い。report に「ゲート 2（ペーパートレード）で T-5 と確定の差を測る」と書く
7. **今節成績（T4）は特徴量ではない**が、B の書き直しが当日の結果を含むかを示す手がかりとして数える。含んでいても、特徴量の列が節の中で固定（T2）で節の替わり目が前の節と連動（T3）なら、特徴量にはリークが無いと判定する

## 7. 制約

- CLAUDE.md：テスト期間のデータでバックテストを実行しない。開発PCからオッズ・直前情報ページにアクセスしない（このPCは実行PCだが、今回は保存済み HTML を読むだけでネットワークに出ない）。pickle 不使用。パスは pathlib
- brief：コード変更は原則なし。本番モデル・閾値を変えない。parse / pageparse / features / today / 取得を実行しない
- 既存 ADR：0036（展示系 5 列を学習で外す）は変えない。features の出力（49 列）と FEATURES_VERSION は変えない
- ruff はタスクフォルダの .py も見る（line-length 100）。pandas は使えない

## 8. スキーマ変更

なし（データ・コードとも変更しない）。

## 9. やらないこと

- テスト期間（2025-07-01〜2026-06-30）と 2026-07 以降の値の読み取り（件数も今回は見ない。W4 で boatev の既存関数 `features.entry_dates` がディレクトリのファイル名をたどるのは値を読まないので許す）、ゲート 1、閾値の変更、本番モデルの差し替え
- `boatev/`・`tests/`・`docs/spec.md` の変更（リークが確定したら修正方針を要判断に積むだけ）
- (ii) 確定オッズの影響の測定、today の実データ実行、取得、parse / pageparse / features の再実行
- 番組表の書き直しの理由の外部調査（公式サイトへのアクセス）
- main へのマージ

## 改訂履歴

- revision 1（2026-12-22）：初版
- revision 2（2026-12-22）：review-plan-1（REVISE、MAJOR 1）に対応。MAJOR-1：W4 は pyarrow の読み出し関数を包んで開いたパスを記録・テスト期間なら例外（選択肢 (a)）、§9 にファイル名の列挙は許すと明記。MINOR-1：乱数の揺れの対照 A5・A6（seed 1・2）を追加（低寄与の列を外す案より、外す列の数によらず揺れだけを測れるため）。MINOR-2：out_dir と report_writer で BacktestResult を控える、n_days は entry_dates の件数、対数損失・α・β は一時の JSON から。MINOR-3：Temp の下にあることの assert と本番の控え。MINOR-4：T3 は valid の端に載る節を除いて数を出す。MINOR-5：A4 を率の比較に。MINOR-6：grade は対象外と §5 に明記、inventory の列名の機械的な照合を W5 に。MINOR-7：plan の B の例の登番・名前・支部を伏せ、出力に選手名と生の行を書かないと §5 に明記
- 承認（2026-12-22）：review-plan-2 で APPROVE（BLOCKER 0 / MAJOR 0）。MINOR-a（番人の例外は BaseException 直下の独自の型、開く前に記録、戻り値の assert）・MINOR-b（LGB_PARAMS は try/finally で戻し、params.seed を出力）・MINOR-c（pageparse.py:229,248 を一覧に）を反映
