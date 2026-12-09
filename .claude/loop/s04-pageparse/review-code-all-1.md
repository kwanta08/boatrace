# review-code-all-1（code-reviewer fable ★、s04 の全体差分、結合レベル）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

ゲート緑（ruff 2 本クリア、455 passed / 4 skipped を 3 回）。skip は欠場の受け口 3 件と既存 1 件。実サンプル 6 件は skip されず通過。

## 受入基準の対応
A1〜A15 すべて満たす（A3 は表記が仮定のまま、A15 は report.md が未作成＝この評価の後に作る手順）。

## 結合レベルで確かめたこと（実データのコピーをリポジトリ外で実行、終了後に削除）
- `boatev parse` の挙動：変更後のコードで作り直した races・entries・results・payouts の 40 ファイルは既存 data/processed とバイト一致。旧名 `_up_to_date`・`_write_day` の呼び出しは残っていない
- 順序：pageparse → parse → pageparse で、2 回目の pageparse が 10 日すべてやり直して k_proxy が足された。`parse --force` を挟んでも K の指紋が同じなので飛ばし
- pageparse の出力：1 回目 10 日書き出し・2 回目 10 日飛ばし。odds_win 132 行、before_info 8,778 行（page 132 + k_proxy 8,646）。6 テーブルともスキーマ equals、キー一意
- --check：(a) 22 / 一致 21 / 返還あり 1、(b) 132/132、(c1) 22/22、(c2) 現在 1/11・時点 4/11、(d) 0/0/0。--from/--to 2026-12-08 で 6 レース・一致 6
- モジュール間の語彙：page の天候・風向は K の値の部分集合で同じ表記。pagecheck の bet_type="win"・combo・status F/L/K・races.canceled は parse_k の出力と合う
- 他の CLI：--help に全コマンド、features は従来どおり未実装で終了 2
- 公式データの混入：コミット対象 22 ファイルを選手名 1,502 件・登番 126 件で照合して 0。合成フィクスチャは架空。実ページ由来の少数の期待値をテストに書くのは既存 test_parse_real.py と同じ流儀
- 規約：新規依存なし、pickle なし、ネットワーク呼び出しなし、pathlib。tests/fixtures/real/ と data/ は ignore
- ROADMAP の記述：数字・tz="UTC" の件・s→ms の件を再現して一致

## 指摘
なし

## 確認できなかったこと
- ParseError 以外の例外で実行全体が止まる経路：parse_pages.py:156 の urlsplit は `href="//[x/racelist?..."` で ValueError（Invalid IPv6 URL）。:165・:288・:333 の int() は 4,300 桁超の数字列で ValueError。pageparse.py:393 は _DayError・OSError・ArrowException だけを捕まえる。データは壊れない。公式ページでは起こらない形
- report.md が未作成
- ROADMAP の「before_info 8,778 行（page 132・k_proxy 8,646 ＝ results の行数）」が読み違えやすい（results は 8,778）
- run_parse → run_pageparse を通す自動テストが無い（test_pageparse.py:81-91 は results・races を直接書く。契約は共有定数経由。実データで両順序とも手で確認）
- 長期データでの飛ばし判定の時間：飛ばす日でも範囲内の全ページを読んで sha256（年 10 万ページで約 4 GB を毎回読む計算）
- 実例の無いページの形（欠場表記、欠場艇の数値残り、中止レース、K に載らない中止、締切前オッズ、2R〜11R）
- pytest の一過性の失敗 1 回：`tests/test_parse_pages_real.py tests/test_parse_real.py tests/test_lzh.py` だけの実行で一度 55 passed / 10 errors。原因未特定、直後 8 回と全体 3 回は再現せず
- plan の文言との小さな差：pagecheck の _load は read_processed と同じ規則を自前で持つ（範囲内のファイルだけ読むため）。pageparse は parse._dest・_META_K・_META_VERSION（非公開名）を使う。動作上の問題なし

## 本体の対応
- ValueError の経路：W2 の implementer に修正を依頼（ParseError 以外を出さない形に）
- ROADMAP の一文：本体が直す
- report.md：本体が作る
- 一過性の失敗：失敗したのは既存の LZH・7-Zip 系テスト（s02・s03、tmp_path を使う）で s04 のモジュールは LZH に触れない。発見に記録
- 飛ばし判定の時間・run_parse→run_pageparse の自動テスト：既知の妥協と申し送りに記録
