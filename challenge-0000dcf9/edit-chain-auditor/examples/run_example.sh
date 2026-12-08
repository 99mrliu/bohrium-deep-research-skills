#!/usr/bin/env bash
# 合成示例端到端演示 / End-to-end SYNTHETIC demo for edit-chain-auditor.
# 候选图由 make_synthetic_case.py 模拟（代替真实生图模型），审计/修复/版本链
# 步骤与真实案例完全一致。运行产物全部写在 RUN 目录，不污染技能树。
#
# 用法: bash examples/run_example.sh [RUN_DIR]   (默认 examples/demo_run)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SKILL_ROOT="$(cd "$HERE/.." && pwd)"
SCRIPTS="$SKILL_ROOT/scripts"
RUN="${1:-$HERE/demo_run}"
DEMO="$RUN/input"
WORK="$RUN/work"
OUT="$RUN/output"
mkdir -p "$DEMO" "$WORK" "$OUT"

echo "== 0. 生成合成案例与模拟候选图 =="
python3 "$SCRIPTS/make_synthetic_case.py" --out "$DEMO" --emit-candidates "$WORK"

echo "== 1. 案例盘点：登记底图 v0、提取 output_contract =="
python3 "$SCRIPTS/case_intake.py" --input "$DEMO" --work "$WORK" \
  --base "$DEMO/base_figure.png"

echo "== 2. 第 1 轮验收（原始候选保护区被污染 -> 修复后通过） =="
python3 "$SCRIPTS/audit_round.py" \
  --base "$DEMO/base_figure.png" --candidate "$WORK/cand_r1.png" \
  --mask "$WORK/mask_r1.png" --report "$WORK/audit_r1.json" \
  --heatmap "$WORK/diff_r1.png" --repair "$WORK/edited_r1.png" \
  --ledger "$WORK/ledger.json" --base-version v0 --new-version v1 --round 1 \
  --note "species A: red -> purple"

echo "== 3. 第 2 轮验收（候选用错底图 v0 -> 继承漂移被检出并修复） =="
python3 "$SCRIPTS/audit_round.py" \
  --base "$WORK/edited_r1.png" --candidate "$WORK/cand_r2.png" \
  --mask "$WORK/mask_r2.png" --report "$WORK/audit_r2.json" \
  --heatmap "$WORK/diff_r2.png" --repair "$WORK/edited_r2.png" \
  --inherit round1="$WORK/mask_r1.png" \
  --ledger "$WORK/ledger.json" --base-version v1 --new-version v2 --round 2 \
  --note "TANK vessel: yellow -> orange"

echo "== 4. 修改前后对照图 =="
python3 "$SCRIPTS/make_comparison.py" \
  --panels "$DEMO/base_figure.png" "$WORK/edited_r1.png" "$WORK/diff_r1.png" \
  --labels "BASE V0" "ROUND 1" "RAW DIFF R1" --out "$WORK/comparison_r1.png"
python3 "$SCRIPTS/make_comparison.py" \
  --panels "$WORK/edited_r1.png" "$WORK/edited_r2.png" "$WORK/diff_r2.png" \
  --labels "BASE V1" "ROUND 2" "RAW DIFF R2" --out "$WORK/comparison_r2.png"

echo "== 5. 交付与 result.json =="
cp "$WORK/edited_r2.png" "$OUT/edited_image.png"
cp "$WORK/comparison_r1.png" "$WORK/comparison_r2.png" "$OUT/"
cp "$WORK/audit_r1.json" "$WORK/audit_r2.json" "$OUT/"
python3 - "$WORK" <<'PY'
import json, sys
work = sys.argv[1]
json.dump({"edited_image": "edited_image.png",
           "rounds_report": ["audit_r1.json", "audit_r2.json"],
           "comparison_sheet": ["comparison_r1.png", "comparison_r2.png"]},
          open(work + "/result_fields.json", "w"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPTS/finalize_result.py" --work "$WORK" --output "$OUT" \
  --assignments "$WORK/result_fields.json" --status complete \
  --uncertainty "合成示例：候选图由脚本模拟，非真实生图模型输出；指标仅反映本示例。"

echo "== 完成。产物见 $OUT =="
