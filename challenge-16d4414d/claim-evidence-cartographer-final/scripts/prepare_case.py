#!/usr/bin/env python3
"""Extract sources, make stable sentence blocks/chunks, and save partial output."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from cec_common import (
    CROSS_CHECKS, FACETS, minimal_result, norm_text, read_json, utc_now,
    normalize_contract, write_json, write_text,
)

TEXT_SUFFIXES = {".md", ".txt", ".tex", ".json", ".csv", ".html", ".htm"}
KNOWN_SUFFIXES = TEXT_SUFFIXES | {".pdf", ".doc", ".docx", ".rtf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MAX_BLOCK_CHARS = 1800
MAX_CHUNK_CHARS = 6000
ABBREVIATIONS = {"e.g", "i.e", "et al", "fig", "eq", "dr", "prof", "approx"}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--chunk-chars", type=int, default=MAX_CHUNK_CHARS)
    parser.add_argument("--generated-at", help="optional ISO-8601 timestamp with timezone for deterministic reruns")
    return parser.parse_args()


def load_case(input_dir, uncertainty):
    path = input_dir / "case.json"
    if not path.is_file():
        uncertainty.append("case.json is missing; case_id and output contract use fallbacks")
        return {}, "unknown_case", []
    try:
        raw_case = read_json(path)
        if isinstance(raw_case, dict) and isinstance(raw_case.get("case"), dict):
            case = raw_case["case"]
        elif isinstance(raw_case, dict):
            case = raw_case
        elif isinstance(raw_case, list) and raw_case and isinstance(raw_case[0], dict):
            case = raw_case[0]
        else:
            raise ValueError("case.json root must be an object, a case wrapper, or a non-empty object list")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        uncertainty.append("case.json could not be parsed: %s" % exc)
        return {}, "unknown_case", []
    case_id = case.get("case_id", case.get("id", "unknown_case"))
    if isinstance(case_id, bool) or not isinstance(case_id, (str, int)) or not str(case_id).strip():
        case_id = "unknown_case"
        uncertainty.append("case_id missing or invalid; unknown_case used")
    fields, notes = normalize_contract(case.get("output_contract"))
    uncertainty.extend(notes)
    return case, case_id, fields


def partial_report(case_id, uncertainty, sources=None, note="Initialization only; no review completed."):
    lines = [
        "# Partial claim–evidence review", "",
        "- case_id: `%s`" % case_id,
        "- status: **partial**",
        "- limits: " + note, "",
        "## Uncertainty / uncompleted work", "",
    ]
    lines.extend("- %s" % item for item in (uncertainty or ["Review not yet run."]))
    if sources:
        lines.extend(["", "## Source extraction inventory", "", "| source | status | detail |", "|---|---|---|"])
        for source in sources:
            lines.append("| %s | %s | %s |" % (
                source.get("source_id", "?"), source.get("extraction_status", "?"),
                str(source.get("detail", "")).replace("|", "\\|")))
    lines.extend(["", "No finding is asserted by this partial report.", ""])
    return "\n".join(lines)


def save_partial(out_dir, case_id, fields, uncertainty, change_log, sources=None, note=None, generated_at=None):
    report_path = out_dir / "review_report.md"
    text = partial_report(case_id, uncertainty, sources, note or "Source preparation is incomplete or awaiting agent review.")
    write_text(report_path, text)
    result = minimal_result(case_id, fields, report_path, uncertainty, change_log, generated_at=generated_at)
    result["review_report"] = text
    result["review_report_path"] = str(report_path)
    result["sources"] = sources or []
    write_json(out_dir / "result.json", result)


def discover_sources(input_dir, uncertainty):
    if not input_dir.is_dir():
        uncertainty.append("input directory does not exist: %s" % input_dir)
        return []
    paths = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        if path.name == "case.json" and path.parent == input_dir:
            continue
        if path.name == "task.md" and path.parent == input_dir:
            continue
        if any(part.startswith(".") for part in path.relative_to(input_dir).parts):
            continue
        paths.append(path)
    if not paths:
        uncertainty.append("no paper or research material files found under input directory")
    return paths


def canonical_section(raw):
    text = norm_text(raw).strip("#:：. ")
    text = re.sub(r"^\d+(?:\.\d+)*\s*", "", text)
    text = re.sub(r"^\\(?:sub)*section\*?\{([^}]*)\}.*$", r"\1", text)
    low = text.lower()
    aliases = [
        (("abstract", "摘要"), "abstract"),
        (("introduction", "background", "引言", "介绍", "背景"), "introduction"),
        (("method", "methods", "materials and methods", "方法", "材料"), "methods"),
        (("result", "results", "结果"), "results"),
        (("discussion", "discussions", "讨论"), "discussion"),
        (("limitation", "limitations", "局限"), "limitations"),
        (("conclusion", "conclusions", "结论"), "conclusion"),
        (("reference", "references", "bibliography", "参考文献"), "references"),
        (("supplement", "appendix", "附录", "补充"), "supplement"),
    ]
    for needles, name in aliases:
        if any(low == needle or low.startswith(needle + " ") for needle in needles):
            return name
    return text[:120] if text else "front_matter"


def heading_section(line):
    stripped = line.strip()
    if not stripped or len(stripped) > 180:
        return None
    if re.match(r"^#{1,6}\s+\S", stripped):
        return canonical_section(stripped)
    if re.match(r"^\\(?:sub)*section\*?\{[^}]+\}", stripped):
        return canonical_section(stripped)
    plain = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", stripped).strip()
    known = {
        "abstract", "introduction", "background", "methods", "method",
        "materials and methods", "results", "discussion", "limitations",
        "conclusion", "conclusions", "references", "appendix", "摘要",
        "引言", "方法", "结果", "讨论", "局限性", "结论", "参考文献",
    }
    if plain.lower().rstrip(":：") in known or plain.rstrip(":：") in known:
        return canonical_section(plain)
    return None


def sentence_pieces(text):
    """Conservative segmentation; original non-boundary characters are retained."""
    text = text.strip()
    if not text:
        return []
    pieces, start, index = [], 0, 0
    closers = "\"'”’)]}》"
    while index < len(text):
        char = text[index]
        if char not in ".!?。！？":
            index += 1
            continue
        if char == "." and index + 1 < len(text) and text[index + 1].isdigit():
            index += 1
            continue
        end = index + 1
        while end < len(text) and text[end] in closers:
            end += 1
        prefix = norm_text(text[start:index]).lower()
        last_word = re.split(r"\s+", prefix)[-1] if prefix else ""
        if char == "." and last_word.rstrip(".") in ABBREVIATIONS:
            index += 1
            continue
        if end < len(text) and text[end].isspace() and text[end:].strip():
            pieces.append(text[start:end].strip())
            start = end
            while start < len(text) and text[start].isspace():
                start += 1
            index = start
        else:
            index = end
    if text[start:].strip():
        pieces.append(text[start:].strip())
    return pieces


def hard_split(text, limit=MAX_BLOCK_CHARS):
    if len(text) <= limit:
        return [text]
    result = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        result.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        result.append(remaining)
    return result


def text_to_blocks(text, source_id, page=None, initial_section="front_matter"):
    blocks = []
    section = initial_section
    paragraph_lines = []

    def flush():
        nonlocal paragraph_lines, blocks
        paragraph = " ".join(line.strip() for line in paragraph_lines).strip()
        paragraph_lines = []
        if not paragraph:
            return
        for sentence in sentence_pieces(paragraph):
            for piece in hard_split(sentence):
                blocks.append({
                    "block_id": "%s-B%05d" % (source_id, len(blocks) + 1),
                    "source_id": source_id, "page": page, "section": section,
                    "text": piece, "char_count": len(piece),
                })

    for line in text.splitlines():
        heading = heading_section(line)
        if heading is not None:
            flush()
            section = heading
            blocks.append({
                "block_id": "%s-B%05d" % (source_id, len(blocks) + 1),
                "source_id": source_id, "page": page, "section": section,
                "text": line.strip(), "char_count": len(line.strip()), "kind": "heading",
            })
        elif not line.strip():
            flush()
        else:
            paragraph_lines.append(line)
    flush()
    return blocks


def pdf_pages(path):
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("pdftotext is not installed or not on PATH")
    completed = subprocess.run(
        [executable, "-layout", "-enc", "UTF-8", str(path), "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90, check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError("pdftotext exit %d: %s" % (completed.returncode, detail))
    text = completed.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    # pdftotext normally terminates the final page with a form feed; do not
    # misregister the artificial trailing empty string as an extra blank page.
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


def make_chunks(source_id, blocks, chunk_dir, max_chars):
    chunks = []
    current, size = [], 0
    for block in blocks:
        rendered = "[block_id=%s | source=%s | page=%s | section=%s]\n%s\n" % (
            block["block_id"], source_id, block.get("page"), block.get("section"), block["text"])
        if current and size + len(rendered) > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append((block["block_id"], rendered))
        size += len(rendered)
    if current:
        chunks.append(current)
    records = []
    for number, chunk in enumerate(chunks, 1):
        chunk_id = "%s-C%03d" % (source_id, number)
        filename = "%s.txt" % chunk_id
        body = "CHUNK %s. Copy quotes only from block text, not metadata headers.\n\n" % chunk_id
        body += "\n".join(item[1] for item in chunk)
        write_text(chunk_dir / filename, body)
        records.append({
            "chunk_id": chunk_id, "path": str(chunk_dir / filename),
            "block_ids": [item[0] for item in chunk], "char_count": len(body),
        })
    return records


def coverage_template(sources, chunks):
    return {
        "schema_version": "1.0",
        "instructions": "Agent transcribes and updates this coverage in review_meta.json; unread means not reviewed.",
        "sources": [
            {"source_id": s["source_id"], "extraction_status": s["extraction_status"],
             "block_count": s.get("block_count", 0), "detail": s.get("detail", "")}
            for s in sources
        ],
        "chunks": [
            {"chunk_id": c["chunk_id"], "status": "unread", "blocks_reviewed": [], "notes": ""}
            for c in chunks
        ],
        "sections": [
            {"section": name, "status": "not_checked", "block_ids": [], "notes": ""}
            for name in ["abstract", "introduction", "methods", "results", "discussion", "limitations", "conclusion", "references"]
        ],
        "facets": {
            facet: {"status": "not_checked", "block_ids": [], "notes": ""}
            for facet in FACETS
        },
        "cross_section": {
            name: {"status": "not_checked", "block_ids": [], "notes": ""}
            for name in CROSS_CHECKS
        },
    }


def main():
    args = parse_args()
    generated_at = utc_now(args.generated_at)
    input_dir, work_dir, out_dir = Path(args.input_dir), Path(args.work_dir), Path(args.out_dir)
    chunk_dir = work_dir / "chunks"
    work_dir.mkdir(parents=True, exist_ok=True)
    chunk_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    uncertainty, change_log = [], ["initialized honest partial result before extraction"]
    case, case_id, fields = load_case(input_dir, uncertainty)
    save_partial(out_dir, case_id, fields, uncertainty, change_log, generated_at=generated_at)
    sources, all_blocks, all_chunks = [], [], []
    paths = discover_sources(input_dir, uncertainty)
    for index, path in enumerate(paths, 1):
        source_id = "S%03d" % index
        relative = str(path.relative_to(input_dir))
        record = {
            "source_id": source_id, "path": str(path), "relative_path": relative,
            "suffix": path.suffix.lower(), "extraction_status": "pending", "detail": "",
            "block_count": 0, "chunk_ids": [],
        }
        try:
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                pages = pdf_pages(path)
                source_blocks = []
                empty_pages = []
                current_section = "front_matter"
                for page_number, page_text in enumerate(pages, 1):
                    page_blocks = text_to_blocks(page_text, source_id, page_number, current_section)
                    if not norm_text(page_text):
                        empty_pages.append(page_number)
                    for block in page_blocks:
                        block["block_id"] = "%s-B%05d" % (source_id, len(source_blocks) + 1)
                    source_blocks.extend(page_blocks)
                    if page_blocks:
                        current_section = page_blocks[-1]["section"]
                record["page_count"] = len(pages)
                if empty_pages:
                    record["empty_pages"] = empty_pages
                if not source_blocks:
                    record["extraction_status"] = "no_text"
                    record["detail"] = "PDF yielded no text; scanned/image PDF requires OCR or visual review"
                    uncertainty.append("%s: PDF extraction returned no text" % relative)
                else:
                    record["extraction_status"] = "extracted_with_gaps" if empty_pages else "extracted"
                    record["detail"] = "pdftotext -layout; empty pages registered" if empty_pages else "pdftotext -layout"
                    if empty_pages:
                        uncertainty.append("%s: pages without extracted text: %s" % (relative, empty_pages))
            elif suffix in TEXT_SUFFIXES:
                text = path.read_text(encoding="utf-8", errors="replace")
                source_blocks = text_to_blocks(text, source_id)
                record["extraction_status"] = "extracted" if source_blocks else "empty_text"
                record["detail"] = "UTF-8 read with replacement for invalid bytes"
                if not source_blocks:
                    uncertainty.append("%s: no reviewable text extracted" % relative)
            else:
                source_blocks = []
                record["extraction_status"] = "not_extracted"
                record["detail"] = "unsupported by this standard-library/pdftotext workflow; external extraction or visual review required"
                uncertainty.append("%s: %s" % (relative, record["detail"]))
            if source_blocks:
                chunks = make_chunks(source_id, source_blocks, chunk_dir, max(1000, args.chunk_chars))
                record["block_count"] = len(source_blocks)
                record["chunk_ids"] = [chunk["chunk_id"] for chunk in chunks]
                record["sections"] = sorted(set(block["section"] for block in source_blocks))
                all_blocks.extend(source_blocks)
                all_chunks.extend(chunks)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            record["extraction_status"] = "extract_error"
            record["detail"] = str(exc)
            uncertainty.append("%s: extraction failed: %s" % (relative, exc))
        sources.append(record)
        # Keep a useful partial even if a later source fails unexpectedly.
        save_partial(out_dir, case_id, fields, uncertainty, change_log, sources, generated_at=generated_at)
    manifest = {
        "schema_version": "1.0", "case_id": case_id,
        "synthetic": bool(case.get("synthetic", False)),
        "input_dir": str(input_dir), "task_path": str(input_dir / "task.md"),
        "output_contract_fields": fields, "output_contract_raw": case.get("output_contract"),
        "sources": sources, "chunks": all_chunks, "block_count": len(all_blocks),
        "created_at": generated_at, "uncertainty": uncertainty,
    }
    write_json(work_dir / "source_manifest.json", manifest)
    write_json(work_dir / "blocks.json", {"schema_version": "1.0", "blocks": all_blocks})
    write_json(work_dir / "coverage_template.json", coverage_template(sources, all_chunks))
    change_log.append("prepared %d sources, %d blocks, %d chunks; agent review still required" % (len(sources), len(all_blocks), len(all_chunks)))
    save_partial(out_dir, case_id, fields, uncertainty, change_log, sources, generated_at=generated_at)
    print("Prepared %d blocks in %d chunks. Partial result: %s" % (len(all_blocks), len(all_chunks), out_dir / "result.json"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("prepare_case.py fatal error: %s" % exc, file=sys.stderr)
        sys.exit(2)
