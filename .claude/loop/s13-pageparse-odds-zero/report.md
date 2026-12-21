---
task: s13-pageparse-odds-zero
date: 2026-12-21〜22
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 dcdcda2）
---

# 完了報告 — s13-pageparse-odds-zero（単勝オッズ「0.0」の受け入れと pageparse 全期間の完走）

## プロンプト

`.claude/loop/s13-pageparse-odds-zero/brief.md` に基づき、`autonomous-dev-loop` スキルで、全期間 `boatev pageparse` がページ期間でほぼ毎日エラーになる件（単勝オッズの表示「0.0」を「1.0 未満」として ParseError）を、利用者承認済みの方針（0.0 の艇は odds_win の行を作らない・0.0 と results の突き合わせ・他の未対応表記の棚卸し・PAGEPARSE_VERSION "2"・実サンプルの fixture テスト）で直し、全期間をエラー 0 日で完走させる。features / train / backtest / today と取得コマンドは実行しない。テスト期間のオッズ値は覗かない。

## 要判断

1. **単勝オッズ「0.0」は欠場ではなく票数 0 だった。下流での扱いを決めてほしい**（承認済みの表現「行を作らない」で実装済み。plan 仮決め 1）
   - 全期間の突き合わせ（ページのある 892 日、オッズページ 136,984 枚）：0.0 の艇 **8,373 艇はすべて出走**（results の status なし＝着順あり 8,267・失格 S 84・フライング F 21・出遅れ L 1、**欠場 K は 0**）。欠場（status=K）の 1,576 艇はすべて「欠場」表記（`td.oddsPoint.is-miss`）で、K なのに数値のオッズがある艇は 0。**単勝特払い（70 円）の 68 レースはすべて 1 着艇が 0.0**（特払い＝的中者なし、と整合）。0.0 のあるレースは 7,534（1 艇 6,763・2 艇 711・3 艇 53・4 艇 6・5 艇 1。数値のオッズが 1 艇も無いレースは 0）＝オッズページの約 5.5%。期間別の 0.0 の艇：検証 3,441・テスト 3,490（件数だけ）・期間後 1,442
   - 今の挙動：0.0 の艇の行が無いレースは、段階 2（α・β）の推定と backtest で `incomplete_odds` としてレースごと除外される（落ちない・誤った EV は作らない）。除外は 1 号艇 1.0 倍のような本命の強いレースに偏る。spec「データ仕様」の注記「欠場艇は odds_win が無いことで判別する」（`docs/spec.md:84`）は成り立たなくなる（実装の欠場判別は results.status=K で、影響は pagecheck の (d) の数え方だけ）。pagecheck の (a) では単勝特払いの 68 レースと、1000 倍以上（小数切り捨て）の 1 着艇が「説明なし」に数えられうる（診断用、終了コードは不変）
   - 選択肢：(a) 今のまま除外（推奨：コード変更なし・保守的。valid のバックテストの対象は約 5.5% 減る）(b) 0.0 の艇を q=0（市場確率 0）として含める（odds_win の表現と train・backtest の変更、`PAGEPARSE_VERSION` の引き上げ＝全期間の再実行が要る）(c) 0.0 の艇を除いた艇だけで q を正規化して含める（同じく変更が要る）。spec:84 の文言を直すかも併せて
2. **today（T-5）で 0.0 の艇があったときの扱い**（今は「読めない」で終了 1・bets_log に記録しない。テストで固定。plan 仮決め 2）
   - 確定オッズで約 5.5% のレースに 0.0 があるので、締切 5 分前にはそれ以上ありうる。選択肢：(a) 今のまま（そのレースは判定できない）(b) 0.0 の艇は買い目の候補から外し、p は出走艇（欠場を除く）で計算して判定する（推奨：ペーパートレード前の別タスク。today の変更とテストが要る）
3. **Windows Defender の除外設定（ループ外・管理者権限）**：保存ページ（`data/raw/pages/`、約 27.8 万ファイル）の初回読み込みが Defender に律速され、全期間 pageparse は見込み 1〜2 時間に対して 7 時間 35 分かかった（判定のキャッシュは約 3 時間で切れる）。`PAGEPARSE_VERSION` を上げるたびに同じだけかかる。除外するかは利用者の判断（公式サイトから取得した HTML を検査対象から外すことになる）
4. **退避・ログの扱い**：書き直し前の page 期間 10 日分（version "1"）を `data/backup/s13-before/processed/` に、実行ログを `data/backup/s13-pageparse-*.log`・`.exit`（テスト期間のオッズの数字は伏せ字）に残した。不要になったら消してよい（このタスクでは消していない）

## 変更

plan は 2 系列の評価で承認：revision 1〜3 を 3 周（`review-plan-1.md` REVISE BLOCKER 1・MAJOR 1 → `review-plan-2.md` REVISE MAJOR 1 → `review-plan-3.md` APPROVE）、実装後に見つかった表記と Defender の測定で改訂した revision 4〜5 を 2 周（`review-plan-4.md` REVISE BLOCKER 1・MAJOR 2 → `review-plan-5.md` APPROVE）。W1 → W2 → W3 → W5 を直列で、各 work-item は implementer → 本体が検証ゲートを再実行 → code-reviewer。本体はプロダクトコードを書いていない（偵察・集計・伏せ字フィルタのスクリプトはリポジトリ外 `C:/Users/81901/AppData/Local/Temp/s13/`）。

- **W1 parse_pages：0.0・風向の空欄・スタート展示の空**（`boatev/parse_pages.py`・`tests/test_parse_pages.py`・`tests/test_today.py`。`review-code-W1-1.md` REVISE MAJOR 1 → `W1-2` APPROVE）
  - `parse_odds_page(..., *, accept_zero_votes=False)` と `OddsPage.zero_votes`：単勝の表示がちょうど `0.0` の艇は、True なら `zero_votes` に入れ（`odds`・`absent` に入れない）、False（today の T-5）なら従来どおり ParseError（文言「0.0（票数 0 の表示）」）。`0.0` 以外の 1.0 未満（`0.5`・`00.0`・`0.00` など）は True でもエラー。数値のオッズが 1 艇も無いのに 0.0 がある（全艇 0.0、0.0 と欠場だけ）はエラー
  - 風向の画像に `is-wind` で始まるクラスが 1 つも無く、風速も空のときだけ `wind_dir=None`（会場の向きは 1〜16 を検査）。R1 の指摘：最初の実装は `is-wind0`・`is-wind9999`・範囲外の `is-direction99` も空と同じ扱いで通していた
  - スタート展示の艇番が 0 個でも、展示タイムが 1 艇以上あれば全艇 `exhibition_course=None`。展示タイムも全艇空（中止レースのページの形）は従来どおりエラー
  - today.py は変えていない。T-5 の 0.0 は「読めない」で終了 1（テストで固定）
- **W2 pageparse：行を作らない・件数・版**（`boatev/pageparse.py`・`boatev/pagecheck.py`・`tests/test_pageparse.py`。`review-code-W2-1.md` APPROVE）
  - `_parse_page` は `accept_zero_votes=True` で呼び、odds_win の行は `op.odds` からだけ作る。戻り値に 0.0 の艇数を足し、日の行に `単勝 0.0（票数 0、行を作らない） N 艇`（N>0 のとき）、集計の行に `/ 単勝 0.0 の艇 N`
  - `PAGEPARSE_VERSION = "2"`。`absent_boats` の docstring に「行が無いのは欠場艇と単勝 0.0（票数 0）の艇。欠場の確実な判別は results.status=K」。pagecheck (d) の文言に「（単勝 0.0＝票数 0 を含む）」（数え方は不変）
- **W3 実サンプルの fixture テスト**（`tests/test_parse_pages_real.py`、実ページ 8 ファイルを `tests/fixtures/real/pages/`（git 管理外）へコピー。`review-code-W3-1.md` APPROVE）
  - `test_real_s13_zero_votes`（5 ページ：0.0 が 1 艇・4 艇・単勝特払いの 1 着艇・失格 S・欠場と同居）、`..._rejected_by_default`、`test_real_s13_wind_blank`、`test_real_s13_start_exhibition_blank`、`test_real_s13_canceled_beforeinfo_still_error`、`test_real_s13_pageparse_zero_votes`（実ページで `run_pageparse`）。このPCで skip されずに通過
- **全体差分 W1〜W3**（`review-code-all-1.md` APPROVE）：結合レベルの指摘なし（today・features・train・backtest・pagecheck・版のやり直しの経路を確認）
- **W5 parse_pages：1000 倍以上の整数表示・スタート展示の空きの行**（`boatev/parse_pages.py`・`tests/test_parse_pages.py`・`tests/test_parse_pages_real.py`、実ページ 1 ファイルを fixture へ。`review-code-W5-1.md` REVISE MAJOR 1 → `W5-2` APPROVE）
  - 単勝の表示が `^[1-9][0-9]{3,}$`（例 `<span class= is-fColor1>1035</span>`）なら float（非有限はエラー）。`35`・`0123`・`1,035`・`1035.25` はエラー。today の T-5 でも受ける
  - スタート展示の空きの行（`is-type` クラス無し・空白だけの span）は、艇番入りの行の後ろにまとまり、艇番入りが 1 つ以上・行が 6 個以下のときだけ読み飛ばす（並びに無い艇は `exhibition_course=None`）。R1 の指摘：最初の実装は全行が空き・7 行も通していた
  - `test_real_s13_four_digit_odds`（`odds/20241008/15_10.html`）
- **W6 天候「その他」「台風」・K 未登録で開催中止のページ**（`boatev/parse_pages.py`・`boatev/pageparse.py`・tests 3 ファイル、実ページ 1 ファイルを fixture へ。`review-code-W6-1.md` APPROVE）
  - `WEATHERS` に「その他」（`is-weather7`）「台風」（`is-weather5`）を足す（表示どおりの文字列。他の未知の天候はエラー）。実例はどちらも気象が空（`0:00現在`）の 1R
  - `day_canceled(raw: bytes)`：日付タブ（`ul.tab2_tabs` の `li.is-active2` がちょうど 1 つ）が「中止」で終わるとき True。復号できない・タブが無い・2 つ以上などは False で例外を出さない
  - pageparse：races の `canceled` が null（K 未登録）のレースのページが ParseError で、日付タブが「中止」なら、中止レースと同じく飛ばして「K 未登録・日付タブが中止のレースのページを飛ばした」と表示（直前情報なら k_proxy も作らない）。canceled が False・タブが中止でない・UTF-8 として読めない、はその日のエラーのまま
  - `test_real_s13_weather_typhoon`（`beforeinfo/20260921/10_01.html`）、pageparse の 4 件（飛ばす・タブが中止でない・canceled=False・読めないページ）
- **全体差分**：W1〜W3（`review-code-all-1.md`）、W1〜W5（`review-code-all-2.md`）、W1〜W6（`review-code-all-3.md`）すべて APPROVE
- **ROADMAP**：フェーズ表の pageparse の行、s04・s11・s12 節の古くなった記述への注記、「s13-pageparse-odds-zero で済んだこと・後続への申し送り」節、ループ外の項目（長期取得の次の手順、特払いの決定の記録、s13 の要判断）

## 検証

- **検証ゲート（最終）**：`ruff check .` exit 0、`ruff format --check .` exit 0（249 files）、`pytest` **1273 passed / 1 skipped**（開始時 1231 passed / 1 skipped。増えた 42 件は新規テスト。skip は既存の `tests/test_precheck.py:530`）。`tests/test_parse_pages_real.py::test_real_s13_*` 16 件はこのPCで skip されずに通過（実ページ 10 ファイルは `tests/fixtures/real/pages/`、git 管理外）
- **全期間 pageparse**（`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m boatev pageparse --config config.yaml --from <a> --to <b>` を範囲を重ねずに 4 本並行。出力は伏せ字フィルタ（テスト期間のオッズのエラー文の数字を `#` に）を通して `data/backup/s13-pageparse-<範囲>.log`、終了コードは `.exit`。2026-12-21 22:03:55〜2026-12-22 05:39:14）：

| 範囲 | exit | 対象 | 書き出し | エラーの日 | 中止レースのページ | 単勝 0.0 の艇 |
|---|---|---|---|---|---|---|
| r1 2020-01-01〜2024-12-31 | 0 | 1,827 | 1,827 | 0 | 567 | 1,680 |
| r2 2025-01-01〜2025-06-30 | 0 | 181 | 181 | 0 | 1,083 | 1,761 |
| r3 2025-07-01〜2026-02-28 | 1 | 243 | 242 | 1（2025-08-27 天候「その他」） | 733 | 2,214 |
| r4 2026-03-01〜2026-12-09 | 1 | 284 | 282 | 2（2026-05-16 尼崎 K 未登録・中止、2026-09-21 天候「台風」） | 819 | 2,701 |
| 再実行 2025-08-27（W6 後） | 0 | 1 | 1 | 0 | 6 | 10 |
| 再実行 2026-05-16（W6 後） | 0 | 1 | 1 | 0 | 24（K 未登録・日付タブが中止） | 3 |
| 再実行 2026-09-21（W6 後） | 0 | 1 | 1 | 0 | 68 | 4 |

- **出力の確認**：4 本のログに 2,535 日がちょうど 1 回ずつ出て（足りない日・重なり 0）、再実行を合わせた最後の状態は **2,535 日すべて「書き出し」**。`data/processed/odds_win/`・`before_info/` とも **2,535 ファイル（2020-01-01〜2026-12-09）で、メタデータの `boatev.pageparse_version` はすべて "2"**（値は読まずメタデータだけ）
- **0.0 の艇の日ごとの突き合わせ**：pageparse の日の行の「単勝 0.0 … N 艇」と、偵察スキャン（パーサーを通さない分類）の日ごとの 0.0 の艇数が、**2,535 日すべてで一致**（合計 8,373）
- **成功した日の中止の飛ばし**（仮決め 9・12 の照合）：4 本のログの「中止レースのページを飛ばした」行は「tab4_time が 0 個」1,645 件と「スタート展示の並びが不正: []」1,557 件の 2 種類だけで、W5・W6 で受けるようにした表記は無い → `--force` の再実行は不要。版は "2" のまま
- **before_info から数えた直前情報の表記**（A11。テスト期間は件数だけ）：page の行のレース 134,971。風向が空（`is-windN` 無し・風速も空）119 レース（検証 62・テスト 46・期間後 11）。スタート展示が丸ごと空（展示タイムあり）132 レース（すべて大村 2024-11-25〜30・2024-12-07〜11 の 11 開催日）。展示タイムがあるのに進入が空の艇（欠場でない）8 艇（うち 1 艇は空きの行の 2026-06-22 唐津 4R の 1 号艇、7 艇はスタート展示が 5 行しかない既存の形。例：2024-11-10 徳山 12R の 5 号艇は本番 5 コースで出走）
- **偵察スキャン**（全 892 日、`C:/Users/81901/AppData/Local/Temp/s13/out/` と `agg_final.txt`）：単勝の 1000 倍以上の整数表示 15 件（検証 9・テスト 4・期間後 2）、0.0 以外の 1.0 未満 0、締切時オッズでないページ 0、「欠場」表記なのに results が L の艇 2（例：2024-11-08 びわこ 7R の 1 号艇 L1。行は作られない）
- 実行していないもの：features / train / backtest / today / pagecheck、取得コマンド

## 発見

- **「0.0」は欠場ではなく票数 0**（承認時の前提の訂正）。ブリーフの例 `odds/20240701/09_09.html` の 2 号艇は出走して 3 着。欠場は s07 で確認済みの「欠場」表記。複勝の表にも `0.0-0.0` がある（pageparse は複勝を読まない）。ブリーフの数（2024-07-01 は 7 件）は 0.0 のあるページ 7 枚（艇は 9）と一致
- **計画外の表記 6 種類を、実物を見て狭く受けた**（それ以外は従来どおりエラー）：風向の画像が空（W1）、スタート展示が丸ごと空で展示タイムあり（W1）、単勝の 1000 倍以上の整数表示 `<span class= is-fColor1>1035</span>`（W5）、スタート展示の最後の空きの行（W5）、天候「その他」「台風」（W6）、K 未登録で日付タブが「中止」の場日（W6）。2026-05-16 尼崎は s12 で「K だけ未登録」だった場日で、ページの日付タブが「5月16日 中止」（17・18 日も中止）＝開催ごとの中止だった（s12 要判断 1 の材料）
- **Windows Defender が律速**：冷えたページの初回読み込みが全体で毎秒約 10〜12 ファイル（MsMpEng が CPU 約 2 コア分で頭打ち、並列を増やしても速くならない）。判定のキャッシュは約 3 時間で切れる。重い読み込みの間は pytest（import だけで 50 秒超）・Git Bash の find・ls -l も止まる。このため W4 の段取りを 2 回組み直した（plan revision 4〜5：別のスキャン → dry-run → 本番の 3 回読みをやめて本番を関門に、実行中：別の日を読むスキャンを止めて pageparse の後を追う追従型に替え、pageparse が 1.1 → 2.5 日/分）
- **伏せ字**：テスト期間のオッズの値は読んでいない。偵察・dry-run・pageparse のログはテスト期間のオッズのエラー文の数字を伏せた。例外：2026-05-16 尼崎のオッズページは日付タブの行だけを grep で見た（値は見ていない。plan revision 5 の「テスト期間のオッズページは伏せたエラー文だけで判断」からは外れる手順として記録）。テスト期間の直前情報ページ（「読まない」約束の対象外）は中身を見た。実ページの fixture はテスト期間外の日だけ
- **偵察スクリプトの注意**：スキャンは editable install のパーサーで直前情報を読んでいたので、W1 の後に走査した日は風向・スタート展示の空欄がエラーとして数えられていない。直前情報の表記の件数は before_info の出力から数え直した（上の検証）。オッズ側の分類はパーサーを通さないので影響なし
- **仮決めした解釈**（plan §3）：0.0 は行を作らない／today は 0.0 を受けない／全艇 0.0 はエラー（観測 0）／風向の空は風速も空のときだけ／スタート展示が丸ごと空は展示タイムがあるときだけ（中止レースのページは従来どおり飛ばす）／1000 倍以上は小数切り捨ての倍率／空きの行は艇番入りの後ろにまとまるときだけ／W6 の変更は成功した日の出力を変えないので版は "2" のまま（ログで照合）／天候「その他」「台風」は文字列のまま／K 未登録はページが「中止」と表示するときだけ飛ばす
- **評価の周回**：plan 評価 8 周（revision 1〜3：3 周 REVISE BLOCKER 1・MAJOR 1 → MAJOR 1 → APPROVE、revision 4〜5：2 周 BLOCKER 1・MAJOR 2 → APPROVE、revision 6〜7：2 周 MAJOR 1 → APPROVE、revision 8：1 周 APPROVE）。コード評価：W1 2 周（MAJOR：風速が空なら未知の画像番号も None で通す）、W2 1 周、W3 1 周、W5 2 周（MAJOR：空きの行の数・位置を問わない）、W6 1 周、全体差分 3 周、すべて APPROVE。BLOCKER・MAJOR の根拠はすべて本体がコード・実物で確かめ、事実どおりだった。implementer は sonnet（プロジェクト定義）、評価は opus。flag によるモデル切り替えは無し
- **2 周以上かかった失敗（Gotcha 候補）**：観測より広く受ける実装（W1・W5 で各 1 回 MAJOR）。Defender による読み込みの律速と段取りの組み直し
- **後続への申し送り**：`PAGEPARSE_VERSION` を "2" にしたので、既存の features（10 日分）は次の `boatev features` で作り直しになる。次は利用者の指示で features → train → valid のバックテスト。特払いの精算修正（2026-12-21 決定「単勝特払いレースは全艇 70 円」）は valid バックテスト前の別タスク（ROADMAP に決定として記録）
- **Vault**：このPCでは ClaudeVault を使わず `vault-notes.md` に下書き（ADR 0031・0032、Gotcha 2 件、session）。開発PC の Vault に転記する
