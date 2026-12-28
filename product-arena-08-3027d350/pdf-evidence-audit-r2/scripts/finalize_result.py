#!/usr/bin/env python3
"""Finalize an agent-adapted native-PDF result after contract and citation checks."""

import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import sys


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def contract_specs(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            contract = contract["properties"]
        if isinstance(contract.get("fields"), dict):
            contract = contract["fields"]
        return dict(contract)
    specs = {}
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                specs[item] = {}
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                specs[item["name"]] = item
    return specs


def type_matches(value, spec):
    if not isinstance(spec, dict):
        return True
    kind = spec.get("type", spec.get("value_type"))
    if kind is None:
        return True
    if value is None:
        return kind == "null" or (isinstance(kind, list) and "null" in kind)
    if isinstance(kind, list):
        return any(type_matches(value, {**spec, "type": item}) for item in kind)
    expected = {"string": str, "array": list, "object": dict, "boolean": bool,
                "number": (int, float), "integer": int}.get(kind)
    if expected is None:
        return True
    if kind in ("number", "integer") and isinstance(value, bool):
        return False
    return isinstance(value, expected)


def add_record(registry, source_id, page=None, bbox=None, text=None):
    if isinstance(source_id, str):
        registry[source_id] = {"page": page, "bbox": bbox, "text": text}


def evidence_registry(output):
    registry = {}
    for document in read_json(output / "document.json").get("documents", []):
        add_record(registry, document.get("document_id"))
    with (output / "blocks.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            block = json.loads(line)
            add_record(registry, block.get("block_id"), block.get("page"), block.get("bbox"), block.get("text"))
            for native_line in block.get("lines", []):
                add_record(registry, native_line.get("line_id"), block.get("page"), native_line.get("bbox"), native_line.get("text"))
                for span in native_line.get("spans", []):
                    add_record(registry, span.get("span_id"), block.get("page"), span.get("bbox"), span.get("text"))
    tables = read_json(output / "tables.json")
    for table in tables.get("tables", []):
        add_record(registry, table.get("table_id"), table.get("page"), table.get("bbox"))
        for cell in table.get("cells", []):
            add_record(registry, cell.get("cell_id"), table.get("page"), cell.get("bbox"), cell.get("text"))
    for group in tables.get("continuation_groups", []):
        add_record(registry, group.get("continuation_group_id"))
    for artifact, key in (("formulas.json", "formulas"), ("figures.json", "figures")):
        for item in read_json(output / artifact).get(key, []):
            id_field = "formula_id" if key == "formulas" else "figure_id"
            add_record(registry, item.get(id_field), item.get("page"), item.get("bbox"), item.get("text"))
    return registry


def same_bbox(actual, cited):
    if actual is None or cited is None or len(actual) != 4 or len(cited) != 4:
        return actual == cited
    try:
        return all(math.isclose(float(a), float(b), abs_tol=0.002) for a, b in zip(actual, cited))
    except (TypeError, ValueError):
        return False


def citation_errors(value, registry, path="result"):
    errors = []
    if isinstance(value, dict):
        cited_page = value.get("page")
        cited_bbox = value.get("bbox")
        for key, child in value.items():
            if (key == "id" or key.endswith("_id")) and isinstance(child, str) and child.startswith("doc_"):
                if child not in registry:
                    errors.append(f"{path}.{key}: unknown evidence ID {child}")
                    continue
                source = registry[child]
                if cited_page is not None and source["page"] is not None and cited_page != source["page"]:
                    errors.append(f"{path}.{key}: page {cited_page} does not match source page {source['page']}")
                if key in ("id", "block_id", "table_id", "formula_id", "figure_id", "span_id", "cell_id") and cited_bbox is not None and not same_bbox(source["bbox"], cited_bbox):
                    errors.append(f"{path}.{key}: bbox does not match the source artifact")
                if key in ("id", "block_id", "table_id", "formula_id", "span_id", "cell_id") and isinstance(value.get("quote"), str):
                    quote = value["quote"]
                    source_text = source.get("text")
                    if not isinstance(source_text, str) or quote not in source_text:
                        errors.append(f"{path}.{key}: quote is not an exact substring of the cited source text")
                if (key == "id" or key == "block_id") and any(field in value for field in ("kind", "quote", "supports")):
                    if cited_page is None or cited_bbox is None:
                        errors.append(f"{path}.{key}: material evidence requires page and bbox")
            else:
                errors.extend(citation_errors(child, registry, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(citation_errors(child, registry, f"{path}[{index}]"))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--status", required=True,
                        choices=["success", "partial", "insufficient_evidence", "input_error"])
    args = parser.parse_args()
    output = Path(args.output).resolve()
    try:
        case = read_json(args.case)
        result_path = output / "result.json"
        result = read_json(result_path)
        if result.get("case_id") != case.get("case_id"):
            raise ValueError("case_id differs from the original case")
        specs = contract_specs(case)
        missing = sorted(set(specs) - set(result))
        if missing:
            raise ValueError("missing output_contract fields: " + ", ".join(missing))
        wrong_types = [name for name, spec in specs.items() if not type_matches(result.get(name), spec)]
        if wrong_types:
            raise ValueError("contract fields with incompatible JSON types: " + ", ".join(wrong_types))
        if args.status == "success":
            if result.get("task_adaptation_required") is not False:
                raise ValueError("success requires task_adaptation_required=false after actual contract completion")
            if result.get("result_scope") in (None, "native_pdf_parse_only"):
                raise ValueError("success requires a case-task result_scope, not native_pdf_parse_only")
            records = result.get("change_records", [])
            if not any("adapt" in str(record.get("event", "")).lower() for record in records if isinstance(record, dict)):
                raise ValueError("success requires an agent adaptation change record")
        registry = evidence_registry(output)
        errors = citation_errors(result, registry)
        if errors:
            raise ValueError("citation validation failed: " + " | ".join(errors[:20]))
        result["status"] = args.status
        result.setdefault("change_records", []).append({
            "time": dt.datetime.fromtimestamp(int(os.environ.get("SOURCE_DATE_EPOCH", "0")), dt.timezone.utc).isoformat(),
            "event": "contract_and_citation_finalization", "status": args.status,
        })
        result["finalization"] = {
            "contract_fields_checked": len(specs), "citation_registry_size": len(registry),
            "semantic_correctness_proven": False,
        }
        atomic_json(result_path, result)
        atomic_json(output / "delivery_audit.json", {
            "status": args.status, "case_id": result.get("case_id"),
            "contract_fields_checked": len(specs), "citation_checks": "passed",
            "semantic_correctness_proven": False,
            "note": "Structural validation only; the agent remains responsible for scientific meaning and complete task coverage.",
        })
        print(json.dumps({"status": args.status, "contract_fields": len(specs),
                          "citations": "passed", "semantic_correctness_proven": False}))
        return 0
    except Exception as exc:
        print("finalization rejected: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
