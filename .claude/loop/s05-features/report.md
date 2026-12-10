---
task: s05-features
date: 2026-12-09
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev
---

# 完了報告 — s05-features（ROADMAP フェーズ 6 `features`、spec 実装順序 9）

## 要判断

1. **直近 10 走の窓（新規 → 2026-12-10 利用者決定：このまま＝1 年の窓の中の最後の 10 走。コードは変えない）**：spec の「直近10走の平均着順・平均ST」に期間の指定が無い。features は「直近 1 年の窓の中の最後の 10 走」で数える（plan 仮決め 5。依存を 365 日に限って飛ばし判定の指紋を有限にするため）。1 年以上走っていない選手は 10 走を遡らない。期間なしで遡るべきなら History と指紋の窓を変えて `FEATURES_VERSION` を上げる
2. **brief の「読み出しは read_processed を正」との差（新規 → 2026-12-10 利用者決定：文言どおりに直す。s05-features-fix で対応済み）**：features は入力を日ごとに `parse._dest` で直接読む（pageparse の `_read_rows` と同じ流儀。飛ばし判定にファイルのメタデータが要り、全期間を一度に読むと数 GB になるため。plan 仮決め 12）。出力は `read_processed(data_dir, "features")` で読める。文言どおりを求めるなら直す
3. **races.grade の出典**（継続）：手を付けていない。features の grade 列は全行 null のまま通している
4. **1 点の上限額**（継続）：`betting.bet_cap_yen` は仮置きの 1000 のまま
5. **Vault への転記**（継続）：このPCの Vault に boatrace プロジェクトが無い。ADR 0012〜0015・Gotcha 1 件・session の下書きを `vault-notes.md` に置いた
6. **このPCの git の作成者情報**（継続）：未設定のまま、`git -c` で kwanta08 を指定してコミットした
7. **pytest の残骸の削除**（継続）：判定は回避策コマンドで行った
8. **欠場の表記の確認**（s04 から継続）：欠場のある 3 レースのページは未取得（このタスクでは取得しない）

## プロンプト

`.claude/loop/s05-features/brief.md` を、autonomous-dev-loop、CLAUDE.md、ROADMAP の規則に沿って最後までやる。依頼の中身は次のとおり。
- 特徴量表を Parquet から作る（spec「特徴量設計」の 7 区分：枠・期別・機材・直前・相対値・履歴・場の特性）
- リーク防止（時点ルール 1〜6）：履歴・場の特性は前日までの K だけ（同日の前レースも使わない）、結果列とオッズを特徴量に使わない。これをテストで機械的に確かめる
- 日付単位の分割ユーティリティ（同じ日が学習・検証・テストをまたがない）
- 前タスクの申し送り（レースの集合、直前情報の気象の扱い (1)〜(4)、出力形式）を plan で決めて記録する
- 同時に動いている長期取得（BoatEvFetchLong）に触れない：取得コマンドを実行しない、`data/raw/` を読み書きしない、長期分の parse・pageparse をしない。実データの確認は parse・pageparse 済みの 10 日分だけ
- 検証ゲート（ruff check・ruff format --check・回避策つき pytest）を通して `feature/boatev` にコミットして push する（作成者は `git -c` 方式）。ROADMAP のフェーズ 6 の状態と申し送り、報告と state を作業フォルダに残す
- やらないこと：フェーズ 7 以降（学習・モデル）、取得、テスト期間でのバックテスト、自動投票、main への merge、races.grade

## 変更

plan は評価 2 周で承認（`plan.md` rev 2）。work-item ごとに implementer → 本体が検証を再実行 → code-reviewer の順で回した（W1 と W2 は触るファイルが別なので並行）。依存は足していない（pyarrow と標準ライブラリだけ）。

- **W1 日付分割ユーティリティ**（implementer sonnet、評価 1 周で APPROVE）
  - `boatev/split.py`（新規）：`Period`、`DEFAULT_PERIODS`（spec「検証」の仮置き：学習 2020-01-01〜2024-06-30 / 検証 2024-07-01〜2025-06-30 / テスト 2025-07-01〜2026-06-30）、`validate_periods`（逆順・名前の重複・重なりは ValueError）、`period_of`、`split_by_date(table, periods, *, include_test=False)`（行の日付＝date 列か race_id の先頭 8 桁だけで分ける。テスト期間は既定で返さない）
  - `tests/test_split.py`（新規、14 件）
- **W2 K の履歴の集計**（implementer opus、評価 1 周で APPROVE）
  - `boatev/history.py`（新規）：`History(days=365, last_n=10)`。`add_day`（日付の昇順で 1 日ずつ K を足す）、`snapshot(asof)`（足した日のどれかが asof 以降なら ValueError、窓より古い日を捨てる）、`HistoryView.racer`（直近 10 走の平均着順・平均 ST、1 年の F 回数、艇番別の 1 着率）・`venue`（場×艇番、場×風向×艇番の 1 着率）。選手ごとの両端キュー＋カウンタと日ごとの寄与で、1 走の追加・削除は償却 O(1)
  - `tests/test_history.py`（新規、17 件）：定義どおりの単発の値、窓の境界（6 値すべて）、同日以降の拒否、固定の種の合成データで毎日 snapshot を進めて素朴な全走査と突き合わせ（窓 7 日・365 日の 2 通り）
- **W3 1 日分の特徴量の組み立て**（implementer opus、評価 1 周で APPROVE）
  - `boatev/features.py`（スタブ → 計算部）：列の定数（49 列）・`SCHEMAS["features"]`・`FORBIDDEN_INPUTS`・符号（級別・風向）・`build_day`（純粋な関数）。気象は「締切前に公開される観測」の 4 規則（page → k_prev → k_self → null）、レース内相対値（11 指標の順位と平均との差）、ナイター（同じ場日の最終締切 ≥ 18:00）、履歴・場の列は HistoryView から
  - `tests/test_features.py`（新規、前半）：各列の写しと符号、気象の規則と境界、相対値の同値・null、spec の表の各項目に列があること
- **W4 `boatev features` とリーク防止テスト**（implementer opus、評価 1 周で APPROVE、評価後の小修正 1 回）
  - `boatev/features.py`（runner）：`run_features`。対象日は entries のある日、指紋（D の 3 表と窓の K のメタデータ・`FEATURES_VERSION`）で飛ばす、やり直す日が無ければ履歴を読まない、「D を作ってから D の K を足す」、日のエラー（races・before_info が無い、before_info が今の K から作られていない、想定外の入力、列の欠け）、窓の日の K が読めないときは打ち切り。書き出しは `parse.write_tables`（一時ファイル→置き換え）
  - `boatev/parse.py`：`read_processed` が features も読む（遅延 import、既存の table は不変）
  - `boatev/cli.py`：`boatev features [--from] [--to] [--force] [--config]`
  - `tests/test_features.py`（後半）・`tests/test_cli.py`（features を実装済みに、6 件）・`tests/test_features_leak.py`（新規、L1〜L9）
  - 評価後の小修正：窓の日の `add_day` の ValueError を打ち切りに、列の欠けた表の KeyError をその日のエラーに（どちらもトレースバックで落ちていた。テスト 2 件）
- 文書：`.claude/loop/ROADMAP.md`（フェーズ 6 完了、s05 の申し送り、ループ外に直近 10 走の窓）、作業記録 `.claude/loop/s05-features/`（brief・state・plan・review-*・report・vault-notes）

### 申し送りで決めた点（brief の「plan で決めて記録する」）

- レースの集合：**B 基準**（entries にあるレースだけ。K にだけあるレースは期別・機材が作れないので出さない）。欠場艇・中止レースの行も残す（判定に K を使わない。学習で除くのはフェーズ 7）
- 気象 (1) 1R の page の「HH:MM現在」：締切より後なら使わず、そのレース自身の K（k_self）。締切以前（当日運用で取ったページ）なら使う
- 気象 (2) page と k_proxy が混ざる期間：**ページの時点に寄せる**。N≥2 は page の「(N−1)R時点」か、無ければ K の N−1 レース（k_prev）。page と k_prev は同じ値（実データ 66/66）なので、期間で分けずに 1 つの規則で済む。出典は weather_src 列に残す
- 気象 (3) 展示タイム：before_info の値を出典を問わず使う（page と K で 132/132 一致済み）
- 気象 (4) 展示進入・チルト・部品交換：before_info の値のまま（k_proxy は null、時点ルール 3）。部品交換は有無（0/1）
- 出力形式：テーブル `features`、1 行 = (race_id, boat)、`data/processed/features/<YYYYMMDD>.parquet`（parse・pageparse と同じ 1 日 1 ファイル）。ラベル（着順）は入れない

## 検証

- 検証ゲート（本体が最後に実行）：`ruff check .` All checks passed、`ruff format --check .` 全ファイル整形済み、`.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s05` → **558 passed / 4 skipped**（開始時 456 passed / 4 skipped、16 秒）。skip 4 件は既存のもの：欠場の実ページの受け口 3 件（`tests/fixtures/real/pages/` に 20231209 の 21_10・19_08、20261109 の 02_07 が無い）と precheck の実 B 1 件（`tests/fixtures/real/lzh/` に該当ファイルが無い）。新規・変更したテストに skip は無い
- **リーク防止テストが受入基準②をカバーしていること**（`tests/test_features_leak.py`。比べる出力はどれも別の tmp ディレクトリで初めて `run_features` を回して作り、その日の「書き出し」と終了 0 を確かめてから比べる。指紋の飛ばしで素通りしない。「変わらない」側ごとに「変わる」側の陽性対照がある）
  - 「前日までの K だけ」：L2（D−1 の着順を変える → D の履歴列が素朴な計算どおりに変わる、他の列は不変）、L4（D＋1 を足す・変えても D は不変）、L5（D−365 の走は入り D−366 は入らない）。構造として `History.snapshot` が同日以降の K の入った状態を拒否（`test_snapshot_rejects_same_or_later_day`）
  - 「同日の前レースも使わない」：L3（D の 1R の着順・ST を変えても D の 2R のその選手の行は不変。陽性対照は D＋1 で変わること）、L1（D の全レースの結果を変えても D は全列一致）
  - 「結果列（本番進入・ST・レースタイム・着順）を使わない」：L1（D の results の course・st・finish・status・status_code・race_time、races.canceled、payouts を書き換え、K の sha も変えて before_info を作り直しても D の全列一致）、L7（FEATURE・META の列に `FORBIDDEN_INPUTS` が無く、出力の列が KEY ∪ FEATURE ∪ META と一致）
  - 「オッズを使わない」：L6（odds_win・payouts に壊れたファイルを最初の実行の前に置いても終了 0 で出力が一致。pyarrow.parquet の読み出し関数を包んで記録したパスに odds_win・payouts が 0 件、entries・races・before_info・results はそれぞれ 1 件以上）、L7
  - 気象の時点（時点ルール 2）：L8（3R の気象は 3R 以降の K を変えても不変、2R の K を変えると変わる。1R の「HH:MM現在」は締切後なら使わず、締切以前なら使う）。展示進入・チルト・部品交換（時点ルール 3）：L9
  - 評価役が一時コピーで実装を壊して確かめた：W4 評価で 20 通り（同日の K を履歴に入れる、窓 366・364 日、気象で後のレースを見る、page の時刻条件なし、payouts を読む、canceled を反映、指紋から各入力を外す など）、W2 評価で 13 通り。すべてテストが落とした
- 日付の分割（受入基準③）：`test_same_date_never_in_two_periods`（2019-12-01〜2026-07-31 の全日、date 列あり・なしで同じ日が 2 期間に出ない）、`test_boundaries`（期間の端 8 点）
- 実データ（data/processed の 10 日分。data/raw には触れていない、ネットワークなし）
  - `boatev features`：1 回目 10 日書き出し・エラー 0・終了 0・0.5 秒（8,856 行＝entries の行数、スキーマ一致）、2 回目 10 日飛ばし・0.2 秒。最終コードで `--force` した出力は 1 回目と値・メタデータとも一致、続く実行は 10 日飛ばし
  - weather_src：k_prev 7,986 / k_self 732（すべて 1R）/ page 66（12R のページ）/ null 72（2026-12-02 びわこ全 R 中止）。before_source：k_proxy 8,646 / page 132 / null 78。page の気象＝K の N−1 レース 66/66
  - 履歴・場の 6 列を、results を全走査する素朴な計算（リポジトリ外のスクリプト）と全 8,856 行で突き合わせて食い違い 0。全体差分の評価役も独立に同じ突き合わせをして 0
  - 履歴の埋まり：2023-12-09・2025-12-09 は 0%（窓に前の日が無い）、2026-12-08 は選手の平均着順 89%・場×艇番 100%。ナイター＝1 は 01・07・12・15・19・20・24 の 7 場だけ

## コミット

- d45d086「parse・pageparse の出力から特徴量表を作る features と日付の分割を追加（spec ステップ 9）」（`feature/boatev`、作成者は `git -c` で kwanta08）。push 成功（origin/feature/boatev = e1715d0..d45d086）
- 続けてこの報告と state の追記コミットを積んで push する

## 発見

- **気象は 1 つの規則で済んだ**：s04 で分かった「ページの気象は (N−1)R の時点」に合わせ、K の側も N−1 レースを使うと、page の期間と k_proxy の期間で気象の意味が揃う（page＝K の N−1 が 66/66）。1R だけは前のレースが無いので自分の K（spec 時点ルール 2 の代用）
- **plan 評価で潰れた危険な前提（Gotcha 候補）**：リーク防止テストを同じ data_dir で 2 回走らせて比べると、指紋に入らない入力（D＋1 の K、odds_win）を変えても 2 回目が「飛ばし」になり、誤った実装でも緑になる（R1 MAJOR-1）。比べる出力は別ディレクトリの初回実行で作る形にした
- **増分の窓の更新は素朴な計算との突き合わせで担保**（R1 MAJOR-2）：窓から出る走を引き忘れる誤りは単発のテストでは捕まらないので、毎日 snapshot を進めて全走査と比べるテストを足した。評価役の 557 回の突き合わせとミューテーション 13 通りでも食い違い・見逃し無し
- **仮決め**（plan.md の 1〜14）：B 基準、欠場艇・中止レースも残す、気象は締切前の観測、天候は入れない、直近 10 走も 1 年の窓（要判断 → 2026-12-10 利用者決定：このまま）、F・L・S は 6 着扱い・平均 ST は F・L を除く、場×風向は艇番ごと、1 着率の窓も 1 年、ナイター 18:00、相対値の母集団は entries の 6 艇、grade はそのまま、日ごとに `parse._dest` で読む（2026-12-10 利用者決定で `read_processed` 経由に変更、s05-features-fix）、期間はコードの定数、テスト期間は既定で返さない
- **既知の妥協**：`--from/--to` を絞っても全期間の K のメタデータを最初に読む。全期間（約 7 年）の所要時間は未計測（評価役の History 単体の試算は 7 年分 78.5 秒・96MB）。エラーの日は古い features が残る（parse と同じ流儀。フェーズ 7 は features の終了 0 を確かめてから読む）。長期分で K の風向に 9 値以外があればその日がエラーになる。ナイターの閾値は 11〜12 月の 10 日分だけで決めた
- **評価の周回**：plan 2 周（R1 MAJOR 2 → R2 APPROVE）、W1〜W4 とも 1 周で APPROVE、全体差分 1 周で APPROVE。評価後の小修正 1 回（W4）
- **モデル別の呼び出し**：plan-reviewer fable 2 回、implementer sonnet 1 回（W1）、implementer opus 3 回＋続き 1 回（W2・W3・W4＋小修正）、code-reviewer opus 4 回（W1〜W4）、code-reviewer fable 1 回（全体）。昇格なし、flag によるモデル切り替えなし
- **Vault**：このPCの Vault に boatrace プロジェクトが無いので、ADR 0012（気象は締切前の観測に揃える）・0013（履歴の窓 365 日と指紋）・0014（特徴量表の形：ラベルなし・欠場も残す・整数の符号）・0015（分割はテスト期間を既定で返さない）、Gotcha 1 件、session を `vault-notes.md` に下書きした
- **長期取得との並行**：取得コマンド・data/raw・長期分の parse／pageparse には一度も触れていない。書いたのは data/processed/features/（10 日分）と作業記録・コードだけ
