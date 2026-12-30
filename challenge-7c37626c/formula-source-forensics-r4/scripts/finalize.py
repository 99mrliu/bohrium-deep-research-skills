#!/usr/bin/env python3
"""Validate agent-authored evidence, then emit report, ledger, and contract-complete result."""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import xml.etree.ElementTree as ET

from forensics_common import (
    choose_status,
    local_name,
    read_json,
    resolve_locator_artifact,
    source_records,
    update_early_result,
    write_json,
)
from derivation_core import (
    check_steps,
    overall_for_steps,
    validate_derivation,
    verdict_counts,
)
from numeric_core import check_numeric_checks
from source_context import element_at_xpath, node_text, normalize_text, parse_xml

ORIGINS = {"source_explicit", "context_inferred", "common_knowledge", "not_reported"}
ABSENT = {"not_reported", "not reported", "unknown", "unavailable", ""}


def compact(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def document_xpaths(path: Path) -> set:
    try:
        root = parse_xml(path)
    except (ET.ParseError, OSError):
        return set()
    paths = set()

    def walk(node: ET.Element, current: str) -> None:
        paths.add(current)
        counts: Dict[str, int] = {}
        for child in list(node):
            tag = local_name(child.tag)
            counts[tag] = counts.get(tag, 0) + 1
            walk(child, current + "/" + tag + f"[{counts[tag]}]")

    walk(root, "/" + local_name(root.tag) + "[1]")
    return paths


def validate_locator(locator: Any, manifest: Dict[str, Any], formulas: Sequence[Dict[str, Any]],
                     context: str, path_cache: Dict[str, set]) -> List[str]:
    errors = []
    if not isinstance(locator, dict):
        return [context + ": source_locator must be an object"]
    raw = locator.get("artifact_path")
    if not isinstance(raw, str) or not raw:
        return [context + ": source_locator.artifact_path is required"]
    artifact = resolve_locator_artifact(manifest, raw)
    if not artifact or not artifact.get("exists"):
        return [context + ": locator artifact is not a resolvable declared artifact: " + raw]
    if locator.get("artifact_sha256") and locator["artifact_sha256"] != artifact.get("sha256"):
        errors.append(context + ": locator SHA256 does not match the declared artifact")
    precise = any(locator.get(key) not in (None, "") for key in
                  ("xpath", "document_xpath", "source_id", "page", "paragraph", "field", "figure", "table"))
    if not precise:
        errors.append(context + ": locator lacks an XPath, source ID, page/paragraph, field, figure, or table")
    source_id = locator.get("source_id")
    artifact_formulas = [x for x in formulas if x["source_locator"].get("actual_path") == artifact.get("actual_path")]
    candidates = [x for x in artifact_formulas if x.get("source_id") == source_id] if source_id else []
    if source_id and not candidates:
        errors.append(context + ": unknown formula source_id in the cited artifact: " + str(source_id))
    xpath = locator.get("xpath")
    if xpath:
        exact = [x for x in artifact_formulas if x["source_locator"]["xpath"] == xpath]
        if not exact:
            errors.append(context + ": formula XPath is not present in the extraction catalog")
        elif source_id and all(x.get("source_id") != source_id for x in exact):
            errors.append(context + ": XPath and source_id identify different formulas")
    document_xpath = locator.get("document_xpath")
    if document_xpath:
        actual = artifact["actual_path"]
        if actual not in path_cache:
            path_cache[actual] = document_xpaths(Path(actual))
        if not path_cache[actual]:
            errors.append(context + ": document_xpath cannot be validated because the cited artifact is not parseable XML")
        elif document_xpath not in path_cache[actual]:
            errors.append(context + ": document_xpath is not present in the declared XML")
    return errors


def validate_evidence_text(variable: Dict[str, Any], manifest: Dict[str, Any],
                           root_cache: Dict[str, ET.Element]) -> List[str]:
    if variable.get("origin") != "source_explicit":
        return []
    locator = variable.get("source_locator", {})
    artifact = resolve_locator_artifact(manifest, locator.get("artifact_path", "")) if isinstance(locator, dict) else None
    if not artifact or not artifact.get("exists"):
        return []
    evidence = normalize_text(str(variable.get("evidence_text", "")))
    if not evidence:
        return []
    actual = artifact["actual_path"]
    if actual not in root_cache:
        try:
            root_cache[actual] = parse_xml(Path(actual))
        except (ET.ParseError, OSError):
            return []
    root = root_cache[actual]
    node = element_at_xpath(root, locator.get("document_xpath", "")) if locator.get("document_xpath") else root
    if node is None:
        return []
    available = node_text(node)
    if evidence not in available:
        return ["variable %s: source_explicit evidence_text is not present in the cited source context" % variable.get("symbol")]
    return []


def validate_schema_type(value: Any, schema: Any, context: str) -> List[str]:
    """Validate the JSON-schema subset used by output contracts, without dependencies."""
    if not isinstance(schema, dict):
        return []
    errors: List[str] = []
    expected = schema.get("type")
    matches = {
        "string": isinstance(value, str),
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
        "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value),
        "null": value is None,
    }
    if isinstance(expected, list):
        if not any(matches.get(item, False) for item in expected):
            errors.append(context + ": expected type " + "|".join(expected))
    elif expected in matches and not matches[expected]:
        errors.append(context + ": expected type " + str(expected))
    if "enum" in schema and value not in schema["enum"]:
        errors.append(context + ": value is outside the contract enum")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(context + ": missing nested required field " + str(key))
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value:
                    errors.extend(validate_schema_type(value[key], child_schema, context + "." + str(key)))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(validate_schema_type(item, schema["items"], context + "[%d]" % index))
    return errors


def validate_analysis(analysis: Dict[str, Any], manifest: Dict[str, Any],
                       catalog: Dict[str, Any], root_cache: Optional[Dict[str, ET.Element]] = None) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    issues: List[str] = []
    formulas = catalog.get("formulas", [])
    publisher_index = catalog.get("publisher_file_index")
    expected = [x for x in formulas if publisher_index is None or x["file_index"] == publisher_index]
    path_cache: Dict[str, set] = {}
    root_cache = root_cache if root_cache is not None else {}
    variables = analysis.get("variable_definitions", [])
    explanations = analysis.get("formula_explanations", [])
    if not isinstance(variables, list):
        return ["variable_definitions must be an array"], issues
    if not isinstance(explanations, list):
        return ["formula_explanations must be an array"], issues

    defined_symbols = set()
    for index, variable in enumerate(variables):
        context = f"variable_definitions[{index}]"
        if not isinstance(variable, dict):
            errors.append(context + ": must be an object")
            continue
        symbol = variable.get("symbol")
        origin = variable.get("origin")
        if not isinstance(symbol, str) or not symbol:
            errors.append(context + ": symbol is required")
            continue
        if symbol in defined_symbols:
            errors.append(context + ": duplicate definition for symbol " + symbol)
        defined_symbols.add(symbol)
        occurrences = [x for x in formulas for occurrence in x.get("symbol_occurrences", [])
                       if occurrence["symbol"] == symbol]
        if not occurrences:
            errors.append(context + ": symbol is not an mi occurrence in the MathML catalog; automatic tokens cannot be promoted to definitions")
        if origin not in ORIGINS:
            errors.append(context + ": invalid origin " + repr(origin))
        definition = variable.get("definition", "not_reported")
        if origin == "not_reported" and str(definition).strip().lower() not in ABSENT:
            errors.append(context + ": not_reported origin cannot carry an invented definition")
        if origin != "not_reported" and str(definition).strip().lower() in ABSENT:
            errors.append(context + ": non-not_reported origin requires an explicit definition or inference statement")
        for field in ("unit", "range"):
            if field not in variable or variable[field] is None or str(variable[field]).strip() == "":
                issues.append(context + ": " + field + " should be explicitly not_reported when absent")
        if origin == "source_explicit" and not str(variable.get("evidence_text", "")).strip():
            errors.append(context + ": source_explicit definition needs verbatim evidence_text")
        if origin in {"context_inferred", "common_knowledge"} and not str(variable.get("rationale", "")).strip():
            errors.append(context + ": " + str(origin) + " requires rationale distinct from source fact")
        errors.extend(validate_locator(variable.get("source_locator"), manifest, formulas, context, path_cache))
        errors.extend(validate_evidence_text(variable, manifest, root_cache))

    explained = set()
    for index, explanation in enumerate(explanations):
        context = f"formula_explanations[{index}]"
        if not isinstance(explanation, dict):
            errors.append(context + ": must be an object")
            continue
        source_id = explanation.get("source_id")
        structure_hash = explanation.get("structure_hash")
        matches = [x for x in formulas if (source_id and x.get("source_id") == source_id) or
                   (structure_hash and x.get("structure_hash") == structure_hash)]
        if source_id and structure_hash:
            matches = [x for x in formulas if x.get("source_id") == source_id and x.get("structure_hash") == structure_hash]
            if not matches:
                errors.append(context + ": source_id and structure_hash do not identify the same formula")
        elif not matches:
            errors.append(context + ": formula reference is absent from the catalog")
        if source_id:
            if source_id in explained:
                errors.append(context + ": duplicate explanation for " + source_id)
            explained.add(source_id)
        if not str(explanation.get("explanation", "")).strip():
            # Unfinished scientific interpretation is a completeness issue;
            # retain all extracted evidence and return an honest partial result.
            issues.append(context + ": explanation is empty")
        errors.extend(validate_locator(explanation.get("source_locator"), manifest, formulas, context, path_cache))
        if len(matches) == 1 and isinstance(explanation.get("source_locator"), dict):
            locator = explanation["source_locator"]
            artifact = resolve_locator_artifact(manifest, locator.get("artifact_path", ""))
            if artifact:
                artifact_formulas = [x for x in formulas if x["source_locator"].get("actual_path") == artifact.get("actual_path")]
                located = [x for x in artifact_formulas
                           if (locator.get("xpath") and x["source_locator"]["xpath"] == locator.get("xpath"))
                           or (locator.get("source_id") and x.get("source_id") == locator.get("source_id"))]
                if len(located) == 1 and located[0]["structure_hash"] != matches[0]["structure_hash"]:
                    errors.append(context + ": explanation reference and source_locator identify different formulas")

    for formula in expected:
        occurrences = {x["symbol"] for x in formula.get("symbol_occurrences", [])}
        missing = sorted(occurrences - defined_symbols)
        if missing:
            issues.append("source_id=" + str(formula.get("source_id")) + ": identifier occurrences lack agent-authored definitions/not_reported entries: " + ", ".join(missing))
        if formula.get("source_id") and formula["source_id"] not in explained:
            issues.append("source_id=" + str(formula["source_id"]) + ": publisher formula lacks an explanation")
        if not formula.get("source_id"):
            matching = [x for x in explanations if x.get("structure_hash") == formula["structure_hash"]]
            if not matching:
                issues.append("structure_hash=" + formula["structure_hash"] + ": formula without source ID lacks an explanation")
    if not formulas and (variables or explanations):
        errors.append("No formula representation exists; variable/formula claims must not be reverse engineered")
    return errors, issues


def validate_derivation_evidence(derivation: Dict[str, Any], catalog: Dict[str, Any],
                                 defined_symbols: set) -> List[str]:
    """Bind every derivation source and variable to the extracted evidence."""
    errors = []
    known_ids = {str(x.get("source_id")) for x in catalog.get("formulas", []) if x.get("source_id")}
    known_hashes = {x.get("structure_hash") for x in catalog.get("formulas", [])}
    for variable in derivation.get("variables", []):
        name = variable.get("name")
        symbol = variable.get("symbol", variable.get("mathml_symbol", name))
        if symbol not in defined_symbols:
            errors.append("derivation variable %s (symbol %s) lacks a variable_definitions evidence entry" % (name, symbol))
        source = variable.get("source", {})
        if source.get("formula_id") not in known_ids | known_hashes:
            errors.append("derivation variable %s cites an unknown formula_id" % name)
    for item in derivation.get("assumptions", []) + derivation.get("steps", []):
        source = item.get("source", {})
        if source.get("formula_id") not in known_ids | known_hashes:
            errors.append("derivation %s cites an unknown formula_id: %s" %
                          (item.get("id"), source.get("formula_id")))
    return errors


def locator_text(locator: Dict[str, Any]) -> str:
    parts = [str(locator.get("artifact_path", ""))]
    for key in ("document_xpath", "xpath", "source_id", "page", "paragraph", "field"):
        if locator.get(key) not in (None, ""):
            parts.append(key + "=" + str(locator[key]))
    return "; ".join(parts)


def render_report(analysis: Dict[str, Any], catalog: Dict[str, Any], result: Dict[str, Any],
                  validation: Dict[str, Any]) -> str:
    synthetic = result.get("synthetic", False)
    title = "# " + ("SYNTHETIC — " if synthetic else "") + "Formula Source Forensics Report"
    lines = [title, "", "- case_id: `" + str(result["case_id"]) + "`",
             "- status: `" + str(result["status"]) + "`",
              "- scope: publisher MathML structure, source locators, variable-definition evidence, derived-subset completeness, source-bound derivations, and exact numeric/dimension checks",
             "- visual confirmation: **not performed; MathML evidence only**",
             "- reverse engineering / zero filling: **not performed**", ""]
    lines += ["## Source files", "", "| Role | Declared path | Actual path | SHA256 | Formula count |",
              "|---|---|---|---|---:|"]
    for source in catalog.get("source_files", []):
        lines.append("| " + " | ".join([compact(source.get("role")), compact(source.get("declared_path")),
                                      compact(source.get("actual_path")), "`" + compact(source.get("sha256")) + "`",
                                      str(source.get("formula_count", 0))]) + " |")
    if not catalog.get("source_files"):
        lines.append("| none | no formula-bearing declared artifact | — | — | 0 |")
    comparison = catalog.get("comparison", {})
    lines += ["", "## Derived-subset completeness", "", "- comparison status: `" + str(comparison.get("status")) + "`",
              "- publisher formulas: " + str(comparison.get("publisher_formula_count", 0)),
              "- derived formulas: " + str(comparison.get("derived_formula_count", 0)),
              "- missing from source-formulas / publisher-only: " + str(len(comparison.get("missing_from_source_formulas", []))),
              "- orphan derived formulas: " + str(len(comparison.get("orphan_source_formulas", []))),
              "- same-ID structure mismatches: " + str(len(comparison.get("structure_mismatches_for_same_source_id", []))),
              "- duplicate groups: " + str(len(comparison.get("duplicate_groups", []))),
              "- matching rule: " + str(comparison.get("matching_rule", "not applicable")), ""]
    for item in comparison.get("missing_from_source_formulas", []):
        lines.append("- **MISSING / PUBLISHER ONLY**: `" + str(item["publisher"].get("source_id")) + "`; hash `" + item["publisher"]["structure_hash"] + "`")
    for item in comparison.get("orphan_source_formulas", []):
        lines.append("- **ORPHAN**: `" + str(item["derived"].get("source_id")) + "`")
    lines += ["", "## Formula catalog", ""]
    for source in catalog.get("source_files", []):
        lines += ["### " + str(source["declared_path"]), ""]
        for formula in [x for x in catalog.get("formulas", []) if x["file_index"] == source["file_index"]]:
            label = formula.get("source_id") or "no source ID; sha256:" + formula["structure_hash"]
            lines += ["#### " + label, "", "- formula number: " + str(formula.get("formula_number") or "not_reported"),
                      "- MathML XPath: `" + formula["source_locator"]["xpath"] + "`",
                      "- structure SHA256: `" + formula["structure_hash"] + "`", "", "```latex",
                      formula["latex"], "```", "", "- identifier occurrences (not definitions): " +
                      (", ".join("`" + x["symbol"] + "`" for x in formula["symbol_occurrences"]) or "none"), ""]
            for warning in formula.get("warnings", []):
                lines.append("- WARNING `" + warning["code"] + "`: " + warning["detail"] + " (`" + warning["locator"] + "`)")
            lines.append("")
    lines += ["## Agent-authored variable evidence", "",
              "| Symbol | Definition | Unit | Range | Origin | Precise source |", "|---|---|---|---|---|---|"]
    for variable in analysis.get("variable_definitions", []):
        lines.append("| " + " | ".join(["`" + compact(variable.get("symbol")) + "`", compact(variable.get("definition")),
                                      compact(variable.get("unit", "not_reported")), compact(variable.get("range", "not_reported")),
                                      compact(variable.get("origin")), compact(locator_text(variable.get("source_locator", {})))]) + " |")
    if not analysis.get("variable_definitions"):
        lines.append("| — | not_reported | not_reported | not_reported | not_reported | no formula material |")
    lines += ["", "## Formula explanations", ""]
    for explanation in analysis.get("formula_explanations", []):
        lines += ["### " + str(explanation.get("source_id") or explanation.get("structure_hash")), "",
                  str(explanation.get("explanation", "")), "", "Source: " + locator_text(explanation.get("source_locator", {})), ""]
    if not analysis.get("formula_explanations"):
        lines += ["No formula explanations: formula representation is absent or unresolved.", ""]
    lines += ["", "## Derivations and recomputation", ""]
    derivations = analysis.get("derivations", analysis.get("derivation_steps", []))
    if derivations:
        for index, step in enumerate(derivations, 1):
            lines.append(str(index) + ". " + str(step))
    else:
        lines.append("No readable prose derivation was claimed.")
    recomputation = result.get("recomputation", {"status": "not_performed"})
    if recomputation.get("steps"):
        lines += ["", "- checked overall: `" + str(recomputation.get("overall_status")) + "`",
                  "- verdict counts: `" + __import__("json").dumps(recomputation.get("verdict_counts", {}), sort_keys=True) + "`", ""]
        for step in recomputation["steps"]:
            lines.append("- `" + str(step["id"]) + "` **" + str(step["verdict"]).upper() + "** — `" +
                         str(step["expression"]) + "`; source `" + str(step.get("source", {})) + "`")
            for sample in step.get("samples", []):
                if "value" in sample:
                    lines.append("  - witness value: `" + str(sample["value"]) + "`; reference: `" +
                                 str(sample.get("reference_value", "not_applicable")) + "`")
            for reason in step.get("reasons", []):
                lines.append("  - " + str(reason))
    lines += ["", "```json", __import__("json").dumps(
        {key: value for key, value in recomputation.items() if key not in {"steps", "variables", "assumptions"}},
        ensure_ascii=False, indent=2), "```"]
    numeric = result.get("numeric_verification")
    if numeric:
        lines += ["## Numeric substitution and dimension checks", "",
                  "- overall: `" + str(numeric.get("status")) + "`", ""]
        for check in numeric.get("checks", []):
            lines.append("- `" + str(check.get("id")) + "` **" + str(check.get("status")).upper() + "** — value `" +
                         str(check.get("exact_value", "not_reported")) + "`; formula `" + str(check.get("formula_id")) + "`")
            if check.get("computed_dimension"):
                lines.append("  - dimension: `" + str(check["computed_dimension"]) + "`; expected: `" +
                             str(check.get("expected_dimension", "not_requested")) + "`")
            for reason in check.get("reasons", []):
                lines.append("  - " + str(reason))
        lines.append("")
    lines += ["## Uncertainties and validation", ""]
    for uncertainty in result.get("uncertainties", []):
        lines.append("- " + str(uncertainty))
    lines += ["- validation errors: " + str(len(validation["errors"])),
              "- validation completeness issues: " + str(len(validation["issues"])),
              "- contract required fields present: " + str(validation["required_fields_present"]), ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--analysis", type=Path, required=True)
    args = parser.parse_args()
    manifest_path = args.manifest.resolve()
    manifest = read_json(manifest_path)
    output_dir = Path(manifest["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "formula_report.md"
    ledger_path = output_dir / "provenance_ledger.json"
    output_catalog_path = output_dir / "formula_catalog.json"
    try:
        analysis = read_json(args.analysis.resolve())
        if not isinstance(analysis, dict):
            raise ValueError("analysis.json must be an object")
        catalog = read_json(args.catalog.resolve())
        if not isinstance(catalog, dict):
            raise ValueError("formula_catalog.json must be an object")
    except Exception as exc:
        message = "finalize input failed: " + str(exc)
        report_path.write_text("# Formula Source Forensics Report\n\n" + message + "\n", encoding="utf-8")
        write_json(ledger_path, {"case_id": manifest["case_id"], "status": "failed", "errors": [message]})
        update_early_result(manifest_path, {"status": choose_status("failed", manifest["status_enum"]),
                                            "uncertainties": [message]},
                            {"stage": "finalize", "change": "input_validation_failed", "detail": message})
        print(message, file=sys.stderr)
        return 2

    if str(analysis.get("case_id", manifest["case_id"])) != manifest["case_id"]:
        analysis_errors = ["analysis case_id does not match bootstrap case_id"]
    else:
        analysis_errors = []
    root_cache: Dict[str, ET.Element] = {}
    errors, issues = validate_analysis(analysis, manifest, catalog, root_cache)
    errors = analysis_errors + errors
    derivation = analysis.get("derivation")
    derivation_check = None
    if derivation is not None and catalog.get("source_files"):
        try:
            validated_derivation = validate_derivation(derivation, manifest["case_id"])
            derivation_errors = validate_derivation_evidence(
                validated_derivation, catalog,
                {x.get("symbol") for x in analysis.get("variable_definitions", []) if isinstance(x, dict)},
            )
            errors.extend(derivation_errors)
            checked_steps = check_steps(validated_derivation)
            derivation_check = {
                "case_id": manifest["case_id"],
                "synthetic": bool(manifest.get("synthetic") or analysis.get("synthetic")),
                "overall_status": "failed" if derivation_errors else overall_for_steps(checked_steps),
                "verdict_counts": verdict_counts(checked_steps),
                "variables": validated_derivation["variables"],
                "assumptions": validated_derivation["assumptions"],
                "steps": checked_steps,
                "uncertainty": validated_derivation.get("uncertainty", []),
                "source_binding_errors": derivation_errors,
            }
            if derivation_errors:
                derivation_check["overall_status"] = "failed"
        except Exception as exc:
            errors.append("derivation validation failed: " + str(exc))
            derivation_check = {"case_id": manifest["case_id"], "status": "failed", "errors": [str(exc)]}
    elif derivation is not None:
        # No formula representation: never evaluate or promote a supplied
        # derivation into evidence. Keep an explicit refusal record instead.
        derivation_check = {
            "case_id": manifest["case_id"],
            "synthetic": bool(manifest.get("synthetic") or analysis.get("synthetic")),
            "overall_status": "insufficient_evidence",
            "verdict_counts": {"exact_verified": 0, "numeric_witness": 0, "blocked": 0, "violated": 0},
            "steps": [],
            "uncertainty": ["A derivation was supplied without formula evidence and was not evaluated."],
        }
    numeric_verification = None
    if "numeric_checks" in analysis:
        if catalog.get("source_files"):
            numeric_verification, numeric_errors = check_numeric_checks(analysis.get("numeric_checks"), catalog)
            errors.extend(numeric_errors)
        else:
            numeric_verification = {"status": "insufficient_evidence", "checks": [],
                                    "counts": {"verified": 0, "violated": 0, "blocked": 0},
                                    "reasons": ["Numeric checks were supplied without formula evidence and were not evaluated."]}
    payload = analysis.get("contract_payload", {})
    if not isinstance(payload, dict):
        errors.append("contract_payload must be an object")
        payload = {}
    result = read_json(Path(manifest["result_path"]))
    result.update(payload)
    result["case_id"] = manifest["case_id"]
    result["variable_definitions"] = analysis.get("variable_definitions", [])
    result["formula_explanations"] = analysis.get("formula_explanations", [])
    result["derivations"] = analysis.get("derivations", analysis.get("derivation_steps", []))
    if derivation_check is not None:
        result["recomputation"] = derivation_check
    else:
        result["recomputation"] = analysis.get("recomputation", {"status": "not_performed"})
    if numeric_verification is not None:
        result["numeric_verification"] = numeric_verification
    result["synthetic"] = bool(manifest.get("synthetic") or analysis.get("synthetic"))

    contract_errors: List[str] = []
    properties = manifest.get("contract_properties", {})
    for field in manifest["required_fields"]:
        if field in result:
            contract_errors.extend(validate_schema_type(result[field], properties.get(field, {}), field))
    errors.extend(contract_errors)
    standard_fields = {"case_id", "status", "run_status", "sources", "uncertainties", "change_records",
                       "formula_catalog", "variable_definitions", "formula_explanations", "derivations",
                       "recomputation", "validation"}
    for field in manifest["required_fields"]:
        if field not in standard_fields and field in payload and payload[field] in (None, ""):
            issues.append("contract field remains an unfinished scaffold placeholder: " + field)

    if not catalog.get("source_files"):
        requested = "insufficient_evidence"
    elif catalog.get("status") == "failed" or errors:
        requested = "failed"
    elif catalog.get("status") == "partial" or issues or (
            derivation_check and derivation_check.get("overall_status") != "complete"):
        requested = "partial"
    elif numeric_verification and numeric_verification.get("status") not in {"complete", "not_requested"}:
        requested = "partial"
    else:
        requested = str(analysis.get("status", payload.get("status", "success")))
    selected = choose_status(requested, manifest["status_enum"])
    result["status"] = selected
    if "run_status" in manifest["required_fields"]:
        result["run_status"] = selected
    result["sources"] = source_records(manifest)

    uncertainties = analysis.get("uncertainties", [])
    if not isinstance(uncertainties, list):
        errors.append("uncertainties must be an array")
        uncertainties = []
    uncertainties = [str(x) for x in uncertainties]
    uncertainties += [str(x.get("detail", x)) for x in catalog.get("warnings", [])]
    uncertainties += issues + errors
    if not catalog.get("source_files"):
        uncertainties.append("No MathML or raw formula data was supplied; missing derivations and values remain not_reported, never zero.")
    result["uncertainties"] = list(dict.fromkeys(uncertainties))

    write_json(output_catalog_path, catalog)
    if derivation_check is not None:
        derivation_path = output_dir / "derivation_check.json"
        write_json(derivation_path, derivation_check)
        result["derivation_check"] = str(derivation_path)
    if numeric_verification is not None:
        numeric_path = output_dir / "numeric_check.json"
        write_json(numeric_path, numeric_verification)
        result["numeric_check"] = str(numeric_path)
    result["formula_catalog"] = str(output_catalog_path)
    result["catalog_summary"] = {
        "formula_count": catalog.get("formula_count", 0),
        "comparison_status": catalog.get("comparison", {}).get("status"),
        "missing_from_source_formulas": len(catalog.get("comparison", {}).get("missing_from_source_formulas", [])),
        "orphan_source_formulas": len(catalog.get("comparison", {}).get("orphan_source_formulas", [])),
        "duplicate_groups": len(catalog.get("comparison", {}).get("duplicate_groups", [])),
    }
    missing_fields = [x for x in manifest["required_fields"] if x not in result]
    if missing_fields:
        errors.append("contract required fields missing: " + ", ".join(missing_fields))
    if not str(result.get("answer", "")).strip():
        result["answer"] = ("No formula representation was available; only explicit non-formula facts may be reported."
                            if not catalog.get("source_files") else "See the formula catalog, evidence ledger, and source completeness audit.")
    validation = {"errors": errors, "issues": issues,
                  "required_fields": manifest["required_fields"], "required_fields_present": not missing_fields,
                  "automatic_tokens_used_as_definitions": False}
    result["validation"] = validation
    changes = result.get("change_records", [])
    analysis_changes = analysis.get("change_records", [])
    if isinstance(analysis_changes, list):
        changes.extend(analysis_changes)
    changes.append({"stage": "finalize", "change": "wrote_report_ledger_and_final_result",
                    "status": selected, "validation_error_count": len(errors),
                    "validation_issue_count": len(issues)})
    result["change_records"] = changes
    result["formula_report"] = str(report_path)
    result["provenance_ledger"] = str(ledger_path)

    ledger = {
        "case_id": manifest["case_id"], "synthetic": result["synthetic"], "status": selected,
        "scope": "MathML/source-ID/page-or-paragraph/variable-definition/subset-completeness provenance; not an SI audit or derivation engine",
        "sources": source_records(manifest),
        "source_files": catalog.get("source_files", []),
        "formula_provenance": [{"source_id": x.get("source_id"), "structure_hash": x["structure_hash"],
                                "source_locator": x["source_locator"], "formula_number": x.get("formula_number")}
                               for x in catalog.get("formulas", [])],
        "comparison": catalog.get("comparison", {}),
        "variable_definition_evidence": analysis.get("variable_definitions", []),
        "formula_explanations": analysis.get("formula_explanations", []),
        "derivation_check": derivation_check,
        "numeric_verification": numeric_verification,
        "uncertainties": result["uncertainties"], "validation": validation,
        "change_records": changes, "visual_confirmation": "not_performed_mathml_only",
    }
    write_json(ledger_path, ledger)
    report_path.write_text(render_report(analysis, catalog, result, validation), encoding="utf-8", newline="\n")
    # Validation errors discovered after status selection still force an honest failed result.
    if errors and selected != choose_status("failed", manifest["status_enum"]):
        selected = choose_status("failed", manifest["status_enum"])
        result["status"] = selected
        if "run_status" in manifest["required_fields"]:
            result["run_status"] = selected
        if result.get("change_records"):
            result["change_records"][-1]["status"] = selected
        result["uncertainties"] = list(dict.fromkeys(result.get("uncertainties", []) + errors))
        ledger["status"] = selected
        ledger["uncertainties"] = result["uncertainties"]
        ledger["change_records"] = result["change_records"]
        write_json(ledger_path, ledger)
        report_path.write_text(render_report(analysis, catalog, result, validation), encoding="utf-8", newline="\n")
    write_json(Path(manifest["result_path"]), result)
    print("formula_report=" + str(report_path))
    print("provenance_ledger=" + str(ledger_path))
    print("result=" + manifest["result_path"])
    print("status=" + str(result["status"]))
    print("validation_errors=" + str(len(errors)))
    print("validation_issues=" + str(len(issues)))
    if errors:
        for error in errors:
            print("ERROR: " + error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
