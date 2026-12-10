# Vault 記録の下書き（s06-train-fundamental、2026-12-10）

このPC（実行PC）の Vault には `projects/boatrace/` が無いため、リポジトリ外への変更を避けてここに下書きを置く（s02〜s05 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する（ADR 番号は s05 の 0012〜0015 の続き）。秘密情報・選手名・実 ID は含まない。

---

## ADR 0016 — 勝率モデル段階 1 は LightGBM 4.6.0 の生スコアをレース内 softmax し、β=1/T の凸最小化で温度 T を決める

- status: accepted / date: 2026-12-10 / task: s06-train-fundamental
- 文脈：spec「モデル」段階 1 は、LightGBM の二値分類（1 着なら 1）で各艇のスコア s を出し、レース内で softmax をかけて温度 T を検証期間の対数損失最小で決める。`pip install --dry-run` で LightGBM 4.7.0 はブリーフ許可外の `narwhals` を要求するが、4.6.0 は `numpy`（2.5.5）・`scipy`（1.18.1）のみで Python 3.14.6 に導入可能
- 決定：`lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1` を固定。特徴量は `FEATURE_COLUMNS` から全行 null の文字列列 `grade` を除いた 48 列 `MODEL_FEATURES`、カテゴリ列は `("jcd", "wind_dir")`、`scores()` は LightGBM の生スコア（対数オッズ、`raw_score=True`）を使う。`fit_temperature` は `β = 1/T` として `scipy.optimize.minimize_scalar(method="bounded")` で `T ∈ [0.05, 20.0]`（境界相対 `1e-3` 以内は警告フラグ）を解き、同着時は目標を `1/勝者数`、全艇同スコア時は `(1.0, False)` とする
- 却下した案：(a) LightGBM の確率予測 `p_bin` に `log` を取って softmax する（境界付近で歪み、`raw_score=True` の対数オッズと異なる）(b) 4.7.0 + `narwhals` を導入する（許可依存外）(c) 10 区分校正表を等分位で作る（モデル・期間間で同幅比較できないため等幅にした）
- 確認：合成 5,000 レースのシミュレーションで真の `T0 = 2.0` を相対誤差 10% 未満で回復、格子比較で最小性を確認、`test_pins_match_installed` で venv 配布物と固定の一致を確認
- 覆す条件：`grade` の出典が決まって数値符号化したら `MODEL_FEATURES` に加える（`FEATURES_VERSION` も更新）

## ADR 0017 — 勝率モデルの保存は LightGBM テキスト形式（LF バイト列）＋ JSON（sha256 照合・pickle 不使用）

- status: accepted / date: 2026-12-10 / task: s06-train-fundamental
- 文脈：spec「前提と制約」は「LightGBM の標準のテキスト形式と、T・α・β は JSON で保存する。pickle は使わない」を定める。Windows 環境の非 ASCII パスや CRLF 変換・部分書き込みによるモデルと JSON の不整合を防ぐ必要がある
- 決定：`save_fundamental` は `booster.model_to_string(num_iteration=best)` を UTF-8 バイト列（LF のまま）で `fundamental.txt` に、メタ情報（`format="boatev.fundamental/1"`、`model_file`、`model_sha256`、`temperature`、`features`、`params`、`valid` 対数損失と校正表等、`allow_nan=False`）を `fundamental.json` に、それぞれ `.` 始まり一時ファイルから `os.replace` でモデル → JSON の順に保存する。`load_fundamental` は Python でバイト列を読み `lgb.Booster(model_str=...)` で復元し、format・sha256・features 並び・正の有限温度を照合する
- 却下した案：(a) `booster.save_model(str(path))` やパス渡し読み込み（Windows の非 ASCII パス対策と `sha256` 一致保証のため `model_str`＋バイト列書き込みにした）(b) pickle / joblib（spec 禁止、`test_no_pickle` でソース検査）
- 確認：`test_save_load_round_trip`（非 ASCII パス・ビット一致のスコア復元）、`test_load_rejects_mismatched_pair`・`test_load_rejects_missing_or_bad_json`・`test_save_keeps_old_pair_on_failure`、`test_no_pickle`
- 覆す条件：フェーズ 8 `train-blend` で段階 2 の JSON と `model_sha256` を紐づける仕様に変更が出た場合

## ADR 0018 — `boatev train` のラベル付け・除外規則と学習前鮮度ゲート

- status: accepted / date: 2026-12-10 / task: s06-train-fundamental
- 文脈：features 表（ADR 0014）にはラベルが無く欠場艇・中止レース行も残り、s05 申し送りでは `boatev features` が終了 1 の日に古い features が残る。またテスト期間（`DEFAULT_PERIODS` の `test`）や `odds_win`・`payouts` は決して読んではならない
- 決定：`train.label_rows` は `results`・`races` と突き合わせて `canceled` / `no_results` / `no_result_row` / `absent`（`status == "K"`）/ `no_winner` の順に除外を数え、F・L・S は対象（ラベル 0）に残す。学習前に `split.DEFAULT_PERIODS` の `train`・`valid` のみ抽出し、`features.entry_dates` と `features.table_dates(..., "features", ...)` の和集合を `features.stale_days`（内部で `_KDays(data_dir, before=max(dates))` を使用し `max(dates)` より後のファイルを開かない）で検査して古い・欠損・`entries` 無しの日があれば終了 1 で何も書かない。`train.py` はテスト容易性のため `model.*` をモジュール属性経由で呼ぶ
- 却下した案：(a) `entry_dates` だけ検査する（`entries` が消えて `features` だけ残る日を `read_processed` が読んでしまうため和集合にした）(b) テスト用に期間をずらして実データ学習を行う（ブリーフ禁止）
- 確認：`test_test_period_never_opened`・`test_odds_and_payouts_not_read`（`pq.*` 記録係＋陽性対照）、`test_stale_features_refused[before_info|entries|features]`、`test_data_shortage`、`test_existing_model_kept_on_failure`
- 覆す条件：ステップ 8 で学習・検証期間が確定したら `split.DEFAULT_PERIODS` を更新する

---

## Gotcha — Windows Temp 上書き時の `os.replace` における一過性 `PermissionError: [WinError 5]`

- 症状：pytest 実行中に `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` の `os.replace(src, dest)` で `PermissionError: [WinError 5]` が 1 回発生し、直後の同一コマンド再実行では 616 passed / 4 skipped で成功した
- 原因：非昇格プロセスかつ ACL 正常環境における Windows 上の一過性のファイルハンドル競合（ウイルス対策・インデクサ等の一時ロック）と見られる
- 対処：権限設定や環境を変えず再実行で再現しないことを確認し、作業記録に事実として残す（テストコードに sleep やリトライは入れない）

---

## session 2026-12-10（実行PC）— s06-train-fundamental

- 目的：ROADMAP フェーズ 7（spec 実装順序 10・モデル段階 1）。LightGBM 二値分類＋レース内 softmax＋温度 T 決定＋テキスト/JSON 保存・読み戻し＋10 区分校正表＋`boatev train` CLI
- 結果：`boatev/model.py`（スタブ → 計算・学習・保存/読み戻し）、`boatev/train.py`（新規）、`boatev/features.py`（`entry_dates`・`table_dates`・`stale_days`・`_KDays(before=)`）、`boatev/cli.py`（`train` 追加）、`requirements.txt`・`pyproject.toml`（`lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1`）、テスト 49 本追加（567 passed / 4 skipped → 616 passed / 4 skipped）。実データスモークは検証期間 0 日のため終了 1（データ不足、`models/` 未作成）で「データ不足で未実施」と記録
- 評価：plan 2 周（R1 MAJOR 2 → R2 APPROVE、rev 2.1/2.2 反映）、W1 2 周（R1 MAJOR 1 → R2 APPROVE）、W2 2 周（R1 MAJOR 1 → R2 APPROVE）、W3 1 周（APPROVE）、W4 1 周（agy `gemini-4-neon-high` で APPROVE）、全体差分 1 周（agy `gemini-4-neon-xhigh` で APPROVE）
