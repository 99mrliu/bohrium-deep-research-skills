#!/usr/bin/env python3
"""Bind an Agent OCR/render transcript to one declared source without rewriting it.

The original source SHA256 and failed extraction record are retained. Form-feed
characters in the UTF-8 transcript delimit physical PDF pages; blank lines delimit
quotable blocks. This tool performs no OCR and infers no scientific content.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

from prepare_sources import dump_json, paragraph_record, split_blocks


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path.name}")
    return value


def recover(corpus: dict[str, Any], source_id: str, transcript: str, note: str) -> dict[str, Any]:
    documents = corpus.get("documents")
    if not isinstance(documents, list):
        raise ValueError("prepared-sources.json has no documents list")
    matches = [doc for doc in documents if isinstance(doc, dict) and doc.get("source_document_id") == source_id]
    if len(matches) != 1:
        raise ValueError("source_id must match exactly one declared document")
    document = matches[0]
    if document.get("status") == "extracted" and "recovery" not in document:
        raise ValueError("Refusing to replace a successful direct extraction")
    if not transcript.strip():
        raise ValueError("Recovery transcript has no non-empty text")

    pages = transcript.replace("\r\n", "\n").replace("\r", "\n").split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    paragraphs: list[dict[str, Any]] = []
    file_hash = document.get("sha256")
    if not isinstance(file_hash, str) or len(file_hash) != 64:
        raise ValueError("Declared source lacks its original SHA256")
    for page_number, page_text in enumerate(pages, start=1):
        for block_number, block in enumerate(split_blocks(page_text), start=1):
            paragraphs.append(
                paragraph_record(
                    source_id,
                    file_hash,
                    f"p{page_number:04d}-r",
                    block_number,
                    block,
                    page_number,
                )
            )
    if not paragraphs:
        raise ValueError("Recovery transcript produced no quotable blocks")

    if "recovery" not in document:
        document["initial_extraction"] = document.get("extraction", {"status": "failed"})
        document["initial_errors"] = document.get("errors", [])
    document["paragraphs"] = paragraphs
    document["status"] = "extracted"
    document["errors"] = []
    document["extraction"] = {
        "tool": "agent-ocr-or-render-transcript",
        "status": "recovered",
        "page_count": len(pages),
        "paragraph_count": len(paragraphs),
    }
    document["recovery"] = {
        "method": "agent_ocr_or_render_transcription",
        "transcript_sha256": hashlib.sha256(transcript.encode("utf-8")).hexdigest(),
        "note": note,
        "requires_original_page_check": True,
    }

    errors = [
        str(item)
        for item in corpus.get("errors", [])
        if str(item) != "one_or_more_documents_failed_extraction"
    ]
    if any(not isinstance(doc, dict) or doc.get("status") != "extracted" for doc in documents):
        errors.append("one_or_more_documents_failed_extraction")
    corpus["errors"] = list(dict.fromkeys(errors))
    corpus["status"] = "success" if not corpus["errors"] else "partial"
    records = [
        item for item in corpus.get("recovery_records", [])
        if not isinstance(item, dict) or item.get("source_document_id") != source_id
    ]
    records.append({
        "source_document_id": source_id,
        "transcript_sha256": document["recovery"]["transcript_sha256"],
        "paragraph_count": len(paragraphs),
    })
    corpus["recovery_records"] = records
    return corpus


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path, help="Existing prepared-sources.json")
    parser.add_argument("--source-id", required=True, help="Exact declared source_document_id")
    parser.add_argument("--transcript", required=True, type=Path, help="Agent-created UTF-8 OCR/render transcript")
    parser.add_argument("--output", required=True, type=Path, help="Recovered manifest, normally /app/work/prepared-sources.json")
    parser.add_argument(
        "--note",
        default="Agent OCR/render transcript; compare quotations with the original rendered pages.",
        help="Recovery provenance note",
    )
    args = parser.parse_args()
    try:
        corpus = load_object(args.corpus)
        transcript = args.transcript.read_text(encoding="utf-8")
        recovered = recover(corpus, args.source_id, transcript, args.note)
        dump_json(args.output, recovered)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: recovery_failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    count = sum(
        len(doc.get("paragraphs", []))
        for doc in recovered["documents"]
        if isinstance(doc, dict) and doc.get("source_document_id") == args.source_id
    )
    print(f"recovery status={recovered['status']} source={args.source_id} paragraphs={count} output={args.output}")
    return 0 if recovered["status"] == "success" else 2


if __name__ == "__main__":
    raise SystemExit(main())
