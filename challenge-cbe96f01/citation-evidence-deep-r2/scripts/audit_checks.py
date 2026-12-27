"""Mechanical citation, locator, identity and numeric checks.

These routines never infer natural-language entailment. They validate explicit,
agent-authored bindings and recompute declared numeric comparisons.
"""
from decimal import Decimal, InvalidOperation
import math
import re


PLACEHOLDERS = {"", "unknown", "n/a", "na", "none", "null", "pending", "待定", "待复核", "未知"}


def meaningful(value):
    return isinstance(value, str) and value.strip().lower() not in PLACEHOLDERS


def identifier_values(text):
    """Extract concrete bibliographic identifiers for mismatch checks."""
    if not isinstance(text, str):
        return {}
    identifiers = {}
    doi = {match.rstrip(".,;)") for match in re.findall(r"10\.\d{4,9}/[^\s\"']+", text, flags=re.I)}
    pmid = set(re.findall(r"\bPMID\s*:?\s*(\d+)\b", text, flags=re.I))
    pmcid = {match.upper() for match in re.findall(r"\bPMCID\s*:?\s*(PMC\d+)\b", text, flags=re.I)}
    for name, values in (("doi", doi), ("pmid", pmid), ("pmcid", pmcid)):
        if values:
            identifiers[name] = values
    return identifiers


def has_numeric_surface(text):
    """Conservatively flag quantitative claim surfaces for agent review."""
    if not isinstance(text, str):
        return False
    return bool(re.search(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?\s*%?", text))


def citation_labels(value):
    """Normalize explicit local labels without guessing numeric reference order."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    labels = []
    for item in value:
        if isinstance(item, (str, int)) and not isinstance(item, bool):
            text = str(item).strip()
            text = text.strip("[]（）()")
            labels.extend(part.strip() for part in re.split(r"[,;，；]", text) if part.strip())
    return labels


def label_aliases(source):
    aliases = {str(source.get("source_id", "")).strip()}
    for field in ("citation_label", "reference_label", "label", "local_identifier"):
        aliases.update(citation_labels(source.get(field)))
    aliases.discard("")
    return aliases


def source_for_label(label, sources, citation_map=None):
    key = str(label).strip()
    if isinstance(citation_map, dict) and key in citation_map:
        return str(citation_map[key])
    matches = [str(source.get("source_id")) for source in sources
               if key in label_aliases(source)]
    return matches[0] if len(matches) == 1 else None


def parse_number(value):
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip().replace(",", "").replace("−", "-")
    percent = text.endswith("%")
    if percent:
        text = text[:-1]
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return number, percent


def as_decimal(value):
    parsed = parse_number(value)
    return parsed[0] if parsed is not None else None


def compare_numbers(left, right, unit, comparison, tolerance):
    parsed_left, parsed_right = parse_number(left), parse_number(right)
    if parsed_left is None or parsed_right is None:
        return None
    a, left_percent = parsed_left
    b, right_percent = parsed_right
    unit_text = str(unit or "").strip().lower()
    # A percent sign controls conversion; plain values already use the declared unit.
    if unit_text in {"percent", "percentage", "%"}:
        pass
    elif unit_text in {"fraction", "proportion", "ratio"}:
        a = a / 100 if left_percent else a
        b = b / 100 if right_percent else b
    elif left_percent or right_percent:
        a = a / 100 if left_percent else a
        b = b / 100 if right_percent else b
    if comparison == "equal":
        return a == b
    if comparison == "not_equal":
        return a != b
    if comparison == "greater_than":
        return a > b
    if comparison == "less_than":
        return a < b
    if comparison in {"within_tolerance", "approximately_equal"}:
        if isinstance(tolerance, dict):
            absolute = as_decimal(tolerance.get("abs", 0)) or Decimal(0)
            relative = as_decimal(tolerance.get("rel", 0)) or Decimal(0)
            if absolute < 0 or relative < 0:
                return None
            return abs(a - b) <= max(absolute, abs(b) * relative)
        limit = as_decimal(tolerance)
        return None if limit is None or limit < 0 else abs(a - b) <= limit
    return None


def span_from_locator(text, quote, locator, checker, prefix):
    """Return exact quote spans consistent with all declared locator fields."""
    positions = []
    start = text.find(quote) if isinstance(quote, str) and quote else -1
    while start >= 0:
        positions.append((start, start + len(quote)))
        start = text.find(quote, start + 1)
    if not positions:
        return positions
    if not isinstance(locator, dict):
        return positions
    declared_start = locator.get("start_offset")
    declared_end = locator.get("end_offset")
    if declared_start is not None:
        if isinstance(declared_start, bool) or not isinstance(declared_start, int):
            checker.error(prefix + ".start_offset", "start_offset must be an integer.")
            return []
        positions = [span for span in positions if span[0] == declared_start]
        if not positions:
            checker.error(prefix + ".start_offset", "start_offset does not identify an exact quote occurrence.")
    if declared_end is not None:
        if isinstance(declared_end, bool) or not isinstance(declared_end, int):
            checker.error(prefix + ".end_offset", "end_offset must be an integer.")
            return []
        positions = [span for span in positions if span[1] == declared_end]
        if not positions:
            checker.error(prefix + ".end_offset", "end_offset must equal quote start plus its character length.")
    line_start = locator.get("line_start")
    if line_start is not None:
        if isinstance(line_start, bool) or not isinstance(line_start, int):
            checker.error(prefix + ".line_start", "line_start must be an integer.")
            return []
        positions = [span for span in positions if text[:span[0]].count("\n") + 1 == line_start]
        if not positions:
            checker.error(prefix + ".line", "line_start does not match the exact quote occurrence.")
    line_end = locator.get("line_end")
    if line_end is not None:
        if isinstance(line_end, bool) or not isinstance(line_end, int):
            checker.error(prefix + ".line_end", "line_end must be an integer.")
            return []
        positions = [span for span in positions if text[:span[1] - 1].count("\n") + 1 == line_end]
        if not positions:
            checker.error(prefix + ".line_end", "line_end does not match the exact quote occurrence.")
    return positions


def validate_citation_bindings(graph, checker):
    sources = graph.get("sources") if isinstance(graph.get("sources"), list) else []
    claims = graph.get("claims") if isinstance(graph.get("claims"), list) else []
    assessments = graph.get("assessments") if isinstance(graph.get("assessments"), list) else []
    citation_map = graph.get("citation_map") if isinstance(graph.get("citation_map"), dict) else {}
    source_ids = {str(source.get("source_id")) for source in sources if isinstance(source, dict)}
    if "citation_map" in graph and isinstance(graph.get("citation_map"), dict):
        for label, target in citation_map.items():
            checker.add(isinstance(label, str) and bool(label.strip()), "citation_map.label",
                        "citation_map keys must be non-empty strings.")
            checker.add(isinstance(target, str) and target in source_ids, "citation_map.target",
                        "citation_map target for {!r} must name a declared source.".format(label))
    elif "citation_map" in graph:
        checker.error("citation_map.type", "citation_map must be an object when present.")
    alias_owners = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_id = str(source.get("source_id"))
        for alias in label_aliases(source):
            owner = alias_owners.setdefault(alias, source_id)
            checker.add(owner == source_id, "citation.label_unique",
                        "Citation label {!r} is shared by {} and {}; labels must be globally unambiguous.".format(alias, owner, source_id))
    resolved = {}
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        claim_id = claim.get("claim_id", "?")
        labels = citation_labels(claim.get("citation_markers"))
        targets = set()
        for label in labels:
            target = source_for_label(label, sources, citation_map)
            checker.add(target is not None, "claim.citation_resolution",
                        "{} citation marker {!r} must resolve to exactly one source.".format(claim_id, label))
            if target:
                targets.add(target)
        resolved[claim_id] = targets
    seen_pairs = set()
    for assessment in assessments:
        if not isinstance(assessment, dict):
            continue
        assessment_id = assessment.get("assessment_id", "?")
        claim_id, source_id = assessment.get("claim_id"), assessment.get("source_id")
        pair = (claim_id, source_id)
        checker.add(pair not in seen_pairs, "assessment.citation_unique",
                    "{} duplicates the same claim–source citation assessment.".format(assessment_id))
        seen_pairs.add(pair)
        checker.add(source_id in resolved.get(claim_id, set()), "assessment.citation_binding",
                    "{} must bind the claim's explicit citation marker to its source.".format(assessment_id))
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        claim_id = claim.get("claim_id")
        actual = {item.get("source_id") for item in assessments
                  if isinstance(item, dict) and item.get("claim_id") == claim_id}
        checker.add(resolved.get(claim_id, set()) <= actual, "claim.citation_coverage",
                    "{} has a cited source without an assessment.".format(claim_id))


def validate_identity_evidence(source, checker):
    if source.get("identity_version_status") != "verified":
        return
    identity = source.get("identity_evidence")
    valid = isinstance(identity, dict)
    checker.add(valid, "source.identity_evidence",
                "{} verified identity requires identity_evidence.".format(source.get("source_id")))
    if not valid:
        return
    for field in ("method", "observed_identifier", "expected_identifier"):
        checker.add(meaningful(identity.get(field)), "source.identity_evidence_field",
                    "{} identity_evidence requires a concrete {}.".format(source.get("source_id"), field))
    matched = identity.get("matched_fields")
    checker.add(isinstance(matched, list) and bool(matched) and all(meaningful(x) for x in matched),
                "source.identity_evidence_fields",
                "{} identity_evidence requires non-placeholder matched_fields.".format(source.get("source_id")))
    checker.add(identity.get("status") == "match", "source.identity_evidence_match",
                "{} cannot call identity verified when identity_evidence.status is not match.".format(source.get("source_id")))
    observed_ids = identifier_values(identity.get("observed_identifier"))
    expected_ids = identifier_values(identity.get("expected_identifier"))
    for identifier_type in sorted(set(observed_ids) & set(expected_ids)):
        checker.add(observed_ids[identifier_type] == expected_ids[identifier_type],
                    "source.identity_identifier_match",
                    "{} identity_evidence declares match but {} identifiers differ.".format(source.get("source_id"), identifier_type))
    checker.add(meaningful(source.get("version_details")), "source.version_details",
                "{} verified identity requires concrete version_details.".format(source.get("source_id")))


def validate_numeric_checks(claim, checker):
    checks = claim.get("numeric_checks", [])
    claim_id = claim.get("claim_id", "?")
    if checks is None:
        return
    checker.add(isinstance(checks, list), "claim.numeric_checks_type",
                "{} numeric_checks must be an array.".format(claim_id))
    if not isinstance(checks, list):
        return
    seen = set()
    for check in checks:
        if not isinstance(check, dict):
            checker.error("claim.numeric_check_type", "{} numeric check must be an object.".format(claim_id))
            continue
        check_id = check.get("check_id")
        checker.add(isinstance(check_id, str) and bool(check_id), "claim.numeric_check_id",
                    "{} numeric check requires check_id.".format(claim_id))
        if check_id in seen:
            checker.error("claim.numeric_check_unique", "{} duplicates numeric check {}.".format(claim_id, check_id))
        seen.add(check_id)
        checker.add(meaningful(check.get("unit")), "claim.numeric_check_unit",
                    "{} {} requires a concrete unit.".format(claim_id, check_id))
        checker.add(meaningful(check.get("evidence_id")), "claim.numeric_evidence_id",
                    "{} {} requires evidence_id linking the source value to exact evidence.".format(claim_id, check_id))
        comparison = check.get("comparison")
        allowed = {"equal", "not_equal", "greater_than", "less_than", "within_tolerance", "approximately_equal"}
        checker.add(comparison in allowed, "claim.numeric_check_comparison",
                    "{} {} has an invalid comparison.".format(claim_id, check_id))
        observed = compare_numbers(check.get("claim_value"), check.get("source_value"), check.get("unit"),
                                   comparison, check.get("tolerance"))
        status = check.get("status")
        checker.add(status in {"consistent", "inconsistent", "not_comparable"}, "claim.numeric_check_status",
                    "{} {} has an invalid status.".format(claim_id, check_id))
        if status == "not_comparable":
            checker.add(observed is None, "claim.numeric_consistency",
                        "{} {} declares not_comparable but declared values are comparable.".format(claim_id, check_id))
        elif observed is not None:
            expected = "consistent" if observed else "inconsistent"
            checker.add(status == expected, "claim.numeric_consistency",
                        "{} {} declares {} but recomputation gives {}.".format(claim_id, check_id, status, expected))
