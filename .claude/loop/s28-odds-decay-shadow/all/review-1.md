（code-reviewer fable/medium、全体評価 R1：git diff 542af99 05414fc。返事の要旨を本体が写した）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 2 / 既存: 1

実装の欠陥は見つからなかった。REVISE の理由は、凍結と昇格判定を守る分岐にテストが無いこと（指摘 1）と、spec が実装と 2 か所食い違うこと（指摘 2）。boatev/ の変更は要らない。

## 受入基準
C1・C2・C3・C4・C5・C6・C8・C10・C11・C13 満たす（C13：評価役が ruff 2 本緑・pytest 1,978 passed / 36 skipped を自分で回した）。C7・C9 は不足（指摘 1-a・1-b）。C12 は部分的（指摘 2、ROADMAP は未反映）。

## 指摘
1. [MAJOR] 凍結・昇格判定・当日ファイル保護の分岐にテストが無い（05414fc を一時フォルダに書き出し decay.py に 15 個の変異 → 9 個は赤、5 個は 68 passed のまま）
   a. decay.py:1710-1711（if today <= end: return None, None を削除）— C7。期間の終わり前に正式版を作らない唯一のガード。tests/test_decay_cli.py:386-395 の「まだ作らない」場面は当日が未精算なので「完全でない日」で止まる。当日の bets_log が無い状態（12/28 の朝に手で回す、その日の --race が全部失敗した夜）で、12/24〜27 が完全で候補 50 件以上なら期間の途中で v2 が固定される。示し方：short_period で D1 だけ精算済み・D2 の記録なし・now=at(D2, 23) の run_update の後 officials(cfg) == []
   b. decay.py:1157（max(rates) → rates[0]）— C9。tests/test_decay.py:814-817 は期待値を got 自身から計算。選別の少ないモデルで final_missing・stale の割合が薄まり昇格条件 5 が誤って真に。示し方：入力の欠け 0、選別 2 件のうち 1 件が final_missing で missing_rate == 0.5
   c. decay.py:1645-1647（end >= today の拒否を無効化）— C11・不変条件。tests/test_decay_cli.py:186 は終了コード ≠ 0 しか見ない。ガードが無いと load_day(today) が当日の bets_log・odds_t5・probs を開く。示し方：当日の bets_log を b"broken" にして estimate(end=今日) の stderr に「今日」の理由が出て「記録が読めない」が出ない
   d. decay.py:1652（--estimate のロックを外す）— C6。示し方：decay_lock を握ったまま run_estimate が 1、params が増えない
   e. decay.py:986（M0 の鍵から p* を外す）— C4。示し方：EV_T5 が Decimal で同値の 2 艇（p 0.2 × 10.0 の 2 号艇と p 0.25 × 8.0 の 5 号艇 → 5 号艇）
   選択肢：新しいテストファイルに足す。a と b は必須
2. [MAJOR] spec が実装と食い違う 2 か所
   a. docs/spec.md:285「観測は役の艇と、probs のあるレースではそのレースの全艇」→ 実装（decay.py:486-490、plan 2.1）は probs の無いレースでも odds_t5 の priced の艇を p* なしで入れる（実データの全艇 n=2,255 のうち no_p 1,402）。「probs の無い日は 0.0・欠場の艇を数えられない」の注記も spec に無い
   b. docs/spec.md:288・290 は「完全な日でなければ推定しない」と言い切り --allow-incomplete が無い。実装（cli.py:578-582・decay.py:1664）は書ける、待ちの理由（decay.py:1733）は --allow-incomplete を案内する。brief の「作るもの 2」の運用手順に要る
   同じ節のほかの記述は実装と一致（除外の順、式・帯・K、版数、壊れた版で自動作成を見送る、時点、書き込み失敗の日、欠測率、昇格条件、autorun の段と 600 秒、STOP、戻し方、318 行）

## 既存
- docs/spec.md:242 のパッケージの木が古い（autorun・weekly・shadow が無い）。s28 の持ち込みではない

## 確かめたこと
「リプレイ一致」を C1・C2・M0 の整合で代えるのは妥当（判定の経路は差分 0 行、cli は分岐と遅延 import だけ、autorun は decay を import しない。判定のコードが同じバイトなので一致は構成上成り立ち、M0 の 0/322 は上乗せの検査）。モジュールをまたぐ所の取り違えなし。毎晩：直列で当日のファイルを読むだけ、写し 4 日で全コマンド合計 6.8 秒、select・scored は 1 日 1 ファイル 11〜16 KB、ロックは OS が解放、残る一時ファイルは読まれない

## 確認できなかったこと
- ROADMAP（差分に無い。文案は plan revision 2 のまま、W1 R1 の 2 点と --allow-incomplete が無い）
- 朝の精算の間に手で --report・--estimate を回すと、朝の today --settle が昨日の bets_log を os.replace で書き直すのと衝突しうる（spec に朝の段取りの間は避ける旨が無い）
- 本物の子がタイムアウトで殺されたとき、成績が不正な日（毎晩その日の採点が失敗し、測定期間内なら自動作成の待ちの理由が summary.txt に出ない）
- 昇格条件の件数の見込み：12/26・12/27 で選別は M1 4 件/日、M2 1 件/日（M0 79・104）。条件 2（100 件）は M1 約 25 日・M2 約 100 日、条件 4（M0 の 3 割）は今の l̂ では届かない
- 本番ボリュームでの os.link、翌日の autorun、C14
