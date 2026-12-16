#!/usr/bin/env python3
"""Bind declared document identities to immutable, auditable paragraph anchors.

Standard library only. PDF text extraction is delegated to the preinstalled
pdftotext executable; no answer-layer or semantic extraction is performed here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

sys.dont_write_bytecode = True

SCHEMA_VERSION = "evidence-integrity-sources-v1"
CONTROL_FILES = {
    "case.json",
    "task.md",
    "comparison-workorder.json",
    "resources.yaml",
    "environment/resources.yaml",
}
PATH_KEYS = (
    "path",
    "file",
    "file_path",
    "filename",
    "relative_path",
    "source_path",
    "document_path",
)
SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md", ".markdown"}
BLANK_BLOCK_RE = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def walk_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_objects(child)


def declarations_from_json(value: Any, origin: str) -> list[dict[str, str]]:
    """Collect only explicit ID/path pairs; never infer identity from a filename."""
    found: list[dict[str, str]] = []
    for obj in walk_objects(value):
        source_id = obj.get("source_document_id")
        if not isinstance(source_id, str) or not source_id:
            continue
        for key in PATH_KEYS:
            declared_path = obj.get(key)
            if isinstance(declared_path, str) and declared_path.strip():
                found.append(
                    {
                        "source_document_id": source_id,
                        "declared_path": declared_path.strip(),
                        "declaration_origin": origin,
                    }
                )
                break
    return found


def resolve_declaration(input_dir: Path, declared_path: str) -> Path | None:
    """Resolve a declaration without basename guessing or escaping input_dir."""
    candidate = Path(declared_path)
    if candidate.is_absolute():
        try:
            candidate.resolve().relative_to(input_dir.resolve())
        except (OSError, ValueError):
            return None
        return candidate
    normalized = PurePosixPath(declared_path.replace("\\", "/"))
    parts = list(normalized.parts)
    if parts and parts[0] == input_dir.name:
        parts = parts[1:]
    if not parts or ".." in parts:
        return None
    return input_dir.joinpath(*parts)


def relative_name(path: Path, input_dir: Path) -> str:
    try:
        return path.resolve().relative_to(input_dir.resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()


def stable_paragraph_id(
    source_id: str, prefix: str, ordinal: int, text: str, file_hash: str
) -> str:
    payload = "\0".join([source_id, file_hash, prefix, str(ordinal), text])
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}{ordinal:04d}-{digest}"


def paragraph_record(
    source_id: str,
    file_hash: str,
    prefix: str,
    ordinal: int,
    text: str,
    page: int | None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "paragraph_id": stable_paragraph_id(
            source_id, prefix, ordinal, text, file_hash
        ),
        "text": text,
    }
    if page is not None:
        record["page"] = page
    return record


def split_blocks(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return [block.strip() for block in BLANK_BLOCK_RE.split(normalized) if block.strip()]


def extract_pdf(path: Path, source_id: str, file_hash: str) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    errors: list[str] = []
    try:
        completed = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=120,
        )
    except FileNotFoundError:
        return [], {"tool": "pdftotext -layout", "status": "failed"}, [
            "pdftotext_not_found: install/provide the platform PDF text tool"
        ]
    except subprocess.TimeoutExpired:
        return [], {"tool": "pdftotext -layout", "status": "failed"}, [
            "pdftotext_timeout: extraction exceeded 120 seconds"
        ]
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        stderr = stderr.replace(str(path), path.name)
        return [], {"tool": "pdftotext -layout", "status": "failed"}, [
            f"pdftotext_failed: exit {completed.returncode}: {stderr}"
        ]
    try:
        extracted = completed.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], {"tool": "pdftotext -layout", "status": "failed"}, [
            f"pdf_text_not_utf8: {exc}"
        ]
    pages = extracted.replace("\r\n", "\n").replace("\r", "\n").split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    paragraphs: list[dict[str, Any]] = []
    empty_pages: list[int] = []
    for page_number, page_text in enumerate(pages, start=1):
        blocks = split_blocks(page_text)
        if not blocks:
            empty_pages.append(page_number)
        for block_number, block in enumerate(blocks, start=1):
            paragraphs.append(
                paragraph_record(
                    source_id,
                    file_hash,
                    f"p{page_number:04d}-b",
                    block_number,
                    block,
                    page_number,
                )
            )
    if not paragraphs:
        errors.append("pdf_no_text_blocks: possible scanned/image-only PDF; OCR or manual transcription required")
    extraction = {
        "tool": "pdftotext -layout",
        "status": "failed" if not paragraphs else "extracted",
        "page_count": len(pages),
        "empty_pages": empty_pages,
        "paragraph_count": len(paragraphs),
    }
    return paragraphs, extraction, errors


def extract_text(path: Path, source_id: str, file_hash: str) -> tuple[list[dict[str, Any]], dict[str, Any], list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [], {"tool": "utf8-blank-line-blocks", "status": "failed"}, [
            f"text_not_utf8: {exc}"
        ]
    blocks = split_blocks(text)
    paragraphs = [
        paragraph_record(source_id, file_hash, "a", number, block, None)
        for number, block in enumerate(blocks, start=1)
    ]
    errors = [] if paragraphs else ["text_no_paragraphs: document has no non-empty blocks"]
    extraction = {
        "tool": "utf8-blank-line-blocks",
        "status": "failed" if not paragraphs else "extracted",
        "paragraph_count": len(paragraphs),
    }
    return paragraphs, extraction, errors


def prepare(input_dir: Path, work_dir: Path) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    workorder_path = input_dir / "comparison-workorder.json"
    case_path = input_dir / "case.json"
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "partial",
        "documents": [],
        "unbound_files": [],
        "missing_declared_files": [],
        "unsupported_files": [],
        "errors": [],
    }
    declarations: list[dict[str, str]] = []
    for path, origin, required in (
        (workorder_path, "comparison-workorder.json", True),
        (case_path, "case.json", False),
    ):
        if not path.is_file():
            if required:
                manifest["errors"].append(f"missing_input: {origin}")
            continue
        try:
            declarations.extend(declarations_from_json(load_json(path), origin))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            manifest["errors"].append(f"declaration_read_failed: {origin}: {exc}")

    discovered: list[Path] = []
    if input_dir.is_dir():
        for path in sorted(input_dir.rglob("*"), key=lambda item: item.as_posix()):
            if not path.is_file():
                continue
            rel = relative_name(path, input_dir)
            if rel in CONTROL_FILES:
                continue
            discovered.append(path)
    else:
        manifest["errors"].append("input_directory_not_found")

    by_path: dict[str, list[dict[str, str]]] = {}
    for declaration in declarations:
        resolved = resolve_declaration(input_dir, declaration["declared_path"])
        if resolved is None:
            manifest["errors"].append(
                "unsafe_or_unresolvable_declaration: "
                + declaration["source_document_id"]
                + ": "
                + declaration["declared_path"]
            )
            continue
        key = relative_name(resolved, input_dir)
        by_path.setdefault(key, []).append(declaration)

    bound_paths: set[str] = set()
    used_ids: dict[str, str] = {}
    for rel, entries in sorted(by_path.items()):
        unique_pairs = {
            (entry["source_document_id"], entry["declared_path"]) for entry in entries
        }
        source_ids = {entry["source_document_id"] for entry in entries}
        if len(source_ids) != 1:
            manifest["errors"].append(f"conflicting_ids_for_path: {rel}: {sorted(source_ids)}")
            continue
        source_id = next(iter(source_ids))
        if source_id in used_ids and used_ids[source_id] != rel:
            manifest["errors"].append(
                f"source_document_id_reused: {source_id}: {used_ids[source_id]} and {rel}"
            )
            continue
        used_ids[source_id] = rel
        path = input_dir.joinpath(*PurePosixPath(rel).parts)
        if not path.is_file():
            manifest["missing_declared_files"].append(
                {"source_document_id": source_id, "source_path": rel}
            )
            continue
        if path.is_symlink():
            manifest["errors"].append(f"symlink_source_rejected: {rel}")
            continue
        bound_paths.add(rel)
        suffix = path.suffix.lower()
        document: dict[str, Any] = {
            "source_document_id": source_id,
            "source_path": rel,
            "declared_paths": sorted({pair[1] for pair in unique_pairs}),
            "media_type": suffix.lstrip("."),
            "sha256": "",
            "status": "failed",
            "paragraphs": [],
            "errors": [],
        }
        try:
            file_hash = sha256_file(path)
            document["sha256"] = file_hash
            if suffix == ".pdf":
                paragraphs, extraction, errors = extract_pdf(path, source_id, file_hash)
            elif suffix in {".txt", ".md", ".markdown"}:
                paragraphs, extraction, errors = extract_text(path, source_id, file_hash)
            else:
                paragraphs, extraction, errors = [], {"status": "failed"}, [
                    f"unsupported_declared_file_type: {suffix or '<none>'}"
                ]
            document["paragraphs"] = paragraphs
            document["extraction"] = extraction
            document["errors"] = errors
            document["status"] = "extracted" if not errors else "failed"
        except OSError as exc:
            document["errors"] = [f"source_read_failed: {exc}"]
            document["extraction"] = {"status": "failed"}
        manifest["documents"].append(document)

    discovered_by_rel = {relative_name(path, input_dir): path for path in discovered}
    for rel, path in sorted(discovered_by_rel.items()):
        if rel in by_path:
            continue
        item = {"source_path": rel, "reason": "no exact source_document_id declaration"}
        manifest["unbound_files"].append(item)
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            manifest["unsupported_files"].append(item)

    if manifest["unbound_files"]:
        manifest["errors"].append(
            "unbound_files_present: every non-control input file needs an explicit declaration"
        )
    if manifest["missing_declared_files"]:
        manifest["errors"].append("declared_files_missing")
    if any(doc["status"] != "extracted" for doc in manifest["documents"]):
        manifest["errors"].append("one_or_more_documents_failed_extraction")
    if not manifest["documents"]:
        manifest["errors"].append("no_bound_source_documents")
    if not manifest["errors"]:
        manifest["status"] = "success"
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    try:
        manifest = prepare(args.input_dir, args.work_dir)
    except Exception as exc:  # Always leave a machine-readable handoff artifact.
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "status": "partial",
            "documents": [],
            "unbound_files": [],
            "missing_declared_files": [],
            "unsupported_files": [],
            "errors": [f"prepare_unhandled_error: {type(exc).__name__}: {exc}"],
        }
    corpus_path = args.work_dir / "prepared-sources.json"
    report_path = args.work_dir / "prepare-report.json"
    dump_json(corpus_path, manifest)
    dump_json(
        report_path,
        {
            "schema_version": SCHEMA_VERSION,
            "status": manifest["status"],
            "document_count": len(manifest["documents"]),
            "extracted_document_count": sum(
                doc["status"] == "extracted" for doc in manifest["documents"]
            ),
            "paragraph_count": sum(
                len(doc["paragraphs"]) for doc in manifest["documents"]
            ),
            "unbound_file_count": len(manifest["unbound_files"]),
            "errors": manifest["errors"],
            "corpus": "prepared-sources.json",
        },
    )
    print(f"prepare status={manifest['status']} corpus={corpus_path}")
    for error in manifest["errors"]:
        print(f"ERROR: {error}", file=sys.stderr)
    return 0 if manifest["status"] == "success" else 2


if __name__ == "__main__":
    raise SystemExit(main())
