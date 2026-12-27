#!/usr/bin/env python3
"""Index actual research sources into stable page/block evidence records."""
import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from storyboard import role_hint

SOURCE_SUFFIXES = {".pdf", ".txt", ".md", ".csv", ".docx"}
EXCLUDED_NAMES = {"task.md", "case.json", "config.json", "challenge.json", "github_url.txt"}


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def clean(text):
    text = unicodedata.normalize("NFC", text or "")
    return re.sub(r"\s+", " ", text).strip()


def source_files(input_dir):
    files = []
    for path in sorted(Path(input_dir).rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        if path.name.lower() in EXCLUDED_NAMES or path.name.startswith("~$"):
            continue
        files.append(path)
    return files


def pdf_records(path, source_id, rel):
    import pymupdf
    doc = pymupdf.open(str(path))
    records, sizes, assets = [], [], []
    for page_index, page in enumerate(doc):
        sizes.append([float(page.rect.width), float(page.rect.height)])
        for image_index, image in enumerate(page.get_images(full=True), 1):
            xref = image[0]
            try:
                rects = page.get_image_rects(xref)
                pixels = pymupdf.Pixmap(doc, xref)
                for rect_index, rect in enumerate(rects, 1):
                    assets.append({"asset_id": f"{source_id}-p{page_index + 1:03d}-img{image_index:03d}-{rect_index}",
                                   "page": page_index + 1, "bbox": [round(float(v), 3) for v in rect],
                                   "width": pixels.width, "height": pixels.height, "xref": xref,
                                   "kind": "embedded_figure"})
            except Exception:
                continue
        for block_index, block in enumerate(page.get_text("blocks", sort=True)):
            if len(block) < 7 or block[6] != 0:
                continue
            quote = clean(block[4])
            if not quote:
                continue
            first_line = quote.split("\n")[0][:160]
            hint = role_hint(first_line)
            is_heading = bool(hint) or (len(first_line) <= 100 and "\n" not in block[4].strip() and
                                        (block[4].strip().isupper() or first_line.endswith(":")))
            records.append({
                "evidence_id": f"{source_id}-p{page_index + 1:03d}-b{block_index:03d}",
                "source_id": source_id, "source_path": str(path), "relative_path": rel,
                "page": page_index + 1, "block": block_index,
                "bbox": [round(float(v), 3) for v in block[:4]],
                "kind": "heading" if is_heading else "text", "role_hint": hint, "quote": quote
            })
    return records, {"page_count": len(doc), "page_sizes": sizes, "assets": assets}


def docx_records(path, source_id, rel):
    records = []
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for index, para in enumerate(root.findall(".//w:p", ns)):
        quote = clean("".join(node.text or "" for node in para.findall(".//w:t", ns)))
        if quote:
            records.append({"evidence_id": f"{source_id}-p000-b{index:03d}",
                            "source_id": source_id, "source_path": str(path),
                            "relative_path": rel, "page": None, "block": index,
                            "bbox": None, "kind": "heading" if role_hint(quote[:160]) else "text",
                            "role_hint": role_hint(quote[:160]), "quote": quote})
    return records, {"page_count": None, "page_sizes": []}


def text_records(path, source_id, rel):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    pages = text.split("\f")
    records = []
    for page_index, page_text in enumerate(pages):
        chunks = re.split(r"(?:\r?\n){2,}", page_text)
        for block_index, chunk in enumerate(chunks):
            quote = clean(chunk)
            if not quote:
                continue
            records.append({"evidence_id": f"{source_id}-p{page_index + 1:03d}-b{block_index:03d}",
                            "source_id": source_id, "source_path": str(path),
                            "relative_path": rel, "page": page_index + 1,
                            "block": block_index, "bbox": None,
                            "kind": "heading" if role_hint(quote[:160]) else "text",
                            "role_hint": role_hint(quote[:160]), "quote": quote})
    return records, {"page_count": len(pages), "page_sizes": []}


def build_index(input_dir):
    root = Path(input_dir).resolve()
    index = {"input_dir": str(root), "sources": [], "records": [], "structure": [], "warnings": []}
    for number, path in enumerate(source_files(root), 1):
        source_id = f"S{number}"
        rel = str(path.relative_to(root))
        entry = {"source_id": source_id, "source_path": str(path),
                 "relative_path": rel, "sha256": sha256(path),
                 "suffix": path.suffix.lower()}
        try:
            if path.suffix.lower() == ".pdf":
                records, meta = pdf_records(path, source_id, rel)
            elif path.suffix.lower() == ".docx":
                records, meta = docx_records(path, source_id, rel)
            else:
                records, meta = text_records(path, source_id, rel)
            entry.update(meta)
            entry["record_count"] = len(records)
            index["records"].extend(records)
            for record in records:
                if record.get("kind") == "heading":
                    index["structure"].append({"section_id": record["evidence_id"],
                        "evidence_id": record["evidence_id"], "title": record["quote"][:160],
                        "page": record.get("page"), "relative_path": rel,
                        "source_id": source_id, "role_hint": record.get("role_hint")})
            if not records:
                index["warnings"].append(f"No text-layer evidence extracted from {rel}; OCR or visual review required.")
        except Exception as exc:
            entry["error"] = str(exc)
            index["warnings"].append(f"Could not index {rel}: {exc}")
        index["sources"].append(entry)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    index = build_index(args.input)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"sources": len(index["sources"]), "records": len(index["records"]),
                      "warnings": index["warnings"], "output": str(output)}, ensure_ascii=False))
    return 0 if index["records"] else 1


if __name__ == "__main__":
    sys.exit(main())
