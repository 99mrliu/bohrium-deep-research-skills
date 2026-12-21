#!/usr/bin/env bash
# 合成示例：真实模板构建、双 LibreOffice 导出和像素回归。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEMO="${1:-$(mktemp -d)}"
if [ -e "$DEMO" ] && [ -n "$(ls -A "$DEMO" 2>/dev/null)" ]; then
  echo "Refusing non-empty demo directory: $DEMO" >&2
  exit 2
fi
mkdir -p "$DEMO/input" "$DEMO/work" "$DEMO/output"
python3 "$ROOT/examples/minimal/make_fixture.py" --out "$DEMO/input"
python3 "$ROOT/scripts/run_case.py" prepare --input "$DEMO/input" --work "$DEMO/work" --output "$DEMO/output"
python3 "$ROOT/examples/minimal/fill_plan.py" --work "$DEMO/work"
python3 "$ROOT/scripts/run_case.py" finish --input "$DEMO/input" --work "$DEMO/work" --output "$DEMO/output"
python3 - "$DEMO/work/layout_plan.json" "$DEMO/work/bad_layout_plan.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1], encoding='utf-8'))
p['slides'][1]['bullets'] = ['UnbrokenOverflowToken' * 80]
json.dump(p, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
PY
if python3 "$ROOT/scripts/fit_layout.py" --plan "$DEMO/work/bad_layout_plan.json" --template-report "$DEMO/work/template_report.json" --output "$DEMO/work/bad_resolved.json" --report "$DEMO/work/bad_fit.json"; then
  echo "Negative overflow test unexpectedly passed" >&2
  exit 1
else
  echo "Expected negative test: unbreakable overflow rejected"
fi
printf 'SYNTHETIC_EXAMPLE_DONE=%s\n' "$DEMO"
