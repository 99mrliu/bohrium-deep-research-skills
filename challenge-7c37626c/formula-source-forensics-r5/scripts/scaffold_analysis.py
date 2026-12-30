#!/usr/bin/env python3
"""Create a source-bound analysis skeleton and workplan without inventing answers."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List

from forensics_common import placeholder_for, read_json, write_json


def build_skeleton(manifest: Dict[str, Any], catalog: Dict[str, Any]) -> Dict[str, Any]:
    publisher = catalog.get("publisher_file_index")
    formulas = [item for item in catalog.get("formulas", [])
                if publisher is None or item.get("file_index") == publisher]
    symbols: List[str] = []
    variable_definitions = []
    for formula in formulas:
        for occurrence in formula.get("symbol_occurrences", []):
            symbol = occurrence["symbol"]
            if symbol in symbols:
                continue
            symbols.append(symbol)
            locator = dict(formula["source_locator"])
            locator["locator_type"] = "formula_occurrence_not_a_definition"
            variable_definitions.append({
                "symbol": symbol,
                "definition": "not_reported",
                "unit": "not_reported",
                "range": "not_reported",
                "origin": "not_reported",
                "source_locator": locator,
                "scaffold_note": "Replace only after reading a context candidate or other declared source; occurrence is not a definition.",
            })
    formula_explanations = []
    for formula in formulas:
        formula_explanations.append({
            "source_id": formula.get("source_id"),
            "structure_hash": formula["structure_hash"],
            "explanation": "",
            "source_locator": dict(formula["source_locator"]),
            "context_candidates": formula.get("context_candidates", []),
            "scaffold_note": "Explain structure, task relevance, assumptions, domain, and limits from the actual source.",
        })
    reserved = {"case_id", "status", "run_status", "sources", "uncertainties", "change_records",
                "formula_catalog", "variable_definitions", "formula_explanations", "derivations",
                "recomputation", "validation"}
    payload: Dict[str, Any] = {}
    for field in manifest.get("required_fields", []):
        if field not in reserved:
            payload[field] = placeholder_for(field, manifest.get("contract_properties", {}).get(field, {}))
    return {
        "case_id": manifest["case_id"],
        "synthetic": bool(manifest.get("synthetic")),
        "status": "partial",
        "variable_definitions": variable_definitions,
        "formula_explanations": formula_explanations,
        "derivations": [],
        "derivation": None,
        "numeric_checks": [],
        "recomputation": {"status": "not_performed", "reason": "Scaffold only; no scientific derivation has been authored."},
        "uncertainties": ["Scaffold contains not_reported placeholders and must be completed from the actual task and source context."],
        "contract_payload": payload,
        "change_records": [{"stage": "scaffold", "change": "created_source_bound_analysis_skeleton",
                            "detail": "No definitions, explanations, derivations, or numeric values were invented."}],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = read_json(args.manifest.resolve())
    catalog = read_json(args.catalog.resolve())
    skeleton = build_skeleton(manifest, catalog)
    write_json(args.output.resolve(), skeleton)
    publisher = catalog.get("publisher_file_index")
    formulas = [item for item in catalog.get("formulas", [])
                if publisher is None or item.get("file_index") == publisher]
    workplan = {
        "case_id": manifest["case_id"],
        "task": manifest.get("task", {}),
        "required_fields": manifest.get("required_fields", []),
        "status_enum": manifest.get("status_enum", []),
        "formula_count": len(catalog.get("formulas", [])),
        "publisher_formula_count": len(formulas),
        "formula_worklist": [{"source_id": item.get("source_id"), "structure_hash": item["structure_hash"],
                              "formula_number": item.get("formula_number"), "latex": item["latex"],
                              "xpath": item["source_locator"]["xpath"],
                              "context_candidate_count": len(item.get("context_candidates", [])),
                              "identifier_occurrences": [x["symbol"] for x in item.get("symbol_occurrences", [])]}
                             for item in formulas],
        "unresolved": ["Read task.md and map every required output field.",
                       "Read each context candidate; promote a symbol to source_explicit only with verbatim evidence.",
                       "Author explanations and only source-supported derivations/numeric checks.",
                       "Run finalize and inspect result.json plus the human report."],
    }
    workplan_path = Path(manifest["work_dir"]) / "workplan.json"
    write_json(workplan_path, workplan)
    print("analysis_skeleton=" + str(args.output.resolve()))
    print("workplan=" + str(workplan_path))
    print("publisher_formulas=" + str(len(formulas)))
    print("identifier_symbols=" + str(len(skeleton["variable_definitions"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
