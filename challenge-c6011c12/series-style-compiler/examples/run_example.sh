#!/usr/bin/env bash
# ORIGINAL SYNTHETIC model-free compiler fixture; no image-model calls are made.
set -euo pipefail
if [ "$#" -ne 1 ]; then
  echo "usage: bash examples/run_example.sh /absolute/or/relative/output-directory" >&2
  exit 64
fi
SKILL_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$1")
case "$OUT" in
  "$SKILL_ROOT"|"$SKILL_ROOT"/*) echo "ERROR: outputs must stay outside the text-only skill bundle" >&2; exit 64 ;;
esac
PY=${PYTHON:-python3}
IN="$SKILL_ROOT/examples/input"
mkdir -p "$OUT/validation"

"$PY" "$SKILL_ROOT/scripts/style_compiler.py" compile \
  --manifest "$IN/series.json" --style "$IN/style.json" --output-dir "$OUT/approved"
"$PY" "$SKILL_ROOT/scripts/render_png.py" "$OUT/approved/"*.svg \
  --output-dir "$OUT/approved" --backend auto
"$PY" - "$OUT" <<'PY'
import hashlib, json, sys
from pathlib import Path
out = Path(sys.argv[1])
hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((out / "approved").glob("*.svg"))}
(out / "validation/approved_pre_hashes.json").write_text(json.dumps(hashes, indent=2) + "\n")
PY
"$PY" "$SKILL_ROOT/scripts/style_compiler.py" compile \
  --manifest "$IN/series_updated.json" --style "$IN/style.json" \
  --output-dir "$OUT/final" --approved-dir "$OUT/approved"
"$PY" "$SKILL_ROOT/scripts/render_png.py" "$OUT/final/"*.svg \
  --output-dir "$OUT/final" --backend auto
"$PY" "$SKILL_ROOT/scripts/style_compiler.py" verify \
  --manifest "$IN/series_updated.json" --style "$IN/style.json" --output-dir "$OUT/final"

"$PY" - "$OUT" <<'PY'
import hashlib, json, sys
from pathlib import Path
out = Path(sys.argv[1])
report = json.loads((out / "final/incremental_report.json").read_text())
audit = json.loads((out / "final/audit.json").read_text())
reused = report["unchanged_panels_reused_byte_identically"]
changed = report["panels_compiled_from_current_sources"]
assert reused == ["input", "readout"], reused
assert changed == ["incubation", "replication"], changed
records = {p["id"]: p for p in audit["panels"]}
pre_hashes = json.loads((out / "validation/approved_pre_hashes.json").read_text())
post_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((out / "approved").glob("*.svg"))}
assert pre_hashes == post_hashes, "incremental compilation modified a prior approved figure"
comparisons = []
for pid in reused:
    rel = records[pid]["output"]
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    same = digest(out / "approved" / rel) == digest(out / "final" / rel)
    assert same
    comparisons.append({"panel": pid, "byte_identical": same})
result = {"synthetic_fixture": True, "status": "pass", "unchanged": comparisons,
          "approved_figures_unchanged_by_incremental_run": pre_hashes == post_hashes,
          "replacement_and_addition_compiled": changed,
          "frozen_style_sha256": report["style_sha256"]}
(out / "validation/incremental_check.json").write_text(json.dumps(result, indent=2) + "\n")
PY

# Negative control 1: an unmapped semantic role must fail closed.
set +e
"$PY" "$SKILL_ROOT/scripts/style_compiler.py" compile \
  --manifest "$IN/failure_manifest.json" --style "$IN/style.json" \
  --output-dir "$OUT/validation/unmapped_role" >"$OUT/validation/unmapped_role.log" 2>&1
UNMAPPED_STATUS=$?
set -e
"$PY" - "$UNMAPPED_STATUS" "$OUT/validation/unmapped_role.log" <<'PY'
import sys
from pathlib import Path
status = int(sys.argv[1])
message = Path(sys.argv[2]).read_text()
assert status != 0, "unmapped role unexpectedly compiled"
assert "unmapped semantic role" in message, message
print("expected unmapped-role failure: pass")
PY

# Negative control 2: change a compiled label size, update only the stored hash so
# verification reaches semantic token checking, and require specific drift detection.
"$PY" - "$OUT" <<'PY'
import hashlib, json, shutil, sys
import xml.etree.ElementTree as ET
from pathlib import Path
out = Path(sys.argv[1])
drift = out / "validation/font_drift"
if drift.exists():
    shutil.rmtree(drift)
shutil.copytree(out / "final", drift)
svg = drift / "01_input.svg"
tree = ET.parse(svg)
node = next(el for el in tree.getroot().iter() if el.get("data-role") == "label")
node.set("font-size", "99px")
tree.write(svg, encoding="utf-8", xml_declaration=True)
audit_path = drift / "audit.json"
audit = json.loads(audit_path.read_text())
record = next(p for p in audit["panels"] if p["id"] == "input")
record["output_sha256"] = hashlib.sha256(svg.read_bytes()).hexdigest()
audit_path.write_text(json.dumps(audit, indent=2) + "\n")
PY
set +e
"$PY" "$SKILL_ROOT/scripts/style_compiler.py" verify \
  --manifest "$IN/series_updated.json" --style "$IN/style.json" \
  --output-dir "$OUT/validation/font_drift" >"$OUT/validation/font_drift.log" 2>&1
DRIFT_STATUS=$?
set -e
"$PY" - "$DRIFT_STATUS" "$OUT/validation/font_drift.log" <<'PY'
import sys
from pathlib import Path
status = int(sys.argv[1])
message = Path(sys.argv[2]).read_text()
assert status != 0, "font-size drift unexpectedly verified"
assert "token drift" in message and "font-size" in message, message
print("expected font-size drift failure: pass")
PY

# Renderer and finalizer must report partial rather than fabricate artifacts.
"$PY" "$SKILL_ROOT/scripts/render_png.py" "$OUT/final/01_input.svg" \
  --backend none --allow-missing --output-dir "$OUT/validation/no_renderer"
"$PY" "$SKILL_ROOT/scripts/finalize_result.py" --case "$IN/case.json" \
  --output "$OUT/validation/partial_result.json" --output-root "$OUT" --allow-missing

# Exercise the dict/JSON-Schema-like contract form in addition to case.json's list form.
"$PY" - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
case = {"case_id": "synthetic-dict-contract", "output_contract": {
  "properties": {
    "svg_outputs": {"type": "array", "artifacts": True},
    "style_config": {"type": "string", "artifacts": True}
  }, "required": ["svg_outputs", "style_config"]}}
values = {"svg_outputs": ["final/01_input.svg"], "style_config": "final/style_tokens.json"}
(out / "validation/dict_case.json").write_text(json.dumps(case, indent=2) + "\n")
(out / "validation/dict_values.json").write_text(json.dumps(values, indent=2) + "\n")
PY
"$PY" "$SKILL_ROOT/scripts/finalize_result.py" \
  --case "$OUT/validation/dict_case.json" --values "$OUT/validation/dict_values.json" \
  --output "$OUT/validation/dict_result.json" --output-root "$OUT"

"$PY" - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
final = out / "final"
values = {
  "svg_outputs": [f"final/{p.name}" for p in sorted(final.glob("*.svg"))],
  "png_previews": [f"final/{p.name}" for p in sorted(final.glob("*.png"))],
  "style_config": "final/style_tokens.json",
  "token_css": "final/style.css",
  "asset_registry": "final/asset_registry.json",
  "audit_report": "final/audit.json",
  "incremental_report": "final/incremental_report.json"
}
assert len(values["svg_outputs"]) == 4 and len(values["png_previews"]) == 4
(out / "validation/result_values.json").write_text(json.dumps(values, indent=2) + "\n")
PY
"$PY" "$SKILL_ROOT/scripts/finalize_result.py" --case "$IN/case.json" \
  --values "$OUT/validation/result_values.json" --output "$OUT/result.json" --output-root "$OUT"

"$PY" - "$OUT" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
complete = json.loads((out / "result.json").read_text())
partial = json.loads((out / "validation/partial_result.json").read_text())
dict_result = json.loads((out / "validation/dict_result.json").read_text())
no_renderer = json.loads((out / "validation/no_renderer/render_report.json").read_text())
assert complete["case_id"] == "synthetic-direction-B-01" and complete["status"] == "complete"
assert partial["case_id"] == "synthetic-direction-B-01" and partial["status"] == "partial"
assert all(key in partial for key in complete if key not in {"status", "errors", "warnings"})
assert dict_result["case_id"] == "synthetic-dict-contract" and dict_result["status"] == "complete"
assert no_renderer["status"] == "partial" and not list((out / "validation/no_renderer").glob("*.png"))
summary = {
  "synthetic_fixture": True, "model_calls": 0, "status": "pass",
  "checks": ["3-panel baseline compiled and rendered", "replacement plus addition compiled and rendered",
    "unchanged approved SVGs reused byte-identically", "4-panel independent verification passed",
    "unmapped role rejected", "font-size token drift rejected", "missing renderer reports partial without PNG",
    "list and dict dynamic output contracts finalized", "missing required contract values report partial"]
}
(out / "validation/summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary))
PY
printf '\nSynthetic example complete: %s\n' "$OUT"
