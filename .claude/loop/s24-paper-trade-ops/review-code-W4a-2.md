# review-code-W4a-2（W4a 修正後）

VERDICT: APPROVE（BLOCKER 0 / MAJOR 0）

## 前周の解消状況
- MAJOR-1（回収率の分母）：解消。summary.stake_yen・payout_yen・roi をそのまま使い精算済み件数を添える。試し実行で --settle と同じ表示と一致（推奨額 100 円・払戻 120 円・回収率 1.200）、JSON も同じ
- MAJOR-2（cp932 のリダイレクト）：解消。先頭で stdout を utf-8(replace)、結果ファイルを先に書く。PYTHONIOENCODING なしのリダイレクトでも JSON・TXT が書かれる
- MINOR 4 件：解消（着順と結果の 2 列、EV 保持の分母は確定オッズのある買いだけ、--smoke-dir data は終了 2、例外のトレースバック・書き出しの OSError は終了 1）

## 確認
- 試し実行の前後でスモークの 86 ファイルの sha256 一致、data/today は無いまま

## 確認できなかったこと
- 確定オッズがあるときの値（12/23 の final 未取り込み）。式はコードで確認
- 中止・欠場・特払いを含むデータでの表示（精算は settle_rows に任せる）
- W4b（12/24 以降、本体）
