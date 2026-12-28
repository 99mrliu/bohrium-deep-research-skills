#!/usr/bin/env python3
"""Validate OCR task adaptation, exact evidence quotes, and image-bound reviews."""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import sys


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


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


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def evidence_registry(output):
    registry = {}
    with (output / "blocks.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            block = json.loads(line)
            registry[block.get("block_id")] = {"page": block.get("page"), "bbox": block.get("bbox"),
                                                "text": block.get("text"), "image": block.get("rendered_image")}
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
        for key, child in value.items():
            if key in ("block_id", "id") and isinstance(child, str):
                if child not in registry:
                    errors.append(f"{path}.{key}: unknown OCR evidence ID {child}")
                    continue
                source = registry[child]
                if value.get("page") is not None and value["page"] != source["page"]:
                    errors.append(f"{path}.{key}: page does not match the OCR block")
                if value.get("bbox") is not None and not same_bbox(source["bbox"], value["bbox"]):
                    errors.append(f"{path}.{key}: bbox does not match the OCR block")
                if isinstance(value.get("quote"), str) and value["quote"] not in (source.get("text") or ""):
                    errors.append(f"{path}.{key}: quote is not an exact substring of the OCR block text")
                if any(field in value for field in ("quote", "supports")) and (value.get("page") is None or value.get("bbox") is None):
                    errors.append(f"{path}.{key}: material OCR evidence requires page and bbox")
            else:
                errors.extend(citation_errors(child, registry, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(citation_errors(child, registry, f"{path}[{index}]"))
    return errors


def validate_reviews(output, queue, enabled):
    items = queue.get("items", [])
    if not enabled:
        return 0 if not items else len(items)
    if not items:
        raise ValueError("--reviews-resolved supplied but the review queue is empty")
    path = output / "review_resolutions.json"
    if not path.is_file():
        raise ValueError("review_resolutions.json is required with --reviews-resolved")
    document = load_json(path)
    resolutions = document.get("resolutions") if isinstance(document, dict) else None
    if not isinstance(resolutions, list):
        raise ValueError("review_resolutions.json must contain a resolutions array")
    expected = {item.get("review_id") for item in items}
    seen = set()
    for resolution in resolutions:
        if not isinstance(resolution, dict):
            raise ValueError("each review resolution must be an object")
        review_id = resolution.get("review_id")
        if review_id in seen or review_id not in expected:
            raise ValueError("duplicate or unknown review_id: %s" % review_id)
        seen.add(review_id)
        if resolution.get("action") not in ("accept", "correct", "unreadable"):
            raise ValueError("invalid review action for %s" % review_id)
        if not isinstance(resolution.get("note"), str) or not resolution["note"].strip():
            raise ValueError("review %s requires a nonempty inspection note" % review_id)
        item = next(item for item in items if item.get("review_id") == review_id)
        image = item.get("rendered_image")
        if image:
            if resolution.get("image_sha256") != file_hash(image):
                raise ValueError("review %s image_sha256 does not match the current rendered PNG" % review_id)
        elif resolution.get("source_sha256") != item.get("source_sha256"):
            raise ValueError("review %s lacks a matching source_sha256" % review_id)
    if seen != expected:
        raise ValueError("missing review resolutions: " + ", ".join(sorted(expected - seen)))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--status", required=True,
                        choices=["success", "partial", "failed", "insufficient_evidence", "input_error"])
    parser.add_argument("--reviews-resolved", action="store_true",
                        help="Require a complete, image-hash-bound review_resolutions.json")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    try:
        case = load_json(args.case)
        result = load_json(output / "result.json")
        if not isinstance(case, dict) or not isinstance(result, dict):
            raise ValueError("case and result must be JSON objects")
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
                raise ValueError("success requires task_adaptation_required=false after actual task completion")
            if result.get("result_scope") in (None, "ocr_extraction_only"):
                raise ValueError("success requires the actual case-task result_scope")
        registry = evidence_registry(output)
        errors = citation_errors(result, registry)
        if errors:
            raise ValueError("citation validation failed: " + " | ".join(errors[:20]))
        queue = load_json(output / "review_queue.json")
        open_reviews = validate_reviews(output, queue, args.reviews_resolved)
        if args.status == "success" and open_reviews:
            raise ValueError("success requires every queued OCR review to be resolved")
        result["status"] = args.status
        guard = result.setdefault("_ocr_evidence_ledger", {})
        guard.update({"pipeline_status": "agent_adapted", "task_fields_completed_by_agent": args.status == "success",
                      "open_review_item_count": open_reviews,
                      "status_reason": "Structural checks passed; semantic correctness remains the agent's responsibility."})
        result.setdefault("change_records", []).append({
            "time": dt.datetime.fromtimestamp(int(os.environ.get("SOURCE_DATE_EPOCH", "0")), dt.timezone.utc).isoformat(),
            "event": "agent_contract_adaptation_validated", "status": args.status,
            "reviews_resolved_by_agent": bool(args.reviews_resolved)})
        atomic_json(output / "result.json", result)
        files = []
        for path in sorted(output.rglob("*")):
            if path.is_file() and path.name not in ("manifest.json", "delivery_audit.json"):
                files.append({"path": str(path.relative_to(output)), "bytes": path.stat().st_size,
                              "sha256": file_hash(path)})
        manifest_path = output / "manifest.json"
        manifest = load_json(manifest_path) if manifest_path.is_file() else {}
        manifest.update({"files": files, "agent_adaptation_finalized_at": result["change_records"][-1]["time"],
                         "semantic_correctness_proven": False})
        atomic_json(manifest_path, manifest)
        atomic_json(output / "delivery_audit.json", {
            "status": args.status, "case_id": result.get("case_id"), "contract_fields_checked": len(specs),
            "citation_checks": "passed", "open_reviews": open_reviews,
            "semantic_correctness_proven": False,
            "note": "Exact OCR quotes and structural types were checked; review resolutions bind to current image hashes."})
        print(json.dumps({"status": args.status, "contract_fields": len(specs),
                          "citations": "passed", "open_reviews": open_reviews}))
        return 0
    except Exception as exc:
        print("finalization rejected: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
