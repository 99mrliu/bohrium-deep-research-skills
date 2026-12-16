#!/usr/bin/env python3
"""Validate editable manuscript deliveries and assemble contract-preserving result.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from contract_common import (
    RESULT_KEY,
    SCHEMA_VERSION,
    ContractError,
    base_result,
    is_number,
    load_json,
    read_bytes,
    read_utf8,
    safe_output_path,
    write_json,
)


WORD_RE = re.compile(
    r"[\u3400-\u4dbf\u4e00-\u9fff]|[A-Za-z0-9]+(?:[’'\-][A-Za-z0-9]+)*"
)
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CITATION_RE = re.compile(r"\[(\d+(?:\s*(?:,|，|\-|–|—)\s*\d+)*)\]")
REFERENCE_RE = re.compile(r"^\s*\[(\d+)\]\s+(\S.*)$")
PLACEHOLDER_RES = [
    re.compile(r"\b(?:TODO|TBD|FIXME|XXX|PLACEHOLDER)\b", re.IGNORECASE),
    re.compile(r"\bLOREM\s+IPSUM\b", re.IGNORECASE),
    re.compile(r"待补|待填写|此处插入|【占位】|\[占位\]|<占位>|【缺失】"),
    re.compile(r"\[\[(?:MISSING|PLACEHOLDER)\]\]", re.IGNORECASE),
]
OFFICE_OR_DIAGRAM_SUFFIXES = {
    ".docx",
    ".pptx",
    ".xlsx",
    ".odt",
    ".odp",
    ".ods",
    ".svg",
    ".drawio",
    ".mmd",
    ".puml",
    ".dot",
    ".gv",
}


@dataclass
class MarkdownDoc:
    text: str
    lines: list[str]
    headings: list[dict[str, Any]]
    code_lines: set[int]

    def heading_indexes(self, title: str) -> list[int]:
        return [i for i, item in enumerate(self.headings) if item["text"] == title]

    def section_lines(self, heading_index: int) -> list[str]:
        heading = self.headings[heading_index]
        end = len(self.lines)
        for later in self.headings[heading_index + 1 :]:
            if later["level"] <= heading["level"]:
                end = later["line"]
                break
        return self.lines[heading["line"] + 1 : end]


class Checks:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.failed_artifacts: set[str] = set()

    def add(
        self, code: str, passed: bool, message: str, artifact: str | None = None
    ) -> bool:
        item: dict[str, Any] = {
            "code": code,
            "status": "pass" if passed else "fail",
            "message": message,
        }
        if artifact is not None:
            item["artifact"] = artifact
        self.items.append(item)
        if not passed and artifact is not None:
            self.failed_artifacts.add(artifact)
        return passed

    @property
    def failures(self) -> list[dict[str, Any]]:
        return [item for item in self.items if item["status"] == "fail"]


def parse_markdown(text: str) -> MarkdownDoc:
    lines = text.splitlines()
    headings: list[dict[str, Any]] = []
    code_lines: set[int] = set()
    fence_char: str | None = None
    fence_length = 0
    for index, line in enumerate(lines):
        fence = FENCE_RE.match(line)
        if fence_char is not None:
            code_lines.add(index)
            if fence:
                token = fence.group(1)
                if token[0] == fence_char and len(token) >= fence_length:
                    fence_char = None
                    fence_length = 0
            continue
        if fence:
            token = fence.group(1)
            fence_char = token[0]
            fence_length = len(token)
            code_lines.add(index)
            continue
        heading = HEADING_RE.match(line)
        if heading:
            headings.append(
                {
                    "line": index,
                    "level": len(heading.group(1)),
                    "text": heading.group(2).strip(),
                }
            )
    return MarkdownDoc(text, lines, headings, code_lines)


def word_count(doc: MarkdownDoc) -> int:
    # CJK characters count individually; Latin/digit runs count as one token.
    # Fenced code is excluded; headings, captions, declarations and references count.
    visible = "\n".join(
        line for index, line in enumerate(doc.lines) if index not in doc.code_lines
    )
    return len(WORD_RE.findall(visible))


def placeholder_hit(text: str) -> str | None:
    for pattern in PLACEHOLDER_RES:
        match = pattern.search(text)
        if match:
            return match.group(0)
    return None


def require_string_list(checks: Checks, value: Any, code: str, owner: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        checks.add(code, False, f"{owner} must be a list of non-empty strings")
        return []
    checks.add(code, True, f"{owner} has valid shape")
    return [item.strip() for item in value]


def expand_citation(token: str) -> tuple[list[int], str | None]:
    values: list[int] = []
    for component in re.split(r"[,，]", token):
        component = component.strip()
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", component)
        if range_match:
            start, end = (int(range_match.group(1)), int(range_match.group(2)))
            if end < start or end - start > 1000:
                return [], f"invalid citation range: {component}"
            values.extend(range(start, end + 1))
        elif component.isdigit():
            values.append(int(component))
        else:
            return [], f"invalid citation component: {component}"
    return values, None


def caption_line(line: str, label: str) -> bool:
    pattern = re.compile(
        r"^\s*(?:\*\*)?" + re.escape(label) + r"(?:\*\*)?(?:\s|　|[:：])\s*\S+"
    )
    return bool(pattern.match(line))


def validate_artifact(
    item: dict[str, Any],
    index: int,
    output_dir: Path,
    checks: Checks,
    documents: dict[str, MarkdownDoc],
    artifact_records: dict[str, dict[str, Any]],
    ids: dict[str, dict[str, Any]],
) -> None:
    artifact_id = item.get("id")
    if not isinstance(artifact_id, str) or not artifact_id.strip():
        checks.add("artifact.id", False, f"artifact index {index} needs a non-empty id")
        return
    artifact_id = artifact_id.strip()
    if artifact_id in ids:
        checks.add("artifact.id.unique", False, "duplicate artifact id", artifact_id)
        return
    ids[artifact_id] = item
    record: dict[str, Any] = {
        "id": artifact_id,
        "path": item.get("path"),
        "required": item.get("required", True),
        "present": False,
    }
    artifact_records[artifact_id] = record
    required = item.get("required", True)
    if not isinstance(required, bool):
        checks.add("artifact.required", False, "required must be boolean", artifact_id)
        required = True
    try:
        path = safe_output_path(output_dir, item.get("path"))
        checks.add("artifact.path", True, "safe output-relative path", artifact_id)
    except ContractError as exc:
        checks.add("artifact.path", False, str(exc), artifact_id)
        return
    record["path"] = item.get("path")
    if not path.is_file():
        if required:
            checks.add("artifact.exists", False, "required file is missing", artifact_id)
        else:
            record["status"] = "missing-optional"
        return
    record["present"] = True
    try:
        data = read_bytes(path)
        checks.add("artifact.nonempty", bool(data), "file is non-empty", artifact_id)
    except ContractError as exc:
        checks.add("artifact.exists", False, str(exc), artifact_id)
        return

    suffix = path.suffix.lower()
    markdown = item.get("media_type") == "text/markdown" or suffix in {
        ".md",
        ".markdown",
    }
    if suffix == ".json" or item.get("media_type") == "application/json":
        try:
            json.loads(data.decode("utf-8"))
            checks.add("artifact.json", True, "valid UTF-8 JSON", artifact_id)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            checks.add("artifact.json", False, f"invalid UTF-8 JSON: {exc}", artifact_id)
    if not markdown:
        return
    try:
        text = data.decode("utf-8")
        if "\x00" in text:
            raise ContractError("Markdown contains a NUL character")
        checks.add("markdown.utf8", True, "valid UTF-8 without NUL", artifact_id)
    except (UnicodeDecodeError, ContractError) as exc:
        checks.add("markdown.utf8", False, str(exc), artifact_id)
        return
    doc = parse_markdown(text)
    documents[artifact_id] = doc
    count = word_count(doc)
    record["word_count"] = count
    hit = placeholder_hit(text)
    checks.add(
        "markdown.no_placeholders",
        hit is None,
        "no explicit placeholder/missing marker" if hit is None else f"found marker {hit!r}",
        artifact_id,
    )
    h1_count = sum(1 for heading in doc.headings if heading["level"] == 1)
    if item.get("require_single_h1", True):
        checks.add(
            "markdown.single_h1",
            h1_count == 1,
            f"expected one H1, found {h1_count}",
            artifact_id,
        )
    checks.add(
        "markdown.has_headings",
        bool(doc.headings),
        f"found {len(doc.headings)} ATX headings",
        artifact_id,
    )
    headings = require_string_list(
        checks, item.get("required_headings", []), "markdown.heading_shape", artifact_id
    )
    for heading in headings:
        checks.add(
            "markdown.required_heading",
            bool(doc.heading_indexes(heading)),
            f"required heading: {heading}",
            artifact_id,
        )
    declarations = require_string_list(
        checks,
        item.get("required_declarations", []),
        "markdown.declaration_shape",
        artifact_id,
    )
    for declaration in declarations:
        indexes = doc.heading_indexes(declaration)
        nonempty = False
        if indexes:
            body = "\n".join(doc.section_lines(indexes[0]))
            body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
            nonempty = bool(body.strip()) and placeholder_hit(body) is None
        checks.add(
            "markdown.required_declaration",
            nonempty,
            f"declaration heading and non-empty body: {declaration}",
            artifact_id,
        )
    minimum = item.get("min_words")
    maximum = item.get("max_words")
    bounds_valid = (
        is_number(minimum)
        and is_number(maximum)
        and minimum >= 0
        and maximum >= minimum
    )
    if required or minimum is not None or maximum is not None:
        checks.add(
            "words.bounds",
            bounds_valid,
            f"min_words={minimum!r}, max_words={maximum!r}",
            artifact_id,
        )
        if bounds_valid:
            checks.add(
                "words.range",
                minimum <= count <= maximum,
                f"word count {count}; required range {minimum}..{maximum}",
                artifact_id,
            )


def validate_numeric_references(
    plan: dict[str, Any],
    documents: dict[str, MarkdownDoc],
    ids: dict[str, dict[str, Any]],
    checks: Checks,
) -> set[int]:
    configs = plan.get("numeric_references", [])
    if not isinstance(configs, list):
        checks.add("citations.config", False, "numeric_references must be a list")
        return set()
    all_reference_numbers: set[int] = set()
    for config_index, config in enumerate(configs):
        if not isinstance(config, dict):
            checks.add("citations.config", False, f"invalid config index {config_index}")
            continue
        artifact_id = config.get("artifact")
        if not isinstance(artifact_id, str) or artifact_id not in ids:
            checks.add("citations.artifact", False, f"unknown artifact {artifact_id!r}")
            continue
        doc = documents.get(artifact_id)
        if doc is None:
            checks.add(
                "citations.document",
                False,
                "Markdown artifact unavailable for citation checks",
                artifact_id,
            )
            continue
        heading = config.get("reference_heading", "参考文献")
        if not isinstance(heading, str) or not heading.strip():
            checks.add("citations.heading", False, "invalid reference heading", artifact_id)
            continue
        indexes = doc.heading_indexes(heading.strip())
        if len(indexes) != 1:
            checks.add(
                "citations.reference_heading",
                False,
                f"expected exactly one heading {heading!r}, found {len(indexes)}",
                artifact_id,
            )
            continue
        checks.add("citations.reference_heading", True, heading, artifact_id)
        heading_line = doc.headings[indexes[0]]["line"]
        body = "\n".join(
            line
            for index, line in enumerate(doc.lines[:heading_line])
            if index not in doc.code_lines
        )
        cited: list[int] = []
        citation_error: str | None = None
        for match in CITATION_RE.finditer(body):
            expanded, error = expand_citation(match.group(1))
            if error:
                citation_error = error
                break
            cited.extend(expanded)
        checks.add(
            "citations.syntax",
            citation_error is None,
            citation_error or "numeric citation syntax and ranges are valid",
            artifact_id,
        )
        first_appearance = list(dict.fromkeys(cited))
        cited_set = set(cited)
        reference_lines = doc.section_lines(indexes[0])
        reference_numbers: list[int] = []
        empty_reference_entries: list[int] = []
        for line in reference_lines:
            match = REFERENCE_RE.match(line)
            if match:
                number = int(match.group(1))
                reference_numbers.append(number)
                if not match.group(2).strip():
                    empty_reference_entries.append(number)
        ref_set = set(reference_numbers)
        all_reference_numbers.update(ref_set)
        minimum = config.get("min_references", 1)
        if not is_number(minimum) or minimum < 0:
            checks.add("citations.minimum", False, "invalid min_references", artifact_id)
        else:
            checks.add(
                "citations.minimum",
                len(reference_numbers) >= minimum,
                f"found {len(reference_numbers)} references; minimum {minimum}",
                artifact_id,
            )
        checks.add(
            "citations.nonempty",
            bool(cited) and bool(reference_numbers),
            f"found {len(cited)} in-text citations and {len(reference_numbers)} entries",
            artifact_id,
        )
        checks.add(
            "citations.reference_duplicates",
            len(reference_numbers) == len(ref_set),
            "reference entry numbers are unique",
            artifact_id,
        )
        checks.add(
            "citations.reference_text",
            not empty_reference_entries,
            "reference entries have bibliographic text",
            artifact_id,
        )
        if config.get("continuous", True):
            expected = list(range(1, len(reference_numbers) + 1))
            checks.add(
                "citations.continuous",
                reference_numbers == expected and reference_numbers == sorted(reference_numbers),
                f"reference numbers must be ordered 1..N; found {reference_numbers}",
                artifact_id,
            )
        checks.add(
            "citations.reference_correspondence",
            cited_set == ref_set,
            f"cited={sorted(cited_set)}, references={sorted(ref_set)}",
            artifact_id,
        )
        if config.get("require_first_appearance_order", True):
            checks.add(
                "citations.first_appearance",
                first_appearance == list(range(1, len(first_appearance) + 1)),
                f"first-appearance order: {first_appearance}",
                artifact_id,
            )
    return all_reference_numbers


def validate_labels(
    plan: dict[str, Any],
    key: str,
    documents: dict[str, MarkdownDoc],
    ids: dict[str, dict[str, Any]],
    checks: Checks,
) -> None:
    configs = plan.get(key, [])
    if not isinstance(configs, list):
        checks.add(f"{key}.config", False, f"{key} must be a list")
        return
    seen: set[tuple[str, str]] = set()
    for index, config in enumerate(configs):
        if not isinstance(config, dict):
            checks.add(f"{key}.item", False, f"invalid item index {index}")
            continue
        artifact_id = config.get("artifact")
        label = config.get("label")
        if not isinstance(artifact_id, str) or artifact_id not in ids:
            checks.add(f"{key}.artifact", False, f"unknown artifact {artifact_id!r}")
            continue
        if not isinstance(label, str) or not label.strip():
            checks.add(f"{key}.label", False, "label must be non-empty", artifact_id)
            continue
        label = label.strip()
        pair = (artifact_id, label)
        if pair in seen:
            checks.add(f"{key}.unique", False, f"duplicate label {label}", artifact_id)
            continue
        seen.add(pair)
        doc = documents.get(artifact_id)
        if doc is None:
            checks.add(f"{key}.document", False, "Markdown unavailable", artifact_id)
            continue
        captions: list[int] = []
        references: list[int] = []
        for line_index, line in enumerate(doc.lines):
            if line_index in doc.code_lines:
                continue
            if caption_line(line, label):
                captions.append(line_index)
            elif label in line:
                references.append(line_index)
        checks.add(
            f"{key}.caption",
            len(captions) == 1,
            f"{label}: expected one non-empty caption, found {len(captions)}",
            artifact_id,
        )
        checks.add(
            f"{key}.cross_reference",
            bool(references),
            f"{label}: needs at least one in-text reference outside its caption",
            artifact_id,
        )


def validate_sources(
    plan: dict[str, Any], reference_numbers: set[int], has_numeric: bool, checks: Checks
) -> None:
    sources = plan.get("sources", [])
    if not isinstance(sources, list):
        checks.add("sources.shape", False, "sources must be a list")
        return
    ids: list[int] = []
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            checks.add("sources.item", False, f"invalid source index {index}")
            continue
        source_id = source.get("id")
        text = source.get("text")
        valid = (
            isinstance(source_id, int)
            and not isinstance(source_id, bool)
            and source_id > 0
            and isinstance(text, str)
            and bool(text.strip())
        )
        checks.add("sources.item", valid, f"source index {index} needs integer id and text")
        if valid:
            ids.append(source_id)
    checks.add("sources.unique", len(ids) == len(set(ids)), "source ids are unique")
    if has_numeric:
        checks.add("sources.required", bool(sources), "numeric references require sources")
        checks.add(
            "sources.reference_correspondence",
            set(ids) == reference_numbers,
            f"source ids={sorted(set(ids))}, reference numbers={sorted(reference_numbers)}",
        )


def validate_bilingual(
    plan: dict[str, Any],
    documents: dict[str, MarkdownDoc],
    ids: dict[str, dict[str, Any]],
    checks: Checks,
) -> None:
    config = plan.get("bilingual", {})
    if not isinstance(config, dict) or not isinstance(config.get("enabled", False), bool):
        checks.add("bilingual.config", False, "bilingual must be an object with boolean enabled")
        return
    if not config["enabled"]:
        return
    pairs = config.get("pairs", [])
    terms = config.get("retain_terms", [])
    if not isinstance(pairs, list) or not pairs:
        checks.add("bilingual.pairs", False, "enabled bilingual delivery needs pairs")
        return
    valid_pairs: list[tuple[str, str]] = []
    for pair in pairs:
        if not isinstance(pair, dict):
            checks.add("bilingual.pair", False, "pair must be an object")
            continue
        source, target = pair.get("source"), pair.get("target")
        valid = (
            isinstance(source, str)
            and isinstance(target, str)
            and source != target
            and source in ids
            and target in ids
        )
        checks.add(
            "bilingual.pair",
            valid,
            f"source={source!r}, target={target!r}",
        )
        if valid:
            valid_pairs.append((source, target))
    if not isinstance(terms, list) or not terms:
        checks.add("bilingual.terms", False, "enabled bilingual delivery needs retain_terms")
        return
    for index, term in enumerate(terms):
        if not isinstance(term, dict):
            checks.add("bilingual.term", False, f"invalid term index {index}")
            continue
        source_term, target_term = term.get("source"), term.get("target")
        if not isinstance(source_term, str) or not source_term or not isinstance(target_term, str) or not target_term:
            checks.add("bilingual.term", False, f"term index {index} needs source and target")
            continue
        source_id = term.get("source_artifact")
        target_id = term.get("target_artifact")
        if source_id is None and valid_pairs:
            source_id, target_id = valid_pairs[0]
        source_doc = documents.get(source_id) if isinstance(source_id, str) else None
        target_doc = documents.get(target_id) if isinstance(target_id, str) else None
        source_ok = source_doc is not None and source_term in source_doc.text
        target_ok = target_doc is not None and target_term in target_doc.text
        checks.add(
            "bilingual.term_source",
            source_ok,
            f"source term present: {source_term}",
            source_id if isinstance(source_id, str) else None,
        )
        checks.add(
            "bilingual.term_target",
            target_ok,
            f"target term present: {target_term}",
            target_id if isinstance(target_id, str) else None,
        )


def validate_previews(
    plan: dict[str, Any],
    output_dir: Path,
    ids: dict[str, dict[str, Any]],
    checks: Checks,
) -> tuple[set[str], bool]:
    previews = plan.get("previews", [])
    if not isinstance(previews, list):
        checks.add("previews.shape", False, "previews must be a list")
        return set(), True
    valid_sources: set[str] = set()
    contract = plan.get("output_contract", {})
    binary_required = isinstance(contract, dict) and contract.get("requires_binary_preview") is True
    if binary_required:
        checks.add(
            "previews.contract_required",
            bool(previews),
            "original contract requires at least one binary preview mapping",
        )
    for index, preview in enumerate(previews):
        if not isinstance(preview, dict):
            checks.add("previews.item", False, f"invalid preview index {index}")
            continue
        source = preview.get("source_artifact")
        source_valid = isinstance(source, str) and source in ids
        checks.add("previews.source", source_valid, f"unknown source_artifact {source!r}")
        required = preview.get("required", True)
        if not isinstance(required, bool):
            checks.add("previews.required", False, "preview required must be boolean")
            required = True
        try:
            path = safe_output_path(output_dir, preview.get("path"))
        except ContractError as exc:
            checks.add("previews.path", False, str(exc))
            continue
        if not path.is_file():
            checks.add(
                "previews.exists",
                not required,
                "required preview is missing" if required else "optional preview is absent",
                source if source_valid else None,
            )
            continue
        try:
            data = read_bytes(path)
        except ContractError as exc:
            checks.add("previews.exists", False, str(exc), source if source_valid else None)
            continue
        checks.add(
            "previews.nonempty",
            bool(data),
            "preview is non-empty",
            source if source_valid else None,
        )
        declared = preview.get("format")
        actual = None
        if data.startswith(b"%PDF-"):
            actual = "pdf"
        elif data.startswith(b"\x89PNG\r\n\x1a\n"):
            actual = "png"
        checks.add(
            "previews.magic_bytes",
            actual is not None and declared == actual,
            f"declared format={declared!r}, detected magic={actual!r}; no visual inspection performed",
            source if source_valid else None,
        )
        if data and actual is not None and declared == actual and source_valid:
            valid_sources.add(source)
    office_sources = {
        artifact_id
        for artifact_id, item in ids.items()
        if isinstance(item.get("path"), str)
        and Path(item["path"]).suffix.lower() in OFFICE_OR_DIAGRAM_SUFFIXES
    }
    for artifact_id in sorted(office_sources):
        checks.add(
            "previews.editable_required",
            artifact_id in valid_sources,
            "editable Office/diagram artifact needs a valid PDF or PNG preview",
            artifact_id,
        )
    needs_review = binary_required or bool(previews) or bool(office_sources)
    review = plan.get("manual_review", {})
    if not isinstance(review, dict):
        checks.add("manual_review.shape", False, "manual_review must be an object")
        return valid_sources, needs_review
    status = review.get("status")
    if needs_review:
        checks.add(
            "manual_review.status",
            status == "passed",
            "previews require an honestly recorded human visual review; magic checks are not visual review",
        )
        checks.add(
            "manual_review.attribution",
            isinstance(review.get("reviewer"), str)
            and bool(review.get("reviewer", "").strip())
            and isinstance(review.get("notes"), str)
            and bool(review.get("notes", "").strip()),
            "passed visual review needs reviewer and notes",
        )
    else:
        checks.add(
            "manual_review.status",
            status in {"not_required", "passed"},
            "without previews use not_required, or record a real passed review",
        )
    return valid_sources, needs_review


def validate_contract_bindings(
    plan: dict[str, Any],
    ids: dict[str, dict[str, Any]],
    checks: Checks,
) -> None:
    """Prevent common original-contract requirements from being edited away."""
    contract = plan.get("output_contract", {})
    if not isinstance(contract, dict):
        return
    primary = next(
        (item for item in ids.values() if item.get("role") == "primary"),
        next(iter(ids.values()), None),
    )
    deliverables = contract.get("deliverables")
    if isinstance(deliverables, list) and all(isinstance(path, str) for path in deliverables):
        required_paths = {
            item.get("path")
            for item in ids.values()
            if item.get("required", True) is True
        }
        missing = [path for path in deliverables if path not in required_paths]
        checks.add(
            "contract.deliverables",
            not missing,
            "all original deliverables are bound to required artifacts"
            if not missing
            else f"unbound original deliverables: {missing}",
        )
    if primary is not None:
        primary_id = primary["id"]
        for contract_key, plan_key in (
            ("required_sections", "required_headings"),
            ("required_declarations", "required_declarations"),
        ):
            required = contract.get(contract_key)
            if isinstance(required, list) and all(isinstance(title, str) for title in required):
                actual = primary.get(plan_key, [])
                missing = [title for title in required if title not in actual] if isinstance(actual, list) else required
                checks.add(
                    f"contract.{contract_key}",
                    not missing,
                    f"primary artifact retains all {contract_key}"
                    if not missing
                    else f"primary artifact omitted: {missing}",
                    primary_id,
                )
    citation_style = contract.get("citation_style")
    if isinstance(citation_style, str) and "numeric" in citation_style.lower():
        numeric = plan.get("numeric_references")
        checks.add(
            "contract.numeric_citations",
            isinstance(numeric, list) and bool(numeric),
            "original numeric citation style has a validation rule",
        )


def validate_plan(
    case: dict[str, Any],
    task_path: Path,
    plan: Any,
    output_dir: Path,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[Any],
    bool,
    dict[str, Any],
]:
    checks = Checks()
    documents: dict[str, MarkdownDoc] = {}
    ids: dict[str, dict[str, Any]] = {}
    records: dict[str, dict[str, Any]] = {}
    case_id = case["case_id"]
    contract = case["output_contract"]
    try:
        task = read_utf8(task_path)
        checks.add("task.nonempty", bool(task.strip()), "task.md is readable UTF-8 and non-empty")
    except ContractError as exc:
        checks.add("task.nonempty", False, str(exc))
    if not isinstance(plan, dict):
        checks.add("plan.object", False, "plan.json must contain an object")
        return checks.items, [], [], False, {
            "status": "partial",
            "complete": False,
            "plan_schema": SCHEMA_VERSION,
            "summary": {"checks_total": 1, "checks_passed": 0, "checks_failed": 1, "artifacts_total": 0},
            "artifacts": [],
            "checks": checks.items,
            "declared_gaps": [],
            "partial_reasons": checks.failures,
            "preview_scope": "existence, non-empty content, and PDF/PNG magic bytes only; never a claim of visual inspection",
            "manual_visual_review_required": False,
        }
    checks.add("plan.schema", plan.get("schema_version") == SCHEMA_VERSION, SCHEMA_VERSION)
    checks.add("plan.status", plan.get("status") == "ready", "plan status must be ready")
    checks.add("plan.case_id", plan.get("case_id") == case_id, f"case_id={case_id}")
    checks.add(
        "plan.contract_snapshot",
        plan.get("output_contract") == contract,
        "plan output_contract must exactly match case output_contract",
    )
    checks.add(
        "plan.task_summary",
        isinstance(plan.get("task_summary"), str) and bool(plan.get("task_summary", "").strip()),
        "Agent must summarize the actual task in task_summary",
    )
    values = plan.get("contract_values")
    if not isinstance(values, dict):
        checks.add("contract_values.shape", False, "contract_values must be an object")
    else:
        missing = [key for key in contract if key not in values]
        checks.add(
            "contract_values.coverage",
            not missing,
            "all output_contract keys have compiled values" if not missing else f"missing keys: {missing}",
        )
        _, empty_values = base_result(case_id, contract, values)
        checks.add(
            "contract_values.nonempty",
            not empty_values,
            "all contract leaves have actual values" if not empty_values else f"missing or PENDING values: {empty_values}",
        )
    for field in ("uncertainty", "delivery_gaps", "change_log"): 
        if not isinstance(plan.get(field, []), list):
            checks.add(f"plan.{field}", False, f"{field} must be a list")
    change_log = plan.get("change_log", [])
    changelog_ok = isinstance(change_log, list) and bool(change_log)
    if changelog_ok:
        for entry in change_log:
            if isinstance(entry, str):
                changelog_ok = changelog_ok and bool(entry.strip())
            elif isinstance(entry, dict):
                changelog_ok = changelog_ok and isinstance(entry.get("summary"), str) and bool(entry["summary"].strip())
            else:
                changelog_ok = False
    checks.add(
        "plan.change_log",
        changelog_ok,
        "change_log must record at least one non-empty Agent change",
    )

    artifacts = plan.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        checks.add("artifacts.required", False, "artifacts must be a non-empty list")
        artifacts = []
    for index, item in enumerate(artifacts):
        if not isinstance(item, dict):
            checks.add("artifact.shape", False, f"artifact index {index} must be an object")
            continue
        validate_artifact(item, index, output_dir, checks, documents, records, ids)

    validate_contract_bindings(plan, ids, checks)
    all_refs = validate_numeric_references(plan, documents, ids, checks)
    validate_sources(plan, all_refs, bool(plan.get("numeric_references")), checks)
    validate_labels(plan, "figures", documents, ids, checks)
    validate_labels(plan, "tables", documents, ids, checks)
    validate_bilingual(plan, documents, ids, checks)
    _, needs_review = validate_previews(plan, output_dir, ids, checks)
    gaps = plan.get("delivery_gaps", [])
    if isinstance(gaps, list):
        checks.add(
            "delivery.no_gaps",
            not gaps,
            "no declared delivery gaps" if not gaps else f"{len(gaps)} declared delivery gap(s)",
        )
    else:
        gaps = [{"error": "delivery_gaps was not a list"}]
    artifact_results: list[dict[str, Any]] = []
    for artifact_id, record in records.items():
        record = dict(record)
        if artifact_id in checks.failed_artifacts:
            record["status"] = "failed"
        elif record.get("status") == "missing-optional":
            pass
        elif record.get("present"):
            record["status"] = "validated"
        else:
            record["status"] = "not-validated"
        artifact_results.append(record)
    failures = checks.failures
    complete = not failures
    delivery = {
        "status": "complete" if complete else "partial",
        "complete": complete,
        "plan_schema": SCHEMA_VERSION,
        "summary": {
            "checks_total": len(checks.items),
            "checks_passed": len(checks.items) - len(failures),
            "checks_failed": len(failures),
            "artifacts_total": len(artifact_results),
        },
        "artifacts": artifact_results,
        "checks": checks.items,
        "declared_gaps": gaps,
        "partial_reasons": [
            {"code": item["code"], "message": item["message"], **({"artifact": item["artifact"]} if "artifact" in item else {})}
            for item in failures
        ],
        "preview_scope": "existence, non-empty content, and PDF/PNG magic bytes only; never a claim of visual inspection",
        "manual_visual_review_required": needs_review,
    }
    return checks.items, artifact_results, gaps, complete, delivery


def render_delivery_report(result: dict[str, Any]) -> str:
    delivery = result[RESULT_KEY]
    lines = [
        "# 交付验收报告",
        "",
        f"- case_id：`{result['case_id']}`",
        f"- 状态：**{delivery['status']}**",
        f"- 检查：{delivery['summary']['checks_passed']}/{delivery['summary']['checks_total']} 通过",
        "- 范围：机械检查不证明科学质量、引用语义支持、双语语义等价或视觉质量。",
        "",
        "## 失败与部分交付原因",
        "",
    ]
    reasons = delivery.get("partial_reasons", [])
    lines.extend(
        [f"- `{item['code']}`：{item['message']}" for item in reasons]
        if reasons else ["- 无；所有已声明检查均通过。"]
    )
    lines.extend(["", "## 产物", ""])
    for artifact in delivery.get("artifacts", []):
        lines.append(
            f"- `{artifact.get('path')}`：{artifact.get('status')}；"
            f"present={artifact.get('present')}；word_count={artifact.get('word_count', 'n/a')}"
        )
    lines.extend(["", "## 不确定性与缺口", ""])
    uncertainty = result.get("uncertainty", [])
    notes = (uncertainty if isinstance(uncertainty, list) else [uncertainty]) + list(delivery.get("declared_gaps", []))
    lines.extend([f"- {item}" for item in notes] if notes else ["- 未声明。"])
    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate actual deliverables, write result.json, and optionally fail strictly on partial."
    )
    parser.add_argument("--case", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--task", type=Path, default=Path("/input/task.md"))
    parser.add_argument("--plan", type=Path, default=Path("/app/work/plan.json"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 for partial/invalid delivery; without it, a completed validation run exits 0.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        case = load_json(args.case)
        if not isinstance(case, dict) or not isinstance(case.get("output_contract"), dict):
            raise ContractError("case.json must be an object with object output_contract")
        result, _ = base_result(case.get("case_id"), case["output_contract"])
    except ContractError as exc:
        print(f"fatal case error: {exc}", file=sys.stderr)
        return 2
    result_path = args.output / "result.json"
    plan = None
    try:
        plan = load_json(args.plan)
        validation = validate_plan(case, args.task, plan, args.output)
        delivery = validation[-1]
        values = plan.get("contract_values") if isinstance(plan, dict) else None
        result, _ = base_result(case["case_id"], case["output_contract"], values)
    except ContractError as exc:
        delivery = {
            "status": "partial",
            "complete": False,
            "plan_schema": SCHEMA_VERSION,
            "summary": {"checks_total": 1, "checks_passed": 0, "checks_failed": 1, "artifacts_total": 0},
            "artifacts": [],
            "checks": [{"code": "plan.read", "status": "fail", "message": str(exc)}],
            "declared_gaps": [],
            "partial_reasons": [{"code": "plan.read", "message": str(exc)}],
            "preview_scope": "existence, non-empty content, and PDF/PNG magic bytes only; never a claim of visual inspection",
            "manual_visual_review_required": False,
        }
    except (OSError, ValueError, TypeError) as exc:
        delivery = {
            "status": "partial",
            "complete": False,
            "plan_schema": SCHEMA_VERSION,
            "summary": {"checks_total": 1, "checks_passed": 0, "checks_failed": 1, "artifacts_total": 0},
            "artifacts": [],
            "checks": [{"code": "validation.internal", "status": "fail", "message": str(exc)}],
            "declared_gaps": [],
            "partial_reasons": [{"code": "validation.internal", "message": str(exc)}],
            "preview_scope": "existence, non-empty content, and PDF/PNG magic bytes only; never a claim of visual inspection",
            "manual_visual_review_required": False,
        }
    plan_data = plan if isinstance(plan, dict) else {}
    result["status"] = delivery["status"]
    result["partial"] = not delivery["complete"]
    result["sources"] = plan_data.get("sources", [])
    result["uncertainty"] = plan_data.get("uncertainty", [])
    result["change_log"] = plan_data.get("change_log", [])
    result[RESULT_KEY] = delivery
    try:
        write_json(result_path, result)
        report_path = args.output / "delivery_report.md"
        report_path.write_text(render_delivery_report(result), encoding="utf-8")
    except (ContractError, OSError) as exc:
        print(f"fatal result error: {exc}", file=sys.stderr)
        return 2
    summary = delivery["summary"]
    print(
        f"delivery status: {delivery['status']} "
        f"({summary['checks_passed']}/{summary['checks_total']} checks passed; "
        f"{summary['checks_failed']} failed)"
    )
    print(f"result: {result_path}")
    print(f"human-readable report: {args.output / 'delivery_report.md'}")
    if delivery["status"] != "complete" and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
