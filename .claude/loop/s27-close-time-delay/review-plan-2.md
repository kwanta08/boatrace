VERDICT: REVISE
BLOCKER: 1 / MAJOR: 0

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| C1 締切一覧の読み取り | W1 | test_closesched.py（合成＋実ページ 15 枚） | 対応あり |
| C2 venue_schedule | W1 | test_closesched.py | 対応あり |
| C3 今の締切の規則（close_of・is_closed） | W1 | test_closesched.py | 対応あり |
| C4 today --race（今の締切 ≠ 番組表） | W2 | test_today_close_change.py | 対応あり |
| C5 today --race（今の締切 = 番組表は同じ） | W2 | test_today_close_change.py（5 つの世界で全文一致）＋既存テスト | 対応あり |
| C6 終了 4 の間隔 | W2 | test_today_close_change.py | 対応あり |
| C7 today --snapshot と置き換え | W2 | test_snapshot_close_change.py | 対応あり |
| C8 autorun の組み直し | W3 | test_autorun_close_change.py | 対応あり |
| C9 打ち切り①〜⑤ | W3 | test_autorun_close_change.py | 対応あり（②の起動時の扱いは下の BLOCKER） |
| C10 変更の無い日は同じ・on/off 一致 | W3 | 性質テスト（4 つの世界）＋既存テスト | 不足（再起動の世界が無い。下の BLOCKER） |
| C11 スナップショットの組み直し | W3 | test_autorun_close_change.py | 対応あり |
| C12 autorun --plan | W3 | test_autorun_close_change.py | 対応あり |
| C13 spec・ROADMAP | W4 | 差分 | 対応あり |
| C14 実データの読み取り・リプレイ | 本体のツール | close_parse_check.py・replay_check.py・replay_compare.py | 対応あり（動かす検証） |

## 指摘

### [BLOCKER] 変更の無い日の再起動で、起動時の `_refresh` の `is_closed` が「起動前に締切」「記録済み」を `closed` に変える（R1 指摘 1 の修正が持ち込んだ）
- 該当: plan 2.4「呼ぶ場所：`load_races` の後（起動時、`起動前に締切` の判定より前）に場ごとに 1 回」、2.4 `_refresh` の 2「`is_closed` → `closed`」、C9②、C10 の世界の一覧。
- 理由: `is_closed` は「表の時刻 ≤ そのページの取得時刻」で、番組表と同じ時刻でも成り立つ。締切の変更が無い普通の日でも、昼に再起動すると、その場の最新の保存ページより前に締切の来たレースはすべて `is_closed` になる。起動時の `_refresh` は結末を決める前（autorun.py 523〜530 行の前）に走るので、今のコードなら `before_start`（`[異常]`「起動前に締切: N レースは試行しない」1 行、まとめ「起動前に締切 N」）になるレースが `closed`（別の `[異常]` 行、まとめ「締切済み（一覧） N」）になる。2.4 の文のとおりなら記録済みのレース（今は `existing`）も `closed` になる。C9② の「まだ記録していない」は 2.4 に無い。不変条件「締切の変更が無いレースでは autorun の `[異常]` 行と `まとめ:` は変更前とバイト単位で同じ」に反する。
- 示し方: 表＝番組表の日。場 X の 1R〜3R を済ませ（1R 記録、2R は展示前のまま、3R 記録）、3R の直前情報ページが `pages/beforeinfo/` に残った状態で autorun を再起動する。旧コード：1R・3R は `existing`、2R は `before_start`。新しい plan：起動時の `_refresh` が 3R のページを読み、1R〜3R の表の時刻（番組表と同じ）が取得時刻以前なので `closed` を付ける。既存の再起動のテスト（`tests/test_autorun.py` 532 行以降）は偽の runner がページを保存しないので、これを落とさない。C10 の 4 つの世界に再起動の場面は書かれていない。
- 取りうる選択肢:
  - (a) 起動時は、今の締切（`close_of`）で既存の「記録済み／起動前に締切」の判定を先に行い、`closed` は残ったレースだけに当てる。
  - (b) `closed` を付けるのは、表の時刻が番組表と違うレースだけにする（番組表と同じ時刻が過ぎただけのレースは既存の規則に任せる）。
  - どちらでも、C10 に「表＝番組表の世界での再起動（記録済み・展示前のままの残り・未試行を含む）が旧コードと同じ」を足し、2.4 と C9② の文を揃える。

## 確認できなかったこと
- 締切が 1〜2 分だけ遅れて初回の試行でそのまま記録できたレースの T-10 — plan 2.5 の 2 つ目の項を文のとおり読むと、新しい T-10 の窓は既に過ぎているので、取れていた ok の行が今の締切の `no_slot` で置き換わる（元のオッズは `shadow/pages/` の HTML に残る）。仮決め 3 に含まれる扱いだが、小さな遅れのたびに T-10 の ok が欠測になる。意図どおりかは plan からは読めない。report の「要判断」に件数つきで載せるのがよい。見た場所：plan 2.4 の 2・2.5、`shadow.record_snapshot`（shadow.py 330〜345 行）。
- 番組表より早い締切への本当の前倒し（中止でないもの）が実際に起きるか — 12/24〜12/26 の実ページでは、番組表より早い時刻はすべて中止レースだった。起きた場合、判定は番組表の締切基準で走るが、締切後のオッズは `op.final` の検査（today.py 1376〜1378 行）で記録されない。
- `record_snapshot` の新しい規則が変更の無い日に効かないこと — 呼び出し元は autorun.py 737 行と snapshot.py 212 行の 2 つで、どちらも変更が無ければ行の close_time は番組表のまま。テストは走らせていない。
- 合成ページの表（04 の 1R・2R）と既存テストの関係、通常日の表と番組表の 1 分単位の一致は R1 と同じく未確認（W0 と C14 に任されている）。
- 本番ツリーの当日（20261227）のファイル、bets_log、odds_t5 は開いていない。

## 前周指摘の解消状況
- [BLOCKER]「中止の時刻は過去」の前提 — 解消。番組表より早い時刻は追わず（C3・`close_of`）、取得時刻以前の時刻を `closed` にする（C9②）。実ページ 4 枚（`24_08_183913`・`24_09_190913`・`10_04_095812`・`10_05_102614`）が worktree の `tests/fixtures/real/pages/close_schedule/` にあることを見た。12/25 大村の 18:39 のページで追うと、6R〜9R は `closed`、10R〜12R は番組表の締切のままで、後のページで `closed` になる。砂場は results で展示の有無を決める形に直っている。ただしこの修正が上の BLOCKER を持ち込んだ。
- [BLOCKER] 変更前に取った T-10 の ok と不変条件の矛盾 — 解消。close_time の違う行は取り直して置き換える（2.3・C7）、窓が過ぎていれば今の締切の `no_slot` で置き換える（2.5）。`record_snapshot` の規則の変更は W2 の触るファイルと 5 節の戻し方に書かれている。
- [MAJOR] 試行中のレースが `_refresh` で終わるときの結末・bad・`[異常]` — 解消。終了コードを `last` に写してから `_refresh`、`cancelled`・`closed`・`not_followed` は試行したレースにも当てて bad に入れない、`[異常]` の行数は C9 に固定、終了 4 で追いつけないときは `missed`（C9⑤、2.4）。
- [MAJOR] テストの無い不変条件・表示 — 解消。C5・C7・C10 に例外の世界、C12 に `--plan`、C9⑤ に締切を直せない場合が入った。
