STATUS: DONE（W4 implementer sonnet/medium。報告ファイルへの書き込みは implementer のツールに拒否されたので、返事の全文を本体が写した）

## 変更
- docs/spec.md：コマンド表に `boatev today --snapshot JCD R LABEL`、システム構成に `data/today/shadow/` の段落（probs・snapshots・final・pages・STOP、バックアップ対象、本判定・週次から読まれない）、当日の運用フローの末尾に小節「オッズ減衰の記録（2026-12-25 追加）」
- .claude/loop/ROADMAP.md：updated、フェーズ表 12 行目（実装中）、s26 節の骨組み（数値は「（反映の後に記入）」）、ループ外に 1 行

## 検証
- ruff check . → All checks passed / ruff format --check . → 412 files already formatted

## 仮決めした点
- s26 はフェーズ表の 12 行目（前提 11）
- 後続への申し送りに戻し方（shadow/STOP・git revert）も足した
- 12/24・12/25 の final は bets_log の買い・候補艇の p だけ、と書いた

## 確認できなかったこと / 範囲外
- spec に shadow の表の列定義は書いていない（依頼の範囲外）
