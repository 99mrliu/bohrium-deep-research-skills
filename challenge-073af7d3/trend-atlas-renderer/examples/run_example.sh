#!/usr/bin/env bash
set -euo pipefail

EXAMPLES_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SKILL_DIR="$(CDPATH= cd -- "$EXAMPLES_DIR/.." && pwd)"
RENDERER="$SKILL_DIR/scripts/render_atlas.py"
GOOD_DIR="$EXAMPLES_DIR/synthetic_case"
BAD_DIR="$EXAMPLES_DIR/synthetic_bad_case"
GOOD_OUTPUT="$EXAMPLES_DIR/example_output"
PYTHON="${PYTHON:-python3}"
TMP_BASE="${TMPDIR:-/tmp}"
TMP_ROOT="$(mktemp -d "$TMP_BASE/trend-atlas-renderer.XXXXXX")"
cleanup() {
  case "${TMP_ROOT:?}" in
    "$TMP_BASE"/trend-atlas-renderer.*) rm -rf -- "$TMP_ROOT" ;;
    *) printf 'Refusing unexpected temp path\n' >&2; exit 1 ;;
  esac
}
trap cleanup EXIT

"$PYTHON" "$RENDERER" \
  --case "$GOOD_DIR/case.json" \
  --atlas "$GOOD_DIR/atlas.json" \
  --output "$GOOD_OUTPUT"

"$PYTHON" "$RENDERER" \
  --case "$GOOD_DIR/case.json" \
  --atlas "$GOOD_DIR/atlas.json" \
  --output "$TMP_ROOT/repeat"

for name in atlas.html trend.svg evolution.svg evidence_matrix.csv render_manifest.json review.md result.json; do
  diff -u "$GOOD_OUTPUT/$name" "$TMP_ROOT/repeat/$name"
done

"$PYTHON" - "$GOOD_OUTPUT" "$GOOD_DIR/case.json" <<'PY'
import csv
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

out = Path(sys.argv[1])
case = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
manifest = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
assert result["status"] == "ok"
assert result["case_id"] == case["case_id"]
assert set(case["output_contract"]) <= set(result)
assert manifest["external_dependency_count"] == 0
assert manifest["external_dependencies"] == []
assert manifest["figure_data_checks"]["trend"]["annual_totals_conserved"] is True
assert manifest["figure_data_checks"]["trend"]["rendered_cell_count"] == 12
assert manifest["figure_data_checks"]["evolution"]["rendered_transition_count"] == 5
assert manifest["figure_data_checks"]["evidence"]["matrix_row_count"] == 9
for item in manifest["files"]:
    payload = (out / item["path"]).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == item["sha256"]
    assert len(payload) == item["bytes"]
assert {item["path"] for item in manifest["files"]} == {
    "atlas.html", "trend.svg", "evolution.svg", "evidence_matrix.csv", "review.md", "result.json"
}
with (out / "evidence_matrix.csv").open(encoding="utf-8", newline="") as handle:
    rows = list(csv.DictReader(handle))
assert len(rows) == 9
assert all(re.fullmatch(r"atlas\.html#evidence-\d{3}", row["html_anchor"]) for row in rows)
html = (out / "atlas.html").read_text(encoding="utf-8")
assert "<caption>" in html and 'scope="col"' in html and 'scope="row"' in html
assert 'lang="zh-CN"' in html and 'aria-labelledby=' in html
assert 'id="context"' in html and "实际检索与阅读协议" in html
assert "<script" not in html and "<link" not in html
assert 'href="http' not in html and 'src="http' not in html
for name, expected in (("trend.svg", "720"), ("evolution.svg", "760")):
    svg = (out / name).read_text(encoding="utf-8")
    assert 'width="1200"' in svg and f'height="{expected}"' in svg
    assert 'role="img"' in svg and "<title" in svg and "<desc" in svg
print("good example: contract, hashes, accessibility, anchors, counts, self-containment OK")
PY

# Injection test: use a temporary copy; never modify the source example.
"$PYTHON" - "$GOOD_DIR/atlas.json" "$TMP_ROOT/injected.json" <<'PY'
import json
import sys
from pathlib import Path
atlas = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
atlas["title"] = 'SYNTHETIC </text><script>alert("title")</script> & 虚构'
atlas["evidence"][0]["title"] = '<img src=x onerror=alert("record")> & "虚构"'
Path(sys.argv[2]).write_text(json.dumps(atlas, ensure_ascii=False), encoding="utf-8")
PY
"$PYTHON" "$RENDERER" --case "$GOOD_DIR/case.json" --atlas "$TMP_ROOT/injected.json" --output "$TMP_ROOT/injected"
"$PYTHON" - "$TMP_ROOT/injected" <<'PY'
import sys
from pathlib import Path
out = Path(sys.argv[1])
for name in ("atlas.html", "trend.svg", "evolution.svg"):
    text = (out / name).read_text(encoding="utf-8")
    assert "<script>" not in text
    assert '<img src=x onerror=' not in text
assert "&lt;script&gt;" in (out / "atlas.html").read_text(encoding="utf-8")
assert "&lt;img src=x onerror=" in (out / "atlas.html").read_text(encoding="utf-8")
print("escaping: HTML/SVG injection payloads remained text")
PY

# Exercise the two other render modes without changing the checked-in example.
for mode in stacked line; do
  "$PYTHON" - "$GOOD_DIR/atlas.json" "$TMP_ROOT/$mode.json" "$mode" <<'PY'
import json
import sys
from pathlib import Path
atlas = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
atlas["render"] = {"trend_mode": sys.argv[3]}
Path(sys.argv[2]).write_text(json.dumps(atlas, ensure_ascii=False), encoding="utf-8")
PY
  "$PYTHON" "$RENDERER" --case "$GOOD_DIR/case.json" --atlas "$TMP_ROOT/$mode.json" --output "$TMP_ROOT/$mode-out"
done

# A missing contract mapping must retain the original key and degrade honestly.
"$PYTHON" - "$GOOD_DIR/atlas.json" "$TMP_ROOT/partial.json" <<'PY'
import json
import sys
from pathlib import Path
atlas = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
del atlas["result_fields"]["atlas_report"]
Path(sys.argv[2]).write_text(json.dumps(atlas, ensure_ascii=False), encoding="utf-8")
PY
"$PYTHON" "$RENDERER" --case "$GOOD_DIR/case.json" --atlas "$TMP_ROOT/partial.json" --output "$TMP_ROOT/partial-out"
"$PYTHON" - "$TMP_ROOT/partial-out" <<'PY'
import json
import sys
from pathlib import Path
out = Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
manifest = json.loads((out / "render_manifest.json").read_text(encoding="utf-8"))
assert result["status"] == manifest["status"] == "partial"
assert result["atlas_report"].startswith("未提供：")
assert "CONTRACT_FIELD_UNMAPPED" in {item["code"] for item in manifest["warnings"]}
print("partial: missing contract value retained its key and was not disguised as ok")
PY

set +e
"$PYTHON" "$RENDERER" \
  --case "$BAD_DIR/case.json" \
  --atlas "$BAD_DIR/atlas.json" \
  --output "$TMP_ROOT/bad"
bad_code=$?
set -e
if [ "$bad_code" -ne 2 ]; then
  printf 'bad example: expected exit 2, got %s\n' "$bad_code" >&2
  exit 1
fi
"$PYTHON" - "$TMP_ROOT/bad" "$BAD_DIR/case.json" <<'PY'
import json
import sys
from pathlib import Path
out = Path(sys.argv[1])
case = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
errors = json.loads((out / "render_errors.json").read_text(encoding="utf-8"))
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
codes = {item["code"] for item in errors["errors"]}
assert {"COUNT_NOT_CONSERVED", "BROKEN_RECORD_REF"} <= codes
assert errors["status"] == result["status"] == "blocked"
assert set(case["output_contract"]) <= set(result)
assert not (out / "atlas.html").exists()
print("bad example: broken reference and non-conserved counts rejected with exit 2")
PY

# A missing input must still leave a machine-readable blocked result.
set +e
"$PYTHON" "$RENDERER" \
  --case "$TMP_ROOT/absent-case.json" \
  --atlas "$GOOD_DIR/atlas.json" \
  --output "$TMP_ROOT/missing-input"
missing_code=$?
set -e
if [ "$missing_code" -ne 2 ]; then
  printf 'missing input: expected exit 2, got %s\n' "$missing_code" >&2
  exit 1
fi
"$PYTHON" - "$TMP_ROOT/missing-input" <<'PY'
import json
import sys
from pathlib import Path
out = Path(sys.argv[1])
result = json.loads((out / "result.json").read_text(encoding="utf-8"))
errors = json.loads((out / "render_errors.json").read_text(encoding="utf-8"))
assert result["status"] == errors["status"] == "blocked"
assert result["case_id"] == "unknown"
assert errors["errors"][0]["code"] == "INPUT_OR_RENDER_VALIDATION"
print("missing input: blocked result and diagnostic were retained")
PY

printf 'All synthetic renderer checks passed.\n'
