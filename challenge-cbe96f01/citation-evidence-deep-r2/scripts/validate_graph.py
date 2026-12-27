#!/usr/bin/env python3
"""Validate an agent-authored citation-evidence graph and emit final artifacts.

Evidence quotes are matched as exact substrings (apart from universal newline
handling by Python text I/O). Prefix-only, fuzzy, and title-only matching are not
accepted as semantic support. The validator checks structure and stated logic;
it does not perform or claim to perform natural-language entailment.
"""

import argparse
import collections
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlparse

from audit_checks import (
    citation_labels,
    compare_numbers,
    has_numeric_surface,
    meaningful,
    span_from_locator,
    validate_citation_bindings,
    validate_identity_evidence,
    validate_numeric_checks,
)


DIMENSIONS = (
    "population",
    "intervention_or_exposure",
    "comparator",
    "outcome",
    "time_or_condition",
    "modality_certainty",
)
MATCHES = {"aligned", "partial", "mismatch", "not_reported", "not_applicable", "not_assessable"}
VERDICTS = {"supported", "partially_supported", "unsupported", "indeterminate"}
EXISTENCE = {"verified", "declared_only", "not_found"}
IDENTITY = {"verified", "pending_review", "mismatch", "unavailable"}
VERSIONS = {"current", "corrected", "retracted", "superseded", "pending_review", "unknown", "unavailable"}
FULL_TEXT = {"available", "abstract_only", "unavailable"}
RETRACTION_CHECKS = {
    "not_retracted", "not_retracted_synthetic_assertion", "retracted",
    "corrected", "superseded", "pending_review", "unknown", "unavailable",
}
FACETS = {
    "fact_checking", "citation_support", "methods_design",
    "statistical_reporting", "argument_chain", "academic_integrity",
}


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(temporary), str(path))


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_within_work(work, value):
    if not isinstance(value, str) or not value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = work / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(work.resolve())
    except ValueError:
        return None
    return candidate


def is_empty(value):
    return value is None or value == "" or value == [] or value == {}


def exact_positions(text, quote):
    if not quote:
        return []
    positions = []
    start = text.find(quote)
    while start >= 0:
        positions.append(start)
        start = text.find(quote, start + 1)
    return positions


class Checker:
    def __init__(self):
        self.checks = []

    def add(self, passed, check_id, message, error=True):
        self.checks.append({
            "check_id": check_id,
            "status": "pass" if passed else ("fail" if error else "warning"),
            "message": message,
        })
        return passed

    def error(self, check_id, message):
        self.add(False, check_id, message, error=True)

    def warning(self, check_id, message):
        self.add(False, check_id, message, error=False)

    @property
    def errors(self):
        return [item for item in self.checks if item["status"] == "fail"]

    @property
    def warnings(self):
        return [item for item in self.checks if item["status"] == "warning"]


def append_log(work, output, event, **details):
    record = {"timestamp": utc_now(), "event": event, **details}
    for directory in (work, output):
        with (Path(directory) / "run_log.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def apply_overrides(result, overrides):
    for key, value in overrides.items():
        if key in {"uncertainties", "change_records"} and isinstance(value, list):
            destination = result.setdefault(key, [])
            for item in value:
                if item not in destination:
                    destination.append(copy.deepcopy(item))
        else:
            result[key] = copy.deepcopy(value)


def validate_claims(graph, result, work, checker):
    claims = graph.get("claims")
    checker.add(isinstance(claims, list) and bool(claims), "graph.claims", "claims must be a non-empty array.")
    if not isinstance(claims, list):
        return {}
    material_by_id = {
        item.get("material_id"): item
        for item in result.get("materials", []) if isinstance(item, dict)
    }
    text_cache = {}
    claim_map = {}
    for index, claim in enumerate(claims):
        location = "claims[{}]".format(index)
        if not isinstance(claim, dict):
            checker.error("claim.type", location + " must be an object.")
            continue
        claim_id = claim.get("claim_id")
        checker.add(isinstance(claim_id, str) and bool(claim_id), "claim.id", location + " requires claim_id.")
        if not isinstance(claim_id, str) or not claim_id:
            continue
        if claim_id in claim_map:
            checker.error("claim.unique", "Duplicate claim_id: " + claim_id)
        claim_map[claim_id] = claim
        for field in ("text", "claim_type", "rationale_for_inclusion"):
            checker.add(isinstance(claim.get(field), str) and bool(claim.get(field).strip()), "claim.field", "{} {} requires {}.".format(location, claim_id, field))
        locator = claim.get("manuscript_locator")
        checker.add(isinstance(locator, dict), "claim.locator", claim_id + " requires manuscript_locator.")
        if not isinstance(locator, dict):
            continue
        material_id = locator.get("material_id")
        material = material_by_id.get(material_id)
        checker.add(material is not None and material.get("role") == "manuscript", "claim.manuscript", claim_id + " must locate a declared manuscript material.")
        if not material or not material.get("extracted_text_path"):
            continue
        extracted = resolve_within_work(work, material.get("extracted_text_path"))
        if extracted is None or not extracted.is_file():
            checker.error("claim.text_file", claim_id + " manuscript extraction is missing or outside work.")
            continue
        if material_id not in text_cache:
            text_cache[material_id] = extracted.read_text(encoding="utf-8")
        text = text_cache[material_id]
        raw_positions = exact_positions(text, claim.get("text", ""))
        checker.add(bool(raw_positions), "claim.exact_text", claim_id + " claim.text must be an exact substring of the manuscript extraction.")
        positions = span_from_locator(text, claim.get("text", ""), locator, checker, "claim")
        if raw_positions:
            checker.add(len(positions) == 1, "claim.locator_unique",
                        claim_id + " locator must identify exactly one exact claim occurrence; add offsets when text repeats.")
        checker.add(bool(locator.get("line_start") is not None or locator.get("start_offset") is not None),
                    "claim.locator_precise", claim_id + " requires line_start or start_offset for an unambiguous review location.")
        labels = citation_labels(claim.get("citation_markers"))
        if labels:
            if positions:
                context_start_line = text[:positions[0][0]].count("\n") + 1
                context_end_line = text[:positions[0][1] - 1].count("\n") + 1
            else:
                context_start_line = locator.get("line_start") if isinstance(locator.get("line_start"), int) else 1
                context_end_line = locator.get("line_end") if isinstance(locator.get("line_end"), int) else context_start_line
            declared_end = locator.get("line_end") if isinstance(locator.get("line_end"), int) else context_end_line
            context_end_line = max(context_end_line, declared_end)
            lines = text.splitlines()
            context_start = max(0, context_start_line - 1)
            context = "\n".join(lines[context_start:context_end_line])
            missing = [label for label in labels if not re.search(
                r"(?<![A-Za-z0-9_])" + re.escape(label) + r"(?![A-Za-z0-9_])", context)]
            checker.add(not missing, "claim.citation_in_context",
                        claim_id + " citation markers do not occur in the located manuscript context: " + ", ".join(missing))
        validate_numeric_checks(claim, checker)
        if not claim.get("numeric_checks") and has_numeric_surface(claim.get("text")) and not meaningful(claim.get("numeric_review_note")):
            checker.warning("claim.numeric_review_missing",
                            claim_id + " contains a quantitative surface but has no numeric_checks; add a check or a concrete numeric_review_note.")
    return claim_map


def validate_sources(graph, result, work, checker, case):
    sources = graph.get("sources")
    checker.add(isinstance(sources, list), "graph.sources", "sources must be an array.")
    source_map = {}
    if not isinstance(sources, list):
        return source_map
    case_sources = case.get("sources") if isinstance(case.get("sources"), list) else []
    case_materials = case.get("materials") if isinstance(case.get("materials"), list) else []
    expected_source_ids = {
        str(item.get("source_id")) for item in case_sources
        if isinstance(item, dict) and item.get("source_id")
    }
    expected_source_ids.update(
        str(item.get("source_id")) for item in case_materials
        if isinstance(item, dict) and item.get("source_id")
    )
    for index, source in enumerate(sources):
        location = "sources[{}]".format(index)
        if not isinstance(source, dict):
            checker.error("source.type", location + " must be an object.")
            continue
        source_id = source.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            checker.error("source.id", location + " requires source_id.")
            continue
        if source_id in source_map:
            checker.error("source.unique", "Duplicate source_id: " + source_id)
        source_map[source_id] = source
        validate_identity_evidence(source, checker)
        material = next((item for item in result.get("materials", [])
                         if isinstance(item, dict) and item.get("source_id") == source_id), None)
        checker.add(material is not None, "source.material_binding",
                    source_id + " must bind to its declared source material.")
        if material:
            checker.add(source.get("snapshot") == material.get("snapshot"), "source.material_binding",
                        source_id + " snapshot metadata differs from its declared material snapshot.")
            checker.add(source.get("extracted_text_path") == material.get("extracted_text_path"), "source.material_binding",
                        source_id + " extraction path differs from its declared material extraction.")
        checker.add(isinstance(source.get("title"), str) and bool(source.get("title", "").strip()), "source.title", source_id + " requires a title.")
        url = source.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        has_url = bool(parsed and parsed.scheme in {"http", "https"} and parsed.netloc)
        has_local_identifier = isinstance(source.get("local_identifier"), str) and bool(source.get("local_identifier", "").strip())
        checker.add(has_url or has_local_identifier, "source.url", source_id + " requires an absolute HTTP(S) URL or a local_identifier for a supplied artifact.")
        retrieval_date = source.get("retrieval_date")
        try:
            dt.date.fromisoformat(retrieval_date)
            valid_date = isinstance(retrieval_date, str) and len(retrieval_date) == 10
        except (TypeError, ValueError):
            valid_date = False
        checker.add(valid_date, "source.retrieval_date", source_id + " requires retrieval_date in YYYY-MM-DD format.")
        checker.add(source.get("existence_status") in EXISTENCE, "source.existence", source_id + " has an invalid existence_status.")
        checker.add(source.get("identity_version_status") in IDENTITY, "source.identity", source_id + " has an invalid identity_version_status.")
        checker.add(source.get("version_or_retraction_status") in VERSIONS, "source.version", source_id + " has an invalid version_or_retraction_status.")
        checker.add(source.get("full_text_status") in FULL_TEXT, "source.full_text", source_id + " has an invalid full_text_status.")
        snapshot = source.get("snapshot")
        checker.add(isinstance(snapshot, dict), "source.snapshot", source_id + " requires snapshot path and SHA256.")
        if isinstance(snapshot, dict):
            snapshot_path = resolve_within_work(work, snapshot.get("path"))
            checker.add(snapshot_path is not None and snapshot_path.is_file(), "source.snapshot_file", source_id + " snapshot is missing or resolves outside work.")
            expected_hash = snapshot.get("sha256")
            if snapshot_path and snapshot_path.is_file():
                actual_hash = sha256_file(snapshot_path)
                checker.add(actual_hash == expected_hash, "source.snapshot_hash", source_id + " snapshot SHA256 does not match.")
                if source.get("existence_status") == "verified":
                    checker.add(True, "source.existence_snapshot", source_id + " has a verifiable snapshot.")
            if source.get("existence_status") == "verified":
                checker.add(snapshot_path is not None and snapshot_path.is_file(), "source.existence_requires_snapshot", source_id + " cannot be verified without a snapshot.")
        elif source.get("existence_status") == "verified":
            checker.error("source.existence_requires_snapshot", source_id + " cannot be verified without snapshot metadata.")
        extracted_value = source.get("extracted_text_path")
        extracted_path = resolve_within_work(work, extracted_value)
        if source.get("full_text_status") in {"available", "abstract_only"}:
            checker.add(extracted_path is not None and extracted_path.is_file(), "source.extracted_file", source_id + " available/abstract_only text requires an extracted text file in work.")
        retraction_check = source.get("retraction_check")
        checker.add(isinstance(retraction_check, dict), "source.retraction_check", source_id + " requires retraction_check metadata.")
        if isinstance(retraction_check, dict):
            for field in ("status", "checked_at", "details"):
                checker.add(not is_empty(retraction_check.get(field)), "source.retraction_field", "{} retraction_check requires {}.".format(source_id, field))
            retraction_status = retraction_check.get("status")
            checker.add(retraction_status in RETRACTION_CHECKS, "source.retraction_status", source_id + " has an invalid retraction_check.status.")
            version_status = source.get("version_or_retraction_status")
            if version_status in {"current", "corrected"}:
                checker.add(retraction_status in {"not_retracted", "not_retracted_synthetic_assertion", "corrected"}, "source.retraction_consistency", source_id + " current/corrected version status conflicts with the retraction check.")
            elif version_status in {"retracted", "superseded"}:
                checker.add(retraction_status == version_status, "source.retraction_consistency", source_id + " retracted/superseded version status must agree with the retraction check.")
            elif version_status in {"pending_review", "unknown", "unavailable"}:
                checker.add(retraction_status in {"pending_review", "unknown", "unavailable"}, "source.retraction_consistency", source_id + " unresolved version status requires an unresolved retraction check.")
        if source.get("identity_version_status") != "verified" or source.get("version_or_retraction_status") in {"pending_review", "unknown", "unavailable"}:
            checker.warning("source.version_open", source_id + " has unresolved identity/version/retraction metadata; dependent verdicts must be indeterminate.")
    missing_sources = expected_source_ids - set(source_map)
    checker.add(not missing_sources, "source.declared_coverage",
                "Graph omits case-declared sources: " + ", ".join(sorted(missing_sources)))
    return source_map


def validate_evidence(graph, source_map, work, checker):
    evidence_items = graph.get("evidence")
    checker.add(isinstance(evidence_items, list), "graph.evidence", "evidence must be an array.")
    evidence_map = {}
    if not isinstance(evidence_items, list):
        return evidence_map
    text_cache = {}
    for index, evidence in enumerate(evidence_items):
        location = "evidence[{}]".format(index)
        if not isinstance(evidence, dict):
            checker.error("evidence.type", location + " must be an object.")
            continue
        evidence_id = evidence.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            checker.error("evidence.id", location + " requires evidence_id.")
            continue
        if evidence_id in evidence_map:
            checker.error("evidence.unique", "Duplicate evidence_id: " + evidence_id)
        evidence_map[evidence_id] = evidence
        source_id = evidence.get("source_id")
        source = source_map.get(source_id)
        checker.add(source is not None, "evidence.source", evidence_id + " references an unknown source_id.")
        quote = evidence.get("quote")
        checker.add(isinstance(quote, str) and bool(quote.strip()), "evidence.quote", evidence_id + " requires a non-empty exact quote.")
        checker.add(isinstance(evidence.get("relevance"), str) and bool(evidence.get("relevance", "").strip()), "evidence.relevance", evidence_id + " requires an agent-written relevance explanation.")
        if not source or not isinstance(quote, str):
            continue
        expected_path = source.get("extracted_text_path")
        checker.add(evidence.get("extracted_text_path") == expected_path, "evidence.path_binding", evidence_id + " must use the source's extracted_text_path.")
        extracted = resolve_within_work(work, evidence.get("extracted_text_path"))
        if extracted is None or not extracted.is_file():
            checker.error("evidence.text_file", evidence_id + " extracted text is missing or outside work.")
            continue
        key = str(extracted)
        if key not in text_cache:
            text_cache[key] = extracted.read_text(encoding="utf-8")
        text = text_cache[key]
        raw_positions = exact_positions(text, quote)
        checker.add(bool(raw_positions), "evidence.exact_quote", evidence_id + " quote is not an exact substring of extracted text; prefix/fuzzy matching is not accepted.")
        positions = span_from_locator(text, quote, evidence.get("locator"), checker, "evidence")
        if raw_positions:
            checker.add(len(positions) == 1, "evidence.locator_unique",
                        evidence_id + " locator must identify exactly one exact quote occurrence; add offsets when text repeats.")
        locator = evidence.get("locator")
        checker.add(isinstance(locator, dict), "evidence.locator", evidence_id + " requires a locator object.")
        if isinstance(locator, dict):
            checker.add(locator.get("line_start") is not None or locator.get("start_offset") is not None,
                        "evidence.locator_precise", evidence_id + " requires line_start or start_offset for an unambiguous review location.")
        if not isinstance(locator, dict) or not positions:
            continue
    return evidence_map


def validate_assessments(graph, claim_map, source_map, evidence_map, checker):
    assessments = graph.get("assessments")
    checker.add(isinstance(assessments, list) and bool(assessments), "graph.assessments", "assessments must be a non-empty array.")
    if not isinstance(assessments, list):
        return
    assessment_ids = set()
    for index, assessment in enumerate(assessments):
        location = "assessments[{}]".format(index)
        if not isinstance(assessment, dict):
            checker.error("assessment.type", location + " must be an object.")
            continue
        assessment_id = assessment.get("assessment_id")
        if not isinstance(assessment_id, str) or not assessment_id:
            checker.error("assessment.id", location + " requires assessment_id.")
            continue
        if assessment_id in assessment_ids:
            checker.error("assessment.unique", "Duplicate assessment_id: " + assessment_id)
        assessment_ids.add(assessment_id)
        claim_id = assessment.get("claim_id")
        source_id = assessment.get("source_id")
        checker.add(claim_id in claim_map, "assessment.claim", assessment_id + " references an unknown claim_id.")
        checker.add(source_id in source_map, "assessment.source", assessment_id + " references an unknown source_id.")
        verdict = assessment.get("verdict")
        checker.add(verdict in VERDICTS, "assessment.verdict", assessment_id + " must use one of the four verdict states.")
        checker.add(assessment.get("support_relation") in {"supports", "mixed", "contradicts", "irrelevant", "unclear"}, "assessment.relation", assessment_id + " has an invalid support_relation.")
        checker.add(isinstance(assessment.get("semantic_rationale"), str) and bool(assessment.get("semantic_rationale", "").strip()), "assessment.rationale", assessment_id + " requires semantic_rationale written by the reviewing agent.")
        dimensions = assessment.get("dimensions")
        checker.add(isinstance(dimensions, dict) and set(dimensions or {}) == set(DIMENSIONS), "assessment.dimensions", assessment_id + " must contain exactly the six required semantic dimensions.")
        if isinstance(dimensions, dict):
            for dimension in DIMENSIONS:
                value = dimensions.get(dimension)
                if not isinstance(value, dict):
                    checker.error("dimension.type", "{} {} must be an object.".format(assessment_id, dimension))
                    continue
                for field in ("claim", "source", "rationale"):
                    checker.add(isinstance(value.get(field), str) and bool(value.get(field, "").strip()), "dimension.field", "{} {} requires {}.".format(assessment_id, dimension, field))
                checker.add(value.get("match") in MATCHES, "dimension.match", "{} {} has an invalid match value.".format(assessment_id, dimension))
        evidence_ids = assessment.get("evidence_ids")
        checker.add(isinstance(evidence_ids, list), "assessment.evidence_ids", assessment_id + " evidence_ids must be an array.")
        if not isinstance(evidence_ids, list):
            evidence_ids = []
        valid_evidence = []
        for evidence_id in evidence_ids:
            evidence = evidence_map.get(evidence_id)
            if not evidence:
                checker.error("assessment.evidence_ref", "{} references unknown evidence {}.".format(assessment_id, evidence_id))
                continue
            checker.add(evidence.get("source_id") == source_id, "assessment.evidence_source", "{} evidence {} belongs to another source.".format(assessment_id, evidence_id))
            valid_evidence.append(evidence)
        source = source_map.get(source_id, {})
        evidence_required = not (verdict == "indeterminate" and source.get("full_text_status") == "unavailable")
        checker.add(bool(valid_evidence) or not evidence_required, "assessment.has_evidence", assessment_id + " requires at least one evidence item when full text is available; unavailable-text indeterminate assessments may have none.")
        trusted_version = source.get("version_or_retraction_status") in {"current", "corrected"}
        gates = (
            source.get("existence_status") == "verified",
            source.get("identity_version_status") == "verified",
            trusted_version,
            source.get("full_text_status") in {"available", "abstract_only"},
            bool(valid_evidence),
        )
        if verdict in {"supported", "partially_supported", "unsupported"}:
            checker.add(all(gates), "assessment.source_gate", assessment_id + " cannot be " + verdict + ": existence, identity/version, current non-retracted version, usable text, and exact evidence are required.")
            for evidence in valid_evidence:
                checker.add(len(evidence.get("quote", "").strip()) >= 20, "assessment.not_title_only", assessment_id + " needs substantive text evidence, not a title-length or title-only assertion.")
            if source.get("full_text_status") == "abstract_only":
                checker.add(isinstance(assessment.get("evidence_scope_note"), str) and bool(assessment.get("evidence_scope_note", "").strip()), "assessment.abstract_scope", assessment_id + " requires evidence_scope_note when only an abstract is available.")
                checker.add(assessment.get("confidence") in {"medium", "low"}, "assessment.abstract_confidence", assessment_id + " abstract-only support judgments require medium or low confidence.")
        if verdict == "supported":
            checker.add(assessment.get("support_relation") == "supports", "verdict.supported_relation", assessment_id + " supported requires support_relation=supports.")
            if isinstance(dimensions, dict):
                matches = [dimensions.get(key, {}).get("match") for key in DIMENSIONS]
                checker.add(all(value in {"aligned", "not_applicable"} for value in matches) and "aligned" in matches, "verdict.supported_dimensions", assessment_id + " supported requires every dimension aligned/not_applicable and at least one aligned.")
        elif verdict == "partially_supported":
            checker.add(assessment.get("support_relation") == "mixed", "verdict.partial_relation", assessment_id + " partially_supported requires support_relation=mixed.")
            if isinstance(dimensions, dict):
                matches = [dimensions.get(key, {}).get("match") for key in DIMENSIONS]
                checker.add("aligned" in matches, "verdict.partial_aligned", assessment_id + " partially_supported requires at least one aligned dimension.")
                checker.add(any(value in {"partial", "mismatch", "not_reported", "not_assessable"} for value in matches), "verdict.partial_limit", assessment_id + " partially_supported requires at least one explicit semantic limitation.")
        elif verdict == "unsupported":
            checker.add(assessment.get("support_relation") in {"contradicts", "irrelevant"}, "verdict.unsupported_relation", assessment_id + " unsupported requires support_relation=contradicts or irrelevant.")
            if assessment.get("support_relation") == "contradicts" and isinstance(dimensions, dict):
                checker.add(any(dimensions.get(key, {}).get("match") == "mismatch" for key in DIMENSIONS), "verdict.unsupported_mismatch", assessment_id + " contradiction requires at least one mismatched dimension.")
        elif verdict == "indeterminate":
            checker.add(isinstance(assessment.get("indeterminate_reason"), str) and bool(assessment.get("indeterminate_reason", "").strip()), "verdict.indeterminate_reason", assessment_id + " requires a specific indeterminate_reason.")
            if not all(gates):
                checker.add(True, "verdict.indeterminate_gate", assessment_id + " appropriately remains indeterminate while a source/evidence gate is unresolved.")


def validate_numeric_evidence_links(graph, evidence_map, checker):
    assessment_sources = collections.defaultdict(set)
    for assessment in graph.get("assessments", []):
        if isinstance(assessment, dict):
            assessment_sources[assessment.get("claim_id")].add(assessment.get("source_id"))
    for claim in graph.get("claims", []):
        if not isinstance(claim, dict):
            continue
        claim_id = claim.get("claim_id")
        for check in claim.get("numeric_checks", []) or []:
            if not isinstance(check, dict):
                continue
            evidence_id = check.get("evidence_id")
            evidence = evidence_map.get(evidence_id)
            checker.add(evidence is not None, "claim.numeric_evidence_ref",
                        "{} {} references unknown evidence {}.".format(claim_id, check.get("check_id"), evidence_id))
            if evidence is not None:
                checker.add(evidence.get("source_id") in assessment_sources.get(claim_id, set()),
                            "claim.numeric_evidence_source",
                            "{} {} evidence must belong to a source assessed for the same claim.".format(claim_id, check.get("check_id")))


def build_finding_backlinks(graph, result):
    claims = {item.get("claim_id"): item for item in graph.get("claims", []) if isinstance(item, dict)}
    sources = {item.get("source_id"): item for item in graph.get("sources", []) if isinstance(item, dict)}
    evidence = {item.get("evidence_id"): item for item in graph.get("evidence", []) if isinstance(item, dict)}
    assessments = {item.get("assessment_id"): item for item in graph.get("assessments", []) if isinstance(item, dict)}
    backlinks = []
    for finding in result.get("findings", []):
        if not isinstance(finding, dict):
            continue
        affected = {str(value) for value in finding.get("affected_ids", []) or []}
        claim_ids, source_ids, evidence_ids, assessment_ids = set(), set(), set(), set()
        for value in affected:
            if value in claims:
                claim_ids.add(value)
            elif value in sources:
                source_ids.add(value)
            elif value in evidence:
                evidence_ids.add(value)
            elif value in assessments:
                assessment_ids.add(value)
        for assessment_id in list(assessment_ids):
            assessment = assessments[assessment_id]
            claim_ids.add(assessment.get("claim_id"))
            source_ids.add(assessment.get("source_id"))
            evidence_ids.update(assessment.get("evidence_ids", []) or [])
        for evidence_id in list(evidence_ids):
            item = evidence.get(evidence_id)
            if item:
                source_ids.add(item.get("source_id"))
        backlinks.append({
            "finding_id": finding.get("finding_id") or finding.get("id"),
            "facet": finding.get("facet"),
            "affected_ids": finding.get("affected_ids", []),
            "claims": [
                {
                    "claim_id": claim_id,
                    "text": claims[claim_id].get("text"),
                    "manuscript_locator": copy.deepcopy(claims[claim_id].get("manuscript_locator")),
                }
                for claim_id in sorted(claim_ids) if claim_id in claims
            ],
            "evidence": [
                {
                    "evidence_id": evidence_id,
                    "source_id": evidence[evidence_id].get("source_id"),
                    "quote": evidence[evidence_id].get("quote"),
                    "locator": copy.deepcopy(evidence[evidence_id].get("locator")),
                    "extracted_text_path": evidence[evidence_id].get("extracted_text_path"),
                }
                for evidence_id in sorted(evidence_ids) if evidence_id in evidence
            ],
            "sources": [
                {
                    "source_id": source_id,
                    "title": sources[source_id].get("title"),
                    "url": sources[source_id].get("url"),
                    "local_identifier": sources[source_id].get("local_identifier"),
                    "snapshot": copy.deepcopy(sources[source_id].get("snapshot")),
                }
                for source_id in sorted(source_ids) if source_id in sources
            ],
            "assessments": [
                {
                    "assessment_id": assessment_id,
                    "claim_id": assessments[assessment_id].get("claim_id"),
                    "source_id": assessments[assessment_id].get("source_id"),
                    "evidence_ids": copy.deepcopy(assessments[assessment_id].get("evidence_ids", [])),
                }
                for assessment_id in sorted(assessment_ids)
            ],
        })
    return backlinks


def validate_facets(graph, claim_map, result, checker):
    reviews = graph.get("facet_reviews")
    checker.add(isinstance(reviews, list), "graph.facets", "facet_reviews must be an array.")
    if not isinstance(reviews, list):
        return
    seen = set()
    for index, review in enumerate(reviews):
        if not isinstance(review, dict):
            checker.error("facet.type", "facet_reviews[{}] must be an object.".format(index))
            continue
        facet = review.get("facet")
        checker.add(facet not in seen, "facet.unique", "Duplicate facet review: " + str(facet))
        seen.add(facet)
        checker.add(facet in FACETS, "facet.name", "Unknown facet: " + str(facet))
        checker.add(review.get("status") in {"issue_found", "no_issue_found", "not_assessable"}, "facet.status", str(facet) + " has an invalid status.")
        checker.add(isinstance(review.get("summary"), str) and bool(review.get("summary", "").strip()), "facet.summary", str(facet) + " requires a summary.")
        facet_findings = [
            finding for finding in result.get("findings", [])
            if isinstance(finding, dict) and finding.get("facet") == facet
        ]
        if review.get("status") == "issue_found":
            checker.add(bool(facet_findings), "facet.finding_consistency",
                        str(facet) + " is marked issue_found but has no corresponding result finding.")
        elif review.get("status") == "no_issue_found":
            checker.add(not facet_findings, "facet.finding_consistency",
                        str(facet) + " is marked no_issue_found but has corresponding result findings.")
        claim_ids = review.get("claim_ids", [])
        checker.add(isinstance(claim_ids, list), "facet.claim_ids", str(facet) + " claim_ids must be an array.")
        if isinstance(claim_ids, list):
            for claim_id in claim_ids:
                checker.add(claim_id in claim_map, "facet.claim_ref", "{} references unknown claim {}.".format(facet, claim_id))
    missing = FACETS - seen
    checker.add(not missing, "facet.coverage", "All six review facets are required; missing: " + ", ".join(sorted(missing)))


def validate_findings(graph, result, checker):
    findings = result.get("findings")
    checker.add(isinstance(findings, list), "result.findings_type", "findings must be an array; an empty array is valid when no issue is found.")
    if not isinstance(findings, list):
        return
    known_ids = set()
    for collection, id_field in (("claims", "claim_id"), ("sources", "source_id"), ("evidence", "evidence_id"), ("assessments", "assessment_id")):
        for item in graph.get(collection, []):
            if isinstance(item, dict) and item.get(id_field):
                known_ids.add(item[id_field])
    seen = set()
    for index, finding in enumerate(findings):
        path = "findings[{}]".format(index)
        if not isinstance(finding, dict):
            checker.error("finding.type", path + " must be an object.")
            continue
        finding_id = finding.get("finding_id") or finding.get("id")
        checker.add(isinstance(finding_id, str) and bool(finding_id), "finding.id", path + " requires finding_id or id.")
        if finding_id in seen:
            checker.error("finding.unique", "Duplicate finding ID: " + str(finding_id))
        seen.add(finding_id)
        checker.add(finding.get("facet") in FACETS, "finding.facet", "{} has an unknown facet.".format(finding_id))
        checker.add(finding.get("issue_type") in {"factual_error", "insufficient_evidence", "normative_issue", "advisory"}, "finding.issue_type", "{} must distinguish factual_error, insufficient_evidence, normative_issue, or advisory.".format(finding_id))
        checker.add(finding.get("severity") in {"critical", "major", "minor", "advisory"}, "finding.severity", "{} has an invalid severity.".format(finding_id))
        checker.add(isinstance(finding.get("finding") or finding.get("description"), str) and bool((finding.get("finding") or finding.get("description", "")).strip()), "finding.statement", "{} requires a finding or description.".format(finding_id))
        checker.add(isinstance(finding.get("recommendation") or finding.get("suggestion"), str) and bool((finding.get("recommendation") or finding.get("suggestion", "")).strip()), "finding.recommendation", "{} requires a finding-specific recommendation or suggestion.".format(finding_id))
        affected = finding.get("affected_ids")
        checker.add(isinstance(affected, list) and bool(affected), "finding.evidence_link", "{} requires affected_ids linked to graph claims/evidence/sources/assessments.".format(finding_id))
        if isinstance(affected, list):
            unknown = [value for value in affected if value not in known_ids]
            checker.add(not unknown, "finding.evidence_refs", "{} has affected_ids outside the graph: {}.".format(finding_id, unknown))


def validate_argument_links(graph, claim_map, checker):
    links = graph.get("argument_links", [])
    checker.add(isinstance(links, list), "argument.links_type", "argument_links must be an array when present.")
    if not isinstance(links, list):
        return
    for index, link in enumerate(links):
        if not isinstance(link, dict):
            checker.error("argument.link_type", "argument_links[{}] must be an object.".format(index))
            continue
        source_id = link.get("source_claim_id")
        target_id = link.get("target_claim_id")
        checker.add(source_id in claim_map and target_id in claim_map, "argument.claim_refs", "argument_links[{}] must reference known source and target claims.".format(index))
        checker.add(source_id != target_id, "argument.self_link", "argument_links[{}] cannot link a claim to itself.".format(index))
        checker.add(link.get("relation") in {"supports", "qualifies", "contradicts", "depends_on"}, "argument.relation", "argument_links[{}] has an invalid relation.".format(index))
        checker.add(isinstance(link.get("rationale"), str) and bool(link.get("rationale", "").strip()), "argument.rationale", "argument_links[{}] requires a rationale.".format(index))


def copy_final_artifacts(work, output, graph, result):
    write_json(output / "graph.json", graph)
    relative_paths = set()
    for material in result.get("materials", []):
        if not isinstance(material, dict):
            continue
        if material.get("snapshot") and material["snapshot"].get("path"):
            relative_paths.add(material["snapshot"]["path"])
        if material.get("extracted_text_path"):
            relative_paths.add(material["extracted_text_path"])
    for source in graph.get("sources", []):
        if not isinstance(source, dict):
            continue
        if source.get("snapshot") and source["snapshot"].get("path"):
            relative_paths.add(source["snapshot"]["path"])
        if source.get("extracted_text_path"):
            relative_paths.add(source["extracted_text_path"])
    copied = []
    for relative in sorted(relative_paths):
        source = resolve_within_work(work, relative)
        if source is None or not source.is_file():
            continue
        relative_to_work = source.relative_to(work.resolve())
        destination = output / relative_to_work
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source), str(destination))
        copied.append(str(relative_to_work).replace(os.sep, "/"))
    return copied


def markdown_cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def format_locator(locator):
    if not isinstance(locator, dict):
        return "missing"
    fields = ("material_id", "line_start", "line_end", "start_offset", "end_offset")
    return ", ".join("{}={}".format(key, locator.get(key)) for key in fields if locator.get(key) is not None) or "missing"


def build_report(case_id, graph, result, checker, qc_status):
    assessments = graph.get("assessments", []) if isinstance(graph.get("assessments"), list) else []
    counts = collections.Counter(
        item.get("verdict", "missing") for item in assessments if isinstance(item, dict)
    )
    lines = [
        "# Citation–evidence graph validation report",
        "",
        "- Case ID: `{}`".format(case_id),
        "- QC status: **{}**".format(qc_status),
        "- Result status: **{}**".format(result.get("status")),
        "- Scope: agent-authored semantic review with mechanical structure, exact-quote, source-version, and verdict-consistency checks.",
        "- Important: this validator does not perform natural-language semantic entailment.",
        "",
        "## Verdict counts",
        "",
    ]
    for verdict in ("supported", "partially_supported", "unsupported", "indeterminate"):
        lines.append("- {}: {}".format(verdict, counts.get(verdict, 0)))

    lines.extend(["", "## Findings", ""])
    findings = result.get("findings", []) if isinstance(result.get("findings"), list) else []
    backlink_map = {
        item.get("finding_id"): item for item in result.get("finding_backlinks", [])
        if isinstance(item, dict)
    }
    if not findings:
        lines.append("No findings recorded.")
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        finding_id = finding.get("finding_id") or finding.get("id")
        lines.extend([
            "### {} — {} / {} / {}".format(
                finding_id, finding.get("facet"), finding.get("issue_type"), finding.get("severity")),
            "",
            "- Finding: {}".format(finding.get("finding") or finding.get("description")),
            "- Recommendation: {}".format(finding.get("recommendation") or finding.get("suggestion")),
            "- Affected IDs: {}".format(", ".join(str(value) for value in finding.get("affected_ids", []) or [])),
        ])
        backlink = backlink_map.get(finding_id, {})
        if backlink.get("claims"):
            lines.append("- Claim backlinks:")
            for claim in backlink["claims"]:
                lines.append("  - `{}` ({}) {}".format(
                    claim.get("claim_id"), format_locator(claim.get("manuscript_locator")), claim.get("text")))
        if backlink.get("evidence"):
            lines.append("- Evidence backlinks:")
            for evidence in backlink["evidence"]:
                lines.append("  - `{}` from `{}` ({})".format(
                    evidence.get("evidence_id"), evidence.get("source_id"), format_locator(evidence.get("locator"))))
                lines.append("    - Extracted text: `{}`".format(evidence.get("extracted_text_path")))
                lines.append("> " + str(evidence.get("quote", "")).replace("\n", "\n> "))
        if backlink.get("sources"):
            lines.append("- Source backlinks:")
            for source in backlink["sources"]:
                snapshot = source.get("snapshot") if isinstance(source.get("snapshot"), dict) else {}
                lines.append("  - `{}` {}; URL/local={}; snapshot={}; SHA256={}".format(
                    source.get("source_id"), source.get("title"), source.get("url") or source.get("local_identifier"),
                    snapshot.get("path"), snapshot.get("sha256")))
        if backlink.get("assessments"):
            lines.append("- Assessment backlinks:")
            for assessment in backlink["assessments"]:
                lines.append("  - `{}` claim=`{}` source=`{}` evidence={}".format(
                    assessment.get("assessment_id"), assessment.get("claim_id"),
                    assessment.get("source_id"), ", ".join(assessment.get("evidence_ids", []) or [])))
        lines.append("")

    lines.extend([
        "## Coverage",
        "",
        "| Facet | Status | Summary | Claim IDs |",
        "|---|---|---|---|",
    ])
    for review in graph.get("facet_reviews", []):
        if isinstance(review, dict):
            lines.append("| {} | {} | {} | {} |".format(
                markdown_cell(review.get("facet")), markdown_cell(review.get("status")),
                markdown_cell(review.get("summary")), markdown_cell(", ".join(review.get("claim_ids", []) or [])),
            ))

    lines.extend(["", "## Claim index", "", "| Claim | Manuscript locator | Exact claim text |", "|---|---|---|"])
    for claim in graph.get("claims", []):
        if isinstance(claim, dict):
            lines.append("| {} | {} | {} |".format(
                markdown_cell(claim.get("claim_id")), markdown_cell(format_locator(claim.get("manuscript_locator"))),
                markdown_cell(claim.get("text")),
            ))

    lines.extend([
        "",
        "## Citation assessments",
        "",
        "| Assessment | Claim | Source | Verdict | Six-dimensional matches |",
        "|---|---|---|---|---|",
    ])
    for assessment in assessments:
        if not isinstance(assessment, dict):
            continue
        dimensions = assessment.get("dimensions") if isinstance(assessment.get("dimensions"), dict) else {}
        dimension_text = "; ".join("{}={}".format(key, dimensions.get(key, {}).get("match", "missing")) for key in DIMENSIONS)
        lines.append("| {} | {} | {} | {} | {} |".format(
            markdown_cell(assessment.get("assessment_id")),
            markdown_cell(assessment.get("claim_id")),
            markdown_cell(assessment.get("source_id")),
            markdown_cell(assessment.get("verdict")),
            markdown_cell(dimension_text),
        ))

    lines.extend([
        "",
        "## Evidence index",
        "",
        "| Evidence | Source | Locator | Extracted text | Exact quote |",
        "|---|---|---|---|---|",
    ])
    for evidence in graph.get("evidence", []):
        if isinstance(evidence, dict):
            lines.append("| {} | {} | {} | {} | {} |".format(
                markdown_cell(evidence.get("evidence_id")), markdown_cell(evidence.get("source_id")),
                markdown_cell(format_locator(evidence.get("locator"))), markdown_cell(evidence.get("extracted_text_path")),
                markdown_cell(evidence.get("quote")),
            ))
    lines.extend([
        "",
        "## Numeric consistency",
        "",
        "Declared numeric comparisons below are recomputed mechanically; agreement does not establish semantic support.",
        "",
        "| Claim | Check | Claim value | Source value | Unit | Comparison | Declared | Recomputed match | Evidence |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    for item in result.get("numeric_consistency_audit", []):
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(*[
            markdown_cell(item.get(key)) for key in (
                "claim_id", "check_id", "claim_value", "source_value", "unit",
                "comparison", "declared_status", "recomputed_match", "evidence_id",
            )
        ]))
    lines.extend([
        "",
        "## Source reliability",
        "",
        "| Source | Existence | Identity/version | Version/retraction | Full text | Retrieval date |",
        "|---|---|---|---|---|---|",
    ])
    for source in graph.get("sources", []):
        if isinstance(source, dict):
            lines.append("| {} | {} | {} | {} | {} | {} |".format(*[
                markdown_cell(source.get(key)) for key in (
                    "source_id", "existence_status", "identity_version_status",
                    "version_or_retraction_status", "full_text_status", "retrieval_date",
                )
            ]))
    lines.extend(["", "## QC checks", ""])
    failures = [item for item in checker.checks if item["status"] != "pass"]
    if not failures:
        lines.append("All executed checks passed. Warnings: 0.")
    else:
        for item in failures:
            lines.append("- **{}** `{}`: {}".format(item["status"].upper(), item["check_id"], item["message"]))
    lines.extend(["", "## Open uncertainties", ""])
    uncertainties = result.get("uncertainties", [])
    if not uncertainties:
        lines.append("None recorded.")
    else:
        for uncertainty in uncertainties:
            if isinstance(uncertainty, dict):
                lines.append("- `{}` {} Affected: {}".format(
                    uncertainty.get("uncertainty_id"), uncertainty.get("description"),
                    ", ".join(str(value) for value in uncertainty.get("affected_ids", [])),
                ))
    lines.extend([
        "",
        "## Interpretation boundary",
        "",
        "A passing QC status means the graph is internally valid and every cited quote is exactly present in the supplied extraction. It does not independently prove that the agent's semantic interpretation is correct. `indeterminate` is required when full text, source identity, or version/retraction reliability is insufficient for a substantive support verdict.",
        "",
    ])
    return "\n".join(lines)


def emit_failure_without_graph(work, output, message, result=None):
    checker = Checker()
    checker.error("input.load", message)
    if result is None:
        result = {
            "case_id": "unknown", "status": "blocked", "sources": [],
            "uncertainties": [], "change_records": [], "findings": [],
        }
    result["status"] = "blocked"
    qc = {
        "case_id": result.get("case_id", "unknown"), "qc_status": "fail",
        "checked_at": utc_now(), "exit_code": 2,
        "counts": {"errors": len(checker.errors), "warnings": 0},
        "checks": checker.checks,
        "semantic_entailment": "Not automated; agent-authored review required.",
    }
    write_json(output / "qc.json", qc)
    write_json(output / "result.json", result)
    write_text(output / "report.md", "# Citation–evidence graph validation report\n\nQC FAILED: " + message + "\n")
    append_log(work, output, "validation_failed_to_load", message=message)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Input directory with the original case.json.")
    parser.add_argument("--work", default="/app/work", help="Intermediate directory containing graph.json.")
    parser.add_argument("--output", default="/app/output", help="Final output directory containing initialized result.json.")
    parser.add_argument("--graph", help="Agent-authored graph JSON; defaults to WORK/graph.json.")
    parser.add_argument("--result-overrides", help="Optional JSON object containing agent-authored result fields to merge before validation.")
    args = parser.parse_args(argv)

    input_dir = Path(args.input).expanduser().resolve()
    work = Path(args.work).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    graph_path = Path(args.graph).expanduser().resolve() if args.graph else work / "graph.json"
    result_path = output / "result.json"

    try:
        case = read_json(input_dir / "case.json")
        graph = read_json(graph_path)
        result = read_json(result_path)
        if not isinstance(case, dict) or not isinstance(graph, dict) or not isinstance(result, dict):
            raise ValueError("case, graph, and result must each contain a JSON object.")
        if args.result_overrides:
            overrides = read_json(args.result_overrides)
            if not isinstance(overrides, dict):
                raise ValueError("result overrides must contain a JSON object.")
            apply_overrides(result, overrides)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return emit_failure_without_graph(work, output, str(exc))

    checker = Checker()
    case_id = case.get("case_id")
    checker.add(graph.get("schema_version") == "1.0", "graph.schema_version", "graph.schema_version must be 1.0.")
    checker.add(isinstance(graph.get("semantic_method"), str) and "agent" in graph.get("semantic_method", "").lower(), "graph.semantic_method", "semantic_method must identify semantic judgments as agent-authored.")
    checker.add(result.get("case_id") == case_id and graph.get("case_id") == case_id, "case.identity", "case_id must agree across case.json, graph.json, and result.json.")
    contract = case.get("output_contract")
    checker.add(isinstance(contract, dict), "result.contract_type", "case.output_contract must be an object.")
    if not isinstance(contract, dict):
        contract = {}
    checker.add(result.get("output_contract") == contract, "result.contract_preserved", "result.output_contract must preserve the raw case.output_contract object.")

    if bool(case.get("synthetic")):
        checker.add(graph.get("synthetic") is True, "synthetic.graph_label", "A synthetic case must set graph.synthetic=true.")
        for source in graph.get("sources", []):
            if isinstance(source, dict):
                checker.add("SYNTHETIC" in str(source.get("title", "")).upper(), "synthetic.source_label", str(source.get("source_id")) + " title must explicitly contain SYNTHETIC.")

    claim_map = validate_claims(graph, result, work, checker)
    source_map = validate_sources(graph, result, work, checker, case)
    evidence_map = validate_evidence(graph, source_map, work, checker)
    validate_assessments(graph, claim_map, source_map, evidence_map, checker)
    validate_numeric_evidence_links(graph, evidence_map, checker)
    validate_citation_bindings(graph, checker)
    numeric_limits = {
        claim.get("claim_id") for claim in graph.get("claims", [])
        if isinstance(claim, dict) and any(
            isinstance(check, dict) and check.get("status") in {"inconsistent", "not_comparable"}
            for check in claim.get("numeric_checks", []) or []
        )
    }
    for assessment in graph.get("assessments", []):
        if isinstance(assessment, dict) and assessment.get("verdict") == "supported":
            checker.add(assessment.get("claim_id") not in numeric_limits, "verdict.supported_numeric",
                        str(assessment.get("assessment_id")) + " cannot be supported while a declared numeric check is inconsistent.")
    validate_facets(graph, claim_map, result, checker)
    validate_findings(graph, result, checker)
    validate_argument_links(graph, claim_map, checker)
    result["finding_backlinks"] = build_finding_backlinks(graph, result)
    for backlink in result["finding_backlinks"]:
        checker.add(bool(backlink["claims"] or backlink["evidence"] or backlink["sources"]),
                    "finding.backlink_resolves",
                    str(backlink["finding_id"]) + " must resolve to at least one claim, evidence item, or source.")

    for required in ("case_id", "sources", "uncertainties", "change_records", "findings"):
        checker.add(required in result, "result.base_field", "result.json is missing required field: " + required)
    for key in contract:
        checker.add(key in result, "result.dynamic_field", "result.json is missing output_contract field: " + key)

    # These are mechanical projections of the agent-authored graph, not semantic inference.
    result["sources"] = copy.deepcopy(graph.get("sources", []))
    result["citation_assessments"] = copy.deepcopy(graph.get("assessments", []))
    result["numeric_consistency_audit"] = [
        {
            "claim_id": claim.get("claim_id"),
            "check_id": check.get("check_id"),
            "declared_status": check.get("status"),
            "claim_value": check.get("claim_value"),
            "source_value": check.get("source_value"),
            "unit": check.get("unit"),
            "comparison": check.get("comparison"),
            "tolerance": check.get("tolerance"),
            "evidence_id": check.get("evidence_id"),
            "recomputed_match": compare_numbers(
                check.get("claim_value"), check.get("source_value"), check.get("unit"),
                check.get("comparison"), check.get("tolerance")),
            "note": check.get("note"),
        }
        for claim in graph.get("claims", []) if isinstance(claim, dict)
        for check in claim.get("numeric_checks", []) or [] if isinstance(check, dict)
    ]
    facet_reviews = graph.get("facet_reviews", []) if isinstance(graph.get("facet_reviews"), list) else []
    result["coverage"] = {
        str(review.get("facet")): {
            "status": review.get("status"),
            "summary": review.get("summary"),
            "claim_ids": copy.deepcopy(review.get("claim_ids", [])),
        }
        for review in facet_reviews if isinstance(review, dict) and review.get("facet") in FACETS
    }
    existing_unchecked = result.get("unchecked_items", []) if isinstance(result.get("unchecked_items"), list) else []
    result["unchecked_items"] = existing_unchecked + [
        {"item": "Facet not assessable: " + str(review.get("facet")), "reason": review.get("summary")}
        for review in facet_reviews
        if isinstance(review, dict) and review.get("status") == "not_assessable"
    ]
    if "claim_graph_summary" in contract or "claim_graph_summary" in result:
        result["claim_graph_summary"] = {
            "claims": len(claim_map),
            "sources": len(source_map),
            "evidence_items": len(evidence_map),
            "verdict_counts": dict(collections.Counter(
                item.get("verdict") for item in graph.get("assessments", []) if isinstance(item, dict)
            )),
        }
    result["output_contract"] = copy.deepcopy(contract)

    # Recheck base fields and dynamically required fields after mechanical projections.
    # An empty findings array is valid when the completed review found no issue.
    for required in ("sources", "change_records"):
        checker.add(not is_empty(result.get(required)), "result.base_nonempty", "Required result field must not be empty: " + required)
    for key, specification in contract.items():
        if isinstance(specification, dict) and specification.get("required") is True:
            # JSON-schema-style required means presence. Required arrays may be
            # legitimately empty (for example, a no-issue findings list).
            if specification.get("type") == "array":
                checker.add(key in result, "result.dynamic_required_final", "Required output_contract array is missing after graph projection: " + key)
            else:
                checker.add(key in result and not is_empty(result.get(key)), "result.dynamic_required_final", "Required output_contract field is empty after graph projection: " + key)

    uncertainty_targets = set()
    for uncertainty in result.get("uncertainties", []):
        if isinstance(uncertainty, dict) and uncertainty.get("status") == "open":
            uncertainty_targets.update(str(value) for value in uncertainty.get("affected_ids", []))
    for source_id, source in source_map.items():
        if source.get("identity_version_status") != "verified" or source.get("version_or_retraction_status") in {"pending_review", "unknown", "unavailable"}:
            checker.add(source_id in uncertainty_targets, "result.version_uncertainty", source_id + " must be covered by an open result uncertainty.")
    for assessment in graph.get("assessments", []):
        if not isinstance(assessment, dict):
            continue
        assessment_id = assessment.get("assessment_id")
        if assessment.get("verdict") == "indeterminate":
            checker.add(assessment_id in uncertainty_targets, "result.indeterminate_uncertainty", str(assessment_id) + " must be covered by an open result uncertainty.")
        source = source_map.get(assessment.get("source_id"), {})
        if source.get("full_text_status") == "abstract_only" and assessment.get("verdict") in {"supported", "partially_supported", "unsupported"}:
            checker.add(assessment_id in uncertainty_targets, "result.abstract_uncertainty", str(assessment_id) + " must carry an open uncertainty describing the abstract-only evidence boundary.")
    finding_targets = {
        str(value) for finding in result.get("findings", []) if isinstance(finding, dict)
        for value in finding.get("affected_ids", []) or []
    }
    for claim in graph.get("claims", []):
        if not isinstance(claim, dict):
            continue
        has_numeric_conflict = any(
            isinstance(check, dict) and check.get("status") == "inconsistent"
            for check in claim.get("numeric_checks", []) or []
        )
        if has_numeric_conflict:
            claim_id = claim.get("claim_id")
            checker.add(claim_id in uncertainty_targets or claim_id in finding_targets,
                        "result.numeric_conflict_tracked",
                        str(claim_id) + " numeric conflict must be linked to an open uncertainty or finding.")

    partial_coverage = any(
        isinstance(review, dict) and review.get("status") == "not_assessable"
        for review in facet_reviews
    )
    qc_status = "pass" if not checker.errors and not partial_coverage else ("partial" if not checker.errors else "fail")
    result["status"] = "completed" if qc_status == "pass" else ("partial" if graph.get("assessments") else "blocked")
    result["graph_path"] = "graph.json"
    result["validation"] = {
        "status": qc_status,
        "checked_at": utc_now(),
        "errors": len(checker.errors),
        "warnings": len(checker.warnings),
        "report_path": "report.md",
        "qc_path": "qc.json",
    }
    result.setdefault("change_records", []).append({
        "timestamp": utc_now(), "actor": "validate_graph.py",
        "change": "Validated graph and emitted report/QC; status={}.".format(qc_status),
    })
    copied = copy_final_artifacts(work, output, graph, result)
    qc = {
        "case_id": case_id,
        "qc_status": qc_status,
        "checked_at": utc_now(),
        "exit_code": 0 if qc_status == "pass" else 1,
        "counts": {
            "errors": len(checker.errors),
            "warnings": len(checker.warnings),
            "checks_total": len(checker.checks),
            "claims": len(claim_map),
            "sources": len(source_map),
            "evidence_items": len(evidence_map),
            "assessments": len(graph.get("assessments", [])) if isinstance(graph.get("assessments"), list) else 0,
        },
        "checks": checker.checks,
        "copied_artifacts": copied,
        "semantic_entailment": "Not automated. The agent supplies semantic judgments; this script checks exact evidence and stated logic only.",
    }
    write_json(output / "qc.json", qc)
    write_json(output / "result.json", result)
    write_text(output / "report.md", build_report(case_id, graph, result, checker, qc_status))
    append_log(work, output, "validation_finished", qc_status=qc_status, errors=len(checker.errors), warnings=len(checker.warnings))
    return 0 if qc_status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
