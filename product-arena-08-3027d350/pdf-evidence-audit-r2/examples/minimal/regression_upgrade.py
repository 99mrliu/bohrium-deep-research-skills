#!/usr/bin/env python3
"""SYNTHETIC regression checks for front matter and cross-page table grouping."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import fitz


def insert(page, x, y, text, size=9, bold=False):
    page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")


def save(doc, path):
    doc.set_metadata({"creationDate": "D:20260101000000Z", "modDate": "D:20260101000000Z"})
    doc.save(path, garbage=4, deflate=True, no_new_id=True, reproducible=True)
    doc.close()


def front_matter_pdf(path):
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    insert(page, 72, 42, "SYNTHETIC JOURNAL", 8, True)
    insert(page, 72, 76, "A Two-line Synthetic Title", 17, True)
    insert(page, 72, 122, "for Structural Reading", 17, True)
    insert(page, 72, 160, "A. Example and B. Fixture", 10, True)
    insert(page, 72, 180, "Department of Examples, Synthetic University", 9)
    insert(page, 72, 215, "Abstract. All text here is a software fixture.", 9)
    insert(page, 72, 255, "1. Introduction", 14, True)
    insert(page, 72, 285, "Native body text remains unchanged.", 9)
    insert(page, 72, 340, "References", 12, True)
    insert(page, 72, 370, "[1] Bold synthetic reference", 10, True)
    insert(page, 72, 420, "Appendix", 12, True)
    insert(page, 72, 450, "Supplementary fixture text.", 9)
    save(doc, path)


def draw_table(page, x, y, rows):
    widths = [110, 100, 100]
    height = 28
    xs = [x]
    for width in widths:
        xs.append(xs[-1] + width)
    ys = [y + index * height for index in range(len(rows) + 1)]
    for yy in ys:
        page.draw_line((xs[0], yy), (xs[-1], yy), width=0.6)
    for xx in xs:
        page.draw_line((xx, ys[0]), (xx, ys[-1]), width=0.6)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            insert(page, xs[c] + 7, ys[r] + 18, value, 9)


def continuation_pdf(path, repeated_header=True, continuation_caption=True):
    doc = fitz.open()
    first = doc.new_page(width=612, height=792)
    insert(first, 72, 540, "Table 1 Synthetic continuation", 9, True)
    draw_table(first, 72, 570, [["Sample", "Alpha", "Beta"], ["S1", "1.0", "2.0"], ["S2", "3.0", "4.0"]])
    second = doc.new_page(width=612, height=792)
    if continuation_caption:
        insert(second, 72, 65, "Table 1 (continued)", 9, True)
    second_rows = [["Sample", "Alpha", "Beta"], ["S3", "5.0", "6.0"], ["S4", "7.0", "8.0"]]
    if not repeated_header:
        second_rows = [["S3", "5.0", "6.0"], ["S4", "7.0", "8.0"], ["S5", "9.0", "10.0"]]
    draw_table(second, 72, 90, second_rows)
    save(doc, path)


def run_parser(skill, root, pdf, name):
    case_dir = root / name
    input_dir = case_dir / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    local_pdf = input_dir / pdf.name
    shutil.copyfile(pdf, local_pdf)
    case = {"case_id": "SYNTHETIC-" + name, "synthetic": True,
            "output_contract": {"answer": {"type": "string"}}}
    case_path = case_dir / "case.json"
    case_path.write_text(json.dumps(case) + "\n", encoding="utf-8")
    output = case_dir / "output"
    subprocess.run([sys.executable, str(skill / "scripts/pdf_audit.py"), "--case", str(case_path),
                    "--input-dir", str(input_dir), "--work", str(case_dir / "work"),
                    "--output", str(output)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    skill = Path(__file__).resolve().parents[2]
    root = Path(args.output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    front = root / "front.pdf"
    front_matter_pdf(front)
    front_output = run_parser(skill, root, front, "front")
    blocks = [json.loads(line) for line in (front_output / "blocks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    roles = {block["text"]: block["role"] for block in blocks}
    assert roles["A Two-line Synthetic Title"] == "title"
    assert roles["for Structural Reading"] == "title_continuation"
    assert roles["A. Example and B. Fixture"] == "authors"
    assert roles["Department of Examples, Synthetic University"] == "affiliation"
    assert roles["Abstract. All text here is a software fixture."] == "abstract"
    assert roles["[1] Bold synthetic reference"] == "reference_entry"
    document = json.loads((front_output / "document.json").read_text(encoding="utf-8"))
    section_titles = [s["title"] for d in document["documents"] for s in d["sections"]]
    assert "[1] Bold synthetic reference" not in section_titles and "Appendix" in section_titles

    expectations = [(True, True, 5, 1), (False, True, 6, 0), (False, False, 0, 0)]
    for repeated, caption, expected_rows, expected_removed in expectations:
        name = f"table-{int(repeated)}-{int(caption)}"
        pdf = root / (name + ".pdf")
        continuation_pdf(pdf, repeated, caption)
        output = run_parser(skill, root, pdf, name)
        tables = json.loads((output / "tables.json").read_text(encoding="utf-8"))
        groups = tables["continuation_groups"]
        if not caption and not repeated:
            assert groups == []
            continue
        assert len(groups) == 1
        group = groups[0]
        assert len(group["data"]) == expected_rows, group["data"]
        assert len(group["removed_repeated_headers"]) == expected_removed
        assert group["data"][0] == ["Sample", "Alpha", "Beta"], group["data"]
        assert group["pages"] == [1, 2] and len(group["table_ids"]) == 2
        assert all(len(table["data"]) == 3 for table in tables["tables"])
        assert tables["tables"][0]["data"][0] == ["Sample", "Alpha", "Beta"]
        assert all(table["cell_order_policy"] == "table_rows_row_major" for table in tables["tables"])
    print(json.dumps({"status": "success", "synthetic": True,
                      "front_matter_roles": "passed", "table_continuation_cases": 3}))


if __name__ == "__main__":
    main()
