#!/usr/bin/env python3
"""Workorder interpreter with an assertion-oriented QC delivery.

This is deliberately an operation/claim model rather than a cell-conversion
library.  The companion auditor does not import this file or trust its log.
Only explicit operations are executed; source columns remain unchanged.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import OrderedDict, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

NUM = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
SCHEMA_KEYS = {"type", "properties", "required", "items", "additionalProperties", "$schema"}


def json_read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def json_write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def jsonl_write(path, items):
    Path(path).write_text("".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in items), encoding="utf-8")


def hash_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def names_from_contract(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), (dict, list)):
            return names_from_contract(contract["properties"])
        if "fields" in contract:
            return names_from_contract(contract["fields"])
        if contract.get("type") == "object" and ("required" in contract or "additionalProperties" in contract):
            return []
        return [str(k) for k in contract if k not in SCHEMA_KEYS]
    if isinstance(contract, list):
        answer = []
        for item in contract:
            if isinstance(item, str):
                answer.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key", item.get("id"))))
                if name:
                    answer.append(str(name))
        return answer
    return []


def new_result(case):
    result = OrderedDict()
    result["case_id"] = case.get("case_id", case.get("id", "unknown-case"))
    for name in names_from_contract(case.get("output_contract", {})):
        result[name] = None
    result.update({"status": "in_progress", "source": {}, "sources": [], "uncertainties": ["not finalized"], "changes": [], "output_contract": case.get("output_contract", {})})
    return result


def decode_table(path, rules):
    raw = Path(path).read_bytes()
    encoding = rules.get("encoding", "auto")
    if encoding == "auto":
        if raw.startswith(b"\xef\xbb\xbf"):
            encoding = "utf-8-sig"
        elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            encoding = "utf-16"
        else:
            even = raw[0::2].count(0) / max(1, len(raw[0::2]))
            odd = raw[1::2].count(0) / max(1, len(raw[1::2]))
            encoding = "utf-16-le" if even < odd and odd > .2 else "utf-16-be" if odd < even and even > .2 else "utf-8"
    text = raw.decode(encoding, "strict")
    if "\x00" in text or "\ufffd" in text:
        raise ValueError("post-decode NUL/replacement audit failed")
    text = text.lstrip("\ufeff")
    delimiter = rules.get("delimiter")
    if not delimiter:
        candidates = [",", "\t", ";", "|"]
        scored = []
        for candidate in candidates:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=candidate))
            widths = [len(x) for x in rows if x]
            if widths:
                mode = max(set(widths), key=widths.count)
                scored.append((widths.count(mode) / len(widths), mode, candidate))
        delimiter = max(scored, key=lambda x: (x[0], x[1]))[2]
    rows = [x for x in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if x and any(v != "" for v in x)]
    if not rows or not rows[0] or any(not x for x in rows[0]):
        raise ValueError("empty table or header")
    if len(set(rows[0])) != len(rows[0]) or any(len(x) != len(rows[0]) for x in rows[1:]):
        raise ValueError("duplicate headers or ragged rows")
    return raw, encoding, delimiter, rows[0], rows[1:]


def norm(value, actions):
    for action in actions:
        if action == "trim" or action == "strip":
            value = value.strip()
        elif action == "nfkc":
            value = unicodedata.normalize("NFKC", value)
        elif action == "casefold":
            value = value.casefold()
        elif action == "collapse_space":
            value = " ".join(value.split())
        else:
            raise ValueError("unknown normalization " + action)
    return value


def number(token, options):
    value = token.strip() if options.get("strip", True) else token
    if options.get("decimal_comma"):
        value = value.replace(",", ".")
    for separator in options.get("thousands", []):
        if separator in value:
            if separator == "," and not re.match(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?(?:[eE][+-]?\d+)?$", value):
                raise ValueError("invalid thousands grouping")
            value = value.replace(separator, "")
    if not NUM.fullmatch(value):
        raise ValueError("invalid numeric literal")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("nonfinite numeric literal")
    return result


def decstr(value):
    return "0" if value == 0 else str(value)


def parts(token):
    value = token.strip()
    if "±" in value or "+/-" in value:
        a = re.split(r"\s*(?:±|\+/-)\s*", value, maxsplit=1)
        return {"center": a[0], "pm": a[1]}
    for separator in ("..", "–", "—"):
        if separator in value:
            a = value.split(separator, 1)
            return {"low": a[0], "high": a[1]}
    return {"center": value}


def write_csv(path, headers, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def execute(args):
    case = json_read(args.case)
    rules = json_read(args.rules)
    out = Path(args.output)
    work = Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    result = new_result(case)
    json_write(out / "result.json", result)
    if rules.get("case_id") and rules["case_id"] != result["case_id"]:
        raise ValueError("case_id mismatch")
    raw, encoding, delimiter, headers, body = decode_table(args.table, rules)
    raw_hash = hashlib.sha256(raw).hexdigest()
    (work / "input.sha256").write_text(raw_hash + "  " + str(args.table) + "\n", encoding="utf-8")
    json_write(work / "operations.snapshot.json", rules)
    if rules.get("input_sha256") and rules["input_sha256"] != raw_hash:
        raise ValueError("input hash precondition failed")
    operations = rules.get("operations", [])
    ids = [x.get("id") for x in operations]
    if len(ids) != len(set(ids)) or any(not x for x in ids):
        raise ValueError("operation IDs must be unique and nonempty")
    if any(x.get("action") == "deduplicate" for x in operations[:-1]):
        raise ValueError("deduplicate must be the final operation")
    rows = []
    observations = []
    reviews = []
    changes = []
    for index, values in enumerate(body, 2):
        source = OrderedDict(zip(headers, values))
        rows.append({"__source_row": str(index), "source": source, "derived": OrderedDict(source)})
    for operation in operations:
        action = operation.get("action")
        if action == "deduplicate":
            continue
        column = operation.get("column")
        if column not in headers:
            raise ValueError("operation references missing column " + str(column))
        for row in rows:
            raw_value = row["source"][column]
            if "expected_raw" in operation and raw_value != operation["expected_raw"]:
                reviews.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "issue": "stale_expected_raw", "raw": raw_value})
                continue
            before = row["derived"].get("qc__" + column + "__value", raw_value)
            detail = {}
            try:
                if action == "normalize_text":
                    value = norm(raw_value, operation.get("using", ["trim"]))
                    row["derived"]["qc__" + column + "__normalized"] = value
                    detail = {"normalized": value}
                elif action == "classify_missing":
                    tokens = operation.get("tokens", {})
                    token = raw_value.strip() if operation.get("strip", True) else raw_value
                    reason = tokens.get(token)
                    if reason is None and token == "" and operation.get("blank", False):
                        reason = "blank"
                    row["derived"]["qc__" + column + "__missing_reason"] = reason or ""
                    if reason is not None:
                        row["derived"]["qc__" + column + "__status"] = "missing"
                        detail = {"reason": reason}
                    else:
                        row["derived"].setdefault("qc__" + column + "__status", "unclassified")
                elif action == "convert_units":
                    token = raw_value.strip()
                    missing_reason = row["derived"].get("qc__" + column + "__missing_reason", "")
                    if missing_reason:
                        row["derived"]["qc__" + column + "__value"] = ""
                        row["derived"]["qc__" + column + "__status"] = "missing:" + missing_reason
                        detail = {"skipped": "declared_missing"}
                        observations.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "raw": raw_value, "before": before, "after": "", "detail": detail})
                        continue
                    lod = operation.get("lod_prefix", "<")
                    is_lod = bool(lod and token.startswith(lod))
                    if is_lod:
                        token = token[len(lod):].strip()
                        row["derived"]["qc__" + column + "__lod_limit"] = token
                    components = parts(token)
                    parsed = {key: number(value, operation) for key, value in components.items()}
                    unit_column = operation.get("unit_column")
                    unit = row["source"].get(unit_column, operation.get("unit", operation.get("target_unit", "")))
                    unit_missing = operation.get("unit_missing_tokens", [])
                    if unit in unit_missing:
                        raise ValueError("unit is a declared missing/sentinel token")
                    target = operation.get("target_unit", unit)
                    conversions = operation.get("conversions", {})
                    item = conversions.get(unit)
                    if unit == target:
                        item = {"scale": "1", "offset": "0"}
                    if item is None:
                        raise ValueError("unknown unit or absent conversion")
                    if isinstance(item, str):
                        item = {"scale": item}
                    scale = Decimal(str(item.get("scale", "1")))
                    offset = Decimal(str(item.get("offset", "0")))
                    if not scale.is_finite() or not offset.is_finite() or scale == 0:
                        raise ValueError("invalid unit affine rule")
                    converted = {}
                    for component, value in parsed.items():
                        absolute = component == "center" or component in {"low", "high"}
                        if operation.get("quantity_kind") in {"interval", "pm"} or component == "pm":
                            absolute = False
                        converted[component] = value * scale + offset if absolute else value * scale
                    center = converted.get("center")
                    row["derived"]["qc__" + column + "__value"] = "" if is_lod or center is None else decstr(center)
                    row["derived"]["qc__" + column + "__unit"] = target
                    row["derived"]["qc__" + column + "__scale"] = decstr(scale)
                    row["derived"]["qc__" + column + "__offset"] = decstr(offset)
                    row["derived"]["qc__" + column + "__status"] = "below_lod" if is_lod else "observed"
                    if "pm" in converted:
                        row["derived"]["qc__" + column + "__pm"] = decstr(converted["pm"])
                    if "low" in converted:
                        row["derived"]["qc__" + column + "__low"] = decstr(converted["low"])
                        row["derived"]["qc__" + column + "__high"] = decstr(converted["high"])
                    detail = {"unit": unit, "target_unit": target, "scale": decstr(scale), "offset": decstr(offset), "offset_applied_to_pm": False, "lod": is_lod, "value": row["derived"]["qc__" + column + "__value"]}
                    changes.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "raw": raw_value, "value": detail["value"], "unit": unit, "target_unit": target})
                elif action == "flag_range":
                    value_text = row["derived"].get("qc__" + column + "__value", "")
                    flags = []
                    if value_text:
                        value = Decimal(value_text)
                        if "min" in operation and value < Decimal(str(operation["min"])):
                            flags.append("below_min")
                        if "max" in operation and value > Decimal(str(operation["max"])):
                            flags.append("above_max")
                    row["derived"]["qc__" + column + "__flags"] = ";".join(flags)
                    detail = {"flags": flags}
                else:
                    raise ValueError("unsupported operation " + str(action))
                after = row["derived"].get("qc__" + column + "__value", row["derived"].get("qc__" + column + "__normalized", raw_value))
                observations.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "raw": raw_value, "before": before, "after": after, "detail": detail})
            except (ValueError, InvalidOperation) as exc:
                row["derived"]["qc__" + column + "__status"] = "review"
                row["derived"]["qc__" + column + "__review"] = str(exc)
                reviews.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "raw": raw_value, "issue": str(exc)})
                observations.append({"operation": operation["id"], "source_row": row["__source_row"], "column": column, "raw": raw_value, "before": before, "after": "", "detail": {"review": str(exc)}})
    # Duplicate operation is evaluated on a canonical key independent of row order.
    duplicate_operation = next((x for x in operations if x.get("action") == "deduplicate"), None)
    archived = []
    quarantine = []
    duplicate_groups = 0
    conflict_groups = 0
    if duplicate_operation:
        keys = duplicate_operation.get("key", [])
        if any(k not in headers for k in keys):
            raise ValueError("duplicate key missing from source")
        compare = duplicate_operation.get("compare", headers)
        groups = defaultdict(list)
        for row in rows:
            key = [norm(row["source"][k], duplicate_operation.get("normalize", ["trim", "nfkc", "casefold"])) for k in keys]
            row["__key"] = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
            groups[row["__key"]].append(row)
        for key, members in groups.items():
            group_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
            if len(members) > 1:
                duplicate_groups += 1
            fingerprints = {id(row): hashlib.sha256(json.dumps([row["source"].get(c, "") for c in compare], ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest() for row in members}
            conflict = len(set(fingerprints.values())) > 1
            if conflict:
                conflict_groups += 1
                reviews.append({"operation": duplicate_operation["id"], "group_id": group_id, "source_rows": [r["__source_row"] for r in members], "issue": "conflicting_duplicate_group"})
                for row in members:
                    row["derived"]["__duplicate_group"] = group_id
                    row["derived"]["__duplicate_status"] = "conflict_retained"
                    quarantine.append(row)
            elif len(members) > 1:
                for index, row in enumerate(members):
                    row["derived"]["__duplicate_group"] = group_id
                    row["derived"]["__duplicate_status"] = "exact_kept" if index == 0 else "exact_archived"
                    if index:
                        archived.append(row)
            else:
                members[0]["derived"]["__duplicate_group"] = group_id
                members[0]["derived"]["__duplicate_status"] = "unique"
    else:
        for row in rows:
            row["derived"]["__duplicate_status"] = "not_requested"
    kept = [row for row in rows if row not in archived]
    derived_names = []
    for row in rows:
        for name in row["derived"]:
            if name not in headers and name not in derived_names:
                derived_names.append(name)
    for name in ("__duplicate_group", "__duplicate_status"):
        if name not in derived_names:
            derived_names.append(name)
    output_headers = headers + derived_names + ["__source_row"]
    write_csv(out / "candidate.csv", output_headers, [dict(r["derived"], __source_row=r["__source_row"]) for r in kept])
    write_csv(out / "excluded_exact_duplicates.csv", output_headers, [dict(r["derived"], __source_row=r["__source_row"]) for r in archived])
    write_csv(out / "quarantine.csv", output_headers, [dict(r["derived"], __source_row=r["__source_row"]) for r in quarantine])
    jsonl_write(out / "observations.jsonl", observations)
    json_write(out / "review_queue.json", reviews)
    missing_counts = {}
    qc_counts = {}
    for operation in operations:
        column = operation.get("column")
        if operation.get("action") == "classify_missing":
            missing_counts[column] = sum(bool(r["derived"].get("qc__" + column + "__missing_reason")) for r in rows)
        if operation.get("action") == "flag_range":
            qc_counts[column] = sum(bool(r["derived"].get("qc__" + column + "__flags")) for r in rows)
    quality = {"status": "partial" if reviews else "success", "input_rows": len(rows), "input_columns": len(headers), "candidate_rows": len(kept), "excluded_exact_duplicate_rows": len(archived), "quarantine_rows_subset": len(quarantine), "duplicate_groups": duplicate_groups, "conflict_groups": conflict_groups, "row_conservation": len(kept) + len(archived) == len(rows), "missing_by_field": missing_counts, "qc_flags_by_field": qc_counts, "conversion_events": sum(x["action"] == "convert_units" for x in operations) and len(changes), "review_count": len(reviews), "denominator": "all original rows; quarantine is a subset, never an additive row term"}
    json_write(out / "quality.json", quality)
    reconciliation = {"executor_claims": [{"claim": "row_conservation", "expected": len(rows), "observed": len(kept) + len(archived), "pass": len(kept) + len(archived) == len(rows)}, {"claim": "no_unresolved_review", "expected": 0, "observed": len(reviews), "pass": not reviews}], "independent_audit": "audit_assertions.py must be run before final acceptance"}
    json_write(out / "reconciliation.json", reconciliation)
    analysis = {"observational_unit": "not inferred from aggregate rows", "imputation": "none", "population_statistics": "not performed", "chart_choice": "bar chart of missing/QC counts from quality.json; distribution or inferential plots require a separate observational-unit justification", "source_of_counts": "quality.json"}
    json_write(out / "analysis_contract.json", analysis)
    lines = ["# Reconciliation quality report", "", "This report is generated from candidate/excluded/quarantine artifacts and the review queue.", "", f"- Original rows: {len(rows)}", f"- Candidate rows: {len(kept)}", f"- Exact duplicates excluded: {len(archived)}", f"- Conflict groups retained: {conflict_groups}", f"- Review items: {len(reviews)}", "", "| Field | Missing | QC flags |", "|---|---:|---:|"]
    for column in sorted(set(missing_counts) | set(qc_counts)):
        lines.append(f"| {column} | {missing_counts.get(column, 0)} | {qc_counts.get(column, 0)} |")
    lines += ["", "No missing/invalid value was imputed. Conflict rows and QC flags remain visible. Independent assertions are in audit_verdict.json after the auditor runs."]
    (out / "quality_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    manifest = {"table": str(Path(args.table)), "table_sha256": raw_hash, "case_sha256": hash_file(args.case), "rules_sha256": hash_file(args.rules), "encoding": encoding, "delimiter": delimiter, "python": sys.version.split()[0], "dependency": "standard library only", "original_read_only": True}
    json_write(out / "run_manifest.json", manifest)
    names = ["candidate.csv", "excluded_exact_duplicates.csv", "quarantine.csv", "observations.jsonl", "review_queue.json", "quality.json", "reconciliation.json", "quality_report.md", "analysis_contract.json", "run_manifest.json"]
    hashes = {name: hash_file(out / name) for name in names}
    result["status"] = "partial" if reviews else "success"
    result["source"] = {"table": str(Path(args.table)), "sha256": raw_hash, "manifest": "run_manifest.json"}
    result["sources"] = [{"path": str(Path(args.table)), "sha256": raw_hash, "role": "original"}, {"path": str(Path(args.rules)), "sha256": manifest["rules_sha256"], "role": "workorder operations"}]
    result["provenance"] = result["source"]
    result["uncertainties"] = reviews
    result["uncertainty"] = reviews
    result["changes"] = changes + [{"action": "deduplicate", "groups": duplicate_groups, "excluded": len(archived), "conflicts": conflict_groups}, {"action": "not_performed", "name": "imputation and population inference"}]
    result["quality_summary"] = quality
    result["artifacts"] = hashes
    result["output_files"] = sorted(hashes)
    def contract_value(name):
        low = name.lower()
        if name == "case_id": return result["case_id"]
        if low == "status": return result["status"]
        if low in {"source", "sources", "provenance"}: return result["source"]
        if low in {"uncertainty", "uncertainties", "limitations"}: return result["uncertainties"]
        if low in {"changes", "change_log", "changelog"}: return result["changes"]
        if low in {"quality", "quality_summary", "quality_report", "quality_json"}: return quality
        if "chart" in low or "analysis" in low or "statistic" in low or "assumption" in low: return analysis
        if "review" in low or "quarantine" in low: return "review_queue.json"
        if "observation" in low or "ledger" in low or "event" in low: return "observations.jsonl"
        if "reconciliation" in low or "audit" in low or "assertion" in low: return "reconciliation.json"
        if "report" in low: return "quality_report.md"
        if "code" in low or "script" in low: return "reconcile_qc.py"
        if low in {"outputs", "artifacts", "files", "output_files"}: return {x: x for x in names}
        if any(x in low for x in ("clean", "candidate", "table", "data", "output")): return "candidate.csv"
        return None
    unmapped = []
    for name in names_from_contract(case.get("output_contract", {})):
        value = contract_value(name)
        if name not in {"status", "source", "sources", "provenance", "uncertainties", "changes", "quality_summary"}:
            result[name] = value
        if value is None:
            unmapped.append(name)
    if unmapped:
        result["status"] = "partial"
        result["uncertainties"] = result["uncertainties"] + [{"issue": "unmapped_output_contract_fields", "fields": unmapped}]
    result["unmapped_output_contract_fields"] = unmapped
    json_write(out / "result.json", result)
    print(json.dumps({"status": result["status"], "input_rows": len(rows), "candidate_rows": len(kept), "reviews": len(reviews)}, ensure_ascii=False))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", required=True)
    p.add_argument("--table", required=True)
    p.add_argument("--rules", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    try:
        return execute(args)
    except Exception as exc:
        try:
            result = new_result(json_read(args.case))
            result["status"] = "failed"
            result["errors"] = [str(exc)]
            result["uncertainties"] = [str(exc)]
            json_write(Path(args.output) / "result.json", result)
        except Exception:
            pass
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
