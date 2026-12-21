#!/usr/bin/env python3
"""Create fictional source material, a native-layout template and a synthetic chart."""
import argparse
import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--out", required=True)
    args = parser.parse_args(); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    case = {"case_id": "synthetic-render-regression", "slide_count": 5, "mode": "create",
            "output_contract": {"fields": ["status", "editable_source", "export_artifact", "content_map",
                                           "compliance_checks", "exceptions", "sources", "uncertainty", "change_log"]}}
    (out / "case.json").write_text(json.dumps(case, indent=2), encoding="utf-8")
    (out / "task.md").write_text("Synthetic example only: exactly 5 slides, editable text and notes, native template, real PDF/PNG renders.\n", encoding="utf-8")
    doc = pymupdf.open()
    texts = [
        "SYNTHETIC EXAMPLE: Render-stable academic slides. This fictional paper evaluates a display buffer.",
        "Methods. Two fictional sensors share one acquisition schedule. The comparison isolates the display buffer.",
        "Results. The fictional buffer reduces displayed drift by 8 units in the illustrated test. Figure 1 is synthetic.",
        "Limitations. The fictional result covers one illustrated condition and establishes no physical mechanism.",
        "Conclusion. The synthetic result supports only the illustrated display condition and requires real validation."
    ]
    for i, text in enumerate(texts):
        page = doc.new_page(width=600, height=800)
        page.insert_textbox(pymupdf.Rect(45, 45, 555, 200), text, fontsize=15)
        if i == 2:
            page.insert_textbox(pymupdf.Rect(45, 230, 555, 290), "Figure 1. Fictional display trace.", fontsize=12)
    doc.save(str(out / "synthetic_source.pdf")); doc.close()
    image = Image.new("RGB", (900, 500), "white"); draw = ImageDraw.Draw(image)
    draw.rectangle((70, 40, 850, 420), outline="#284b63", width=3)
    points = [(100 + i * 105, 370 - i * 35) for i in range(7)]
    draw.line(points, fill="#bc4749", width=6)
    draw.text((300, 450), "Synthetic time", fill="black")
    image.save(out / "synthetic_figure.png")
    prs = Presentation(); prs.slide_width = Inches(13.333333); prs.slide_height = Inches(7.5)
    prs.core_properties.title = "Synthetic native-layout template"
    prs.save(str(out / "synthetic_template.pptx"))
    print(out)


if __name__ == "__main__":
    raise SystemExit(main())
