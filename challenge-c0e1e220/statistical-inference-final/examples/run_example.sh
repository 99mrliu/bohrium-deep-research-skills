#!/usr/bin/env bash
# 合成示例：现场生成、运行、正例断言和篡改预期失败断言。
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
EXAMPLE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$EXAMPLE_DIR/.." && pwd)"
PYTHON="${PYTHON:-python3}"
INPUT="$EXAMPLE_DIR/generated_input"
OUTPUT="$EXAMPLE_DIR/example_output"
WORK="$EXAMPLE_DIR/example_work"
TAMPER="$EXAMPLE_DIR/tamper_output"

# Targets are fixed descendants of this example directory, never user-supplied.
for target in "$INPUT" "$OUTPUT" "$WORK" "$TAMPER"; do
  case "$target" in "$EXAMPLE_DIR"/*) rm -rf -- "$target" ;; *) echo "unsafe target" >&2; exit 2 ;; esac
done
mkdir -p "$OUTPUT" "$WORK"

"$PYTHON" "$EXAMPLE_DIR/make_synthetic.py"
"$PYTHON" "$SKILL_DIR/scripts/lineage_pipeline.py" \
  --case "$INPUT/case.json" --task "$INPUT/task.md" --input-root "$INPUT" \
  --work "$WORK" --output "$OUTPUT" --seed 20261225
{
  printf '合成示例：正例独立审计；不是正式案例答案。\n'
  "$PYTHON" "$SKILL_DIR/scripts/lineage_check.py" --case "$INPUT/case.json" --output "$OUTPUT"
} | tee "$OUTPUT/audit_pass.txt"

{
  printf '合成示例：统计函数回归；不是正式案例答案。\n'
  "$PYTHON" -B "$EXAMPLE_DIR/test_regression.py"
  printf '合成示例：端到端、失败、篡改与确定性检查；不是正式案例答案。\n'
  "$PYTHON" -B "$EXAMPLE_DIR/test_end_to_end.py"
} 2>&1 | tee "$OUTPUT/regression_and_e2e.txt"

cp -R "$OUTPUT" "$TAMPER"
"$PYTHON" - "$TAMPER/cleaned.csv" <<'PY'
import csv, sys
path = sys.argv[1]
with open(path, encoding="utf-8", newline="") as f:
    rows = list(csv.reader(f))
header = rows[0]
col = header.index("response_mg")
rows[1][col] = "999999"
with open(path, "w", encoding="utf-8", newline="") as f:
    csv.writer(f, lineterminator="\n").writerows(rows)
PY
printf '合成示例：篡改后的预期失败审计；不是正式案例答案。\n' > "$OUTPUT/tamper_test.txt"
set +e
"$PYTHON" "$SKILL_DIR/scripts/lineage_check.py" --case "$INPUT/case.json" --output "$TAMPER" \
  >> "$OUTPUT/tamper_test.txt" 2>&1
TAMPER_STATUS=$?
set -e
if [[ $TAMPER_STATUS -eq 0 ]]; then
  echo "FAIL: tampered cleaned.csv was incorrectly accepted" | tee -a "$OUTPUT/tamper_test.txt" >&2
  exit 1
fi
printf 'EXPECTED FAILURE OBSERVED: checker exit=%s; cleaned row tampering rejected.\n' "$TAMPER_STATUS" \
  | tee -a "$OUTPUT/tamper_test.txt"
rm -rf -- "$TAMPER"
printf 'SYNTHETIC EXAMPLE COMPLETE: positive audit passed; tamper audit failed as expected.\n'
