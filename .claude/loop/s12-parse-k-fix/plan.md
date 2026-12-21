---
task: s12-parse-k-fix
status: approved
revision: 4
updated: 2026-12-21
---

<!-- revision 4：review-plan-3 で APPROVE（BLOCKER 0 / MAJOR 0）。付帯の補足（同日の再実行では K(D−1) も取り直される）を仮決め 1 に追記 -->

<!-- revision 3（review-plan-2 の MAJOR 1 件への対応、選択肢 (a)）：仮決め 1 に「警告は書き出した実行でだけ出る」と
settle 側の挙動を明記し、要判断の選択肢に「メタデータに残して飛ばしでも警告」を追加。pin テストに 2 回目の prepare（警告なし・終了 0）を追加 -->

<!-- revision 2（review-plan-1 の MAJOR 1 件への対応）：仮決め 1 を「過去データは飛ばす／当日運用の扱いは要判断」に分け、
run_parse の表示を警告にし、today --prepare の現挙動を固定する合成テストを W3 に追加。既存テストの PARSE_VERSION "2" の書き換えを W3 に明記 -->


# plan — s12-parse-k-fix（K・B パーサーの未対応表記）

## 0. 目的と範囲

全期間（2020-01-01〜2026-12-20、2,535 日）の `boatev parse` を**エラー 0・exit 0** にする。出典は `brief.md`（利用者が 2026-12-21 に方針を承認）。pageparse / features / train / backtest / today の実行と取得コマンドは範囲外。

## 1. 偵察で確かめた事実（コードと実データ）

- コード：`boatev/parse_k.py`（419 行）、`boatev/parse_b.py`（`parse_b`・`_parse_block`）、`boatev/parse.py`（`PARSE_VERSION = "2"`、`_combine`、`_process_day`、`run_parse`）。`KResult.summary_payouts` はテストだけが読む（`tests/test_parse_k.py`・`tests/test_parse_real.py::test_real_k_payouts_match_summary`）
- 2026-12-21 の全期間 parse のログ（`C:\Users\81901\boatev-loop\parse-long.log`、UTF-16LE）：対象 2,535 日 / 書き出し 1,646 / 飛ばし 10 / エラー 879（日の最初のエラーだけが出る）
- 全 K・B（各 2,535 ファイル）の表記の棚卸し（一時スクリプト、リポジトリ外）の結果：

| 表記 | 件数 | 例 |
|---|---|---|
| 要約表の `不成立`（金額なし） | 1,049 トークン | `K200105` 尼崎 11R `11R  不成立  不成立  6-5  170  不成立` |
| 要約表の `特払い`（金額なし） | 18（2連単の帯 2・2連複の帯 16） | `K200303` 9R |
| 詳細の `<券種> 不成立` | 複勝 108・2連単 4・2連複 110・拡連複 493・3連単 167・3連複 544。**単勝 0** | `K200105:2490` |
| 詳細の `<券種> 特払い 70` | 単勝 282・複勝 10・2連複 16・2連単 2（金額はすべて 70）。拡連複・3連単・3連複 0 | `K200106:1719` |
| 詳細の `レース不成立` の行 | 56 レース（00＋F×5 が 40、F×6 が 13、S だけ・00＋S が 3）。払戻の行は無く、要約表は 4 券種とも `不成立` | `K200222:3140`、`K210223:3679` |
| 着 `00` | 41 行。**すべてレース不成立のレース** | `K200222:3138` |
| 着 L0/L1 で進入が空 | 114 行。ST はすべて `L .`、展示タイムあり | `K200121:121`、`K200122:504` |
| 着 K0/K1 で展示タイムあり | 4 行（進入は空、ST は `K .`） | `K200410:1885`、`K201205:1605` |
| 単勝の 1 着同着が 1 行に 2 艇 | 3 行（`単勝 1 110 2 100`） | `K231118:1279` |
| **データ未登録の場（B）** | 63 場日。ブロックの中身は `ボートレース<場名>` と `この場のデータ更新は、いましばらくお待ちください。` だけ | `B200803` 宮島 |
| **データ未登録の場（K）** | 64 場日。中身は `ボートレース<場名>` と `データは、この場の全レース終了後に登録されます。` だけ。B の 63 場日はすべて K も未登録、K だけが 2026-05-16 尼崎（B はある） | `K260516` 尼崎 |

- 上記以外の表記（結果行の形、払戻行の形、詳細ブロックのその他の行、B の他のエラー）は全ファイルに無い（B は未登録ブロックを除くと `parse_b` が全日通る）。
- **要約表の帯の位置**：既存の `_SUM_BANDS`（24 / 41 / 57）は NFKC 後の文字位置で券種を決めている。数値トークンだけの行は ASCII なので文字位置＝表示桁だが、`不成立`・`特払い` は全角 3 文字（表示 6 桁）なので、後ろのトークンが 1 つにつき 3 文字左にずれる（例：`3R 不成立×4` の 4 つ目が文字位置 55 で 2連単の帯に入る）。**表示幅（East Asian Width が W・F の文字を 2 桁）で数えると、全 2,535 ファイルで要約表の帯ごとの表記（組番・不成立・特払い）と詳細の券種ごとの表記（払戻・不成立／レース不成立・特払い）が 1 件も食い違わない**。
- 下流の前提（読んだ箇所）：
  - `boatev/history.py:144` 走は `status != "K"` の行、`finish` が null なら 6、平均 ST は status が F・L 以外で st が null でない走。→ 着 00（status null・finish null・st あり）は 1 走に数えられ着順 6・ST は平均に入る
  - `boatev/train.py:154` 中止（`canceled`）を最初に除外。`boatev/backtest.py:380` と `boatev/betslog.py:643` は `canceled` なら返還。→ レース不成立を `canceled=True` にすると学習から除外・全券返還になる
  - `boatev/pageparse.py:137` k_proxy の展示タイムは `status == "K"` なら null にしている（results に展示タイムが残っても before_info は変わらない）。`boatev/pagecheck.py:242` の展示タイム照合は source=page の行だけで、K の展示タイムがあれば「K だけ」に数えるだけ（該当 4 行は 2020-04-10・2020-12-05 などページの無い期間）
  - `boatev/pageparse.py:321` 中止レースはページの解析エラーを飛ばすだけ。レース不成立のレースに results があっても k_proxy は作られる（不都合なし）
  - `boatev/features.py:144` results の列は特徴量の入力にしない（`FORBIDDEN_INPUTS`）。`canceled` も読まない

## 2. 受入基準と受入テスト

| # | 受入基準（brief） | 担保 | work-item |
|---|---|---|---|
| AC1 | 4 種（不成立・特払い・着 L/K・レース不成立）の実サンプルを fixture にしたテストが通る | 合成：`tests/test_parse_k.py`・`tests/test_parse_b.py`・`tests/test_parse.py` の下記テスト（常に走る）。実サンプル：`tests/test_parse_real.py` の `test_real_s12_*`（`tests/fixtures/real/lzh/` に実 LZH、無ければ skip。このPCでは走る） | W1・W2・W3 |
| AC2 | `PARSE_VERSION` を `"3"` に | `tests/test_parse.py::test_parse_version_is_3` | W3 |
| AC3 | 全期間 parse が 2,535 日エラー 0・exit 0 | 本体が実行（V1）。ログの最終行「対象 2535 日 / … / エラー 0」と終了コード 0 を report に貼る | V1 |
| AC4 | 修正前の 1,656 日との差分が該当表記の行だけ | 本体が実行（V1）。差分スクリプトの出力を report に貼る | V1 |
| AC5 | ruff 2 本と pytest が緑（ベースライン 1158 passed / 1 skipped） | 各 work-item の後に本体が再実行 | 全部 |
| AC6 | コミット・push、ROADMAP・vault-notes 更新 | 本体 | 最後 |

### 合成の受入テスト（W ごと、すべて新規）

W1（`tests/test_parse_k.py`）
- `test_summary_special_tokens`：要約表の `不成立`・`特払い` を受け、`summary_payouts` に行を作らない。同じ行の組番トークンは今までどおり行になる
- `test_summary_band_uses_display_width`：`不成立` が 3 つ並んだ後の組番・トークンが正しい帯になる（文字位置ではずれる配置で確かめる。例：`NR 不成立 不成立 不成立 不成立` が 4 券種すべて不成立と読める、`NR 不成立 不成立 6-5 170 不成立` の `6-5` が 2連単）
- `test_detail_fuseiritsu_makes_no_rows`：`複勝 不成立`・`2連複 不成立` 等の券種は payouts に行が無く、同じレースの単勝・2連単は通常どおり
- `test_tokubarai_derived_combos`：単勝・複勝・2連複・2連単の `特払い 70` が着順から `("win","<1着>",70,None)`・`("place","<1着>",70,None)`＋`("place","<2着>",70,None)`・`("quinella","<小>-<大>",70,None)`・`("exacta","<1着>-<2着>",70,None)` になる
- `test_win_dead_heat_on_one_line`：`単勝 1 110 2 100` で 1 着が 2 艇のとき単勝 2 行
- `test_special_payout_violations_raise`（parametrize、各ケースが ParseError）：`単勝 不成立`／`3連単 特払い 70`・`拡連複 特払い 70`・`3連複 特払い 70`／特払いで 1 着が 1 艇でない（同着）・複勝・2連単・2連複の特払いで 2 着が 1 艇でない／`不成立`・`特払い` の行の直後の継続行／1 着が 1 艇なのに単勝の行に 2 艇／単勝の行の艇が 1 着の艇と違う（2 艇のとき）／要約表の `特払い` が 3連単・3連複の帯／要約表と詳細で不成立・特払いの券種が食い違う（要約表だけ不成立、詳細だけ特払い など）

W2（`tests/test_parse_k.py`）
- `test_late_start_without_course`：`L0`/`L1` で進入が空・ST `L .` → `course=None`・`st=None`・`exhibition_time` は値、`status="L"`
- `test_absent_with_exhibition_time`：`K0` で展示タイムあり・進入空・ST `K .` → `exhibition_time` は値、`course=None`・`st=None`、`status="K"`。展示タイムが `K .` の既存の形も従来どおり null
- `test_race_not_established`：`レース不成立` のレース → races の `canceled=True`（気象・レース名・距離は見出しの値）、results 6 行（F は `status="F"`、着 00 は `finish=None`・`status=None`・`status_code="00"`・`course`・`st` は値・`race_time=None`）、payouts 0 行。F×6 の形も同じ
- `test_race_status_violations_raise`（parametrize、各ケースが ParseError）：着 00 がレース不成立でないレースにある／レース不成立のレースに払戻の行がある（前でも後でも）／レース不成立のレースに着 01〜06 がある／`レース不成立` が 1 レースに 2 回／レース見出しの前の `レース不成立`／L で進入が空なのに ST が数値／K で進入がある／完走・F・S・00 で進入が空／K 以外で展示タイムが `K .`

W3
- `tests/test_parse_k.py::test_unpublished_venue_k`：K の未登録ブロックはその場の行を作らず、他の場は通常どおり、`KResult.unpublished_venues == ["13"]`
- `tests/test_parse_k.py::test_unpublished_venue_k_violations_raise`（parametrize）：文言が違う／場名が場コードと違う／未登録の文言に加えて他の行がある
- `tests/test_parse_b.py::test_unpublished_venue_b`・`test_unpublished_venue_b_violations_raise`：B も同じ（`BResult.unpublished_venues`）。未登録の場だけの B（場が全部未登録）は races・entries 0 行で正常
- `tests/test_parse.py::test_run_parse_reports_unpublished_venues`：未登録の場がある日に `run_parse` が終了 0 で書き出し、日の行の次に `  警告：データ未登録の場（その場の行は作らない） B: 17 宮島 / K: 13 尼崎` の形（種別ごと、無い種別は出さない）の行を出し、最後の集計行の次に `データ未登録の場 N 場日（上の警告。その場の行は作っていない）` を出す（N は種別をまたいだ (日, 場) の数。0 なら出さない）。K だけ未登録の場は B の races（K の列は null、`canceled=None`）と entries が出て results・payouts が無い
- `tests/test_parse.py::test_parse_version_is_3`。あわせて既存の `test_fingerprint_in_metadata`（`tests/test_parse.py:530・537`）と `test_run_parse_writes_inferred_grade_and_k_only_null`（`:541`）の `"2"` 固定を `"3"` に書き換える
- `tests/test_today.py::test_prepare_with_unpublished_venues_pins_current_behavior`（当日運用の現挙動を固定する。挙動を変えるかは要判断）：合成 B(D) に未登録の場ブロックを 1 つ、合成 K(D−1) に未登録の場ブロックを 1 つ足して `today --prepare`（`run_download` はモック、本物の `run_parse`）→ 終了 0、出力に B(D)・K(D−1) それぞれの「警告：データ未登録の場」の行がある、`features_base` に B の未登録の場のレースが無い、前日の K は `k_days` に入る（「前日の成績 K がまだ無い」の警告は出ない）。続けて同じ raw・同じ now で 2 回目の `--prepare` → 終了 0、両日とも「飛ばし」で、「警告：データ未登録の場」の行は出ない（現挙動の固定。仮決め 1）。合成 K(D−1) は K260115.TXT の各場ブロックの日付行を D−1 に書き換えて作る（`parse_k` は日付の食い違いを ParseError にする）
- `tests/test_parse.py::test_run_parse_reports_unpublished_venues` には、同じ raw での 2 回目の `run_parse` が「飛ばし」で警告を出さないことも含める
- `tests/test_parse_real.py::test_real_s12_*`（実 LZH。下表の日の B・K を `tests/fixtures/real/lzh/` に置いて `run_parse` を 1 回通す module fixture。`run_parse(...) == 0` を確かめたうえで値を照合）

| 日 | 確かめること（race_id） |
|---|---|
| 2020-01-05 | 尼崎 11R `202001051311`：payouts は `win 6 180`・`exacta 6-5 170 人気2` の 2 行だけ、results の F が 4 艇 |
| 2020-01-06 | 児島 1R `202001061601`：`win 4 70 popularity None`（単勝特払い）、他の券種は通常 |
| 2020-03-03 | 尼崎 9R `202003031309`：`quinella 4-5 70`（2連複特払い、要約表は 2連複の帯に特払い） |
| 2020-02-29 | 宮島 4R `202002291704`：`place 6 70`・`place 3 70`（複勝特払い） |
| 2024-07-10 | 丸亀 1R `202407101501`：`exacta 6-5 70`・`quinella 5-6 70`、複勝は `5 350` の 1 行だけ |
| 2020-01-21 | 芦屋 5R `202001212105`：1 号艇 `L1`、`course=None`・`st=None`・`exhibition_time=6.74` |
| 2020-01-22 | 若松 10R `202001222010`：2・5 号艇 `L0` で進入空、6 号艇 `S0` は `course=2` |
| 2020-04-10 | 住之江 9R `202004101209`：5 号艇 `K0`、`exhibition_time=6.94`・`course=None` |
| 2020-12-05 | びわこ 9R `202012051109`：5 号艇 `K0`（展示 `K .` → null）、6 号艇 `K1`（展示 6.76） |
| 2020-02-22 | 平和島 3R `202002220403`：`canceled=True`、results 6 行（F×5、6 号艇 `status_code="00"`・`st=0.12`）、payouts 0 行 |
| 2021-02-23 | 平和島 1R `202102230401`：`canceled=True`、results F×6、payouts 0 行 |
| 2023-11-18 | 蒲郡 4R `202311180704`：`win 1 110`・`win 2 100` |
| 2020-08-03 | 宮島（17）は B・K とも未登録：races・entries・results・payouts に `20200803 17` の行が無い。他の場は通常 |
| 2026-05-16 | 尼崎（13）は K だけ未登録：races に 12 行（B の値、`weather`・`canceled` は null）、entries 72 行、results・payouts 0 行 |

（場名・レース番号は偵察で確かめた値。W3 の implementer は実データと食い違えば実データに合わせてテストを書き、報告する）

## 3. 仮決めした解釈（brief から読めず、本体が決めた点）

1. **データ未登録の場：過去データの parse では「その場の行を作らず、警告を出して続ける」（仮決め）。当日運用（today）でどう扱うかは要判断に積む**（brief に無い表記。report の「要判断」「発見」と ROADMAP に明記する）
   - parse で飛ばす理由：ブロックの文言そのものが「この場のデータは（まだ）無い」と言っており、作れる値が無い。「その種別のファイルが無い日」（既存：その種別の行を作らない）と同じ扱いで、新しい値を作らない。過去日の LZH は取り直しても変わらない（全 LZH は 2026-12-09 の取得で、2026-07-30 津のような数か月前の日も未登録のまま）ので、エラーのままでは 64 日分の全場のデータが永久に書き出されず AC3 を満たせない
   - 過去データへの影響：B・K とも未登録の 63 場日はレースごと無いことになる（実際には開催があった可能性が高い。検証期間の 2024-10〜11 江戸川 14 日などを含む）。K だけ未登録の 2026-05-16 尼崎は「K の無いレース」（races の K の列 null・`canceled=None`、results なし）になり、train は `no_results` で除外
   - 当日運用への影響（**現挙動を W3 のテストで固定し、変えるかは要判断**）：`today --prepare`（`boatev/today.py:586-615`）は `run_parse(cfg, D−1, D)` を呼ぶ。(i) B(D) に未登録の場があると、その場は当日の特徴量に入らず prepare は終了 0（以前は B(D) の parse エラー → 当日の出走表が無く終了 1）。download は当日を毎回取り直す（`boatev/download.py:181`）ので、公式の B(D) が更新されていれば（sha が変われば）再実行の parse で入る。更新されていなければ再実行の parse は「飛ばし」になる。(ii) K(D−1) に未登録の場があると、その場の結果が欠けた K(D−1) が履歴に入り、「前日の成績 K がまだ無い」の警告も `missing_ranges` の警告も出ない（以前は K(D−1) の parse エラー → 前日の K 無しとして警告）。同じ日に prepare をやり直すと K(D−1) も取り直され、公式が更新されていればその回の parse で欠けが埋まる。翌日以降は D−1 は取り直されないので、更新されなければ欠けは残り続ける。(iii) K(D) に未登録の場がある日の `today --settle` は、その場の買い目を `no_results` の未精算として表示する（`boatev/betslog.py:64`、`boatev/today.py:1573`。気付ける）
   - **警告が出るのは、その日を parse して書き出した実行だけ**：`_process_day` は B・K の sha256 と `PARSE_VERSION` が一致する日を parse せずに飛ばす（`boatev/parse.py:323-329`）ので、同じ raw での再実行（同じ日の 2 回目の prepare）・翌日以降の prepare・`boatev parse` では警告の行も集計の場日の行も出ない。(i)(ii) の気付く手掛かりは、最初に書き出した回の「警告：データ未登録の場」の行（prepare の出力に出る）だけ
   - 要判断に書く選択肢：(1) 今のまま（最初に書き出した回の警告の行だけ）／(2) today の prepare が未登録の場を見たら終了 1 にする・強い警告を出す／(3) 未登録の場を parquet のメタデータに残し、飛ばしたときも（parse・prepare で）警告する、K の部分欠けを `missing_ranges` 相当で警告し続ける、など
   - 外れた場合（利用者が過去データも別の扱いを望む）：parse_b / parse_k の未登録ブロックの分岐を変えて `PARSE_VERSION` を上げ直す
2. **着 00 の表現**：`finish=None`・`status=None`・`status_code="00"`。理由：status の許容集合（None / K / F / L / S）を広げない。00 は「着順が付かなかった」なので finish は null。history は「status が K でない行＝走、finish null は 6」で 1 走に数える（brief「履歴特徴量には数えられる形」）。ST は実際にスタートした値なので平均 ST に入る。00 はレース不成立のレースにしか出ない（実データ 41/41）ので、それ以外の 00 は ParseError
3. **レース不成立 → `races.canceled=True`**（brief 承認済み）。results（F・00・S など）は残し、payouts は作らない。下流は中止と同じ（学習から除外・全券返還）。この決定は ROADMAP の s12 節に理由とセットで記録する
4. **特払いの組番**（brief 承認済み）：単勝＝1 着艇、複勝＝1・2 着艇の 2 行、2連複＝1・2 着の組（小さい艇番が先、既存の 2連複の表記と同じ）、2連単＝「1 着-2 着」。`payout_yen` は行の金額（全件 70）、`popularity=None`。1 着（複勝・2連単・2連複は 2 着も）が 1 艇に決まらなければ ParseError（実データに無い）。拡連複・3連単・3連複の特払いは ParseError（実データに無く、組番の導き方が決まっていない）
   - 偵察で分かった意味：2024-07-10 丸亀 1R（1 着 6 号艇）は 2連単・2連複が特払いで、複勝の行に 6 号艇が無い。特払いは「その勝式の的中者がいない」ときの払戻と読める。一般に特払いはその勝式の購入者全員への払戻なので、backtest の単勝（`backtest.resolve_win_payout_yen` は payouts の win 行の艇だけが当たり）では 1 着以外の艇に賭けた場合の払戻（実際は 70 円）が 0 円になる。影響は単勝特払いの 282 レース（全体の約 0.07%）。**parse の範囲では承認済みの方針のまま実装し、backtest・today 側の扱いは report の「要判断」に載せる**（このタスクでは backtest を変えない）
5. **単勝 不成立は受け入れない**（ParseError のまま）：全期間 0 件。受け入れると payouts に単勝の行が無くなり、backtest・today の精算が「外れ」と読む（本来は返還のはず）ので、出たら人が決める
6. **単勝の行に 2 艇以上**：1 着の艇の集合と一致し 2 艇以上（同着）のときだけ受ける。1 艇の行は今までどおり（1 着の艇との突き合わせは足さない：既存の表記の挙動を変えない）
7. **L で進入が空**：L0・L1 だけ進入の空を許し、そのとき ST は `L .` でなければならない（実データ 114/114）。進入がある L は従来どおり
8. **K で展示タイムあり**：展示タイムが数値なら保持（`exhibition_time` に値）。進入は空・ST は `K .` のまま必須。K 以外で展示タイムが `K .` は ParseError（従来どおり）
9. **要約表の帯は表示幅で決める**：トークンの開始位置を「その前の文字の表示幅の和（East Asian Width が W・F なら 2、他は 1）」で数え、既存の境界 24 / 41 / 57 で券種を決める。数値だけの行は従来と同じ位置になる（既存の挙動は変わらない）。`不成立` は 4 券種のどの帯でもよく、`特払い` は 2連単・2連複の帯だけ
10. **要約表と詳細の突き合わせ（新しい表記だけ）**：要約表に載ったレース（中止を除く）の帯ごとに、「要約表が `不成立` ⇔ 詳細のその券種が `不成立` の行またはレース不成立」「要約表が `特払い` ⇔ 詳細のその券種が `特払い` の行」が成り立たなければ ParseError。組番どうしの突き合わせは足さない（既存の挙動を変えない）。実データで食い違い 0 件
11. **データ未登録の場の判定**：ブロック内の空でない行がちょうど 2 行で、1 行目の空白を除いた文字列が `ボートレース` ＋ `VENUES[jcd]`、2 行目が既知の文言（B と K で別）と完全一致するときだけ。それ以外の要約表・番組表の無いブロックは従来どおり ParseError

## 4. 制約

- ADR（このPCは ClaudeVault を使わない。ROADMAP の決定）：s03 の列の決め（finish 1〜6、F/L/K/S は null・status に 1 文字目、`L .`・`K .` の st は null、同着は同じ券種に複数行、payouts の bet_type 7 種、combo は元の表記）を壊さない。s07 の `infer_grade` は触らない
- `parse.SCHEMAS` の列と型は変えない（値の新しい組み合わせだけ：status_code `"00"`、finish・status とも null の行、K の行の展示タイム、L の行の course null、results のある `canceled=True`）
- リポジトリ規約（CLAUDE.md）：公式データをリポジトリに入れない（実 LZH は `tests/fixtures/real/lzh/`＝git 管理外。合成フィクスチャは架空の選手名・値で作り、実データの行を写さない）。合成の `.TXT` を足すなら cp932・CRLF のバイト列で `tests/fixtures/parse/` に置く（`.gitattributes` の `-text` が効く場所）。テストはネットワークに出ない。pickle 不使用。パスは pathlib
- 実サンプルのテストは既存の `parsed` fixture（4 日）と別の module fixture にし、既存のテストの前提を変えない
- 既存の合成フィクスチャ `tests/fixtures/parse/K260115.TXT`・`B260115.TXT` は変えない（既存テストの件数が変わるため）。新しい表記は新しい合成フィクスチャか、テスト内での文字列の組み立てで作る

## 5. work-item

### W1 要約表と払戻（不成立・特払い・単勝の同着 1 行）

- 変更：`boatev/parse_k.py`（要約表のレース行の正規表現、帯の位置の数え方、要約表のトークンの記録、詳細の払戻行の `不成立`・`特払い`・単勝の複数艇、新しい表記の突き合わせ）、`tests/test_parse_k.py`、必要なら新しい合成フィクスチャ `tests/fixtures/parse/K270105.TXT`（cp932・CRLF、架空の値）
- 満たす：AC1（不成立・特払い）、仮決め 4・5・6・9・10
- テスト：§2 の W1 の 6 本
- 壊しうる既存挙動：要約表の帯の判定（数値だけの行で位置が変わらないこと＝既存の `test_summary_continuation_row`・`test_real_k_payouts_match_summary` が通ること）、`_COMBO_YEN` による残り文字の検査、既存の払戻行のエラー（`test_malformed_payout_raises`）
- 実装の注意：特払いの組番は結果行が出そろってから導く（レースの終わり＝`finish()` で導くか、払戻行の時点で 6 艇そろっていることを確かめる）。`不成立`・`特払い` の行の後は継続行を受けない（`last_bet=None`）。要約表の `不成立` だけの行（`NR 不成立 …`）を `_RACE_CANDIDATE` でレース詳細の見出しと取り違えない

### W2 結果行（着 L・K・00）とレース不成立

- 変更：`boatev/parse_k.py`（`_parse_result` の整合の規則、着 `00`、詳細の `レース不成立` の行、レースの終わりの検査、races の `canceled`）、`tests/test_parse_k.py`（同じ合成フィクスチャに追記してよい）
- 満たす：AC1（着 L/K・レース不成立）、仮決め 2・3・7・8
- テスト：§2 の W2 の 4 本
- 壊しうる既存挙動：`test_status_codes`・`test_unknown_finish_code_raises`・`test_canceled_race`・`test_canceled_whole_venue`（要約表の「中止」は従来どおり詳細ブロック無しの `canceled=True`）。`_STATUS_CODES` の既存の対応
- 前提：W1（レース不成立のレースの要約表は `NR 不成立×4`）

### W3 データ未登録の場・run_parse の表示・PARSE_VERSION・実サンプルのテスト

- 変更：`boatev/parse_b.py`（未登録ブロックを飛ばし `BResult.unpublished_venues` に入れる。「場にレースが無い」の検査は未登録ブロックには当てない）、`boatev/parse_k.py`（同じく `KResult.unpublished_venues`、「要約表が無い」の検査を当てない）、`boatev/parse.py`（`PARSE_VERSION = "3"`、`_DayResult` に未登録の場を持たせ `run_parse` が日の行の次に警告の行、最後に場日の数を表示）、`tests/test_parse_b.py`・`tests/test_parse_k.py`・`tests/test_parse.py`（既存の `"2"` 固定 3 か所の書き換えを含む）・`tests/test_parse_real.py`・`tests/test_today.py`（テストだけ。`boatev/today.py` は変えない）。実 LZH を `data/raw/{B,K}/<YYYYMM>/` から `tests/fixtures/real/lzh/` にコピー（§2 の表の 14 日 × B・K。git 管理外）
- 満たす：AC1（実サンプル）、AC2、仮決め 1・11
- テスト：§2 の W3 の 7 本＋`test_real_s12_*`
- 壊しうる既存挙動：`run_parse` の表示（既存の行の形は変えず、行を足すだけ）、`parse_b` の「場にレースが無い」「開催名が無い」のエラー（未登録ブロック以外は従来どおり）、`today --prepare`（`run_parse` を呼ぶ。未登録の場があると「その場を除いて終了 0」に変わる。仮決め 1 の当日運用への影響をテストで固定）
- 実装の注意：`_combine` は変えなくてよい（K だけ未登録の場は「K の無いレース」、B だけ未登録は「B に無い K のレース」の既存の経路）
- W2 の評価（`review-code-W2-1.md`、APPROVE）の軽微な所見から同時に入れる（`boatev/parse_k.py`・`tests/test_parse_k.py` の小さな変更）：(1) `test_race_status_violations_raise` に「`不成立`・`特払い` の行の後に `レース不成立`」のケースを足す（`parse_k.py` の `pays or specials` の `specials` 側）。(2) `レース不成立` の後の未知の行に出す文言を実態（払戻の行に限らない）に合わせる。(3) 「見出しの前の `レース不成立`」のケースに `match` を付け、どの検査で落ちるかを固定する

### V1 全期間 parse と差分（本体が実行。コードは変えない）

1. 実行前に `data/processed/{races,entries,results,payouts}/` を `data/backup/s12-before/processed/<table>/` にコピー（各 1,656 ファイル、合計 100 MB 程度。`data/` は git 管理外。消さずに残し、report に場所を書く）
2. `.venv/Scripts/python.exe -m boatev parse --config config.yaml`（範囲指定なし＝全期間）。出力を `data/backup/s12-parse.log` に保存。終了コード 0 とエラー 0 を確かめる。エラーが出たら分類し、同じ意味の系統なら implementer に追加対応させて W を足す（plan に追記）、意味の決めが要るなら要判断
3. 差分スクリプト（本体が書く。`.claude/loop/s12-parse-k-fix/diff_processed.py`、ruff を通す形）で、バックアップと新しい出力を 4 テーブル × 日で比べる：
   - 修正前に出力のあった 1,656 日：メタデータを除いた表（列・行・値・行順）が一致するか。期待は全日一致（これらの日には新しい表記が 1 つも無かった＝あれば当時エラーになっていた）。一致しない日があれば行単位の差分を出して原因を確かめる
   - 新しく書き出された 879 日：新しい表記に由来する行の数（レース不成立の races、着 00、L の course null、K の展示タイムあり、特払いの payouts、不成立で行の無い券種、単勝の同着、未登録の場）を数え、棚卸しの件数と照合
   - メタデータ：全日 `boatev.parse_version = "3"`
4. report に結果を貼る

## 6. スキーマ変更・マイグレーション・ロールバック

- スキーマ（列・型）の変更なし。`PARSE_VERSION` を上げると次の `boatev parse` で全日が書き直される（指紋の仕組み、s03）
- 下流の指紋：pageparse・features の出力は parse の K の指紋（K の sha256 と `PARSE_VERSION`）を持つので、既存の 10 日分の before_info・features は次の実行で古い扱いになり作り直される（このタスクでは実行しない）
- ロールバック：コミットを戻して `PARSE_VERSION` を `"4"` に上げ直して parse を再実行する（`"2"` に戻すと、新しい出力のある日の指紋が `"3"` なので書き直しはされるが、版の番号が前後するので上げる方が安全）。V1 のバックアップ（`data/backup/s12-before/`）で修正前の出力にも戻せる

## 7. やらないこと

- pageparse / features / train / backtest / today / 取得コマンドの実行
- backtest・today の特払いの扱いの変更（仮決め 4 の要判断）。`boatev/pagecheck.py` の `_check_odds` が単勝特払い（70 円）のレースを払戻とオッズの不一致に数えうる点（診断用。申し送り）
- today の prepare・settle が未登録の場を見たときの挙動の変更（仮決め 1 の要判断。現挙動をテストで固定するだけ）
- 単勝 不成立、拡連複・3連単・3連複の特払いへの対応（実データに無い）
- 要約表と詳細の組番・金額どうしの突き合わせ（新しい表記の券種の突き合わせだけ足す）
- `schedule.py`（取得側の B の読み）と today の `--race` の未登録の場への対応（取得は完了済み。未登録の場が当日の B にあるときの `--race` の挙動は確かめていない。申し送りに書く）
- `grade`・`NUM_BOOST_ROUND` など既存の申し送り
