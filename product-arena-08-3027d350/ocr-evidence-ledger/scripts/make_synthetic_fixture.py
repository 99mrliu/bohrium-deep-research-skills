#!/usr/bin/env python3
"""Generate an explicitly synthetic image-only PDF for a local smoke test.

PyMuPDF is permitted for this fixture only; the main CLI does not import it.
The PDF and rendered images are runtime artifacts and are not bundled.
"""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        import fitz  # PyMuPDF, fixture only
    except ImportError as exc:
        raise SystemExit("Install PyMuPDF only for fixture generation: python3 -m pip install pymupdf") from exc

    root = Path(args.output_dir).resolve()
    input_dir = root / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "SYNTHETIC OCR GUARD FIXTURE",
        "Study: Example only",
        "Observed value: 42.6 units",
        "Missing result: not reported",
        "Conclusion: synthetic text for OCR testing.",
    ]
    source = fitz.open()
    page = source.new_page(width=700, height=360)
    for index, line in enumerate(lines):
        page.insert_text((55, 65 + index * 48), line, fontsize=22, fontname="helv", color=(0, 0, 0))
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    image_pdf = fitz.open()
    image_page = image_pdf.new_page(width=700, height=360)
    image_page.insert_image(image_page.rect, stream=pixmap.tobytes("png"))
    pdf_path = input_dir / "synthetic-image-only.pdf"
    image_pdf.save(pdf_path)
    image_pdf.close()
    source.close()
    case = {
        "case_id": "synthetic-ocr-evidence-ledger-minimal",
        "synthetic": True,
        "question": "Transcribe the observable text. Report the observed value and whether the missing result is available.",
        "output_contract": {
            "answer": {"type": "string"},
            "evidence": {"type": "array"},
            "status": {"type": "string"},
            "uncertainty": {"type": "string"},
        },
        "fixture_notice": "SYNTHETIC fixture only; not an official case, answer, benchmark, or scientific claim.",
    }
    (input_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    print(pdf_path)


if __name__ == "__main__":
    main()
