# review-plan-3（plan-reviewer、2026-12-21）

VERDICT: APPROVE

BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| AC1 | W1・W2・W3 | 合成 W1 6 本・W2 4 本・W3 7 本（pin テストを含む）、実サンプル `test_real_s12_*` 14 日 | 対応あり |
| AC2 | W3 | `test_parse_version_is_3`＋`tests/test_parse.py:530・537・541` の書き換え | 対応あり |
| AC3 | V1 | ログの最終行と終了コード | 対応あり |
| AC4 | V1 | `diff_processed.py` | 対応あり |
| AC5 | 全部 | 再実行 | 対応あり |
| AC6 | 最後 | — | 対応あり |

## 指摘

なし。revision 3 の変更箇所はすべてコードと照合して事実どおり（`parse.py:328-329`・`:461-463` の飛ばし、`download.py:181` の取り直し、`today.py:1573` と `betslog.py:616-621・645-646` の settle、`tests/test_today.py:89-92` の `no_download`、`parse_k.py:280-286` の日付の検査と `K260115.TXT` の日付行、`features.py:659-660` の `k_days`）。

## 確認できなかったこと

- (ii) の補足：同じ日に prepare をやり直すと K(D−1) も取り直される（`refetch_from = today - 1`）。公式が更新されていればその回の parse で前日の欠けが埋まる。「翌日以降は取り直されない」の前提だけが抜けている（テストと選択肢には響かない）
- pin テストで `place_history` に前日を含めると、processed の D−1 は 1 回目の prepare の parse で上書きされ、2 回目は飛ばしになるはず（未確認）
- pytest・ruff は未実行。`--race` は追っていない（plan §7 で申し送り）

## 前周指摘の解消状況

- review-plan-1 [MAJOR] — 解消
- review-plan-1（軽微）`"2"` 固定 3 か所 — 解消
- review-plan-2 [MAJOR] 警告は書き出した回だけ — 解消

## 本体の対応

- (ii) の補足を plan §3 仮決め 1 に足し、status を approved にした（revision 4）
