VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

（plan-reviewer、plan.md revision 1 に対する 1 周目。2026-12-22）

## 受入基準の対応

| 受入基準（brief） | work-item | テスト・検証 | 判定 |
|---|---|---|---|
| ruff 2 本緑、pytest 全通過（1,298 / 1 が基準、basetemp 回避策付き） | W1・全体（A6） | 本体が検証ゲートを再実行（コマンドは state.md:36-39） | 対応あり |
| 方針 1：MODEL_FEATURES 49→44、除外リストを明示、理由と戻す条件をコード・spec・ROADMAP に記録、today 側も同じ列を使うことの確認 | W1（A1〜A5）、W5 | `test_model_features` の書き直し、`test_feature_matrix_*`、`test_feature_read_columns_exclude_model_excluded`、`test_win_probs_ignore_excluded_columns`、`test_race_model_features_exclude_exhibition_columns` | 対応あり |
| モデルファイルと α・β が保存され、読み戻し検証（sha256・features・T）が通る | W2（A7） | `boatev train` の終了 0 と `analyze_model.py`（`load_fundamental`、`load_blend(verify_fundamental=True)`、sha256 の自前計算、44 列の確認） | 対応あり |
| valid バックテストのレポートが出て、指標が report.md にある | W3（A8） | `backtest --period valid` を既定と `--virtual-bankroll 50000` の 2 回。CSV から転記 | 対応あり |
| 退避データの削除前後の一覧・サイズ・空き容量が report.md にある | W4（A9） | 削除前の集計、`Test-Path`、削除後の空き容量 | 対応あり |
| 方針 6：コミット・push、ROADMAP の s16 節、vault-notes | W5（A10） | 全体差分の評価 | 対応あり |

## 指摘

BLOCKER・MAJOR に当たる指摘はありません。plan の前提をコードで確かめた結果は次のとおりで、どれも plan の記述と合っていました。

- **推論は学習時の列で行われる**
  - `boatev/model.py:401-410`：`FundamentalModel.features` は JSON の `meta["features"]` を返し、`scores` は `feature_matrix(table, self.features)` で予測する。
  - `boatev/backtest.py:1374`：features から読むのは `fm.features` の列だけ。
  - `boatev/today.py:1340-1346`：スキーマの全列で表を作り、`fm.win_probs` に渡す。
  - backtest・today・blend・cli のどこにも、`MODEL_FEATURES` やモデルの `features` との照合は無い（grep で確認）。
  - したがって「today・backtest の本体は変えなくてよい」「49 列の旧モデルも読める」という §3-3 の判断は成り立つ。
- **MODEL_FEATURES の参照先は列数に追従する**
  - `boatev/model.py:332,355-356,380-381` と `boatev/train.py:66-68,309,326` は `MODEL_FEATURES` を参照しているので、列が減っても追従する。
  - 合成モデルを作るテスト（`tests/test_backtest.py:1762-1787`・`test_backtest_report.py:619-637`・`test_blend.py:385-409`・`test_cli.py:808-826`・`tests/today_helpers.py:261-280`）は `len(MODEL_FEATURES)` を使い、`boat`・`nat_win`・`jcd`・`wind_dir` だけを index で引いている。
  - 除外する 5 列を直接参照しているのは、`tests/test_model.py:332,336-337`（plan で書き直す対象）と `tests/test_today.py:1763-1765` の 2 か所。後者は today の特徴量表を見ているだけなので、そのまま通る。
- **5 列の位置**：`boatev/features.py:86-108` と `REL_METRICS`（`:69-81`、tilt が末尾）から、12・13・14・38・39 番目（1 始まり）。plan の記述と一致する。
- **backtest の 2 回実行**
  - `boatev/backtest.py:1069-1078,1117-1168` を見ると、`--virtual-bankroll` が効くのは `model_blend_uncapped` の初期資金だけで、`model_blend`・`market_q` は `eff_bankroll` を使う。§3-6 の「上限なし戦略以外は 1 回目と同じになるはず」と合う。
  - `--virtual-bankroll` が必須なのは test のときだけ（`boatev/cli.py:617`）で、valid では付けても付けなくても動く。
  - 50,000 円は利用者が 2026-12-15 に決めた値（コミット `bd6bbee`）。
- **summary.csv の列**：`boatev/backtest_report.py:42-65` に `skip_<理由>` と `last_bet_date` がある。W3 の見送り内訳は CSV から取れる。
- **load_blend の呼び方**：`boatev/blend.py:548-553` は `fundamental` を省略すると内部で `load_fundamental` を呼ぶので、§W2 の呼び方で通る。
- **先例と矛盾しない**：`.claude/loop/s06-train-fundamental/vault-notes.md:11,14` で grade を MODEL_FEATURES から外し、「出典が決まったら戻す」とした例がある。今回の「戻す条件付きで外す」はこれと同じ形。
- **仕様と矛盾しない**
  - 除外は検証期間の段階での特徴量の変更で、spec「検証」の「閾値や特徴量をいじるのは検証期間までに限る」の範囲に入る。
  - 時点ルール 3 への追記も、利用者の決定を記録する形で、仕様の原文とは矛盾しない。
- **テスト期間に触れない**
  - `boatev/parse.py:369-388` の `read_processed` は、start・end を両方渡すと期間内のファイルだけを直接組んで読む。
  - `boatev/train.py:581-597` は train・valid の期間だけを読む。

## 確認できなかったこと

- **`data/backup/` の実際の中身**：指示に従い `data/` は開いていない。削除対象と残す項目の一覧は plan §1 の偵察結果をそのまま採った。`s12-diff.txt`・`s12-parse.*` を残す解釈は、brief.md:44-48 の「s13 / s15 の実行ログ類」「上記以外は消さずに報告」と矛盾しない。
- **W1 docstring に入れる予定の「valid・test は 98% 前後に値がある」の test 側**：s15 の測定（`.claude/loop/s15-grade-features/report.md:80-85`）は train と valid だけで、test 期間の null 率は測っていない（測ってはいけない）。指摘にはしないが、docstring と spec の文言は「valid は 98% 前後」にとどめるのが正確。
- **実データでの学習の所要時間とメモリ**（約 151 万行 × 44 列 × 500 回、RAM 16 GB）：実行していないので確かめていない。
- **`analyze_model.py` が `ruff check .`・`ruff format --check .` の対象になるか**：`pyproject.toml:31-36` に除外の設定は無い。s15 の `verify_features.py` は同じ場所に置かれてコミットされているので、同じ扱いで通ると見ている。ruff を実際に流しての確認はしていない。
