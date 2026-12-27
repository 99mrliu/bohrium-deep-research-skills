#!/usr/bin/env python3
"""Generate a deliberately synthetic PDF and PPTX template for the minimal example."""
import argparse
import json
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Inches


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    case = {"case_id": "synthetic-evidence-demo", "slide_count": 6, "duration_sec": 300,
            "mode": "create", "audience": "synthetic methods seminar",
            "output_contract": {"fields": ["status", "editable_source", "export_artifact", "content_map",
                                           "compliance_checks", "exceptions", "sources", "uncertainty", "change_log"]}}
    (out / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (out / "task.md").write_text("Synthetic example: create exactly 6 slides from synthetic_paper.pdf using synthetic_template.pptx. All claims are fictional.\n", encoding="utf-8")
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_textbox(pymupdf.Rect(45, 40, 555, 110), "SYNTHETIC EXAMPLE\nControlled Thermal Buffers", fontsize=20)
    page.insert_textbox(pymupdf.Rect(45, 125, 555, 220),
        "Abstract. This fictional study asks whether a controlled thermal buffer reduces measurement drift. The material is generated only to demonstrate evidence-linked slide construction.", fontsize=12)
    page.insert_textbox(pymupdf.Rect(45, 235, 555, 325),
        "Question. Does a controlled thermal buffer reduce measurement drift under the tested condition?", fontsize=12)
    page.insert_textbox(pymupdf.Rect(45, 340, 555, 455),
        "Methods. A synthetic controller compared buffered and unbuffered sensors using the same acquisition schedule. The comparison is illustrative and uses no real observations.", fontsize=12)
    page = doc.new_page(width=600, height=800)
    page.insert_textbox(pymupdf.Rect(45, 35, 555, 85), "Results", fontsize=20)
    page.insert_textbox(pymupdf.Rect(45, 95, 555, 160),
        "The synthetic buffer reduced drift by 12.5% at 25 °C across n = 4 runs under the tested condition.", fontsize=12)
    page.draw_rect(pymupdf.Rect(55, 190, 520, 440), color=(0.1, 0.2, 0.4), width=1)
    page.draw_line(pymupdf.Rect(55, 190, 520, 440).bl, pymupdf.Rect(55, 190, 520, 440).tl, color=(0.1, 0.2, 0.4))
    points = [pymupdf.Point(75 + i * 65, 400 - i * 25) for i in range(7)]
    for a, b in zip(points, points[1:]):
        page.draw_line(a, b, color=(0.8, 0.2, 0.1), width=2)
    page.insert_text((65, 465), "Synthetic time (min)", fontsize=10)
    page.insert_textbox(pymupdf.Rect(45, 490, 555, 555),
        "Figure 1. Synthetic drift traces; values are illustrative and not experimental data.", fontsize=11)
    page = doc.new_page(width=600, height=800)
    page.insert_textbox(pymupdf.Rect(45, 40, 555, 90), "Limitations and conclusion", fontsize=20)
    page.insert_textbox(pymupdf.Rect(45, 120, 555, 245),
        "Limitations. These synthetic observations cover only the illustrated condition and do not establish a physical mechanism or external validity.", fontsize=12)
    page.insert_textbox(pymupdf.Rect(45, 280, 555, 410),
        "Conclusion. Within this fictional demonstration, the result supports a narrow claim about the tested condition; it does not support a general performance claim.", fontsize=12)
    doc.set_metadata({"title": "Synthetic example only", "author": "Synthetic fixture"})
    doc.save(str(out / "synthetic_paper.pdf"))
    doc.close()
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    prs.core_properties.title = "Synthetic example template"
    prs.save(str(out / "synthetic_template.pptx"))
    print(out)


if __name__ == "__main__":
    raise SystemExit(main())
