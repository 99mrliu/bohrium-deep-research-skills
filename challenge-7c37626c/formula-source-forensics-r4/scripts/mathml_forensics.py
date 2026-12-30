#!/usr/bin/env python3
"""Extract source-located MathML, losslessly expose its tree, and audit a derived subset."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import xml.etree.ElementTree as ET

from source_context import context_candidates
from forensics_common import (
    choose_status,
    local_name,
    parse_xml,
    read_json,
    update_early_result,
    write_json,
)

GREEK = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\epsilon", "ϵ": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta",
    "θ": r"\theta", "ϑ": r"\vartheta", "ι": r"\iota", "κ": r"\kappa",
    "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi",
    "π": r"\pi", "ϖ": r"\varpi", "ρ": r"\rho", "ϱ": r"\varrho",
    "σ": r"\sigma", "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon",
    "φ": r"\phi", "ϕ": r"\varphi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda",
    "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Υ": r"\Upsilon",
    "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
}
OPERATORS = {
    "+": "+", "-": "-", "−": "-", "=": "=", "<": "<", ">": ">",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx",
    "×": r"\times", "÷": r"\div", "±": r"\pm", "∓": r"\mp",
    "·": r"\cdot", "⋅": r"\cdot", "∘": r"\circ", "∗": r"\ast",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∮": r"\oint",
    "∂": r"\partial", "∇": r"\nabla", "∞": r"\infty", "√": r"\surd",
    "→": r"\to", "↦": r"\mapsto", "←": r"\leftarrow", "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow", "∈": r"\in", "∉": r"\notin",
    "⊂": r"\subset", "⊆": r"\subseteq", "∪": r"\cup", "∩": r"\cap",
    "∧": r"\wedge", "∨": r"\vee", "¬": r"\neg", "∀": r"\forall", "∃": r"\exists",
    "′": r"\prime", "″": r"\prime\prime", "…": r"\ldots", "⋯": r"\cdots",
    "⁢": r"\mathbin{\operatorname{InvisibleTimes}}",
    "⁣": r"\operatorname{InvisibleComma}",
    "⁡": r"\operatorname{ApplyFunction}",
    "⁤": r"\operatorname{InvisiblePlus}",
}
INVISIBLE = {"⁢": "invisible_times", "⁣": "invisible_comma", "⁡": "apply_function", "⁤": "invisible_plus"}
ID_ATTRS = {"id", "source-id", "source_id", "data-source-id"}
MATHVARIANT = {
    "normal": r"\mathrm", "bold": r"\mathbf", "italic": r"\mathit",
    "bold-italic": r"\boldsymbol", "double-struck": r"\mathbb",
    "script": r"\mathcal", "bold-script": r"\mathbcal",
    "fraktur": r"\mathfrak", "bold-fraktur": r"\mathbf",
    "monospace": r"\mathtt", "sans-serif": r"\mathsf",
}


def text_of(node: ET.Element) -> str:
    return "".join(node.itertext())


def attr(node: ET.Element, names: Iterable[str]) -> Optional[str]:
    wanted = set(names)
    for key, value in node.attrib.items():
        if local_name(key) in wanted:
            return value
    return None


def tex_text(value: str) -> str:
    replacements = {
        "\\": r"\backslash{}", "{": r"\{", "}": r"\}", "&": r"\&",
        "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
        "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
    }
    return "".join(replacements.get(char, char) for char in value)


def fence(value: str, opening: bool) -> str:
    if value in {"", "."}:
        return "."
    if value == "{":
        return r"\{"
    if value == "}":
        return r"\}"
    if value == "‖":
        return r"\|"
    if value == "|":
        return "|"
    return tex_text(value)


def canonical(node: ET.Element) -> Any:
    attributes = []
    for key, value in node.attrib.items():
        name = local_name(key)
        if name not in ID_ATTRS:
            attributes.append([name, value])
    text = node.text or ""
    if local_name(node.tag) not in {"mtext", "annotation", "annotation-xml"}:
        text = text.strip()
    tail = (node.tail or "").strip()
    return [local_name(node.tag), sorted(attributes), text, [canonical(x) for x in list(node)], tail]


def structure_hash(node: ET.Element) -> str:
    canonical_root = canonical(node)
    canonical_root[4] = ""  # tail outside the formula is not formula structure
    payload = json.dumps(canonical_root, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class Converter:
    def __init__(self, base_xpath: str):
        self.base_xpath = base_xpath
        self.warnings: List[Dict[str, str]] = []

    def warn(self, code: str, path: str, detail: str) -> None:
        self.warnings.append({"code": code, "locator": path, "detail": detail})

    def children(self, node: ET.Element, path: str, variant: Optional[str] = None) -> List[str]:
        return [self.convert(child, path + "/" + local_name(child.tag) + f"[{index}]", variant)
                for index, child in enumerate(list(node), 1)]

    def arity(self, node: ET.Element, path: str, expected: int, variant: Optional[str] = None) -> List[str]:
        values = self.children(node, path, variant)
        if len(values) != expected:
            self.warn("unexpected_arity", path,
                      f"{local_name(node.tag)} expects {expected} children; found {len(values)}")
        values.extend([""] * max(0, expected - len(values)))
        return values

    def convert(self, node: ET.Element, path: Optional[str] = None, variant: Optional[str] = None) -> str:
        path = path or self.base_xpath
        tag = local_name(node.tag)
        kids = list(node)
        variant = attr(node, {"mathvariant"}) or variant
        if tag == "math":
            return "".join(self.children(node, path, variant))
        if tag == "mrow":
            return "{" + "".join(self.children(node, path, variant)) + "}"
        if tag in {"mstyle", "mpadded", "merror"}:
            return "{" + "".join(self.children(node, path, variant)) + "}"
        if tag == "semantics":
            presentation = [x for x in kids if local_name(x.tag) not in {"annotation", "annotation-xml"}]
            if not presentation:
                self.warn("semantics_without_presentation", path, "No presentation MathML child was found")
                return r"\text{NO\_PRESENTATION\_MATHML}"
            if len(presentation) > 1:
                self.warn("multiple_semantics_presentation_children", path, "All presentation children were retained in order")
            return "".join(self.convert(x, path + "/" + local_name(x.tag) + f"[{kids.index(x)+1}]", variant) for x in presentation)
        if tag in {"annotation", "annotation-xml"}:
            return r"\text{" + tex_text(text_of(node).strip()) + "}"
        if tag in {"mi", "mn"}:
            value = text_of(node).strip()
            if tag == "mn":
                rendered = tex_text(value)
            elif value in GREEK:
                rendered = GREEK[value]
            elif len(value) > 1:
                rendered = r"\mathit{" + tex_text(value) + "}"
            else:
                rendered = tex_text(value)
            style = MATHVARIANT.get(str(variant)) if variant else None
            return style + "{" + rendered + "}" if style else rendered
        if tag == "mo":
            value = (node.text or "").strip()
            return OPERATORS.get(value, tex_text(value))
        if tag == "mtext":
            return r"\text{" + tex_text(text_of(node)) + "}"
        if tag == "ms":
            return r"\text{" + tex_text(text_of(node).strip()) + "}"
        if tag == "mspace":
            width = attr(node, {"width"})
            return r"\hspace{" + tex_text(width) + "}" if width else r"\;"
        if tag == "mfrac":
            numerator, denominator = self.arity(node, path, 2, variant)[:2]
            return r"\frac{" + numerator + "}{" + denominator + "}"
        if tag == "msub":
            base, sub = self.arity(node, path, 2, variant)[:2]
            return "{" + base + "}_{" + sub + "}"
        if tag == "msup":
            base, sup = self.arity(node, path, 2, variant)[:2]
            return "{" + base + "}^{" + sup + "}"
        if tag == "msubsup":
            base, sub, sup = self.arity(node, path, 3, variant)[:3]
            return "{" + base + "}_{" + sub + "}^{" + sup + "}"
        if tag == "munder":
            base, under = self.arity(node, path, 2, variant)[:2]
            return r"\underset{" + under + "}{" + base + "}"
        if tag == "mover":
            base, over = self.arity(node, path, 2, variant)[:2]
            return r"\overset{" + over + "}{" + base + "}"
        if tag == "munderover":
            base, under, over = self.arity(node, path, 3, variant)[:3]
            return r"\overset{" + over + r"}{\underset{" + under + "}{" + base + "}}"
        if tag == "msqrt":
            return r"\sqrt{" + "".join(self.children(node, path, variant)) + "}"
        if tag == "mroot":
            radicand, index = self.arity(node, path, 2, variant)[:2]
            return r"\sqrt[" + index + "]{" + radicand + "}"
        if tag == "mfenced":
            opening = attr(node, {"open"}) or "("
            closing = attr(node, {"close"}) or ")"
            separators = attr(node, {"separators"})
            separators = list(separators) if separators is not None else [","]
            pieces: List[str] = []
            converted = self.children(node, path, variant)
            for index, value in enumerate(converted):
                if index:
                    separator = separators[min(index - 1, len(separators) - 1)] if separators else ""
                    pieces.append(" " + tex_text(separator) + " ")
                pieces.append(value)
            return r"\left" + fence(opening, True) + "".join(pieces) + r"\right" + fence(closing, False)
        if tag == "mtable":
            rows = []
            maximum = 0
            for row_index, row in enumerate(kids, 1):
                if local_name(row.tag) != "mtr":
                    self.warn("unexpected_table_child", path, local_name(row.tag))
                cells = [self.convert(cell, path + f"/mtr[{row_index}]/{local_name(cell.tag)}[{cell_index}]", variant)
                         for cell_index, cell in enumerate(list(row), 1)]
                maximum = max(maximum, len(cells))
                rows.append(" & ".join(cells))
            return r"\begin{array}{" + "l" * maximum + "}" + r" \\ ".join(rows) + r"\end{array}"
        if tag in {"mtr", "mtd"}:
            separator = r" \\ " if tag == "mtr" else " & "
            return separator.join(self.children(node, path, variant))
        if tag == "menclose":
            notation = attr(node, {"notation"}) or "longdiv"
            content = "".join(self.children(node, path, variant))
            if notation == "box":
                return r"\boxed{" + content + "}"
            if notation == "radical":
                return r"\sqrt{" + content + "}"
            self.warn("unsupported_menclose_notation", path, notation)
            return r"\text{MENCLOSE:" + tex_text(notation) + "}{" + content + "}"
        if tag == "mphantom":
            return r"\phantom{" + "".join(self.children(node, path, variant)) + "}"
        if tag == "none":
            return "{}"
        self.warn("unknown_mathml_node", path, "Unknown tag emitted explicitly; text and children were not discarded")
        content = tex_text(node.text or "")
        for index, child in enumerate(kids, 1):
            content += self.convert(child, path + "/" + local_name(child.tag) + f"[{index}]", variant)
            content += tex_text(child.tail or "")
        return r"\text{UNKNOWN\_NODE:" + tex_text(tag) + "}{" + content + "}"


def make_tree(node: ET.Element, path: str, tokens: List[Dict[str, Any]]) -> Dict[str, Any]:
    tag = local_name(node.tag)
    value = node.text or ""
    if tag not in {"mtext", "annotation", "annotation-xml"}:
        value = value.strip()
    if tag in {"mi", "mn", "mo", "mtext"} or (not list(node) and value):
        token = {"tag": tag, "value": value, "locator": path}
        if tag == "mo" and value in INVISIBLE:
            token["invisible_operator"] = INVISIBLE[value]
        tokens.append(token)
    return {
        "tag": tag,
        "attributes": {local_name(k): v for k, v in sorted(node.attrib.items())},
        "text": value,
        "tail": node.tail or "",
        "locator": path,
        "children": [make_tree(child, path + "/" + local_name(child.tag) + f"[{index}]", tokens)
                     for index, child in enumerate(list(node), 1)],
    }


def extract_formulas(record: Dict[str, Any], file_index: int) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    actual = Path(record["actual_path"])
    root = parse_xml(actual)
    formulas: List[Dict[str, Any]] = []

    def walk(node: ET.Element, ancestors: List[Tuple[ET.Element, str]], path: str) -> None:
        if local_name(node.tag) == "math":
            source_node: Optional[ET.Element] = None
            if attr(node, ID_ATTRS):
                source_node = node
            else:
                for ancestor, _ in reversed(ancestors):
                    if local_name(ancestor.tag) in {"disp-formula", "inline-formula"} and attr(ancestor, ID_ATTRS):
                        source_node = ancestor
                        break
            source_id = attr(source_node, ID_ATTRS) if source_node is not None else None
            number = None
            formula_containers = [node] + [x[0] for x in reversed(ancestors)
                                           if local_name(x[0].tag) in {"disp-formula", "inline-formula"}]
            for container in formula_containers:
                for child in list(container):
                    if local_name(child.tag) == "label":
                        number = text_of(child).strip()
                        break
                if number:
                    break
            converter = Converter(path)
            latex = converter.convert(node)
            tokens: List[Dict[str, Any]] = []
            tree = make_tree(node, path, tokens)
            occurrences = []
            for index, token in enumerate([x for x in tokens if x["tag"] == "mi"], 1):
                occurrences.append({
                    "occurrence": index,
                    "symbol": token["value"],
                    "kind": "identifier_occurrence_not_a_definition",
                    "latex": GREEK.get(token["value"], tex_text(token["value"])),
                    "locator": token["locator"],
                })
            annotations = [{"tag": local_name(x.tag), "encoding": attr(x, {"encoding"}),
                            "text": text_of(x).strip()}
                           for x in node.iter() if local_name(x.tag) in {"annotation", "annotation-xml"}]
            ancestor_locators = []
            for ancestor, ancestor_path in ancestors:
                item = {"tag": local_name(ancestor.tag), "xpath": ancestor_path}
                for name in ("id", "page", "page-number", "paragraph", "para-id", "sec-type"):
                    found = attr(ancestor, {name})
                    if found is not None:
                        item[name] = found
                ancestor_locators.append(item)
            formulas.append({
                "formula_index": len(formulas),
                "file_index": file_index,
                "source_id": source_id,
                "formula_number": number,
                "structure_hash": structure_hash(node),
                "source_locator": {
                    "artifact_path": record["declared_path"],
                    "actual_path": record["actual_path"],
                    "artifact_sha256": record["sha256"],
                    "xpath": path,
                    "source_id": source_id,
                    "formula_number": number,
                    "ancestors": ancestor_locators,
                },
                "latex": latex,
                "tokens": tokens,
                "structured_tree": tree,
                "symbol_occurrences": occurrences,
                "annotations": annotations,
                "mathml": ET.tostring(node, encoding="unicode"),
                "context_candidates": context_candidates(node, root, record),
                "warnings": converter.warnings,
            })
            return  # Nested annotation representations are not independent display formulas.
        counts: Dict[str, int] = defaultdict(int)
        for child in list(node):
            tag = local_name(child.tag)
            counts[tag] += 1
            walk(child, ancestors + [(node, path)], path + "/" + tag + f"[{counts[tag]}]")

    walk(root, [], "/" + local_name(root.tag) + "[1]")
    source = {
        "file_index": file_index,
        "declared_path": record["declared_path"],
        "actual_path": record["actual_path"],
        "sha256": record["sha256"],
        "bytes": record.get("bytes"),
        "root": local_name(root.tag),
        "formula_count": len(formulas),
        "role": "unassigned",
    }
    return source, formulas


def ref(formula: Dict[str, Any]) -> Dict[str, Any]:
    return {"file_index": formula["file_index"], "formula_index": formula["formula_index"],
            "source_id": formula["source_id"], "structure_hash": formula["structure_hash"],
            "xpath": formula["source_locator"]["xpath"]}


def can_cover(container: Sequence[Dict[str, Any]], candidate: Sequence[Dict[str, Any]]) -> bool:
    for item in candidate:
        if item["source_id"]:
            if not any(x["source_id"] == item["source_id"] for x in container):
                return False
        else:
            matches = [x for x in container if not x["source_id"] and x["structure_hash"] == item["structure_hash"]]
            if len(matches) != 1:
                return False
    return True


def duplicates(formulas: Sequence[Dict[str, Any]], file_index: int) -> List[Dict[str, Any]]:
    groups = []
    for kind in ("source_id", "structure_hash"):
        values: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for formula in formulas:
            if formula[kind]:
                values[str(formula[kind])].append(formula)
        for value, items in values.items():
            if len(items) > 1:
                groups.append({"file_index": file_index, "kind": kind, "value": value,
                               "formulas": [ref(x) for x in items]})
    return groups


def compare(publisher: Sequence[Dict[str, Any]], derived: Sequence[Dict[str, Any]],
            publisher_index: int, derived_index: int) -> Dict[str, Any]:
    matched = []
    missing = []
    ambiguous = []
    for p in publisher:
        candidates: List[Dict[str, Any]] = []
        method = None
        if p["source_id"]:
            candidates = [d for d in derived if d["source_id"] == p["source_id"]]
            method = "source_id"
        else:
            candidates = [d for d in derived if not d["source_id"] and d["structure_hash"] == p["structure_hash"]]
            method = "unique_structure_hash_no_source_id"
            if len(candidates) != 1:
                ambiguous.append({"publisher": ref(p), "candidate_count": len(candidates),
                                  "reason": "No arbitrary positional or fuzzy match was made"})
                candidates = []
        if candidates:
            matched.append({"publisher": ref(p), "derived": [ref(x) for x in candidates], "method": method})
        else:
            item = {"publisher": ref(p), "reason": "source_id_absent_from_derived" if p["source_id"] else "no_unique_structure_match"}
            hash_candidates = [ref(d) for d in derived if d["structure_hash"] == p["structure_hash"]]
            if hash_candidates:
                item["same_structure_different_or_missing_id"] = hash_candidates
            missing.append(item)
    orphans = []
    for d in derived:
        if d["source_id"]:
            candidates = [p for p in publisher if p["source_id"] == d["source_id"]]
        else:
            candidates = [p for p in publisher if not p["source_id"] and p["structure_hash"] == d["structure_hash"]]
            if len(candidates) != 1:
                candidates = []
        if not candidates:
            item = {"derived": ref(d), "reason": "derived_source_id_absent_from_publisher" if d["source_id"] else "no_unique_publisher_structure_match"}
            same_hash = [ref(p) for p in publisher if p["structure_hash"] == d["structure_hash"]]
            if same_hash:
                item["same_structure_different_or_missing_id"] = same_hash
            orphans.append(item)
    mismatches = []
    for p in publisher:
        if p["source_id"]:
            for d in derived:
                if d["source_id"] == p["source_id"] and d["structure_hash"] != p["structure_hash"]:
                    mismatches.append({"source_id": p["source_id"], "publisher": ref(p), "derived": ref(d)})
    return {
        "status": "compared",
        "publisher_file_index": publisher_index,
        "derived_file_index": derived_index,
        "publisher_formula_count": len(publisher),
        "derived_formula_count": len(derived),
        "matched_count": len(matched),
        "matched": matched,
        "missing_from_source_formulas": missing,
        "publisher_only": missing,
        "orphan_source_formulas": orphans,
        "structure_mismatches_for_same_source_id": mismatches,
        "ambiguous_unmatched": ambiguous,
        "duplicate_groups": duplicates(publisher, publisher_index) + duplicates(derived, derived_index),
        "matching_rule": "Source ID first; only a unique exact structure hash may match formulas lacking IDs. No positional/fuzzy identity claims.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    manifest_path = args.manifest.resolve()
    manifest = read_json(manifest_path)
    output = args.output or Path(manifest["work_dir"]) / "formula_catalog.json"
    parse_failures = [x for x in manifest["artifacts"] if x.get("xml", {}).get("parse_error")]
    if parse_failures:
        messages = [x["declared_path"] + ": " + x["xml"]["parse_error"] for x in parse_failures]
        catalog = {"case_id": manifest["case_id"], "status": "failed", "errors": messages,
                   "source_files": [], "formulas": [], "comparison": {"status": "failed"}}
        write_json(output, catalog)
        update_early_result(manifest_path, {
            "status": choose_status("failed", manifest["status_enum"]),
            "uncertainties": messages,
            "formula_catalog": str(output),
        }, {"stage": "extract", "change": "xml_parse_failed", "errors": messages})
        for message in messages:
            print(message, file=sys.stderr)
        return 2

    records = [x for x in manifest["artifacts"] if x.get("exists") and x.get("xml", {}).get("math_count", 0) > 0]
    sources: List[Dict[str, Any]] = []
    formulas: List[Dict[str, Any]] = []
    try:
        for record in records:
            source, extracted = extract_formulas(record, len(sources))
            sources.append(source)
            formulas.extend(extracted)
    except (ET.ParseError, OSError, KeyError) as exc:
        message = "XML extraction failed: " + str(exc)
        catalog = {"case_id": manifest["case_id"], "status": "failed", "errors": [message],
                   "source_files": sources, "formulas": formulas, "comparison": {"status": "failed"}}
        write_json(output, catalog)
        update_early_result(manifest_path, {"status": choose_status("failed", manifest["status_enum"]),
                                            "uncertainties": [message], "formula_catalog": str(output)},
                            {"stage": "extract", "change": "xml_parse_failed", "detail": message})
        print(message, file=sys.stderr)
        return 2

    warnings: List[Dict[str, Any]] = []
    for item in manifest.get("artifacts", []):
        if not item.get("exists"):
            warnings.append({"code": "missing_declared_artifact",
                             "detail": "Declared artifact is not resolvable: " + str(item.get("declared_path"))})
    for formula in formulas:
        warnings.extend({"source_id": formula["source_id"], **item} for item in formula["warnings"])
    publisher_index = None
    derived_index = None
    comparison: Dict[str, Any]
    if not sources:
        status = "insufficient_evidence"
        comparison = {"status": "not_applicable_no_formula_representation"}
        warnings.append({"code": "no_formula_material", "detail": "No formulas were extracted; no reverse engineering or zero substitution is permitted."})
    elif len(sources) == 1:
        status = "partial"
        sources[0]["role"] = "unpaired_formula_source"
        publisher_index = 0
        comparison = {"status": "not_comparable_missing_second_formula_file"}
        warnings.append({"code": "unpaired_formula_source", "detail": "A publisher/derived subset audit needs two structurally related formula files."})
    else:
        pairs = []
        for i in range(len(sources)):
            for j in range(len(sources)):
                if i == j:
                    continue
                p = [x for x in formulas if x["file_index"] == i]
                d = [x for x in formulas if x["file_index"] == j]
                if len(p) > len(d) and can_cover(p, d):
                    pairs.append((i, j))
        if len(pairs) == 1:
            publisher_index, derived_index = pairs[0]
            sources[publisher_index]["role"] = "publisher_source_by_structural_superset"
            sources[derived_index]["role"] = "derived_source_formula_subset"
            comparison = compare([x for x in formulas if x["file_index"] == publisher_index],
                                 [x for x in formulas if x["file_index"] == derived_index],
                                 publisher_index, derived_index)
            status = "extracted"
        else:
            status = "partial"
            comparison = {"status": "publisher_and_subset_roles_not_structurally_resolvable",
                          "candidate_pair_count": len(pairs)}
            warnings.append({"code": "ambiguous_formula_file_roles",
                             "detail": "File labels were not used to guess publisher/subset roles; no unique strict structural superset pair was found."})
            if len(sources) > 2:
                warnings.append({"code": "additional_formula_files", "detail": "This compact auditor compares one unambiguous publisher/subset pair; all files remain cataloged."})
    if status == "extracted" and any(x.get("code") == "missing_declared_artifact" for x in warnings):
        status = "partial"

    catalog = {
        "case_id": manifest["case_id"],
        "synthetic": manifest.get("synthetic", False),
        "status": status,
        "source_files": sources,
        "formula_count": len(formulas),
        "formulas": formulas,
        "publisher_file_index": publisher_index,
        "derived_file_index": derived_index,
        "comparison": comparison,
        "warnings": warnings,
        "visual_confirmation": "not_performed_mathml_only",
    }
    write_json(output, catalog)
    requested = "insufficient_evidence" if not sources else "partial"
    uncertainties = [x["detail"] for x in warnings]
    uncertainties.append("Final evidence-grounded definitions and contract validation remain pending." if sources
                         else "No formula-level interpretation is possible from the declared materials.")
    update_early_result(manifest_path, {
        "status": choose_status(requested, manifest["status_enum"]),
        "uncertainties": uncertainties,
        "formula_catalog": str(output),
    }, {"stage": "extract", "change": "wrote_formula_catalog", "formula_count": len(formulas),
        "catalog_status": status, "output": str(output)})
    print("formula_catalog=" + str(output))
    print("catalog_status=" + status)
    print("formula_count=" + str(len(formulas)))
    if isinstance(comparison, dict):
        print("missing_from_source_formulas=" + str(len(comparison.get("missing_from_source_formulas", []))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
