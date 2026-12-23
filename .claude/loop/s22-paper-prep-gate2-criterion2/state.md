---
task: s22-paper-prep-gate2-criterion2
updated: 2026-12-23 16:20
---

# s22-paper-prep-gate2-criterion2

このファイルだけで再開できるように保つ。項目が終わるたびに更新する。

## パス
- REPO: C:/Users/81901/boatrace（実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev
- WORK: .claude/loop/s22-paper-prep-gate2-criterion2/（brief.md・state.md・plan.md・review-*.md・report.md・vault-notes.md・logs/）
- ROADMAP: .claude/loop/ROADMAP.md
- VAULT: このPCには無い（記録は vault-notes.md に書き、利用者が Vault に転記。s19〜s21 と同じ）

## 検証コマンドと前提
```
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .
.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s22
```
- 実行コマンドの出力は `PYTHONIOENCODING=utf-8` を付けて Git Bash で読む（cp932 化け回避）
- 禁止：ゲート 1 の再実行、reports/gate1_judgment.json の変更、閾値・モデル（models/）・config.yaml の変更、投票、テスト期間の再評価、main へのマージ、ページの並列取得（ページは 3 秒に 1 件以上）
- 保護ファイルの sha256（開始時 15:05、s21 と同じ）：
  - models/blend.json a3f5ef56…9875 / models/fundamental.json f3ff1439…b9bf / models/fundamental.txt 2ac39f55…2dc
  - reports/gate1_judgment.json 35ad9ce4…fe4d / config.yaml 7697d558…6baa
- 開始時の pytest：1,341 passed / 1 skipped（s21 の記録）

## 進捗
- [x] 偵察（brief・ROADMAP s10/s11/s19/s20/s21/ループ外・spec 検証/運用フロー・today.py run_race/_race_locked/_decide_and_record・parse_pages.parse_beforeinfo_page・pageparse の中止の飛ばし・betslog の列と settle/summarize_day・s21 の展示前ページ 2 件と中止レースの実ページ）
- [x] plan → plan.md（revision 3、approved）
- [x] plan 評価（2/3 周、R1 REVISE MAJOR 1 → R2 APPROVE）
- [x] W1 parse_pages：展示前の判別（BeforeExhibitionError）— implementer DONE、本体再実行で緑（1,346 passed / 1 skipped）/ コード評価 1/3 周 APPROVE（MINOR 1・2 は W2 と一緒にテストで反映）
- [x] W2 today：展示前は終了 3・記録なし・オッズを取らない — implementer DONE、本体再実行で緑（1,349 passed / 1 skipped）/ コード評価 1/3 周 APPROVE（MINOR 1：--prepare の案内の旧手順 → implementer が修正、本体再実行で緑）
- [x] W3 実データの最小確認 — 15:35 prepare 終了 0、15:36 race 20 12（若松 12R）終了 3・展示前・要求 1 件・記録なし → data/today を data/smoke/s22-20261223/today に退避、status 0 行
- [x] W4 記録：report.md・ROADMAP（s21 決定・s11 手順 3・W6 終了コード・表 11・s22 節・ループ外・frontmatter）・vault-notes.md（session の結果は全体評価の後に）
- [x] 全体のテスト（1,349 passed / 1 skipped）と全体差分の評価（1/3 周 APPROVE、参考 MINOR 3：書きかけの欄・文言を直した、テストの余分な行 1 つは残した）
- [x] コミット・push（feature/boatev、90f2b43）

## 偵察の要点
- 展示前の実ページ（s21 スモークで保存、git 外）：
  - `data/smoke/s21-20261223/today/pages/beforeinfo/20261223/23_10_124945.html`（唐津 10R、締切 9 分前）：体重・チルト・気象（8R時点）はある。展示タイム全艇空、`span.table1_boatImage1Number` 0 個
  - `.../20_12_121946.html`（若松 12R、締切の約 10.5 時間前）：体重・チルト・気象も空。気象の時点が空で `_parse_weather` は「気象の時点が未知の形: ''」になる（判別は気象の前に置く必要）
- 中止レースの実ページ `tests/fixtures/real/pages/beforeinfo/20240705/11_12.html` は同じ形（展示タイム全艇空・スタート展示 0 個）。ページだけでは展示前と中止を見分けられない
- pageparse は中止レースの直前情報ページをこの ParseError で飛ばしている（pageparse.py:340-354）→ 新しい例外は ParseError の子クラスにする
- 基準 1 の記録：bets_log（candidate_boat_of・p_final・odds_at_bet・ev・rules_json・decided_at・close_time・model_sha256）＋ processed odds_win の final で集計できる（s11 の `EV_KEEP_THRESHOLD`・`summarize_day.ev_kept_share` は p_final × 確定オッズ）。候補つき見送りの final_odds は settle が書かない（s19 決定②：集計は評価のときの別タスク）

## 次にやること
完了。利用者の要判断待ち（report.md 要判断 1・2）。

## 要判断
1. ゲート 2 基準 2 の文言（report.md の案 A・A′・B・C・D。推奨 A ＋ B の報告、次点 A ＋ C）
2. 基準 1 の読み方（推奨：判定時の p* × 確定オッズのまま。q と p* も計算し直すなら開始前に出走艇ごとの p の記録を足す）

## 既知の妥協
- 展示前の合成ページを作る処理が 3 テストファイルに重複（評価の参考 MINOR、共通化しない）

## 発見（完了報告と session ログに転記する）
- 仮決めした解釈: 基準 1 は判定時の p* × 確定オッズ（要判断 2）。基準 2 の変化率は確定 ÷ T-5 − 1、対象は買い目＋候補つき見送り。展示前は記録しない・終了 3（ADR 0043）。展示前と中止はページで見分けられないので締切前は「展示前」と出す
- 評価の主な指摘: plan R1 MAJOR 1（基準 2 の推奨案の判定式が件数で合否が決まる → 四分位範囲の形に）。W1 参考（中止の飛ばしのテストが理由を見ていない）、W2 参考（--prepare の案内が旧手順）、全体の参考（書きかけ欄・文言の精度）→ いずれも直した
- 2 周以上かかった失敗（Gotcha 候補）: なし
- flag によるモデル切り替え: なし
