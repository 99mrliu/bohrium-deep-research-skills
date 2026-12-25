#!/usr/bin/env bash
# 合成示例：现场生成输入、执行、lint，并验证篡改必然失败。
set -euo pipefail
EXAMPLES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$EXAMPLES_DIR/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
# Set MPLCONFIGDIR or PREVIEW_DIR to a runtime-writable location outside the text bundle.
if [[ -z "${MPLCONFIGDIR:-}" ]]; then
  MPLCONFIGDIR="$(mktemp -d "${TMPDIR:-/tmp}/inference-evidence-lab-mpl.XXXXXX")"
  export MPLCONFIGDIR
  trap 'rm -rf -- "$MPLCONFIGDIR"' EXIT
else
  export MPLCONFIGDIR
fi
python3 "$EXAMPLES_DIR/make_synthetic.py"
for name in two_group multi_group; do
  input="$EXAMPLES_DIR/$name"
  output="$input/output"
  args=(
    --case "$input/case.json"
    --task "$input/task.md"
    --materials "$input"
    --output "$output"
    --synthetic-example
    --seed 20261225
  )
  if [[ -n "${PREVIEW_DIR:-}" ]]; then
    args+=(--preview-dir "$PREVIEW_DIR/$name")
  fi
  python3 "$SKILL_DIR/scripts/evidence_pipeline.py" "${args[@]}"
  python3 "$SKILL_DIR/scripts/evidence_lint.py" --output "$output"
  if [[ "$name" == two_group ]]; then expected=1; else expected=4; fi
  python3 "$EXAMPLES_DIR/check_example.py" --output "$output" --expected-cards "$expected"
done
printf '%s\n' 'ALL SYNTHETIC EXAMPLE CHECKS PASSED / 所有合成示例检查通过'
