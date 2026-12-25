#!/usr/bin/env python3
"""Cross-artifact lint for result/report/figures/evidence cards.

This is deliberately not a test-selection audit. It checks IDs, estimand and
numeric direction, interval containment, source hashes, contract fields and
machine-readable value agreement across independently consumable artifacts.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_STANDARD = ("case_id", "status", "cleaning", "descriptive", "hypothesis_test",
                     "effect_size", "confidence_interval", "interpretation", "limitations",
                     "sources", "uncertainty")
VALUE_COLUMNS = ("estimate", "estimate_ci_low", "estimate_ci_high", "effect",
                 "effect_ci_low", "effect_ci_high", "test_statistic", "p_value", "p_adjusted")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fmt(value: Any) -> str:
    if value is None:
        return "不可估计"
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(x):
        return "不可估计"
    return f"{x:.6g}"


def p_fmt(value: Any) -> str:
    if value is None:
        return "不可估计"
    return "<0.0001" if float(value) < 0.0001 else fmt(value)


def get_dotted(result: dict[str, Any], field: str) -> Any:
    value: Any = result
    for part in field.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def required_fields(contract: Any) -> list[str]:
    """Read list/JSON-schema contracts, including one nested property level."""
    answer: list[str] = []

    def add(path: str) -> None:
        if path and path not in answer:
            answer.append(path)

    def join(prefix: str, name: Any) -> str:
        name = str(name)
        return f"{prefix}.{name}" if prefix and name else (prefix or name)

    def visit(node: Any, prefix: str = "", depth: int = 0) -> None:
        if isinstance(node, list):
            for item in node:
                if isinstance(item, (str, int, float)):
                    add(join(prefix, item))
            return
        if not isinstance(node, dict):
            return
        for key in ("required_fields", "required"):
            if key not in node:
                continue
            value = node[key]
            if key == "required_fields" and isinstance(value, dict) and not prefix:
                selected = value.get("result.json", value.get("result"))
                if selected is not None:
                    visit(selected, prefix, depth)
                else:
                    for name in value:
                        add(join(prefix, name))
            elif isinstance(value, list):
                visit(value, prefix, depth)
            elif isinstance(value, dict):
                visit(value, prefix, depth)
        for key in ("fields", "properties"):
            value = node.get(key)
            if isinstance(value, list):
                visit(value, prefix, depth)
            elif isinstance(value, dict):
                for name, schema in value.items():
                    path = join(prefix, name)
                    add(path)
                    if depth < 1 and isinstance(schema, dict):
                        visit(schema, path, depth + 1)
        if depth < 1:
            for key in ("schema", "result", "result.json"):
                if isinstance(node.get(key), dict):
                    visit(node[key], prefix, depth)

    visit(contract)
    return answer


def numeric(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def close(a: Any, b: Any) -> bool:
    x, y = numeric(a), numeric(b)
    if x is None or y is None:
        return x is None and y is None
    return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-10)


def interval_check(errors: list[str], eid: str, label: str, estimate: Any, interval: Any) -> None:
    value = numeric(estimate)
    if interval is None:
        return
    if not isinstance(interval, dict):
        errors.append(f"{eid}: {label} CI is not an object")
        return
    low, high = numeric(interval.get("lower")), numeric(interval.get("upper"))
    if low is None or high is None:
        errors.append(f"{eid}: {label} CI lacks finite bounds")
        return
    if low > high:
        errors.append(f"{eid}: {label} CI lower > upper")
    if value is not None and not (low - 1e-10 <= value <= high + 1e-10):
        errors.append(f"{eid}: {label} CI does not contain its estimate")


def lint(output: Path) -> list[str]:
    errors: list[str] = []
    output = output.resolve()
    expected_files = ("result.json", "evidence_cards.json", "report.md", "analysis_values.csv",
                      "distribution.svg", "pairwise_forest.svg", "reproducibility.json")
    texts: dict[str, str] = {}
    for name in expected_files:
        path = output / name
        if not path.is_file():
            errors.append(f"missing artifact: {name}")
            continue
        try:
            texts[name] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{name}: not UTF-8: {exc}")
    if errors:
        return errors
    try:
        result = json.loads(texts["result.json"])
        cards_doc = json.loads(texts["evidence_cards.json"])
        repro = json.loads(texts["reproducibility.json"])
    except json.JSONDecodeError as exc:
        return [f"invalid JSON: {exc}"]
    if not isinstance(result, dict) or not isinstance(cards_doc, dict):
        return ["result.json and evidence_cards.json must contain objects"]
    status = result.get("status")
    if status not in {"completed", "partial", "failed"}:
        errors.append("status must be completed, partial, or failed")
    if not result.get("case_id"):
        errors.append("missing case_id")
    if cards_doc.get("case_id") != result.get("case_id") or repro.get("case_id") != result.get("case_id"):
        errors.append("case_id mismatch across result/cards/reproducibility")
    if cards_doc.get("status") != status or repro.get("status") != status:
        errors.append("status mismatch across result/cards/reproducibility")
    for field in REQUIRED_STANDARD:
        value = result.get(field)
        if value is None or value == "":
            errors.append(f"standard field missing/empty: {field}")
    for field in required_fields(result.get("output_contract")):
        value = get_dotted(result, field)
        if value is None or value == "" or value == [] or value == {}:
            errors.append(f"output_contract required_field missing/empty: {field}")

    cards = cards_doc.get("cards")
    if not isinstance(cards, list):
        errors.append("evidence_cards.json cards is not a list")
        cards = []
    if result.get("analyses") != cards:
        errors.append("result.analyses and evidence_cards.cards differ")
    ids = [c.get("evidence_id") for c in cards if isinstance(c, dict)]
    if len(ids) != len(set(ids)):
        errors.append("duplicate evidence_id")
    for eid in ids:
        if not isinstance(eid, str) or not re.fullmatch(r"EV-[0-9a-f]{12}", eid):
            errors.append(f"invalid evidence_id: {eid}")
    if status == "completed" and not cards:
        errors.append("completed result has no evidence cards")
    if status == "partial" and not cards and result.get("design_not_supported") in {None, "none"}:
        errors.append("card-free partial result lacks unsupported-design explanation")

    report = texts["report.md"]
    try:
        with (output / "analysis_values.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    except (csv.Error, UnicodeDecodeError) as exc:
        errors.append(f"analysis_values.csv unreadable: {exc}")
        rows = []
    by_id = {}
    for row in rows:
        eid = row.get("evidence_id", "")
        if eid in by_id:
            errors.append(f"analysis_values.csv duplicate evidence_id: {eid}")
        by_id[eid] = row
    if set(by_id) != set(ids):
        errors.append(f"analysis_values IDs differ from cards: csv={sorted(by_id)}, cards={sorted(ids)}")

    artifacts = result.get("artifacts", {})
    if status != "failed":
        if not isinstance(artifacts, dict):
            errors.append("artifacts must be an object with paths and SHA-256")
            artifacts = {}
        for name in expected_files + ("cleaned_data.csv",):
            if name == "result.json":
                continue
            entry = artifacts.get(name)
            if not isinstance(entry, dict):
                errors.append(f"artifact hash entry missing: {name}")
                continue
            relative = Path(entry.get("path", ""))
            if relative.is_absolute() or ".." in relative.parts or str(relative) != name:
                errors.append(f"unsafe or mismatched artifact path: {name}: {relative}")
                continue
            actual = sha256_file(output / name)
            if entry.get("sha256") != actual:
                errors.append(f"artifact SHA-256 mismatch: {name}")

    repro_hashes = repro.get("input_sha256", {}) if isinstance(repro, dict) else {}
    result_sources = result.get("sources", []) if isinstance(result.get("sources"), list) else []
    source_hashes = {s.get("sha256") for s in result_sources if isinstance(s, dict) and s.get("sha256")}
    source_hashes |= {s.get("source_sha256") for s in result_sources if isinstance(s, dict) and s.get("source_sha256")}
    for key, value in repro_hashes.items():
        if value not in source_hashes:
            errors.append(f"reproducibility input hash {key} is absent from result.sources")

    for card in cards:
        if not isinstance(card, dict):
            errors.append("non-object evidence card")
            continue
        eid = card.get("evidence_id", "<missing>")
        for field in ("estimand", "estimate", "effect_size", "confidence_intervals", "test",
                      "figure_anchors", "source_locators", "interpretation"):
            if field not in card or card[field] in (None, "", [], {}):
                errors.append(f"{eid}: missing {field}")
        estimate = card.get("estimate", {})
        effect = card.get("effect_size", {})
        cis = card.get("confidence_intervals", {})
        interval_check(errors, eid, "estimate", estimate.get("value"), cis.get("estimate"))
        interval_check(errors, eid, "effect", effect.get("value"), cis.get("effect"))
        if effect.get("ci") != cis.get("effect"):
            errors.append(f"{eid}: effect_size.ci differs from confidence_intervals.effect")
        test = card.get("test", {})
        p = numeric(test.get("p_value"))
        if p is not None and not 0 <= p <= 1:
            errors.append(f"{eid}: primary p outside [0,1]")
        padj = numeric(card.get("multiplicity", {}).get("p_adjusted"))
        if padj is not None:
            if not 0 <= padj <= 1:
                errors.append(f"{eid}: adjusted p outside [0,1]")
            if p is not None and padj + 1e-12 < p:
                errors.append(f"{eid}: Holm adjusted p is smaller than raw p")
        for sensitivity in card.get("sensitivity_analyses", []):
            if "estimand" not in sensitivity:
                errors.append(f"{eid}: sensitivity analysis lacks distinct estimand")
        if not card.get("source_locators"):
            errors.append(f"{eid}: no source locator")
        for locator in card.get("source_locators", []):
            if not locator.get("source_file") or not locator.get("source_sha256") or not locator.get("columns_used"):
                errors.append(f"{eid}: incomplete source locator")
            if locator.get("source_sha256") != repro_hashes.get("analysis_data"):
                errors.append(f"{eid}: source hash differs from reproducibility input")

        # Every card has a report section with its raw estimate, effect, CI and test;
        # direction is checked in the same section, not from a loose global keyword.
        if eid not in report:
            errors.append(f"{eid}: evidence_id absent from report")
            section = ""
        else:
            section = report.split(eid, 1)[1]
            next_match = re.search(r"### EV-[0-9a-f]{12}", section)
            if next_match:
                section = section[:next_match.start()]
        estimate_value = estimate.get("value")
        effect_value = effect.get("value")
        for label, value in (("estimate", estimate_value), ("effect", effect_value)):
            if numeric(value) is not None and fmt(value) not in section:
                errors.append(f"{eid}: report section lacks formatted {label} {fmt(value)}")
        for label, interval in (("estimate", cis.get("estimate")), ("effect", cis.get("effect"))):
            if interval:
                for side in ("lower", "upper"):
                    if fmt(interval.get(side)) not in section:
                        errors.append(f"{eid}: report section lacks {label} CI {side}={fmt(interval.get(side))}")
        if p is not None and f"p={p_fmt(p)}" not in section:
            errors.append(f"{eid}: report section lacks primary p={p_fmt(p)}")
        direction = card.get("numeric_direction")
        if direction == "higher" and "更高" not in section:
            errors.append(f"{eid}: report numeric direction mismatch: positive estimate must say 更高")
        if direction == "lower" and "更低" not in section:
            errors.append(f"{eid}: report numeric direction mismatch: negative estimate must say 更低")
        if direction not in {"higher", "lower", "zero", "not_applicable"}:
            errors.append(f"{eid}: invalid numeric_direction {direction}")
        if re.search(r"(不显著|p[≥>]).{0,20}(证明|证实).{0,8}(等效|无差异|没有差异)", section):
            errors.append(f"{eid}: non-significance is misreported as equivalence")
        if re.search(r"(?<!不)(?<!未)(证明|证实)了?(因果|导致)", section):
            errors.append(f"{eid}: causal overclaim in report section")

        for anchor in card.get("figure_anchors", []):
            name, anchor_id = anchor.get("file"), anchor.get("anchor")
            if name not in {"distribution.svg", "pairwise_forest.svg"}:
                errors.append(f"{eid}: unexpected figure file {name}")
                continue
            svg = texts.get(name, "")
            if not anchor_id or f'id="{anchor_id}"' not in svg:
                errors.append(f"{eid}: SVG anchor absent: {name}#{anchor_id}")
            if anchor.get("sha256") != sha256_file(output / name):
                errors.append(f"{eid}: figure hash mismatch for {name}")

        row = by_id.get(eid)
        if row:
            expected = {
                "estimate": estimate_value,
                "estimate_ci_low": (cis.get("estimate") or {}).get("lower"),
                "estimate_ci_high": (cis.get("estimate") or {}).get("upper"),
                "effect": effect_value,
                "effect_ci_low": (cis.get("effect") or {}).get("lower"),
                "effect_ci_high": (cis.get("effect") or {}).get("upper"),
                "test_statistic": test.get("statistic"), "p_value": test.get("p_value"),
                "p_adjusted": card.get("multiplicity", {}).get("p_adjusted"),
            }
            for column in VALUE_COLUMNS:
                if column in expected and not close(row.get(column), expected[column]):
                    errors.append(f"{eid}: analysis_values {column} mismatch: {row.get(column)} vs {expected[column]}")
            if row.get("numeric_direction") != direction:
                errors.append(f"{eid}: analysis_values direction mismatch")
            if row.get("interpretation") != card.get("interpretation"):
                errors.append(f"{eid}: analysis_values interpretation mismatch")

    # List-based standard views must carry the same IDs as the canonical cards.
    for field in ("hypothesis_test", "effect_size", "confidence_interval", "interpretation"):
        view = result.get(field)
        if isinstance(view, list) and cards:
            view_ids = {x.get("evidence_id") for x in view if isinstance(x, dict)}
            if view_ids != set(ids):
                errors.append(f"{field} evidence IDs differ from canonical cards")
    if result.get("example_notice"):
        for name, text in texts.items():
            if name != "analysis_values.csv" and "合成示例" not in text:
                errors.append(f"synthetic artifact lacks prominent 合成示例 label: {name}")
        if rows and any("合成示例" not in row.get("example_notice", "") for row in rows):
            errors.append("synthetic analysis_values rows lack 合成示例 labels")
        cleaned = output / "cleaned_data.csv"
        if cleaned.exists() and "合成示例" not in cleaned.read_text(encoding="utf-8"):
            errors.append("synthetic cleaned_data.csv lacks 合成示例 labels")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args()
    errors = lint(args.output)
    if errors:
        print(f"FAIL evidence lint: {len(errors)} issue(s)")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PASS evidence lint: {args.output.resolve()}")
    print("Checked contract fields, evidence IDs, numeric direction, CI containment, report/CSV values, sources, figure anchors and hashes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
