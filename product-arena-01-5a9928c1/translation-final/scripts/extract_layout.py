#!/usr/bin/env python3
"""Build an immutable coordinate-first layout ledger from PDF or bbox XHTML.

Only Python's standard library is used. PDF conversion is delegated to the
already-installed Poppler ``pdftotext -bbox-layout`` executable.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from text_fidelity import sentence_records

SCHEMA_VERSION = "2.1"
REQUIRED_NOTES = "Coordinates originate in pdftotext bbox XHTML; column labels are geometric inferences."


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_sha256(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def children_named(node: ET.Element, name: str) -> List[ET.Element]:
    return [child for child in list(node) if local_name(child.tag) == name]


def descendants_named(node: ET.Element, name: str) -> List[ET.Element]:
    return [child for child in node.iter() if local_name(child.tag) == name]


def number(value: str | None, default: float = 0.0) -> float:
    try:
        return round(float(value), 3)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def bbox_of(node: ET.Element) -> Dict[str, float]:
    return {
        "xMin": number(node.get("xMin")),
        "yMin": number(node.get("yMin")),
        "xMax": number(node.get("xMax")),
        "yMax": number(node.get("yMax")),
    }


def normalize_block(block: ET.Element) -> Tuple[str, int]:
    lines: List[str] = []
    for line in descendants_named(block, "line"):
        words = []
        for word in descendants_named(line, "word"):
            text = "".join(word.itertext())
            if text:
                words.append(text)
        if words:
            lines.append(" ".join(words))
    if not lines:
        fallback = " ".join("".join(block.itertext()).split())
        if fallback:
            lines = [fallback]
    # Joining physical lines makes a translatable block while bbox coordinates
    # continue to identify the original extraction. No words are paraphrased.
    return " ".join(lines).strip(), len(lines)


def parse_xhtml(data: bytes) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if re.search(br"<!\s*ENTITY", data, flags=re.IGNORECASE):
        raise ValueError("XML entity declarations are not accepted; provide plain pdftotext XHTML")
    root = ET.fromstring(data)
    pages = [node for node in root.iter() if local_name(node.tag) == "page"]
    if not pages:
        raise ValueError("No <page> elements found; this is not pdftotext -bbox-layout XHTML")

    page_records: List[Dict[str, Any]] = []
    raw_blocks: List[Dict[str, Any]] = []
    for page_index, page in enumerate(pages, start=1):
        width = number(page.get("width"))
        height = number(page.get("height"))
        page_records.append({"page": page_index, "width": width, "height": height})
        for block_index, block in enumerate(descendants_named(page, "block"), start=1):
            text, line_count = normalize_block(block)
            if not text:
                continue
            raw_blocks.append({
                "page": page_index,
                "block_index": block_index,
                "page_width": width,
                "page_height": height,
                "bbox": bbox_of(block),
                "source": text,
                "line_count": line_count,
            })
    return page_records, raw_blocks


def infer_columns_and_order(
    page_records: List[Dict[str, Any]], raw_blocks: List[Dict[str, Any]]
) -> Dict[int, int]:
    """Infer reading bands and columns without changing the extracted source.

    Full-width blocks divide horizontal bands. Inside a band, left-column blocks
    precede right-column blocks; each column is sorted top-to-bottom. This is a
    reviewable heuristic, not a claim that Poppler explicitly encoded columns.
    """
    column_counts: Dict[int, int] = {}
    for page in page_records:
        page_no = page["page"]
        width = page["width"] or 1.0
        height = page["height"] or 1.0
        blocks = [b for b in raw_blocks if b["page"] == page_no]
        midpoint = width / 2.0
        for block in blocks:
            box = block["bbox"]
            block_width = max(0.0, box["xMax"] - box["xMin"])
            crosses_middle = box["xMin"] < midpoint - 0.10 * width and box["xMax"] > midpoint + 0.10 * width
            block["column_span"] = "full" if crosses_middle or block_width > 0.80 * width else "column"
            center_x = (box["xMin"] + box["xMax"]) / 2.0
            block["column"] = 1 if center_x <= midpoint else 2

        ordinary = [b for b in blocks if b["column_span"] == "column"]
        has_left = any(b["column"] == 1 for b in ordinary)
        has_right = any(b["column"] == 2 for b in ordinary)
        two_columns = has_left and has_right
        column_counts[page_no] = 2 if two_columns else 1
        if not two_columns:
            for block in blocks:
                block["column"] = 1
                block["column_span"] = "single"
            blocks.sort(key=lambda b: (b["bbox"]["yMin"], b["bbox"]["xMin"], b["block_index"]))
        else:
            spans = sorted(
                [b for b in blocks if b["column_span"] == "full"],
                key=lambda b: (b["bbox"]["yMin"], b["block_index"]),
            )
            span_centers = [(b["bbox"]["yMin"] + b["bbox"]["yMax"]) / 2.0 for b in spans]
            span_ids = {id(block): index for index, block in enumerate(spans)}

            def reading_key(block: Dict[str, Any]) -> Tuple[Any, ...]:
                center_y = (block["bbox"]["yMin"] + block["bbox"]["yMax"]) / 2.0
                if block["column_span"] == "full":
                    band = span_ids[id(block)]
                    lane = 0
                else:
                    band = sum(center < center_y for center in span_centers)
                    lane = block["column"]
                return (band, lane, block["bbox"]["yMin"], block["bbox"]["xMin"], block["block_index"])

            blocks.sort(key=reading_key)
        for order, block in enumerate(blocks, start=1):
            block["reading_order"] = order
            block["page_height"] = height
    return column_counts


def classify_kind(block: Dict[str, Any], repeated_hashes: set[str], title_assigned: bool) -> str:
    text = block["source"].strip()
    lower = text.lower()
    box = block["bbox"]
    height = block["page_height"] or 1.0
    digest = source_sha256(text)
    if digest in repeated_hashes and box["yMax"] <= 0.12 * height:
        return "header"
    if digest in repeated_hashes and box["yMin"] >= 0.88 * height:
        return "footer"
    if re.match(r"^(fig(?:ure)?\.?|图)\s*\d+", lower):
        return "caption"
    if re.match(r"^(table|表)\s*\d+", lower):
        return "table_caption"
    if "|" in text or "\t" in text:
        return "table_header"
    if re.match(r"^\[\d+\]", text):
        return "reference"
    if len(text) < 500 and re.search(r"(=|∑|∫|√|\\frac|\^\d)", text) and not text.endswith("."):
        return "formula"
    if not title_assigned and block["page"] == 1 and box["yMin"] < 0.35 * height and len(text) < 300 and not re.search(r"[.!?。！？]$", text):
        return "title"
    if re.match(r"^(abstract|摘要)\b[:：]?", lower):
        return "abstract"
    words = text.split()
    capitalized = sum(bool(word[:1].isupper()) for word in words)
    title_like = bool(words) and capitalized / len(words) >= 0.60
    known_heading = lower in {"introduction", "methods", "materials and methods", "results", "discussion", "conclusion", "conclusions"}
    numbered_heading = bool(re.match(r"^\d+(?:\.\d+)*\s+\S+", text))
    if len(words) <= 18 and len(text) < 180 and not re.search(r"[.!?。！？]$", text) and (title_like or known_heading or numbered_heading):
        return "heading"
    return "paragraph"


def is_terminal(text: str) -> bool:
    return bool(re.search(r"[.!?;:。！？；：)\]】}”\"']$", text.strip()))


def make_units(
    page_records: List[Dict[str, Any]],
    raw_blocks: List[Dict[str, Any]],
    document_sha256: str,
) -> Tuple[List[Dict[str, Any]], Dict[int, int]]:
    column_counts = infer_columns_and_order(page_records, raw_blocks)
    counts: Dict[str, int] = defaultdict(int)
    for block in raw_blocks:
        counts[source_sha256(block["source"])] += 1
    repeated_hashes = {digest for digest, count in counts.items() if count > 1}
    title_assigned = False
    units: List[Dict[str, Any]] = []
    for block in sorted(raw_blocks, key=lambda b: (b["page"], b["reading_order"])):
        kind = classify_kind(block, repeated_hashes, title_assigned)
        if kind == "title":
            title_assigned = True
        digest = source_sha256(block["source"])
        unit_id = f"p{block['page']:04d}-b{block['block_index']:04d}-{digest[:10]}"
        source_sentences = sentence_records(block["source"], unit_id)
        initial_alignment = []
        if len(source_sentences) == 1:
            initial_alignment = [{
                "source_sentence_ids": [source_sentences[0]["sentence_id"]],
                "target_sentence_indexes": [1],
            }]
        locator = {
            "document_sha256": document_sha256,
            "page": block["page"],
            "bbox": copy.deepcopy(block["bbox"]),
            "column": block["column"],
            "column_span": block["column_span"],
            "block_index": block["block_index"],
            "reading_order": block["reading_order"],
            "coordinate_system": "pdftotext-bbox-points-top-left-origin",
        }
        units.append({
            "unit_id": unit_id,
            "page": block["page"],
            "bbox": copy.deepcopy(block["bbox"]),
            "column": block["column"],
            "kind": kind,
            "source": block["source"],
            "source_sha256": digest,
            "source_sentences": source_sentences,
            "translation": "",
            "status": "untranslated",
            "sentence_alignment": initial_alignment,
            "locator": locator,
            "rationale": "",
            "notes": [REQUIRED_NOTES, f"physical_lines_joined={block['line_count']}"],
            "reading_order": block["reading_order"],
            "column_span": block["column_span"],
        })
    return units, column_counts


def continuation_candidates(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    content = [u for u in units if u["kind"] not in {"header", "footer"}]
    candidates: List[Dict[str, Any]] = []
    for previous, following in zip(content, content[1:]):
        page_boundary = following["page"] != previous["page"]
        column_boundary = following["page"] == previous["page"] and following["column"] != previous["column"]
        if not (page_boundary or column_boundary):
            continue
        if previous["kind"] not in {"paragraph", "abstract"} or following["kind"] not in {"paragraph", "abstract"}:
            continue
        if is_terminal(previous["source"]):
            continue
        next_text = following["source"].lstrip()
        high = previous["source"].rstrip().endswith("-") or bool(next_text[:1].islower()) or previous["source"].rstrip().endswith((",", "，"))
        candidates.append({
            "from_unit_id": previous["unit_id"],
            "to_unit_id": following["unit_id"],
            "boundary": "page" if page_boundary else "column",
            "confidence": "high" if high else "medium",
            "rationale": "The preceding block has no terminal punctuation; adjacency and geometry suggest, but do not prove, continuation.",
            "requires_human_confirmation": True,
            "auto_merged": False,
            "from_locator": previous["locator"],
            "to_locator": following["locator"],
        })
    return candidates


def analyze(
    page_records: List[Dict[str, Any]],
    units: List[Dict[str, Any]],
    low_text_chars: int,
    low_text_words: int,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    page_summary: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    for page in page_records:
        page_units = [u for u in units if u["page"] == page["page"]]
        text = " ".join(u["source"] for u in page_units)
        chars = len(re.sub(r"\s+", "", text))
        words = len(text.split())
        low = chars < low_text_chars or words < low_text_words
        page_summary.append({**page, "block_count": len(page_units), "character_count": chars, "word_count": words, "low_text": low})
        if low:
            warnings.append({
                "code": "LOW_TEXT_PAGE",
                "severity": "warning",
                "page": page["page"],
                "message": f"Only {chars} non-whitespace characters and {words} word tokens were extracted; inspect for a missing text layer or image-only content.",
            })
    if not units:
        warnings.append({"code": "NO_TEXT_LAYER", "severity": "error", "message": "No text blocks were extracted. Do not invent a translation; use OCR or manual transcription outside this ledger, then record provenance."})

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for unit in units:
        grouped[unit["source_sha256"]].append(unit)
    duplicate_groups: List[Dict[str, Any]] = []
    for digest, group in sorted(grouped.items()):
        if len(group) < 2 or not group[0]["source"].strip():
            continue
        item = {
            "source_sha256": digest,
            "source": group[0]["source"],
            "unit_ids": [u["unit_id"] for u in group],
            "locators": [u["locator"] for u in group],
            "interpretation": "Repeated headers/footers may be expected; repeated body blocks require visual inspection. No block is deleted automatically.",
        }
        duplicate_groups.append(item)
        warnings.append({"code": "DUPLICATE_BLOCK", "severity": "info", "source_sha256": digest, "unit_ids": item["unit_ids"], "message": "Exact duplicate source blocks retained; distinguish running matter from accidental repetition."})

    candidates = continuation_candidates(units)
    for candidate in candidates:
        warnings.append({"code": "CONTINUATION_CANDIDATE", "severity": "info", "from_unit_id": candidate["from_unit_id"], "to_unit_id": candidate["to_unit_id"], "message": "Possible cross-page/cross-column continuation; translate with context but do not merge unit identities automatically."})
    return page_summary, warnings, duplicate_groups, candidates


def extract(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    outdir = Path(args.outdir)
    work = Path(args.work)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    input_bytes = input_path.read_bytes()
    document_hash = sha256_bytes(input_bytes)
    is_pdf = input_path.suffix.lower() == ".pdf" or input_bytes.startswith(b"%PDF")
    extraction: Dict[str, Any] = {
        "mode": "pdf" if is_pdf else "xhtml",
        "input": str(input_path),
        "document_sha256": document_hash,
    }
    xhtml_bytes = input_bytes
    if is_pdf:
        executable = shutil.which(args.tool)
        if not executable:
            raise RuntimeError(f"pdftotext executable not found: {args.tool}")
        xhtml_path = work / f"{document_hash[:16]}-bbox.xhtml"
        command = [executable, "-bbox-layout", "-enc", "UTF-8", str(input_path), str(xhtml_path)]
        version_run = subprocess.run([executable, "-v"], capture_output=True, text=True, check=False)
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        extraction.update({
            "tool": executable,
            "tool_version": (version_run.stderr or version_run.stdout).strip(),
            "command": command,
            "returncode": completed.returncode,
            "stderr": completed.stderr,
            "work_xhtml": str(xhtml_path),
        })
        if completed.returncode != 0:
            raise RuntimeError(f"pdftotext failed with code {completed.returncode}: {completed.stderr.strip()}")
        xhtml_bytes = xhtml_path.read_bytes()
        extraction["xhtml_sha256"] = sha256_bytes(xhtml_bytes)
    else:
        extraction["tool"] = "direct-xhtml"
        extraction["tool_version"] = "none"

    page_records, raw_blocks = parse_xhtml(xhtml_bytes)
    units, column_counts = make_units(page_records, raw_blocks, document_hash)
    page_summary, warnings, duplicate_groups, candidates = analyze(page_records, units, args.low_text_chars, args.low_text_words)
    ledger = {
        "schema_version": SCHEMA_VERSION,
        "source_file": str(input_path),
        "document_sha256": document_hash,
        "extraction_mode": extraction["mode"],
        "unit_count": len(units),
        "units": units,
    }
    write_json(outdir / "layout_units.json", ledger)
    write_json(outdir / "translation_sheet.json", units)
    intake = {
        "schema_version": SCHEMA_VERSION,
        "status": "warning" if warnings else "ok",
        "source_file": str(input_path),
        "document_sha256": document_hash,
        "extraction": extraction,
        "page_count": len(page_records),
        "unit_count": len(units),
        "column_count_by_page": {str(k): v for k, v in sorted(column_counts.items())},
        "pages": page_summary,
        "warnings": warnings,
        "low_text_pages": [p["page"] for p in page_summary if p["low_text"]],
        "duplicate_groups": duplicate_groups,
        "continuation_candidates": candidates,
        "requires_human_review": bool(warnings),
        "manual_takeover": [],
        "ledger_policy": "layout_units.json is the immutable extraction baseline. Translations belong only in the translation_sheet.json array and derived outputs.",
    }
    takeover: List[Dict[str, Any]] = []
    for warning in warnings:
        if warning["code"] == "LOW_TEXT_PAGE":
            takeover.append({"reason": warning["code"], "page": warning["page"], "action": "Render and inspect; use provenance-recorded OCR or manual transcription if necessary."})
        elif warning["code"] == "NO_TEXT_LAYER":
            takeover.append({"reason": warning["code"], "action": "Human OCR/transcription and visual review are required before translation."})
    for candidate in candidates:
        takeover.append({"reason": "CONTINUATION_CANDIDATE", "from_unit_id": candidate["from_unit_id"], "to_unit_id": candidate["to_unit_id"], "action": "Inspect the rendered pages and confirm the reading relationship; do not auto-merge."})
    intake["manual_takeover"] = takeover
    write_json(outdir / "intake_report.json", intake)
    return 0


def failure_outputs(args: argparse.Namespace, exc: Exception) -> None:
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    empty_ledger = {"schema_version": SCHEMA_VERSION, "source_file": str(args.input), "document_sha256": None, "extraction_mode": "unknown", "unit_count": 0, "units": []}
    write_json(outdir / "layout_units.json", empty_ledger)
    write_json(outdir / "translation_sheet.json", [])
    write_json(outdir / "intake_report.json", {
        "schema_version": SCHEMA_VERSION,
        "status": "failed",
        "source_file": str(args.input),
        "requires_human_review": True,
        "errors": [f"{type(exc).__name__}: {exc}"],
        "manual_takeover": [{"reason": "EXTRACTION_FAILED", "action": "Inspect the input and tool diagnostics; OCR or manual transcription may be necessary."}],
    })


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="PDF or existing pdftotext -bbox-layout XHTML")
    parser.add_argument("--outdir", required=True, help="Directory for ledger, sheet, and intake report")
    parser.add_argument("--work", required=True, help="Designated work directory for PDF conversion output")
    parser.add_argument("--tool", default="pdftotext", help="Installed pdftotext executable or command name")
    parser.add_argument("--low-text-chars", type=int, default=40)
    parser.add_argument("--low-text-words", type=int, default=8)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return extract(args)
    except Exception as exc:  # Honest machine-readable failure plus inspectable artifacts.
        failure_outputs(args, exc)
        print(f"extract_layout: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
