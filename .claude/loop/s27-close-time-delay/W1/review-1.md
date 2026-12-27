VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1 / 既存: 0

評価の対象: worktree C:/Users/81901/boatev-s27-wt の `git diff 24c8ac3 f6a8f22`（`boatev/closesched.py` 新規 174 行だけ）。作業ツリーの W2 の未コミットの変更は見ていない。f6a8f22 を `git archive` で一時フォルダ（C:/Users/81901/AppData/Local/Temp/s27-w1-review/src）に出し、worktree の tests/fixtures/real を写して `tests/test_closesched.py` を実行した: 57 passed（実ページの skip なし）。`ruff check`・`ruff format --check`（closesched.py）は緑。REVIEW.md は 24c8ac3 に無い。

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| C1 表・注記・当日のタブを読む。場・日付違い／表なし／形が違う → None、例外にしない。変更なしで変更を出さない | closesched.py:79-118（`_parse`・`parse_close_schedule`）、66-76（`_day_label`） | test_real_pages_table_notice_and_tab（実ページ 16 枚）、test_real_pages_named_cases、test_constant_and_fixture_pages、test_synthetic_table_notice_and_tab、test_day_label、test_day_tab_of_other_date_is_not_read、test_non_time_cells_drop_only_that_race、test_last_n_cells_follow_the_heading、test_unreadable_table_is_none、test_page_without_change_has_no_change | 一部（「形が違うときは None」が、本体の行が 2 行以上・見出しにリンクの無い R がある形で守られない。指摘 1） |
| C2 保存済みの直前情報ページから、その場の最新の読める一覧を取得時刻つきで。他の場・他の日・スナップショットのページは使わない | closesched.py:121-149（`venue_schedule`）、31（`_NAME_RE`） | test_venue_schedule_latest_readable_page、test_venue_schedule_ignores_other_venues_days_and_snapshot_pages、test_venue_schedule_none、test_today_page_path_names_are_read、test_real_dir_latest_page_per_venue、test_real_cancelling_page_close_of_and_is_closed | 満たす |
| C3 今の締切（表の時刻 ≥ 番組表ならそれ、それ以外は番組表、programmed None → None） | closesched.py:156-166（`close_of`） | test_close_of（5 例 × CloseSchedule/VenueSchedule）、test_close_of_without_table_or_programmed、test_real_delay_pages_close_of、test_real_cancelling_page_close_of_and_is_closed | 満たす |
| 2.1 / C9② `is_closed`（R の時刻あり・番組表と違う・combine(日, 時刻, JST) ≤ fetched_at） | closesched.py:169-174 | test_is_closed（6 例：番組表より後・前の過去、取得時刻ちょうど、番組表より早い未来、遅れ、番組表と同じ時刻が過ぎただけ）、test_is_closed_without_time_for_race、test_real_cancelling_page_close_of_and_is_closed（6〜9R だけ） | 満たす |
| 2.1 `CHANGED_NOTICE`・`CloseSchedule`（frozen、`day_cancelled`）・`VenueSchedule` の名前（api.md） | closesched.py:19、34-49 | test_constant_and_fixture_pages、test_day_cancelled_property | 満たす |

## 指摘

### [MAJOR] 表の形の検査の欠落：形が違うページで None にならず、別の行・別の列の時刻を読む
- 問題の種類: 形の検査の欠落（C1「表が無い・形が違うときは None」、plan 2.1「本体の**行**の『締切予定時刻』のセルの後ろのセルのうち、最後の N 個」に対し、誤読を None にせず黙って別の値を返す）。差分の中の同じ種類の箇所（`rg -n "_TD_RE.findall|_LINK_RE.findall|cells\[-len" boatev/closesched.py` で確認）は次の 2 か所で全部:
  1. closesched.py:92-99 — `cells = _TD_RE.findall(body)` が `<tbody>` 全体のセルを取り、ラベルの後ろの「tbody の残り全部」の最後の N 個を R に当てる。ラベルの行（`<tr>`）で切っていない。本体に 2 行目があると 2 行目の値を読む
  2. closesched.py:84-99 — N を見出しの `<a href>` の数だけで決め、見出しの `<th>` の数と照合しない。リンクの無い R の見出しが途中に 1 つあると、本体の 12 個の最後の 11 個を左詰めの R に当て、前の R に 1 つ後ろの R の時刻が入る
- 理由: 読み違えた時刻は呼ぶ側でそのまま「今の締切」と「締切済み」の判定に使われる（plan 2.2〜2.4）。番組表より遅い誤読は `close_of` が採るので、`today --race` が実際の締切の後に判定・記録しうる（不変条件「締切後の判定・記録を作らない」）。取得時刻より前の誤読は `is_closed` が真になり、autorun がその場のレースを `closed` にして試行をやめる。どちらも「読めなければ番組表に戻る」という安全側の扱い（plan 2.1 の例外の規則、C5・C10 の前提）を外れる。実ページ 931 枚（下のチェックリスト）は 1 行・リンク 12 個の形なので今日の実害は無いが、C1 の受入基準の文言そのものを満たしていない
- 失敗の示し方（f6a8f22 の closesched を一時フォルダで実行した結果。スクリプトは C:/Users/81901/AppData/Local/Temp/s27-w1-scripts/adv.py）:
  - 本体 2 行: `<tbody><tr><td>締切予定時刻</td><td>10:00</td><td>10:30</td><td>11:00</td></tr><tr><td>発売開始</td><td>08:00</td><td>08:10</td><td>08:20</td></tr></tbody>`（見出し 1〜3R、jcd=04・hd=20260115）→ `times={1: 08:00, 2: 08:10, 3: 08:20}`（期待: 10:00・10:30・11:00 か None）。fetched_at がそれより後なら 1〜3R が全部 `is_closed` = True
  - 見出しの 2R だけリンクなし（`<th>2R</th>`）、本体 10:00・10:30・11:00・11:30 → `times={1: 10:30, 3: 11:00, 4: 11:30}`（期待: None か {1: 10:00, 3: 11:00, 4: 11:30}）。1R が 30 分遅れと読まれる
  - 落ちるはずのテスト（追加するなら）: `test_unreadable_table_is_none` に上の 2 形を足す、または 1 例目は「ラベルの行だけ読む」の期待値
- 取りうる選択肢: ①ラベルのセルを含む `<tr>…</tr>` の中のセルだけを使う（実ページ・合成フィクスチャとも 1 行なので既存テストは変わらない） ②見出しの `<th>` のうちリンクを持つもの以外が先頭の「レース」1 つだけであること（＝ th の数 − 1 == N）を要求し、違えば None（合成フィクスチャも th 3・リンク 2 で通る） ③どちらも満たさない形は None にして、呼ぶ側の番組表への戻りに任せる

## チェックリスト   （起動の指示の「特に見てほしい点」）
- 実ページの誤読 — 確かめた。f6a8f22 の `parse_close_schedule` で本番ツリーの過去日の保存ページ data/today/pages/beforeinfo/20261224・20261225・20261226 と data/today/shadow/pages/20261226 の計 931 枚を読み、None 0、全ページ 12 個の時刻、注記 219 枚。html.parser で別に組んだ読み取り（行・セル単位）と時刻の不一致 0。全ページで、締切の表より前に `<thead` 0、表の見出しの `<th>` 13（レース 1 ＋ R 12）・リンク 12、本体の `<tr>` 1、`is-active2` 1。タブの表示は 初日 181・２日目 233・３日目 142・４日目 118・５日目 72・６日目 24・最終日 96・順延 65（スクリプト C:/Users/81901/AppData/Local/Temp/s27-w1-scripts/check.py・check2.py）。worktree の tests/fixtures/real/pages/close_schedule/ の 16 枚はテストで全部読めた（skip なし）
- 見出しのリンクの順・数 — 問題あり（指摘 1 の 2）。順は「重複なく増える」の検査があり（90 行）、減る・重複は None（テストあり）。数は th と照合していない
- 締切の行の前後の別の表 — 前の表：本体に「締切予定時刻」を含まない表は飛ばす。前の表の `</thead>` の直後が `<tbody>` でない形でも、regex がその表から締切の表をまたいでも本体にラベルが無い組は捨てられ、結果は None（安全側。adv.py の (d)）。後ろの表：最初に本体にラベルを含む表で返すので読まない。同じ表の本体の 2 行目は指摘 1 の 1
- 全角の数字や空白 — 確かめた。`decode_page` は正規化しない（parse_pages.py:141-146）が、`_TIME_RE` の `\d` が全角数字を受け `int` で数になる（`１０:００` → 10:00）。全角空白・`\xa0` は `str.strip()` で落ちる。全角のコロン `：` はその R の時刻なし（番組表に戻るので安全側）
- `&nbsp;` のセル — 確かめた。空になりその R の時刻なし（test_non_time_cells_drop_only_that_race・合成フィクスチャの先頭の `&nbsp;` は test_last_n_cells_follow_the_heading・test_constant_and_fixture_pages）
- タブが無いページ — 確かめた。`day_label` None・`day_cancelled` False（test_constant_and_fixture_pages の合成フィクスチャ）。他の日のタブだけが active なら None（test_day_tab_of_other_date_is_not_read）
- 例外を外に出さない — 確かめた。`parse_close_schedule` は `_parse` 全体を `except Exception`、`venue_schedule` はフォルダの列挙を外側、各ファイルの時刻・読み込み・decode・parse を内側で受ける（存在しないフォルダ・ディレクトリの名前のファイル・HHMMSS が 24 時以上の名前はいずれも続行か None）。`close_of`・`is_closed` は受けないが、api.md の型（`is_closed` の schedule は None でない）どおりに呼べば例外の経路は無く、plan 2.1 は「呼ぶ側が受ける」
- venue_schedule のファイル名の厳密さ — 確かめた。`_NAME_RE.fullmatch` で `<2 桁>_<2 桁>_<6 桁>.html` だけ、場は `group(1) == jcd`。`.tmp`・4 桁の時刻・1 桁の R・前置きのある名前はテストで除外を確認。スナップショット（`shadow/pages/`）・`pages/odds/` は読まない（置き場が beforeinfo 固定、テストあり）。`\d` は Unicode の数字も受けるが、api.md の正規表現も `\d` で、`today_page_path` は ASCII の名前しか作らない
- 順序（同じ秒・別の R） — 確かめた。(HHMMSS, 名前) の降順なので、同じ秒なら R の大きい方が先。plan・api に同じ秒の規則は無く、同じ場のページは page ロックの 3 秒間隔で直列に取るので本番では起きない。異なる秒の間では HHMMSS の文字列順 = 時刻順
- close_of・is_closed が api.md・C3・C9② の規則どおりか — 確かめた。`close_of`：programmed None → None、表の R の時刻 ≥ programmed → その時刻、それ以外 → programmed。`is_closed`：R の時刻あり、≠ programmed、`combine(fetched_at の日付, 時刻, JST) <= fetched_at`。programmed None のときは「違う」扱いで取得時刻の比較だけになる（api.md の文言どおり）

## 既存
- なし

## 確認できなかったこと
- 呼ぶ側（today・snapshot・autorun）での使い方と、誤読時の影響の実際の大きさ — W2・W3 は未コミットで評価の対象外。指摘 1 の影響は plan 2.2〜2.4 の記述から追った
- 本判定のオッズページ（data/today/pages/odds/20261224〜20261226）— 起動の指示の「読んでよい」に入っていないので開いていない（ただし最初に起動した確認スクリプトの引数にこのフォルダを含めてしまい、2 分余りで止めた。止める前にオッズページまで進んでいたかは確かめていない。出力は見ておらず、評価の根拠にしていない）。オッズページの形は worktree の実ページ 2 枚（odds/20261226）とテストだけで確かめた。本体の logs/close-parse-1.txt にはオッズページの集計がある
- 性能 — `_TABLE_RE` は閉じない `<thead` が多数あると遅くなる（`<thead>` 2 万個で 15.6 秒）が、実ページは締切の表の前に `<thead` 0 で、1 ページ数ミリ秒の範囲。マージを止める問題ではないので指摘にしていない
