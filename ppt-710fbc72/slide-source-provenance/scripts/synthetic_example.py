#!/usr/bin/env python3
"""Generate and execute a deterministic, entirely synthetic end-to-end example."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import fitz
from pptx import Presentation
from pptx.util import Inches


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def create_case(root: Path) -> tuple[Path, Path]:
    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = input_dir / "synthetic_material.pdf"
    doc = fitz.open()
    texts = [
        ["SYNTHETIC METHODS NOTE", "This synthetic study evaluates a reproducible assay.", "The controlled benchmark contains 42 samples.", "Research question"],
        ["SYNTHETIC RESULTS", "Accuracy reached 87.5% under the frozen protocol.", "Figure 1. Synthetic response rises from 2 to 6 units."],
        ["SYNTHETIC LIMITATIONS", "The synthetic result is not scientific evidence.", "All values and documents are generated only for software testing."],
    ]
    for number, lines in enumerate(texts, 1):
        page = doc.new_page(width=612, height=792)
        page.insert_text((54, 54), f"SYNTHETIC EXAMPLE - PAGE {number}", fontsize=9, color=(0.7, 0.1, 0.1))
        for index, line in enumerate(lines):
            page.insert_textbox(fitz.Rect(54, 90 + index * 55, 558, 135 + index * 55), line, fontsize=16 if index == 0 else 12)
        if number == 2:
            points = [(90, 380), (190, 330), (290, 265), (390, 205)]
            for a, b in zip(points, points[1:]):
                page.draw_line(a, b, color=(0.1, 0.35, 0.75), width=3)
            page.draw_rect(fitz.Rect(65, 170, 430, 410), color=(0.25, 0.25, 0.25), width=1)
    doc.set_metadata({"title": "SYNTHETIC EXAMPLE — no scientific claims", "author": "synthetic generator", "creationDate": "D:20200101000000Z", "modDate": "D:20200101000000Z"})
    doc.save(pdf_path, deflate=True)
    doc.close()
    (input_dir / "synthetic_data.csv").write_text("group,value\ncontrol,2\ntreatment,6\n", encoding="utf-8")
    (input_dir / "task.md").write_text("# SYNTHETIC EXAMPLE\n\nCreate a three-slide software-test deck. This is not scientific evidence.\n", encoding="utf-8")
    case = {
        "case_id": "synthetic-slide-source-provenance",
        "synthetic": True,
        "metadata": {"synthetic": True, "description": "Deterministic software fixture; all content is synthetic and no scientific claim is made."},
        "output_contract": {"fields": [
            "presentation",
            {"name": "evidence_ledger", "type": "string"},
            {"name": "render_status", "type": "string"},
            {"name": "reviewer_note", "type": "string"}
        ]}
    }
    dump(input_dir / "case.json", case)
    template = input_dir / "synthetic_template.pptx"
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    prs.core_properties.title = "SYNTHETIC EXAMPLE TEMPLATE"
    prs.core_properties.subject = "Synthetic software test only"
    prs.core_properties.created = datetime(2020, 1, 1, tzinfo=timezone.utc)
    prs.core_properties.modified = datetime(2020, 1, 1, tzinfo=timezone.utc)
    prs.slides.add_slide(prs.slide_layouts[0]).shapes.title.text = "SYNTHETIC PLACEHOLDER — REMOVED, MASTER RETAINED"
    prs.save(template)
    spec = make_spec()
    spec_path = root / "deck_spec.synthetic.json"
    dump(spec_path, spec)
    return input_dir, spec_path


def make_spec() -> dict:
    pdf = "synthetic_material.pdf"
    return {
        "case_id": "synthetic-slide-source-provenance",
        "synthetic": True,
        "template_path": "synthetic_template.pptx",
        "slides": [
            {
                "slide_id": "s01", "title": "Research question", "title_kind": "structural", "layout": "Title and Content",
                "assertions": [
                    {"id": "s01-method", "text": "The controlled benchmark contains 42 samples.", "kind": "numeric", "evidence": [
                        {"source_path": pdf, "page": 1, "quote": "The controlled benchmark contains 42 samples."}
                    ]},
                    {"id": "s01-accuracy", "text": "Accuracy reached 87.5% under the frozen protocol.", "kind": "numeric", "evidence": [
                        {"source_path": pdf, "page": 2, "quote": "Accuracy reached 87.5% under the frozen protocol."}
                    ]}
                ],
                "delivery_note": "State clearly that every value is synthetic."
            },
            {
                "slide_id": "s02", "title": "Synthetic result", "title_kind": "structural", "layout": "Title and Content",
                "assertions": [
                    {"id": "s02-figure", "text": "Figure 1 shows a synthetic response rising from 2 to 6 units.", "kind": "figure", "evidence": [
                        {"source_path": pdf, "page": 2, "quote": "Figure 1. Synthetic response rises from 2 to 6 units.", "kind": "figure", "ref": "Figure 1"}
                    ]},
                    {"id": "s02-csv", "text": "The synthetic CSV records 2 units for control and 6 units for treatment.", "kind": "numeric", "evidence": [
                        {"source_path": "synthetic_data.csv", "page": 1, "quote": "group,value\ncontrol,2\ntreatment,6"}
                    ]}
                ],
                "figures": [
                    {"id": "response", "assertion_id": "s02-figure", "source_path": pdf, "page": 2, "rect": [45, 165, 435, 415]}
                ]
            },
            {
                "slide_id": "s03", "title": "Limitations", "title_kind": "structural", "layout": "Title and Content",
                "assertions": [
                    {"id": "s03-limit", "text": "The synthetic result is not scientific evidence.", "evidence": [
                        {"source_path": pdf, "page": 3, "quote": "The synthetic result is not scientific evidence."}
                    ]}
                ]
            }
        ]
    }


def execute(root: Path) -> int:
    input_dir, spec_path = create_case(root)
    work = root / "work"
    output = root / "output"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(spec_path, work / "deck_spec.json")
    cli = Path(__file__).resolve().parent / "provenance.py"
    commands = [
        [sys.executable, str(cli), "prepare", "--input", str(input_dir), "--work", str(work), "--output", str(output)],
        [sys.executable, str(cli), "finish", "--work", str(work), "--output", str(output)],
    ]
    for command in commands:
        print("+ " + " ".join(command), flush=True)
        subprocess.run(command, check=True)
    print(json.dumps({"synthetic": True, "example_root": str(root), "final_result": str(output / "result.json")}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Caller-owned directory for generated inputs, work, and final artifacts; never the Skill bundle.")
    args = parser.parse_args()
    return execute(Path(args.output).resolve())


if __name__ == "__main__":
    raise SystemExit(main())
