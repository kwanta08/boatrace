# review-code-all-1（全体差分・結合レベル、code-reviewer fable/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）。評価役もゲートを再実行して緑（ruff 2 本、558 passed / 4 skipped）

## 受入基準の対応
- ① 7 区分：build_day・run_features・History・read_processed・cli／test_feature_columns_cover_spec_table ほか、test_matches_brute_force → 満たす
- ② リーク防止：窓は D を含まない（features.py 490-494）、D を作ってから D の K を足す（639-658）、snapshot の拒否、読む列の限定（399-402）／L1〜L9（別ディレクトリの初回実行どうし、陽性対照つき）→ 満たす
- ③ 日付の分割：split.py／test_split.py 全件 → 満たす

## 評価役の独自確認（結合）
- data/processed の 10 日分・全 8,856 行で履歴・場の 6 列を独立の全走査と突き合わせ、食い違い 0
- 一時コピーで run_features を回すと既存の data/processed/features と値・メタデータとも 10 日一致、2 回目は全日飛ばし
- 部分的なやり直し 3 通り（--from/--to だけ新規、途中 2 日を消して再実行、途中の日の before_info を消す＝その日だけエラーで後の日はその日の K を履歴に使う）が全日書き出しと一致
- 3 年に 8〜15 日が散らばる合成データで 40 試行、部分再実行＝全日 force＝素朴な計算（1 試行の差は評価役のスクリプトの誤り：K を変えて sha を同じにした）
- split_by_date が features（date 列）と entries（race_id）で期間ごとの行数一致（train 1,008 / test 864、2026-07 以降は捨てる）
- モジュール間の型（racer_id int32、場コード race_id[8:10]、風向は K の文字列）一致。read_processed・CLI の既存の挙動は不変。新しい依存・pickle・ネットワーク・data/raw へのアクセスなし
- B だけの日（results 0 行）：before_info が無ければ日のエラー、0 行の before_info があれば書き出し（履歴は埋まり気象・展示は null）

## 確認できなかったこと
- 長期データの風向が 9 値に収まるか（9 値以外はその日のエラー＝終了 1 で見える）
- 全期間での経過時間（やり直しが無くても 1 日 9 個前後のフッターを読む）
- ナイターの閾値 18:00（薄暮・サマータイム）
- 過去日付の 1R ページの「HH:MM現在」が常に締切より後という前提（s04 の 22 件に依る）
- ROADMAP の更新（コミット前の残作業）
- brief「読み出しは read_processed を正」と plan 仮決め 12 の差が state.md の要判断に無い
- エラーになった日は古い features が残り read_processed で読める（parse と同じ流儀。フェーズ 7 が終了 1 を見ずに学習する場合の扱いは範囲外）
