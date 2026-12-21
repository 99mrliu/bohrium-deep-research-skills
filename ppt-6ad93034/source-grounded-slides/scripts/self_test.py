#!/usr/bin/env python3
"""Executable synthetic end-to-end test, source visual, two negative gates and a naive comparator."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from deck_lib import inspect_pptx
from ledger_lib import norm, read_json, write_json


def execute(command: list[str], log: list[dict], expected: int = 0) -> subprocess.CompletedProcess:
    started = time.monotonic()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    process = subprocess.run(command, capture_output=True, text=True, timeout=240, env=env)
    record = {"command": command, "returncode": process.returncode, "seconds": round(time.monotonic() - started, 3),
              "stdout": process.stdout, "stderr": process.stderr}
    log.append(record)
    print("$ " + " ".join(command))
    print(process.stdout, end="")
    if process.stderr:
        print(process.stderr, file=sys.stderr, end="")
    if process.returncode != expected:
        raise AssertionError(f"Expected returncode {expected}, got {process.returncode}: {command}")
    return process


def prepare_negative(work: Path, target: Path, ledger: dict) -> None:
    target.mkdir(parents=True)
    for name in ("extracted_pages.json", "source_manifest.json", "contract_snapshot.json"):
        shutil.copy2(work / name, target / name)
    write_json(target / "claim_ledger.json", ledger)


def naive_excerpt_deck(input_dir: Path, destination: Path) -> None:
    """Deliberately plain baseline: paste extracted page text; no ledger, gate or notes."""
    import pymupdf
    from pptx import Presentation
    from pptx.util import Inches, Pt
    with pymupdf.open(input_dir / "synthetic_paper.pdf") as document:
        excerpts = [" ".join(page.get_text().split())[:850] for page in document]
    prs = Presentation(str(input_dir / "synthetic_template.pptx"))
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Home telemonitoring: extracted excerpts"
    if len(title_slide.placeholders) > 1:
        title_slide.placeholders[1].text = "Naive synthetic comparator"
    for index in range(4):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Excerpt block {index + 1}"
        text = excerpts[min(index, len(excerpts) - 1)]
        if len(text) > 650:
            text = text[:650]
        body = slide.placeholders[1]
        body.text = text
        for paragraph in body.text_frame.paragraphs:
            paragraph.font.size = Pt(17)
    destination.parent.mkdir(parents=True, exist_ok=True)
    prs.save(destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="New empty runtime directory outside the submission bundle")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    if root.exists():
        raise ValueError(f"Refusing to overwrite existing test root: {root}")
    root.mkdir(parents=True)
    skill = Path(__file__).resolve().parents[1]
    compiler = skill / "scripts" / "claim_compiler.py"
    synthetic = skill / "scripts" / "make_synthetic.py"
    input_dir, work, output = root / "input", root / "work", root / "output"
    log: list[dict] = []
    total_started = time.monotonic()
    execute([sys.executable, str(synthetic), "generate", "--root", str(root)], log)
    execute([sys.executable, str(compiler), "prepare", "--input", str(input_dir), "--work", str(work), "--output", str(output)], log)
    early = read_json(output / "result.json")
    assert early["status"] == "partial" and early["case_id"] == "synthetic-scope-pilot-001"
    assert not (output / "presentation.pptx").exists()
    execute([sys.executable, str(synthetic), "fill", "--root", str(root), "--skill-root", str(skill)], log)
    execute([sys.executable, str(compiler), "finish", "--input", str(input_dir), "--work", str(work), "--output", str(output)], log)
    result = read_json(output / "result.json")
    audit = read_json(output / "audit_report.json")
    ledger = read_json(work / "claim_ledger.json")
    evidence_map = read_json(output / "evidence_map.json")
    assert result["status"] == "success", result
    assert len(ledger["claims"]) == 9 and len(evidence_map) == 5
    assert audit["page_parity_passed"] is True
    assert audit["render"]["pdf_page_count"] == 5 and len(audit["render"]["pngs"]) == 5
    assert result["organizer_notes"] == ""
    assert any("organizer_notes" in item for item in result["uncertainty"])
    from pptx import Presentation
    prs = Presentation(str(output / "presentation.pptx"))
    all_text = norm(" ".join(shape.text for slide in prs.slides for shape in slide.shapes if getattr(shape, "has_text_frame", False)))
    for claim in ledger["claims"]:
        assert norm(claim["statement"]) in all_text, f"Missing editable claim text: {claim['claim_id']}"
    assert len(list((output / "rendered").glob("slide-*.png"))) == 5
    assert audit["build"]["visual_count"] == 1 and audit["pptx_inspection"]["picture_shapes"] == 1
    visual = evidence_map[3]["visuals"][0]
    assert visual["visual_id"] == "V01" and visual["claim_id"] == "C05"
    assert visual["figure_ref"] == "Figure 1" and visual["source_path"] == "synthetic_paper.pdf" and visual["page"] == 2
    assert visual["rect_pt"] == [60, 505, 365, 650] and visual["render_dpi"] == 240
    assert Path(visual["png_path"]).is_file() and len(visual["png_sha256"]) == 64
    assert all(value > 0 for value in visual["actual_insert_box_pt"].values())
    inspected_picture = audit["pptx_inspection"]["slides"][3]["pictures"][0]
    assert inspected_picture["name"] == visual["picture_shape_name"] == "Source visual V01"
    assert inspected_picture["actual_insert_box_pt"] == visual["actual_insert_box_pt"]
    assert inspected_picture["image_sha256"] == visual["png_sha256"]
    assert all(value == 0 for value in inspected_picture["crop_offsets"].values())
    with __import__("pymupdf").open(input_dir / "synthetic_paper.pdf") as source_document:
        assert len(source_document) == 3

    negative_results = {}
    qualifier = json.loads(json.dumps(ledger))
    claim = next(c for c in qualifier["claims"] if c["claim_id"] == "C07")
    claim["statement"] = claim["statement"].replace("the estimates are preliminary and may not generalize", "the estimates generalize")
    qwork, qout = root / "negative_qualifier_work", root / "negative_qualifier_output"
    prepare_negative(work, qwork, qualifier)
    execute([sys.executable, str(compiler), "finish", "--input", str(input_dir), "--work", str(qwork), "--output", str(qout)], log, expected=3)
    qaudit = read_json(qout / "audit_report.json")
    qcheck = next(c for c in qaudit["machine_checks"] if c["name"] == "qualifiers_scope")
    assert not qcheck["passed"] and not (qout / "presentation.pptx").exists()
    negative_results["removed_required_qualifier"] = {"returncode": 3, "detected_by": "qualifiers_scope", "deck_generated": False}

    changed_number = json.loads(json.dumps(ledger))
    claim = next(c for c in changed_number["claims"] if c["claim_id"] == "C04")
    claim["statement"] = claim["statement"].replace("-4.2 mmHg", "-5.0 mmHg")
    nwork, nout = root / "negative_number_work", root / "negative_number_output"
    prepare_negative(work, nwork, changed_number)
    execute([sys.executable, str(compiler), "finish", "--input", str(input_dir), "--work", str(nwork), "--output", str(nout)], log, expected=3)
    naudit = read_json(nout / "audit_report.json")
    ncheck = next(c for c in naudit["machine_checks"] if c["name"] == "numbers")
    assert not ncheck["passed"] and not (nout / "presentation.pptx").exists()
    negative_results["changed_numeric_token"] = {"returncode": 3, "detected_by": "numbers", "deck_generated": False}

    naive_path = root / "naive" / "naive_excerpt.pptx"
    naive_excerpt_deck(input_dir, naive_path)
    naive_inspection = inspect_pptx(naive_path)
    comparison = {
        "label": "Synthetic implementation check only; not an organizer baseline or quality score",
        "compiler": {"slides": len(prs.slides), "atomic_claims": len(ledger["claims"]),
                     "nonstructural_slides_with_page_evidence": sum(not s["structural"] and bool(s["claims"]) for s in evidence_map),
                     "slides_with_speaker_notes": audit["pptx_inspection"]["slides_with_notes"],
                     "editable_text_shapes": audit["pptx_inspection"]["editable_text_shapes"],
                     "picture_shapes": audit["pptx_inspection"]["picture_shapes"],
                     "source_visuals": audit["build"]["visual_count"]},
        "naive_excerpt": {"slides": naive_inspection["slide_count"], "atomic_claims": 0,
                          "nonstructural_slides_with_page_evidence": 0,
                          "slides_with_speaker_notes": naive_inspection["slides_with_notes"],
                          "editable_text_shapes": naive_inspection["editable_text_shapes"],
                          "picture_shapes": naive_inspection["picture_shapes"], "source_visuals": 0},
    }
    write_json(root / "comparison.json", comparison)
    metrics = {
        "label": "Synthetic self-test only; not official baseline, benchmark score or clinical evidence",
        "total_seconds": round(time.monotonic() - total_started, 3),
        "prepare_early_partial": True,
        "status": result["status"], "slides": len(prs.slides), "claims": len(ledger["claims"]),
        "evidence_anchors": sum(len(c["evidence"]) for c in ledger["claims"]),
        "machine_checks_passed": sum(c["passed"] for c in audit["machine_checks"]),
        "machine_checks_total": len(audit["machine_checks"]),
        "pdf_pages": audit["render"]["pdf_page_count"], "png_pages": len(audit["render"]["pngs"]),
        "editable_text_shapes": audit["pptx_inspection"]["editable_text_shapes"],
        "shape_count": audit["pptx_inspection"]["shape_count"],
        "picture_shapes": audit["pptx_inspection"]["picture_shapes"],
        "source_visuals": audit["build"]["visual_count"],
        "visual_crop_rect_pt": visual["rect_pt"], "visual_png_sha256": visual["png_sha256"],
        "visual_actual_insert_box_pt": visual["actual_insert_box_pt"],
        "slides_with_notes": audit["pptx_inspection"]["slides_with_notes"],
        "negative_tests": negative_results, "comparison": comparison,
        "commands": log, "visual_review": "Pending read_image inspection by the executing Agent",
    }
    write_json(root / "test_metrics.json", metrics)
    write_json(root / "self_test_log.json", log)
    print("SYNTHETIC SELF-TEST PASS: " + json.dumps({k: v for k, v in metrics.items() if k not in {"commands", "comparison"}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
