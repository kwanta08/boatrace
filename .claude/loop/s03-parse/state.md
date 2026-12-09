---
task: s03-parse
plan: max
updated: 2026-12-09
---

# s03-parse（ROADMAP フェーズ 4 parse、spec 実装順序 6）

このファイルだけで再開できるように保つ。項目が終わるたびと、サブエージェントを呼ぶ直前に更新する。

## パス
- REPO: C:/Users/81901/boatrace（このPC = 実行PC DESKTOP-76T1CQK）/ ブランチ: feature/boatev（開始 936931e）
- WORK: .claude/loop/s03-parse（brief.md / state.md / plan.md / review-*.md / report.md / vault-notes.md）
- ROADMAP: .claude/loop/ROADMAP.md、偵察の共通要点: .claude/loop/context.md（開発PC 前提の値は読み替える）、前タスク: .claude/loop/s02-download-pagefetch/state.md
- 仕様: docs/spec.md「データソース」（注記）「データ仕様」「システム構成」「実装順序」6
- ルーブリック: C:/Users/81901/.claude/skills/autonomous-dev-loop/references/rubric-plan.md / rubric-code.md
- エージェント定義: REPO/.claude/agents/（implementer: sonnet/medium、plan-reviewer・code-reviewer: opus/high）
- VAULT: このPCの Vault に boatrace プロジェクトが無い（s02 と同じ）→ 記録の下書きを WORK/vault-notes.md に置く
- スクラッチ（リポジトリ外、実データを UTF-8 にした写しと調査スクリプト）: C:/Users/81901/AppData/Local/Temp/boatev-scratch/

## 検証コマンドと前提
- PY: .venv/Scripts/python.exe（3.14.6、作成済み。再作成しない）。config.yaml 作成済み（role: exec、sevenzip: C:/Users/81901/AppData/Local/boatev/full/7z.exe、data_dir: data）。role と sevenzip は変更しない
- 昇格した端末で取得・解凍・pytest を走らせない
```
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base
```
- 開始時点（brief）: ruff 2 本クリア、275 passed / 1 skipped
- 2026-12-09 偵察中に pyarrow==26.0.1 を venv に導入（PyPI から wheel のみ、`--only-binary=:all:`。numpy 不要で import 可）。requirements.txt に未記載なので、W3 で追加するまで tests/test_scaffold.py::test_pins_match_installed が赤（1 failed / 274 passed / 1 skipped）
- 実 LZH のサンプル追加（git 管理外）: data/raw から k231209.lzh（同着・F 2 艇・K0）、b261206.lzh / k261206.lzh（福岡 12R 中止）、b261202.lzh / k261202.lzh（びわこ全 R 中止）を tests/fixtures/real/lzh/ にコピー（cp -n、既存は上書きなし）。既存の実ファイルテストはこの追加でも成り立つ形（全 B の場ごとに 1R から連番）

## 進捗
- [x] 偵察（下の「偵察で分かったこと」）
- [x] plan → plan.md
- [x] plan 評価（3/3 周、R1 REVISE MAJOR 5 → R2 REVISE MAJOR 1 → R3 APPROVE）。plan.md status: approved（rev 3）
- [x] W1 B パーサー — 実装 DONE / コード評価 2/3 周（R1 REVISE MAJOR 2：壊れた構造を黙って通す・cp932 を確かめるテストなし → 修正 → R2 APPROVE）。合成 B = tests/fixtures/parse/B260115.TXT（2026-01-15、場 04・20、各 12R）。実 B 10 日分はエラー 0
- [x] W2 K パーサー — 実装 DONE / R1 REVISE（MAJOR 1：中止なのに詳細ありの検査をテストが通っていない）→ 修正 DONE（＋R 番号の範囲・詳細あり要約表なし・FINALK 重複の検査、構造テストに match=、変異で検出を確認）→ R2 APPROVE（2/3 周）。合成 K = tests/fixtures/parse/K260115.TXT（04 は 8R 中止、20 は全 R 中止）
- [x] W3 Parquet 出力・日付の走査・CLI・依存 — 実装 DONE（本体の再実行でゲート全通過：ruff 2 本クリア、378 passed / 1 skipped。skip は s01 の開発PC固有ファイル名指し）/ コード評価 1/3 周 R1 APPROVE
- [x] 実データで parse（2026-12-09 本体、W3 R1 評価と並行）：`boatev parse --config config.yaml` → 10 日・書き出し 10・エラー 0・終了 0・0.5 秒。2 回目は飛ばし 10・終了 0・0.3 秒。data/processed に 40 ファイル（4 テーブル × 10 日）
  - 行数：races 1476・entries 8856・results 8778・payouts 14629。日ごとに races = B の見出し数、entries = 6 × races、results = 6 × （中止でないレース）がすべて成立（中止は 12-02 が 12＝びわこ全 R、12-06 が 1＝福岡 12R）。race_id は全件 12 桁・一意・date/jcd/rno と一致
  - 払戻：独立に書いた照合スクリプト（C:/Users/81901/AppData/Local/Temp/boatev-verify/verify_processed.py）で 10 日分の全レースの単勝・3連単を K の詳細から拾い直して突き合わせ、不一致 0（初回の不一致 1 は照合スクリプトの不具合：NFKC 後の「3連複」が数字で始まり券種の切り替えを取りこぼしていた）
  - 抜き取り（spot.txt）：福岡 12/8 1R・4R、平和島 2023/12/9 3R（F 2 艇、ST -0.01）、宮島 5R（同着、3連単・3連複 各 2 行）、福岡 12/6 6R（L0、ST 1.14）・12R（中止）、びわこ 12/2 1R（場全体の中止）を元の K テキストと照合して一致
- [x] 全体のテストと全体差分の評価 — ゲート全通過（ruff 2 本クリア、379 passed / 1 skipped）。全体差分 2/3 周（R1 REVISE MAJOR 1：合成フィクスチャの CRLF が autocrlf で LF に変わる → `.gitattributes` の `-text`＋回帰テスト → R2 APPROVE）
- [x] ROADMAP 更新（フェーズ 4 完了、s03 の申し送り、ループ外に grade の出典）、vault-notes.md（ADR 0006〜0008・Gotcha 3 件・session）、report.md
- [x] コミット 734d801（feature/boatev、作成者は `git -c` で kwanta08）、push 成功（origin/feature/boatev = 936931e..734d801）。合成フィクスチャのブロブは CRLF のまま（ed0c416… / 42fe837…）。続けて作業記録の追記コミットを積む

## 偵察で分かったこと（2026-12-09、data/raw の実 B/K 10 日分）
- 文字コード: cp932 で 20 ファイルとも復号エラー 0（齊・邉・髙などの拡張文字があるので shift_jis でなく cp932）
- B の場ブロック: `NNBBGN`〜`NNBEND`。1 行目（NFKC 後）`ボートレース福 岡   12月 8日  <開催名 10 文字に切詰め>  第 5日`、`*** 番組表 ***` の次の非空行が開催名の全文。グレードの明示列は B にも K にも無い（10 日分・のべ 123 場の開催名に SG/G1 等の文字は 0 件。review-plan-1 で訂正）
- B のレース見出し（NFKC 後）: ` 1R  カタメン1一          H1800m  電話投票締切予定10:47`。レース名に空白が入る例（`ふく~る 戦`）と、`進入固定` が距離の前に入る例（`一般     進入固定 H1800m`、`進入固定戦隊 進入固定 H1800m`）がある
- B の選手行（NFKC 後）: `1 3944山口裕二47長崎53A1 6.45 52.63 6.55 50.00 37 31.98147 22.76 1 26L431    11`。級別の後は固定幅：全国勝率 5・全国2率 6・当地勝率 5・当地2率 6・モーターNO 3・モーター2率 6・ボートNO 3・ボート2率 6（` 31.98` と `147` が連結）。氏名は全角 4 文字（全角スペース込み、`上原　崚`）
- K の場ブロック: `NNKBGN`〜`NNKEND`。冒頭に `[払戻金]` 要約表（レースごとに 3連単・3連複・2連単・2連複）。中止レースは要約表に `12R  中　止` とあり、詳細ブロックが無い（k261206 の 22 場 12R）。場全体の中止は要約表が全 R `中　止` で詳細ブロック 0 個（k261202 の 11 場、偵察で見落とし review-plan-1 で判明）。同着では要約表に R 番号の無い継続行が入る（k231209 の 17 場 5R）
- K のレース見出し（NFKC 後）: `   1R       カタメン1一                 H1800m  曇り  風  北西  3m  波   3cm`。進入固定が入る例あり。天候は 晴/曇り/雨、風向は 8 方位＋無風（0m）
- K の結果行: `  01  1 3944 山　口　　裕　二 37  147  6.86   1    0.20     1.49.6`。着の欄は 01〜06・F・L0・L1・K0・K1・S0・S1・S2（10 日分の出現数: F 23, K0 12, K1 3, L0 2, L1 1, S0 28, S1 39, S2 4）。同着は同じ着順が 2 行（k231209 の 17 場 5R で 03 が 2 艇）
  - K0/K1: `  K0  1 4025 <氏名>  3   12 K .         K .        .  . `（展示・進入・ST・タイムなし）
  - F: `... 6.94   6   F0.02      .  . `、L0: `... 6.88   5   L1.14      .  . `、L1: `... 6.65   1   L .        .  . `、S*: 通常の展示・進入・ST があり、タイムは `.  .`
  - 着外（5・6 着）や失格はレースタイムが `.  .`
- K の払戻（NFKC 後）: `単勝     1          100`、`複勝     1          110  4          160`（1 行に 2 組）、`2連単   1-4        240  人気     1`、拡連複は 3 行（2 行目以降は券種名なしの継続行）。同着では拡連複 5 行・3連単 2 行・3連複 2 行のように継続行が増える。10 日分に 特払・不成立・返還 の文字は無い
- 1 日のレース数: 132〜168（11〜14 場 × 12R）。K261206 は 155（中止 1）

## 次にやること
- なし（タスク完了。フェーズ 5・長期取得には進まない）。利用者は要判断を確認する

## 要判断
- grade の出典（新規）：B・K に明示列が無く、10 日分の開催名にも SG/G1 等の文字は 0 件。parse では null（event_name は残す）。開催名からの推定規則を決めるか、公式ページから取るか
- 1 点の上限額（spec「決めること」、s01 から継続）。config.example.yaml の betting.bet_cap_yen は仮置き 1000
- Vault 記録の転記先（このPCの Vault に boatrace プロジェクトが無い）。下書きは vault-notes.md
- このPCの git に user.name / user.email が未設定（コミットは `git -c` で既存コミットと同じ作成者を指定）。恒久的に設定するか
- 昇格した端末で `%TEMP%\pytest-of-81901` と `C:\Users\81901\boatrace\.pytest_cache` を削除する（消すまで素の pytest は終了処理で終了コード 1）
- 長期取得（ステップ 5）の開始可否

## 既知の妥協
- （W3 R1 の確認できなかったこと）大文字小文字を区別する FS で、TXT が消えて大文字名の `.LZH` だけが残る日は、parse がその種別を「無い」と扱い results / payouts を 0 行で上書きしうる（list_dates は大文字小文字を区別せず、_acquire は小文字名の lzh_path だけを見る）。download は常に小文字名で保存し、Windows・既定の APFS では起きない。data/raw があれば再実行で戻せる
- （s02 から）tests/test_cli.py の日付境界のテスト 3 本は 0 時をまたぐ瞬間に落ちうる

## モデル割り当て
- plan plan-reviewer opus/high R1 REVISE（MAJOR 5）/ R2 REVISE（MAJOR 1）/ R3 APPROVE
- W1 implementer sonnet/medium → DONE。code-reviewer opus/high R1 REVISE（MAJOR 2）→ implementer 修正 DONE（implementer の「cp932 で 0xFBFC は不正」は誤り。本体で確認すると 0xFBFC も 0xEEE0 も髙。テストは 0xEEE0 を使い検出力は同じ）→ R2 APPROVE
- W2 implementer sonnet/medium → DONE（途中で構造検査と cp932 固有文字を追加依頼）。code-reviewer opus/high R1 REVISE（MAJOR 1）→ implementer 修正 DONE → R2 APPROVE
- W3 implementer sonnet/medium → DONE（W2 の修正途中の test_parse_k.py の構文エラーで一時的に全体を回せなかったが、本体の再実行で全通過）。code-reviewer opus/high R1 APPROVE
- 全体 code-reviewer opus/high R1 REVISE（MAJOR 1：CRLF）→ W3 implementer が `.gitattributes` → R2 APPROVE

## 発見（完了報告と session ログに転記する）
- pyarrow 26.0.1 の導入で PyPI に 1 回アクセスした（依存の取得のみ。boatrace のサイトには一切アクセスしていない）
- 仮決めした解釈: plan.md 参照（仮決め 1〜15 と末尾の「実装時の変更」）
- 評価の主な指摘: plan R1 — LZH だけの日の取りこぼし・spec の「解凍」との食い違い・grade の根拠なし・.part 残骸でまとめ読みが失敗・場全体の中止と要約表の継続行が合成に無い。plan R2 — 読めない TXT＋LZH なしの扱い漏れ。W1 R1 — 壊れた構造を黙って通す・cp932 をテストが確かめない。W2 R1 — 中止なのに詳細ありの検査をテストが通っていない。全体 R1 — 合成フィクスチャの CRLF が autocrlf で LF に変わる
- 合成フィクスチャの登番は式で作った架空の番号（3011〜3706）で、実在の登番と数値が重なる（W1 R1 の確認できなかったこと）。氏名・成績と結びつかないので変えない
- 並行するエージェントが同じ `--basetemp` で pytest を走らせると、一時ディレクトリの消去が衝突して test_cli などが PermissionError / FileNotFoundError の ERROR になる（2026-12-09 W2 の再実行時に 6 errors、別の basetemp で 324 passed）。以後はエージェントごとに basetemp を分ける（本体 boatev-pytest-main、implementer boatev-pytest-impl-<W>、reviewer boatev-pytest-rev-<W>）
- 合成フィクスチャ（cp932・CRLF）は core.autocrlf=true の環境でコミットすると LF に変換される（全体評価で判明）。`.gitattributes` で `-text` にする
- 2 周以上かかった失敗（Gotcha 候補）:
- flag によるモデル切り替え: なし
