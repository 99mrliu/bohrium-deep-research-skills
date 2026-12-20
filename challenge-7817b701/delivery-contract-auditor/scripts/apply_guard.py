#!/usr/bin/env python3
"""Audit version selection and scoped rendering, then assemble result.json."""
import argparse
import json
import os
from pathlib import Path
import sys

OPERATIONS = {"verbatim", "faithful_render", "scoped_edit", "judgment", "explanation", "clarification"}
CORE = ["case_id", "result", "evidence", "status", "uncertainties"]


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def pointer_get(value, pointer):
    if pointer == "":
        return value
    if not pointer.startswith("/"):
        raise ValueError("invalid JSON pointer")
    current = value
    for raw_part in pointer[1:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def select_text(source_text, locator):
    kind = locator.get("kind")
    if kind == "whole":
        return source_text, source_text, "", ""
    if kind == "json_pointer":
        selected = pointer_get(json.loads(source_text), locator["pointer"])
        if not isinstance(selected, str):
            raise ValueError("JSON pointer must select a string")
        return selected, selected, "", ""
    if kind == "exact_span":
        target = locator.get("target_text", "")
        if not target or source_text.count(target) != 1:
            raise ValueError("exact_span must occur exactly once")
        before, after = source_text.split(target, 1)
        return target, target, before, after
    raise ValueError("unknown locator")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--register", required=True)
    ap.add_argument("--transaction", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    try:
        register_path = Path(args.register).resolve()
        register = json.loads(register_path.read_text(encoding="utf-8"))
        transaction_path = Path(args.transaction).resolve()
        transaction = json.loads(transaction_path.read_text(encoding="utf-8"))
        items = transaction.get("deliverables", [])
        errors = []
        checks = []
        outputs = {}
        if transaction.get("request_id") != register.get("request_id"):
            errors.append("transaction request_id does not match frozen turn")
        if not isinstance(items, list) or not items:
            errors.append("deliverables must be a non-empty list")
            items = []
        sources = {entry["key"]: entry for entry in register["sources"]}
        artifact_paths = set()
        for position, item in enumerate(items):
            item_id = str(item.get("id", "item-" + str(position)))
            item_errors = []
            operation = item.get("operation")
            if operation not in OPERATIONS:
                item_errors.append("unknown operation")
            artifact = (transaction_path.parent / item.get("artifact", "")).resolve()
            if transaction_path.parent not in artifact.parents or not artifact.is_file():
                item_errors.append("artifact is missing or escapes transaction directory")
                text = ""
            else:
                if artifact in artifact_paths:
                    item_errors.append("artifact path reused by another deliverable")
                artifact_paths.add(artifact)
                text = artifact.read_text(encoding="utf-8")
                if not text.strip():
                    item_errors.append("artifact is empty")
            selected = None
            if operation in {"verbatim", "faithful_render", "scoped_edit"}:
                source = sources.get(item.get("source_key"))
                if source is None:
                    item_errors.append("source_key is not frozen")
                else:
                    source_text = (register_path.parent / source["snapshot"]).read_text(encoding="utf-8")
                    try:
                        selected, target, before, after = select_text(source_text, item.get("locator", {}))
                    except (ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
                        item_errors.append("locator failed: " + str(exc))
                        selected = None
                    replacements = [s for s in sources.values() if s["document_id"] == source["document_id"]
                                    and s["attachment_now"] and s["key"] != source["key"]]
                    if replacements and not source["attachment_now"]:
                        if not item.get("allow_stale_source") or not item.get("version_reason"):
                            item_errors.append("stale source selected without explicit version reason")
                    if selected is not None and operation == "verbatim" and text != selected:
                        item_errors.append("verbatim artifact differs from selected source")
                    if selected is not None and operation == "scoped_edit":
                        locator_kind = item.get("locator", {}).get("kind")
                        if locator_kind == "whole" and item.get("emission") == "full_document":
                            pass  # The current request authorizes editing the entire selected document.
                        elif locator_kind != "exact_span":
                            item_errors.append("scoped_edit requires exact_span or authorized whole-document editing")
                        elif item.get("emission") == "full_document":
                            if not text.startswith(before) or not text.endswith(after):
                                item_errors.append("text outside authorized span changed")
                            elif len(text) < len(before) + len(after):
                                item_errors.append("edited document is shorter than protected context")
                        elif item.get("emission") != "replacement_only":
                            item_errors.append("unknown emission mode")
                    if selected is not None and operation == "faithful_render":
                        review = item.get("semantic_review", {})
                        if review.get("checked") is not True or not review.get("basis"):
                            item_errors.append("faithful_render lacks documented semantic review")
                        for literal in item.get("protected_literals", []):
                            if literal not in selected or literal not in text:
                                item_errors.append("protected literal missing: " + literal)
            if operation == "clarification" and len(items) != 1:
                item_errors.append("clarification cannot be combined with rendered deliverables")
            outputs[item_id] = text
            checks.append({"id": item_id, "operation": operation, "status": "failed" if item_errors else "passed",
                           "errors": item_errors})
            errors.extend(item_id + ": " + message for message in item_errors)
        passed = sum(c["status"] == "passed" for c in checks)
        clarification_only = len(items) == 1 and items[0].get("operation") == "clarification" and passed == 1
        status = "partial" if clarification_only else ("complete" if passed == len(items) and items else
                                                       ("partial" if passed else "failed"))
        uncertainties = list(transaction.get("uncertainties", []))
        uncertainties.extend(errors)
        if any(x.get("operation") == "faithful_render" for x in items):
            uncertainties.append("Literal and version checks do not prove complete translation equivalence; agent semantic review is recorded separately.")
        result = {key: None for key in register.get("contract_fields", CORE)}
        for key, value in transaction.get("contract_values", {}).items():
            if key in result and key not in CORE:
                result[key] = value
        result.update({
            "case_id": register["case_id"],
            "result": outputs,
            "evidence": {
                "request_id": register["request_id"],
                "frozen_sources": register["sources"],
                "delivery_checks": checks,
                "transaction_file": transaction_path.name,
            },
            "status": status,
            "uncertainties": uncertainties,
        })
        output = Path(args.output)
        save_json(output / "result.json", result)
        save_json(output / "delivery_audit.json", {
            "case_id": register["case_id"], "request_id": register["request_id"],
            "status": status, "passed": passed, "total": len(items), "checks": checks,
            "synthetic_example": register.get("synthetic_example", False),
        })
        print(json.dumps({"status": status, "passed": passed, "total": len(items), "errors": errors}, ensure_ascii=False))
        return 3 if errors else 0
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        print("guard error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
