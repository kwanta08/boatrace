---
task: s03-parse
date: 2026-12-09
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev
---

# 完了報告 — s03-parse（ROADMAP フェーズ 4 `parse`、spec 実装順序 6）

## 要判断

1. **races.grade の出典（新規）**：B にも K にもグレードの明示列が無く、10 日分・のべ 123 場の開催名にも SG/G1 等の文字は 0 件だった。parse では grade を常に null にし、開催名の全文を `event_name` 列に残した。開催名からの推定規則を決めるか（「周年記念」→ G1 等。BTS の周年記念のような例外がある）、公式サイトのページから取るかを決めてほしい。決まれば parse に足して `PARSE_VERSION` を上げ、全期間をローカルで再実行するだけで済む
2. **Vault への転記**（s02 から継続）：このPCの Vault に boatrace プロジェクトが無い。ADR 0006〜0008・Gotcha 3 件・session の下書きを `vault-notes.md` に置いた。開発PC の Vault `projects/boatrace/` に転記してほしい
3. **1 点の上限額**（spec「決めること」、s01 から継続）：`betting.bet_cap_yen` は仮置きの 1000 のまま
4. **このPCの git の作成者情報**（s02 から継続）：`user.name` / `user.email` は未設定のまま。今回も設定は変えず、`git -c` で既存コミットと同じ作成者（kwanta08）を指定してコミットした
5. **pytest の残骸の削除**（s02 から継続）：昇格した端末で `%TEMP%\pytest-of-81901` と `C:\Users\81901\boatrace\.pytest_cache` を消すまで、素の pytest は終了処理で終了コード 1 になる。判定は回避策コマンドで行った
6. **長期取得（ステップ 5）の開始可否**（継続）：このループでは始めていない。長期取得の後は `boatev parse`（引数なし）で全期間を変換できる。10 日分の実データに無かった表記（特払・不成立・返還など）に当たった日はエラーで止まるので、その日の TXT を見てパーサーに足す必要がある

## プロンプト

`.claude/loop/s03-parse/brief.md` を、autonomous-dev-loop、CLAUDE.md、ROADMAP の規則に沿って最後までやる。依頼の中身は次のとおり。
- `boatev parse` を実装する：Shift_JIS・全角数字・全角スペースを正規化し、B → races / entries、K → races（気象）/ results / payouts を Parquet で `data/processed/` に出す。連結列は桁数指定の正規表現で切り出す。入力は `[BK]YYMMDD.TXT` の形だけ（`lzh.extracted_txt` で引く。`.extract-*`・`.part`・precheck・`.locks`・pages は対象外）
- テスト：合成フィクスチャで値を照合（払戻金、欠場・失格・F/L）。`tests/fixtures/real/lzh/` の実ファイルでの照合も skip させずに通す。Parquet 用の依存は pyproject.toml と requirements に `==` で固定する
- 実データ（data/raw の 10 日分）で parse を実行して、行数・キー・払戻の数件照合まで確かめてよい
- 検証ゲート（ruff check・ruff format --check・回避策つき pytest）を通してから `feature/boatev` にコミットして push する（作成者は `git -c` 方式、push が認証で詰まれば速やかに諦める）。ROADMAP のフェーズ 4 の状態と申し送り、報告と state を作業フォルダに残す
- やらないこと：フェーズ 5 以降、ネットワークからの取得（LZH・ページ）、長期取得、学習期間の確定、テスト期間でのバックテスト、自動投票、main への merge

## 変更

plan は評価 3 周で承認（`plan.md` rev 3。承認後の変更は末尾の「実装時の変更」）。work-item ごとに implementer（sonnet）→ 本体がテストを再実行 → code-reviewer（opus）の順で回し、W1 の評価と W2 の実装、W2 の評価と W3 の実装を並行させた。

- **W1 B パーサー**（評価 2 周。R1 は MAJOR 2：壊れた構造を黙って通す、cp932 で読んでいることをテストが確かめていない）
  - `boatev/textnorm.py`（新規）：`decode_official`（cp932 で復号し NFKC）、`ParseError(message, line_no)`
  - `boatev/parse_b.py`（新規）：`VENUES`（24 場）と `parse_b`。レース見出し（全角の 1R〜9R、`進入固定`、空白入りのレース名）、選手行は級別の後を固定幅（全国勝率 5・全国2率 6・当地勝率 5・当地2率 6・モーターNO 3・モーター2率 6・ボートNO 3・ボート2率 6 文字）の正規表現で切る（`31.98147` → 31.98 と 147、`123100.00123` も可）。ファイル全体と場ブロックの構造検査（STARTB・FINALB、NNBBGN と同じ jcd の NNBEND、jcd の重複、レース 0 件の場）。6 艇そろわないレースは ParseError
  - `tests/test_parse_b.py`（30 本）と合成 B `tests/fixtures/parse/B260115.TXT`（架空の氏名・値、cp932・CRLF、cp932 固有の「～」「髙」入り）
- **W2 K パーサー**（評価 2 周。R1 は MAJOR 1：「要約表では中止なのに詳細あり」の検査をテストが実際には通っていなかった）
  - `boatev/parse_k.py`（新規）：`parse_k`。気象・results（着の記号 01〜06・F・L0・L1・K0・K1・S0・S1・S2、同着、ST の符号、レースタイムを秒に）・payouts（7 券種、複勝の複数組、券種名の無い継続行）。要約表（`[払戻金]`）でレースの一覧を作り、詳細ブロックか中止のどちらかであること、詳細があれば要約表にも行があることを確かめる。1 レースの中止と場全体の中止（詳細ブロック 0 個）を正常に扱う。B と同じ構造検査
  - `tests/test_parse_k.py`（21 本）と合成 K `tests/fixtures/parse/K260115.TXT`（F 2 艇・L0・L1・K0・K1・S0〜S2・同着・1 レースの中止・場全体の中止・無風 0m・進入固定・全券種）
- **W3 組み立て・Parquet・走査・解凍・CLI・依存**（評価 1 周で APPROVE）
  - `boatev/parse.py`（スタブを置き換え）：日付の列挙（TXT と LZH の名前の和集合）、日・種別ごとの TXT の確保（TXT が無い・読めない日は lzh ロックを取って `extract_lzh`、読めず LZH も無い日はエラー）、B と K の結合、一意性の検査、指紋（B・K の TXT の sha256 と `PARSE_VERSION` を Parquet のメタデータに）で飛ばす、`.` で始まる一時ファイルからの置き換えで `data/processed/<table>/<YYYYMMDD>.parquet` に書く、`read_processed`、`run_parse`（日単位のエラー、終了コード 0 / 1 / 130）
  - `boatev/cli.py`：`boatev parse [--from] [--to] [--force] [--config]`（`--from` > `--to`・設定エラーは終了 2）
  - `pyproject.toml` に `pyarrow`、`requirements.txt` に `pyarrow==26.0.1`（偵察中に PyPI から wheel だけを入れた。numpy は不要）
  - `tests/test_parse.py`（35 本）、`tests/test_parse_real.py`（11 本、実 LZH 8 本を 7z で tmp に解凍して照合）、`tests/test_cli.py`（parse の 8 本を追加、`IMPLEMENTED` に parse）
- **全体**（評価 2 周。R1 は MAJOR 1：合成フィクスチャの CRLF が `core.autocrlf=true` のコミットで LF に変わり、LF で展開する PC では 9 本が落ちる）
  - `.gitattributes`（新規）：`tests/fixtures/parse/*.TXT -text`。回帰テスト `test_fixture_txt_kept_byte_exact`
- **作業記録**：`.claude/loop/ROADMAP.md`（フェーズ 4 を完了に、s03 の申し送り、ループ外に grade の出典）、`.claude/loop/s03-parse/`（state.md・plan.md・review-*.md 10 本・report.md・vault-notes.md）

## 検証

- 検証ゲート（2026-12-09、コミット前の最終状態）
  - `.venv\Scripts\python.exe -m ruff check .`：All checks passed
  - `.venv\Scripts\python.exe -m ruff format --check .`：80 files already formatted
  - `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-main`：**379 passed, 1 skipped**（開始時点は 275 passed / 1 skipped）
    - skip の 1 件は s01 の既存テスト `test_real_b_file_venue_detection`（開発PC にしか無い `b261001.lzh` を名指し）。`tests/test_parse_real.py` の 11 本は skip されずに通った
    - 回避策の basetemp は s02 の `boatev-pytest-base` ではなく本体専用の `boatev-pytest-main` を使った（並行するエージェントと同じ basetemp だと消去が衝突するため。テスト内容は同じ）
- 実データでの parse（ネットワークなし、data/raw の 10 日分：2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08）
  - `boatev parse --config config.yaml`：10 日・書き出し 10・エラー 0・終了 0、0.5 秒。もう一度実行すると 10 日とも飛ばし・終了 0、0.3 秒。`data/processed` に 40 ファイル（4 テーブル × 10 日）
  - 行数：races 1,476・entries 8,856・results 8,778・payouts 14,629。どの日も races の数が B のレース見出しの数と一致、entries = 6 × races、results = 6 × 中止でないレース（中止は 12-02 のびわこ全 12 R と 12-06 の福岡 12R）
  - キー：race_id は全件 12 桁・一意で、date・jcd・rno と一致（全体評価でも、他テーブルから races に無い race_id を指す行が 0 件、results と entries の racer_id が全件一致することを確認）
  - 払戻：リポジトリ外に独立に書いた照合スクリプトで、10 日分の全レースの単勝と 3連単を K の詳細から拾い直して突き合わせ、不一致 0。実ファイルのテストでは実 K 4 日分の要約表の 4 券種が詳細の払戻と一致
  - 抜き取り（元の K テキストと目で照合して一致）：福岡 12/8 4R の単勝 5 = 880 円・2連単 5-3 = 5,490 円（人気 14）・3連単 5-3-2 = 16,360 円（人気 39）、宮島 2023/12/9 5R の同着（3 着 2 艇、3連単・3連複が各 2 行）、平和島 2023/12/9 3R の F 2 艇（ST -0.01、着順 null）、福岡 12/6 6R の L0（ST 1.14）、福岡 12/6 12R とびわこ 12/2 の中止（canceled=True、気象 null、results なし）

## コミット

- `734d801` 番組表 B・競走成績 K を Parquet にする parse を追加（spec ステップ 6）。`feature/boatev` に push 済み（936931e..734d801）。合成フィクスチャのブロブが CRLF のまま入ったことを `git rev-parse HEAD:<path>` で確認（ed0c416… / 42fe837…）。続けて、この報告に push 結果を追記するコミットを積んでいる。main への merge は利用者が行う

## 発見

- **偵察で見落としたもの**：場全体の中止（K261202 のびわこ：要約表が全 R 中止で詳細ブロック 0 個）と、同着のときの要約表の継続行。plan 評価 R1 で判明し、合成フィクスチャと実ファイルのテストに入れた
- **仮決めした解釈**（plan.md の仮決め 1〜15 と「実装時の変更」）：出力は 1 日 1 Parquet、入力の sha256 と `PARSE_VERSION` で飛ばす、未知の形は日単位のエラー、parse は TXT が無い・読めない日に LZH を解凍する（spec「システム構成」の文どおり。7z が無いのは解凍が要る日だけのエラー）、grade は null、spec に無い列（event_name・entry_fixed・canceled・racer_id・status_code）、st は F なら負、bet_type は英語コード、close_time は time32[ms]（Parquet が秒単位の TIME を持てないため）
- **残した妥協**：大文字小文字を区別する FS で、TXT が消えて大文字名の `.LZH` だけが残る日は「無い」扱いになる（download は小文字名で保存し、Windows・既定の APFS では起きない）。pyarrow 26.0.1 の macOS・Python 3.14 用 wheel は未確認（開発PC は Windows）。`schedule.py` の B 走査（pagefetch が使う）と新しい B パーサーは別実装のまま（挙動を変えないため。テストでレース集合の一致を確かめている）
- **ループの中で見つけたこと**：並行するエージェントが同じ `--basetemp` で pytest を走らせると、一時ディレクトリの消去が衝突して PermissionError の ERROR になる（以後エージェントごとに分けた）。implementer の「cp932 で 0xFBFC は不正」という報告は誤りだった（0xFBFC も 0xEEE0 も「髙」。テストは 0xEEE0 を使い、検出力は同じ）。本体の照合スクリプトの不具合（NFKC 後の「3連複」が数字で始まり、券種の切り替えを取りこぼす）で一度不一致 1 と出たが、パーサーの出力は正しかった
- **合成フィクスチャの登番**は式で作った架空の番号（3011〜3706）で、実在の登番と数値が重なるものがある。氏名・成績とは結びつかないので変えていない
- **ネットワーク**：pyarrow の導入で PyPI に 1 回アクセスした（依存の取得のみ）。boatrace のサイト（LZH・ページ）には一切アクセスしていない
- **Vault**：ADR 0006（出力の置き方と指紋）・0007（未知の形は日単位のエラー）・0008（grade は null）、Gotcha 3 件（並行 pytest の basetemp、K のレース数が B より少ない／3連複の継続行、CRLF フィクスチャ）、session を `vault-notes.md` に下書きした（要判断 2）
- **評価の周回数**：plan 3 周（MAJOR 5 → 1 → APPROVE）、W1 2 周、W2 2 周、W3 1 周、全体 2 周。flag によるモデル切り替えはなし
