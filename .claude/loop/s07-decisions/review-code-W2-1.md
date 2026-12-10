VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0 / 既存: 2

## 受入基準の対応
| 受入基準 | 実装箇所 | 担保するテスト | 判定 |
|---|---|---|---|
| AC-2a: `boatev/parse_b.py` に `event_name` から `grade`（`SG` / `G1` / `G2` / `G3` / `一般`、不明時は `None`）を推定する規則が実装され、`parse_b` が `races.grade` を埋める | `boatev/parse_b.py:40-146` (`GRADES` 定数、規則 1〜8 の正規表現群、NFKC 正規化付き `infer_grade`)、`boatev/parse_b.py:276,321` (`_parse_block` で `grade = infer_grade(event_name)` を算出し各レース dict の `grade` に設定) | `tests/test_parse_b.py:677-826` (`test_infer_grade_examples`: `None`/空文字・全角/ローマ数字 NFKC・英数字境界・併催優先・固定大会名・周年記念 50 年閾値・場外/附帯施設語除外と大小文字無視/境界・紛らわしい非該当例・企業冠 `None` の計 131 ケース)、`tests/test_parse_b.py:829-860` (`test_parse_b_infers_grade_from_event_name`: 6 場 × 2R で `SG`/`G1`/`G2`/`G3`/`一般`/`None` 全種を `parse_b` 経由で検証)、`tests/test_parse_b.py:126,590-595` (既存合成フィクスチャ `NAME_04`/`NAME_20` の `None` 互換) | 充足 |
| AC-2b: `boatev/parse.py` の `PARSE_VERSION` が `"2"` に上がり、既存実データ 10 日分（`2023-12-09`, `2025-12-09`, `2026-11-09`, `2026-12-02..08`）の再実行がエラー 0 で完了し、grade 分布（件数・null 割合）が `report.md` に記録される | `boatev/parse.py:39` (`PARSE_VERSION = "2"`)、`boatev/parse.py:55` (`SCHEMAS["races"]` の `grade` コメント更新)、`boatev/parse.py:119,245,259,326` (`_combine` で B 由来の `grade` を引き継ぎ、K のみレースは `None` を維持、指紋メタデータに `PARSE_VERSION` を記録) | `tests/test_parse.py:529-537` (`test_fingerprint_in_metadata`: `PARSE_VERSION == "2"` およびメタデータ `b"2"` を固定)、`tests/test_parse.py:540-565` (`test_run_parse_writes_inferred_grade_and_k_only_null`: `run_parse` 経由の Parquet 出力で `G1`/`一般` 推定と K のみ日の `grade=None` を検証)、`tests/test_parse.py:508-517` (`test_reparse_when_version_changes`)、統括役による実データ 10 日分 `boatev parse --config config.yaml` 再実行（エラー 0、全 1,476 レース・全 60 種で誤分類 0 を確認、`state.md:97` に分布記録済み。`report.md` は全 W 完了後の最終工程で作成予定） | 充足 |

## 指摘
なし。

補足確認事項:
- `plan.md` 3.2 節との照合: 規則 1（明示表記 `SG` / `PG1` / `G1`〜`G3` / ローマ数字・英数字境界）、規則 2（`クイーンズクライマックスシリーズ`/`QCシリーズ` → `G3`、`レディースオールスター` → `G2`、`ヤングダービー`/`スピードクイーンメモリアル` → `G1`）、規則 3（SG 固定大会名・`チャレンジカップ` の併催優先および `レディース` 否定後読み・`グランプリ` 境界）、規則 4（G1 固定大会名・地区選手権・場外/附帯施設語除外の日本語＋ASCII 大小文字無視境界＋`開設(\d{2,3})周年記念` 50 年以上）、規則 5（G2）、規則 6（G3）、規則 7（一般、`MNBR` 境界含む）、規則 8（判定不能は `None`）が優先順位・正規表現ともに計画どおり実装・テストされている。
- 呼び出し元・契約の整合: `git grep` で `parse_b` / `PARSE_VERSION` / `grade` の参照箇所を確認した。`parse_b(text, date)` のシグネチャは不変、`boatev/parse.py:335` と `tests/test_parse.py` / `tests/test_parse_b.py` / `tests/test_parse_real.py` に破壊なし。`PARSE_VERSION` 参照元（`boatev/pageparse.py`, `boatev/features.py`, 各テスト）は動的に `parse.PARSE_VERSION` を参照しており整合している。
- 既存テスト変更の妥当性: 既存テストの変更は `tests/test_parse.py:530,537`（`test_fingerprint_in_metadata` で `PARSE_VERSION == "2"` と `b"2"` を明示固定）のみで、AC-2b・W2 仕様変更に沿った強化であり、検査の弱体化・削除・skip はない。
- 範囲・規約: 変更ファイルは W2 対象の 4 ファイル（`boatev/parse.py`, `boatev/parse_b.py`, `tests/test_parse.py`, `tests/test_parse_b.py`）のみ（スナップショット差分の残り 1 件は統括役更新の `.claude/loop/s07-decisions/state.md`）。`CLAUDE.md`（NFKC 正規化、推測で埋めない方針、テストの非ネットワーク・非 `data/raw/` 依存、Python 3.14 互換）および `docs/spec.md` に違反や陳腐化はない。

## チェックリスト
（`W2-brief.md` に信頼性チェックリストの個別項目指定なし。brief 記載の契約・規約項目を確認）
- NFKC 正規化および不明時に推測で埋めない方針 — 確かめた（`boatev/parse_b.py:121,146`、`tests/test_parse_b.py:679-702,767-783,810-817`）
- 既存合成フィクスチャ（`NAME_04`/`NAME_20`）の `grade is None` 互換および K のみ日の `grade is None` 維持 — 確かめた（`boatev/parse.py:259`、`tests/test_parse_b.py:126,595,816-817`、`tests/test_parse.py:132,563-565,604`）
- `PARSE_VERSION` のメタデータ反映と `pageparse.py`/`features.py` 指紋契約 — 確かめた（`boatev/parse.py:39,326`、`tests/test_parse.py:530,537`、`boatev/pageparse.py:226`、`boatev/features.py:562`）
- `data/raw/` へのコードからの直接アクセス禁止および `boatev/features.py` 未変更 — 確かめた（`git diff --stat`）

## 既存
- `boatev/features.py:123` — コメント `# races.grade のまま（いまは常に null。出典は要判断）` が、W2 により `races.grade` が推定されるようになった結果として古くなっている（`W2-brief.md` で「今回 features 側は変えない」と明記された W2 スコープ外ファイルのため未変更。全体仕上げ・`ROADMAP.md` 申し送り時の確認対象）。
- `boatev/model.py:297` — docstring `grade は string で全行 null のため入れない（plan 仮決め 9）。` が同上（`plan.md` 6 節で `MODEL_FEATURES` への `grade` 追加は今回対象外・`ROADMAP.md` 申し送り予定）。

## 確認できなかったこと
- `pytest` / `ruff` の自プロセスでの再実行および実データ 10 日分 Parquet の直接集計 — `--mode plan` の読み取り専用環境により python 実行権限が無いため、統括役による検証結果（`ruff check .` exit 0、`ruff format --check .` exit 0、`pytest` 749 passed / 4 skipped、実データ 10 日分 `boatev parse` エラー 0・全 1,476 レースの分布および全 60 種の目視確認）を前提とし、差分コードとテストの静的精査を行った（`boatev/parse_b.py`, `boatev/parse.py`, `tests/test_parse_b.py`, `tests/test_parse.py`, `tests/test_parse_real.py`, `CLAUDE.md`, `docs/spec.md`, `.claude/loop/s07-decisions/state.md`）。
- AC-2b の `report.md` への grade 分布記録 — `.claude/loop/s07-decisions/report.md` は全 work-item（W1〜W3）完了後の最終工程で作成予定のため本時点では未作成（分布数値は `.claude/loop/s07-decisions/state.md:78,97` に記録済み）。
