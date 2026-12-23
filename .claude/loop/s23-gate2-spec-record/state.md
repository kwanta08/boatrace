---
task: s23-gate2-spec-record
updated: 2026-12-23 16:50
---

# s23-gate2-spec-record

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## パス
- REPO: C:/Users/81901/boatrace（実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev
- WORK: .claude/loop/s23-gate2-spec-record/（brief.md・state.md・plan.md・review-*.md・report.md・vault-notes.md）
- ROADMAP: .claude/loop/ROADMAP.md
- VAULT: このPCには無い（記録は vault-notes.md に書き、利用者が Vault に転記。s19〜s22 と同じ）

## 検証コマンドと前提
```
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s23
```
- 実行コマンドの出力は `PYTHONIOENCODING=utf-8` を付けて Git Bash で読む（cp932 化け回避）
- 禁止：ゲート 1 の再実行、reports/gate1_judgment.json の変更、閾値・モデル（models/）・config.yaml の変更、投票、テスト期間の再評価、ペーパートレード本番の開始、main へのマージ、ページ取得（今回は取得しない）
- 保護ファイルの sha256（開始時 15:59、s22 と同じ）：
  - models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc
  - reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa
- 開始時の pytest：1,349 passed / 1 skipped（s22 の記録）

## 進捗
- [x] 偵察（brief・ROADMAP s10/s11/s19〜s22/ループ外・spec 概要/データ仕様/段階 2/検証/運用フロー/リスク表・s22 report の案 A・B 原文・today.py の --prepare/--settle の案内・pageparse の直前情報なしの扱い）
- [x] plan → plan.md（revision 3、approved）
- [x] plan 評価（2/3 周。R1 REVISE MAJOR 2：朝の順序・バックアップの範囲 → R2 APPROVE、MINOR 3 は ROADMAP と report に反映）
- [x] W1 spec：ゲート 2 基準 1・2 の差し替えと当日の運用フロー — implementer DONE、本体再実行で緑（1 回目 lzh の一過性 1 failed → 再実行 1,349 passed / 1 skipped）/ コード評価 1/3 周 APPROVE（MINOR 2「何も記録しない」の曖昧さ → implementer が修正、緑）
- [x] W2 記録：ROADMAP（frontmatter・s10 注記・s11 要判断 4／開始手順の見出し・2・3・s19 決定①・s22 要判断／申し送り・s23 節・ループ外 2 行）・report.md・vault-notes.md
- [x] 全体のテスト（ruff 2 本 exit 0、1,349 passed / 1 skipped、sha256 一致 16:40）
- [x] 全体差分の評価（1/3 周 APPROVE、参考 MINOR 2：ROADMAP s11 手順 3 の「何も記録していない」・手順 2 の D の二義 → 直した。評価欄を埋めた）
- [x] コミット・push（feature/boatev、4d5727a。push 前の最終の検証：ruff 2 本 exit 0、1,349 passed / 1 skipped、sha256 一致）

## 次にやること
完了。要判断なし。ペーパートレードの開始時期は利用者が別途決める。

## 要判断

## 既知の妥協

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: 手順は spec「当日の運用フロー」に書く。14 日は開始日からの暦日・日単位で延長。基準 2 の対象は 100 円未満を含む（案 A の原文）、基準 1 の対象の文言は変えない。全艇の値の併記。「判定を保留」の先は決めない。概要 :12 は変えない
- 評価の主な指摘: plan R1 MAJOR 2（朝の精算・確定オッズの取り込みを最初の --race より前に／バックアップの範囲を data/today/ 全体に）。W1 参考（「何も記録しない」が保存ページを含むか曖昧 → 直した、today.py:922 の旧手順のコメント → 発見に記録）
- 2 周以上かかった失敗（Gotcha 候補）: なし（lzh テストの一過性の失敗は s06 で既知）
- flag によるモデル切り替え: なし
- ruff format は .claude/loop の Markdown も数える（ファイルを足すと件数が増える。害なし）
