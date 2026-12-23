---
task: s21-paper-prep-today-smoke
status: approved
revision: 3
---

> 2026-12-23 revision 3：review-plan-2（APPROVE、指摘なし）。参考の残り（§2-1 末尾の 1,695 件の記述）を事実どおりに直した。設計は変えていない。

> 2026-12-23 revision 2：review-plan-1（REVISE、MAJOR 2）を反映。MAJOR-1：tab4_time の文言違いを ParseError に締めると、s04 の契約（plan:52「パーサーは final かどうかを返すだけ」）を固定した既存テスト 2 本（`test_parse_pages.py::test_odds_not_final`・`test_pageparse.py::test_odds_not_final_is_error`）が落ちる → 締め付けは維持し、2 本の書き換え先を §2-2 に明記、契約の変更を §5-2 と決定の記録に入れ、A2・A4 の担保を直した。MAJOR-2：W3（A6）の合格条件とスモークで別の形が出たときの分岐を §2-4・§3 に書いた。参考：1,695 件の扱いの記述を事実に直した（§1-1）。集計がテスト期間のページの markup を含むことを §1-1 に明記した。

# plan — today の実データスモーク（準備③）：締切前オッズページの実際の形に parse を合わせ、スモークを最後まで通す・spec 追記

## 1. 背景と偵察の結果（plan の前提）

- **brief（`brief.md`）の承認済みの方針（要約ではなく条件）**：
  1. spec（`docs/spec.md`）に today の単勝 0.0 扱いを 1 行追記する（s20 report.md の案文）。s20 要判断 3 件の決定（2026-12-23 利用者、3 件とも推奨どおり）を ROADMAP に記録する
  2. today 実データスモーク：開催中の場・レースで `boatev today --prepare` と `--race <場> <R>` を実際に実行し、締切前の実ページの形（tab4_time、発売直後の 0.0、欠場、気象の時点表記）がパーサーと合うか、B(D)・K(D−1) の公開時刻と取得可否、bets_log への記録と表示を確かめる。合わない表記は、小さい修正はこのタスク内で、大きいものは要判断。ページは 3 秒に 1 件以上、並列取得禁止。買い目が出ても投票しない
  3. スモークで作られた bets_log 等の実データは、ペーパートレード本番の記録と混ざらないよう扱いを明記する（消すか、スモーク分として区別できる形にする）
  4. コード変更があればテスト追加・ruff 緑・pytest 全通過（basetemp は boatev-pytest-base-s21）。記録類とあわせてコミット・push
  - やらないこと：ゲート 1 の再実行・判定記録（`reports/gate1_judgment.json`）の変更、テスト期間の再評価、ペーパートレード本番の開始、閾値・モデルの変更、main へのマージ、投票
- **受入基準（brief 原文）**：today が実データで最後まで動き、結果（買い目候補または見送り）が記録される／実ページの形・公開時刻の確認結果が report.md にある／spec 追記と決定記録が入っている

### 1-1. スモーク前半で分かったこと（2026-12-23 12:15〜12:24、実行PC、生ログは `logs/`）

- `today --prepare`：exit 0。B(12/23)・K(12/22) を取得・parse し、14 場 168 R の準備ができた。K の窓に 12/10〜12/21 の欠けがあり、警告と取り込みコマンドが出た → 案内どおり `download`・`parse` を実行して再 prepare（K 365 日）
- **`today --race 09 5`（締切 12:28、12:18 実行）が終了 1**：直前情報ページは読めた（気象は「水面気象情報　4R時点」＝ (N−1)R 時点で想定どおり）が、オッズページが `ParseError: tab4_time が 0 個（1 個のはず）`。記録はしていない（設計どおり）
  - 締切前の実ページ（`data/today/pages/odds/20261223/09_05_121852.html`、git 外）の該当部分：
    ```html
    <div class="tab4_refresh">
        <p class="tab4_refreshText">
            オッズ更新時間
            12:17
        </p>
        <p class="tab4_refresh_refreshBtn"><a href="/owpc/pc/race/oddstf?rno=5&amp;jcd=09&amp;hd=20261223" class="btn is-type1_2">更新<i class="is-refresh1"></i></a>
        </p>
    </div>
    ```
    `p.tab4_time` は 1 つも無い。単勝の表（`title7_mainLabel`「単勝オッズ」の後の table、`oddsPoint` のセル）は確定オッズのページと同じ形
  - このページの単勝は 1 号艇から 1.3・14.2・7.1・2.8・**0.0**・28.5（締切 11 分前の 12:17 更新で 5 号艇が票数 0）。s20 の 0.0 対応（候補外・p は出走艇・p\* は案 (D)）が実データで通る経路になる
  - 確定オッズのページ（長期取得で保存した 136,984 件、`data/raw/pages/odds/`）を数えた結果：`<p class="tab4_time">締切時オッズ` が 135,289 件、`tab4_time` の他の文言は 0 件、`tab4_refreshText` は 0 件（`logs/tab4-census.txt`）。残り 1,695 件は `tab4_time` を持たないページ（中止レース。parse_odds_page で「tab4_time が 0 個」の ParseError になり、pageparse.py:340-354 の中止の飛ばしで処理される。s13 plan:57 の 1,645 件と同じ種類）
  - この集計は保存済み全期間（テスト期間 2025-07〜2026-06 を含む）のページの `tab4_time`・`tab4_refreshText` の要素の文言だけを grep で数えたもの。オッズの値は見ていない。バックテスト・評価ではない（report に明記する）
- `today --race 20 12`（締切 22:50、展示前）：直前情報ページが `スタート展示の並びが不正: []` で終了 1（オッズは取りに行かない）。記録なし。展示前に実行すると止まる、は安全側なので今回は変えない（文言の改善は report の発見に書く）
- LZH の Last-Modified（JST 換算）：B(12/23) は 12/23 05:11、B(12/24) は 12/23 12:23 時点で 404、K(12/22) は 12/22 23:02、K(12/21) は 12/21 23:00、K(12/23) は 12/23 12:21 更新のプレースホルダ（「データは、この場の全レース終了後に登録されます」321 バイト）。B(12/21)・B(12/22) は当日の 15:59・13:47 にも更新されている

### 1-2. 現状のコード（確認済み）

- `boatev/parse_pages.py:217-290` `parse_odds_page(page, date, jcd, rno, *, accept_zero_votes=False, accept_all_zero_votes=False) -> OddsPage`：
  - `:232-235`：`tabs = _find(root, "p", "tab4_time")`、`len(tabs) != 1` なら `ParseError(f"tab4_time が {len(tabs)} 個（1 個のはず）")`、`final = _text(tabs[0]) == "締切時オッズ"`（「締切時オッズ」以外の文言は final=False）
  - `_text` は NFKC 正規化と前後の strip だけ（`:120-125`）。内部の改行・空白は残る
- `boatev/pageparse.py:270-271`：`if not op.final: raise ParseError("締切時オッズではない（final 以外の snapshot は扱わない）")`。長期の pageparse は締切前ページを拒否する
- `boatev/today.py:1338-1354`：`--race` はオッズページを `accept_zero_votes=True, accept_all_zero_votes=True` で読み、ParseError は「読めない」で終了 1・記録しない。`op.final` なら「締切時オッズ（締切後）。記録しない」で終了 1
- 締切前ページを合成しているテスト：`tests/today_helpers.py:300-320` `odds_page(..., final=False)` は `<p class="tab4_time">締切時オッズ</p>` を `<p class="tab4_time">11:30現在</p>` に置き換える。`tests/test_today_real.py:29,56-59` `_pre_close_odds` は `<p class="tab4_time">16:00現在</p>` に置き換える。**どちらも未観測の仮定で、実物と違う**
- tab4_time を参照するその他のテスト：`tests/test_parse_pages.py:78-79`（tab4_time を消すと ParseError、match="tab4_time"）、`tests/test_pageparse.py:401-404`（消すと出力に「tab4_time が 0 個」）、`tests/test_pageparse.py:453`（`UNREADABLE_ODDS`）

## 2. 設計

### 2-1. W1：`parse_odds_page` の締切前・締切後の判定

ページの「時点の表示」を次の 2 形だけ受け付け、それ以外は ParseError（推測しない）。

| 形 | `p.tab4_time` | `p.tab4_refreshText` | 結果 |
|---|---|---|---|
| 締切後（確定） | 1 個、文言「締切時オッズ」 | 0 個 | `final=True` |
| 締切前 | 0 個 | 1 個、文言が `^オッズ更新時間\s+\d{1,2}:\d{2}$`（`_text` 後） | `final=False` |
| それ以外 | — | — | ParseError |

- エラーの文言：
  - 両方 0 個：`tab4_time が 0 個（締切時オッズか締切前のオッズ更新時間が 1 個のはず）` — 既存テストの「tab4_time が 0 個」を含む
  - tab4_time が 2 個以上：`tab4_time が N 個（1 個のはず）`（従来どおり）
  - 両方ある：`tab4_time と tab4_refreshText が両方ある`
  - tab4_refreshText が 2 個以上：`tab4_refreshText が N 個（1 個のはず）`
  - tab4_time の文言が「締切時オッズ」以外：`tab4_time の表示が未知: {文言!r}`
  - tab4_refreshText の文言が形に合わない：`オッズ更新時間の表示が未知: {文言!r}`
- **変わる挙動（意図した締め付け）**：`tab4_time` があり文言が「締切時オッズ」以外のページは、従来の `final=False` から ParseError になる。根拠：実物の締切前ページは `tab4_time` を持たない。確定オッズのページ 135,289 件はすべて「締切時オッズ」で、他の文言は 0 件。未観測の表示を締切前として読み、T-5 として記録する方が危ない（today は ParseError なら記録しない）
- **長期の pageparse の出力は変わらない**（`PAGEPARSE_VERSION` は上げない）。根拠：新旧で結果が違うのは (a) tab4_time 0 個・refreshText 1 個、(b) 両方ある、(c) tab4_time の文言が「締切時オッズ」以外、の 3 つだけで、保存済み 136,984 件の集計では (a)(b)(c) とも 0 件。tab4_time が 0 個で refreshText も無い 1,695 件（中止レース）は、新旧どちらでも「tab4_time が 0 個」を含む ParseError になり、pageparse.py:340-354 の中止の飛ばしで処理される（ログの文言だけ変わる）
- 更新時刻（12:17）は `OddsPage` に足さない（記録・表示は変えない。最小の修正）
- `today.py`・`pageparse.py` は変えない

### 2-2. W1：テストの締切前ページを実物の形にする

- `tests/today_helpers.py` の `odds_page(final=False)` と `tests/test_today_real.py` の `_pre_close_odds` を、`<p class="tab4_time">締切時オッズ</p>` を実物の形 `<div class="tab4_refresh"><p class="tab4_refreshText">\n オッズ更新時間\n 11:30\n </p></div>`（改行・空白を含む）に置き換えるように直す。共通の置換文字列はテストのヘルパーに 1 か所だけ置く（`today_helpers.PRE_CLOSE_MARK` など）
- 合成フィクスチャ `tests/fixtures/pages/odds.html` は変えない（締切後の形のまま）
- **既存テストの書き換え（締め付けで落ちる 2 本。期待を弱めない）**：
  - `tests/test_parse_pages.py::test_odds_not_final`（:73-79）：前半の「`締切時オッズ` → `オッズ締切前` で `final is False`」は新しい契約と逆になるので、(i) 実物の形の締切前ページで `final is False` を確かめる形に変え、(ii) 「`オッズ締切前`」の tab4_time は A3 の parametrize（`test_odds_time_marker_errors`）の 1 ケースとして ParseError を確かめる。後半（tab4_time を消すと ParseError、match="tab4_time"）はそのまま
  - `tests/test_pageparse.py::test_odds_not_final_is_error`（:220-226）：置き換え後のページを「実物の形の締切前ページ」（`<p class="tab4_time">締切時オッズ</p>` を refreshText の形に置換）にし、従来どおり終了 1・出力に「締切時オッズではない」・odds_win が書かれないことを確かめる。A4 の新テスト `test_pre_close_page_is_rejected` はこれに統合する（新規に別テストは作らない）
  - その他の tab4_time 関連（`test_pageparse.py:401-404`・`:420`・`:431`・`:453`）は、新しい文言にも「tab4_time が 0 個」が含まれるか、どの ParseError でも中止の飛ばしが効くので無変更で通る見込み。通らなければ期待を弱めずに理由を報告する

### 2-3. W2（本体、文書のみ）

- `docs/spec.md` 段階 2 の箇条（「欠場艇は除いて残りの艇で正規化し直す」の次）に s20 report.md の案文をそのまま 1 行足す：
  > - 当日（締切前）に単勝の表示が0.0（票数0）の艇は、pの正規化には含めるが、qは作らず買い目の対象にしない。p\*はオッズのある艇の中では上の式で配分し、0.0の艇のpの合計Zを除いた(1−Z)倍にする。0.0の艇のp\*はpのまま（2026-12-22 決定、s20）
- ROADMAP：s20 要判断 3 件の決定（2026-12-23 利用者、①案 (D) のまま ②0.0 のあるレースの併記は評価時の別タスク ③spec に 1 行）を s20 節に記録。s21 節を足し、フェーズ表 11・ループ外のペーパートレード行を更新
- `report.md`・`vault-notes.md`

### 2-4. W3（本体、運用。W1 のコミット前・後どちらでもよいが W1 の緑の後）

1. 締切 10〜5 分前のレースで `boatev today --race <場> <R>` を直列に複数回（目安 6〜10 レース、場を変える）。1 回の実行は page ロックの中でロック直後・最後の応答の後に 3 秒待つ実装（s11）なので、直列に続けても 3 秒に 1 件以上が保たれる。並列に起動しない
2. 結果が「買い」でも投票しない。`--record <場> <R> 0`（買わなかった）を 1 回だけ実行して記録の口を確かめる
3. `boatev today --status` で当月の予算・当日の損益の表示を確かめる
4. bets_log・odds_t5 を読み、行（買い／見送り、candidate_boat、0.0 艇があればその扱い）を確かめる
5. 0.0 の艇・欠場艇が出たレースがあれば表の表示を確かめる（出なければ report に「未観測」と書く）
- **A6 の合格条件**：(i) `--race` が終了 0 のレースが 1 件以上ある (ii) そのレースの bets_log に 1 行（decision が買いか見送り、見送りなら理由。上限の見送りなら candidate_boat）があり、odds_t5 に数値のオッズのある艇の行がある（0.0 の艇・欠場艇の行は無い） (iii) 表示（表・判定・予算の行）が s11・s19・s20 の設計どおり。(i)〜(iii) の実際の値（race_id・decision・理由・candidate_boat・odds_t5 の行数・0.0 の艇）を report に転記する。退避（手順 6）の前に読み、生ログを `logs/` に残す
- **スモークで再び ParseError・想定外が出たときの分岐**：
  - 締切前ページの時点の表示に別の文言・形が出た（例：時刻の無い「オッズ更新時間」）→ 小さい修正（受け付ける形の追加）として W1 に戻り、実ページをサンプルにしてテストを足してから続ける。ただし締切前か締切後かを文言から一意に決められない形なら、受け付けずに要判断に積む
  - 直前情報ページ・単勝の表の形違い、today の判定・記録の不具合 → 原因が 1 関数の小さい修正ならこのタスクで直す（W1 と同じ手順：テスト → 評価）。設計の変更が要るものは要判断に積む
  - いずれの場合も、終了 0 のレースが 1 件も得られなければ A6 は未達として報告する（期待を下げない）
6. **スモーク分の退避**：スモークの最後に `data/today/` を丸ごと `data/smoke/s21-20261223/today/` に移す（消さない。`data/` は git 外）。今月の bets_log にスモークの行が残ると、ペーパートレード開始後の月予算・日次損切りの集計に入るため。移した後 `data/today/` は無い状態（次の `--prepare` で作られる）。report.md と ROADMAP に置き場所と理由を書く
7. 終了時に保護ファイル（models/・reports/gate1_judgment.json・config.yaml）の sha256 が開始時と同じことを確かめる

## 3. 受入基準と受入テスト

| # | 受入基準 | 担保 |
|---|---|---|
| A1 | 締切前の実ページの形（tab4_time 無し・tab4_refreshText「オッズ更新時間 HH:MM」）を `final=False` で読み、単勝 6 艇を読む | `tests/test_parse_pages.py::test_odds_pre_close_refresh_text`（合成：odds.html の tab4_time を実物の形に置換）・`tests/test_parse_pages.py::test_odds_pre_close_real_sample`（実ページ `tests/fixtures/real/pages/odds_pre_close/20261223/09_05.html`、無ければ skip。オッズの値は実ページの 6 艇の値と一致を見る） |
| A2 | 締切後（tab4_time「締切時オッズ」）は従来どおり `final=True` | 既存の `test_parse_pages.py` の確定ページのテスト（`ODDS` を読んで `final is True` を見るもの。無変更で通る）。`test_odds_not_final` は §2-2 のとおり書き換える |
| A3 | 形が違うページは ParseError（両方 0 個・両方ある・refreshText 2 個・refreshText の文言が違う（例「オッズ更新時間」だけ、「発売前」）・tab4_time の文言が違う（例「11:30現在」「オッズ締切前」）・tab4_time 2 個） | `tests/test_parse_pages.py` に parametrize で 1 本（`test_odds_time_marker_errors`。旧 `test_odds_not_final` の「オッズ締切前」を含む） |
| A4 | 長期の pageparse は締切前ページ（実物の形）を従来どおり拒否する（終了 1・「締切時オッズではない」・odds_win を書かない）、確定ページの出力は不変 | `tests/test_pageparse.py::test_odds_not_final_is_error`（§2-2 のとおり実物の形の締切前ページに書き換え）＋その他の既存 pageparse テスト（無変更で通る見込み、§2-2） |
| A5 | today の `--race` の合成の通し（買い・見送り・0.0・欠場）が、実物の形の締切前ページで通る | 既存の `tests/test_today*.py`（`today_helpers.odds_page(final=False)` の変更後に全部通る）。`odds_page(final=True)` で「締切時オッズ」の終了 1 も既存テストで担保 |
| A6 | today が実データで最後まで動き、結果（買い目候補または見送り）が bets_log に記録される | W3 のスモーク。合格条件は §2-4 の (i)〜(iii)。実際の値を report.md に転記、生ログ `logs/` |
| A7 | 実ページの形・公開時刻の確認結果が report.md にある | report.md（W3 後に本体が書く） |
| A8 | spec 追記と決定記録 | `docs/spec.md` の差分 1 行、ROADMAP の s20 節・s21 節 |
| A9 | 検証ゲート | ruff check・ruff format --check・pytest 全通過（basetemp boatev-pytest-base-s21） |

## 4. work-item

### W1 parse_odds_page を締切前の実ページに合わせる（implementer）
- 変更：`boatev/parse_pages.py`（parse_odds_page の時点の表示の判定のみ）、`tests/test_parse_pages.py`（新規 3 本＋`test_odds_not_final` の書き換え）、`tests/test_pageparse.py`（`test_odds_not_final_is_error` の書き換え）、`tests/today_helpers.py`、`tests/test_today_real.py`
- 実サンプル：本体が `data/today/pages/odds/20261223/09_05_121852.html` を `tests/fixtures/real/pages/odds_pre_close/20261223/09_05.html` にコピーして渡す（git 外）
- 満たす受入基準：A1〜A5、A9
- 壊しうる既存挙動：pageparse（tab4_time の数・文言の扱い。§2-1 の根拠で出力不変。中止レースのページのログの文言だけ変わる）、s04 の契約（tab4_time の文言違いは final=False → ParseError、§5-2）、today の合成テスト（締切前ページの形が変わる）、`test_today_real.py`（実サンプル E2E。このPCでは実サンプルがあれば走る）

### W2 spec 追記・決定記録（本体、文書のみ）
- 変更：`docs/spec.md`（1 行）、`.claude/loop/ROADMAP.md`
- 満たす受入基準：A8

### W3 実データスモーク後半とスモーク分の退避（本体、運用）
- §2-4 の手順。コードは変えない。満たす受入基準：A6・A7

## 5. 仮決めした解釈

1. **締切前ページの判定を「tab4_time 0 個＋refreshText 1 個」にする**：実物 1 件（09 5R、締切 10 分前）と、確定ページ 135,289 件に refreshText が無いことからの帰納。発売直後や締切 1 分前などで別の文言が出る可能性は未観測。出たら ParseError で記録しない（安全側）→ スモーク後半で複数レース・複数の時刻で確かめる
2. **tab4_time の未知の文言を ParseError に締める（s04 の契約の変更）**：s04 plan:52 は「パーサーは final かどうかを返すだけにして、today からも使える形にする」とし、`test_odds_not_final` は「締切時オッズ以外の表示は final=False で返す（ParseError にするかは呼び出し側）」と固定していた。これは締切前ページが tab4_time の文言違いで来るという未観測の仮定の上の契約で、実物は tab4_time を持たない。締めても pageparse の結果は変わらない（文言違いは従来も pageparse.py:270 で「締切時オッズではない」のエラー。変わるのはエラーの文言だけ）。today では、未観測の表示を締切前として記録しなくなる（安全側）。外れた場合（確定ページに別の文言があった）は、その日の pageparse がエラーになり気付ける（出力は黙って変わらない）。決定として report・ROADMAP・vault-notes に残す
3. **スモーク分は消さずに `data/smoke/s21-20261223/today/` に移す**：brief 方針 3 の「区別できる形」。ペーパートレードの開始日は未定なので、今日の `prepared` も一緒に移す（必要なら次の `--prepare` で作り直せる）
4. **展示前のレースの直前情報ページのエラー文言は変えない**：today は締切 10 分より前に警告を出したうえで終了 1・記録なし。安全側で、利用者の手順（締切 10〜5 分前）では起きない

## 6. 制約

- CLAUDE.md：取得は並列化しない、ページは 3 秒に 1 件以上（コードで強制済み、`today._race_locked`）。テストはネットワークに出ない。実データのサンプルは `tests/fixtures/real/`（git 外、無ければ skip）。合成フィクスチャはコミット可
- 投票しない。閾値・モデル・`config.yaml`・`reports/gate1_judgment.json` は変えない（sha256 で確かめる）
- 既存の決定：s20 の 0.0 の扱い（案 (D)）、s19 の候補記録、s11 の today の流れは変えない

## 7. スキーマ変更

なし（OddsPage・bets_log・odds_t5 の列は変えない。`PAGEPARSE_VERSION` も変えない）

## 8. やらないこと

- `OddsPage` への更新時刻の追加、today の表示の変更
- 展示前の直前情報ページのエラー文言の改善
- K(D) のプレースホルダを prepare が取得・parse して出る「データ未登録の場」警告の抑止（毎朝出る。report の発見に書く）
- B(D) が当日中に更新されても prepare の凍結を作り直さない現状の変更（report の発見に書く）
- ゲート 1・テスト期間・閾値・モデル・投票・main へのマージ
