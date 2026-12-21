# review-code-all-1（code-reviewer、全体差分・結合レベル、2026-12-21）

対象：`git diff bd6bbee 252ae7402fd5abd188e3e61a440d3fb97c6d61b5 -- . ':!.claude'`（V1 と並行。`data/processed/` は読んでいない）

VERDICT: APPROVE

BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC1 4 種の表記と未登録の場 | `parse_k.py`（要約表、`_settle_specials`、`finish()`、`_parse_result`、未登録ブロック）、`parse_b.py`（`is_unpublished_block`） | 合成 `test_parse_k.py`・`test_parse_b.py`・`test_parse.py`、実サンプル `test_real_s12_*` 14 本 | 満たす |
| AC2 `PARSE_VERSION="3"` | `parse.py:39` | `test_parse_version_is_3`、既存 3 か所 | 満たす |
| AC3・AC4 | — | V1（対象外） | 対象外 |
| AC5 | — | 渡された時点で緑。parse・下流 9 ファイルを流して 422 passed・skip 0 | 満たす |
| 仮決め 1 の現挙動の固定 | `today.py` 無変更 | `test_prepare_with_unpublished_venues_pins_current_behavior` | 満たす |
| AC6 | 本体 | — | 対象外 |

## 指摘

なし。

## 結合で確かめたこと（合成 K を下流の関数に直接通した。レース不成立 F×5＋着 00、単勝特払い、L で進入なしの 3 レース）

- 3 レースとも `parse.SCHEMAS` の races・results・payouts で `pa.Table.from_pylist` を通る
- `history.add_day`：例外なし。着 00 は 1 走・着順 6。L の `course` null は history が読まない
- `train.label_rows`：レース不成立の 6 艇は `excluded["canceled"]`。特払い・L のレースは対象に残る
- `betslog.race_outcomes` → `_unsettled_reason` → `backtest.resolve_win_payout_yen`：レース不成立は「返還」（`no_winner` ではない）。単勝特払いは 1 着の艇が的中 70 円、他は 0 円（plan §3-4 の要判断のまま）。着 00 の行は `status=None` で `_ALLOWED_STATUSES` を通る
- `pageparse.k_proxy_rows`：L の展示は残る。K の展示を null にする扱いは既存テスト（`tests/test_pageparse.py:268`）で担保済み（brief §3 の確認を満たす）
- `features`：results の列は特徴量に入らない（`FORBIDDEN_INPUTS`）、窓に読む列に `course`・`canceled` は無い。前日の K の場がすべて未登録なら `history_view` は results のある日だけを数えるので、today の「前日の成績 K がまだ無い」の警告がそのまま出る
- `PARSE_VERSION` と下流の指紋：pageparse は `_kproxy_src` で `v=3` を照合、features は `_check_kproxy` と窓の各日のメタデータの sha で照合、today は parse の指紋を持たない。既存の before_info・features（10 日分）は次の実行で古い扱い（plan §6 と一致）
- `_DayResult` の追加フィールドは既定値あり。`unpublished_venues`・`is_unpublished_block` を使うのは `parse.py` だけ
- 範囲：plan §5 のファイルと `tests/test_schedule.py` の 3 行（W3 で範囲内と判定済み）だけ

## 確認できなかったこと・軽微な所見

- V1 は対象外
- history の場×艇番の 1 着率：レース不成立のレースは「6 走・1 着 0」として分母だけが増える（全期間 56 レース、影響はごく小さい）。意図どおりと判断。ROADMAP の s12 節に一言あるとよい（`history.py:144-186`）
- `boatev/betslog.py:628-631` のコメント「不成立の返還の表記は実データで未確認なので推測で精算しない」は、レース不成立が中止と同じ返還の経路に乗るようになったので実態とずれている（挙動は plan §3-3 どおり）
- ROADMAP 75 行目「K の欠場は展示と進入が null」も古い（AC6 で直す範囲）
- plan §7 の範囲外（today `--race`、`schedule.races_from_b_text` の `{"17": []}`、`pagecheck._check_odds` の単勝特払い）は見ていない
- 全スイートは流していない（9 ファイルだけ）

## 本体の対応（2026-12-21）

- history の 1 着率への影響と betslog のコメントのずれは ROADMAP の s12 節の申し送りに書く（コードは変えない：plan の範囲外、挙動は正しい）。ROADMAP 75 行目は s12 で注記する
