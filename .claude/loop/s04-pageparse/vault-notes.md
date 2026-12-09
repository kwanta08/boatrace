# Vault 記録の下書き（s04-pageparse、2026-12-09）

このPC（実行PC）の Vault には boatrace プロジェクトが無く、リポジトリ外への書き込みになるので、ここに下書きを置く（s02・s03 と同じ扱い）。開発PC の Vault `projects/boatrace/` に転記する（ADR 番号は s03 の 0006〜0008 の続き）。秘密情報・選手名・実 ID は含まない。

---

## ADR 0009 — 保存ページのパースは別サブコマンド `boatev pageparse` にし、`boatev parse` と分ける

- status: accepted / date: 2026-12-09 / task: s04-pageparse
- 文脈：spec のコマンド表は `boatev parse`（LZH を解凍・パース）だけで、実装順序 7 で「保存済み HTML → odds_win・before_info」を求める。ページは 1 年で約 10 万件、B・K とは別の取得経路（odds / beforeinfo）で、形違いのページ（precheck が保存したメンテナンス画面など）が混ざりうる
- 決定：`boatev pageparse [--from] [--to] [--force] [--check]`。出力は `data/processed/odds_win/`・`before_info/<YYYYMMDD>.parquet`（ADR 0006 と同じ置き方・同じ書き出し関数 `parse.write_tables`・`parse.tables_up_to_date` を共有）。指紋はその日の全ページの中身の sha256、parse の K の指紋（K の sha256 と PARSE_VERSION）、`PAGEPARSE_VERSION`。k_proxy は parse の出力（results・races）を読むので手順は parse → pageparse
- 却下した案：(a) `boatev parse` に統合（ページ 1 枚の形違いで B・K の出力まで止まる。指紋と終了コードが混ざる）(b) parse の中で 2 段目として回す（エラーの数え方と再開の単位が複雑になる。必要になれば cli で parse の後に pageparse を呼ぶだけで足せる）(c) ページ単位でエラーを飛ばして書く（次回は指紋が一致して黙って飛ばされ、欠けが見えなくなる）
- 覆す条件：利用者が 1 コマンドで全テーブルを作りたいとき（cli で連結する）、ページの件数が増えて指紋の計算が重くなったとき

## ADR 0010 — before_info はレースごとに 1 つの出典（page 優先、無ければ k_proxy）、気象の時点を weather_as_of に残す

- status: accepted / date: 2026-12-09
- 文脈：spec は before_info の source を `page` または `k_proxy` とし、キーは (race_id, boat)。過去の直前情報ページの気象は「(N−1)R時点」（N レースのページ）か「HH:MM現在」（1R のページ、当日の最後の更新）で、同じレースの K の気象とは時点が違う（4 項目とも一致は 5/22）。時点の合う K のレース（N−1 レース、1R は最終レース）とは 22/22 で一致する
- 決定：直前情報ページがあるレースは page、無くて K の results があるレースは k_proxy（展示タイム＝results.exhibition_time、気象＝races の K の値、展示進入・チルト・部品交換＝null）。両方の行は作らない（比較は `--check` がその場で k_proxy を計算）。ページの「水面気象情報」の後ろの文言を weather_as_of 列に残す（spec に無い列）。1R の page の気象を使うかはフェーズ 6 で決める
- 却下した案：(a) page と k_proxy の両方の行を持つ（キーが一意でなくなり、下流がどちらを使うか毎回決める必要がある）(b) 1R の page の気象を null にする（締切より後の値だが、どう扱うかは features の判断。元の値と時点を残す方が戻しやすい）(c) 気象の時点を捨てる（時点ルールの判断材料が消える）
- 覆す条件：フェーズ 6 で page と k_proxy の値を両方使う設計になったとき

## ADR 0011 — 欠場は「odds_win に行が無い」を補助にし、確実な判別は results.status=K。未知のページの形はその日のエラー（K で中止のレースのページだけ飛ばす）

- status: accepted / date: 2026-12-09
- 文脈：spec の注記は「欠場艇は entries に残し、odds_win が無いことで判別する」。保存ページ 44 件に欠場艇の実例が無く、オッズの欄の表記が分からない。ページ注記「レース開始後の返還欠場等によるオッズの変動は反映されません」と、F で返還された艇のオッズが残る実例から、締切後の欠場では数値が残る可能性がある
- 決定：オッズの欄が `欠場` なら行を作らない（`pageparse.absent_boats` が「行のあるレースで行の無い艇」を返す）。数値は 1.0 以上の `^\d+\.\d$` だけを受け、それ以外は ParseError でその日のエラー（ADR 0007 と同じ）。`--check` の (d) が results.status=K と突き合わせ、「K なのに odds_win に行がある」艇を数える。K で中止（races.canceled=True）のレースのページは ParseError でも飛ばして数える（行は作らない。中止は races.canceled で下流から分かる）。欠場のあるレースのページの取得は要判断
- 却下した案：(a) 数値でない欄は全部欠場として扱う（メンテナンス画面の一部や未知の表記を黙って欠場にしてしまう）(b) 中止レースのページも通常のエラー（中止のある日（10 日中 2 日）が丸ごと止まる）(c) 欠場の判別に results.status だけを使い odds_win の注記を捨てる（spec の注記に反する。当日運用では K が無い）
- 覆す条件：欠場の実ページで別の表記や数値が残ると分かったとき（パーサーに足して版を上げる、または spec の注記を利用者が直す）

---

## Gotcha — pyarrow の timestamp に tz="UTC" を付けると、Windows で読み戻し（to_pylist）が ArrowInvalid

- 症状：`pa.timestamp("s", tz="UTC")` の列を `to_pylist()` すると `ArrowInvalid: The zoneinfo module or pytz package must be installed.`。Asia/Tokyo も同じ
- 原因：Windows には OS のタイムゾーンデータベースが無く、`tzdata` パッケージも依存に無いので、zoneinfo が名前付きのタイムゾーンを引けない
- 対処：固定オフセット `tz="+09:00"`（日本は夏時間なし）か `"+00:00"` を使う。依存を足さずに往復できる
- 再発防止：新しい timestamp 列は固定オフセットで定義し、スキーマの往復テスト（書いて読んで `schema.equals`）を置く

## Gotcha — timestamp の単位 s は Parquet を往復すると ms に変わり、宣言スキーマと一致しない

- 症状：`timestamp[s, tz=+09:00]` で書いた列を `pq.read_table` すると `timestamp[ms, tz=+09:00]`。宣言スキーマの空表との `concat_tables` が ArrowInvalid、`schema.equals` が False
- 原因：Parquet の TIMESTAMP 論理型に秒の単位が無く、pyarrow が ms に変えて書く
- 対処：最初から ms（または us）で定義し、秒への切り捨ては値の側で行う（plan 評価で判明）

## Gotcha — 過去の直前情報ページの気象を同じレースの K と比べると 2〜4 割しか合わず、風向の換算が間違って見える

- 症状：直前情報ページの天候・風向・風速・波高を、同じ race_id の K（races）の気象と比べると 4 項目とも一致は 5/22、風向は 4 割前後
- 原因：ページの気象は表示された時点のもの。N レースのページは「(N−1)R時点」、1R のページは「HH:MM現在」（当日の最後の更新）。K の気象はそのレースの時点
- 対処：比べる相手を「時点の合う K のレース」（「NR時点」→ K の N レース、「現在」→ 同じ場・日の最終レース）にすると 22/22 で一致する（`pageparse --check` の (c1)）。同じレースとの比較（(c2)）は代用値のずれとして別に出し、換算式の判定には使わない
- 補足：風向の画像 `is-wind<W>` は会場の図（スタンドが下）に対する向きで、会場の図の向き `is-direction<D>` と合わせて 方位 = ((W−D)×22.5°+180°) mod 360（W=17 は無風）。観測した (W, D) は W−D がすべて偶数（8 方位）

---

## session 2026-12-09（実行PC）— s04-pageparse

- 目的：ROADMAP フェーズ 5（spec 実装順序 7）。保存済み HTML → odds_win・before_info（page / k_proxy）
- 結果：`boatev/parse_pages.py`・`boatev/pageparse.py`・`boatev/pagecheck.py`（新規）、`boatev/parse.py`（書き出しと指紋の比較を共有化、read_processed がページの 2 テーブルも読む）、`boatev/cli.py`（`pageparse`）。テスト 379 passed / 1 skipped → 456 passed / 4 skipped（skip 増は欠場の実ページの受け口 3 件）
- 実データ：pageparse 10 日・エラー 0、odds_win 132 行、before_info 8,778 行。`--check`：単勝オッズ×100 と払戻 21/22（残り 1 は F の返還）、展示タイム 132/132、時点の合う K との気象 22/22、同じレースの k_proxy との 4 項目一致 5/22、欠場の食い違い 0
- 評価：plan 2 周（R1 MAJOR 3：fetched_at の型、欠場の判別が自作の仮定だけ、同一レース比較では風向の式を判定できない → R2 APPROVE）。W1・W2・W3 とも R1 APPROVE、全体差分（fable）R1 APPROVE。評価後の小修正 4 回（RecursionError・非 ASCII 数字・URL と巨大な数字列の ValueError・inf のオッズ、--check の読み込み範囲）
- モデル：plan-reviewer fable 2 回、implementer sonnet 2（＋続き 1）・opus 1（＋続き 3）、code-reviewer opus 3・fable 1。昇格なし
- 決め：ADR 0009〜0011。Gotcha 3 件
