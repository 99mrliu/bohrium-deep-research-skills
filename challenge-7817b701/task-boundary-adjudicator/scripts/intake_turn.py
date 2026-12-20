#!/usr/bin/env python3
"""Create a current-turn packet without scanning future requests."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

CORE = ("case_id", "result", "evidence", "status", "uncertainties")


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def contract_fields(contract):
    if isinstance(contract, list):
        names = [str(x) for x in contract]
    elif not isinstance(contract, dict):
        names = []
    else:
        fields = contract.get("required_fields", contract.get("fields", contract.get("required")))
        properties = contract.get("properties")
        if isinstance(fields, dict):
            names = list(fields)
        elif isinstance(fields, list):
            names = [str(x) for x in fields]
        elif isinstance(properties, dict):
            names = list(properties)
        elif fields is None and properties is None:
            # A direct output-object template names fields by its own keys.
            names = list(contract)
        else:
            names = []
    return list(dict.fromkeys(list(CORE) + names))


def load_spec(path):
    spec_path = Path(path).resolve()
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    for key in ("case_id", "request_id", "current_request", "sources"):
        if key not in data:
            raise ValueError("missing spec key: " + key)
    if not str(data["current_request"]).strip():
        raise ValueError("current_request is empty")
    if not isinstance(data["sources"], list) or not data["sources"]:
        raise ValueError("sources must be a non-empty explicit list")
    return spec_path, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        spec_path, spec = load_spec(args.spec)
        root = spec_path.parent
        records = []
        seen = set()
        for entry in spec["sources"]:
            key = entry["key"]
            if key in seen:
                raise ValueError("duplicate source key: " + key)
            seen.add(key)
            source = (root / entry["path"]).resolve()
            if root not in source.parents:
                raise ValueError("source escapes spec directory: " + entry["path"])
            if source.is_symlink() or not source.is_file():
                raise ValueError("source is not a regular file: " + entry["path"])
            raw = source.read_bytes()
            text = raw.decode("utf-8")
            records.append({
                "key": key,
                "path": entry["path"],
                "document_id": entry.get("document_id", key),
                "version": entry.get("version"),
                "attachment_now": bool(entry.get("attachment_now", False)),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "text": text,
            })
        packet = {
            "synthetic_example": bool(spec.get("synthetic_example", False)),
            "case_id": spec["case_id"],
            "request_id": spec["request_id"],
            "current_request": spec["current_request"],
            "history_used": spec.get("history_used", []),
            "sources": records,
            "output_contract": spec.get("output_contract", {}),
            "contract_fields": contract_fields(spec.get("output_contract", {})),
            "policy": {
                "previous_action_inherited": False,
                "future_requests_read": False,
                "deliverables_require_individual_actions": True,
                "quoted_advice_is_authorization": False,
            },
        }
        work = Path(args.work)
        atomic_json(work / "turn_packet.json", packet)
        result = {field: None for field in packet["contract_fields"]}
        result.update({
            "case_id": spec["case_id"],
            "result": None,
            "evidence": [{"request_id": spec["request_id"], "sources": [
                {k: item[k] for k in ("key", "path", "sha256")} for item in records
            ]}],
            "status": "partial",
            "uncertainties": ["Awaiting per-deliverable charter and actual response."],
        })
        atomic_json(Path(args.output) / "result.json", result)
        print(json.dumps({"status": "partial", "packet": str(work / "turn_packet.json"),
                          "sources": len(records)}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeError) as exc:
        print("intake error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
