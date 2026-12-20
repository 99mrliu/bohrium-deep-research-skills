#!/usr/bin/env python3
"""Deterministic contract and boundary lint for editorial verdicts.

This program never chooses a verdict and never assesses semantic correctness.
It uses only the Python standard library, consumes normalized JSON, and performs
no network access. DOCX reading is a separate Agent/Harness preparation step.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import re
import sys
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "editorial-verdict-sentinel/2.0"
VERDICT_VALUES = ("应保留", "应修改")
VERDICT_FIELDS = [
    "candidate_id",
    "observed_feature",
    "formal_trigger",
    "contextual_function",
    "verdict",
    "evidence",
    "handling_direction",
    "deletion_loss",
    "substantive_defect",
    "cleanup_scope",
    "must_preserve",
    "scope_candidate_ids",
    "uncertainty_ids",
]
EVIDENCE_FIELDS = ("source_id", "locator", "quote", "supports")
OUTER_FIELDS = [
    "case_id",
    "result",
    "evidence",
    "status",
    "uncertainties",
]
GENERATED_CONTRACT_PATHS = frozenset(
    OUTER_FIELDS
    + [
        "result.judgments",
        "result.run_metadata",
        "evidence.source_documents",
        "evidence.normalized_case",
        "evidence.candidate_anchor_policy",
        "evidence.audit_report",
        "status.state",
        "status.reason",
        "status.audit_summary",
    ]
)
REWRITE_PATTERNS = [
    re.compile(r"(?:改为|改成|改写为|替换为|建议写成|可写成|应写成|重写为|修改为)\s*[:：]"),
    re.compile(r"(?:改为|改成|改写为|替换为|重写为)\s*[“\"‘']"),
    re.compile(r"(?:改写稿|替换稿|建议稿)\s*[:：]"),
    re.compile(r"(?:→|->)\s*[“\"‘']"),
]
GENERIC_PHRASES = (
    "AI味",
    "AI 味",
    "机器味",
    "更像人",
    "不够自然",
    "模板化",
    "套话",
    "空泛",
    "冗余",
    "优化表达",
    "提升可读性",
    "增强可读性",
    "符合学术规范",
    "语言生硬",
)


class ContractError(Exception):
    """The input cannot be used for a meaningful deterministic audit."""


class Auditor:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def add(self, severity: str, code: str, candidate_id: str | None, message: str) -> None:
        self.checks.append(
            {
                "severity": severity,
                "code": code,
                "candidate_id": candidate_id,
                "message": message,
            }
        )

    def error(self, code: str, candidate_id: str | None, message: str) -> None:
        self.add("error", code, candidate_id, message)

    def warning(self, code: str, candidate_id: str | None, message: str) -> None:
        self.add("warning", code, candidate_id, message)

    @property
    def error_count(self) -> int:
        return sum(check["severity"] == "error" for check in self.checks)

    @property
    def warning_count(self) -> int:
        return sum(check["severity"] == "warning" for check in self.checks)


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise ContractError(f"Invalid JSON in {path}: {exc}") from exc
    except OSError as exc:
        raise ContractError(f"Cannot read {path}: {exc}") from exc


def write_json(path: Path, data: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except OSError as exc:
        raise ContractError(f"Cannot write {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise ContractError(f"Cannot hash {path}: {exc}") from exc
    return digest.hexdigest()


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def require_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{label} must be an object")
    return value


def require_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise ContractError(f"{label} must be an array")
    return value


def split_contract_path(path: str) -> list[str]:
    """Support dotted object paths and JSON Pointer, but not array mutation."""
    if path.startswith("/"):
        parts = [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]
    else:
        parts = path.split(".")
    if not parts or any(not part or part.isdigit() for part in parts):
        raise ContractError(f"output_contract required path must name object fields: {path!r}")
    return parts


def required_contract_paths(case: dict[str, Any]) -> list[str]:
    contract = case.get("output_contract", {})
    if contract is None:
        return []
    contract = require_dict(contract, "input.output_contract")
    required = require_list(contract.get("required_fields", []), "input.output_contract.required_fields")
    paths: list[str] = []
    for index, path in enumerate(required):
        if not nonempty_string(path):
            raise ContractError(f"output_contract.required_fields[{index}] must be a non-empty string")
        split_contract_path(path)
        if path not in paths:
            paths.append(path)
    return paths


def is_generated_contract_path(path: str) -> bool:
    parts = tuple(split_contract_path(path))
    return any(tuple(split_contract_path(generated)) == parts for generated in GENERATED_CONTRACT_PATHS)


def extra_contract_paths(case: dict[str, Any]) -> list[str]:
    return [path for path in required_contract_paths(case) if not is_generated_contract_path(path)]


def set_contract_path(target: dict[str, Any], path: str, value: Any) -> None:
    parts = split_contract_path(path)
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if existing is None:
            existing = {}
            cursor[part] = existing
        if not isinstance(existing, dict):
            raise ContractError(f"additional required path conflicts with generated object: {path}")
        cursor = existing
    if parts[-1] in cursor and path in GENERATED_CONTRACT_PATHS:
        raise ContractError(f"additional value cannot replace generated path: {path}")
    cursor[parts[-1]] = copy.deepcopy(value)


def apply_contract_values(result: dict[str, Any], case: dict[str, Any]) -> list[str]:
    values = require_dict(case.get("contract_values", {}), "input.contract_values")
    missing: list[str] = []
    for path in extra_contract_paths(case):
        if path not in values:
            missing.append(path)
        else:
            set_contract_path(result, path, values[path])
    return missing


def validate_input(data: Any) -> tuple[dict[str, Any], dict[tuple[str, str], str], dict[str, dict[str, Any]]]:
    """Validate source/anchor facts; return normalized maps used by the lint."""
    case = require_dict(data, "input")
    if not nonempty_string(case.get("case_id")):
        raise ContractError("input.case_id must be a non-empty string")

    source_map: dict[tuple[str, str], str] = {}
    documents = require_list(case.get("source_documents"), "input.source_documents")
    if not documents:
        raise ContractError("input.source_documents must not be empty")
    for doc_index, raw_doc in enumerate(documents):
        doc = require_dict(raw_doc, f"source_documents[{doc_index}]")
        source_id = doc.get("source_id")
        if not nonempty_string(source_id):
            raise ContractError(f"source_documents[{doc_index}].source_id must be non-empty")
        sections = require_list(doc.get("sections"), f"source_documents[{doc_index}].sections")
        if not sections:
            raise ContractError(f"source_documents[{doc_index}].sections must not be empty")
        for section_index, raw_section in enumerate(sections):
            section = require_dict(raw_section, f"sections[{section_index}]")
            locator = section.get("locator")
            text = section.get("text")
            if not nonempty_string(locator) or not isinstance(text, str) or not text:
                raise ContractError(f"section {source_id}[{section_index}] needs locator and non-empty text")
            key = (source_id, locator)
            if key in source_map:
                raise ContractError(f"duplicate source locator: {source_id} / {locator}")
            source_map[key] = text

    candidates: dict[str, dict[str, Any]] = {}
    candidate_list = require_list(case.get("candidates"), "input.candidates")
    if not candidate_list:
        raise ContractError("input.candidates must not be empty")
    for index, raw_candidate in enumerate(candidate_list):
        candidate = require_dict(raw_candidate, f"candidates[{index}]")
        candidate_id = candidate.get("candidate_id")
        text = candidate.get("text")
        if not nonempty_string(candidate_id):
            raise ContractError(f"candidates[{index}].candidate_id must be non-empty")
        if candidate_id in candidates:
            raise ContractError(f"duplicate candidate_id: {candidate_id}")
        if not nonempty_string(text):
            raise ContractError(f"{candidate_id}: candidate text must be available and non-empty")
        if not nonempty_string(candidate.get("formal_trigger")):
            raise ContractError(f"{candidate_id}: formal_trigger must be non-empty")
        anchor = require_dict(candidate.get("anchor"), f"{candidate_id}.anchor")
        source_id, locator, quote = anchor.get("source_id"), anchor.get("locator"), anchor.get("quote")
        if not all(nonempty_string(value) for value in (source_id, locator, quote)):
            raise ContractError(f"{candidate_id}: anchor source_id, locator and quote must be non-empty")
        key = (source_id, locator)
        if key not in source_map:
            raise ContractError(f"{candidate_id}: anchor locator does not exist: {source_id} / {locator}")
        if quote not in source_map[key]:
            raise ContractError(f"{candidate_id}: anchor quote is not an exact substring of its source")
        if text not in quote:
            raise ContractError(f"{candidate_id}: candidate text must occur in anchor.quote")
        candidates[candidate_id] = candidate

    scope = require_dict(case.get("editorial_scope"), "input.editorial_scope")
    if scope.get("candidate_ids_only") is not True:
        raise ContractError("input.editorial_scope.candidate_ids_only must be true")
    locked_ranges = require_list(scope.get("locked_ranges", []), "input.editorial_scope.locked_ranges")
    for index, raw_locked in enumerate(locked_ranges):
        locked = require_dict(raw_locked, f"locked_ranges[{index}]")
        source_id, locator, quote = locked.get("source_id"), locked.get("locator"), locked.get("quote")
        if not all(nonempty_string(value) for value in (source_id, locator, quote)):
            raise ContractError(f"locked_ranges[{index}] needs non-empty source_id, locator and quote")
        key = (source_id, locator)
        if key not in source_map:
            raise ContractError(f"locked_ranges[{index}] locator does not exist")
        if quote not in source_map[key]:
            raise ContractError(f"locked_ranges[{index}] quote is not an exact substring of its source")
        if not nonempty_string(locked.get("reason")):
            raise ContractError(f"locked_ranges[{index}].reason must be non-empty")

    required_contract_paths(case)
    require_dict(case.get("contract_values", {}), "input.contract_values")

    return case, source_map, candidates


def candidate_is_locked(case: dict[str, Any], candidate: dict[str, Any]) -> bool:
    if candidate.get("locked") is True:
        return True
    anchor = candidate["anchor"]
    for locked in case["editorial_scope"].get("locked_ranges", []):
        if locked["source_id"] != anchor["source_id"] or locked["locator"] != anchor["locator"]:
            continue
        if candidate["text"] in locked["quote"] or anchor["quote"] in locked["quote"]:
            return True
    return False


def validate_uncertainties(
    auditor: Auditor,
    judgments: dict[str, Any],
    candidates: dict[str, dict[str, Any]],
) -> set[str]:
    raw_uncertainties = judgments.get("uncertainties", [])
    if not isinstance(raw_uncertainties, list):
        auditor.error("E_UNCERTAINTIES_TYPE", None, "uncertainties must be an array")
        return set()
    uncertainty_ids: set[str] = set()
    for index, item in enumerate(raw_uncertainties):
        if not isinstance(item, dict):
            auditor.error("E_UNCERTAINTY_TYPE", None, f"uncertainties[{index}] must be an object")
            continue
        uncertainty_id = item.get("uncertainty_id")
        if not nonempty_string(uncertainty_id):
            auditor.error("E_UNCERTAINTY_ID", None, f"uncertainties[{index}] needs a non-empty uncertainty_id")
            continue
        if uncertainty_id in uncertainty_ids:
            auditor.error("E_DUPLICATE_UNCERTAINTY", None, f"duplicate uncertainty_id: {uncertainty_id}")
        uncertainty_ids.add(uncertainty_id)
        if not nonempty_string(item.get("description")):
            auditor.error("E_UNCERTAINTY_DESCRIPTION", None, f"{uncertainty_id}: description must be non-empty")
        candidate_ids = item.get("candidate_ids", [])
        if not isinstance(candidate_ids, list):
            auditor.error("E_UNCERTAINTY_CANDIDATES", None, f"{uncertainty_id}: candidate_ids must be an array")
        else:
            for candidate_id in candidate_ids:
                if candidate_id not in candidates:
                    auditor.error(
                        "E_UNCERTAINTY_UNKNOWN_CANDIDATE",
                        candidate_id if isinstance(candidate_id, str) else None,
                        f"{uncertainty_id}: unknown candidate reference",
                    )
    return uncertainty_ids


def check_required_text(
    auditor: Auditor,
    item: dict[str, Any],
    candidate_id: str,
    field: str,
    thin_warning: bool = True,
) -> None:
    if field not in item:
        auditor.error("E_MISSING_FIELD", candidate_id, f"missing required field: {field}")
    elif not nonempty_string(item[field]):
        auditor.error("E_REQUIRED_EMPTY", candidate_id, f"{field} must be a non-empty string")
    elif thin_warning and len(item[field].strip()) < 8:
        auditor.warning("W_THIN_REASON", candidate_id, f"{field} is very short; human review is required")


def check_generic_and_rewrite(auditor: Auditor, item: dict[str, Any], candidate_id: str) -> None:
    for field in ("contextual_function", "handling_direction", "deletion_loss", "substantive_defect", "cleanup_scope"):
        value = item.get(field)
        if not isinstance(value, str):
            continue
        for phrase in GENERIC_PHRASES:
            if phrase in value:
                auditor.warning(
                    "W_GENERIC_REASON",
                    candidate_id,
                    f"{field} contains generic phrase {phrase!r}; replace it with case-specific evidence if it is carrying the reason",
                )
    for field in ("handling_direction", "cleanup_scope"):
        value = item.get(field)
        if not isinstance(value, str):
            continue
        for pattern in REWRITE_PATTERNS:
            if pattern.search(value):
                auditor.error(
                    "E_REWRITE_DRAFT",
                    candidate_id,
                    f"{field} appears to contain a replacement draft; give only cleanup scope and protected information",
                )
                break


def check_evidence(
    auditor: Auditor,
    item: dict[str, Any],
    candidate: dict[str, Any],
    source_map: dict[tuple[str, str], str],
) -> None:
    candidate_id = candidate["candidate_id"]
    evidence = item.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        auditor.error("E_EVIDENCE_REQUIRED", candidate_id, "evidence must be a non-empty array")
        return
    has_candidate_anchor = False
    anchor = candidate["anchor"]
    for index, raw_evidence in enumerate(evidence):
        if not isinstance(raw_evidence, dict):
            auditor.error("E_EVIDENCE_TYPE", candidate_id, f"evidence[{index}] must be an object")
            continue
        for field in EVIDENCE_FIELDS:
            if field not in raw_evidence:
                auditor.error("E_MISSING_EVIDENCE_FIELD", candidate_id, f"evidence[{index}] missing {field}")
        source_id = raw_evidence.get("source_id")
        locator = raw_evidence.get("locator")
        quote = raw_evidence.get("quote")
        supports = raw_evidence.get("supports")
        if not all(nonempty_string(raw_evidence.get(field)) for field in EVIDENCE_FIELDS):
            auditor.error(
                "E_EVIDENCE_EMPTY",
                candidate_id,
                f"evidence[{index}] source_id, locator, quote and supports must all be non-empty",
            )
            continue
        key = (source_id, locator)
        if key not in source_map:
            auditor.error("E_EVIDENCE_LOCATOR", candidate_id, f"evidence[{index}] locator does not exist")
        elif quote not in source_map[key]:
            auditor.error(
                "E_EVIDENCE_QUOTE_MISMATCH",
                candidate_id,
                f"evidence[{index}] quote is not an exact substring at {source_id} / {locator}",
            )
        if (
            source_id == anchor["source_id"]
            and locator == anchor["locator"]
            and candidate["text"] in quote
            and quote in source_map.get(key, "")
        ):
            has_candidate_anchor = True
        if len(supports.strip()) < 8:
            auditor.warning("W_THIN_EVIDENCE", candidate_id, f"evidence[{index}].supports is very short")
    if not has_candidate_anchor:
        auditor.error(
            "E_CANDIDATE_ANCHOR_EVIDENCE",
            candidate_id,
            "at least one exact quote must locate the current candidate at its input anchor",
        )


def check_verdict(
    auditor: Auditor,
    item: dict[str, Any],
    candidate: dict[str, Any],
    case: dict[str, Any],
    source_map: dict[tuple[str, str], str],
    uncertainty_ids: set[str],
    allow_partial: bool,
) -> None:
    candidate_id = candidate["candidate_id"]
    for field in VERDICT_FIELDS:
        if field not in item:
            auditor.error("E_MISSING_FIELD", candidate_id, f"missing required field: {field}")

    verdict = item.get("verdict")
    if verdict is None and allow_partial:
        scope_ids = item.get("scope_candidate_ids")
        if scope_ids != [candidate_id]:
            auditor.error("E_SCOPE", candidate_id, "scope_candidate_ids must contain only the current candidate_id")
        return
    if verdict is None:
        auditor.error("E_VERDICT_REQUIRED", candidate_id, "available candidate text requires 应保留 or 应修改")
        return
    if verdict not in VERDICT_VALUES:
        auditor.error("E_VERDICT_BINARY", candidate_id, "verdict must be exactly 应保留 or 应修改")
        return

    for field in ("observed_feature", "formal_trigger", "contextual_function", "handling_direction"):
        check_required_text(
            auditor,
            item,
            candidate_id,
            field,
            thin_warning=field != "formal_trigger",
        )

    scope_ids = item.get("scope_candidate_ids")
    if scope_ids != [candidate_id]:
        auditor.error("E_SCOPE", candidate_id, "scope_candidate_ids must contain only the current candidate_id")

    references = item.get("uncertainty_ids")
    if not isinstance(references, list):
        auditor.error("E_UNCERTAINTY_REFERENCES", candidate_id, "uncertainty_ids must be an array")
    else:
        for uncertainty_id in references:
            if uncertainty_id not in uncertainty_ids:
                auditor.error(
                    "E_UNKNOWN_UNCERTAINTY_REFERENCE",
                    candidate_id,
                    f"unknown uncertainty_id reference: {uncertainty_id}",
                )

    check_evidence(auditor, item, candidate, source_map)
    check_generic_and_rewrite(auditor, item, candidate_id)

    if verdict == "应保留":
        if "deletion_loss" in item:
            check_required_text(auditor, item, candidate_id, "deletion_loss")
        for field in ("substantive_defect", "cleanup_scope", "must_preserve"):
            if item.get(field) not in (None, ""):
                auditor.error("E_KEEP_CONTRADICTION", candidate_id, f"{field} must be null for 应保留")
    else:
        for field in ("substantive_defect", "cleanup_scope", "must_preserve"):
            if field in item:
                check_required_text(auditor, item, candidate_id, field)
        if item.get("deletion_loss") not in (None, ""):
            auditor.error("E_REVISE_CONTRADICTION", candidate_id, "deletion_loss must be null for 应修改")

    if candidate_is_locked(case, candidate):
        if verdict != "应保留":
            auditor.error("E_LOCKED_RANGE", candidate_id, "a locked candidate cannot be 应修改")
        handling = item.get("handling_direction")
        lock_phrases = ("不作编辑", "不作处理", "保持不变", "不得修改", "不修改")
        if isinstance(handling, str) and not any(phrase in handling for phrase in lock_phrases):
            auditor.error(
                "E_LOCKED_HANDLING",
                candidate_id,
                "locked candidate handling_direction must explicitly say no editing/no change",
            )


def build_scaffold(case: dict[str, Any], candidates: dict[str, dict[str, Any]]) -> dict[str, Any]:
    judgments = []
    for candidate_id, candidate in candidates.items():
        anchor = candidate["anchor"]
        judgments.append(
            {
                "candidate_id": candidate_id,
                "observed_feature": "",
                "formal_trigger": candidate["formal_trigger"],
                "contextual_function": "",
                "verdict": None,
                "evidence": [
                    {
                        "source_id": anchor["source_id"],
                        "locator": anchor["locator"],
                        "quote": candidate["text"],
                        "supports": "",
                    }
                ],
                "handling_direction": "",
                "deletion_loss": None,
                "substantive_defect": None,
                "cleanup_scope": None,
                "must_preserve": None,
                "scope_candidate_ids": [candidate_id],
                "uncertainty_ids": [],
            }
        )
    return {
        "case_id": case["case_id"],
        "synthetic": bool(case.get("synthetic", False)),
        "run_label": case.get("run_label", "CASE"),
        "judgments": judgments,
        "uncertainties": [],
    }


def audit(
    case: dict[str, Any],
    source_map: dict[tuple[str, str], str],
    candidates: dict[str, dict[str, Any]],
    raw_judgments: Any,
    allow_partial: bool,
) -> dict[str, Any]:
    auditor = Auditor()
    judgments = require_dict(raw_judgments, "judgments")
    if judgments.get("case_id") != case["case_id"]:
        auditor.error("E_CASE_ID", None, "judgments.case_id must exactly match input.case_id")
    if bool(judgments.get("synthetic", False)) != bool(case.get("synthetic", False)):
        auditor.error("E_SYNTHETIC_MISMATCH", None, "synthetic label must match the input")
    if judgments.get("run_label", "CASE") != case.get("run_label", "CASE"):
        auditor.error("E_RUN_LABEL_MISMATCH", None, "run_label must match the input")

    contract_values = case.get("contract_values", {})
    for path in extra_contract_paths(case):
        if path not in contract_values:
            auditor.error(
                "E_CONTRACT_VALUE_MISSING",
                None,
                f"additional output_contract.required_fields path has no contract_values entry: {path}",
            )

    uncertainty_ids = validate_uncertainties(auditor, judgments, candidates)
    raw_judgment_items = judgments.get("judgments")
    if not isinstance(raw_judgment_items, list):
        auditor.error("E_JUDGMENTS_TYPE", None, "judgments must be an array")
        raw_judgment_items = []

    items: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    judged_ids: set[str] = set()
    keep_count = 0
    revise_count = 0
    for index, raw_item in enumerate(raw_judgment_items):
        if not isinstance(raw_item, dict):
            auditor.error("E_JUDGMENT_ITEM_TYPE", None, f"judgments[{index}] must be an object")
            continue
        candidate_id = raw_item.get("candidate_id")
        if not nonempty_string(candidate_id):
            auditor.error("E_CANDIDATE_ID", None, f"judgments[{index}] needs a non-empty candidate_id")
            continue
        if candidate_id in seen:
            auditor.error("E_DUPLICATE_CANDIDATE", candidate_id, "duplicate candidate judgment")
            continue
        seen.add(candidate_id)
        if candidate_id not in candidates:
            auditor.error("E_UNEXPECTED_CANDIDATE", candidate_id, "judgment is outside the input candidate list")
            continue
        items[candidate_id] = raw_item
        judged_ids.add(candidate_id)
        if raw_item.get("verdict") == "应保留":
            keep_count += 1
        elif raw_item.get("verdict") == "应修改":
            revise_count += 1

    for candidate_id in candidates:
        if candidate_id not in seen:
            auditor.error("E_MISSING_CANDIDATE", candidate_id, "candidate has no judgment")
        else:
            check_verdict(
                auditor,
                items[candidate_id],
                candidates[candidate_id],
                case,
                source_map,
                uncertainty_ids,
                allow_partial,
            )

    total = len(candidates)
    binary_count = keep_count + revise_count
    error_count = auditor.error_count
    warning_count = auditor.warning_count
    partial = binary_count < total
    state = "fail" if error_count else ("partial" if partial else "pass")
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "synthetic": bool(case.get("synthetic", False)),
        "run_label": case.get("run_label", "CASE"),
        "mode": "partial" if allow_partial else "strict",
        "semantic_correctness_validated_by_script": False,
        "summary": {
            "state": state,
            "candidate_total": total,
            "judgment_total": len(judged_ids),
            "keep_count": keep_count,
            "revise_count": revise_count,
            "error_count": error_count,
            "warning_count": warning_count,
            "coverage_percent": round(100.0 * len(judged_ids) / total, 2),
            "binary_complete_percent": round(100.0 * binary_count / total, 2),
        },
        "checks": auditor.checks,
    }


def source_document_metadata(case: dict[str, Any]) -> list[dict[str, Any]]:
    metadata: list[dict[str, Any]] = []
    for document in case["source_documents"]:
        item: dict[str, Any] = {
            "source_id": document["source_id"],
            "locators": [section["locator"] for section in document["sections"]],
        }
        for key in ("path", "sha256"):
            if key in document:
                item[key] = copy.deepcopy(document[key])
        metadata.append(item)
    return metadata


def result_envelope(
    case: dict[str, Any],
    judgment_items: list[dict[str, Any]],
    normalized_path: Path,
    audit_path: Path | None,
    status: dict[str, Any],
    uncertainties: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    normalized_metadata: dict[str, Any] = {
        "path": str(normalized_path),
        "sha256": sha256_file(normalized_path),
        "candidate_count": len(case["candidates"]),
    }
    original_input = case.get("input_json_metadata")
    if isinstance(original_input, dict):
        normalized_metadata["original_input_json"] = {
            key: copy.deepcopy(original_input[key])
            for key in ("path", "sha256")
            if key in original_input
        }
    result = {
        "case_id": case["case_id"],
        "result": {
            "judgments": copy.deepcopy(judgment_items),
            "run_metadata": {
                "synthetic": bool(case.get("synthetic", False)),
                "label": case.get("run_label", "CASE"),
                "judgment_authoring": "human_or_agent_separate_from_lint",
                "script_role": "deterministic_structure_quote_scope_and_boundary_lint",
                "semantic_correctness_validated_by_script": False,
                "python_version": platform.python_version(),
            },
        },
        "evidence": {
            "source_documents": source_document_metadata(case),
            "normalized_case": normalized_metadata,
            "candidate_anchor_policy": "each judgment includes exact candidate-anchor evidence and optional exact context evidence",
            "audit_report": str(audit_path) if audit_path is not None else None,
        },
        "status": status,
        "uncertainties": copy.deepcopy(uncertainties),
    }
    missing = apply_contract_values(result, case)
    return result, missing


def final_result(
    case: dict[str, Any],
    judgments: dict[str, Any],
    report: dict[str, Any],
    audit_path: Path,
    normalized_path: Path,
) -> dict[str, Any]:
    warning_count = report["summary"]["warning_count"]
    reason = "strict deterministic audit passed"
    if warning_count:
        reason += f"; {warning_count} heuristic warning(s) require human/Agent review"
    result, missing = result_envelope(
        case,
        judgments["judgments"],
        normalized_path,
        audit_path,
        {
            "state": "success",
            "reason": reason,
            "audit_summary": copy.deepcopy(report["summary"]),
        },
        judgments.get("uncertainties", []),
    )
    if missing:
        raise ContractError(f"missing additional contract values: {missing}")
    return result


def partial_result(
    case: dict[str, Any],
    scaffold: dict[str, Any],
    normalized_path: Path,
) -> dict[str, Any]:
    total = len(case["candidates"])
    result, missing = result_envelope(
        case,
        scaffold["judgments"],
        normalized_path,
        None,
        {
            "state": "partial",
            "reason": "scaffold only: no candidate has received a semantic verdict; strict audit and finalize are still required",
            "audit_summary": {
                "state": "partial",
                "candidate_total": total,
                "judgment_total": total,
                "keep_count": 0,
                "revise_count": 0,
                "error_count": 0,
                "warning_count": 0,
                "coverage_percent": 100.0,
                "binary_complete_percent": 0.0,
            },
        },
        [
            {
                "uncertainty_id": "UNC-SCAFFOLD-INCOMPLETE",
                "description": "这是先落盘的诚实 partial：所有 verdict 均为 null，尚未完成逐项语义裁决。",
                "candidate_ids": [candidate["candidate_id"] for candidate in case["candidates"]],
            }
        ],
    )
    if missing:
        result["uncertainties"].append(
            {
                "uncertainty_id": "UNC-CONTRACT-VALUES-MISSING",
                "description": "原 output_contract 的额外必需路径尚无 contract_values；finalize 将报错且不会覆盖本 partial。",
                "paths": missing,
                "candidate_ids": [],
            }
        )
        result["status"]["reason"] += "; additional required contract values are missing"
    return result


def checkpoint_result(
    case: dict[str, Any],
    judgments: dict[str, Any],
    report: dict[str, Any],
    normalized_path: Path,
    audit_path: Path,
) -> dict[str, Any]:
    """Persist current judgments without presenting a checkpoint as success."""
    raw_items = judgments.get("judgments")
    judgment_items = raw_items if isinstance(raw_items, list) else []
    error_count = report["summary"]["error_count"]
    warning_count = report["summary"]["warning_count"]
    reason = "checkpoint only: current judgments and this audit summary saved; strict audit and finalize are still required"
    if error_count:
        reason += f"; audit reported {error_count} error(s), so this remains partial"
    if warning_count:
        reason += f"; {warning_count} warning(s) require human/Agent review"

    uncertainties = copy.deepcopy(judgments.get("uncertainties", []))
    if not isinstance(uncertainties, list):
        uncertainties = []
    unfinished_ids: list[str] = []
    for candidate in case["candidates"]:
        candidate_id = candidate["candidate_id"]
        item = next(
            (
                raw_item
                for raw_item in judgment_items
                if isinstance(raw_item, dict) and raw_item.get("candidate_id") == candidate_id
            ),
            None,
        )
        if item is None or item.get("verdict") not in VERDICT_VALUES:
            unfinished_ids.append(candidate_id)
    binary_count = report["summary"]["keep_count"] + report["summary"]["revise_count"]
    uncertainties.append(
        {
            "uncertainty_id": "UNC-CHECKPOINT-INCOMPLETE",
            "description": (
                f"这是 audit checkpoint：当前 {binary_count}/{len(case['candidates'])} 项已有中文二元裁决；"
                "外层状态保持 partial，仍须完成严格 audit 和 finalize。"
            ),
            "candidate_ids": unfinished_ids,
        }
    )
    error_checks = [check for check in report["checks"] if check["severity"] == "error"]
    if error_checks:
        uncertainties.append(
            {
                "uncertainty_id": "UNC-AUDIT-CHECKPOINT-ERRORS",
                "description": "本次 checkpoint 审计有错误；已保存当前裁决，但不得视为成功。",
                "candidate_ids": list(
                    dict.fromkeys(
                        check["candidate_id"]
                        for check in error_checks
                        if isinstance(check["candidate_id"], str)
                    )
                ),
                "errors": [
                    {"code": check["code"], "candidate_id": check["candidate_id"]}
                    for check in error_checks
                ],
            }
        )

    result, missing = result_envelope(
        case,
        judgment_items,
        normalized_path,
        audit_path,
        {
            "state": "partial",
            "reason": reason,
            "audit_summary": copy.deepcopy(report["summary"]),
        },
        uncertainties,
    )
    if missing:
        result["uncertainties"].append(
            {
                "uncertainty_id": "UNC-CONTRACT-VALUES-MISSING",
                "description": "原 output_contract 的额外必需路径尚无 contract_values；finalize 将报错且不会覆盖本 partial。",
                "paths": missing,
                "candidate_ids": [],
            }
        )
        result["status"]["reason"] += "; additional required contract values are missing"
    return result


def failure_report(case_id: str | None, message: str, mode: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "synthetic": False,
        "run_label": "CASE",
        "mode": mode,
        "semantic_correctness_validated_by_script": False,
        "summary": {
            "state": "fail",
            "candidate_total": 0,
            "judgment_total": 0,
            "keep_count": 0,
            "revise_count": 0,
            "error_count": 1,
            "warning_count": 0,
            "coverage_percent": 0.0,
            "binary_complete_percent": 0.0,
        },
        "checks": [
            {"severity": "error", "code": "E_INPUT_UNUSABLE", "candidate_id": None, "message": message}
        ],
    }


def command_scaffold(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    case, _, candidates = validate_input(read_json(input_path))
    scaffold = build_scaffold(case, candidates)
    write_json(Path(args.output), scaffold)
    if args.result_output:
        write_json(Path(args.result_output), partial_result(case, scaffold, input_path))
    return 0


def command_audit(args: argparse.Namespace) -> int:
    if args.result_output and not args.allow_partial:
        print("verdict_audit: audit --result-output requires --allow-partial", file=sys.stderr)
        return 2
    input_path = Path(args.input)
    case, source_map, candidates = validate_input(read_json(input_path))
    judgments = read_json(Path(args.judgments))
    report = audit(case, source_map, candidates, judgments, args.allow_partial)
    audit_path = Path(args.output)
    write_json(audit_path, report)
    if args.result_output:
        result = checkpoint_result(
            case,
            require_dict(judgments, "judgments"),
            report,
            input_path,
            audit_path,
        )
        write_json(Path(args.result_output), result)
    return 1 if report["summary"]["error_count"] else 0


def command_finalize(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    case, source_map, candidates = validate_input(read_json(input_path))
    raw_judgments = read_json(Path(args.judgments))
    report = audit(case, source_map, candidates, raw_judgments, False)
    audit_path = Path(args.audit_output)
    write_json(audit_path, report)
    if report["summary"]["error_count"]:
        return 1
    judgments = require_dict(raw_judgments, "judgments")
    result = final_result(case, judgments, report, audit_path, input_path)
    write_json(Path(args.output), result)
    return 0


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lint editorial 应保留/应修改 decisions; never infer their semantic correctness."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scaffold = subparsers.add_parser("scaffold", help="write an empty partial judgment scaffold")
    scaffold.add_argument("--input", required=True, help="normalized case JSON")
    scaffold.add_argument("--output", required=True, help="partial judgments JSON to create")
    scaffold.add_argument(
        "--result-output",
        help="also write an honest partial result here (normally /app/output/result.json)",
    )
    scaffold.set_defaults(handler=command_scaffold)

    audit_parser = subparsers.add_parser("audit", help="audit judgments and write a JSON report")
    audit_parser.add_argument("--input", required=True, help="normalized case JSON")
    audit_parser.add_argument("--judgments", required=True, help="human/Agent judgment JSON")
    audit_parser.add_argument("--output", required=True, help="audit report JSON to create")
    audit_parser.add_argument("--allow-partial", action="store_true", help="permit null verdicts for work-in-progress")
    audit_parser.add_argument(
        "--result-output",
        help="with --allow-partial, also checkpoint current judgments as an honest partial result",
    )
    audit_parser.set_defaults(handler=command_audit)

    finalize = subparsers.add_parser("finalize", help="strictly re-audit and write unified result JSON")
    finalize.add_argument("--input", required=True, help="normalized case JSON")
    finalize.add_argument("--judgments", required=True, help="complete human/Agent judgment JSON")
    finalize.add_argument("--audit-output", required=True, help="strict audit report JSON to create")
    finalize.add_argument("--output", required=True, help="final result JSON to create")
    finalize.set_defaults(handler=command_finalize)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ContractError as exc:
        print(f"verdict_audit: {exc}", file=sys.stderr)
        if args.command in ("audit", "finalize"):
            report_path = Path(args.output if args.command == "audit" else args.audit_output)
            case_id = None
            try:
                input_path = Path(args.input)
                if input_path.is_file():
                    raw_case = json.loads(input_path.read_text(encoding="utf-8"))
                    if isinstance(raw_case, dict) and isinstance(raw_case.get("case_id"), str):
                        case_id = raw_case["case_id"]
            except (OSError, json.JSONDecodeError):
                pass
            try:
                mode = "partial" if getattr(args, "allow_partial", False) else "strict"
                write_json(report_path, failure_report(case_id, str(exc), mode))
            except ContractError as report_exc:
                print(f"verdict_audit: {report_exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
