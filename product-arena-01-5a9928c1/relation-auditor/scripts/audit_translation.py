#!/usr/bin/env python3
"""Deterministic hard-anchor audit plus explicit Agent semantic adjudication.

Stdlib only. This program never rewrites a translation. Semantic cue detection only
creates review candidates; an Agent-authored review in the current record decides
whether a relation is preserved, violated, or uncertain.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = "relation-auditor.qa_report.v1"
ALGORITHM_VERSION = "relation-auditor.audit.v1"
REQUIRED_RECORD_FIELDS = (
    "segment_id",
    "source",
    "target",
    "locator",
    "rationale",
    "status",
)
RELATION_TYPES = (
    "negation",
    "comparison",
    "exclusion",
    "qualification",
    "condition",
    "causal",
    "concession",
    "coreference",
)


class AuditInputError(ValueError):
    """Raised for malformed records, glossary rows, or semantic reviews."""


def read_record_objects(path: str | Path) -> list[dict]:
    """Read a JSON array of objects, with legacy line-delimited JSON fallback.

    ``_line_number`` is an internal source-location label for both formats; for
    arrays it is the one-based array position, not a physical line number.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    try:
        value = json.loads(text)
    except json.JSONDecodeError as array_error:
        rows = []
        for line_number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditInputError(
                    f"{path}: expected a JSON array of objects (legacy line-delimited "
                    f"JSON fallback failed at line {line_number}: {exc})"
                ) from array_error
            if not isinstance(item, dict):
                raise AuditInputError(f"{path}:{line_number}: expected a JSON object")
            item["_line_number"] = line_number
            rows.append(item)
        return rows
    if isinstance(value, dict):
        # A one-record legacy line-delimited file is also a valid JSON object.
        value["_line_number"] = next(
            (index for index, line in enumerate(text.splitlines(), 1) if line.strip()),
            1,
        )
        return [value]
    if not isinstance(value, list):
        raise AuditInputError(f"{path}: expected a JSON array of objects")
    rows = []
    for index, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise AuditInputError(f"{path}: array item {index}: expected a JSON object")
        # Copy so callers can add validation metadata without mutating parsed input.
        item = dict(item)
        item["_line_number"] = index
        rows.append(item)
    return rows


def load_records(path: str | Path) -> list[dict]:
    raw_rows = read_record_objects(path)
    records = []
    seen = set()
    for row in raw_rows:
        line_number = row.pop("_line_number")
        missing = [field for field in REQUIRED_RECORD_FIELDS if field not in row]
        if missing:
            raise AuditInputError(
                f"{path}:{line_number}: missing required fields: {', '.join(missing)}"
            )
        segment_id = row["segment_id"]
        if not isinstance(segment_id, str) or not segment_id.strip():
            raise AuditInputError(f"{path}:{line_number}: segment_id must be non-empty text")
        if segment_id in seen:
            raise AuditInputError(f"{path}:{line_number}: duplicate segment_id {segment_id!r}")
        seen.add(segment_id)
        for field in ("source", "target", "rationale", "status"):
            if not isinstance(row[field], str):
                raise AuditInputError(f"{path}:{line_number}: {field} must be text")
        if not row["source"].strip():
            raise AuditInputError(f"{path}:{line_number}: source must not be empty")
        if not row["rationale"].strip():
            raise AuditInputError(f"{path}:{line_number}: rationale must not be empty")
        if not row["status"].strip():
            raise AuditInputError(f"{path}:{line_number}: status must not be empty")
        if not row["locator"] or isinstance(row["locator"], (int, float, bool)):
            raise AuditInputError(
                f"{path}:{line_number}: locator must be non-empty text, object, or array"
            )
        if "semantic_reviews" in row and not isinstance(row["semantic_reviews"], list):
            raise AuditInputError(f"{path}:{line_number}: semantic_reviews must be an array")
        row["_input_line"] = line_number
        records.append(row)
    if not records:
        raise AuditInputError(f"{path}: no records")
    return records


def _csv_bool(value: str, path: Path, line: int) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"", "0", "false", "no"}:
        return False
    if normalized in {"1", "true", "yes"}:
        return True
    raise AuditInputError(f"{path}:{line}: invalid case_sensitive value {value!r}")


def load_glossary(path: str | Path | None) -> list[dict]:
    if path is None:
        return []
    path = Path(path)
    entries = []
    by_source = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not {"source", "target"}.issubset(reader.fieldnames):
            raise AuditInputError(f"{path}: CSV requires source,target headers")
        for line_number, row in enumerate(reader, 2):
            source = (row.get("source") or "").strip()
            target = (row.get("target") or "").strip()
            if not source or not target:
                raise AuditInputError(f"{path}:{line_number}: source and target are required")
            case_sensitive = _csv_bool(row.get("case_sensitive") or "", path, line_number)
            key = source if case_sensitive else source.casefold()
            if key in by_source and by_source[key] != target:
                raise AuditInputError(f"{path}:{line_number}: conflicting glossary source {source!r}")
            by_source[key] = target
            forbidden = [
                item.strip()
                for item in (row.get("forbidden_variants") or "").split("|")
                if item.strip()
            ]
            entries.append(
                {
                    "source": source,
                    "target": target,
                    "case_sensitive": case_sensitive,
                    "forbidden_variants": forbidden,
                    "note": (row.get("note") or "").strip(),
                }
            )
    return entries


def _contains(text: str, needle: str, case_sensitive: bool = False) -> bool:
    if case_sensitive:
        return needle in text
    return needle.casefold() in text.casefold()


def _matched_text(text: str, needle: str, case_sensitive: bool = False) -> str:
    if case_sensitive:
        return needle if needle in text else text
    match = re.search(re.escape(needle), text, flags=re.IGNORECASE)
    return match.group(0) if match else text


def _nfkc(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip()


NUMBER_PATTERN = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?"
NUMBER_RE = re.compile(NUMBER_PATTERN)
URL_RE = re.compile(r"https?://[^\s<>{}\[\]\"'，。；：！？、]+", re.IGNORECASE)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
REFERENCE_RE = re.compile(r"\[\s*\d+(?:\s*(?:[-–—,，;；]|\bto\b)\s*\d+)*\s*\]", re.IGNORECASE)
FIGURE_TABLE_RE = re.compile(
    r"\b(?:fig(?:ure)?\.?|table)\s*([A-Z]?\d+[A-Z]?)(?:\s*\(([a-z0-9]+)\))?"
    r"|(?:图|表)\s*([A-Z]?\d+[A-Z]?)(?:\s*[（(]([a-z0-9]+)[）)])?",
    re.IGNORECASE,
)
FORMULA_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$|\\\[.*?\\\]|\\\(.*?\\\)", re.DOTALL)
PERCENT_RE = re.compile(NUMBER_PATTERN + r"\s*(?:%|％|percent\b|per\s+cent\b|个百分点)", re.IGNORECASE)
RANGE_RE = re.compile(
    r"(?P<a>" + NUMBER_PATTERN + r")\s*(?:%|％)?\s*(?:–|—|~|～|to|至|到|(?<=\d)-(?=[+-]?\d))"
    r"\s*(?P<b>" + NUMBER_PATTERN + r")\s*(?:%|％)?",
    re.IGNORECASE,
)
UNIT_PATTERN = (
    r"°C|℃|°F|µg|μg|ug|µL|μL|uL|µM|μM|uM|kDa|Da|kg|mg|ng|km|cm|mm|nm|ms|min|"
    r"hours?|hrs?|hr|days?|day|kHz|MHz|GHz|Hz|kPa|MPa|Pa|bar|kJ|J|kW|W|mV|V|mA|A|"
    r"mmol|mol|mM|nM|M|mL|L|ppm|ppb|rpm|bp|kb|K|N|s|m|g|h"
)
UNIT_RE = re.compile(r"(?P<number>" + NUMBER_PATTERN + r")\s*(?P<unit>" + UNIT_PATTERN + r")(?![A-Za-z])")


def _number(value: str) -> str:
    value = _nfkc(value).replace(",", "")
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def _clean_token(raw: str) -> str:
    return raw.rstrip(".,;:!?，。；：！？、）)]}")


def _canonical_unit(unit: str) -> str:
    unit = _nfkc(unit).replace("µ", "μ")
    aliases = {
        "℃": "°C", "ug": "μg", "uL": "μL", "uM": "μM", "hrs": "h", "hr": "h",
        "hour": "h", "hours": "h", "day": "d", "days": "d",
    }
    return aliases.get(unit, aliases.get(unit.casefold(), unit))


def _occupied(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(span[0] < end and span[1] > start for start, end in spans)


def _add_matches(
    matches: list[tuple[int, int]], regex: re.Pattern, text: str
) -> list[re.Match]:
    accepted = []
    for match in regex.finditer(text):
        if not _occupied(match.span(), matches):
            accepted.append(match)
            matches.append(match.span())
    return accepted


def extract_anchors(text: str) -> dict[str, list[tuple[str, str]]]:
    """Extract canonical/raw anchor pairs; numbers exclude DOI/ref/figure/formula spans."""
    result = {name: [] for name in (
        "url", "doi", "reference", "figure_table", "formula", "percentage",
        "range", "unit", "number",
    )}
    occupied: list[tuple[int, int]] = []
    for match in _add_matches(occupied, URL_RE, text):
        raw = _clean_token(match.group(0))
        result["url"].append((_nfkc(raw), raw))
    for match in _add_matches(occupied, DOI_RE, text):
        raw = _clean_token(match.group(0))
        result["doi"].append((_nfkc(raw).casefold(), raw))
    for match in _add_matches(occupied, REFERENCE_RE, text):
        raw = match.group(0)
        canonical = re.sub(r"\s+", "", _nfkc(raw)).replace("—", "-").replace("–", "-").replace("，", ",")
        result["reference"].append((canonical, raw))
    for match in _add_matches(occupied, FIGURE_TABLE_RE, text):
        raw = match.group(0)
        prefix = raw.lstrip()[:1]
        kind = "table" if prefix in {"T", "t", "表"} else "figure"
        label = next((item for item in (match.group(1), match.group(3)) if item), "")
        panel = next((item for item in (match.group(2), match.group(4)) if item), "")
        canonical = f"{kind}:{_nfkc(label).casefold()}{panel.casefold()}"
        result["figure_table"].append((canonical, raw))
    for match in _add_matches(occupied, FORMULA_RE, text):
        raw = match.group(0)
        canonical = re.sub(r"\s+", "", _nfkc(raw))
        result["formula"].append((canonical, raw))

    masked = "".join(" " if _occupied((index, index + 1), occupied) else char for index, char in enumerate(text))
    for match in PERCENT_RE.finditer(masked):
        raw = match.group(0)
        number_match = NUMBER_RE.search(raw)
        if number_match:
            result["percentage"].append((_number(number_match.group(0)) + "%", raw))
    for match in RANGE_RE.finditer(masked):
        raw = match.group(0)
        result["range"].append((_number(match.group("a")) + ".." + _number(match.group("b")), raw))
    for match in UNIT_RE.finditer(masked):
        raw = match.group(0)
        canonical = _number(match.group("number")) + " " + _canonical_unit(match.group("unit"))
        result["unit"].append((canonical, raw))
    for match in NUMBER_RE.finditer(masked):
        raw = match.group(0)
        result["number"].append((_number(raw), raw))
    return result


def _counter(pairs: list[tuple[str, str]]) -> Counter:
    return Counter(canonical for canonical, _ in pairs)


def _finding(
    record: dict,
    category: str,
    rule_id: str,
    severity: str,
    source_evidence: str,
    target_evidence: str,
    message: str,
    sort_key: str,
    hard_failure: bool,
    review_required: bool = False,
    details: dict | None = None,
) -> dict:
    identity = json.dumps(
        [
            ALGORITHM_VERSION,
            record["segment_id"],
            category,
            rule_id,
            sort_key,
            source_evidence,
            target_evidence,
        ],
        ensure_ascii=False,
        sort_keys=True,
    )
    finding_id = "RA-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    value = {
        "finding_id": finding_id,
        "segment_id": record["segment_id"],
        "category": category,
        "rule_id": rule_id,
        "severity": severity,
        "hard_failure": hard_failure,
        "review_required": review_required,
        "source_evidence": source_evidence,
        "target_evidence": target_evidence,
        "locator": record["locator"],
        "message": message,
    }
    if details:
        value["details"] = details
    return value


CUE_PATTERNS = {
    "negation": re.compile(r"\b(?:not|no|never|neither|nor|without|none|absent|absence|lacking|lack|cannot|can't|isn't|aren't|wasn't|weren't|don't|doesn't|didn't)\b|不|未|无|没有|并非|不能|不可", re.IGNORECASE),
    "comparison": re.compile(r"\b(?:more|less|greater|lower|higher|better|worse)\s+than\b|\bexceed(?:s|ed)?\b|\bcompared\s+(?:with|to)\b|\bversus\b|比|高于|低于|多于|少于|相比|超过|优于|劣于", re.IGNORECASE),
    "exclusion": re.compile(r"\b(?:only|solely|exclusively|except|excluding|other\s+than|alone|merely)\b|仅|只|唯一|排除|除外|不包括|单独", re.IGNORECASE),
    "qualification": re.compile(r"\b(?:may|might|could|approximately|about|nearly|at\s+least|at\s+most|sometimes|suggest(?:s|ed)?|likely|potentially|typically|generally)\b|可能|约|大约|近|至少|至多|有时|某些|通常|一般|提示|潜在", re.IGNORECASE),
    "condition": re.compile(r"\b(?:if|unless|provided\s+that|when|subject\s+to|conditional\s+on|as\s+long\s+as)\b|如果|若|除非|只要|条件下|当.*时", re.IGNORECASE),
    "causal": re.compile(r"\b(?:because|therefore|thus|hence|due\s+to|caused\s+by|leads?\s+to|results?\s+in|consequently|as\s+a\s+result|owing\s+to)\b|因为|因此|所以|由于|导致|使得|造成|从而|因而", re.IGNORECASE),
    "concession": re.compile(r"\b(?:although|though|however|but|nevertheless|nonetheless|despite|in\s+spite\s+of|whereas|while)\b|尽管|虽然|但是|但|然而|不过|即使|纵然", re.IGNORECASE),
    "coreference": re.compile(r"\b(?:it|its|this|that|these|those|they|them|their|which|who|former|latter)\b|它|其|这|那|这些|那些|他们|它们|前者|后者|上述|该", re.IGNORECASE),
}


def _validate_review(review: dict, record: dict, used_keys: set[tuple[str, str]]) -> dict:
    if not isinstance(review, dict):
        raise AuditInputError(f"{record['segment_id']}: semantic review must be an object")
    required = {"relation_type", "verdict", "source_evidence", "target_evidence", "rationale", "reviewer"}
    missing = sorted(required - set(review))
    if missing:
        raise AuditInputError(f"{record['segment_id']}: semantic review missing {', '.join(missing)}")
    relation = review["relation_type"]
    direction = review.get("direction", "source_to_target")
    if relation not in RELATION_TYPES or direction not in {"source_to_target", "target_to_source"}:
        raise AuditInputError(f"{record['segment_id']}: invalid semantic review relation/direction")
    if (relation, direction) in used_keys:
        raise AuditInputError(f"{record['segment_id']}: duplicate semantic review {relation}/{direction}")
    used_keys.add((relation, direction))
    if review["verdict"] not in {"preserved", "violated", "uncertain"}:
        raise AuditInputError(f"{record['segment_id']}: invalid semantic verdict")
    if review["reviewer"] != "Agent":
        raise AuditInputError(f"{record['segment_id']}: semantic review reviewer must be 'Agent'")
    if not isinstance(review["rationale"], str) or not review["rationale"].strip():
        raise AuditInputError(f"{record['segment_id']}: semantic review rationale is required")
    for field, text in (("source_evidence", record["source"]), ("target_evidence", record["target"])):
        evidence = review[field]
        if not isinstance(evidence, str) or not evidence or evidence not in text:
            raise AuditInputError(
                f"{record['segment_id']}: {field} must be a non-empty exact substring of current {field[:-9]}"
            )
    return review


def audit_records(records: list[dict], glossary: list[dict] | None = None, case_id: str | None = None) -> dict:
    glossary = glossary or []
    findings = []
    judgments = []
    glossary_applications = 0
    for record in records:
        source = record["source"]
        target = record["target"]
        if not target.strip():
            findings.append(_finding(
                record, "completeness", "completeness.empty_target", "error",
                source, target, "Target is empty; translation remains incomplete.",
                "empty_target", True,
            ))
        if record["status"].strip().casefold() in {"untranslated", "missing", "failed", "not_started"}:
            findings.append(_finding(
                record, "completeness", "completeness.record_status", "error",
                source, target, f"Record status {record['status']!r} marks an incomplete translation.",
                "record_status:" + record["status"], True,
            ))

        source_anchors = extract_anchors(source)
        target_anchors = extract_anchors(target)
        for anchor_type in source_anchors:
            source_counter = _counter(source_anchors[anchor_type])
            target_counter = _counter(target_anchors[anchor_type])
            source_raw = {canonical: raw for canonical, raw in source_anchors[anchor_type]}
            target_raw = {canonical: raw for canonical, raw in target_anchors[anchor_type]}
            for canonical, count in sorted((source_counter - target_counter).items()):
                findings.append(_finding(
                    record, "hard_anchor", f"hard_anchor.{anchor_type}.missing", "error",
                    source_raw[canonical], target,
                    f"Source {anchor_type} anchor is missing or occurs fewer times in target.",
                    f"missing:{anchor_type}:{canonical}", True,
                    details={"anchor_type": anchor_type, "canonical": canonical, "count": count},
                ))
            for canonical, count in sorted((target_counter - source_counter).items()):
                findings.append(_finding(
                    record, "hard_anchor", f"hard_anchor.{anchor_type}.added", "error",
                    source, target_raw[canonical],
                    f"Target adds a {anchor_type} anchor or changes its value.",
                    f"added:{anchor_type}:{canonical}", True,
                    details={"anchor_type": anchor_type, "canonical": canonical, "count": count},
                ))

        for entry in glossary:
            if not _contains(source, entry["source"], entry["case_sensitive"]):
                continue
            glossary_applications += 1
            source_evidence = _matched_text(source, entry["source"], entry["case_sensitive"])
            if not _contains(target, entry["target"], entry["case_sensitive"]):
                findings.append(_finding(
                    record, "glossary", "glossary.required_target", "error",
                    source_evidence, target,
                    f"Required glossary target {entry['target']!r} is absent for {entry['source']!r}.",
                    "required:" + entry["source"] + ":" + entry["target"], True,
                    details={"expected_target": entry["target"], "note": entry["note"]},
                ))
            for forbidden in entry["forbidden_variants"]:
                if _contains(target, forbidden, entry["case_sensitive"]):
                    findings.append(_finding(
                        record, "glossary", "glossary.forbidden_variant", "error",
                        source_evidence, _matched_text(target, forbidden, entry["case_sensitive"]),
                        f"Forbidden target variant {forbidden!r} occurs for {entry['source']!r}.",
                        "forbidden:" + entry["source"] + ":" + forbidden, True,
                        details={"forbidden_variant": forbidden},
                    ))

        used_review_keys: set[tuple[str, str]] = set()
        reviews = {}
        for raw_review in record.get("semantic_reviews", []):
            review = _validate_review(raw_review, record, used_review_keys)
            reviews[(review["relation_type"], review.get("direction", "source_to_target"))] = review
        candidates = set()
        if target.strip():
            for relation, pattern in CUE_PATTERNS.items():
                in_source = bool(pattern.search(source))
                in_target = bool(pattern.search(target))
                if in_source:
                    candidates.add((relation, "source_to_target"))
                elif in_target:
                    candidates.add((relation, "target_to_source"))
        unmatched = set(reviews) - candidates
        if unmatched:
            raise AuditInputError(
                f"{record['segment_id']}: stale/unmatched semantic reviews: {sorted(unmatched)}"
            )
        for relation, direction in sorted(candidates):
            review = reviews.get((relation, direction))
            sort_key = f"{relation}:{direction}"
            if review is None:
                findings.append(_finding(
                    record, "semantic_review", f"semantic.{relation}.unreviewed", "warning",
                    source, target,
                    f"Agent must adjudicate the {relation} relation ({direction}); cue match is not a verdict.",
                    sort_key, False, True,
                    details={"relation_type": relation, "direction": direction, "reviewer": None},
                ))
                continue
            judgment = {
                "segment_id": record["segment_id"],
                "relation_type": relation,
                "direction": direction,
                "verdict": review["verdict"],
                "reviewer": review["reviewer"],
                "rationale": review["rationale"],
                "source_evidence": review["source_evidence"],
                "target_evidence": review["target_evidence"],
                "locator": record["locator"],
            }
            judgments.append(judgment)
            if review["verdict"] == "violated":
                findings.append(_finding(
                    record, "semantic_fidelity", f"semantic.{relation}.violated", "error",
                    review["source_evidence"], review["target_evidence"],
                    f"Agent confirmed a {relation} fidelity violation: {review['rationale']}",
                    sort_key, True, False,
                    details={"relation_type": relation, "direction": direction, "reviewer": "Agent"},
                ))
            elif review["verdict"] == "uncertain":
                findings.append(_finding(
                    record, "semantic_review", f"semantic.{relation}.uncertain", "warning",
                    review["source_evidence"], review["target_evidence"],
                    f"Agent could not resolve the {relation} relation: {review['rationale']}",
                    sort_key, False, True,
                    details={"relation_type": relation, "direction": direction, "reviewer": "Agent"},
                ))

    findings.sort(key=lambda item: (
        item["segment_id"], item["category"], item["rule_id"], item["finding_id"]
    ))
    by_category = dict(sorted(Counter(item["category"] for item in findings).items()))
    hard_failures = sum(bool(item["hard_failure"]) for item in findings)
    review_open = sum(bool(item["review_required"]) for item in findings)
    report = {
        "schema_version": SCHEMA_VERSION,
        "algorithm_version": ALGORITHM_VERSION,
        "skill": "relation-auditor",
        "case_id": case_id,
        "status": "fail" if hard_failures else ("review_required" if review_open else "pass"),
        "records_total": len(records),
        "findings": findings,
        "semantic_judgments": judgments,
        "summary": {
            "findings_total": len(findings),
            "hard_failures": hard_failures,
            "errors": sum(item["severity"] == "error" for item in findings),
            "warnings": sum(item["severity"] == "warning" for item in findings),
            "manual_review_open": review_open,
            "by_category": by_category,
        },
        "glossary": {"entries": len(glossary), "applicable_segment_terms": glossary_applications},
        "scope_note": "Cue checks do not prove semantic equivalence. Agent judgments are recorded but remain human-reviewable.",
    }
    return report


def write_json(path: str | Path, value: object) -> None:
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--records",
        required=True,
        help="UTF-8 bilingual JSON array (legacy line-delimited JSON is also accepted)",
    )
    parser.add_argument("--glossary", help="Optional UTF-8 CSV with source,target")
    parser.add_argument("--output", required=True, help="qa_report.json destination")
    parser.add_argument("--case-id", help="Real case identifier; never inferred from a filename")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        records = load_records(args.records)
        glossary = load_glossary(args.glossary)
        report = audit_records(records, glossary, args.case_id)
        write_json(args.output, report)
    except (AuditInputError, OSError) as exc:
        print(f"relation-auditor: {exc}", file=sys.stderr)
        return 2
    print(
        f"Wrote {args.output}: {report['summary']['findings_total']} findings, "
        f"{report['summary']['hard_failures']} hard failures, "
        f"{report['summary']['manual_review_open']} open semantic reviews."
    )
    return 1 if report["summary"]["hard_failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
