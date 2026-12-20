#!/bin/sh
# 运行完全合成的最小案例。用法：sh run_synthetic.sh WORK OUTPUT
# WORK 与 OUTPUT 必须位于 Skill bundle 之外；脚本不会在包内写测试产物。
set -eu

if [ "$#" -ne 2 ]; then
    echo "用法：sh run_synthetic.sh WORK OUTPUT" >&2
    exit 64
fi

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
SKILL_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd -P)
EXAMPLE_DIR="$SCRIPT_DIR/synthetic_case"
WORK=$1
OUTPUT=$2
mkdir -p "$WORK" "$OUTPUT"
WORK_ABS=$(CDPATH= cd -- "$WORK" && pwd -P)
OUTPUT_ABS=$(CDPATH= cd -- "$OUTPUT" && pwd -P)

case "$WORK_ABS" in
    "$SKILL_DIR"|"$SKILL_DIR"/*) echo "WORK 不得位于 Skill bundle 内：$WORK_ABS" >&2; exit 64 ;;
esac
case "$OUTPUT_ABS" in
    "$SKILL_DIR"|"$SKILL_DIR"/*) echo "OUTPUT 不得位于 Skill bundle 内：$OUTPUT_ABS" >&2; exit 64 ;;
esac

export PYTHONDONTWRITEBYTECODE=1
python3 "$SKILL_DIR/scripts/evidence_workbench.py" prepare \
    --input "$EXAMPLE_DIR/input" --work "$WORK_ABS"
cp "$EXAMPLE_DIR/revision.json" "$WORK_ABS/revision.json"
python3 "$SKILL_DIR/scripts/evidence_workbench.py" finalize \
    --input "$EXAMPLE_DIR/input" --work "$WORK_ABS" --output "$OUTPUT_ABS"

printf '\n合成示例输出：\n%s\n%s\n%s\n' \
    "$OUTPUT_ABS/result.json" "$OUTPUT_ABS/revised_discussion.md" "$OUTPUT_ABS/change_log.md"
