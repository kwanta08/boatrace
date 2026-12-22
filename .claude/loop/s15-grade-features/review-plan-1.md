# review-plan-1（plan revision 1 の評価、plan-reviewer）

VERDICT: REVISE
BLOCKER: 0 / MAJOR: 1

計画の土台になっている事実は、コードで確かめた範囲ではすべて実在しました。指摘は 1 件で、spec と記録に残す「一般」の意味です。符号化そのものは変えなくてよく、文言の追加で解消できます。

## 受入基準の対応
| 受入基準 | work-item | テスト | 判定 |
|---|---|---|---|
| brief「ruff check / format 緑、pytest 全通過」 | W1（A1） | §6 の検証コマンド。既存の assert を変えてよい範囲は A9 で限定 | 対応あり |
| 方針 1「grade を数値符号化して features と MODEL_FEATURES に追加、対応表を spec / コードに明記、null の扱いを偵察して決め理由を記録」 | W1（A2・A3・A6・A10、§3-1・§3-2） | `test_grade_rank_matches_parse_grades`、`test_build_day_encodes_grade`、`test_model_features`、`test_feature_matrix_encodes_grade_from_build_day` | 対応あり。ただし対応表と理由の書き方に MAJOR 1 件 |
| 方針 2「FEATURES_VERSION "2"、旧コメントの更新、today も同じ符号化」 | W1（A5・A7・A10） | `test_features_version_is_2`、runner のメタデータ確認（test_features.py:849）、`test_prepare_features_base_encodes_grade`、既存の `test_prepare_base_features_match_build_day` | 対応あり |
| 方針 3「符号化・null・MODEL_FEATURES 整合の単体テスト、L1〜L9、既存テストを壊さない」 | W1（A3・A4・A6・A8・A9） | 上記に加えて `test_build_day_unknown_grade_is_error` と test_features_leak.py（変更なし） | 対応あり |
| 方針 4・受入基準「features 全期間 2,535 日、features_version がすべて "2"、エラー 0 が目標」 | W2（A11） | 実行ログと verify_features.py（全期間はメタデータと行数だけ） | 対応あり |
| 方針 5・受入基準「検証の数値が report.md にある」 | W2（A12） | verify_features.txt を report.md に転記 | 対応あり |
| 方針 6「コミット、push、ROADMAP s15 節、vault-notes.md」 | W3（A13） | push 後に git status・git log・ls で確認 | 対応あり |

## 指摘

### [MAJOR] spec に「一般=0」とだけ書くと、ふつうの一般戦も 0 だと読める。実際は名前の決まった一部のシリーズだけが 0 で、ふつうの一般戦の大半は null になる
- 該当: plan の §2 A10（spec :100 に書く文言）、§3-1・§3-2（理由の記録）、§1 の偵察表（「一般 7.70%」）、A12（report に載せる grade の分布）
- 理由: `boatev/parse_b.py:110-116` の `_IPPAN_RE` を見ると、「一般」になるのは開催名に次のどれかを含む場合だけ：ルーキーシリーズ、ヴィーナスシリーズ、ヴィーナスS第N戦、にっぽん未来プロジェクト競走、ミッドナイトボートレース、MNBR、一般戦。スポンサー名の冠がついたふつうの一般戦は、どの規則にも当たらず null（:145 の `return None`）。その結果、符号 0 は「一般戦の代表」ではなく「名前で特定できる一般格のシリーズ」を指し、ふつうの一般戦の大半は NaN 側に入る。A10 の文言だけではこの区別が spec に残らない。spec は仕様の正なので、後の工程がこの文言を前提に判断する。誤読したまま「null を 0 に寄せる」などに進むと「features 再実行＋再学習」の手戻りになる。brief は null の扱いの「理由を記録する」ことを求めており、いまの記録はこの前提を書いていない。train と valid の間の「一般」の割合の差（7.70% → 13.23%）も、A12 の report では説明なしの数字になる
- 示し方: `parse_b.py:110-116` の `_IPPAN_RE` の全文。`grade_recon.txt` の null 上位の開催名（スポンサー杯）は `_IPPAN_RE` のどれにも当たらない
- 取りうる選択肢（どちらも符号化は変えない）: (a) A10 の spec の文言と §3-2 の理由に「一般（0）は開催名で一般格と分かるシリーズ（`_IPPAN_RE` の列挙）だけ」「スポンサー名のふつうの一般戦は推定できず null（train で約 8 割）」を足す (b) (a) に加えて、A12 の report で grade の分布に同じ注記を付け、「一般」の train / valid の差の主な内訳（`_IPPAN_RE` のどの語に当たったか）を train / valid の範囲だけで出す

## 確認できなかったこと
- 全期間の実行時間の見込み（1 時間程度）— 実測していない。並行実行の安全性についての plan の主張はコード上は正しい（features.run_features :700-791、_KDays :480-539、History.snapshot の窓の切り捨て history.py:191-206）
- A7 のテストで合成の B の開催名を場ごとに書き換えられるか — `tests/today_helpers.py:53` の `place_b` は固定ファイルを置くだけ。`tests/test_parse.py:547` が同じ置き換え（`B_BYTES.replace`）を既に使っているので実現できると見ている
- today --race での grade の値 — `today.py:1330` は同じ `build_day` を通るので符号は揃う。A7 は --prepare 側だけ。経路が同じ関数なので MAJOR にはしていない
- 既存テストへの影響 — リポジトリ外の一時ディレクトリに W1 の最小の変更を当てて pytest を回した。grade で落ちたのは plan が書き換え対象に挙げた 4 件だけ（`test_features.py::test_schema_order_and_types`・`::test_base_columns`、`test_model.py::test_model_features`・`::test_feature_matrix_nulls_to_nan`）。48 → 49 列の合成モデルの影響で落ちる既存テストは無し（他の 5 件の失敗と skip の増加は写し先に requirements・.gitignore・7-Zip の設定が無いためで grade と無関係）。一時ディレクトリは削除済み
- ROADMAP の古い記述 — ROADMAP.md の :104（`CATEGORICAL_COLUMNS` に grade）、:109（grade は全行 null）、:130（48 列）は今回で古くなる。A13 は s15 節の追加だけで、これらを直すかは書いていない。履歴の記録なので指摘には含めていない
