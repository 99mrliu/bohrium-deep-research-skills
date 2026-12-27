#!/usr/bin/env python3
"""Audit a translation JSON array against an immutable layout ledger.

The ledger, never the translation sheet, drives derived deliverables. Structural
or provenance tampering is invalid. Missing coverage, glossary violations, and
unresolved anchor differences are partial. The auditor never edits translations.
Legacy JSON Lines sheets remain readable for migration, but are never generated.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from text_fidelity import (
    canonical_citation,
    canonical_number,
    canonical_unit,
    inline_formula_tokens,
    normalized_formula_body,
    sentence_alignment_pairs,
    sentence_records,
    split_sentences,
)

SCHEMA_VERSION = "2.1"
REQUIRED_FIELDS = [
    "unit_id", "page", "bbox", "column", "kind", "source", "source_sha256",
    "translation", "status", "locator", "rationale", "notes",
]
PROVENANCE_FIELDS = ["page", "bbox", "column", "kind", "source", "source_sha256", "source_sentences", "locator"]
VALID_STATUSES = {"translated", "untranslated", "needs_review"}
GLOSSARY_COLUMNS = ["source", "target", "case_sensitive", "forbidden_variants", "note"]
CITATION_RE = re.compile(r"\[\d+(?:\s*(?:,|–|-)\s*\d+)*\]")
NUMBER_CORE = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
NUMBER_RE = re.compile(rf"(?<![A-Za-z0-9_]){NUMBER_CORE}")
EQUATION_LABEL_RE = re.compile(r"\(\d+(?:\.\d+)*\)")
DOI_RE = re.compile(r"(?<![A-Za-z0-9])10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
URL_RE = re.compile(r"\b(?:https?|ftp)://[^\s<>\"'\[\]{}]+|\bwww\.[^\s<>\"'\[\]{}]+", re.IGNORECASE)
TRAILING_URL_PUNCTUATION = ".,;:!?，。；：！？"
TRAILING_DOI_PUNCTUATION = ".,;:!?，。；：！？"
UNIT_ATOM = (
    r"(?:µmol|μmol|mmol|mol|µg|μg|mg|kg|km|cm|mm|nm|µm|μm|um|Å|"
    r"µL|μL|mL|kDa|kHz|MHz|GHz|kPa|MPa|GPa|keV|MeV|GeV|eV|kW|"
    r"mV|mA|mM|µM|μM|nM|pM|fM|ppm|ppb|rpm|dpi|bp|kb|Da|Hz|Pa|"
    r"dB|Bq|Gy|kJ|kcal|cal|mT|min|ms|°C|℃|K|J|V|A|W|N|T|L|g|s|h|m|M|"
    r"U|IU|S|mS|µS|μS|Ω|kΩ|MΩ|Torr|bar|mbar|atm|psi|%|‰)"
)
UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9_.])(?P<number>{NUMBER_CORE})\s*(?P<unit>{UNIT_ATOM}"
    rf"(?:(?:\s*(?:/|·|\*)\s*|\s+){UNIT_ATOM}){{0,2}})(?![A-Za-z])"
)
RANGE_RE = re.compile(
    rf"(?P<left>{NUMBER_CORE})\s*(?P<separator>–|—|-|to|至)\s*(?P<right>{NUMBER_CORE})",
    re.IGNORECASE,
)
RELATION_RE = re.compile(rf"(?P<operator><=|>=|<|>|≠|≤|≥|±)\s*(?P<number>{NUMBER_CORE})")
FORMULA_TRAILING_LABEL_RE = re.compile(r"\s*\(\d+(?:\.\d+)*\)\s*$")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_sheet(path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Read the v2 JSON array, retaining the old line-oriented fallback.

    The internal ``line`` location is a one-based array index for the current
    format and a physical line number for the legacy migration fallback.
    """
    text = path.read_text(encoding="utf-8")
    records: List[Dict[str, Any]] = []
    parse_errors: List[Dict[str, Any]] = []
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = None
    else:
        if isinstance(value, list):
            for index, entry in enumerate(value, start=1):
                if not isinstance(entry, dict):
                    parse_errors.append({"line": index, "error": "ValueError: JSON array entry is not an object"})
                else:
                    records.append({"line": index, "value": entry})
            return records, parse_errors
        if not isinstance(value, dict):
            raise ValueError("Translation sheet must be a standard JSON array")

    for line_number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
            if not isinstance(entry, dict):
                raise ValueError("Legacy JSON Lines row is not an object")
            records.append({"line": line_number, "value": entry})
        except Exception as exc:
            parse_errors.append({"line": line_number, "error": f"{type(exc).__name__}: {exc}"})
    return records, parse_errors


def pattern_tokens(pattern: re.Pattern[str], text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    matches = list(pattern.finditer(text))
    tokens = [match.group(0) for match in matches]
    return Counter(tokens), tokens, [match.span() for match in matches]


def trim_unmatched_closing_parenthesis(token: str) -> str:
    while token.endswith(")") and token.count(")") > token.count("("):
        token = token[:-1]
    return token


def url_tokens(text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    tokens: List[str] = []
    spans: List[Tuple[int, int]] = []
    for match in URL_RE.finditer(text):
        token = match.group(0).rstrip(TRAILING_URL_PUNCTUATION)
        token = trim_unmatched_closing_parenthesis(token)
        if token:
            tokens.append(token)
            spans.append((match.start(), match.start() + len(token)))
    return Counter(tokens), tokens, spans


def doi_tokens(text: str, url_spans: Sequence[Tuple[int, int]]) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    tokens: List[str] = []
    spans: List[Tuple[int, int]] = []
    for match in DOI_RE.finditer(text):
        raw = match.group(0)
        token = trim_unmatched_closing_parenthesis(raw.rstrip(TRAILING_DOI_PUNCTUATION))
        span = (match.start(), match.start() + len(token))
        # A DOI inside a URL is represented by the URL check, not counted twice.
        if any(start >= url_start and end <= url_end for url_start, url_end in url_spans):
            continue
        if token:
            tokens.append(token)
            spans.append(span)
    normalized = [token.casefold() for token in tokens]
    return Counter(normalized), tokens, spans


def unit_tokens(text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    matches = list(UNIT_RE.finditer(text))
    tokens = [
        canonical_number(match.group("number")) + canonical_unit(match.group("unit"))
        for match in matches
    ]
    return Counter(tokens), tokens, [match.span() for match in matches]


def standalone_number_tokens(text: str, excluded_spans: Iterable[Tuple[int, int]]) -> Tuple[Counter[str], List[str]]:
    excluded = list(excluded_spans)
    tokens = []
    for match in NUMBER_RE.finditer(text):
        start, end = match.span()
        if any(start >= left and end <= right for left, right in excluded):
            continue
        tokens.append(canonical_number(match.group(0)))
    return Counter(tokens), tokens


def range_tokens(text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    tokens: List[str] = []
    spans: List[Tuple[int, int]] = []
    for match in RANGE_RE.finditer(text):
        separator = "-" if match.group("separator").casefold() in {"to", "至"} else "-"
        tokens.append(
            f"{canonical_number(match.group('left'))}{separator}{canonical_number(match.group('right'))}"
        )
        spans.append(match.span())
    return Counter(tokens), tokens, spans


def relation_tokens(text: str) -> Tuple[Counter[str], List[str], List[Tuple[int, int]]]:
    tokens: List[str] = []
    spans: List[Tuple[int, int]] = []
    operator_map = {"≤": "<=", "≥": ">=", "≠": "!="}
    for match in RELATION_RE.finditer(text):
        operator = operator_map.get(match.group("operator"), match.group("operator"))
        tokens.append(f"{operator}{canonical_number(match.group('number'))}")
        spans.append(match.span())
    return Counter(tokens), tokens, spans


def anchor_issue(
    unit: Dict[str, Any], code: str, category: str, expected: Any, actual: Any,
    source_tokens: Any, translation_tokens: Any,
) -> Dict[str, Any]:
    action = "Inspect the cited unit against the source and manually correct the translation; never auto-replace anchors."
    return {
        "code": code,
        "category": category,
        "severity": "error",
        "resolved": False,
        "unit_id": unit["unit_id"],
        "expected": expected,
        "actual": actual,
        "evidence": {
            "page": unit["page"],
            "bbox": unit["bbox"],
            "kind": unit["kind"],
            "source_matches": source_tokens,
            "translation_matches": translation_tokens,
        },
        "manual_action": action,
        "action": action,
    }


def preservation_checks(unit: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return independent, blocking anchor differences without auto-correction.

    Numbers inside citations, equation labels, DOI/URLs, unit quantities,
    ranges, relations, and inline formulas are excluded from the generic
    number category. Formula units use formula-body + equation-label checks
    instead of repeating every token category.
    """
    source = unit["source"]
    translation = unit["translation"]
    checks: List[Dict[str, Any]] = []

    expected_labels, source_labels, _ = pattern_tokens(EQUATION_LABEL_RE, source)
    actual_labels, translation_labels, _ = pattern_tokens(EQUATION_LABEL_RE, translation)
    expected_labels = Counter(re.sub(r"\s+", "", token) for token in expected_labels.elements())
    actual_labels = Counter(re.sub(r"\s+", "", token) for token in actual_labels.elements())
    if expected_labels != actual_labels:
        checks.append(anchor_issue(
            unit, "EQUATION_LABEL_MISMATCH", "equation_label", dict(expected_labels), dict(actual_labels),
            source_labels, translation_labels,
        ))

    if unit["kind"] == "formula":
        expected_body = normalized_formula_body(source)
        actual_body = normalized_formula_body(translation)
        if expected_body != actual_body:
            checks.append(anchor_issue(
                unit, "FORMULA_BODY_MISMATCH", "formula_body", expected_body, actual_body,
                source, translation,
            ))
        return checks

    expected_citations, source_citations, source_citation_spans = pattern_tokens(CITATION_RE, source)
    actual_citations, translation_citations, _ = pattern_tokens(CITATION_RE, translation)
    expected_citations = Counter(canonical_citation(token) for token in expected_citations.elements())
    actual_citations = Counter(canonical_citation(token) for token in actual_citations.elements())
    if expected_citations != actual_citations:
        checks.append(anchor_issue(
            unit, "CITATION_MARKER_MISMATCH", "citation", dict(expected_citations), dict(actual_citations),
            source_citations, translation_citations,
        ))

    expected_urls, source_urls, source_url_spans = url_tokens(source)
    actual_urls, translation_urls, _ = url_tokens(translation)
    if expected_urls != actual_urls:
        checks.append(anchor_issue(
            unit, "URL_MISMATCH", "url", dict(expected_urls), dict(actual_urls), source_urls, translation_urls,
        ))

    expected_dois, source_dois, source_doi_spans = doi_tokens(source, source_url_spans)
    actual_dois, translation_dois, _ = doi_tokens(translation, url_tokens(translation)[2])
    if expected_dois != actual_dois:
        checks.append(anchor_issue(
            unit, "DOI_MISMATCH", "doi", dict(expected_dois), dict(actual_dois), source_dois, translation_dois,
        ))

    expected_inline, source_inline, source_inline_spans = inline_formula_tokens(source)
    actual_inline, translation_inline, actual_inline_spans = inline_formula_tokens(translation)
    if expected_inline != actual_inline:
        checks.append(anchor_issue(
            unit, "INLINE_FORMULA_MISMATCH", "inline_formula",
            dict(expected_inline), dict(actual_inline), source_inline, translation_inline,
        ))

    expected_ranges, source_ranges, source_range_spans = range_tokens(source)
    actual_ranges, translation_ranges, actual_range_spans = range_tokens(translation)
    if expected_ranges != actual_ranges:
        checks.append(anchor_issue(
            unit, "NUMERIC_RANGE_MISMATCH", "numeric_range",
            dict(expected_ranges), dict(actual_ranges), source_ranges, translation_ranges,
        ))

    expected_relations, source_relations, source_relation_spans = relation_tokens(source)
    actual_relations, translation_relations, actual_relation_spans = relation_tokens(translation)
    if expected_relations != actual_relations:
        checks.append(anchor_issue(
            unit, "NUMERIC_RELATION_MISMATCH", "numeric_relation",
            dict(expected_relations), dict(actual_relations), source_relations, translation_relations,
        ))

    expected_units, source_units, source_unit_spans = unit_tokens(source)
    actual_units, translation_units, _ = unit_tokens(translation)
    if expected_units != actual_units:
        checks.append(anchor_issue(
            unit, "NUMERIC_UNIT_MISMATCH", "numeric_unit", dict(expected_units), dict(actual_units),
            source_units, translation_units,
        ))

    _, _, source_label_spans = pattern_tokens(EQUATION_LABEL_RE, source)
    excluded = [
        *source_citation_spans, *source_label_spans, *source_url_spans,
        *source_doi_spans, *source_unit_spans, *source_inline_spans,
        *source_range_spans, *source_relation_spans,
    ]
    expected_numbers, source_numbers = standalone_number_tokens(source, excluded)
    # Use equivalent actual exclusions so adding a citation/URL/unit does not
    # also create a second generic-number complaint for the same characters.
    _, _, actual_citation_spans = pattern_tokens(CITATION_RE, translation)
    _, _, actual_label_spans = pattern_tokens(EQUATION_LABEL_RE, translation)
    _, _, actual_url_spans = url_tokens(translation)
    _, _, actual_doi_spans = doi_tokens(translation, actual_url_spans)
    _, _, actual_unit_spans = unit_tokens(translation)
    _, _, actual_inline_spans = inline_formula_tokens(translation)
    _, _, actual_range_spans = range_tokens(translation)
    _, _, actual_relation_spans = relation_tokens(translation)
    actual_numbers, translation_numbers = standalone_number_tokens(translation, [
        *actual_citation_spans, *actual_label_spans, *actual_url_spans,
        *actual_doi_spans, *actual_unit_spans, *actual_inline_spans,
        *actual_range_spans, *actual_relation_spans,
    ])
    if expected_numbers != actual_numbers:
        checks.append(anchor_issue(
            unit, "NUMERIC_TOKEN_MISMATCH", "number", dict(expected_numbers), dict(actual_numbers),
            source_numbers, translation_numbers,
        ))
    return checks


def parse_case_sensitive(value: str, line: int) -> bool:
    normalized = value.strip().casefold()
    if not normalized:
        return False
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"Glossary line {line}: case_sensitive must be true/false, yes/no, 1/0, or empty")


def literal_matches(text: str, needle: str, case_sensitive: bool) -> List[str]:
    """Literal term matching with ASCII-token boundaries when applicable."""
    left = r"(?<![A-Za-z0-9_])" if needle[:1].isascii() and needle[:1].isalnum() else ""
    right = r"(?![A-Za-z0-9_])" if needle[-1:].isascii() and needle[-1:].isalnum() else ""
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(left + re.escape(needle) + right, flags)
    return [match.group(0) for match in pattern.finditer(text)]


def load_glossary(path: Path) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("Glossary header is missing or contains duplicate columns")
        if set(reader.fieldnames) != set(GLOSSARY_COLUMNS):
            raise ValueError(f"Glossary columns must be exactly: {','.join(GLOSSARY_COLUMNS)}")
        entries: List[Dict[str, Any]] = []
        seen = set()
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Glossary line {line}: wrong number of CSV fields")
            source = row["source"].strip()
            target = row["target"].strip()
            if not source or not target:
                raise ValueError(f"Glossary line {line}: source and target must be non-empty")
            case_sensitive = parse_case_sensitive(row["case_sensitive"], line)
            variants = [item.strip() for item in row["forbidden_variants"].split("|") if item.strip()]
            if len(set(variants)) != len(variants):
                raise ValueError(f"Glossary line {line}: duplicate forbidden variants")
            if any(literal_matches(target, variant, case_sensitive) for variant in variants):
                raise ValueError(f"Glossary line {line}: a forbidden variant occurs inside the locked target")
            key = (source if case_sensitive else source.casefold(), case_sensitive)
            if key in seen:
                raise ValueError(f"Glossary line {line}: duplicate source term for the same case policy")
            seen.add(key)
            entries.append({
                "line": line, "source": source, "target": target,
                "case_sensitive": case_sensitive, "forbidden_variants": variants,
                "note": row["note"].strip(),
            })
    if not entries:
        raise ValueError("Glossary must contain at least one actual terminology rule")
    return entries


def glossary_audit(
    units: List[Dict[str, Any]], usable: Dict[str, Dict[str, Any]], entries: List[Dict[str, Any]] | None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    checks: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    unit_evidence: List[Dict[str, Any]] = []
    if entries is None:
        return checks, errors, unit_evidence
    for unit in units:
        unit_id = unit["unit_id"]
        entry = usable.get(unit_id)
        if entry is None or not entry["translation"].strip():
            unit_evidence.append({
                "unit_id": unit_id, "kind": unit["kind"], "status": "not_checked",
                "reason": "No structurally usable non-empty translation; coverage handles this unit.",
                "checks": [],
            })
            continue
        translation = entry["translation"]
        current_checks = []
        for term in entries:
            source_matches = literal_matches(unit["source"], term["source"], term["case_sensitive"])
            target_matches = literal_matches(translation, term["target"], term["case_sensitive"])
            forbidden_matches: Dict[str, List[str]] = {}
            for variant in term["forbidden_variants"]:
                found = literal_matches(translation, variant, term["case_sensitive"])
                if found:
                    forbidden_matches[variant] = found
            if not source_matches and not forbidden_matches:
                continue
            codes = []
            if source_matches and not target_matches:
                codes.append("LOCKED_TARGET_MISSING")
            if forbidden_matches:
                codes.append(
                    "FORBIDDEN_VARIANT_PRESENT" if source_matches
                    else "FORBIDDEN_VARIANT_PRESENT_WITHOUT_SOURCE"
                )
            action = (
                "Apply the glossary manually: when the source term is present include the locked target; "
                "always remove every forbidden variant."
            )
            check = {
                "unit_id": unit_id,
                "kind": unit["kind"],
                "glossary_line": term["line"],
                "source": term["source"],
                "target": term["target"],
                "case_sensitive": term["case_sensitive"],
                "forbidden_variants": term["forbidden_variants"],
                "note": term["note"],
                "passed": not codes,
                "codes": codes,
                "source_term_present": bool(source_matches),
                "expected": {"locked_target": term["target"], "forbidden_variants_absent": term["forbidden_variants"]},
                "actual": {
                    "locked_target_found": bool(target_matches),
                    "forbidden_variants_found": forbidden_matches,
                    "source_occurrence_count": len(source_matches),
                    "target_occurrence_count": len(target_matches),
                },
                "evidence": {
                    "page": unit["page"], "bbox": unit["bbox"],
                    "source_matches": source_matches, "target_matches": target_matches,
                    "forbidden_matches": forbidden_matches,
                },
                "manual_action": action,
            }
            checks.append(check)
            current_checks.append(check)
            if codes:
                errors.append(copy.deepcopy(check))
        unit_evidence.append({
            "unit_id": unit_id, "kind": unit["kind"],
            "status": "pass" if all(check["passed"] for check in current_checks) else "fail",
            "checks": current_checks,
        })
    return checks, errors, unit_evidence


def source_sentence_records(unit: Dict[str, Any]) -> List[Dict[str, str]]:
    raw = unit.get("source_sentences")
    if isinstance(raw, list) and raw and all(
        isinstance(item, dict) and isinstance(item.get("sentence_id"), str)
        and isinstance(item.get("text"), str) for item in raw
    ):
        return copy.deepcopy(raw)
    return sentence_records(unit["source"], unit["unit_id"])


def sentence_alignment_audit(
    units: List[Dict[str, Any]], usable: Dict[str, Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate explicit source-to-target sentence coverage for every unit."""
    errors: List[Dict[str, Any]] = []
    details: List[Dict[str, Any]] = []
    for unit in units:
        unit_id = unit["unit_id"]
        entry = usable.get(unit_id)
        if entry is None or not entry["translation"].strip():
            details.append({
                "unit_id": unit_id, "status": "not_checked",
                "reason": "No structurally usable non-empty translation; coverage handles this unit.",
            })
            continue
        source_sentences = source_sentence_records(unit)
        target_sentences = split_sentences(entry["translation"].strip())
        expected_source_ids = [item["sentence_id"] for item in source_sentences]
        alignment = entry.get("sentence_alignment")
        inferred = False
        if alignment in (None, []):
            if len(source_sentences) == 1 and len(target_sentences) == 1:
                alignment = [{
                    "source_sentence_ids": expected_source_ids,
                    "target_sentence_indexes": [1],
                }]
                inferred = True
            else:
                errors.append({
                    "code": "SENTENCE_ALIGNMENT_MISSING", "unit_id": unit_id,
                    "source_sentence_ids": expected_source_ids,
                    "target_sentence_count": len(target_sentences),
                    "manual_action": "Provide sentence_alignment mapping every source sentence to target sentence indexes.",
                })
                details.append({
                    "unit_id": unit_id, "status": "fail", "source_sentences": source_sentences,
                    "target_sentences": target_sentences, "pairs": [], "inferred": False,
                })
                continue
        if not isinstance(alignment, list):
            errors.append({
                "code": "SENTENCE_ALIGNMENT_INVALID", "unit_id": unit_id,
                "manual_action": "sentence_alignment must be a JSON array of mapping objects.",
            })
            details.append({
                "unit_id": unit_id, "status": "fail", "source_sentences": source_sentences,
                "target_sentences": target_sentences, "pairs": [], "inferred": False,
            })
            continue

        source_ids: List[str] = []
        target_indexes: List[int] = []
        malformed = False
        for mapping in alignment:
            if not isinstance(mapping, dict):
                malformed = True
                continue
            mapped_sources = mapping.get("source_sentence_ids")
            mapped_targets = mapping.get("target_sentence_indexes")
            if not isinstance(mapped_sources, list) or not mapped_sources or not all(
                isinstance(item, str) and item for item in mapped_sources
            ):
                malformed = True
                continue
            if not isinstance(mapped_targets, list) or not mapped_targets or not all(
                isinstance(item, int) and not isinstance(item, bool) and item >= 1 for item in mapped_targets
            ):
                malformed = True
                continue
            source_ids.extend(mapped_sources)
            target_indexes.extend(mapped_targets)
        if malformed:
            errors.append({
                "code": "SENTENCE_ALIGNMENT_INVALID", "unit_id": unit_id,
                "manual_action": "Each mapping needs non-empty source_sentence_ids and positive target_sentence_indexes.",
            })

        missing_sources = [item for item in expected_source_ids if item not in source_ids]
        unknown_sources = [item for item in source_ids if item not in expected_source_ids]
        duplicate_sources = sorted({item for item in source_ids if source_ids.count(item) > 1})
        if missing_sources:
            errors.append({
                "code": "SOURCE_SENTENCE_NOT_MAPPED", "unit_id": unit_id,
                "sentence_ids": missing_sources,
                "manual_action": "Map every source sentence explicitly; do not silently omit sentence content.",
            })
        if unknown_sources:
            errors.append({"code": "SOURCE_SENTENCE_UNKNOWN", "unit_id": unit_id, "sentence_ids": unknown_sources})
        if duplicate_sources:
            errors.append({"code": "SOURCE_SENTENCE_DUPLICATE", "unit_id": unit_id, "sentence_ids": duplicate_sources})
        if source_ids != expected_source_ids and not missing_sources and not unknown_sources and not duplicate_sources:
            errors.append({"code": "SOURCE_SENTENCE_ORDER_MISMATCH", "unit_id": unit_id})

        expected_targets = list(range(1, len(target_sentences) + 1))
        missing_targets = [item for item in expected_targets if item not in target_indexes]
        unknown_targets = [item for item in target_indexes if item not in expected_targets]
        duplicate_targets = sorted({item for item in target_indexes if target_indexes.count(item) > 1})
        if missing_targets:
            errors.append({
                "code": "TARGET_SENTENCE_NOT_MAPPED", "unit_id": unit_id,
                "sentence_indexes": missing_targets,
                "manual_action": "Map every target sentence explicitly so no translated sentence is orphaned.",
            })
        if unknown_targets:
            errors.append({"code": "TARGET_SENTENCE_UNKNOWN", "unit_id": unit_id, "sentence_indexes": unknown_targets})
        if duplicate_targets:
            errors.append({"code": "TARGET_SENTENCE_DUPLICATE", "unit_id": unit_id, "sentence_indexes": duplicate_targets})
        if target_indexes != expected_targets and not missing_targets and not unknown_targets and not duplicate_targets:
            errors.append({"code": "TARGET_SENTENCE_ORDER_MISMATCH", "unit_id": unit_id})

        unit_errors = [item for item in errors if item["unit_id"] == unit_id]
        pairs = sentence_alignment_pairs(source_sentences, target_sentences, alignment) if not unit_errors else []
        details.append({
            "unit_id": unit_id,
            "status": "fail" if unit_errors else "pass",
            "source_sentences": source_sentences,
            "target_sentences": target_sentences,
            "alignment": alignment,
            "pairs": pairs,
            "inferred": inferred,
            "errors": unit_errors,
        })
    return errors, details


def aligned_markdown(ledger: Dict[str, Any], details: List[Dict[str, Any]]) -> str:
    by_id = {item["unit_id"]: item for item in details}
    lines = [
        "# 句段级双语对照 / Sentence-aligned bilingual view", "",
        "> 完全由同一 ledger、sheet 和显式 sentence_alignment 派生；不是另一份手工译文。",
        f"> Source input: `{ledger.get('source_file', '')}`", "",
    ]
    for unit in ledger["units"]:
        detail = by_id.get(unit["unit_id"], {"status": "not_checked", "pairs": []})
        lines.extend([
            f"## `{unit['unit_id']}`", "",
            f"page={unit['page']} · column={unit['column']} · kind={unit['kind']} · alignment_status={detail.get('status')}", "",
        ])
        pairs = detail.get("pairs", [])
        if not pairs:
            lines.extend(["[无可用句段映射；参见 coverage_report.json 的 sentence_alignment_errors]", ""])
            continue
        lines.extend(["| 源句 ID | 源句 | 目标句序号 | 译文 |", "|---|---|---:|---|"])
        for pair in pairs:
            source = pair["source"].replace("|", "\\|")
            translation = pair["translation"].replace("|", "\\|")
            indexes = ",".join(str(item) for item in pair["target_sentence_indexes"])
            lines.append(f"| `{pair['source_sentence_id']}` | {source} | {indexes} | {translation} |")
        lines.append("")
    return "\n".join(lines)


def placeholder(unit: Dict[str, Any], reason: str) -> str:
    return f"[未译/未采用 | {reason} | {unit['unit_id']} | page={unit['page']} bbox={json.dumps(unit['bbox'], ensure_ascii=False)}]"


def markdown_outputs(
    ledger: Dict[str, Any], usable: Dict[str, Dict[str, Any]], missing_ids: List[str],
) -> Tuple[str, str, str]:
    bilingual = [
        "# 双语来源台账 / Bilingual layout ledger", "",
        "> 本文件由未改写的 layout_units.json 派生；坐标、栏与源文 SHA-256 是证据锚点。",
        f"> Source input: `{ledger.get('source_file', '')}`", "",
    ]
    chinese = [
        "# 中文逐单元译文", "",
        "> 缺译、无效或被拒绝的记录保留显式占位，不用摘要补齐。",
        f"> Source input: `{ledger.get('source_file', '')}`", "",
    ]
    clean_parts: List[str] = []
    for unit in ledger["units"]:
        unit_id = unit["unit_id"]
        entry = usable.get(unit_id)
        if entry is None:
            reason = "sheet missing" if unit_id in missing_ids else "record invalid"
            translation = placeholder(unit, reason)
            rationale = "[未提供]"
            notes: Any = []
            status = "untranslated"
        else:
            translation = entry["translation"].strip() or placeholder(unit, "translation empty")
            rationale = entry["rationale"].strip() or "[未提供译法依据]"
            notes = entry["notes"]
            status = entry["status"]
        metadata = (
            f"page={unit['page']} · column={unit['column']} · kind={unit['kind']} · "
            f"bbox={json.dumps(unit['bbox'], ensure_ascii=False)} · status={status}"
        )
        bilingual.extend([
            f"## `{unit_id}`", "", metadata, "",
            f"source_sha256: `{unit['source_sha256']}`", "", "### Source", "", unit["source"], "",
            "### 中文", "", translation, "", f"**译法依据：** {rationale}", "",
            f"**备注：** {json.dumps(notes, ensure_ascii=False)}", "",
            f"**坐标定位：** `{json.dumps(unit['locator'], ensure_ascii=False)}`", "",
        ])
        chinese.extend([
            f"## `{unit_id}`", "", metadata, "", translation, "", f"**译法依据：** {rationale}", "",
        ])
        # Clean output deliberately has no title, per-unit headings, rationale,
        # hashes, or coordinates for valid rows. Only missing/invalid locations
        # carry an explicit locator placeholder.
        clean_parts.append(translation)
    return "\n".join(bilingual), "\n".join(chinese), "\n\n".join(clean_parts) + "\n"


def audit(
    ledger_path: Path, sheet_path: Path, outdir: Path, glossary_path: Path | None = None,
) -> Tuple[Dict[str, Any], int]:
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if not isinstance(ledger.get("units"), list):
        raise ValueError("layout_units.json has no units array")
    units = ledger["units"]
    expected_ids = [u.get("unit_id") for u in units]
    expected_set = set(expected_ids)
    ledger_by_id = {u["unit_id"]: u for u in units if isinstance(u, dict) and "unit_id" in u}
    records, parse_errors = read_sheet(sheet_path)
    glossary_entries = load_glossary(glossary_path) if glossary_path is not None else None

    ledger_errors: List[Dict[str, Any]] = []
    ledger_id_counts = Counter(expected_ids)
    for unit_id, count in sorted(ledger_id_counts.items()):
        if count != 1:
            ledger_errors.append({"code": "LEDGER_DUPLICATE_UNIT_ID", "unit_id": unit_id, "count": count})
    for unit in units:
        missing = [field for field in REQUIRED_FIELDS if field not in unit]
        if missing:
            ledger_errors.append({"code": "LEDGER_MISSING_FIELDS", "unit_id": unit.get("unit_id"), "fields": missing})
            continue
        if source_sha256(unit["source"]) != unit["source_sha256"]:
            ledger_errors.append({"code": "LEDGER_SOURCE_HASH_MISMATCH", "unit_id": unit["unit_id"]})
        if "source_sentences" in unit:
            sentence_rows = unit["source_sentences"]
            sentence_ids = [
                item.get("sentence_id") for item in sentence_rows
                if isinstance(item, dict)
            ] if isinstance(sentence_rows, list) else []
            reconstructed = " ".join(
                item.get("text", "") for item in sentence_rows if isinstance(item, dict)
            ) if isinstance(sentence_rows, list) else ""
            if (
                not isinstance(sentence_rows, list) or not sentence_rows
                or any(not isinstance(item, dict) or not isinstance(item.get("text"), str) for item in sentence_rows)
                or len(sentence_ids) != len(set(sentence_ids))
                or " ".join(reconstructed.split()) != " ".join(unit["source"].split())
            ):
                ledger_errors.append({"code": "LEDGER_SOURCE_SENTENCES_MISMATCH", "unit_id": unit["unit_id"]})
        if unit["locator"].get("document_sha256") != ledger.get("document_sha256"):
            ledger_errors.append({"code": "LEDGER_DOCUMENT_HASH_MISMATCH", "unit_id": unit["unit_id"]})

    actual_ids = [r["value"].get("unit_id") for r in records]
    counts = Counter(actual_ids)
    duplicate_ids = sorted(str(unit_id) for unit_id, count in counts.items() if unit_id is not None and count > 1)
    unknown_ids = sorted(str(unit_id) for unit_id in actual_ids if unit_id not in expected_set)
    present_set = set(actual_ids)
    missing_ids = [unit_id for unit_id in expected_ids if unit_id not in present_set]
    actual_known_sequence = [unit_id for unit_id in actual_ids if unit_id in expected_set]
    expected_present_sequence = [unit_id for unit_id in expected_ids if unit_id in present_set]
    out_of_order = actual_known_sequence != expected_present_sequence

    integrity_errors: List[Dict[str, Any]] = []
    integrity_errors.extend(ledger_errors)
    integrity_errors.extend({"code": "SHEET_PARSE_ERROR", **error} for error in parse_errors)
    integrity_errors.extend({"code": "DUPLICATE_SHEET_UNIT", "unit_id": unit_id} for unit_id in duplicate_ids)
    integrity_errors.extend({"code": "UNKNOWN_UNIT", "unit_id": unit_id} for unit_id in unknown_ids)
    if out_of_order:
        integrity_errors.append({
            "code": "OUT_OF_ORDER", "expected_present_sequence": expected_present_sequence,
            "actual_known_sequence": actual_known_sequence,
        })

    usable: Dict[str, Dict[str, Any]] = {}
    source_tampering: List[Dict[str, Any]] = []
    missing_rationale: List[str] = []
    preservation_errors: List[Dict[str, Any]] = []
    invalid_lines = {error["line"] for error in parse_errors}
    duplicate_set = set(duplicate_ids)

    for record in records:
        line = record["line"]
        entry = record["value"]
        unit_id = entry.get("unit_id")
        missing_fields = [field for field in REQUIRED_FIELDS if field not in entry]
        if missing_fields:
            integrity_errors.append({"code": "MISSING_REQUIRED_FIELDS", "line": line, "unit_id": unit_id, "fields": missing_fields})
            invalid_lines.add(line)
        if unit_id not in expected_set or unit_id in duplicate_set:
            invalid_lines.add(line)
            continue
        if missing_fields:
            continue
        mismatches = []
        for field in PROVENANCE_FIELDS:
            if entry[field] != ledger_by_id[unit_id][field]:
                mismatches.append(field)
        recomputed = source_sha256(entry["source"]) if isinstance(entry["source"], str) else "non-string-source"
        if recomputed != entry["source_sha256"] and "source_sha256" not in mismatches:
            mismatches.append("source_sha256(recomputed)")
        if mismatches:
            source_tampering.append({"line": line, "unit_id": unit_id, "fields": mismatches})
            integrity_errors.append({"code": "SOURCE_OR_PROVENANCE_TAMPERING", "line": line, "unit_id": unit_id, "fields": mismatches})
            invalid_lines.add(line)
            continue
        if entry["status"] not in VALID_STATUSES:
            integrity_errors.append({"code": "INVALID_STATUS", "line": line, "unit_id": unit_id, "status": entry["status"]})
            invalid_lines.add(line)
            continue
        if not isinstance(entry["translation"], str) or not isinstance(entry["rationale"], str):
            integrity_errors.append({"code": "NON_STRING_TRANSLATION_OR_RATIONALE", "line": line, "unit_id": unit_id})
            invalid_lines.add(line)
            continue
        if bool(entry["translation"].strip()) != (entry["status"] != "untranslated"):
            integrity_errors.append({"code": "STATUS_TRANSLATION_MISMATCH", "line": line, "unit_id": unit_id, "status": entry["status"]})
            invalid_lines.add(line)
            continue
        if entry["status"] in {"translated", "needs_review"} and not entry["rationale"].strip():
            missing_rationale.append(unit_id)
        if entry["translation"].strip():
            preservation_errors.extend(preservation_checks(entry))
        usable[unit_id] = copy.deepcopy(entry)

    untranslated_ids = [unit["unit_id"] for unit in units if unit["unit_id"] in usable and not usable[unit["unit_id"]]["translation"].strip()]
    needs_review_ids = [unit["unit_id"] for unit in units if unit["unit_id"] in usable and usable[unit["unit_id"]]["status"] == "needs_review"]
    invalid_or_rejected_ids = [unit["unit_id"] for unit in units if unit["unit_id"] not in usable and unit["unit_id"] not in missing_ids]
    fully_translated_ids = [
        unit["unit_id"] for unit in units
        if unit["unit_id"] in usable and usable[unit["unit_id"]]["status"] == "translated"
        and bool(usable[unit["unit_id"]]["translation"].strip()) and bool(usable[unit["unit_id"]]["rationale"].strip())
    ]
    covered_ids = [unit["unit_id"] for unit in units if unit["unit_id"] in usable and bool(usable[unit["unit_id"]]["translation"].strip())]
    glossary_checks, glossary_errors, glossary_unit_evidence = glossary_audit(units, usable, glossary_entries)
    sentence_alignment_errors, sentence_alignment_details = sentence_alignment_audit(units, usable)

    integrity_status = "fail" if integrity_errors else "pass"
    incomplete = bool(
        missing_ids or untranslated_ids or needs_review_ids or invalid_or_rejected_ids or missing_rationale
        or preservation_errors or glossary_errors or sentence_alignment_errors
    )
    if integrity_status == "fail":
        status = "invalid"
    elif incomplete:
        status = "partial"
    else:
        status = "complete"

    bilingual, chinese, clean = markdown_outputs(ledger, usable, missing_ids)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "bilingual.md").write_text(bilingual, encoding="utf-8")
    (outdir / "translation_zh.md").write_text(chinese, encoding="utf-8")
    (outdir / "translation_clean.md").write_text(clean, encoding="utf-8")
    (outdir / "bilingual_aligned.md").write_text(aligned_markdown(ledger, sentence_alignment_details), encoding="utf-8")
    write_json(outdir / "sentence_alignment.json", {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if not sentence_alignment_errors else "fail",
        "errors": sentence_alignment_errors,
        "units": sentence_alignment_details,
        "derivation_policy": "Source sentences come from the immutable ledger; target sentences are split deterministically from the validated translation; compact mappings must cover both sides exactly once and in order.",
    })

    report = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "integrity_status": integrity_status,
        "qa_status": "pass" if status == "complete" else "open",
        "source_file": ledger.get("source_file"),
        "document_sha256": ledger.get("document_sha256"),
        "ledger_file_sha256": file_sha256(ledger_path),
        "sheet_file_sha256": file_sha256(sheet_path),
        "glossary_file_sha256": file_sha256(glossary_path) if glossary_path is not None else None,
        "counts": {
            "ledger_units": len(units), "sheet_records": len(records),
            "fully_translated": len(fully_translated_ids), "with_translation_text": len(covered_ids),
            "missing_sheet_entries": len(missing_ids), "untranslated": len(untranslated_ids),
            "needs_review": len(needs_review_ids), "invalid_or_rejected": len(invalid_or_rejected_ids),
            "preservation_errors": len(preservation_errors),
            "preservation_error_units": len({item["unit_id"] for item in preservation_errors}),
            "glossary_applicable_checks": len(glossary_checks), "glossary_errors": len(glossary_errors),
            "glossary_error_units": len({item["unit_id"] for item in glossary_errors}),
            "glossary_violations": sum(len(item["codes"]) for item in glossary_errors),
            "sentence_alignment_errors": len(sentence_alignment_errors),
            "sentence_alignment_error_units": len({item["unit_id"] for item in sentence_alignment_errors}),
            "source_sentences": sum(len(source_sentence_records(unit)) for unit in units),
            "target_sentences": sum(len(item.get("target_sentences", [])) for item in sentence_alignment_details),
        },
        "coverage_ratio": round(len(fully_translated_ids) / len(units), 6) if units else 0.0,
        "missing_sheet_entries": missing_ids, "untranslated_unit_ids": untranslated_ids,
        "needs_review_unit_ids": needs_review_ids, "invalid_or_rejected_unit_ids": invalid_or_rejected_ids,
        "duplicate_sheet_unit_ids": duplicate_ids, "unknown_unit_ids": unknown_ids,
        "out_of_order": out_of_order, "source_tampering": source_tampering,
        "missing_rationale_unit_ids": sorted(set(missing_rationale)), "integrity_errors": integrity_errors,
        "preservation_errors": preservation_errors,
        "sentence_alignment_errors": sentence_alignment_errors,
        "sentence_alignment": {
            "status": "pass" if not sentence_alignment_errors else "fail",
            "errors": sentence_alignment_errors,
            "units": sentence_alignment_details,
        },
        # Backward-compatible field name; these findings are blocking, not warnings.
        "preservation_warnings": preservation_errors,
        "glossary": {
            "provided": glossary_path is not None,
            "status": "not_run" if glossary_entries is None else ("pass" if not glossary_errors else "fail"),
            "rule_count": len(glossary_entries) if glossary_entries is not None else 0,
            "case_default": "insensitive",
            "checks": glossary_checks, "errors": glossary_errors, "unit_evidence": glossary_unit_evidence,
        },
        "outputs": [
            "bilingual.md", "bilingual_aligned.md", "translation_zh.md",
            "translation_clean.md", "sentence_alignment.json", "coverage_report.json",
        ],
        "derivation_policy": "All Markdown is generated in ledger order from ledger source/coordinates plus only validated sheet translations. translation_clean.md contains only translations or explicit missing/invalid locators. Inputs are never rewritten.",
        "limitations": "Anchor and glossary comparisons are conservative literal/multiset heuristics, not semantic equivalence. A complete audit requires zero open coverage, terminology, and anchor findings, but still does not prove translation adequacy or visual reading-order correctness.",
    }
    write_json(outdir / "coverage_report.json", report)
    return report, 0 if status in {"complete", "partial"} else 2


def failure_outputs(outdir: Path, exc: Exception) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    message = f"{type(exc).__name__}: {exc}"
    (outdir / "bilingual.md").write_text(f"# 双语来源台账\n\n[审计失败：{message}]\n", encoding="utf-8")
    (outdir / "translation_zh.md").write_text(f"# 中文逐单元译文\n\n[审计失败：{message}]\n", encoding="utf-8")
    (outdir / "translation_clean.md").write_text(f"[审计失败：{message}]\n", encoding="utf-8")
    (outdir / "bilingual_aligned.md").write_text(f"# 句段级双语对照\n\n[审计失败：{message}]\n", encoding="utf-8")
    write_json(outdir / "sentence_alignment.json", {
        "schema_version": SCHEMA_VERSION, "status": "fail", "errors": [message], "units": [],
    })
    write_json(outdir / "coverage_report.json", {
        "schema_version": SCHEMA_VERSION, "status": "invalid", "integrity_status": "fail", "qa_status": "open",
        "errors": [message], "manual_takeover": "Repair the ledger/sheet/glossary inputs and rerun; do not fabricate missing source units.",
    })


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, help="layout_units.json from extract_layout.py")
    parser.add_argument("--sheet", required=True, help="translation_sheet.json array completed by the translator")
    parser.add_argument("--glossary", help="Optional UTF-8 CSV: source,target,case_sensitive,forbidden_variants,note")
    parser.add_argument("--outdir", required=True, help="Directory for Markdown and coverage report")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    outdir = Path(args.outdir)
    try:
        report, code = audit(
            Path(args.ledger), Path(args.sheet), outdir,
            Path(args.glossary) if args.glossary else None,
        )
        print(json.dumps({
            "status": report["status"], "coverage_ratio": report["coverage_ratio"],
            "integrity_errors": len(report["integrity_errors"]),
            "glossary_errors": report["counts"]["glossary_errors"],
            "preservation_errors": report["counts"]["preservation_errors"],
            "sentence_alignment_errors": report["counts"]["sentence_alignment_errors"],
        }, ensure_ascii=False))
        return code
    except Exception as exc:
        failure_outputs(outdir, exc)
        print(f"audit_coverage: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
