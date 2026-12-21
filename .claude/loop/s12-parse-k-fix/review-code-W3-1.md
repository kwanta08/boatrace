# review-code-W3-1（code-reviewer、2026-12-21）

対象：W3 `git diff 2d7bd10eccefb54306dd793ddf8b8ca3ec62f42a 252ae7402fd5abd188e3e61a440d3fb97c6d61b5 -- . ':!.claude'`。git 管理外で `tests/fixtures/real/lzh/` に実 LZH 28 本

VERDICT: APPROVE

BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| 仮決め 11（B の未登録ブロックは飛ばして `BResult.unpublished_venues`、それ以外は ParseError） | `parse_b.py:174-181`（`is_unpublished_block`）・`:269-272` | `test_unpublished_venue_b`（全場未登録で 0 行を含む）、`test_unpublished_venue_b_violations_raise`（5 ケース） | 満たす |
| 仮決め 11（K も同じ） | `parse_k.py:61・96-97・213-216` | `test_unpublished_venue_k`、`test_unpublished_venue_k_violations_raise`（4 ケース） | 満たす |
| 仮決め 1（run_parse の警告の行・場日の数、K だけ未登録の場の races・entries、2 回目は飛ばしで警告なし） | `parse.py:315-316・347-352・458・480-486・493-494` | `test_run_parse_reports_unpublished_venues`（3 日、4 場日、2 回目まで） | 満たす |
| AC2（`PARSE_VERSION = "3"`、既存の `"2"` 固定 3 か所） | `parse.py:39` | `test_parse_version_is_3` ほか 2 本 | 満たす |
| 仮決め 1（today の現挙動の固定） | `today.py` は無変更 | `test_prepare_with_unpublished_venues_pins_current_behavior` | 満たす |
| AC1（実サンプル 14 日） | W1〜W3 | `test_real_s12_*` 14 本（`parsed_s12` で `run_parse == 0`） | 満たす（値は plan の表と一致） |
| W2 の軽微な所見 3 点 | `parse_k.py:480` の文言 | 違反 2 ケース追加、見出し前に `match="要約表の行の形"` | 満たす |

## 実データと変異テストで確かめたこと

- 全期間 `data/raw/{B,K}/*/*.TXT`（各 2,535）を現在の `parse_b`・`parse_k` で直接読み、ParseError 0。未登録の場は B 63・K 64（両方 63、K だけ 2026-05-16 尼崎、B だけ 0）
- 変異：`parse_k.py:466` の `if pays or specials:` を `if pays:` にすると新しい 2 ケースが落ちる（所見 3 はテストで押さえられている）
- 関係するテスト 47 件通過、`test_real_s12_*` は skip されずに走る。`unpublished_venues`・`is_unpublished_block` の利用は `parse.py` だけ。`"2"` 固定は残っていない

## 指摘

なし。

## 計画外の変更（`tests/test_schedule.py:88-90`）の判定

- 範囲：MAJOR にしない。plan §5 の指示どおりに実 LZH を置けば、`b*.lzh` をすべて読むこのテストは必ず影響を受ける。変更はテスト 3 行だけで `schedule.py` は無変更。「未登録の場はレース 0 件」は実データの事実
- 代替案：(a) 別ディレクトリに置くのは plan とずれ、`_need`・`REAL` も変える必要があり得るものが無い。(b) 今の確認は「ファイルのどこかに文言がある」で弱い。`parse_b(...).unpublished_venues` に jcd があることを確かめる方が厳密（任意）
- 未登録の場があると `races_from_b_text` は `{"17": []}` を返す。当日の `--race` などの扱いは plan §7 で申し送り

## 確認できなかったこと

- 全スイートは流していない（W3 に関係する 47 件だけ）
- B だけ未登録で K に結果がある場は実データ 0 件、合成テストも無い（`_combine` の既存経路をコードで確認しただけ）
- today の `--race`・`--settle`、schedule・precheck の未登録の場の扱いは未確認（plan §7）
