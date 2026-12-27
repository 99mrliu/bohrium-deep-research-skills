#!/usr/bin/env python3
"""Run the deterministic half of estimand-specific multi-document comparison.

Runtime: python scripts/compare_estimands.py --input /input --work /app/work --output /app/output
The agent writes /app/work/estimands.json after reading task.md and every corpus document.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

from estimand_core import (
    DIMENSIONS, NOT_REPORTED, OperationBlocked, SchemaError, evaluate_all,
    ensure_operations_allowed, fingerprint, load_all_corpus_documents, load_json,
    preflight_rows, stratum_key, unknown_paths, validate_operation_requests, validate_records,
)
from result_contract import render_result
from synthesis_core import (
    build_field_coverage, build_synthesis, render_evidence_cards, render_synthesis_report,
    validate_record_limitations, validate_synthesis_topics,
)

RECOGNIZED_CONTRACT_TOKENS = {
    "caseid", "comparisonmatrix", "matrix", "comparisonoperations", "operations", "status",
    "sources", "source", "uncertainty", "uncertainties", "changerecords", "changelog",
    "operationresults", "operationsresults", "strata", "stratumregister", "estimandregister",
    "estimands", "synthesis", "consensus", "evidencealignment", "evidencecards",
    "synthesisreport", "coverage",
}


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def cell(value: Any) -> str:
    if isinstance(value, (dict, list)):
        text = compact(value)
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> List[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(cell(item) for item in row) + " |" for row in rows)
    return lines


def build_strata(indexed: Mapping[str, Any]) -> Dict[str, Any]:
    grouped: Dict[str, Any] = {}
    for estimand_id, record in indexed.items():
        key = stratum_key(record)
        digest = fingerprint(key)
        if digest not in grouped:
            grouped[digest] = {"canonical_key": key, "estimand_ids": []}
        grouped[digest]["estimand_ids"].append(estimand_id)
    return grouped


def build_sources(documents: Mapping[str, Any], indexed: Mapping[str, Any]) -> List[Dict[str, Any]]:
    by_source: Dict[str, List[str]] = {source_id: [] for source_id in documents}
    for estimand_id, record in indexed.items():
        by_source[record["source_document_id"]].append(estimand_id)
    sources = []
    for source_id, document in documents.items():
        sources.append({
            "source_document_id": source_id,
            "path": document["path"],
            "text_sha256": document["text_sha256"],
            "paragraph_ids": list(document["paragraphs"]),
            "estimand_ids": sorted(by_source[source_id]),
            "coverage": "read_in_full",
        })
    return sources


def render_matrix(case_id: str, task_id: str, documents: Mapping[str, Any], indexed: Mapping[str, Any],
                  strata: Mapping[str, Any], field_coverage: Sequence[Mapping[str, Any]],
                  synthesis: Mapping[str, Any], limitations: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    lines = [
        "# Comparison matrix", "", f"Case: `{case_id}`", f"Task: `{task_id}`", "",
        "Descriptive comparison is retained even when estimands differ or cells are `not_reported`. "
        "Nothing in this matrix is a pooled estimate.", "",
        "## Required preflight: task, metric, units, material, pollutant, budget", "",
    ]
    rows = []
    for row in preflight_rows(indexed, task_id):
        rows.append([row[key] for key in ("estimand_id", "task", "metric", "unit", "material", "pollutant", "budget")])
    lines.extend(table(["estimand_id", "task", "metric", "unit", "material", "pollutant", "budget"], rows))
    lines.extend(["", "`not_reported` is preserved and blocks quantitative gates; it does not erase this descriptive matrix.", "",
                  "## Corpus coverage (every document)", ""])
    coverage_rows = []
    for source_id, document in documents.items():
        estimand_ids = [item for item, record in indexed.items() if record["source_document_id"] == source_id]
        coverage_rows.append([source_id, document["path"], ", ".join(document["paragraphs"]),
                              ", ".join(estimand_ids) if estimand_ids else NOT_REPORTED, "read_in_full"])
    lines.extend(table(["source_document_id", "path", "paragraph_ids read", "estimand_ids", "coverage"], coverage_rows))
    lines.extend(["", "## Evidence-backed normalized estimands", ""])
    headers = ["estimand_id", "source_document_id", "outcome", "metric", "population", "material", "pollutant",
               "intervention", "condition", "budget", "time/horizon", "unit/scale", "estimate", "stratum"]
    rows = []
    for estimand_id, record in indexed.items():
        rows.append([
            estimand_id, record["source_document_id"], record["outcome"],
            {"name": record["metric"]["name"], "definition": record["metric"]["definition"]},
            record["population"], record["material"], record["pollutant"], record["intervention"], record["condition"],
            record["budget"], record["time"], {"unit": record["unit"], "scale": record["scale"]},
            record["estimate"], fingerprint(stratum_key(record))[:16],
        ])
    lines.extend(table(headers, rows))
    lines.extend(["", "## Field-level evidence coverage", "",
                  "`evidence[].fields` links exact quotes to normalized cells. Unlinked fields remain visible and are not assumed to be supported.", ""])
    coverage_rows = [[row["estimand_id"], row["source_document_id"], ", ".join(row["linked_fields"]) or "none_declared",
                      ", ".join(row["unlinked_fields"]) or "none", row["coverage_ratio"]]
                     for row in field_coverage]
    lines.extend(table(["estimand_id", "source_document_id", "linked fields", "unlinked fields", "coverage"], coverage_rows))
    lines.extend(["", "## Cross-document topic alignment", "",
                  "Consensus is evaluated only within each stated topic scope. Directional agreement does not establish quantitative comparability.", ""])
    if synthesis["topics"]:
        topic_rows = [[topic["topic_id"], topic["scope"], topic["classification"], topic["claim_count"],
                       ", ".join(topic["source_coverage"]), topic["quantitative_scope_state"],
                       ", ".join(topic["divergence_dimensions"]) or "none"]
                      for topic in synthesis["topics"]]
        lines.extend(table(["topic_id", "scope", "classification", "claims", "sources",
                            "quantitative scope", "divergent estimand dimensions"], topic_rows))
        lines.extend(["", "### Difference explanations", ""])
        explanation_rows = []
        for topic in synthesis["topics"]:
            for explanation in topic["explanations"]:
                explanation_rows.append([topic["topic_id"], explanation["explanation_id"], explanation["category"],
                                         explanation["status"], ", ".join(explanation["dimensions"]),
                                         explanation["statement"]])
        if explanation_rows:
            lines.extend(table(["topic_id", "explanation_id", "category", "status", "dimensions", "statement"], explanation_rows))
        else:
            lines.append("No difference explanations were supplied.")
    else:
        lines.append("No synthesis topics were supplied; claim-level consensus cannot be established.")
    lines.extend(["", "## Record-level limitations", ""])
    limitation_rows = []
    for estimand_id, cards in limitations.items():
        for card in cards:
            limitation_rows.append([estimand_id, card["limitation_id"], card["statement"],
                                    ", ".join(f"{item['source_document_id']}/{item['paragraph_id']}"
                                              for item in card["evidence"])])
    if limitation_rows:
        lines.extend(table(["estimand_id", "limitation_id", "statement", "evidence locators"], limitation_rows))
    else:
        lines.append("No record-level limitation cards were supplied.")
    lines.extend(["", "## Exact source evidence", "",
                  "Each quote below is an exact substring of the cited source paragraph; no ellipsis or numeric rewriting is added.", ""])
    for estimand_id, record in indexed.items():
        lines.extend([f"### {estimand_id}", ""])
        for evidence in record["evidence"]:
            lines.extend([
                f"Source: `{evidence['source_document_id']}`; paragraph: `{evidence['paragraph_id']}`", "",
                "> " + evidence["quote"], "",
            ])
    lines.extend(["## Raw stratum register", ""])
    stratum_rows = []
    for digest, item in strata.items():
        stratum_rows.append([digest, ", ".join(item["estimand_ids"]), item["canonical_key"]])
    lines.extend(table(["sha256(stratum_key)", "estimand_ids", "canonical_key"], stratum_rows))
    lines.append("")
    return "\n".join(lines)


def render_operations(case_id: str, status: str, requests: Sequence[Mapping[str, Any]],
                       results: Sequence[Mapping[str, Any]], synthesis: Mapping[str, Any],
                       field_coverage: Sequence[Mapping[str, Any]]) -> str:
    lines = [
        "# Comparison operations", "", f"Case: `{case_id}`", f"Completion status: **{status}**", "",
        "Status reflects work completion, not whether every requested operation is allowed. "
        "A completed comparison can be `success` with blocked RANK/POOL operations. "
        "This script never performs meta-analysis or invents heterogeneity statistics.", "",
    ]
    by_id = {request["operation_id"]: request for request in requests}
    for result in results:
        operation_id = result["operation_id"]
        request = by_id[operation_id]
        lines.extend([
            f"## {operation_id}: {result['operation']}", "",
            f"Decision: **{'ALLOWED' if result['allowed'] else 'BLOCKED'}**", "",
            f"Estimands: {', '.join('`' + item + '`' for item in result['estimand_ids'])}", "",
            f"Raw estimand comparability: **{result['comparability']}**", "",
            f"Rationale: {result['rationale']}", "",
        ])
        if result["blocking_reasons"]:
            lines.append("Blocking reasons:")
            lines.extend(f"- `{reason}`" for reason in result["blocking_reasons"])
            lines.append("")
        else:
            lines.extend(["Blocking reasons: none.", ""])
        if result["caveats"]:
            lines.append("Caveats:")
            lines.extend(f"- {caveat}" for caveat in result["caveats"])
            lines.append("")
        if result["mismatches_after_requested_transforms"]:
            lines.extend(["Mismatching estimand dimensions after requested transforms: "
                          + ", ".join(result["mismatches_after_requested_transforms"]), ""])
        if result["operation"] == "DIRECTION":
            lines.append("Qualitative directions only (not effect-size ranks):")
            lines.append("")
            lines.extend(f"- `{item['estimand_id']}`: **{item['direction']}**" for item in result["directions"])
            lines.append("")
            caveats = request.get("caveats", [])
            if caveats:
                lines.extend(f"- Explicit request caveat: {item}" for item in caveats)
                lines.append("")
        if result["transform_audit"]:
            lines.extend(["Exact transform audit (in-memory copies; source records and quotes are unchanged):", ""])
            transform_rows = []
            for item in result["transform_audit"]:
                transform_rows.append([item["estimand_id"], item["field"], item["conversion"], item["definition"],
                                       item["before"], item["after"], item["reason"]])
            lines.extend(table(["estimand_id", "field", "conversion", "exact definition", "before", "after", "reason"], transform_rows))
            lines.append("")
        if result["operation"] == "POOL":
            lines.extend(["Numeric synthesis: **not_performed**. Even an allowed POOL gate would require a separately specified analysis.", ""])
    lines.extend(["## Minimal operation semantics", "",
                  "- **DESCRIBE**: side-by-side unlike measures and not-reported cells remain visible.",
                  "- **DIRECTION**: qualitative directions only, with explicit caveats; no ranking by effect size.",
                  "- **RANK**: one known estimand and one compatible scale after approved exact transforms.",
                  "- **TRANSFORM**: only exact, whitelisted, requested conversions with before/after audit.",
                  "- **POOL**: additionally requires explicit strong exchangeability; no automatic pooled estimate.",
                  "", "## Synthesis verifiability", "",
                  f"Topics: **{synthesis['summary']['topic_count']}**; claims: **{synthesis['summary']['claim_count']}**; "
                  f"limitation cards: **{synthesis['summary']['limitation_card_count']}**.", "",
                  "The detailed conclusions, exact claim evidence, and difference explanations are in `synthesis-report.md`; "
                  "machine-readable cards are in `evidence-cards.jsonl.txt`.", ""])
    if synthesis["topics"]:
        lines.extend(table(["topic_id", "classification", "scope", "quantitative scope", "sources"],
                           [[topic["topic_id"], topic["classification"], topic["scope"],
                             topic["quantitative_scope_state"], ", ".join(topic["source_coverage"])]
                            for topic in synthesis["topics"]]))
        lines.append("")
    unlinked = [row for row in field_coverage if row["unlinked_fields"]]
    if unlinked:
        lines.extend(["Field links not declared for:", ""])
        lines.extend(f"- `{row['estimand_id']}`: {', '.join(row['unlinked_fields'])}" for row in unlinked)
        lines.append("")
    else:
        lines.extend(["All core normalized fields have at least one declared exact-quote link.", ""])
    return "\n".join(lines)


def _contract_token(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def build_uncertainty(indexed: Mapping[str, Any], results: Sequence[Mapping[str, Any]],
                      unmapped_fields: Sequence[str], incomplete: Sequence[str],
                      synthesis: Mapping[str, Any], field_coverage: Sequence[Mapping[str, Any]],
                      limitations: Mapping[str, Sequence[Mapping[str, Any]]]) -> List[Dict[str, Any]]:
    uncertainty: List[Dict[str, Any]] = []
    for estimand_id, record in indexed.items():
        for dimension in DIMENSIONS:
            for path in unknown_paths(record[dimension], dimension):
                uncertainty.append({"code": "NOT_REPORTED", "estimand_id": estimand_id,
                                    "field": path, "value": NOT_REPORTED})
        for path in unknown_paths(record["estimate"], "estimate"):
            uncertainty.append({"code": "NOT_REPORTED", "estimand_id": estimand_id,
                                "field": path, "value": NOT_REPORTED})
    for result in results:
        if not result["allowed"]:
            uncertainty.append({"code": "OPERATION_BLOCKED", "operation_id": result["operation_id"],
                                 "operation": result["operation"], "reasons": result["blocking_reasons"],
                                 "impact": "No result is produced for this operation; its gate evaluation and the overall comparison are complete."})
    if not synthesis["topics"]:
        uncertainty.append({"code": "SYNTHESIS_TOPICS_MISSING",
                            "impact": "No claim-level consensus or disagreement classification can be established."})
    for row in field_coverage:
        if row["unlinked_fields"]:
            uncertainty.append({"code": "FIELD_EVIDENCE_UNLINKED", "estimand_id": row["estimand_id"],
                                "fields": row["unlinked_fields"],
                                "impact": "Exact record evidence exists, but these normalized cells lack an explicit evidence[].fields link."})
    for estimand_id, cards in limitations.items():
        if not cards:
            uncertainty.append({"code": "LIMITATIONS_NOT_DECLARED", "estimand_id": estimand_id,
                                "impact": "No evidence-linked record-level limitation card was supplied."})
    for topic in synthesis["topics"]:
        if topic["classification"] == "disagreement" and not topic["explanations"]:
            uncertainty.append({"code": "DISAGREEMENT_UNEXPLAINED", "topic_id": topic["topic_id"],
                                "impact": "The disagreement is preserved, but no evidence-linked difference explanation was supplied."})
        for explanation in topic["explanations"]:
            if explanation["status"] == "unresolved":
                uncertainty.append({"code": "UNRESOLVED_DIFFERENCE", "topic_id": topic["topic_id"],
                                    "explanation_id": explanation["explanation_id"],
                                    "impact": explanation["statement"]})
    for field in unmapped_fields:
        uncertainty.append({"code": "UNMAPPED_CONTRACT_FIELD", "field": field,
                            "impact": "Preserved with an empty value of the contracted type; no content was invented."})
    for item in incomplete:
        uncertainty.append({"code": "INCOMPLETE_WORK", "field": item, "impact": "Completion status is partial."})
    return uncertainty


def run(input_root: Path, work: Path, output: Path, strict_operations: bool = False) -> Dict[str, Any]:
    case_path = input_root / "case.json"
    task_path = input_root / "task.md"
    workorder_path = input_root / "comparison-workorder.json"
    estimands_path = work / "estimands.json"
    case = load_json(case_path)
    workorder = load_json(workorder_path)
    estimand_envelope = load_json(estimands_path)
    try:
        task_text = task_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SchemaError(f"Cannot read task.md: {exc}") from exc
    for label, value in (("case.json", case), ("comparison-workorder.json", workorder),
                         ("estimands.json", estimand_envelope)):
        if not isinstance(value, Mapping):
            raise SchemaError(f"{label} must contain a JSON object")
    case_id = case.get("case_id")
    if workorder.get("case_id") != case_id or estimand_envelope.get("case_id") != case_id:
        raise SchemaError("case_id must match exactly across case, workorder, and estimands")
    if workorder.get("task_id") != estimand_envelope.get("task_id"):
        raise SchemaError("task_id must match across workorder and estimands")
    task_id = workorder.get("task_id")
    documents = load_all_corpus_documents(input_root, case.get("corpus_documents"))
    indexed = validate_records(estimand_envelope.get("records"), documents, case_id, task_id, task_text)
    requests = validate_operation_requests(workorder.get("operation_requests"), indexed)
    limitations = validate_record_limitations(list(indexed.values()), documents)
    synthesis_topics = validate_synthesis_topics(estimand_envelope.get("synthesis_topics"), indexed, documents)
    synthesis = build_synthesis(synthesis_topics, indexed, limitations)
    field_coverage = build_field_coverage(indexed)
    # Quantitative operation gating happens only after all schema/source/preflight checks above.
    results = evaluate_all(requests, indexed)
    if strict_operations:
        ensure_operations_allowed(results)

    completion = workorder.get("completion")
    if not isinstance(completion, Mapping):
        raise SchemaError("workorder completion must be an object with three boolean flags")
    completion_flags = ("all_documents_reviewed", "all_requested_operations_evaluated",
                        "all_output_contract_fields_addressed")
    incomplete = []
    for flag in completion_flags:
        if not isinstance(completion.get(flag), bool):
            raise SchemaError(f"completion.{flag} must be boolean")
        if not completion[flag]:
            incomplete.append(flag)
    if not synthesis_topics:
        incomplete.append("synthesis_topics")
    for topic in synthesis["topics"]:
        if topic["classification"] == "disagreement" and not topic["explanations"]:
            incomplete.append(f"unexplained_disagreement:{topic['topic_id']}")
    output_contract = case.get("output_contract")
    if not isinstance(output_contract, Mapping) or not output_contract:
        raise SchemaError("case.output_contract must be a nonempty object")
    unmapped_fields = [field for field in output_contract
                       if _contract_token(field) not in RECOGNIZED_CONTRACT_TOKENS]
    status = "success" if not incomplete and not unmapped_fields else "partial"

    strata = build_strata(indexed)
    sources = build_sources(documents, indexed)
    matrix = render_matrix(case_id, task_id, documents, indexed, strata, field_coverage, synthesis, limitations)
    operations = render_operations(case_id, status, requests, results, synthesis, field_coverage)
    synthesis_report = render_synthesis_report(case_id, task_id, synthesis, field_coverage, sources, limitations)
    evidence_cards_text = render_evidence_cards(synthesis)
    evidence_cards = [json.loads(line) for line in evidence_cards_text.splitlines() if line.strip()]
    evidence_alignment = [{"topic_id": topic["topic_id"], "classification": topic["classification"],
                           "alignment": topic["alignment"], "divergence_dimensions": topic["divergence_dimensions"],
                           "quantitative_scope_state": topic["quantitative_scope_state"]}
                          for topic in synthesis["topics"]]
    output.mkdir(parents=True, exist_ok=True)
    matrix_path = output / "comparison-matrix.md"
    operations_path = output / "comparison-operations.md"
    synthesis_report_path = output / "synthesis-report.md"
    evidence_cards_path = output / "evidence-cards.jsonl.txt"
    result_path = output / "result.json"
    matrix_path.write_text(matrix, encoding="utf-8")
    operations_path.write_text(operations, encoding="utf-8")
    synthesis_report_path.write_text(synthesis_report, encoding="utf-8")
    evidence_cards_path.write_text(evidence_cards_text, encoding="utf-8")
    change_records = [
        {"sequence": 1, "path": matrix_path.name, "action": "rendered",
         "sha256": hashlib.sha256(matrix.encode("utf-8")).hexdigest()},
        {"sequence": 2, "path": operations_path.name, "action": "rendered",
         "sha256": hashlib.sha256(operations.encode("utf-8")).hexdigest()},
        {"sequence": 3, "path": synthesis_report_path.name, "action": "rendered",
         "sha256": hashlib.sha256(synthesis_report.encode("utf-8")).hexdigest()},
        {"sequence": 4, "path": evidence_cards_path.name, "action": "rendered",
         "sha256": hashlib.sha256(evidence_cards_text.encode("utf-8")).hexdigest()},
        {"sequence": 5, "path": result_path.name, "action": "rendered",
         "detail": "case_id and original output_contract keys rendered dynamically; source records were not edited"},
    ]
    for item in change_records[:4]:
        actual = hashlib.sha256((output / item["path"]).read_bytes()).hexdigest()
        if actual != item["sha256"]:
            raise OSError(f"Write verification failed for {item['path']}")
    uncertainty = build_uncertainty(indexed, results, unmapped_fields, incomplete, synthesis,
                                    field_coverage, limitations)
    context = {
        "status": status, "matrix_path": matrix_path.name, "operations_path": operations_path.name,
        "sources": sources, "uncertainty": uncertainty, "change_records": change_records,
        "operation_results": results, "strata": strata, "estimands": copy.deepcopy(list(indexed.values())),
        "synthesis": synthesis, "evidence_alignment": evidence_alignment, "evidence_cards": evidence_cards,
        "synthesis_report": synthesis_report_path.name,
        "coverage": {"sources": sources, "fields": field_coverage, "limitations": limitations,
                     "synthesis_summary": synthesis["summary"]},
    }
    result = render_result(case_id, output_contract, context)
    if result.get("case_id") != case_id or set(result) != (set(output_contract) | {"case_id"}):
        raise SchemaError("Internal result contract rendering error")
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    # Verify the actual JSON artifact and exact case identity after writing.
    verified = load_json(result_path)
    if verified != result or verified["case_id"] != case_id:
        raise OSError("result.json write verification failed")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--strict-operations", action="store_true",
                        help="Fail on any blocked operation; useful for negative tests, not normal comparisons")
    args = parser.parse_args(argv)
    try:
        result = run(args.input, args.work, args.output, args.strict_operations)
    except (SchemaError, OperationBlocked, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": result["case_id"], "status": result.get("status", "contract_specific_status"),
                      "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
