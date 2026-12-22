---
task: s17-leak-audit
updated: 2026-12-22（完了）
---

# s17-leak-audit（特徴量の時点点検：リーク監査）

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## 目標と不変条件（work-item を始めるたびに読み直す）

- 目標：brief.md の受入基準（MODEL_FEATURES 44 列の出典・時点一覧、上位特徴量の独立再計算と保存済み features の照合（日数・行数・不一致件数）、リーク有無の判定と根拠を report.md に、記録類のコミット・push、ROADMAP s17 節、vault-notes.md）
- 不変条件：
  - **テスト期間（2025-07-01〜2026-06-30）と 2026-07 以降のデータを学習・評価・バックテストに使わない。値も分布も読まない**（点検スクリプトは日付の番人で 2025-07-01 以降のファイルを開かない）。ゲート 1 を実行しない
  - **本番モデル（`models/`）・閾値・`config.yaml` を変えない**。測定の再学習は一時フォルダ（`C:/Users/81901/AppData/Local/Temp/s17/`）に出す。開始時の sha256 は `Temp/s17/prod_sha256_before.txt`
  - `boatev/` のコードを変えない（点検スクリプトはタスクフォルダ内）。変更が必要なら要判断に積む
  - today の実データ実行・取得コマンド・parse / pageparse / features の再実行をしない（読み取りは可）
  - 独立再計算（W2・W3）は `boatev` を import せず、`boatev/features.py`・`boatev/history.py`・`boatev/parse*.py`・`boatev/pageparse.py` を読まない
  - main へマージしない。`.venv` を再作成しない。コミットは記録類のみ

## パス

- REPO: `C:/Users/81901/boatrace` / ブランチ: `feature/boatev`（開始 HEAD `ed24dd4`）/ このPC: DESKTOP-76T1CQK（実行PC）
- WORK: `.claude/loop/s17-leak-audit/`
- ROADMAP: `.claude/loop/ROADMAP.md`
- ルーブリック: `C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md`・`rubric-code.md`（リポジトリに `.claude/rubrics/` は無い）
- サブエージェント: `.claude/agents/{implementer(sonnet),plan-reviewer(opus),code-reviewer(opus)}.md`。`CLAUDE_CODE_SUBAGENT_MODEL` 未設定を確認
- VAULT: このPCでは ClaudeVault を使わず `vault-notes.md` に書く（s02〜s16 と同じ）
- 一時（リポジトリ外）：`C:/Users/81901/AppData/Local/Temp/s17/`

## 検証コマンドと前提

- PY: `.venv/Scripts/python.exe`（Python 3.14）。pandas は入っていない（pyarrow と標準ライブラリで書く）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s17
```
- スクリプトの実行は `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -X utf8 <script> ...`（`-I` は PYTHONIOENCODING を無視するので使うなら `-X utf8` を併用）
- 重い読み込み（再学習・バックテスト）と pytest を同時に走らせない

## 偵察の要点

- 開始時点：HEAD `ed24dd4`、作業ツリーは未追跡 `.claude/loop/s17-leak-audit/` のみ
- 生データ：`data/raw/B/YYYYMM/BYYMMDD.TXT`・`data/raw/K/YYYYMM/KYYMMDD.TXT`（解凍済み、Shift_JIS）、`data/raw/pages/beforeinfo/YYYYMMDD/JJ_RR.html`（892 日）、`data/raw/pages/odds/`。保存済み features は `data/processed/features/YYYYMMDD.parquet`（2,535 日、49 列＋key＋meta `weather_src`・`before_source`）
- **発見 A（偵察）**：生 B ファイルの LZH 内タイムスタンプ（解凍後の mtime）が、valid 365 日中 350 日でレース当日（多くは 11〜19 時）、前日は 15 日だけ。K は当日 20〜22 時。→ 番組表の中身に当日の結果が入っているかを点検の柱にする
- **偵察の手早い確認（processed entries/results、valid のみ）**：nat_win は連続日では一度も変わらない（0 / 168,518 組）、節が替わるときだけ変わる。節の替わり目の変化の符号は「前の節の着順」と 85.9%、「自分の節の着順」と 53.8% 一致（nat_2r は 87.4% / 53.3%）。motor_2r・boat_2r も連続日で変化 0。→ 節の開始時点の値に見える（W3 で独立パースにより正式に確かめる）
- 番組表の B の例（2024-09-05 唐津）：モーター 2 率が全艇 0.00（新モーターの初期化と見られる）、今節成績欄あり（特徴量には使っていない）
- 本番モデル sha256：fundamental.txt `2ac39f55…b2dc`、fundamental.json `f3ff1439…bf`、blend.json `a3f5ef56…75`、config.yaml `7697d558…aa`
- ablation の方法：`train._load_period` の表で対象列を学習・検証とも null にし、`train._train_and_save`・`_train_and_save_blend` を一時の `models_dir` の Config で呼ぶ → `backtest.run_backtest(cfg_tmp, period_name="valid", virtual_bankroll_yen=50000)`。全部 null の列は木で使われないので推論時の値によらない（分割回数 0 を確かめる）

## 進捗

- [x] 偵察
- [x] plan → plan.md（revision 1、17:50）
- [x] plan 評価（2/3 周、APPROVE）
  - R1 **REVISE** MAJOR 1（`review-plan-1.md`）：W4 は boatev の中で読むので日付の番人が効かない → (a) pyarrow の read_table・read_schema を包む。MINOR 7（乱数の揺れ → seed 1・2 の対照 A5・A6、out_dir・report_writer、Temp の assert と本番の控え、T3 の端の節、A4 を率に、grade は対象外、選手名を書かない）→ revision 2
  - R2 **APPROVE**（`review-plan-2.md`、MINOR 3 を反映：番人の例外は BaseException 直下の独自の型・戻り値の assert、LGB_PARAMS の try/finally と params.seed の出力、pageparse.py:229 を一覧に）→ plan status approved
- [x] W1 44 列の出典・時点一覧 → `inventory.md`（Explore の追跡、本体が `features.py:214-253,522-526,762-781`・`history.py:198-206`・`pageparse.py:138` を開いて確認）。所見：オッズ・払戻の経路なし。同日の K からは (1) k_proxy の展示を欠場で null（train だけ、他艇の順位・差にも効く）(2) k_self の気象（締切後の観測）の 2 本。B の時点の検査はコードに無い
- [x] W2 独立再計算（audit_raw.py・audit_recompute.py）— コード評価 3/3 周 APPROVE
  - 実装 1 回目 DONE。本体確認：boatev の import なし（grep）、ruff 2 本 exit 0（リポジトリ全体 296 files）、再実行 17 秒 exit 0 で出力がバイト単位で同じ（`Temp/s17/audit_recompute_rerun.txt`）、出力に選手名なし
  - 結果：14 日・13,752 行の全 43 列（grade を除く）で不一致 0・片方だけ null 0。R4 は全列・全候補で区別できる行の保存値 = C0、候補一致 0（racer_boat_win_rate_1y の C1 は区別できる行 1 → 同じ History の racer_avg_finish_10 の C1 4,234 行・racer_avg_st_10 5,084 行で同日の先行レースの不使用を確認）。R5 page 11,542 一致・k_proxy 2,034 一致、当該レースの K と 100%、隣のレース 6.1〜7.0%。R6 null 176 = 欠場 38＋中止 138、その他 0。R7 page 10,590（全行 N<rno）・k_prev 2,016・k_self 1,146（全部 1R、当該レースの K と 100%）、対照（当該レース自身の K）34.0% / 38.7%
  - 仮決め：風向画像のオフセットを processed before_info と見比べて決定、気象欄が空のページは出典にしない（§5 に無い条件、規則どおりなら 132 行食い違い）、着の表記は processed results と見比べて決定
  - R1 **REVISE** MAJOR 1（`review-code-W2-1.md`）：気象の選び方に §5 に無い「ページの気象欄が空なら使わない」を足し、出力で「選び方は変えていない」と書いた（:534-536、:1083-1085 で確認。空のページ 22 件のうち NR時点 18・0:00現在 4）。リークの見落としにはつながらない → (i)：§5 どおりに数えて食い違いを分類、参考に今の数も。MINOR：風向画像のオフセットを生 K から、知らない着の表記の件数、audit_raw.py:315 の docstring → 同じ implementer に差し戻し
  - 修正 1 回目 DONE（wx_mine を §5 どおり、R8 の分類、参考の数、風向の対応を生データから、知らない表記 0 件、docstring）。本体確認：ruff 2 本、再実行で同一、audit_btiming の出力も不変
  - R2 **REVISE** MAJOR 1（`review-code-W2-2.md`）：R7 の食い違いの内訳が「その他=24」のまま（txt:168・181 で確認）→ 3 周目の修正を依頼（R8 と同じ分類、k_self の内訳、風向の循環の注記、R4 の注記）
  - 修正 2 回目 DONE。本体確認：ruff、再実行で同一、前回との diff は R7 の内訳（気象欄が空 24+108・中止のレース（欄あり）値一致 6・その他 0）・k_self の内訳（1122/24/0）・注記 2 行・開いたファイル 1 行だけ。audit_raw.py のボート番号の修正（W3）後の再実行でも出力はバイト単位で同じ
  - R3 **APPROVE**（`review-code-W2-3.md`。MINOR 3 は受け入れ：R7 の内訳に「その他=0」が出ない（report では明記）、ラベル「中止のレース（欄あり）」の条件が文言より広い（今のデータでは正しい）、注記の「同じ組」は「当てはめの組を含む組」）
- [x] W3 番組表の時点（audit_btiming.py）— コード評価 2/3 周 APPROVE（MINOR-a・b を implementer が修正：txt の T1 の注記を事実どおりに、T3 の本検定を見出しの直下に。本体確認：ruff（304 files）exit 0、再実行で同一、前回との差は注記 1 行と並びだけ）
  - 実装 1 回目 DONE（audit_raw.py は変えていない）。本体確認：boatev の import なし、ruff 2 本 exit 0、再実行 11 秒で出力がバイト単位で同じ、選手名なし
  - 結果：T1 B は当日 350（5 時 10、8〜21 時、16〜18 時に多い）・前日 15、K は当日 362・+2/+11/+13 日 各 1。T2 連続日 168,518 組で nat_win・nat_2r・class・age・loc_win・loc_2r・motor_2r 変化 0、boat_2r 0/167,566、weight 46。T3 (前)/(自)：nat_win 86.00/53.78、nat_2r 87.55/53.15、loc_win 89.34/61.60、loc_2r 90.13/58.98、motor_2r 99.81/54.51、boat_2r 99.76/53.57 → すべて「節の開始前の値」。T4 今節成績欄：D に走がある 7,074 行すべて「D より前の走数」と一致、「D を含む」だけと一致 0。T5 級別は節の中で変化 0、節の替わり目 391 組（2025-01 に 371）
  - R1 **REVISE** MAJOR 1（`review-code-W3-1.md`）：audit_raw._k_row のボート番号が line[27:29] で 3 桁（場 21・22）を 2 桁に切る（本体が K240702 の場 22 で 107→07 を確認）→ T3 の boat_2r の組の数が誤り（判定は不変）。MINOR 6（T1 の stat の番人、T4 の全行、T5 の 1 月の内訳、weight の分類、陽性対照、mtime の前提）→ 同じ implementer に差し戻し（audit_raw.py はボート番号 1 か所だけ）
  - 修正 1 回目 DONE。本体確認：ruff 2 本（302 files）exit 0、再実行で出力同一。B と K のモーター・ボート番号 332,802 件すべて一致、boat_2r 使った組 35,318・(前) 99.76%・(自) 53.60%、陽性対照（次の節の開始値に差し替え）nat_win 53.25/85.79・motor_2r 51.09/99.81・boat_2r 50.65/99.76、T4 2 行以上 129,709 件で食い違い 0、T5 388/3/0。本体が `7z l -slt` で LZH 内の Modified = 解凍後 mtime（2024-09-05 18:10:40、Host OS MS-DOS）を確認
  - R2 **APPROVE**（`review-code-W3-2.md`。reviewer が K の全ファイル 1,824,432 行で旧・新スライスの採否が同じ、値が変わるのは 3 桁ボートの 81,648 行だけと確認）。MINOR-a（txt の注記「LZH は残っていない・確かめていない」が事実と違う）・MINOR-b（T3 の見出しの並び）は記録の正確さのため implementer に直させる
- [x] W4 列群を外した再学習（audit_ablation.py）— コード評価 2/3 周 APPROVE、本実行済み
  - 実装 1 回目 DONE（403 行）。本体確認：ruff 2 本 exit 0、本番 sha256 一致（`sha256sum -c Temp/s17/prod_sha256_before.txt`）、A0 出力 `Temp/s17/ablation_A0_check_W4-1.txt`：s16 の全項目を再現（T 1.3617・ll 1.1986/1.2457/1.7893・α 0.7563・β 0.2999・1.1935/1.2008/1.2602・17,687 件 140.09% CI [134.69,145.50]・上限あり 292 件 148.34%）、一時 fundamental.txt sha256 = 本番 `2ac39f55…b2dc`。A0 は 71 秒。番人：read_table 8,214・read_schema 24,639 回、日付の最大 2025-06-30
  - R1 **REVISE** MAJOR 1（`review-code-W4-1.md`）：A0 が再現しなくても止まらず exit 0（本体が :375-384・:298-321 で確認）。MINOR 5（揺れの幅と差、控えの上書き、位置引数、A0 の分割回数、stderr と assert）→ 同じ implementer に差し戻し（18:01）
  - 修正 1 回目 DONE。本体確認：audit_ablation.py 単体の ruff 2 本 exit 0、本番 sha256 一致、A0 再実行 `Temp/s17/ablation_A0_check_W4-2.txt`：全項目一致・sha256 一致・12 列の分割回数 76〜889（検出の仕組みが働く）
  - R2 **APPROVE**（`review-code-W4-2.md`、MINOR 2 は受け入れ：件数 0 の variant で None の TypeError（実データではまず起きず、起きても exit 1）、整合確認の assert 3 か所）
  - 本実行（本体、18:06〜18:15）exit 0 → `audit_ablation.txt`。外した列の分割回数はすべて 0、A5・A6 の sha256 は A0 と別、本番 sha256 前後一致、parquet の日付の最大 2025-06-30
  - 結果（上限なし 50,000 円）：A0 140.09%（17,687 件）／A1 展示なし 136.49%（−3.60pt、ll +0.0125）／A2 気象なし 141.05%（+0.97pt、ll +0.0009）／A3 K 履歴なし 138.49%（−1.60pt、ll +0.0071）／**A4 番組表だけ 137.36%（14,276 件、CI 131.70〜143.14、市場と同じ集合のモデル単体 1.2227 は市場 1.2602 より良い）**／揺れ A0・A5・A6 の幅 回収率 0.89pt・ll 0.0002
  - 読み：140% の大半は番組表（B）由来の列から。気象を外すと ll は揺れを超えて少し悪化（+0.0009 対 0.0002）、回収率は揺れの幅をわずかに超えて上がる（+0.97 対 0.89）→ 気象が 140% を押し上げている形跡は無い。k_self だけの寄与は分けていない（全体評価 R1 MAJOR-2 で読みを訂正）→ W3（B の時点）が判定の要
- [x] W5 report.md・vault-notes.md・ROADMAP（ヘッダ、s17 節、ループ外の 140% の点検・ゲート 1・閾値の 3 項目）— W2・W3 の最終の数で更新済み
- [x] 全体のテストと全体差分の評価 — pytest 1,302 passed / 1 skipped（94.9 秒、basetemp boatev-pytest-base-s17）。最終の ruff 2 本 exit 0（306 files。ruff format は .md も数えるので評価ファイルが増えるたびに増える）。本番 3 ファイルと config.yaml の sha256 は最後も一致
  - inventory の列名の照合（plan W5）：inventory.md の 34 行の表から列名を展開すると 44 個で、`model.MODEL_FEATURES` の集合と一致（差 0）
  - R1 **REVISE** MAJOR 3（`review-code-all-1.md`）：① report の venue_wind の区別できる行が古い数（正：12,456・13,561・8,568）② A2 を「揺れの範囲・影響なし」と読んだが、ll +0.0009 は揺れ 0.0002 を超え、回収率 +0.97 も 0.89 をわずかに超える。k_self 単独は未分離 ③ k_proxy の欠場 null の経路が判定に無い。MINOR 8（A4 のモデル単体は 1.2227、1,146 は 14 日の数、区別できる行の幅、boat_2r 167,566、features.py:243 が効くのは 24 行だけ、独立性の書き方、spec:166、state.md）→ 本体が report・ROADMAP・state を出典に合わせて修正（0:00現在 の 4 ページは本体が processed before_info で集計：2025-01-08 場 11、03-27 場 03・17、05-18 場 03＝3 日・3 場・4 レース）
  - R2 **APPROVE**（`review-code-all-2.md`。本体が足した主張 3 つを reviewer が processed とコードで確認。MINOR 4（(d) に中止の経路、ROADMAP の W1 の言い方、ruff のファイル数、全体評価のループ実績）を記録に反映）
- [x] コミット・push（このファイルを含めて 1 コミットで feature/boatev に push。コミット後にこのファイルは書き換えない）

## 次にやること

なし（完了）。次は利用者が要判断 1（ゲート 1 に進むか）と閾値を決める

## 要判断

1. ゲート 1 に進むか（推奨 (a)：閾値を決めてから進む。PASS でもゲート 2 で T-5 の影響を測るまでは実運用の見込みにしない。(b) は (ii) の見積もりを先に入れる、spec:166 からの逸脱を含む）。report.md 要判断 1
2. 閾値は既定のまま（s16 要判断 2 から持ち越し。ゲート 1 の前に決める）

## 既知の妥協

- W4 の MINOR 2（件数 0 の variant で None の TypeError、整合確認の assert 3 か所）は受け入れ（実データでは起きず、起きても exit 1）
- W2 の MINOR 3（R7 の内訳に「その他=0」が出ない、ラベル「中止のレース（欄あり）」の条件が文言より広い、注記の「同じ組」の厳密さ）は受け入れ（数は正しい）
- k_self（1R の気象）だけの寄与は分けて測っていない（A2 は気象 4 列の全部を外した）

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: plan §6 の 1〜7（サンプル 14 日、生ファイルからの独立パース、B の時点の検定を足す、疑い列が無くても列群で測る、全部 null で外す、(ii) は範囲外、今節成績は手がかり）。implementer の仮決め：風向画像の番号と方位の対応は生データから当てはめ、K の着の表記は processed results と見比べて決定、今節成績欄の書式は生 B と K で決定
- 評価の主な指摘: plan R1（W4 の番人が boatev の中に効かない）、W2 R1（定義外の条件と誤った注記）・R2（分類の直し漏れ）、W3 R1（K のボート番号の切り詰め）、W4 R1（A0 不一致で止まらない）、全体 R1（report の古い数、A2 の読み、欠場の経路の抜け）
- 2 周以上かかった失敗（Gotcha 候補）: 独立再計算が保存値に合わせて定義を補った（W2、3 周）、固定幅の K のボート番号（W3）、番人が boatev の中に効かない（plan）、生 B のタイムスタンプが当日（偵察）→ vault-notes の Gotcha 4 件
- flag によるモデル切り替え: なし
