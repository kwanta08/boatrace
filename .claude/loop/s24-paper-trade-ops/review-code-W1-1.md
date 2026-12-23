# review-code-W1-1（W1：boatev/autorun.py・tests/test_autorun.py）

VERDICT: REVISE（BLOCKER 1 / MAJOR 0）

## 受入基準
- A1・A2・A3・A4・A5・A7・A8・A17：満たす（テスト名は reviewer の表のとおり）
- A6：満たさない

## BLOCKER：朝の段取りの子の実行中に置いた STOP が、朝の段が終わるまで効かない（A6）
- 場所：boatev/autorun.py:312-347（morning）、:349-354（_settle）、:543（run_day）
- self.stopped が立つのは stop_requested() を呼んだときだけ（run_day の冒頭と wait_until の中）。morning は self.stopped を見ているが更新していないので常に False。STOP は精算・prepare の再試行の待ちか run_races の最初の wait_until まで効かない。止めても odds（約 9 分のページ取得）と prepare の LZH 取得が走る
- 再現（reviewer）：前日の bets_log あり・最初の today --settle の子の中で STOP を書く → 子の列は settle → odds → pageparse → settle --date → prepare、終了 0（期待は settle だけ）
- 直し方：朝の各子の後で stop_requested() を呼び True なら止める（run_child の直後に共通化してもよい）。run_day:543 も stop_requested() に。settle・odds・pageparse・prepare それぞれの後で止まることをパラメタ化したテストで示す

## MINOR
- test_children_run_one_at_a_time は同期の偽 runner なので自明に成り立つ。本当の担保は W2 の subprocess_runner が子の終了までブロックすること → W2 のテストで
- run_day:534 の Path(config_path) を絶対パスにしていない（A10 は --config <絶対パス>）
- run_races:417-420 は _recorded_ids() の例外をログに残さない（記録済みの過去レースまで「起動前に締切」の異常に数える）
- run_races:421 の「起動前に締切」の基準時刻は朝の段取りの後
- JSONL に existing・missed・bets_log が読めなかった試行の行が無い。レースの想定外の終了コード（7・130）のテストが無い
- _Day._shown と run_child:281 の式が重複

## 確認できなかったこと
- 手動の --race と同時に動くときの read_day と _replace_atomic の重なり（Windows）
- child_args の形を本物のパーサーに通すのは W2 の A10
- 範囲外の変更なし（git status）
