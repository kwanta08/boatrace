---
task: s21-paper-prep-today-smoke
updated: 2026-12-23 14:50
---

# s21-paper-prep-today-smoke

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## パス
- REPO: C:/Users/81901/boatrace（実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev
- WORK: .claude/loop/s21-paper-prep-today-smoke/（brief.md・plan.md・review-*.md・logs/・report.md・vault-notes.md）
- ROADMAP: .claude/loop/ROADMAP.md
- VAULT: このPCには無い（記録は vault-notes.md に書き、利用者が Vault に転記。s19・s20 と同じ）

## 検証コマンドと前提
```
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s21
```
- 実行コマンドの出力は `PYTHONIOENCODING=utf-8` を付けて Git Bash で読む（cp932 化け回避）
- 禁止：ゲート 1 の再実行、reports/gate1_judgment.json の変更、閾値・モデル（models/）・config.yaml の変更、投票
- 保護ファイルの sha256（開始時 12:14）：
  - models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc
  - reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa

## 進捗
- [x] 偵察（brief・ROADMAP s11/s19/s20/ループ外・s20 report の spec 案文・today.py・parse_pages.py）
- [x] スモーク前半（12:15〜12:24）：prepare 2 回・race 2 回（どちらも読めずに終了 1・記録なし）・LZH HEAD
- [x] plan → plan.md（revision 3、approved）
- [x] plan 評価（2/3 周、R1 REVISE MAJOR 2 → R2 APPROVE）
- [x] W1 parse_odds_page が締切前の実ページを読む — implementer DONE、本体再実行で緑 / コード評価 1/3 周 APPROVE
- [x] W2 spec 追記（s20 案文と同一）・ROADMAP（s20 決定、s21 節、表 11、s11 の確認項目 2 か所、ループ外の準備③）
- [x] W3 スモーク後半：--race 27 回（第 1〜3 バッチ＋単発）、--record 02 6 0、--status、bets_log 15 行・odds_t5 69 行を確認 → data/today を data/smoke/s21-20261223/today に退避、race ログも data/smoke/s21-20261223/logs に
- [x] 全体のテスト（1,341 passed / 1 skipped、ruff 2 本緑）と全体差分の評価（1/3 周 APPROVE）
- [x] report.md・vault-notes.md・ROADMAP 更新、保護ファイルの sha256 一致を確認
- [ ] コミット・push（feature/boatev）

## スモークの観察（logs/ に生ログ）
- 12:15 prepare-1：B(12/22,12/23)・K(12/22,12/23) を取得。K(12/23) は「データは、この場の全レース終了後に登録されます」のプレースホルダ（321 バイト）→ parse が 14 場とも「データ未登録の場」警告。窓の K 欠け 12/10〜12/21 の警告と取り込みコマンドが出た
- 12:17 download/parse 12/10〜12/21（24 LZH、エラー 0）→ 12:18 prepare-2：K 365 日、14 場 168 R
- 12:18 race 09 5R（締切 12:28）：直前情報は読めた（気象「水面気象情報　4R時点」）。オッズが「tab4_time が 0 個」で読めず終了 1。締切前のページは `<div class="tab4_refresh"><p class="tab4_refreshText">オッズ更新時間 12:17</p>` で、`p.tab4_time` が無い。保存先 data/today/pages/odds/20261223/09_05_121852.html
- 12:19 race 20 12R（締切 22:50、展示前）：直前情報が「スタート展示の並びが不正: []」で読めず終了 1（オッズは取りに行かない）。記録なし
- 長期取得の確定オッズページ 136,984 件：`p.tab4_time`「締切時オッズ」135,289 件、それ以外の文言 0、`tab4_refreshText` 0（logs/tab4-census.txt）。pageparse は final=False を「締切時オッズではない」で拒否（pageparse.py:270）
- LZH の Last-Modified（JST）：B(12/21) 12/21 15:59、B(12/22) 12/22 13:47、B(12/23) 12/23 05:11、B(12/24) は 12/23 12:23 に 404、K(12/21) 12/21 23:00、K(12/22) 12/22 23:02、K(12/23) 12/23 12:21（プレースホルダ）
- parse の飛ばしは元 TXT の sha256（parse.py:112-113）→ K(D) が完成すれば再 parse される

## 次にやること
コミットして feature/boatev に push する。その後は利用者の要判断待ち（report.md 要判断 1・2）。

## 要判断
1. 締切 10〜2 分前の単勝オッズが薄い（0.0 が多い、整数比、同一レースで大きく動く）。推奨 (a) そのまま開始し settle の T-5−確定で測る
2. 締切 10 分前では展示前の場がある（唐津 10R）。推奨：手順の読み替え＋展示前の文言改善は別タスク

## 既知の妥協

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈：締切前ページの判定は実物から帰納（26 件すべて同じ形）。tab4_time の未知の文言は ParseError に締めた（s04 の契約の変更、ADR 0042）。スモーク分は消さずに data/smoke/ へ移した
- 評価の主な指摘：plan R1 MAJOR 2（締め付けで落ちる既存テスト 2 本、W3 の合格条件と分岐）。コード評価は指摘なし（集計の根拠の明記と ROADMAP の未記入を補った）
- 2 周以上かかった失敗（Gotcha 候補）：締切前ページの形の仮定（合成テストは緑なのに実データで全レース終了 1）→ vault-notes の Gotcha
- flag によるモデル切り替え：なし
