#!/usr/bin/env python3
"""Generate the clearly synthetic two-page digital PDF; writes only to --output.

Run outside the skill directory. No network, external font, OCR, or source PDF is used.
"""
import argparse
from pathlib import Path
import fitz


def text(page, x, y, value, size=9, bold=False):
    page.insert_text((x, y), value, fontsize=size, fontname="hebo" if bold else "helv", color=(0, 0, 0))


def wrapped(page, x, y, width, lines, size=9, leading=13):
    for index, line in enumerate(lines):
        text(page, x, y + index * leading, line, size=size)


def make_pdf(destination: Path):
    destination.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for page_index in range(2):
        page = doc.new_page(width=612, height=792)
        text(page, 220, 30, "SYNTHETIC NATIVE PDF", size=8)
        text(page, 285, 775, str(page_index + 1), size=8)
        if page_index == 0:
            text(page, 72, 68, "A Synthetic Study of Ordered Evidence", size=17, bold=True)
            wrapped(page, 55, 102, 230, [
                "Abstract. This entirely synthetic paper checks",
                "native text extraction in the left column.",
                "The parser must retain each original span.",
                "A second sentence supplies enough lines",
                "to make the vertical gutter observable.",
            ])
            wrapped(page, 330, 102, 230, [
                "The right column is not a continuation",
                "of the first line on the left. Reading",
                "across rows would corrupt this text.",
                "Column-aware ordering prevents that",
                "error without changing any characters.",
            ])
            text(page, 55, 205, "1. Cross-column Methods and Evidence Preservation", size=14, bold=True)
            wrapped(page, 55, 238, 230, [
                "2. Left-column details follow the heading.",
                "Native spans retain punctuation and case.",
                "The small table below is born digital.",
                "No scanned images or OCR are involved.",
            ], size=9)
            wrapped(page, 330, 238, 230, [
                "Right-column details remain separate.",
                "Evidence is identified by page and bbox.",
                "Every section has stable provenance.",
                "This paragraph completes the example.",
            ], size=9)
            # HTML supplies real Greek glyphs and a superscript span using PyMuPDF's font fallback.
            page.insert_htmlbox(fitz.Rect(55, 310, 550, 345), "Symbol line: &#945; + &#946; = &#947;; E = mc<sup>2</sup> (1)", css="* {font-size: 11px;}")
            text(page, 55, 378, "Table 1 Synthetic measurements", size=9, bold=True)
            x = [55, 180, 310, 440]
            y = [390, 416, 442, 468]
            for yy in y:
                page.draw_line((x[0], yy), (x[-1], yy), color=(0, 0, 0), width=0.6)
            for xx in x:
                page.draw_line((xx, y[0]), (xx, y[-1]), color=(0, 0, 0), width=0.6)
            rows = [["Sample", "Alpha", "Beta"], ["S1", "1.0", "2.0"], ["S2", "3.0", "4.0"]]
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    text(page, x[c] + 8, y[r] + 17, value, size=9)
            # A vector-only figure plus native caption, deliberately not an OCR task.
            page.draw_rect(fitz.Rect(330, 510, 500, 590), color=(0.1, 0.3, 0.8), width=1)
            page.draw_line((345, 575), (480, 525), color=(0.1, 0.3, 0.8), width=1)
            text(page, 330, 610, "Figure 1 Synthetic vector figure", size=9)
        else:
            text(page, 72, 68, "2. Results and Limits", size=14, bold=True)
            wrapped(page, 55, 105, 230, [
                "The second page repeats running matter",
                "while the body remains unique. Greek",
                "symbols on page one are not repaired.",
                "The original Unicode is retained instead.",
                "Results stay within the left column.",
            ])
            wrapped(page, 330, 105, 230, [
                "No scientific claim is intended here.",
                "All names, values, and captions are",
                "synthetic fixtures for software testing.",
                "The right column follows the left one.",
                "The final line verifies completion.",
            ])
            text(page, 55, 220, "References", size=12, bold=True)
            wrapped(page, 55, 245, 230, [
                "[1] Synthetic fixture. No external source.",
                "This reference is intentionally fictional.",
            ])
    doc.set_metadata({
        "title": "Synthetic native PDF fixture",
        "author": "Synthetic example",
        "subject": "Software fixture only; no scientific claim",
        "keywords": "synthetic,native-pdf,layout",
        "creator": "pdf-evidence-audit deterministic fixture",
        "producer": "PyMuPDF",
        "creationDate": "D:20260101000000Z",
        "modDate": "D:20260101000000Z",
    })
    # Reproducible bytes keep hash-based evidence IDs stable across example runs.
    doc.save(destination, garbage=4, deflate=True, no_new_id=True, reproducible=True)
    doc.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    make_pdf(args.output)
    print(args.output)
