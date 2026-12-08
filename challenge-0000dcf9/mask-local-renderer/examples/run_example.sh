#!/usr/bin/env bash
# 合成示例端到端演示 / End-to-end SYNTHETIC demo for mask-local-renderer.
# 全程确定性渲染（不调用任何生图模型），演示 4 轮连续局部修改的版本链。
# 产物全部写在 RUN 目录，不污染技能树。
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

echo "== 0. 生成合成案例（装置示意图 + 阀门素材 + 4 轮计划） =="
python3 "$SCRIPTS/synth_case.py" --out "$DEMO"

echo "== 1. 版本库初始化：底图内容寻址登记为 v0 =="
python3 "$SCRIPTS/version_store.py" init --store "$WORK/store" \
  --base "$DEMO/base_apparatus.png" --case "$DEMO/case.json"

echo "== 2. 逐轮确定性渲染（每轮自动证明保护区零改动） =="
python3 "$SCRIPTS/render_case.py" --store "$WORK/store" \
  --plan "$DEMO/plan.json" --work "$WORK"

echo "== 3. 版本链完整性校验（逐文件重算 sha256 + 父链检查） =="
python3 "$SCRIPTS/version_store.py" verify --store "$WORK/store"

echo "== 4. 交付 =="
HEAD_ID=$(python3 -c "import json;print(json.load(open('$WORK/store/chain.json'))['head'])")
cp "$WORK/store/versions/$HEAD_ID.png" "$OUT/edited_image.png"
cp "$DEMO/base_apparatus.png" "$OUT/base_image.png"
cp "$WORK"/comparisons/*.png "$OUT/"
cp "$WORK"/reports/*.json "$OUT/"
python3 - "$WORK" <<'PY'
import json, sys
work = sys.argv[1]
chain = json.load(open(work + "/store/chain.json"))
json.dump({"edited_image": "edited_image.png",
           "change_log": "change_log.md",
           "round_reports": ["round_%d.json" % e["round"]
                             for e in chain["entries"] if e["round"] > 0]},
          open(work + "/result_fields.json", "w"), ensure_ascii=False, indent=2)
PY
python3 "$SCRIPTS/build_delivery.py" --store "$WORK/store" --output "$OUT" \
  --case "$DEMO/case.json" --assignments "$WORK/result_fields.json" \
  --status complete \
  --uncertainty "合成示例：确定性渲染演示，未调用生图模型；指标仅反映本示例。"

echo "== 完成。产物见 $OUT =="
