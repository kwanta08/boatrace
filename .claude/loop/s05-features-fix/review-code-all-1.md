# review-code-all-1（code-reviewer / fable / effort high、全体差分・結合レベル）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| A1 引数なしの read_processed は不変 | parse.py:362-369、:408-411・:422-427 | 既存 test_read_processed_empty・test_read_processed_ignores_leftovers（無変更）、test_read_processed_date_range の 72 + 2 | 充足 |
| A2 start / end | parse.py:348-359、:394-395、:404-421 | test_read_processed_date_range、test_read_processed_bad_range | 充足 |
| A3 columns | parse.py:396-401、:423-426 | test_read_processed_columns、test_read_processed_missing_column_in_file | 充足 |
| A4 両端ありは走査しない | parse.py:404-407 | test_read_processed_bounded_does_not_scan | 充足 |
| A5 入力は read_processed 経由だけ | features.py:453-467。呼び出し 5 か所は無変更、残る pq. は read_schema の 2 か所 | test_inputs_read_via_read_processed | 充足 |
| A6 エラーの挙動を変えない | features.py:463-466。except 節（528・576・671）は無変更 | 新設 3 本、既存 test_unreadable_window_day_stops ほか | 充足 |
| A7 L1〜L9 と既存テスト | test_features_leak.py は無変更。テストの差分は追加だけ（features 125 行、parse 97 行） | 再実行 567 passed / 4 skipped、ruff 2 本クリア | 充足 |
| A8 実データ 10 日分のバイト一致 | 本体の手順 | data/processed/features の 10 ファイルの sha256 が退避分と 10/10 一致。書き出し時刻は features.py・parse.py の最終更新より後 | 一致は充足。report.md への明記は未確認（評価時点で report.md 未作成） |
| A9 決定の記録 | ROADMAP 2・32・71・108・113・114・116〜123・131 行、s05-features/state.md:66-67、report.md:12-13、s05-features-fix/state.md:66 | 記録の差分とコードの突き合わせ | 充足 |
| A10 検証ゲート | — | 上記の再実行 | 充足 |

## 指摘

BLOCKER・MAJOR なし。
- W1 と W2 の組み合わせ：引数なしの read_processed は変更前と同じファイル集合・順序。boatev/ 内で read_processed を呼ぶのは features._read_rows だけで、pageparse（239-241）・pagecheck（150-167）は自前の直接読みのまま。read_processed が組むパスと parse._dest は同じ式。列の定数 3 つは parse.SCHEMAS にある。L6 と test_no_history_read_when_nothing_to_do は pyarrow.parquet の属性を差し替えるので read_processed 経由の読みにも効く。実データ 10 日 × 5 通りで旧経路と新 _read_rows の行は食い違い 0。実データの 7 テーブルで引数なし・両端・start だけ・end だけの 4 通りが Table.equals で一致
- 記録：2 件の決定は ROADMAP のフェーズ 6 の行・申し送り・ループ外に反映され、コードの実態と食い違いなし。他の要判断の行は差分に含まれない
- やらないこと：コードの差分は read_processed・_name_date・_read_rows・docstring だけ。FEATURES_VERSION は "1" のまま、計算部・スキーマ・cli.py・docs/ は無変更

### 参考（マージを止めない）
1. s05-features/vault-notes.md:18 の ADR 0013 が「status: accepted（直近 10 走の窓は要判断）」のまま
2. s05-features/report.md:89（発見の節）が「直近 10 走も 1 年の窓（要判断）」「日ごとに parse._dest で読む」のまま

## 確認できなかったこと
- report.md への明記（A8）：評価時点で report.md が無い
- 変更後コードでの features 実行の再現：実データでの実行は禁止なので、ハッシュと時刻の照合、読み出し経路の行一致で代えた
- 別プロセスの parse と features の同時実行（仮決め 5 の隙間）
- 7 年分の規模での所要時間
- Mac での挙動、tests/fixtures/real/ が要る skip 4 件

## 前周指摘の解消状況
- W1 参考 1（並び順の assert）：解消（test_parse.py:220-221、[:48] も無くなった）
- W1 参考 2・3：直さない判断のまま ROADMAP 123 行に記録済み
- W2 の確認できなかったこと（A9）：今回確認

## 本体の対応（2026-12-10）
- 参考 1・2：s05-features/vault-notes.md の ADR 0013 の status と report.md の発見の節に 2026-12-10 の決定を追記
- report.md（A8 の明記）：この評価の後に作成
