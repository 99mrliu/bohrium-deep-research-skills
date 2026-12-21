#!/usr/bin/env python3
"""Validate agent adaptation and refresh hashes without judging scientific meaning."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def contract_names(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            contract = contract["properties"]
        if isinstance(contract.get("fields"), dict):
            contract = contract["fields"]
        return set(contract)
    names = set()
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                names.add(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                names.add(item["name"])
    return names


def referenced_blocks(value, found):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "block_id" and isinstance(child, str):
                found.add(child)
            else:
                referenced_blocks(child, found)
    elif isinstance(value, list):
        for child in value:
            referenced_blocks(child, found)


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--status", required=True,
                        choices=["success", "partial", "failed", "insufficient_evidence", "input_error"])
    parser.add_argument("--reviews-resolved", action="store_true",
                        help="Assert that every queued image region was visually reviewed; required for success with a nonempty queue")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    try:
        case = load_json(args.case)
        result = load_json(output / "result.json")
        if not isinstance(case, dict) or not isinstance(result, dict):
            raise ValueError("case and result must be JSON objects")
        if result.get("case_id") != case.get("case_id"):
            raise ValueError("case_id differs from the original case")
        missing = sorted(contract_names(case) - set(result))
        if missing:
            raise ValueError("missing output_contract fields: " + ", ".join(missing))
        available = set()
        with (output / "blocks.jsonl").open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    block = json.loads(line)
                    available.add(block.get("block_id"))
        cited = set()
        referenced_blocks(result, cited)
        unknown = sorted(cited - available)
        if unknown:
            raise ValueError("evidence cites unknown block_id values: " + ", ".join(unknown))
        queue = load_json(output / "review_queue.json")
        open_reviews = int(queue.get("item_count", 0))
        if args.status == "success" and open_reviews and not args.reviews_resolved:
            raise ValueError("success requires visual review of queued regions; use --reviews-resolved only after inspection")
        if args.reviews_resolved and not open_reviews:
            raise ValueError("--reviews-resolved was supplied but the review queue is empty")
        result["status"] = args.status
        guard = result.setdefault("_scan_ocr_guard", {})
        guard["pipeline_status"] = "agent_adapted"
        guard["task_fields_completed_by_agent"] = args.status == "success"
        guard["open_review_item_count"] = 0 if args.reviews_resolved else open_reviews
        guard["status_reason"] = "Agent completed contract adaptation; structural checks passed, semantic correctness is not proven by this tool."
        records = result.setdefault("change_records", [])
        records.append({"time": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "event": "agent_contract_adaptation_validated", "status": args.status,
                        "reviews_resolved_by_agent": bool(args.reviews_resolved)})
        atomic_json(output / "result.json", result)
        files = []
        for path in sorted(output.rglob("*")):
            if path.is_file() and path.name != "manifest.json":
                files.append({"path": str(path.relative_to(output)), "bytes": path.stat().st_size,
                              "sha256": file_hash(path)})
        manifest_path = output / "manifest.json"
        manifest = load_json(manifest_path) if manifest_path.is_file() else {}
        manifest["files"] = files
        manifest["agent_adaptation_finalized_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        manifest["semantic_correctness_proven"] = False
        atomic_json(manifest_path, manifest)
        print(json.dumps({"status": args.status, "contract_fields": len(contract_names(case)),
                          "cited_blocks": len(cited), "open_reviews": guard["open_review_item_count"]}))
        return 0
    except Exception as exc:
        print("finalization rejected: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
