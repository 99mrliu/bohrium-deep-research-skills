#!/usr/bin/env python3
"""Extract numbered, yellow-highlighted Word paragraphs into a fidelity case."""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
ID_RE = re.compile(r"(?<![A-Za-z0-9])E(\d{2})(?!\d)", re.I)


def text_of(node):
    parts = []
    for item in node.iter():
        if item.tag == f"{{{W}}}t":
            parts.append(item.text or "")
        elif item.tag == f"{{{W}}}tab":
            parts.append("\t")
        elif item.tag in {f"{{{W}}}br", f"{{{W}}}cr"}:
            parts.append("\n")
    return "".join(parts)


def highlighted_text(paragraph):
    parts = []
    for run in paragraph.findall(".//w:r", NS):
        marks = run.findall("./w:rPr/w:highlight", NS)
        if any(mark.get(f"{{{W}}}val", "").lower() in {"yellow", "darkyellow"} for mark in marks):
            parts.append(text_of(run))
    return "".join(parts)


def load_config(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("config must be a JSON object")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="source .docx")
    parser.add_argument("--output", required=True, help="case JSON")
    parser.add_argument("--case-id")
    parser.add_argument("--config", help="optional JSON: language, genre, locked_strings, author_requirements")
    args = parser.parse_args()
    source = Path(args.input)
    config = load_config(args.config)
    raw = source.read_bytes()
    try:
        with zipfile.ZipFile(source) as archive:
            document = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError(f"not a readable Word main document: {exc}") from exc
    root = ET.fromstring(document)
    paragraphs = []
    targets = []
    diagnostics = []
    for index, paragraph in enumerate(root.findall(".//w:body//w:p", NS)):
        text = text_of(paragraph)
        marked = highlighted_text(paragraph)
        match = ID_RE.search(text)
        target_id = f"E{match.group(1)}" if match else None
        record = {
            "paragraph_index": index,
            "text": text,
            "yellow_highlight": bool(marked),
            "highlighted_text": marked,
            "target_id": target_id,
        }
        paragraphs.append(record)
        if target_id and marked:
            targets.append({
                "target_id": target_id,
                "paragraph_index": index,
                "original": text,
                "highlighted_text": marked,
                "editor_goal": "Read the local editorial instruction; do not infer a goal from highlighting alone.",
            })
        elif target_id and not marked:
            diagnostics.append({"type": "numbered_without_yellow_highlight", "paragraph_index": index, "target_id": target_id})
        elif marked and not target_id:
            diagnostics.append({"type": "yellow_highlight_without_number", "paragraph_index": index, "text": text})
    seen = set()
    duplicates = []
    for target in targets:
        if target["target_id"] in seen:
            duplicates.append(target["target_id"])
        seen.add(target["target_id"])
    if duplicates:
        diagnostics.append({"type": "duplicate_target_ids", "target_ids": sorted(set(duplicates))})
    if not targets:
        diagnostics.append({"type": "no_eligible_targets"})
    case = {
        "schema_version": "1.0",
        "case_id": args.case_id or config.get("case_id") or source.stem,
        "material_label": config.get("material_label", "input DOCX"),
        "source": {"file": source.name, "sha256": hashlib.sha256(raw).hexdigest(), "main_part": "word/document.xml"},
        "scope_rule": "Only paragraphs containing both an E-number and yellow highlighting are editable; all other paragraphs are read-only context.",
        "language": config.get("language", "infer_from_source"),
        "genre": config.get("genre", "scientific_manuscript"),
        "author_requirements": config.get("author_requirements", []),
        "locked_strings": config.get("locked_strings", {}),
        "allow_unchanged": config.get("allow_unchanged", []),
        "targets": targets,
        "paragraphs": paragraphs,
        "diagnostics": diagnostics,
        "intake_status": "ready" if targets and not diagnostics else "needs_review",
    }
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(destination), "targets": len(targets), "intake_status": case["intake_status"], "diagnostics": len(diagnostics)}, ensure_ascii=False))
    return 0 if targets else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
