#!/usr/bin/env python3
"""Validate a per-deliverable charter and assemble an honest result.json."""
import argparse
import json
import os
from pathlib import Path
import sys

ACTIONS = {"quote", "faithful_translate", "edit", "draft", "judge", "explain", "clarify"}
NEEDS_SOURCE = {"quote", "faithful_translate", "edit", "draft", "explain"}
CORE = ("case_id", "result", "evidence", "status", "uncertainties")


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", required=True)
    parser.add_argument("--charter", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    errors = []
    try:
        packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
        charter = json.loads(Path(args.charter).read_text(encoding="utf-8"))
        items = charter.get("items")
        if charter.get("request_id") != packet.get("request_id"):
            errors.append("request_id does not match current packet")
        if not isinstance(items, list) or not items:
            errors.append("items must be a non-empty list")
            items = []
        sources = {s["key"]: s for s in packet.get("sources", [])}
        ids = set()
        for index, item in enumerate(items):
            label = str(item.get("id", "item-" + str(index)))
            if label in ids:
                errors.append(label + ": duplicate item id")
            ids.add(label)
            action = item.get("action")
            if action not in ACTIONS:
                errors.append(label + ": invalid action")
            if not isinstance(item.get("output"), str) or not item.get("output", "").strip():
                errors.append(label + ": missing actual output")
            if action in NEEDS_SOURCE:
                key = item.get("source_key")
                source = sources.get(key)
                if source is None:
                    errors.append(label + ": source_key is not in packet")
                    continue
                if item.get("source_sha256") != source.get("sha256"):
                    errors.append(label + ": source hash mismatch")
                scope = item.get("scope", {})
                if scope.get("kind") == "exact_span":
                    target = scope.get("target_text", "")
                    if not target or source["text"].count(target) != 1:
                        errors.append(label + ": exact_span must occur exactly once")
                elif scope.get("kind") != "whole":
                    errors.append(label + ": invalid scope")
                if action == "quote" and isinstance(item.get("output"), str):
                    expected = source["text"] if scope.get("kind") == "whole" else scope.get("target_text", "")
                    if item["output"] != expected:
                        errors.append(label + ": quote output is not verbatim")
            elif action in {"judge", "clarify"} and item.get("source_key") is not None:
                if item["source_key"] not in sources:
                    errors.append(label + ": unknown optional source_key")
        clarify = [x for x in items if x.get("action") == "clarify"]
        if clarify and len(items) != 1:
            errors.append("clarify must be the only item")
        needs_clarification = bool(clarify) and not errors
        status = "partial" if needs_clarification else ("failed" if errors else "complete")
        result_value = {str(x.get("id")): x.get("output") for x in items}
        if len(items) == 1:
            result_value = items[0].get("output")
        fields = list(dict.fromkeys(list(packet.get("contract_fields", [])) + list(CORE)))
        result = {field: None for field in fields}
        for key, value in charter.get("contract_values", {}).items():
            if key in fields and key not in CORE:
                result[key] = value
        uncertainties = []
        if needs_clarification:
            uncertainties = charter.get("uncertainties") or ["Current request needs clarification before execution."]
        elif errors:
            uncertainties = errors
        result.update({
            "case_id": packet.get("case_id"),
            "result": result_value,
            "evidence": {
                "request_id": packet.get("request_id"),
                "sources": [{k: s[k] for k in ("key", "path", "version", "sha256")}
                            for s in sources.values()],
                "charter_checks": errors or ["action/source/scope structure passed"],
                "semantic_fidelity": "agent_review_required; not proven by structural checks",
            },
            "status": status,
            "uncertainties": uncertainties,
        })
        output = Path(args.output)
        atomic_json(output / "result.json", result)
        atomic_json(output / "charter_audit.json", {
            "case_id": packet.get("case_id"), "request_id": packet.get("request_id"),
            "status": status, "errors": errors, "items": len(items),
            "synthetic_example": packet.get("synthetic_example", False),
        })
        print(json.dumps({"status": status, "errors": errors}, ensure_ascii=False))
        return 3 if errors else 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print("charter gate error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
