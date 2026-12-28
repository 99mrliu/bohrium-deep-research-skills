#!/usr/bin/env python3
"""SYNTHETIC content-completeness regression for pdf-evidence-audit.

It builds a deterministic two-page fixture exercising section/paragraph structure,
a layered (rowspan+colspan) table header, sub/superscript formula spans, a vector
figure with a caption, running matter, and references; then checks that the parse
artifacts expose the richer, reviewable content surfaces. Every check is additive
content quality; none is a rejection gate. Run against a skill root with --skill.
"""

import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys

with contextlib.redirect_stdout(io.StringIO()):
    import fitz  # PyMuPDF; swallow the import-time deprecation banner for clean JSON


def ins(page, x, y, text, size=9, bold=False):
    page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")


def save(doc, path):
    doc.set_metadata({"creationDate": "D:20260101000000Z", "modDate": "D:20260101000000Z"})
    doc.save(path, garbage=4, deflate=True, no_new_id=True, reproducible=True)
    doc.close()


def layered_table(page, x0, y0):
    x = [x0, x0 + 120, x0 + 240, x0 + 360]
    y = [y0 + i * 28 for i in range(5)]
    # Horizontal rulings: y1 skips column 0 so "Sample" is a genuine rowspan cell.
    for yy in [y[0], y[2], y[3], y[4]]:
        page.draw_line((x[0], yy), (x[-1], yy), width=0.6)
    page.draw_line((x[1], y[1]), (x[-1], y[1]), width=0.6)
    for xx in [x[0], x[1], x[3]]:
        page.draw_line((xx, y[0]), (xx, y[-1]), width=0.6)
    page.draw_line((x[2], y[1]), (x[2], y[-1]), width=0.6)
    ins(page, x[0] + 7, y[0] + 18, "Sample")
    ins(page, x[1] + 7, y[0] + 18, "Measurements")
    ins(page, x[1] + 7, y[1] + 18, "Alpha")
    ins(page, x[2] + 7, y[1] + 18, "Beta")
    ins(page, x[0] + 7, y[2] + 18, "S1")
    ins(page, x[1] + 7, y[2] + 18, "1.0")
    ins(page, x[2] + 7, y[2] + 18, "2.0")
    ins(page, x[0] + 7, y[3] + 18, "S2")
    ins(page, x[1] + 7, y[3] + 18, "3.0")
    ins(page, x[2] + 7, y[3] + 18, "4.0")


def content_pdf(path):
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    ins(p1, 72, 42, "SYNTHETIC CONTENT JOURNAL", 8, True)
    ins(p1, 285, 775, "1", 8)
    ins(p1, 72, 68, "A Synthetic Structure for Content Audit", 17, True)
    ins(p1, 72, 110, "C. Fixture and D. Sample", 10, True)
    ins(p1, 72, 128, "Department of Fixtures, Synthetic University", 9)
    ins(p1, 72, 158, "Abstract. This fixture exercises structure, headers, scripts, and provenance.", 9)
    ins(p1, 72, 200, "1. Methods", 14, True)
    ins(p1, 72, 228, "Native body text introduces the method fixture.", 9)
    ins(p1, 72, 244, "Each original span is retained without normalization.", 9)
    ins(p1, 72, 300, "1.1 Ordered spans", 11, True)
    ins(p1, 72, 322, "Subsection text stays inside the parent section.", 9)
    p1.insert_htmlbox(fitz.Rect(72, 360, 540, 395), "&#945; + &#946; = &#947;; E = mc<sup>2</sup> (1)", css="* {font-size: 11px;}")
    p1.insert_htmlbox(fitz.Rect(72, 400, 540, 435), "v<sub>max</sub> and H<sub>2</sub>O; CO<sub>2</sub> (2)", css="* {font-size: 11px;}")
    ins(p1, 72, 448, "Table 1 Synthetic layered measurements", 9, True)
    layered_table(p1, 72, 460)
    p1.draw_rect(fitz.Rect(360, 600, 520, 680), color=(0.1, 0.3, 0.8), width=1)
    p1.draw_line((375, 665), (505, 615), color=(0.1, 0.3, 0.8), width=1)
    ins(p1, 360, 700, "Figure 1 Synthetic vector panel", 9)
    p2 = doc.new_page(width=612, height=792)
    ins(p2, 72, 42, "SYNTHETIC CONTENT JOURNAL", 8, True)
    ins(p2, 285, 775, "2", 8)
    ins(p2, 72, 68, "2. Results", 14, True)
    ins(p2, 72, 96, "The second page reports synthetic results only.", 9)
    ins(p2, 72, 112, "Running matter repeats while the body stays unique.", 9)
    ins(p2, 72, 200, "References", 12, True)
    ins(p2, 72, 228, "[1] A synthetic fixture reference with no external source.", 9)
    save(doc, path)


def run_parser(skill, root, pdf):
    case_dir = root / "content"
    input_dir = case_dir / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pdf, input_dir / pdf.name)
    case = {"case_id": "SYNTHETIC-content-audit", "synthetic": True,
            "output_contract": {"answer": {"type": "string"}}}
    case_path = case_dir / "case.json"
    case_path.write_text(json.dumps(case) + "\n", encoding="utf-8")
    output = case_dir / "output"
    subprocess.run([sys.executable, str(skill / "scripts/pdf_audit.py"), "--case", str(case_path),
                    "--input-dir", str(input_dir), "--work", str(case_dir / "work"),
                    "--output", str(output)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output


def load(output, name):
    return json.loads((output / name).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--skill", default=None, help="Skill root to test; defaults to the enclosing skill")
    args = parser.parse_args()
    skill = Path(args.skill).resolve() if args.skill else Path(__file__).resolve().parents[2]
    root = Path(args.output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pdf = root / "content.pdf"
    content_pdf(pdf)
    output = run_parser(skill, root, pdf)

    document = load(output, "document.json")["documents"][0]
    tables = load(output, "tables.json")
    formulas = load(output, "formulas.json")
    figures = load(output, "figures.json")
    audit = load(output, "audit.json")
    result = load(output, "result.json")
    blocks = [json.loads(line) for line in (output / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    reading = (output / "reading_order.md").read_text(encoding="utf-8")
    checks = []

    def record(cid, passed, detail):
        checks.append({"id": cid, "passed": bool(passed), "detail": detail})

    # C0 is a validity guard: it must pass on the baseline too, proving the fixture
    # parses cleanly and any later failure is a content gap, not a parse failure.
    record("C0_parse_valid", result.get("parse_status") == "success"
           and audit["checks"]["all_character_conservation_pass"],
           "parse_status=%s conservation=%s" % (result.get("parse_status"), audit["checks"]["all_character_conservation_pass"]))

    sections = {s["title"]: s for s in document.get("sections", [])}
    methods = sections.get("1. Methods", {})
    record("C1_section_structure",
           bool(methods.get("content_block_ids")) and bool(methods.get("paragraph_block_ids"))
           and methods.get("page_end", 0) >= 1 and methods.get("character_count", 0) > 0
           and "1.1 Ordered spans" in sections,
           "methods keys=%s" % sorted(methods.keys()))

    outline_path = output / "document_outline.md"
    outline = outline_path.read_text(encoding="utf-8") if outline_path.exists() else ""
    record("C2_document_outline", outline_path.exists() and "1.1 Ordered spans" in outline and "1. Methods" in outline,
           "exists=%s" % outline_path.exists())

    table = tables["tables"][0] if tables.get("tables") else {}
    cells = {(c["row"], c["column"]): c for c in table.get("cells", [])}
    data_cell = cells.get((2, 1), {})
    header_ctx = data_cell.get("header_context") or {}
    col_header = header_ctx.get("column_header") or {}
    html_text = table.get("html", "")
    record("C3_table_header_context",
           table.get("header_row_candidates") == [0, 1]
           and col_header.get("text") == "Alpha" and bool(col_header.get("cell_id"))
           and "<th" in html_text and 'colspan="2"' in html_text and 'rowspan="2"' in html_text,
           "header_rows=%s col_header=%s th=%s" % (table.get("header_row_candidates"), col_header.get("text"), "<th" in html_text))

    formula_list = formulas.get("formulas", [])
    sub_ok = sup_ok = offset_ok = eqbox_ok = False
    for formula in formula_list:
        for hint in formula.get("script_structure", []):
            if hint.get("kind") == "subscript_candidate" and hint.get("text") == "max":
                sub_ok = True
            if hint.get("kind") == "superscript_candidate" and hint.get("text") == "2":
                sup_ok = True
        for span in formula.get("raw_spans", []):
            if "baseline_offset" in span:
                offset_ok = True
        if formula.get("equation_number") == "1" and formula.get("equation_number_bbox"):
            eqbox_ok = True
    record("C4_formula_script_structure", sub_ok and sup_ok and offset_ok and eqbox_ok,
           "sub=%s sup=%s offset=%s eqbox=%s" % (sub_ok, sup_ok, offset_ok, eqbox_ok))

    inventory = formulas.get("symbol_inventory", [])
    alpha = next((s for s in inventory if s.get("character") == "\u03b1"), None)
    record("C5_symbol_inventory", bool(alpha) and alpha.get("count", 0) >= 1 and alpha.get("codepoint") == "U+03B1",
           "alpha=%s" % alpha)

    figure = figures["figures"][0] if figures.get("figures") else {}
    caption_blocks = [b for b in blocks if b.get("text", "").startswith("Figure 1")]
    backlink = bool(caption_blocks) and figure.get("figure_id") in (caption_blocks[0].get("figure_ids") or [])
    record("C6_figure_caption_backlink",
           bool(figure.get("caption_text")) and backlink and "<!-- figure:" in reading and figure.get("figure_id", "") in reading,
           "caption_text=%s backlink=%s" % (bool(figure.get("caption_text")), backlink))

    page_audits = audit["documents"][0].get("pages", [])
    report_path = output / "audit_report.md"
    report = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    record("C7_per_page_conservation",
           len(page_audits) == 2 and all(p.get("conservation_pass") and p.get("character_count_by_disposition") for p in page_audits)
           and report_path.exists() and "conservation" in report.lower(),
           "pages=%s report=%s" % (len(page_audits), report_path.exists()))

    index = result.get("document_index") or []
    page_prov = result.get("page_provenance") or []
    record("C8_result_document_index",
           bool(index) and bool(index[0].get("front_matter", {}).get("title_text")) and bool(index[0].get("outline"))
           and len(page_prov) == 2,
           "index=%s page_provenance=%s" % (len(index), len(page_prov)))

    passed = sum(1 for c in checks if c["passed"])
    summary = {"status": "success" if passed == len(checks) else "content_gap",
               "synthetic": True, "skill": str(skill), "passed": passed, "total": len(checks), "checks": checks}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())