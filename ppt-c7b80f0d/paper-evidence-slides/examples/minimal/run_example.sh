#!/usr/bin/env bash
# 合成示例：真实执行索引、证据门禁、PPTX 构建和预览；不写回 bundle。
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
python3 - "$DEMO/work/deck_plan.json" "$DEMO/work/bad_plan.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1], encoding='utf-8'))
p['slides'][2]['bullets'][0]['text'] = p['slides'][2]['bullets'][0]['text'].replace('12.5%', '50%')
json.dump(p, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
PY
if python3 "$ROOT/scripts/evidence_gate.py" --plan "$DEMO/work/bad_plan.json" --index "$DEMO/work/source_index.json" --contract "$DEMO/work/contract.json" --report "$DEMO/work/bad_gate.json"; then
  echo "Negative test unexpectedly passed" >&2
  exit 1
else
  echo "Expected negative test: ungrounded number rejected"
fi
printf 'SYNTHETIC_EXAMPLE_DONE=%s\n' "$DEMO"
