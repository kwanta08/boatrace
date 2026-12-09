# review-code-all-1（code-reviewer、opus/high、全体差分・結合レベル）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

結合のつなぎ目には問題なし。止める理由は 1 件だけで、コミットすると壊れるもの：合成フィクスチャは CRLF を前提にテストされているが、リポジトリに改行を固定する設定が無く、git がコミット時に LF に変える。

## 受入基準の対応
A1〜A14 すべて「満たす」（A1 は下の MAJOR があり、LF でチェックアウトしたフィクスチャではテストが落ちる）。

## 指摘

### [MAJOR] 合成フィクスチャの CRLF がコミットで LF に変わり、LF でチェックアウトする PC では 9 本のテストが落ちる
- 場所：tests/fixtures/parse/B260115.TXT・K260115.TXT。CRLF を前提にしたテスト：tests/test_parse_b.py:99-101, 563, 574, 585、tests/test_parse_k.py:89, 100, 400
- 理由：このPCの git は `core.autocrlf=true`（`C:/Program Files/Git/etc/gitconfig`）で `.gitattributes` は無い。cp932 のファイルには NUL が無いので git はテキストと判定し、コミットで LF になる（`git hash-object` が変換ありと `--no-filters` で違う）。spec は Windows と Mac の混在を認めており、autocrlf が false / input の PC ではフィクスチャが LF のまま展開される。plan の W1 は「cp932・CRLF」の合成 B を求めている
- 失敗の示し方：tests を一時ディレクトリに写し、2 つのフィクスチャを LF にして pytest → 9 本が落ちる（test_parse_b：test_fullwidth_header_and_digits、test_missing_boat_raises、test_unknown_venue_raises。test_parse_k：test_fullwidth_payout_labels、test_unknown_finish_code_raises、test_summary_race_without_detail_raises、test_summary_detail_consistency_raises、test_duplicate_payout_key_raises、test_empty_file_and_structure_errors）。パーサー自体は LF でも動く（test_parse.py はすべて通る）
- 選択肢：(a) `.gitattributes` に `tests/fixtures/parse/*.TXT -text`（または binary）を書き、バイト列のままコミットする（推奨） (b) テスト側で改行を CRLF にそろえる（「元のファイルが CRLF」という確かめ方は意味を失う）

## 確認したこと（問題なし）
- parse_b / parse_k の dict のキーと型は SCHEMAS と一致。K だけの日・場全体の中止・B と K で場がずれる場合も `_combine` が埋める
- data/processed（読むだけ）：races 1476・entries 8856・results 8778・payouts 14629。race_id は一意で、他テーブルから races に無い race_id を指す行 0。results と entries の (race_id, boat) ごとの racer_id は全件一致。中止レースに results 無し、中止でないレースにはすべて results と単勝の払戻。canceled が null の行 0
- 既存コード（download・precheck・pagefetch・schedule・lzh・fetch）は不変。parse の解凍先（lzh.parent）とロック名（"lzh"）は download・precheck と同じ
- CLI：終了 2 の条件、未知の引数、遅延 import、stderr の形が download・odds・beforeinfo とそろう
- コミット対象：差分のファイルと 2 つの TXT だけ。tests/fixtures/real/・data/・config.yaml は .gitignore。合成フィクスチャの氏名は実 B に 1 件も無い。登番は 3011 からの連番で、実在の番号と数値が重なるものはあるが氏名とは対応しない。トークンやユーザーのパスは無い

## 確認できなかったこと
- pyarrow==26.0.1 に macOS・Python 3.14 用の wheel があるか
- 実行PC以外の git の core.autocrlf

## 本体の確認と判断
- `git config --show-origin --get-all core.autocrlf` → `C:/Program Files/Git/etc/gitconfig true`、`.gitattributes` なし、両フィクスチャとも `git hash-object` と `--no-filters` が違う（B: d551d1a… / ed0c416…、K: ccf0229… / 42fe837…）を確認
- (a) を採る。`.gitattributes` に `tests/fixtures/parse/*.TXT -text` を足して、W3 の implementer に戻す。完了の確かめ方：`git check-attr text` が unset、`git hash-object` と `--no-filters` が一致
