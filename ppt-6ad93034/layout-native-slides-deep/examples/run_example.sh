#!/usr/bin/env bash
# Synthetic end-to-end test. Usage: bash run_example.sh [persistent-test-root]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="${1:-${TMPDIR:-/tmp}/layout-native-slides-example}"
case "$ROOT" in ""|"/"|".") echo "Refusing unsafe test root: $ROOT" >&2; exit 2;; esac
if [[ -e "$ROOT" ]]; then
  echo "Refusing to overwrite existing test root: $ROOT" >&2
  exit 2
fi
mkdir -p "$ROOT"
export PYTHONDONTWRITEBYTECODE=1

for KIND in edit create; do
  INPUT="$ROOT/$KIND/input"
  WORK="$ROOT/$KIND/work"
  OUTPUT="$ROOT/$KIND/output"
  python3 "$HERE/make_fixtures.py" --root "$INPUT" --kind "$KIND"
  python3 "$HERE/../scripts/slide_tx.py" inspect --input "$INPUT" --work "$WORK" --output "$OUTPUT"
  python3 "$HERE/make_operations.py" --inspection "$WORK/inspection.json" --kind "$KIND" --output "$WORK/operations.json"
  python3 "$HERE/../scripts/slide_tx.py" apply --input "$INPUT" --work "$WORK" --output "$OUTPUT" --operations "$WORK/operations.json"
  cp "$OUTPUT/diff_audit.json" "$ROOT/${KIND}_applied_diff.json"

  if [ "$KIND" = edit ]; then
    BEFORE_STALE="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$OUTPUT/presentation.pptx")"
    python3 - "$WORK" <<'PY'
import json, pathlib, sys
work = pathlib.Path(sys.argv[1])
ops = json.loads((work / "operations.json").read_text())
inspection = json.loads((work / "inspection.json").read_text())
ops["transaction_id"] = "synthetic-stale-expected-before"
ops["base"] = inspection["authoring_base"]
# First operation is valid against the new base; the second retains its old
# text guard. Failure must prevent the first operation from being published.
slide2 = inspection["state"]["slides"][1]
body2 = next(s for s in slide2["shapes"] if s["name"] == "Body")
ops["operations"][0]["expected_before"] = body2["text"]
ops["operations"][0]["text"] = "MUST NOT BE PUBLISHED"
ops["operations"][0]["grounding"] = {"kind": "navigation", "text": "MUST NOT BE PUBLISHED",
                                     "source_ref_index": 0, "required_terms": [], "number_policy": "subset"}
(work / "stale_operations.json").write_text(json.dumps(ops, indent=2) + "\n")
PY
    if python3 "$HERE/../scripts/slide_tx.py" apply --input "$INPUT" --work "$WORK" --output "$OUTPUT" --operations "$WORK/stale_operations.json" >"$ROOT/stale.stdout" 2>"$ROOT/stale.stderr"; then
      echo "STALE TEST FAILED: replay unexpectedly succeeded" >&2
      exit 1
    fi
    AFTER_STALE="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$OUTPUT/presentation.pptx")"
    test "$BEFORE_STALE" = "$AFTER_STALE"
    python3 "$HERE/../scripts/slide_tx.py" rollback --work "$WORK" --output "$OUTPUT" --version v001_before
  fi
done

python3 - "$ROOT" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
edit = root / "edit" / "output"
diff = json.loads((root / "edit_applied_diff.json").read_text())
rollback = json.loads((edit / "transaction" / "rollback.json").read_text())
render = json.loads((edit / "render_audit.json").read_text())
create_render = json.loads((root / "create" / "output" / "render_audit.json").read_text())
from pptx import Presentation
create_prs = Presentation(str(root / "create" / "output" / "presentation.pptx"))
pictures = [shape for slide in create_prs.slides for shape in slide.shapes if shape.shape_type == 13]
assert len(pictures) == 1
picture = pictures[0]
assert abs((picture.width / picture.height) - 2.0) < 0.001
assert all(getattr(picture, name) == 0 for name in ["crop_left", "crop_right", "crop_top", "crop_bottom"])
assert diff["untargeted_zero_change"] is True, diff
assert diff["targeted_max_changed_pixel_ratio"] > 0, diff
assert rollback["normalized_object_text_geometry_match"] is True
assert render["status"] == "pass", render
assert create_render["status"] == "pass", create_render
failure = json.loads((edit / "transaction" / "last_failure.json").read_text())
assert "stale text fingerprint" in failure["error"], failure
assert "operations.operations[1].expected_before" in failure["error"], failure
metrics = {
  "synthetic_only_not_official_score": True,
  "edit_slide_count": 5,
  "target_pages": diff["target_pages"],
  "targeted_max_changed_pixel_ratio": diff["targeted_max_changed_pixel_ratio"],
  "untargeted_max_changed_pixel_ratio": diff["untargeted_max_changed_pixel_ratio"],
  "untargeted_zero_change": diff["untargeted_zero_change"],
  "rollback_normalized_fingerprint_match": rollback["normalized_object_text_geometry_match"],
  "stale_expected_before_atomically_rejected": True,
  "stale_attempt_preserved_presentation_binary": True,
  "create_pdf_page_count": create_render["pdf_page_count"],
  "create_image_aspect_ratio_preserved_without_crop": True,
  "edit_render_audit": render["status"],
  "create_render_audit": create_render["status"]
}
(root / "test_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
print(json.dumps(metrics, indent=2))
print("Artifacts retained at", root)
PY
