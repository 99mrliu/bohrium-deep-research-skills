#!/usr/bin/env python3
"""Audit table-number provenance against supplied PDF or UTF-8 text sources.

Only Python's standard library is used. PDF input additionally requires the
external ``pdftotext`` executable. No value is imputed and no population
statistic is inferred.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any, Dict, Iterable, List, Optional, Tuple

TOOL_VERSION = "1.1.0"
OUTPUT_NAMES = (
    "source_crosswalk.json",
    "provenance_report.md",
    "cell_ledger.json",
    "recovered_table.csv",
    "input_manifest.json",
    "result.json",
)

# Commas are accepted only as valid thousands separators. Decimal, never float,
# is used for parsing, dictionary lookup, and equality comparison.
NUMBER_BODY = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
CELL_NUMBER_RE = re.compile(r"^\s*(" + NUMBER_BODY + r")\s*$")
SOURCE_NUMBER_RE = re.compile(r"(?<![\w.-])(" + NUMBER_BODY + r")(?![\w.])", re.UNICODE)


class AuditError(Exception):
    """An input, extraction, or output error that should be reported cleanly."""


class CorrectionError(AuditError):
    """A correction failed approval, targeting, hash, or source validation."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit numeric table-cell provenance against original sources."
    )
    parser.add_argument("--case", required=True, help="Case JSON containing case_id and output_contract")
    parser.add_argument("--table", required=True, help="UTF-8 CSV or TSV table")
    parser.add_argument("--input-dir", required=True, help="Directory containing the case inputs")
    parser.add_argument("--work", required=True, help="Writable intermediate directory")
    parser.add_argument("--output", required=True, help="Final output directory")
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        help="PDF or UTF-8 text source; repeat for multiple sources",
    )
    parser.add_argument("--corrections", help="Optional UTF-8 JSON correction workorder")
    return parser.parse_args(argv)


def resolve_input(raw: str, input_dir: Path) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    # Paths relative to the caller are accepted when they exist; otherwise they
    # are interpreted relative to --input-dir.
    if path.exists():
        return path
    return input_dir / path


def display_path(path: Path, input_dir: Path) -> str:
    try:
        return path.resolve().relative_to(input_dir.resolve()).as_posix()
    except (ValueError, OSError):
        return path.name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise AuditError(f"Cannot hash {path}: {exc}") from exc
    return digest.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8", newline="")
        os.replace(str(temporary), str(path))
    except OSError as exc:
        try:
            if temporary.exists():
                temporary.unlink()
        except OSError:
            pass
        raise AuditError(f"Cannot write {path}: {exc}") from exc


def write_json(path: Path, value: Any) -> None:
    try:
        text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise AuditError(f"Cannot serialize {path.name}: {exc}") from exc
    atomic_write_text(path, text)


def read_utf8(path: Path, label: str) -> str:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise AuditError(f"Cannot read {label} {path}: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise AuditError(
            f"{label} {path} is not valid UTF-8 at byte {exc.start}; "
            "encoding was not guessed and no replacement characters were used"
        ) from exc
    if "\x00" in text:
        raise AuditError(f"{label} {path} contains a NUL character; refusing lossy decoding")
    return text


def read_json(path: Path, label: str) -> Any:
    text = read_utf8(path, label)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise AuditError(f"Invalid {label} JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc


def contract_defaults(contract: Any) -> Dict[str, Any]:
    """Materialize required top-level result fields without assuming one schema.

    Supported forms include a field/default mapping, a field list, a ``fields``
    mapping/list, a JSON-Schema-like ``properties`` mapping, and a wrapper named
    ``result.json``. Unknown fields are retained with their supplied defaults or
    null. Actual run fields are populated separately.
    """
    if isinstance(contract, dict) and set(contract) == {"result.json"}:
        return contract_defaults(contract["result.json"])
    defaults: Dict[str, Any] = {}
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                defaults[item] = None
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                defaults[item["name"]] = copy.deepcopy(item.get("default"))
        return defaults
    if not isinstance(contract, dict):
        return defaults

    properties = contract.get("properties")
    if isinstance(properties, dict):
        for name, specification in properties.items():
            defaults[name] = copy.deepcopy(specification.get("default")) if isinstance(specification, dict) else None
    required = contract.get("required")
    if isinstance(required, list):
        for name in required:
            if isinstance(name, str):
                defaults.setdefault(name, None)

    fields = contract.get("fields")
    if isinstance(fields, dict):
        for name, specification in fields.items():
            defaults[name] = copy.deepcopy(specification.get("default")) if isinstance(specification, dict) else None
    elif isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                defaults[item] = None
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                defaults[item["name"]] = copy.deepcopy(item.get("default"))

    if not properties and fields is None:
        reserved = {"required", "type", "additionalProperties", "$schema", "title", "description"}
        for name, specification in contract.items():
            if name in reserved:
                continue
            if isinstance(specification, dict) and (
                "default" in specification or "type" in specification or "description" in specification
            ):
                defaults[name] = copy.deepcopy(specification.get("default"))
            else:
                defaults[name] = copy.deepcopy(specification)
    return defaults


def decimal_from_token(token: str, context: str) -> Decimal:
    match = CELL_NUMBER_RE.fullmatch(token)
    if not match:
        raise AuditError(f"{context} is not a finite numeric literal: {token!r}")
    try:
        value = Decimal(match.group(1).replace(",", ""))
    except InvalidOperation as exc:
        raise AuditError(f"{context} cannot be parsed as Decimal: {token!r}") from exc
    if not value.is_finite():
        raise AuditError(f"{context} must be finite: {token!r}")
    return value


def cell_decimal(raw: str) -> Optional[Decimal]:
    match = CELL_NUMBER_RE.fullmatch(raw)
    if not match:
        return None
    try:
        value = Decimal(match.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def normalize_whitespace(value: str) -> str:
    """Collapse whitespace for exact, non-fuzzy context substring checks."""
    return " ".join(value.split())


def contains_normalized(haystack: str, needle: str) -> bool:
    normalized_needle = normalize_whitespace(needle)
    return bool(normalized_needle) and normalized_needle in normalize_whitespace(haystack)


def canonical_decimal(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    digits = len(value.as_tuple().digits)
    with localcontext() as context:
        context.prec = max(28, digits + 2)
        normalized = value.normalize()
    return str(normalized)


def parse_table(path: Path) -> Tuple[List[str], List[Dict[str, Any]], str, str]:
    text = read_utf8(path, "table")
    if not text.strip():
        raise AuditError("Table is empty")
    suffix = path.suffix.lower()
    delimiter: Optional[str] = "," if suffix == ".csv" else "\t" if suffix == ".tsv" else None
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",\t").delimiter
        except csv.Error as exc:
            raise AuditError("Table must be conservatively identifiable as CSV or TSV") from exc
    assert delimiter is not None
    try:
        reader = csv.reader(text.splitlines(keepends=True), delimiter=delimiter, strict=True)
        records: List[Tuple[List[str], int, int]] = []
        previous_end = 0
        for row in reader:
            start = previous_end + 1
            end = reader.line_num
            previous_end = end
            if not row or (len(row) == 1 and row[0] == ""):
                continue
            records.append((row, start, end))
    except csv.Error as exc:
        raise AuditError(f"Malformed CSV/TSV near physical line {reader.line_num}: {exc}") from exc
    if not records:
        raise AuditError("Table has no header")
    header = records[0][0]
    if any(name == "" for name in header):
        raise AuditError("Table header contains an empty column name")
    if len(set(header)) != len(header):
        raise AuditError("Table header contains duplicate column names; column context would be ambiguous")
    rows: List[Dict[str, Any]] = []
    for data_index, (values, start, end) in enumerate(records[1:], start=1):
        if len(values) != len(header):
            raise AuditError(
                f"Table row at physical lines {start}-{end} has {len(values)} fields; "
                f"expected {len(header)}. No padding or truncation was applied"
            )
        rows.append(
            {
                "row_index": data_index,
                "row_anchor": f"row:{data_index}",
                "source_line_start": start,
                "source_line_end": end,
                "values": list(values),
                "row_context": {name: values[index] for index, name in enumerate(header)},
            }
        )
    return header, rows, delimiter, text


def snapshot(path: Path, role: str, input_dir: Path, source_id: Optional[str] = None) -> Dict[str, Any]:
    if not path.is_file():
        raise AuditError(f"Required {role} is not a regular file: {path}")
    record: Dict[str, Any] = {
        "role": role,
        "path": display_path(path, input_dir),
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }
    if source_id:
        record["source_id"] = source_id
    return record


def extract_source(path: Path, source_id: str, source_hash: str, input_dir: Path, work: Path) -> Dict[str, Any]:
    is_pdf = path.suffix.lower() == ".pdf"
    if is_pdf:
        command = ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"]
        try:
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        except FileNotFoundError as exc:
            raise AuditError(
                "PDF source requires the external pdftotext executable; no Python PDF dependency is installed"
            ) from exc
        except OSError as exc:
            raise AuditError(f"Cannot execute pdftotext for {path}: {exc}") from exc
        if completed.returncode != 0:
            detail = completed.stderr.decode("utf-8", errors="replace").strip()
            raise AuditError(f"pdftotext failed for {path}: {detail or 'unknown error'}")
        try:
            text = completed.stdout.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise AuditError(f"pdftotext returned non-UTF-8 text for {path} at byte {exc.start}") from exc
        extraction = "pdftotext -layout -enc UTF-8; form-feed page boundaries retained"
    else:
        text = read_utf8(path, "source")
        extraction = "UTF-8 text; form-feed page boundaries retained when present"

    # Keep the actual extraction in --work so page/line evidence can be replayed.
    atomic_write_text(work / f"{source_id}_extracted.txt", text)
    pages = text.split("\f")
    if pages and pages[-1] == "":
        pages.pop()
    if not pages:
        pages = [""]

    tokens: List[Dict[str, Any]] = []
    token_index: Dict[Decimal, List[Dict[str, Any]]] = {}
    for page_number, page_text in enumerate(pages, start=1):
        for line_number, line_text in enumerate(page_text.splitlines(), start=1):
            for match in SOURCE_NUMBER_RE.finditer(line_text):
                raw_token = match.group(1)
                try:
                    value = decimal_from_token(raw_token, "source token")
                except AuditError:
                    continue
                evidence = {
                    "source_id": source_id,
                    "source_path": display_path(path, input_dir),
                    "source_sha256": source_hash,
                    "token": raw_token,
                    "canonical_value": canonical_decimal(value),
                    "page": page_number,
                    "line": line_number,
                    "column": match.start(1) + 1,
                    "line_text": line_text,
                }
                tokens.append(evidence)
                token_index.setdefault(value, []).append(evidence)
    return {
        "source_id": source_id,
        "path": display_path(path, input_dir),
        "sha256": source_hash,
        "kind": "pdf" if is_pdf else "text",
        "extraction": extraction,
        "page_count": len(pages),
        "numeric_token_count": len(tokens),
        "tokens": tokens,
        "token_index": token_index,
        "page_texts": pages,
    }


def source_public_record(source: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in source.items() if key not in {"tokens", "token_index", "page_texts"}}


def annotate_source_match(
    source: Dict[str, Any], match: Dict[str, Any], row: Dict[str, Any], column: str
) -> Dict[str, Any]:
    """Add observable row/column context without upgrading value-only evidence."""
    row_anchor_matches: List[str] = []
    seen_anchors: set = set()
    for raw in row["row_context"].values():
        normalized = normalize_whitespace(raw)
        if (
            normalized
            and normalized not in seen_anchors
            and cell_decimal(raw) is None
            and contains_normalized(match["line_text"], raw)
        ):
            row_anchor_matches.append(raw)
            seen_anchors.add(normalized)

    page_texts = source.get("page_texts", [])
    page = match["page"]
    if isinstance(page, int) and 1 <= page <= len(page_texts):
        column_context_text = page_texts[page - 1]
    else:
        # The line remains a conservative fallback for callers with older
        # in-memory source records that do not retain page text.
        column_context_text = match["line_text"]
    column_context_match = contains_normalized(column_context_text, column)
    if row_anchor_matches:
        evidence_strength = "row_and_column" if column_context_match else "row_only"
    else:
        # A column name without a row-context value is still not row alignment.
        evidence_strength = "value_only"

    annotated = dict(match)
    annotated.update(
        {
            "row_anchor_matches": row_anchor_matches,
            "column_context_match": column_context_match,
            "evidence_strength": evidence_strength,
        }
    )
    return annotated


def audit_cells(
    header: List[str], rows: List[Dict[str, Any]], sources: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[Tuple[str, str], Dict[str, Any]]]:
    ledger: List[Dict[str, Any]] = []
    crosswalk: List[Dict[str, Any]] = []
    lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in rows:
        for column_index, (column, raw) in enumerate(zip(header, row["values"]), start=1):
            cell_id = f"r{row['row_index']:04d}c{column_index:04d}"
            value = cell_decimal(raw)
            entry: Dict[str, Any] = {
                "cell_id": cell_id,
                "row_index": row["row_index"],
                "row_anchor": row["row_anchor"],
                "table_line_start": row["source_line_start"],
                "table_line_end": row["source_line_end"],
                "column_index": column_index,
                "column": column,
                "original_value": raw,
                "final_value": raw,
                "kind": "numeric" if value is not None else "non_numeric",
                "status": "not_applicable",
                "action": "unchanged",
                "row_context": row["row_context"],
            }
            lookup[(row["row_anchor"], str(column_index))] = entry
            lookup[(row["row_anchor"], column)] = entry
            if value is None:
                ledger.append(entry)
                continue
            matches: List[Dict[str, Any]] = []
            for source in sources:
                for match in source["token_index"].get(value, []):
                    matches.append(annotate_source_match(source, match, row, column))
            entry["status"] = "matched" if matches else "unmatched"
            entry["source_match_count"] = len(matches)
            ledger.append(entry)
            crosswalk.append(
                {
                    "cell_id": cell_id,
                    "value": raw,
                    "canonical_value": canonical_decimal(value),
                    "original_status": entry["status"],
                    "status": entry["status"],
                    "row_index": row["row_index"],
                    "row_anchor": row["row_anchor"],
                    "table_line_start": row["source_line_start"],
                    "table_line_end": row["source_line_end"],
                    "column_context": {"index": column_index, "name": column},
                    "row_context": row["row_context"],
                    "match_count": len(matches),
                    "matches": matches,
                    "final_value": raw,
                }
            )
    return ledger, crosswalk, lookup


def resolve_column(header: List[str], value: Any) -> Tuple[int, str]:
    if isinstance(value, bool):
        raise CorrectionError("Correction column must be a header name or 1-based column index")
    if isinstance(value, int):
        index = value
    elif isinstance(value, str) and value in header:
        return header.index(value) + 1, value
    elif isinstance(value, str) and value.isdigit():
        index = int(value)
    else:
        raise CorrectionError(f"Correction column does not match a table header: {value!r}")
    if index < 1 or index > len(header):
        raise CorrectionError(f"Correction column index is out of range: {index}")
    return index, header[index - 1]


def load_corrections(path: Optional[Path]) -> List[Dict[str, Any]]:
    if path is None:
        return []
    value = read_json(path, "corrections")
    if isinstance(value, dict):
        value = value.get("corrections")
    if not isinstance(value, list):
        raise CorrectionError("Corrections JSON must be a list or an object containing a corrections list")
    if not all(isinstance(item, dict) for item in value):
        raise CorrectionError("Every correction must be a JSON object")
    return value


def validate_corrections(
    corrections: List[Dict[str, Any]],
    header: List[str],
    rows: List[Dict[str, Any]],
    lookup: Dict[Tuple[str, str], Dict[str, Any]],
    sources: List[Dict[str, Any]],
    crosswalk: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    required = (
        "approved",
        "old_value",
        "new_value",
        "source_page",
        "source_token",
        "source_row_anchors",
        "rationale",
        "row_anchor",
        "column",
    )
    source_by_id = {source["source_id"]: source for source in sources}
    crosswalk_by_cell = {entry["cell_id"]: entry for entry in crosswalk}
    validated: List[Dict[str, Any]] = []
    targets: set = set()

    for correction_index, correction in enumerate(corrections, start=1):
        label = f"Correction {correction_index}"
        missing = [name for name in required if name not in correction]
        if missing:
            raise CorrectionError(f"{label} is missing required fields: {', '.join(missing)}")
        if correction["approved"] is not True:
            raise CorrectionError(f"{label} is not applied: approved must be the JSON boolean true")
        for name in ("old_value", "new_value", "source_token", "rationale", "row_anchor"):
            if not isinstance(correction[name], str) or not correction[name].strip():
                raise CorrectionError(f"{label} field {name} must be a non-empty string")
        source_row_anchors = correction["source_row_anchors"]
        if not isinstance(source_row_anchors, list) or not source_row_anchors:
            raise CorrectionError(f"{label} field source_row_anchors must be a nonempty list of strings")
        if any(not isinstance(anchor, str) or not anchor.strip() for anchor in source_row_anchors):
            raise CorrectionError(f"{label} field source_row_anchors must contain only nonempty strings")
        row_anchor = correction["row_anchor"]
        column_index, column = resolve_column(header, correction["column"])
        target = lookup.get((row_anchor, str(column_index)))
        if target is None:
            raise CorrectionError(f"{label} row anchor {row_anchor!r} does not resolve to a table row")
        if target["cell_id"] in targets:
            raise CorrectionError(f"{label} duplicates another correction target {target['cell_id']}")
        targets.add(target["cell_id"])
        if target["kind"] != "numeric":
            raise CorrectionError(f"{label} targets a non-numeric cell; numeric provenance correction is unsupported")
        if correction["old_value"] != target["original_value"]:
            raise CorrectionError(
                f"{label} old_value mismatch at {target['cell_id']}: expected exact table value "
                f"{target['original_value']!r}, got {correction['old_value']!r}"
            )
        try:
            new_value = decimal_from_token(correction["new_value"], f"{label} new_value")
        except AuditError as exc:
            raise CorrectionError(str(exc)) from exc

        requested_source = correction.get("source_id")
        if requested_source is None:
            if len(sources) != 1:
                raise CorrectionError(f"{label} must specify source_id when multiple sources are supplied")
            requested_source = sources[0]["source_id"]
        if not isinstance(requested_source, str) or requested_source not in source_by_id:
            raise CorrectionError(f"{label} names an unknown source_id: {requested_source!r}")
        source = source_by_id[requested_source]
        supplied_hash = correction.get("source_sha256")
        if supplied_hash is not None and supplied_hash != source["sha256"]:
            raise CorrectionError(
                f"{label} source hash mismatch for {requested_source}: "
                f"expected {source['sha256']}, got {supplied_hash}"
            )
        page = correction["source_page"]
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise CorrectionError(f"{label} source_page must be a positive integer")
        source_line = correction.get("source_line")
        if source_line is not None and (isinstance(source_line, bool) or not isinstance(source_line, int) or source_line < 1):
            raise CorrectionError(f"{label} source_line must be a positive integer when supplied")
        candidates = [
            token
            for token in source["tokens"]
            if token["page"] == page and token["token"] == correction["source_token"]
        ]
        if source_line is not None:
            candidates = [token for token in candidates if token["line"] == source_line]
        if not candidates:
            raise CorrectionError(
                f"{label} source token {correction['source_token']!r} was not found on "
                f"{requested_source} page {page}" + (f" line {source_line}" if source_line is not None else "")
            )
        candidates = [token for token in candidates if Decimal(token["canonical_value"]) == new_value]
        if not candidates:
            raise CorrectionError(
                f"{label} new_value {correction['new_value']!r} is not Decimal-equal to the cited source token"
            )
        candidates = [
            token
            for token in candidates
            if all(contains_normalized(token["line_text"], anchor) for anchor in source_row_anchors)
        ]
        if not candidates:
            raise CorrectionError(
                f"{label} has no source candidate whose evidence line contains all source_row_anchors "
                f"{source_row_anchors!r}"
            )
        if len(candidates) > 1:
            locations = ", ".join(
                f"{token['source_id']} p.{token['page']} l.{token['line']} c.{token['column']}"
                for token in candidates
            )
            raise CorrectionError(
                f"{label} is ambiguous: {len(candidates)} source candidates satisfy the token, value, "
                f"locator, and source_row_anchors checks ({locations}); exactly one is required"
            )
        evidence = candidates[0]
        record = {
            "correction_index": correction_index,
            "cell_id": target["cell_id"],
            "row_anchor": row_anchor,
            "source_row_anchors": list(source_row_anchors),
            "column": column,
            "column_index": column_index,
            "approved": True,
            "old_value": correction["old_value"],
            "new_value": correction["new_value"],
            "canonical_new_value": canonical_decimal(new_value),
            "rationale": correction["rationale"],
            "source_evidence": evidence,
        }
        validated.append(record)
        # Apply only after every correction in the workorder has passed validation.
        target["_pending_correction"] = record
        crosswalk_by_cell[target["cell_id"]]["_pending_correction"] = record
    return validated


def apply_corrections(
    validated: List[Dict[str, Any]], rows: List[Dict[str, Any]], lookup: Dict[Tuple[str, str], Dict[str, Any]], crosswalk: List[Dict[str, Any]]
) -> None:
    crosswalk_by_cell = {entry["cell_id"]: entry for entry in crosswalk}
    for correction in validated:
        target = lookup[(correction["row_anchor"], str(correction["column_index"]))]
        target["final_value"] = correction["new_value"]
        target["status"] = "corrected"
        target["action"] = "corrected"
        target["correction"] = correction
        target.pop("_pending_correction", None)
        rows[target["row_index"] - 1]["values"][target["column_index"] - 1] = correction["new_value"]
        trail = crosswalk_by_cell[target["cell_id"]]
        trail["final_value"] = correction["new_value"]
        trail["status"] = "corrected"
        trail["correction"] = correction
        trail.pop("_pending_correction", None)


def clean_pending(ledger: Iterable[Dict[str, Any]], crosswalk: Iterable[Dict[str, Any]]) -> None:
    for entry in list(ledger) + list(crosswalk):
        entry.pop("_pending_correction", None)


def write_recovered_table(path: Path, header: List[str], rows: List[Dict[str, Any]]) -> None:
    import io

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=",", lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(row["values"])
    atomic_write_text(path, buffer.getvalue())


def calculate_counts(header: List[str], ledger: List[Dict[str, Any]], corrections: List[Dict[str, Any]]) -> Dict[str, int]:
    numeric = [entry for entry in ledger if entry["kind"] == "numeric"]
    return {
        "columns": len(header),
        "rows": len(ledger) // len(header) if header else 0,
        "total_cells": len(ledger),
        "numeric_cells": len(numeric),
        "non_numeric_cells": len(ledger) - len(numeric),
        "matched_original": sum(entry["status"] == "matched" or (entry["status"] == "corrected" and entry["source_match_count"] > 0) for entry in numeric),
        "unmatched_original": sum(entry["status"] == "unmatched" or (entry["status"] == "corrected" and entry["source_match_count"] == 0) for entry in numeric),
        "corrected": sum(entry["status"] == "corrected" for entry in numeric),
        "unresolved_unmatched": sum(entry["status"] == "unmatched" for entry in numeric),
        "corrections_submitted": len(corrections),
        "corrections_applied": sum(entry["status"] == "corrected" for entry in numeric),
    }


def make_report(case_id: str, status: str, sources: List[Dict[str, Any]], counts: Dict[str, int], corrections: List[Dict[str, Any]], crosswalk: List[Dict[str, Any]], table_hash: Optional[str], errors: Optional[List[Dict[str, str]]] = None) -> str:
    lines = [
        "# Source provenance audit",
        "",
        f"- Case: `{case_id}`",
        f"- Status: **{status}**",
        f"- Scope: numeric transcription provenance against the supplied original source(s), not encoding forensics or semantic cleaning QC.",
        f"- Table SHA-256: `{table_hash or 'unavailable'}`",
        "- Method: exact Decimal equality after numeric-literal normalization; no float comparison, imputation, unit conversion, or population-statistic inference.",
        "- Interpretation: a numeric match supports source traceability but does not by itself prove the row/column semantic mapping.",
        "",
        "## Inputs and extraction",
        "",
    ]
    if sources:
        lines.extend(["| Source | Kind | Pages | Numeric tokens | SHA-256 |", "|---|---|---:|---:|---|"])
        for source in sources:
            lines.append(f"| {source['source_id']}: {source['path']} | {source['kind']} | {source['page_count']} | {source['numeric_token_count']} | `{source['sha256']}` |")
    else:
        lines.append("No source extraction completed.")
    lines.extend(
        [
            "",
            "## Cell accounting",
            "",
            f"- Data rows: {counts['rows']}",
            f"- Numeric cells: {counts['numeric_cells']}",
            f"- Originally matched: {counts['matched_original']}",
            f"- Originally unmatched: {counts['unmatched_original']}",
            f"- Approved corrections applied: {counts['corrected']}",
            f"- Unresolved unmatched cells left unchanged: {counts['unresolved_unmatched']}",
            "",
            "Full page, line, source-token, row-anchor, column, and row-context evidence is in `source_crosswalk.json`; every cell is accounted for in `cell_ledger.json`.",
            "",
            "## Source-match context",
            "",
            "- `row_and_column`: at least one nonnumeric row-context value occurs on the source line and the column name occurs on that source page.",
            "- `row_only`: a nonnumeric row-context value occurs on the source line, but the column name was not found on that source page.",
            "- `value_only`: no nonnumeric row-context value occurs on the source line. No row alignment is claimed, even if a column name occurs on the page.",
            "",
        ]
    )
    context_rows = [
        (entry, match)
        for entry in crosswalk
        for match in entry.get("matches", [])
    ]
    if context_rows:
        lines.extend(
            [
                "| Cell | Source evidence | Row-context values on line | Column name on page | Evidence strength |",
                "|---|---|---|---|---|",
            ]
        )
        for entry, match in context_rows:
            location = f"{match['source_id']} p.{match['page']} l.{match['line']} token `{match['token']}`"
            anchors = ", ".join(match["row_anchor_matches"]) or "none"
            anchors = anchors.replace("|", "\\|")
            column_match = "yes" if match["column_context_match"] else "no"
            lines.append(
                f"| {entry['cell_id']} | {location} | {anchors} | {column_match} | `{match['evidence_strength']}` |"
            )
    else:
        lines.append("No numeric source-token matches were found.")
    lines.extend(["", "## Approved corrections", ""])
    if corrections:
        lines.extend(
            [
                "| Cell | Table row anchor | Source row anchors | Column | Old | New | Source evidence | Rationale |",
                "|---|---|---|---|---:|---:|---|---|",
            ]
        )
        for item in corrections:
            evidence = item["source_evidence"]
            location = f"{evidence['source_id']} p.{evidence['page']} l.{evidence['line']} token `{evidence['token']}`"
            rationale = item["rationale"].replace("|", "\\|")
            source_anchors = ", ".join(item["source_row_anchors"]).replace("|", "\\|")
            lines.append(
                f"| {item['cell_id']} | {item['row_anchor']} | {source_anchors} | {item['column']} | "
                f"{item['old_value']} | {item['new_value']} | {location} | {rationale} |"
            )
    else:
        lines.append("No corrections were applied.")
    unresolved = [entry for entry in crosswalk if entry["status"] == "unmatched"]
    lines.extend(["", "## Unresolved unmatched numeric cells", ""])
    if unresolved:
        lines.extend(["| Cell | Row anchor | Column | Original value | Action |", "|---|---|---|---:|---|"])
        for entry in unresolved:
            lines.append(f"| {entry['cell_id']} | {entry['row_anchor']} | {entry['column_context']['name']} | {entry['value']} | unchanged |")
        lines.append("")
        lines.append("These values remain in `recovered_table.csv` unchanged. Their absence from the supplied text is recorded as uncertainty, not proof that they are wrong.")
    else:
        lines.append("None.")
    if errors:
        lines.extend(["", "## Failure", ""])
        for error in errors:
            lines.append(f"- **{error['type']}**: {error['message']}")
        lines.append("- The failed workorder did not apply its requested correction.")
    lines.append("")
    return "\n".join(lines)


def artifact_hashes(output: Path, written: set) -> Dict[str, str]:
    artifacts: Dict[str, str] = {}
    for name in OUTPUT_NAMES:
        if name == "result.json" or name not in written:
            continue
        path = output / name
        if path.is_file():
            artifacts[name] = sha256_file(path)
    return artifacts


def base_result(case_id: str) -> Dict[str, Any]:
    return {
        "case_id": case_id,
        "status": "partial",
        "success": False,
        "phase": "initialized",
        "summary": "Audit initialized; processing is incomplete.",
        "sources": [],
        "uncertainty": [],
        "changes": [],
        "warnings": [],
        "errors": [],
        "counts": {},
        "artifacts": {},
        "tool_version": TOOL_VERSION,
        "started_at": utc_now(),
    }


def run(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir)
    work = Path(args.work)
    output = Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    written: set = set()
    contract: Any = None
    result = base_result("unknown")
    write_json(output / "result.json", result)
    written.add("result.json")
    sources: List[Dict[str, Any]] = []
    corrections: List[Dict[str, Any]] = []
    counts = calculate_counts([], [], [])
    table_hash: Optional[str] = None
    exit_code = 1

    try:
        if not input_dir.is_dir():
            raise AuditError(f"--input-dir is not a directory: {input_dir}")
        case_path = resolve_input(args.case, input_dir)
        case = read_json(case_path, "case")
        if not isinstance(case, dict):
            raise AuditError("Case JSON must be an object")
        case_id = case.get("case_id", case.get("id"))
        if not isinstance(case_id, str) or not case_id.strip():
            raise AuditError("Case JSON must contain a non-empty case_id (or id fallback)")
        contract = case.get("output_contract", {})
        result = base_result(case_id)
        for name, value in contract_defaults(contract).items():
            result.setdefault(name, value)
        if "output_contract" not in case:
            result["warnings"].append("Case has no output_contract; standard provenance result fields are used.")
        result["phase"] = "snapshotting"
        write_json(output / "result.json", result)

        table_path = resolve_input(args.table, input_dir)
        source_paths = [resolve_input(raw, input_dir) for raw in args.source]
        resolved_sources = [str(path.resolve()) for path in source_paths]
        if len(set(resolved_sources)) != len(resolved_sources):
            raise AuditError("Duplicate --source paths are not allowed")
        corrections_path = resolve_input(args.corrections, input_dir) if args.corrections else None

        manifest_inputs: List[Dict[str, Any]] = [snapshot(case_path, "case", input_dir)]
        table_snapshot = snapshot(table_path, "table", input_dir)
        table_hash = table_snapshot["sha256"]
        manifest_inputs.append(table_snapshot)
        for index, source_path in enumerate(source_paths, start=1):
            manifest_inputs.append(snapshot(source_path, "source", input_dir, f"source_{index}"))
        if corrections_path is not None:
            manifest_inputs.append(snapshot(corrections_path, "corrections", input_dir))
        explicit_paths = {str(path.resolve()) for path in (case_path, table_path, *source_paths)}
        if corrections_path is not None:
            explicit_paths.add(str(corrections_path.resolve()))
        skipped_symlinks: List[str] = []
        for candidate in sorted(input_dir.rglob("*")):
            if candidate.is_symlink():
                skipped_symlinks.append(display_path(candidate, input_dir))
                continue
            if candidate.is_file() and str(candidate.resolve()) not in explicit_paths:
                manifest_inputs.append(snapshot(candidate, "input_dir_file", input_dir))
        manifest = {
            "manifest_version": "1.0",
            "tool_version": TOOL_VERSION,
            "created_at": utc_now(),
            "case_id": case_id,
            "input_dir": str(args.input_dir),
            "hash_algorithm": "SHA-256",
            "snapshot_scope": "Explicit case/table/source/correction inputs plus every other regular file under --input-dir",
            "inputs": manifest_inputs,
            "skipped_symlinks": skipped_symlinks,
        }
        write_json(output / "input_manifest.json", manifest)
        written.add("input_manifest.json")
        if skipped_symlinks:
            result["warnings"].append("Symlinks under --input-dir were not followed: " + ", ".join(skipped_symlinks))

        header, rows, delimiter, original_table_text = parse_table(table_path)
        del delimiter, original_table_text
        if not rows:
            result["warnings"].append("Table contains a header but no data rows.")
        for index, source_path in enumerate(source_paths, start=1):
            source_id = f"source_{index}"
            source_record = next(item for item in manifest_inputs if item.get("source_id") == source_id)
            sources.append(extract_source(source_path, source_id, source_record["sha256"], input_dir, work))
        result["sources"] = [source_public_record(source) for source in sources]
        result["phase"] = "auditing"
        write_json(output / "result.json", result)

        ledger, crosswalk, lookup = audit_cells(header, rows, sources)
        counts = calculate_counts(header, ledger, [])
        # Save the unchanged recovery and evidence before correction validation.
        # A rejected workorder therefore cannot leave an apparently applied edit.
        write_json(output / "cell_ledger.json", {"case_id": case_id, "cells": ledger, "counts": counts})
        write_json(
            output / "source_crosswalk.json",
            {"case_id": case_id, "method": "canonical Decimal equality; no float", "numeric_cells": crosswalk, "counts": counts},
        )
        write_recovered_table(output / "recovered_table.csv", header, rows)
        written.update({"cell_ledger.json", "source_crosswalk.json", "recovered_table.csv"})

        submitted = load_corrections(corrections_path)
        validated = validate_corrections(submitted, header, rows, lookup, sources, crosswalk)
        apply_corrections(validated, rows, lookup, crosswalk)
        clean_pending(ledger, crosswalk)
        corrections = validated
        counts = calculate_counts(header, ledger, submitted)

        unresolved = [entry for entry in crosswalk if entry["status"] == "unmatched"]
        result["uncertainty"] = [
            "Numeric token equality supports provenance but does not independently prove semantic row/column alignment; "
            "inspect each match's row_anchor_matches, column_context_match, and evidence_strength. "
            "A value_only match makes no row-alignment claim."
        ]
        result["uncertainty"].extend(
            f"Unresolved {entry['cell_id']} at {entry['row_anchor']}, column {entry['column_context']['name']}: "
            f"original value {entry['value']!r} was not found in the supplied source text and remains unchanged."
            for entry in unresolved
        )
        result["changes"] = corrections
        result["counts"] = counts
        status = "partial" if unresolved or not rows else "success"
        result["status"] = status
        result["success"] = status == "success"
        result["phase"] = "complete"
        result["summary"] = (
            f"Audited {counts['numeric_cells']} numeric cells; applied {counts['corrected']} approved correction(s); "
            f"{counts['unresolved_unmatched']} unmatched value(s) remain unchanged."
        )

        write_json(output / "cell_ledger.json", {"case_id": case_id, "cells": ledger, "counts": counts})
        write_json(
            output / "source_crosswalk.json",
            {"case_id": case_id, "method": "canonical Decimal equality; no float", "numeric_cells": crosswalk, "counts": counts},
        )
        write_recovered_table(output / "recovered_table.csv", header, rows)
        atomic_write_text(
            output / "provenance_report.md",
            make_report(case_id, status, sources, counts, corrections, crosswalk, table_hash),
        )
        written.update({"cell_ledger.json", "source_crosswalk.json", "recovered_table.csv", "provenance_report.md"})
        exit_code = 0
    except CorrectionError as exc:
        clean_pending(locals().get("ledger", []), locals().get("crosswalk", []))
        result["status"] = "failed"
        result["success"] = False
        result["phase"] = "failed"
        result["summary"] = "Correction validation failed; no requested correction was applied."
        result["errors"] = [{"type": "CorrectionError", "message": str(exc)}]
        result["changes"] = []
        exit_code = 2
    except AuditError as exc:
        result["status"] = "failed"
        result["success"] = False
        result["phase"] = "failed"
        result["summary"] = "The provenance audit failed before a complete result could be produced."
        result["errors"] = [{"type": type(exc).__name__, "message": str(exc)}]
        result["changes"] = []
        exit_code = 1
    except Exception as exc:  # Preserve an honest result even for an unexpected failure.
        result["status"] = "failed"
        result["success"] = False
        result["phase"] = "failed"
        result["summary"] = "Unexpected implementation failure; no scientific recovery is claimed."
        result["errors"] = [{"type": type(exc).__name__, "message": str(exc)}]
        result["changes"] = []
        exit_code = 1

    result["finished_at"] = utc_now()
    for name, value in contract_defaults(contract).items():
        result.setdefault(name, value)
    if result["status"] == "failed":
        # If audit structures exist, refresh their unchanged snapshots and report
        # the validation failure. Otherwise emit only an honest failure report.
        if "ledger" in locals() and "crosswalk" in locals() and "header" in locals() and "rows" in locals():
            clean_pending(ledger, crosswalk)
            counts = calculate_counts(header, ledger, corrections)
            result["counts"] = counts
            write_json(output / "cell_ledger.json", {"case_id": result["case_id"], "cells": ledger, "counts": counts})
            write_json(
                output / "source_crosswalk.json",
                {"case_id": result["case_id"], "method": "canonical Decimal equality; no float", "numeric_cells": crosswalk, "counts": counts},
            )
            write_recovered_table(output / "recovered_table.csv", header, rows)
            written.update({"cell_ledger.json", "source_crosswalk.json", "recovered_table.csv"})
        atomic_write_text(
            output / "provenance_report.md",
            make_report(
                result["case_id"], "failed", sources, counts, [], locals().get("crosswalk", []), table_hash, result["errors"]
            ),
        )
        written.add("provenance_report.md")
    result["artifacts"] = artifact_hashes(output, written)
    write_json(output / "result.json", result)
    return exit_code


def main() -> int:
    args = parse_args()
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
