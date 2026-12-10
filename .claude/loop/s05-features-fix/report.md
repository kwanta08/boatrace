---
task: s05-features-fix
date: 2026-12-10
pc: 実行PC（DESKTOP-76T1CQK）
branch: feature/boatev（開始 ca746b3）
---

# 完了報告 — s05-features-fix（フェーズ 6 features の要判断 2 件の確定対応）

## プロンプト

`.claude/loop/s05-features-fix/brief.md` を、autonomous-dev-loop スキル、CLAUDE.md、`.claude/loop/ROADMAP.md` の規則に沿って最後までやる。依頼の中身は次のとおり。

- 利用者の決定（2026-12-10）を反映する
  1. 直近 10 走は「直近 1 年の窓の中の最後の 10 走」のまま。コードは変えず、記録だけ直す
  2. features の入力の読み出しを、日ごとのファイルの直接読みから `boatev.parse.read_processed` 経由に直す。必要なら `read_processed` に後方互換な任意引数（from / to など）を足してよい
- 既存の実データ 10 日分で、変更前後の features 出力がバイト単位で一致すること
- リーク防止テスト L1〜L9 を含む既存テストをすべて通す
- 2 件の決定を ROADMAP と s05-features の state・申し送りに記録する。s05-features-fix の state.md の要判断には載せない
- 同時に動いている長期取得（BoatEvFetchLong）に触れない
  - 取得コマンドを実行しない
  - `data/raw/` を読み書きしない
  - 長期分の parse・pageparse・features を実行しない
- 検証ゲートを通してから `feature/boatev` にコミットして push する
  - ゲートは ruff check、ruff format --check、回避策付きの pytest
  - 作成者は `git -c` で既存コミットと同じにする
- やらないこと
  - 特徴量の定義・計算・出力スキーマを変えない
  - フェーズ 7 以降に進まない
  - main にマージしない
  - 他の要判断に手を付けない

## 変更

plan は評価 1 周で承認した（`plan.md` rev 1.1）。work-item ごとに、implementer → 本体が検証を再実行 → code-reviewer の順で回した。最後に全体差分を 1 周評価した。依存は足していない。

- **W1 `read_processed` に `start` / `end` / `columns`**（implementer sonnet、評価 1 周で APPROVE、テストの小修正 1 回）
  - `boatev/parse.py`
    - `read_processed(data_dir, table, *, start=None, end=None, columns=None)` にした。
    - 引数なしは従来どおり。`*.parquet` を走査し、`.` 始まりを除いて名前順に読む。日付でない名前の `*.parquet` も読む。
    - 両端ありは、各日の `<YYYYMMDD>.parquet` のパスを組み、`is_file()` のものを古い順に読む。ディレクトリは走査しない。
    - 片方だけのときは、走査した結果から、名前が `YYYYMMDD.parquet` で日付として有効な範囲内のものだけを読む。
    - start > end は ValueError にした。
    - `columns` でその列だけを読む。スキーマに無い列名は ValueError。ファイルの中で列が欠けていれば、pyarrow の ArrowInvalid がそのまま上がる。ファイルが無いときは同じ列の 0 行の表を返す。
    - 判定用に `_name_date` を足した。
  - `tests/test_parse.py`（新設 5 本、既存は無変更）
    - `test_read_processed_date_range`：両端・片方だけ・同じ日・ファイルの無い範囲を確かめる。並び順と、全部読んで絞った結果との一致も見る。
    - `test_read_processed_bad_range`
    - `test_read_processed_columns`
    - `test_read_processed_missing_column_in_file`
    - `test_read_processed_bounded_does_not_scan`：glob・iterdir・scandir・listdir を禁止した状態で、両端指定の読み出しが通ることを確かめる。
- **W2 features の入力を `read_processed` 経由に**（implementer opus、評価 1 周で APPROVE）
  - `boatev/features.py`
    - `_read_rows` は `parse.read_processed(data_dir, table, start=日, end=日, columns=…)` で読む。
      - 結果が 0 行のときだけファイルの有無を確かめ、無ければ `FileNotFoundError` を投げる。
      - 消えた入力を、0 行の特徴量や空の履歴にしないため。D の入力ならその日のエラー、窓の日なら打ち切りで、従来と同じ扱いになる。
    - 次の 5 つは変えていない。
      - 呼び出し 5 か所と列の定数
      - メタデータの読み（指紋・飛ばし判定・k_proxy の元の照合）
      - 日付の列挙
      - 計算部
      - `FEATURES_VERSION`（"1" のまま）
    - features.py から `pq.read_table` を直接呼ぶ箇所は無くなった。メタデータを読む `pq.read_schema` の 2 か所は残る。
    - モジュール docstring の読み出しの説明を直した。
  - `tests/test_features.py`（新設 4 本、既存は無変更）
    - `test_inputs_read_via_read_processed`：read_processed の外で入力ファイルの `pq.read_table` が呼ばれたら失敗にする。呼び出しの表・日・列も確かめる。陽性対照あり。
    - `test_input_vanishes_before_read_is_day_error`
    - `test_window_day_vanishes_before_read_stops`
    - `test_read_rows_zero_rows_vs_missing`
- **記録**（本体）
  - `.claude/loop/ROADMAP.md`：次の箇所を直した。
    - updated
    - フェーズ 6 の行の状態
    - 71 行目の read_processed の説明（新しい引数）
    - 仮決めの行（直近 10 走は利用者決定）
    - 読み出しの行。旧「既知の妥協」の読み出しの部分を書き換えた
    - ループ外の直近 10 走（決定済み）
  - ROADMAP に「s05-features-fix で済んだこと」の節を新設した。
  - `.claude/loop/s05-features/state.md`：要判断の 2 件を「決定済み」と「決定済み・対応済み」にした。
  - `.claude/loop/s05-features/report.md`：要判断 1・2 と発見の節の仮決めに、2026-12-10 の決定を追記した。
  - `.claude/loop/s05-features/vault-notes.md`：ADR 0013 の status に決定を追記した。
  - この task の作業記録：`brief.md`・`state.md`・`plan.md`・`review-plan-1.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1.md`・この `report.md`
- **コミット**：下の「コミット」を参照

### コミット

- af84daf「features の入力を read_processed 経由で読み、read_processed に日付範囲と列の指定を追加（s05 の要判断 2 件の確定対応）」（`feature/boatev`、作成者は `git -c` で kwanta08。このPCの git 設定は変えていない）。push 成功（origin/feature/boatev = ca746b3..af84daf）
- 続けてこの報告と state の追記コミットを積んで push する

## 検証

- **検証ゲート**（本体が最後に実行）
  - `ruff check .`：All checks passed
  - `ruff format --check .`：全ファイル整形済み
  - `.venv\Scripts\python.exe -m pytest -q --tb=short -p no:cacheprovider --basetemp=C:/Users/81901/AppData/Local/Temp/boatev-pytest-base-s05fix`：**567 passed / 4 skipped**
    - 開始時は 558 passed / 4 skipped。W1 で 5 本、W2 で 4 本増えた。
    - skip の 4 件は既存のもの。欠場の実ページ 3 件（`tests/fixtures/real/pages/` に無い）と、precheck の実 B 1 件。
- **実データ 10 日分のバイト一致**
  - 対象は data/processed の 2023-12-09・2025-12-09・2026-11-09・2026-12-02〜08。data/raw とネットワークには触れていない。
  - 手順は次の 4 段階。
    1. 変更前に `data/processed/features/` の 10 ファイルをリポジトリ外（`%TEMP%/boatev-scratch/s05fix/features-orig/`）に退避し、sha256 を記録した。
    2. 変更前のコード（ca746b3）で `boatev features --from 2023-12-09 --to 2026-12-08 --force` を実行した。10 日書き出し・エラー 0・終了 0 で、sha256 が退避分と 10/10 一致した。書き出しが決定的であることの確認。
    3. **変更後のコードで同じコマンド（--force）を実行した。10 日書き出し（計 8,856 行）・エラー 0・終了 0・0.5 秒で、sha256 と `cmp` の両方で退避分と 10/10 バイト一致した。**
    4. 続けて force なしで実行し、10 日飛ばし・終了 0 を確認した。指紋は変わっていない。
- **評価**
  - plan は 1 周で APPROVE（fable）。指摘の「確認できなかったこと」に、事前の `is_file()` と read_processed の中の確認の間で 0 行に落ちる隙間の指摘があった。これを受けて、仮決め 5 を「0 行のときだけ確かめる」に直した。
  - W1 は 1 周で APPROVE（fable）。評価役が一時コピーで実装を 13 通り壊し、すべて新設テストで赤になった。参考 1 の並び順の assert と、本体が見つけた比較元の `[:48]` 切り詰めは、小修正で直した。片方だけ指定の経路を逆順にするとテストが落ちることを、本体が一時コピーで確かめた。
  - W2 は 1 周で APPROVE（fable）。評価役が一時コピーで `_read_rows` を 6 通り壊し、すべて赤になった。旧経路と新経路の行の一致も確かめた（実データ 10 日 × 5 通り、読むだけ）。
  - 全体差分は 1 周で APPROVE（fable）。実データ 7 テーブルで read_processed の 4 通りの呼び方が一致した。参考 2 件（s05 の vault-notes・report の古い記述）は記録に追記した。

### 要判断

- なし（brief の 2 件は利用者の決定どおりに対応した）
- 前からの要判断には手を付けていない。s05-features/state.md のまま。
  - grade の出典
  - 1 点の上限額（仮 1000 円）
  - Vault 転記先
  - git user 設定
  - pytest 残骸の削除
  - 欠場の表記確認

### 発見

- **「読み出し」はデータ行に限った（plan 仮決め 1）**
  - ファイルのメタデータの読みと対象日の列挙は、日ごとのファイルを直接見るまま。メタデータは指紋・飛ばし判定・k_proxy の元の照合に使う。
  - read_processed はメタデータを落とす設計で、parse・pageparse も `tables_up_to_date` を共有しているため。
  - これも read_processed に寄せるなら、メタデータを返す口を足す別の変更になる。出力は変わらない。
- **read_processed の「ファイルが無ければ 0 行」は features には危ない**
  - そのまま使うと、判定の後に消えた入力が 0 行の特徴量や空の履歴になる。
  - `_read_rows` は 0 行のときだけファイルの有無を確かめる形にした。
  - 残る隙間は「読む時点で無く、直後の確認までに作られた」場合だけ。評価役の計測では、`os.replace` 約 12,900 回の最中に `is_file()` が False になったことは 0 回。
- **走査の費用**
  - 2,600 ファイルのディレクトリで、glob＋全件 is_file は 80 ms/回、glob＋名前で絞ると 16 ms/回、パスを組んで is_file は 0.03 ms/回。
  - features は 1 日に 5 回読むので、glob で絞ると 7 年分で約 200 秒の上乗せになる。そのため両端ありは走査しない形にした（評価役の計測は 1 回約 95 µs）。
- **残したもの**
  - pageparse（`_read_rows`）と pagecheck（範囲の読み）は、日ごとのファイルを直接読むまま。今回の決定は features が対象。
  - ファイル名の日付の規則が 3 か所にある（`parse._name_date`・`features._DAY_NAME`・`pagecheck._file_date`）。`YYYYMMDD.parquet` に対する結果は一致する。
  - 拡張子が大文字（`*.PARQUET`）のファイルは、Windows では read_processed の経路ごとに扱いが違う。`_dest` は常に小文字なので、実運用では起きない。
  - ROADMAP の「s05-features-fix で済んだこと」に記録した。
- **ruff format --check は `.md` も数える**
  - ファイル数は開始時 119 で、作業記録の md を足すたびに増える。
  - md の中の python コードブロックも整形の対象になりうる。
- **一時コピーで pytest を回すときの注意**
  - コピーに requirements*.txt・.gitignore・実データのフィクスチャが無いと、`test_fixture_txt_kept_byte_exact` と `test_scaffold.py` の 3 本が落ちる。変更とは無関係。
- **モデル別の呼び出し**（昇格なし、flag によるモデル切り替えなし）
  - plan-reviewer：fable 1 回
  - implementer：sonnet 1 回＋続き 1 回（W1）、opus 1 回（W2）
  - code-reviewer：fable 3 回（W1・W2・全体）
- **Vault**：このPCの Vault に boatrace プロジェクトが無い（s02〜s05 と同じ）。新しい ADR は作っていない。ADR 0013 の status の更新は s05-features/vault-notes.md に書いた。
