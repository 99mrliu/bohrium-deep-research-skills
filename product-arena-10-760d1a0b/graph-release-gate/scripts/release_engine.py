#!/usr/bin/env python3
"""Deterministic, evidence-checked graph release transactions. Standard library only."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True
SCHEMA_VERSION = "1.0"
MATERIAL_NAMES = ("material.json", "primary-material.json", "secondary-material.json")
IDENTITY_KEYS = {
    "sample_id", "specimen_id", "physical_sample", "physical_sample_id",
    "model_instance", "model_instance_id", "dataset_instance_id", "condition_id",
}


class ReleaseError(Exception):
    pass


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n")


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def contract_schema(contract: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (field schemas, JSON-schema-like contract) for supported contract forms."""
    if isinstance(contract, list):
        fields: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str):
                fields[item] = {}
            elif isinstance(item, dict):
                name = next((item.get(k) for k in ("name", "key", "field", "id") if isinstance(item.get(k), str)), None)
                if name:
                    fields[name] = item.get("schema", item)
        return fields, {"type": "object", "properties": fields}
    if not isinstance(contract, dict):
        return {}, {"type": "object", "properties": {}}
    if "fields" in contract:
        raw = contract["fields"]
        if isinstance(raw, list):
            fields = {}
            for item in raw:
                if isinstance(item, str):
                    fields[item] = {}
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    fields[item["name"]] = item.get("schema", item)
        elif isinstance(raw, dict):
            fields = {str(k): (v if isinstance(v, dict) else {}) for k, v in raw.items()}
        else:
            fields = {}
        return fields, {"type": "object", "properties": fields}
    if isinstance(contract.get("properties"), dict):
        fields = dict(contract["properties"])
        for name in contract.get("required", []) if isinstance(contract.get("required"), list) else []:
            if isinstance(name, str):
                fields.setdefault(name, {})
        return fields, contract
    # A direct dict mapping output field names to schemas is also accepted.
    known = {"fields", "properties", "required", "type", "$schema", "description", "title", "additionalProperties"}
    fields = {}
    if not known.intersection(contract):
        for key, value in contract.items():
            fields[str(key)] = {"type": value} if isinstance(value, str) else (value if isinstance(value, dict) else {})
    for name in contract.get("required", []) if isinstance(contract.get("required"), list) else []:
        if isinstance(name, str):
            fields.setdefault(name, {})
    return fields, {"type": "object", "properties": fields}


def default_for_schema(name: str, schema: Any) -> Any:
    schema = schema if isinstance(schema, dict) else {}
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((x for x in kind if x != "null"), kind[0] if kind else None)
    if kind == "array" or name in {"sources", "evidence", "queries", "change_log", "uncertainty", "warnings"}:
        return []
    if kind == "object" or name in {"artifacts", "quality_gates", "graph", "release_graph"}:
        return {}
    if kind == "boolean":
        return False
    return "" if kind == "string" else None


def partial_result(case_id: Any, contract: Any) -> dict[str, Any]:
    fields, _ = contract_schema(contract)
    result = {name: default_for_schema(name, schema) for name, schema in fields.items()}
    result.update({
        "case_id": case_id,
        "status": "partial",
        "phase": "initialized",
        "errors": [],
        "warnings": [],
        "uncertainty": ["Release has not passed all quality gates."],
        "artifacts": {},
    })
    # Mandatory runtime fields win even if a custom contract uses different defaults.
    result["case_id"] = case_id
    result["status"] = "partial"
    return result


def material_paths(input_dir: Path) -> list[Path]:
    paths = [input_dir / name for name in MATERIAL_NAMES if (input_dir / name).is_file()]
    if paths:
        return paths
    return sorted(p for p in input_dir.rglob("*.json") if p.name != "case.json" and p.is_file())


def extract_segments(value: Any, origin: str) -> list[dict[str, str]]:
    """Extract actual source_id + paragraph_id + text triples without inventing locators."""
    found: list[dict[str, str]] = []

    def walk(obj: Any, inherited_source: str | None) -> None:
        if isinstance(obj, list):
            for child in obj:
                walk(child, inherited_source)
            return
        if not isinstance(obj, dict):
            return
        local_source = obj.get("source_id", inherited_source)
        if local_source is not None and not isinstance(local_source, str):
            local_source = str(local_source)
        paragraph_id = obj.get("paragraph_id")
        text = obj.get("text")
        if paragraph_id is not None and isinstance(text, str) and isinstance(local_source, str):
            found.append({
                "source_id": local_source,
                "paragraph_id": str(paragraph_id),
                "text": text,
                "origin": origin,
            })
        for key, child in obj.items():
            if key not in {"text"}:
                walk(child, local_source)

    walk(value, None)
    return found


def build_catalog(input_dir: Path) -> tuple[dict[str, Any], list[str]]:
    segments: list[dict[str, str]] = []
    errors: list[str] = []
    files = material_paths(input_dir)
    if not files:
        errors.append("No material.json, primary-material.json, or secondary-material.json found.")
    seen = set()
    for path in files:
        try:
            data = read_json(path)
        except Exception as exc:
            errors.append(f"Cannot parse {path.name}: {exc}")
            continue
        for segment in extract_segments(data, path.name):
            key = (segment["source_id"], segment["paragraph_id"], segment["text"])
            if key not in seen:
                seen.add(key)
                segments.append(segment)
    if not segments:
        errors.append("No source_id + paragraph_id + text paragraphs could be parsed from actual materials.")
    sources = sorted({s["source_id"] for s in segments})
    return {"schema_version": SCHEMA_VERSION, "segments": segments, "sources": sources}, errors


def graph_template(name: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "graph_role": name,
        "_instructions": [
            "Agent must read both actual papers and replace the empty arrays.",
            "Every node/edge needs a stable local id and exact evidence: source_id, paragraph_id, quote.",
            "Edges use directed source/target, relation type, conditions, and source-specific assertion attributes.",
        ],
        "nodes": [],
        "edges": [],
        "conflicts": [],
    }


def decisions_template() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "_instructions": [
            "Exactly one decision per incoming node: add, merge, keep_distinct, or defer.",
            "merge requires an explicit baseline target_id, rationale, and exact evidence covering both source identities.",
            "Same-label keep_distinct also requires the compared baseline target_id and exact evidence from both papers; otherwise the decision is rejected.",
            "Same labels are insufficient: distinct samples, model instances, datasets, or conditions must remain distinct.",
        ],
        "decisions": [],
    }


def queries_template() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "_instructions": [
            "Provide at least three find/neighbors/path/evidence queries; mark regression queries.",
            "At least three release results must be non-empty and contain exact evidence; additional empty queries require explanations.",
            "Every query is executed on baseline and release; new-node queries may have before=0.",
        ],
        "queries": [
            {"id": "Q1_FIND", "type": "find", "description": "Replace: find a baseline concept",
             "match": {"label_contains": "REPLACE"}, "regression": True},
            {"id": "Q2_NEIGHBORS", "type": "neighbors", "description": "Replace: inspect directed neighbors",
             "node_id": "REPLACE_BASELINE_NODE", "direction": "both", "depth": 1, "regression": True},
            {"id": "Q3_EVIDENCE", "type": "evidence", "description": "Replace: return exact supporting quotes",
             "node_id": "REPLACE_BASELINE_NODE", "regression": True},
        ],
    }


def command_init(args: argparse.Namespace) -> int:
    input_dir = Path(args.input_dir).resolve()
    work = Path(args.work_dir).resolve()
    output = Path(args.output_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case: dict[str, Any] = {}
    errors: list[str] = []
    try:
        loaded = read_json(input_dir / "case.json")
        if not isinstance(loaded, dict):
            raise ReleaseError("case.json root must be an object")
        case = loaded
    except Exception as exc:
        errors.append(f"Cannot read case.json: {exc}")
    case_id = case.get("case_id")
    contract = case.get("output_contract", {})
    result = partial_result(case_id, contract)
    result["errors"] = list(errors)
    result["phase"] = "early_partial"
    # This is deliberately the first case-derived deliverable write.
    write_json(output / "result.json", result)
    try:
        task_text = (input_dir / "task.md").read_text(encoding="utf-8")
        if not task_text.strip():
            errors.append("task.md is empty.")
    except Exception as exc:
        errors.append(f"Cannot read task.md: {exc}")
    catalog, catalog_errors = build_catalog(input_dir)
    errors.extend(catalog_errors)
    write_json(work / "evidence_catalog.json", catalog)
    write_json(work / "base_graph.json", graph_template("baseline"))
    write_json(work / "incoming.json", graph_template("incoming"))
    write_json(work / "decisions.json", decisions_template())
    write_json(work / "queries.json", queries_template())
    context = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "output_contract": contract,
        "input_dir": str(input_dir),
        "output_dir": str(output),
        "task_file": str(input_dir / "task.md"),
        "material_files": [p.name for p in material_paths(input_dir)],
        "catalog_segments": len(catalog["segments"]),
        "notice": case.get("synthetic_notice"),
    }
    write_json(work / "context.json", context)
    result["phase"] = "awaiting_agent_transactions"
    result["errors"] = errors
    result["sources"] = catalog["sources"]
    result["uncertainty"] = ["Templates are not a release; Agent extraction and release validation remain."]
    result["artifacts"] = {"work_dir": str(work), "evidence_catalog": str(work / "evidence_catalog.json")}
    if case.get("synthetic_notice"):
        result["notice"] = case["synthetic_notice"]
    write_json(output / "result.json", result)
    print(json.dumps({"command": "init", "status": "partial", "case_id": case_id,
                      "segments": len(catalog["segments"]), "errors": errors}, ensure_ascii=False))
    return 2 if errors else 0


def nodes_by_id(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items = graph.get("nodes", [])
    if not isinstance(items, list):
        return {}
    return {n.get("id"): n for n in items if isinstance(n, dict) and isinstance(n.get("id"), str)}


def edges_by_id(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items = graph.get("edges", [])
    if not isinstance(items, list):
        return {}
    return {e.get("id"): e for e in items if isinstance(e, dict) and isinstance(e.get("id"), str)}


def evidence_valid(evidence: Any, segment_index: dict[tuple[str, str], list[str]]) -> tuple[bool, str]:
    if not isinstance(evidence, list) or not evidence:
        return False, "evidence must be a non-empty array"
    for item in evidence:
        if not isinstance(item, dict):
            return False, "evidence item must be an object"
        source_id, paragraph_id, quote = item.get("source_id"), item.get("paragraph_id"), item.get("quote")
        if not all(isinstance(x, str) and x for x in (source_id, paragraph_id, quote)):
            return False, "source_id, paragraph_id, and quote must be non-empty strings"
        if len(quote) > 500:
            return False, "quote exceeds 500 characters; use a short exact quote"
        texts = segment_index.get((source_id, paragraph_id), [])
        if not texts:
            return False, f"unknown evidence locator {source_id}/{paragraph_id}"
        if not any(quote in text for text in texts):
            return False, f"quote is not an exact substring at {source_id}/{paragraph_id}"
    return True, "exact"


def all_graph_evidence(graph: dict[str, Any], index: dict[tuple[str, str], list[str]], label: str) -> list[str]:
    problems = []
    for kind in ("nodes", "edges"):
        for obj in graph.get(kind, []):
            if not isinstance(obj, dict):
                problems.append(f"{label}.{kind} contains a non-object")
                continue
            ok, detail = evidence_valid(obj.get("evidence"), index)
            if not ok:
                problems.append(f"{label}.{kind}.{obj.get('id', '?')}: {detail}")
    return problems


def source_attribute_values(node: dict[str, Any]) -> dict[str, set[str]]:
    values: dict[str, set[str]] = {}
    attrs = node.get("source_attributes", [])
    if isinstance(attrs, list):
        for record in attrs:
            if not isinstance(record, dict) or not isinstance(record.get("attributes"), dict):
                continue
            for key, value in record["attributes"].items():
                if key in IDENTITY_KEYS and value not in (None, ""):
                    values.setdefault(key, set()).add(canonical(value))
    return values


def identity_conflict(base: dict[str, Any], incoming: dict[str, Any]) -> str | None:
    left, right = source_attribute_values(base), source_attribute_values(incoming)
    for key in sorted(set(left) & set(right)):
        if left[key] and right[key] and not (left[key] & right[key]):
            return f"conflicting source-specific identity attribute {key}: {sorted(left[key])} vs {sorted(right[key])}"
    return None


def unique_extend(items: list[Any], additions: list[Any]) -> list[Any]:
    result = copy.deepcopy(items) if isinstance(items, list) else []
    seen = {canonical(x) for x in result}
    for addition in additions:
        key = canonical(addition)
        if key not in seen:
            seen.add(key)
            result.append(copy.deepcopy(addition))
    return result


def merge_node(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    merged["aliases"] = unique_extend(base.get("aliases", []), [incoming.get("label")] + incoming.get("aliases", []))
    merged["aliases"] = [x for x in merged["aliases"] if isinstance(x, str) and x and x != merged.get("label")]
    merged["evidence"] = unique_extend(base.get("evidence", []), incoming.get("evidence", []))
    merged["source_attributes"] = unique_extend(base.get("source_attributes", []), incoming.get("source_attributes", []))
    # Incoming top-level attributes are quarantined per source, never used to overwrite baseline values.
    if isinstance(incoming.get("attributes"), dict):
        records = []
        for ev in incoming.get("evidence", []):
            records.append({"source_id": ev.get("source_id"), "paragraph_id": ev.get("paragraph_id"),
                            "attributes": copy.deepcopy(incoming["attributes"])})
        merged["source_attributes"] = unique_extend(merged["source_attributes"], records)
    merged.setdefault("merge_history", []).append(incoming.get("id"))
    return merged


def new_identifier(incoming_id: str, action: str, occupied: set[str]) -> str:
    length = 16
    while True:
        digest = hashlib.sha256(f"graph-release-gate\0{action}\0{incoming_id}".encode("utf-8")).hexdigest()[:length]
        candidate = "N_" + digest.upper()
        if candidate not in occupied:
            return candidate
        length += 2


def normalize_new_node(node: dict[str, Any], new_id: str) -> dict[str, Any]:
    result = copy.deepcopy(node)
    result["id"] = new_id
    result["origin_incoming_id"] = node.get("id")
    result.pop("_instructions", None)
    return result


def evidence_source_ids(items: Any) -> set[str]:
    if not isinstance(items, list):
        return set()
    return {item.get("source_id") for item in items
            if isinstance(item, dict) and isinstance(item.get("source_id"), str)}


def node_name_keys(node: dict[str, Any]) -> set[str]:
    labels = [node.get("label", "")] + (node.get("aliases", []) if isinstance(node.get("aliases"), list) else [])
    return {str(label).strip().casefold() for label in labels if str(label).strip()}


def keep_distinct_problem(decision: dict[str, Any], base_nodes: dict[str, dict[str, Any]],
                          incoming_node: dict[str, Any], index: dict[tuple[str, str], list[str]]) -> str | None:
    ok, detail = evidence_valid(decision.get("evidence"), index)
    if not ok:
        return f"invalid keep_distinct evidence: {detail}"
    target_id = decision.get("target_id")
    target = base_nodes.get(target_id) if isinstance(target_id, str) else None
    incoming_names = node_name_keys(incoming_node)
    same_name_ids = [node_id for node_id, node in base_nodes.items()
                     if incoming_names.intersection(node_name_keys(node))]
    if same_name_ids and target is None:
        return "keep_distinct needs target_id naming the compared same-label baseline node: " + ", ".join(sorted(same_name_ids))
    if isinstance(target_id, str) and target is None:
        return "keep_distinct target_id must reference an existing baseline node"
    if target is not None:
        decision_sources = evidence_source_ids(decision.get("evidence"))
        target_sources = evidence_source_ids(target.get("evidence"))
        incoming_sources = evidence_source_ids(incoming_node.get("evidence"))
        if target_sources and not target_sources.intersection(decision_sources):
            return "keep_distinct evidence does not cover the baseline comparison source"
        if incoming_sources and not incoming_sources.intersection(decision_sources):
            return "keep_distinct evidence does not cover the incoming source"
    return None


def check_graph_shape(graph: Any, label: str) -> list[str]:
    problems = []
    if not isinstance(graph, dict):
        return [f"{label} root must be an object"]
    for kind in ("nodes", "edges"):
        if not isinstance(graph.get(kind), list):
            problems.append(f"{label}.{kind} must be an array")
            return problems
        seen = set()
        for obj in graph[kind]:
            if not isinstance(obj, dict) or not isinstance(obj.get("id"), str) or not obj.get("id"):
                problems.append(f"{label}.{kind} has missing/invalid id")
                continue
            if obj["id"] in seen:
                problems.append(f"{label}.{kind} duplicate id {obj['id']}")
            seen.add(obj["id"])
            if kind == "nodes":
                if not isinstance(obj.get("label"), str) or not obj.get("label"):
                    problems.append(f"{label} node {obj['id']} needs label")
            else:
                if not all(isinstance(obj.get(k), str) and obj.get(k) for k in ("source", "target", "type", "conditions")):
                    problems.append(f"{label} edge {obj['id']} needs source, target, type, and conditions")
    ids = set(nodes_by_id(graph))
    for edge in graph.get("edges", []):
        if isinstance(edge, dict) and (edge.get("source") not in ids or edge.get("target") not in ids):
            problems.append(f"{label} edge {edge.get('id')} is dangling")
    return problems


def evidence_records(subgraph: dict[str, Any]) -> list[dict[str, Any]]:
    records = []
    for kind, owner in (("node", "nodes"), ("edge", "edges")):
        for obj in subgraph[owner]:
            for ev in obj.get("evidence", []):
                records.append({"owner_type": kind, "owner_id": obj["id"], **copy.deepcopy(ev)})
    return records


def empty_subgraph() -> dict[str, list[Any]]:
    return {"nodes": [], "edges": []}


def resolve_node(graph: dict[str, Any], query: dict[str, Any], mapping: dict[str, str], prefix: str) -> str | None:
    direct = query.get("node_id") or query.get(prefix)
    if isinstance(direct, str):
        return direct
    incoming = query.get("incoming_node_id")
    if isinstance(incoming, str):
        return mapping.get(incoming)
    return None


def execute_query(graph: dict[str, Any], query: dict[str, Any], mapping: dict[str, str], is_release: bool) -> dict[str, Any]:
    nodes, edges = nodes_by_id(graph), edges_by_id(graph)
    selected_nodes: set[str] = set()
    selected_edges: set[str] = set()
    explanation = ""
    kind = query.get("type")
    if kind == "find":
        match = query.get("match")
        if not isinstance(match, dict) or not match:
            raise ReleaseError("find requires a non-empty match object")
        if set(match) - {"id", "type", "label", "label_contains", "alias"}:
            raise ReleaseError("find match contains an unsupported predicate")
        for node_id, node in nodes.items():
            if "id" in match and node_id != match["id"]:
                continue
            if "type" in match and node.get("type") != match["type"]:
                continue
            if "label" in match and node.get("label", "").casefold() != str(match["label"]).casefold():
                continue
            if "label_contains" in match:
                haystack = "\n".join([node.get("label", "")] + node.get("aliases", [])).casefold()
                if str(match["label_contains"]).casefold() not in haystack:
                    continue
            if "alias" in match and str(match["alias"]).casefold() not in {str(x).casefold() for x in node.get("aliases", [])}:
                continue
            selected_nodes.add(node_id)
        if not selected_nodes:
            explanation = "No node satisfied every find predicate."
    elif kind == "neighbors":
        start = resolve_node(graph, query, mapping, "node_id")
        if start not in nodes:
            explanation = "Start node is absent (allowed for a new-node baseline query)." if not is_release else "Start node is absent."
        else:
            depth = query.get("depth", 1)
            if not isinstance(depth, int) or depth < 1 or depth > 8:
                raise ReleaseError("neighbors depth must be an integer from 1 to 8")
            direction = query.get("direction", "both")
            if direction not in {"in", "out", "both"}:
                raise ReleaseError("neighbors direction must be in, out, or both")
            selected_nodes.add(start)
            frontier = {start}
            for _ in range(depth):
                next_frontier = set()
                for edge_id, edge in edges.items():
                    source, target = edge.get("source"), edge.get("target")
                    hit = ((direction in {"out", "both"} and source in frontier) or
                           (direction in {"in", "both"} and target in frontier))
                    if hit:
                        selected_edges.add(edge_id)
                        selected_nodes.update([source, target])
                        next_frontier.update([source, target])
                frontier = next_frontier
                if not frontier:
                    break
            if not selected_edges:
                explanation = "The start node has no edges in the requested direction/depth."
    elif kind == "path":
        start = query.get("start_id")
        end = query.get("end_id")
        if not isinstance(start, str) and isinstance(query.get("incoming_start_id"), str):
            start = mapping.get(query["incoming_start_id"])
        if not isinstance(end, str) and isinstance(query.get("incoming_end_id"), str):
            end = mapping.get(query["incoming_end_id"])
        max_depth = query.get("max_depth", 4)
        if not isinstance(max_depth, int) or not 1 <= max_depth <= 10:
            raise ReleaseError("path max_depth must be an integer from 1 to 10")
        direction = query.get("direction", "out")
        if direction not in {"out", "both"}:
            raise ReleaseError("path direction must be out or both")
        paths: list[tuple[set[str], set[str]]] = []
        if start in nodes and end in nodes:
            def walk(current: str, visited: set[str], ns: set[str], es: set[str], remaining: int) -> None:
                if current == end:
                    paths.append((set(ns), set(es)))
                    return
                if remaining == 0:
                    return
                for edge_id, edge in edges.items():
                    source, target = edge.get("source"), edge.get("target")
                    candidates = []
                    if source == current:
                        candidates.append(target)
                    if direction == "both" and target == current:
                        candidates.append(source)
                    for nxt in candidates:
                        if nxt not in visited:
                            walk(nxt, visited | {nxt}, ns | {nxt}, es | {edge_id}, remaining - 1)
            walk(start, {start}, {start}, set(), max_depth)
        for ns, es in paths:
            selected_nodes.update(ns)
            selected_edges.update(es)
        if not paths:
            explanation = "No directed/simple path satisfied the endpoints and max_depth."
    elif kind == "evidence":
        owner_id = query.get("edge_id")
        if isinstance(owner_id, str):
            if owner_id in edges:
                edge = edges[owner_id]
                selected_edges.add(owner_id)
                selected_nodes.update([edge["source"], edge["target"]])
            else:
                explanation = "Requested edge is absent."
        else:
            owner_id = resolve_node(graph, query, mapping, "node_id")
            if owner_id in nodes:
                selected_nodes.add(owner_id)
            else:
                explanation = "Requested node is absent (allowed for a new-node baseline query)." if not is_release else "Requested node is absent."
    else:
        raise ReleaseError(f"unsupported query type {kind!r}")
    subgraph = {
        "nodes": [copy.deepcopy(nodes[x]) for x in sorted(selected_nodes)],
        "edges": [copy.deepcopy(edges[x]) for x in sorted(selected_edges)],
    }
    subgraph["evidence"] = evidence_records(subgraph)
    if not selected_nodes and not explanation:
        explanation = "Zero-result subgraph; inspect identifiers, predicates, direction, and conditions."
    return {"subgraph": subgraph, "zero_result_explanation": explanation if not (selected_nodes or selected_edges) or kind in {"path", "neighbors"} else ""}


def process_release(base: dict[str, Any], incoming: dict[str, Any], decisions_doc: dict[str, Any],
                    errors: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, str], list[str], list[str]]:
    release = copy.deepcopy(base)
    release["graph_role"] = "release"
    release.pop("_instructions", None)
    release.setdefault("conflicts", [])
    release_nodes, release_edges = nodes_by_id(release), edges_by_id(release)
    incoming_nodes = nodes_by_id(incoming)
    occupied = set(release_nodes) | set(release_edges)
    mapping: dict[str, str] = {}
    change_log: list[dict[str, Any]] = []
    merge_problems: list[str] = []
    deferred: list[str] = []

    def log(operation: str, target: str, before: Any, after: Any, rationale: str, evidence: Any = None) -> None:
        change_log.append({"sequence": f"C{len(change_log) + 1:04d}", "operation": operation,
                           "target_id": target, "before": copy.deepcopy(before), "after": copy.deepcopy(after),
                           "rationale": rationale, "evidence": copy.deepcopy(evidence or [])})

    decision_list = decisions_doc.get("decisions", []) if isinstance(decisions_doc, dict) else []
    for decision in decision_list:
        if not isinstance(decision, dict):
            errors.append("Non-object decision ignored.")
            continue
        incoming_id = decision.get("incoming_node_id")
        action = decision.get("action")
        node = incoming_nodes.get(incoming_id)
        if not node:
            errors.append(f"Decision references unknown incoming node {incoming_id!r}.")
            continue
        rationale = decision.get("rationale", "")
        if action == "merge":
            target_id = decision.get("target_id")
            target = release_nodes.get(target_id)
            ok_evidence, evidence_detail = evidence_valid(decision.get("evidence"), getattr(process_release, "_index", {}))
            problem = None
            if target_id not in nodes_by_id(base):
                problem = "merge target must be an explicit existing baseline node"
            elif not isinstance(rationale, str) or len(rationale.strip()) < 10:
                problem = "merge rationale must explain identity beyond a same-name match"
            elif not ok_evidence:
                problem = f"invalid merge evidence: {evidence_detail}"
            else:
                target_sources = {e.get("source_id") for e in target.get("evidence", [])}
                incoming_sources = {e.get("source_id") for e in node.get("evidence", [])}
                decision_sources = {e.get("source_id") for e in decision.get("evidence", [])}
                if target_sources and not target_sources.intersection(decision_sources):
                    problem = "merge evidence does not cover the baseline target source"
                elif incoming_sources and not incoming_sources.intersection(decision_sources):
                    problem = "merge evidence does not cover the incoming source"
                else:
                    problem = identity_conflict(target, node)
            if problem:
                merge_problems.append(f"{incoming_id}: {problem}")
                deferred.append(incoming_id)
                log("reject_merge", incoming_id, target, None, problem, decision.get("evidence"))
                continue
            before = copy.deepcopy(target)
            after = merge_node(target, node)
            release_nodes[target_id] = after
            mapping[incoming_id] = target_id
            log("merge", incoming_id, before, after, rationale, decision.get("evidence"))
        elif action in {"add", "keep_distinct"}:
            if action == "keep_distinct":
                problem = keep_distinct_problem(decision, nodes_by_id(base), node,
                                                getattr(process_release, "_index", {}))
                if problem:
                    merge_problems.append(f"{incoming_id}: {problem}")
                    deferred.append(incoming_id)
                    log("reject_keep_distinct", incoming_id, nodes_by_id(base).get(decision.get("target_id")),
                        None, problem, decision.get("evidence"))
                    continue
            new_id = new_identifier(incoming_id, action, occupied)
            occupied.add(new_id)
            after = normalize_new_node(node, new_id)
            release_nodes[new_id] = after
            mapping[incoming_id] = new_id
            log(action, new_id, None, after, rationale, decision.get("evidence"))
        elif action == "defer":
            deferred.append(incoming_id)
            log("defer", incoming_id, node, None, rationale, decision.get("evidence"))
        else:
            errors.append(f"Invalid action {action!r} for {incoming_id}.")

    # Replace node array in deterministic baseline-first order.
    base_order = [n["id"] for n in base.get("nodes", []) if isinstance(n, dict) and isinstance(n.get("id"), str)]
    added_order = sorted(set(release_nodes) - set(base_order))
    release["nodes"] = [release_nodes[x] for x in base_order + added_order]

    incoming_edge_map: dict[str, str] = {}
    pending_conflicts: list[tuple[str, str, dict[str, Any]]] = []
    for edge in incoming.get("edges", []):
        if not isinstance(edge, dict) or not isinstance(edge.get("id"), str):
            errors.append("Incoming edge with invalid id skipped.")
            continue
        source, target = mapping.get(edge.get("source")), mapping.get(edge.get("target"))
        if not source or not target:
            deferred.append(edge.get("id"))
            log("defer_edge", edge.get("id"), edge, None,
                "An endpoint was deferred or its merge was rejected; no dangling edge was emitted.", [])
            continue
        new_id = new_identifier(edge["id"], "edge", occupied)
        occupied.add(new_id)
        after = copy.deepcopy(edge)
        after.update({"id": new_id, "source": source, "target": target, "origin_incoming_id": edge.get("id")})
        release_edges[new_id] = after
        incoming_edge_map[edge["id"]] = new_id
        log("add_edge", new_id, None, after,
            "Preserve the incoming directed, conditioned assertion as a separate source-specific edge.", edge.get("evidence"))
        for other in edge.get("conflicts_with", []):
            pending_conflicts.append((new_id, other, edge))

    # Auto-detect differing assertions with identical mapped relation key, without collapsing either assertion.
    def relation_key(edge: dict[str, Any]) -> str:
        return canonical([edge.get("source"), edge.get("type"), edge.get("target"), edge.get("conditions")])

    for incoming_id, release_id in incoming_edge_map.items():
        edge = release_edges[release_id]
        if "assertion" not in edge:
            continue
        for other_id, other in release_edges.items():
            if other_id == release_id:
                continue
            if relation_key(edge) == relation_key(other) and canonical(edge.get("assertion")) != canonical(other.get("assertion")):
                pending_conflicts.append((release_id, other_id, edge))

    existing_pairs = {tuple(sorted((c.get("edge_a"), c.get("edge_b")))) for c in release.get("conflicts", []) if isinstance(c, dict)}
    for left, right_ref, source_edge in pending_conflicts:
        right = incoming_edge_map.get(right_ref, right_ref)
        if right not in release_edges or left == right:
            errors.append(f"Conflict reference {right_ref!r} from {left} is not a released edge.")
            continue
        pair = tuple(sorted((left, right)))
        if pair in existing_pairs:
            continue
        existing_pairs.add(pair)
        record = {
            "id": "CONFLICT_" + hashlib.sha256("\0".join(pair).encode("utf-8")).hexdigest()[:16].upper(),
            "edge_a": pair[0], "edge_b": pair[1],
            "status": "coexisting_unresolved",
            "rationale": source_edge.get("conflict_rationale", "Source-specific assertions differ; neither edge overwrites the other."),
            "evidence": unique_extend(release_edges[pair[0]].get("evidence", []), release_edges[pair[1]].get("evidence", [])),
        }
        release.setdefault("conflicts", []).append(record)
        log("record_conflict", record["id"], release_edges[pair[0]],
            {"coexisting_edges": list(pair), "record": record}, record["rationale"], record["evidence"])

    base_edge_order = [e["id"] for e in base.get("edges", []) if isinstance(e, dict) and isinstance(e.get("id"), str)]
    release["edges"] = [release_edges[x] for x in base_edge_order + sorted(set(release_edges) - set(base_edge_order))]
    release["deferred"] = sorted(set(deferred))
    return release, change_log, mapping, merge_problems, deferred


def run_queries(base: dict[str, Any], release: dict[str, Any], queries_doc: Any,
                mapping: dict[str, str]) -> list[dict[str, Any]]:
    queries = queries_doc.get("queries", []) if isinstance(queries_doc, dict) else []
    if not isinstance(queries, list):
        queries = []
    results = []
    for position, query in enumerate(queries):
        query_id = query.get("id") if isinstance(query, dict) else None
        if not isinstance(query_id, str) or not query_id:
            query_id = f"INVALID_QUERY_{position + 1}"
        record = {"id": query_id, "type": query.get("type") if isinstance(query, dict) else None,
                  "description": query.get("description", "") if isinstance(query, dict) else "",
                  "query": copy.deepcopy(query) if isinstance(query, dict) else {},
                  "regression": bool(query.get("regression")) if isinstance(query, dict) else False,
                  "before": empty_subgraph(), "after": empty_subgraph(), "errors": []}
        if isinstance(queries_doc, dict) and queries_doc.get("notice"):
            record["notice"] = queries_doc["notice"]
        try:
            if not isinstance(query, dict):
                raise ReleaseError("query must be an object")
            before = execute_query(base, query, {}, False)
            after = execute_query(release, query, mapping, True)
            record["before"], record["after"] = before, after
            before_nodes = {n["id"] for n in before["subgraph"]["nodes"]}
            before_edges = {e["id"] for e in before["subgraph"]["edges"]}
            after_nodes = {n["id"] for n in after["subgraph"]["nodes"]}
            after_edges = {e["id"] for e in after["subgraph"]["edges"]}
            record["counts"] = {
                "before": {"nodes": len(before_nodes), "edges": len(before_edges), "evidence": len(before["subgraph"]["evidence"])},
                "after": {"nodes": len(after_nodes), "edges": len(after_edges), "evidence": len(after["subgraph"]["evidence"])},
            }
            record["preserved"] = before_nodes.issubset(after_nodes) and before_edges.issubset(after_edges)
            record["result_ids"] = {
                "before": {"nodes": sorted(before_nodes), "edges": sorted(before_edges)},
                "after": {"nodes": sorted(after_nodes), "edges": sorted(after_edges)},
            }
            record["diff"] = {
                "added_node_ids": sorted(after_nodes - before_nodes),
                "removed_node_ids": sorted(before_nodes - after_nodes),
                "added_edge_ids": sorted(after_edges - before_edges),
                "removed_edge_ids": sorted(before_edges - after_edges),
            }
            record["readable_summary"] = (
                f"before {len(before_nodes)} nodes/{len(before_edges)} edges; "
                f"after {len(after_nodes)} nodes/{len(after_edges)} edges; "
                f"after evidence {len(after['subgraph']['evidence'])}; preserved={record['preserved']}"
            )
            record["preservation_rule"] = "All baseline result node/edge IDs must remain in the release result; before=0 is valid for new-node queries."
            record["new_node_zero_baseline_allowed"] = not before_nodes and not before_edges and bool(query.get("incoming_node_id") or query.get("incoming_start_id") or query.get("incoming_end_id"))
        except Exception as exc:
            record["errors"].append(str(exc))
            record["counts"] = {"before": {"nodes": 0, "edges": 0, "evidence": 0},
                                "after": {"nodes": 0, "edges": 0, "evidence": 0}}
            record["preserved"] = False
            record["result_ids"] = {"before": {"nodes": [], "edges": []}, "after": {"nodes": [], "edges": []}}
            record["diff"] = {"added_node_ids": [], "removed_node_ids": [], "added_edge_ids": [], "removed_edge_ids": []}
            record["readable_summary"] = "Query execution failed; inspect errors."
        results.append(record)
    return results


def make_gates(result: dict[str, Any], contract: Any, base: dict[str, Any], incoming: dict[str, Any],
               decisions: dict[str, Any], release: dict[str, Any], query_results: list[dict[str, Any]],
               catalog: dict[str, Any], merge_problems: list[str], runtime_errors: list[str]) -> dict[str, Any]:
    index: dict[tuple[str, str], list[str]] = {}
    for segment in catalog.get("segments", []):
        index.setdefault((segment["source_id"], segment["paragraph_id"]), []).append(segment["text"])
    fields, _ = contract_schema(contract)
    missing_contract = sorted(set(fields) - set(result))
    shape_problems = check_graph_shape(base, "baseline") + check_graph_shape(incoming, "incoming") + check_graph_shape(release, "release")
    evidence_problems = all_graph_evidence(base, index, "baseline") + all_graph_evidence(incoming, index, "incoming") + all_graph_evidence(release, index, "release")
    decision_evidence_problems = []
    base_nodes = nodes_by_id(base)
    incoming_nodes = nodes_by_id(incoming)
    for decision in decisions.get("decisions", []) if isinstance(decisions, dict) else []:
        if not isinstance(decision, dict):
            continue
        action = decision.get("action")
        incoming_id = decision.get("incoming_node_id")
        if action == "merge":
            ok, detail = evidence_valid(decision.get("evidence"), index)
            if not ok:
                decision_evidence_problems.append(f"decision.{incoming_id}: {detail}")
        elif action == "keep_distinct" and incoming_id in incoming_nodes:
            problem = keep_distinct_problem(decision, base_nodes, incoming_nodes[incoming_id], index)
            if problem:
                decision_evidence_problems.append(f"decision.{incoming_id}: {problem}")

    incoming_ids = set(nodes_by_id(incoming))
    decision_ids = [d.get("incoming_node_id") for d in decisions.get("decisions", []) if isinstance(d, dict)] if isinstance(decisions, dict) else []
    valid_actions = {"add", "merge", "keep_distinct", "defer"}
    disposition_ok = (len(decision_ids) == len(set(decision_ids)) and set(decision_ids) == incoming_ids and
                      all(d.get("action") in valid_actions and isinstance(d.get("rationale"), str) and d.get("rationale").strip()
                          for d in decisions.get("decisions", []) if isinstance(d, dict)) and
                      not merge_problems)
    base_node_ids, base_edge_ids = set(nodes_by_id(base)), set(edges_by_id(base))
    release_node_ids, release_edge_ids = set(nodes_by_id(release)), set(edges_by_id(release))
    stable_ok = base_node_ids.issubset(release_node_ids) and base_edge_ids.issubset(release_edge_ids)
    dangling = [e.get("id") for e in release.get("edges", []) if e.get("source") not in release_node_ids or e.get("target") not in release_node_ids]

    actual_queries_ok = (len(query_results) >= 3 and len({q["id"] for q in query_results}) == len(query_results) and
                         all(not q["errors"] and "subgraph" in q["before"] and "subgraph" in q["after"] for q in query_results))
    regressions = [q for q in query_results if q["regression"]]
    regression_ok = bool(regressions) and all(q["preserved"] for q in query_results)
    evidenced_queries = [q for q in query_results if not q["errors"] and
                         q["counts"]["after"]["evidence"] > 0 and
                         (q["counts"]["after"]["nodes"] + q["counts"]["after"]["edges"]) > 0]
    query_evidence_ok = len(evidenced_queries) >= 3
    declared_pairs = set()
    for edge in incoming.get("edges", []):
        if isinstance(edge, dict):
            for ref in edge.get("conflicts_with", []) if isinstance(edge.get("conflicts_with", []), list) else []:
                declared_pairs.add((edge.get("id"), ref))
    release_pairs = {tuple(sorted((c.get("edge_a"), c.get("edge_b")))) for c in release.get("conflicts", []) if isinstance(c, dict)}
    origin_to_release = {e.get("origin_incoming_id"): e.get("id") for e in release.get("edges", [])
                         if isinstance(e, dict) and isinstance(e.get("origin_incoming_id"), str)}
    missing_declared = []
    for left_ref, right_ref in sorted(declared_pairs):
        left = origin_to_release.get(left_ref)
        right = origin_to_release.get(right_ref, right_ref if right_ref in release_edge_ids else None)
        if not left or not right or tuple(sorted((left, right))) not in release_pairs:
            missing_declared.append({"incoming_edge": left_ref, "referenced_edge": right_ref})
    conflicts_ok = (not missing_declared and
                    all(c.get("edge_a") in release_edge_ids and c.get("edge_b") in release_edge_ids
                        for c in release.get("conflicts", []) if isinstance(c, dict)) and
                    not any("Conflict reference" in e for e in runtime_errors))
    def graph_sources(graph: dict[str, Any]) -> set[str]:
        sources = set()
        for kind in ("nodes", "edges"):
            for obj in graph.get(kind, []):
                if not isinstance(obj, dict) or not isinstance(obj.get("evidence"), list):
                    continue
                sources.update(ev.get("source_id") for ev in obj["evidence"]
                               if isinstance(ev, dict) and isinstance(ev.get("source_id"), str))
        return sources

    base_sources = graph_sources(base)
    incoming_sources = graph_sources(incoming)
    dual_source_ok = (len(base_sources | incoming_sources) >= 2 and bool(base_sources) and
                      bool(incoming_sources) and not base_sources.intersection(incoming_sources))
    checks = [
        {"id": "contract_fields", "passed": not missing_contract, "details": {"missing": missing_contract}},
        {"id": "nonempty_baseline_and_incoming", "passed": bool(base_node_ids and set(nodes_by_id(incoming))),
         "details": {"baseline_nodes": len(base_node_ids), "incoming_nodes": len(incoming_ids)}},
        {"id": "dual_source_separation", "passed": dual_source_ok,
         "details": {"baseline_sources": sorted(base_sources), "incoming_sources": sorted(incoming_sources),
                     "rule": "Baseline and incoming need nonempty, disjoint evidence sources with at least two source_ids overall."}},
        {"id": "evidence_complete_exact", "passed": not evidence_problems, "details": {"problems": evidence_problems}},
        {"id": "cross_paper_decision_evidence", "passed": not decision_evidence_problems,
         "details": {"problems": decision_evidence_problems,
                     "rule": "Merge and same-label keep_distinct decisions need exact evidence covering both source identities."}},
        {"id": "dangling_edges", "passed": not shape_problems and not dangling,
         "details": {"shape_problems": shape_problems, "release_dangling": dangling}},
        {"id": "all_incoming_nodes_dispositioned", "passed": disposition_ok,
         "details": {"incoming": sorted(incoming_ids), "decisions": decision_ids, "merge_problems": merge_problems}},
        {"id": "stable_ids", "passed": stable_ok,
         "details": {"missing_baseline_nodes": sorted(base_node_ids - release_node_ids),
                     "missing_baseline_edges": sorted(base_edge_ids - release_edge_ids),
                     "allocation": "SHA-256 namespaced deterministic IDs; baseline IDs never renumbered"}},
        {"id": "at_least_3_actual_queries", "passed": actual_queries_ok,
         "details": {"executed": len(query_results), "errors": {q["id"]: q["errors"] for q in query_results if q["errors"]}}},
        {"id": "at_least_3_evidenced_query_results", "passed": query_evidence_ok,
         "details": {"evidenced_queries": [q["id"] for q in evidenced_queries],
                     "rule": "At least three release query results must be non-empty and contain exact evidence; additional empty queries need explanations."}},
        {"id": "conflicts_not_lost", "passed": conflicts_ok,
         "details": {"coexisting_conflict_records": len(release.get("conflicts", [])),
                     "release_edges": len(release_edge_ids), "missing_declared_conflicts": missing_declared}},
        {"id": "regression_preserved", "passed": regression_ok,
         "details": {"regression_queries": [q["id"] for q in regressions],
                     "not_preserved": [q["id"] for q in query_results if not q["preserved"]]}},
        {"id": "no_unresolved_deferrals", "passed": not release.get("deferred", []),
         "details": {"deferred": release.get("deferred", []),
                     "rule": "A deferred node/edge is an explicit incomplete release and cannot be reported complete."}},
        {"id": "no_runtime_errors", "passed": not runtime_errors, "details": {"errors": runtime_errors}},
    ]
    return {"schema_version": SCHEMA_VERSION, "all_passed": all(c["passed"] for c in checks), "checks": checks}


def set_contract_values(result: dict[str, Any], contract: Any, values: dict[str, Any]) -> None:
    fields, _ = contract_schema(contract)
    for name, value in values.items():
        if name not in fields and name not in result:
            continue
        schema = fields.get(name, {})
        kind = schema.get("type") if isinstance(schema, dict) else None
        current = result.get(name)
        if kind == "string" and not isinstance(value, str):
            result[name] = canonical(value)
        elif kind == "array" and not isinstance(value, list):
            result[name] = [value]
        elif kind == "object" and not isinstance(value, dict):
            result[name] = {"value": value}
        elif current is not None or name in fields:
            result[name] = copy.deepcopy(value)


def build_evidence_coverage(release: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Build a human- and machine-readable audit from actual released objects."""
    by_source: dict[str, dict[str, Any]] = {}
    for segment in catalog.get("segments", []):
        source_id = segment.get("source_id")
        if not isinstance(source_id, str):
            continue
        entry = by_source.setdefault(source_id, {"source_id": source_id, "available_paragraph_ids": set(),
                                                "cited_paragraph_ids": set(), "node_ids": set(), "edge_ids": set(),
                                                "evidence_bindings": 0})
        entry["available_paragraph_ids"].add(segment.get("paragraph_id"))
    object_rows = []
    for kind, collection in (("node", release.get("nodes", [])), ("edge", release.get("edges", []))):
        for obj in collection if isinstance(collection, list) else []:
            if not isinstance(obj, dict):
                continue
            evidence = obj.get("evidence") if isinstance(obj.get("evidence"), list) else []
            object_rows.append({"kind": kind, "id": obj.get("id"),
                                "label": obj.get("label") if kind == "node" else None,
                                "relation": None if kind == "node" else {
                                    "source": obj.get("source"), "type": obj.get("type"), "target": obj.get("target"),
                                    "conditions": obj.get("conditions"), "assertion": obj.get("assertion")},
                                "evidence": copy.deepcopy(evidence)})
            for item in evidence:
                if not isinstance(item, dict):
                    continue
                source_id = item.get("source_id")
                if not isinstance(source_id, str):
                    continue
                entry = by_source.setdefault(source_id, {"source_id": source_id, "available_paragraph_ids": set(),
                                                        "cited_paragraph_ids": set(), "node_ids": set(), "edge_ids": set(),
                                                        "evidence_bindings": 0})
                entry["cited_paragraph_ids"].add(item.get("paragraph_id"))
                entry["node_ids" if kind == "node" else "edge_ids"].add(obj.get("id"))
                entry["evidence_bindings"] += 1
    sources = []
    for source_id in sorted(by_source):
        entry = by_source[source_id]
        available = {x for x in entry["available_paragraph_ids"] if isinstance(x, str)}
        cited = {x for x in entry["cited_paragraph_ids"] if isinstance(x, str)}
        sources.append({"source_id": source_id,
                        "nodes_with_evidence": len({x for x in entry["node_ids"] if x}),
                        "edges_with_evidence": len({x for x in entry["edge_ids"] if x}),
                        "evidence_bindings": entry["evidence_bindings"],
                        "available_paragraphs": len(available), "cited_paragraphs": len(cited),
                        "paragraph_coverage_ratio": len(cited & available) / len(available) if available else None,
                        "cited_paragraph_ids": sorted(cited), "uncited_paragraph_ids": sorted(available - cited)})
    total = len(object_rows)
    covered = sum(1 for row in object_rows if row["evidence"])
    return {"total_objects": total, "covered_objects": covered,
            "object_coverage_ratio": covered / total if total else 0.0,
            "evidence_bindings": sum(len(row["evidence"]) for row in object_rows),
            "uncovered_object_ids": [row["id"] for row in object_rows if not row["evidence"]],
            "objects": object_rows, "by_source": sources,
            "paragraph_coverage_note": "Cited paragraphs are an audit denominator, not a completeness target; uncited paragraphs may be irrelevant and require Agent review."}


def build_decision_audit(base: dict[str, Any], incoming: dict[str, Any], decisions: dict[str, Any],
                         release: dict[str, Any], changes: list[dict[str, Any]], mapping: dict[str, str]) -> list[dict[str, Any]]:
    base_nodes, incoming_nodes = nodes_by_id(base), nodes_by_id(incoming)
    deferred = set(release.get("deferred", []))
    audit = []
    for decision in decisions.get("decisions", []) if isinstance(decisions, dict) else []:
        if not isinstance(decision, dict):
            continue
        incoming_id = decision.get("incoming_node_id")
        node = incoming_nodes.get(incoming_id, {})
        target_id = decision.get("target_id")
        target = base_nodes.get(target_id) if isinstance(target_id, str) else None
        operation = next((change for change in changes if
                          change.get("target_id") == incoming_id or
                          (isinstance(change.get("after"), dict) and change["after"].get("origin_incoming_id") == incoming_id)), None)
        release_id = mapping.get(incoming_id)
        outcome = "applied" if release_id else ("deferred_or_rejected" if incoming_id in deferred else "not_applied")
        same_name_ids = [node_id for node_id, candidate in base_nodes.items()
                         if node_name_keys(node).intersection(node_name_keys(candidate))]
        audit.append({"incoming_node_id": incoming_id, "incoming_label": node.get("label"),
                      "incoming_type": node.get("type"), "incoming_source_attributes": copy.deepcopy(node.get("source_attributes", [])),
                      "baseline_target_id": target_id, "baseline_label": target.get("label") if target else None,
                      "baseline_source_attributes": copy.deepcopy(target.get("source_attributes", [])) if target else [],
                      "same_label_baseline_ids": sorted(same_name_ids), "action": decision.get("action"),
                      "operation": operation.get("operation") if operation else None, "outcome": outcome,
                      "release_node_id": release_id, "rationale": decision.get("rationale"),
                      "outcome_detail": operation.get("rationale") if operation and outcome != "applied" else None,
                      "evidence": copy.deepcopy(decision.get("evidence", []))})
    return audit


def markdown_cell(value: Any) -> str:
    if value is None or value == "":
        return "—"
    text = canonical(value) if isinstance(value, (dict, list)) else str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def markdown_evidence(items: Any) -> str:
    if not isinstance(items, list) or not items:
        return "—"
    return "<br>".join(f"{markdown_cell(item.get('source_id'))}/{markdown_cell(item.get('paragraph_id'))}: “{markdown_cell(item.get('quote'))}”"
                       for item in items if isinstance(item, dict))


def render_report(result: dict[str, Any], release: dict[str, Any], queries: list[dict[str, Any]],
                  gates: dict[str, Any], changes: list[dict[str, Any]], coverage: dict[str, Any],
                  decision_audit: list[dict[str, Any]]) -> str:
    lines = ["# Graph release report", ""]
    if result.get("notice"):
        lines.extend([str(result["notice"]), ""])
    lines.extend([
        f"- case_id: `{result.get('case_id')}`",
        f"- status: **{result.get('status')}**",
        f"- nodes / edges: {len(release.get('nodes', []))} / {len(release.get('edges', []))}",
        f"- coexisting unresolved conflicts: {len(release.get('conflicts', []))}",
        f"- deferred items: {len(release.get('deferred', []))}",
        f"- change operations: {len(changes)}", "",
        "## Quality gates", "", "| gate | result |", "|---|---|",
    ])
    for check in gates["checks"]:
        lines.append(f"| {check['id']} | {'PASS' if check['passed'] else 'FAIL'} |")

    lines.extend(["", "## Node and edge evidence coverage", "",
                  f"Exact evidence covers **{coverage['covered_objects']}/{coverage['total_objects']}** released objects "
                  f"({coverage['object_coverage_ratio']:.0%}) with **{coverage['evidence_bindings']}** bindings.", "",
                  "| source | nodes | edges | evidence bindings | cited / available paragraphs | uncited paragraph IDs |",
                  "|---|---:|---:|---:|---:|---|"])
    for source in coverage["by_source"]:
        lines.append(f"| {markdown_cell(source['source_id'])} | {source['nodes_with_evidence']} | {source['edges_with_evidence']} | "
                     f"{source['evidence_bindings']} | {source['cited_paragraphs']}/{source['available_paragraphs']} | "
                     f"{markdown_cell(source['uncited_paragraph_ids'])} |")
    lines.extend(["", coverage["paragraph_coverage_note"], "",
                  "| kind | released ID | object / directed conditioned relation | exact evidence |", "|---|---|---|---|"])
    for row in coverage["objects"]:
        if row["kind"] == "node":
            description = f"{row['label']}"
        else:
            relation = row["relation"] or {}
            description = (f"{relation.get('source')} —{relation.get('type')}→ {relation.get('target')}; "
                           f"conditions={canonical(relation.get('conditions'))}; assertion={canonical(relation.get('assertion'))}")
        lines.append(f"| {row['kind']} | {markdown_cell(row['id'])} | {markdown_cell(description)} | {markdown_evidence(row['evidence'])} |")

    lines.extend(["", "## Cross-paper merge and keep_distinct decisions", "",
                  "| incoming object and source attributes | baseline comparison and source attributes | action / operation / outcome | released ID | rationale | exact decision evidence |",
                  "|---|---|---|---|---|---|"])
    for decision in decision_audit:
        incoming_label = f"{decision['incoming_node_id']} · {decision['incoming_label']} · {decision['incoming_type']}; attrs={canonical(decision['incoming_source_attributes'])}"
        baseline_label = (f"{decision['baseline_target_id']} · {decision['baseline_label']}; "
                          f"attrs={canonical(decision['baseline_source_attributes'])}") if decision["baseline_target_id"] else None
        action = f"{decision['action']} / {decision['operation']} / {decision['outcome']}"
        rationale = decision["rationale"]
        if decision.get("outcome_detail"):
            rationale = f"{rationale}; outcome: {decision['outcome_detail']}"
        lines.append(f"| {markdown_cell(incoming_label)} | {markdown_cell(baseline_label)} | {markdown_cell(action)} | "
                     f"{markdown_cell(decision['release_node_id'])} | {markdown_cell(rationale)} | {markdown_evidence(decision['evidence'])} |")

    lines.extend(["", "## Executed query regression", "",
                  "| query | before nodes/edges | after nodes/edges | after evidence | added nodes / edges | removed nodes / edges | preserved |",
                  "|---|---:|---:|---:|---|---|---|"])
    for query in queries:
        diff = query.get("diff", {})
        lines.append(f"| {query['id']} | {query['counts']['before']['nodes']}/{query['counts']['before']['edges']} | "
                     f"{query['counts']['after']['nodes']}/{query['counts']['after']['edges']} | {query['counts']['after']['evidence']} | "
                     f"{markdown_cell(diff.get('added_node_ids'))} / {markdown_cell(diff.get('added_edge_ids'))} | "
                     f"{markdown_cell(diff.get('removed_node_ids'))} / {markdown_cell(diff.get('removed_edge_ids'))} | {query['preserved']} |")
    for query in queries:
        lines.extend(["", f"### {query['id']} — {query['type']}", "", str(query.get("description") or "No description."),
                      f"Parameters: `{markdown_cell(query.get('query', {}))}`", "",
                      f"- before node IDs: {markdown_cell(query.get('result_ids', {}).get('before', {}).get('nodes', []))}",
                      f"- before edge IDs: {markdown_cell(query.get('result_ids', {}).get('before', {}).get('edges', []))}",
                      f"- after node IDs: {markdown_cell(query.get('result_ids', {}).get('after', {}).get('nodes', []))}",
                      f"- after edge IDs: {markdown_cell(query.get('result_ids', {}).get('after', {}).get('edges', []))}",
                      "", "| after evidence owner | source / paragraph | exact quote |", "|---|---|---|"])
        after_evidence = query.get("after", {}).get("subgraph", {}).get("evidence", [])
        if not after_evidence:
            lines.append("| — | — | No returned evidence; inspect the zero-result explanation. |")
        for item in after_evidence:
            lines.append(f"| {markdown_cell(item.get('owner_type'))}:{markdown_cell(item.get('owner_id'))} | "
                         f"{markdown_cell(item.get('source_id'))}/{markdown_cell(item.get('paragraph_id'))} | {markdown_cell(item.get('quote'))} |")
        if query["errors"]:
            lines.append(f"\nQuery error: {'; '.join(query['errors'])}")
        for side in ("before", "after"):
            explanation = query[side].get("zero_result_explanation") if isinstance(query.get(side), dict) else None
            if explanation:
                lines.append(f"\n{side} zero/limit explanation: {explanation}")

    if release.get("conflicts"):
        lines.extend(["", "## Conflicts retained", "", "| conflict | surviving edges | rationale | exact evidence |", "|---|---|---|---|"])
        for conflict in release["conflicts"]:
            lines.append(f"| {markdown_cell(conflict.get('id'))} | {markdown_cell([conflict.get('edge_a'), conflict.get('edge_b')])} | "
                         f"{markdown_cell(conflict.get('rationale'))} | {markdown_evidence(conflict.get('evidence'))} |")
    lines.extend(["", "## Release boundary", "",
                  "Different source-specific values, samples, and conditions remain separate assertions. Conflicts coexist and are not resolved by majority vote.",
                  "Deferred or rejected decisions do not create nodes or dangling edges. Paragraph coverage exposes uncited paragraphs for review but does not label them irrelevant automatically.", ""])
    return "\n".join(lines)


def safe_load(path: Path, fallback: Any, errors: list[str]) -> Any:
    try:
        return read_json(path)
    except Exception as exc:
        errors.append(f"Cannot load {path.name}: {exc}")
        return copy.deepcopy(fallback)


def command_release(args: argparse.Namespace) -> int:
    work = Path(args.work_dir).resolve()
    preliminary_output = Path(args.output_dir).resolve() if args.output_dir else None
    context_errors: list[str] = []
    context = safe_load(work / "context.json", {}, context_errors)
    if not isinstance(context, dict):
        context_errors.append("context.json root must be an object; using CLI paths and an empty contract.")
        context = {}
    output = preliminary_output or Path(context.get("output_dir", str(work / "output"))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    case_id, contract = context.get("case_id"), context.get("output_contract", {})
    result = partial_result(case_id, contract)
    if (output / "result.json").is_file():
        try:
            old = read_json(output / "result.json")
            if isinstance(old, dict):
                result.update(old)
                result.update({"case_id": case_id, "status": "partial", "phase": "release_in_progress"})
        except Exception:
            pass
    result["errors"] = list(context_errors)
    if context.get("notice"):
        result["notice"] = context["notice"]
    write_json(output / "result.json", result)

    errors = list(context_errors)
    base = safe_load(work / "base_graph.json", graph_template("baseline"), errors)
    incoming = safe_load(work / "incoming.json", graph_template("incoming"), errors)
    decisions = safe_load(work / "decisions.json", decisions_template(), errors)
    queries_doc = safe_load(work / "queries.json", {"queries": []}, errors)
    catalog = safe_load(work / "evidence_catalog.json", {"segments": [], "sources": []}, errors)
    if not isinstance(base, dict):
        errors.append("base_graph.json root must be an object; using an empty baseline.")
        base = graph_template("baseline")
    if not isinstance(incoming, dict):
        errors.append("incoming.json root must be an object; using an empty incoming graph.")
        incoming = graph_template("incoming")
    for label, graph in (("baseline", base), ("incoming", incoming)):
        for kind in ("nodes", "edges", "conflicts"):
            if not isinstance(graph.get(kind, []), list):
                errors.append(f"{label}.{kind} must be an array; using an empty array for partial processing.")
                graph[kind] = []
    if not isinstance(decisions, dict):
        errors.append("decisions.json root must be an object; no dispositions can be applied.")
        decisions = {"decisions": []}
    if not isinstance(decisions.get("decisions", []), list):
        errors.append("decisions.decisions must be an array; no dispositions can be applied.")
        decisions["decisions"] = []
    if not isinstance(queries_doc, dict):
        errors.append("queries.json root must be an object; no queries can be executed.")
        queries_doc = {"queries": []}
    if not isinstance(queries_doc.get("queries", []), list):
        errors.append("queries.queries must be an array; no queries can be executed.")
        queries_doc["queries"] = []
    if not isinstance(catalog, dict):
        errors.append("evidence_catalog.json root must be an object; exact evidence checks will fail.")
        catalog = {"segments": [], "sources": []}
    if not isinstance(catalog.get("segments", []), list):
        errors.append("evidence_catalog.segments must be an array; exact evidence checks will fail.")
        catalog["segments"] = []
    valid_segments = []
    for segment in catalog["segments"]:
        if isinstance(segment, dict) and all(isinstance(segment.get(k), str) for k in ("source_id", "paragraph_id", "text")):
            valid_segments.append(segment)
        else:
            errors.append("Invalid evidence catalog segment ignored.")
    catalog["segments"] = valid_segments
    if not isinstance(catalog.get("sources", []), list):
        catalog["sources"] = sorted({s["source_id"] for s in valid_segments})
    # Used only to keep transaction processing self-contained; exact evidence is checked again by gates.
    index: dict[tuple[str, str], list[str]] = {}
    for segment in catalog.get("segments", []):
        index.setdefault((segment["source_id"], segment["paragraph_id"]), []).append(segment["text"])
    setattr(process_release, "_index", index)
    try:
        release, changes, mapping, merge_problems, deferred = process_release(base, incoming, decisions, errors)
    except Exception as exc:
        errors.append(f"Transaction failure: {exc}")
        release, changes, mapping, merge_problems = copy.deepcopy(base), [], {}, ["transaction aborted"]
        release["graph_role"] = "release"
        release.setdefault("conflicts", [])
        release["deferred"] = []
    release.pop("_instructions", None)
    write_json(output / "release_graph.json", release)
    write_json(output / "change_log.json", changes)
    query_results = run_queries(base, release, queries_doc, mapping)
    write_json(output / "query_results.json", query_results)

    overrides = decisions.get("result_overrides", {}) if isinstance(decisions, dict) else {}
    if overrides and not isinstance(overrides, dict):
        errors.append("decisions.result_overrides must be an object; overrides were not applied.")
        overrides = {}

    # Build a prospective complete-shaped result so the contract gate inspects the actual final keys.
    result.update({"case_id": case_id, "status": "partial", "phase": "quality_gates",
                   "errors": errors, "warnings": merge_problems,
                   "sources": catalog.get("sources", []),
                   "artifacts": {"release_graph": "release_graph.json", "change_log": "change_log.json",
                                 "query_results": "query_results.json", "quality_gates": "quality_gates.json",
                                 "release_report": "release_report.md", "result": "result.json"}})
    gates = make_gates(result, contract, base, incoming, decisions, release, query_results, catalog, merge_problems, errors)
    if result.get("notice"):
        gates["notice"] = result["notice"]
    complete = gates["all_passed"]
    coverage = build_evidence_coverage(release, catalog)
    decision_audit = build_decision_audit(base, incoming, decisions, release, changes, mapping)
    result["status"] = "complete" if complete else "partial"
    result["phase"] = "released" if complete else "release_blocked"
    summary = {"release_nodes": len(release.get("nodes", [])), "release_edges": len(release.get("edges", [])),
               "conflicts": len(release.get("conflicts", [])), "queries": len(query_results),
               "evidence_coverage": coverage["object_coverage_ratio"],
               "queries_with_after_evidence": sum(1 for q in query_results if q["counts"]["after"]["evidence"] > 0),
               "all_quality_gates_passed": complete}
    uncertainties = ["Conflicts coexist and require future source-specific review." for _ in release.get("conflicts", [])]
    uncertainties += [f"Deferred: {x}" for x in release.get("deferred", [])]
    uncertainties += merge_problems
    result["uncertainty"] = uncertainties
    result["summary"] = summary
    result["quality_gates"] = gates
    result["query_results"] = query_results
    result["change_log"] = changes
    result["release_graph"] = release
    result["evidence_coverage"] = coverage
    result["decision_audit"] = decision_audit
    set_contract_values(result, contract, {
        "answer": summary, "main_result": summary, "result": summary, "results": summary,
        "graph": release, "release_graph": release, "evidence": evidence_records(release),
        "sources": catalog.get("sources", []), "uncertainty": uncertainties,
        "queries": query_results, "query_results": query_results,
        "change_log": changes, "quality_gates": gates, "artifacts": result["artifacts"],
        "evidence_coverage": coverage, "decision_audit": decision_audit,
    })
    fields, _ = contract_schema(contract)
    reserved = {"case_id", "status", "sources", "uncertainty", "errors", "warnings", "artifacts",
                "quality_gates", "query_results", "change_log", "release_graph", "evidence_coverage", "decision_audit"}
    unknown_overrides = sorted(set(overrides) - set(fields))
    if unknown_overrides:
        result["warnings"] = list(result.get("warnings", [])) + [
            "Ignored result_overrides keys absent from output_contract: " + ", ".join(unknown_overrides)]
    allowed_overrides = {key: value for key, value in overrides.items() if key in fields and key not in reserved}
    override_contract = {"fields": {key: fields[key] for key in allowed_overrides}}
    set_contract_values(result, override_contract, allowed_overrides)
    # Runtime status remains honest even if a contract field has the same name.
    result["status"] = "complete" if complete else "partial"
    write_json(output / "quality_gates.json", gates)
    write_text(output / "release_report.md", render_report(result, release, query_results, gates, changes,
                                                           coverage, decision_audit))
    write_json(output / "result.json", result)
    print(json.dumps({"command": "release", "status": result["status"], "case_id": case_id,
                      "failed_gates": [c["id"] for c in gates["checks"] if not c["passed"]],
                      "output_dir": str(output)}, ensure_ascii=False))
    return 0 if complete else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Read case/materials and emit an early partial plus transaction templates")
    init.add_argument("--input-dir", default="/input")
    init.add_argument("--work-dir", default="/app/work/graph-release-gate")
    init.add_argument("--output-dir", default="/app/output")
    init.set_defaults(func=command_init)
    release = sub.add_parser("release", help="Apply node transactions, run query regressions, and enforce release gates")
    release.add_argument("--work-dir", default="/app/work/graph-release-gate")
    release.add_argument("--output-dir", default=None)
    release.set_defaults(func=command_release)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return int(args.func(args))
    except Exception as exc:
        # Last-resort partial if init/release failed outside guarded processing.
        if getattr(args, "output_dir", None):
            output = Path(args.output_dir).resolve()
            output.mkdir(parents=True, exist_ok=True)
            fallback = partial_result(None, {})
            try:
                previous = read_json(output / "result.json")
                if isinstance(previous, dict):
                    fallback.update(previous)
            except Exception:
                pass
            fallback["status"] = "partial"
            fallback["phase"] = "fatal_error"
            fallback["errors"] = list(fallback.get("errors", [])) + [str(exc)]
            write_json(output / "result.json", fallback)
        print(json.dumps({"status": "partial", "fatal_error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
