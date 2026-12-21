#!/bin/sh
# 运行完全合成的 additional_changes 多段落案例；不在 bundle 内写测试产物。
set -eu
if [ "$#" -ne 2 ]; then
    echo "用法：sh run_additional_synthetic.sh WORK OUTPUT" >&2
    exit 64
fi
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd -P)
WORK=$1
OUTPUT=$2
mkdir -p "$WORK" "$OUTPUT"
WORK_ABS=$(CDPATH= cd -- "$WORK" && pwd -P)
OUTPUT_ABS=$(CDPATH= cd -- "$OUTPUT" && pwd -P)
case "$WORK_ABS" in
    "$SKILL_DIR"|"$SKILL_DIR"/*) echo "WORK 不得位于 Skill bundle 内" >&2; exit 64 ;;
esac
case "$OUTPUT_ABS" in
    "$SKILL_DIR"|"$SKILL_DIR"/*) echo "OUTPUT 不得位于 Skill bundle 内" >&2; exit 64 ;;
esac
EXAMPLE_DIR="$SCRIPT_DIR/additional_case"
INPUT_DIR="$EXAMPLE_DIR/input"
export PYTHONDONTWRITEBYTECODE=1
python3 "$SKILL_DIR/scripts/defense_diagnostics.py" scan \
    --case "$INPUT_DIR/case.json" \
    --draft "$INPUT_DIR/materials/discussion.md" \
    --out "$WORK_ABS/scan.json"
python3 "$SKILL_DIR/scripts/defense_diagnostics.py" finalize \
    --case "$INPUT_DIR/case.json" \
    --draft "$INPUT_DIR/materials/discussion.md" \
    --scan "$WORK_ABS/scan.json" \
    --revision "$EXAMPLE_DIR/revision.json" \
    --output "$OUTPUT_ABS"
printf '合成 additional_changes 示例完成：%s\n' "$OUTPUT_ABS/result.json"
