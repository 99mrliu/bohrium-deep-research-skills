#!/usr/bin/env python3
"""Validate exact scientific labels without third-party dependencies.

The ledger is authoritative. Observations may contain a logical ``text`` string
and/or SVG/OCR ``rendered_lines``. Reflow comparison never normalizes Unicode,
case, punctuation, or internal whitespace.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
import json
import math
from pathlib import Path
import sys
from typing import Any

LANGUAGES = {"zh", "en", "und", "mixed"}
MODES = {"zh", "en", "bilingual"}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def contains_cjk(value: str) -> bool:
    return any(
        "\u3400" <= char <= "\u4dbf"
        or "\u4e00" <= char <= "\u9fff"
        or "\uf900" <= char <= "\ufaff"
        for char in value
    )


def contains_latin(value: str) -> bool:
    return any("A" <= char <= "Z" or "a" <= char <= "z" for char in value)


def lines_match_target(target: str, lines: list[str], allow_reflow: bool, language: str = "und") -> bool:
    """Match exact lines, or reflow without changing any code point.

    A line boundary may consume one existing ASCII space, follow an existing
    hyphen/dash/slash, or occur next to CJK in Chinese/mixed text. It cannot
    split an English word, create a space, collapse spaces, strip characters,
    normalize glyphs, or insert a hyphen.
    """
    if not allow_reflow:
        return target == "\n".join(lines)
    if not lines or any(not line or "\n" in line or "\r" in line for line in lines):
        return False

    def zero_width_boundary_allowed(end: int) -> bool:
        if end <= 0 or end >= len(target):
            return False
        if target[end - 1] in "-–—/":
            return True
        if language in {"zh", "mixed"}:
            return contains_cjk(target[end - 1]) or contains_cjk(target[end])
        return False

    @lru_cache(maxsize=None)
    def visit(position: int, line_index: int) -> bool:
        line = lines[line_index]
        if not target.startswith(line, position):
            return False
        end = position + len(line)
        if line_index == len(lines) - 1:
            return end == len(target)
        if zero_width_boundary_allowed(end) and visit(end, line_index + 1):
            return True
        return end < len(target) and target[end] == " " and visit(end + 1, line_index + 1)

    return visit(0, 0)


def validate(ledger: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []

    def error(code: str, message: str, label_id: str | None = None) -> None:
        item: dict[str, Any] = {"code": code, "message": message}
        if label_id is not None:
            item["label_id"] = label_id
        errors.append(item)

    def warning(code: str, message: str, label_id: str | None = None) -> None:
        item: dict[str, Any] = {"code": code, "message": message}
        if label_id is not None:
            item["label_id"] = label_id
        warnings.append(item)

    case_id = ledger.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        error("case_id", "Ledger case_id must be a non-empty string")
    if observed.get("case_id") != case_id:
        error("observed_case_id", "Observed case_id differs from ledger case_id")

    mode = ledger.get("output_language")
    if mode not in MODES:
        error("output_language", "output_language must be zh, en, or bilingual")
        mode = None
    if observed.get("output_language") != mode:
        error("observed_language", "Observed output_language differs from ledger")

    raw_labels = ledger.get("labels")
    if not isinstance(raw_labels, list) or not raw_labels:
        error("labels", "Ledger labels must be a non-empty array")
        raw_labels = []
    raw_observed = observed.get("labels")
    if not isinstance(raw_observed, list):
        error("observed_labels", "Observed labels must be an array")
        raw_observed = []

    expected: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(raw_labels):
        if not isinstance(item, dict):
            error("ledger_entry", f"Ledger entry {index} is not an object")
            continue
        label_id = item.get("id")
        if not isinstance(label_id, str) or not label_id:
            error("label_id", f"Ledger entry {index} has no non-empty string id")
            continue
        if label_id in expected:
            error("duplicate_expected_id", "Duplicate ledger id", label_id)
            continue
        expected[label_id] = item
        target = item.get("target")
        if not isinstance(target, str) or not target:
            error("target", "Target must be a non-empty string", label_id)
        elif any(ord(char) < 32 and char not in "\n\r\t" for char in target):
            error("control_character", "Target contains a forbidden control character", label_id)
        if item.get("language") not in LANGUAGES:
            error("language", "Label language must be zh, en, und, or mixed", label_id)
        if mode == "en" and item.get("targeted", True) and isinstance(target, str):
            if contains_cjk(target) and not item.get("allow_cjk", False):
                error("unexpected_cjk", "CJK remains in an English-only targeted label", label_id)

    if mode == "bilingual":
        pairs: dict[str, list[dict[str, Any]]] = {}
        for label_id, item in expected.items():
            if not item.get("targeted", True):
                continue
            pair_id = item.get("pair_id")
            if not isinstance(pair_id, str) or not pair_id:
                error("pair_id", "Bilingual targeted labels need a non-empty pair_id", label_id)
                continue
            pairs.setdefault(pair_id, []).append(item)
        for pair_id, items in pairs.items():
            languages = {item.get("language") for item in items}
            if "mixed" in languages:
                if len(items) != 1:
                    error("mixed_pair", "A combined bilingual label cannot share its pair_id", pair_id)
                target = items[0].get("target")
                if not isinstance(target, str) or not contains_cjk(target) or not contains_latin(target):
                    error("mixed_content", "Combined bilingual target needs Chinese and Latin text", pair_id)
            elif not {"zh", "en"}.issubset(languages):
                error("incomplete_pair", "Bilingual pair needs both zh and en targets", pair_id)

    actual: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(raw_observed):
        if not isinstance(item, dict):
            error("observed_entry", f"Observed entry {index} is not an object")
            continue
        label_id = item.get("id")
        if not isinstance(label_id, str) or not label_id:
            error("observed_id", f"Observed entry {index} has no valid id")
            continue
        if label_id in actual:
            error("duplicate_observed_id", "Duplicate observed id", label_id)
            continue
        actual[label_id] = item
        if label_id not in expected:
            error("unexpected_observed_id", "Observed id is absent from the ledger", label_id)

    for label_id, expected_item in expected.items():
        if label_id not in actual:
            error("missing_observed", "No observation for authoritative label", label_id)
            continue
        target = expected_item.get("target")
        item = actual[label_id]
        if not isinstance(target, str):
            continue
        has_text = "text" in item
        has_lines = "rendered_lines" in item
        if not has_text and not has_lines:
            error("no_observation_text", "Observation needs text and/or rendered_lines", label_id)
            continue
        entry: dict[str, Any] = {
            "id": label_id,
            "expected": target,
            "method": item.get("method", "unspecified"),
            "exact_text_checked": False,
            "rendered_lines_checked": False,
        }
        if has_text:
            text = item.get("text")
            entry["observed"] = text
            entry["exact_text_checked"] = True
            entry["exact_text_match"] = isinstance(text, str) and text == target
            if not entry["exact_text_match"]:
                error("text_mismatch", "Observed text is not code-point exact", label_id)
        if has_lines:
            lines = item.get("rendered_lines")
            valid_lines = isinstance(lines, list) and bool(lines) and all(
                isinstance(line, str) for line in lines
            )
            entry["rendered_lines_checked"] = True
            if not valid_lines:
                entry["rendered_lines_match"] = False
                error("rendered_lines", "rendered_lines must be a non-empty string array", label_id)
            else:
                entry["observed_lines"] = lines
                matched = lines_match_target(
                    target,
                    lines,
                    bool(expected_item.get("allow_line_breaks", False)),
                    str(expected_item.get("language", "und")),
                )
                entry["rendered_lines_match"] = matched
                if not matched:
                    error("line_mismatch", "Rendered lines alter exact target content", label_id)
        if not isinstance(item.get("method"), str) or not item.get("method"):
            warning("method", "Observation has no declared audit method", label_id)
        comparisons.append(entry)

    boxes: list[tuple[str, list[float]]] = []
    image_size = observed.get("image_size")
    valid_size = (
        isinstance(image_size, list)
        and len(image_size) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in image_size)
    )
    if image_size is not None and not valid_size:
        error("image_size", "image_size must be [positive width, positive height]")
    for label_id, item in actual.items():
        if "bbox" not in item:
            continue
        box = item.get("bbox")
        valid_box = (
            isinstance(box, list)
            and len(box) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in box)
        )
        if not valid_box or box[0] < 0 or box[1] < 0 or box[2] <= 0 or box[3] <= 0:
            error("bbox", "bbox must be [x, y, positive width, positive height]", label_id)
            continue
        numeric_box = [float(v) for v in box]
        boxes.append((label_id, numeric_box))
        if valid_size:
            x, y, width, height = numeric_box
            if x + width > image_size[0] or y + height > image_size[1]:
                error("bbox_outside", "Observed label extends outside the canvas", label_id)
    for index, (first_id, first) in enumerate(boxes):
        for second_id, second in boxes[index + 1 :]:
            overlap_x = min(first[0] + first[2], second[0] + second[2]) - max(first[0], second[0])
            overlap_y = min(first[1] + first[3], second[1] + second[3]) - max(first[1], second[1])
            if overlap_x > 0 and overlap_y > 0:
                error("label_overlap", f"Observed box overlaps {second_id}", first_id)

    if not any(item.get("rendered_lines_checked") or item.get("exact_text_checked") for item in comparisons):
        error("coverage", "No label received a text comparison")
    return {
        "case_id": case_id,
        "output_language": mode,
        "passed": not errors,
        "summary": {
            "expected_labels": len(expected),
            "observed_labels": len(actual),
            "comparisons": len(comparisons),
            "errors": len(errors),
            "warnings": len(warnings),
        },
        "comparisons": comparisons,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "Exact ledger comparison does not by itself prove OCR completeness, visual quality, or non-target preservation."
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--observed", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        ledger = load_json(args.ledger)
        observed = load_json(args.observed)
        if not isinstance(ledger, dict) or not isinstance(observed, dict):
            raise ValueError("Ledger and observed roots must be JSON objects")
        report = validate(ledger, observed)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        report = {
            "case_id": None,
            "passed": False,
            "errors": [{"code": "input_error", "message": str(exc)}],
            "limitations": ["Validation could not run to completion."],
        }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if report.get("errors") and report["errors"][0].get("code") == "input_error":
        return 2
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
