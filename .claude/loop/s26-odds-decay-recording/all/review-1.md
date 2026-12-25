VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

（全体評価 R1、code-reviewer fable/medium。評価役は .md を書けなかったので返事の全文を本体が写した。要点のみ逐語、表は要約）

対象：worktree の `git diff aeb72c0 7dfade8`。ルーブリックは rubric-integration.md（REVIEW.md は分岐元に無い）。

実行した検証：全体テスト 1,710 passed / 65 skipped（skip は実ファイル・7-Zip が worktree に無い分、s26 のテストは skip なし）、ruff 緑。保護テストは d5d41d0 から差分なし。8 コミットとも plan 3 節の担当ファイルの内側。betting・betslog・backtest・config・config.example.yaml・weekly・fetch・parse_pages は差分なし。通しの検査（自作）：run_autorun → child_args → cli.main → 本物の snapshot.run_snapshot（偽のページ）→ shadow → day_report を 4 レースで、T-10・T-2 とも 8/8 ok、順序の違反 0、最後の行は まとめ:。子が終了 2 のとき autorun が child_error を 8 件。砂場を最終コード 7dfade8 で再実行して 4 場面とも一致（件数は sandbox-1-summary.txt と同じ）。リプレイの signature の一致を cmp で確認。本番の写しの 12/24 で final_rows：996 行、候補 82・買い 10 の全艇に final_odds。

## 受入基準の対応
C1〜C9：満たす（各テストと実装箇所を挙げて確認）。C10：満たす（反映前後の sha256 は反映時）。票数：対象外の根拠を確認（下記）。W4 spec・ROADMAP：実装と食い違いなし。

## 指摘
なし（shadow の書く側と読む側の値と型、子の終了コードと欠測の規則、本判定への影響、アクセス間隔、一日の最後、api.md との一致を見た）

## 既存
なし

## 確認できなかったこと
- 本物のページを取る子の通し（初回は 12/26 05:40）。子が 35 秒の上限に当たった後 5 秒で欠測の書き込みまで終わるかは本番でしか分からない
- os.replace の PermissionError の頻度（自分の 2 回では出ない）。起きればそのレースの probs は書かれず [記録拡張] の 1 行、autorun 側ならその日の残りのスナップショットをやめる。本判定には及ばない
- **票数を対象外とした根拠の取り方**：plan 仮決め 6 と state の「cp932 で読んで票の字が無い」は確認として成り立たない（保存ページは UTF-8）。写しの 172 ページを UTF-8 で読み直すと「票」は 1,548 か所、すべて「投票」（メニューのリンク）。艇ごとの票数は無く、結論と spec は正しい。report に根拠を書くなら直す
- ROADMAP の未記入（反映後に埋める前提）、反映前後の sha256、本番ツリーでの全体テスト
- 文書で指摘にしなかった点：spec は窓の長さ（T-10 120 秒・T-2 60 秒）、最後の T-2 が週次の後に動くこと、STOP・打ち切り・起動が遅い日は行を書かないことに触れていない
