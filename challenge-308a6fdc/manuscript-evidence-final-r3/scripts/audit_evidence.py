#!/usr/bin/env python3
"""Mechanical claim/evidence audit; semantic entailment remains human/Agent work."""

from __future__ import annotations

import argparse
import ast
import html
import json
import re
import sys
from decimal import Decimal, DecimalException, InvalidOperation, localcontext
from pathlib import Path
from typing import Any

MISSING = object()
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CITATION_RE = re.compile(r"\[((?:R|REF)[A-Za-z0-9_.:-]+)\]")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
CAUSAL_RE = re.compile(
    r"导致|引起|造成|使得|驱动了|促进了|证明了.{0,12}(提高|降低|增加|减少)|"
    r"\b(?:cause|causes|caused|causing|drive|drives|driven|promote|promotes|promoted)\b|"
    r"\b(?:leads?\s+to|results?\s+in)\b",
    re.IGNORECASE,
)
SUPPORT_TYPES = {"direct", "derived", "interpretation", "background", "other"}
OBSERVATIONAL_MODES = {"observational", "correlational", "cross_sectional", "unknown"}
CHANGE_TYPES = {"none", "revision", "correction", "structure", "terminology", "format", "addition", "deletion", "translation"}


class InputError(Exception):
    pass


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read JSON {path}: {exc}") from exc


def load_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputError(f"cannot read UTF-8 text {path}: {exc}") from exc


def decimal_value(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} must be a finite number, preferably a JSON string")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{label} is not numeric: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"{label} must be finite")
    return number


def tolerance_value(container: dict[str, Any], key: str) -> Decimal:
    value = decimal_value(container.get(key, "0"), key)
    if value < 0:
        raise ValueError(f"{key} cannot be negative")
    return value


def within_tolerance(actual: Decimal, expected: Decimal, tolerance: dict[str, Any]) -> bool:
    absolute = tolerance_value(tolerance, "absolute")
    relative = tolerance_value(tolerance, "relative")
    allowance = max(absolute, relative * abs(expected))
    return abs(actual - expected) <= allowance


def numeric_unit_pattern(number: Any, unit: Any) -> re.Pattern[str]:
    number_text = str(number).strip()
    unit_text = str(unit).strip()
    suffix = r"\s*" + re.escape(unit_text) if unit_text else ""
    return re.compile(r"(?<![\w.])" + re.escape(number_text) + suffix + r"(?![\w/])")


class Auditor:
    def __init__(self, manuscript: str, materials_root: Path):
        self.manuscript = manuscript
        self.materials_root = materials_root
        self.issues: list[dict[str, Any]] = []
        self.uncertainties: list[dict[str, Any]] = []
        self.claim_results: list[dict[str, Any]] = []
        self.source_cache: dict[Path, str] = {}
        self.structure: dict[str, Any] = {}
        self.raw_claims: list[Any] = []
        self.headings: dict[str, list[int]] = {}
        self.section_claims: dict[str, list[str]] = {}

    def issue(self, severity: str, code: str, message: str, claim_id: str | None = None) -> None:
        item: dict[str, Any] = {"severity": severity, "code": code, "message": message}
        if claim_id:
            item["claim_id"] = claim_id
        self.issues.append(item)
        if severity == "error" or code in {"CAUSAL_OVERSTATEMENT", "CITATION_UNRESOLVED"}:
            self.uncertainties.append({
                "type": "citation_unresolved" if code == "CITATION_UNRESOLVED" else "causal_overstatement" if code == "CAUSAL_OVERSTATEMENT" else "audit_failure",
                "origin": "auditor",
                "claim_id": claim_id,
                "code": code,
                "description": message,
                "status": "open",
            })

    def resolve_source(self, raw_path: Any) -> Path:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("source.path must be a non-empty string")
        path = Path(raw_path)
        return path if path.is_absolute() else self.materials_root / path

    def source_text(self, path: Path) -> str:
        if path not in self.source_cache:
            if not path.is_file():
                raise ValueError(f"source is not a file: {path}")
            try:
                self.source_cache[path] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise ValueError(f"cannot read source {path}: {exc}") from exc
        return self.source_cache[path]

    def verify_anchor(self, anchor: Any, label: str, claim_id: str) -> bool:
        if not isinstance(anchor, dict):
            self.issue("error", "SOURCE_SCHEMA", f"{label} must be an object", claim_id)
            return False
        try:
            path = self.resolve_source(anchor.get("path"))
            text = self.source_text(path)
            quote = anchor.get("quote")
            start = anchor.get("line_start")
            end = anchor.get("line_end")
            if not isinstance(quote, str) or not quote:
                raise ValueError(f"{label}.quote must be non-empty")
            if isinstance(start, bool) or isinstance(end, bool) or not isinstance(start, int) or not isinstance(end, int):
                raise ValueError(f"{label} line bounds must be integers")
            lines = text.splitlines()
            if start < 1 or end < start or end > len(lines):
                raise ValueError(f"{label} line range {start}-{end} outside 1-{len(lines)}")
            excerpt = "\n".join(lines[start - 1:end])
            if quote not in excerpt:
                self.issue(
                    "error", "QUOTE_NOT_IN_DECLARED_LINES",
                    f"{label} exact quote is absent from {path} lines {start}-{end}", claim_id,
                )
                return False
            return True
        except ValueError as exc:
            self.issue("error", "SOURCE_ANCHOR_INVALID", str(exc), claim_id)
            return False

    def verify_manuscript(self, claim: dict[str, Any], claim_id: str) -> tuple[bool, str]:
        spec = claim.get("manuscript")
        if not isinstance(spec, dict):
            self.issue("error", "MANUSCRIPT_SCHEMA", "manuscript must be an object", claim_id)
            return False, ""
        locator = spec.get("locator")
        if not isinstance(locator, str) or not locator.strip():
            self.issue("error", "MANUSCRIPT_LOCATOR_MISSING", "manuscript.locator is required", claim_id)
            return False, ""
        section = locator.split(" > ")[0].strip()
        if self.headings and section not in self.headings:
            self.issue("error", "MANUSCRIPT_SECTION_MISSING", f"locator section {section!r} is not an actual Markdown heading", claim_id)
        mode = spec.get("match", "claim_id")
        needle = claim_id if mode == "claim_id" else spec.get("exact_text")
        if mode not in {"claim_id", "exact_text"} or not isinstance(needle, str) or not needle:
            self.issue("error", "MANUSCRIPT_MATCH_INVALID", "match must select a claim id or non-empty exact_text", claim_id)
            return False, ""
        minimum = spec.get("min_occurrences", 1)
        maximum = spec.get("max_occurrences")
        if (isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 0 or
                (maximum is not None and (isinstance(maximum, bool) or not isinstance(maximum, int) or maximum < minimum))):
            self.issue("error", "OCCURRENCE_SCHEMA", "invalid min_occurrences/max_occurrences", claim_id)
            return False, needle
        count = self.manuscript.count(needle)
        valid = count >= minimum and (maximum is None or count <= maximum)
        if not valid:
            expected = f">={minimum}" if maximum is None else f"{minimum}..{maximum}"
            self.issue("error", "MANUSCRIPT_OCCURRENCE", f"occurrence count {count}, expected {expected}; locator: {locator}", claim_id)
        if section in self.headings and needle not in self.section_body(section):
            self.issue("error", "MANUSCRIPT_SECTION_MISMATCH", f"audited text is not inside declared section {section!r}", claim_id)
            valid = False
        if mode == "claim_id":
            excerpt = " ".join(line.strip() for line in self.manuscript.splitlines() if claim_id in line)
        else:
            excerpt = needle
        return valid, excerpt

    def section_body(self, heading: str) -> str:
        matches = list(HEADING_RE.finditer(self.manuscript))
        starts = self.headings.get(heading, [])
        if len(starts) != 1:
            return ""
        start = starts[0]
        current = next(match for match in matches if match.start() == start)
        end = len(self.manuscript)
        for later in matches:
            if later.start() > start and len(later.group(1)) <= len(current.group(1)):
                end = later.start()
                break
        return self.manuscript[start:end]

    def verify_alignment(self, claim: dict[str, Any], claim_id: str) -> None:
        """Require an explicit semantic bridge; matching strings alone are insufficient."""
        alignment = claim.get("alignment")
        if not isinstance(alignment, dict):
            self.issue("error", "ALIGNMENT_MISSING", "alignment must map claim component to evidence and state the inference", claim_id)
            return
        for key in ("claim_component", "evidence_component", "inference", "limitations"):
            value = alignment.get(key)
            if not isinstance(value, str) or not value.strip():
                self.issue("error", "ALIGNMENT_FIELD_MISSING", f"alignment.{key} must be non-empty", claim_id)
        support_type = claim.get("support_type")
        inference = alignment.get("inference")
        if support_type == "direct" and inference != "direct_transcription":
            self.issue("error", "ALIGNMENT_TYPE_CONFLICT", "a direct claim must use direct_transcription as its inference", claim_id)
        elif support_type == "derived" and inference != "arithmetic_derivation":
            self.issue("error", "ALIGNMENT_TYPE_CONFLICT", "a derived claim must use arithmetic_derivation as its inference", claim_id)
        elif support_type == "interpretation" and inference in {"direct_transcription", "arithmetic_derivation"}:
            self.issue("error", "ALIGNMENT_TYPE_CONFLICT", "an interpretation cannot use direct_transcription or arithmetic_derivation as its inference", claim_id)

    def verify_citations(self, claim: dict[str, Any], claim_id: str, excerpt: str) -> None:
        keys = claim.get("citation_keys", [])
        if not isinstance(keys, list) or any(not isinstance(key, str) or not ID_RE.fullmatch(key) for key in keys):
            self.issue("error", "CITATION_SCHEMA", "citation_keys must be a list of stable registry keys", claim_id)
            return
        if len(keys) != len(set(keys)):
            self.issue("error", "CITATION_DUPLICATE", "citation_keys contains duplicates", claim_id)
        registry = self.structure.get("citations", {})
        for key in keys:
            if key not in registry:
                self.issue("error", "CITATION_UNREGISTERED", f"citation key {key} is absent from structure.citations", claim_id)
            if f"[{key}]" not in excerpt:
                self.issue("error", "CITATION_NOT_IN_CLAIM", f"citation marker [{key}] is absent from the audited manuscript text", claim_id)
        if not keys and claim.get("support_type") == "background":
            self.issue("warning", "CITATION_REVIEW", "background claim has no registered citation; confirm this is original analysis", claim_id)

    def verify_change_records(self, records: Any, claim_ids: set[str]) -> None:
        if not isinstance(records, list) or not records:
            self.issue("error", "CHANGE_RECORDS_MISSING", "change_records must be a non-empty list")
            return
        claim_sections = {
            str(claim.get("id")): str(claim.get("manuscript", {}).get("locator", "")).split(" > ")[0].strip()
            for claim in self.raw_claims
            if isinstance(claim, dict) and isinstance(claim.get("manuscript"), dict)
        }
        for index, record in enumerate(records):
            label = f"change_records[{index}]"
            if not isinstance(record, dict):
                self.issue("error", "CHANGE_RECORD_SCHEMA", f"{label} must be an object")
                continue
            change_type = record.get("change_type")
            if not isinstance(change_type, str) or change_type not in CHANGE_TYPES:
                self.issue("error", "CHANGE_RECORD_TYPE", f"{label}.change_type must be one of {sorted(CHANGE_TYPES)}")
            if change_type == "none":
                if not isinstance(record.get("description"), str) or not record["description"].strip():
                    self.issue("error", "CHANGE_RECORD_INCOMPLETE", f"{label} needs a description when change_type=none")
                continue
            for key in ("location", "before", "after", "reason"):
                if not isinstance(record.get(key), str) or not record[key].strip():
                    self.issue("error", "CHANGE_RECORD_INCOMPLETE", f"{label}.{key} must be non-empty")
            before = record.get("before")
            after = record.get("after")
            if (isinstance(before, str) and isinstance(after, str)
                    and " ".join(before.split()) == " ".join(after.split())):
                self.issue("error", "CHANGE_RECORD_NOOP", f"{label}.before and .after are identical")
            related = record.get("claim_ids")
            if (not isinstance(related, list) or not related
                    or any(not isinstance(item, str) or item not in claim_ids for item in related)):
                self.issue("error", "CHANGE_RECORD_CLAIMS", f"{label}.claim_ids must reference existing ledger claims")
            location = record.get("location")
            if isinstance(location, str) and location.strip():
                section = location.split(" > ")[0].strip()
                if section not in self.headings:
                    self.issue("error", "CHANGE_RECORD_LOCATION", f"{label}.location section {section!r} is not an actual Markdown heading")
                else:
                    if len(self.headings[section]) == 1 and isinstance(after, str) and after.strip():
                        normalized_after = " ".join(html.unescape(after).replace("*", "").replace("`", "").split())
                        normalized_body = " ".join(html.unescape(self.section_body(section)).replace("*", "").replace("`", "").split())
                        if normalized_after not in normalized_body:
                            self.issue("error", "CHANGE_RECORD_AFTER_NOT_FOUND", f"{label}.after is absent from declared section {section!r}")
                if isinstance(related, list):
                    for claim_id in related:
                        if isinstance(claim_id, str) and claim_id in claim_sections and claim_sections[claim_id] != section:
                            self.issue(
                                "error", "CHANGE_RECORD_LOCATION",
                                f"{label}.claim_ids contains {claim_id!r} located in {claim_sections[claim_id]!r}, not {section!r}",
                            )

    def verify_direct_numbers(self, claim: dict[str, Any], claim_id: str, anchor_ok: bool, excerpt: str) -> None:
        checks = claim.get("numeric_checks", [])
        if not isinstance(checks, list):
            self.issue("error", "DIRECT_CHECK_SCHEMA", "numeric_checks must be a list", claim_id)
            return
        quote = claim.get("source", {}).get("quote", "") if isinstance(claim.get("source"), dict) else ""
        for index, check in enumerate(checks):
            label = f"numeric_checks[{index}]"
            if not isinstance(check, dict):
                self.issue("error", "DIRECT_CHECK_SCHEMA", f"{label} must be an object", claim_id)
                continue
            try:
                source_number = decimal_value(check.get("source_number"), f"{label}.source_number")
                manuscript_number = decimal_value(check.get("manuscript_number"), f"{label}.manuscript_number")
                source_unit = check.get("source_unit")
                manuscript_unit = check.get("manuscript_unit")
                if not isinstance(source_unit, str) or not isinstance(manuscript_unit, str):
                    raise ValueError(f"{label} units must be strings")
                if source_unit.strip() != manuscript_unit.strip():
                    self.issue("error", "DIRECT_UNIT_MISMATCH", f"{label}: {source_unit!r} != {manuscript_unit!r}", claim_id)
                tolerance = check.get("tolerance", {})
                if not isinstance(tolerance, dict):
                    raise ValueError(f"{label}.tolerance must be an object")
                if not within_tolerance(source_number, manuscript_number, tolerance):
                    self.issue("error", "DIRECT_VALUE_MISMATCH", f"{label}: source {source_number}, manuscript {manuscript_number}", claim_id)
                if anchor_ok and not numeric_unit_pattern(check.get("source_number"), source_unit).search(quote):
                    self.issue("error", "SOURCE_NUMERIC_NOT_FOUND", f"{label} number/unit not in exact source quote", claim_id)
                if not numeric_unit_pattern(check.get("manuscript_number"), manuscript_unit).search(excerpt):
                    self.issue("error", "MANUSCRIPT_NUMERIC_NOT_FOUND", f"{label} number/unit not in the audited claim text", claim_id)
            except (ValueError, DecimalException) as exc:
                self.issue("error", "DIRECT_CHECK_INVALID", str(exc), claim_id)

    def eval_expression(self, expression: str, inputs: dict[str, Decimal], claim_id: str) -> Decimal:
        if not isinstance(expression, str) or not expression or len(expression) > 500:
            raise ValueError("derivation.expression must contain 1..500 characters")
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"invalid expression syntax: {exc.msg}") from exc

        def walk(node: ast.AST, depth: int = 0) -> Decimal:
            if depth > 40:
                raise ValueError("expression nesting exceeds 40")
            if isinstance(node, ast.Expression):
                return walk(node.body, depth + 1)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                if node.id not in inputs:
                    raise ValueError(f"unknown input name: {node.id}")
                return inputs[node.id]
            if isinstance(node, ast.Constant) and not isinstance(node.value, bool) and isinstance(node.value, (int, float)):
                return decimal_value(node.value, "expression constant")
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = walk(node.operand, depth + 1)
                return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                left = walk(node.left, depth + 1)
                right = walk(node.right, depth + 1)
                if isinstance(node.op, ast.Add):
                    return left + right
                if isinstance(node.op, ast.Sub):
                    return left - right
                if isinstance(node.op, ast.Mult):
                    return left * right
                if right == 0:
                    raise ValueError("division by zero")
                return left / right
            raise ValueError(f"unsafe or unsupported expression node: {type(node).__name__}")

        with localcontext() as context:
            context.prec = 50
            try:
                result = walk(tree)
            except DecimalException as exc:
                raise ValueError(f"decimal operation failed: {type(exc).__name__}") from exc
        if not result.is_finite():
            raise ValueError("derived result is not finite")
        return result

    def verify_derivation(self, claim: dict[str, Any], claim_id: str, excerpt: str) -> None:
        derivation = claim.get("derivation")
        if not isinstance(derivation, dict):
            self.issue("error", "DERIVATION_MISSING", "derived claim requires derivation", claim_id)
            return
        raw_inputs = derivation.get("inputs")
        if not isinstance(raw_inputs, dict) or not raw_inputs or len(raw_inputs) > 64:
            self.issue("error", "DERIVATION_INPUTS", "inputs must contain 1..64 named values", claim_id)
            return
        inputs: dict[str, Decimal] = {}
        for name, item in raw_inputs.items():
            if not isinstance(name, str) or not NAME_RE.fullmatch(name) or not isinstance(item, dict):
                self.issue("error", "DERIVATION_INPUT_SCHEMA", f"invalid input {name!r}", claim_id)
                continue
            try:
                inputs[name] = decimal_value(item.get("value"), f"input {name}")
                if not isinstance(item.get("unit", ""), str):
                    raise ValueError(f"input {name} unit must be a string")
            except ValueError as exc:
                self.issue("error", "DERIVATION_INPUT_INVALID", str(exc), claim_id)
            source_ok = self.verify_anchor(item.get("source"), f"input {name}.source", claim_id)
            if source_ok:
                source_quote = item["source"]["quote"]
                if not numeric_unit_pattern(item.get("value"), item.get("unit", "")).search(source_quote):
                    self.issue("error", "DERIVED_INPUT_NOT_IN_QUOTE", f"input {name} value/unit not in its exact source quote", claim_id)
        try:
            computed = self.eval_expression(derivation.get("expression"), inputs, claim_id)
            expected = decimal_value(derivation.get("expected"), "derivation.expected")
            manuscript_number = decimal_value(derivation.get("manuscript_number"), "derivation.manuscript_number")
            tolerance = derivation.get("tolerance", {})
            if not isinstance(tolerance, dict):
                raise ValueError("derivation.tolerance must be an object")
            if not within_tolerance(computed, expected, tolerance):
                self.issue("error", "DERIVED_EXPECTED_MISMATCH", f"computed {computed}, declared expected {expected}", claim_id)
            if not within_tolerance(computed, manuscript_number, tolerance):
                self.issue("error", "DERIVED_MISMATCH", f"computed {computed}, manuscript {manuscript_number}", claim_id)
            result_unit = derivation.get("result_unit")
            manuscript_unit = derivation.get("manuscript_unit")
            if not isinstance(result_unit, str) or not isinstance(manuscript_unit, str):
                raise ValueError("derived units must be strings")
            if result_unit.strip() != manuscript_unit.strip():
                self.issue("error", "DERIVED_UNIT_MISMATCH", f"{result_unit!r} != {manuscript_unit!r}", claim_id)
            if not numeric_unit_pattern(derivation.get("manuscript_number"), manuscript_unit).search(excerpt):
                self.issue("error", "DERIVED_MANUSCRIPT_NUMBER_NOT_FOUND", "derived number/unit not in the audited claim text", claim_id)
        except (ValueError, DecimalException) as exc:
            code = "UNSAFE_EXPRESSION" if "unsafe" in str(exc) or "unknown input" in str(exc) or "syntax" in str(exc) else "DERIVATION_INVALID"
            self.issue("error", code, str(exc), claim_id)

    def verify_causal_language(self, claim: dict[str, Any], claim_id: str, excerpt: str) -> None:
        mode = claim.get("evidence_mode")
        strength = claim.get("strength")
        text = str(claim.get("text", "")) + "\n" + excerpt
        if mode in OBSERVATIONAL_MODES and (strength in {"causal", "mechanistic"} or CAUSAL_RE.search(text)):
            self.issue(
                "warning", "CAUSAL_OVERSTATEMENT",
                "observational/correlational evidence co-occurs with causal wording or causal strength; revise or justify with stronger evidence",
                claim_id,
            )

    def audit_claim(self, claim: Any, index: int) -> None:
        if not isinstance(claim, dict):
            self.issue("error", "CLAIM_SCHEMA", f"claims[{index}] must be an object")
            return
        claim_id = claim.get("id")
        if not isinstance(claim_id, str) or not ID_RE.fullmatch(claim_id):
            claim_id = f"invalid-claim-{index}"
            self.issue("error", "CLAIM_ID_INVALID", "claim id must match [A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", claim_id)
        start_issue = len(self.issues)
        for key in ("text", "strength", "scope", "evidence_mode", "support_rationale"):
            value = claim.get(key)
            if not isinstance(value, (str, dict, list)) or value in ("", [], {}):
                self.issue("error", "CLAIM_REQUIRED_FIELD", f"{key} must be non-empty", claim_id)
        self.verify_alignment(claim, claim_id)
        if claim.get("support_type") not in SUPPORT_TYPES:
            self.issue("error", "SUPPORT_TYPE_INVALID", f"support_type must be one of {sorted(SUPPORT_TYPES)}", claim_id)
        anchor_ok = self.verify_anchor(claim.get("source"), "source", claim_id)
        _, excerpt = self.verify_manuscript(claim, claim_id)
        self.verify_citations(claim, claim_id, excerpt)
        if claim.get("support_type") == "direct" or "numeric_checks" in claim:
            self.verify_direct_numbers(claim, claim_id, anchor_ok, excerpt)
        if claim.get("support_type") == "derived" or "derivation" in claim:
            self.verify_derivation(claim, claim_id, excerpt)
        self.verify_causal_language(claim, claim_id, excerpt)
        new_issues = self.issues[start_issue:]
        errors = sum(item["severity"] == "error" for item in new_issues)
        warnings = sum(item["severity"] == "warning" for item in new_issues)
        self.claim_results.append({
            "claim_id": claim_id,
            "support_type": claim.get("support_type"),
            "strength": claim.get("strength"),
            "scope": claim.get("scope"),
            "status": "fail" if errors else "warning" if warnings else "pass",
            "error_count": errors,
            "warning_count": warnings,
            "semantic_entailment": "not_proven_by_mechanical_audit",
        })

    def audit(self, ledger: dict[str, Any]) -> None:
        claims = ledger.get("claims")
        if not isinstance(claims, list) or not claims:
            raise InputError("ledger.claims must be a non-empty array")
        self.raw_claims = claims
        self.headings = {}
        for match in HEADING_RE.finditer(self.manuscript):
            self.headings.setdefault(match.group(2).strip(), []).append(match.start())
        seen: set[str] = set()
        for index, claim in enumerate(claims):
            if isinstance(claim, dict) and isinstance(claim.get("id"), str):
                if claim["id"] in seen:
                    self.issue("error", "DUPLICATE_CLAIM_ID", f"duplicate id {claim['id']}", claim["id"])
                seen.add(claim["id"])
            self.audit_claim(claim, index)
        self.audit_structure_and_references()
        declared = ledger.get("uncertainties", [])
        if not isinstance(declared, list):
            self.issue("error", "UNCERTAINTY_SCHEMA", "ledger.uncertainties must be a list")
        else:
            for index, item in enumerate(declared):
                if not isinstance(item, dict) or not item.get("description") or item.get("type") not in {"conflict", "gap", "semantic_review", "other"}:
                    self.issue("error", "UNCERTAINTY_ITEM_INVALID", f"uncertainties[{index}] needs type and description")
                else:
                    record = dict(item)
                    record["origin"] = "ledger"
                    self.uncertainties.append(record)

    def audit_structure_and_references(self) -> None:
        sections = self.structure.get("required_sections")
        if not isinstance(sections, list) or not sections:
            self.issue("error", "STRUCTURE_SCHEMA", "structure.required_sections must be a non-empty array")
            return
        self.section_claims = {}
        for index, section in enumerate(sections):
            if not isinstance(section, dict) or not isinstance(section.get("heading"), str) or not section["heading"].strip():
                self.issue("error", "STRUCTURE_SECTION_SCHEMA", f"required_sections[{index}] needs heading")
                continue
            heading = section["heading"].strip()
            minimum = section.get("min_claims", 0)
            if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 0:
                self.issue("error", "STRUCTURE_MIN_CLAIMS", f"section {heading} min_claims must be a non-negative integer")
                continue
            count = len(self.headings.get(heading, []))
            if count != 1:
                self.issue("error", "SECTION_HEADING_COUNT", f"required heading {heading!r} occurs {count} times, expected exactly 1")
                continue
            body = self.section_body(heading)
            actual_ids: list[str] = []
            for claim in self.raw_claims:
                if not isinstance(claim, dict) or not isinstance(claim.get("manuscript"), dict):
                    continue
                claim_id = claim.get("id")
                spec = claim["manuscript"]
                mode = spec.get("match", "claim_id")
                needle = f"[{claim_id}]" if mode == "claim_id" else spec.get("exact_text")
                if isinstance(needle, str) and needle and needle in body:
                    actual_ids.append(str(claim_id))
            claim_count = len(actual_ids)
            self.section_claims[heading] = actual_ids
            if claim_count < minimum:
                self.issue("error", "SECTION_CLAIM_COVERAGE", f"section {heading!r} contains {claim_count} audited claim markers/texts, requires >= {minimum}")
            if not body.strip():
                self.issue("error", "SECTION_EMPTY", f"required section {heading!r} has no content")

        registry = self.structure.get("citations", {})
        if not isinstance(registry, dict):
            self.issue("error", "CITATION_REGISTRY_SCHEMA", "structure.citations must be an object")
            return
        used = set(CITATION_RE.findall(self.manuscript))
        for key in sorted(used - set(registry)):
            self.issue("error", "CITATION_UNREGISTERED", f"manuscript marker [{key}] is absent from structure.citations")
        for key, item in registry.items():
            if not isinstance(key, str) or not ID_RE.fullmatch(key):
                self.issue("error", "CITATION_REGISTRY_KEY", f"citation registry key {key!r} is invalid")
                continue
            if not isinstance(item, dict):
                self.issue("error", "CITATION_METADATA_SCHEMA", f"citation {key} must be an object")
                continue
            for field in self.structure.get("required_reference_fields", ["authors", "year", "title", "container", "doi_or_url"]):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    self.issue("error", "CITATION_METADATA_MISSING", f"citation {key}.{field} must be non-empty")
            status = item.get("verification")
            if status not in {"supplied_metadata", "externally_verified", "unresolved"}:
                self.issue("error", "CITATION_VERIFICATION_STATUS", f"citation {key}.verification is invalid")
            elif status == "unresolved":
                self.issue("warning", "CITATION_UNRESOLVED", f"citation {key} metadata could not be verified; retain uncertainty", key)
            entry = self.reference_entry(key)
            if key in used and entry is None:
                self.issue("error", "REFERENCE_ENTRY_MISSING", f"citation {key} lacks a [key] entry under ## References")
            elif entry is not None:
                self.verify_reference_metadata(key, item, entry)

    def reference_entry(self, key: str) -> str | None:
        """Return one reference block under the actual References heading."""
        starts = self.headings.get("References", [])
        if len(starts) != 1:
            return None
        body = self.section_body("References")
        lines = body.splitlines()
        marker = re.compile(r"\[" + re.escape(key) + r"\]")
        entry_marker = re.compile(r"^\s*\[(?:R|REF)[A-Za-z0-9_.:-]+\]")
        for index, line in enumerate(lines):
            if not entry_marker.search(line) or not marker.search(line):
                continue
            parts = [line.strip()]
            for later in lines[index + 1:]:
                if entry_marker.search(later) or HEADING_RE.match(later):
                    break
                if later.strip():
                    parts.append(later.strip())
            return "\n".join(parts)
        return None

    def verify_reference_metadata(self, key: str, item: dict[str, Any], entry: str) -> None:
        """Check registered metadata against the rendered reference, not just its marker."""
        normalized = " ".join(html.unescape(entry).replace("*", "").replace("`", "").split())
        folded = normalized.casefold()
        for field in self.structure.get("required_reference_fields", ["authors", "year", "title", "container", "doi_or_url"]):
            expected = item.get(field)
            if not isinstance(expected, str) or not expected.strip():
                continue
            value = " ".join(html.unescape(expected).replace("*", "").replace("`", "").split())
            haystack = normalized if field == "doi_or_url" else folded
            needle = value if field == "doi_or_url" else value.casefold()
            if needle not in haystack:
                self.issue(
                    "error", "REFERENCE_METADATA_MISMATCH",
                    f"citation {key} reference entry does not contain registered {field}: {expected!r}", key,
                )


def extra_field_paths(contract: Any, fields: Any, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    if not isinstance(contract, dict) or not isinstance(fields, dict):
        return set()
    extras: set[tuple[str, ...]] = set()
    for key, value in fields.items():
        path = prefix + (key,)
        if key not in contract:
            extras.add(path)
        else:
            extras |= extra_field_paths(contract[key], value, path)
    return extras


def is_missing(value: Any) -> bool:
    return value is MISSING or value is None or value == "" or value == "PENDING"


def fill_contract(contract: Any, fields: Any, path: tuple[str, ...], missing: list[str], errors: list[str]) -> Any:
    if isinstance(contract, dict):
        if not isinstance(fields, dict) and fields is not MISSING:
            errors.append(".".join(path) + " must be an object in result fields")
            fields = MISSING
        output: dict[str, Any] = {}
        for key, value in contract.items():
            next_fields = fields.get(key, MISSING) if isinstance(fields, dict) else MISSING
            output[key] = fill_contract(value, next_fields, path + (key,), missing, errors)
        return output
    if is_missing(fields):
        missing.append(".".join(path))
        return "PENDING"
    return fields


def dotted(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return MISSING
        current = current[part]
    return current


def deduplicate(items: list[Any]) -> list[Any]:
    output: list[Any] = []
    seen: set[str] = set()
    for item in items:
        marker = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        if marker not in seen:
            seen.add(marker)
            output.append(item)
    return output


def render_markdown(audit: dict[str, Any], result: dict[str, Any]) -> str:
    lines = [
        "# 论断—证据审计报告", "",
        f"- case_id：`{audit['case_id']}`",
        f"- 状态：**{audit['status']}**；partial：**{str(audit['partial']).lower()}**",
        "- 范围：精确引文、声明行区间、正文出现、数值/单位、派生表达式与强度词机械检查。",
        "- 完整性：实际 Markdown 章节、逐章节论断覆盖、引用登记与参考文献条目、结构化修改记录。",
        "- 限制：quote 存在不等于原文语义蕴含论断；语义支撑、研究设计和因果资格仍须 Agent/人工判断。", "",
        "## 逐条论断", "",
        "| Claim ID | 类型 | 强度 | 机械审计 | 错误 | 警告 | 语义蕴含 |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for claim in audit["claims"]:
        lines.append(
            f"| `{claim['claim_id']}` | {claim['support_type']} | {claim['strength']} | {claim['status']} | "
            f"{claim['error_count']} | {claim['warning_count']} | 未由脚本证明 |"
        )
    lines.extend(["", "## 问题", ""])
    if audit["issues"]:
        for issue in audit["issues"]:
            claim = f"（{issue['claim_id']}）" if issue.get("claim_id") else ""
            lines.append(f"- **{issue['severity']} / {issue['code']}**{claim}：{issue['message']}")
    else:
        lines.append("- 无机械审计错误或警告。")
    lines.extend(["", "## Uncertainty / 人工复核", ""])
    if audit["uncertainty"]:
        for item in audit["uncertainty"]:
            lines.append(f"- [{item.get('type', 'other')}; {item.get('status', 'open')}] {item.get('description', item)}")
    else:
        lines.append("- 台账未声明冲突/缺口，脚本也未新增审计不确定性；这不证明语义完备。")
    lines.extend(["", "## 章节与引用覆盖", ""])
    for heading, claim_ids in audit["coverage"].get("section_claims", {}).items():
        lines.append(f"- {heading}：" + ("、".join(f"`{item}`" for item in claim_ids) if claim_ids else "无绑定论断（按合同可为 0）"))
    lines.append("- 引用键：" + ("、".join(f"`{item}`" for item in audit["coverage"].get("citation_keys", [])) or "无"))
    lines.extend(["", "## Result contract", ""])
    missing = audit["result_fields"]["missing"]
    lines.append("- 缺项：" + ("、".join(f"`{item}`" for item in missing) if missing else "无"))
    lines.append("- 缺项在 result.json 中保留原键并写为 `PENDING`，不得解释为已核实事实。")
    lines.extend(["", "## 填入后的结果（便于复核）", "", "```json", json.dumps(result, ensure_ascii=False, indent=2), "```", ""])
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    case = load_json(Path(args.case))
    ledger = load_json(Path(args.claims))
    fields = load_json(Path(args.fields))
    structure = load_json(Path(args.structure))
    if not isinstance(case, dict) or not isinstance(ledger, dict) or not isinstance(fields, dict) or not isinstance(structure, dict):
        raise InputError("case, ledger, fields and structure JSON roots must be objects")
    case_id = case.get("case_id", case.get("id"))
    if not isinstance(case_id, str) or not case_id:
        raise InputError("case JSON needs non-empty case_id or id")
    contract = case.get("output_contract")
    if not isinstance(contract, dict):
        raise InputError("case.output_contract must be an object")
    if "_audit" in contract:
        raise InputError("output_contract key _audit is reserved")
    manuscript_path = Path(args.manuscript)
    manuscript = load_text(manuscript_path)
    materials_root = Path(args.materials_root) if args.materials_root else Path(args.claims).resolve().parent
    auditor = Auditor(manuscript, materials_root)
    auditor.structure = structure
    auditor.audit(ledger)

    missing: list[str] = []
    field_errors: list[str] = []
    contract_without_id = {key: value for key, value in contract.items() if key != "case_id"}
    result_body = fill_contract(contract_without_id, fields, (), missing, field_errors)
    for message in field_errors:
        auditor.issue("error", "RESULT_FIELD_TYPE", message)
    for path in missing:
        auditor.issue("error", "RESULT_FIELD_MISSING", f"result field {path} is missing; wrote PENDING")

    extras = sorted(".".join(path) for path in extra_field_paths(contract_without_id, fields))
    for artifact_field in args.artifact_field:
        value = dotted(fields, artifact_field)
        if is_missing(value) or not isinstance(value, str):
            auditor.issue("error", "ARTIFACT_PATH_MISSING", f"artifact field {artifact_field} has no real path")
            continue
        path = Path(value)
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            auditor.issue("error", "ARTIFACT_NOT_FOUND", f"artifact field {artifact_field} does not resolve to a file: {path}")

    for required_field in ("sources", "change_records"):
        if required_field not in result_body:
            value = fields.get(required_field, MISSING)
            if is_missing(value):
                missing.append(required_field)
                auditor.issue("error", "RESULT_FIELD_MISSING", f"required runtime field {required_field} is missing; wrote PENDING")
                result_body[required_field] = "PENDING"
            else:
                result_body[required_field] = value
    auditor.verify_change_records(result_body.get("change_records"), {claim.get("id") for claim in auditor.raw_claims if isinstance(claim, dict)})
    if "uncertainty" not in result_body:
        result_body["uncertainty"] = fields.get("uncertainty", [])

    result: dict[str, Any] = {"case_id": case_id, **result_body}
    if isinstance(result.get("uncertainty"), list):
        result["uncertainty"] = deduplicate(result["uncertainty"] + auditor.uncertainties)
    elif auditor.uncertainties:
        result["uncertainty"] = [result["uncertainty"]] + auditor.uncertainties

    errors = sum(issue["severity"] == "error" for issue in auditor.issues)
    warnings = sum(issue["severity"] == "warning" for issue in auditor.issues)
    partial = errors > 0 or bool(missing) or any(issue["code"] in {"CAUSAL_OVERSTATEMENT", "CITATION_UNRESOLVED"} for issue in auditor.issues)
    status = "fail" if errors else "partial" if partial else "pass_with_warnings" if warnings else "pass"
    result["status"] = "partial" if partial else "complete"
    result["partial"] = partial
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_json_path = out_dir / "audit.json"
    audit_md_path = out_dir / "audit.md"
    result_path = out_dir / "result.json"
    summary = {
        "claims_total": len(auditor.claim_results),
        "claims_passed": sum(claim["status"] == "pass" for claim in auditor.claim_results),
        "errors": errors,
        "warnings": warnings,
        "missing_result_fields": len(missing),
        "required_sections": len(auditor.structure.get("required_sections", [])) if isinstance(auditor.structure.get("required_sections"), list) else 0,
        "registered_citations": len(auditor.structure.get("citations", {})) if isinstance(auditor.structure.get("citations"), dict) else 0,
        "change_records": len(result_body.get("change_records", [])) if isinstance(result_body.get("change_records"), list) else 0,
    }
    result["_audit"] = {
        "status": status,
        "partial": partial,
        "audit_json": str(audit_json_path),
        "audit_markdown": str(audit_md_path),
        "summary": summary,
        "uncertainty": auditor.uncertainties,
        "semantic_entailment": "not_proven_by_mechanical_audit",
    }
    audit = {
        "schema_version": "1.0",
        "case_id": case_id,
        "status": status,
        "partial": partial,
        "strict": bool(args.strict),
        "summary": summary,
        "claims": auditor.claim_results,
        "coverage": {
            "section_claims": auditor.section_claims,
            "citation_keys": sorted(auditor.structure.get("citations", {}), key=str) if isinstance(auditor.structure.get("citations"), dict) else [],
            "semantic_review": "required per claim; not replaced by mechanical checks",
        },
        "issues": auditor.issues,
        "uncertainty": auditor.uncertainties,
        "result_fields": {"missing": missing, "extra_not_inserted": extras},
        "inputs": {
            "case": str(Path(args.case)),
            "claims": str(Path(args.claims)),
            "structure": str(Path(args.structure)),
            "manuscript": str(manuscript_path),
            "fields": str(Path(args.fields)),
            "materials_root": str(materials_root),
        },
        "limitations": [
            "Exact quote and line matching do not prove semantic entailment.",
            "Numeric agreement and safe recomputation do not validate study design or dimensional correctness.",
            "Causal wording detection is a conservative lexical heuristic, not a causal inference test.",
            "Section coverage counts actual claim markers/texts, not semantic completeness.",
            "Reference metadata text matching does not verify publication authenticity or replace author-format conversion.",
        ],
    }
    for path, content in (
        (audit_json_path, json.dumps(audit, ensure_ascii=False, indent=2) + "\n"),
        (result_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n"),
        (audit_md_path, render_markdown(audit, result)),
    ):
        path.write_text(content, encoding="utf-8")
    print(json.dumps({"status": status, "partial": partial, **summary, "out_dir": str(out_dir)}, ensure_ascii=False))
    return 2 if args.strict and partial else 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--case", required=True, help="case JSON containing case_id/id and output_contract")
    result.add_argument("--claims", required=True, help="Agent-authored claim ledger JSON")
    result.add_argument("--structure", required=True, help="required sections and citation registry JSON")
    result.add_argument("--manuscript", required=True, help="actual editable UTF-8 manuscript")
    result.add_argument("--fields", required=True, help="real result values keyed like output_contract")
    result.add_argument("--materials-root", help="root for relative source paths; default: ledger directory")
    result.add_argument("--out-dir", required=True, help="directory for audit.md, audit.json and result.json")
    result.add_argument("--artifact-field", action="append", default=[], help="dot-path to a result field that must be an existing file; repeatable")
    result.add_argument("--strict", action="store_true", help="exit 2 after writing outputs if audit errors or missing fields exist")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        return run(args)
    except InputError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"OUTPUT/OS ERROR: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
