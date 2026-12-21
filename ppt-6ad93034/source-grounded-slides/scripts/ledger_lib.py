#!/usr/bin/env python3
"""Deterministic evidence and contract helpers for the claim compiler."""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Any

STRENGTHS = {"established", "preliminary", "inference", "context", "limitation"}
ROLES = {"research_question", "method", "result", "limitation", "context", "conclusion", "implication"}
CLAIM_TYPES = {"observation", "inference", "method", "result", "limitation", "context"}
NUMBER_RE = re.compile(r"(?<![\w.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?%?(?![\w.])")
REF_RE = re.compile(r"\b(Figure|Fig\.?|Table)\s+([A-Z]?\d+)\b", re.IGNORECASE)


def norm(text: Any) -> str:
    """NFKC plus whitespace folding; deliberately no punctuation/number rewriting."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or ""))).strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Missing JSON: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON at {path}:{exc.lineno}:{exc.colno}: {exc.msg}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def real_case_id(case: dict[str, Any]) -> Any:
    return case.get("case_id", case.get("id"))


def contract_fields(case: dict[str, Any]) -> list[dict[str, str]]:
    raw = case.get("output_contract", {}).get("fields", [])
    answer: list[dict[str, str]] = []
    if isinstance(raw, dict):
        raw = [{"name": key, "type": value} for key, value in raw.items()]
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str):
            answer.append({"name": item, "type": "string"})
        elif isinstance(item, dict) and item.get("name"):
            answer.append({"name": str(item["name"]), "type": str(item.get("type", "string"))})
    return answer


def empty_for(kind: str) -> Any:
    kind = kind.lower()
    if "array" in kind or "list" in kind:
        return []
    if "object" in kind or "dict" in kind:
        return {}
    if "string" in kind or "text" in kind:
        return ""
    if "bool" in kind:
        return False
    return None


def coerce_known(value: Any, kind: str) -> Any:
    kind = kind.lower()
    if "array" in kind or "list" in kind:
        return value if isinstance(value, list) else [value]
    if "object" in kind or "dict" in kind:
        return value if isinstance(value, dict) else {"path": value}
    if "string" in kind or "text" in kind:
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return value


def write_result(
    case: dict[str, Any], output: Path, status: str, sources: list[Any],
    uncertainty: list[str], change_log: list[dict[str, Any]], known: dict[str, Any] | None = None,
) -> dict[str, Any]:
    known = known or {}
    result: dict[str, Any] = {}
    unresolved: list[str] = []
    for field in contract_fields(case):
        name, kind = field["name"], field["type"]
        if name in {"case_id", "status", "sources", "uncertainty", "change_log"}:
            result[name] = empty_for(kind)
        elif name in known:
            result[name] = coerce_known(known[name], kind)
        else:
            result[name] = empty_for(kind)
            unresolved.append(f"output_contract field '{name}' has no compiler mapping; left type-correct and empty")
    result.update({
        "case_id": real_case_id(case), "status": status, "sources": sources,
        "uncertainty": uncertainty + unresolved, "change_log": change_log,
    })
    write_json(output / "result.json", result)
    return result


def deep_values(value: Any, wanted: set[str]) -> list[Any]:
    found: list[Any] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in wanted:
                found.append(child)
            found.extend(deep_values(child, wanted))
    elif isinstance(value, list):
        for child in value:
            found.extend(deep_values(child, wanted))
    return found


def requested_slide_count(case: dict[str, Any], task_text: str) -> int | None:
    values = deep_values(case, {"slide_count", "slides_required", "exact_slide_count", "page_count"})
    for value in values:
        if isinstance(value, int) and 1 <= value <= 100:
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    patterns = [r"(?:exactly|exact slide count of|fixed slide count of)\s+(\d+)\s+slides",
                r"(?:共|固定|恰好|页数[为：:]?)\s*(\d+)\s*页"]
    for pattern in patterns:
        match = re.search(pattern, task_text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def canonical_ref(kind: str, number: str) -> str:
    return ("table" if kind.lower().startswith("table") else "figure") + " " + number.upper()


def claim_numbers(claim: dict[str, Any]) -> list[str]:
    pieces = [claim.get("statement", ""), claim.get("scope", ""), claim.get("conditions", "")]
    pieces.extend(claim.get("required_qualifiers", []))
    pieces.extend(claim.get("required_scope_terms", []))
    tokens: list[str] = []
    for match in NUMBER_RE.finditer(norm(" ".join(str(p) for p in pieces))):
        token = norm(match.group(0))
        if token not in tokens:
            tokens.append(token)
    return tokens


def validate_ledger(ledger: dict[str, Any], pages: list[dict[str, Any]], expected_case_id: Any,
                    expected_slides: int | None = None, input_dir: Path | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    errors: dict[str, list[str]] = {
        "schema": [], "quotes": [], "numbers": [], "figure_table_refs": [],
        "slide_claim_ids": [], "slide_evidence": [], "closure": [],
        "qualifiers_scope": [], "disposition": [],
    }
    page_map = {(str(p["source_path"]), int(p["page"])): norm(p.get("text", "")) for p in pages}
    raw_claims = ledger.get("claims", [])
    claims = raw_claims if isinstance(raw_claims, list) else []
    by_id: dict[str, dict[str, Any]] = {}
    included_unverified: set[str] = set()

    if ledger.get("case_id") != expected_case_id:
        errors["schema"].append(f"ledger.case_id must be {expected_case_id!r}, got {ledger.get('case_id')!r}")
    if not claims:
        errors["schema"].append("claims: at least one atomic claim is required")

    def check_evidence(evidence: Any, location: str, check_key: str = "quotes") -> list[str]:
        quotes: list[str] = []
        if not isinstance(evidence, list) or not evidence:
            errors[check_key].append(f"{location}: at least one evidence object is required")
            return quotes
        for index, ev in enumerate(evidence):
            where = f"{location}.evidence[{index}]"
            if not isinstance(ev, dict):
                errors[check_key].append(f"{where}: expected object")
                continue
            source, page, quote = ev.get("source_path"), ev.get("page"), ev.get("quote")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors[check_key].append(f"{where}.page: expected a 1-based integer")
                continue
            if not isinstance(source, str) or not isinstance(quote, str) or not norm(quote):
                errors[check_key].append(f"{where}: source_path and non-empty quote are required")
                continue
            key = (source, page)
            if key not in page_map:
                errors[check_key].append(f"{where}: no extracted page for {source!r} page {page}")
                continue
            normalized_quote = norm(quote)
            if normalized_quote not in page_map[key]:
                errors[check_key].append(f"{where}.quote: continuous NFKC/whitespace-normalized quote not found on that page")
            quotes.append(normalized_quote)
        return quotes

    for index, claim in enumerate(claims):
        location = f"claims[{index}]"
        if not isinstance(claim, dict):
            errors["schema"].append(f"{location}: expected object")
            continue
        cid = claim.get("claim_id")
        location = f"claims[{index}]({cid or 'missing claim_id'})"
        if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", cid or ""):
            errors["schema"].append(f"{location}.claim_id: use an ASCII identifier beginning with a letter")
            continue
        if cid in by_id:
            errors["schema"].append(f"{location}.claim_id: duplicate {cid}")
            continue
        by_id[cid] = claim
        disposition = claim.get("disposition", "verified")
        if disposition not in {"verified", "unverified", "exclude"}:
            errors["disposition"].append(f"{location}.disposition: verified, unverified or exclude required")
        if disposition == "unverified" and not norm(claim.get("unverified_reason")):
            errors["disposition"].append(f"{location}.unverified_reason: required for unverified")
        for key in ("statement", "role", "claim_type", "strength", "subject", "scope", "conditions"):
            if key not in claim or not norm(claim[key]):
                errors["schema"].append(f"{location}.{key}: required non-empty value")
        if claim.get("strength") not in STRENGTHS:
            errors["schema"].append(f"{location}.strength: one of {sorted(STRENGTHS)}")
        if claim.get("role") not in ROLES:
            errors["schema"].append(f"{location}.role: one of {sorted(ROLES)}")
        if claim.get("claim_type") not in CLAIM_TYPES:
            errors["schema"].append(f"{location}.claim_type: one of {sorted(CLAIM_TYPES)}")
        if disposition == "exclude":
            continue
        quotes = check_evidence(claim.get("evidence"), location)
        quote_space = norm(" ".join(quotes))
        own_text = norm(" ".join(str(claim.get(k, "")) for k in ("statement", "scope", "conditions")))
        for token in claim_numbers(claim):
            if token not in quote_space:
                errors["numbers"].append(f"{location}: numeric token {token!r} absent from this claim's own quote set")
        declared_refs = {canonical_ref(*m.groups()) for m in REF_RE.finditer(" ".join(claim.get("figure_refs", []) + claim.get("table_refs", [])))}
        statement_refs = {canonical_ref(*m.groups()) for m in REF_RE.finditer(own_text)}
        for ref in sorted(statement_refs - declared_refs):
            errors["figure_table_refs"].append(f"{location}: {ref} occurs in statement/scope/conditions but is not declared in figure_refs/table_refs")
        for ref in sorted(declared_refs):
            ref_kind, ref_number = ref.split(" ", 1)
            label_pattern = r"(?:Figure|Fig\.?)" if ref_kind == "figure" else r"Table"
            if not any(re.search(r"\b" + label_pattern + r"\s+" + re.escape(ref_number) + r"\b", q, re.IGNORECASE) for q in quotes):
                errors["figure_table_refs"].append(f"{location}: {ref} not matched in this claim's own quote set")
        statement_fold = norm(claim.get("statement")).casefold()
        for key in ("required_qualifiers", "required_scope_terms"):
            values = claim.get(key, [])
            if not isinstance(values, list):
                errors["qualifiers_scope"].append(f"{location}.{key}: expected array")
                continue
            for term in values:
                if norm(term).casefold() not in statement_fold:
                    errors["qualifiers_scope"].append(f"{location}.statement: required {key} term {term!r} was not preserved")
        if claim.get("counter_evidence"):
            check_evidence(claim.get("counter_evidence"), location + ".counter_evidence")

    for cid, claim in by_id.items():
        for linked in claim.get("limitation_links", []):
            target = by_id.get(linked)
            if target is None:
                errors["closure"].append(f"claim {cid}.limitation_links: unknown claim {linked}")
            elif target.get("role") != "limitation":
                errors["closure"].append(f"claim {cid}.limitation_links: {linked} is not role=limitation")

    slides = ledger.get("slides", [])
    if not isinstance(slides, list) or not slides:
        errors["schema"].append("slides: at least one slide plan is required")
        slides = []
    if expected_slides is not None and len(slides) != expected_slides:
        errors["schema"].append(f"slides: case requires exactly {expected_slides}, got {len(slides)}")
    seen_numbers: set[int] = set()
    seen_visual_ids: set[str] = set()
    used_roles: set[str] = set()
    evidence_map: list[dict[str, Any]] = []
    for index, slide in enumerate(slides):
        where = f"slides[{index}]"
        if not isinstance(slide, dict):
            errors["schema"].append(f"{where}: expected object")
            continue
        number = slide.get("number", index + 1)
        if not isinstance(number, int) or number < 1 or number in seen_numbers:
            errors["schema"].append(f"{where}.number: positive unique integer required")
        seen_numbers.add(number)
        structural = slide.get("structural", False) is True
        title_id = slide.get("title_claim_id")
        ids: list[str] = []
        if title_id:
            ids.append(title_id)
        for key in ("claim_ids", "notes_claim_ids"):
            values = slide.get(key, [])
            if not isinstance(values, list):
                errors["schema"].append(f"{where}.{key}: expected array")
                continue
            ids.extend(values)
        ids = list(dict.fromkeys(ids))
        resolved: list[dict[str, Any]] = []
        for cid in ids:
            claim = by_id.get(cid)
            if claim is None:
                errors["slide_claim_ids"].append(f"{where}: unknown claim_id {cid!r}")
                continue
            if claim.get("disposition", "verified") == "exclude":
                errors["disposition"].append(f"{where}: excluded claim {cid} cannot be displayed")
                continue
            resolved.append(claim)
            used_roles.add(claim.get("role"))
            if claim.get("disposition") == "unverified":
                included_unverified.add(cid)
        if not structural and not resolved:
            errors["slide_evidence"].append(f"{where}: non-structural slide needs at least one displayable claim")
        if structural and ids:
            errors["schema"].append(f"{where}: structural slide must not carry scientific claim IDs")
        for claim in resolved:
            if not claim.get("evidence"):
                errors["slide_evidence"].append(f"{where}: claim {claim.get('claim_id')} has no page evidence")
        declared_slide_refs = {canonical_ref(*m.groups()) for m in REF_RE.finditer(" ".join(slide.get("figure_refs", []) + slide.get("table_refs", [])))}
        available_refs = {canonical_ref(*m.groups()) for c in resolved for m in REF_RE.finditer(" ".join(c.get("figure_refs", []) + c.get("table_refs", [])))}
        for ref in sorted(declared_slide_refs - available_refs):
            errors["figure_table_refs"].append(f"{where}: {ref} is not declared by any claim on this slide")
        visual_records: list[dict[str, Any]] = []
        visuals = slide.get("visuals", [])
        if not isinstance(visuals, list):
            errors["figure_table_refs"].append(f"{where}.visuals: expected an array")
            visuals = []
        resolved_by_id = {c.get("claim_id"): c for c in resolved}
        for visual_index, visual in enumerate(visuals):
            vwhere = f"{where}.visuals[{visual_index}]"
            if not isinstance(visual, dict):
                errors["figure_table_refs"].append(f"{vwhere}: expected object")
                continue
            vid = visual.get("visual_id")
            if not isinstance(vid, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", vid or ""):
                errors["figure_table_refs"].append(f"{vwhere}.visual_id: use a unique ASCII identifier beginning with a letter")
            elif vid in seen_visual_ids:
                errors["figure_table_refs"].append(f"{vwhere}.visual_id: duplicate {vid}")
            else:
                seen_visual_ids.add(vid)
            cid = visual.get("claim_id")
            claim = resolved_by_id.get(cid) if isinstance(cid, str) else None
            if claim is None:
                errors["figure_table_refs"].append(f"{vwhere}.claim_id: {cid!r} is not a resolved claim on this slide")
            raw_ref = visual.get("figure_ref")
            ref_match = REF_RE.fullmatch(norm(raw_ref))
            canonical = canonical_ref(*ref_match.groups()) if ref_match else None
            if canonical is None or not canonical.startswith("figure "):
                errors["figure_table_refs"].append(f"{vwhere}.figure_ref: expected one Figure/Fig. reference")
            elif claim is not None:
                claim_refs = {canonical_ref(*m.groups()) for m in REF_RE.finditer(" ".join(claim.get("figure_refs", []) + claim.get("table_refs", [])))}
                if canonical not in claim_refs:
                    errors["figure_table_refs"].append(f"{vwhere}.figure_ref: {canonical} is not declared by claim {cid}")
            source, page = visual.get("source_path"), visual.get("page")
            if not isinstance(source, str) or not norm(source):
                errors["figure_table_refs"].append(f"{vwhere}.source_path: required non-empty source PDF path")
            elif not source.lower().endswith(".pdf"):
                errors["figure_table_refs"].append(f"{vwhere}.source_path: source visuals require a PDF")
            if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                errors["figure_table_refs"].append(f"{vwhere}.page: expected a 1-based integer")
            if claim is not None and isinstance(source, str) and isinstance(page, int) and not isinstance(page, bool):
                if not any(isinstance(ev, dict) and ev.get("source_path") == source and ev.get("page") == page
                           for ev in claim.get("evidence", [])):
                    errors["figure_table_refs"].append(f"{vwhere}: source_path/page must match claim {cid}'s own evidence")
            raw_rect = visual.get("rect_pt")
            rect: list[float] | None = None
            if (not isinstance(raw_rect, list) or len(raw_rect) != 4 or
                    any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in raw_rect)):
                errors["figure_table_refs"].append(f"{vwhere}.rect_pt: expected four finite numbers [x0,y0,x1,y1]")
            else:
                rect = [float(v) for v in raw_rect]
                if rect[0] < 0 or rect[1] < 0 or rect[2] <= rect[0] or rect[3] <= rect[1]:
                    errors["figure_table_refs"].append(f"{vwhere}.rect_pt: require x0,y0 >= 0 and x1 > x0, y1 > y0")
                    rect = None
            if (input_dir is not None and rect is not None and isinstance(source, str) and source.lower().endswith(".pdf")
                    and isinstance(page, int) and not isinstance(page, bool) and page >= 1):
                pdf_path = Path(source)
                if not pdf_path.is_absolute():
                    pdf_path = input_dir / pdf_path
                try:
                    import pymupdf
                    with pymupdf.open(pdf_path) as document:
                        if page > len(document):
                            errors["figure_table_refs"].append(f"{vwhere}.page: PDF has only {len(document)} pages")
                        else:
                            bounds = document[page - 1].rect
                            requested = pymupdf.Rect(*rect)
                            if not bounds.contains(requested):
                                errors["figure_table_refs"].append(
                                    f"{vwhere}.rect_pt: {rect} is outside PDF page bounds {list(bounds)}")
                except Exception as exc:
                    errors["figure_table_refs"].append(f"{vwhere}: cannot open/inspect source PDF {source!r}: {exc}")
            visual_records.append({
                "visual_id": vid, "claim_id": cid, "source_path": source, "page": page,
                "figure_ref": canonical or norm(raw_ref), "rect_pt": rect if rect is not None else raw_rect,
                "coordinate_system": "PDF page points; top-left origin; PyMuPDF",
            })
        evidence_map.append({
            "slide": number, "role": slide.get("role", ""), "structural": structural,
            "title_claim_id": title_id, "claim_ids": ids,
            "claims": [{"claim_id": c.get("claim_id"), "statement": c.get("statement"),
                        "strength": c.get("strength"), "scope": c.get("scope"),
                        "conditions": c.get("conditions"), "disposition": c.get("disposition", "verified"),
                        "evidence": c.get("evidence", []), "limitation_links": c.get("limitation_links", [])}
                       for c in resolved],
            "visuals": visual_records,
        })
    for role in ("research_question", "method", "result", "limitation"):
        if role not in used_roles:
            errors["closure"].append(f"displayed slide claims lack required role={role}")
    if included_unverified:
        errors["disposition"].append("INFORMATIONAL_PARTIAL: displayed unverified claims: " + ", ".join(sorted(included_unverified)))

    checks = []
    informational = {"INFORMATIONAL_PARTIAL"}
    for name, messages in errors.items():
        hard = [message for message in messages if not any(message.startswith(x) for x in informational)]
        checks.append({"name": name, "passed": not hard, "errors": messages})
    hard_pass = all(check["passed"] for check in checks)
    report = {
        "valid": hard_pass,
        "machine_checks": checks,
        "partial_required": bool(included_unverified),
        "unverified_claims": sorted(included_unverified),
        "semantic_boundary": "These deterministic checks validate locators, verbatim quote continuity, token/reference consistency and explicit preservation rules. They do not establish scientific truth, faithful paraphrase, causal validity, strength calibration or complete qualifier coverage; Agent/human review remains necessary.",
    }
    return report, evidence_map
