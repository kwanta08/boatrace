# review-plan-8（plan revision 8 に対する評価）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準（brief） | work-item | テスト・確認 | 判定 |
|---|---|---|---|
| 0.0 を受け、行を作らない | W1・W2 | A1・A6 | 対応あり |
| 0.0 以外の 1.0 未満と未知はエラー | W1 | A2・A3 | 対応あり |
| 全艇 0.0 などはエラー | W1 | A4 | 対応あり |
| 未対応表記の棚卸し | W1・W5・W6 | A5〜A5g（A5e に台風）・A10a・A11 | 対応あり |
| PAGEPARSE_VERSION "2" | W2 | A7 | 対応あり |
| 実サンプルの fixture テスト | W3・W5・W6 | A8・test_real_s13_four_digit_odds・test_real_s13_weather_typhoon | 対応あり |
| ruff・pytest 緑 | 全体 | A9 | 対応あり |
| 全期間 pageparse がエラー 0 日・2,535 日分 | W4＋W6（3 日の再実行） | A10a・A10 | 対応あり |
| 0.0 と results.status の突き合わせ | W4 | A11 | 対応あり |
| コミット・push・ROADMAP・vault-notes | 本体 | A12 | 対応あり |

## 指摘

なし。確認：§1-d の数（r1 1827/1827/0、r2 181/181/0、r3 243/242/1、r4 284/282/2、.exit 0・0・1・1、エラーの日 3 日）は伏せたログと一致。仮決め 12：中止の飛ばしの行は「tab#_time」1,645 件と「スタート展示の並びが不正: []」1,557 件だけ（計 3,202 件＝集計行の 567＋1083＋733＋819）で、「その他」「台風」「K 未登録」は無い。unknown と day_canceled の分岐は except ParseError の中、`rid in canceled` の後でしか評価されないので成功した日の出力は変わらず、--force は要らない。実ページ beforeinfo/20260921/10_01.html は is-weather5「台風」、0:00現在、値は空、風向の画像も空、タブ「２日目」。WEATHERS の参照は parse_pages.py の 2 か所、features は天候を使わず、K の天候は生の文字列。check_logs.py は rerun のログも glob で r1〜r4 の後に読む

## 確認できなかったこと

- 作業ツリーの W6 はまだ「台風」を入れていない（WEATHERS、test_beforeinfo_weather_other、test_real_s13_weather_typhoon、fixture）。implementer の作業として残る
- check_logs.py は「中止レースのページを飛ばした」行しか数えないので、2026-05-16 の再実行の「K 未登録・日付タブが中止…」の行は数えない（日の状態の判定には響かない。report に件数を書くなら別に数える）
- 「三国の K の天候は曇り」「is-weather5 が台風」以外の番号は確かめていない（判断の根拠ではない）

## 前周指摘の解消状況

review-plan-7 は APPROVE で引き継ぎなし。r4 の残りの日のエラー（2026-09-21 が増えた）と、r4 の中止の飛ばしの行に W6 の表記があるか（無い）を確認した
