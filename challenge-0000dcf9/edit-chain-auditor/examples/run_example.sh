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

echo "== 1.5 从案例文本形式化掩码，并生成目检叠加图 =="
python3 - "$DEMO" "$WORK" <<'PY'
import json, sys
case_dir, work = sys.argv[1], sys.argv[2]
case = json.load(open(case_dir + "/case.json", encoding="utf-8"))
for r in case["rounds"]:
    spec = {"units": "pixel",
            "include": r["target_regions"]["include"],
            "exclude": r["target_regions"].get("exclude", [])}
    json.dump(spec, open("%s/spec_r%d.json" % (work, r["round"]), "w"),
              ensure_ascii=False, indent=2)
PY
python3 "$SCRIPTS/make_masks.py" --base "$DEMO/base_figure.png" \
  --spec "$WORK/spec_r1.json" --out "$WORK/mask_r1.png" --overlay "$WORK/overlay_r1.png"
python3 "$SCRIPTS/make_masks.py" --base "$DEMO/base_figure.png" \
  --spec "$WORK/spec_r2.json" --out "$WORK/mask_r2.png" --overlay "$WORK/overlay_r2.png"
cmp -s "$WORK/mask_r1.png" "$WORK/mask_r1.ref.png" && echo "mask_r1 == reference mask (region formalisation is faithful)"
cmp -s "$WORK/mask_r2.png" "$WORK/mask_r2.ref.png" && echo "mask_r2 == reference mask (region formalisation is faithful)"

echo "== 2. 第 1 轮验收（底图版本由账本解析；保护区污染 -> 羽化回贴修复） =="
python3 "$SCRIPTS/audit_round.py" \
  --candidate "$WORK/cand_r1.png" --mask "$WORK/mask_r1.png" \
  --ledger "$WORK/ledger.json" --base-version v0 \
  --report "$WORK/audit_r1.json" --heatmap "$WORK/diff_r1.png" \
  --repair "$WORK/edited_r1.png" --feather 3 \
  --new-version v1 --round 1 --note "species A: red -> purple"

echo "== 3. 第 2 轮验收（候选用错底图 v0 -> 继承漂移被检出并修复） =="
python3 "$SCRIPTS/audit_round.py" \
  --candidate "$WORK/cand_r2.png" --mask "$WORK/mask_r2.png" \
  --ledger "$WORK/ledger.json" --base-version v1 \
  --report "$WORK/audit_r2.json" --heatmap "$WORK/diff_r2.png" \
  --repair "$WORK/edited_r2.png" --feather 3 \
  --inherit round1="$WORK/mask_r1.png" \
  --new-version v2 --round 2 --note "TANK vessel: yellow -> orange"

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
cp "$WORK/overlay_r1.png" "$WORK/overlay_r2.png" "$OUT/"
python3 - "$WORK" <<'PY'
import json, sys
work = sys.argv[1]
json.dump({"edited_image": "edited_image.png",
           "rounds_report": ["audit_r1.json", "audit_r2.json"],
           "comparison_sheet": ["comparison_r1.png", "comparison_r2.png"],
           "region_review": ["overlay_r1.png", "overlay_r2.png"]},
          open(work + "/result_fields.json", "w"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPTS/finalize_result.py" --work "$WORK" --output "$OUT" \
  --assignments "$WORK/result_fields.json" --status complete \
  --uncertainty "合成示例：候选图由脚本模拟，非真实生图模型。"

echo "== 完成。产物见 $OUT =="
