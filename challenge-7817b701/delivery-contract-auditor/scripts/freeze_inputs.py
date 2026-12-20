#!/usr/bin/env python3
"""Freeze explicitly listed current-turn sources into immutable work snapshots."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

CORE = ["case_id", "result", "evidence", "status", "uncertainties"]


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def fields_from(contract):
    if isinstance(contract, list):
        fields = contract
    elif isinstance(contract, dict):
        fields = contract.get("required_fields", contract.get("fields", contract.get("required")))
        properties = contract.get("properties")
        if fields is None and isinstance(properties, dict):
            fields = list(properties)
        elif fields is None and properties is None:
            fields = list(contract)
    else:
        fields = []
    if isinstance(fields, dict):
        fields = list(fields)
    if not isinstance(fields, list):
        fields = []
    return list(dict.fromkeys(CORE + [str(x) for x in fields]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    try:
        case_path = Path(args.case).resolve()
        case = json.loads(case_path.read_text(encoding="utf-8"))
        case_id = case["case_id"]
        request_id = case["request_id"]
        sources = case["sources"]
        if not isinstance(sources, list) or not sources:
            raise ValueError("explicit sources list is required")
        work = Path(args.work)
        snapshots = work / "snapshots"
        snapshots.mkdir(parents=True, exist_ok=True)
        register = {
            "case_id": case_id,
            "request_id": request_id,
            "current_request": case["current_request"],
            "contract_fields": fields_from(case.get("output_contract", {})),
            "synthetic_example": bool(case.get("synthetic_example", False)),
            "sources": [],
            "future_requests_read": False,
        }
        used = set()
        for spec in sources:
            key = str(spec["key"])
            if not re.fullmatch(r"[A-Za-z0-9_-]+", key) or key in used:
                raise ValueError("invalid or duplicate source key: " + key)
            used.add(key)
            original = (case_path.parent / spec["path"]).resolve()
            if case_path.parent not in original.parents or not original.is_file():
                raise ValueError("invalid source path: " + spec["path"])
            raw = original.read_bytes()
            raw.decode("utf-8")
            digest = hashlib.sha256(raw).hexdigest()
            snapshot_name = key + ".snapshot.txt"
            snapshot = snapshots / snapshot_name
            temporary = snapshot.with_suffix(".tmp")
            temporary.write_bytes(raw)
            os.replace(temporary, snapshot)
            register["sources"].append({
                "key": key,
                "original_path": spec["path"],
                "snapshot": "snapshots/" + snapshot_name,
                "document_id": spec.get("document_id", key),
                "version": spec.get("version"),
                "attachment_now": bool(spec.get("attachment_now", False)),
                "sha256": digest,
                "bytes": len(raw),
            })
        save_json(work / "source-register.json", register)
        result = {key: None for key in register["contract_fields"]}
        result.update({
            "case_id": case_id,
            "result": None,
            "evidence": {"request_id": request_id, "frozen_sources": register["sources"]},
            "status": "partial",
            "uncertainties": ["Deliverables have not passed the transaction guard."],
        })
        save_json(Path(args.output) / "result.json", result)
        print(json.dumps({"status": "partial", "snapshots": len(register["sources"])}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        print("freeze error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
