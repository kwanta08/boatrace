# review-plan-2（plan rev 2、plan-reviewer fable/high）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 前周指摘の解消状況
- MAJOR-1（L4・L6 が飛ばしで素通り）: 解消。比べる出力は別の tmp ディレクトリの初回実行で作り、D の書き出しと終了 0 を assert してから比べる。`tables_up_to_date` は出力が無ければ False。L6 は初回実行の前に壊れたファイルを置き、記録したパスの陽性対照もある
- MAJOR-2（増分更新の突き合わせ無し）: 解消。`test_matches_brute_force`（窓 7 日・3 走と 365 日・10 走）、`test_window_boundary` は 6 値すべて、W4 に `test_partial_rerun_matches_full_force`
- 列数の不整合: 解消（49 列）

## 実装時の注意（重大度なし）
- `test_window_boundary`：F と 1 着は 1 走では両立しない → 境界の日に複数の走を置く
- L1 の改変対象に `status`（K 以外。null→F など）も入れる
- L6：features が `ParquetFile` や `read_metadata` を使うならそれも包む
- `test_matches_brute_force`：生成データに F・L・S・K・同着・窓から出る走が含まれることをテスト内で assert する

## 確認できなかったこと（要旨）
- K の wind_dir が全期間で 9 値に収まるか（未知は FeatureError）、2R〜11R・当日ページの weather_as_of の形、ナイターの閾値、全期間の所要時間とメモリ
- brief「読み出しは read_processed を正とする」と仮決め 12（日ごとに `parse._dest` で読む）の関係：pageparse・pagecheck に同じ流儀があるので違反とは判定しない。文言どおりを求めるかは利用者の判断
