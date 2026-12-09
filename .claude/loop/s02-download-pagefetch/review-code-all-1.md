---
round: 1
scope: 全体差分（結合レベル）
reviewer: code-reviewer (opus/high)
verdict: APPROVE
---

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

## 受入基準の対応
D1〜D10・P1〜P10 すべて満たす（実装箇所と担保テストは W1〜W4 の評価どおり。`test_real_b_races_consecutive_from_1` は実ファイルで実行された）。

### 確かめた結合点
- 共通部品の契約：download の解凍先（`raw/B/YYYYMM/`）と pagefetch が B を探す場所（`extracted_txt`）が一致。`extracted_txt` の OSError は download・pagefetch の両方で捕まえる。`save_atomic` の一時ファイル（`*.html.<乱数>.part`）は移行の正規表現にも保存済み判定にも掛からない
- ロック：download は lzh、odds / beforeinfo は page、precheck は両方（ExitStack で、page が取れなければ lzh も外れる）。待たずに諦めるのでデッドロックなし。移行はどのコマンドでもロック取得後
- 既存の呼び出し元：`precheck.page_url` 等の参照はテストだけで import 先を更新済み。`run_precheck` の包み直しは cli・テストと合う。`test_stub_exit_code` から実装済み 4 コマンドを外している
- 規約：依存の追加なし（msvcrt / fcntl は標準）、pathlib、PC 固有パス・秘密情報なし

## 指摘
なし

## 確認できなかったこと
- pagefetch が B を読んでいる最中に download が同じ日（前日分）を解凍し直すと、Windows では `os.replace` が共有違反で失敗しうる（download はその日をエラーとして記録、再実行で直る。窓は一瞬で未再現）
- odds と beforeinfo を実機で同時起動する確認の記録は見ていない（ロックの別プロセス排他は `test_fetch_lock_excludes_other_process` で確認済み）

## 補足（マージは止めない）
- ROADMAP の s02 申し送りの終了コードが「4 コマンド共通」になっているが、precheck は Ctrl-C を捕まえず、7z 不在も LZH ごとのエラーで 1（s01 からの挙動）。文書側を直すとよい
- 連続失敗の判定・Fetcher の引数の組み立て・移行結果の表示が download.py / pagefetch.py / precheck.py に重複（挙動の食い違いなし。移行結果の表示形式だけ precheck と pagefetch で違う）
- precheck が保存したメンテナンス画面を odds / beforeinfo が飛ばし続ける点は仮決め 6 で承認済み

## 本体の対応（2026-12-09）
- ROADMAP の終了コードの記述を「download・odds・beforeinfo」に直し、precheck の違いと重複（技術的負債）を追記した
