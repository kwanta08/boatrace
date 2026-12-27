---
updated: 2026-12-27（s28-odds-decay-shadow 完了）
plan: max
spec: docs/spec.md
branch: feature/boatev
---

# ROADMAP — boatev

仕様の正は `docs/spec.md`。フェーズは spec「実装順序」（ステップ 1〜14）に沿って並べ、大きいステップは分けた。
各フェーズの作業ファイルは `.claude/loop/<TASK>/`（state.md / plan.md / review-*.md）。

## 共通の前提（全フェーズ）

- PY: `C:/Users/yoshi/boatrace/.venv/Scripts/python.exe`（3.14）。検証ゲート = `ruff check .` + `ruff format --check .` + `pytest`
- このPCは開発PC（2026-10-24 利用者指示）。取得・学習・当日運用の本番は実行PC
- テストはネットワークに出ない（HTTP はモック）。開発PCからの実サイト取得は LZH の動作確認（数週間分まで）だけ。オッズ・直前情報ページには一切アクセスしない
- アクセス間隔：LZH 2 秒、オッズ・直前情報 3 秒以上。並列化しない。間隔はコードで強制し、テストで確かめる。取得済みは飛ばす（当日・前日分のみ上書き、spec「データ仕様」）
- `data/` `models/` `reports/` `config.yaml` `tests/fixtures/real/` はコミットしない。実データのサンプルは `tests/fixtures/real/`（実行PCから手で持ってくる、無ければ skip）、合成フィクスチャは `tests/fixtures/` にコミット可
- テスト期間（spec「検証」）のデータでバックテストを実行しない（利用者が実行PCで一度だけ）
- 自動投票・投票サイトへのログインは実装しない（spec も求めていない）

## フェーズ

| # | TASK | 仕様の該当節 | 受入基準 | risk | 前提 | ネット / 長時間 | 状態 |
|---|---|---|---|---|---|---|---|
| 1 | `scaffold`（→ `s01-scaffold-precheck` で実施） | 実装順序 1、前提と制約、システム構成 | ① `py -3.14 -m venv` → requirements-dev.txt で入り、空でないスモークテストと lint が緑 ② `config.yaml` を読む設定ローダ（パス・間隔・閾値・予算。7z パスはハードコードしない）と `boatev <cmd> --help` の CLI 骨格 ③ `.gitignore` が data/ models/ reports/ config.yaml tests/fixtures/real/ .env .venv を除外し、`config.example.yaml` をコミット | low | — | なし | 完了（2026-10-24） |
| 2 | `download` | 実装順序 2・3、データソース（B/K の LZH） | ① 日付範囲の B/K LZH を 2 秒間隔・直列で取得し data/raw/ に保存、取得済みは飛ばし中断後に再開できる（当日・前日分は再取得） ② 7-Zip を config のパスで subprocess 呼び出しして解凍（7z 不在時は明示エラー） ③ 2 秒間隔の強制をテストで確かめる（HTTP はモック）。合成した小さな B/K をフィクスチャにする。実サイトでの動作確認は数週間分まで | mid | 1 | ネット（LZH 数日〜数週間分） | 完了（2026-12-09、`s02-download-pagefetch`） |
| 3 | `pagefetch` | 実装順序 2・4、データソース（オッズ・直前情報） | ① 場・日付・R を指定して単勝オッズ・直前情報ページを 3 秒間隔で取得し生 HTML を保存、中断後に続きから再開（HTTP はモックでテスト、3 秒間隔の強制もテスト）② 事前確認スクリプト（過去日付のページを数件取得して保存）を用意し、実行は利用者が実行PCで行う ③ 取得時間の実測は実行PC | mid | 1 | なし（実サイトは実行PCのみ） | 完了（2026-12-09、`s02-download-pagefetch`。取得時間の実測は 1 日 2 場 × 2R の小規模のみ） |
| 4 | `parse` | 実装順序 6、データ仕様（races/entries/results/payouts）、データソースの注記 | ① Shift_JIS・全角を正規化し、B → races/entries、K → races（気象）/results/payouts を Parquet に出す ② 連結列（`57.14158` 型）を桁数指定の正規表現で切り出す ③ 合成フィクスチャで値を照合（払戻金、欠場・失格・F/L の扱い）。`tests/fixtures/real/` があれば実ファイルでも照合、無ければ skip | mid | 2 | なし | 完了（2026-12-09、`s03-parse`。2026-12-21 `s12-parse-k-fix` で長期データの未対応表記を修正し、全 2,535 日エラー 0・`PARSE_VERSION` "3"） |
| 5 | `pageparse` | 実装順序 7、データ仕様（odds_win/before_info） | ① 保存 HTML（`tests/fixtures/real/`、実行PCから持ってくる。無ければ要判断）→ odds_win（6 艇、snapshot、fetched_at）と before_info（source=page）② 欠場艇を判別できる ③ K からの before_info 代用（source=k_proxy、展示タイム・気象のみ）| mid | 3, 4 | なし | 完了（2026-12-09、`s04-pageparse`。欠場の表記は実例なしの仮定。2026-12-22 `s13-pageparse-odds-zero` で単勝 0.0（票数 0）などの未対応表記を直し、全期間 2,535 日エラー 0・`PAGEPARSE_VERSION` "2"） |
| 6 | `features` | 実装順序 9、特徴量設計とリーク防止の時点ルール 1〜6 | ① 特徴量表の各区分（枠・期別・機材・直前・相対値・履歴・場の特性）を作る ② リーク防止テスト：履歴・場の特性は前日までの K だけ（同日の前レースも使わない）、結果列（本番進入・ST・レースタイム）とオッズを使わない ③ 日付単位の分割ユーティリティ（同日が期間をまたがない） | high | 4, 5 | なし | 完了（2026-12-09、`s05-features`。2026-12-10 `s05-features-fix`：直近 10 走は 1 年の窓のままと利用者決定、入力の読み出しを `read_processed` 経由に修正。出力は不変。2026-12-22 `s15-grade-features`：grade を順序の符号（一般=0〜SG=4、推定不能は null）で追加、`FEATURES_VERSION` "2"、全期間 2,535 日エラー 0） |
| 7 | `train-fundamental` | 実装順序 10、モデル段階 1、検証（期間） | ① LightGBM 二値分類 → レース内 softmax、温度 T を検証期間の対数損失最小で決める ② モデルはテキスト形式、T は JSON で保存（pickle 不使用）③ 検証期間の対数損失と 10 区分の校正表を出す | mid | 6 | 学習は短時間（小データ） | 完了（2026-12-10、`s06-train-fundamental`。実データ学習は検証期間 0 日のためデータ不足で未実施）。2026-12-22 `s16-train-valid`：展示系 5 列を `MODEL_EXCLUDED_FEATURES` で外し（44 列）、実データで学習。T = 1.3617、valid 対数損失 1.1986） |
| 8 | `train-blend` | 実装順序 11、モデル段階 2 | ① q = 正規化した 1/o、p* = 対数重み付け合成、α・β を条件付き最尤で推定（欠場艇を除いて正規化）② 合成後・モデル単体・市場だけの対数損失を比較表に出す ③ α・β を JSON 保存 | mid | 7 | なし | 完了（2026-12-11、`s08-train-blend`。実データ推定は検証期間 0 日のためデータ不足で未実施）。2026-12-22 `s16-train-valid`：実データで推定。α = 0.7563・β = 0.2999、合成 1.1935 / モデル 1.2008 / 市場 1.2602） |
| 9 | `betting` | 実装順序 12、買い目決定と資金管理 | ① EV・最低勝率・オッズ上限・1 レース 1 点・ケリー k=0.25・1 点上限（資金 2% と上限額）・100 円単位切り捨て ② 月 1 万円の上限を超える買い目を出さない、日次損切り（月予算の 10%）③ 境界値テスト | mid | 8 | なし | 完了（2026-12-12、`s09-betting`） |
| 10 | `backtest` | 実装順序 12・13、検証（評価指標・比較対象） | ① 回収率（控除込み＝実払戻ベース）・ベット数・的中率・最大 DD・月別収支・ブートストラップ 95%CI・オッズ帯別をレポート（HTML/CSV）② 比較対象（均等買い≈75%、1 号艇、市場 q だけ）③ テスト期間は一度だけ実行できる仕組み（ゲート 1 判定の記録）。ループ内ではテスト期間のデータで実行しない | mid | 9 | なし（本番データでの実行は利用者） | 完了（2026-12-13、`s10-backtest`。実データの valid 実行は検証期間 0 日・モデル未学習のためデータ不足で未実施。ゲート 1 は未実行＝利用者が一度だけ。2026-12-22 `s14-tokubarai-settle` で単勝特払いのレースを全艇 70 円で精算）。2026-12-22 `s16-train-valid`：実データの valid バックテストを実施（上限なし 140.1%・17,687 件、要判断あり。s16 節）） |
| 11 | `today` | 実装順序 14、当日の運用フロー | ① `today --prepare` と `today --race <場> <R>` で直前情報・オッズを 1 回ずつ取り、p・p*・EV・賭け金 or「見送り」を出す ② bets_log に追記（placed・実購入額の記録口、締切 5 分前オッズ T-5）③ 月予算・日次損切りを当日分にも適用 | mid | 3, 5, 9 | 実運用は利用者 | 完了（2026-12-14、`s11-today`。ゲート 1 判定の月予算上限外しも実施。today の実データ取得スモークは長期取得と競合するため未実施、実データの買い目確認はモデル未学習で未実施。2026-12-22 `s14-tokubarai-settle` で `--settle`・`--record` の単勝特払いを全艇 70 円で精算。2026-12-23 `s19-paper-prep-candidate-log`：上限・100 円未満で見送った行に候補艇・p*・EV・オッズを記録（bets_log に列 `candidate_boat`）。2026-12-23 `s21-paper-prep-today-smoke`：実データのスモークを実施（`--prepare`・`--race`・`--record`・`--status` が実データで最後まで動き記録された。締切前のオッズページの形に parse を合わせた）。2026-12-23 `s22-paper-prep-gate2-criterion2`：直前情報に展示が無いと `--race` は「展示前」と出して終了 3・何も記録しない（オッズは取らない）。2026-12-23 `s24-paper-trade-ops`：当日運用を 1 日分自動で回す `boatev autorun` とタスク `BoatEvPaperTrade`（毎朝 05:40）を追加、ペーパートレードは 2026-12-24 から自動運用。2026-12-24 `s25-weekly-balance-limit`：週次残高連動上限（週上限＝残高の 10%）を仮想残高で並行記録する `boatev weekly` を追加、autorun が一日の最後に回す。本判定は不変） |
| 12 | `s26-odds-decay-recording`（`today` の拡張） | 当日の運用フロー（オッズ減衰の記録） | ① `today --race` が判定時点の全艇の p・q・p\*・EV・T-5 オッズと状態・モデル版数を記録（買い・候補は bets_log と一致）② autorun が締切 10 分前・2 分前のオッズを記録だけのために取り（判定に使わない、取れない回は理由つき欠測）、取得時刻は T-10 < T-5 < T-2 < 締切 ③ 翌朝の精算で全艇の確定オッズを結合 ④ 本判定（子の引数・時刻・終了コード・表示）・既存の記録・モデル・設定は不変、記録拡張の失敗は本判定に影響しない | high | 11 | 実行PCのみ（ページ取得は 3 秒間隔・直列） | 完了（2026-12-25、`s26-odds-decay-recording`） |
| 13 | `s27-close-time-delay`（`today`・autorun の拡張） | 当日の運用フロー（締切の変更） | ① 直前情報・オッズのページの「締切予定時刻」の表から変更後の締切を読み、`today --race` が変更後の締切で検査・記録する（変更後の締切の 8 分より前は終了 4「まだ早い」、過ぎていれば終了 1）② スナップショットの T-10・T-2 を変更後の締切で取り直して置き換える ③ autorun が `--race` の子の後に締切一覧を読み直して今の締切を直し（未試行の初回は番組表の 7 分前のまま、試行後は変更後の締切で再試行）、順延・中止・締切済み・3 時間超・12 回で打ち切る ④ 締切の変更が無い日は既存の記録・標準出力・終了コード・子の並びが不変 | high | 11, 12 | 実行PCのみ（ページ取得は 3 秒間隔・直列。読み取りは保存済みのページだけ） | 完了（2026-12-27、`312fd73`） |
| 14 | `s28-odds-decay-shadow`（新規 `decay` コマンド、autorun の段） | 当日の運用フロー（オッズ減衰のシャドー補正） | ① `boatev decay --report` が 12/24〜12/26 の変化率の分布（買い 30 件の中央値 −66.2%、候補 262 件の −66.8% など）を 3 母集団・層別で再現する ② `--estimate` が候補の l から M1（中央値）・M2（12 セルを K=20 で縮小）の版 `params/v<N>.json` を書き、書いた版は変えない（完全な日でなければ推定しない。手動の `--allow-incomplete` だけ例外）③ 前夜に判定時点の記録だけから M0/M1/M2 の選別を書き、翌日に確定オッズで採点・集計する（確定オッズ・成績は選別の入力にしない）。正式版はゲート 2 の測定期間（〜2027-01-06）の全日が完全な日になった最初の `--update` が自動で作る ④ autorun の一日の最後に `decay --update` の段を 1 回足す（失敗は `[異常]` にしない、`shadow/decay/STOP` で止める）。本判定（bets_log・probs・snapshots・表示・賭け金・終了コード）、既存の子の並び・時刻・`まとめ:` は不変 | high | 12, 13 | なし（HTTP は出さない。記録の読み取りだけ） | 完了（2026-12-27、`07015a2`） |

## s01-scaffold-precheck で済んだこと・後続への申し送り（2026-10-24）

s01 は spec ステップ 1・2 をまとめて実施した（フェーズ 1 全体＋フェーズ 2・3 の一部）。後続で二重に作らないこと。

- 済み：`boatev/config.py`（role dev/exec、間隔の下限・nan/inf・timeout の検証、UA の `{version}`）、`boatev/fetch.py`（種別ごとの RateLimiter、`get_page` は role=exec 以外で `PageFetchForbidden`）、`boatev/lzh.py`（`download_lzh` 取得済みスキップ・`-lh?-` 確認・一時ファイル置換、`extract_lzh` 7-Zip）、`boatev/precheck.py`＋`boatev precheck`、実 LZH の受け口 `tests/fixtures/real/lzh/`
- フェーズ 2 `download`：①の日付ループと再開、当日・前日の再取得だけが残り。②③は lzh.py で済み。間隔の強制はプロセス内だけなので、再開を「コマンドを繰り返し呼ぶ」形にしない。1 プロセスで Fetcher を 1 つ
- フェーズ 3 `pagefetch`：②（事前確認スクリプト）は precheck で済み。`page_url`・`page_path` は precheck.py にあるので共通モジュールへ移す。保存名 `<jcd>_<rno>.html` は rno が 0 埋めなし → race_id（rno 2 桁）に合わせるか、ステップ 5 の長期取得前に決める
- フェーズ 4 `parse`：data/raw には `.extract-*`・`.part` が異常終了で残ることがあり、`data/raw/precheck/` に要約 JSON もある → `[BK]YYMMDD.TXT` の形だけ拾う。B の場マーカーは `NNBBGN`、K は `NNKBGN`（実ファイルで確認）。固定幅のため別の日でもファイルサイズが一致することがある
- フェーズ 9 `betting`：config は `budget.monthly_yen` が 10,000 を超えても受け付ける → 月 1 万円の上限はコード側でも強制する
- cli.py の precheck の既定値（`[1, 12]`、`2`）は precheck.py の定数と二重持ち（値は一致）
- 利用者の作業：実行PCで `config.yaml` を role: exec にして `boatev precheck --date <過去日> [--date ...]` を実行し、取得できる期間を確かめる。保存 HTML を `tests/fixtures/real/pages/` に持ってくる（フェーズ 5 のパーサー用）

## s02-download-pagefetch で済んだこと・後続への申し送り（2026-12-09、実行PC）

s02 はフェーズ 2・3 を実施した。作業記録は `.claude/loop/s02-download-pagefetch/`（plan.md・review-*.md・report.md・vault-notes.md）。

- 済み：`boatev download --from --to [--force]`（`boatev/download.py`。古い順、B→K、取得済みは飛ばす、当日・前日は取り直し、TXT が無い・読めない日は解凍だけやり直す、当日・前日の 404 は「未公開」）、`boatev odds|beforeinfo --from --to [--jcd] [--rno] [--force]`（`boatev/pagefetch.py`。新しい順、対象レースは B から、保存済みは飛ばす、HTTP 200 かつ title が合うときだけ保存、`--to` は今日より前）。共通部品 `boatev/pages.py`（`page_url`・`page_path`・`save_atomic`・`looks_like_page`・`migrate_legacy_names`）と `boatev/schedule.py`（`venues_from_b_text`・`races_from_b_text`・`read_b_races`）。precheck もこれらを使う
- 終了コード（download・odds・beforeinfo）：0 全部成功 / 1 エラーあり・連続 5 件の通信失敗（通信例外・403/429/5xx）で打ち切り・ロック中 / 2 使い方・設定・7z 不在（download）・role（odds・beforeinfo） / 130 Ctrl-C。再開は同じコマンドの再実行。precheck は s01 のまま：Ctrl-C は捕まえず（トレースバック）、7z 不在は LZH ごとのエラーで終了 1。ロック中・移行エラーは 1
- 重複（技術的負債、挙動の食い違いは無い）：連続失敗の判定（`_SERVER_SIDE_STATUS`・`MAX_CONSECUTIVE_FAILURES`）、Fetcher の引数の組み立て、移行結果の表示が download.py・pagefetch.py・precheck.py にある。移行結果の表示形式は precheck と pagefetch で違う
- 並列化しない：`fetch_lock(data_dir, "lzh"|"page")`（`data/raw/.locks/`、OS のファイルロック）。odds と beforeinfo は同時に走らない（片方はロック中で終了 1）。間隔の強制は従来どおりプロセス内の RateLimiter
- ページの保存名は `<jcd>_<rno 2 桁>.html` に変更（race_id の下 4 桁と同じ並び）。旧名 `<jcd>_<rno>.html` は odds / beforeinfo / precheck の開始時に自動で改名（実行PC の precheck 分 16 件を改名済み）
- 解凍の不具合を修正：`extract_lzh` が tempfile の作業ディレクトリを使っていたため、Python 3.13+ の Windows で解凍 TXT が保護 DACL になり、昇格プロセスで作ると通常権限から読めなかった。作業ディレクトリを素の mkdir に変更。実行PC の読めなかった TXT 8 件は download で解凍し直して解消。**取得・解凍・pytest は昇格した端末で走らせない**
- 実測（実行PC、2026-12-09）：LZH は 1 件あたり約 2.4 秒（取得＋解凍、1 週間 14 件で 33.6 秒）。ページは 1 件あたり平均 3.6〜5.2 秒（小規模。長期取得の見積もりはステップ 5 の最初の数日で測り直す）
- フェーズ 4 `parse`：`[BK]YYMMDD.TXT` の場所は `lzh.extracted_txt(data_dir, kind, date)` で引ける。B のレース見出しは NFKC 後 `^[ \t]*(\d{1,2})R\s`（1R〜9R は生で全角スペース＋全角数字）。`data/raw/.locks/` と `data/raw/pages/` は B/K の走査対象外
- フェーズ 5 `pageparse`：保存ページは UTF-8。title で種別を見分けられる（「オッズ（単勝・複勝）｜…」「直前情報｜…」）。precheck の保存は形を見ないので、precheck が保存したメンテナンス画面などは odds / beforeinfo が「保存済み」として飛ばす（パーサーで弾く）。存在しないレース・保存期間外のページが同じ title で返るかは未確認。実サンプルは実行PC の `tests/fixtures/real/pages/`・`tests/fixtures/real/lzh/` に置いた（git 管理外。開発PC には手で持っていく）
- 長期取得（ステップ 5、利用者）：`boatev download --from <開始> --to <今日>` のあと、`boatev odds --from <開始> --to <昨日>` と `boatev beforeinfo ...` を**順番に**（同時には走らない）。途中で止めても同じコマンドで続きから。B が無い日はページ側がエラーにするので、先に download を済ませる
- 既知の妥協：tests/test_cli.py の日付境界のテスト 3 本は 0 時をまたぐ瞬間に落ちうる。実 B に見出しの無い場（当日中止など）が現れると、正しい B でも odds / beforeinfo はその場をエラー（終了 1）にする

## s03-parse で済んだこと・後続への申し送り（2026-12-09、実行PC）

s03 はフェーズ 4 を実施した。作業記録は `.claude/loop/s03-parse/`（plan.md・review-*.md・report.md・vault-notes.md）。

- 済み：`boatev parse [--from] [--to] [--force]`（`boatev/parse.py`）。B・K の TXT（無い・読めない日は LZH を lzh ロックを取って 7-Zip で解凍）→ `data/processed/<table>/<YYYYMMDD>.parquet`（races / entries / results / payouts、1 日 1 ファイル）。読み出しは `boatev.parse.read_processed(data_dir, table)` を正とする（`*.parquet` だけ読む。pyarrow のディレクトリ読みでも可）。2026-12-10（s05-features-fix）からキーワード専用の `start`・`end`（ファイル名 `YYYYMMDD.parquet` の日付で両端含む。両端ありは走査せずパスを組む、片方だけは日付名のファイルだけ）と `columns`（スキーマに無い列名は ValueError）で絞れる。引数なしは従来どおり。パーサーは `boatev/textnorm.py`（cp932＋NFKC、`ParseError`）・`boatev/parse_b.py`・`boatev/parse_k.py`。依存に pyarrow==26.0.1（numpy 不要）
- 飛ばす条件：4 ファイルのメタデータの指紋（B・K の TXT の sha256 と `PARSE_VERSION`）が今の入力と一致する日。パーサーの出力を変えたら `PARSE_VERSION` を上げる（全日やり直し）。終了コード 0 全部成功 / 1 エラーあり / 2 使い方・設定 / 130 Ctrl-C
- 未知の形はその日のエラー（何も書かず既存の出力を残し、次の日へ）。10 日分の実データには特払・不成立・返還の表記が無かったので、長期取得の全期間を parse すると止まる日が出うる → その日の TXT を見てパーサーに足し、`PARSE_VERSION` を上げて再実行（**2026-12-21 `s12-parse-k-fix` で対応済み**。下の列の決めのうち欠場・中止・L の扱いは s12 節で更新）
- 列の決め（spec に無いもの）：races に event_name（開催名の全文）・entry_fixed（進入固定）・canceled（K の要約表で中止なら True、K が無ければ null）、results に racer_id・status_code（`F`・`L0`・`K1`・`S2` など）。grade は常に null（B・K に出典が無い → 要判断）（→ s07 で開催名から推定、s15 で特徴量に追加）。close_time は time32[ms]。st は F なら負（`F0.02` → -0.02）、L で時間があれば正、`L .`・`K .` は null。race_time は秒。finish は 1〜6、F/L/K/S は null（status に 1 文字目）、同着は同じ着順が 2 艇。payouts.bet_type は win / place / exacta / quinella / wide / trifecta / trio、combo は元の表記、同着は同じ券種に複数行
- フェーズ 5 `pageparse`：before_info の k_proxy は results.exhibition_time と races の気象（weather・wind_dir・wind_speed・wave）から作れる。K の欠場（K0/K1）は results に行があり status=K・展示と進入は null（s12 で更新：欠場でも K に展示タイムがあれば results には残す。k_proxy は従来どおり status=K なら null）
- フェーズ 6 `features`：results・payouts・races の気象は K（結果）なので、時点ルール 1・2 に従い前日までの分だけを使う（展示タイムと気象だけは直前情報の代用に使える）。K にだけあるレース（B が無い日など）は races にあり close_time・event_name が null、entries が無い。レースの集合を B 基準にするか決める
- フェーズ 10 `backtest`：欠場艇への単勝は返還（payouts には出ない、results.status=K で判別）。中止レースは races.canceled=True で results・payouts が無い（s12 で追加：レース不成立も canceled=True で、こちらは results が残り payouts が無い）
- テストの実サンプル：実行PC の `tests/fixtures/real/lzh/` に k231209（同着・F 2 艇・K0）、b261202・k261202（びわこ全 R 中止）、b261206・k261206（福岡 12R 中止）を追加した（git 管理外）。開発PC に手で持っていけば `tests/test_parse_real.py` が skip されずに走る
- 合成フィクスチャ `tests/fixtures/parse/*.TXT` は cp932・CRLF のバイト列のまま `.gitattributes`（`-text`）でコミットする（core.autocrlf=true の環境で LF に変わるとテストが落ちる）
- 並行して pytest を走らせるときは `--basetemp` をプロセスごとに分ける（同じだと消去が衝突して PermissionError）
- 既知の妥協：大文字小文字を区別する FS で、TXT が消えて大文字名の `.LZH` だけが残る日は「無い」扱いになる（download は小文字名で保存し、Windows・既定の APFS では起きない）。pyarrow 26.0.1 の macOS 用 wheel は未確認

## s04-pageparse で済んだこと・後続への申し送り（2026-12-09、実行PC）

s04 はフェーズ 5 を実施した。作業記録は `.claude/loop/s04-pageparse/`（plan.md・review-*.md・report.md・vault-notes.md）。

- 済み：`boatev pageparse [--from] [--to] [--force]`（`boatev/pageparse.py`、パーサーは `boatev/parse_pages.py`）。保存ページ `data/raw/pages/{odds,beforeinfo}/<日>/<jcd>_<rno 2 桁>.html` と parse の出力（results・races）→ `data/processed/odds_win/`・`before_info/<YYYYMMDD>.parquet`（1 日 1 ファイル、ページが無い日の odds_win は 0 行）。読み出しは `boatev.parse.read_processed(data_dir, "odds_win" | "before_info")`。スキーマは `boatev.pageparse.SCHEMAS`（`parse.SCHEMAS` とは別）。手順は `boatev parse` → `boatev pageparse`（逆でも、後で parse すると K の指紋が変わって pageparse がその日をやり直す）。照合レポートは `boatev pageparse --check [--from] [--to]`（`boatev/pagecheck.py`、書き出さない）
- 飛ばす条件：その日の全ページの中身の sha256・parse の K の指紋（K の sha256 と PARSE_VERSION）・`PAGEPARSE_VERSION` が一致する日。パーサーの出力を変えたら `PAGEPARSE_VERSION` を上げる。終了コード 0 / 1 エラーあり / 2 使い方・設定 / 130。`--check` は表を読めれば 0（不一致があっても 0）、読めなければ 1
- 列：odds_win = race_id, boat, snapshot（いまは常に `final`。「締切時オッズ」でないページはその日のエラー）, odds, fetched_at（ページファイルの mtime を秒に切り捨て、`timestamp[ms, tz=+09:00]`）。before_info = race_id, boat, exhibition_time, exhibition_course（スタート展示の並び順）, tilt, parts_changed（部品交換のラベルを `,` でつないだ文字列、交換なしは `""`、k_proxy は null）, weather, wind_dir（K と同じ 8 方位＋無風）, wind_speed, wave, source（`page` / `k_proxy`）, weather_as_of（spec に無い列。ページの「水面気象情報」の後ろ：`16:03現在`・`11R時点`、k_proxy は null）。出典はレースごとに 1 つ：直前情報ページがあれば page、無くて results があれば k_proxy（展示タイムは results、気象は races、他は null）
- 未知の形はその日のエラー（title 違い、レースの食い違い、表の欠け、6 艇そろわない、未知の値、オッズ 1.0 未満）。例外：K で中止（races.canceled=True）のレースのページは飛ばして数える。実データ（44 ページ）に無かった形：オッズの欠場表記（「欠場」と仮定）、票数 0 の艇、中止・存在しないレースのページ、1000 倍以上のオッズ、雪・霧の表示、2R〜11R のページ。長期取得の全期間を pageparse すると止まる日が出うる → そのページを見て parse_pages.py に足し、`PAGEPARSE_VERSION` を上げて再実行 → **2026-12-22 `s13-pageparse-odds-zero` で長期取得の全期間に対応**（単勝 0.0＝票数 0 は行を作らない、1000 倍以上の整数表示、風向の画像が空、スタート展示が丸ごと空・最後の空きの行、天候「その他」「台風」、K 未登録で日付タブが「中止」の場日。s13 節）
- **ページの気象は同じレースの K ではなく「時点の合う K のレース」の値**：N レースのページ（「(N−1)R時点」）は K の N−1 レース、1R のページ（「HH:MM現在」）は K の最終レース（締切より後）と 4 項目とも 22/22 で一致。風向は `is-wind<W>` と会場の図の向き `is-direction<D>` から 方位 = ((W−D)×22.5°+180°) mod 360（W=17 は無風）で、この比較で 22/22。長期取得後に `--check` の (c1) で確かめ直す
- フェーズ 6 `features`：(1) 1R の page の気象は締切より後の値（使わない、または K の値に置き換えるなどを決める）(2) k_proxy の気象は「そのレースの時点」の K の値で、締切前に公開される page の値（前のレースの時点）より後の観測。同じレースの k_proxy と page の 4 項目一致は 5/22（`--check` の (c2)）なので、page と k_proxy を混ぜる期間の扱いを決める (3) 展示タイムは page と K が 132/132 で一致（時点ルール 4 の確認）(4) 展示進入・チルト・部品交換は page の期間だけ（k_proxy は null、時点ルール 3）
- フェーズ 6・8・10：欠場の確実な判別は results.status=K。odds_win の行の有無（`pageparse.absent_boats`、行のあるレースで行の無い艇）は spec の注記どおりの補助で、欠場の実ページが無く未検証。`--check` の (d) が「K なのに odds_win に行がある」艇を数える。単勝オッズ×100 と単勝払戻は 22 中 21 一致、残り 1 件は F の返還で払戻が再計算された（ページ注記「レース開始後の返還欠場等によるオッズの変動は反映されません」）（s13 注記：odds_win の行が無いのは欠場艇だけでなく単勝 0.0（票数 0）の出走艇も。全期間で 0.0 は 8,373 艇・すべて出走、欠場は全件「欠場」表記）
- フェーズ 11 `today`：`parse_pages.parse_odds_page` は final かどうかを返すだけなので締切前のページにも使える（T-5 の snapshot は today で扱う）。当日取ったページの「現在」は取得時点の気象で、過去ページの「現在」（最終レース）と意味が違う → `--check` の (c1) はその日を合わない扱いにする
- pyarrow のタイムゾーン：tz="UTC" はこの Windows（tzdata なし）で読み戻せない（ArrowInvalid）。固定オフセット `+09:00` を使う。timestamp の単位 s は Parquet を往復すると ms になる
- 実データ（2026-12-09）：pageparse 1 回目 10 日書き出し・エラー 0・0.5 秒、2 回目 10 日飛ばし・0.1 秒。odds_win 132 行（22 レース）、before_info 8,778 行（＝ results の行数。内訳は page 132・k_proxy 8,646）
- 既知の妥協：飛ばす日でも範囲内の全ページを読んで sha256 を取る（年 10 万ページで約 4 GB を毎回読む計算。長期取得後に遅ければ、mtime とサイズで先に絞る形を検討）。run_parse → run_pageparse を通す自動テストは無い（契約は parse の共有定数経由、実データで両順序を確認）
- 実サンプル：`tests/fixtures/real/pages/` の 6 件で `tests/test_parse_pages_real.py` が skip されずに通る。欠場のある実ページ（20231209 の 21_10・19_08、20261109 の 02_07）を置くと受け口テスト `test_real_absent_boat_pages` が走る（いまは 3 件 skip）

## s05-features で済んだこと・後続への申し送り（2026-12-09、実行PC）

s05 はフェーズ 6 を実施した。作業記録は `.claude/loop/s05-features/`（plan.md・review-*.md・report.md・vault-notes.md）。

- 済み：`boatev features [--from] [--to] [--force]`（`boatev/features.py`）。parse の entries・races・results と pageparse の before_info → `data/processed/features/<YYYYMMDD>.parquet`（1 日 1 ファイル、1 行 = entries の 1 行）。読み出しは `boatev.parse.read_processed(data_dir, "features")`。スキーマは `features.SCHEMAS["features"]`、列の一覧は `KEY_COLUMNS`（race_id・date・boat）・`FEATURE_COLUMNS`（49 列＝枠・期別・機材・直前 17、レース内相対値 22、選手の履歴 4、場の特性 6）・`META_COLUMNS`（weather_src・before_source、特徴量ではない）・`CATEGORICAL_COLUMNS`（jcd・wind_dir・grade）（→ s15 で grade を外し jcd・wind_dir）。K の履歴の集計は `boatev/history.py`、日付の分割は `boatev/split.py`（`split_by_date(table, include_test=False)`、期間は spec「検証」の仮置きの定数 `DEFAULT_PERIODS`。ステップ 8 で確定したら直す）
- 手順：`boatev parse` → `boatev pageparse` → `boatev features`。before_info が無い日・before_info が今の parse の K から作られていない日は features がその日のエラーにする（pageparse を先に／やり直す）
- 飛ばす条件：`boatev.features_version`（`FEATURES_VERSION`）と `boatev.features_inputs`（D の entries・races・before_info と、窓＝D−365〜D−1 の各日の results・races のメタデータの sha256）が一致する日。列の定義・計算を変えたら `FEATURES_VERSION` を上げる。終了コード 0 / 1 エラーあり（日のエラー、窓の日の K が読めないときは打ち切り）/ 2 使い方・設定 / 130
- 時点ルール：履歴・場の特性は D−365〜D−1 の K だけ（`History.snapshot(D)` は D 以降の日が入っていれば ValueError、runner は「D を作ってから D の K を足す」）。同日の K から使うのは展示タイム（before_info）と races の気象だけ。odds_win・payouts は読まない。気象（風向・風速・波高）は「締切前に公開される観測」：page（「NR時点」で N < rno、または「HH:MM現在」で時刻 ≤ 締切）→ k_prev（同じ場の前のレースの K）→ k_self（1R・前が全部中止のときは自分の K）→ null。天候は特徴量にしない（spec の表に無い）。リーク防止テストは `tests/test_features_leak.py` の L1〜L9
- 定義の仮決め（plan.md の仮決め 1〜14）：直近 10 走も 1 年の窓の中だけ（2026-12-10 利用者決定。コードはそのまま）、F・L・S の着順は 6、平均 ST は F・L を除く、欠場（K）は走に数えない、場×風向の 1 着率は艇番ごと、1 着率の窓も 1 年、ナイター＝同じ場日の最終締切が 18:00 以降、相対値は 1 = 最大（展示タイムだけ 1 = 最小）・同値は小さい方の順位・母集団は entries の 6 艇
- フェーズ 7 `train-fundamental`：features にラベルは無い → results と (race_id, boat) で突き合わせて finish=1 を 1 にする。欠場艇（results.status=K）と中止レース（races.canceled・results なし）は features に行があるので学習・softmax の正規化から除く。features の終了コードが 1 の範囲では、エラーの日に古い出力が残っている（読む前に終了 0 を確かめる）。データの最初の 1 年は履歴の窓が短い（2020 年前半はほぼ null）。grade は全行 null（出典は要判断）（→ s15 で順序の符号 一般=0〜SG=4 の int、推定不能は null）。カテゴリ列は整数の符号（級別 B2=1〜A1=4、風向 無風=0・北=1〜北西=8、場コード 1〜24）
- フェーズ 11 `today`：`build_day` は当日のページ（締切前の「HH:MM現在」・「(N−1)R時点」）の気象と展示をそのまま受けられる。runner は過去日向けなので、today では前日までの K で History を作って `build_day` を直接呼ぶ入口を作る
- 長期取得の後に確かめること：K の風向が 9 値（8 方位＋無風）以外の日はその日のエラーになる（parse_k は `\S+` で受ける）。ナイターの閾値 18:00 が薄暮・サマータイム開催で妥当か（場日ごとの最終締切の分布を見る）。2R〜11R のページの「NR時点」の形
- 実データ（2026-12-09、10 日分）：1 回目 10 日書き出し・8,856 行・エラー 0・0.5 秒、2 回目 10 日飛ばし・0.0〜0.2 秒。weather_src は k_prev 7,986・k_self 732（全部 1R）・page 66（12R）・null 72（12-02 びわこ全 R 中止）。page の気象＝K の N−1 レース 66/66。履歴・場の 6 列を素朴な全走査と全 8,856 行で突き合わせて食い違い 0
- 読み出し（2026-12-10 利用者決定、s05-features-fix で修正）：features の入力のデータ行は `read_processed(data_dir, table, start=日, end=日, columns=…)` で読む（それまでは `parse._dest` で直接読んでいた）。ファイルのメタデータ（指紋・飛ばし判定・k_proxy の元の照合）と対象日の列挙は日ごとのファイルを直接見る（read_processed はメタデータを落とすため）
- 既知の妥協：`--from/--to` を絞っても全期間の K のメタデータ（1 日 2 ファイル）を最初に読む。全期間（約 7 年）の所要時間は未計測（評価役の History 単体の試算は 7 年分で 78.5 秒・96MB）

## s05-features-fix で済んだこと（2026-12-10、実行PC）

s05-features-fix はフェーズ 6 の要判断 2 件を利用者の決定（2026-12-10）どおりに片付けた。作業記録は `.claude/loop/s05-features-fix/`（plan.md・review-*.md・report.md）。

- 直近 10 走：直近 1 年の窓の中の最後の 10 走のまま（s05 plan 仮決め 5 を正式決定）。コードは変えていない
- 読み出し：`boatev.parse.read_processed` にキーワード専用の `start`・`end`・`columns` を足し（引数なしの挙動は不変）、features の `_read_rows` を `read_processed(start=日, end=日, columns=…)` 経由にした。read_processed はファイルが無いと 0 行を返すので、`_read_rows` は 0 行のときだけファイルの有無を確かめ、無ければ FileNotFoundError（消えた入力を 0 行の特徴量や空の履歴にしない）。特徴量の定義・計算・出力スキーマ・`FEATURES_VERSION` は変えていない
- 実データ 10 日分（2023-12-09〜2026-12-08）：変更後の `features --force` の出力が変更前と 10/10 バイト一致（sha256・cmp）。force なしは 10 日飛ばし
- 残したもの：pageparse（`_read_rows`）と pagecheck（範囲の読み）は日ごとのファイルを直接読むまま（今回の決定は features が対象）。ファイル名の日付の規則が `parse._name_date`・`features._DAY_NAME`・`pagecheck._file_date` の 3 か所にある（`YYYYMMDD.parquet` に対する結果は一致）。拡張子が大文字のファイル（`*.PARQUET`）は Windows で read_processed の経路ごとに扱いが違う（`_dest` は常に小文字なので実運用では起きない）

## s06-train-fundamental で済んだこと・後続への申し送り（2026-12-10、実行PC）

s06 はフェーズ 7 を実施した。作業記録は `.claude/loop/s06-train-fundamental/`（brief.md・plan.md・review-*.md・report.md・state.md・vault-notes.md）。

- 済み：`boatev train [--config PATH]`（`boatev/train.py`・`boatev/cli.py`）と段階 1 の計算・保存・読み戻し（`boatev/model.py`）。依存に `lightgbm==4.6.0`・`numpy==2.5.5`・`scipy==1.18.1` を追加（`requirements.txt`・`pyproject.toml`）。`boatev/features.py` に鮮度確認の公開関数（`entry_dates`・`table_dates`・`stale_days`）と `_KDays(data_dir, *, before=None)` を追加
- 計算・特徴量：`MODEL_FEATURES` は `FEATURE_COLUMNS` から `grade`（全行 null の文字列）を除いた 48 列（→ s15 で grade を含む 49 列＝FEATURE_COLUMNS と同じ）、カテゴリ列は `MODEL_CATEGORICAL = ("jcd", "wind_dir")`、`LGB_PARAMS`（`objective="binary"`、`metric="binary_logloss"`、`deterministic=True` 等）、`NUM_BOOST_ROUND = 2000`、`EARLY_STOPPING_ROUNDS = 100`。`FundamentalModel.scores` は生スコア（対数オッズ、`raw_score=True`）、`softmax_by_race` で欠場艇・対象外を NaN としてレースごとに正規化し、`fit_temperature`（`β = 1/T` の凸最小化、`T ∈ [0.05, 20.0]`）で検証期間の対数損失最小の温度 T を決める。検証期間の対数損失（推定 T・T=1・一様）と等幅 10 区分の校正表（`calibration_table`）を標準出力と JSON に出す
- ラベルと鮮度ゲート：`train.label_rows` で中止レース（`canceled`）・results 無し（`no_results`）・results の行無し（`no_result_row`）・欠場艇 `status="K"`（`absent`）・対象艇に 1 着無し（`no_winner`）を除外し、F・L・S は対象（ラベル 0）、同着は両艇ラベル 1・対数損失の目標 `1/勝者数`。学習・検証期間の `entries ∪ features` の全日を `features.stale_days` で検証し、1 日でも古い／欠損／`entries` 無しなら終了 1 で何も書かない。`odds_win`・`payouts` とテスト期間のファイルは読まない（`split.DEFAULT_PERIODS` の `train`・`valid` のみ使用）
- 保存形式とフェーズ 8 `train-blend` への申し送り：`cfg.models_dir` に `fundamental.txt`（LightGBM 標準テキスト形式、UTF-8・LF バイト列）と `fundamental.json`（`format: "boatev.fundamental/1"`、`model_sha256`、`temperature`、`features`、`params`、`best_iteration`、`periods`、`data`、`valid` 指標・校正表、`allow_nan=False`）を原子的置換で保存（pickle 不使用）。フェーズ 8 は `model.load_fundamental(cfg.models_dir)`（sha256・features・T を検証）で読み戻し、`FundamentalModel.scores` / `win_probs` と `fundamental.json` の `model_sha256` で段階 1 との組を照合する。`boatev train` には段階 2（α・β）を同じコマンドに足す（現在は末尾に「段階 2（α・β）は未実装（フェーズ 8）」を出力）
- 実データのスモーク：`boatev train --config config.yaml` を 1 回実行し、検証期間（`2024-07-01〜2025-06-30`）の features が 0 日のため「データ不足」で終了 1、`models/` は未作成のまま（「データ不足で未実施」）。長期取得・長期分の `parse`/`pageparse`/`features` 実施後に利用者が実データ学習を行う
- 確認事項・既知の妥協：早期打ち切り（`EARLY_STOPPING_ROUNDS = 100`）は検証期間の `binary_logloss` で判定しているため、報告される検証期間の対数損失は打ち切り回数と T を同じ検証期間で決めた後の値となり楽観側に偏る（要判断に確認事項として記載。回数を固定するなら `model.py` の定数を変える）。実データ規模（学習 4.5 年・検証 1 年）の所要時間・メモリと macOS での cp314 wheel 有無は未確認

## s07-decisions で済んだこと・後続への申し送り（2026-12-10、実行PC）

s07 は s06 完了時点の要判断に関する利用者決定（2026-12-10）のうちコード変更・実ページ確認を伴う 3 件（W1〜W3）を実施した。作業記録は `.claude/loop/s07-decisions/`（`brief.md`・`plan.md`・`review-*.md`・`report.md`・`state.md`）。

- **決定 1-(b) 早期打ち切りの固定回数化（W1）**：`boatev/model.py` から検証期間による早期打ち切り（`EARLY_STOPPING_ROUNDS`・`valid_sets`・`lgb.early_stopping`）を廃止し、`NUM_BOOST_ROUND = 500` の固定回数で学習するよう変更した（現行上限 2000 からの見直し・`learning_rate=0.05` の標準的固定本数として仮採用。実データ学習が未実施のため実測根拠は無く、**実データ学習後に `NUM_BOOST_ROUND` を見直す**。→ 2026-12-22 `s16-train-valid` で実データの学習曲線を確認：valid の対数損失は 500 回まで少しずつ下がり悪化しないので、500 は仮採用のまま。s16 の report.md）。`boatev/train.py` の `fundamental.json`（`early_stopping: false`・`best_iteration == num_boost_round`・`valid.tuned_on_valid: ["temperature"]`）と標準出力で「温度 T のみ検証期間で決定」であることを明示。
- **決定 2-(a) `grade` の開催名からの推定（W2）**：`boatev/parse_b.py` に `GRADES = ("SG", "G1", "G2", "G3", "一般")` と `infer_grade(event_name)` を実装し（NFKC 正規化・明示表記・併催優先順・固定大会名・場外施設除外語［ASCII 単語境界・大小文字無視］＋`開設(\d{2,3})周年記念` 50 年以上・不明時は `None`）、`boatev/parse.py` の `PARSE_VERSION` を `"2"` へ更新した。既存実データ 10 日分（2023-12-09 / 2025-12-09 / 2026-11-09 / 2026-12-02〜08、計 1,476 レース）で `parse` を再実行し、エラー 0 で完了（`G1`: 168 [11.38%] / `G3`: 96 [6.50%] / `一般`: 216 [14.63%] / `null`: 996 [67.48%] / `SG`: 0 / `G2`: 0、全 60 種で誤分類 0）。
- **後続（`features`・フェーズ 8 以降）への申し送り**：
  - `boatev/features.py`（および `boatev/model.py` の `MODEL_FEATURES`）への `grade` 特徴量追加は本タスク対象外（→ s15 で実施。追加時は `features.py` 123 行目の旧コメント・`model.py` 297 行目の docstring も更新し、数値符号化と `FEATURES_VERSION` 更新を検討すること）。
  - `PARSE_VERSION = "2"` への更新に伴い、次回の `boatev pageparse` / `boatev features` 実行時は既存 10 日分を含む過去分も新 `PARSE_VERSION` の指紋で再計算される。
- **決定 3 1 点上限額**：`config.example.yaml` の `betting.bet_cap_yen: 1000` は変更なしで確定。
- **決定 7 欠場レース実ページの取得と受け口テスト（W3）**：欠場 3 レース計 6 ページ（`20231209/21_10` 欠場 1、`20231209/19_08` 欠場 2、`20261109/02_07` 欠場 3 の `odds`・`beforeinfo`）を `boatev.pages` 経由で直接取得し（`boatev` 取得コマンド・`data/raw/` 不使用、3.5 秒間隔）、全 6 件 HTTP 200・`looks_like_page=True` で `tests/fixtures/real/pages/` へ保存。`tests/test_parse_pages_real.py::test_real_absent_boat_pages` 3 件が初回から通過（実 HTML 表記は `<td class="oddsPoint is-miss is-fColor1">欠場</td>`、直前情報 `<tbody class="is-fs12 is-miss">`・`&nbsp;`・スタート展示除外で `parse_pages.py` の仮定どおりだったためパーサー本体は変更不要、実表記をカバーする合成・実テストを補強）。

## s08-train-blend で済んだこと・後続への申し送り（2026-12-11、実行PC）

s08 はフェーズ 8（`train-blend`）を実施した。作業記録は `.claude/loop/s08-train-blend/`（`brief.md`・`plan.md`・`review-plan-1.md`・`review-code-W*-1.md`・`review-code-all-1.md`・`report.md`・`state.md`）。

- **済み（`boatev/blend.py` 新設、`boatev/train.py`・`boatev/cli.py` 更新）**：
  - 市場勝率 `market_probs(odds, groups, mask=None)`：欠場艇（`mask=False`）を `NaN` として除き、対象艇（`odds >= 1.0`、元返し `1.0` や 1〜5 艇へ減少したレースを含む）の `1/o` をレース内で合計 1 に正規化。
  - 合成勝率 `blend_probs(p, q, groups, alpha, beta, mask=None)`：`p* ∝ exp(α log max(p, P_FLOOR) + β log max(q, P_FLOOR))` をレース内で最大値シフトして softmax 正規化（`mask=False` は `NaN`）。
  - 条件付き最尤推定 `fit_blend(p, q, y, groups, mask=None)`：解析勾配付き L-BFGS-B（初期値 `INIT_PARAMS = (0.5, 0.5)`、境界 `ALPHA_MIN..ALPHA_MAX = 0.0..20.0`・`BETA_MIN..BETA_MAX = 0.0..20.0`）で検証期間のレース単位負の対数尤度（同着は目標 `1/勝者数`）を最小化し、参照点 `(0,1)`・`(1,0)`・`(0,0)` 比較と定数特徴時の縮退分岐により `blend <= min(model_only, market_only, uniform)` を保証。`alpha < ALPHA_NEAR_ZERO`（`0.05`）で `alpha_near_zero=True`（市場に何も付け加えていない可能性を注記）、上限張り付き（相対 `1e-3` 以内）で `at_upper_bound=True` を返す。
  - 比較表 `compare_log_loss`・`_print_blend_comparison`：合成後（`blend`）・モデル単体（`model_only`）・市場だけ（`market_only`）・一様（`uniform`）と市場比差分（`blend_minus_market`・`model_minus_market`）を標準出力と JSON に出力し、同じ検証期間で推定した後の値であるため楽観側に偏る旨（`OPTIMISTIC_BIAS_NOTE`）を明示。
  - 保存・読み戻し `save_blend`・`load_blend`：`cfg.models_dir/blend.json`（`format: "boatev.blend/1"`、`allow_nan=False`、`ensure_ascii=False`、UTF-8 LF、`.` 始まり一時ファイル + `fsync` + `os.replace`、pickle 不使用）。段階 1 の `model_sha256` および `temperature` を記録し、`load_blend`（既定 `verify_fundamental=True`）で `model.load_fundamental(models_dir)` との組一致を検証（不一致・不正 JSON・`FundamentalModelError` は `BlendModelError`）。
- **`boatev train` 段階 2 統合と終了コードの意味**：
  - 段階 1（学習・温度 `T` 決定・`fundamental.txt` / `fundamental.json` 保存）完了後、`model.load_fundamental(cfg.models_dir)` で読み戻し検証し、検証期間（`valid`）の `odds_win`（`snapshot="final"`）のみを読み `align_valid_odds` で突合する（`no_odds` / `incomplete_odds` を除外艇数として集計し、対象艇の欠損・非有限・`1.0` 未満・重複は `TrainDataError`）。学習期間・テスト期間の `odds_win`、`payouts`、テスト期間の全ファイルは一切開かない。
  - 終了コード：`0` 段階 1・2 とも成功 / `1` データ不足またはエラー（**段階 2 がデータ不足またはエラーで失敗した場合、保存済みの段階 1 成果物は保持したまま `blend.json` を書かず［既存の `blend.json` も保持して］終了 `1` を返す**）/ `2` 使い方・設定エラー / `130` Ctrl-C。
- **実データ推定の実施可否**：`.venv/Scripts/python.exe -m boatev train --config config.yaml` を 1 回実行し、検証期間（`2024-07-01〜2025-06-30`）の features が 0 日のため「データ不足」で終了 `1`、`models/` 未作成（「**データ不足で未実施**」）。長期取得・長期処理の完了後に利用者が `boatev train` を実行して実データでの段階 1・2 学習を行う。
- **フェーズ 9（`betting`）・10（`backtest`）・11（`today`）への申し送り**：
  - 推論時は `fm = model.load_fundamental(cfg.models_dir)` と `bm = blend.load_blend(cfg.models_dir, fundamental=fm)` で段階 1・2 の組を検証して読み戻し、`p = fm.win_probs(table, mask)`、`q = blend.market_probs(odds, groups, mask)`、`p_star = bm.predict_probs(p, q, groups, mask)` で合成勝率 $p^*$ を得る。
  - 既存申し送り再掲：実データ学習後に `boatev/model.py` の `NUM_BOOST_ROUND = 500` を実測に基づき見直すこと（→ s16 で学習曲線を確認、500 は仮採用のまま）。`boatev/features.py`・`boatev/model.py` の `grade` 特徴量追加は依然別タスク（現状 `MODEL_FEATURES` は `grade` 除外の 48 列）（→ s15 で実施、49 列）。

## s09-betting で済んだこと・後続への申し送り（2026-12-12、実行PC）

s09 はフェーズ 9（`betting`）を実施した。作業記録は `.claude/loop/s09-betting/`（`brief.md`・`plan.md`・`review-plan-1.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1.md`・`report.md`・`state.md`）。

- **済み（`config.example.yaml`・`boatev/config.py` 更新、`boatev/betting.py` 新設）**：
  - 設定確定と値域検証：`config.example.yaml` の `betting.bet_cap_yen: 1000` の「仮置き」コメントを `# 2026-12-10 確定（spec「決めること」）` へ更新。`boatev/config.py` に `MONTHLY_YEN_MAX = 10_000` を追加し、`load_config` で `betting.*`・`budget.*` 全 9 項目の有限値・整数・`bool` 拒否・値域（`1 <= monthly_yen <= 10_000` 等）を検証して違反時に `ConfigError` を送出するよう強化（`tests/test_config.py` に 83 ケース追加）。
  - 買い目決定・資金管理純粋モジュール `boatev/betting.py`（691 行、標準ライブラリ＋`Config` のみ、pickle/joblib 不使用）：
    - 定数・見送り理由：`MONTHLY_BUDGET_HARD_CAP_YEN = 10_000`、`VALID_BOATS = (1..6)`、`SKIP_DAILY_STOP_LOSS` / `SKIP_MONTHLY_BUDGET_EXHAUSTED` / `SKIP_NO_VALID_RUNNERS` / `SKIP_NO_QUALIFYING_CANDIDATE` / `SKIP_BELOW_MIN_UNIT`。
    - 不変 dataclass（`frozen=True`）：`BettingRules`（`from_config`, `effective_monthly_yen`, `daily_stop_loss_yen`）、`CandidateBet`、`BudgetState`（`initial`）、`BetDecision`。
    - 純粋計算・状態遷移関数：`kelly_fraction`（`Decimal` で元返し `o <= 1.0`・`EV <= 1.0` は `0.0`）、`select_candidate`（`mask=False` / `None` / `NaN` 除外、`EV >= 1.10`・`p* >= 0.05`・`1.0 < o <= 50.0`・最大 EV 1 点・`(ev, p_star, -boat)` 決定論的タイブレーク）、`compute_stake_yen`（ケリー額・資金 2%・上限額・月残予算上限を適用し `unit_yen=100` 円単位切り捨て）、`advance_date`・`is_daily_stopped`・`remaining_monthly_yen`・`decide_bet`・`apply_bet`・`settle_bet`。
- **定義の明文化（plan 4 節 1〜3）**：
  - **資金（`bankroll_yen`）**：現在の運用資金残高（非負整数円）。`BudgetState.initial(rules, *, bankroll_yen=None)` で省略時は `rules.effective_monthly_yen`（10,000 円）、`BudgetState.initial` や `decide_bet(..., bankroll_yen=...)` で呼び出し側が上書き可能。
  - **月 1 万円上限（`monthly_yen`）**：カレンダー月 `(YYYY, MM)` ごとの購入総額累計 `monthly_spent_yen` が `10,000` 円を超えないこと（損失ベースではなく購入総額ベース、返還時も購入累計は戻さない安全側）。残予算が希望賭け金未満なら残予算へ切り下げて `unit_yen` で切り捨て、`remaining_monthly_yen < unit_yen` なら `SKIP_MONTHLY_BUDGET_EXHAUSTED` で見送る。`boatev/config.py::MONTHLY_YEN_MAX` と `boatev/betting.py::MONTHLY_BUDGET_HARD_CAP_YEN` / `effective_monthly_yen` / `apply_bet` で二重強制。
  - **日次損切り（`daily_stop_fraction`）**：停止閾値は `Decimal(effective_monthly_yen) * Decimal(str(daily_stop_fraction))` で厳密計算（既定 1,000 円）。当日実現損益 `daily_pnl_yen` の損失 `-daily_pnl_yen >= threshold` で `daily_stopped = True` にラッチし、同日中の後続勝ち精算でも解除しない。翌日（同月）で `daily_pnl_yen`・`daily_stopped` のみリセット、月替わりで `monthly_spent_yen` もリセット、日付逆行は `ValueError`。
- **フェーズ 10（`backtest`）・フェーズ 11（`today`）への申し送り**：
  - `decide_bet -> apply_bet -> settle_bet` の純粋状態遷移（または部品関数 `select_candidate` / `compute_stake_yen`）を両フェーズで共通利用する。`bets_log` の永続化はフェーズ 11 の範囲。
  - 実データでの買い目生成は段階 1・2 モデルが未学習のため未実施（`tests/test_betting.py` 22 本の合成・境界値・性質テストで検証）。
  - 既存申し送り再掲：`docs/spec.md:246` の `- [ ] 1点の上限額（月の上限は1万円に決定）」は未チェックのまま残存（本フェーズ対象外）。

## s10-backtest で済んだこと・後続への申し送り（2026-12-13、実行PC）

s10 はフェーズ 10（`backtest`、spec 実装順序 12・13 の仕組み部分）を実施した。作業記録は `.claude/loop/s10-backtest/`（`brief.md`・`plan.md`・`review-plan-*.md`・`review-code-W*-*.md`・`review-code-all-*.md`・`report.md`・`state.md`・`vault-notes.md`）。W0〜W3 は Gemini（agy）が実装・評価し、2026-12-13 19:59 に agy の週間上限で停止。全体差分評価・valid スモーク・記録・コミットは Claude Code（Opus 5.5）が引き継いだ。

- **済み（`boatev/backtest.py` 実装、`boatev/backtest_report.py` 新設、`boatev/cli.py` 更新）**：
  - バックテスト本体 `boatev/backtest.py`：`run_backtest(cfg, period_name=..., start=..., end=..., confirm_gate1=..., ...)` が段階 1（`model.load_fundamental`）・段階 2（`blend.load_blend(..., verify_fundamental=True)`）を読み、期間内の `features`・`results`・`races`・`odds_win`（`snapshot="final"`）・`payouts` を突合して `simulate_backtest` で時系列順（`(date, close_time is None, close_time, race_id)`）に処理する。評価対象レースは `train.label_rows` と `train.align_valid_odds` と同じ基準（中止・結果無し・欠場 K・1 着無し・オッズ欠けを除外）。
  - 実払戻 `resolve_win_payout_yen`：`payouts` の `bet_type="win"` で払戻（同着は各艇の払戻）。返還は中止レースと `status` が K・F・L の艇（F/L は公式ルール上の返還欠場）、S は外れ。返還ベットはベット数・回収率・ブートストラップから除き `refund_count` に別計上（損益 0）。
  - 指標：回収率・ベット数・的中率・純利益・最大 DD（レース決済単位、資金管理ありは残高ベースで率も、定額戦略は累積損益ベースで率は `None`）・月別収支（0 ベット月も出す）・レース単位ブートストラップ 95%CI（`--bootstrap-n` 既定 10,000、`--seed` 既定 42、チャンク分割で省メモリ）・オッズ帯別（`1.0-2.0`／`2.0-5.0`／`5.0-10.0`／`10.0-20.0`／`20.0-50.0`（50.0 を含む）／`50.0+`）・対数損失比較（`blend.compare_log_loss`）。
  - 比較対象（同じ評価レース集合・同じ時刻順・同じ実払戻規則）：`model_blend`（提案手法、`p*` で `betting.decide_bet -> apply_bet -> settle_bet`、資金管理あり）／`flat_all`（全有効艇に 100 円ずつ、資金管理なし、≈75% の検算用）／`boat1`（1 号艇に 100 円、資金管理なし）／`market_q`（`p*` の代わりに `q` を同じ買い目決定に通す、資金管理あり。控除下ではほぼ 0 件が正常）。
  - レポート `boatev/backtest_report.py`：`write_reports(result, out_dir)` が `report.html`（単体完結・外部リソースなし・`html.escape`）・`summary.csv`・`monthly.csv`・`odds_bands.csv`・`bets.csv` を UTF-8 LF で原子的に書く。各ファイルに期間・`model_sha256`・T・α・β・買い目ルールの出所を載せる。既定の出力先は `reports/<period>_<YYYYmmdd_HHMMSS>/`（`--out-dir` で変更可）。
  - CLI `boatev backtest`：`--period {valid,train,test}`（省略時 valid）か `--from/--to`（両方必須、`--period` と併用不可、テスト期間と 1 日でも重なれば終了 2 で拒否）、`--confirm-gate1`（`--period test` 専用）、`--bankroll`（省略時は月予算 10,000 円）、`--bootstrap-n`（既定 10,000、test 期間は 10,000 固定）、`--seed`（既定 42）、`--out-dir`、`--config`。終了コード：`0` 成功／`1` データ不足・モデル不在・features が古い・ゲート 1 記録既存などのエラー／`2` 使い方・設定エラー（`--period test` で `--confirm-gate1` 無し、テスト期間との重複を含む）／`130` Ctrl-C。
- **ゲート 1 の一度だけ実行の仕組み**：
  - `--period test` は `--confirm-gate1` が無ければ設定もデータも読まずに終了 2。
  - `--confirm-gate1` 付きでも、モデルとデータを読む前に `reports_dir/gate1_judgment.json`（`config.yaml` の `paths.reports_dir` 直下、`--out-dir` に関係なく固定）の有無を確かめ、あれば（壊れていても）終了 1 で拒否する。
  - テスト期間のブートストラップは spec どおり 10,000 回に固定（`--bootstrap-n` が 10,000 以外なら設定も読まずに終了 2。`run_backtest` を直接呼んでも `ValueError`）。valid・カスタム期間は 1 以上の任意。
  - 判定（回収率 ≥ 1.05、ベット ≥ 1,000、95%CI 下限 ≥ 0.95 の 3 条件すべてで PASS）を、シミュレーションの後・**レポート出力より前に** `O_CREAT | O_EXCL` の排他作成で `gate1_judgment.json`（実行日時・期間・`model_sha256`・T・α・β・設定・指標・合否・予定の出力パス）に書く。**記録が確定するまでレポート・判定・指標を一切出さない**（全体差分評価 R1 の指摘で W4 として入れ替えた）。記録の作成に失敗・競合・中断したときは結果を出さずに終わるので再実行できる。記録の確定後にレポート出力が失敗・中断しても記録は消さず、終了 1（Ctrl-C は 130）で「判定記録は保存済み・再実行不可」と記録のパスを出す（判定と指標は記録ファイルにある）。
  - 既知の制約：記録ファイルの有無だけで判定するので、**`gate1_judgment.json` を消す・移す、または `paths.reports_dir` を変えた設定（`--config`）で実行すると再実行できてしまう**。データ不足・モデル不在・features が古い等で記録を作る前に止まった実行は記録を残さない（結果も出ないので、原因を直して再実行できる）。
- **実データでの実行可否（2026-12-13）**：`.venv/Scripts/python.exe -m boatev backtest --period valid --config config.yaml` を 1 回実行し、`models/fundamental.json` が無いため終了 1（データは読まずに停止）。検証期間（2024-07-01〜2025-06-30）の entries・features・odds_win・races・results・payouts はいずれも 0 日で、**実データでの valid バックテストはデータ不足・モデル未学習で未実施**。期間をずらした実行・テスト期間の実行はしていない。全機能は `tmp_path` の合成データのテスト（`tests/test_backtest.py` 39 本・`tests/test_backtest_report.py` 6 本・`tests/test_cli.py` +38 本。全体 880 → 963 passed / 1 skipped）で確かめた。
- **ゲート 1 の実行手順（実行PC、利用者が一度だけ。spec 実装順序 13）**：
  1. 長期取得の完了後、学習・検証・テスト期間の `parse`・`pageparse`・`features` を作る（features が古い日・欠けた日があると backtest は終了 1 で止まる）。
  2. `boatev train --config config.yaml` で段階 1・2 を学習し、`models/` に `fundamental.txt`・`fundamental.json`・`blend.json` を作る。
  3. 検証期間で確かめ、閾値を決める：`.venv/Scripts/python.exe -m boatev backtest --period valid --config config.yaml`（回数制限なし）。`flat_all` がおよそ 75%、`market_q` がほぼ 0 件であることを確かめ（外れたら計算かデータを疑う）、`config.yaml` の `betting.*`（`ev_min` 等）は検証期間の結果だけで決める。
  4. 閾値・モデルを固定し、`config.yaml` と `models/` を控えておく（spec「閾値は検証期間だけで決め、テスト期間では動かさない」）。
  5. 一度だけ実行：`.venv/Scripts/python.exe -m boatev backtest --period test --confirm-gate1 --virtual-bankroll <円> --config config.yaml`（`--bootstrap-n` は付けない。既定の 10,000 回以外は拒否される）。その前に、下の「ゲート 1 前に決めること」を決めておく。**s11 で `--virtual-bankroll`（上限なし戦略の初期の仮想資金）が必須になった**（手順の詳細は「s11-today で済んだこと」節）。
  6. `reports/gate1_judgment.json` と `reports/test_<日時>/` を消さず・動かさず、別の場所にもバックアップする。以後 `--period test` は終了 1 で拒否される。
  7. FAIL なら spec どおりステップ 9（features）に戻り、実弾は使わない。記録を消して同じテスト期間で再実行しない（テスト期間を使い切ったことになる）。PASS ならフェーズ 11（`today`）とペーパートレード（ゲート 2）へ。
- **ゲート 1 前に決めること（利用者、決定済み 2026-12-14）**：提案手法 `model_blend` はフェーズ 9 の資金管理（月の購入総額 10,000 円上限・100 円単位）を通すので、テスト期間 12 か月で最大 1,200 件しか賭けられず、ゲート 1 の「ベット 1,000 件以上」とほぼ両立しない件について、利用者が (2) を選んだ。すなわち **ゲート 1 の判定は月予算の上限を外した仮想資金での評価で行い、回収率 ≥ 1.05・ベット ≥ 1,000・95%CI 下限 ≥ 0.95 の 3 条件はそのまま**。月 1 万円上限ありのシミュレーションは参考値としてレポートに併記する。理由：ゲート 1 はエッジの統計的検証で、月予算は運用側の制約。月上限・日次損切りを判定に入れると負けが続いた月でベットが止まり回収率推定に偏りが入る。実予算でのベット頻度はゲート 2（ペーパートレード）で見る。実装（バックテスト専用の口。`config.py` は `monthly_yen <= 10,000` を強制するのでコード変更が要る）はフェーズ 11 のブリーフに含める。出典：`.claude/loop/s10-backtest/review-code-all-1.md`、`state.md` の要判断、2026-12-14 利用者決定。
- **フェーズ 11（`today`）への申し送り**：
  - 買い目は `betting.decide_bet -> apply_bet -> settle_bet` を共通で使う（backtest の `model_blend` と同じ経路）。翌日の照合では `backtest.resolve_win_payout_yen` の返還規則（中止・K・F・L は返還、S は外れ、同着は各艇の払戻）をそのまま使える。`bets_log` の永続化は未実装（フェーズ 11 の範囲）。
  - backtest は確定オッズ（`snapshot="final"`）で評価しており、**購入時オッズとの差の補正は入れていない**（補正値 0）。spec のゲート 2 基準 2「締切 5 分前オッズから確定オッズへの変化率の中央値が、バックテストで使った補正値の範囲内」の「補正値」は現状未定義なので、フェーズ 11 で T-5 オッズを記録しはじめた後に、補正の入れ方（backtest 側に入れるか、ゲート 2 の基準を読み替えるか）を決める必要がある。（→ **2026-12-23 利用者決定**：基準を読み替える。ペーパートレードの測定期間（開始日から 14 日、50 件未満なら 50 件に達した日まで）で変化率の中央値（補正値）と第 1〜第 3 四分位（範囲）を測って固定し、後の期間の中央値が範囲に入るかで判定。backtest は変えない。spec は 2026-12-23 `s23-gate2-spec-record` で差し替え）
  - spec「検証」の頑健性確認（月ごとに学習し直して翌月を予測するウォークフォワード）は本フェーズの範囲外で未実装。
  - 既存申し送り再掲：`NUM_BOOST_ROUND = 500` の実測見直し（→ s16 で学習曲線を確認、500 のまま）、`grade` 特徴量追加（→ s15 で実施）、`docs/spec.md:246` の「1点の上限額」チェックボックス未更新。

## s11-today で済んだこと・後続への申し送り（2026-12-14、実行PC）

s11 はフェーズ 11（`today`、spec 実装順序 14・「当日の運用フロー」）と、ゲート 1 判定の月予算上限外し（2026-12-14 利用者決定）を実施した。作業記録は `.claude/loop/s11-today/`（`brief.md`・`plan.md`・`review-plan-*.md`・`review-code-W*-*.md`・`review-code-all-1.md`・`report.md`・`state.md`・`vault-notes.md`）。1 回目のセッションが W3 の評価修正中に Claude の使用量上限で止まり（13:18）、2 回目のセッションが `state.md` から再開して完了した。

- **済み（`boatev/betslog.py` 新設、`boatev/today.py` 実装、`backtest.py`・`backtest_report.py`・`cli.py`・`download.py`・`features.py`・`pageparse.py`・`docs/spec.md` 更新）**：
  - **W1 ゲート 1 判定の上限外し**：新しい戦略 `model_blend_uncapped`（同じ p*・同じ `betting.select_candidate`・`compute_stake_yen(remaining_monthly_yen=None)`・同じ実払戻規則で、月予算上限と日次損切りだけを外す。資金は仮想資金を払戻で増減）を backtest の中だけに足し、ゲート 1 はこれで判定する。上限ありの `model_blend` は「参考（月 1 万円上限・日次損切りあり）」としてレポートと記録に併記。ゲート 1 記録は `boatev.gate1/2`（`judgment.strategy`・`budget_limits`・`metrics`＝上限なし・`reference_capped`＝上限あり・`config.virtual_bankroll_yen`）。CLI `boatev backtest --virtual-bankroll <円>`（`--period test` では必須、設定も読まずに終了 2。1 件も賭けられない仮想資金は拒否）。戦略ごとに見送り理由の件数 `skip_counts` と `last_bet_date` をレポート・`summary.csv`・記録に出す。`betting.py`・`config.py` は無変更（`monthly_yen <= 10,000` の二重強制のまま、today から上限外しに到達できない）。`docs/spec.md` の「1 点の上限額」を `[x]` に更新し、「検証」にゲート 1 の判定方法を追記
  - **W2 `today --prepare`**：既存の `download.run_download(cfg, D−1, D, pace_edges=True)` と `parse.run_parse` で B(D)・K(D−1) を取り込み、履歴（当日−365〜当日−1 の K）と場の特性を `prepared.json`（`boatev.today_prepared/1`、JSON）に凍結し、直前情報なしの特徴量を `features_base.parquet` に書く。`pace_edges=True` は lzh ロックを取った直後と放す前に `lzh_interval_sec` 待つ（起動をまたいでも 2 秒間隔）。締切前は凍結ビューで `features.build_day` をそのまま呼ぶので、学習時と同じ関数で特徴量を作る。窓の途中の K 欠けは警告と取り込みコマンドを表示し、`prepared.json` に `missing_ranges` を残す
  - **W3 bets_log と予算**：`data/today/bets_log/<YYYYMMDD>.parquet`（1 行 = 1 レースの判定、買い・見送りとも）と `data/today/odds_t5/<YYYYMMDD>.parquet`（odds_win と同じ列、`snapshot="T-5"`）。書き込みは検証 → 一時ファイル → fsync → `os.replace`、排他は `data/today/.locks/bets_log.lock`。予算の状態は当月の行から作る（過去の行は今のルールで検証し直さない）。`--record <場> <R> <購入額>`（0 は買わなかった、既存の記録を置き換えるときは前の記録を表示）、`--status`（当月の推奨累計・実購入累計・残り・当日の損益・損切り停止・当月の過去日の未精算）
  - **W4 `today --race <場> <R>`**：role=exec のときだけ、モデル（段階 1・段階 2 を `model_sha256` で照合）・`prepared.json`・番組表・締切・bets_log 全体を取得前に検査してから、page ロックの中で直前情報 → オッズを 1 回ずつ取得（ロックを取った直後と放す前に 3 秒待つ＝長期の `odds`・`beforeinfo`・別の `--race` と起動をまたいでも 3 秒間隔。失敗の終了でも待つ）。ページは `data/today/pages/{beforeinfo,odds}/<日>/` に保存（長期取得の保存先には置かない）。`betting.decide_bet -> apply_bet` で p・q・p*・EV・賭け金か「見送り（理由）」を表示し、bets_log と odds_t5 に記録。締切時オッズのページ・締切後・HTTP エラー・パースエラーは記録せず終了 1。投票済み（placed=True）のレースはやり直さない
  - **W5 `today --settle`（既定は前日、`--date`）**：`run_download(D, D, pace_edges=True)` → `run_parse` で K を取り込み、`backtest.resolve_win_payout_yen` で推奨額と実購入額の払戻を出す。精算できない行は推測せず未精算（`no_results`・`no_winner`・`no_result_row`・`no_payout`）で残し終了 1（再実行で精算）。確定オッズは `data/processed/odds_win/<D>.parquet` の final を読むだけ（無ければ取るコマンドを表示して終了 0）。日次の件数・推奨額ベースと実購入ベースの収支・回収率、買い目の艇の「T-5 − 確定」（T-5 は `bets_log.odds_at_bet`）の平均・中央値・変化率の中央値・確定オッズで EV ≥ 1.0 を保つ割合、全艇の変化率の中央値を表示
  - **W6 CLI `boatev today`**：`--prepare` / `--race JCD R` / `--record JCD R YEN` / `--status` / `--settle` の排他・必須、`--date` は `--record`・`--settle` だけ。終了コード 0 / 1 / 2 / 130（2026-12-23 `s22-paper-prep-gate2-criterion2` で `--race` の 3＝展示前（何も記録しない・再実行）を追加）。`cli.py` は today・betslog・backtest をモジュールの先頭で読まない（長期取得の `beforeinfo` 段が読み込むモジュールを増やさない）
- **検証**：全スイート 963 → **1158 passed / 1 skipped**（skip は既存の `tests/test_precheck.py:530`）。ruff 2 本緑。実サンプル E2E（`tests/test_today_real.py`：2026-12-08 の実 LZH を 7-Zip で解凍し、実ページで prepare → race 03 1R → record → settle、合成モデル）はこのPCで実際に走って通過。実サンプルの無い環境でも、合成 B/K を本物の `run_parse` に通す settle の通しと、`run_race` → `run_settle` の合成の通しが常に走る。評価：plan 2 周、W1〜W4 は各 2 周、W5・W6・全体差分は 1 周で APPROVE
- **実データでの実行可否（2026-12-14）**：**today の実データ取得スモークは未実施**（長期取得 BoatEvFetchLong の `odds` 段が実行中で、page ロック・LZH の取得と競合するため。ループでは取得コマンドを実行しない）。**実データで買い目候補が出ることの確認も未実施**（段階 1・2 のモデルが未学習のためデータ不足。期間をずらして実行していない）。ゲート 1 も未実行
- **ゲート 1 の実行手順（s11 で更新。実行PC、利用者が一度だけ）**：s10 節の手順 1〜7 のうち、
  - 手順 3 で検証期間のバックテスト（`boatev backtest --period valid --config config.yaml`、`--virtual-bankroll` は省略可＝`--bankroll` と同じ、試すなら `--virtual-bankroll 50000` など）を実行し、レポートの `model_blend_uncapped`（判定用）の `skip_counts`（とくに `below_min_unit`）と `last_bet_date` を見て仮想資金の初期額を決める。既定設定（1 点上限は資金の 2%・上限 1,000 円）では、5,000 円未満は 1 件も賭けられず拒否され、1 点上限 1,000 円が効くのは 50,000 円以上
  - 手順 5 は `.venv/Scripts/python.exe -m boatev backtest --period test --confirm-gate1 --virtual-bankroll <円> --config config.yaml`。判定は `model_blend_uncapped`、`model_blend` は参考
- **ペーパートレード（ゲート 2）の開始手順（実行PC、ゲート 1 PASS の後）**（spec「当日の運用フロー」に同じ手順を明記した。2026-12-23 `s23-gate2-spec-record`。**2026-12-24 からは `boatev autorun`（タスク `BoatEvPaperTrade`、毎朝 05:40）が手順 2・3・6 を自動で回す。止め方・確認方法は s24 節**）：
  1. 長期取得（BoatEvFetchLong）の終了か停止を待つ。実行中は page ロックを持つので `--race` は毎回「ロック中」で終了 1
  2. 毎朝（5 時半以降、その日の最初の `--race` より前。B(D) は 5 時過ぎに公開、2026-12-23 の観測で 05:11）：前日分の精算 `boatev today --settle`（前日の K を取り込んで照合）→ 手順 6 の確定オッズの取り込み（前日分。`odds --from <前日> --to <前日>` → `pageparse` → `--settle --date <前日>`）→ 当日の準備 `boatev today --prepare`（B(D) と K(D−1)。B(D) が未公開なら終了 1、時間をおいて再実行）。最初の `--race` より前に済ませるのは、未精算の買いを損失とみなして資金を計算する（`betslog.budget_state`）ので精算の前の判定は賭け金・見送りが変わるのと、`boatev odds` が page ロックを持ち、重なった `--race` は終了 1 になるため。未精算が残って終了 1 なら案内に従って再実行する。恒久的に精算できない行（下の申し送り）は損失のまま数えられる（s23）
  3. 各レースの展示の掲載後（締切 7〜5 分前が目安。2026-12-23 s21 決定②の読み替え。spec「当日の運用フロー」手順 2 と同じ。2026-12-23 s23 で spec を差し替え）：`boatev today --race <場> <R>`。「買い：N 号艇 X 円」か「見送り（理由）」が出る。「展示前」（終了 3、bets_log・odds_t5 には記録しない。直前情報のページは保存）と出たら時間をおいて同じコマンドを再実行する（締切まで変わらなければ中止・展示なしのレースの可能性。s22）
  4. 実際に投票したら `boatev today --record <場> <R> <購入額>`、買わなかったら 0（投票サイトの操作はシステムの外）。ペーパートレード中は推奨額での収支（`stake`・`payout_yen`）が bets_log に残るので記録は要らない
  5. 随時 `boatev today --status` で当月の予算・当日の損益・損切り停止・未精算を確かめる
  6. 確定オッズとの差を集計するには、長期取得と同じ手順で `boatev odds --from D --to D` → `boatev pageparse --from D --to D` → `boatev today --settle --date D` を再実行する（settle はページを取りに行かない）
  7. `data/today/`（bets_log・odds_t5・prepared・pages）は取り直せない記録なので消さず、バックアップする
- **実行PCで最初に確かめること（実データでしか確かめられない点）**：
  - 締切前のオッズページの形（`tab4_time` の表記、発売直後の 0.0 表示、欠場の出方）と、直前情報の気象の時点表記（「(N−1)R 時点」）（s13 注記：確定オッズの 0.0 は票数 0 の表示と判明。today の T-5 の 0.0 は今も「読めない」で終了 1・記録しない。扱いは s13 要判断 2）（→ **2026-12-23 `s20-paper-prep-odds-zero` で対応**：0.0 の艇は候補から外して判定し、全艇 0.0 は見送りで記録する。s20 節）（→ **2026-12-23 `s21-paper-prep-today-smoke` で確認**：締切前のオッズページは `tab4_time` を持たず `tab4_refreshText`「オッズ更新時間 HH:MM」を持つ（parse を修正）。締切 9〜2 分前は 0.0 の艇が多い。欠場は未観測。気象は多くが (N−1)R 時点、(N−2)R もある。s21 節）
  - B(D)・K(D−1) の公開時刻（朝の `--prepare` の時刻を決める）。K(D−1) が朝に未公開で、その日の bets_log も無いと、その K は翌日以降も自動では入らない（`--prepare` の窓の警告と取り込みコマンドで気付ける）（→ **2026-12-23 `s21-paper-prep-today-smoke` で確認**：B(D) の最終更新は当日 05:11、K(D−1) は前日 23:00 前後。B(D+1) は前日昼に未公開。s21 節）
  - 実データの K の特払・不成立・返還の表記（未対応の表記は parse がその日ごとエラーにし、その日の買いは `no_results` のまま精算できない）→ **2026-12-21 `s12-parse-k-fix` で全期間の表記に対応済み**（レース不成立は中止と同じ返還、単勝特払いの扱いは要判断。s12 節）
  - 特徴量の分布の差：当日の気象は K の N−1 レースの値で学習期間の k_prev と意味は揃うが、展示進入・チルト・部品交換は学習期間の大半が null で当日は値が入る（spec 時点ルール 3 の設計上の性質）。実データ学習後に確かめる
  - 365 日の窓に開催の無い暦日が元からあれば、毎朝同じ「K 欠け」の警告が出続ける。表示する取り込みコマンドは欠けの最初〜最後の 1 本で、履歴の短い環境では約 1 年分になる（開発PCでは LZH は数週間分まで）
- **要判断（利用者。ゲート 1・ペーパートレードの評価の前に）**：
  1. ゲート 1 の仮想資金の初期額（`--virtual-bankroll`、**決定済み 2026-12-15 利用者：50,000 円**）：1 点上限 1,000 円（資金の 2%）が効く下限ちょうど。valid のバックテストで `model_blend_uncapped` の `skip_counts`（とくに `below_min_unit`）と `last_bet_date` を見て、連敗で件数が止まる様子があればゲート 1 実行前に見直す
  2. today の資金を月ごとに実効月予算（10,000 円）から始める仮決め（前月までの損益を持ち越さない。backtest の `model_blend` は期間通しで持ち越す）。持ち越すなら `betslog.budget_state` の初期資金だけを変える
  3. 当日の未精算を損失とみなす日次損切り：当日の推奨額の合計が 1,000 円に達すると止まる。当日中は資金も減るので、資金 10,000 円・1 点上限 2% では 1 本目が 200 円、2 本目以降は 100 円に落ちる。backtest（結果をすぐ精算）より件数が減り賭け金の分布も違うので、ゲート 2 基準 3（1 日あたりの件数）の比べ方に影響する
  4. ゲート 2 の比べる相手（**決定済み 2026-12-15 利用者**）：基準ごとに相手を分ける。基準 3（1 日あたりの件数）は**上限あり**（月上限・日次損切り込み）のテスト期間シミュレーションと比べる（ペーパートレードも同じ制約の中で回るため、制約の差をずれと誤判定しない）。基準 4（回収率が 95%CI に収まるか）は**上限なし**の CI と比べる（上限ありは最大 1,200 件で CI が広すぎ、破綻検知として弱い）。あわせて、**日次損切り・月上限で見送った行にも候補の p*・EV・艇を記録する実装をペーパートレード開始前に追加する**（現状は `betting.decide_bet` が選別の前に返すため記録されず、基準 1 の分母と基準 3 の件数に効く。後から再計算するには保存ページ・`prepared.json`・当時のモデルが要り、月 1 回の再学習で `models/` を上書きすると再現できない）。s10 の「補正値」未定義（基準 2）は未決のまま（→ 2026-12-23 決定・spec 差し替え。s10 節の注記と s23 節）
  5. spec のデータ仕様と実装の差：`docs/spec.md` のデータ仕様は「odds_win に T-5」「bets_log のキーは race_id, boat」のまま。実装は `data/today/odds_t5/` の別ファイル（`pageparse` が `data/processed/odds_win/<日>.parquet` を日単位で上書きして T-5 の行を消すため）と「1 レース 1 行、見送りは boat が null」。spec に反映するか
  6. このPCの位置づけ：「共通の前提」は「このPCは開発PC」だが、`config.yaml` は `role: exec` で長期取得もこのPCで回している。role の検査はこのPCでは `--race` のページ取得を止めない。CLAUDE.md と「共通の前提」を実態に合わせるか
- **後続への申し送り**：
  - 見送りのレースや `--race` を通していないレースで実際に買った分は記録できず、実購入の安全柵にも入らない（plan §2-12 の承認済み決定）。spec「全ベットの収支ログを残す」との関係は、ペーパートレードの運用で問題になれば記録の口を足す
  - 恒久的に精算できない行（不成立、K に場が無いなど）は `--settle --date D` が毎回終了 1 になり、手動で確定する口が無い。`--status` の「当月の過去日の未精算」も月末まで出続ける
  - 確定オッズ欠落の案内は、T-5 の後に欠場した艇が 1 艇でもあると、odds_win があっても毎回出る
  - 「−」「≥」は cp932 に無いので、出力をリダイレクトすると「?」になる（落ちはしない）。Git Bash のパイプでは日本語全体が化ける（s10 の Gotcha と同じ、`PYTHONIOENCODING=utf-8`）
  - odds_t5 → bets_log の 2 ファイル書き込みは 1 つの取引ではない（まれに odds_t5 だけ新しい版になる。settle は買い目の艇の T-5 に `bets_log.odds_at_bet` を使うので集計には効かない）
  - 既存申し送り再掲：`NUM_BOOST_ROUND = 500` の実測見直し（→ s16 で学習曲線を確認、500 のまま）、`grade` 特徴量の追加（→ s15 で実施）、ウォークフォワード（範囲外のまま）

## s12-parse-k-fix で済んだこと・後続への申し送り（2026-12-21、実行PC）

s12 は長期取得（2026-12-21 06:47 完了、B/K 各 2,535 日）の後の全期間 `boatev parse` が 879 日エラー（exit 1）になった件を、利用者が 2026-12-21 に承認した方針で直した。作業記録は `.claude/loop/s12-parse-k-fix/`（`brief.md`・`plan.md`・`review-plan-1〜3.md`・`review-code-W1-1.md`・`W1-2`・`W2-1`・`W3-1`・`review-code-all-1.md`・`diff_processed.py`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：全期間 `boatev parse --config config.yaml` → **対象 2,535 日 / 書き出し 2,535 / エラー 0、exit 0**（155 秒）。修正前に出力のあった 1,656 日は races・entries・results・payouts の 4 テーブルとも（メタデータを除き）修正前と完全一致。新しく書き出された 879 日の新しい表記の行数は全 K・B の棚卸しと全項目で一致（`diff_processed.py` の出力は `report.md`）。全日の `boatev.parse_version` は "3"
- **済み（`boatev/parse_k.py`・`parse_b.py`・`parse.py`）**：
  - **券種の不成立**（`<券種> 不成立`、要約表の `不成立`）：その券種の payouts と summary_payouts の行を作らない。単勝の不成立は ParseError のまま（全期間 0 件。受けると backtest が外れと読むため）。全期間：複勝 108・2連単 4・2連複 110・拡連複 493・3連単 167・3連複 544 レース
  - **特払い**（`<券種> 特払い 70`、要約表の `特払い`）：組番を着順から導いて payouts に 1 行（単勝＝1 着艇、複勝＝1・2 着艇の 2 行、2連複＝1・2 着の組（小さい艇番が先）、2連単＝1着-2着）、`payout_yen` は行の金額（全件 70）、`popularity` null。拡連複・3連単・3連複の特払い、1 着（または 2 着）が 1 艇に決まらない特払いは ParseError。全期間：単勝 282・複勝 10（20 行）・2連複 16・2連単 2
  - **要約表の券種の帯は表示幅で決める**：`不成立`・`特払い` は全角 3 文字（表示 6 桁）なので、NFKC 後の文字位置では後ろのトークンが 1 つにつき 3 文字ずれて別の券種の帯に入る（60 トークン）。表示幅（East Asian Width が W・F なら 2）で数え、既存の境界 24/41/57 で決める（数値だけの行は従来と同じ位置）。要約表の `不成立`・`特払い` と詳細の同じ券種の表記が食い違えば ParseError（全期間で食い違い 0）。同じ券種の不成立・特払い・通常の行の重複も ParseError
  - **単勝の 1 着同着が 1 行に 2 艇**（`単勝 1 110 2 100`）：1 着の艇の集合と一致するときだけ受けて単勝 2 行（全期間 3 レース）
  - **着 L0/L1 で進入が空**：`course` null（ST は `L .` 必須 → null、展示タイムは保持）。全期間 114 行
  - **着 K0/K1 で展示タイムあり**：`exhibition_time` に値を残す（進入空・ST `K .` は必須のまま）。全期間 4 行。k_proxy（`pageparse.k_proxy_rows`）は従来どおり status=K なら null にするので before_info は変わらない
  - **レース不成立**（詳細の `レース不成立` の行、要約表は 4 券種とも `不成立`）：`races.canceled=True`（見出しの気象・レース名・距離は残す）、results（F・00・S）は残し、payouts は作らない。全期間 56 レース。払戻の行がある・着 01〜06 がある・2 回出る、は ParseError
  - **着 00**（レース不成立のレースで着順の付かなかった艇）：`finish=None`・`status=None`・`status_code="00"`、`course`・`st` は値、`race_time` null。レース不成立でないレースの 00 は ParseError。全期間 41 行（すべてレース不成立のレース）
  - **データ未登録の場**（B「この場のデータ更新は、いましばらくお待ちください。」、K「データは、この場の全レース終了後に登録されます。」だけのブロック）：その場の行を作らず `BResult`・`KResult.unpublished_venues` に入れる（`parse_b.is_unpublished_block`。空でない行がちょうど 2 行で場名と文言が完全一致のときだけ。それ以外は従来どおり ParseError）。`run_parse` は書き出した日の行の次に `  警告：データ未登録の場（その場の行は作らない） B: 17 宮島 / K: 17 宮島`、集計の後に `データ未登録の場 N 場日` を出す。全期間：B・K とも未登録 63 場日（2020-08 宮島・住之江、2024-10〜11 江戸川 14 日、2026-07〜08 津など）、K だけ未登録 1 場日（2026-05-16 尼崎：races 12 行は B の値で K の列は null・`canceled=None`、entries あり、results・payouts なし）
  - `PARSE_VERSION = "3"`。スキーマ（列・型）は変えていない
- **決定（ADR の代わり。理由と却下した案）**：
  - **レース不成立は `races.canceled=True` を流用する**（2026-12-21 利用者承認）。理由：全券返還・学習から除外という下流の扱い（`train.label_rows` の `canceled`、`backtest.resolve_win_payout_yen` と `betslog` の返還）が中止と同じで、コードを変えずに正しく扱える。却下した案：(a) races に新しい列（不成立フラグ）を足す（スキーマ変更と下流の全モジュールの対応が要る）(b) canceled を False のまま results だけ残す（1 着が無く、train は `no_winner`、today の精算は `no_winner` の未精算になり、返還として扱われない）。中止との違い：レース不成立は results（F・00 など）が残る。history はそれを走として数える（F は F 回数にも入る、00 は着順 6）。覆す条件：中止とレース不成立を下流で区別する必要が出たとき（区別は results の有無でできる）
  - **着 00 は status の許容集合（None/K/F/L/S）を広げず、`status_code="00"`・finish null・status null で表す**。理由：status を足すと下流の status の検査（`backtest._ALLOWED_STATUSES` など）と history の分類に手が入る。00 は「着順が付かなかった」ので finish null、実際にスタートしているので ST は平均 ST に入る。却下した案：status="S" に寄せる（失格ではない）、status_code も null（元の表記が消える）
  - **データ未登録の場は「その場の行を作らない」**（仮決め。利用者の確認待ち＝下の要判断）。理由：文言そのものが「この場のデータは無い」と言っており作れる値が無い。過去日の LZH は取り直しても変わらない（全 LZH は 2026-12-09〜10 の取得で、4 か月以上前の 2026-07-30 津も未登録のまま）ので、エラーのままでは 64 日分の全場のデータが永久に書き出されない
- **要判断（利用者）**：
  1. **データ未登録の場の当日運用での扱い**（現挙動は `tests/test_today.py::test_prepare_with_unpublished_venues_pins_current_behavior` で固定）：`today --prepare` は B(D) に未登録の場があってもその場を除いて終了 0。K(D−1) に未登録の場があると、その場が欠けた K(D−1) が履歴に入り「前日の K がまだ無い」の警告も `missing_ranges` の警告も出ない（前日の K の全場が未登録なら results が 0 行なので従来の警告が出る）。警告の行は、その日を parse して書き出した実行でだけ出る（同じ raw での再実行・翌日以降は「飛ばし」で出ない）。選択肢：(1) 今のまま (2) prepare が未登録の場を見たら終了 1・強い警告 (3) 未登録の場を parquet のメタデータに残し、飛ばしたときも警告・K の部分欠けを `missing_ranges` 相当で警告し続ける。過去データの「その場の行を作らない」も覆すならここで
  2. **特払いの backtest・today での扱い**：特払いはその勝式の的中者がいないときの払戻（2024-07-10 丸亀 1R は 1 着 6 号艇で 2連単・2連複が特払い、複勝の行に 6 号艇が無い）。一般的な規則ではその勝式の購入者全員に 70 円。今の `backtest.resolve_win_payout_yen` と today の精算は payouts の win 行の艇だけを当たりとするので、単勝特払いの 282 レースでは 1 着艇への単勝が 70 円、他の艇は 0 円（実際は 70 円）になる。1 着艇を買っていた反実仮想では的中者がいることになり特払いは起きない（払戻は不明で大きい）。選択肢：(a) 今のまま (b) 単勝特払いのレースは全艇 70 円として精算（`payout_yen == 70` の win 行で判別できる。通常の単勝の最低は 100 円）(c) 評価から除外する
- **後続への申し送り**：
  - **次に実行するもの（利用者）**：`PARSE_VERSION` を上げたので、既存の before_info・features（10 日分）は次の `boatev pageparse`・`boatev features` で作り直しになる。長期取得の全期間について `boatev pageparse` → `boatev features` → `boatev train` → valid のバックテスト（s10・s11 節の手順）
  - pageparse：単勝特払いのレース（2024-07-01〜2026-12-09 で 68 件）では、1 着艇の単勝の票数が 0 の可能性がある。オッズページの票数 0・オッズ表示の形は未確認（s04 の「票数 0 の艇」）。`pagecheck._check_odds` は単勝特払い（70 円）のレースを払戻とオッズの不一致に数えうる（診断用）（s13 で確認：68 レースすべて 1 着艇の単勝が 0.0＝票数 0。0.0 は行を作らないので pagecheck (a) では「説明なし」になる）
  - history：レース不成立のレースは「6 走・1 着 0」として入り、場×艇番の 1 着率の分母だけが増える（全期間 56 レース、影響はごく小さい）
  - `boatev/betslog.py:628-631` のコメント「不成立の返還の表記は実データで未確認なので推測で精算しない」は古い（レース不成立は中止と同じ返還の経路に乗る。挙動は正しい）。次に betslog を触るときに直す
  - `schedule.races_from_b_text` は未登録の場を `{"17": []}`（レース 0 件）で返す。当日の B に未登録の場があるときの `today --race`・`odds`・`beforeinfo` の挙動は未確認（取得は完了済み）
  - 実サンプル：`tests/fixtures/real/lzh/` に 14 日分の B・K（2020-01-05/06/21/22、2020-02-22/29、2020-03-03、2020-04-10、2020-08-03、2020-12-05、2021-02-23、2023-11-18、2024-07-10、2026-05-16）を追加した（計 36 本、git 管理外）。`tests/test_parse_real.py::test_real_s12_*` 14 本が走る。`tests/test_schedule.py::test_real_b_races_consecutive_from_1` は未登録の場（レース 0 件）を文言で確かめて通す形に直した（`parse_b(...).unpublished_venues` で確かめる方が厳密、任意）
  - 退避：修正前の parse の出力（4 テーブル × 1,656 日、parse_version "2"、123 MB）を `data/backup/s12-before/processed/` に、全期間 parse のログを `data/backup/s12-parse.log`、差分を `data/backup/s12-diff.txt` に置いた（git 管理外）。不要になったら利用者が消す（→ 2026-12-22 `s16-train-valid` で `s12-before/` を削除。s16 の計測では 6,624 ファイル・111,753,522 バイト。`s12-parse.log`・`s12-parse.exit`・`s12-diff.txt` は brief の削除対象外なので残してある）
  - 全スイートで `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が `os.replace` の WinError 5 でまれに落ちる（s11 に続き 2 回目。単体では通る、lzh.py は無変更）
  - ブリーフの数の訂正：前回のログの最終行は「対象 2535 日 / 書き出し 1646 / 飛ばし 10 / エラー 879」（ブリーフの 889 は飛ばし 10 を含む）

## s13-pageparse-odds-zero で済んだこと・後続への申し送り（2026-12-22、実行PC）

s13 は s12 の後の全期間 `boatev pageparse` がページ期間（2024-07-01 以降）でほぼ毎日エラーになった件（単勝オッズの表示「0.0」を「1.0 未満」で ParseError）を、利用者が 2026-12-21 に承認した方針で直した。作業記録は `.claude/loop/s13-pageparse-odds-zero/`（`brief.md`・`plan.md`（revision 8）・`review-plan-1〜8.md`・`review-code-W1-1`・`W1-2`・`W2-1`・`W3-1`・`all-1`・`W5-1`・`W5-2`・`all-2`・`W6-1`・`all-3`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：全期間 `boatev pageparse`（4 範囲並行、2026-12-21 22:03〜12-22 05:39）→ エラー 3 日（下の W6 の 3 表記）→ W6 の後にその 3 日を再実行 → **2,535 日すべて書き出し・エラー 0**。`data/processed/odds_win/`・`before_info/` とも 2,535 ファイルで全部 `boatev.pageparse_version` "2"。ログは `data/backup/s13-pageparse-r1〜r4.log`・`rerun-<日>.log`（テスト期間のオッズのエラー文の数字は伏せ字）
- **単勝「0.0」は欠場ではなく票数 0**（承認時の前提の訂正）：全期間の突き合わせで 0.0 の 8,373 艇はすべて出走（status なし 8,267・S 84・F 21・L 1、K 0）、欠場 1,576 艇はすべて「欠場」表記、単勝特払い 68 レースはすべて 1 着艇が 0.0。0.0 のあるレースはオッズページの約 5.5%（最大 5 艇、数値が 1 艇も無いレースは 0）
- **済み（`boatev/parse_pages.py`・`pageparse.py`・`pagecheck.py`）**：
  - `parse_odds_page(..., *, accept_zero_votes=False)`・`OddsPage.zero_votes`。pageparse は True で呼び、0.0 の艇の odds_win の行を作らない。日の行に `単勝 0.0（票数 0、行を作らない） N 艇`、集計に合計。today（T-5）は既定の False で従来どおり ParseError（「読めない」で終了 1）。0.0 以外の 1.0 未満・全艇 0.0（0.0 と欠場だけ）はエラー
  - 単勝の 1000 倍以上は小数なしの整数（`<span class= is-fColor1>1035</span>`、全期間 15 件）→ `^[1-9][0-9]{3,}$` を float（today でも受ける）
  - 直前情報：風向の画像に `is-wind` クラスが無く風速も空 → `wind_dir=None`（119 レース、すべて `0:00現在` の 1R の形）。スタート展示が丸ごと空で展示タイムあり → 全艇 `exhibition_course=None`（132 レース、大村 2024-11-25〜30・12-07〜11）。展示タイムも空（中止レースの形）は従来どおりエラー → 飛ばし。スタート展示の最後の空きの行（`is-type` 無し・空白だけ、艇番入りの後ろ・6 行以下）は読み飛ばす（1 件）。天候「その他」（`is-weather7`）「台風」（`is-weather5`）は文字列のまま（各 1 件）
  - `day_canceled(raw)`：日付タブ（`ul.tab2_tabs` の `li.is-active2`）が「中止」で終わるか。pageparse は races の `canceled` が null（K 未登録）のレースのページの ParseError を、タブが中止なら中止レースと同じく飛ばす（2026-05-16 尼崎の 24 ページ。s12 の「K だけ未登録」の場日は開催ごとの中止だった）
  - `PAGEPARSE_VERSION = "2"`。`absent_boats` の docstring と pagecheck (d) の文言に「単勝 0.0＝票数 0 を含む」
- **決定（ADR の代わり。理由と却下した案は vault-notes の ADR 0031・0032）**：0.0 は承認済みの表現どおり「行を作らない」（odds=0.0・null の行は `train.align_valid_odds` が TrainDataError、`absent` に入れると today が出走艇を正規化から外す）。未観測の空欄は実物で見た形だけを狭く受ける（評価で 2 回、広く受ける実装が MAJOR になった）。W6 の変更は成功した日の出力を変えない（ログの中止の飛ばしの行で照合）ので版は "2" のまま、エラーの 3 日だけ再実行
- **要判断（利用者）**：
  1. **0.0（票数 0）の艇の下流での扱い**：今は行が無いので、そのレースは段階 2 の推定と backtest から `incomplete_odds` で除外（約 5.5%、本命の強いレースに偏る）。spec:84「欠場艇は odds_win が無いことで判別する」は成り立たない。選択肢：(a) 今のまま（推奨）(b) q=0 として含める (c) 0.0 の艇を除いて正規化して含める（(b)(c) は odds_win の表現・train・backtest の変更と版の引き上げ＝全期間の再実行が要る）
  2. **today（T-5）で 0.0 の艇があったとき**：今は「読めない」で記録しない。選択肢：(a) 今のまま (b) 0.0 の艇を候補から外して判定（推奨、ペーパートレード前の別タスク）
  3. **Defender の除外設定**（管理者権限・ループ外）：全期間 pageparse は見込み 1〜2 時間に対して 7 時間 35 分。版を上げるたびに同じだけかかる
- **後続への申し送り**：
  - **次に実行するもの（利用者）**：`boatev features`（版が変わった before_info を読むので全日が作り直しになる）→ `boatev train` → valid のバックテスト。その前に特払いの精算修正（ループ外の決定）を別タスクで
  - 全期間 pageparse の所要は Defender 次第（冷えたページの読み込みが毎秒約 10〜12 ファイル、判定のキャッシュは約 3 時間）。重い読み込みと pytest を同時に走らせない。Git Bash の find・ls -l も止まるので、進捗は PowerShell の `[IO.Directory]::EnumerateFiles` で数える
  - pagecheck (a)：単勝特払いの 68 レースと 1000 倍以上の 1 着艇（小数切り捨て）が「説明なし」に数えられうる。(d) の「K でないのに行なし」には 0.0 の艇が入る（診断用）
  - 「欠場」表記なのに results が L1 の艇が 2（例 2024-11-08 びわこ 7R の 1 号艇）。行は作られず、train では L は対象艇なのでそのレースは `incomplete_odds` で除外される
  - 展示タイムがあるのにスタート展示に載っていない艇が 7（スタート展示が 5 行、例 2024-11-10 徳山 12R の 5 号艇は本番 5 コース）。s04 からの既存の挙動で `exhibition_course=None`
  - 実サンプル：`tests/fixtures/real/pages/` に 10 ファイル（odds 6・beforeinfo 4、すべてテスト期間外）を追加。`tests/test_parse_pages_real.py::test_real_s13_*` 16 件
  - 退避：書き直し前の page 期間 10 日分（version "1"）を `data/backup/s13-before/processed/` に。不要になったら利用者が消す（→ 2026-12-22 `s16-train-valid` で削除。上の実行ログ `s13-pageparse-*.log`・`.exit` も削除）

## s14-tokubarai-settle で済んだこと・後続への申し送り（2026-12-22、実行PC）

s14 は、s12 で payouts に 1 着艇の 1 行（`payout_yen` 70）として記録した単勝「特払い 70」の精算を、利用者の決定（2026-12-21、s12 要判断 2 の (b)）どおり「単勝特払いのレースは買った艇によらず 100 円あたり 70 円」に直した。あわせて s13 要判断の決定（2026-12-22）を記録し、spec.md:84 の欠場の判別の文言を実態に直した。作業記録は `.claude/loop/s14-tokubarai-settle/`（`brief.md`・`plan.md`（revision 2）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`W2-1`・`W3-1`・`all-1`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：ruff check・ruff format --check exit 0、pytest **1,282 passed / 1 skipped**（開始時 1,273 / 1）。実データの CLI（features / train / backtest / today / 取得）は実行していない
- **済み**：
  - `boatev/backtest.py`：定数 `WIN_TOKUBARAI_PER100 = 70`・`MIN_WIN_PAYOUT_PER100 = 100`、公開 helper `is_win_tokubarai(win_payouts_by_boat)`（win 払戻の辞書が 1 艇だけで値が 70 なら True、70 が無く全値 100 以上なら False、70 と他艇の混在・70 以外の 1〜99・正の整数でない値は `BacktestDataError`）。`resolve_win_payout_yen` は返還（中止・K/F/L）の判定の後、特払いなら買った艇によらず `stake * 70 // 100`（`is_hit` は 1 着艇だけ True、`is_refund` False）。`_extract_win_payouts`・`_validate_race_data` も同じ helper で検査する（混在・1〜99 は race_id 付きの `BacktestDataError`。today の `--settle` では「成績が不正」で終了 1）
  - `boatev/betslog.py` `settle_rows`：`resolve_win_payout_yen` にレースの win 払戻の全体を渡す（前は買った艇の分だけ）。行の `win_payout_per100` は特払いのレースなら艇によらず 70（返還の艇も。払戻は返還が先）。`today._placed_payout`（`--record` の再計算）は行の per100=70 から特払いとして計算される（コードは変えず docstring だけ）。`_unsettled_reason` の古いコメント（s12 の申し送り）を直した
  - テスト：`tests/test_backtest.py` 4 件・`test_betslog.py` 1 件・`test_today.py` 1 件（合成）、実サンプル `tests/test_tokubarai_real.py` 3 件（既存の `tests/fixtures/real/lzh/b200106.lzh`・`k200106.lzh`、2020-01-06 児島 1R `202001061601`：1 着 4 号艇・単勝特払い 70。backtest 経路と、today の `run_settle`（download だけモック）→ `run_record` の通し。1 号艇・4 号艇とも 300 円 → 210 円）
  - `docs/spec.md:84`：欠場の判別を実態に（過去データは results.status=K、当日はオッズページの「欠場」表記。odds_win の行が無いのは欠場艇と単勝 0.0＝票数 0 の艇）。次の行に単勝特払いの精算規則を足した
- **実データの件数**（`data/processed/payouts/` 全 2,535 日。テスト期間は件数だけ数えた）：単勝特払い 282 レース（2024-07-01 前 214・検証 28・テスト 28・2026-07 以降 12）、70 の win 行と他の win 行の混在 0、70 以外の 100 円未満 0、null 0 → 新しい検査で既存データは止まらない
- **数値への影響**：2024-07-01 以降の特払い 68 レースはすべて 1 着艇の単勝が 0.0（odds_win の行なし）なので、backtest では `incomplete_odds` で除外される（s13 要判断 1 の決定で現状維持）。よって **valid / test のバックテストの数値は本修正では変わらない見込み**。today も T-5 の 0.0 で「読めない」ので、効くのは下の別タスク（0.0 の艇を候補から外す）の後
- **決定（ADR の代わり。理由と却下した案は vault-notes）**：
  - `is_hit`（today の `result`）は 1 着艇だけ hit、他艇は lose（払戻 70 円あり）。理由：的中率は「買った艇が 1 着だったか」の指標のまま。却下：全艇を外れ（特払い＝的中者なし）、全艇を的中（的中率が実態より上がる）
  - 判別は「win 払戻の辞書が 1 艇だけで値が 70」。70 と他艇の混在・70 以外の 100 円未満は推測で精算せず `BacktestDataError`（parse は単勝特払いを 1 着艇の 1 行で書き、1 着が決まらない特払いは ParseError なので、混在は上流の誤り）
  - bets_log の `win_payout_per100` は特払いのレースでは返還の艇も含めて 70。却下：返還の艇だけ null（返還の判定を settle_rows に重複して持つことになる）。`result="refund"` で区別できる
- **s13 要判断の決定（2026-12-22 利用者、全部推奨どおり）**：① 単勝 0.0（票数 0）の艇の下流は今のまま（odds_win の行なし → そのレースは `incomplete_odds` で除外。コード変更なし）② today（T-5）で 0.0 の艇があったときは、ペーパートレード前の別タスクで「0.0 の艇を候補から外して判定」に直す（→ 2026-12-23 `s20-paper-prep-odds-zero` で実施）③ Windows Defender の除外設定はしない ④ 退避データ（`data/backup/s12-before/`・`s13-before/` など）は features の確認後に利用者が削除
- **要判断（利用者）**：なし
- **後続への申し送り**：
  - **次に実行するもの（利用者）**：`boatev features`（版が変わった before_info を読むので全日が作り直し）→ `boatev train` → valid のバックテスト（s10・s11 節の手順）。特払いの精算修正は済み
  - today T-5 の 0.0 対応（上の ②、別タスク）：0.0 の艇を候補から外すと、特払いになるレース（1 着艇が 0.0）で他艇を買うことがありうる。その精算は s14 の規則で 70 円/100（`tests/test_today.py::test_settle_and_record_tokubarai_other_boat_pays_70` で固定）
  - pagecheck (a)：単勝特払いのレースは引き続き「説明なし」に数えられうる（診断用、変更なし）
  - 実サンプルのテスト（`test_parse_real`・`test_today_real`・`test_tokubarai_real`）は 7-Zip の場所を `config.yaml`（無ければ `config.example.yaml`）の `tools.sevenzip` から探し、見つからなければ skip する
  - `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` の `os.replace` の WinError 5：s14 でも implementer の全体実行で 1 回（再実行で通過、lzh.py は無変更）。s11・s12 に続き 3 回目

## s15-grade-features で済んだこと・後続への申し送り（2026-12-22、実行PC）

s15 は、利用者の決定（2026-12-22）どおり grade（開催グレード）を順序の数値符号で特徴量に入れてから、`boatev features` を全期間で実行した。作業記録は `.claude/loop/s15-grade-features/`（`brief.md`・`plan.md`（revision 2）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-all-1〜3.md`・`verify_features.py`・`verify_features.txt`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：全期間 `boatev features --config config.yaml`（範囲指定なし、単一プロセス）→ **対象 2,535 日 / 書き出し 2,535 / エラー 0、exit 0**（318.9 秒）。`data/processed/features/` は 2,535 ファイルで、全部 `boatev.features_version` "2"、スキーマは `SCHEMAS["features"]` どおり、行数は各日の entries と一致。期間ごとの行数：train 1,643 日 1,510,920 行・valid 365 日 337,896 行・test 365 日 333,936 行（件数だけ）・2026-07 以降 162 日 150,768 行。ログ `data/backup/s15-features.log`（git 管理外。2026-12-22 `s16-train-valid` で削除）。ruff 2 本 exit 0、pytest **1,298 passed / 1 skipped**（開始時 1,282 / 1）
- **済み**：
  - `boatev/features.py`：`GRADE_RANK = {"一般": 0, "G3": 1, "G2": 2, "G1": 3, "SG": 4}`（大きいほど上位）、`_grade_rank`（null は null、GRADES 以外の文字列は `FeatureError`＝その日のエラー。entries の無いレースの races の行も検査）、features の `grade` 列は int32、`CATEGORICAL_COLUMNS = ("jcd", "wind_dir")`（grade は順序の数値なのでカテゴリのヒントから外した）、`FEATURES_VERSION = "2"`
  - `boatev/model.py`：`MODEL_FEATURES = tuple(FEATURE_COLUMNS)`（49 列、grade は末尾）。`MODEL_CATEGORICAL` は `("jcd", "wind_dir")` のまま（→ s16 で展示系 5 列を外して 44 列）
  - today：`--prepare`・`--race` とも `features.day_inputs` → `build_day` を通るので同じ符号（today.py は無変更、`tests/test_today.py::test_prepare_features_base_encodes_grade` で固定）。版 "1" で作った `prepared.json` は版の照合で使えなくなる（再準備する）
  - `docs/spec.md:100`：グレードの符号の対応表、出典（番組表の開催名から推定）、推定できないものは欠損値のまま、「一般（0）は名前で一般格と分かるシリーズ（`parse_b._IPPAN_RE`）だけで、普通の一般戦は推定できず欠損」
  - 版 "1" の features 10 日分は `data/backup/s15-before/features/` に退避（git 管理外。s16 で削除）
- **grade の実データ**（features、train / valid）：null 80.76% / 75.64%、一般 7.70% / 13.23%、G3 4.47% / 4.07%、G2 1.21% / 1.15%、G1 4.91% / 5.01%、SG 0.95% / 0.89%。races.grade との突き合わせ不一致 0。「一般」は名前の決まったシリーズだけ（train / valid のレース数：ルーキーシリーズ 6,624 / 1,476、ヴィーナスシリーズ 6,228 / 1,380、にっぽん未来プロジェクト競走 4,200 / 3,204、ミッドナイトボートレース 1,812 / 960、ヴィーナスS第N戦 516 / 72、MNBR 0 / 360）。valid の「一般」の増加は主ににっぽん未来プロジェクト競走とミッドナイト系
- **決定（ADR の代わり。理由と却下した案は vault-notes の ADR 0035）**：null は null のまま（LightGBM の欠損値）。却下：null → 0（一般）は「名前で分かる一般格のシリーズ」と「格の分からない開催（大半は普通の一般戦）」の区別を消し、推定の誤りも固定する。null → -1 は順序の下端に意味のない位置を与える。grade をカテゴリにする案は brief の順序尺度の指定に反する
- **並行実行の判断**：範囲を分けても正しさは保たれる（D の出力は D の入力と窓の K だけで決まり、History は各プロセスが自分の範囲の窓から作る。書き込みは日ごとの一時ファイル → `os.replace`）。ただし単一プロセスで 5 分 19 秒だったので分けていない
- **要判断（利用者）**：
  1. **学習期間に直前情報ページ由来の行が 2023-12-09 の 4 レース 24 行だけある**（s02 の事前確認のページ）。展示進入・チルト・部品交換（と tilt の順位・差）は train ではこの 24 行にしか値が無い（残り 1,510,896 行は null、valid は 98% 前後に値がある）。`min_data_in_leaf = 20` なので 24 行で分割が作られるおそれがあり、その分割は valid・test のほぼ全行に当てはまる（LightGBM のビンの標本化と `feature_pre_filter` で事前に外れる可能性もあるが、学習を回していないので未確認）。選択肢：(a) 今のまま（学習後にこの列の分割の回数・重要度を確かめる）(b) **推奨**：学習の段階で学習期間にほぼ値の無い列（`exhibition_course`・`tilt`・`tilt_rank`・`tilt_diff`・`parts_changed`）を `MODEL_FEATURES` から外す（`model.py` とそのテストの変更だけで features の再実行は不要。学習期間がページの期間にかかるようになったら戻す。未確認の点がどちらでも train で学べることは無く、外せば結果が LightGBM の内部の扱いによらず決まる）(c) pageparse／features で 2024-07-01 より前の page を使わない（features の再実行が要る）（→ **2026-12-22 利用者決定 (b)、`s16-train-valid` で実施**）
- **後続への申し送り**：
  - **次に実行するもの（利用者）**：上の要判断 1 を決める → `boatev train`（train 期間 1,643 日・valid 365 日の features がそろった）→ valid のバックテスト（s10・s11 節の手順）
  - 直前情報の分布差（既知）：train は k_proxy（展示タイムだけ、98.72%）、valid は page（98.58%）。気象の出典は train が前のレースの K（90.79%）、valid がページ（90.34%）。代用値と実際の直前情報の一致率（spec 時点ルール 4）の全期間での確認はまだ
  - 選手の履歴の null は train 0.19%・valid 0.03%（s05 の「2020 年前半はほぼ null」は外れ。1 走でもあれば値が出る。窓が短い間は少ない走数の値）
  - 退避データ（`data/backup/s12-before/`・`s13-before/`・`s15-before/`）：features の全期間がそろったので、確認の後に利用者が消す（s14 の決定どおり）（→ 2026-12-22 利用者決定・`s16-train-valid` で削除）

## s16-train-valid で済んだこと・後続への申し送り（2026-12-22、実行PC）

s16 は、s15 要判断 1 の利用者決定（2026-12-22、(b)）どおり展示系 5 列を勝率モデルの特徴量から外し、実データで本学習（段階 1・2）と valid のバックテストを実行し、退避データを削除した。作業記録は `.claude/loop/s16-train-valid/`（`brief.md`・`plan.md`（revision 1）・`review-plan-1.md`・`review-code-W1-1〜2.md`・`review-code-all-*.md`・`analyze_model.py`・`analyze_model.txt`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：ruff 2 本 exit 0、pytest **1,302 passed / 1 skipped**（開始時 1,298 / 1）。`boatev train --config config.yaml` は exit 0（2026-12-22 16:55〜16:56、102.6 秒）。`boatev backtest --period valid` は既定と `--virtual-bankroll 50000` の 2 回とも exit 0（各約 39 秒）。テスト期間は学習・評価・バックテストに使っておらず、値も件数も見ていない。閾値と `NUM_BOOST_ROUND` は変えていない
- **済み（コード）**：
  - `boatev/model.py`：`MODEL_EXCLUDED_FEATURES = ("exhibition_course", "tilt", "parts_changed", "tilt_rank", "tilt_diff")` を新設し、docstring に理由と戻す条件を書いた。FEATURE_COLUMNS に無い名前があれば読み込み時に `RuntimeError`。`MODEL_FEATURES` は FEATURE_COLUMNS から除外を引いた **44 列**（順序そのまま）。features の出力（49 列）と `FEATURES_VERSION` は変えていない
  - `docs/spec.md`：時点ルール 3 の下に除外と戻す条件（2026-12-22 決定）
  - today・backtest は fundamental.json の `features` で予測するのでコードの変更は無い。today が同じ 44 列を使い、除外列の値が p に効かないことを `tests/test_today.py::test_race_model_features_exclude_exhibition_columns` で固定した。対照として、49 列のモデルなら p が変わることも示している。ほかに test_model 2 件、test_train 1 件を新規に足した
- **本学習**：
  - データは train 1,643 日・248,568 レース・1,488,126 艇、valid 365 日・55,462 レース・332,035 艇。段階 2 は valid のオッズと突合した 52,378 レース・313,538 艇（incomplete_odds で 18,497 艇を除外）
  - 段階 1：T = 1.3617、valid 対数損失 1.1986（T=1 では 1.2457、一様 1.7893）
  - 段階 2：α = 0.7563、β = 0.2999。合成 1.1935 / モデル単体 1.2008 / 市場だけ 1.2602。市場 q を β だけで校正しても 1.2580 なので、差の大半はモデルの情報
  - `models/fundamental.txt` の sha256 は `2ac39f55…b2dc`。`load_fundamental`・`load_blend(verify_fundamental=True)` の読み戻しはすべて一致
  - 特徴量の重要度（gain）は boat 51%、racer_boat_win_rate_1y 15%、nat_win_diff 9%、venue_boat_win_rate_1y 7%。grade は 44 列中 36 位（0.06%）
  - 学習曲線：T を推定した valid の対数損失は 500 回まで少しずつ下がる（300 → 500 で −0.00044）。悪化に転じないので、`NUM_BOOST_ROUND = 500` は妥当な範囲
- **valid バックテスト**（閾値は既定、ブートストラップ 10,000 回）：
  - 判定用・上限なし（`model_blend_uncapped`）：仮想資金 50,000 円で 17,687 件・回収率 140.09%・95%CI [134.69%, 145.50%]・的中率 28.64%・最大 DD 55,700 円。仮想資金 10,000 円では 17,601 件・140.22%
  - 参考・上限あり（`model_blend`）：292 件・148.34%・CI [111.21%, 189.56%]
  - 比較対象：均等買い 69.17%、1 号艇 91.36%、市場 q だけ 0 件
  - 全 12 か月が 125〜155%、使ったオッズ帯のすべてが 117〜178%
  - 仮想資金 50,000 円では、100 円未満の見送りが 0 件、最後の賭けが期間の最終日。連敗で件数が止まる様子は無い
  - レポートは `reports/valid_20261222_170007/`（既定）と `reports/valid_20261222_170049/`（50,000 円）、git 外
- **退避データの削除**：`data/backup/` の s12-before/・s13-before/・s15-before/ と、s13・s15 の実行ログ類（20 項目・6,671 ファイル・113,490,857 バイト）を削除した。brief の対象外の `s12-diff.txt`・`s12-parse.exit`・`s12-parse.log` は残した。C: の空きは 27,226,554,368 → 27,355,168,768 バイト
- **決定（ADR の代わり。理由と却下した案は vault-notes の ADR 0036）**：
  - 展示系 5 列は学習期間に値がほぼ無い（24 行）ので、学習の段階で外す
  - 却下した案：そのまま入れる案（24 行で分割を作りうる。LightGBM の内部の扱いで結果が変わる）、2024-07 より前のページを使わない案（features の再実行が要る）
  - 戻す条件：学習期間が直前情報ページの期間（2024-07-01 以降）にかかったら戻す。そのときは features の再実行は要らず、再学習だけ
- **要判断（利用者）**：
  1. **valid の回収率 140% が異例に高い**。データの側は確かめた（オッズ×100 と払戻は 98.34% で一致し、ずれる 868 レースはすべて返還のあるレースで払戻が低い。均等買い 69% は理論値 73.6% から大穴の過大評価と返還で数として説明できる。市場 q だけ 0 件は構造上必ずそうなるので確認にはならない）。それでも公開情報だけのモデルが控除 25% の市場で損益分岐を毎月 25〜55 ポイント上回るのは異例
     - 考えられる原因：(i) 特徴量のリーク（実データでの時点の確認はしていない）、(ii) 確定オッズで EV を判定している（s10 からの既知の扱い）、(iii) 単勝の市場が本当に非効率
     - 選択肢：(a) このままゲート 1 に進み、テスト期間の結果で判断する (b) **推奨**：ゲート 1 の前に、テスト期間を使わずに上位の特徴量（racer_boat_win_rate_1y・venue_boat_win_rate_1y・nat_win 系・exhibition_time 系）の時点を実データで点検する（別タスク。例：valid の数日分を前日までの K と当日の B・直前情報だけから計算し直し、保存された features と照合する）。(ii) は過去の締切 5 分前オッズが無いので、ゲート 2 で測る
     - 推奨の理由：テスト期間は一度しか使えない。リークがあればゲート 1 の PASS に意味が無く、直した後ではテスト期間をもう使えない。詳細は `.claude/loop/s16-train-valid/report.md` の要判断 1
  2. 閾値は既定のまま。変えるかどうかは利用者が決める（1 の後がよい）
- **後続への申し送り**：
  - 確定オッズ×100 と単勝払戻は、valid の 1.66%（868 レース）でずれる。868 レースすべてに F・L・K の艇があり、すべて払戻のほうが低い（100 円超の 395 レースは中央値 0.471 倍）。返還による払戻の再計算と見られる。バックテストは実払戻で精算するので回収率は正しいが、EV の判定は返還前のオッズで行っている
  - 市場 q の校正（valid）：大穴（q < 0.2）は過大評価、0.3〜0.7 は 2〜5 ポイント過小評価。均等買いが spec の目安（およそ 75%）より低い 69% なのは、理論値 73.63% から大穴の過大評価で −3.95 ポイント、返還の再計算で −0.79 ポイント下がるため（report.md の発見 4）
  - `tests/today_helpers.py::save_synth_models` の合成モデルは、today の表の 6 艇で p が一様になる。既存の `test_race_computes_pstar_ev_stake_like_backtest` の p の比較は区別する力が弱い（範囲外のため変えていない）
  - spec 時点ルール 4（代用値と実際の直前情報の一致率）の全期間での確認は、まだしていない（s15 から持ち越し）

## s17-leak-audit で済んだこと・後続への申し送り（2026-12-22、実行PC）

s17 は、s16 要判断 1 の利用者決定（2026-12-22：ゲート 1 の前に、テスト期間を使わずに時点点検を別タスクで行う）どおり、勝率モデルの 44 列の時点を実データで点検した。作業記録は `.claude/loop/s17-leak-audit/`（`brief.md`・`plan.md`（revision 2）・`review-plan-1〜2.md`・`review-code-W2-1〜3.md`・`review-code-W3-1〜2.md`・`review-code-W4-1〜2.md`・`review-code-all-1〜2.md`・`inventory.md`・`audit_raw.py`・`audit_recompute.py/.txt`・`audit_btiming.py/.txt`・`audit_ablation.py/.txt`・`report.md`・`state.md`・`vault-notes.md`）。

- **結論：リークは見つからなかった**。ruff 2 本 exit 0、pytest **1,302 passed / 1 skipped**（s16 終了時と同じ）。`boatev/`・`tests/`・`docs/spec.md`・本番モデル（`models/`）・閾値・`config.yaml` は変えていない（本番 3 ファイルと config.yaml の sha256 は前後で一致）。テスト期間は学習・評価・バックテストに使っておらず、値も読んでいない（点検スクリプトは日付の番人で 2025-07-01 以降のファイルを開かない。開いた日付の最大は 2025-06-30）
- **W1 出典・時点の一覧**（`inventory.md`）：44 列それぞれの生データの欄・parse と features の関数（file:line）・時点・時点を守る仕組み。同日の K から、結果（着順の類）や締切後の観測として features に届く経路は、k_proxy の展示を欠場で null にする経路（train だけ。欠場は締切前に分かる情報で、valid のページでも欠場艇の展示は空欄＝扱いが同じなので、結果の混入ではないと判定）と 1R などの気象 k_self（発走時の観測）の 2 本だけ（ほかに中止のレースで展示が null になる経路があるが、中止は学習・評価で外れる）。同日の K の展示の値（k_proxy）と前のレースの気象（k_prev）は締切前に分かる値の代用。odds_win・payouts・同日の着順・進入・ST・レースタイムの経路は無い
- **W2 独立再計算**（boatev を import せず、実装役には boatev のコードを読むことを禁じて、生の B・K・直前情報ページから計算）：サンプル 14 日（valid 12 日＋train 2 日）・13,752 行で、grade を除く 43 列の不一致 0。履歴・場の 6 列は、候補の窓（同日の先行レース込み・当日全部込み・1 日ずれ）と値が違う「区別できる行」がどれも C0（D−365〜D−1）と一致し、候補との一致 0。展示タイムは当該レースと 100%、隣のレースと 6〜7%。気象は出典どおり（page 10,590 行はすべて N < rno、k_self 1,146 行はすべて 1R）。片方だけ null の 132 行は「ページの気象欄が空」（features はそのページを使わず前のレース・自分の K へ進む。未来の値ではない。うち 108 行は中止のレース）
- **W3 番組表（B）の時点**（valid 全日）：生 B の LZH 内時刻は 350 / 365 日がレース当日（当日に作り直されている）。それでも勝率・2 連率・当地・級別・年齢・モーター・ボートの値は節の中で変化 0、節の替わり目の変化は前の節の成績と 86〜99.8% 連動（自分の節とは 53〜62%）、今節成績欄は当日の走を含まない → 番組表の値は節の開始前のもの
- **W4 列群を外した再学習**（列を全行 null にして本番と同じ関数で、一時フォルダに出力。対照 A0 は本番を sha256 まで再現）：上限なし 50,000 円の回収率は A0 140.09%、展示なし 136.49%、気象なし 141.05%、K の履歴なし 138.49%、**番組表だけ（12 列を外す）137.36%**（CI 131.70〜143.14、市場 q と同じ集合でのモデル単体の対数損失 1.2227 は市場 q の 1.2602 より良い）。seed 違いの揺れの幅は回収率 0.89 ポイント・対数損失 0.0002。→ 140% の大半は番組表の情報と市場の価格の差から来ている。気象を外すと対数損失は少し悪くなる（+0.0009）が回収率は下がらない（+0.97pt）ので、気象が 140% を押し上げている形跡は無い（k_self だけの寄与は分けていない）
- **140% の説明として残る候補**：(iii) 単勝市場の非効率（いちばん有力）、(ii) 確定オッズでの判定（過去データでは測れない。ゲート 1 も同じ扱いなので、ゲート 2 で T-5 と確定の差を測る）、T・α・β を valid で推定した楽観（数十ポイントは説明できない）
- **決定（ADR の代わり。理由と却下した案は vault-notes の ADR 0037・0038）**：点検は boatev のコードを使わない独立再計算と、検出力を示す候補・対照で行う。列の寄与は列を全行 null にして本番と同じ学習関数で測る（コード変更なし）
- **要判断（利用者）**：
  1. **ゲート 1 に進むか**。推奨 (a)：閾値を決めてから進む。ゲート 1 が PASS でも、ゲート 2 で T-5 の判定の影響を測るまでは実運用の回収率の見込みにしない。(b) ゲート 1 の前に (ii) の影響を見積もる別タスクを入れる（ペーパートレードをゲート 1 の後とする `docs/spec.md:166` からの逸脱を含む）
  2. 閾値は既定のまま（s16 要判断 2 から持ち越し。ゲート 1 の前に決める）
- **後続への申し送り**：
  - 1R の気象は k_self（発走時の観測）。spec 時点ルール 2 の代用の範囲だが、締切前の観測ではない。気象の全部を外しても回収率は下がらない（W4 の A2）ので変えていない。k_self だけの寄与は測っていない（直すなら k_self を null にして features 再実行・再学習、または 1R の気象だけを外して測る別タスク）
  - spec の気象の選び方に「ページの気象欄が空なら次の規則へ」（`features.py:243`）が書かれていない。spec の特徴量の表は nighter・rno・grade を「前日までの成績から計算」としているが、実装は番組表から作る（`docs/spec.md:100`）。どちらも文書の直しだけで、コード変更は要らない
  - 生の番組表は当日に作り直されたもの。当日運用で前日に取る番組表とは、選手の差し替え・体重などの細部が違いうる（未確認）
  - 点検スクリプトは特徴量の定義を変えたら（`FEATURES_VERSION` を上げたら）、plan §5 の定義を写し直して再実行する

## s18-threshold-sensitivity で済んだこと・後続への申し送り（2026-12-22、実行PC）

s18 は、利用者決定（2026-12-22：ゲート 1 の前に、valid の範囲で閾値の感度分析をしてから閾値を決める）どおり、valid だけで閾値を 1 つずつ振った。モデル・T・α・β は s16 の本番のまま固定。目的は最適化ではなく、既定値が崖の縁にいないかの確認。作業記録は `.claude/loop/s18-threshold-sensitivity/`（`brief.md`・`plan.md`（revision 2）・`review-plan-1〜2.md`・`review-code-1.md`・`review-code-all-1〜2.md`・`sensitivity.py`・`sensitivity.txt`・`sensitivity.json`・`report.md`・`state.md`・`vault-notes.md`）。

- **結果**：ruff 2 本 exit 0、pytest **1,302 passed / 1 skipped**（s17 終了時と同じ）。`boatev/`・`tests/`・`docs/spec.md`・本番モデル（`models/`）・閾値の既定値・`config.yaml` は変えていない（本番 3 ファイルと config.yaml の sha256 は前後で一致）。テスト期間は評価・バックテストに使っておらず、値も読んでいない（分析スクリプトは日付の番人を通して読み、開いた日付の最大は 2025-06-30）
- **方法**：`sensitivity.py` が `backtest._load_races_for_range` を 1 回、`backtest.simulate_backtest` を条件ごとに `dataclasses.replace(base, …)` の rules で呼ぶ（`run_backtest` は呼ばない）。全 4 掃引・16 条件で 365 秒。判定の規則（G・C・N1・N2、h(v) は v 自身の CI 半幅、端は候補にしない）は走らせる前に plan §3 に固定した
- **再現**：既定の閾値で s16 の 45 項目（上限なし・上限ありの件数・賭け金・払戻・回収率・CI・DD・見送り、T・α・β・対数損失、比較対象）がすべて一致（上限なし 17,687 件・140.09%）
- **判定**（上限なし・仮想資金 50,000 円）：
  - p* 下限 0.05・オッズ上限 50・ケリー係数 0.25：既定は安定（全値が G を満たし、隣との差は 0.01〜2.63pt で半幅の中）
  - EV 閾値 1.10：既定は安定でない。全 6 値（1.00〜1.30）が G を満たす（回収率 128.91〜168.80%、CI 下限 124.93% 以上）が、今回の刻み（0.05〜0.10）では回収率が閾値とともに単調に 5.6〜13.1pt ずつ動き、N2 が全値で落ちた。候補になれる値も無い
  - 規則による全体の結論は「崖の縁でない：いいえ → 要判断」（規則の上では、既定が崖の縁でないとは言えない）
- **読みの補助**（判定には使っていない）：
  - EV の周辺ベット（差分からの概算）は 1.05〜1.20 で 107〜108% と平ら、1.00〜1.05 で約 101%、1.20〜1.30 で約 125%。既定 1.10 は平らな段の中
  - EV 帯別（既定）：1.10-1.20 帯は件数の 32%・純利益の 6%（107.35%、CI 101.11〜113.68%）。1.50 以上の 2 帯（件数の 25%）が純利益の 59%
  - 月別（既定・上限なし）：平均 139.87%・標本標準偏差 8.38pt、最小 125.28%（2025-01）。105% 未満の月 0
  - p* 下限を 0.03 以下にすると、的中率 3% 台の大穴で最大 DD が 55,700 → 115,000〜120,000 円と倍になる
  - ケリー係数は上限なし 50,000 円ではほぼ効かない（確定ベットの 96.5〜99.5% が 1 点上限 1,000 円）。上限ありでは件数が 407 / 292 / 255
- **決定（ADR の代わり。理由と却下した案は vault-notes の ADR 0039）**：閾値の感度は valid だけで 1 つずつ振り、判定規則を走らせる前に固定して機械的に当てはめる。推奨の根拠に valid の回収率の高さを使わない
- **要判断（利用者）**：
  1. **EV 閾値を 1.10 のままにするか**。規則による推奨は出ない。本体の解釈（規則の外、補助の数から）では、N2 が落ちたのは入れ子の掃引の坂のためで、崖の形ではない。選択肢は (a) 1.10 のまま（本体の見立て。上限なし 17,687 件 / 上限あり 292 件）、(b) 1.15・1.20 に上げる（理由は確定オッズでの判定と valid の楽観への余裕。14,473 / 322 件、11,977 / 340 件）、(c) 1.05 に下げる（21,432 / 315 件。損益分岐に近い帯の 1 段手前）。詳細は `.claude/loop/s18-threshold-sensitivity/report.md` の要判断 1
  2. p* 下限 0.05・オッズ上限 50・ケリー係数 0.25 は既定のまま（規則で安定）でよいかの確認
  3. ゲート 1 に進むか（s17 要判断 1 から持ち越し）。閾値が決まれば前提が揃う
- **後続への申し送り**：
  - 入れ子になる掃引（ev_min）では、N2（隣との差 ≤ 自分の CI 半幅）は刻みが粗いと坂でも落ちる（今回の 0.05〜0.10 の刻みで全値が落ちた）。崖を見るなら周辺ベットの回収率を損益分岐・105% と比べる（vault-notes の Gotcha）
  - `sensitivity.py` は本番の sha256 と s16 の参照値を定数に持つ。モデル・設定を変えた後に再実行するなら、`EXPECTED_SHA`・`REF_*` を写し直す
  - 閾値を変える決定が出たら、`config.yaml`（実行PC）と `config.example.yaml`・`betting.BettingRules` の既定のどれを変えるかを決めて別タスクで行う（ゲート 1 の前、テスト期間では動かさない）。EV 閾値を変えるなら、ゲート 2 の基準 1（`docs/spec.md:191`「締切5分前オッズでEV ≥ 1.10」）の 1.10 も合わせるかを同時に決める

## s19-paper-prep-candidate-log で済んだこと・後続への申し送り（2026-12-23、実行PC）

s19 はペーパートレード準備①。2026-12-15 の利用者決定（s11 節 要判断 4 の後半）どおり、上限で見送った行にも候補艇・p*・EV・判定に使ったオッズを bets_log に残す。2026-12-22 に利用者が開始を決めた。作業記録は `.claude/loop/s19-paper-prep-candidate-log/`（`brief.md`・`plan.md`（revision 2）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1〜3.md`・`report.md`・`state.md`・`vault-notes.md`）。

- **済み（`boatev/betslog.py`・`boatev/today.py`・`docs/spec.md`・`tests/`）**：
  - **W1 betslog**：
    - bets_log に列 `candidate_boat`（int32、null 可、`boat` の直後）を足した
    - 値が入るのは、見送りの理由が `below_min_unit`・`daily_stop_loss`・`monthly_budget_exhausted`（`CANDIDATE_SKIP_REASONS`）のときだけ。そのとき p_model・q_market・p_final・odds_at_bet・ev・kelly_f は候補艇の値。買いの行は null。`boat`（買った艇、見送りは null）の意味は変えていない
    - 読み方は `candidate_boat_of(row)`（買いは boat、見送りは candidate_boat）
    - 旧形式（列の無い）ファイルは `_ADDED_COLUMNS` で null を補って読む。書き直すと今の形式になる。ほかの列が欠けたファイル・odds_t5 は従来どおりエラー
    - 書き込みの検査：candidate_boat は 1〜6、買いでは null。見送りで値があるなら、理由が 3 つのどれかで p_final・odds_at_bet・ev がある
  - **W2 today**：
    - `_decide_and_record` が、`decide_bet` → `apply_bet` の後に `_skip_candidate` を呼ぶ。`decide_bet` と同じ入力で `betting.select_candidate` を呼び、候補を `_race_log_row` に渡す
    - 100 円未満で候補が判定と食い違えば、記録しないで終了 1
    - 上限の 2 つの kelly_f は `betting.kelly_fraction` で求める
    - 判定・stake・予算の状態・表示は変えていない（候補を「買い」や `--record` の案内として出さない）
    - `betting.py`・`backtest.py`・閾値・モデル・`reports/gate1_judgment.json` は変えていない（sha256 一致）
  - **spec**：データ仕様の箇条に 1 行足した（見送りのレースの判定も残す。上限・100 円未満で見送ったレースの候補艇・p\*・EV・オッズを記録する。2026-12-15 決定）
- **検証**：
  - ruff 2 本 exit 0
  - pytest **1,317 passed / 1 skipped**（s18 の 1,302 から新規 15 本。skip は既存の `tests/test_precheck.py:530`）
  - 評価：plan 2 周、W1・W2 は各 1 周で APPROVE。全体差分は 3 周（R1・R2 は記録の誤り（100 円未満の原因の説明・件数の目安）で REVISE、記録を直して R3 で APPROVE。コードの変更は無し）
- **spec との差**：
  - キー `race_id, boat` と、実装の 1 レース 1 行・見送りは boat が null の差は、変わらず残る（s11 要判断 5 は未決）
  - 列 `candidate_boat` が増えた。spec の列の表には載せていない
  - 詳細は `report.md` の「spec との差」
- **決定**（ADR の代わり。理由と却下した案は vault-notes の ADR 0040）：
  - 候補は新しい列に残す。`boat` の意味と `decide_bet` は変えない
- **要判断（利用者。ペーパートレード開始までに）**（→ **3 件とも 2026-12-23 利用者が推奨どおりに決定**：① 100 円未満の見送りも記録対象のまま。集計に含めるかは評価のときに決める（基準 2 の対象は 100 円未満の候補艇を含む、と 2026-12-23 に決まった（s22 案 A の承認、spec 基準 2）。基準 1 は評価のときに決めるまま。s23） ② ゲート 2 の基準 1 の集計は評価のときに別タスクで作る。ペーパートレード中は確定オッズを取り込み続ける ③ spec のキー（race_id, boat）と実装（1 レース 1 行・見送りは boat が null）の差は実弾の前まで置いておく）：
  1. 100 円未満（`below_min_unit`）も候補を記録する対象に入れた（仮決め）
     - 主な原因は、ケリー額そのものが 100 円未満の候補（資金が満額でも起きる）。資金が 5,000 円を割ると、すべての候補がこの理由になる
     - valid の件数：上限ありの実行で 52 件（賭けた行 293 件と合わせた候補の約 15%。この実行は資金を期間通しで持ち越して増えているので、毎月 10,000 円から始める today ではこれより多くなりうる。確かめていない）。上限なしの実行は資金が複利で増えるので少ない（初期資金 10,000 円で 86 件、50,000 円で 0 件）
     - 本体の推奨はこのまま
  2. ゲート 2 の基準 1 の集計（候補つき見送りを分母に入れる）はまだ無い
     - `--settle` は見送りの行の final_odds を書かない。日次の集計も買いの行だけ
     - ゲート 2 の評価のときに別タスクで作る（`candidate_boat_of` と `data/processed/odds_win/<日>.parquet` の final を突き合わせる）
     - ペーパートレード中は、s11 手順 6 で確定オッズを取り込み続ける
  3. spec のキーの差（s11 要判断 5）は未決のまま
- **後続への申し送り**：
  - 旧形式の 100 円未満の行（s19 より前）は艇が無いので、基準 1 の分母に数えられない。実行PCには bets_log がまだ無かったので、実害は無い
  - 次は準備②（today の T-5 で 0.0 の艇を候補から外して判定する、s13 要判断 2 の決定）。そのあと準備③（today の実データのスモーク、利用者）（→ 準備②は 2026-12-23 `s20-paper-prep-odds-zero` で実施）

## s20-paper-prep-odds-zero で済んだこと・後続への申し送り（2026-12-23、実行PC）

s20 はペーパートレード準備②。2026-12-22 の利用者決定（s13 要判断 2 の (b)）どおり、today の T-5 で単勝 0.0（票数 0）の艇を買い目の候補から外し、p は出走艇で計算して判定する。2026-12-23 に利用者が指示した（`brief.md`）。作業記録は `.claude/loop/s20-paper-prep-odds-zero/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1.md`・`report.md`・`state.md`・`vault-notes.md`）。

- **済み（`boatev/parse_pages.py`・`boatev/today.py`・`tests/`）**：
  - **W1 parse_pages**：`parse_odds_page(..., accept_all_zero_votes=False)`。`accept_zero_votes=True` と一緒のときだけ、数値のオッズが 1 艇も無いページ（全艇 0.0、0.0 と欠場だけ）を `odds == {}` で返す（`accept_zero_votes=False` との組は ValueError）。pageparse の呼び方と挙動は変えていない（数値が 1 艇も無いページはその日ごとエラーのまま）
  - **W2 today**：
    - オッズページを `accept_zero_votes=True, accept_all_zero_votes=True` で読む。0.0 以外の 1.0 未満・未知の表示は従来どおり「読めない」で終了 1
    - 艇を 3 つに分ける：数値のある艇（候補）・0.0 の艇（候補外）・欠場艇
    - p は出走艇（数値のある艇 ＋ 0.0 の艇）で softmax
    - q は数値のある艇だけで正規化し、0.0 の艇は NaN
    - p\*：Z = 0.0 の艇の p の合計。数値のある艇は spec の式を数値のある艇だけで使った値 × (1 − Z)、0.0 の艇は p のまま。0.0 の艇が無いレースは従来の式のまま（1 ビットも変わらない）
    - EV は 0.0 の艇で無し。`decide_bet`・`_skip_candidate` の mask は数値のある艇
    - 全艇 0.0 は既存の理由 `no_valid_runners` の見送りとして記録（上限で止まればその理由、候補は null。s19 の形）。odds_t5 に 0.0 の艇の行は作らない
    - 表：0.0 の艇は q・EV が「-」、オッズの欄に「0.0」、行末に「票数 0・候補外」。表の後に「単勝 0.0（票数 0）の N 号艇は買い目の候補から外した」
  - `betting.py`・`backtest.py`・`blend.py`・`model.py`・`pageparse.py`・`betslog.py`・閾値・モデル・spec・`reports/gate1_judgment.json` は変えていない（sha256 一致）。backtest の 0.0 の扱い（`incomplete_odds` でレースごと除外）と欠場の扱いも変えていない
- **検証**：
  - ruff 2 本 exit 0
  - pytest **1,330 passed / 1 skipped**（s19 の 1,317 から新規 13 件。skip は既存の `tests/test_precheck.py:530`）
  - 評価：plan 2 周（R1 は MAJOR 1。下の決定の案 (A) が偽の買いを出す。案 (D) に替えて R2 で APPROVE）、W1・W2 は各 1 周で APPROVE（W2 の参考指摘で、p が艇ごとに違うモデルのテストを追加）、全体差分は 1 周で APPROVE（MINOR 2：テストの spy の読み順・記録の空欄。直した）
- **決定**（ADR の代わり。理由と却下した案は vault-notes の ADR 0041、試算は report.md）：
  - p\* は案 (D)：数値のある艇の中の配分は spec の式、数値のある艇の組と 0.0 の艇の間の配分はモデルの p。偏りは買いが減る側（保守的）
  - 却下：案 (A)（0.0 の艇も合成に入れ q=0）。`P_FLOOR` の下限で 0.0 の艇の p\* が実質 0 になり、その艇の p が数値のある艇に配り直される。実モデルで 0.0 が 3〜4 艇のとき EV 1.11〜1.42 の偽の買い
- **要判断（利用者）**（→ **3 件とも 2026-12-23 利用者が推奨どおりに決定**：① p\* は案 (D) のまま ② 0.0 のあるレースを分けて併記するのは、ゲート 2 の評価のときの集計タスクで行う。今は変更なし ③ spec の段階 2 に 1 行書く（→ 2026-12-23 `s21-paper-prep-today-smoke` で s20 report.md の案文のまま追記）。s21 節）：
  1. p\* の扱い（案 (D)）の確認。本体の推奨はこのまま
  2. ゲート 2 の集計で、0.0 のあるレースを分けて併記するか。段階 2 の α・β は 0.0 のあるレースを除いて推定されているので、today での判定は推定の範囲の外への延長。本体の推奨は、評価のときの集計タスクで併記する
  3. spec の段階 2 に 0.0 の艇の扱いを 1 行書くか（spec:84 とは一致、式（:127-133）は 0.0 を想定していない）。本体の推奨は書く（案文は report.md）
- **後続への申し送り**：
  - 0.0 のあるレースの見分け方（bets_log の列は足していない）：(a) 保存したオッズページ（`data/today/pages/odds/<日>/`）を `parse_odds_page(..., accept_zero_votes=True, accept_all_zero_votes=True)` で読み直し `zero_votes` を見る（確実）。(b) 番組表の艇のうち、odds_t5 に行が無く成績で欠場（K）でもない艇（簡便。ページと成績の食い違いは (a) で確かめる）
  - 全艇 0.0 のページの実物は未観測（合成のページでしか確かめていない）。T-5 で 0.0 が何艇出るかの分布も未確認。準備③とペーパートレードで見る
  - 次は準備③（today の実データのスモーク、利用者）。0.0 の艇が出たレースでは、表の「票数 0・候補外」と後の 1 行を確かめる

## s21-paper-prep-today-smoke で済んだこと・後続への申し送り（2026-12-23、実行PC）

s21 はペーパートレード準備③。today を実データで最後まで動かし、締切前の実ページの形と B・K の公開時刻を確かめた。あわせて s20 要判断 3 件の決定（2026-12-23 利用者）を記録し、spec に 1 行足した。作業記録は `.claude/loop/s21-paper-prep-today-smoke/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-all-1.md`・`report.md`・`state.md`・`vault-notes.md`・`logs/`・`tools/`）。

- **済み**：
  - **W1 `boatev/parse_pages.py`**：締切前の単勝オッズページは `p.tab4_time` を持たず、`<div class="tab4_refresh"><p class="tab4_refreshText">オッズ更新時間 HH:MM</p>` を持つと分かった（s04 以来の仮定「tab4_time の文言違い」は外れ。today `--race` は全レース「tab4_time が 0 個」で終了 1 だった）。`_odds_is_final` で「締切後＝tab4_time『締切時オッズ』／締切前＝tab4_refreshText『オッズ更新時間 HH:MM』」の 2 形だけを受け、それ以外は ParseError。**s04 の契約（文言違いは final=False で返し、判断は呼び出し側）を変えた**（未観測の表示を締切前として記録しない。pageparse の結果は不変、確定ページ 136,984 件の集計で確認。`PAGEPARSE_VERSION` は "2" のまま）。テストの締切前ページを実物の形（`tests/today_helpers.PRE_CLOSE_MARK`）にし、実ページ `tests/fixtures/real/pages/odds_pre_close/20261223/09_05.html`（git 外）で照合
  - **W2**：`docs/spec.md` の段階 2 に today の単勝 0.0 の扱いを 1 行（s20 report.md の案文のまま）。s20 節の要判断 3 件に決定を記録
  - **W3 実データスモーク**（12:15〜14:26）：`--prepare` 2 回（K の窓の欠け 12/10〜12/21 の警告 → 案内どおり取り込み → K 365 日）、`--race` 29 回（終了 0 が 25。1 は W1 前 2・展示前 1・締切後 1）、`--record 02 6 0`、`--status`。bets_log 15 行（買い 5・見送り 10。100 円未満の見送り 3 件は candidate_boat つき）、odds_t5 69 行（数値のオッズのある艇だけ）。ページ取得は直前情報 28＋オッズ 26＝54 件（`--race` のみ、直列、ロック直後と最後の応答の後に 3 秒）。投票はしていない
  - **スモーク分の退避**：`data/today/` を丸ごと `data/smoke/s21-20261223/today/` に移した（消していない）。退避後の `--status` は 0 行・残り 10,000 円。**退避先を `data/today/` に戻さない**（12 月の予算・日次損切りに入る）。`--race` の生ログ（選手名を含む）は `data/smoke/s21-20261223/logs/`
- **実データで確かめたこと**：
  - 公開時刻（LZH の Last-Modified、JST）：B(D) は当日 05:11、K(D−1) は前日 23:00 前後、B(D+1) は前日昼に 404。B(D) は当日の昼以降にも更新されることがある（12/21 15:59、12/22 13:47）。K(D) は日中も「データは、この場の全レース終了後に登録されます。」のプレースホルダで取れる → 毎朝の `--prepare` で全場「データ未登録の場」の警告が出る（害なし）
  - 直前情報の気象は多くが (N−1)R 時点、(N−2)R のことも（津 6R・唐津 10R）。展示前は時点が空
  - 締切 9〜2 分前の単勝オッズは、26 ページ中 16 に 0.0 の艇（確定オッズでは 2026-11-30〜12-08 の 1,307 レース中 6.7%）。同じレースで大きく動く（児島 6R 4 号艇 12.7 → 2.5、徳山 12R 5 号艇 108.7 → 9.8）。欠場・全艇 0.0・日次損切り・月予算の見送りは未観測
- **検証**：ruff 2 本 exit 0、pytest **1,341 passed / 1 skipped**（s20 の 1,330 から新規 11 件。skip は既存の `tests/test_precheck.py:530`）。評価：plan 2 周（R1 MAJOR 2：締め付けで落ちる既存テスト 2 本、W3 の合格条件と分岐）、W1 1 周 APPROVE、全体差分 1 周 APPROVE。`models/`・`reports/gate1_judgment.json`・`config.yaml`・閾値・`betting.py`・`backtest.py`・`today.py`・`pageparse.py` は変えていない（sha256 一致）
- **決定**（ADR の代わり。理由と却下した案は vault-notes の ADR 0042）：オッズページの時点の表示は 2 形だけを受け、それ以外は ParseError
- **要判断（利用者。ペーパートレード開始前に）**（→ **2 件とも 2026-12-23 利用者が推奨どおりに決定**：① (a) 手順を変えずに始め、最初の 1〜2 週の `--settle` で T-5→確定の差を測る（規則は測ってから足す）② (a)＋(b)：手順は「展示の掲載後（締切 7〜5 分前が目安）」に読み替え、「展示前」と判別して出す小さな修正を別タスクで入れる（→ 2026-12-23 `s22-paper-prep-gate2-criterion2` で実施。s22 節））：
  1. 締切 10〜2 分前の単勝オッズは票がほとんど入っていない（0.0 が多い、小さな整数比、同じレースで大きく動く）。今日の買い 5 件（EV 1.14〜5.65）はこの薄いオッズから出ている。選択肢 (a) 手順を変えずに始め、`--settle` の「T-5 − 確定」を最初の 1〜2 週で見る (b) `--race` を締切 3〜2 分前に寄せる (c) 薄いオッズのレースを見送る規則を足す。本体の推奨は (a)（ゲート 2 の基準 2 が測る設計。差が大きければ (b)(c) を別タスクで）
  2. 締切 10 分前では展示がまだの場がある（唐津 10R、締切 9 分前に展示が空で直前情報が読めず終了 1・記録なし）。選択肢 (a) 手順を「展示の掲載後（締切 7〜5 分前の目安）」に読み替える (b) 展示前を見分けて「展示前」と出す小さな修正。本体の推奨は (a)＋(b)（(b) は別タスク）
- **後続への申し送り**：
  - スモークの買い 5 件の答え合わせは、12/24 以降に 12/23 の K・確定オッズを取り込んで `data/smoke/s21-20261223/today/odds_t5/` と突き合わせる（`--settle` は `data/today/` しか読まない。手順は report.md「次の手順」3）
  - 小さな改善の候補：展示前の文言、K(D) プレースホルダの警告の抑止、`--prepare` の当日中の再実行（B(D) の更新の反映）を手順に入れるか
  - `--prepare` は D−1 しか取らないので、ペーパートレード中に 1 日でも飛ばすと K の窓に欠けができる（警告で気付ける）

## s22-paper-prep-gate2-criterion2 で済んだこと・後続への申し送り（2026-12-23、実行PC）

s22 はペーパートレード準備④。ゲート 2 基準 2 の「補正値」を運用できる形にする文言案を出し、基準 1 の集計に要る記録が揃うかを確かめ、today `--race` が展示前を「展示前」と見分けて出す小さな修正を入れた。あわせて s21 要判断 2 件の決定（2026-12-23 利用者、推奨どおり）を記録した。作業記録は `.claude/loop/s22-paper-prep-gate2-criterion2/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-W2-1.md`・`review-code-all-1.md`・`report.md`・`state.md`・`vault-notes.md`・`logs/`）。

- **済み**：
  - **W1 `boatev/parse_pages.py`**：直前情報ページの「展示の掲載が無い形」（展示タイムが全艇空・スタート展示の艇番 0 個）を `BeforeExhibitionError`（`ParseError` の子）で返す。文言は中立（締切前は展示前、中止・展示なしのレースも同じ形。ページでは見分けられない）。判別は 6 艇の行の検査の後・気象の前。長期の pageparse の結果は不変（中止レースの飛ばしは `except ParseError` のまま、ログの文言だけ変わる。`PAGEPARSE_VERSION` は "2" のまま）。実ページ 2 件（s21 の唐津 10R・若松 12R）を `tests/fixtures/real/pages/beforeinfo_pre_exhibition/20261223/`（git 外）に置いて照合
  - **W2 `boatev/today.py`**：`--race` は直前情報が `BeforeExhibitionError`、または parse は通ったが 6 艇とも展示タイムが空（スタート展示だけ先に載った途中の形。未観測）なら「展示前」と表示して **終了 3**（`EXIT_NOT_EXHIBITED`）。オッズは取らない（要求は直前情報の 1 件）。bets_log・odds_t5 は書かない（記録しない・再実行を促す。根拠は report.md）。保存した直前情報ページは残る。展示タイムが 1 艇でもあれば従来どおり判定。締切 10 分より前の警告と `--prepare` の案内を「展示の掲載後（締切 7〜5 分前が目安）」に。モジュールと `run_race` の docstring に終了コード 3
  - **W3 実データの最小確認**（15:35〜15:37）：`--prepare`（終了 0）→ `--race 20 12`（若松 12R、締切 22:50）が終了 3・「展示前」・ページ要求 1 件・記録なし。`data/today/` は `data/smoke/s22-20261223/today/` に退避（消していない。退避後の `--status` は 0 行・残り 10,000 円）
  - **記録**：s21 要判断 2 件の決定（s21 節）、s11 の開始手順 3（展示の掲載後・締切 7〜5 分前が目安、「展示前」は再実行）と W6 の終了コード
- **基準 1 の記録の確認**：「確定オッズで計算し直した EV」を s11 の実装どおり「判定時の p\* × 確定オッズ」と読めば、bets_log（`candidate_boat_of`・`p_final`・`odds_at_bet`・`ev`・`rules_json` の `ev_min`・`decided_at`・`close_time`・`model_sha256`）＋ odds_t5 ＋ processed の odds_win（final）で揃っている。コードの変更なし（対応表は report.md）
- **検証**：ruff 2 本 exit 0、pytest **1,349 passed / 1 skipped**（s21 の 1,341 から新規 8 件。skip は既存の `tests/test_precheck.py:530`）。評価：plan 2 周（R1 MAJOR 1：推奨案 A の判定式が件数で合否が決まる → 四分位範囲の形に替えて R2 APPROVE）、W1・W2 各 1 周 APPROVE（W2 の参考：`--prepare` の案内の旧手順 → 直した）、全体差分 1 周 APPROVE（参考：書きかけの欄・文言の精度 → 直した）。`models/`・`reports/gate1_judgment.json`・`config.yaml`・閾値・`betting.py`・`backtest.py`・`betslog.py`・`pageparse.py`・spec は変えていない（sha256 一致）
- **決定**（ADR の代わり。理由と却下した案は vault-notes の ADR 0043）：展示前は記録しない（見送りの行にしない）・終了 3
- **要判断（利用者）**（→ **2 件とも 2026-12-23 利用者が推奨どおりに決定**：① 案 A ＋ B の報告の併記 ② 判定時の p\* × 確定オッズ（記録の追加なし）。spec は 2026-12-23 `s23-gate2-spec-record` で差し替え。s23 節）：
  1. ゲート 2 基準 2 の文言（spec :194 の差し替え）。案 A（測定期間＝最初の 14 日・50 件以上の変化率の中央値を補正値、第 1〜第 3 四分位を補正値の範囲として固定し、後の期間の中央値がその範囲に入る）・A′（等価性 ±0.05）・B（記録・報告のみ）・C（中央値 ≥ −9.1%）・D（補正値でバックテストをやり直す）。本体の推奨は A ＋ B の報告の併記（次点 A ＋ C）。全文と根拠は report.md、提案の記録は vault-notes の ADR 0044（proposed）。決まったら spec を差し替える小タスクを立てる
  2. 基準 1 の読み方。推奨は「判定時の p\* × 確定オッズ」のまま（記録の追加なし）。「q と p\* も確定で計算し直す」を採るなら、出走艇ごとの段階 1 の p の記録を開始前に足す必要がある（再学習後は再現できない）
- **後続への申し送り**：
  - 基準 2 の測定期間（A・A′ を採るなら）：開始から 14 日（50 件以上）の変化率の中央値・四分位・件数・期間・`--race` の締切までの分数の目安を ROADMAP に固定する。手順の時刻を変えたら測定をやり直す（→ A を採ったので要る。固定する場所はループ外の「ゲート 2 基準 2 の補正値（測定期間の値）」の行。s23）
  - 基準 1・2 の集計は評価のときの別タスク（s19 決定②）。候補つき見送りの確定オッズは processed の odds_win から引く
  - 展示前の試行は保存ページ（`data/today/pages/beforeinfo/<日>/`）で数えられる。bets_log には残らない
  - 展示タイムが一部の艇だけ載った形は未観測で、従来どおり判定・記録まで進む
  - 直前情報ページに「締切予定時刻が変更されております」が出ることがある（s21 の唐津 10R）。today の締切の検査と bets_log の `close_time` は B の締切予定のまま（締切までの分数の集計に効く）。必要になればページの締切時刻を読む

## s23-gate2-spec-record で済んだこと・後続への申し送り（2026-12-23、実行PC）

s23 は s22 要判断 2 件の決定（2026-12-23 利用者、推奨どおり）を spec と ROADMAP に記録し、ペーパートレードの運用手順を spec に明記した。ドキュメントだけでコードの変更は無い。作業記録は `.claude/loop/s23-gate2-spec-record/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1.md`・`review-code-all-1.md`・`report.md`・`state.md`・`vault-notes.md`）。

- **済み（`docs/spec.md`）**：
  - **基準 1**：確定オッズでの EV は「判定時の合成勝率 p\* × 確定オッズ」（q と p\* は確定オッズで計算し直さない）
  - **基準 2**：「バックテストで使った補正値の範囲内」→「ペーパートレードの測定期間で決めた補正値の範囲内」。入れ子の箇条 5 つ：
    - 変化率＝確定 ÷ 締切 5 分前 − 1。対象は買い目と、日次の損切り・月予算の上限・100 円未満で見送った候補艇（bets_log に記録したもの）
    - 測定期間＝開始日から 14 日間。対象が 50 件未満なら 50 件に達した日まで延ばす（日単位）。中央値＝補正値、第 1〜第 3 四分位＝範囲。測定期間の終わりに件数・期間・`--race` を実行した締切までの分数の目安と一緒に記録して固定する
    - 判定＝後の期間（測定期間の翌日〜終わり）の中央値が範囲（第 1 四分位以上・第 3 四分位以下）に入れば合格。後の期間が 50 件未満なら判定を保留
    - 報告（判定には使わない）＝変化率の分布（中央値・四分位。締切までの分数別・オッズ帯別。単勝 0.0 の艇があるレースは別に併記。全艇の値も併記）
    - 補正値をペーパートレードで測る理由（過去に T-5 オッズが無く、バックテストは補正値 0）。`--race` の時刻を変えたら測定期間からやり直す
  - **当日の運用フロー**：手順 1 を「朝（5 時半以降、その日の最初の `--race` より前）。前日分の精算と確定オッズの取り込みを済ませてから `--prepare`。番組表は 5 時過ぎに公開（2026-12-23 の観測で 05:11）、未公開なら終了 1 で再実行」。手順 2 を「展示の掲載後、締切 7〜5 分前が目安。『展示前』（終了 3、bets_log・締切 5 分前オッズに記録しない、ページは保存）なら時間をおいて再実行」。手順 4 を「翌日の朝（`--prepare` の前）：`--settle` → `odds` → `pageparse` → `--settle --date`。精算は最初の `--race` より前に（未精算は損失とみなす資金計算）。`odds` の取得中は `--race` と重ねない（page ロック）」。リストの後に「ペーパートレードも同じ手順で回す。投票はしない。`data/today/`（bets_log・締切 5 分前オッズ・準備したファイル・保存したページ）は消さずにバックアップ」
- **済み（ROADMAP）**：s22 要判断 2 件の決定、s22 申し送りの測定期間、s10 節の補正値の注記、s11 節の要判断 4 の末尾、s11 開始手順 2（朝の順序・5 時半・理由）と手順 3 の spec の引用、s19 決定①（基準 2 は 100 円未満を含む）、ループ外の 2 行（ペーパートレードの行の更新、基準 2 の補正値の固定先の新設）
- **検証**：ruff 2 本 exit 0、pytest **1,349 passed / 1 skipped**（s22 と同数。コード変更なし。1 回目の全体実行で `tests/test_lzh.py::test_extract_overwrites_same_name_and_returns_it` が 1 件落ち、単体・全体の再実行で通過。s06 に記録のある Temp 内 `os.replace` の一過性の失敗と同じ）。評価：plan 2 周（R1 MAJOR 2：朝の精算と確定オッズの取り込みを最初の `--race` より前にする順序が無い、バックアップの範囲が `data/today/` 全体より狭い → 直して R2 APPROVE）、W1 1 周 APPROVE（参考：「何も記録しない」が保存ページを含むか曖昧 → 直した）、全体差分 1 周 APPROVE（参考 MINOR 2：s11 手順 3 の「何も記録していない」・手順 2 の `D` が前日と当日の両方を指す → 直した）。`models/`・`reports/gate1_judgment.json`・`config.yaml`・閾値・コードは変えていない（sha256 一致）
- **決定**（ADR の代わり。vault-notes の ADR 0044（accepted に更新）・0045）：基準 2 は案 A ＋ B の報告、基準 1 は判定時の p\* × 確定オッズ
- **要判断（利用者）**：なし（ペーパートレードの開始時期は別途決定）
- **後続への申し送り**：
  - 基準 2 の「判定を保留」（後の期間が 50 件未満）の先（ペーパートレードを延ばすか）は決めていない（案 A の原文のまま）。ゲート 2 の評価のときに決める
  - 基準 1 の対象に 100 円未満の候補艇を含めるかは、s19 決定①のまま評価のときに決める（spec の基準 1 の文言は対象を変えていない。:87 のとおり候補つき見送りが分母）
  - `boatev/today.py:922` のコメント「（spec：展示後、締切 10〜5 分前）」は旧手順の引用のまま（コードを変えない方針で直していない）。10 分前の警告の閾値は新しい手順と矛盾しない。次にコードを触るタスクで直す
  - 朝の確定オッズの取り込み（`boatev odds` 1 日分）の所要時間は未実測（1 日 150〜200 ページ × 3 秒で 8〜10 分の見積もり）。前日の bets_log が 0 行の日は `--settle` が K を取りに行かないので、その日の `odds → pageparse` は不要（基準 1・2 に使う行が無い）
  - spec 概要（:12）の「バックテストの想定内」は変えていない（基準 1 がバックテストの仮定＝EV の余裕を見ている）

## s24-paper-trade-ops で済んだこと・後続への申し送り（2026-12-23〜24、実行PC）

s24 はペーパートレード（2026-12-24 開始、2026-12-23 利用者決定）の当日運用を実行PCで自動で回す仕組みを作り、12/24 の朝から動く状態にした。あわせて s21 スモークの買い 5 件の答え合わせを本番の記録と混ぜずに行った。作業記録は `.claude/loop/s24-paper-trade-ops/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜2.md`・`review-code-W1-1〜2.md`・`review-code-W2-1〜2.md`・`review-code-W4a-*.md`・`review-code-all-*.md`・`report.md`・`state.md`・`vault-notes.md`・`logs/`・`tools/`）。

- **済み**：
  - **W1 `boatev/autorun.py`（新規）**：1 日分を 1 プロセスで回す。各段は `python -m boatev …` の子プロセスとして 1 本ずつ実行し、autorun 自身は HTTP を出さない（ページを取るのは子の `today --race`＝ロックの両端で 3 秒待つ既存の実装と、朝の `odds`＝RateLimiter で 3 秒間隔だけ）
    - 朝の段取り（当日の `prepared.json` が無いとき）：前日の `today --settle` →（前日の bets_log があれば）`odds` → `pageparse` → `today --settle --date 前日` → `today --prepare`。精算は 10 分おきに合計 4 回まで、prepare は 10 分おきに 12 回まで。odds・pageparse の失敗は `[異常]` を書いて次へ。子の終了 2 はその日を打ち切る
    - レース：当日の races を締切順に、初回は締切 7 分前。「展示前」（終了 3）は 60 秒後に再試行し、開始が締切 3 分前を過ぎる試行はしない（最大 5 回）。終了 1・タイムアウトは 1 回だけ再試行。試行の直前に bets_log を読み、記録済みのレースは実行しない（`--race` の再実行は行を置き換えるため）。5 レース続けて失敗・展示前のままなら打ち切る。起動時に締切 3 分前を過ぎたレースは「起動前に締切」
    - STOP ファイル・二重起動のロック・ログ（`data/today/autorun/<日>.log`・`.jsonl`）・終了コード（0 / 1 異常あり / 2 / 4 二重起動 / 5 内部エラー / 130）
  - **W2**：CLI `boatev autorun [--plan] [--config]`（実行は role=exec のみ。`--plan` は予定の表示だけ）、本物の子プロセスの runner（pythonw からは python.exe、`CREATE_NO_WINDOW`、`stdin=DEVNULL`、UTF-8、タイムアウト）、spec のコマンド表と当日の運用フローに 1 文ずつ、`ops/register_autorun_task.ps1`（新規）、`today.py:922` のコメント
  - **W3 タスクの登録**：`BoatEvPaperTrade`（毎日 05:40、初回 2026-12-24。操作 `.venv\Scripts\pythonw.exe -m boatev autorun --config <repo>\config.yaml`、開始フォルダはリポジトリ、ExecutionTimeLimit 20 時間・IgnoreNew・StartWhenAvailable、Interactive・Limited）。一時フォルダの config でスケジューラ → pythonw → 子 → CLI の経路を確認（ネットワークなし）。本番データでの実行モードの通し（12/23 22:55、全レースの最後の試行時刻の後に本番と同じ操作の一時タスクで）：前日 12/22 の記録なしで精算は終了 0・確定オッズの段は飛ばし、prepare 終了 0（LZH 4 件・64 秒）、168 R すべて「起動前に締切」（`--race` の起動 0）、`--status` 0 行、終了 1（期待どおり）。作られた `data/today/` は `data/smoke/s24-20261223/today/` に移した。開始前の `--status` は 0 行・残り 10,000 円、`data/today/` なし、スモーク（s21・s22・s24）は `data/smoke/` に分離
  - **W4 スモークの答え合わせ**（12/24 0:05〜0:15、`tools/smoke_settle_check.py`。`data/today/` を読み書きしない）：12/23 の K と確定オッズ（`odds` 168 ページ・エラー 0・平均 3.1 秒間隔）を取り込み、s21 スモークの bets_log を精算。買い 5 件は的中 2・外れ 3、推奨 600 円 → 払戻 380 円。**買いの T-5 → 確定の変化率の中央値 −72.6%、確定オッズで EV（p\*×確定）≥ 1.0 を保ったのは買い 1/5 件、買い＋候補艇では 1/8 件**（候補を基準 1 の分母に入れるかは評価のときに決める。買い＋候補艇 8 件の変化率の中央値 −70.4%、全艇 69 艇は −14.3%）。5 件なので結論は出さず、s21 要判断 1 の決定 (a)（手順を変えずに始め、最初の 1〜2 週で測る）のまま。詳細は report.md の W4
- **止め方・確認方法**（report.md「止め方・確認方法」に詳細）：
  - 確認：`Get-ScheduledTaskInfo -TaskName BoatEvPaperTrade`（LastTaskResult 0 異常なし／1 異常あり／2 設定・role・子の終了 2 で打ち切り／4 二重起動／5 内部エラー／130 中断／267009 実行中）、`data\today\autorun\<YYYYMMDD>.log` の最後の「まとめ」と `[異常]` の行（`Select-String -Path data\today\autorun\*.log -Pattern '\[異常\]' -Encoding UTF8`）、`boatev today --status`、`boatev autorun --plan`
  - 今日だけ止める・止め続ける：`data\today\autorun\STOP` を作る（消すまで毎朝すぐ終わる）
  - すぐ止める：`Stop-ScheduledTask -TaskName BoatEvPaperTrade`。翌日以降も止める：`Disable-ScheduledTask -TaskName BoatEvPaperTrade`（戻すのは `Enable-ScheduledTask`）
  - 手で `today --race` を混ぜてよいのはまだ記録されていないレースだけ。記録済みのレースを手で再実行すると bets_log の行が置き換わる（判定と T-5 が後の時刻になり、基準 2 の測定が変わる）
  - 前々日以前の未精算（PC が止まっていた日など）は自動では拾わない。`--status` の「当月の過去日の未精算」を見て手で `--settle --date`
- **検証**：ruff 2 本 exit 0、pytest **1,419 passed / 1 skipped**（s23 の 1,349 から新規 70 件＝`tests/test_autorun.py`。skip は既存の `tests/test_precheck.py:530`）。評価：plan 2 周（R1 MAJOR 3：内部エラーの記録・実行モードの事前の通し・朝の精算の再試行）、W1 2 周（R1 BLOCKER：朝の段取りの STOP）、W2 2 周（R1 MAJOR：`CREATE_NO_WINDOW` などのテスト）、W4a 2 周（R1 MAJOR 2：回収率の分母・cp932）、全体差分 1 周 APPROVE＋結果の記録の確認。`models/`・`reports/gate1_judgment.json`・`config.yaml`・閾値は変えていない（sha256 一致）。ゲート 1 は再実行していない
- **決定**（ADR の代わり。理由と却下した案は vault-notes）：自動運用は 1 日 1 プロセスの autorun が CLI を子プロセスで 1 本ずつ実行する形（却下：レースごとのタスク登録、PowerShell のループ）。時刻の規則（初回 7 分前・展示前は 1 分おきに 3 分前まで・終了 1 は 1 回再試行・5 連続で打ち切り）
- **要判断（利用者）**：
  1. `data/today/` のバックアップ先（自動化していない）。推奨は週 1 回の手動コピーから始め、置き場が決まったら autorun にコピーの段を足す
  2. タスクのログオンの種類（Interactive のまま＝ログオン中だけ動く／S4U に替える）。推奨はこのまま（PC をログオンしたままにし、Windows Update のアクティブ時間を 5〜23 時に）
- **後続への申し送り**：
  - 締切の変更（直前情報ページの「締切予定時刻が変更されております」）には追従しない。autorun も `run_race` も朝の races の `close_time` で動く。遅れると試行が実際の締切の 7 分前より早くなり、「展示前」が増えたり T-5 の時刻がずれたりしうる（基準 2 の分数の目安に効く。`decided_at` と `close_time` から後で数えられる）→ s27 で追随（s27 節）
  - 子の出力は終わってからまとめてログに書く（朝の `odds` の約 9 分はログが進まない）
  - タイムアウトで子を止めたとき、7-Zip などの孫プロセスが残るかは実機で未確認
  - 測定期間（12/24 から 14 日、50 件未満なら延長）の終わりに、ループ外の「ゲート 2 基準 2 の補正値」の行に値を固定する（今は固定しない）
  - 開始から 1 週ほどで、毎朝のログの `--settle --date` の出力（買い目の T-5 − 確定・確定オッズで EV ≥ 1.0 を保つ割合。この割合は買いの行だけで数えるので、候補艇を含む基準 1 そのものではない）を見る。スモークと同じ傾向なら、s21 要判断 1 の (b) `--race` を締切に寄せる（`FIRST_LEAD`）か (c) 薄いオッズの見送り規則を別タスクで比べる（どちらも基準 2 の測定はやり直し）
  - 朝の段取りの実測（手で動かした各段）：prepare 64 秒、前日分の odds 522.8 秒、pageparse 35 秒。前日に記録がある日は和で約 10.5 分の見込み（autorun での実測ではない）
  - 12/24 05:40 の初回の結果は翌朝のログ（`data\today\autorun\20261224.log`）と `Get-ScheduledTaskInfo` で確かめる。12/24 の朝は 12/23 の記録が無いので確定オッズの段（odds → pageparse → `--settle --date`）は飛ぶ。autorun が `--race` を実際に動かすのは 12/24 08:28 ごろが最初、確定オッズの段を通すのは 12/25 05:40 が最初

## s25-weekly-balance-limit で済んだこと・後続への申し送り（2026-12-24、実行PC）

s25 は、利用者が実弾移行時に切り替える候補の「週次残高連動上限」（利用者決定 2026-12-24：①残高は手入力ファイルで始める ②週上限は残高の 10%・1 点 1,000 円は維持 ③入力の無い週は前週の上限を据え置き、残高が減れば下げる ④ペーパートレード中は並行記録）を、ペーパートレードの本判定を変えずに仮想残高で並行記録する仕組みを足した。作業記録は `.claude/loop/s25-weekly-balance-limit/`（`brief.md`・`plan.md`（revision 3）・`review-plan-1〜3.md`・`W0/`・`W1a/`・`W1b/`・`W2/`・`W3/`・`all/`（各 report・review）・`report.md`・`state.md`・`vault-notes.md`・`logs/`（砂場）・`tools/`（砂場のツール））。

- **済み**（設計の要点。詳細は plan 2 節、書き方は spec「買い目決定と資金管理」の週次方式の小節と「当日の運用フロー」）：
  - **本判定の bets_log からの再生**：週次の判定は `today --race` が記録した行から後で再生して作る（`today.py` は変えない）。候補の艇・p\*・オッズは本判定の記録（買いは `boat`、候補つき見送りは `candidate_boat`）のもので、週次の予算で賭け金だけ付け直す。候補の無い行は見送り。本判定が月上限で止まっていても候補があれば判定する
  - **週の上限**：週（月曜〜日曜）の初めの残高の 10%（100 円切り捨て）。新しい入力のある週は入力から決め直し、入力の無い週は min(前週の上限, 仮想残高の 10%)（`input` / `held` / `lowered`）。週の上限は月曜の時点の残高で、その週で最初の `--update`（月曜の autorun の最後）で確定して固定する
  - **賭け金と日次損切り**：1 点上限は本判定と同じ（資金＝仮想残高の 2% かつ 1,000 円、ケリー k、100 円単位）を週の残りで抑える。日次損切りは週上限の 15%（`WEEKLY_DAILY_STOP_FRACTION`）
  - **仮想残高**：初期値は手入力（既定値なし。参考 50,000 円）。stake を判定時に引き、精算で払戻を足す（未精算は損失）。精算の規則は本判定と同じ（`betslog.settle_rows`）
  - **`boatev weekly --update` / `--status`**：`data/today/weekly/` に `balance.csv`（手入力、システムは書かない）・`weeks.json`（確定した週）・`bets/<YYYYMMDD>.parquet`（日ごとの再生結果）・`STOP`。`--status` は何も書かず、未保存の日もその場で再生する。締切予定から 15 分たっていないレースの艇・金額は出さない。HTTP は出さない
  - **autorun**：一日の最後（全レースと `today --status` の後）に `weekly --update` → `weekly --status` を回す。朝の段取りと本判定の子の順序・時刻は変えない。週次の失敗は `[異常]`（終了コード 1）だが本判定には影響せず、その日を打ち切らない。`data/today/weekly/STOP` で週次だけを止める
  - **spec・ROADMAP（W3）**：spec に週次方式の小節・手入力ファイルの書き方と入力忘れの挙動・ペーパートレード中の入力の仕方・コマンド表の行・置き場の 1 文、この節とフェーズ表・ループ外の行
- **検証**：ruff 2 本 exit 0、pytest **1,621 passed / 1 skipped**（本番ツリーで反映の後。s24 の 1,419 から新規 202 件＝`tests/test_weekly.py`（受入、赤で書いて以後無変更）・`test_weekly_unit.py`・`test_weekly_io.py`・autorun と CLI の追加。skip は既存の `tests/test_precheck.py:530`）。本判定の記録が不変：`test_main_records_unchanged`・`test_status_writes_nothing`（`data/` の下の週次以外の全ファイルのバイト列）、autorun の本判定の子の並び・時刻は既存テストの期待値のまま、週次の失敗（終了 1・2・タイムアウト）でもレースと `today --status` は同じ（`test_weekly_failure_does_not_touch_main_steps`）。`today.py`・`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml` は差分なし。`models/`・`reports/gate1_judgment.json`・`config.yaml` の sha256 は開始時と同じ。評価：plan 3 周（R1 BLOCKER 1：朝の段の週次のタイムアウトがレースを潰す → 一日の最後へ）、W2 1 周・W1a 1 周・W1b 2 周・全体差分 2 周で APPROVE
- **反映**：開発は git worktree（ブランチ `s25-weekly-wip`）で行い、本番ツリーのコードは 12/24 の autorun が「まとめ」を書く（22:43:20、168 R：記録 166・展示前のまま 2、LastTaskResult 1）まで変えなかった。22:43 に本番ツリーで squash merge → 検証 → コミット `cb7e13f`。タスク `BoatEvPaperTrade` は登録し直していない。週次の段が初めて動くのは **2026-12-25 の autorun の一日の最後**（`balance.csv` が無ければ未入力の案内だけで終了 0、`[異常]` なし）。反映の後の本番の `boatev weekly --status` は終了 0・未入力の案内・`data/today/weekly/` もロックも作らない
- **砂場の確認**（本体、`tools/sandbox_check.py`、`logs/sandbox-1.txt`・`sandbox-2.txt`。本番の `data/` は読むだけ）：一時フォルダに 12/23（s21 スモーク 15 行、成績・確定オッズあり）と 12/24（本番 136 行）の bets_log と processed を写し、`balance.csv` に `2026-12-23,50000` で動かした。週次の行数は両日とも本判定と一致。週 12/21 を start_day 12/23・上限 5,000 円（入力）・日次損切り 750 円で確定。12/23 は仮想の買い 3 件 1,400 円（全外れ）、12/24 は 2 件 900 円（未精算、日次損切りの見送り 81 件）。2 回目の `--update` は「進めるものは無かった」で週次のファイルも同じ。未入力の案内、記録が始まる前なら後から書いた行（12/29 に `2026-12-23`）でもその日付から始まることも確かめた
- **決定**（ADR の代わり。理由と却下した案は vault-notes）：
  - 週次は本判定の bets_log からの再生で作る（却下：`today --race` の中で週次も同時に判定・記録する案。本判定の経路と表示が変わり、稼働中のペーパートレードに影響しうる）
  - 週次の段は一日の最後に回す（却下：月曜朝の段取りに足す案。週次の子が止まっても本判定の時刻が変わらないようにするため）
  - 日次損切りは週上限の 15%（却下：0.10＝週上限が効かない、0.43＝週の前半で使い切る。本判定と同じく未精算を損失とみなすので実質は 1 日の購入上限になり、1/7 を 5% 刻みで切り上げた）
- **要判断（利用者）**：
  1. `data/today/weekly/balance.csv` の初期値を書く（書き方は spec 当日の運用フロー。例 `2026-12-28,50000,初期値`）。書くまでは記録は未開始（`--update` は終了 0）。記録が始まる前なら、後から書いても行の日付から再生される（`2026-12-24` の日付で書けば 12/24 から。砂場で 12/29 に `2026-12-23` の行で動かし 12/23 から始まることを確認）。未来の日付の行しか無いうちは、`--update`・`--status` は「入力の行はあるが日付がまだ来ていない」と案内し、その日付の夜（その日の autorun の一日の最後）の `--update` から記録が始まる
  2. 日次損切りの割合 0.15（他の案は 0.10・0.43）。確定済みの週は確定時の値で固定される
  3. ペーパートレード中の入力の仕方：最初に一度書き、以後は月曜に `boatev weekly --status` の「週初めの仮想残高」を手で写すか書かない（推奨。口座の実残高を書くと仮想の損益が消える）／月曜の仮想残高を自動で「読み取り」とみなす案（決定 1 から外れるので既定にはしていない。週次の記録は派生データなので退避して作り直せる）
  4. 週の上限を読む時刻を、brief の「月曜朝の段取り時」から月曜の夜（autorun の最後）に変えた。読む行は「月曜の日付まで」で同じ。月曜の日付の行は月曜の最終レースの締切の 10 分前までに書く（autorun は最後のレースの判定の直後、最終締切の 3〜7 分前に週を確定する）。それより後に書いた行は翌週から効く
  5. 実弾で週次に切り替えるときの CLAUDE.md の「月 1 万円を上限」の決まり・`config.py` の `MONTHLY_YEN_MAX`・`betting.MONTHLY_BUDGET_HARD_CAP_YEN` の扱い（仮想の週上限の合計は月 1 万円を超えうる。別の決定とタスクが要る）
- **後続への申し送り**：
  - 日 d は d+1 の夜に再生され、d−1 の成績（d の朝に取り込み済み）が入る＝オンラインで d の朝に分かっていた情報と同じ。d−1 の精算が遅れた日だけ、オンラインより後の情報を使う
  - 週次の再生は朝の精算・取り込みに依存する。当日（T）の行は保存せず、翌日の夜の `--update` で保存する
  - 締切予定（`close_time`）は番組表のもので、締切が遅れたレースもある。`--status` の 15 分の余裕はその分 → s27 から bets_log の close_time は変更後の締切
  - 作り直し（`weeks.json` と `bets/` を退避して `--update`）は元と同じにならない。全部の週がその時点の `balance.csv` で一度に確定し（月曜の時点で書かれていなかった行も使われる）、各日の判定はその時点で分かっている精算の結果を使う
  - 記録の開始日より前の日は、後で入力をさかのぼって書いても再生しない。最初の週を早めたいときは退避して作り直す
  - 週次の戻し方：`data\today\weekly\STOP` を作る（置いた後に動く週次の段から効く。実行中の autorun でも一日の最後の段の前に置けば当日から。飛ばした日は次の `--update` が追いつく）。コードは本番ツリーで、その日の autorun の「まとめ」の後に `git revert`

## s26-odds-decay-recording で済んだこと・後続への申し送り（2026-12-25、実行PC）

s26 は、締切までのオッズの減衰を後で分析するための記録だけを足した（本判定・賭け金・`--race` の時刻は変えない）。作業記録は `.claude/loop/s26-odds-decay-recording/`（`brief.md`・`context.md`・`plan.md`（revision 2）・`api.md`・`review-plan-1〜2.md`・`W0/`〜`W4/`（各 report・review）・`all/`（全体の評価）・`report.md`・`state.md`・`vault-notes.md`・`logs/`（ベースライン・リプレイ・砂場・反映）・`tools/`（リプレイ・砂場・本番の写し・sha256 の一覧））。

- **済み**（設計の要点。詳細は plan 2 節、書き方は spec「当日の運用フロー」のオッズ減衰の記録）：
  - **置き場**：`data/today/shadow/` に `probs`・`snapshots`・`final`（日ごとの parquet、`boatev/shadow.py`）、`pages/`（スナップショットの生 HTML）、`STOP`。追加だけで既存の `data/today/` は変えない。ロックは `.locks/shadow.lock`
  - **`today --race`**：bets_log・odds_t5 を書いた後に、全艇の p・q・p\*・EV・T-5 オッズと状態（priced / zero_votes / absent / unlisted）・モデル版数を `shadow/probs` に書く。失敗しても `[記録拡張]` の 1 行だけで本判定は変わらない
  - **`today --snapshot JCD R LABEL`**（`boatev/snapshot.py`）：T-10・T-2 のオッズページを 1 回取り、艇 1〜6 を `shadow/snapshots` に記録する。判定はしない。取得時刻が T-10 < T-5 < T-2 < 締切でなければ ok として書かず欠測（理由つき）にする
  - **autorun**：スナップショットの子は本判定の後ろ・次の本判定まで 40 秒以上あるときだけ 1 本ずつ動かす（再試行しない、窓内に始められなければ `no_slot`）。失敗は `[異常]` にせず、`shadow/STOP` で子だけ止まる。`まとめ:` は最後の行のまま
  - **`today --settle --date`**：確定オッズが 1 件以上あれば全艇の確定オッズを `shadow/final` に結合する
- **検証**：ruff 2 本 exit 0、pytest **1,774 passed / 1 skipped**（本番ツリーで反映の後。skip は既存の `tests/test_precheck.py:530`。s25 の 1,621 から新規＝`tests/test_shadow.py`・`test_snapshot.py`（受入、赤で書いて以後無変更）・`test_shadow_rerun.py`・`test_snapshot_extra.py`・`test_autorun_snapshot_plan.py`・autorun と CLI の追加）。worktree では 1,710 passed / 65 skipped（skip は fixtures/real）。本判定の不変：①既存記録のリプレイ（`tools/replay_check.py`。本番の 12/24・12/25 の 172 レースを保存した直前情報・T-5 のオッズページから `today.run_race` で再生）で、bets_log の decided_at 以外の全列・odds_t5・レースごとの標準出力が旧コード（aeb72c0）と新コード（7dfade8）でバイト単位で一致、probs は全レースにあり買い・候補艇の値が bets_log と一致。本番の行との一致は 170/172（違う 2 行は 12/24 徳山 7R・11R の p など、判定は同じ。processed の races・entries が 12/25 05:40 の `--settle` の parse で上書きされた入力の違い）②受入テストで on/off の本判定の子（cmd・開始・終了コード）・status と週次の開始・[異常]・最後の行が一致（固定 12 場面・乱数 30 場面、評価役の密な乱数 400 場面）③本番の締切での砂場（`tools/sandbox_autorun.py`。12/24・12/25 × 本判定 18 秒・子 10 秒／本判定 26 秒・子が毎回 35 秒でタイムアウト）で on/off 一致、重なり 0・ガード違反 0、ふつうの場面は T-10・T-2 とも全レースで子が動いた④拡張記録の失敗の注入（write_probs・write_final・record_snapshot・day_report・plan_snapshots の例外、壊れた表、runner の例外、ロック）で本判定の記録・標準出力（`[記録拡張]` の 1 行を除く）・終了コードが同じ。`today.py` の変更は差し込みの 2 か所とファイル名の受け渡しだけ。`betslog.py`・`betting.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py` は差分なし。`models/`・`reports/gate1_judgment.json`・`config.yaml` の sha256 は開始時と同じ。ゲート 1 は再実行していない。評価：plan 2 周（R1 MAJOR 4：STOP の拾い方・例外の囲い・表示の比較・W2 を high）、W1 2 周（R1 MAJOR：再実行＋失敗で古い probs が結合に混ざる）、W2 2 周（R1 MAJOR：終了 1 の経路のテスト）、W3 2 周（R1 MAJOR：時刻の来た本判定の前の欠測の書き込み）、全体差分 1 周 APPROVE。本物の子の起動（role=dev で取得前に終了）は 0.72〜0.78 秒。確定オッズの結合を本番の 12/24 で一時フォルダに作り（`tools/final_join_check.py`）、996 行・final_state priced 989・none 7
- **反映**：開発は git worktree（ブランチ `s26-odds-decay-wip`）で行い、本番ツリーのコードは 12/25 の autorun が「まとめ」を書く（20:41:22、180 R：記録 170・展示前のまま 10、LastTaskResult 1）まで変えなかった。22:50 に本番ツリーで squash merge → 検証ゲート（ruff 2 本・pytest）→ コミット `1e63188`。反映の前後で `data/today/` の既存ファイル 737 件と保護ファイル 5 件の sha256 が同じ（`tools/hash_today.py`）。反映の後の砂場（本番の締切で on/off）も同じ結果、`boatev autorun --plan` は終了 0。タスク `BoatEvPaperTrade` は登録し直していない（操作は同じ `autorun`）。新しい記録が初めて動くのは **2026-12-26 05:40 の autorun**（朝の `--settle --date 12/25` で `shadow/final/20261225`、各レースで `shadow/probs`・`shadow/snapshots`）。初回の確認：12/26 の autorun のログの `まとめ:` の直前の「スナップショット …」の行と `[記録拡張]` の有無
- **決定**（ADR の代わり。理由と却下した案は vault-notes）：
  - 判定時点の全艇の値は `today --race` が bets_log を書いた直後に別の表に記録する（却下：後で再計算＝processed が翌朝上書きされる、bets_log に列を足す）
  - T-10・T-2 は autorun が本判定の空き（次の本判定の試行まで 40 秒以上）でだけ別の子で 1 回ずつ取る（却下：`--race` の中で取る、別タスクで並行に回す、再試行する）
  - 確定オッズの全艇結合は `--settle` の中で `shadow/final` に作り直す（却下：bets_log の見送りの行に final_odds を書く）
- **要判断（利用者）**：仮決め（plan 6 節。どれも取り消しやすい）を推奨のままにするか：①置き場と表の形（`data/today/shadow/`、縦持ち、艇 1〜6）②窓 T-10 120 秒・T-2 60 秒、子の上限 35 秒・ガード 40 秒、再試行なし③T-2 は本判定が記録されなかったレースでも取る④最後の T-2 は status・週次の後（`まとめ:` は最終締切の約 1 分前に遅れる）⑤12/24・12/25 の probs は作らない⑥`shadow/STOP` でスナップショットだけ止める。ほかに、ページの要求が 1 レースあたり 2 件から最大 4 件に増える（1 日およそ 170 R × 2 = 340 件増、間隔の規則は同じ）
- **後続への申し送り**：
  - 減衰モデルの推定とシャドー採点は別タスク（記録が溜まってから）
  - 票数は単勝オッズのページに艇ごとの表示が無いので記録していない
  - 12/24・12/25 は `shadow/probs` が無い（再計算しない）。`shadow/final` はこの 2 日は bets_log の買い・候補艇の p だけ
  - 過去日の再生は、翌朝の parse で processed の races・entries が上書きされるので、本番の記録と完全には一致しない（入力の違い。旧コードと新コードの比較は同じ入力なので影響しない）
  - 戻し方：`data/today/shadow/STOP` でスナップショットの子だけ止める。全部戻すときは、その日の autorun の `まとめ:` の後に `git revert`。`shadow/` は本判定・週次から読まれないので残しても消しても影響しない

## s27-close-time-delay で済んだこと・後続への申し送り（2026-12-27、実行PC）

s27 は、レースの締切が遅れた（変更された）とき、番組表の締切のまま動いて判定が実締切より早い時刻になる・「展示前のまま」で記録されない問題（12/26 は大村 12R・宮島 6R・7R、12/25 は大村の 7 R）を、直前情報・オッズのページの「締切予定時刻」の表を読んで変更後の締切に追随することで直した（brief の案 (A)）。作業記録は `.claude/loop/s27-close-time-delay/`（`brief.md`・`context.md`・`plan.md`（revision 4）・`api.md`・`review-plan-1〜4.md`・`W0/`〜`W4/`・`all/`（各 report・review）・`report.md`・`state.md`・`vault-notes.md`・`logs/`・`tools/`）。

- **済み**（設計の要点。詳細は plan 2 節、書き方は spec「当日の運用フロー」の 259・266・273 行）：
  - **締切一覧の読み取り**（`boatev/closesched.py`、新規）：ページの「締切予定時刻」の表から R ごとの締切・変更の注記・当日のタブの表示を読む（見出しの R のリンクの場・日付を検査、ラベルの行のセルだけ、読めなければ None）。読み取り元は本判定（`today --race`）が保存した直前情報ページ（`data/today/pages/beforeinfo/`）の、その場の最新の読めるものだけ（新しい状態ファイルは作らない。スナップショットのページは本判定の予定に使わない）。「今の締切」は表の時刻が番組表以後ならその時刻、それ以外は番組表（中止の処理の途中で番組表より早い未来の時刻が入るため）。読み取りの失敗・例外は番組表の締切に戻るだけで、標準出力に何も足さない
  - **`today --race`**：取得前の検査は保存ページからの今の締切で、取得後は取った直前情報の表も当てる。今の締切が番組表と違うときだけ、取得時刻 ≥ 今の締切 → 終了 1、取得時刻 < 今の締切 − 8 分（`CHANGED_CLOSE_LEAD`）→ 終了 4「まだ早い」（オッズを取らず何も記録しない。`EXIT_TOO_EARLY`）、オッズの取得時刻 ≥ 今の締切 → 終了 1。保存ページでは遅れていたが取ったページで番組表に戻っていたら、取得時刻が番組表の締切以後なら終了 1。bets_log・probs・表示の締切は今の締切。締切が変わらないレースの経路は変更前のコードと同じ
  - **`today --snapshot`**：締切は今の締切。取得したオッズページの表の締切が使った締切と違えば `close_changed` の欠測。`shadow.record_snapshot` は既存の行の close_time が新しい行の close_time（None でない）と違えば置き換える（締切が変わる前に取った行を取り直した行で置き換える。元のオッズは `shadow/pages/` の HTML に残る）。close_time の無い欠測は ok を置き換えない
  - **autorun**：`--race` の子の後（終了 2 を除く）と起動時に、その場の最新の一覧を読み、まだ結末の無いその場のレースの今の締切を直す（`締切変更:` の行と jsonl `close_change`）。**未試行のレースの初回は番組表の締切 − 7 分のまま**（そこで取ったページで確かめ、遅れていれば終了 4 で変更後の締切 − 7 分へ。前のレースのページの遅れでは動かさない）。試行済みは max(前の試行 + 60 秒, 今の締切 − 7 分)、展示前は今の締切の 3 分前まで。打ち切り：当日のタブが順延・中止 → `cancelled`、表の時刻が番組表と違いページの取得時刻以前 → `closed`、今の締切が番組表 + 3 時間超 → `not_followed`（この 3 つは「5 レース続けて失敗」に入れず戻しもしない。`[異常]` は 1 回の読み取りで理由ごとに 1 行）、終了 4 の後に今の締切の 3 分前を過ぎる → `missed`、1 レースの `--race` は 12 回まで（`MAX_RACE_ATTEMPTS`、最後の試行の結末で終える）。T-10・T-2 の窓は今の締切で組み直し、新しい窓が過ぎたラベルは今の締切の `no_slot` で置き換える。`--plan` は初回（番組表の 7 分前）・今の締切・「（番組表 HH:MM から変更）」・順延・締切済みを出す
- **検証**：本番ツリーで ruff 2 本 exit 0、pytest **1,928 passed / 1 skipped**（反映の後。s26 の 1,774 から新規 154 件＝`tests/test_closesched.py`・`test_today_close_change.py`・`test_snapshot_close_change.py`・`test_autorun_close_change.py`（受入、赤で書いて以後は plan revision 4 の 5 件の書き直しだけ）・`test_closesched_unit.py`・`test_today_close_change_extra.py`・`test_autorun_close_change_e2e.py`（本物の `run_race`・`run_snapshot` を autorun の子として通す）。skip は既存の `tests/test_precheck.py:530`）。実サンプルの通し（`tests/test_today_real.py`、worktree では 7-Zip が無く skip）は反映の検証で落ち、実サンプルの 12/08 江戸川 1R のページが番組表 10:59 → 11:07 の遅れだったため（新しい規則どおり「まだ早い」）。番組表の 7 分前に 1 回目（終了 4）→ 今の締切の 7 分前に 2 回目（記録、close_time 11:07）の形に直した（評価 APPROVE）。本体の確認：①12/24〜12/27 の保存ページ 2,164 枚の締切の表で読めない 0。締切の変更は毎日 2〜6 場（1〜10 分）、記録済みのうち判定時に既に締切が変わっていたもの 40 件（12/24 6・12/25 12・12/26 10・12/27 12。実締切の 7.7〜16.8 分前に判定）②過去日の記録済み 466 レースのリプレイ（各レースの前に当日の bets_log を本番のそのレースより前の行に戻す）で、締切が番組表と同じ 423 件は旧コード（e7325df）とバイト単位で一致、変わった 43 件はまだ早い 21・close_time が変更後 7・同じ 13・取得前の警告 1 行だけ 2 ③実ページの時刻の並びで偽の子を動かす砂場（旧コードは本番の実績と一致）で、旧コードが記録したレースを落とさず、12/26 は記録 130 → 140（宮島 6R、大村 2・3・5〜9・11・12R）、三国は 09:07 の順延の表示で残り 11 R を止め、`--race` の子は 1 日 262 → 197 本。12/24 も 166 → 168（全体評価）④評価：plan 4 周（R1 B2 M2・R2 B1・R3 APPROVE・R4＝砂場の結果での初回の規則の変更 APPROVE）、W1 2 周（M1 表の形）、W2 2 周（M3）、W3 2 周（B1 revision 4・M1 spec）、全体 2 周（M3：ROADMAP・spec の 12 回・通しのテスト）、実サンプルのテストの修正 1 周。`betting.py`・`betslog.py`・`backtest.py`・`config.py`・`config.example.yaml`・`weekly.py` は差分なし。`models/`・`reports/gate1_judgment.json`・`config.yaml` の sha256 は開始時と同じ。ゲート 1 は再実行していない
- **反映**：開発は git worktree（`C:/Users/81901/boatev-s27-wt`、ブランチ `s27-close-delay-wip`。W3 の 1 周目は別の worktree）で行い、本番ツリーのコードは 12/27 の autorun が「まとめ」を書く（20:43:19、192 R：記録 192、異常 0、LastTaskResult 0）まで変えなかった。その後に本番ツリーで squash merge → 実サンプルのテストの修正 → 検証ゲート → コミット `312fd73`。反映と読み取りの確認（`autorun --plan`・`weekly --status`・`today --status`、どれも終了 0）の前後で `data/today/` の既存ファイルと保護ファイル 2,204 件の sha256 が同じ（`tools/hash_today.py`）。タスク `BoatEvPaperTrade` は登録し直していない（操作は同じ `autorun`）。新しい規則が初めて動くのは **2026-12-28 05:40 の autorun**。確認：その日の autorun のログの `締切変更:` の行・`[異常]` の行・`まとめ:` の結末の数（中止・締切済み）
- **決定**（ADR の代わり。理由と却下した案は vault-notes の ADR 0054〜0056）：
  - (A) 変更後の締切を公式ページの表から読んで追随する、を採った。(B)（当初締切 + 60 分まで再試行）は、T-5 が実締切から最大 60 分ずれ、中止レースで最大 60 回の要求になるので却下
  - 未試行のレースの初回は番組表の締切 − 7 分のまま（plan revision 4）。先回りして初回を遅らせる規則（revision 3）は、実ページの砂場で宮島 12/26 8R・12R（旧コードは記録できた）を落としたので却下
  - 締切が変わる前に取った T-10・T-2 の行は置き換える（列の締切を今の締切で一貫させる）
- **要判断（利用者）**：report.md の要判断（仮決め：上限 3 時間・12 回・8 分、番組表より早い時刻に追わない・締切済み・順延の扱い、T-10 の置き換え、結末の付いたレースを戻さないことと砂場で残った 4 件、ゲート 2 基準 2 の測定期間）
- **後続への申し送り**：
  - 一度結末の付いたレースは、後で遅れが分かっても試行し直さない。砂場（12/26）では、開催されたのに記録できないレースが 4 件残った：3 件（大村 1R・4R・10R）は締切 3 分前で再試行を終えた後に同じ場の次のページで締切がさらに遅れていた型、1 件（宮島 7R）は次の行の縮む型。砂場のページは旧コードの取得時刻のものだけなので、本番で本当に落ちるかは分からない
  - 遅れが自分のページの後で縮む型（宮島 12/26 7R：12:48〜12:53 のページで 13:17、実締切 13:06）は、変更後の締切 − 7 分の再試行が実締切の後になる（3 日分では、旧コードなら記録できたのに落ちる例は 0）
  - 実データでの遅延追随は、次に遅延が起きた日の autorun のログの `締切変更:` の行で確かめる
  - 戻し方：その日の autorun の `まとめ:` の後に本番ツリーで `git revert <s27 のコミット>`。新しい置き場・ファイルは無い（保存ページを読むだけ）。締切の変更のあった日の bets_log・probs・snapshots の close_time は変更後の締切のまま残る（列は同じ）

## s28-odds-decay-shadow で済んだこと・後続への申し送り（2026-12-27、実行PC）

s28 は、締切 5 分前のオッズが確定までに下がる（12/24〜12/26 の買い 30 件で変化率の中央値 −66%、確定 EV ≥ 1.0 は 3 件）ことを補正した EV で選んだ場合を、本判定とは別にシャドーで記録・採点する（M0＝本判定と同じ規則、M1＝候補の対数変化率の中央値、M2＝EV 帯 × オッズ帯の 12 セルを K=20 で縮小）。作業記録は `.claude/loop/s28-odds-decay-shadow/`（`brief.md`・`context.md`・`plan.md`（revision 2.1）・`api.md`・`review-plan-1〜2.md`・`W0/`・`W1/`・`W3/`・`W4/`（各 report・review）・`all/`（全体の評価）・`report.md`・`state.md`・`vault-notes.md`・`logs/`・`tools/`）。

- **済み**（設計の要点。詳細は plan 2 節、書き方は spec「オッズ減衰のシャドー補正」）：
  - **新モジュール `boatev/decay.py` とコマンド `boatev decay --report | --estimate | --update | --status`**：観測（レース × 艇）・除外（順つき）・分布レポート（3 母集団・層。既定の期間に今日を含めない）・推定・選別・採点・集計・昇格条件の判定。HTTP は出さない。本判定のモジュール（`today.py`・`betting.py`・`betslog.py`・`backtest.py`・`shadow.py`・`weekly.py`・`config.py`）は差分なし
  - **版と凍結**：`data/today/shadow/decay/params/v<N>.json`。書いた版は変えない（一時ファイル → 既存なら書かない排他の作成）。期間内の日がすべて完全な日（精算済み・中止でない全レースに 1 着・確定オッズの無いレース 1% 以下）でなければ推定しない（手動の `--estimate … --allow-incomplete` だけは承知のうえで書け、版の coverage に complete:false が残る）。版数は検査に落ちた版・select に出た版数も数えて使い直さない
  - **選別と採点**：選別は前夜に判定時点の列だけから `select/<日>.parquet` に書き（書いた行は変えない、締切以後の取得は `late`）、翌日の確定オッズの後に `scored/<日>.parquet` を作り直す。確定オッズ・成績は選別の入力にならない
  - **集計**：版ごとに推定期間内・後で M0・M1・M2 を同じ日の集合で集計（`summary.json`・`summary.txt`）。M0 と bets_log の役の艇の一致検査（0 のはず）
  - **正式版の自動作成**：ゲート 2 の測定期間（12/24 から 14 日＝2027-01-06、50 件未満なら延長）の全日が完全な日になった最初の `decay --update` が official を 1 回だけ作る（通常は 2027-01-07 夜。select より前に作るので、その夜の集計から v2 が出る）。期間の終わりより前は作らない。params/ に読めない・検査を通らない版が 1 つでもある晩は作らない（二重に作らないため。理由は summary.txt の先頭と `--update` の出力）。直せない欠けのときは手動の `--estimate --from 2026-12-24 --to <期間の終わり> --official --allow-incomplete`
  - **失敗の扱い**：`--update` は 1 日分の選別・採点の書き込みに失敗しても（Windows で読み手がいると `os.replace` が PermissionError）ほかの日と集計を書いて終了 1。失敗した日は次の晩に書き直す（選別は判定時点の記録だけなので結果は同じ）。手で `--update` を回すのは当日の `まとめ:` の後、`--report`・`--estimate` は昨日の bets_log を読むので朝の精算の間は避ける
  - **autorun**：一日の最後に status → 週次 → 最後のスナップショット → シャドー採点（`decay --update`、600 秒）→ まとめ。失敗は 1 行のログだけで `[異常]` にしない。`shadow/decay/STOP` で飛ばす
- **検証**：本番ツリーで ruff 2 本 exit 0、pytest **2,018 passed / 1 skipped**（反映の後。skip は既存の `tests/test_precheck.py:530`。s27 の 1,928 から新規 90 件＝`tests/test_decay.py`・`test_decay_cli.py`・`test_decay_real.py`・`test_autorun_decay.py`・`decay_helpers.py`（受入、赤で書いて以後は誤っていた 1 件の場面の書き直し 074c8e2 だけ）・`test_decay_io_errors.py`・`test_decay_guards.py`・`test_autorun.py`・`test_cli.py` の追加）。実データ（`tests/fixtures/real/decay/`、12/24〜26。git 外）で brief の実測を再現：買い 30 件 r 中央値 −66.2%・EV 1.89→0.63・保持 3/30、候補 262 件（除外は中止 1）−66.8%・保持 31/262、候補のオッズ帯 1〜2 −22.2%・2〜5 −43.1%・5〜10 −61.5%・10〜20 −69.1%・20〜50 −79.8%、12/26 の候補 79 件の T-2 → 確定 −33.3%。M0 と本判定の候補の不一致 0/322（12/26・12/27）。M0 の的中 57・回収率 0.711 は成績から独立に数えた値と一致。評価：plan 2 周（R1 M3、R2 APPROVE）、W1 2 周（R1 M2：書き込みの OSError・正式版の二重作成）、W3 2 周（R1 M1：既定値のテスト）、全体 2 周（R1 M2：守りの分岐の変異が緑・spec の食い違い）、受入テストの誤り 1 件（実装役が見つけ、本体が計算で確かめ、作者が直した）
- **反映**：開発は git worktree（`C:/Users/81901/boatev-s28-wt`、ブランチ `s28-decay-shadow-wip`）で行い、本番ツリーのコードは 12/27 の autorun が「まとめ」を書いた（20:43:19、192 R 記録、異常 0、LastTaskResult 0）後の 22:38 に squash merge → 検証ゲート → コミット `07015a2`。保護ファイル 5 つと `data/today` の 2,205 件の sha256 はゲート・decay の全コマンドの前後で不変。`boatev decay --estimate --from 2026-12-24 --to 2026-12-26` で v1（暫定版、候補 262 件、M1 l̂ −1.104 × 0.33）、`--update`（選別 12/24〜27・採点 12/24〜26）・`--status`・`--report`・`autorun --plan`・`weekly --status`・`today --status` はすべて終了 0。新しい段が初めて動くのは 12/28 05:40 起動の autorun の最後（推定期間後の最初の日は 12/27。12/28 の朝の精算の後、その夜に採点される）
- **決定**（ADR の代わり。理由と却下した案は vault-notes）：
  - 本判定のコードは変えず、新しいモジュールと子の段 1 つだけで足す（「リプレイ一致」は判定のコードが同じバイトであることと、C1 の hash・C2 の autorun の比較・M0 の整合 0/322 で代えた）
  - 選別は前夜に判定時点の列（`DECISION_COLUMNS`）だけから書き、書いた行は変えない。採点・集計は派生で毎晩作り直す
  - 推定・凍結は「完全な日」だけ（「精算済み＝確定オッズ 1 行以上」は凍結には弱い）。正式版は自動で作る（手動も残す）
  - 失敗は `[異常]` にしない（s26 のスナップショットと同じ。週次は `[異常]`）
- **要判断（利用者）**：plan 6 節の仮決め
  1. M2 の帯（EV 1.5・2.0、オッズ 5・10・20）と K = 20（12/24〜12/26 の候補の件数の偏りから丸めた事前固定）
  2. 正式版を自動で作る（手動の `--estimate --official` も残す）
  3. 全艇の母集団で M1/M2 にかけるのは probs のあるレースだけ。probs の無いレースは役の艇だけ
  4. 選別は 1 レース 1 艇。M1/M2 の資格（p_min・オッズ上限）は本判定と同じで、EV だけ EV_hat
  5. 昇格条件 3 のキャリブレーションの範囲 0.90〜1.10、欠測率の定義（入力の欠けの割合と、確定オッズ無し・stale の割合の大きい方）。12/24〜26 の推定期間内では M1 の選別 20 件・M2 4 件で、確定 EV の平均は 0.48・0.64（M0 0.67）。12/26・12/27 の選別は M1 約 4 件/日・M2 約 1 件/日（M0 79・104）で、条件 2（100 件）に M1 は約 25 日、M2 は約 100 日かかり、条件 4（M0 の 3 割）は今の l̂ では届かない
  6. 完全な日の確定オッズの欠けの許容 1%
  7. 手で `decay --update` を回すのは当日の `まとめ:` の後
  8. 失敗を `[異常]` にしない
  9. コマンド名 `boatev decay`、置き場 `data/today/shadow/decay/`
- **後続への申し送り**：
  - 昇格（本判定への組み込み）は範囲外。ゲート 2 の評価の後のゲート 2b で、正式版の推定期間後の結果を昇格条件（案）に当てて利用者が判断する
  - 12/24・12/25 は `shadow/probs` が無いので、この 2 日の全艇の母集団は T-5 の表の priced の艇だけ（0.0・欠場の艇を数えられない）
  - 新しい段が実データで動いたかは、12/28 の autorun のログ（`開始 decay` と `シャドー採点 2026-12-28:` の行、`[異常]` の行が増えていないこと、`まとめ:` が最後の行）と `boatev decay --status` で確かめる（実データでの確認は翌日のログ）
  - 書き込みに失敗した日はその晩の集計から外れ、summary.txt には印が無い（標準出力・autorun のログだけ）。壊れた版が残ると正式版の自動作成は毎晩見送られる（終了 0、理由は summary.txt の先頭）
  - 既存：spec「システム構成」のパッケージの木（`boatev/` の中身）が古い（autorun・weekly・shadow・decay が無い）
  - 戻し方：`data/today/shadow/decay/STOP` でこの段だけ止める。全部戻すときは、その日の autorun の `まとめ:` の後に本番ツリーで `git revert <s28 のコミット>`。`shadow/decay/` は本判定・週次・スナップショットから読まれないので、残しても消しても影響しない

## ループ外（利用者が実行・決定する）

- 実装順序 2（事前確認：過去日付のページ取得、Windows での 7-Zip 解凍）、5（長期取得）、8（学習期間の確定）、13（ゲート 1 の実行）は、実行PC・本番データが要るので利用者が実行する。コマンドは各フェーズの完了報告に書く
- spec「決めること」の 1 点の上限額：**決定済み（2026-12-10 利用者）**。1,000 円のまま変更なしで確定
- races.grade の出典：**決定・実施済み（2026-12-10、`s07-decisions`）**。`event_name` からの推定を `parse_b` に実装（特徴量 `MODEL_FEATURES` への追加は後続申し送り → **2026-12-22 利用者決定・`s15-grade-features` で実施**：順序の符号 一般=0〜SG=4、推定不能は null）
- 欠場の表記の確認（s04）：**実施済み（2026-12-10、`s07-decisions`）**。欠場 3 レース 6 ページを `tests/fixtures/real/pages/` に保存し、オッズ表記「欠場」・直前情報表記の実物確認と受け口テスト 3 件通過を完了
- ゲート 1 の判定（実装順序 13）：**実施済み・PASS（2026-12-22 23:28、利用者が実行PCで一度だけ）**。テスト期間（2025-07-01〜2026-06-30）、`model_blend_uncapped`・仮想資金 50,000 円・既定の閾値（EV 1.10・p* 0.05・オッズ 50・ケリー 0.25）で、上限なし 17,261 件・回収率 126.94%・95%CI 121.89〜132.03%。参考（月 1 万円上限あり）399 件・143.43%（数値は s19 の brief より。判定記録 `reports/gate1_judgment.json` は削除禁止・変更禁止）。以下は実行前の記述：仕組みは s10、月予算上限外しは s11 で実装済み。手順は「s11-today で済んだこと」の「ゲート 1 の実行手順（s11 で更新）」（長期取得・features・train・valid での閾値と仮想資金の決定の後に `--period test --confirm-gate1 --virtual-bankroll <円>` を一度だけ）。`reports/gate1_judgment.json` は消さない。判定は月予算上限・日次損切りを外した仮想資金（`model_blend_uncapped`）で行い、上限ありの `model_blend` は参考併記
- ペーパートレード（ゲート 2）：**2026-12-24 開始（2026-12-23 利用者決定）。`s24-paper-trade-ops` の自動運用（`boatev autorun`、タスク `BoatEvPaperTrade`、毎朝 05:40）で回す。止め方・確認方法は s24 節**。開始手順は「s11-today で済んだこと」の「ペーパートレード（ゲート 2）の開始手順」。ゲート 1 PASS と長期取得の終了（または停止）が前提。**準備を 1 つずつ進める（2026-12-22 利用者決定）**：準備①（上限で見送った行への候補記録）は **実施済み（2026-12-23、`s19-paper-prep-candidate-log`）**。準備②（today の T-5 の 0.0 対応）は **実施済み（2026-12-23、`s20-paper-prep-odds-zero`）**。準備③（today の実データのスモーク）は **実施済み（2026-12-23、`s21-paper-prep-today-smoke`）**。s21 要判断 2 件（締切前の単勝オッズの薄さ、展示前の場）は **2026-12-23 利用者が推奨どおりに決定**（s21 節）。準備④（基準 2 の補正値の文言案・基準 1 の記録の確認・today の「展示前」判別）は **実施済み（2026-12-23、`s22-paper-prep-gate2-criterion2`）**。基準 2 の文言（s22 要判断 1）と基準 1 の読み方（s22 要判断 2）は **2026-12-23 利用者が推奨どおりに決定、spec に反映済み（`s23-gate2-spec-record`）**。運用手順は spec「当日の運用フロー」
- ゲート 2 基準 2 の補正値（測定期間の値）：**未測定**。ペーパートレードの開始日から 14 日間（対象が 50 件未満なら 50 件に達した日まで、日単位）の変化率（確定 ÷ 締切 5 分前 − 1、買い目と候補艇）で測り、測定期間の終わりにここに固定する：中央値（補正値）・第 1〜第 3 四分位（範囲）・件数・期間・`--race` を実行した締切までの分数の目安。事後に動かさない。`--race` を実行する時刻を変えたら測定期間からやり直す（spec 基準 2、2026-12-23 決定）。開始日は 2026-12-24。`--race` の時刻の規則は autorun の定数（初回は締切 7 分前、「展示前」は 1 分おきに締切 3 分前まで、`boatev/autorun.py` の `FIRST_LEAD`・`RETRY_GAP`・`LAST_START`。s24）。分数の目安は bets_log の `decided_at` と `close_time` から数える。s27 では `--race` の時刻の規則の定数（`FIRST_LEAD` など）は変えず、基準を変更後の締切（bets_log の `close_time`）にしただけで、測定期間をやり直すかは s27 の要判断（推奨：やり直さない）
- オッズ減衰の分析（シャドー採点）（s26）：**s28 で実装（2026-12-27、`s28-odds-decay-shadow`、`07015a2`）**。暫定版 v1（12/24〜12/26）は反映の時点で作った。正式版（ゲート 2 の測定期間 12/24〜2027-01-06）は 2027-01-07 夜の autorun の最後の `decay --update` が自動で作る予定（50 件未満なら日単位で延びる。期間に完全でない日や壊れた版があれば作らず理由を出す → `decay --status` で確かめる）。本判定への組み込み（昇格）は未決で、ゲート 2 の評価の後のゲート 2b で利用者が判断する（昇格条件の案は spec「オッズ減衰のシャドー補正」）
- 週次方式の初期残高（s25）：未入力。利用者が `data/today/weekly/balance.csv` に書く（書き方は spec 当日の運用フロー）
- 実弾移行時の週次方式への切り替え（s25）：未決。月 1 万円の決まり・`MONTHLY_YEN_MAX`・`betting.MONTHLY_BUDGET_HARD_CAP_YEN` の変更を含む別の決定とタスク
- 直近 10 走の窓（s05）：**決定済み（2026-12-10 利用者）**。直近 1 年の窓の中の最後の 10 走で計算する（plan 仮決め 5 のまま）。将来、期間なしで遡るなら History と指紋の窓を変えて `FEATURES_VERSION` を上げる
- 長期取得（実装順序 5）：**完了（2026-12-21 06:47、B/K 各 2,535 日、odds/beforeinfo 各 891 日）**。全期間の parse は s12 でエラー 0（2026-12-21）、全期間の pageparse は s13 でエラー 0（2026-12-22、`PAGEPARSE_VERSION` "2"）。全期間の features は s15 でエラー 0（2026-12-22、`FEATURES_VERSION` "2"、grade を追加）。学習（段階 1・2）と valid のバックテストは s16 で実施（2026-12-22）。次は s16 要判断 1（valid の回収率 140% の点検をゲート 1 の前にするか）と、閾値の決定
- データ未登録の場の当日運用での扱い（s12 要判断 1）：**未決**。選択肢は「s12-parse-k-fix で済んだこと」の要判断 1
- 特払いの backtest・today での扱い（s12 要判断 2）：**決定済み（2026-12-21 利用者）**。単勝特払いのレースは全艇 70 円として精算する（s12 の選択肢 (b)）。**実施済み（2026-12-22、`s14-tokubarai-settle`）**
- 単勝 0.0（票数 0）の艇の下流での扱い（s13 要判断 1）：**決定済み（2026-12-22 利用者）**。今のまま（odds_win の行なし → そのレースは `incomplete_odds` で除外、コード変更なし）
- today（T-5）で 0.0 の艇があったときの扱い（s13 要判断 2）：**決定済み（2026-12-22 利用者）**。ペーパートレード前の別タスクで「0.0 の艇を候補から外して判定」に直す。**実施済み（2026-12-23、`s20-paper-prep-odds-zero`）**：p は出走艇、q は数値のある艇だけ、p\* は案 (D)、全艇 0.0 は `no_valid_runners` の見送り（s20 節）
- Windows Defender の除外設定（s13 要判断 3）：**決定済み（2026-12-22 利用者）**。除外しない
- 退避データ（`data/backup/s12-before/`・`s13-before/` など）：**決定済み（2026-12-22 利用者）**。features の確認後に利用者が削除（s15 で `s15-before/`（版 "1" の features 10 日分）も追加）。**実施済み（2026-12-22、`s16-train-valid`）**：s12-before/・s13-before/・s15-before/ と s13・s15 のログ類を削除。`s12-diff.txt`・`s12-parse.exit`・`s12-parse.log` は brief の対象外なので残した（消すかは利用者）
- 学習期間の直前情報ページの 24 行（s15 要判断 1）：**決定済み（2026-12-22 利用者）**。(b) 学習期間にほぼ値の無い 5 列（exhibition_course・tilt・tilt_rank・tilt_diff・parts_changed）を `MODEL_FEATURES` から外す。**実施済み（2026-12-22、`s16-train-valid`）**：`model.MODEL_EXCLUDED_FEATURES`。学習期間が直前情報ページの期間（2024-07-01 以降）にかかったら戻す
- valid の回収率 140% の点検（s16 要判断 1）：**決定済み（2026-12-22 利用者）**。ゲート 1 の前に、テスト期間を使わずに時点を点検する。**実施済み（2026-12-22、`s17-leak-audit`）**：リークなし。140% の大半は番組表の情報と市場の価格の差から来ている（番組表だけのモデルでも 137%）。残る候補は単勝市場の非効率と確定オッズでの判定（ゲート 2 で測る）
- ゲート 1 に進むか（s17 要判断 1）：**決定・実施済み（2026-12-22 利用者、PASS。上の「ゲート 1 の判定」）**。以下は決定前の記述：推奨は閾値を決めてから進む（閾値の感度分析は s18 で済み、閾値の決定待ち）。選択肢は「s17-leak-audit で済んだこと」の要判断 1 と `.claude/loop/s17-leak-audit/report.md` の要判断 1
- 閾値（EV・p*・オッズ上限など、s16 要判断 2）：ゲート 1 は既定の閾値のまま実行された（判定記録の `config.rules` と `config.yaml` の sha256 が s18 と同じことを s19 で確認）。以下は s18 時点の記述：**未決**。**valid での感度分析は実施済み（2026-12-22、`s18-threshold-sensitivity`）**：p* 下限 0.05・オッズ上限 50・ケリー係数 0.25 は事前に決めた規則で安定。EV 閾値 1.10 は規則上安定でない（今回の刻みで N2 が全値で落ちた。全値がゲート 1 の条件を満たす。本体の解釈では、補助の数から見て坂で、崖の形ではない）→ 要判断（選択肢は s18 節の要判断 1 と `.claude/loop/s18-threshold-sensitivity/report.md`）。ゲート 1 の前に決める
