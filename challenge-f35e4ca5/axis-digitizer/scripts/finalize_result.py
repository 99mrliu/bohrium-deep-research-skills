#!/usr/bin/env python3
"""Create or finalize result.json while preserving every output_contract field."""

import argparse
import copy
import json
from pathlib import Path
import sys


class FinalizeError(Exception):
    pass


def load_json(path, label):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FinalizeError(f"cannot read {label} {path}: {exc}") from exc


def field_names(contract):
    if contract is None:
        return []
    if isinstance(contract, list):
        names = []
        for entry in contract:
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict) and isinstance(entry.get("name", entry.get("key")), str):
                names.append(entry.get("name", entry.get("key")))
            else:
                raise FinalizeError("output_contract list entries must be names or objects with name/key")
        return names
    if not isinstance(contract, dict):
        raise FinalizeError("output_contract must be an object or list")
    if "fields" in contract:
        return field_names(contract["fields"])
    if "properties" in contract:
        properties = contract["properties"]
        if not isinstance(properties, dict):
            raise FinalizeError("output_contract.properties must be an object")
        return list(properties.keys())
    # A plain object is interpreted as a mapping of required output field names to specs.
    return list(contract.keys())


def parse_assignment(assignment):
    if "=" not in assignment:
        raise FinalizeError(f"expected FIELD=PATH, got {assignment!r}")
    field, path = assignment.split("=", 1)
    if not field or not path:
        raise FinalizeError(f"expected nonempty FIELD=PATH, got {assignment!r}")
    return field, Path(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="Original case.json")
    parser.add_argument("--output", required=True, type=Path, help="Destination result.json")
    parser.add_argument("--status", required=True,
                        choices=("success", "partial", "failed", "unable_to_determine"))
    parser.add_argument("--digitized", type=Path, help="Optional digitized.json produced by digitize.py")
    parser.add_argument("--field-json", action="append", default=[], metavar="FIELD=PATH",
                        help="Load one contract field from a JSON file; repeatable")
    parser.add_argument("--source", action="append", default=[],
                        help="Additional source locator or description; repeatable")
    parser.add_argument("--note", action="append", default=[],
                        help="Honest progress, limitation, or change note; repeatable")
    args = parser.parse_args(argv)
    try:
        case = load_json(args.case, "case")
        if not isinstance(case, dict) or "case_id" not in case:
            raise FinalizeError("case.json must be an object containing the original case_id")
        names = field_names(case.get("output_contract"))
        if len(set(names)) != len(names):
            raise FinalizeError("output_contract contains duplicate field names")
        result = {name: None for name in names}
        result["case_id"] = copy.deepcopy(case["case_id"])
        result["status"] = args.status
        result["sources"] = [{"locator": str(args.case.resolve()), "role": "original_case"}]
        result["uncertainty"] = []
        result["change_records"] = []
        result["unfilled_output_contract_fields"] = []
        digitized = None
        if args.digitized:
            digitized = load_json(args.digitized, "digitized result")
            if not isinstance(digitized, dict) or "source" not in digitized:
                raise FinalizeError("digitized JSON must be an axis-digitized-v1 object")
            result["sources"].append({"locator": digitized["source"], "role": "raster_digitization"})
            result["uncertainty"].extend(digitized.get("limitations", []))
            result["uncertainty"].extend(digitized.get("warnings", []))
            result["artifacts"] = {
                "points_csv": str(args.digitized.parent / "points.csv"),
                "digitized_json": str(args.digitized.resolve()),
                "audit_json": str(args.digitized.parent / "audit.json"),
                "qa_markdown": str(args.digitized.parent / "qa.md"),
                "overlay_png": str(args.digitized.parent / "overlay.png"),
            }
            if digitized.get("status") == "partial" and result["status"] == "success":
                result["status"] = "partial"
                result["change_records"].append({
                    "sequence": len(result["change_records"]) + 1,
                    "action": "status_downgraded",
                    "detail": "Digitization was partial; final success was not permitted.",
                })
        for source in args.source:
            result["sources"].append({"locator": source, "role": "additional_original_material"})
        allowed = set(names) | {"status", "sources", "uncertainty", "change_records",
                                "unfilled_output_contract_fields", "artifacts"}
        for assignment in args.field_json:
            field, path = parse_assignment(assignment)
            if field == "case_id":
                raise FinalizeError("case_id is always copied from the original case and cannot be overridden")
            if field not in allowed:
                raise FinalizeError(f"--field-json field {field!r} is not in output_contract or standard metadata")
            result[field] = load_json(path, f"value for {field}")
        if result["status"] not in ("success", "partial", "failed", "unable_to_determine"):
            raise FinalizeError("final status must remain success, partial, failed, or unable_to_determine")
        for note in args.note:
            result["change_records"].append({
                "sequence": len(result["change_records"]) + 1,
                "action": "note",
                "detail": note,
            })
        if not result["change_records"]:
            result["change_records"].append({
                "sequence": 1,
                "action": "initialized",
                "detail": "Result scaffold created from the original case; no unrecorded transformations.",
            })
        missing = [name for name in names if result.get(name) is None and name != "case_id"]
        result["unfilled_output_contract_fields"] = missing
        if result["status"] == "success" and missing:
            raise FinalizeError("success requested but these output_contract fields are null: " +
                                ", ".join(missing) + "; supply --field-json or use --status partial")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
                               encoding="utf-8")
    except (FinalizeError, OSError, ValueError) as exc:
        print(f"axis-digitizer finalize: ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": result["status"], "case_id": result["case_id"],
                      "unfilled_output_contract_fields": result["unfilled_output_contract_fields"],
                      "output": str(args.output.resolve())}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
