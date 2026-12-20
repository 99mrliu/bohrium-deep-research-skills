#!/usr/bin/env python3
"""Audit agent-authored assertions and assemble the dynamic result contract."""
from __future__ import annotations

import argparse
import copy
import json
import sys
import traceback
from collections import Counter
from pathlib import Path

from nano_lib import (
    SCHEMA_VERSION,
    CORE_FIELDS,
    audit_assertion,
    change_record,
    duplicate_conflict_candidates,
    load_json,
    predicates_from_file,
    provenance_quality,
    public_source,
    validate_json_schema,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--assertions", type=Path, default=None, help="Defaults to WORK/assertions.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        corpus = load_json(args.work / "corpus.json")
        authored_path = args.assertions or args.work / "assertions.json"
        authored = load_json(authored_path)
        if not isinstance(authored, dict) or not isinstance(authored.get("assertions"), list):
            raise ValueError("Assertion file must be an object with an assertions list")
        result = load_json(args.output / "result.json")
        schema = load_json(args.work / "output_schema.json")
        skill_root = Path(__file__).resolve().parents[1]
        predicates = predicates_from_file(skill_root / "references" / "predicates.json")
        source_map = {source["source_id"]: source for source in corpus.get("sources", [])}
        paragraph_map = {
            paragraph["paragraph_id"]: paragraph
            for source in corpus.get("sources", [])
            for paragraph in source.get("paragraphs", [])
        }

        # Agent metadata is explicitly labeled, never silently promoted to verified truth.
        metadata_overlays = authored.get("source_metadata", {})
        if not isinstance(metadata_overlays, dict):
            raise ValueError("source_metadata must be an object keyed by source_id")
        public_sources = []
        provenance_warnings = []
        for source in corpus.get("sources", []):
            enriched = copy.deepcopy(source)
            overlay = metadata_overlays.get(source["source_id"], {})
            if overlay:
                if not isinstance(overlay, dict):
                    raise ValueError(f"source_metadata for {source['source_id']} must be an object")
                for key in ("title", "authors", "year", "version", "identifier", "doi", "url"):
                    if key in overlay:
                        enriched.setdefault("metadata", {})[key] = copy.deepcopy(overlay[key])
                enriched["metadata_origin"] = enriched.get("metadata_origin", "") + "+agent_authored_requires_source_review"
            item = public_source(enriched)
            quality = provenance_quality(item)
            item["provenance_quality"] = quality
            if quality["missing_fields"]:
                provenance_warnings.append({
                    "code": "incomplete_source_provenance",
                    "source_id": source["source_id"],
                    "missing_fields": quality["missing_fields"],
                })
            public_sources.append(item)

        audited = [audit_assertion(item if isinstance(item, dict) else {}, source_map, paragraph_map, predicates) for item in authored["assertions"]]
        id_counts = Counter(item.get("assertion_id") for item in audited if isinstance(item.get("assertion_id"), str))
        for item in audited:
            assertion_id = item.get("assertion_id")
            if isinstance(assertion_id, str) and id_counts[assertion_id] > 1:
                item["audit"]["errors"].append({"code": "duplicate_assertion_id", "message": f"assertion_id {assertion_id!r} is not unique."})
                item["audit"]["evidence_status"] = "insufficient"
        duplicates, conflicts = duplicate_conflict_candidates(audited)
        for candidate in duplicates:
            for item in audited:
                if item.get("assertion_id") in candidate["assertion_ids"]:
                    item["audit"]["warnings"].append({"code": "duplicate_candidate", "message": candidate["reason"]})
        for candidate in conflicts:
            for item in audited:
                if item.get("assertion_id") in candidate["assertion_ids"]:
                    item["audit"]["warnings"].append({"code": "conflict_candidate", "message": candidate["reason"]})

        # Dynamic/custom fields are agent-overridable, while audit-critical fields
        # remain computed so a caller cannot overwrite failures with a success label.
        overrides = authored.get("result_overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError("result_overrides must be an object")
        for key, value in overrides.items():
            if key not in CORE_FIELDS:
                result[key] = copy.deepcopy(value)

        assertion_errors = [
            {"assertion_id": item.get("assertion_id"), **error}
            for item in audited
            for error in item["audit"]["errors"]
        ]
        assertion_warnings = [
            {"assertion_id": item.get("assertion_id"), **warning}
            for item in audited
            for warning in item["audit"]["warnings"]
        ]
        if not audited:
            assertion_errors.append({"assertion_id": None, "code": "no_assertions", "message": "No agent-authored assertions were supplied."})
        valid_count = sum(1 for item in audited if not item["audit"]["errors"])

        result["case_id"] = corpus.get("case_id", result.get("case_id", "unknown-case"))
        result["assertions"] = audited
        result["sources"] = public_sources
        result["errors"] = assertion_errors
        result["warnings"] = list(corpus.get("extraction_warnings", [])) + assertion_warnings + provenance_warnings
        result["uncertainties"] = [
            "Automated checks establish locator, literal-span, vocabulary, and retention consistency only; they do not prove semantic entailment or scientific truth.",
            "Duplicate and conflict pairs are candidates requiring agent/manual adjudication, not automatic merge decisions.",
        ]
        result["duplicate_candidates"] = duplicates
        result["conflict_candidates"] = conflicts
        result["change_records"] = result.get("change_records", []) + [change_record("assertions_audited", f"Audited {len(audited)} agent-authored assertion(s); {valid_count} passed structural checks.")]
        result["audit_summary"] = {
            "stage": "structural_audit_complete",
            "schema_version": SCHEMA_VERSION,
            "synthetic_example": bool(authored.get("synthetic", False)),
            "assertion_count": len(audited),
            "structurally_valid_assertion_count": valid_count,
            "structural_error_count": len(assertion_errors),
            "warning_count": len(result["warnings"]),
            "duplicate_candidate_count": len(duplicates),
            "conflict_candidate_count": len(conflicts),
            "semantic_verification": "not_performed",
            "benchmark_score": None,
        }

        contract_issues = validate_json_schema(result, schema)
        result["contract_validation"] = {
            "valid": not contract_issues,
            "issues": contract_issues,
            "supported_keywords": ["type", "required", "properties", "items", "enum", "const", "default", "additionalProperties", "minItems", "maxItems", "minLength"],
        }
        result["audit_summary"]["contract_valid"] = not contract_issues
        if contract_issues:
            result["warnings"].append({"code": "contract_validation_issues", "count": len(contract_issues), "message": "See contract_validation.issues; unresolved dynamic fields remain honestly defaulted."})
            result["uncertainties"].append("One or more declared output-contract fields are unresolved or schema-incompatible; see contract_validation.")
        if assertion_errors or not corpus.get("sources"):
            result["status"] = "partial" if valid_count and corpus.get("sources") else "error"
        elif contract_issues or corpus.get("extraction_warnings"):
            result["status"] = "partial"
        else:
            result["status"] = "success"
        # Recompute warning count after contract diagnostics.
        result["audit_summary"]["warning_count"] = len(result["warnings"])

        audit_document = {
            "schema_version": SCHEMA_VERSION,
            "case_id": result["case_id"],
            "status": result["status"],
            "synthetic_example": bool(authored.get("synthetic", False)),
            "semantic_verification": "not_performed",
            "assertions": audited,
            "duplicate_candidates": duplicates,
            "conflict_candidates": conflicts,
            "contract_validation": result["contract_validation"],
            "errors": result["errors"],
            "warnings": result["warnings"],
            "uncertainties": result["uncertainties"],
        }
        write_json(args.work / "audit.json", audit_document)
        write_json(args.work / "run_state.json", {
            "schema_version": SCHEMA_VERSION,
            "stage": "audited",
            "case_id": result["case_id"],
            "status": result["status"],
            "assertion_count": len(audited),
            "structural_error_count": len(assertion_errors),
            "next_step": "Manually inspect result.json and source quotes; structural success is not semantic proof.",
        })
        write_json(args.output / "result.json", result)
        print(json.dumps({
            "stage": "audited",
            "status": result["status"],
            "assertions": len(audited),
            "structurally_valid": valid_count,
            "errors": len(assertion_errors),
            "warnings": len(result["warnings"]),
            "result": str(args.output / "result.json"),
        }, ensure_ascii=False))
        return 2 if assertion_errors else 0
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        traceback.print_exc(file=sys.stderr)
        try:
            result_path = args.output / "result.json"
            result = load_json(result_path) if result_path.exists() else {"case_id": "unknown-case", "change_records": []}
            result["status"] = "error"
            result.setdefault("assertions", [])
            result.setdefault("sources", [])
            result.setdefault("uncertainties", []).append("Audit did not complete; inspect work inputs and rerun.")
            result.setdefault("errors", []).append(message)
            result.setdefault("change_records", []).append(change_record("audit_failed", message))
            result.setdefault("audit_summary", {})["semantic_verification"] = "not_performed"
            write_json(result_path, result)
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
