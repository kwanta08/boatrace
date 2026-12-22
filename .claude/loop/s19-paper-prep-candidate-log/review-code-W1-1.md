# review-code-W1-1（W1 差分、code-reviewer）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0 / MINOR 2）

受入基準 A8・A10・A11・A12・A13 はすべて実装とテストが対応。reviewer も pytest 1,307 passed / 1 skipped を確認。A10 の拒否 11 通りが、どの検査で止まるかを外部スクリプトで確かめた（9 通りは新しい検査、2.0・True は既存の整数の列の検査）。差分の外の呼び出し元（today._race_log_row の dict.fromkeys、upsert_decision、_check_rows の全列化、log_row の利用箇所）は壊れていない。0 行の旧形式ファイルも [] で読める。範囲外の変更・秘密情報なし。

- [MINOR] `tests/test_betslog.py:932` odds_t5 の拒否の `match="odds"` がパス（`.../odds_t5/...`）にも当たる。`:929` の `isinstance(t.schema, pa.Schema)` は自明な assert。→ `match=r"列が無い.*'odds'"` のように欠けた列の一覧まで絞る
- [MINOR] `tests/test_betslog.py:1010` A11 の `summarize_day` の比較が精算前の行と空の t5・final_odds で、確定オッズの経路（odds_compared・ev_kept_share）を通らない。→ settle_rows の出力と final で、候補の列を null にした側も同じように作って比べる
