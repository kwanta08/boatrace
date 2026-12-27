（code-reviewer fable/medium、W1 R2：git diff eb6c2ac 9c9a622 -- boatev tests/test_cli.py tests/test_decay_io_errors.py。返事の要旨を本体が写した）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 0

- 指摘 1（書き込みの OSError で --update が丸ごと落ちる）解消：_write_parquet・_write_text・write_params が OSError を DecayError に包み、run_update は日ごとに選別と採点を別々に (DecayError, OSError) で受けて続行。select・scored どちらが書けない日でも、ほかの日と summary が書かれ終了 1。run_estimate は os.link の失敗で終了 1、残骸なし
- 指摘 2（正式版が読めないだけでもう 1 つ作られる）解消：使えない版が 1 つでもあれば自動作成を見送り、理由を summary.txt の先頭 3 行以内と標準出力に。読めるようになった翌晩も params/ のバイトは不変、primary_version 1。手動の --estimate --official は次の版数で作れる
- 本判定のモジュール不変、凍結の経路は増えていない
- 評価役が 9c9a622 を一時フォルダに展開し decay.py だけ eb6c2ac に戻すと新しい 6 件は全部落ちる（テストが指摘を捉える）
- ruff 緑、decay 系 4 ファイル＋test_cli.py＋test_autorun_decay.py 203 passed

## 確認できなかったこと・要判断の候補（指摘に数えない）
- 壊れたままの v<N>.json が params/ に残ると、正式版の自動作成は利用者が直すか手動で作るまで毎晩見送られる（理由は summary.txt の先頭と標準出力、終了 0。autorun のログからは失敗に見えない）→ 要判断か spec に一言
- 書き込みに失敗した日はその晩の集計の日から外れ、summary.txt に印は無い（翌晩に回復することはテスト済み）→ 要判断に残す
- params がファイルのとき mkdir の FileExistsError の文言が「版はもうある」になる（終了 1 で書かない点は正しい）
- 本番の data/ のボリュームで os.link が通るか（通らなければ終了 1 と理由）
