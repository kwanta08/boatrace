# Vault 記録の下書き（s21-paper-prep-today-smoke、2026-12-23）

このPC（実行PC、DESKTOP-76T1CQK）の Vault には `projects/` が無い。リポジトリ外への変更を避けるため、下書きをここに置く（s02〜s20 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する。

- ADR 番号は、s20 の 0041 の続きを仮に振った。転記するときに Vault 側の最新番号を確かめて振り直す
- 秘密情報・選手名・実 ID は含めていない

---

## ADR 0042 — 単勝オッズページの時点の表示は「締切後＝tab4_time『締切時オッズ』／締切前＝tab4_refreshText『オッズ更新時間 HH:MM』」の 2 形だけを受け、それ以外は ParseError にする

- status: accepted
- date: 2026-12-23
- task: s21-paper-prep-today-smoke
- supersedes: s04 plan:52 の契約（「パーサーは final かどうかを返すだけ。締切時オッズ以外の表示は final=False」）の一部
- 文脈：
  - s04 は締切前のページを見ずに「`p.tab4_time` の文言が『締切時オッズ』以外なら締切前」と仮定し、テスト（`today_helpers.odds_page(final=False)`・`test_today_real._pre_close_odds`）も `<p class="tab4_time">11:30現在</p>` で合成していた
  - 2026-12-23 の実データスモークで、締切前の実ページは `p.tab4_time` を持たず、`<div class="tab4_refresh"><p class="tab4_refreshText">オッズ更新時間 12:17</p>` を持つと分かった。today `--race` は「tab4_time が 0 個」で全レース終了 1（記録なし）だった
  - 長期取得の確定ページ 136,984 件：`tab4_time`「締切時オッズ」135,289 件、他の文言 0、`tab4_refreshText` 0、残り 1,695 件は中止レース
- 決定：
  - `parse_pages._odds_is_final`：tab4_time 1 個・「締切時オッズ」・refreshText 0 個 → final=True。tab4_time 0 個・refreshText 1 個・`^オッズ更新時間\s+\d{1,2}:\d{2}$` → final=False。両方ある・どちらも無い・2 個以上・文言違いは ParseError
  - `OddsPage`・today・pageparse・`PAGEPARSE_VERSION` は変えない（確定ページの結果は集計で不変。中止レースのログの文言だけ変わる）
- 却下した案：
  - tab4_time の文言違いを従来どおり final=False で通す（締めない）：未観測の表示を締切前として T-5 に記録してしまう。pageparse では従来も「締切時オッズではない」でエラーなので、締めても長期側の結果は変わらない
  - refreshText の有無だけで判定し文言は見ない：時刻の無い表示（発売前など）を締切前として読む恐れ
  - 更新時刻を `OddsPage` に足して記録・表示する：今回の目的（実ページを読めること）を超える。必要になれば足す
- 覆す条件：
  - 締切前・締切後で別の表示（例：時刻の無い「オッズ更新時間」、締切直前の別文言）が実データで出たら、実ページをサンプルにして受ける形を足す
  - オッズの鮮度（更新時刻）を判定や記録に使うと決めたら、`OddsPage` に更新時刻を足す

## Gotcha — today --race が実データで毎回「tab4_time が 0 個」で終了 1 になる（合成テストは全部緑）

- 症状：`boatev today --race <場> <R>` を締切前に実行すると、直前情報は読めるがオッズページで `ParseError: tab4_time が 0 個（1 個のはず）` になり、記録せず終了 1。合成のテスト・実サンプル E2E（確定ページの文字を置換したもの）はすべて緑
- 再現条件：締切前（発売中）の単勝オッズページ（`/owpc/pc/race/oddstf`）。2026-12-23 12:18、津 5R
- 原因：締切前ページの形を見ないまま「tab4_time の文言違い」と仮定し、テストの締切前ページも確定ページの文字の置換で作っていた。実物は tab4_time が無く tab4_refreshText（オッズ更新時間）を持つ
- 対処：実物の形を受ける（ADR 0042）。テストの締切前ページは実物の形（`today_helpers.PRE_CLOSE_MARK`）で合成し、実ページを `tests/fixtures/real/pages/odds_pre_close/` に置いて照合する
- 次回最初に見る場所：`boatev/parse_pages.py` の `_odds_is_final`、保存ページ `data/today/pages/odds/<日>/`（today は読めなかったページも保存する）
- 教訓：開発PCからページに触れない制約の下では、締切前の形は実行PCで最初の 1 件を取るまで未観測。未観測の形をテストで合成するときは「仮定」と明記し、実物を最初に取る段取りを先に置く

## session — 2026-12-23 s21-paper-prep-today-smoke（実行PC）

- 目的：ペーパートレード準備③。today を実データで最後まで動かし、締切前の実ページの形と B(D)・K(D−1) の公開時刻を確かめる。s20 要判断 3 件の決定（2026-12-23 利用者、推奨どおり）を記録し、spec に today の 0.0 の扱いを 1 行足す
- 結果：
  - スモーク 1 件目（津 5R）で、締切前のオッズページに `tab4_time` が無く「tab4_time が 0 個」で終了 1 → `boatev/parse_pages.py` の `_odds_is_final` で実物の形を受けた（ADR 0042・Gotcha）
  - 実データで `--prepare`・`--race`（29 回、終了 0 が 25）・`--record`・`--status` が動き、bets_log 15 行（買い 5・見送り 10）・odds_t5 69 行を記録。投票はしていない
  - 締切 9〜2 分前の単勝は 26 ページ中 16 に 0.0 の艇（確定では 6.7%）、同じレースで大きく動く。今日の買いは薄いオッズから出ている → 要判断
  - 締切 9 分前に展示がまだの場があり、直前情報が読めず終了 1 → 要判断
  - 公開時刻：B(D) 当日 05:11、K(D−1) 前日 23:00 前後。K(D) は日中プレースホルダ。B(D) は当日中にも更新される
  - スモークの記録は `data/smoke/s21-20261223/today/` に退避（消していない）
  - pytest 1,330 → 1,341 passed / 1 skipped、ruff 2 本 exit 0。モデル・閾値・`config.yaml`・`reports/gate1_judgment.json` は不変（sha256 一致）
- 要判断：締切前の単勝オッズの薄さ（推奨：手順を変えずに始め、settle の T-5 − 確定で測る）、展示前の場（推奨：手順の読み替え＋文言の改善は別タスク）
- ループの実績：
  - plan 評価 2 周。R1 は MAJOR 2：(1) tab4_time の文言違いを ParseError に締めると、s04 の契約を固定した既存テスト 2 本が落ちるのに「無変更で通る」と書いていた (2) スモーク（運用の work-item）の合格条件と、別の形が出たときの分岐が無かった。直して R2 で APPROVE
  - W1 のコード評価 1 周 APPROVE（指摘なし。集計の根拠の記録を補った）、全体差分 1 周 APPROVE（ROADMAP の未記入の箇所を補った）
  - スモークはコードの評価と並行して実行した（W1 の緑を本体が確かめた後）。運用の work-item は「合格条件」「想定外が出たときの分岐」を plan に書くと評価が通りやすい
