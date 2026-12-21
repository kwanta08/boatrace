---
task: s12-parse-k-fix
date: 2026-12-21
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 bd6bbee）
---

# 完了報告 — s12-parse-k-fix（K・B パーサーの未対応表記）

## プロンプト

`.claude/loop/s12-parse-k-fix/brief.md` に基づき、`autonomous-dev-loop` スキルで、長期取得後の全期間 `boatev parse` のエラー（879 日）を利用者承認済みの方針（券種の不成立・特払い・着 L/K・レース不成立）で直し、全 2,535 日をエラー 0 にする。PARSE_VERSION "3"、実サンプルの fixture テスト、修正前 1,656 日との差分の要約、ruff・pytest 緑、コミット・push・ROADMAP・vault-notes。pageparse / features / train / backtest / today と取得コマンドは実行しない。

## 要判断

1. **データ未登録の場の当日運用での扱い**（過去データは仮決めで「その場の行を作らず警告」を実装済み。plan 仮決め 1）
   - B「この場のデータ更新は、いましばらくお待ちください。」（63 場日）と K「データは、この場の全レース終了後に登録されます。」（64 場日）だけの場ブロックは、ブリーフに無い表記。文言そのものが「データは無い」と言っており、LZH を取り直しても埋まらない（全 LZH は 2026-12-09〜10 の取得で、2026-07-30 津のような 4 か月以上前の日も未登録のまま）ので、過去データはその場の行を作らずに書き出した（エラーのままでは 64 日分の全場が書き出されない）
   - 当日運用では挙動が変わる（現挙動は `tests/test_today.py::test_prepare_with_unpublished_venues_pins_current_behavior` で固定）：`today --prepare` は B(D) に未登録の場があってもその場を除いて終了 0。K(D−1) に未登録の場があると、その場が欠けた K(D−1) が履歴に入り、「前日の K がまだ無い」の警告も `missing_ranges` の警告も出ない。警告の行は、その日を parse して書き出した実行でだけ出る（同じ raw の再実行・翌日以降は「飛ばし」で出ない）
   - 選択肢：(1) 今のまま（推奨：過去データの扱いと一貫し、prepare の出力に警告が 1 回は出る）(2) prepare が未登録の場を見たら終了 1・強い警告 (3) 未登録の場を parquet のメタデータに残し、飛ばした回も警告・K の部分欠けを `missing_ranges` 相当で警告し続ける。過去データの扱いを覆すならここで（`PARSE_VERSION` を上げて再実行）
2. **特払いの backtest・today での扱い**（parse の表現は承認済みの方針どおり：単勝特払いは 1 着艇に 70 円の行）
   - 特払いはその勝式の的中者がいないときの払戻（例：2024-07-10 丸亀 1R は 1 着 6 号艇で 2連単・2連複が特払い、複勝の行に 6 号艇が無い）。一般的な規則ではその勝式の購入者全員に 70 円
   - 今の `backtest.resolve_win_payout_yen` と today の精算は payouts の win 行の艇だけを当たりとするので、単勝特払いの 282 レース（2024-07-01 以降は 68）では 1 着艇への単勝が 70 円、他の艇は 0 円（実際は 70 円）になる。1 着艇を買っていた反実仮想では的中者がいるので特払いは起きない
   - 選択肢：(a) 今のまま (b) 単勝特払いのレースは全艇 70 円として精算（推奨：保守的で、`payout_yen == 70` の win 行で判別できる。通常の単勝の最低は 100 円）(c) 評価から除外
3. **退避データの扱い**：修正前の parse の出力（123 MB）を `data/backup/s12-before/` に残した。不要になったら消してよい（このタスクでは消していない）

## 変更

plan は評価 3 周で承認（`review-plan-1.md` REVISE MAJOR 1 → `review-plan-2.md` REVISE MAJOR 1 → `review-plan-3.md` APPROVE、revision 4）。W1 → W3 を直列で、各 work-item は implementer → 本体が検証ゲートを再実行 → code-reviewer。本体はプロダクトコードを書いていない（差分スクリプト `diff_processed.py` だけ本体が書いた）。

- **W1 要約表と払戻**（`boatev/parse_k.py`・`tests/test_parse_k.py`。`review-code-W1-1.md` REVISE MAJOR 1 → `W1-2` APPROVE）
  - 要約表の `不成立`・`特払い` を受ける（summary_payouts に行を作らない）。券種の帯を表示幅（全角 = 2）で決める：NFKC 後の文字位置では全角トークン 1 つにつき後ろが 3 文字ずれ、60 トークンが別の券種の帯に入っていた
  - 詳細の `<券種> 不成立` は行を作らない（単勝の不成立は ParseError のまま）。`<券種> 特払い 70` は着順から組番を導いて 70 円・人気 null（単勝・複勝・2連単・2連複だけ）
  - 単勝の 1 着同着が 1 行に 2 艇を受ける（1 着の艇の集合と一致するときだけ）
  - 要約表と詳細の 不成立・特払い の券種の突き合わせ、同じ券種の重複（両方向）を ParseError に
- **W2 結果行とレース不成立**（`boatev/parse_k.py`・`tests/test_parse_k.py`。`review-code-W2-1.md` APPROVE）
  - L0/L1 で進入が空 → `course` null（ST は `L .` 必須）。K0/K1 の展示タイムが数値なら保持
  - 詳細の `レース不成立` → `races.canceled=True`、results は残し payouts なし。着 00 → `finish`・`status` null、`status_code="00"`（レース不成立のレースだけ）
- **W3 データ未登録の場・表示・PARSE_VERSION・実サンプル**（`boatev/parse_b.py`・`parse_k.py`・`parse.py`、tests 6 ファイル。`review-code-W3-1.md` APPROVE）
  - 未登録の場ブロック（行が 2 行ちょうどで場名と文言が完全一致）は行を作らず `BResult`・`KResult.unpublished_venues` に。`run_parse` が書き出した日に `  警告：データ未登録の場（その場の行は作らない） B: 17 宮島 / K: 17 宮島`、最後に `データ未登録の場 N 場日` を出す
  - `PARSE_VERSION = "3"`（既存テストの `"2"` 固定 3 か所も更新）
  - 実サンプル：14 日分の B・K の実 LZH を `tests/fixtures/real/lzh/`（git 管理外）に置き、`tests/test_parse_real.py::test_real_s12_*` 14 本（このPCで skip されずに通過）
  - today の prepare の現挙動を固定するテスト（`boatev/today.py` は無変更）
  - 計画外：`tests/test_schedule.py::test_real_b_races_consecutive_from_1` の 3 行（plan どおりに置いた `b200803.lzh` の宮島 0 レースで落ちるため、文言を確かめて続ける形に。評価で範囲内と判定）
  - W2 評価の軽微な所見 3 点（テスト 1 本、文言、match の固定）を同時に入れた
- **全体差分**（`review-code-all-1.md` APPROVE）：結合レベルの指摘なし。下流（history・train・betslog・backtest・pageparse・features）に合成 K を通して確認
- **ROADMAP**：フェーズ表の parse の行、s03・s11 節の古くなった記述への注記、「s12-parse-k-fix で済んだこと・後続への申し送り」節（決定と却下した案、要判断、申し送り）、ループ外に 3 項目

## 検証

- 検証ゲート（最終）：`ruff check .` exit 0、`ruff format --check .` exit 0、`pytest` **1231 passed / 1 skipped**（開始時 1158 passed / 1 skipped。skip は既存の `tests/test_precheck.py:530`）
- **V1 全期間 parse**（`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m boatev parse --config config.yaml`、2026-12-21 16:28〜16:30、ログ `data/backup/s12-parse.log`）：**exit 0、「対象 2535 日 / 書き出し 2535 / 飛ばし 0 / エラー 0　経過 155.2 秒」**、「データ未登録の場 64 場日」、警告の行 61 日
- **V1 差分**（`.venv/Scripts/python.exe -I .claude/loop/s12-parse-k-fix/diff_processed.py data/backup/s12-before/processed data/processed`、出力 `data/backup/s12-diff.txt`）：

| table | 修正前の日 | 修正後の日 | 共通 | 一致 | 食い違い | 修正後に無い | 新しい日 |
|---|---|---|---|---|---|---|---|
| races | 1656 | 2535 | 1656 | 1656 | 0 | 0 | 879 |
| entries | 1656 | 2535 | 1656 | 1656 | 0 | 0 | 879 |
| results | 1656 | 2535 | 1656 | 1656 | 0 | 0 | 879 |
| payouts | 1656 | 2535 | 1656 | 1656 | 0 | 0 | 879 |

  - 修正前に出力のあった 1,656 日は、4 テーブルとも（メタデータを除き）列・行・値・行順まで完全一致。変わったのは新しい 879 日（修正前はエラーで出力なし）だけ。parse_version は修正前 "2"×1,656、修正後 "3"×2,535
  - 新しい 879 日の新しい表記の行（棚卸しとの照合）：

| 項目 | 件数 | 棚卸し |
|---|---|---|
| 単勝 70 円（特払い、人気 null） | 282 | 単勝特払い 282 |
| 複勝 70 円 | 20 行 | 複勝特払い 10 レース × 2 |
| 2連複 70 円 | 16 | 16 |
| 2連単 70 円 | 2 | 2 |
| races canceled=True で results あり（レース不成立） | 56 | 56 |
| results 着 00（finish・status とも null） | 41 | 41 |
| results L で course null | 114 | 114 |
| results K で展示タイムあり | 4 | 4 |
| 単勝 2 行以上（1 着同着） | 3 | 3 |
| races canceled=None（K だけ未登録の 2026-05-16 尼崎） | 12 | 12 レース |
| results のあるレースで単勝の行が無い | 56 | レース不成立 56 |
| 同 複勝 / 2連単 / 2連複 / 拡連複 / 3連単 / 3連複 の行が無い | 164 / 60 / 166 / 549 / 223 / 600 | 不成立 108 / 4 / 110 / 493 / 167 / 544 ＋ レース不成立 56 |

## 発見

- ブリーフに無かった表記：データ未登録の場（B 63・K 64 場日。B の 63 場日はすべて K も未登録、K だけは 2026-05-16 尼崎）と、単勝の 1 着同着が 1 行に 2 艇（3 件）。前者は要判断 1、後者は同着の既存の扱いと同じ系統として対応
- 要約表の帯のずれ（全角トークン）を偵察で見つけ、表示幅で数えると全ファイルで要約表と詳細が 1 件も食い違わないことを確かめてから plan に入れた
- ブリーフの数の訂正：前回のログの最終行は「対象 2535 日 / 書き出し 1646 / 飛ばし 10 / エラー 879」。ブリーフの「889 日がエラー」は飛ばし 10 日を含む（出力のあった日は 1,656 で一致）
- 下流の確認（brief §3）：欠場艇の展示タイムを results に残しても、`pageparse.k_proxy_rows` が status=K なら null にするので before_info は変わらない（既存テスト `tests/test_pageparse.py:268`）。`pagecheck` の展示照合は該当 4 行がページの無い期間
- 仮決め（plan §3）：着 00 の表現、L の進入の空は ST `L .` のときだけ、K の展示は数値なら保持、単勝の不成立と拡連複・3連単・3連複の特払いは ParseError、要約表の帯は表示幅、未登録の場の判定は 2 行ちょうど・完全一致。implementer の仮決め：同じ券種の行の重複は ParseError、レース不成立のレースは着 01〜06 が 1 艇でもあれば ParseError（00・F の数は縛らない）、未登録判定は空白を除いて場名を比べる
- 残した妥協・申し送り（ROADMAP の s12 節）：単勝特払いのレースのオッズページの形は未確認、`pagecheck._check_odds` が単勝特払いを不一致に数えうる、history でレース不成立のレースが 1 着率の分母を増やす（56 レース）、`boatev/betslog.py:628-631` のコメントが古い（挙動は正しい）、当日の B に未登録の場があるときの `today --race`・取得側の挙動は未確認
- 全スイートで `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が WinError 5 で 1 回落ち、単体 5/5・再実行で緑（s11 に続き 2 回目、lzh.py は無変更）
- 退避と記録：`data/backup/s12-before/processed/`（修正前の 4 テーブル）、`data/backup/s12-parse.log`、`data/backup/s12-parse.exit`、`data/backup/s12-diff.txt`（いずれも git 管理外）
- Vault：このPCでは ClaudeVault を使わず `vault-notes.md` に下書き（ADR 0027〜0030、Gotcha 3 件、session）。開発PC の Vault に転記する
- 評価の周回：plan 3 周、W1 2 周、W2 1 周、W3 1 周、全体差分 1 周。implementer はプロジェクト定義の sonnet、評価は opus。flag によるモデル切り替えは無し
- 次に利用者が実行するもの：全期間の `boatev pageparse` → `boatev features` → `boatev train` → valid のバックテスト（既存の 10 日分の before_info・features は PARSE_VERSION の更新で作り直しになる）
