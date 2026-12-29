#!/usr/bin/env python3
"""Small stdlib XML context and evidence helpers shared by extraction/finalize."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

from forensics_common import forbidden_xml_declarations, local_name

BLOCK_TAGS = {"p", "caption", "fig", "table-wrap", "sec", "div", "list-item", "fn"}


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def node_text(node: ET.Element) -> str:
    return normalize_text("".join(node.itertext()))


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def parse_xml(path: Path) -> ET.Element:
    if forbidden_xml_declarations(path):
        raise ET.ParseError("ENTITY declarations are not accepted; external DOCTYPE is allowed")
    return ET.parse(str(path)).getroot()


def xml_paths(root: ET.Element) -> Tuple[Dict[ET.Element, str], Dict[ET.Element, ET.Element]]:
    paths: Dict[ET.Element, str] = {}
    parents: Dict[ET.Element, ET.Element] = {}

    def walk(node: ET.Element, current: str) -> None:
        paths[node] = current
        counts: Dict[str, int] = {}
        for child in list(node):
            tag = local_name(child.tag)
            counts[tag] = counts.get(tag, 0) + 1
            parents[child] = node
            walk(child, current + "/" + tag + f"[{counts[tag]}]")

    walk(root, "/" + local_name(root.tag) + "[1]")
    return paths, parents


def element_at_xpath(root: ET.Element, xpath: str) -> Optional[ET.Element]:
    """Resolve the absolute, element-only XPath form emitted by this Skill."""
    if not isinstance(xpath, str) or not xpath.startswith("/"):
        return None
    parts = [part for part in xpath.split("/") if part]
    if not parts:
        return root
    first = re.fullmatch(r"([A-Za-z_][\w.:-]*)\[(\d+)\]", parts[0])
    if not first or local_name(root.tag) != first.group(1):
        return None
    node = root
    for part in parts[1:]:
        match = re.fullmatch(r"([A-Za-z_][\w.:-]*)\[(\d+)\]", part)
        if not match:
            return None
        tag, index = match.group(1), int(match.group(2))
        candidates = [child for child in list(node) if local_name(child.tag) == tag]
        if index < 1 or index > len(candidates):
            return None
        node = candidates[index - 1]
    return node


def _locator_fields(node: ET.Element, path: str) -> Dict[str, Any]:
    fields: Dict[str, Any] = {"xpath": path, "tag": local_name(node.tag)}
    for key, value in node.attrib.items():
        name = local_name(key)
        if name in {"id", "page", "page-number", "paragraph", "para-id", "sec-type"}:
            fields[name] = value
    return fields


def context_candidates(math_node: ET.Element, root: ET.Element, record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return nearby prose blocks with exact XPath/text hashes; never definitions."""
    paths, parents = xml_paths(root)
    ordered = sorted(paths, key=paths.get)
    position = {node: index for index, node in enumerate(ordered)}
    candidates: List[Tuple[int, int, ET.Element, str]] = []

    ancestor = parents.get(math_node)
    while ancestor is not None:
        if local_name(ancestor.tag) in BLOCK_TAGS:
            candidates.append((0, position[ancestor], ancestor, "enclosing_block"))
            if local_name(ancestor.tag) in {"p", "caption", "fig", "table-wrap"}:
                break
        ancestor = parents.get(ancestor)

    # Display formulas usually live between prose paragraphs. Walk past layout
    # wrappers to collect the nearest two textual siblings on either side.
    base = math_node
    while base in parents and local_name(parents[base].tag) in {"mrow", "semantics", "disp-formula", "inline-formula"}:
        base = parents[base]
    parent = parents.get(base)
    if parent is not None:
        siblings = list(parent)
        index = siblings.index(base)
        before: List[ET.Element] = []
        for sibling in reversed(siblings[:index]):
            if local_name(sibling.tag) in BLOCK_TAGS:
                before.append(sibling)
                if len(before) == 2:
                    break
        after: List[ET.Element] = []
        for sibling in siblings[index + 1:]:
            if local_name(sibling.tag) in BLOCK_TAGS:
                after.append(sibling)
                if len(after) == 2:
                    break
        for offset, sibling in enumerate(reversed(before), 1):
            candidates.append((1, position[sibling], sibling, "previous_sibling_%d" % offset))
        for offset, sibling in enumerate(after, 1):
            candidates.append((2, position[sibling], sibling, "next_sibling_%d" % offset))

    seen = set()
    output: List[Dict[str, Any]] = []
    for _, _, node, relation in sorted(candidates, key=lambda item: (item[0], item[1])):
        text = node_text(node)
        if not text or node in seen:
            continue
        seen.add(node)
        item = _locator_fields(node, paths[node])
        item.update({
            "relation": relation,
            "text": text[:1600],
            "text_truncated": len(text) > 1600,
            "text_sha256": text_sha256(text),
            "artifact_path": record["declared_path"],
            "artifact_sha256": record["sha256"],
            "evidence_kind": "context_candidate_not_a_definition",
        })
        output.append(item)
    return output
