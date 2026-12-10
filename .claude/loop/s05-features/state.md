---
task: s05-features
plan: max
updated: 2026-12-09（完了）
---

# s05-features（ROADMAP フェーズ 6 features、spec 実装順序 9）

このファイルだけで再開できるように保つ。項目が終わるたびと、サブエージェントを呼ぶ直前に更新する。

## パス
- REPO: C:/Users/81901/boatrace（このPC = 実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev（開始 e1715d0）
- WORK: .claude/loop/s05-features（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md）
- ROADMAP: .claude/loop/ROADMAP.md、前タスク: .claude/loop/s04-pageparse/state.md、.claude/loop/s03-parse/state.md
- 仕様: docs/spec.md「特徴量設計」（表と時点ルール 1〜6）「検証」（期間の表）「データ仕様」「実装順序」9
- ルーブリック: C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md / rubric-code.md（リポジトリに .claude/rubrics は無い）
- エージェント定義: REPO/.claude/agents/（implementer / plan-reviewer / code-reviewer）
- VAULT: このPCの Vault に boatrace プロジェクトが無い（s02〜s04 と同じ）→ 記録の下書きを WORK/vault-notes.md に置く
- スクラッチ（リポジトリ外）: C:/Users/81901/AppData/Local/Temp/boatev-scratch/s05/（q1〜q3.py。data/processed だけ読む）

## 同時実行中の長期取得（触れない）
- タスクスケジューラ BoatEvFetchLong が download → odds → beforeinfo を実行中（ログ C:/Users/81901/boatev-loop/fetch-long.log）
- 取得コマンドを実行しない。data/raw/ は読みも書きもしない。長期分の parse / pageparse をしない
- 実データの確認は parse・pageparse 済みの 10 日分（data/processed、2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08）だけ

## 検証コマンドと前提
- PY: .venv/Scripts/python.exe（3.14.6、作成済み。再作成しない）。config.yaml 作成済み（role: exec、sevenzip 変更しない）
- 昇格した端末で取得・解凍・pytest を走らせない。ネットワークに出ない（新しい依存も入れない）
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s05
```
- basetemp はプロセスごとに分ける：本体 boatev-pytest-base-s05、implementer boatev-pytest-impl-s05-W<n>、reviewer boatev-pytest-rev-s05-W<n>
- 開始時点（本体で確認）: ruff 2 本クリア、456 passed / 4 skipped（11 秒）
- git: user.name / user.email は未設定。コミットは `git -c user.name=kwanta08 -c user.email=<既存コミットと同じ>` で（設定は変えない）

## 進捗
- [x] 偵察（下の「偵察で分かったこと」）
- [x] plan → plan.md（rev 1、work-item 4、タスク risk high）
- [x] plan 評価（2/3 周）R1 REVISE（MAJOR 2＝飛ばしで素通りするリーク防止テスト・増分更新の突き合わせ無し）→ rev 2 → R2 APPROVE。plan.md status: approved
- [x] W1 日付分割（split.py）— implementer sonnet DONE、本体再実行 470 passed / 4 skipped（test_history 除外）、ruff 2 本クリア（対象 2 ファイル）→ コード評価 1/3 周 R1 APPROVE
- [x] W2 K の履歴（history.py）— implementer opus DONE（test_view_invalid_after_change を追加、古い HistoryView は RuntimeError）、本体再実行 487 passed / 4 skipped、ruff 2 本クリア → コード評価 1/3 周 R1 APPROVE（評価役の 7 年分の試算 78.5 秒・96MB）
- [x] W3 1 日分の特徴量の組み立て（features.py の計算部）— implementer opus DONE（テスト 22 本）、本体再実行 509 passed / 4 skipped、ruff 2 本クリア → コード評価 1/3 周 R1 APPROVE（未テストのエラー分岐は W4 で足す）
- [x] W4 features コマンド（書き出し・飛ばし・CLI）とリーク防止テスト — implementer opus DONE（L1〜L9、W3 の未テスト分岐も追加。features.py を一時的に壊して L3〜L8 が落ちることを確認済みと報告）、本体再実行 556 passed / 4 skipped（14.9 秒）、ruff 2 本クリア → コード評価 1/3 周 R1 APPROVE（評価役が一時コピーで 20 通り壊して全部落ちることを確認）。確認できなかったことの小修正（add_day の ValueError → 打ち切り、列の欠けた表の KeyError → 日のエラー）→ implementer DONE（test_window_day_with_other_date_race_id_stops・test_missing_column_is_day_error 追加）、本体再実行 558 passed / 4 skipped（15.8 秒）
- [x] 実データ 10 日分で features（本体、W4 R1 前のコード）— 1 回目 10 日書き出し・エラー 0・終了 0・0.5 秒（8,856 行＝entries、スキーマ一致）、2 回目 10 日飛ばし・0.2 秒。weather_src：k_prev 7,986 / k_self 732（全部 1R）/ page 66（12R）/ null 72（びわこ 12-02 全 R 中止）。before_source：k_proxy 8,646 / page 132 / null 78。page の気象＝K の N−1 レース 66/66。履歴・場の 6 列を素朴な全走査（スクラッチ q5.py）と全 8,856 行で突き合わせ、食い違い 0。履歴の埋まり：2023-12-09・2025-12-09 は 0（窓に前の日が無い）、2026-12-08 は選手の平均着順 89%・場×艇番 100%。ナイター＝01・07・12・15・19・20・24 だけ 1
- [x] 全体のテストと全体差分の評価 — 全体差分 1/3 周 R1 APPROVE（fable）。最終ゲート：ruff 2 本クリア、558 passed / 4 skipped（skip は既存 4 件）。最終コードで features --force → 1 回目と値・メタデータ一致、続く実行は 10 日飛ばし
- [x] ROADMAP 更新・report.md・vault-notes.md
- [x] コミット d45d086（feature/boatev、作成者は `git -c` で kwanta08）、push 成功（origin/feature/boatev = e1715d0..d45d086）。続けて作業記録の追記コミット

## 偵察で分かったこと（2026-12-09、data/processed の 10 日分）
- races 1,476 / entries 8,856（全レース 6 艇、races と entries のレース集合は一致＝K にだけあるレースは無い）/ results 8,778（1,463 レース。中止 13 レース＝202612021101〜12・202612062212 は results・気象とも無い）
- before_info 8,778 行（page 132・k_proxy 8,646）。page の weather_as_of は 12R ページ「11R時点」、1R ページ「HH:MM現在」（15:52〜20:49、締切より後）
- K の wind_dir は 8 方位（北・北東・東・南東・南・南西・西・北西）＋「無風」（風速 0 のとき）。weather は 晴・曇り・雨（parse_pages の WEATHERS は 晴・曇り・雨・雪・霧）
- entries に null なし。loc_win=0.00 が 692 行、motor_2r=0 が 256 行（B の値のまま）。class は A1・A2・B1・B2（parse_b の正規表現で限定）
- results：status S 71・F 23・K 15・L 3。results と entries の racer_id は (race_id, boat) で全件一致
- 場日ごとの最終レースの締切：ナイター場（01・07・12・15・19・20・24）は 20:30〜22:45、それ以外は 14:07〜16:35
- grade は全行 null（要判断のまま）
- parse は 1 日に 4 テーブルを同じメタデータ（b_sha256・k_sha256・parse_version）で書く。before_info のメタデータ kproxy_src は `k=<K sha>;v=<PARSE_VERSION>`（`pageparse._kproxy_src` で今の値を引ける）
- 依存は pyarrow だけ（pandas・numpy なし）

## 次にやること
- なし（タスク完了。フェーズ 7 には進まない・学習しない）。利用者は要判断を確認する

## 要判断
- （決定済み）直近 10 走を 1 年の窓に限ってよいか → 2026-12-10 利用者決定：直近 1 年の窓の中の最後の 10 走のまま（plan 仮決め 5 を正式決定。コードは変えない）
- （決定済み・対応済み）brief「読み出しは read_processed を正」と plan 仮決め 12 の差 → 2026-12-10 利用者決定：文言どおり read_processed 経由に直す。s05-features-fix で対応（features の入力のデータ行を `read_processed(..., start=日, end=日, columns=…)` で読む。メタデータの読みと日付の列挙は直接のまま。出力は実データ 10 日分でバイト一致）
- （既存）grade の出典 / 1 点の上限額（仮 1000 円）/ Vault 転記先 / git user 設定 / pytest 残骸（%TEMP%\pytest-of-81901、.pytest_cache）の削除 / 欠場の表記確認（欠場のある 3 レースのページ）

## 既知の妥協
- --from/--to を絞っても全期間の K のメタデータを最初に読む。全期間の所要時間は未計測（History 単体の試算 7 年 78.5 秒・96MB）
- エラーの日は古い features が残る（parse と同じ流儀。フェーズ 7 は終了 0 を確かめてから読む）
- 長期分で K の風向に 9 値以外があればその日がエラー。ナイターの閾値は 11〜12 月の 10 日分だけで決めた

## モデル割り当て
- W1 implementer sonnet/medium → DONE。code-reviewer opus/high R1 APPROVE
- W2 implementer opus/medium → DONE。code-reviewer opus/high R1 APPROVE
- W3 implementer opus/medium → DONE。code-reviewer opus/high R1 APPROVE
- W4 implementer opus/medium → DONE。code-reviewer opus/high R1 APPROVE → 小修正（SendMessage）DONE
- 全体 code-reviewer fable/high R1 APPROVE
- 昇格なし、flag によるモデル切り替えなし
- plan plan-reviewer fable/high R1 REVISE（MAJOR 2）/ R2 APPROVE

## 発見（完了報告と session ログに転記する）
- report.md の「発見」を参照（気象は 1 つの規則で済んだ、リーク防止テストが飛ばしで素通りする危険＝Gotcha、増分の窓は素朴な計算との突き合わせで担保）
