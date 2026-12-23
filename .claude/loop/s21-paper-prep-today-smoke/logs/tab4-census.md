# 確定オッズページの時点の表示の集計（2026-12-23 12:27、実行PC）

対象：長期取得で保存した単勝オッズページ `data/raw/pages/odds/<日>/<場>_<R>.html` 全 892 日（テスト期間 2025-07〜2026-06 を含む）。
数えたのは `p.tab4_time` と `p.tab4_refreshText` の要素の開始タグと同じ行の文言だけ。オッズの値は見ていない（バックテスト・評価ではない）。

```
grep -rhoE '<p class="tab4_(time|refreshText)">[^<]*' data/raw/pages/odds --include=*.html \
  | sed -E 's/[0-9]{1,2}:[0-9]{2}/HH:MM/; s/[[:space:]]+/ /g' | sort | uniq -c   # → tab4-census.txt
find data/raw/pages/odds -name "*.html" | wc -l                                     # → 136984
```

結果（tab4-census.txt はこの 1 行だけ）：

| 表示 | 件数 |
|---|---|
| `<p class="tab4_time">締切時オッズ` | 135,289 |
| `tab4_time` のそれ以外の文言 | 0（出力に行が無い） |
| `<p class="tab4_refreshText">`（文言を問わず。開始タグだけの行でも一致する） | 0（出力に行が無い） |
| ページ総数 | 136,984 |
| 差（tab4_time も refreshText も無いページ） | 1,695（中止レース。parse_odds_page で「tab4_time が 0 個」になり、pageparse.py:340-354 の中止の飛ばしで処理される） |

plan-reviewer（review-plan-1）が別に数え直し、`tab4_refresh` を含むファイル 0、`tab4_time` を含む 135,289 件がすべて `<p class="tab4_time">締切時オッズ</p>` に完全一致することを確かめている。
