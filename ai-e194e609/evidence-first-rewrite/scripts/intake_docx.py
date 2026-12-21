#!/usr/bin/env python3
"""Extract numbered yellow paragraphs, editorial comments, and case metadata."""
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


def comment_ids(paragraph):
    ids = []
    for name in ("commentRangeStart", "commentRangeEnd", "commentReference"):
        for node in paragraph.findall(f".//w:{name}", NS):
            value = node.get(f"{{{W}}}id")
            if value is not None and value not in ids:
                ids.append(value)
    return ids


def parse_comments(xml_bytes):
    if not xml_bytes:
        return {}
    root = ET.fromstring(xml_bytes)
    comments = {}
    for node in root.findall("w:comment", NS):
        comment_id = node.get(f"{{{W}}}id")
        comments[comment_id] = {
            "comment_id": comment_id,
            "author": node.get(f"{{{W}}}author", "not_reported"),
            "date": node.get(f"{{{W}}}date", "not_reported"),
            "text": text_of(node).strip(),
        }
    return comments


def load_config(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("config/input.json must be a JSON object")
    return value


def discover_inputs(directory, explicit_config):
    root = Path(directory)
    documents = sorted(path for path in root.rglob("*.docx") if not path.name.startswith("~$"))
    if len(documents) != 1:
        raise ValueError(f"expected exactly one DOCX under {root}, found {len(documents)}; use --input explicitly")
    config = Path(explicit_config) if explicit_config else None
    if config is None:
        candidates = sorted(root.rglob("input.json"))
        if len(candidates) == 1:
            config = candidates[0]
        elif len(candidates) > 1:
            raise ValueError("multiple input.json files found; use --config explicitly")
    return documents[0], config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--input", help="source .docx")
    source_group.add_argument("--input-dir", help="directory containing one DOCX and optionally one input.json")
    parser.add_argument("--output", required=True, help="case JSON")
    parser.add_argument("--case-id")
    parser.add_argument("--config", help="optional case JSON/input.json: instructions, language, locked_strings, output_contract")
    args = parser.parse_args()
    if args.input_dir:
        source, discovered_config = discover_inputs(args.input_dir, args.config)
        config_path = discovered_config
    else:
        source = Path(args.input)
        config_path = Path(args.config) if args.config else None
    config = load_config(config_path)
    raw = source.read_bytes()
    try:
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            document = archive.read("word/document.xml")
            comments_xml = archive.read("word/comments.xml") if "word/comments.xml" in names else None
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError(f"not a readable Word main document: {exc}") from exc
    root = ET.fromstring(document)
    comments = parse_comments(comments_xml)
    anchored_comment_ids = set()
    paragraphs = []
    targets = []
    diagnostics = []
    for index, paragraph in enumerate(root.findall(".//w:body//w:p", NS)):
        text = text_of(paragraph)
        marked = highlighted_text(paragraph)
        inline_ids = [f"E{match.group(1).upper()}" for match in ID_RE.finditer(text)]
        ids = comment_ids(paragraph)
        anchored_comment_ids.update(ids)
        paragraph_comments = [comments[value] for value in ids if value in comments]
        comment_target_ids = [
            f"E{match.group(1).upper()}"
            for comment in paragraph_comments
            for match in ID_RE.finditer(comment["text"])
        ]
        missing_comment_ids = [value for value in ids if value not in comments]
        target_id = None
        target_id_source = None
        candidates = sorted(set(inline_ids))
        if len(candidates) == 1:
            target_id = candidates[0]
            target_id_source = "paragraph_text"
        elif len(candidates) > 1:
            diagnostics.append({"type": "multiple_target_ids", "paragraph_index": index, "target_ids": candidates})
        else:
            comment_candidates = sorted(set(comment_target_ids))
            candidates = comment_candidates
            if len(comment_candidates) == 1:
                target_id = comment_candidates[0]
                target_id_source = "editorial_comment"
            elif len(comment_candidates) > 1:
                diagnostics.append({"type": "multiple_target_ids_in_comments", "paragraph_index": index, "target_ids": comment_candidates})
        record = {
            "paragraph_index": index,
            "text": text,
            "yellow_highlight": bool(marked),
            "highlighted_text": marked,
            "target_id": target_id,
            "target_id_source": target_id_source,
            "candidate_target_ids": candidates,
            "comments": paragraph_comments,
        }
        if missing_comment_ids:
            diagnostics.append({"type": "comment_anchor_without_comment_body", "paragraph_index": index, "comment_ids": missing_comment_ids})
        paragraphs.append(record)
        if target_id and marked:
            targets.append({
                "target_id": target_id,
                "target_id_source": target_id_source,
                "paragraph_index": index,
                "original": text,
                "highlighted_text": marked,
                "editorial_comments": paragraph_comments,
                "editor_goal": " ".join(item["text"] for item in paragraph_comments) or "Read the case instruction and local editorial requirement; do not infer a goal from highlighting alone.",
            })
        elif target_id and not marked:
            diagnostics.append({"type": "numbered_without_yellow_highlight", "paragraph_index": index, "target_id": target_id, "target_id_source": target_id_source})
        elif marked and not target_id:
            diagnostics.append({"type": "yellow_highlight_without_unambiguous_number", "paragraph_index": index, "candidate_target_ids": candidates, "text": text})
    for comment_id in sorted(set(comments) - anchored_comment_ids):
        diagnostics.append({"type": "unanchored_comment_requires_review", "comment_id": comment_id, "text": comments[comment_id]["text"]})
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
        "schema_version": "1.2",
        "case_id": args.case_id or config.get("case_id") or source.stem,
        "material_label": config.get("material_label", "input DOCX"),
        "source": {
            "file": source.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "main_part": "word/document.xml",
            "comments_part": "word/comments.xml" if comments_xml else None,
            "case_metadata_file": config_path.name if config_path else None,
            "case_metadata_fields": sorted(config),
        },
        "scope_rule": "Only yellow-highlighted paragraphs with one unambiguous E-number in the paragraph text or anchored editorial comment are editable; all other paragraphs are read-only context.",
        "task_instruction": config.get("task_instruction", config.get("instruction", config.get("instructions"))),
        "output_contract": config.get("output_contract"),
        "language": config.get("language", "infer_from_source"),
        "genre": config.get("genre", "scientific_manuscript"),
        "author_requirements": config.get("author_requirements", []),
        "locked_strings": config.get("locked_strings", {}),
        "allow_unchanged": config.get("allow_unchanged", []),
        "targets": targets,
        "paragraphs": paragraphs,
        "comments": list(comments.values()),
        "diagnostics": diagnostics,
        "intake_status": "ready" if targets and not diagnostics else "needs_review",
    }
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(destination), "targets": len(targets), "comments": len(comments), "intake_status": case["intake_status"], "diagnostics": len(diagnostics)}, ensure_ascii=False))
    return 0 if targets else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)
