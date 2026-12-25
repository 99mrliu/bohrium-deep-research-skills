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
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

CONTROL = {"type", "properties", "required", "items", "additionalProperties", "$schema"}
NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
GROUP_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?(?:[eE][+-]?\d+)?$")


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
    # Offsets belong to absolute quantities, never to an interval width or pm.
    kind = field.get("quantity_kind", "absolute")
    affine = component == "absolute" and kind == "absolute"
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
    match = re.match(r"^\s*(\d+(?:\.\d+)?)\s+to\s+(\d+(?:\.\d+)?)\s*$", value, re.I)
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


def field_value(name, quality, artifacts, analysis, chart, result):
    low = name.lower()
    if name == "case_id":
        return result["case_id"]
    if low == "status":
        return result["status"]
    if low in {"source", "sources", "provenance", "input_provenance"}:
        return result.get("provenance", {})
    if low in {"uncertainty", "uncertainties", "limitations"}:
        return result.get("uncertainties", [])
    if low in {"changes", "change_log", "changelog"}:
        return result.get("changes", [])
    if low in {"quality", "quality_summary", "quality_report", "quality_json"}:
        return quality
    if low in {"outputs", "artifacts", "files", "output_files"}:
        return {name: name for name in artifacts}
    if "chart" in low or "figure" in low or "visual" in low:
        return chart
    if any(x in low for x in ("analysis", "statistic", "assumption", "readiness")):
        return analysis
    if any(x in low for x in ("ledger", "cell", "audit", "reconciliation")):
        return "cell_ledger.jsonl"
    if "report" in low:
        return "quality_report.md"
    if any(x in low for x in ("clean", "table", "data", "output")):
        return "cleaned.csv"
    if "code" in low or "script" in low:
        return "fidelity_clean.py"
    return None


def run(args):
    case = read_json(args.case)
    rules = read_json(args.rules)
    output = Path(args.output)
    work = Path(args.work)
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    result = initial_result(case)
    write_json(output / "result.json", result)
    raw = Path(args.table).read_bytes()
    raw_hash = sha256(raw)
    if rules.get("input_sha256") and rules["input_sha256"] != raw_hash:
        raise ValueError("input_sha256 does not match original bytes")
    if rules.get("case_id") and rules["case_id"] != result["case_id"]:
        raise ValueError("rules.case_id does not match case_id")
    text, decode_evidence = decode_input(raw, rules)
    delimiter, delimiter_evidence = choose_delimiter(text, rules.get("delimiter"))
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    rows = [row for row in rows if row and any(cell != "" for cell in row)]
    if not rows:
        raise ValueError("empty table")
    headers = rows[0]
    if any(not h for h in headers) or len(set(headers)) != len(headers):
        raise ValueError("empty or duplicate header")
    body = rows[1:]
    if any(len(row) != len(headers) for row in body):
        raise ValueError("ragged rows are not silently repaired")
    columns = rules.get("columns", {})
    for name in columns:
        if name not in headers:
            raise ValueError("rule references missing column: " + name)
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
    source_cells = []
    cell_ledger = []
    states = []
    reviews = []
    changes = []
    for row_number, values in enumerate(body, 2):
        raw_row = OrderedDict(zip(headers, values))
        derived = OrderedDict(raw_row)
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
                state["fields"][column] = {"status": "missing", "reason": reason}
                cell_ledger.append(entry)
                continue
            if token == "" and field.get("blank_missing", False):
                derived[column + "__status"] = "missing:blank"
                entry.update(action="classified_missing", reason="blank")
                state["fields"][column] = {"status": "missing", "reason": "blank"}
                cell_ledger.append(entry)
                continue
            lod_prefixes = field.get("lod_prefixes", [])
            lod_prefix = next((p for p in lod_prefixes if token.startswith(p)), None)
            lod_limit = None
            if lod_prefix is not None:
                token_for_parse = token[len(lod_prefix):].strip()
                lod_limit = token_for_parse
                derived[column + "__lod_limit"] = lod_limit
            else:
                token_for_parse = token
            try:
                components = split_quantity(token_for_parse, field)
                parsed = {key: parse_decimal(value, field) for key, value in components.items()}
                unit = raw_row.get(field.get("unit_column", ""), field.get("unit", field.get("target_unit", "")))
                target, scale, offset, conversion = get_conversion(field, unit)
                converted = {}
                metadata = {}
                for component, (number, meta) in parsed.items():
                    kind = "pm" if component == "pm" else ("interval" if component in ("low", "high") and field.get("quantity_kind") == "interval" else "absolute")
                    value, affine_info = convert_quantity(number, field, scale, offset, kind)
                    converted[component] = value
                    metadata[component] = {**meta, **affine_info}
                center = converted.get("center")
                derived[column + "__value"] = decimal_text(center) if center is not None and lod_prefix is None else ""
                derived[column + "__unit"] = target
                derived[column + "__scale"] = decimal_text(scale)
                derived[column + "__offset"] = decimal_text(offset)
                derived[column + "__status"] = "below_lod" if lod_prefix is not None else "observed"
                if "pm" in converted:
                    derived[column + "__pm"] = decimal_text(converted["pm"])
                if "low" in converted:
                    derived[column + "__interval_low"] = decimal_text(converted["low"])
                    derived[column + "__interval_high"] = decimal_text(converted["high"])
                center_meta = metadata.get("center", {})
                derived[column + "__significant_digits"] = str(center_meta.get("significant_digits", ""))
                derived[column + "__decimal_exponent"] = str(center_meta.get("decimal_exponent", ""))
                derived[column + "__scientific_exponent"] = str(center_meta.get("scientific_exponent", ""))
                qc_flags = []
                qc = field.get("qc", {})
                if center is not None and lod_prefix is None:
                    if "min" in qc and center < Decimal(str(qc["min"])):
                        qc_flags.append("below_min")
                    if "max" in qc and center > Decimal(str(qc["max"])):
                        qc_flags.append("above_max")
                derived[column + "__qc"] = ";".join(qc_flags)
                affine_note = "offset_not_applied_to_interval_or_pm" if any(x.get("offset_ignored_for_interval_or_pm") for x in metadata.values()) else ""
                review = ""
                derived[column + "__review"] = review
                entry.update(action="converted" if conversion != "identity" else "parsed", unit=unit, target_unit=target, normalized=derived[column + "__value"], scale=decimal_text(scale), offset=decimal_text(offset), qc_flags=qc_flags, lod=lod_prefix is not None, affine_note=affine_note, metadata=metadata)
                state["fields"][column] = {"status": "below_lod" if lod_prefix is not None else "observed", "value": derived[column + "__value"], "qc": qc_flags, "review": review, "missing": False}
                if conversion != "identity":
                    changes.append({"source_row": row_number, "column": column, "raw": raw_value, "unit": unit, "target_unit": target, "scale": decimal_text(scale), "offset": decimal_text(offset), "value": derived[column + "__value"]})
                if review:
                    reviews.append({"source_row": row_number, "column": column, "raw": raw_value, "issue": review})
            except (ValueError, InvalidOperation) as exc:
                issue = str(exc)
                derived[column + "__status"] = "invalid_or_unresolved"
                derived[column + "__review"] = issue
                entry.update(action="quarantined_value", issue=issue)
                state["fields"][column] = {"status": "review", "review": issue, "missing": False}
                reviews.append({"source_row": row_number, "column": column, "raw": raw_value, "issue": issue})
            cell_ledger.append(entry)
        states.append(state)
    # Canonical group IDs do not depend on input row order. Conflicting groups
    # are never reduced to a majority or an arbitrary winner.
    dedupe = rules.get("dedupe", {})
    key_columns = dedupe.get("key", [])
    if any(key not in headers for key in key_columns):
        raise ValueError("dedupe key is not a source column")
    compare_columns = dedupe.get("compare", headers)
    groups = defaultdict(list)
    for state in states:
        raw_row = state["raw"]
        key_values = []
        for key in key_columns:
            field = columns.get(key, {})
            key_values.append(normalize_text(raw_row[key], field.get("normalize", ["strip", "nfkc", "casefold"])))
        key_literal = json.dumps(key_values, ensure_ascii=False, separators=(",", ":"))
        state["key"] = key_literal
        groups[key_literal].append(state)
    duplicate_groups = 0
    conflict_groups = 0
    archived = []
    quarantine = []
    for key_literal, members in groups.items():
        group_id = sha256(key_literal.encode("utf-8"))[:16] if key_columns else ""
        if key_columns and len(members) > 1:
            duplicate_groups += 1
        fingerprints = {}
        for state in members:
            payload = [state["raw"].get(c, "") for c in compare_columns]
            if dedupe.get("compare_normalized"):
                payload = [state["derived"].get(c + "__normalized", state["derived"].get(c + "__value", value)) for c, value in zip(compare_columns, payload)]
            fingerprint = sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            fingerprints[state["source_row"]] = fingerprint
            state["derived"]["__duplicate_group"] = group_id
        conflict = len(set(fingerprints.values())) > 1
        if conflict:
            conflict_groups += 1
            reviews.append({"issue": "conflicting_duplicate_group", "group_id": group_id, "source_rows": [s["source_row"] for s in members]})
            for state in members:
                state["derived"]["__duplicate_status"] = "conflict_retained"
                quarantine.append(state)
        elif key_columns and len(members) > 1:
            # Identical payloads make the representative mathematically
            # interchangeable; source order is retained for stable display.
            for index, state in enumerate(members):
                state["derived"]["__duplicate_status"] = "exact_archived" if index else "exact_kept"
                if index:
                    archived.append(state)
        else:
            for state in members:
                state["derived"]["__duplicate_status"] = "unique" if key_columns else "not_checked"
    cleaned_states = [state for state in states if state not in archived]
    fieldnames = headers + [x for x in generated if x not in headers]
    csv_write(output / "cleaned.csv", fieldnames, [s["derived"] for s in cleaned_states])
    csv_write(output / "duplicate_archive.csv", fieldnames, [s["derived"] for s in archived])
    csv_write(output / "quarantine.csv", fieldnames, [s["derived"] for s in quarantine])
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
            "qc_flagged_cells": sum(bool(x.get("qc")) for x in entries),
            "review_cells": sum(bool(x.get("review")) or x.get("status") == "review" for x in entries),
            "converted_cells": sum(c["column"] == column for c in changes),
        }
    quality = {
        "status": "partial" if reviews else "success",
        "input_rows": len(states),
        "input_columns": len(headers),
        "cleaned_rows": len(cleaned_states),
        "archived_exact_duplicate_rows": len(archived),
        "quarantine_rows_subset": len(quarantine),
        "duplicate_groups": duplicate_groups,
        "conflict_groups": conflict_groups,
        "row_conservation": len(cleaned_states) + len(archived) == len(states),
        "fields": field_quality,
        "review_items": reviews,
        "denominator_note": "Field counts use all original rows; quarantine is a non-additive subset of cleaned rows.",
    }
    analysis = {
        "dataset_kind": "published aggregate transcription; not individual-level observations",
        "imputation": "none",
        "population_inference": "not performed",
        "usable_numeric_cells": {c: sum(bool(s["derived"].get(c + "__value") or s["derived"].get(c + "__interval_low")) for s in cleaned_states) for c, f in columns.items() if f.get("kind", "decimal") != "text"},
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
    report_lines = ["# Source-fidelity quality report", "", "Synthetic/local status is determined by the input case; this report is computed from emitted artifacts.", "", f"- Input rows: {len(states)}", f"- Cleaned rows: {len(cleaned_states)}", f"- Exact duplicate rows archived: {len(archived)}", f"- Conflict groups retained for review: {conflict_groups}", f"- Unresolved cell reviews: {len(reviews)}", "", "| Field | Missing | LOD | QC flagged | Converted | Review |", "|---|---:|---:|---:|---:|---:|"]
    for column, item in field_quality.items():
        report_lines.append(f"| {column} | {item['missing_cells']} | {item['lod_cells']} | {item['qc_flagged_cells']} | {item['converted_cells']} | {item['review_cells']} |")
    report_lines += ["", "No missing or invalid source value was imputed. Original columns and source_cells.jsonl retain the literal inputs.", "QC flags are annotations, not automatic deletion or capping."]
    (output / "quality_report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    manifest = {"input": {"path": str(Path(args.table).resolve()), "sha256": raw_hash, "bytes": len(raw)}, "case_sha256": sha256(Path(args.case).read_bytes()), "rules_sha256": sha256(Path(args.rules).read_bytes()), "decode": decode_evidence, "delimiter": delimiter_evidence, "source_snapshot": str(work / "source_cells.snapshot.jsonl"), "runtime": {"python": sys.version.split()[0], "dependencies": "Python standard library only", "random_seed": None}}
    write_json(output / "run_manifest.json", manifest)
    artifacts = artifact_hashes(output, ["cleaned.csv", "duplicate_archive.csv", "quarantine.csv", "source_cells.jsonl", "cell_ledger.jsonl", "quality.json", "quality_report.md", "analysis_readiness.json", "chart_spec.json", "run_manifest.json"])
    result["status"] = "partial" if reviews else "success"
    result["provenance"] = {"case_id": result["case_id"], "input_sha256": raw_hash, "rules_sha256": manifest["rules_sha256"], "decode": decode_evidence, "delimiter": delimiter_evidence, "manifest": "run_manifest.json"}
    result["sources"] = [{"path": str(Path(args.table).resolve()), "sha256": raw_hash, "role": "original table"}, {"path": str(Path(args.rules).resolve()), "sha256": manifest["rules_sha256"], "role": "explicit field rules"}]
    result["uncertainties"] = reviews + (["Output contract contains fields without a generic artifact mapping."] if any(field_value(name, quality, artifacts, analysis, chart, result) is None for name in contract_fields(case.get("output_contract", {}))) else [])
    result["changes"] = changes + [{"action": "deduplicate", "duplicate_groups": duplicate_groups, "archived_rows": len(archived), "conflict_groups": conflict_groups}, {"action": "not_performed", "operation": "imputation/population inference"}]
    result["quality_summary"] = quality
    result["analysis_readiness"] = analysis
    result["artifacts"] = artifacts
    result["output_files"] = sorted(artifacts)
    result["run"] = {"decode_evidence": decode_evidence, "delimiter_evidence": delimiter_evidence, "review_count": len(reviews)}
    for name in contract_fields(case.get("output_contract", {})):
        value = field_value(name, quality, artifacts, analysis, chart, result)
        if name not in {"status", "provenance", "sources", "uncertainties", "changes", "quality_summary", "analysis_readiness"}:
            result[name] = value
    if any(result.get(name) is None for name in contract_fields(case.get("output_contract", {}))):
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
        try:
            case = read_json(args.case)
            result = initial_result(case)
            result["status"] = "failed"
            result["uncertainties"] = [str(exc)]
            result["errors"] = [str(exc)]
            write_json(Path(args.output) / "result.json", result)
        except Exception:
            pass
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
