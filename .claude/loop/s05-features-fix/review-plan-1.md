# review-plan-1（plan-reviewer / fable / effort high）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応

| 受入基準（brief） | work-item | テスト | 判定 |
|---|---|---|---|
| やること 1：features の入力を `read_processed` 経由で読む | W2（A5） | 新設 `test_inputs_read_via_read_processed` | OK。データ読みは `features._read_rows`（features.py:450-455）の 1 か所、呼び出しは 514・515・571〜573 の 5 つで plan どおり。features が呼ぶ `pageparse._kproxy_src` は `pq.read_schema` だけなので「read_processed の外の `pq.read_table` は失敗」の検査と衝突しない |
| やること 1：出力を変えない（実データ 10 日分がバイト一致） | W3（A8） | sha256 を退避分と比べて 10/10 一致、続けて force なしで 10 日飛ばし | OK。退避 10 ファイル、`features-orig.sha256`、`features-head-force.sha256`、現在の `data/processed/features` の sha256 がすべて一致。`data/processed/entries` は 10 日分だけ |
| やること 1：任意引数は後方互換、既存の呼び出しの挙動を変えない | W1（A1〜A4） | 既存 `test_read_processed_*` を無変更で通す＋新設 5 本 | OK。引数なしの分岐を今のコードのまま残す設計 |
| やること 1：L1〜L9 と既存テストを全部通す、意図を弱めない | W1・W2（A6・A7） | `tests/test_features_leak.py` 全体、既存の features テスト、新設 2 本 | OK |
| やること 2：決定 2 件の記録、fix の要判断から外す | W3（A9） | 記録の git diff | OK。ROADMAP 32・108・113・121 行、s05-features の state.md 66-67 行、report.md 12-13 行に実在 |
| やらないこと | 「スキーマ変更：なし」「やらないこと」、仮決め 6・7 | A8 のバイト一致、`test_partial_rerun_matches_full_force` | OK |
| 完了条件：検証ゲート | 全体（A10） | 本体の最終実行 | OK。基準値は実測で 558 passed / 4 skipped |
| 完了条件：バイト一致を報告に明記、ROADMAP 更新 | W3（A8・A9） | 同上 | OK |
| 完了条件：コミット・push、報告 | plan の表に行なし（state.md で追跡） | なし | 実装の work-item ではないため数えていない |

## 指摘

なし。

確かめたこと（一時スクリプトはリポジトリ外 `%TEMP%/boatev-rev-s05fix-plan/proto.py`、plan の設計をメモリ上の差し替えで再現）:
- 既存テスト：W1・W2 の設計に差し替えた状態で全テストが無変更のまま 558 passed / 4 skipped。L6 の陽性対照と `test_no_history_read_when_nothing_to_do` も通る
- 実データの行：data/processed の 10 日 × 5 読み出し（50 回）で、旧 `_read_rows` と新経路の行とキー順が一致（読むだけ）
- 列の定数 3 つはすべて `parse.SCHEMAS` にあり、仮決め 4 の ValueError に当たらない
- 列の欠けたファイルは `columns` 指定で `ArrowInvalid` が read_processed を素通しで上がる
- A4：`Path.glob`・`Path.iterdir`・`os.scandir`・`os.listdir` を例外に差し替えても両端指定の読み出しは通る
- 新設 2 本の必要性：`is_file` の確認を省いた実装でも既存テストは全部通る。A6 の「0 行に落ちない」を守るのは新設 2 本だけ

## 確認できなかったこと

- 仮決め 5 の「競合は今も同じだけある」は正確でない：変更後は `_read_rows` の `is_file()` と read_processed 内の `is_file()` の間に消えると 0 行になる（stat 2 回の間だけ。`write_tables` は `os.replace` なので通常運用では起きない）。既知の妥協に正確な文言で残すか、0 行のときだけ `is_file()` を見直すかを W2 で決めておくとよい
- 仮決め 1（メタデータの読みと日付の列挙は直接のまま）が利用者の意図に合うか：実現できる読み方として妥当だが、前回は同種の仮決め 12 が要判断になった。最終報告の「発見」か「要判断」に明記するのがよい
- 書き出しの決定性：実データでの features 実行は禁止なので再現していない（sha256 ファイル同士の一致だけ確認）
- 走査の計測値：再計測していない（両端指定が走査しないことは確認済み）
- 最終報告の見出し：brief は「プロンプト / 変更 / 検証」、CLAUDE.md は「要判断 / 変更 / 発見」。本体が締めるときに決める

## 本体の対応（2026-12-10）
- 仮決め 5 を修正（plan rev 1.1）：`_read_rows` は read_processed を呼び、結果が 0 行のときだけ `parse._dest(...).is_file()` を確かめて無ければ FileNotFoundError（事前の is_file は置かない）。残る隙間は「読む時点で無く、直後の確認までに作られた」場合だけ
- 仮決め 1 は完了報告の「発見」に明記する
- 報告の見出し：report.md は brief どおり「プロンプト / 変更 / 検証」、会話の最後は CLAUDE.md どおり「要判断 / 変更 / 発見」
