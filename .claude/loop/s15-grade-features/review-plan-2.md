# review-plan-2（plan revision 2 の評価、plan-reviewer）

VERDICT: APPROVE
BLOCKER: 0 / MAJOR: 0

前周の MAJOR 1 件は解消。revision 2 の変更が新しく持ち込んだ仕様違反やデータ破壊は無し。revision 2 で書き足した事実は、コードと偵察の出力で照合し、すべて合っていた。

## 受入基準の対応
| 受入基準（brief） | work-item | テスト | 判定 |
|---|---|---|---|
| ruff check / format 緑、pytest 全通過（1,282 passed / 1 skipped が基準） | W1（A1・A9） | §6 の検証コマンド。既存の assert を変えてよい範囲は A9 で限定 | 対応あり |
| 方針 1：数値符号化、features と MODEL_FEATURES に追加、対応表を spec とコードに明記、null の扱いと理由の記録 | W1（A2・A3・A4・A6・A10、§3-1〜§3-5） | `test_grade_rank_matches_parse_grades`、`test_build_day_encodes_grade`、`test_build_day_unknown_grade_is_error`、`test_model_features`、`test_feature_matrix_encodes_grade_from_build_day` | 対応あり |
| 方針 2：FEATURES_VERSION を "2" に、旧コメントの更新、today も同じ符号 | W1（A5・A7・A10） | `test_features_version_is_2`、test_features.py:849、`test_prepare_features_base_encodes_grade`、既存の `test_prepare_base_features_match_build_day`（test_today.py:233） | 対応あり |
| 方針 3：符号化・null・整合の単体テスト、L1〜L9、既存を壊さない | W1（A3・A4・A6・A8・A9） | 上記に加えて test_features_leak.py（変更なし） | 対応あり |
| 方針 4・受入基準：全期間 2,535 日、features_version がすべて "2"、エラー 0 が目標 | W2（A11） | 実行ログと verify_features.py（全期間はメタデータと行数だけ） | 対応あり |
| 方針 5・受入基準：検証の数値が report.md にある | W2（A12） | verify_features.txt を report.md に転記 | 対応あり |
| 方針 6：コミット、push、ROADMAP の s15 節、vault-notes.md | W3（A13） | push 後に git status・git log・ls で確認 | 対応あり |

## 指摘
なし

参考（指摘ではない）：A13 で注記する ROADMAP の古い記述の一覧に、:74（s03：grade は常に null）、:216（s10）と :261（s11）の「grade 特徴量追加」の申し送りの再掲、:352（ループ外：「`MODEL_FEATURES` への追加は後続申し送り」）が漏れている。:352 はループ外の「現状」の欄で、s15 の後は事実と合わなくなる。W3 でループ外の欄を更新するときに併せて直せる程度で手戻りは起きないため指摘には含めない。
（本体の対応：plan の A13 に 4 か所を足した。）

## 確認できなかったこと
- 全期間の実行時間の見込み（1 時間程度）：実測していない。並行実行が安全だという主張は前周でコードを確かめている（features.py:700-791）
- A7 のテストで合成した B の開催名を場ごとに置き換えられるか：`tests/test_parse.py:547` が同じ `B_BYTES.replace` を使っている。`tests/today_helpers.py:53` の `place_b` は固定ファイルを置くだけなので、置き換えの手段は今回のテストで別に用意する必要がある。実現はできると見ている
- pytest は今回は回していない。既存テストへの影響は前周の試し当てを根拠にしている

## 前周指摘の解消状況
| 前周の指摘 | 判定 | 根拠 |
|---|---|---|
| [MAJOR] spec に「一般=0」とだけ書くと、普通の一般戦も 0 だと読める | 解消 | §1 に `_IPPAN_RE` の 7 語とスポンサー名の一般戦が null になること（parse_b.py:106-114・:144-146 と一致）、§3-2 に「0 と null を混ぜると区別が消える」、A10 の spec の文言、A12 の report の内訳と注記（前周の選択肢 (a)(b) の両方） |
