#!/usr/bin/env python3
"""Validate an agent-authored causal review and render auditable outputs.

This program never infers causes from raw text. It only validates references and
computes evidence coverage, check discrimination, resource constraints, and a
 deterministic (non-probabilistic) action order.
"""

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys


CORE_FIELDS = (
    "trends",
    "anomalies",
    "cause_candidates",
    "recheck_steps",
    "next_experiments",
)
AUX_FIELDS = ("experimental_plan", "evidence_and_risks", "confirmations")
ALL_OUTPUT_FIELDS = CORE_FIELDS + AUX_FIELDS
STANDARD_OUTPUT_FIELDS = set(ALL_OUTPUT_FIELDS) | {
    "case_id", "status", "output_contract", "sources", "uncertainty",
    "change_records", "limitations",
}
TOP_LEVEL_REQUIRED = (
    "research_goal",
    "hypotheses",
    "observations",
    "candidates",
    "controls",
    "checks",
    "resources",
    "expert_confirmations",
)
RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
EXIT_SUCCESS = 0
EXIT_PARTIAL = 2
EXIT_UNABLE = 3
EXIT_USAGE = 4


def dump_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8")


def load_json(path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def is_empty(value):
    return value is None or value == "" or value == [] or value == {}


def finite_positive(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def file_fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def resolve_json_locator(document, locator):
    """Resolve common JSON pointers and simple $.a[0].b selectors."""
    if locator in ("", "$", "/"):
        return document
    if locator.startswith("/"):
        current = document
        for raw in locator[1:].split("/"):
            token = raw.replace("~1", "/").replace("~0", "~")
            if isinstance(current, dict) and token in current:
                current = current[token]
            elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
                current = current[int(token)]
            else:
                raise KeyError(token)
        return current
    if not locator.startswith("$."):
        raise ValueError("not a JSON locator")
    tokens = re.findall(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)(?::(\d+))?\]", locator[1:])
    current = document
    for name, index, stop in tokens:
        if name:
            if isinstance(current, list):
                if not all(isinstance(item, dict) and name in item for item in current):
                    raise KeyError(name)
                current = [item[name] for item in current]
                continue
            if not isinstance(current, dict) or name not in current:
                raise KeyError(name)
            current = current[name]
        elif stop:
            if not isinstance(current, list):
                raise KeyError(index)
            current = current[int(index):int(stop)]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise KeyError(index)
            current = current[int(index)]
    return current


def locator_semantics(candidate, locator):
    """Return a semantic-check label, or None when the locator cannot resolve."""
    if candidate.suffix.lower() != ".json":
        return "locator_present_unverified"
    try:
        document = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "locator_present_unverified"
    try:
        resolve_json_locator(document, locator)
    except (KeyError, ValueError, IndexError, TypeError):
        return None
    return "json_pointer_resolved"


def observable_prediction(value):
    text = " ".join(value.split())
    vague = re.fullmatch(
        r"(?:the\s+)?(?:candidate\s+)?(?:is\s+)?(?:more|less|most|least)\s+likely(?:.*)?",
        text,
        flags=re.IGNORECASE,
    )
    return bool(text) and not vague


def issue(issues, code, message, path, severity="error", item_id=None):
    record = {
        "severity": severity,
        "code": code,
        "path": path,
        "message": message,
    }
    if item_id is not None:
        record["id"] = item_id
    issues.append(record)


def base_result(case):
    contract = copy.deepcopy(case.get("output_contract"))
    result = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "output_contract": contract,
        "trends": [],
        "anomalies": [],
        "cause_candidates": [],
        "recheck_steps": [],
        "next_experiments": [],
        "experimental_plan": [],
        "evidence_and_risks": {"state": "not_adjudicated"},
        "confirmations": {
            "items": [],
            "missing_required": [],
            "note": "No confirmation is inferred or granted by the script.",
        },
        "sources": [],
        "uncertainty": [
            "Adjudication has not run; no causal ranking or finding is available."
        ],
        "change_records": [
            {
                "sequence": 1,
                "action": "init",
                "status": "partial",
                "details": "Created a partial-first result; no evidence was adjudicated.",
            }
        ],
        "limitations": [
            "An agent-authored review.json based on the actual task and materials has not yet been validated."
        ],
    }
    fields, _ = contract_fields(contract)
    for field in fields:
        if field not in result:
            result[field] = None
    return result


def contract_fields(contract):
    """Return required result keys for common contract encodings.

    Supported: required_fields/required_output_fields/required_sections lists;
    fields as a list or object; JSON-Schema-like properties+required; nested
    schema/json_schema/result/result_json objects; a bare list; or a direct map
    containing one or more standard output keys.
    """
    if isinstance(contract, list):
        if contract and all(nonempty_text(item) for item in contract):
            return list(dict.fromkeys(contract)), None
        return [], "The output_contract list must contain nonempty field names."

    if not isinstance(contract, dict) or not contract:
        return [], "output_contract is absent, empty, or not an object/list."

    for key in ("required_fields", "required_output_fields", "required_sections"):
        value = contract.get(key)
        if isinstance(value, list):
            names = []
            for entry in value:
                if nonempty_text(entry):
                    names.append(entry)
                elif isinstance(entry, dict) and nonempty_text(entry.get("name")):
                    if entry.get("required", True):
                        names.append(entry["name"])
                else:
                    return [], "output_contract.%s contains an invalid field entry." % key
            if names:
                return list(dict.fromkeys(names)), None
            return [], "output_contract.%s is empty." % key

    if "fields" in contract:
        fields = contract["fields"]
        if isinstance(fields, dict) and fields:
            names = [
                key
                for key, spec in fields.items()
                if not isinstance(spec, dict) or spec.get("required", True)
            ]
            return (names, None) if names else ([], "output_contract.fields has no required fields.")
        if isinstance(fields, list) and fields:
            names = []
            for entry in fields:
                if nonempty_text(entry):
                    names.append(entry)
                elif isinstance(entry, dict) and nonempty_text(entry.get("name")):
                    if entry.get("required", True):
                        names.append(entry["name"])
                else:
                    return [], "output_contract.fields contains an invalid field entry."
            return (list(dict.fromkeys(names)), None) if names else ([], "No required fields parsed.")

    if isinstance(contract.get("properties"), dict) and contract["properties"]:
        properties = contract["properties"]
        required = contract.get("required")
        if isinstance(required, list):
            names = [item for item in required if nonempty_text(item)]
            unknown = sorted(set(names) - set(properties))
            if unknown:
                return [], "Required contract fields are absent from properties: " + ", ".join(unknown)
            return (names, None) if names else ([], "output_contract.required is empty.")
        return list(properties), None

    for key in ("schema", "json_schema", "result", "result_json"):
        if key in contract:
            names, error = contract_fields(contract[key])
            if error:
                return [], "output_contract.%s: %s" % (key, error)
            return names, None

    direct = [key for key in ALL_OUTPUT_FIELDS if key in contract]
    direct.extend(
        key
        for key in ("sources", "uncertainty", "change_records", "limitations")
        if key in contract
    )
    if direct:
        return list(dict.fromkeys(direct)), None
    return [], "Unrecognized output_contract shape; no required fields could be parsed."


def safe_source(source, input_dir, issues, path):
    """Validate a citation without reading or interpreting the cited content."""
    if not isinstance(source, dict):
        issue(issues, "invalid_source", "Source must be an object with file and locator.", path)
        return None
    file_value = source.get("file")
    locator = source.get("locator")
    valid = True
    if not nonempty_text(file_value):
        issue(issues, "invalid_source_file", "Source file must be a nonempty relative path.", path + ".file")
        valid = False
    if not nonempty_text(locator):
        issue(issues, "invalid_source_locator", "Source locator must be nonempty and specific.", path + ".locator")
        valid = False
    if not valid:
        return None

    pure = PurePosixPath(file_value)
    if pure.is_absolute() or ".." in pure.parts or str(pure) in ("", "."):
        issue(
            issues,
            "unsafe_source_file",
            "Source file must stay inside input-dir and must not contain '..'.",
            path + ".file",
        )
        return None

    root = input_dir.resolve()
    candidate = (input_dir / Path(*pure.parts)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        issue(issues, "unsafe_source_file", "Resolved source escapes input-dir.", path + ".file")
        return None
    if not candidate.is_file():
        issue(
            issues,
            "missing_source_file",
            "Cited file does not exist as a regular file inside input-dir.",
            path + ".file",
        )
        return None
    normalized = {"file": str(pure), "locator": locator.strip()}
    try:
        digest, size = file_fingerprint(candidate)
    except OSError as exc:
        issue(issues, "source_unreadable", "Cannot fingerprint source: %s" % exc, path)
        return None
    normalized["sha256"] = digest
    normalized["size_bytes"] = size
    expected_hash = source.get("expected_sha256")
    if expected_hash is not None:
        if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash):
            issue(issues, "invalid_expected_source_hash", "expected_sha256 must be 64 hexadecimal characters.", path + ".expected_sha256")
        elif expected_hash.lower() != digest:
            issue(issues, "source_hash_mismatch", "Source SHA-256 does not match the reviewed version.", path + ".expected_sha256")
        else:
            normalized["expected_sha256_verified"] = True
    semantics = locator_semantics(candidate, normalized["locator"])
    if semantics is None:
        issue(issues, "locator_not_resolvable", "JSON locator does not resolve in the cited source.", path + ".locator")
        return None
    normalized["locator_semantics"] = semantics
    return normalized


def validate_unique_ids(items, label, issues):
    seen = {}
    for index, item in enumerate(items):
        path = "%s[%d]" % (label, index)
        if not isinstance(item, dict):
            issue(issues, "invalid_record", "Record must be an object.", path)
            continue
        item_id = item.get("id")
        if not nonempty_text(item_id):
            issue(issues, "missing_id", "Record id must be nonempty.", path + ".id")
            continue
        if item_id in seen:
            issue(issues, "duplicate_id", "Duplicate id: " + item_id, path + ".id", item_id=item_id)
        else:
            seen[item_id] = item
    return seen


def source_key(source):
    return source["file"] + "::" + source["locator"]


def observation_projection(observation):
    projected = {
        "id": observation["id"],
        "statement": observation["statement"],
        "source": copy.deepcopy(observation["source"]),
        "quality": observation["quality"],
    }
    if "value" in observation:
        projected["value"] = copy.deepcopy(observation["value"])
    if "unit" in observation:
        projected["unit"] = observation["unit"]
    return projected


def check_projection(check, metric):
    projected = {
        "id": check["id"],
        "action": check["action"],
        "target_source": copy.deepcopy(check["target_source"]),
        "predictions": copy.deepcopy(check["predictions"]),
        "cost": check.get("cost"),
        "time": check.get("time"),
        "risk": check.get("risk"),
        "required_confirmation": check.get("required_confirmation"),
        "observable_criterion": check.get("observable_criterion"),
        "discrimination": {
            "distinct_candidate_count": metric["distinct_candidate_count"],
            "distinct_candidate_ids": metric["distinct_candidate_ids"],
            "distinguished_pair_count": metric["distinguished_pair_count"],
            "distinguished_pairs": metric["distinguished_pairs"],
        },
    }
    return projected


def validate_review(review, input_dir):
    issues = []
    if not isinstance(review, dict):
        issue(issues, "invalid_review", "review.json must contain a JSON object.", "review")
        return {"issues": issues}, issues

    for field in TOP_LEVEL_REQUIRED:
        if field not in review:
            issue(issues, "missing_review_field", "Required review field is missing.", field)
    if not nonempty_text(review.get("research_goal")):
        issue(issues, "invalid_research_goal", "research_goal must be nonempty text.", "research_goal")

    hypotheses = review.get("hypotheses") if isinstance(review.get("hypotheses"), list) else []
    if not isinstance(review.get("hypotheses"), list) or not hypotheses:
        issue(issues, "invalid_hypotheses", "hypotheses must be a nonempty array.", "hypotheses")
    validate_unique_ids(hypotheses, "hypotheses", issues)
    for index, hypothesis in enumerate(hypotheses):
        if not isinstance(hypothesis, dict):
            continue
        path = "hypotheses[%d]" % index
        variables = hypothesis.get("variables")
        if not isinstance(variables, list) or not variables or not all(nonempty_text(v) for v in variables):
            issue(issues, "invalid_variables", "Hypothesis variables must be a nonempty string array.", path + ".variables")
        if not nonempty_text(hypothesis.get("direction")):
            issue(issues, "invalid_direction", "Hypothesis direction must be explicit.", path + ".direction")

    observations = review.get("observations") if isinstance(review.get("observations"), list) else []
    if not isinstance(review.get("observations"), list) or not observations:
        issue(issues, "invalid_observations", "observations must be a nonempty array.", "observations")
    observation_map = validate_unique_ids(observations, "observations", issues)
    validated_sources = {}
    valid_source_keys = set()
    for index, observation in enumerate(observations):
        if not isinstance(observation, dict):
            continue
        path = "observations[%d]" % index
        obs_id = observation.get("id")
        if not nonempty_text(observation.get("statement")):
            issue(issues, "invalid_observation_statement", "Observation statement is required.", path + ".statement", item_id=obs_id)
        source = safe_source(observation.get("source"), input_dir, issues, path + ".source")
        if source is not None:
            observation["source"] = source
            valid_source_keys.add(source_key(source))
            if nonempty_text(obs_id):
                validated_sources[obs_id] = source
        if not nonempty_text(observation.get("quality")):
            issue(issues, "invalid_quality", "Observation quality must be explicit.", path + ".quality", item_id=obs_id)
        if observation.get("observation_type") not in ("trend", "anomaly", "context"):
            issue(
                issues,
                "invalid_observation_type",
                "observation_type must be trend, anomaly, or context; the script does not classify it.",
                path + ".observation_type",
                item_id=obs_id,
            )
        if "unit" in observation and not nonempty_text(observation.get("unit")):
            issue(issues, "invalid_unit", "When present, unit must be nonempty.", path + ".unit", item_id=obs_id)
        if "value" not in observation and "unit" in observation:
            issue(issues, "unit_without_value", "A unit without a value is ambiguous.", path + ".unit", item_id=obs_id)

    candidates = review.get("candidates") if isinstance(review.get("candidates"), list) else []
    if not isinstance(review.get("candidates"), list) or not candidates:
        issue(issues, "invalid_candidates", "candidates must be a nonempty array.", "candidates")
    candidate_map = validate_unique_ids(candidates, "candidates", issues)
    candidate_coverage = {}
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            continue
        path = "candidates[%d]" % index
        candidate_id = candidate.get("id")
        if not nonempty_text(candidate.get("statement")):
            issue(issues, "invalid_candidate_statement", "Candidate statement is required.", path + ".statement", item_id=candidate_id)
        if not isinstance(candidate.get("untested_assumptions"), list):
            issue(issues, "invalid_assumptions", "untested_assumptions must be an array.", path + ".untested_assumptions", item_id=candidate_id)
        coverage = {"valid_support_ids": [], "valid_oppose_ids": []}
        for field in ("support_ids", "oppose_ids"):
            values = candidate.get(field)
            if not isinstance(values, list) or not all(nonempty_text(v) for v in values):
                issue(issues, "invalid_evidence_ids", field + " must be an array of observation ids.", path + "." + field, item_id=candidate_id)
                values = values if isinstance(values, list) else []
            seen = set()
            for ref_index, ref in enumerate(values):
                if not nonempty_text(ref):
                    continue
                if ref not in observation_map:
                    issue(
                        issues,
                        "unknown_evidence_id",
                        "Unknown observation id: " + str(ref),
                        "%s.%s[%d]" % (path, field, ref_index),
                        item_id=candidate_id,
                    )
                elif ref not in validated_sources:
                    issue(
                        issues,
                        "invalid_evidence_citation",
                        "Referenced observation does not have a valid source.",
                        "%s.%s[%d]" % (path, field, ref_index),
                        item_id=candidate_id,
                    )
                elif ref not in seen:
                    coverage["valid_" + field] = coverage["valid_" + field] + [ref]
                    seen.add(ref)
        if nonempty_text(candidate_id):
            candidate_coverage[candidate_id] = coverage

    controls = review.get("controls") if isinstance(review.get("controls"), list) else []
    if not isinstance(review.get("controls"), list):
        issue(issues, "invalid_controls", "controls must be an array.", "controls")
    control_map = validate_unique_ids(controls, "controls", issues)
    shared_confounders = []
    for index, control in enumerate(controls):
        if not isinstance(control, dict):
            continue
        path = "controls[%d]" % index
        control_id = control.get("id")
        if not nonempty_text(control.get("statement")):
            issue(issues, "invalid_control", "Control statement is required.", path + ".statement", item_id=control_id)
        if control.get("kind") not in ("confounder", "negative_control", "positive_control", "procedural_control"):
            issue(issues, "invalid_control_kind", "Unsupported control kind.", path + ".kind", item_id=control_id)
        ids = control.get("candidate_ids")
        if not isinstance(ids, list) or not ids or not all(nonempty_text(v) for v in ids):
            issue(issues, "invalid_control_candidates", "candidate_ids must be a nonempty string array.", path + ".candidate_ids", item_id=control_id)
            ids = ids if isinstance(ids, list) else []
        for ref_index, candidate_id in enumerate(ids):
            if nonempty_text(candidate_id) and candidate_id not in candidate_map:
                issue(issues, "unknown_candidate_id", "Unknown candidate id in control.", "%s.candidate_ids[%d]" % (path, ref_index), item_id=control_id)
        if "source" in control:
            control_source = safe_source(control["source"], input_dir, issues, path + ".source")
            if control_source is not None:
                control["source"] = control_source
                valid_source_keys.add(source_key(control_source))
        unique_ids = sorted(set(ids))
        if control.get("kind") == "confounder" and len(unique_ids) >= 2:
            shared_confounders.append({
                "control_id": control_id,
                "statement": control.get("statement"),
                "candidate_ids": unique_ids,
                "source": copy.deepcopy(control.get("source")),
            })

    checks = review.get("checks") if isinstance(review.get("checks"), list) else []
    if not isinstance(review.get("checks"), list) or not checks:
        issue(issues, "invalid_checks", "checks must be a nonempty array.", "checks")
    check_map = validate_unique_ids(checks, "checks", issues)
    check_metrics = {}
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            continue
        path = "checks[%d]" % index
        check_id = check.get("id")
        if not nonempty_text(check.get("action")):
            issue(issues, "invalid_check_action", "A concrete check action is required.", path + ".action", item_id=check_id)
        if not nonempty_text(check.get("observable_criterion")):
            issue(issues, "missing_observable_criterion", "An observable decision criterion is required.", path + ".observable_criterion", item_id=check_id)
        if check.get("stage") not in ("recheck", "next_experiment"):
            issue(issues, "invalid_check_stage", "stage must be recheck or next_experiment.", path + ".stage", item_id=check_id)
        target = safe_source(check.get("target_source"), input_dir, issues, path + ".target_source")
        if target is not None:
            check["target_source"] = target
            valid_source_keys.add(source_key(target))

        for field in ("cost", "time"):
            if field not in check:
                issue(issues, "missing_" + field, "Explicit positive finite %s is required; zero, infinity, and defaults are not allowed." % field, path + "." + field, item_id=check_id)
            elif not finite_positive(check[field]):
                issue(issues, "invalid_" + field, "%s must be a positive finite number and greater than zero." % field, path + "." + field, item_id=check_id)
        if "risk" not in check:
            issue(issues, "missing_risk", "Explicit risk is required; no default is assumed.", path + ".risk", item_id=check_id)
        elif check.get("risk") not in RISK_ORDER:
            issue(issues, "invalid_risk", "risk must be low, medium, high, or critical.", path + ".risk", item_id=check_id)
        if not isinstance(check.get("required_confirmation"), bool):
            issue(issues, "invalid_required_confirmation", "required_confirmation must be true or false.", path + ".required_confirmation", item_id=check_id)
        if check.get("risk") in ("high", "critical") and check.get("required_confirmation") is not True:
            issue(issues, "unsafe_confirmation_policy", "High/critical-risk checks require explicit confirmation.", path + ".required_confirmation", item_id=check_id)

        predictions = check.get("predictions")
        if not isinstance(predictions, dict) or not predictions:
            issue(issues, "invalid_predictions", "predictions must map candidate ids to nonempty expected observations.", path + ".predictions", item_id=check_id)
            predictions = {}
        normalized = {}
        for candidate_id, expected in predictions.items():
            if candidate_id not in candidate_map:
                issue(issues, "unknown_candidate_id", "Unknown candidate id in predictions: " + str(candidate_id), path + ".predictions." + str(candidate_id), item_id=check_id)
            if not nonempty_text(expected):
                issue(issues, "invalid_prediction", "Expected observation must be nonempty text.", path + ".predictions." + str(candidate_id), item_id=check_id)
            elif not observable_prediction(expected):
                issue(issues, "non_observable_prediction", "Prediction must state an observable outcome, not a likelihood or preference.", path + ".predictions." + str(candidate_id), item_id=check_id)
            else:
                normalized[candidate_id] = " ".join(expected.split())
        missing = sorted(set(candidate_map) - set(predictions))
        for candidate_id in missing:
            issue(issues, "missing_prediction", "No expected observation supplied for candidate " + candidate_id + ".", path + ".predictions." + candidate_id, item_id=check_id)

        predicted_ids = sorted(set(normalized) & set(candidate_map))
        pairs = []
        distinct = set()
        for left_index, left in enumerate(predicted_ids):
            for right in predicted_ids[left_index + 1:]:
                if normalized[left] != normalized[right]:
                    pairs.append([left, right])
                    distinct.add(left)
                    distinct.add(right)
        check_metrics[check_id] = {
            "check_id": check_id,
            "predicted_candidate_count": len(predicted_ids),
            "distinct_candidate_count": len(distinct),
            "distinct_candidate_ids": sorted(distinct),
            "distinguished_pair_count": len(pairs),
            "distinguished_pairs": pairs,
            "note": "Textual predictions are compared exactly after whitespace normalization; this is a discrimination count, not a causal probability.",
        }

    resources = review.get("resources")
    if not isinstance(resources, dict):
        issue(issues, "invalid_resources", "resources must be an object; use explicit constraints or an empty constraint list.", "resources")
        resources = {}
    for field in ("max_cost", "max_time"):
        if field in resources and not finite_positive(resources[field]):
            issue(issues, "invalid_resource_limit", field + " must be positive and finite when supplied.", "resources." + field)
    if "equipment" in resources and (
        not isinstance(resources["equipment"], list)
        or not all(nonempty_text(item) for item in resources["equipment"])
    ):
        issue(issues, "invalid_equipment", "equipment must be a string array.", "resources.equipment")
    if "constraints" in resources and (
        not isinstance(resources["constraints"], list)
        or not all(nonempty_text(item) for item in resources["constraints"])
    ):
        issue(issues, "invalid_resource_constraints", "constraints must be a string array.", "resources.constraints")

    confirmations = review.get("expert_confirmations") if isinstance(review.get("expert_confirmations"), list) else []
    if not isinstance(review.get("expert_confirmations"), list):
        issue(issues, "invalid_confirmations", "expert_confirmations must be an array.", "expert_confirmations")
    confirmation_by_check = {}
    confirmed_ids = set()
    for index, confirmation in enumerate(confirmations):
        path = "expert_confirmations[%d]" % index
        if not isinstance(confirmation, dict):
            issue(issues, "invalid_confirmation", "Confirmation must be an object.", path)
            continue
        check_id = confirmation.get("check_id")
        if check_id not in check_map:
            issue(issues, "unknown_check_id", "Confirmation refers to an unknown check.", path + ".check_id")
        for field in ("confirmer", "statement"):
            if not nonempty_text(confirmation.get(field)):
                issue(issues, "invalid_confirmation", "Confirmation requires a real %s." % field, path + "." + field)
        source = safe_source(confirmation.get("source"), input_dir, issues, path + ".source")
        if source is not None:
            confirmation["source"] = source
            valid_source_keys.add(source_key(source))
        if check_id in confirmation_by_check:
            issue(issues, "duplicate_confirmation", "Only one confirmation per check is allowed.", path + ".check_id", item_id=check_id)
        elif nonempty_text(check_id):
            confirmation_by_check[check_id] = confirmation
            confirmed_ids.add(check_id)

    missing_confirmations = []
    for check_id, check in check_map.items():
        if check.get("required_confirmation") is True and check_id not in confirmed_ids:
            missing_confirmations.append(check_id)
            issue(issues, "missing_required_confirmation", "Required expert confirmation is absent; the check remains proposed only.", "checks." + check_id + ".required_confirmation", item_id=check_id)

    # Resource limits apply to proposed checks independently and in total.
    valid_cost_checks = [c for c in checks if isinstance(c, dict) and finite_positive(c.get("cost"))]
    valid_time_checks = [c for c in checks if isinstance(c, dict) and finite_positive(c.get("time"))]
    total_cost = sum(c["cost"] for c in valid_cost_checks)
    total_time = sum(c["time"] for c in valid_time_checks)
    resource_use = {"total_cost": total_cost, "total_time": total_time, "over_limit_check_ids": []}
    if finite_positive(resources.get("max_cost")):
        resource_use["max_cost"] = resources["max_cost"]
        for check in valid_cost_checks:
            if check["cost"] > resources["max_cost"]:
                resource_use["over_limit_check_ids"].append(check.get("id"))
                issue(issues, "check_over_cost", "Check cost exceeds resources.max_cost.", "checks." + str(check.get("id")) + ".cost", item_id=check.get("id"))
        if total_cost > resources["max_cost"]:
            issue(issues, "plan_over_cost", "Total proposed check cost exceeds resources.max_cost; split or narrow the plan.", "resources.max_cost")
    if finite_positive(resources.get("max_time")):
        resource_use["max_time"] = resources["max_time"]
        for check in valid_time_checks:
            if check["time"] > resources["max_time"]:
                if check.get("id") not in resource_use["over_limit_check_ids"]:
                    resource_use["over_limit_check_ids"].append(check.get("id"))
                issue(issues, "check_over_time", "Check time exceeds resources.max_time.", "checks." + str(check.get("id")) + ".time", item_id=check.get("id"))
        if total_time > resources["max_time"]:
            issue(issues, "plan_over_time", "Total proposed check time exceeds resources.max_time; split or narrow the plan.", "resources.max_time")

    valid_check_ids = []
    for check_id, check in check_map.items():
        # Paths normally use numeric indices; use the explicit item id on issues.
        check_errors = [
            entry for entry in issues
            if entry["severity"] == "error" and entry.get("id") == check_id
        ]
        if not check_errors:
            # Locate this object's index to catch source errors that have no item id.
            try:
                idx = checks.index(check)
            except ValueError:
                idx = -1
            own_prefix = "checks[%d]" % idx
            own_errors = [entry for entry in issues if entry["severity"] == "error" and entry["path"].startswith(own_prefix)]
            if not own_errors:
                valid_check_ids.append(check_id)

    eligible_discriminating = [
        check_id for check_id in valid_check_ids
        if check_metrics.get(check_id, {}).get("distinguished_pair_count", 0) > 0
    ]
    if not eligible_discriminating:
        issue(issues, "no_discriminating_action", "No valid check distinguishes any candidate pair; causal adjudication cannot succeed.", "checks")

    for candidate_id in candidate_map:
        coverage = candidate_coverage.get(candidate_id, {"valid_support_ids": [], "valid_oppose_ids": []})
        coverage["has_discriminating_test"] = any(
            candidate_id in check_metrics[check_id]["distinct_candidate_ids"]
            for check_id in eligible_discriminating
        )
        coverage["shared_confounder_control_ids"] = sorted(
            conf["control_id"] for conf in shared_confounders if candidate_id in conf["candidate_ids"]
        )

    result = {
        "candidate_coverage": candidate_coverage,
        "check_metrics": check_metrics,
        "shared_confounders": shared_confounders,
        "resource_use": resource_use,
        "missing_confirmations": sorted(missing_confirmations),
        "eligible_discriminating_check_ids": sorted(eligible_discriminating),
        "valid_check_ids": sorted(valid_check_ids),
        "valid_observation_ids": sorted(validated_sources),
        "valid_source_keys": sorted(valid_source_keys),
    }
    return result, issues


def rank_checks(review, computed):
    metrics = computed["check_metrics"]
    valid = set(computed["valid_check_ids"])
    checks = [check for check in review.get("checks", []) if isinstance(check, dict) and check.get("id") in valid]
    checks.sort(key=lambda check: (
        -metrics[check["id"]]["distinguished_pair_count"],
        -metrics[check["id"]]["distinct_candidate_count"],
        check["cost"],
        check["time"],
        RISK_ORDER[check["risk"]],
        check["id"],
    ))
    ranked = []
    for rank, check in enumerate(checks, 1):
        projected = check_projection(check, metrics[check["id"]])
        projected["rank"] = rank
        projected["ranking_note"] = "Deterministic utility order: distinguished pairs, distinct candidates, lower cost, lower time, lower risk, id. It is not a causal probability."
        ranked.append(projected)
    return ranked


def source_inventory(review, valid_source_keys):
    usages = {}

    def add(source, used_by):
        if not isinstance(source, dict) or not nonempty_text(source.get("file")) or not nonempty_text(source.get("locator")):
            return
        key = source_key(source)
        if key not in valid_source_keys:
            return
        if key not in usages:
            usages[key] = {
                "file": source["file"], "locator": source["locator"],
                "sha256": source.get("sha256"), "size_bytes": source.get("size_bytes"),
                "locator_semantics": source.get("locator_semantics"),
                "expected_sha256_verified": source.get("expected_sha256_verified", False),
                "used_by": [],
            }
        if used_by not in usages[key]["used_by"]:
            usages[key]["used_by"].append(used_by)

    for observation in review.get("observations", []):
        if isinstance(observation, dict):
            add(observation.get("source"), "observation:" + str(observation.get("id")))
    for check in review.get("checks", []):
        if isinstance(check, dict):
            add(check.get("target_source"), "check:" + str(check.get("id")))
    for control in review.get("controls", []):
        if isinstance(control, dict) and "source" in control:
            add(control.get("source"), "control:" + str(control.get("id")))
    for index, confirmation in enumerate(review.get("expert_confirmations", [])):
        if isinstance(confirmation, dict):
            add(confirmation.get("source"), "confirmation:%d" % index)
    return sorted(usages.values(), key=lambda item: (item["file"], item["locator"]))


def render_markdown(result, adjudication):
    lines = [
        "# Causal verification review",
        "",
        "- case_id: `%s`" % result.get("case_id"),
        "- status: **%s**" % result["status"],
        "- Checks are proposals, not records of executed work. Discrimination ranks are not causal probabilities.",
        "",
    ]
    section_titles = (
        ("trends", "Trends"),
        ("anomalies", "Anomalies"),
        ("cause_candidates", "Cause candidates"),
        ("recheck_steps", "Recheck steps"),
        ("next_experiments", "Next experiments"),
        ("experimental_plan", "Experimental plan"),
    )
    for field, title in section_titles:
        lines.extend(["## " + title, ""])
        entries = result.get(field) or []
        if not entries:
            lines.extend(["None established.", ""])
            continue
        for entry in entries:
            if field in ("trends", "anomalies"):
                text = "- **%s** — %s (source: `%s::%s`; quality: %s)" % (
                    entry["id"], entry["statement"], entry["source"]["file"],
                    entry["source"]["locator"], entry["quality"],
                )
                if "value" in entry:
                    text += "; value: `%s`" % json.dumps(entry["value"], ensure_ascii=False)
                    if "unit" in entry:
                        text += " %s" % entry["unit"]
                lines.append(text)
            elif field == "cause_candidates":
                lines.append("- **%s** — %s" % (entry["id"], entry["statement"]))
                lines.append("  - support_ids: %s; oppose_ids: %s" % (entry["support_ids"], entry["oppose_ids"]))
                lines.append("  - untested assumptions: %s" % (entry["untested_assumptions"] or ["none declared"]))
                lines.append("  - has discriminating test: %s; shared confounder controls: %s" % (
                    entry["has_discriminating_test"], entry["shared_confounder_control_ids"] or ["none"],
                ))
            else:
                lines.append("- **%s (rank %s)** — %s" % (entry["id"], entry.get("rank", "unranked"), entry["action"]))
                lines.append("  - target: `%s::%s`; criterion: %s" % (
                    entry["target_source"]["file"], entry["target_source"]["locator"], entry["observable_criterion"],
                ))
                lines.append("  - predictions: `%s`" % json.dumps(entry["predictions"], ensure_ascii=False, sort_keys=True))
                lines.append("  - distinguished pairs: %s; cost: %s; time: %s; risk: %s; confirmation required: %s" % (
                    entry["discrimination"]["distinguished_pair_count"], entry["cost"], entry["time"],
                    entry["risk"], entry["required_confirmation"],
                ))
        lines.append("")

    lines.extend(["## Evidence and risks", ""])
    risks = result["evidence_and_risks"]
    lines.append("- Candidates without valid support: %s" % (risks.get("candidates_without_support") or "none"))
    lines.append("- Candidates without a discriminating falsification test: %s" % (risks.get("candidates_without_falsification_test") or "none"))
    lines.append("- Shared confounders: `%s`" % json.dumps(risks.get("shared_confounders", []), ensure_ascii=False))
    lines.append("- Resource use: `%s`" % json.dumps(risks.get("resource_use", {}), ensure_ascii=False))
    lines.append("")
    lines.extend(["### Validation issues", ""])
    issues = adjudication["validation"]["issues"]
    if issues:
        for item in issues:
            lines.append("- **%s** `%s` at `%s`: %s" % (item["severity"], item["code"], item["path"], item["message"]))
    else:
        lines.append("- None.")
    lines.extend(["", "## Confirmations", ""])
    confirmations = result["confirmations"]
    if confirmations["items"]:
        for item in confirmations["items"]:
            lines.append("- check `%s`: %s — %s (source: `%s::%s`)" % (
                item["check_id"], item["confirmer"], item["statement"], item["source"]["file"], item["source"]["locator"],
            ))
    else:
        lines.append("- No expert confirmations supplied; none were invented.")
    if confirmations["missing_required"]:
        lines.append("- Missing required confirmations: %s" % confirmations["missing_required"])
    lines.extend(["", "## Sources", ""])
    for source in result["sources"]:
        lines.append("- `%s::%s` — %s" % (source["file"], source["locator"], ", ".join(source["used_by"])))
    if not result["sources"]:
        lines.append("- No validated sources.")
    for field, title in (("uncertainty", "Uncertainty"), ("limitations", "Limitations"), ("change_records", "Change records")):
        lines.extend(["", "## " + title, ""])
        for item in result[field]:
            lines.append("- `%s`" % json.dumps(item, ensure_ascii=False) if isinstance(item, dict) else "- " + str(item))
    lines.append("")
    return "\n".join(lines)


def write_adjudication(case, review, computed, issues, contract_names, contract_error, work_dir, output_dir):
    # Work on copies: validation normalizes citations but never adds observations,
    # values, causes, confirmations, or results.
    review = copy.deepcopy(review)
    coverage = computed["candidate_coverage"]
    candidates = []
    for candidate in review.get("candidates", []):
        if not isinstance(candidate, dict) or not nonempty_text(candidate.get("id")):
            continue
        cov = coverage.get(candidate["id"], {})
        candidates.append({
            "id": candidate["id"],
            "statement": candidate.get("statement"),
            "support_ids": cov.get("valid_support_ids", []),
            "oppose_ids": cov.get("valid_oppose_ids", []),
            "untested_assumptions": copy.deepcopy(candidate.get("untested_assumptions", [])),
            "has_discriminating_test": cov.get("has_discriminating_test", False),
            "shared_confounder_control_ids": cov.get("shared_confounder_control_ids", []),
        })

    trends = [observation_projection(obs) for obs in review.get("observations", []) if isinstance(obs, dict) and obs.get("observation_type") == "trend" and obs.get("id") in computed.get("valid_observation_ids", set())]
    anomalies = [observation_projection(obs) for obs in review.get("observations", []) if isinstance(obs, dict) and obs.get("observation_type") == "anomaly" and obs.get("id") in computed.get("valid_observation_ids", set())]

    # For malformed observations, exclude incomplete projections instead of
    # emitting a success-looking but unverifiable statement.
    def complete_observation(item):
        return nonempty_text(item.get("id")) and nonempty_text(item.get("statement")) and isinstance(item.get("source"), dict) and nonempty_text(item.get("quality"))

    trends = [item for item in trends if complete_observation(item)]
    anomalies = [item for item in anomalies if complete_observation(item)]
    ranked = rank_checks(review, computed)
    rechecks = [copy.deepcopy(item) for item in ranked if next(c for c in review["checks"] if isinstance(c, dict) and c.get("id") == item["id"]).get("stage") == "recheck"]
    next_experiments = [copy.deepcopy(item) for item in ranked if next(c for c in review["checks"] if isinstance(c, dict) and c.get("id") == item["id"]).get("stage") == "next_experiment"]

    error_issues = [item for item in issues if item["severity"] == "error"]
    contract_values = review.get("contract_values", {})
    if not isinstance(contract_values, dict):
        contract_values = {}
        issue(issues, "invalid_contract_values", "contract_values must be an object when supplied.", "contract_values")
        error_issues = [item for item in issues if item["severity"] == "error"]

    missing_fields = []
    for name in contract_names:
        if name in ALL_OUTPUT_FIELDS or name in ("case_id", "status", "output_contract", "sources", "uncertainty", "change_records", "limitations"):
            continue
        if name not in contract_values:
            missing_fields.append(name)

    status = "partial" if (error_issues or contract_error or missing_fields) else "success"
    result = base_result(case)
    result["status"] = status
    result["trends"] = trends
    result["anomalies"] = anomalies
    result["cause_candidates"] = candidates
    result["recheck_steps"] = rechecks
    result["next_experiments"] = next_experiments
    result["experimental_plan"] = ranked
    result["sources"] = source_inventory(review, set(computed.get("valid_source_keys", [])))
    result["confirmations"] = {
        "items": copy.deepcopy(review.get("expert_confirmations", [])),
        "missing_required": computed["missing_confirmations"],
        "note": "Confirmations are copied only from review.json; this script grants no safety or expert approval.",
    }
    result["evidence_and_risks"] = {
        "research_goal": review.get("research_goal"),
        "hypotheses": copy.deepcopy(review.get("hypotheses", [])),
        "candidate_coverage": coverage,
        "candidates_without_support": sorted(cid for cid, cov in coverage.items() if not cov["valid_support_ids"]),
        "candidates_without_opposition_evidence": sorted(cid for cid, cov in coverage.items() if not cov["valid_oppose_ids"]),
        "candidates_without_falsification_test": sorted(cid for cid, cov in coverage.items() if not cov["has_discriminating_test"]),
        "shared_confounders": computed["shared_confounders"],
        "resource_use": computed["resource_use"],
        "resources": copy.deepcopy(review.get("resources", {})),
        "validation_issue_count": len(issues),
        "ranking_is_not_causal_probability": True,
    }
    result["uncertainty"] = []
    for candidate in candidates:
        for assumption in candidate["untested_assumptions"]:
            result["uncertainty"].append("%s: untested assumption — %s" % (candidate["id"], assumption))
    if isinstance(review.get("uncertainty"), list):
        result["uncertainty"].extend(str(item) for item in review["uncertainty"])
    result["uncertainty"].append("Check ordering measures predicted discrimination and stated constraints, not causal probability.")
    result["uncertainty"] = list(dict.fromkeys(result["uncertainty"]))

    result["limitations"] = []
    if isinstance(review.get("limitations"), list):
        result["limitations"].extend(str(item) for item in review["limitations"])
    if contract_error:
        result["limitations"].append(contract_error)
    for name in missing_fields:
        result["limitations"].append("Required output_contract field has no contract_values entry: " + name)
    result["limitations"].extend(item["code"] + " at " + item["path"] + ": " + item["message"] for item in error_issues)
    result["limitations"].append("All checks remain proposed actions; no log, wet-lab result, expert confirmation, or safety permission is generated.")
    result["limitations"] = list(dict.fromkeys(result["limitations"]))

    for name in contract_names:
        # Standard fields are script-controlled projections. contract_values can
        # only fill a custom key, even though base_result initialized it to None.
        if name not in STANDARD_OUTPUT_FIELDS and name in contract_values:
            result[name] = copy.deepcopy(contract_values[name])
    empty_contract_fields = [name for name in contract_names if name not in result or is_empty(result[name])]
    if empty_contract_fields:
        status = "partial"
        result["status"] = "partial"
        for name in empty_contract_fields:
            message = "Required output_contract field is absent or empty: " + name
            if message not in result["limitations"]:
                result["limitations"].append(message)
        issue(issues, "empty_contract_field", "Required output fields are absent or empty: " + ", ".join(empty_contract_fields), "output_contract")
    elif not error_issues and not contract_error and not missing_fields:
        result["status"] = "success"
    result["evidence_and_risks"]["validation_issue_count"] = len(issues)

    result["change_records"] = [{
        "sequence": 1,
        "action": "init",
        "status": "partial",
        "details": "Partial-first result initialized before review adjudication.",
    }, {
        "sequence": 2,
        "action": "adjudicate",
        "status": result["status"],
        "details": "Validated citations and computed candidate coverage, check discrimination, resource use, and deterministic ranking.",
    }]

    adjudication = {
        "case_id": case.get("case_id"),
        "status": result["status"],
        "research_goal": review.get("research_goal"),
        "validation": {"issue_count": len(issues), "issues": issues},
        "output_contract_validation": {
            "parsed_fields": contract_names,
            "parse_error": contract_error,
            "empty_or_missing_fields": empty_contract_fields,
        },
        "candidate_coverage": coverage,
        "check_discrimination": [computed["check_metrics"][key] for key in sorted(computed["check_metrics"])],
        "ranked_check_ids": [item["id"] for item in ranked],
        "ranking_semantics": "Distinguished candidate pairs descending, distinct candidates descending, cost ascending, time ascending, risk ascending, then id ascending. No probability is computed.",
        "candidates_without_support": result["evidence_and_risks"]["candidates_without_support"],
        "candidates_without_falsification_test": result["evidence_and_risks"]["candidates_without_falsification_test"],
        "shared_confounders": computed["shared_confounders"],
        "resource_use": computed["resource_use"],
        "eligible_discriminating_check_ids": computed["eligible_discriminating_check_ids"],
    }
    dump_json(work_dir / "adjudication.json", adjudication)
    dump_json(output_dir / "result.json", result)
    (output_dir / "review.md").write_text(render_markdown(result, adjudication), encoding="utf-8")
    return result


def fail_adjudication(case, message, work_dir, output_dir, code=EXIT_UNABLE):
    result = base_result(case)
    result["status"] = "unable_to_determine"
    result["limitations"] = [message, "No causal statement was inferred from the unavailable or invalid review."]
    result["change_records"].append({
        "sequence": 2,
        "action": "adjudicate",
        "status": "unable_to_determine",
        "details": message,
    })
    adjudication = {
        "case_id": case.get("case_id"),
        "status": "unable_to_determine",
        "validation": {"issue_count": 1, "issues": [{"severity": "error", "code": "review_unavailable", "path": "review", "message": message}]},
        "output_contract_validation": {"parsed_fields": [], "parse_error": "Not evaluated because review was unavailable.", "empty_or_missing_fields": []},
        "candidate_coverage": {},
        "check_discrimination": [],
        "ranked_check_ids": [],
        "ranking_semantics": "Not computed.",
        "candidates_without_support": [],
        "candidates_without_falsification_test": [],
        "shared_confounders": [],
        "resource_use": {},
        "eligible_discriminating_check_ids": [],
    }
    dump_json(work_dir / "adjudication.json", adjudication)
    dump_json(output_dir / "result.json", result)
    (output_dir / "review.md").write_text(render_markdown(result, adjudication), encoding="utf-8")
    return code


def run_init(args):
    try:
        case = load_json(Path(args.case))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print("init: cannot read case JSON: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(case, dict) or not nonempty_text(case.get("case_id")):
        print("init: case.json must be an object with a nonempty case_id", file=sys.stderr)
        return EXIT_USAGE
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = base_result(case)
    dump_json(output_dir / "result.json", result)
    dump_json(work_dir / "adjudication.json", {
        "case_id": case["case_id"],
        "status": "partial",
        "state": "initialized",
        "validation": {"issue_count": 0, "issues": []},
    })
    print("Initialized partial result at %s" % (output_dir / "result.json"))
    return EXIT_SUCCESS


def run_adjudicate(args):
    try:
        case = load_json(Path(args.case))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print("adjudicate: cannot read case JSON: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(case, dict) or not nonempty_text(case.get("case_id")):
        print("adjudicate: case.json must be an object with a nonempty case_id", file=sys.stderr)
        return EXIT_USAGE
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    # Always leave a partial artifact before attempting review validation.
    dump_json(output_dir / "result.json", base_result(case))
    contract_names, contract_error = contract_fields(case.get("output_contract"))
    try:
        review = load_json(Path(args.review))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        message = "Cannot read agent-authored review JSON: %s" % exc
        print("adjudicate: " + message, file=sys.stderr)
        return fail_adjudication(case, message, work_dir, output_dir)

    computed, issues = validate_review(review, Path(args.input_dir))
    if contract_error:
        issue(issues, "unparseable_output_contract", contract_error, "output_contract")
    if not isinstance(review, dict):
        result = base_result(case)
        message = "review.json did not contain an object; causal adjudication is unavailable."
        print("adjudicate: " + message, file=sys.stderr)
        return fail_adjudication(case, message, work_dir, output_dir)
    result = write_adjudication(case, review, computed, issues, contract_names, contract_error, work_dir, output_dir)
    print("Adjudication status: %s" % result["status"])
    print("Wrote %s, %s, and %s" % (work_dir / "adjudication.json", output_dir / "result.json", output_dir / "review.md"))
    if result["status"] == "success":
        return EXIT_SUCCESS
    for item in issues:
        if item["severity"] == "error":
            print("%s: %s (%s)" % (item["code"], item["message"], item["path"]), file=sys.stderr)
    return EXIT_PARTIAL


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text, handler in (
        ("init", "Write a partial-first result and work marker.", run_init),
        ("adjudicate", "Validate review.json and compute causal-check coverage.", run_adjudicate),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("--case", default="/input/case.json", help="Path to case.json (default: /input/case.json).")
        sub.add_argument("--work-dir", default="/app/work", help="Writable work directory (default: /app/work).")
        sub.add_argument("--output-dir", default="/app/output", help="Writable output directory (default: /app/output).")
        if name == "adjudicate":
            sub.add_argument("--review", default="/app/work/review.json", help="Agent-authored review.json (default: /app/work/review.json).")
            sub.add_argument("--input-dir", default="/input", help="Root containing cited task materials (default: /input).")
        sub.set_defaults(handler=handler)
    return parser


def main(argv=None):
    args = make_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
