#!/usr/bin/env python3
"""Generate only the public synthetic example; never accesses organizer cases."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import shutil
import textwrap
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from pptx import Presentation
from pptx.util import Inches


def make_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter
    page_texts = [
        ("A Synthetic Pilot of Home Telemonitoring", [
            ("Research question", "In adults with treated hypertension, does home telemonitoring for 12 weeks reduce mean systolic blood pressure compared with usual care?"),
            ("Methods", "In this single-center pilot, we randomly assigned 24 adults with treated hypertension to home telemonitoring or usual care for 12 weeks."),
            (None, "Telemonitoring participants transmitted readings twice daily, while usual-care participants kept a paper diary."),
        ]),
        ("Results", [
            ("Blood pressure", "At 12 weeks, the between-group difference in mean systolic blood pressure was -4.2 mmHg (95% CI -7.1 to -1.3), favoring telemonitoring in this pilot sample."),
            ("Adherence", "Adherence was 87% in the telemonitoring group and 74% in the usual-care group (Figure 1)."),
            ("Interpretation", "The observed adherence difference may support engagement, but this exploratory comparison does not establish a mechanism."),
        ]),
        ("Limitations and conclusion", [
            ("Limitations", "Because the pilot included only 24 participants at one center and lasted 12 weeks, the estimates are preliminary and may not generalize to broader populations."),
            (None, "Masked outcome assessment was not feasible, so measurement bias cannot be excluded."),
            ("Conclusion", "Home telemonitoring showed a preliminary association with lower systolic blood pressure over 12 weeks in this small treated-hypertension pilot; larger masked studies are needed."),
        ]),
    ]
    for page_number, (title, sections) in enumerate(page_texts, 1):
        c.setFont("Helvetica-Bold", 17)
        c.drawString(54, height - 55, title)
        c.setFont("Helvetica", 8)
        c.drawRightString(width - 50, 30, f"Synthetic article • page {page_number} of 3")
        y = height - 95
        for heading, paragraph in sections:
            if heading:
                c.setFont("Helvetica-Bold", 11)
                c.drawString(54, y, heading)
                y -= 20
            c.setFont("Helvetica", 10)
            for line in textwrap.wrap(paragraph, width=92):
                c.drawString(60, y, line)
                y -= 15
            y -= 16
        if page_number == 2:
            # ReportLab uses bottom-left coordinates. The matching Agent-inspected
            # PyMuPDF top-left crop is [60, 505, 365, 650] on this 612x792 page.
            c.setStrokeColorRGB(.1, .45, .45)
            c.rect(70, 175, 40, 87, stroke=1, fill=0)
            c.rect(150, 175, 40, 74, stroke=1, fill=0)
            c.setFont("Helvetica", 9)
            c.drawString(68, 267, "87% telemonitoring")
            c.drawString(148, 254, "74% usual care")
            c.drawString(70, 155, "Figure 1. Synthetic adherence bar lengths; values are stated in the text.")
        c.showPage()
    c.save()


def make_template(path: Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    prs.core_properties.title = "Synthetic Atlas editable template"
    prs.core_properties.subject = "Synthetic example only"
    prs.core_properties.author = "Claim compiler example"
    # Retain actual master/layout/theme parts; the compiler removes this marker slide.
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Synthetic Atlas Template"
    if len(slide.placeholders) > 1:
        slide.placeholders[1].text = "Real PPTX master and layouts"
    prs.save(path)


def generate(root: Path) -> None:
    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    make_pdf(input_dir / "synthetic_paper.pdf")
    make_template(input_dir / "synthetic_template.pptx")
    case = {
        "case_id": "synthetic-scope-pilot-001",
        "slide_count": 5,
        "materials": {"paper": "synthetic_paper.pdf", "template": "synthetic_template.pptx"},
        "output_contract": {"fields": [
            "case_id", "status", "editable_source", "export_artifact",
            {"name": "content_map", "type": "object"},
            {"name": "compliance_checks", "type": "object"},
            {"name": "exceptions", "type": "array"},
            {"name": "versions", "type": "array"},
            "sources", {"name": "uncertainty", "type": "array"},
            {"name": "change_log", "type": "array"}, "organizer_notes"
        ]},
    }
    (input_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    (input_dir / "task.md").write_text(
        "Create exactly 5 slides for a journal-club audience using the supplied real PPTX template. "
        "Preserve the research question, method, results and limitations. This is a synthetic example, not clinical guidance.\n",
        encoding="utf-8")


def fill(root: Path, skill_root: Path) -> None:
    source = skill_root / "examples" / "minimal" / "claim_ledger.json"
    destination = root / "work" / "claim_ledger.json"
    if not (root / "work" / "claim_ledger.template.json").exists():
        raise ValueError(f"Run prepare first; missing {root / 'work' / 'claim_ledger.template.json'}")
    shutil.copy2(source, destination)
    print(f"Filled synthetic ledger: {destination}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    generate_parser = sub.add_parser("generate")
    generate_parser.add_argument("--root", required=True)
    fill_parser = sub.add_parser("fill")
    fill_parser.add_argument("--root", required=True)
    fill_parser.add_argument("--skill-root", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args()
    if args.command == "generate":
        generate(Path(args.root).resolve())
        print(f"Synthetic case generated under {Path(args.root).resolve() / 'input'}")
    else:
        fill(Path(args.root).resolve(), Path(args.skill_root).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
