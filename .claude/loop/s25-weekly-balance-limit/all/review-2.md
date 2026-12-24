# 全体評価 R2（code-reviewer fable/medium、返事を本体が写した要約）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0
対象 git diff 2c32b8a 9786603（spec・ROADMAP・weekly.py・test_weekly_io.py）
- [MAJOR] 1 月曜の期限：解消（spec・ROADMAP 要判断 4 が「月曜の最終レースの締切の 10 分前まで」、括弧の 3〜7 分前は FIRST_LEAD・LAST_START と合う。「締切の後」「autorun の終わりまで」は残っていない）
- [MAJOR] 2 未来の日付の行だけの案内：解消（最も早い行の日付・残高・行番号と、その日の --update から始まる旨。今日以前の行が 1 つも無いときだけ。終了 0 のまま）
- 参考 3 点：反映済み
- 参考（数えない）：失敗・展示前が続いてレースを打ち切った日は、autorun がもっと早く週次の段に進むので「10 分前まで」でも間に合わないことがある。行は翌週から入力として効くので記録は壊れない
- 5 ファイル 382 passed・ruff 緑・保護テストと不変条件の 6 ファイルは差分なし
