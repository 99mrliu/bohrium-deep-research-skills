#!/usr/bin/env python3
"""Author explicit operations from inspected object identities (synthetic example only)."""
import sys
sys.dont_write_bytecode = True
import argparse, json
from pathlib import Path


def ref(page, quote):
    return [{"source": "paper.pdf", "page": page, "quote": quote}]


def ground(text, terms=(), kind="paraphrase"):
    return {"kind": kind, "text": text, "source_ref_index": 0,
            "required_terms": list(terms), "number_policy": "subset"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspection", required=True)
    ap.add_argument("--kind", choices=["edit", "create"], required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    inspection = json.loads(Path(args.inspection).read_text(encoding="utf-8"))
    base = inspection["authoring_base"]
    operations = []
    if args.kind == "edit":
        slides = inspection["state"]["slides"]
        body = {s["slide_index"]: next(x for x in s["shapes"] if x["name"] == "Body") for s in slides}
        operations = [
            {"op_id": "edit-p2-result", "op": "update_text", "slide_index": 2,
             "shape_key": body[2]["shape_key"], "expected_before": body[2]["text"],
             "text": "Baseline: 42 ms\nObserved: 37 ms", "font_size_pt": 24,
             "reason": "Add the observed synthetic timing without changing any other page.",
             "source_refs": ref(2, "The baseline was 42 ms under the synthetic condition. Observed: 37 ms under the synthetic condition."),
             "grounding": ground("Baseline: 42 ms\nObserved: 37 ms", ["42 ms", "37 ms"])},
            {"op_id": "edit-p3-count", "op": "replace_text_in_shape", "slide_index": 3,
             "shape_key": body[3]["shape_key"], "expected_before": {"text_sha256": body[3]["text_sha256"]},
             "old": "Cohort A: 18 samples", "new": "Cohort A: 24 samples", "font_size_pt": 24,
             "reason": "Correct only the cohort-A count using the declared source page.",
             "source_refs": ref(3, "Cohort A: 24 samples; Cohort B: 24 samples."),
             "grounding": ground("Cohort A: 24 samples", ["24 samples"], "verbatim")},
            {"op_id": "edit-p4-geometry", "op": "move_or_resize", "slide_index": 4,
             "shape_key": body[4]["shape_key"], "expected_before": {"object_fingerprint": body[4]["object_fingerprint"]},
             "bbox_in": {"left": round(body[4]["bbox_in"]["left"] + 0.35, 4), "width": 6.8},
             "reason": "Move and narrow one identified object; preserve its text and all other shapes.",
             "source_refs": ref(4, "Geometry moved by 0.35 inch while text stayed fixed.")},
            {"op_id": "edit-p5-notes", "op": "set_notes", "slide_index": 5,
             "expected_before": {"notes_sha256": slides[4]["notes_sha256"]},
             "notes": "Explain that rollback compares normalized slide fingerprints, not binary identity.",
             "reason": "Update only speaker notes on page five.",
             "source_refs": ref(5, "Rollback compares normalized slide fingerprints."),
             "grounding": ground("Explain that rollback compares normalized slide fingerprints, not binary identity.",
                                 ["rollback", "normalized slide fingerprints"])},
        ]
    else:
        operations = [
            {"op_id": "create-p1", "op": "add_slide", "slide_key": "created-overview", "layout_name": "Blank",
             "expected_before": {"slide_absent": True}, "reason": "Create the first editable template-based page.",
             "source_refs": ref(1, "Synthetic study: local slide transactions")},
            {"op_id": "create-p1-title", "op": "add_text", "slide_key": "created-overview", "shape_key": "created-title-1",
             "expected_before": {"shape_absent": True}, "bbox_in": {"left": 0.8, "top": 0.7, "width": 11.5, "height": 1.0},
             "text": "Local transactions", "font_size_pt": 30, "reason": "Add the sourced synthetic title.",
             "source_refs": ref(1, "Synthetic study: local slide transactions"),
             "grounding": ground("Local transactions", ["transactions"])},
            {"op_id": "create-p1-body", "op": "add_text", "slide_key": "created-overview", "shape_key": "created-body-1",
             "expected_before": {"shape_absent": True}, "bbox_in": {"left": 0.9, "top": 2.0, "width": 10.8, "height": 1.5},
             "text": "Fingerprint guards prevent stale overwrites.", "font_size_pt": 24,
             "reason": "Add the synthetic mechanism statement.", "source_refs": ref(1, "Fingerprint guards prevent stale overwrites."),
             "grounding": ground("Fingerprint guards prevent stale overwrites.", ["Fingerprint guards"], "verbatim")},
            {"op_id": "create-p2", "op": "add_slide", "slide_key": "created-image", "layout_name": "Blank",
             "expected_before": {"slide_absent": True}, "reason": "Create a second page for a real inserted image.",
             "source_refs": ref(2, "Observed: 37 ms under the synthetic condition.")},
            {"op_id": "create-p2-text", "op": "add_text", "slide_key": "created-image", "shape_key": "created-body-2",
             "expected_before": {"shape_absent": True}, "bbox_in": {"left": 0.7, "top": 0.55, "width": 11.5, "height": 0.8},
             "text": "Observed: 37 ms under the synthetic condition.", "font_size_pt": 24,
             "reason": "Add the source-verifiable synthetic result.", "source_refs": ref(2, "Observed: 37 ms under the synthetic condition."),
             "grounding": ground("Observed: 37 ms under the synthetic condition.", ["37 ms"], "verbatim")},
            {"op_id": "create-p2-image", "op": "add_image", "slide_key": "created-image", "shape_key": "created-image-shape",
             "expected_before": {"shape_absent": True}, "path": "figure.png",
             "bbox_in": {"left": 2.0, "top": 1.8, "width": 8.8, "height": 4.0},
             "reason": "Insert the supplied synthetic PNG; it is not presented as measured research data.",
             "source_refs": ref(2, "The baseline was 42 ms under the synthetic condition.")},
            {"op_id": "create-p2-notes", "op": "set_notes", "slide_key": "created-image",
             "expected_before": "", "notes": "State explicitly that the image and values are synthetic fixtures.",
             "reason": "Record the synthetic-data limitation in speaker notes.", "source_refs": ref(2, "The baseline was 42 ms under the synthetic condition."),
             "grounding": ground("State explicitly that the image and values are synthetic fixtures.", ["synthetic"])},
        ]
    tx = {"schema_version": "slide-transaction-v1", "transaction_id": f"synthetic-{args.kind}-001",
          "base": base, "audit": {"overlap_allowlist": []}, "operations": operations}
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(tx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
