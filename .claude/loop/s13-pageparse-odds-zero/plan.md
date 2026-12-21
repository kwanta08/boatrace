---
task: s13-pageparse-odds-zero
status: approved
revision: 8
---

# plan — 単勝オッズ「0.0」の受け入れと pageparse 全期間の完走

> revision 4（2026-12-21 21:20）：revision 3（承認済み）の後、実装（W1〜W3、各 APPROVE、全体差分 APPROVE）と並行して走らせた偵察スキャン（390 日分）で、計画外の表記が 2 種類見つかった（§1-b）。また、Defender のキャッシュが約 3 時間で切れることを測ったので、W4 の段取り（スキャン完了 → 全ページ dry-run → 全期間 pageparse）は冷えた全件読み込みを 3 回することになる（§1-c）。W5 を足し、W4 を組み直す。revision 3 からの変更は §1-b・§1-c・§2 の A5c・A5d・A10a・A10・A11・§3 の 7〜9・§4・§5 の W4・W5。
> revision 8（2026-12-22 05:50）：W4 の全期間 pageparse が完了し（05:39）、r4 で 3 日目のエラーの日 2026-09-21（天候「台風」）が出たので、W6 の天候に「台風」を足し、再実行の日を 3 日にした（§1-d・A5e・仮決め 10・12・W6）。
> revision 7（2026-12-22 05:05）：revision 6 の評価（`review-plan-6.md`：MAJOR 1。except 節の中で decode_page を呼び直すと UTF-8 として読めないページで run 全体が落ちる）に対応し、`day_canceled` をバイト列で受けて復号に失敗したら False を返す形にした。
> revision 5（21:40）：revision 4 の評価（`review-plan-4.md`：BLOCKER 1・MAJOR 2）に対応。pageparse の出力を伏せ字フィルタに通してから保存し W6 の実物確認をテスト期間外に限る（BLOCKER）、仮決め 9 に中止レースの飛ばしの照合と --force の再実行を足す（MAJOR 1）、空きの行は艇番入りの行の後ろにまとまっているときだけ受ける（MAJOR 2）。直前情報の表記の件数は before_info の出力から数える（確認できなかったことへの対応）。

## 1. 背景と偵察の結果（plan の前提）

- 全期間 `boatev pageparse` が、ページ期間（2024-07-01〜2026-12-08、ページのある日 891 日＋2023-12-09）でほぼ毎日エラーになる。原因は単勝オッズの表示「0.0」を `boatev/parse_pages.py:237-238` が「1.0 未満」として ParseError にすること。エラーの日は何も書かれない（`boatev/pageparse.py:347-348`）。
- 利用者が承認した方針（brief.md「承認済みの方針」1〜5）：0.0 の艇は odds_win の行を作らない／0.0 以外の 1.0 未満や未知の表記は ParseError のまま／0.0 の艇と results の突き合わせを全期間で行い、食い違いは件数と実例を報告して扱いは要判断に積む／他の未対応表記の棚卸し／`PAGEPARSE_VERSION` を "2" に／実サンプルの fixture テスト。
- **偵察で分かったこと：「0.0」は欠場ではなく単勝の票数 0 の表示**（偵察スクリプト `C:/Users/81901/AppData/Local/Temp/s13/scan.py` で全ページを走査中。下の数は 2026-12-21 18:32 時点の 76 日分（期間全体に散らばる順に走査）。最終の件数は report.md に書く）
  - 0.0 の 794 艇はすべて results に行があり出走している（status なし＝着順あり 787、失格 S 6、フライング F 1）。status=K（欠場）は 0 艇
  - 欠場（results.status=K）の 135 艇はすべてオッズページで「欠場」（`td.oddsPoint.is-miss`、s07 で確認済みの表記）。0.0 ではない。K なのに数値のオッズがある艇は 0
  - 単勝特払い（単勝の払戻 70 円）の 3 レースはすべて 1 着艇が 0.0（例：2024-07-23 鳴門 10R `odds/20240723/14_10.html` の 4 号艇）。特払い＝的中者なし、と整合する
  - 1 レースの 0.0 は 1〜4 艇（4 艇の例：`odds/20240724/22_01.html`、1 号艇 1.0・2 号艇 146.2・3〜6 号艇 0.0）。全艇 0.0（数値のオッズが 1 艇も無い）は未観測。複勝の表にも `0.0-0.0` がある（pageparse は複勝を読まない）
  - 0.0 のあるレースはオッズページの約 6.2%（706 / 11,428）。1 レースの 0.0 は 1 艇 625・2 艇 75・3 艇 5・4 艇 1
- 0.0 以外の未対応表記（同じ 76 日分、中止でないレース）：
  - **風向の画像に `is-windN` が無い**（12 ページ、すべて 1R）：気象の見出しが `水面気象情報 0:00現在`、気温・風速・水温・波高が空、`<p class="weather1_bodyUnitImage "></p>`。`is-directionN` はある。`_parse_weather` が「風向の画像が 1 つずつではない」で ParseError（例：`beforeinfo/20240705/11_01.html`・`20240706/04_01.html`・`20250108/11_01.html`）
  - **スタート展示が丸ごと空**（12 ページ、2024-12-07 大村の 1〜12R）：スタート展示の表は 6 行あるが中身が空（`table1_boatImage1Number` 0 個）。展示タイム・チルトは 6 艇とも入っている。races は canceled=False、results あり。`parse_beforeinfo_page` の `if not order` で ParseError（`beforeinfo/20241207/24_01.html`）
  - 中止レースのページのエラー（オッズの `tab4_time` が無い 122 件、直前情報のスタート展示が空 117 件）は既存の規則（`pageparse.py:333-340`）で飛ばされる。中止レースの直前情報ページは**展示タイムが 6 艇とも空**でスタート展示も空（例：`beforeinfo/20240705/11_12.html`、チルトはある）
- 単勝の値の異常（0.0 以外の 1.0 未満・未知の表記・締切時オッズでないページ）は 76 日分で 0 件
- **偵察は途中**（892 日中 76 日）。スキャンは Defender を飽和させて pytest がほぼ進まなくなるため、実装中は止め、実装の後に再開して全日を終える（W4 の関門、§5）
- 下流が odds_win の「行が無い」をどう扱うか（コードで確認）：
  - `train.align_valid_odds`（`boatev/train.py:388-487`。backtest も `boatev/backtest.py:1361` で同じ関数）：対象艇（欠場を除く出走艇）のうち 1 艇でもオッズ行が無いレースは `incomplete_odds` としてレースごと除外する。値が None・1.0 未満は TrainDataError。→ 0.0 の艇の行を作らないと、そのレースは段階 2 の推定と backtest から除外される（落ちない・誤った EV を作らない）。odds=null や 0.0 の行を作ると train が TrainDataError で止まる
  - `today._decide_and_record`（`boatev/today.py:1336-1337`）：`mask = [b in op.odds for b in boats]` でオッズの無い艇を p・q・p* の正規化から外す。T-5 のページに 0.0 があり、それを「オッズ無し」で通すと、実際は出走する艇を外して他艇の p を膨らませる。今は ParseError →「読めない（記録していない）」で終了 1
  - `pageparse.absent_boats`（使うのは `pagecheck` の (d) だけ）：行の無い艇を欠場として返す。0.0 の艇も入るようになる

### 1-b. 実装後の偵察で見つかった表記（スキャン 390 日分、2026-12-21 21:15 時点）

- 数（390 日分）：0.0 の 3,747 艇はすべて出走（status なし 3,699・失格 S 41・F 6・L 1、K は 0）。欠場（status=K）697 艇はすべて「欠場」表記。単勝特払い 34 レースはすべて 1 着艇が 0.0。1 レースの 0.0 は最大 5 艇（数値のオッズが 1 艇も無いレースは 0）。締切時オッズでないページ 0、0.0 以外の 1.0 未満 0
- **単勝の 1000 倍以上は小数なしの整数で表示される**（8 件。例：`odds/20241008/15_10.html` の 6 号艇 `<td class="oddsPoint "><span class= is-fColor1>1035</span></td>`、他に `1033`・`1076`・`1112`・`1569`。5 件は検証期間・期間外、3 件はテスト期間（値は見ていない））。今のパーサーは `_ODDS`（小数 1 桁）に合わず「未知の値」の ParseError → その日はエラー。s04 で「未観測」としていた形
- **スタート展示に艇番もクラスも空の行がある**（1 件、テスト期間の直前情報ページ `beforeinfo/20260622/23_04.html`。直前情報は「読まない」約束の対象外）：2〜6 号艇の 5 行のあとに `<span class="table1_boatImage1Number"> </span>`（`is-typeN` 無し、文字は空白だけ）の 6 行目。この行には 1 号艇の艇の画像（`img_boat2_1.png`）があり、スタートタイムは空。1 号艇の展示タイムは 6.89 で、本番は 1 コース・出走。スタート展示に正規に参加しなかった艇を最後に並べた表示と読める。欠場のある実ページ（s07）は空きの行に span 自体が無い。今のパーサーは「スタート展示の艇番が未知の値: ''」の ParseError
- パースは通るが食い違い：「欠場」表記なのに results が L1 の艇 2 件（1 件は検証期間 2024-11-08 びわこ 7R の 1 号艇）。行は作られない（欠場と同じ）。report に件数と実例を書く
- 中止でないレースの直前情報エラー（風向の画像 17 件・スタート展示が空 36 件）は、W1 後のパーサーで読み直した 18 日分ではすべて通った（残るのは上の 2 種類だけ）。ただしスキャンは直前情報をインストール済み（editable）のパーサーで読むので、W1 の後（19 時台以降）に走査した日では風向の空欄・スタート展示が空はエラーとして数えられていない。直前情報の表記の件数は pageparse の出力から数え直す（A11）

### 1-c. Defender のキャッシュと W4 の所要時間（測定）

- 冷えたページの初回読み込みは Defender のリアルタイム保護に律速され、全体で毎秒約 10〜12 ファイル（スキャン 3 並列で 1 分あたり約 2.3 日）。8 並列にしても速くならない
- **スキャンから約 3 時間たった日は再び冷えている**（17:54 にスキャンした 20240708・20240722・20240712 の直前情報 156 ファイルの `cat` が 21:10 に各約 60 秒。20 分前に読んだ日は 0.05 秒）。スキャンが残りを読み終えるころには最初の日は冷えている
- ページのある 892 日・約 27.8 万ファイルの冷えた読み込みは 1 回あたり約 7〜8 時間。revision 3 の段取り（スキャン完了 → 全ページ dry-run → 全期間 pageparse）は 3 回分（20 時間前後）になる
- pageparse が 1 日にエラーがあると何も書かず、`--from D --to D` でその日だけ再実行できる（`boatev/pageparse.py:347-348`・`run_pageparse`）。書き込みは一時ファイルを置き換えるので、途中で止めても壊れない（`boatev/parse.py:281-306`）。飛ばしの判定にも全ページの sha256 が要るので、全期間の確認だけの再実行も冷えた読み込み 1 回分かかる
- `boatev` の import が Defender の待ち行列で数十秒〜1 分かかる（pytest が遅いのも同じ原因）

### 1-d. W4 の全期間 pageparse で出たエラーの日（revision 6 で追加、revision 8 で全範囲の完了を反映）

- 2026-12-21 22:03:55〜2026-12-22 05:39:14（7 時間 35 分）。r1（2020-01-01〜2024-12-31）：exit 0、対象 1,827 日 / 書き出し 1,827 / エラー 0 日。r2（2025-01-01〜2025-06-30）：exit 0、181 / 181 / 0。r3（2025-07-01〜2026-02-28）：exit 1、243 / 242 / **エラー 1 日**。r4（2026-03-01〜2026-12-09）：exit 1、284 / 282 / **エラー 2 日**。4 本のログに 2,535 日がちょうど 1 回ずつ出る（足りない日・重なり 0）。書き出し 2,532、エラー 3 日
- **2025-08-27（テスト期間）**：`beforeinfo/20250827/11_01.html`（びわこ 1R、中止でない）の天候が「その他」（`<p class="weather1_bodyUnitImage is-weather7">`、表示 `その他`）。見出しは `0:00現在`、気温・風速・水温・波高は空、風向の画像も空（W1 で受けた「気象が空」の形）。`_parse_weather` の `WEATHERS`（晴・曇り・雨・雪・霧）に無いので「天候が未知の値」の ParseError。直前情報ページは「読まない」約束の対象外
- **2026-05-16（テスト期間）**：尼崎（13）の 12 レースのオッズページが「tab4_time が 0 個」、直前情報ページが「スタート展示の並びが不正: []」。s12 で「K だけ未登録」（K「データは、この場の全レース終了後に登録されます。」）だった場日で、races の `canceled` は null（B はあるが K が無い）。中止の飛ばし（races.canceled=True）が効かずその日はエラー。直前情報ページとオッズページの日付タブ（`ul.tab2_tabs` の `li.is-active2`）が「5月16日 中止」（17・18 日も「中止」）。オッズページはタブの行だけを grep で見た（値は見ていない。revision 5 の W4 分岐の「テスト期間のオッズページは伏せたエラー文だけで判断」からは外れる手順だったので report に書く）。一部のレースだけ中止の日（例：2024-07-05 びわこ 11・12R、K で canceled=True）のタブは「２日目」で、「中止」は開催ごとの中止の表示と読める
- **2026-09-21（テスト期間外）**：`beforeinfo/20260921/10_01.html`（三国 1R、中止でない、日付タブ「２日目」）の天候が「台風」（`<p class="weather1_bodyUnitImage is-weather5">`）。見出しは `0:00現在`、気温・風速・水温・波高は空（2025-08-27 の「その他」（`is-weather7`）と同じ「気象が空」の形）。「天候が未知の値」の ParseError。三国のこの日の K の天候は「曇り」
- 成功した日の「中止レースのページを飛ばした」行（伏せたログ、r1〜r4 の全部）は「tab4_time が 0 個」1,645 件と「スタート展示の並びが不正: []」1,557 件の 2 種類だけで、「その他」「台風」は無い
- 天候の値は K でも生の文字列（`boatev/parse_k.py:448`）で、features は天候を使わない（pagecheck が K と比べるだけ）

## 2. 受入基準（brief.md の受入基準を展開）

| # | 受入基準 | 担保するテスト・確認 |
|---|---|---|
| A1 | `parse_odds_page(..., accept_zero_votes=True)` は単勝の表示がちょうど `0.0` の艇を `OddsPage.zero_votes` に入れ、`odds`・`absent` に入れない | `tests/test_parse_pages.py::test_odds_zero_votes_accepted`（1 艇・複数艇・欠場との同居） |
| A2 | 既定（`accept_zero_votes=False`。today の呼び出し）は従来どおり 0.0 を ParseError にする | `tests/test_parse_pages.py::test_rejects_unknown_value`（既存、変更しない）・`test_odds_zero_votes_rejected_by_default`、`tests/test_today.py::test_race_parse_error` に 0.0 の場合を追加（終了 1・「読めない」・bets_log なし） |
| A3 | 0.0 以外の 1.0 未満（`0.5`・`0.9`・`00.0`・`0.00` など）と未知の表記は、`accept_zero_votes=True` でも ParseError | `tests/test_parse_pages.py::test_odds_zero_votes_only_exact_0_0` |
| A4 | 数値のオッズが 1 艇も無いのに 0.0 がある（全艇 0.0、0.0 と欠場だけ）は ParseError | `tests/test_parse_pages.py::test_odds_all_zero_is_error` |
| A5 | 直前情報ページの風向の画像に `is-windN` が無く、風速が空のときは `wind_dir=None`。`is-windN` が無いのに風速がある、`is-windN` が 2 つ以上、`is-directionN` が 1 つでない、は従来どおり ParseError | `tests/test_parse_pages.py::test_beforeinfo_wind_image_blank` |
| A5b | 直前情報ページのスタート展示が丸ごと空（艇番が 0 個）で、展示タイムが 1 艇以上あるときは全艇 `exhibition_course=None`（他の値は通常どおり）。展示タイムも全艇空なら従来どおり ParseError（中止レースのページは従来どおり飛ばされる） | `tests/test_parse_pages.py::test_beforeinfo_start_exhibition_blank` |
| A5c | 単勝の表示が小数なしの 4 桁以上の整数（先頭 0 なし、1000 以上）なら、その値の float を `odds` に入れる（`<span>` で囲まれていてもよい）。1〜3 桁の整数（`35`）・先頭 0（`0123`）・桁区切り（`1,035`）は従来どおり ParseError | `tests/test_parse_pages.py::test_odds_four_digit_integer`、実ページ `tests/test_parse_pages_real.py::test_real_s13_four_digit_odds`（`odds/20241008/15_10.html`） |
| A5d | スタート展示の艇番の span が「`is-typeN` クラスが無く、文字が空白だけ」の行（空きの行）は、**艇番入りの行がすべてその前にあるとき（空きの行が後ろにまとまっているとき）だけ**読み飛ばす（その艇は並びに入らず `exhibition_course=None`）。空きの行の後ろに艇番入りの行がある、`is-typeN` があって文字が空、文字が 1〜6 でない、は従来どおり ParseError | `tests/test_parse_pages.py::test_beforeinfo_start_exhibition_empty_slot`（最後の行が空きなら受ける、途中の行が空きならエラー、`is-typeN` 付きの空はエラー） |
| A5e | 直前情報ページの天候の表示「その他」「台風」を受け、`weather` を表示どおりの文字列にする。他の未知の天候は従来どおり ParseError | `tests/test_parse_pages.py::test_beforeinfo_weather_other`（その他・台風）、実ページ `tests/test_parse_pages_real.py::test_real_s13_weather_typhoon`（`beforeinfo/20260921/10_01.html`、テスト期間外） |
| A5f | `parse_pages.day_canceled(raw: bytes)`：ページのバイト列を UTF-8 として復号し、日付タブ（`ul.tab2_tabs` の中の `li.is-active2` がちょうど 1 つ）の文字が「中止」で終わるとき True。それ以外（タブが無い・2 つ以上・「２日目」など）と、**復号できない・DOM を組めないとき**は False（例外を出さない） | `tests/test_parse_pages.py::test_day_canceled`（UTF-8 として読めないバイト列 → False を含む） |
| A5g | pageparse：races の `canceled` が null（K 未登録）のレースのページが ParseError で、そのページの `day_canceled` が True なら、中止レースのページと同じく飛ばして数える（直前情報なら k_proxy も作らない）。表示は「K 未登録・日付タブが中止のレースのページを飛ばした: …」。`canceled` が null でも `day_canceled` が False ならその日はエラー（従来どおり）。`canceled` が False のレースはタブが中止でもエラー（K と食い違うので黙って通さない）。canceled が null で UTF-8 として読めないページは、traceback にならずその日のエラー（終了 1） | `tests/test_pageparse.py::test_k_unpublished_canceled_day_pages_are_skipped`・`test_k_unpublished_not_canceled_tab_is_error`・`test_k_false_canceled_tab_is_error`・`test_k_unpublished_undecodable_page_is_day_error` |
| A6 | pageparse は 0.0 の艇の odds_win 行を作らず（他の艇の行は作る）、その日を書き出す。日の行と集計に 0.0 の艇数を出す | `tests/test_pageparse.py::test_zero_votes_boat_has_no_odds_row`・`test_zero_votes_count_printed` |
| A7 | `PAGEPARSE_VERSION == "2"`（既存の出力はすべてやり直しになる） | `tests/test_pageparse.py::test_pageparse_version_is_2`（既存の `test_rerun_when_version_changes` はそのまま通る） |
| A8 | 実ページで A1・A5・A5b・A6 が成り立つ（git 管理外の `tests/fixtures/real/pages/` に置き、無ければ skip）。中止レースの実ページ（展示タイムも空）は従来どおり ParseError | `tests/test_parse_pages_real.py::test_real_s13_zero_votes`・`test_real_s13_zero_votes_rejected_by_default`・`test_real_s13_wind_blank`・`test_real_s13_start_exhibition_blank`・`test_real_s13_canceled_beforeinfo_still_error`・`test_real_s13_pageparse_zero_votes` |
| A9 | ruff check・ruff format --check が exit 0、pytest 全通過（開始時 1,231 passed / 1 skipped から増えた分は新規テスト） | 検証ゲート |
| A10a | （revision 4・5 で変更）W4 の全期間 pageparse 自体を関門にする。pageparse の標準出力・標準エラーは**伏せ字フィルタ**（`C:/Users/81901/AppData/Local/Temp/s13/maskfilter.py`：テスト期間（2025-07-01〜2026-06-30）の日付・ページ名を含む行で「オッズ」を含む行は、ページ名より後ろの数字を `#` に伏せる。日付・件数の行は伏せない）に通してから `data/backup/s13-pageparse-*.log` に保存し、本体は伏せたログだけを読む。エラーの日を全部拾い、中止でないレースのエラーが残れば §5 W4 の分岐 | 本体（ログの集計） |
| A10 | 全期間 `boatev pageparse` がエラー 0 日で完了し、odds_win・before_info が 2,535 日分（全日 `boatev.pageparse_version` "2"）。範囲を重ねずに分けた並行実行の各ログの最終行と、エラーの日の再実行のログを合わせて、2,535 日のどの日もエラーで終わっていない | 本体が実行。ログを `data/backup/s13-pageparse-*.log` に残し、出力ファイル数とメタデータ（version "2"）を数え、日ごとの「単勝 0.0 … N 艇」をスキャンの日ごとの 0.0 の艇数と突き合わせる |
| A11 | 0.0 の艇と results.status の突き合わせ件数（全期間）、欠場艇の表記、特払いの 1 着艇の表記、単勝の 4 桁の整数表示の件数（偵察スキャンの分類。パーサーを通さない）、直前情報の表記の件数（風向の画像が空・スタート展示が丸ごと空・空きの行：pageparse の出力の before_info から数える。page の行で `wind_dir` が null のレース、`exhibition_course` が全艇 null で展示タイムのあるレース、展示タイムがあるのに `exhibition_course` が null の艇（欠場の艇と、スタート展示が丸ごと空のレースの艇を除いて内訳を分ける））を report.md に書く（テスト期間は件数だけ） | 偵察スキャンの全期間の集計と before_info の集計スクリプト |
| A12 | コミットして feature/boatev へ push。ROADMAP の s13 節・vault-notes.md | 本体 |

## 3. 仮決めした解釈（外れた場合の影響）

1. **0.0 は「票数 0」と読み、odds_win の行を作らない**（承認済みの表現をそのまま使う）。承認時の前提（0.0＝欠場）は偵察で否定されたが、「行が無い」は下流（train・backtest）で「そのレースはオッズがそろわない」として除外されるだけで、落ちず誤った値も作らない。0.0 と欠場の区別は、過去分は results.status（欠場は K）で、当日分は `OddsPage.zero_votes` で付く。
   - spec「データ仕様」の注記「欠場艇は entries に残し、odds_win が無いことで判別する」（`docs/spec.md:84`）は、この解釈では「行が無い＝欠場」が成り立たなくなる（0.0 の出走艇も行が無い）。ただし実装はすでに欠場を results.status=K で判別している（`boatev/train.py:54`・`61` の `ABSENT_STATUS`、`boatev/backtest.py:128-129`）。odds_win の行の有無を欠場の判別に使うのは `pagecheck` の (d)（診断）だけ。spec の文言は変えず、食い違いを要判断 1 に書く
   - 外れた場合（利用者が 0.0 の艇を市場確率 q=0 として段階 2・backtest に含めると決めた場合）：odds_win の表現（列の追加など）と train・backtest・today の変更が要る別タスク。`PAGEPARSE_VERSION` をもう一度上げる。→ **要判断 1** に積む
2. **today（締切前の T-5 ページ）は 0.0 を受けない（従来どおり「読めない」で終了 1、記録しない）**。`accept_zero_votes` の既定を False にして today.py は変えない。0.0 の艇を「オッズ無し」として通すと出走する艇を正規化から外してしまう。→ **要判断 2**（today で 0.0 の艇をどう扱うか）
3. **全艇 0.0（数値のオッズが 1 艇も無い）は ParseError**（未観測。観測されたらその日はエラー → 実物を見て要判断）。欠場だけのレース（数値も 0.0 も無い）は従来どおり通す（挙動を変えない）
4. **風向の画像の `is-windN` が無いときは、風速も空のときだけ `wind_dir=None`**（偵察の 2 例は風速・波高・気温・水温がすべて空で、見出しは `0:00現在`）。天候（`晴` など）は表示どおり残す。features は page の風向が null なら K の値に戻る（`boatev/features.py:228-240`）ので、下流で使われない
5. `pagecheck` の (d) の「K でないのに odds_win に行なし」は 0.0 の艇を数えるようになる。表示の文言に「単勝 0.0（票数 0）を含む」を足すだけにする（数え方は変えない）
6. **スタート展示が丸ごと空でも、展示タイムが 1 艇以上あれば受けて全艇 `exhibition_course=None`**（展示は行われたがスタート展示の記録が無い、と読む。2024-12-07 大村の 12 ページ）。展示タイムも全艇空のとき（偵察した中止レースのページはすべてこの形）は従来どおり ParseError にして、中止レースのページは従来どおり飛ばす。もし中止レースで展示タイムがあってスタート展示が空のページがあれば、既存の設計（読める中止レースのページは残す、`tests/test_pageparse.py::test_canceled_race_good_page_is_kept`）どおり page の行として残る。`exhibition_course` が null の艇は k_proxy と同じく欠けた値として features に渡る（`boatev/features.py` は page の行の null をそのまま使う）。外れた場合（スタート展示の空が別の意味だった場合）の影響はこの 12 レースの展示進入が null になることだけ

7. **単勝の 4 桁以上の整数表示は、その倍率（小数は切り捨てで表示されたと読む）として受ける**。1000 倍以上は 1 位の小数が表示されないだけで、真の値との差は 1 未満（q＝1/o で 1e-6 程度、買い目の上限 50 倍には届かない）。外れた場合（別の意味の表示だった場合）の影響は、その艇の q がごく小さい値で入ることだけ
8. **スタート展示の空きの行（`is-typeN` 無し・空白だけの span）は、艇番入りの行の後ろにまとまっているときだけ読み飛ばす**。欠場のページで空きの行に span が無いのと同じ扱いで、並んでいる艇に上から進入 1・2…を振る（既存の規則）。並びに無い艇は `exhibition_course=None`（実例の 1 号艇は空きの行に画像があるが、艇番とスタートタイムが無いので進入は決めない）。空きの行が途中にある形は観測していないので ParseError のまま
9. **W4 でエラーの日が出て W6 で直すとき、成功した日の出力を変えない変更（ParseError だった入力だけを受けるようにする変更）なら `PAGEPARSE_VERSION` は "2" のまま**にして、エラーの日だけを再実行する。ただし成功した日にも、中止レースのページの ParseError は飛ばされている（`boatev/pageparse.py:342-346`）。W6 で受けるようになった表記が成功した日の「中止レースのページを飛ばした」行（伏せたログ）に 1 件でもあれば、その日も `--force` で再実行する（版は上げない）。この照合を W4 の確認に入れる。W6 のテストで「既存の値の読み方が変わらない」ことを確かめる。成功した日の中止でないページの出力を変える変更が要るときは版を上げ、全期間のやり直しを要判断に積む

10. **天候「その他」「台風」は表示どおりの文字列で受ける**（サイトの天候の区分に `is-weather7`「その他」・`is-weather5`「台風」があると読む。他の番号は晴＝1 など既知）。実例はどちらも気象が空（`0:00現在`）の 1R のページで、features は天候を使わず、K も天候を生の文字列で持つので、下流で値の決めは要らない。外れた場合の影響は before_info の weather に「その他」「台風」が各 1 レース分入ることだけ。観測していない天候は従来どおりエラー
11. **K 未登録のレースは、ページ自身が「中止」と表示しているときだけ中止と同じく飛ばす**。K が無いので races.canceled では中止か確かめられない。ページの日付タブの「中止」は開催ごとの中止の表示（一部だけ中止の日は「N日目」）。K が後から登録されれば parse で K の指紋が変わり、pageparse がその日をやり直す。`canceled` が False（K で開催あり）なのにタブが中止の形は観測していないのでエラーのまま
12. W6 の変更は、成功した日の出力を変えない（仮決め 9）：天候「その他」「台風」は成功した日の中止レースの飛ばしの行に無い（r1〜r4 の全部で確認）。K 未登録の扱いは `canceled` が null のレースのページの ParseError にしか効かず、成功した日にはそういうページは無い（あればその日はエラーだった）。版は "2" のまま、2025-08-27・2026-05-16・2026-09-21 だけを `--from D --to D` で再実行する

## 4. 制約

- CLAUDE.md：取得コマンドを実行しない・開発PCからページにアクセスしない（このPCは実行PCだが、今回は保存済みページだけを読む）。テストはネットワークに出ない。pickle 不使用。パスは pathlib
- テスト期間（2025-07-01〜2026-06-30）の odds_win を集計・検証で読まない。pageparse で書き出すのは可。偵察と検証ではテスト期間の件数・エラー有無だけを見る。実サンプルの fixture はテスト期間以外の日から選ぶ
- features / train / backtest / today を実行しない（today のテストは pytest の中で走るだけ）
- 既存の出力の変更：`PAGEPARSE_VERSION` を上げると、次の pageparse で全日の odds_win・before_info が書き直される（スキーマは不変。データの削除ではない）。書き直し前の page 期間の 10 日分（version "1"）は `data/backup/s13-before/processed/{odds_win,before_info}/` に退避してから全期間を回す
- ruff format は `.claude/loop/` の Markdown も数える（評価ファイルも `ruff format --check` に通る形で書く）
- 実行環境：Windows Defender のリアルタイム保護が HTML の初回読み込みごとに走り、冷えたページの読み込みが全体で毎秒約 10 ファイルに律速される。2 回目以降は速いが、約 3 時間で再び冷える（§1-c）。全期間 pageparse の所要時間はこれに左右される。Defender の除外設定は変えない（管理者権限・リポジトリ外）

## 5. work-item

### W1 parse_pages：0.0 の受け入れ（呼び出し側で選ぶ）・風向の空欄・スタート展示の空

- 変更：`boatev/parse_pages.py`
  - `OddsPage` に `zero_votes: tuple[int, ...] = ()` を足す（末尾・既定値あり。生成は parse_pages の 1 か所だけ）
  - `parse_odds_page(page, date, jcd, rno, *, accept_zero_votes: bool = False)`。単勝の表示がちょうど `"0.0"` のとき、True なら `zero_votes` に入れ、False なら ParseError（文言に「0.0（票数 0 の表示）」を含める）。他の 1.0 未満は従来どおり「1.0 未満」の ParseError
  - 単勝の表を読み終えて `zero_votes` が空でなく `odds` が空なら ParseError（A4）
  - `_parse_weather`：`is-windDirection` の中の `is-windN` が 0 個で、風速が空（None）なら `wind_dir=None`。それ以外の個数の食い違いは従来どおり ParseError（A5）
  - `parse_beforeinfo_page`：スタート展示の艇番が 0 個のとき、6 艇のうち展示タイムが 1 艇以上あれば全艇 `exhibition_course=None`、全艇空なら従来どおり「スタート展示の並びが不正」の ParseError（A5b）。7 個以上・重複は従来どおり ParseError
- 満たす受入基準：A1〜A5b
- テスト：`tests/test_parse_pages.py` に `test_odds_zero_votes_accepted`・`test_odds_zero_votes_rejected_by_default`・`test_odds_zero_votes_only_exact_0_0`・`test_odds_all_zero_is_error`・`test_beforeinfo_wind_image_blank`・`test_beforeinfo_start_exhibition_blank`（展示タイムありで全艇 None・展示タイムも空なら ParseError）。`tests/test_today.py::test_race_parse_error` の parametrize に T-5 ページの 0.0（`_zero_odds`）を足す（today.py は変えない）
- 壊しうる既存挙動：today の `--race`（既定 False で不変、テストで固定。today の直前情報ページにもスタート展示・風向の変更は効くが、値が null になるだけで features は受ける）、既存の `test_rejects_unknown_value`（0.0 を含む。既定で呼ぶので変えずに通る）、`test_hostile_input_is_parse_error`（風向 0 個＋風速あり → エラーのまま）、`tests/test_pageparse.py::test_canceled_race_bad_page_is_skipped`

### W2 pageparse：0.0 の艇は行を作らない・件数の表示・PAGEPARSE_VERSION "2"

- 変更：`boatev/pageparse.py`
  - `_parse_page` で `parse_odds_page(..., accept_zero_votes=True)`。行は `op.odds` からだけ作る（0.0 の艇の行は無い）
  - `_DayResult.counts` に `zero_votes`（0.0 の艇数）を足し、日の行に `単勝 0.0（票数 0、行を作らない） N 艇` を N>0 のとき足す。集計の行に合計を足す
  - `PAGEPARSE_VERSION = "2"`
  - `absent_boats` の docstring に「行が無いのは欠場艇と単勝 0.0（票数 0）の艇。欠場の確実な判別は results.status=K」を書く
  - `boatev/pagecheck.py` の (d) の表示文言「K でないのに odds_win に行なし」に「（単勝 0.0＝票数 0 を含む）」を足す（数え方は変えない）
- 満たす受入基準：A6・A7
- テスト：`tests/test_pageparse.py::test_zero_votes_boat_has_no_odds_row`（合成ページの 1 艇を 0.0 → odds_win 5 行、before_info は不変、終了 0）・`test_zero_votes_count_printed`・`test_pageparse_version_is_2`。pagecheck の (d) の文言を確かめている既存テストがあれば合わせる
- 壊しうる既存挙動：日の行の書式（既存テストの出力照合）、`test_absent_boat_has_no_odds_row`

### W3 実サンプルの fixture テスト

- 実ページ（git 管理外）を `data/raw/pages/` から `tests/fixtures/real/pages/{odds,beforeinfo}/<日>/` へコピー（テスト期間以外の日だけ）：
  - `odds/20240701/09_09.html`（2 号艇 0.0・出走 3 着）
  - `odds/20240724/22_01.html`（3〜6 号艇 0.0）
  - `odds/20240723/14_10.html`（1 着の 4 号艇が 0.0、単勝特払い）
  - `odds/20240701/18_06.html`（6 号艇 0.0・失格 S）
  - `odds/20240702/17_11.html`（6 号艇 0.0・3 号艇「欠場」が同じレース）
  - `beforeinfo/20240705/11_01.html`（風向の画像が空、`0:00現在`）
  - `beforeinfo/20241207/24_01.html`（スタート展示が空、展示タイムあり）
  - `beforeinfo/20240705/11_12.html`（中止レース：展示タイムもスタート展示も空）
- テスト：`tests/test_parse_pages_real.py` に `test_real_s13_zero_votes`（parametrize：zero_votes・odds の艇の集合）・`test_real_s13_zero_votes_rejected_by_default`・`test_real_s13_wind_blank`・`test_real_s13_start_exhibition_blank`・`test_real_s13_canceled_beforeinfo_still_error`・`test_real_s13_pageparse_zero_votes`（tmp の data_dir に実ページを 1 枚置いて `run_pageparse` → odds_win に 0.0 の艇の行が無い）。ファイルが無ければ skip
- 満たす受入基準：A8

### W5 parse_pages：1000 倍以上の整数表示・スタート展示の空きの行（revision 4 で追加）

- 変更：`boatev/parse_pages.py`
  - `parse_odds_page`：単勝の表示が `^[1-9][0-9]{3,}$`（4 桁以上の整数）なら `float` にして `odds` に入れる（`accept_zero_votes` に関係なく。today の T-5 でも受ける）。桁が多すぎて非有限（inf）になるものは小数付きと同じく ParseError。それ以外の整数・桁区切りは従来どおり「未知の値」
  - `parse_beforeinfo_page`：`table1_boatImage1Number` の span で、`is-typeN` クラスが無く文字が空白だけのもの（空きの行）は、その後ろに艇番入りの span が無いときだけ読み飛ばす。空きの行の後ろに艇番入りの span がある、`is-typeN` があるのに文字が空、文字が 1〜6 でない、は従来どおり ParseError
- 満たす受入基準：A5c・A5d
- テスト：`tests/test_parse_pages.py::test_odds_four_digit_integer`（`1035`・`<span class= is-fColor1>1035</span>`・`12345` を受ける、`35`・`0123`・`1,035`・`1035.`・`1035.25`・400 桁の整数（inf）はエラー、既存の値の読み方は不変）・`test_beforeinfo_start_exhibition_empty_slot`（最後の行が空きなら読み飛ばして 5 艇に進入 1〜5、並びに無い艇は None。途中の行が空き（その後ろに艇番入りの行がある）ならエラー。`is-typeN` 付きの空はエラー）。実ページ：`odds/20241008/15_10.html` を `tests/fixtures/real/pages/` にコピーし `tests/test_parse_pages_real.py::test_real_s13_four_digit_odds`（6 号艇 1035.0、他の艇は実物どおり）。スタート展示の空きの行の実例はテスト期間だけなので fixture にしない（合成テストだけ）
- 壊しうる既存挙動：today の T-5（4 桁の整数を受けるようになる。値は他と同じ扱い）、`test_rejects_unknown_value`・`test_hostile_input_is_parse_error`（`"9" * 400 + ".0"` は小数付きなので従来どおり inf の ParseError）

### W6 天候「その他」・K 未登録で開催中止のページ（revision 6 で追加）

- 変更：
  - `boatev/parse_pages.py`：`WEATHERS` に「その他」「台風」を足す。`day_canceled(raw: bytes) -> bool` を足す（UTF-8 で復号できなければ False。DOM の `ul.tab2_tabs` の中の `li.is-active2` がちょうど 1 つで、その文字（NFKC・空白を除く）が「中止」で終わるとき True。例外を外に出さない）
  - `boatev/pageparse.py`：`_process_day` で、races の `canceled` が null のレースの集合を作る。ParseError のとき、race が canceled=True なら従来どおり飛ばす。canceled が null で `day_canceled(page.raw)` が True なら、同じく飛ばして別の表示（「K 未登録・日付タブが中止のレースのページを飛ばした: …」）で数える（直前情報なら `skipped_before` にも入れる）。それ以外はエラー
- 満たす受入基準：A5e・A5f・A5g
- テスト：`tests/test_parse_pages.py::test_beforeinfo_weather_other`（その他・台風を受ける、「竜巻」などは従来どおりエラー）、実ページ `beforeinfo/20260921/10_01.html` を `tests/fixtures/real/pages/` にコピーして `tests/test_parse_pages_real.py::test_real_s13_weather_typhoon`（weather「台風」、風向・風速・波高 None、`0:00現在`）・`test_day_canceled`（合成ページに日付タブを差し込む：中止 → True、「２日目」・タブ無し・is-active2 が 2 つ・UTF-8 として読めないバイト列 → False）。`tests/test_pageparse.py` の 4 件（races に canceled=null の行を作り、タブ「中止」の読めないページ → 飛ばして書き出し・表示、タブ「２日目」→ エラーの日、canceled=False でタブ中止 → エラーの日、canceled=null で UTF-8 として読めないページ → エラーの日で終了 1・traceback にならない）。実ページ（2025-08-27・2026-05-16）はテスト期間なので fixture にしない
- 壊しうる既存挙動：中止レースの飛ばし（`test_canceled_race_bad_page_is_skipped`・`test_canceled_race_good_page_is_kept`）、today（`day_canceled` は使わない。天候「その他」は today の直前情報でも受ける）
- 再実行：W6 の承認後、`2025-08-27`・`2026-05-16`・`2026-09-21` を `--from D --to D` で（`PYTHONIOENCODING=utf-8`、伏せ字フィルタを通して `data/backup/s13-pageparse-rerun-<日>.log` に、終了コードは `.exit`）。中止の飛ばしの行に W6 の表記は無いので `--force` の再実行は無い（仮決め 12）

### W4 全期間 pageparse と突き合わせ（本体。コードは変えない。revision 4 で組み直し）

- 退避：済み（`data/backup/s13-before/processed/` に page 期間の 10 日分、version "1"）
- 実行：W5 の承認の後、`boatev pageparse --config config.yaml --from <a> --to <b>` を範囲を重ねずに 4 本並行で走らせる（2020-01-01〜2024-12-31 / 2025-01-01〜2025-06-30 / 2025-07-01〜2026-02-28 / 2026-03-01〜2026-12-09。どの日もどれか 1 本に入る）。`PYTHONIOENCODING=utf-8` を付けて起動し（パイプでは cp932 になるため。`review-plan-5.md`）、出力は伏せ字フィルタ（A10a）に通してから `data/backup/s13-pageparse-<範囲>.log` に保存し、pageparse の終了コードを `data/backup/s13-pageparse-<範囲>.exit` に残す。同時に偵察スキャン（残りの約 500 日）を日付順・同じ範囲の順に走らせ、冷えた読み込みを共有する（所要は合わせて約 8 時間の見込み）
- 関門（A10a）と分岐：各ログの「エラー」の日を集める
  - 中止でないレースのエラーが 0 なら、A10 の確認へ
  - 残れば実物を見て（**テスト期間外の実例だけ**。テスト期間のオッズページにしか例が無ければ、伏せたエラー文だけで判断できる形に限り、できなければ要判断）、同じ原則（未知の値は黙って通さない）で受けられる狭い形なら W6 として plan に足して評価にかけ、implementer → コード評価の後、エラーの日と、W6 で受ける表記が「中止レースのページを飛ばした」行にある日を `--from D --to D --force` で再実行する（仮決め 9。版は "2" のまま。伏せた行の数字以外の形だけでは W6 の表記かどうか区別できない日は `--force` に倒す）。意味の決めが要るもの・範囲の大きいものは要判断に積み、その日はエラーのまま残して report の要判断に日付と理由を書く
- 確認（A10）：W6 の再実行の後に、`data/processed/{odds_win,before_info}/` が各 2,535 ファイルで全部 `boatev.pageparse_version` "2"（メタデータだけを読む）、各ログの最終行と再実行のログでエラーで終わった日が 0、日ごとの「単勝 0.0 … N 艇」とスキャンの日ごとの 0.0 の艇数が一致（スキャンした日について）
- 偵察の全期間の集計と before_info の集計（A11）→ report.md。テスト期間は件数だけ。スキャンの直前情報のエラーの件数は走査した時点のパーサーで数えたものなので、直前情報の表記の件数は before_info の集計を正とする

## 6. スキーマ変更

なし（odds_win・before_info の列と型は変えない）。`OddsPage` に既定値つきのフィールドを 1 つ足す（Python の内部 API）。

## 7. やらないこと

- features / train / backtest / today の実行、取得コマンドの実行
- 0.0 の艇を段階 2・backtest・today でどう扱うか（q=0 として含める等）の実装 → 要判断
- 特払いの精算修正（2026-12-21 決定「単勝特払いレースは全艇 70 円」は ROADMAP に決定として記録するだけ）
- 複勝の表の読み取り（pageparse は単勝だけ）
- Windows Defender の除外設定の変更（管理者権限・リポジトリ外）
- main へのマージ

## 8. 要判断（利用者）

1. **0.0（票数 0）の艇の下流での扱い**：0.0 は欠場ではなかった（偵察の全件で出走、欠場は「欠場」表記）。spec「データ仕様」の注記「欠場艇は odds_win が無いことで判別する」（`docs/spec.md:84`）は、0.0 の出走艇も行が無くなるので成り立たない（実装の欠場判別は results.status=K で、影響は pagecheck の (d) の数え方だけ）。spec の文言を直すかも含めて判断が要る。今は「行を作らない」ので、そのレースは段階 2 の推定と backtest から `incomplete_odds` として除外される（オッズページの約 6% のレース。1 号艇 1.0 倍のような本命の強いレースに偏る）。選択肢：(a) 今のまま除外 (b) 0.0 の艇を q=0（市場確率 0）として含める（odds_win の表現と train・backtest の変更が要る） (c) 0.0 の艇を除いた艇だけで正規化して含める
2. **today（T-5）で 0.0 の艇があったときの扱い**：今は「読めない」で終了 1・記録しない。選択肢：(a) 今のまま (b) 0.0 の艇は買い目の候補から外し、p は 6 艇（欠場を除く）で計算して判定する
