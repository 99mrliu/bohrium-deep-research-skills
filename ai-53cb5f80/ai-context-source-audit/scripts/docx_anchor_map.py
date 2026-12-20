#!/usr/bin/env python3
"""Extract auditable DOCX paragraphs/highlights and bind given candidates.

This program performs deterministic extraction and exact string matching only.
It never decides whether a candidate should be revised or retained.
"""

import argparse
import hashlib
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"
CANDIDATE_KEYS = ("candidates", "anchors", "candidate_list", "flagged_candidates")
ID_KEYS = ("candidate_id", "anchor_id", "id")
TEXT_KEYS = (
    "original_text", "source_text", "candidate_text", "anchor_text",
    "highlighted_text", "quote", "excerpt", "text", "content", "original",
)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("case JSON root must be an object")
    return value


def find_candidate_list(root):
    """Breadth-first search; the first populated recognized list is authoritative."""
    queue = deque([(root, "$")])
    empty_seen = None
    while queue:
        node, path = queue.popleft()
        if isinstance(node, dict):
            for key in CANDIDATE_KEYS:
                value = node.get(key)
                if isinstance(value, list):
                    has_identified_item = any(
                        isinstance(item, dict) and any(k in item for k in ID_KEYS)
                        for item in value
                    )
                    if has_identified_item:
                        return value, path + "." + key
                    if empty_seen is None:
                        empty_seen = (value, path + "." + key)
            for key, value in node.items():
                if isinstance(value, (dict, list)):
                    queue.append((value, path + "." + str(key)))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, (dict, list)):
                    queue.append((value, "%s[%d]" % (path, index)))
    return empty_seen if empty_seen is not None else (None, None)


def extract_candidates(case):
    items, source_path = find_candidate_list(case)
    if items is None:
        return [], source_path, ["no candidates/anchors list with identified items was found"]
    candidates = []
    warnings = []
    seen = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            warnings.append("ignored non-object candidate at %s[%d]" % (source_path, index))
            continue
        candidate_id = next((item[k] for k in ID_KEYS if k in item), None)
        if candidate_id is None or isinstance(candidate_id, (dict, list)) or str(candidate_id) == "":
            warnings.append("ignored candidate without usable id at %s[%d]" % (source_path, index))
            continue
        candidate_id = str(candidate_id)
        if candidate_id in seen:
            warnings.append("duplicate candidate id in input: %s" % candidate_id)
        seen.add(candidate_id)
        original_text = next(
            (item[k] for k in TEXT_KEYS if k in item and isinstance(item[k], str)), None
        )
        candidates.append({
            "candidate_id": candidate_id,
            "original_text": original_text,
            "source_index": index,
            "source_path": "%s[%d]" % (source_path, index),
        })
    return candidates, source_path, warnings


def run_text(run):
    pieces = []
    for element in run.iter():
        if element.tag == W + "t":
            pieces.append(element.text or "")
        elif element.tag == W + "tab":
            pieces.append("\t")
        elif element.tag in (W + "br", W + "cr"):
            pieces.append("\n")
        elif element.tag == W + "noBreakHyphen":
            pieces.append("‑")
    return "".join(pieces)


def paragraph_record(paragraph, number, location, table_ref=None):
    runs = []
    highlights = []
    segments = []
    offset = 0
    for run_index, run in enumerate(paragraph.iter(W + "r"), start=1):
        text = run_text(run)
        highlight_node = run.find("./" + W + "rPr/" + W + "highlight")
        color = None
        if highlight_node is not None:
            color = highlight_node.get(W + "val") or highlight_node.get("val")
        if color is not None and color.lower() in ("none", "default"):
            color = None
        start = offset
        offset += len(text)
        runs.append({"run_index": run_index, "text": text, "highlight": color})
        if color and text:
            record = {
                "run_index": run_index,
                "color": color,
                "category": "yellow" if color.lower() == "yellow" else "other",
                "text": text,
                "char_start": start,
                "char_end": offset,
            }
            highlights.append(record)
            if segments and segments[-1]["color"] == color and segments[-1]["char_end"] == start:
                segments[-1]["text"] += text
                segments[-1]["char_end"] = offset
                segments[-1]["run_indices"].append(run_index)
            else:
                segments.append({
                    "color": color,
                    "category": record["category"],
                    "text": text,
                    "char_start": start,
                    "char_end": offset,
                    "run_indices": [run_index],
                })
    record = {
        "paragraph_id": "P%04d" % number,
        "location": location,
        "text": "".join(run["text"] for run in runs),
        "in_table": table_ref is not None,
        "table": table_ref,
        "highlights": highlights,
        "highlight_segments": segments,
    }
    return record


def paragraph_view(paragraph):
    return {
        "paragraph_id": paragraph["paragraph_id"],
        "location": paragraph["location"],
        "text": paragraph["text"],
        "in_table": paragraph["in_table"],
        "table": paragraph["table"],
    }


def extract_document(xml_bytes, warnings):
    root = ET.fromstring(xml_bytes)
    body = root.find(".//" + W + "body")
    if body is None:
        raise ValueError("word/document.xml has no w:body")

    paragraphs = []
    tables = []
    counters = {"table": 0}

    def process_paragraph(node, location, table_ref=None):
        record = paragraph_record(node, len(paragraphs) + 1, location, table_ref)
        paragraphs.append(record)
        return record

    def process_row(row, table, row_index, table_path):
        cells = []
        cell_index = 0
        for child in list(row):
            if child.tag == W + "tc":
                cell_index += 1
                cell_path = "%s/r%d/c%d" % (table_path, row_index, cell_index)
                cell_paragraphs = process_container(
                    child, cell_path,
                    {"table_id": table["table_id"], "row": row_index, "cell": cell_index},
                )
                cells.append({"row": row_index, "cell": cell_index, "paragraph_ids": cell_paragraphs})
            elif child.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                nested = process_row(child, table, row_index, table_path)
                cells.extend(nested)
        return cells

    def process_table(table_node, location):
        counters["table"] += 1
        table_id = "T%04d" % counters["table"]
        table_path = "%s/%s" % (location, table_id)
        table = {"table_id": table_id, "location": table_path, "rows": []}
        tables.append(table)

        def handle_row(row, row_index):
            cells = process_row(row, table, row_index, table_path)
            table["rows"].append({"row": row_index, "cells": cells})

        row_index = 0
        for child in list(table_node):
            if child.tag == W + "tr":
                row_index += 1
                handle_row(child, row_index)
            elif child.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                for nested in list(child):
                    if nested.tag == W + "tr":
                        row_index += 1
                        handle_row(nested, row_index)
        return []

    def process_container(container, location, table_ref=None):
        ids = []
        local_paragraph = 0
        for child in list(container):
            if child.tag == W + "p":
                local_paragraph += 1
                record = process_paragraph(
                    child, "%s/p%d" % (location, local_paragraph), table_ref
                )
                ids.append(record["paragraph_id"])
            elif child.tag == W + "tbl":
                process_table(child, location)
            elif child.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                ids.extend(process_container(child, location, table_ref))
        return ids

    process_container(body, "word/document.xml/body")

    unsupported = {
        "altChunk": "external altChunk content was not expanded",
        "txbxContent": "text-box content may not have a reliable independent anchor",
        "del": "deleted revision text (w:delText) was not extracted",
        "object": "embedded object text was not extracted",
        "pict": "drawing/picture text was not OCRed",
        "footnoteReference": "footnote bodies were not extracted",
        "endnoteReference": "endnote bodies were not extracted",
    }
    for name, message in unsupported.items():
        count = sum(1 for _ in root.iter(W + name))
        if count:
            warnings.append("%s: %d occurrence(s)" % (message, count))
    if not paragraphs:
        warnings.append("the DOCX body contains no extractable w:p paragraphs")
    elif not any(p["text"] for p in paragraphs):
        warnings.append("all extracted paragraphs are empty")
    return paragraphs, tables


def bind_candidates(candidates, paragraphs, warnings, context_size):
    nonempty_positions = [i for i, p in enumerate(paragraphs) if p["text"]]
    position_rank = {position: rank for rank, position in enumerate(nonempty_positions)}
    bindings = []
    unmatched = []
    for candidate in candidates:
        quote = candidate["original_text"]
        binding = dict(candidate)
        if quote is None:
            binding.update({"match_status": "missing_source_text", "match": None})
            unmatched.append(candidate["candidate_id"])
            warnings.append("candidate %s has no recognized original-text field" % candidate["candidate_id"])
            bindings.append(binding)
            continue
        if quote == "":
            binding.update({"match_status": "missing_source_text", "match": None})
            unmatched.append(candidate["candidate_id"])
            warnings.append("candidate %s has empty original text" % candidate["candidate_id"])
            bindings.append(binding)
            continue
        matches = [(i, p) for i, p in enumerate(paragraphs) if quote in p["text"]]
        if len(matches) != 1:
            status = "unmatched" if not matches else "ambiguous"
            binding.update({
                "match_status": status,
                "match": None,
                "matching_paragraph_ids": [p["paragraph_id"] for _, p in matches],
            })
            unmatched.append(candidate["candidate_id"])
            warnings.append("candidate %s is %s by exact matching" % (candidate["candidate_id"], status))
            bindings.append(binding)
            continue

        position, paragraph = matches[0]
        char_start = paragraph["text"].find(quote)
        char_end = char_start + len(quote)
        covering = [
            segment for segment in paragraph["highlight_segments"]
            if segment["char_start"] <= char_start and segment["char_end"] >= char_end
        ]
        rank = position_rank.get(position)
        previous, following = [], []
        if rank is not None:
            for idx in nonempty_positions[max(0, rank - context_size):rank]:
                previous.append(paragraph_view(paragraphs[idx]))
            for idx in nonempty_positions[rank + 1:rank + 1 + context_size]:
                following.append(paragraph_view(paragraphs[idx]))
        binding.update({
            "match_status": "matched",
            "match": {
                "paragraph": paragraph_view(paragraph),
                "candidate_char_start": char_start,
                "candidate_char_end": char_end,
                "covering_highlights": covering,
                "context": {"previous_nonempty": previous, "next_nonempty": following},
            },
        })
        bindings.append(binding)
    return bindings, unmatched


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docx", required=True, type=Path, help="input DOCX path")
    parser.add_argument("--case", required=True, type=Path, help="input.json or case.json")
    parser.add_argument("--output", required=True, type=Path, help="anchor-map JSON output")
    parser.add_argument("--context-size", type=int, default=1, help="nonempty paragraphs on each side (default: 1)")
    args = parser.parse_args(argv)
    if args.context_size < 0:
        parser.error("--context-size must be >= 0")
    return args


def main(argv=None):
    args = parse_args(argv)
    exit_code = 0
    try:
        case = load_json(args.case)
        candidates, candidate_path, warnings = extract_candidates(case)
        docx_sha256 = sha256_file(args.docx)
        case_sha256 = sha256_file(args.case)
        result = {
            "schema": "docx-anchor-map/v1",
            "status": "failed",
            "semantic_judgments_performed": False,
            "inputs": {
                "docx_path": str(args.docx),
                "docx_sha256": docx_sha256,
                "case_path": str(args.case),
                "case_sha256": case_sha256,
                "candidate_list_path": candidate_path,
            },
            "matching_policy": "case-sensitive exact substring within one paragraph; no fuzzy or semantic matching",
            "paragraphs": [],
            "tables": [],
            "candidates": [],
            "unmatched_candidate_ids": [],
            "extraction_warnings": [],
        }
        try:
            with zipfile.ZipFile(args.docx, "r") as archive:
                xml_bytes = archive.read("word/document.xml")
            paragraphs, tables = extract_document(xml_bytes, warnings)
            bindings, unmatched = bind_candidates(candidates, paragraphs, warnings, args.context_size)
            result.update({
                "status": "partial" if warnings or unmatched else "complete",
                "paragraphs": paragraphs,
                "tables": tables,
                "candidates": bindings,
                "unmatched_candidate_ids": unmatched,
                "extraction_warnings": warnings,
                "summary": {
                    "candidate_count": len(bindings),
                    "matched_count": sum(b["match_status"] == "matched" for b in bindings),
                    "paragraph_count": len(paragraphs),
                    "table_count": len(tables),
                },
            })
        except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, NotImplementedError) as exc:
            result["extraction_warnings"] = warnings + ["DOCX extraction failed: %s" % exc]
            result["unmatched_candidate_ids"] = [c["candidate_id"] for c in candidates]
            exit_code = 3
        write_json(args.output, result)
        if exit_code:
            print("DOCX extraction failed; partial error record written to %s" % args.output, file=sys.stderr)
        else:
            print("%s: %d candidate(s), %d paragraph(s); output=%s" % (
                result["status"], len(result["candidates"]), len(result["paragraphs"]), args.output
            ))
        return exit_code
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print("docx_anchor_map.py: %s" % exc, file=sys.stderr)
        return 2 if isinstance(exc, (json.JSONDecodeError, ValueError)) else 4


if __name__ == "__main__":
    sys.exit(main())
