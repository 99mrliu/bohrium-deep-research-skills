#!/usr/bin/env python3
"""Split and safely merge layout-ledger translation JSON arrays (stdlib only).

Only translation, status, rationale, notes, and sentence_alignment may change in batch files. Merge
uses the original complete sheet as the immutable reference and refuses missing,
duplicated, unknown, reordered, or provenance-tampered units.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

SCHEMA_VERSION = "2.1"
MUTABLE_FIELDS = {"translation", "status", "rationale", "notes", "sentence_alignment"}


class BatchError(ValueError):
    """A batch or manifest violates the merge contract."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_array(path: Path, label: str) -> List[Dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise BatchError("INVALID_JSON", f"{label}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise BatchError("NOT_OBJECT_ARRAY", f"{label} must be a standard JSON array of objects")
    return value


def read_manifest(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise BatchError("INVALID_MANIFEST", f"{type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict) or value.get("schema_version") != SCHEMA_VERSION:
        raise BatchError("INVALID_MANIFEST", "Manifest must be an object with schema_version 2.1")
    if value.get("kind") != "layout-ledger-batch-manifest" or not isinstance(value.get("batches"), list):
        raise BatchError("INVALID_MANIFEST", "Manifest kind or batches array is invalid")
    return value


def require_unit_ids(rows: List[Dict[str, Any]], label: str) -> List[str]:
    unit_ids: List[str] = []
    for index, row in enumerate(rows, start=1):
        unit_id = row.get("unit_id")
        if not isinstance(unit_id, str) or not unit_id:
            raise BatchError("INVALID_UNIT_ID", f"{label} array entry {index} has no non-empty string unit_id")
        unit_ids.append(unit_id)
    return unit_ids


def split_sheet(sheet_path: Path, outdir: Path, batch_size: int) -> Dict[str, Any]:
    if batch_size <= 0:
        raise BatchError("INVALID_BATCH_SIZE", "--batch-size must be a positive integer")
    rows = read_array(sheet_path, "Original sheet")
    unit_ids = require_unit_ids(rows, "Original sheet")
    if len(set(unit_ids)) != len(unit_ids):
        raise BatchError("DUPLICATE_ORIGINAL_UNIT", "Original sheet already contains duplicate unit_id values")
    outdir.mkdir(parents=True, exist_ok=True)
    planned_paths = [outdir / "manifest.json"] + [
        outdir / f"batch_{index:03d}.json" for index in range(1, (len(rows) + batch_size - 1) // batch_size + 1)
    ]
    if sheet_path.resolve() in {path.resolve() for path in planned_paths}:
        raise BatchError("UNSAFE_OUTPUT", "Refusing to overwrite the original sheet with a batch or manifest")

    batches = []
    for start in range(0, len(rows), batch_size):
        number = start // batch_size + 1
        batch_rows = copy.deepcopy(rows[start:start + batch_size])
        filename = f"batch_{number:03d}.json"
        path = outdir / filename
        write_json(path, batch_rows)
        batches.append({
            "batch_index": number,
            "path": filename,
            "start_index": start,
            "end_index": start + len(batch_rows),
            "record_count": len(batch_rows),
            "unit_ids": unit_ids[start:start + batch_size],
            "initial_batch_sha256": file_sha256(path),
        })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "layout-ledger-batch-manifest",
        "synthetic_agnostic": True,
        "original_sheet_name": sheet_path.name,
        "original_sheet_sha256": file_sha256(sheet_path),
        "record_count": len(rows),
        "batch_size": batch_size,
        "batch_count": len(batches),
        "mutable_fields": sorted(MUTABLE_FIELDS),
        "batches": batches,
        "merge_policy": "Merge against the original sheet; unit identity, order, and every non-mutable field must remain unchanged.",
    }
    write_json(outdir / "manifest.json", manifest)
    return manifest


def safe_batch_path(manifest_path: Path, relative: Any) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise BatchError("INVALID_MANIFEST", "Every batch path must be a non-empty relative string")
    root = manifest_path.parent.resolve()
    path = (manifest_path.parent / relative).resolve()
    if path.parent != root or path.suffix != ".json":
        raise BatchError("INVALID_MANIFEST", "Batch paths must name a .json file directly inside the manifest directory")
    return path


def merge_sheet(original_path: Path, manifest_path: Path, output_path: Path) -> Dict[str, Any]:
    original_bytes = original_path.read_bytes()
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    original = read_array(original_path, "Original sheet")
    original_ids = require_unit_ids(original, "Original sheet")
    if len(set(original_ids)) != len(original_ids):
        raise BatchError("DUPLICATE_ORIGINAL_UNIT", "Original sheet contains duplicate unit_id values")
    manifest = read_manifest(manifest_path)
    if output_path.resolve() in {original_path.resolve(), manifest_path.resolve()}:
        raise BatchError("UNSAFE_OUTPUT", "Merge output must not overwrite the original sheet or manifest")
    if manifest.get("original_sheet_sha256") != original_hash:
        raise BatchError("ORIGINAL_SHEET_CHANGED", "Original sheet hash differs from the split manifest")
    if manifest.get("record_count") != len(original) or manifest.get("batch_count") != len(manifest["batches"]):
        raise BatchError("INVALID_MANIFEST", "Manifest counts do not match the original sheet or batch list")

    merged: List[Dict[str, Any]] = []
    batch_paths = set()
    expected_position = 0
    for expected_batch_index, descriptor in enumerate(manifest["batches"], start=1):
        if not isinstance(descriptor, dict) or descriptor.get("batch_index") != expected_batch_index:
            raise BatchError("INVALID_MANIFEST", "Batch descriptors are missing, malformed, or out of order")
        path = safe_batch_path(manifest_path, descriptor.get("path"))
        if path in batch_paths:
            raise BatchError("DUPLICATE_BATCH_PATH", f"Batch path is listed more than once: {path.name}")
        batch_paths.add(path)
        if output_path.resolve() in {path, original_path.resolve(), manifest_path.resolve()}:
            raise BatchError("UNSAFE_OUTPUT", "Merge output must not overwrite the original sheet, manifest, or a batch")
        rows = read_array(path, f"Batch {expected_batch_index}")
        ids = require_unit_ids(rows, f"Batch {expected_batch_index}")
        expected_count = descriptor.get("record_count")
        if descriptor.get("start_index") != expected_position or descriptor.get("end_index") != expected_position + len(rows):
            raise BatchError("BATCH_ORDER_OR_MISSING", f"Batch {expected_batch_index} offsets do not form the original sequence")
        if expected_count != len(rows) or descriptor.get("unit_ids") != ids:
            raise BatchError(
                "BATCH_UNIT_SEQUENCE_MISMATCH",
                f"Batch {expected_batch_index} has missing, duplicate, unknown, or reordered units",
            )
        for local_index, (unit_id, row) in enumerate(zip(ids, rows)):
            if expected_position >= len(original):
                raise BatchError("UNKNOWN_OR_EXTRA_UNIT", f"Unexpected unit {unit_id} beyond the original sheet")
            reference = original[expected_position]
            if unit_id != original_ids[expected_position]:
                raise BatchError(
                    "GLOBAL_UNIT_SEQUENCE_MISMATCH",
                    f"At global index {expected_position}, expected {original_ids[expected_position]!r}, got {unit_id!r}",
                )
            if set(row) != set(reference):
                raise BatchError("FIELD_SET_CHANGED", f"Unit {unit_id} added or removed fields; only mutable field values may change")
                # The immutable comparison below includes source and its hash.
            changed = sorted(field for field in row if row[field] != reference[field])
            forbidden = [field for field in changed if field not in MUTABLE_FIELDS]
            if forbidden:
                raise BatchError(
                    "IMMUTABLE_FIELD_TAMPERING",
                    f"Unit {unit_id} changed forbidden fields {forbidden}; restore source/provenance exactly",
                )
            merged.append(copy.deepcopy(row))
            expected_position += 1

    if expected_position != len(original) or len(merged) != len(original):
        raise BatchError("MISSING_UNITS", f"Merged {len(merged)} units but the original sheet has {len(original)}")
    if [row["unit_id"] for row in merged] != original_ids:
        raise BatchError("GLOBAL_UNIT_SEQUENCE_MISMATCH", "Merged unit sequence differs from the original sheet")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if merged == original:
        # Exact passthrough makes an unedited split/merge roundtrip byte-stable
        # even when the caller's original JSON formatting was non-canonical.
        output_path.write_bytes(original_bytes)
        output_hash = original_hash
    else:
        write_json(output_path, merged)
        output_hash = file_sha256(output_path)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "complete",
        "record_count": len(merged),
        "batch_count": len(manifest["batches"]),
        "changed_from_original": merged != original,
        "byte_identical_to_original": output_hash == original_hash,
        "output_sha256": output_hash,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    split = subparsers.add_parser("split", help="Split a complete standard JSON array into batches")
    split.add_argument("--sheet", required=True, help="Complete translation_sheet.json array")
    split.add_argument("--outdir", required=True, help="Directory for batch_001.json, ... and manifest.json")
    split.add_argument("--batch-size", required=True, type=int, help="Maximum units per batch")
    merge = subparsers.add_parser("merge", help="Validate and merge translated batches")
    merge.add_argument("--sheet", required=True, help="Unchanged original complete translation_sheet.json")
    merge.add_argument("--manifest", required=True, help="manifest.json produced by split")
    merge.add_argument("--output", required=True, help="Merged standard JSON array; must be a different file")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "split":
            result = split_sheet(Path(args.sheet), Path(args.outdir), args.batch_size)
            summary = {"status": "complete", "records": result["record_count"], "batches": result["batch_count"]}
        else:
            summary = merge_sheet(Path(args.sheet), Path(args.manifest), Path(args.output))
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except BatchError as exc:
        print(f"batch_sheet: {exc.code}: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"batch_sheet: INPUT_ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
