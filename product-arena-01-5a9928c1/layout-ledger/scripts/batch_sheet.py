#!/usr/bin/env python3
"""Split layout-ledger sheets into evidence packets and compact answers (v3).

The model edits only answers_NNN.json. Merge authenticates every packet, strictly
validates answer identities/fields/order, then deepcopies the original full rows
and applies only translation, status, rationale, and optional notes.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

SCHEMA_VERSION = "3.0"
ANSWER_REQUIRED_FIELDS = {"unit_id", "translation", "status", "rationale"}
ANSWER_ALLOWED_FIELDS = ANSWER_REQUIRED_FIELDS | {"notes"}
PACKET_FIELDS = {"unit_id", "page", "kind", "source"}
VALID_STATUSES = {"translated", "untranslated", "needs_review"}


class BatchError(ValueError):
    """A packet, answer set, original sheet, or manifest violates v3."""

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
        raise BatchError("INVALID_MANIFEST", "Manifest must be an object with schema_version 3.0; v2 manifests are not accepted")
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
    batch_count = (len(rows) + batch_size - 1) // batch_size
    planned_paths = [outdir / "manifest.json"]
    for index in range(1, batch_count + 1):
        planned_paths.extend([outdir / f"packet_{index:03d}.json", outdir / f"answers_{index:03d}.json"])
    if sheet_path.resolve() in {path.resolve() for path in planned_paths}:
        raise BatchError("UNSAFE_OUTPUT", "Refusing to overwrite the original sheet with split artifacts")

    outdir.mkdir(parents=True, exist_ok=True)
    batches = []
    for offset in range(0, len(rows), batch_size):
        number = offset // batch_size + 1
        source_rows = rows[offset:offset + batch_size]
        packet_rows = [{field: copy.deepcopy(row.get(field)) for field in ("unit_id", "page", "kind", "source")} for row in source_rows]
        answer_rows = [{field: copy.deepcopy(row.get(field)) for field in ("unit_id", "translation", "status", "rationale")} for row in source_rows]
        for row in answer_rows:
            if not isinstance(row["translation"], str) or not isinstance(row["rationale"], str):
                raise BatchError("INVALID_ORIGINAL_ANSWER_FIELD", "Original translation and rationale must be strings to initialize answers")
            if row["status"] not in VALID_STATUSES:
                raise BatchError("INVALID_ORIGINAL_STATUS", f"Original unit {row['unit_id']} has an invalid status")
        packet_path = outdir / f"packet_{number:03d}.json"
        answers_path = outdir / f"answers_{number:03d}.json"
        write_json(packet_path, packet_rows)
        write_json(answers_path, answer_rows)
        batches.append({
            "batch_index": number,
            "packet_path": packet_path.name,
            "answers_path": answers_path.name,
            "offset": offset,
            "count": len(source_rows),
            "unit_ids": unit_ids[offset:offset + len(source_rows)],
            "initial_packet_sha256": file_sha256(packet_path),
        })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "layout-ledger-batch-manifest",
        "original_sheet_name": sheet_path.name,
        "original_sheet_sha256": file_sha256(sheet_path),
        "record_count": len(rows),
        "batch_size": batch_size,
        "batch_count": len(batches),
        "answer_required_fields": ["unit_id", "translation", "status", "rationale"],
        "answer_optional_fields": ["notes"],
        "valid_statuses": ["translated", "untranslated", "needs_review"],
        "batches": batches,
        "merge_policy": "Authenticate packets, strictly validate compact answers, deepcopy original rows, and restore every immutable field from the original sheet.",
    }
    write_json(outdir / "manifest.json", manifest)
    return manifest


def safe_artifact_path(manifest_path: Path, relative: Any, label: str) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise BatchError("INVALID_MANIFEST", f"{label} must be a non-empty relative string")
    root = manifest_path.parent.resolve()
    path = (manifest_path.parent / relative).resolve()
    if path.parent != root or path.suffix != ".json":
        raise BatchError("INVALID_MANIFEST", f"{label} must name a .json file directly inside the manifest directory")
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
    if set(manifest.get("answer_required_fields", [])) != ANSWER_REQUIRED_FIELDS:
        raise BatchError("INVALID_MANIFEST", "Manifest answer_required_fields do not match the v3 contract")
    if set(manifest.get("answer_optional_fields", [])) != {"notes"}:
        raise BatchError("INVALID_MANIFEST", "Manifest answer_optional_fields must contain only notes")

    merged: List[Dict[str, Any]] = []
    artifact_paths = set()
    expected_position = 0
    original_id_set = set(original_ids)
    for expected_batch_index, descriptor in enumerate(manifest["batches"], start=1):
        if not isinstance(descriptor, dict) or descriptor.get("batch_index") != expected_batch_index:
            raise BatchError("INVALID_MANIFEST", "Batch descriptors are missing, malformed, or out of order")
        packet_path = safe_artifact_path(manifest_path, descriptor.get("packet_path"), "packet_path")
        answers_path = safe_artifact_path(manifest_path, descriptor.get("answers_path"), "answers_path")
        for path in (packet_path, answers_path):
            if path in artifact_paths:
                raise BatchError("DUPLICATE_BATCH_PATH", f"Batch artifact path is listed more than once: {path.name}")
            artifact_paths.add(path)
            if output_path.resolve() == path:
                raise BatchError("UNSAFE_OUTPUT", "Merge output must not overwrite a packet or answers file")

        # Packet authentication deliberately precedes all answer processing.
        if file_sha256(packet_path) != descriptor.get("initial_packet_sha256"):
            raise BatchError("PACKET_TAMPERED", f"Packet {expected_batch_index} bytes differ from its initial SHA-256")
        packet = read_array(packet_path, f"Packet {expected_batch_index}")
        expected_ids = descriptor.get("unit_ids")
        if not isinstance(expected_ids, list) or any(not isinstance(unit_id, str) or not unit_id for unit_id in expected_ids):
            raise BatchError("INVALID_MANIFEST", f"Batch {expected_batch_index} has invalid unit_ids")
        offset = descriptor.get("offset")
        count = descriptor.get("count")
        if isinstance(offset, bool) or isinstance(count, bool) or not isinstance(offset, int) or not isinstance(count, int):
            raise BatchError("INVALID_MANIFEST", f"Batch {expected_batch_index} offset/count must be integers")
        if offset != expected_position or count < 0 or offset + count > len(original):
            raise BatchError("BATCH_ORDER_OR_MISSING", f"Batch {expected_batch_index} offsets do not form the original sequence")
        reference_rows = original[offset:offset + count]
        reference_ids = original_ids[offset:offset + count]
        if expected_ids != reference_ids or len(packet) != count:
            raise BatchError("PACKET_SEQUENCE_MISMATCH", f"Packet {expected_batch_index} count or unit sequence differs from the original sheet")
        for local_index, (evidence, reference) in enumerate(zip(packet, reference_rows)):
            if set(evidence) != PACKET_FIELDS:
                raise BatchError("PACKET_FIELD_SET_CHANGED", f"Packet {expected_batch_index} entry {local_index + 1} must contain only unit_id/page/kind/source")
            if evidence != {field: reference.get(field) for field in ("unit_id", "page", "kind", "source")}:
                raise BatchError("PACKET_EVIDENCE_MISMATCH", f"Packet evidence for {reference['unit_id']} differs from the original sheet")

        answers = read_array(answers_path, f"Answers {expected_batch_index}")
        answer_ids = require_unit_ids(answers, f"Answers {expected_batch_index}")
        if len(answers) != count:
            raise BatchError("ANSWER_COUNT_MISMATCH", f"Answers {expected_batch_index} has {len(answers)} rows; expected {count}")
        if len(set(answer_ids)) != len(answer_ids):
            raise BatchError("DUPLICATE_ANSWER_UNIT", f"Answers {expected_batch_index} contains duplicate unit_id values")
        unknown = [unit_id for unit_id in answer_ids if unit_id not in original_id_set]
        if unknown:
            raise BatchError("UNKNOWN_ANSWER_UNIT", f"Answers {expected_batch_index} contains unknown unit_id values: {unknown}")
        if answer_ids != reference_ids:
            raise BatchError("ANSWER_SEQUENCE_MISMATCH", f"Answers {expected_batch_index} is missing units or has a different order; expected {reference_ids}, got {answer_ids}")
        for answer, reference in zip(answers, reference_rows):
            unit_id = reference["unit_id"]
            fields = set(answer)
            extra = sorted(fields - ANSWER_ALLOWED_FIELDS)
            missing = sorted(ANSWER_REQUIRED_FIELDS - fields)
            if extra or missing:
                raise BatchError(
                    "ANSWER_FIELD_SET_INVALID",
                    f"Answer {unit_id} has forbidden fields {extra} or missing required fields {missing}; source/provenance/hash/locator are never writable",
                )
            if not isinstance(answer["translation"], str) or not isinstance(answer["rationale"], str):
                raise BatchError("NON_STRING_ANSWER_FIELD", f"Answer {unit_id} translation and rationale must be strings")
            if answer["status"] not in VALID_STATUSES:
                raise BatchError("INVALID_ANSWER_STATUS", f"Answer {unit_id} status must be translated, untranslated, or needs_review")
            restored = copy.deepcopy(reference)
            for field in ("translation", "status", "rationale"):
                restored[field] = copy.deepcopy(answer[field])
            if "notes" in answer:
                restored["notes"] = copy.deepcopy(answer["notes"])
            merged.append(restored)
        expected_position += count

    if expected_position != len(original) or len(merged) != len(original):
        raise BatchError("MISSING_UNITS", f"Merged {len(merged)} units but the original sheet has {len(original)}")
    if [row["unit_id"] for row in merged] != original_ids:
        raise BatchError("GLOBAL_UNIT_SEQUENCE_MISMATCH", "Merged unit sequence differs from the original sheet")

    # No filesystem write occurs before every packet and every answer validates.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if merged == original:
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
    split = subparsers.add_parser("split", help="Create read-only evidence packets and model-editable answers")
    split.add_argument("--sheet", required=True, help="Complete translation_sheet.json array")
    split.add_argument("--outdir", required=True, help="Directory for packet/answers JSON files and manifest.json")
    split.add_argument("--batch-size", required=True, type=int, help="Maximum units per batch")
    merge = subparsers.add_parser("merge", help="Authenticate packets and merge strictly validated answers")
    merge.add_argument("--sheet", required=True, help="Unchanged original complete translation_sheet.json")
    merge.add_argument("--manifest", required=True, help="v3 manifest.json produced by split")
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
