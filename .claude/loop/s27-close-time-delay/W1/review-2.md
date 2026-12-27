VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

評価の対象: worktree C:/Users/81901/boatev-s27-wt の `git diff f6a8f22 bc62ec7`（boatev/closesched.py +9/−1、新規 tests/test_closesched_unit.py 49 行）。`git diff bc62ec7 6532b9e -- boatev/closesched.py tests/test_closesched.py tests/test_closesched_unit.py` は空で、W2・W3 のコミットは W1 の範囲を変えていない。bc62ec7 を `git archive` で一時フォルダ（C:/Users/81901/AppData/Local/Temp/s27-w1-review2/src）に出し、tests/fixtures/real を写して実行した: test_closesched.py ＋ test_closesched_unit.py 60 passed（実ページの skip なし）、ruff check・format --check（2 ファイル）緑。保護ファイル tests/test_closesched.py は変わっていない。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C1 表・注記・タブを読む。場・日付違い／表なし／形が違う → None、例外にしない。変更なしで変更を出さない | closesched.py:81-125（`_parse`。94-99 行で見出しの th の数とラベルの行の検査を追加）、66-76（`_day_label`） | test_closesched.py の C1 の実ページ・合成のテスト一式（R1 と同じ）＋ test_closesched_unit.py の test_second_body_row_is_not_read・test_label_row_after_other_row・test_heading_without_link_is_none | 満たす |
| C2 保存済みの直前情報ページから場の最新の読める一覧 | closesched.py `venue_schedule`（R1 から変更なし） | R1 と同じ | 満たす |
| C3 今の締切 | closesched.py `close_of`（変更なし） | R1 と同じ | 満たす |
| 2.1 / C9② `is_closed` | closesched.py `is_closed`（変更なし） | R1 と同じ | 満たす |
| 2.1 名前（api.md） | 変更なし | R1 と同じ | 満たす |

## 指摘
なし

## 既存
- なし

## 確認できなかったこと
- 実装役の「指摘への応答」— 指示のパス C:/Users/81901/boatrace/.claude/loop/s27-close-time-delay/W1/report-2.md が存在しない（W1/ には review-1.md だけ）。応答は読まずに、差分とコミットメッセージ（bc62ec7「read only the label row and require a link for every race heading」）とテストの実行結果だけで判定した
- 呼ぶ側（W2・W3）での使い方 — W1 の範囲外。見ていない

## 前周指摘の解消状況
### [MAJOR] 表の形の検査の欠落 — 解消
- 1（本体の 2 行目を読む）: 94-99 行で、本体の `<tr>` のうちテキストに「締切予定時刻」を含む最初の行だけのセルを使うようにした。R1 の再現入力（adv.py の (a)、C:/Users/81901/AppData/Local/Temp/s27-w1-scripts/adv.py）は bc62ec7 で `{1: 10:00, 2: 10:30, 3: 11:00}` になる（f6a8f22 では 08:00・08:10・08:20）。ラベルの行が 2 行目にある形も読める（test_label_row_after_other_row）
- 2（リンクの無い R の見出しで列がずれる）: 94 行で `len(_TH_RE.findall(head)) - 1 != len(rnos)` なら None。R1 の再現入力（adv.py の (b)）は bc62ec7 で None（f6a8f22 では 1R に 2R の時刻）。`_TH_RE = <th\b` は `<thead` に当たらない（`\b` で切れる）。実ページ（th 13・リンク 12）、合成フィクスチャ tests/fixtures/pages/beforeinfo.html（th 3・リンク 2）、テストのヘルパー `table_html`（th 13・リンク 12）はどれも通る
- 新しいテストが意味を持つこと: test_closesched_unit.py を f6a8f22 のコードで実行すると test_second_body_row_is_not_read・test_heading_without_link_is_none の 2 件が落ち（1 件は R1 の前から通る形）、bc62ec7 で 3 件とも通る
- 修正が持ち込んだ欠陥が無いこと: 本番ツリーの過去日の保存ページ（data/today/pages/beforeinfo/20261224〜20261226、data/today/shadow/pages/20261226）の 931 枚を bc62ec7 のコードで読み直し、全ページで表が読めてタブの表示も付く（R1 と同じ分布：初日 181・２日目 233・３日目 142・４日目 118・５日目 72・６日目 24・最終日 96・順延 65）。全ページで本体の `<tr>` 1・見出しの th 13・リンク 12（check2.py）。形が違えば None になる向きの変更だけで、None は呼ぶ側で番組表に戻る安全側
