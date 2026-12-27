#!/usr/bin/env python3
"""Source-fidelity cleaner for explicitly ruled aggregate transcriptions.

Python 3 standard library only.  The input columns are never overwritten: all
interpretations are appended as derived columns and every source cell is logged.
The program deliberately does not impute, infer population statistics, or choose
a winner in a conflicting duplicate group.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import unicodedata
from collections import OrderedDict, defaultdict
from decimal import Decimal, InvalidOperation, Inexact, MAX_EMAX, MIN_EMIN, Rounded, getcontext
from pathlib import Path

CONTROL = {"type", "properties", "required", "items", "additionalProperties", "$schema"}
MANAGED_OUTPUTS = ["result.json", "cleaned.csv", "duplicate_archive.csv", "quarantine.csv", "dedupe_report.json", "source_cells.jsonl", "cell_ledger.jsonl", "quality.json", "quality_report.md", "analysis_readiness.json", "chart_spec.json", "run_manifest.json", "verification.json"]
NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
GROUP_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?(?:[eE][+-]?\d+)?$")
TOP_KEYS = {"case_id", "input_sha256", "encoding", "allow_legacy_decode", "delimiter", "decimal_precision", "columns", "dedupe"}
FIELD_KEYS = {"kind", "unit_column", "unit", "target_unit", "data_type", "unit_required", "unit_missing_tokens", "unit_normalize", "quantity_kind", "missing_tokens", "blank_missing", "lod_prefixes", "thousands_separators", "decimal_separator", "conversions", "qc", "normalize", "strip"}
CONVERSION_KEYS = {"from", "scale", "offset"}
DEDUPE_KEYS = {"key", "compare", "compare_normalized", "near_duplicates"}
NEAR_KEYS = {"column", "absolute_tolerance", "relative_tolerance"}
QC_KEYS = {"min", "max"}
NORMALIZERS = {"nfkc", "strip", "collapse_whitespace", "casefold"}
REVIEWABLE_QUANTITY_KINDS = {"absolute", "pm", "interval", "difference", "delta"}
ANNOTATION_KEYS = {"comment", "comments", "note", "notes", "description", "evidence", "source", "sources", "source_ref", "rationale", "reasoning", "workorder_quote", "quote", "table", "table_path", "input_table", "workorder", "workorder_ref", "dictionary", "data_dictionary", "case", "title", "label", "version", "rule_version", "author", "created", "updated", "reference", "references", "source_file"}
STAGE = {"name": "init"}


class RuleError(ValueError):
    """A rules.json structural problem, reported before any cleaning."""


def reject_unknown(obj, allowed, where):
    if not isinstance(obj, dict):
        raise RuleError(f"{where} must be a JSON object")
    for key in obj:
        if key in allowed or key in ANNOTATION_KEYS or str(key).startswith("_"):
            continue
        raise RuleError(f"unknown rule key at {where}: {key!r}")


def _as_string_list(value, where):
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise RuleError(f"{where} must be a list of strings")
    return value


def validate_rules(rules):
    """Fail closed on typo'd or ill-typed rules instead of silently ignoring them."""
    reject_unknown(rules, TOP_KEYS, "rules")
    if not isinstance(rules.get("columns", {}), dict):
        raise RuleError("rules.columns must be a JSON object")
    for name, field in rules.get("columns", {}).items():
        where = f"columns.{name}"
        reject_unknown(field, FIELD_KEYS, where)
        kind = field.get("kind", "decimal")
        if kind not in {"text", "decimal"}:
            raise RuleError(f"{where}.kind must be 'text' or 'decimal'")
        if kind == "text":
            if field.get("data_type", "text") not in {"text", "string"}:
                raise RuleError(f"{where}.data_type is incompatible with kind=text")
            ops = field.get("normalize", [])
            if not isinstance(ops, list) or any(op not in NORMALIZERS for op in ops):
                raise RuleError(f"{where}.normalize uses an unknown operation")
            continue
        if field.get("data_type", "number") not in {"number", "integer", "float"}:
            raise RuleError(f"{where}.data_type is incompatible with kind=decimal")
        if field.get("quantity_kind", "absolute") not in REVIEWABLE_QUANTITY_KINDS:
            raise RuleError(f"{where}.quantity_kind is not supported")
        for key in ("missing_tokens",):
            if not isinstance(field.get(key, {}), dict) or any(not isinstance(v, str) for v in field.get(key, {}).values()):
                raise RuleError(f"{where}.{key} must map token strings to reason strings")
        for key in ("lod_prefixes", "thousands_separators", "unit_missing_tokens"):
            _as_string_list(field.get(key, []), f"{where}.{key}")
        if "unit_column" in field and (not isinstance(field["unit_column"], str) or not field["unit_column"]):
            raise RuleError(f"{where}.unit_column must be a non-empty string")
        ops = field.get("unit_normalize", ["strip", "nfkc"])
        if not isinstance(ops, list) or any(op not in NORMALIZERS for op in ops):
            raise RuleError(f"{where}.unit_normalize uses an unknown operation")
        if field.get("decimal_separator", ".") not in {".", ","}:
            raise RuleError(f"{where}.decimal_separator must be '.' or ','")
        conversions = conversion_map(field)
        if not isinstance(conversions, dict):
            raise RuleError(f"{where}.conversions must be an object or list")
        for unit, item in conversions.items():
            if not isinstance(unit, str):
                raise RuleError(f"{where}.conversions keys must be unit strings")
            if isinstance(item, str):
                item = {"scale": item}
            reject_unknown(item, CONVERSION_KEYS, f"{where}.conversions.{unit}")
            try:
                scale = Decimal(str(item.get("scale", "1")))
                offset = Decimal(str(item.get("offset", "0")))
            except (InvalidOperation, ValueError) as exc:
                raise RuleError(f"{where}.conversions.{unit} has an invalid number") from exc
            if not scale.is_finite() or not offset.is_finite() or scale == 0:
                raise RuleError(f"{where}.conversions.{unit} has a non-finite factor or zero scale")
        qc = field.get("qc", {})
        reject_unknown(qc, QC_KEYS, f"{where}.qc")
        try:
            qc_min = Decimal(str(qc["min"])) if "min" in qc else None
            qc_max = Decimal(str(qc["max"])) if "max" in qc else None
        except (InvalidOperation, ValueError) as exc:
            raise RuleError(f"{where}.qc bounds must be Decimal strings") from exc
        if (qc_min is not None and not qc_min.is_finite()) or (qc_max is not None and not qc_max.is_finite()):
            raise RuleError(f"{where}.qc bounds must be finite")
        if qc_min is not None and qc_max is not None and qc_min > qc_max:
            raise RuleError(f"{where}.qc.min is greater than qc.max")
    dedupe = rules.get("dedupe", {})
    reject_unknown(dedupe, DEDUPE_KEYS, "dedupe")
    for key in ("key", "compare"):
        if key in dedupe:
            _as_string_list(dedupe[key], f"dedupe.{key}")
    near_duplicates = dedupe.get("near_duplicates", [])
    if not isinstance(near_duplicates, list):
        raise RuleError("dedupe.near_duplicates must be a list")
    for index, tolerance in enumerate(near_duplicates):
        where = f"dedupe.near_duplicates[{index}]"
        reject_unknown(tolerance, NEAR_KEYS, where)
        if not isinstance(tolerance.get("column"), str):
            raise RuleError(f"{where}.column must be a string")
        try:
            absolute = Decimal(str(tolerance.get("absolute_tolerance", "0")))
            relative = Decimal(str(tolerance.get("relative_tolerance", "0")))
        except (InvalidOperation, ValueError) as exc:
            raise RuleError(f"{where} has an invalid tolerance") from exc
        if absolute < 0 or relative < 0 or not absolute.is_finite() or not relative.is_finite():
            raise RuleError(f"{where} tolerances must be finite and nonnegative")


def validate_rules_columns(rules, headers):
    columns = rules.get("columns", {})
    for name, field in columns.items():
        if name not in headers:
            raise RuleError("rule references missing column: " + name)
        unit_column = field.get("unit_column")
        if unit_column and unit_column not in headers:
            raise RuleError(f"columns.{name}.unit_column does not exist in the table: {unit_column!r}")
    dedupe = rules.get("dedupe", {})
    for key in dedupe.get("key", []):
        if key not in headers:
            raise RuleError("dedupe key is not a source column: " + key)
    compare = dedupe.get("compare", headers)
    if not isinstance(compare, list) or any(column not in headers for column in compare):
        raise RuleError("dedupe.compare must list existing source columns")
    for tolerance in dedupe.get("near_duplicates", []):
        if tolerance.get("column") not in compare:
            raise RuleError("near-duplicate tolerance column is not compared")


def canonical_decimal(value):
    """Canonical text for comparing derived numeric quantities only."""
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return value
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in rows), encoding="utf-8")


def contract_fields(contract):
    """Return business fields, not JSON-Schema control keywords."""
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), (dict, list)):
            return contract_fields(contract["properties"])
        if "fields" in contract:
            return contract_fields(contract["fields"])
        if contract.get("type") == "object" and not contract:
            return OrderedDict()
        if contract.get("type") == "object" and any(k in contract for k in ("required", "additionalProperties")):
            return OrderedDict()
        return OrderedDict((str(k), v) for k, v in contract.items() if k not in CONTROL)
    if isinstance(contract, list):
        out = OrderedDict()
        for item in contract:
            if isinstance(item, str):
                out[item] = {}
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key", item.get("id"))))
                if name:
                    out[str(name)] = item
        return out
    return OrderedDict()


def initial_result(case):
    fields = contract_fields(case.get("output_contract", {}))
    result = OrderedDict()
    result["case_id"] = case.get("case_id", case.get("id", "unknown-case"))
    for name in fields:
        result[name] = None
    result.update({
        "status": "in_progress",
        "provenance": {},
        "sources": [],
        "uncertainties": ["Execution has not completed."],
        "changes": [],
        "output_contract": case.get("output_contract", {}),
    })
    return result


def decode_input(raw, rules):
    """Decode with recorded evidence; UTF-16 is checked again after decoding."""
    requested = rules.get("encoding", "auto")
    evidence = {"requested": requested, "bom": None, "post_decode_audit": {}}
    candidates = []
    if requested != "auto":
        candidates = [requested]
    elif raw.startswith(b"\xef\xbb\xbf"):
        candidates = ["utf-8-sig"]
        evidence["bom"] = "UTF-8"
    elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        candidates = ["utf-16"]
        evidence["bom"] = "UTF-16"
    else:
        # NUL distribution is strong evidence for BOM-less UTF-16 text.
        even_nul = raw[0::2].count(0) / max(1, len(raw[0::2]))
        odd_nul = raw[1::2].count(0) / max(1, len(raw[1::2]))
        if max(even_nul, odd_nul) > 0.20 and min(even_nul, odd_nul) < 0.05:
            candidates = ["utf-16-le" if even_nul < odd_nul else "utf-16-be"]
            evidence["nul_pattern"] = {"even": even_nul, "odd": odd_nul}
        else:
            candidates = ["utf-8"]
    errors = []
    for encoding in candidates:
        try:
            text = raw.decode(encoding, errors="strict")
            evidence["selected"] = encoding
            break
        except (UnicodeDecodeError, LookupError) as exc:
            errors.append(str(exc))
    else:
        # Legacy codecs are opt-in: an arbitrary byte sequence is not silently
        # declared to be Latin-1 or GB18030.
        if requested == "auto" and rules.get("allow_legacy_decode"):
            for encoding in ("gb18030", "big5"):
                try:
                    text = raw.decode(encoding, errors="strict")
                    evidence["selected"] = encoding
                    evidence["legacy_decode_approved"] = True
                    break
                except UnicodeDecodeError as exc:
                    errors.append(str(exc))
            else:
                raise ValueError("no approved decodable encoding: " + " | ".join(errors))
        else:
            raise ValueError("strict decoding failed: " + " | ".join(errors))
    audit = evidence["post_decode_audit"]
    audit["nul_count"] = text.count("\x00")
    audit["replacement_character_count"] = text.count("\ufffd")
    audit["control_characters"] = sorted({f"U+{ord(c):04X}" for c in text if unicodedata.category(c) == "Cc" and c not in "\t\n\r"})
    if audit["nul_count"] or audit["replacement_character_count"] or audit["control_characters"]:
        raise ValueError("post-decode audit failed: " + json.dumps(audit, ensure_ascii=False))
    if text.startswith("\ufeff"):
        text = text[1:]
        evidence["stripped_residual_bom"] = True
    evidence["character_count"] = len(text)
    return text, evidence


def choose_delimiter(text, requested=None):
    if requested:
        return requested, {"requested": requested, "automatic": False}
    candidates = [",", "\t", ";", "|"]
    scores = []
    for delimiter in candidates:
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
            widths = [len(r) for r in rows if r]
            if not widths:
                continue
            mode = max(set(widths), key=widths.count)
            consistency = widths.count(mode) / len(widths)
            scores.append((consistency, mode, -candidates.index(delimiter), delimiter))
        except csv.Error:
            continue
    if not scores:
        raise ValueError("no parseable delimiter")
    scores.sort(reverse=True)
    best = scores[0]
    if len(scores) > 1 and best[:2] == scores[1][:2] and best[2] == scores[1][2]:
        raise ValueError("ambiguous delimiter; declare rules.delimiter")
    return best[3], {"requested": None, "automatic": True, "score": {"consistency": best[0], "columns": best[1]}}


def normalize_text(value, operations):
    out = value
    for operation in operations:
        if operation == "nfkc":
            out = unicodedata.normalize("NFKC", out)
        elif operation == "strip":
            out = out.strip()
        elif operation == "collapse_whitespace":
            out = " ".join(out.split())
        elif operation == "casefold":
            out = out.casefold()
        else:
            raise ValueError("unknown text normalization: " + operation)
    return out


def decimal_text(value):
    if value == 0:
        return "0"
    return str(value)


def parse_decimal(token, field):
    """Parse a single numeric token without binary float or implicit rounding."""
    strip = field.get("strip", True)
    value = token.strip() if strip else token
    decimal_separator = field.get("decimal_separator", ".")
    if decimal_separator == ",":
        if "." in value:
            raise ValueError("both decimal separators present")
        value = value.replace(",", ".")
    else:
        separators = field.get("thousands_separators", [])
        for separator in separators:
            if separator in value:
                if separator == "," and not GROUP_RE.match(value):
                    raise ValueError("invalid thousands grouping")
                value = value.replace(separator, "")
    if not NUM_RE.match(value):
        raise ValueError("numeric grammar rejected token")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid Decimal") from exc
    if not number.is_finite():
        raise ValueError("nonfinite Decimal")
    mantissa = re.split(r"[eE]", value)[0].lstrip("+-")
    digits = mantissa.replace(".", "").replace(",", "")
    significant = len(digits.lstrip("0")) or (1 if number == 0 else 0)
    if "." in mantissa:
        significant = len(digits.lstrip("0")) or len(digits)
    exponent = int(value.lower().split("e")[1]) if "e" in value.lower() else None
    return number, {"significant_digits": significant, "decimal_exponent": number.as_tuple().exponent, "scientific_exponent": exponent}


def conversion_map(field):
    conversions = field.get("conversions", {})
    if isinstance(conversions, list):
        return {x["from"]: x for x in conversions}
    return conversions


def get_conversion(field, unit):
    target = field.get("target_unit", unit)
    if unit == target or not target:
        return target, Decimal("1"), Decimal("0"), "identity"
    item = conversion_map(field).get(unit)
    if item is None:
        raise ValueError("no explicit conversion for unit " + unit)
    if isinstance(item, str):
        item = {"scale": item}
    scale = Decimal(str(item.get("scale", "1")))
    offset = Decimal(str(item.get("offset", "0")))
    if not scale.is_finite() or not offset.is_finite() or scale == 0:
        raise ValueError("invalid affine conversion")
    return target, scale, offset, "affine"


def convert_quantity(number, field, scale, offset, component="absolute"):
    # Offsets belong to absolute quantities and to interval endpoints (both are
    # absolute values).  They never belong to a pm/difference/width component.
    # A field declared quantity_kind "pm" is an uncertainty column, so even a
    # bare scalar in it is a width and is scale-only.  Declare "difference"
    # (or "delta") for a scale-only span.
    kind = field.get("quantity_kind", "absolute")
    affine = component != "pm" and kind not in {"difference", "delta", "pm"}
    value = number * scale + offset if affine else number * scale
    return value, {"offset_applied": bool(affine and offset), "offset_ignored_for_interval_or_pm": bool(not affine and offset)}


def split_quantity(raw, field):
    """Return center/pm/range components; hyphens in signed numbers are safe."""
    value = raw.strip() if field.get("strip", True) else raw
    if "±" in value or "+/-" in value:
        parts = re.split(r"\s*(?:±|\+/-)\s*", value, maxsplit=1)
        if len(parts) == 2:
            return {"center": parts[0], "pm": parts[1]}
    for separator in ("..", "–", "—"):
        if separator in value:
            parts = value.split(separator, 1)
            return {"low": parts[0], "high": parts[1]}
    match = re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s+to\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$", value, re.I)
    if match:
        return {"low": match.group(1), "high": match.group(2)}
    return {"center": value}


def csv_write(path, fieldnames, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def artifact_hashes(output, names):
    return {name: sha256((Path(output) / name).read_bytes()) for name in names if (Path(output) / name).is_file()}


def field_value(name, quality, artifacts, analysis, chart, result, summary=None):
    low = name.lower()
    if name == "case_id":
        return result["case_id"]
    if low == "status":
        return result["status"]
    if low in {"source", "sources", "provenance", "input_provenance", "source_refs", "input_sources"}:
        return result.get("provenance", {})
    if low in {"uncertainty", "uncertainties", "limitations"} or "uncertain" in low:
        return result.get("uncertainties", [])
    if low in {"changes", "change_log", "changelog"} or "change" in low:
        return result.get("changes", [])
    if "dedup" in low or "duplicate" in low:
        return "dedupe_report.json"
    if low in {"quality", "quality_summary", "quality_report", "quality_json", "missing_report", "anomaly_report", "qc_report", "qc_summary", "qc", "anomalies", "missing"} or low.endswith("_quality"):
        return quality
    if low in {"outputs", "artifacts", "files", "output_files"}:
        return {name: name for name in artifacts}
    if low in {"summary", "conclusion", "conclusions", "findings", "key_findings"}:
        return summary if summary is not None else {
            "status": result.get("status"),
            "input_rows": quality.get("input_rows"),
            "cleaned_rows": quality.get("cleaned_rows"),
            "archived_rows": quality.get("archived_exact_duplicate_rows"),
            "conflict_groups": quality.get("conflict_groups"),
            "review_cells": sum(x.get("review_cells", 0) for x in quality.get("fields", {}).values()),
        }
    if "chart" in low or "figure" in low or "visual" in low:
        return chart
    if any(x in low for x in ("analysis", "statistic", "assumption", "readiness")):
        return analysis
    if any(x in low for x in ("ledger", "cell", "audit", "reconciliation", "trace")):
        return "cell_ledger.jsonl"
    if "report" in low:
        return "quality_report.md"
    if any(x in low for x in ("clean", "table", "data")):
        return "cleaned.csv"
    if "code" in low or "script" in low:
        return "fidelity_clean.py"
    if "output" in low:
        return "cleaned.csv"
    return None


def run(args):
    STAGE["name"] = "init"
    # Precision is explicit and overflow/rounding is never silently accepted.
    # A rule can request more precision, but cannot disable the inexact guard.
    output = Path(args.output)
    work = Path(args.work)
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    protected = {Path(args.table).resolve(), Path(args.case).resolve(), Path(args.rules).resolve()}
    if any((output / name).resolve() in protected for name in MANAGED_OUTPUTS):
        raise ValueError("an input path collides with a managed output artifact")
    # Never leave a previous successful table beside a new failed result.  This
    # runs before reading case/rules so malformed inputs also clear stale files.
    for name in MANAGED_OUTPUTS:
        path = output / name
        if path.is_file():
            path.unlink()
    STAGE["name"] = "read_case_rules"
    getcontext().prec = max(50, int(rules_precision(args)))
    getcontext().Emax = MAX_EMAX
    getcontext().Emin = MIN_EMIN
    case = read_json(args.case)
    rules = read_json(args.rules)
    result = initial_result(case)
    write_json(output / "result.json", result)
    STAGE["name"] = "validate_rules"
    validate_rules(rules)
    STAGE["name"] = "read_table"
    raw = Path(args.table).read_bytes()
    raw_hash = sha256(raw)
    if rules.get("input_sha256") and rules["input_sha256"] != raw_hash:
        raise ValueError("input_sha256 does not match original bytes")
    if rules.get("case_id") and rules["case_id"] != result["case_id"]:
        raise ValueError("rules.case_id does not match case_id")
    text, decode_evidence = decode_input(raw, rules)
    delimiter, delimiter_evidence = choose_delimiter(text, rules.get("delimiter"))
    raw_records = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    indexed_records = [(index, row) for index, row in enumerate(raw_records, 1) if row and any(cell != "" for cell in row)]
    blank_records_skipped = len(raw_records) - len(indexed_records)
    if not indexed_records:
        raise ValueError("empty table")
    header_index, headers = indexed_records[0]
    if any(not h for h in headers) or len(set(headers)) != len(headers):
        raise ValueError("empty or duplicate header")
    body = indexed_records[1:]
    if not body:
        raise ValueError("table has no data rows")
    if any(len(row) != len(headers) for _, row in body):
        raise ValueError("ragged rows are not silently repaired")
    validate_rules_columns(rules, headers)
    columns = rules.get("columns", {})
    generated = []
    for name, field in columns.items():
        if field.get("kind", "decimal") == "text":
            generated.append(name + "__normalized")
        else:
            generated.extend(name + suffix for suffix in ("__value", "__unit", "__status", "__qc", "__review", "__lod_limit", "__pm", "__interval_low", "__interval_high", "__scale", "__offset", "__significant_digits", "__decimal_exponent", "__scientific_exponent"))
    generated += ["__source_row", "__duplicate_group", "__duplicate_status"]
    collisions = set(headers) & set(generated)
    if collisions:
        raise ValueError("derived/source column collision: " + repr(sorted(collisions)))
    unit_columns = {
        field["unit_column"]
        for field in columns.values()
        if field.get("kind", "decimal") != "text" and field.get("unit_column")
    }
    source_cells = []
    cell_ledger = []
    states = []
    reviews = []
    changes = []
    for row_number, values in body:
        raw_row = OrderedDict(zip(headers, values))
        derived = OrderedDict(raw_row)
        derived["__source_row"] = str(row_number)
        state = {"source_row": row_number, "raw": raw_row, "derived": derived, "fields": {}}
        for column, raw_value in raw_row.items():
            source_cells.append({"source_row": row_number, "column": column, "raw": raw_value})
        for column, field in columns.items():
            raw_value = raw_row[column]
            entry = {"source_row": row_number, "column": column, "raw": raw_value, "action": "preserved_source"}
            if field.get("kind", "decimal") == "text":
                normalized = normalize_text(raw_value, field.get("normalize", []))
                derived[column + "__normalized"] = normalized
                entry["normalized"] = normalized
                state["fields"][column] = {"normalized": normalized}
                cell_ledger.append(entry)
                continue
            for suffix in ("__value", "__unit", "__status", "__qc", "__review", "__lod_limit", "__pm", "__interval_low", "__interval_high", "__scale", "__offset", "__significant_digits", "__decimal_exponent", "__scientific_exponent"):
                derived[column + suffix] = ""
            token = raw_value.strip() if field.get("strip", True) else raw_value
            missing = field.get("missing_tokens", {})
            if token in missing:
                reason = missing[token]
                derived[column + "__status"] = "missing:" + str(reason)
                entry.update(action="classified_missing", reason=reason)
                state["fields"][column] = {"status": "missing", "reason": reason, "missing": True}
                cell_ledger.append(entry)
                continue
            if token == "" and field.get("blank_missing", False):
                derived[column + "__status"] = "missing:blank"
                entry.update(action="classified_missing", reason="blank")
                state["fields"][column] = {"status": "missing", "reason": "blank", "missing": True}
                cell_ledger.append(entry)
                continue
            lod_prefixes = field.get("lod_prefixes", [])
            lod_prefix = next((p for p in lod_prefixes if token.startswith(p)), None)
            lod_limit_raw = token[len(lod_prefix):].strip() if lod_prefix is not None else None
            token_for_parse = lod_limit_raw if lod_prefix is not None else token
            try:
                getcontext().clear_flags()
                unit_column = field.get("unit_column")
                raw_unit = raw_row[unit_column] if unit_column else field.get("unit", field.get("target_unit", ""))
                unit_ops = field.get("unit_normalize", ["strip", "nfkc"])
                unit = normalize_text(str(raw_unit), unit_ops)
                unit_missing_tokens = [normalize_text(str(x), unit_ops) for x in field.get("unit_missing_tokens", [])]
                if not unit or unit in unit_missing_tokens:
                    raise ValueError("missing or sentinel unit; value is not treated as target-unit zero")
                target, scale, offset, conversion = get_conversion(field, unit)
                if field.get("unit_required", True) and not target:
                    raise ValueError("no target unit declared for required unit conversion")
                expected_type = field.get("data_type", "number")
                if lod_prefix is not None:
                    if lod_limit_raw == "":
                        raise ValueError("empty LOD limit literal")
                    try:
                        lod_number, lod_meta = parse_decimal(lod_limit_raw, field)
                    except ValueError:
                        if re.match(r"^[+\-.\d]", lod_limit_raw):
                            raise
                        # Symbolic LOD (for example <LOD): classify it explicitly,
                        # keep the literal as the limit description and never
                        # invent a numeric value or a LOD/2 estimate.
                        derived[column + "__status"] = "below_lod"
                        derived[column + "__unit"] = target
                        derived[column + "__scale"] = decimal_text(scale)
                        derived[column + "__offset"] = decimal_text(offset)
                        derived[column + "__lod_limit"] = lod_limit_raw
                        entry.update(action="classified_lod", raw_unit=raw_unit, unit=unit, target_unit=target, scale=decimal_text(scale), offset=decimal_text(offset), lod=True, lod_limit_raw=lod_limit_raw, lod_limit=lod_limit_raw, lod_limit_numeric=False, qc_flags=[], qc_limits=field.get("qc", {}), metadata={})
                        state["fields"][column] = {"status": "below_lod", "value": "", "unit": target, "lod_limit": lod_limit_raw, "qc": [], "review": "", "missing": False}
                        changes.append({"source_row": row_number, "column": column, "raw": raw_value, "action": "below_lod", "unit": unit, "target_unit": target, "scale": decimal_text(scale), "offset": decimal_text(offset), "lod_limit": lod_limit_raw})
                        cell_ledger.append(entry)
                        continue
                    if expected_type == "integer" and lod_number != lod_number.to_integral_value():
                        raise ValueError("non-integral value for integer field")
                    lod_value, lod_affine = convert_quantity(lod_number, field, scale, offset, "absolute")
                    if getcontext().flags[Inexact] or getcontext().flags[Rounded]:
                        raise ValueError("decimal conversion would lose precision; increase decimal_precision")
                    derived[column + "__status"] = "below_lod"
                    derived[column + "__unit"] = target
                    derived[column + "__scale"] = decimal_text(scale)
                    derived[column + "__offset"] = decimal_text(offset)
                    derived[column + "__lod_limit"] = decimal_text(lod_value)
                    entry.update(action="classified_lod", raw_unit=raw_unit, unit=unit, target_unit=target, scale=decimal_text(scale), offset=decimal_text(offset), lod=True, lod_limit_raw=lod_limit_raw, lod_limit=decimal_text(lod_value), lod_limit_numeric=True, source_components={"lod": decimal_text(lod_number)}, converted_components={"lod": decimal_text(lod_value)}, metadata={"lod": {**lod_meta, **lod_affine}}, qc_flags=[], qc_limits=field.get("qc", {}), affine_note="")
                    state["fields"][column] = {"status": "below_lod", "value": "", "unit": target, "lod_limit": decimal_text(lod_value), "qc": [], "review": "", "missing": False}
                    changes.append({"source_row": row_number, "column": column, "raw": raw_value, "action": "below_lod", "unit": unit, "target_unit": target, "scale": decimal_text(scale), "offset": decimal_text(offset), "lod_limit": decimal_text(lod_value)})
                    cell_ledger.append(entry)
                    continue
                components = split_quantity(token_for_parse, field)
                parsed = {key: parse_decimal(value, field) for key, value in components.items()}
                if expected_type == "integer" and any(number != number.to_integral_value() for number, _ in parsed.values()):
                    raise ValueError("non-integral value for integer field")
                converted = {}
                metadata = {}
                for component, (number, meta) in parsed.items():
                    value, affine_info = convert_quantity(number, field, scale, offset, component)
                    converted[component] = value
                    metadata[component] = {**meta, **affine_info}
                if getcontext().flags[Inexact] or getcontext().flags[Rounded]:
                    raise ValueError("decimal conversion would lose precision; increase decimal_precision")
                if "low" in converted and "high" in converted and converted["low"] > converted["high"]:
                    raise ValueError("inverted interval endpoints")
                if "pm" in converted and converted["pm"] < 0:
                    raise ValueError("negative plus-minus uncertainty")
                center = converted.get("center")
                derived[column + "__value"] = decimal_text(center) if center is not None else ""
                derived[column + "__unit"] = target
                derived[column + "__scale"] = decimal_text(scale)
                derived[column + "__offset"] = decimal_text(offset)
                derived[column + "__status"] = "observed"
                if "pm" in converted:
                    derived[column + "__pm"] = decimal_text(converted["pm"])
                if "low" in converted:
                    derived[column + "__interval_low"] = decimal_text(converted["low"])
                    derived[column + "__interval_high"] = decimal_text(converted["high"])
                center_meta = metadata.get("center", {})
                derived[column + "__significant_digits"] = str(center_meta.get("significant_digits", ""))
                derived[column + "__decimal_exponent"] = str(center_meta.get("decimal_exponent", ""))
                scientific_exponent = center_meta.get("scientific_exponent")
                derived[column + "__scientific_exponent"] = "" if scientific_exponent is None else str(scientific_exponent)
                qc_flags = []
                qc = field.get("qc", {})
                qc_values = [converted[k] for k in ("center", "low", "high") if k in converted]
                if qc_values:
                    if "min" in qc and any(value < Decimal(str(qc["min"])) for value in qc_values):
                        qc_flags.append("below_min")
                    if "max" in qc and any(value > Decimal(str(qc["max"])) for value in qc_values):
                        qc_flags.append("above_max")
                derived[column + "__qc"] = ";".join(qc_flags)
                affine_note = "offset_not_applied_to_interval_or_pm" if any(x.get("offset_ignored_for_interval_or_pm") for x in metadata.values()) else ""
                derived[column + "__review"] = ""
                entry.update(action="converted" if conversion != "identity" else "parsed", raw_unit=raw_unit, unit=unit, target_unit=target, normalized=derived[column + "__value"], source_components={key: decimal_text(number) for key, (number, _) in parsed.items()}, converted_components={key: decimal_text(value) for key, value in converted.items()}, scale=decimal_text(scale), offset=decimal_text(offset), qc_flags=qc_flags, qc_limits=qc, lod=False, affine_note=affine_note, metadata=metadata)
                state["fields"][column] = {"status": "observed", "value": derived[column + "__value"], "unit": target, "qc": qc_flags, "review": "", "missing": False}
                if conversion != "identity":
                    changes.append({"source_row": row_number, "column": column, "raw": raw_value, "unit": unit, "target_unit": target, "scale": decimal_text(scale), "offset": decimal_text(offset), "value": derived[column + "__value"]})
            except (ValueError, InvalidOperation) as exc:
                issue = str(exc)
                derived[column + "__status"] = "invalid_or_unresolved"
                derived[column + "__review"] = issue
                entry.update(action="quarantined_value", issue=issue)
                if lod_prefix is not None:
                    entry.update(lod=True, lod_limit_raw=lod_limit_raw)
                state["fields"][column] = {"status": "review", "review": issue, "missing": False}
                reviews.append({"source_row": row_number, "column": column, "raw": raw_value, "issue": issue})
            cell_ledger.append(entry)
        states.append(state)
    # Canonical group IDs do not depend on input row order. Conflicting groups
    # are never reduced to a majority or an arbitrary winner.
    dedupe = rules.get("dedupe", {})
    key_columns = dedupe.get("key", [])
    if not isinstance(key_columns, list) or any(not isinstance(key, str) for key in key_columns):
        raise ValueError("dedupe.key must be a list of source column names")
    if any(key not in headers for key in key_columns):
        raise ValueError("dedupe key is not a source column")
    compare_columns = dedupe.get("compare", headers)
    if not isinstance(compare_columns, list) or any(column not in headers for column in compare_columns):
        raise ValueError("dedupe.compare must list existing source columns")
    for tolerance in dedupe.get("near_duplicates", []):
        if tolerance.get("column") not in compare_columns:
            raise ValueError("near-duplicate tolerance column is not compared")
        if Decimal(str(tolerance.get("absolute_tolerance", "0"))) < 0 or Decimal(str(tolerance.get("relative_tolerance", "0"))) < 0:
            raise ValueError("near-duplicate tolerances must be nonnegative")
    groups = defaultdict(list)
    if key_columns:
        for state in states:
            raw_row = state["raw"]
            key_values = []
            for key in key_columns:
                field = columns.get(key, {})
                key_values.append(normalize_text(raw_row[key], field.get("normalize", ["strip", "nfkc", "casefold"])))
            key_literal = json.dumps(key_values, ensure_ascii=False, separators=(",", ":"))
            state["key"] = key_literal
            groups[key_literal].append(state)
    else:
        # No declared primary key means duplicate detection was not requested:
        # do not lump all rows into one artificial group or quarantine them.
        for state in states:
            state["derived"]["__duplicate_group"] = ""
            state["derived"]["__duplicate_status"] = "not_checked"
    duplicate_groups = 0
    conflict_groups = 0
    normalized_duplicate_groups = 0
    archived = []
    quarantine = []
    dedupe_report = []

    def comparison_payload(state, column):
        raw = state["raw"].get(column, "")
        if not dedupe.get("compare_normalized"):
            return raw
        field = columns.get(column, {})
        # A unit column participates through the target units of the decimal
        # fields it feeds, even when the unit column itself is configured as
        # text.  Thus 1000 ug/L and 1 mg/L normalize to the same quantity
        # instead of conflicting on the raw unit spelling.
        if column in unit_columns:
            dependent = [
                [name, state["derived"].get(name + "__unit", ""), state["derived"].get(name + "__status", "")]
                for name, spec in columns.items()
                if spec.get("kind", "decimal") != "text" and spec.get("unit_column") == column
            ]
            if dependent:
                return ["units", sorted(dependent)]
        if field.get("kind", "decimal") == "text":
            return state["derived"].get(column + "__normalized", raw)
        status = state["derived"].get(column + "__status", "")
        if status == "observed":
            return ["observed", canonical_decimal(state["derived"].get(column + "__value", "")),
                    state["derived"].get(column + "__unit", ""),
                    canonical_decimal(state["derived"].get(column + "__pm", "")) if state["derived"].get(column + "__pm", "") else "",
                    canonical_decimal(state["derived"].get(column + "__interval_low", "")) if state["derived"].get(column + "__interval_low", "") else "",
                    canonical_decimal(state["derived"].get(column + "__interval_high", "")) if state["derived"].get(column + "__interval_high", "") else ""]
        if status == "below_lod":
            limit = state["derived"].get(column + "__lod_limit", "")
            return ["below_lod", canonical_decimal(limit) if re.match(r"^[+\-.\d]", limit) else limit]
        if status.startswith("missing:"):
            return [status]
        return [status, raw, state["derived"].get(column + "__review", "")]

    def near_equivalent(members):
        """Return (equivalent, differing_columns) using explicit tolerances only."""
        tolerances = {x["column"]: x for x in dedupe.get("near_duplicates", [])}
        differing = []
        hard = []
        for column in compare_columns:
            values = [comparison_payload(s, column) for s in members]
            if all(value == values[0] for value in values[1:]):
                continue
            differing.append(column)
            if not tolerances:
                hard.append(column)
                continue
            tolerance = tolerances.get(column)
            if tolerance is None or not all(isinstance(v, list) and len(v) == 6 and v[0] == "observed" and v[1] for v in values):
                hard.append(column)
                continue
            try:
                numbers = [Decimal(v[1]) for v in values]
                absolute = Decimal(str(tolerance.get("absolute_tolerance", "0")))
                relative = Decimal(str(tolerance.get("relative_tolerance", "0")))
            except (InvalidOperation, ValueError):
                hard.append(column)
                continue
            largest = max(abs(number) for number in numbers)
            if max(numbers) - min(numbers) > max(absolute, relative * largest):
                hard.append(column)
        return not hard, differing

    for key_literal, members in groups.items():
        group_id = sha256(key_literal.encode("utf-8"))[:16] if key_columns else ""
        missing_key = key_columns and any(not normalize_text(s["raw"][key], columns.get(key, {}).get("normalize", ["strip", "nfkc", "casefold"])) for s in members for key in key_columns)
        if missing_key:
            reviews.append({"issue": "missing_dedupe_key", "group_id": group_id, "source_rows": [s["source_row"] for s in members]})
            for state in members:
                state["derived"]["__duplicate_group"] = group_id
                state["derived"]["__duplicate_status"] = "missing_key_retained"
            dedupe_report.append({"group_id": group_id, "source_rows": [s["source_row"] for s in members], "decision": "retain_all", "reason": "missing_dedupe_key", "differing_columns": key_columns})
            continue
        if key_columns and len(members) > 1:
            duplicate_groups += 1
        payloads = {}
        for state in members:
            payload = [comparison_payload(state, c) for c in compare_columns]
            payloads[state["source_row"]] = payload
            fingerprint = sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            state["derived"]["__duplicate_group"] = group_id
        distinct = {json.dumps(payload, ensure_ascii=False, separators=(",", ":")) for payload in payloads.values()}
        equivalent = len(distinct) == 1
        differing = []
        if not equivalent and dedupe.get("compare_normalized"):
            equivalent, differing = near_equivalent(members)
        conflict = not equivalent
        if conflict:
            conflict_groups += 1
            if not differing:
                differing = [column for column in compare_columns if len({json.dumps(payloads[s["source_row"]][compare_columns.index(column)], ensure_ascii=False, separators=(",", ":")) for s in members}) > 1]
            reviews.append({"issue": "conflicting_duplicate_group", "group_id": group_id, "source_rows": [s["source_row"] for s in members]})
            for state in members:
                state["derived"]["__duplicate_status"] = "conflict_retained"
                quarantine.append(state)
            dedupe_report.append({"group_id": group_id, "source_rows": [s["source_row"] for s in members], "decision": "retain_all", "reason": "conflicting_payload", "differing_columns": differing, "payload_sha256": {str(s["source_row"]): sha256(json.dumps(payloads[s["source_row"]], ensure_ascii=False, separators=(",", ":")).encode("utf-8")) for s in members}})
        elif key_columns and len(members) > 1:
            # Choose by canonical raw bytes rather than arrival order. Thus a
            # reordered table keeps the same representative scientific payload.
            def representative_key(state):
                return sha256(json.dumps(state["raw"], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            ordered = sorted(members, key=lambda s: (representative_key(s), s["source_row"]))
            normalized_duplicate = len({json.dumps(s["raw"], ensure_ascii=False, separators=(",", ":")) for s in members}) > 1
            if normalized_duplicate:
                normalized_duplicate_groups += 1
            for index, state in enumerate(ordered):
                status = "normalized_duplicate_archived" if normalized_duplicate else "exact_archived"
                state["derived"]["__duplicate_status"] = status if index else status.replace("archived", "kept")
                if index:
                    archived.append(state)
            dedupe_report.append({"group_id": group_id, "source_rows": [s["source_row"] for s in ordered], "kept_source_row": ordered[0]["source_row"], "kept_payload_sha256": representative_key(ordered[0]), "decision": "archive_redundant", "reason": "explicit_normalized_equivalence" if normalized_duplicate else "exact_payload_equality", "differing_columns": differing, "tolerances": dedupe.get("near_duplicates", []) if differing or normalized_duplicate else [], "equivalence_basis": "raw_payload_equality" if not normalized_duplicate else "derived_key_equality_with_explicit_tolerances"})
        else:
            for state in members:
                state["derived"]["__duplicate_status"] = "unique" if key_columns else "not_checked"
            if key_columns:
                dedupe_report.append({"group_id": group_id, "source_rows": [s["source_row"] for s in members], "decision": "keep", "reason": "unique_key"})
    cleaned_states = [state for state in states if state not in archived]
    fieldnames = headers + [x for x in generated if x not in headers]
    csv_write(output / "cleaned.csv", fieldnames, [s["derived"] for s in cleaned_states])
    csv_write(output / "duplicate_archive.csv", fieldnames, [s["derived"] for s in archived])
    csv_write(output / "quarantine.csv", fieldnames, [s["derived"] for s in quarantine])
    write_json(output / "dedupe_report.json", dedupe_report)
    write_jsonl(output / "source_cells.jsonl", source_cells)
    write_jsonl(output / "cell_ledger.jsonl", cell_ledger)
    write_jsonl(work / "source_cells.snapshot.jsonl", source_cells)
    field_quality = {}
    for column, field in columns.items():
        entries = [s["fields"].get(column, {}) for s in states]
        field_quality[column] = {
            "input_cells": len(entries),
            "missing_cells": sum(x.get("status") == "missing" for x in entries),
            "observed_cells": sum(x.get("status") == "observed" for x in entries),
            "lod_cells": sum(x.get("status") == "below_lod" for x in entries),
            "lod_numeric_limit_cells": sum(x.get("status") == "below_lod" and bool(x.get("lod_limit")) and re.match(r"^[+\-.\d]", str(x.get("lod_limit"))) is not None for x in entries),
            "lod_symbolic_limit_cells": sum(x.get("status") == "below_lod" and not (bool(x.get("lod_limit")) and re.match(r"^[+\-.\d]", str(x.get("lod_limit"))) is not None) for x in entries),
            "invalid_cells": sum(x.get("status") == "review" for x in entries),
            "qc_flagged_cells": sum(bool(x.get("qc")) for x in entries),
            "review_cells": sum(bool(x.get("review")) or x.get("status") == "review" for x in entries),
            "converted_cells": sum(item.get("action") == "converted" for item in cell_ledger if item["column"] == column),
            "derived_type": "text" if field.get("kind", "decimal") == "text" else field.get("data_type", "number"),
        }
        if field.get("kind", "decimal") != "text":
            field_quality[column]["target_units"] = sorted({x.get("unit") for x in entries if x.get("unit")})
            field_quality[column]["raw_units"] = sorted({item.get("unit") for item in cell_ledger if item["column"] == column and item.get("unit")})
    quality = {
        "status": "partial" if reviews else "success",
        "input_rows": len(states),
        "input_columns": len(headers),
        "blank_records_skipped": blank_records_skipped,
        "cleaned_rows": len(cleaned_states),
        "archived_exact_duplicate_rows": len(archived),
        "quarantine_rows_subset": len(quarantine),
        "duplicate_groups": duplicate_groups,
        "normalized_duplicate_groups": normalized_duplicate_groups,
        "conflict_groups": conflict_groups,
        "missing_key_rows": sum(s["derived"]["__duplicate_status"] == "missing_key_retained" for s in states),
        "row_conservation": len(cleaned_states) + len(archived) == len(states),
        "fields": field_quality,
        "review_items": reviews,
        "unconfigured_columns": [column for column in headers if column not in columns],
        "denominator_note": "Field counts use all original rows; quarantine is a non-additive subset of cleaned rows.",
        "row_number_note": "source_row is the 1-based CSV record ordinal including the header; completely empty records are skipped and counted in blank_records_skipped.",
    }
    analysis = {
        "dataset_kind": "published aggregate transcription; not individual-level observations",
        "imputation": "none",
        "population_inference": "not performed",
        "usable_numeric_cells": {c: sum(bool(s["derived"].get(c + "__value") or s["derived"].get(c + "__interval_low")) for s in cleaned_states) for c, f in columns.items() if f.get("kind", "decimal") != "text"},
        "target_units": {c: f.get("target_unit", "") for c, f in columns.items() if f.get("kind", "decimal") != "text"},
        "rows_with_qc_flags": sum(any(s["fields"].get(c, {}).get("qc") for c in columns if columns[c].get("kind", "decimal") != "text") for s in cleaned_states),
        "rows_with_any_review": sum(any(s["fields"].get(c, {}).get("status") == "review" for c in columns if columns[c].get("kind", "decimal") != "text") for s in states),
        "assumptions": ["Only explicitly configured rules were applied.", "QC flags and conflicting keys remain visible.", "A statistical test or distribution plot requires an appropriate observational unit and is not inferred here."],
    }
    chart = {
        "status": "specification_only",
        "recommended": "Field-level missing/QC counts as a bar chart; use a distribution chart only for a justified observational unit.",
        "data_source": "quality.json",
        "not_a_rendered_figure": True,
    }
    write_json(output / "quality.json", quality)
    write_json(output / "analysis_readiness.json", analysis)
    write_json(output / "chart_spec.json", chart)
    report_lines = ["# Source-fidelity quality report", "", "Status and counts are computed from the emitted artifacts of this run, not typed by hand.", "", f"- Status: {quality['status']}", f"- Input rows: {len(states)}", f"- Blank records skipped (all cells empty): {blank_records_skipped}", f"- Cleaned rows: {len(cleaned_states)}", f"- Redundant duplicate rows archived: {len(archived)}", f"- Normalized duplicate groups: {normalized_duplicate_groups}", f"- Conflict groups retained for review: {conflict_groups}", f"- Rows retained for missing dedupe key: {quality['missing_key_rows']}", f"- Unresolved cell/group reviews: {len(reviews)}", f"- Unconfigured source columns preserved verbatim: {len(quality['unconfigured_columns'])}", "", "| Field | Missing | LOD | Invalid | QC flagged | Converted | Review |", "|---|---:|---:|---:|---:|---:|---:|"]
    for column, item in field_quality.items():
        report_lines.append(f"| {column} | {item['missing_cells']} | {item['lod_cells']} | {item['invalid_cells']} | {item['qc_flagged_cells']} | {item['converted_cells']} | {item['review_cells']} |")
    report_lines += ["", "No missing or invalid source value was imputed. Original columns and source_cells.jsonl retain the literal inputs.", "QC flags are annotations, not automatic deletion or capping."]
    (output / "quality_report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    manifest = {
        "input": {"path": str(Path(args.table).resolve()), "sha256": raw_hash, "bytes": len(raw), "first16_hex": raw[:16].hex()},
        "case_path": str(Path(args.case).resolve()),
        "rules_path": str(Path(args.rules).resolve()),
        "case_sha256": sha256(Path(args.case).read_bytes()),
        "rules_sha256": sha256(Path(args.rules).read_bytes()),
        "script_path": str(Path(__file__).resolve()),
        "script_sha256": sha256(Path(__file__).read_bytes()),
        "skill_revision": "r2",
        "decode": decode_evidence,
        "delimiter": delimiter_evidence,
        "line_endings": {"crlf": text.count("\r\n"), "lf": text.count("\n") - text.count("\r\n"), "cr": text.count("\r") - text.count("\r\n")},
        "header_record_index": header_index,
        "blank_records_skipped": blank_records_skipped,
        "record_ordinal_convention": "1-based CSV record ordinal including the header (header=1); empty records are skipped, data order is preserved",
        "unconfigured_columns": [column for column in headers if column not in columns],
        "rule_annotations": {key: rules[key] for key in rules if key in ANNOTATION_KEYS or str(key).startswith("_")},
        "source_snapshot": str(work / "source_cells.snapshot.jsonl"),
        "runtime": {"python": sys.version.split()[0], "dependencies": "Python standard library only", "random_seed": None, "decimal_precision": getcontext().prec, "inexact_conversion_guard": True},
    }
    write_json(output / "run_manifest.json", manifest)
    artifacts = artifact_hashes(output, ["cleaned.csv", "duplicate_archive.csv", "quarantine.csv", "dedupe_report.json", "source_cells.jsonl", "cell_ledger.jsonl", "quality.json", "quality_report.md", "analysis_readiness.json", "chart_spec.json", "run_manifest.json"])
    unresolved_contract = [name for name in contract_fields(case.get("output_contract", {})) if field_value(name, quality, artifacts, analysis, chart, result, None) is None]
    result["status"] = "partial" if reviews or unresolved_contract else "success"
    summary = {
        "status": result["status"],
        "input_rows": len(states),
        "cleaned_rows": len(cleaned_states),
        "archived_rows": len(archived),
        "quarantine_rows": len(quarantine),
        "conflict_groups": conflict_groups,
        "review_cells": sum(x.get("review_cells", 0) for x in field_quality.values()),
        "unresolved_contract_fields": unresolved_contract,
        "headline": "Explicit-rule cleaning completed; no imputation or population inference was performed.",
    }
    result["summary"] = summary
    result["provenance"] = {"case_id": result["case_id"], "input_sha256": raw_hash, "input_bytes": len(raw), "rules_sha256": manifest["rules_sha256"], "case_sha256": manifest["case_sha256"], "script_sha256": manifest["script_sha256"], "decode": decode_evidence, "delimiter": delimiter_evidence, "manifest": "run_manifest.json", "source_row_convention": manifest["record_ordinal_convention"]}
    result["sources"] = [{"path": str(Path(args.table).resolve()), "sha256": raw_hash, "role": "original table"}, {"path": str(Path(args.rules).resolve()), "sha256": manifest["rules_sha256"], "role": "explicit field rules"}]
    result["uncertainties"] = reviews + (["Output contract fields without a generic artifact mapping were left null: " + ", ".join(unresolved_contract)] if unresolved_contract else [])
    result["changes"] = changes + [
        {"action": "classify_missing", "cells": sum(x.get("missing_cells", 0) for x in field_quality.values())},
        {"action": "classify_lod", "cells": sum(x.get("lod_cells", 0) for x in field_quality.values()), "symbolic_limits": sum(x.get("lod_symbolic_limit_cells", 0) for x in field_quality.values())},
        {"action": "flag_qc", "cells": sum(x.get("qc_flagged_cells", 0) for x in field_quality.values())},
        {"action": "deduplicate", "duplicate_groups": duplicate_groups, "archived_rows": len(archived), "conflict_groups": conflict_groups},
        {"action": "not_performed", "operation": "imputation/population inference"},
    ]
    result["quality_summary"] = quality
    result["analysis_readiness"] = analysis
    result["artifacts"] = artifacts
    result["output_files"] = sorted(artifacts)
    result["run"] = {"decode_evidence": decode_evidence, "delimiter_evidence": delimiter_evidence, "review_count": len(reviews), "blank_records_skipped": blank_records_skipped, "record_ordinal_convention": manifest["record_ordinal_convention"], "skill_revision": "r2"}
    result["scripts"] = {"cleaner": str(Path(__file__).resolve()), "verifier": str(Path(__file__).with_name("verify_fidelity.py").resolve())}
    for name in contract_fields(case.get("output_contract", {})):
        value = field_value(name, quality, artifacts, analysis, chart, result, summary)
        if name not in {"status", "provenance", "sources", "uncertainties", "changes", "quality_summary", "analysis_readiness"}:
            result[name] = value
    if unresolved_contract:
        result["status"] = "partial"
    result["uncertainty"] = result["uncertainties"]
    write_json(output / "result.json", result)
    print(json.dumps({"status": result["status"], "rows": len(states), "reviews": len(reviews), "output": str(output)}, ensure_ascii=False))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--rules", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as exc:
        # Preserve a machine-readable failed result even for a precondition or
        # decoding error.  The original input is never overwritten.
        output = Path(args.output)
        protected = {Path(args.table).resolve(), Path(args.case).resolve(), Path(args.rules).resolve()}
        if (output / "result.json").resolve() in protected:
            print("error: refusing to overwrite an input with result.json", file=sys.stderr)
            return 2
        try:
            case = read_json(args.case)
            result = initial_result(case)
        except Exception:
            result = initial_result({"case_id": "unknown-case", "output_contract": {}})
            result["uncertainties"] = ["case.json could not be read; result.json is a minimal failure record."]
        result["status"] = "failed"
        result["stage"] = STAGE["name"]
        result["error_type"] = type(exc).__name__
        result["uncertainties"] = [str(exc)]
        result["uncertainty"] = result["uncertainties"]
        result["errors"] = [str(exc)]
        for name in ("cleaned.csv", "duplicate_archive.csv", "quarantine.csv", "dedupe_report.json", "source_cells.jsonl", "cell_ledger.jsonl", "quality.json", "quality_report.md", "analysis_readiness.json", "chart_spec.json", "run_manifest.json", "verification.json"):
            stale = output / name
            if stale.is_file():
                stale.unlink()
        try:
            write_json(output / "result.json", result)
        except Exception:
            pass
        print("error: " + str(exc), file=sys.stderr)
    return 2


def rules_precision(args):
    try:
        return int(read_json(args.rules).get("decimal_precision", 50))
    except (OSError, ValueError, TypeError):
        return 50


if __name__ == "__main__":
    sys.exit(main())
