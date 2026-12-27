#!/usr/bin/env python3
"""End-to-end synthetic regression for relation-graph-repair.

All images, labels and relations are synthetic. The test renders a watermarked
candidate, repairs its canvas, seals a fresh audit, finalizes editable outputs,
and checks negative cases and deterministic regeneration.
"""
import argparse
import copy
import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def seal(audit, image):
    audit = copy.deepcopy(audit)
    audit["image_sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
    return audit


def base_plan(case_id="synthetic-regression"):
    return {
        "case_id": case_id,
        "synthetic": True,
        "source_image": "source.png",
        "target": {"orientation": "portrait", "aspect_ratio": "3:4"},
        "nodes": [
            {"id": "a", "label": "Alpha", "bbox": [0.1, 0.1, 0.3, 0.2]},
            {"id": "b", "label": "Beta", "bbox": [0.1, 0.75, 0.3, 0.85]},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "b", "kind": "activation",
             "label": "activates", "observed_fault": "reversed"}
        ],
    }


def base_audit(image, case_id="synthetic-regression"):
    return {
        "image": image.name,
        "image_size": [600, 800],
        "synthetic": True,
        "nodes": [
            {"id": "a", "status": "pass", "label_exact": True, "visible": True,
             "bbox": [0.35, 0.10, 0.65, 0.25], "shape": "rounded_rect",
             "fill": "#dceeff", "stroke": "#3478a8", "evidence": "synthetic visual check"},
            {"id": "b", "status": "pass", "label_exact": True, "visible": True,
             "bbox": [0.35, 0.70, 0.65, 0.85], "shape": "rounded_rect",
             "fill": "#e9e1f8", "stroke": "#73569b", "evidence": "synthetic visual check"},
        ],
        "edges": [
            {"id": "e1", "status": "pass", "tail_node": "a", "head_node": "b",
             "marker": "arrow", "points": [[0.5, 0.25], [0.5, 0.70]],
             "unobstructed": True, "evidence": "synthetic full-path check"}
        ],
        "layout": {"status": "pass", "orientation_match": True,
                   "aspect_ratio_match": True, "tool_watermark_present": False,
                   "canvas_reaudit_required": False, "overlaps": [],
                   "unreadable_labels": [], "unintended_junctions": [],
                   "out_of_scope_changes": []},
        "limitations": [],
    }


def finalize(scripts, case, plan, audit, image, out, values=None, require_complete=True):
    args = [sys.executable, str(scripts / "finalize_delivery.py"),
            "--case", str(case), "--plan", str(plan), "--audit", str(audit),
            "--image", str(image), "--output-dir", str(out)]
    if values is not None:
        args += ["--values", str(values)]
    if require_complete:
        args.append("--require-complete")
    return subprocess.run(args, text=True, capture_output=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scripts-dir", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--work-dir", help="keep synthetic artifacts here for image inspection")
    args = parser.parse_args()
    scripts = Path(args.scripts_dir).resolve()
    temporary = tempfile.TemporaryDirectory(prefix="g02-regression-") if not args.work_dir else None
    root = Path(args.work_dir).resolve() if args.work_dir else Path(temporary.name)
    root.mkdir(parents=True, exist_ok=True)
    source = root / "source.png"
    good = root / "good.png"
    bad = root / "bad.png"
    Image.new("RGB", (600, 800), "white").save(source)
    Image.new("RGB", (600, 800), "white").save(good)
    Image.new("RGB", (600, 800), "black").save(bad)
    case = root / "case.json"
    plan_path = root / "plan.json"
    write_json(case, {"case_id": "synthetic-regression", "synthetic": True,
                      "output_contract": {"case_id": {"type": "string"},
                                          "corrected_image": {"type": "string"},
                                          "modification_notes": {"type": "string"},
                                          "visual_audit": {"type": "string"}}})
    write_json(plan_path, base_plan())

    checks = {}

    # 1. A same-size but different image must not inherit another image's audit.
    audit_path = root / "audit.json"
    write_json(audit_path, seal(base_audit(good), good))
    wrong_out = root / "wrong-image-out"
    wrong = finalize(scripts, case, plan_path, audit_path, bad, wrong_out)
    wrong_result = json.loads((wrong_out / "result.json").read_text(encoding="utf-8"))
    checks["rejects_same_size_stale_audit"] = wrong.returncode != 0 and wrong_result["status"] == "partial"

    # 2. A failed rerun must remove stale editable files from the output directory.
    good_out = root / "good-out"
    first = finalize(scripts, case, plan_path, audit_path, good, good_out)
    first_ok = first.returncode == 0
    reversed_audit = seal(base_audit(good), good)
    reversed_audit["edges"][0]["tail_node"] = "b"
    reversed_audit["edges"][0]["head_node"] = "a"
    reversed_path = root / "reversed.json"
    write_json(reversed_path, reversed_audit)
    second = finalize(scripts, case, plan_path, reversed_path, good, good_out)
    checks["failed_rerun_removes_stale_editable"] = (
        first_ok and second.returncode != 0 and
        not (good_out / "editable_layout.svg").exists() and
        not (good_out / "edit_manifest.json").exists()
    )

    # 3. A path through an unrelated third node must fail geometric validation.
    third_plan = base_plan()
    third_plan["nodes"].append({"id": "c", "label": "Gamma", "bbox": [0.1, 0.4, 0.3, 0.5]})
    third_plan_path = root / "third-plan.json"
    write_json(third_plan_path, third_plan)
    third_audit = seal(base_audit(good), good)
    third_audit["nodes"].append({"id": "c", "status": "pass", "label_exact": True,
                                  "visible": True, "bbox": [0.35, 0.40, 0.65, 0.55],
                                  "shape": "rounded_rect", "evidence": "synthetic visual check"})
    third_path = root / "third-audit.json"
    write_json(third_path, third_audit)
    third_out = root / "third-out"
    third = finalize(scripts, case, third_plan_path, third_path, good, third_out)
    checks["rejects_path_through_third_node"] = third.returncode != 0

    # 4. A two-point edge label belongs at the path midpoint, not the arrowhead.
    svg = ET.parse(good_out / "editable_layout.svg") if (good_out / "editable_layout.svg").exists() else None
    if svg is None:
        # Recreate a clean successful output after the stale-file test.
        clean_out = root / "clean-out"
        clean = finalize(scripts, case, plan_path, audit_path, good, clean_out)
        first_ok = clean.returncode == 0
        svg = ET.parse(clean_out / "editable_layout.svg") if clean.returncode == 0 else None
    midpoint_ok = False
    if svg is not None:
        label = svg.getroot().find(".//{http://www.w3.org/2000/svg}text[@id='edge-label-e1']")
        midpoint_ok = label is not None and abs(float(label.attrib["y"]) - (0.475 * 800 - 8)) < 0.01
    checks["edge_label_uses_path_midpoint"] = midpoint_ok

    # 5. Supplied values may not override the authoritative case_id.
    values_path = root / "values.json"
    write_json(values_path, {"case_id": "wrong-case"})
    values_out = root / "values-out"
    valued = finalize(scripts, case, plan_path, audit_path, good, values_out, values=values_path)
    value_result = json.loads((values_out / "result.json").read_text(encoding="utf-8"))
    checks["case_id_cannot_be_overridden"] = valued.returncode == 0 and value_result["case_id"] == "synthetic-regression"

    # 6. Crop a confirmed bottom tool band, preserve geometry, seal, and finalize.
    canvas_dir = root / "canvas"
    canvas_dir.mkdir(parents=True, exist_ok=True)
    width, body_h, band_h = 1086, 1448, 62
    full_h = body_h + band_h
    candidate = canvas_dir / "candidate.png"
    canvas = Image.new("RGB", (width, full_h), "#fbfcfe")
    draw = ImageDraw.Draw(canvas)
    canvas_boxes = {"receptor": (330, 120, 756, 300),
                    "kinase": (330, 580, 756, 760),
                    "response": (330, 1040, 756, 1220)}
    font_path = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
    font = ImageFont.truetype(str(font_path), 34) if font_path.exists() else ImageFont.load_default()
    for nid, box in canvas_boxes.items():
        draw.rounded_rectangle(box, radius=24, fill="#dceeff", outline="#3478a8", width=4)
        label = {"receptor": "Receptor", "kinase": "Kinase", "response": "Response"}[nid]
        draw.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), label,
                  font=font, fill="#1d2d3d", anchor="mm")
    for y0, y1 in ((300, 580), (760, 1040)):
        draw.line((543, y0, 543, y1 - 18), fill="#26364a", width=5)
        draw.polygon(((543, y1), (531, y1 - 22), (555, y1 - 22)), fill="#26364a")
    draw.rectangle((0, body_h, width, full_h), fill="#111111")
    draw.text((24, body_h + 18), "Bohrium AI Generated", fill="white")
    canvas.save(candidate)
    canvas_plan = base_plan("synthetic-canvas")
    canvas_plan["nodes"] = [
        {"id": "receptor", "label": "Receptor", "bbox": [0.1, 0.1, 0.3, 0.2]},
        {"id": "kinase", "label": "Kinase", "bbox": [0.1, 0.4, 0.3, 0.5]},
        {"id": "response", "label": "Response", "bbox": [0.1, 0.7, 0.3, 0.8]},
    ]
    canvas_plan["edges"] = [
        {"id": "e1", "source": "receptor", "target": "kinase", "kind": "activation",
         "label": "", "observed_fault": "reversed"},
        {"id": "e2", "source": "kinase", "target": "response", "kind": "activation",
         "label": "", "observed_fault": "none"},
    ]
    canvas_plan_path = canvas_dir / "plan.json"
    write_json(canvas_plan_path, canvas_plan)
    canvas_case_path = canvas_dir / "case.json"
    write_json(canvas_case_path, {"case_id": "synthetic-canvas", "synthetic": True,
                                  "output_contract": {"case_id": {"type": "string"},
                                                      "status": {"type": "string"},
                                                      "corrected_image": {"type": "string"},
                                                      "modification_notes": {"type": "string"},
                                                      "visual_audit": {"type": "string"}}})
    canvas_audit = {"image": candidate.name, "image_size": [width, full_h], "synthetic": True,
                    "nodes": [{"id": nid, "status": "pass", "label_exact": True, "visible": True,
                               "bbox": [box[0] / width, box[1] / full_h, box[2] / width, box[3] / full_h],
                               "shape": "rounded_rect", "evidence": "synthetic pre-crop inspection"}
                              for nid, box in canvas_boxes.items()],
                    "edges": [
                        {"id": "e1", "status": "pass", "tail_node": "receptor", "head_node": "kinase",
                         "marker": "arrow", "points": [[0.5, 300 / full_h], [0.5, 580 / full_h]],
                         "unobstructed": True, "evidence": "synthetic pre-crop inspection"},
                        {"id": "e2", "status": "pass", "tail_node": "kinase", "head_node": "response",
                         "marker": "arrow", "points": [[0.5, 760 / full_h], [0.5, 1040 / full_h]],
                         "unobstructed": True, "evidence": "synthetic pre-crop inspection"}],
                    "layout": {"status": "fail", "orientation_match": True,
                               "aspect_ratio_match": False, "tool_watermark_present": True,
                               "canvas_reaudit_required": True, "overlaps": [],
                               "unreadable_labels": [], "unintended_junctions": [],
                               "out_of_scope_changes": []},
                    "limitations": ["synthetic pre-crop state"]}
    pre_path = canvas_dir / "precanvas_audit.json"
    write_json(pre_path, canvas_audit)
    finished = canvas_dir / "finished.png"
    finish = subprocess.run([sys.executable, str(scripts / "finish_canvas.py"),
                             "--input", str(candidate), "--output", str(finished),
                             "--crop-bottom", str(band_h), "--confirm-tool-watermark",
                             "--aspect", "3:4", "--audit-in", str(pre_path),
                             "--audit-out", str(canvas_dir / "finished_audit.json"),
                             "--report", str(canvas_dir / "canvas_report.json")],
                            text=True, capture_output=True)
    finished_audit_path = canvas_dir / "finished_audit.json"
    finished_audit = json.loads(finished_audit_path.read_text(encoding="utf-8")) if finish.returncode == 0 else {}
    checks["canvas_crop_preserves_geometry"] = (
        finish.returncode == 0 and Image.open(finished).size == (1086, 1448) and
        abs(finished_audit["nodes"][0]["bbox"][3] - 300 / body_h) < 1e-5 and
        abs(finished_audit["edges"][0]["points"][-1][1] - 580 / body_h) < 1e-5
    )
    no_confirm = canvas_dir / "no-confirm.png"
    denied = subprocess.run([sys.executable, str(scripts / "finish_canvas.py"),
                             "--input", str(candidate), "--output", str(no_confirm),
                             "--crop-bottom", str(band_h), "--aspect", "3:4",
                             "--report", str(canvas_dir / "denied_report.json")],
                            text=True, capture_output=True)
    checks["crop_requires_visual_confirmation"] = denied.returncode != 0 and not no_confirm.exists()

    if finish.returncode == 0:
        # This block represents the fresh synthetic visual inspection before sealing.
        for record in finished_audit["nodes"] + finished_audit["edges"]:
            record["status"] = "pass"
        finished_audit["layout"].update({"status": "pass", "aspect_ratio_match": True,
                                          "tool_watermark_present": False,
                                          "canvas_reaudit_required": False})
        finished_audit["limitations"] = []
        write_json(finished_audit_path, finished_audit)
        sealed = subprocess.run([sys.executable, str(scripts / "seal_visual_audit.py"),
                                 "--audit", str(finished_audit_path), "--image", str(finished),
                                 "--confirm-visual-reaudit", "--report", str(canvas_dir / "seal_report.json")],
                                text=True, capture_output=True)
        delivery = canvas_dir / "delivery"
        delivery.mkdir(exist_ok=True)
        shutil.copyfile(finished, delivery / "corrected.png")
        done = finalize(scripts, canvas_case_path, canvas_plan_path, finished_audit_path,
                        delivery / "corrected.png", delivery)
        done_result = json.loads((delivery / "result.json").read_text(encoding="utf-8"))
        checks["sealed_canvas_finalizes_complete"] = sealed.returncode == 0 and done.returncode == 0 and done_result["status"] == "complete"
        checks["editable_svg_has_live_nodes_and_edges"] = (
            (delivery / "editable_layout.svg").exists() and
            len(ET.parse(delivery / "editable_layout.svg").getroot().findall(".//{http://www.w3.org/2000/svg}rect[@data-node]")) == 3 and
            len(ET.parse(delivery / "editable_layout.svg").getroot().findall(".//{http://www.w3.org/2000/svg}path[@data-edge]")) == 2
        )
        # Regenerate into a second directory and compare every delivered byte.
        repeat = canvas_dir / "repeat"
        repeat.mkdir(exist_ok=True)
        shutil.copyfile(finished, repeat / "corrected.png")
        finalize(scripts, canvas_case_path, canvas_plan_path, finished_audit_path,
                 repeat / "corrected.png", repeat)
        names = ["corrected.png", "editable_layout.svg", "edit_manifest.json",
                 "visual_audit.json", "modification_notes.md", "result.json"]
        checks["deterministic_regeneration"] = all(
            (delivery / name).read_bytes() == (repeat / name).read_bytes() for name in names
        )

    # 7. Exact dimensions override aspect-only fitting without cropping content.
    exact = canvas_dir / "exact.png"
    exact_run = subprocess.run([sys.executable, str(scripts / "finish_canvas.py"),
                                "--input", str(candidate), "--output", str(exact),
                                "--crop-bottom", str(band_h), "--confirm-tool-watermark",
                                "--width", "1200", "--height", "1600",
                                "--report", str(canvas_dir / "exact_report.json")],
                               text=True, capture_output=True)
    checks["exact_dimensions_are_honored"] = exact_run.returncode == 0 and Image.open(exact).size == (1200, 1600)

    # 8. Contract values are type-checked instead of silently accepting bad data.
    bad_values = root / "bad-values.json"
    write_json(bad_values, {"corrected_image": 123})
    typed_out = root / "typed-out"
    typed = finalize(scripts, case, plan_path, audit_path, good, typed_out, values=bad_values)
    typed_result = json.loads((typed_out / "result.json").read_text(encoding="utf-8"))
    checks["contract_value_types_are_checked"] = typed.returncode != 0 and typed_result["status"] == "partial"

    # 9. Long exact labels wrap and shrink inside the editable node box.
    long_plan = base_plan("synthetic-long-label")
    long_plan["nodes"][0]["label"] = "A very long synthetic receptor label that must remain exact"
    long_plan_path = root / "long-plan.json"
    write_json(long_plan_path, long_plan)
    long_audit = seal(base_audit(good, "synthetic-long-label"), good)
    long_audit_path = root / "long-audit.json"
    write_json(long_audit_path, long_audit)
    long_case_path = root / "long-case.json"
    write_json(long_case_path, {"case_id": "synthetic-long-label", "synthetic": True,
                                "output_contract": {"corrected_image": {"type": "string"}}})
    long_out = root / "long-out"
    long_done = finalize(scripts, long_case_path, long_plan_path, long_audit_path, good, long_out)
    long_label_ok = False
    if long_done.returncode == 0:
        long_svg = ET.parse(long_out / "editable_layout.svg").getroot()
        long_label = long_svg.find(".//{http://www.w3.org/2000/svg}text[@id='label-a']")
        long_label_ok = (long_label is not None and
                         len(long_label.findall("{http://www.w3.org/2000/svg}tspan")) >= 2 and
                         float(long_label.attrib["font-size"]) < 22)
    checks["long_labels_wrap_inside_nodes"] = long_label_ok

    # 10. Contradictory exact dimensions and orientation are rejected pre-edit.
    bad_plan = base_plan("synthetic-bad-target")
    bad_plan["target"] = {"orientation": "portrait", "width": 1600, "height": 900}
    bad_plan_path = root / "bad-target-plan.json"
    write_json(bad_plan_path, bad_plan)
    plan_check = subprocess.run([sys.executable, str(scripts / "validate_repair_plan.py"),
                                 "--plan", str(bad_plan_path), "--report", str(root / "bad-target-report.json")],
                                text=True, capture_output=True)
    checks["contradictory_target_is_rejected"] = plan_check.returncode != 0

    print(json.dumps({"work": str(root), "checks": checks,
                      "all_passed": all(checks.values())}, ensure_ascii=False, indent=2))
    if temporary is not None:
        temporary.cleanup()
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
