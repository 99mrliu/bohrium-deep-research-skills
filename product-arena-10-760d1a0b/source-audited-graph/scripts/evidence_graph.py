#!/usr/bin/env python3
"""Deterministic evidence-audited literature graph preparation and finalization.

Python 3 standard library only. No network access is used.
"""

import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

EVIDENCE_MODES = {
    "author_result",
    "author_interpretation",
    "reported_prior_work",
    "background",
}
CLAIM_TYPES = {
    "direct_fact",
    "interpretation",
    "prior_work",
    "background",
    "hypothesis",
    "cooccurrence",
}
CLAIM_MODE = {
    "direct_fact": "author_result",
    "interpretation": "author_interpretation",
    "hypothesis": "author_interpretation",
    "prior_work": "reported_prior_work",
    "background": "background",
    "cooccurrence": "background",
}
SUPPORTED_QUERY_MODES = {"find", "neighbors", "path", "evidence"}


def read_json(path):
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8")


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        return clean_text(" ".join(clean_text(item) for item in value))
    if isinstance(value, dict):
        for key in ("#text", "text", "value", "content"):
            if key in value:
                return clean_text(value[key])
        return clean_text(" ".join(clean_text(item) for item in value.values()))
    return ""


def normalize_doi(value):
    text = clean_text(value).lower().strip()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text)
    return text.removeprefix("doi:").strip()


def direct_metadata(obj):
    """Read only metadata owned by this object, never a sibling or corpus root."""
    if not isinstance(obj, dict):
        return {}
    result = {}
    containers = [obj]
    for key in ("metadata", "article-meta", "article_meta", "source_metadata"):
        if isinstance(obj.get(key), dict):
            containers.append(obj[key])
    keys = (
        "source_id", "doi", "title", "authors", "author", "journal", "year",
        "license", "licence", "publisher", "url", "article_id", "source_type",
        "file", "path", "sha256", "source_sha256",
    )
    for container in containers:
        for key in keys:
            if key in container and container[key] not in (None, "", [], {}):
                result[key] = copy.deepcopy(container[key])
    if "author" in result and "authors" not in result:
        result["authors"] = result["author"]
    if "licence" in result and "license" not in result:
        result["license"] = result["licence"]
    if "doi" in result:
        result["doi"] = clean_text(result["doi"])
    if "title" in result:
        result["title"] = clean_text(result["title"])
    if "source_id" in result:
        result["source_id"] = clean_text(result["source_id"])
    return result


def metadata_candidates(manifest):
    candidates = []

    def visit(obj, inherited_source=None, is_root=False):
        if isinstance(obj, dict):
            meta = direct_metadata(obj)
            own_source = meta.get("source_id") or inherited_source
            if own_source and "source_id" not in meta:
                meta["source_id"] = own_source
            if is_root and not meta.get("source_id") and meta.get("doi"):
                # The challenge explicitly says corpus-root identity belongs to paper 1.
                meta["source_id"] = "primary"
            if meta and any(k in meta for k in ("doi", "title", "authors", "license")):
                candidates.append(meta)
            for key, value in obj.items():
                if key in {"metadata", "article-meta", "article_meta", "source_metadata"}:
                    continue
                child_source = meta.get("source_id") or inherited_source
                # A corpus root's implicit primary identity is not inherited by children.
                if is_root and "source_id" not in direct_metadata(obj):
                    child_source = None
                visit(value, child_source, False)
        elif isinstance(obj, list):
            for value in obj:
                visit(value, inherited_source, False)

    visit(manifest, None, True)
    return candidates


def select_metadata(local, candidates, fallback_source):
    local = dict(local)
    doi = normalize_doi(local.get("doi"))
    title = clean_text(local.get("title")).casefold()
    source = clean_text(local.get("source_id"))
    matches = []
    for candidate in candidates:
        candidate_source = clean_text(candidate.get("source_id"))
        if source and candidate_source == source:
            matches.append(candidate)
        elif doi and normalize_doi(candidate.get("doi")) == doi:
            matches.append(candidate)
        elif title and clean_text(candidate.get("title")).casefold() == title:
            matches.append(candidate)
    merged = {}
    for candidate in matches:
        merged.update(copy.deepcopy(candidate))
    merged.update(local)  # article-local values win only for that article
    if not merged.get("source_id"):
        for candidate in matches:
            if candidate.get("source_id"):
                merged["source_id"] = candidate["source_id"]
                break
    if not merged.get("source_id"):
        merged["source_id"] = fallback_source
    return merged


def find_article_scopes(data, filename):
    """Return article-owned scopes; never split nested sections into articles."""
    if not isinstance(data, (dict, list)):
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    for key in ("article", "paper", "document"):
        if isinstance(data.get(key), dict) and len(data) <= 4:
            return [data[key]]
    priority = ("articles", "papers", "sources", "records", "items", "materials")

    def search(obj):
        if isinstance(obj, dict):
            for key in priority:
                value = obj.get(key)
                if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
                    if any(any(k in x for k in ("paragraphs", "body", "article", "sections", "content")) for x in value):
                        return value
            for value in obj.values():
                found = search(value)
                if found:
                    return found
        elif isinstance(obj, list):
            for value in obj:
                found = search(value)
                if found:
                    return found
        return None

    if "material" in filename:
        scopes = search(data)
        if scopes:
            return scopes
    return [data]


def paragraph_rows(scope):
    rows = []

    def visit(obj, parent_key=""):
        if isinstance(obj, dict):
            pid = clean_text(
                obj.get("paragraph_id", obj.get("paragraphId", obj.get("@id", "")))
            )
            has_text = any(k in obj for k in ("text", "#text", "content", "value"))
            paragraph_context = parent_key in {"paragraphs", "paragraph", "p"}
            if has_text and (obj.get("paragraph_id") or obj.get("paragraphId") or (pid and paragraph_context)):
                text = clean_text(obj.get("text", obj.get("#text", obj.get("content", obj.get("value")))))
                if pid and text:
                    rows.append((pid, text))
                return
            for key, value in obj.items():
                if key not in {"metadata", "article-meta", "article_meta", "source_metadata"}:
                    visit(value, key)
        elif isinstance(obj, list):
            for value in obj:
                visit(value, parent_key)

    visit(scope)
    return rows


def xml_article(root):
    meta = {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "article-id" and element.attrib.get("pub-id-type") == "doi":
            meta["doi"] = clean_text("".join(element.itertext()))
        elif tag == "article-title" and "title" not in meta:
            meta["title"] = clean_text("".join(element.itertext()))
        elif tag == "license" and "license" not in meta:
            meta["license"] = element.attrib.get("license-type", "see article license element")
        elif tag == "contrib" and element.attrib.get("contrib-type") == "author":
            name = clean_text(" ".join("".join(x.itertext()) for x in element if x.tag.rsplit("}", 1)[-1] in {"surname", "given-names"}))
            if name:
                meta.setdefault("authors", []).append(name)
    rows = []
    generated = 0
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "p":
            continue
        text = clean_text("".join(element.itertext()))
        if not text:
            continue
        pid = clean_text(element.attrib.get("id"))
        if not pid:
            generated += 1
            pid = "generated-p-%04d" % generated
        rows.append((pid, text))
    return meta, rows, generated


def schema_type(spec):
    if isinstance(spec, str):
        return spec
    if isinstance(spec, dict):
        value = spec.get("type", "object" if "properties" in spec else None)
        if isinstance(value, list):
            value = next((x for x in value if x != "null"), value[0] if value else None)
        return value
    return None


def contract_fields(case):
    contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    fields = {}

    def add(name, spec=None):
        if not name:
            return
        if isinstance(spec, str):
            spec = {"type": spec}
        if not isinstance(spec, dict):
            spec = {}
        fields.setdefault(str(name), copy.deepcopy(spec))

    def parse_list(items):
        for item in items:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("field", item.get("id"))))
                if name:
                    add(name, item)

    if isinstance(contract, list):
        parse_list(contract)
    elif isinstance(contract, dict):
        if "fields" in contract:
            raw = contract["fields"]
            if isinstance(raw, list):
                parse_list(raw)
            elif isinstance(raw, dict):
                for name, spec in raw.items():
                    add(name, spec)
        if isinstance(contract.get("properties"), dict):
            for name, spec in contract["properties"].items():
                add(name, spec)
        required = contract.get("required", [])
        if isinstance(required, list):
            for name in required:
                if isinstance(name, str):
                    add(name)
        known = {"fields", "properties", "required", "type", "$schema", "description", "title", "additionalProperties"}
        if not fields and not known.intersection(contract):
            for name, spec in contract.items():
                add(name, spec)
    return fields


def default_for_schema(spec):
    if isinstance(spec, dict) and "default" in spec:
        return copy.deepcopy(spec["default"])
    kind = schema_type(spec)
    if kind == "array":
        return []
    if kind == "object":
        return {}
    if kind == "string":
        return ""
    if kind in {"number", "integer"}:
        return None
    if kind == "boolean":
        return False
    return None


def initial_result(case, early_errors=None):
    result = {"case_id": case.get("case_id") if isinstance(case, dict) else None, "status": "partial"}
    placeholders = []
    for name, spec in contract_fields(case).items():
        if name == "case_id":
            continue
        result[name] = default_for_schema(spec)
        if not (isinstance(spec, dict) and "default" in spec):
            placeholders.append(name)
    result["sources"] = []
    result["uncertainty"] = ["Preparation has not finished; semantic graph fields await agent result_overrides."]
    result["change_records"] = ["Partial output_contract skeleton written before material scanning."]
    result["contract_placeholders"] = placeholders
    if early_errors:
        result["uncertainty"].extend(early_errors)
    return result


def prepare(args):
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    early_errors = []
    case = {}
    try:
        case = read_json(input_dir / "case.json")
        if not isinstance(case, dict):
            early_errors.append("case.json is not an object; output fields cannot be inferred.")
            case = {}
    except Exception as exc:
        early_errors.append("Cannot read case.json: %s" % exc)
    result = initial_result(case, early_errors)
    # This write intentionally precedes hashing, parsing, and all semantic work.
    write_json(output_dir / "result.json", result)

    uncertainty = list(early_errors)
    input_files = []
    for path in sorted(input_dir.rglob("*")) if input_dir.exists() else []:
        if path.is_file() and not path.is_symlink():
            try:
                input_files.append({
                    "path": str(path.relative_to(input_dir)),
                    "sha256": sha256_file(path),
                    "bytes": path.stat().st_size,
                })
            except Exception as exc:
                uncertainty.append("Cannot hash %s: %s" % (path, exc))
    if not (input_dir / "task.md").is_file():
        uncertainty.append("task.md is missing; task boundaries need manual confirmation.")

    candidates = []
    manifest_path = input_dir / "corpus-manifest.json"
    if manifest_path.is_file():
        try:
            candidates = metadata_candidates(read_json(manifest_path))
        except Exception as exc:
            uncertainty.append("Cannot parse corpus-manifest.json: %s" % exc)
    else:
        uncertainty.append("corpus-manifest.json is missing; source authenticity metadata is incomplete.")

    supported = ("material.json", "primary-material.json", "secondary-material.json")
    collected = []
    source_file_map = {}
    generated_id_notes = []

    def add_rows(rows, local_meta, path, ordinal, scope_count):
        default_base = "secondary" if path.name.startswith("secondary") else "primary" if path.name.startswith("primary") else path.stem
        fallback = default_base if scope_count == 1 else "%s-article-%02d" % (default_base, ordinal)
        meta = select_metadata(local_meta, candidates, fallback)
        source_id = clean_text(meta.get("source_id")) or fallback
        meta["source_id"] = source_id
        if scope_count > 1 and not direct_metadata(local_meta).get("source_id") and not local_meta.get("doi"):
            uncertainty.append("%s article %d lacked explicit source_id/DOI; used %s." % (path.name, ordinal, source_id))
        file_info = next((x for x in input_files if x["path"] == str(path.relative_to(input_dir))), None)
        source_file_map.setdefault(source_id, {})
        if file_info:
            source_file_map[source_id][file_info["path"]] = file_info
        for pid, text in rows:
            collected.append({
                "source_id": source_id,
                "paragraph_id": pid,
                "text": text,
                "locator": {"kind": "jats_paragraph", "paragraph_id": pid, "pdf_page": None},
                "source_metadata": copy.deepcopy(meta),
                "input_files": [file_info] if file_info else [],
            })

    for name in supported:
        path = input_dir / name
        if not path.is_file():
            uncertainty.append("Optional supported input %s is absent." % name)
            continue
        try:
            data = read_json(path)
            scopes = find_article_scopes(data, name)
            if not scopes:
                uncertainty.append("No article object found in %s." % name)
            for ordinal, scope in enumerate(scopes, 1):
                rows = paragraph_rows(scope)
                local_meta = direct_metadata(scope)
                if not rows:
                    uncertainty.append("No JATS-like paragraphs with id and text found in %s article %d." % (name, ordinal))
                add_rows(rows, local_meta, path, ordinal, len(scopes))
        except Exception as exc:
            uncertainty.append("Cannot extract %s: %s" % (name, exc))

    for path in sorted(input_dir.glob("*.xml")) if input_dir.exists() else []:
        try:
            root = ET.parse(path).getroot()
            local_meta, rows, generated = xml_article(root)
            if generated:
                generated_id_notes.append("%s: %d paragraphs lacked JATS id; deterministic generated-p IDs were used." % (path.name, generated))
            add_rows(rows, local_meta, path, 1, 1)
        except Exception as exc:
            uncertainty.append("Cannot parse XML %s: %s" % (path.name, exc))
    uncertainty.extend(generated_id_notes)

    # Exact duplicate serializations collapse, but source_id never collapses across articles.
    unique = {}
    conflicts = set()
    for row in collected:
        key = (row["source_id"], row["paragraph_id"])
        if key in unique and unique[key]["text"] != row["text"]:
            conflicts.add(key)
            uncertainty.append("Conflicting texts share locator %s/%s; evidence there is ambiguous." % key)
            continue
        if key in unique:
            known = {item["path"]: item for item in unique[key]["input_files"]}
            for item in row["input_files"]:
                known[item["path"]] = item
            unique[key]["input_files"] = [known[k] for k in sorted(known)]
        else:
            unique[key] = row
    paragraphs = [unique[key] for key in sorted(unique)]
    with (work_dir / "paragraphs.jsonl").open("w", encoding="utf-8") as handle:
        for row in paragraphs:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")

    metadata_by_source = {}
    for row in paragraphs:
        metadata_by_source.setdefault(row["source_id"], row["source_metadata"])
    sources = []
    for source_id in sorted(set(list(source_file_map) + list(metadata_by_source))):
        files = sorted(source_file_map.get(source_id, {}).values(), key=lambda x: x["path"])
        sources.append({
            "source_id": source_id,
            "metadata": metadata_by_source.get(source_id, {"source_id": source_id}),
            "paragraph_count": sum(1 for row in paragraphs if row["source_id"] == source_id),
            "input_files": files,
            "locator_kind": "JATS paragraph id; PDF page numbers are not available",
        })
    inventory = {
        "schema_version": "source-audited-graph.inventory.v1",
        "sources": sources,
        "input_files": input_files,
        "paragraph_count": len(paragraphs),
        "uncertainty": uncertainty,
    }
    write_json(work_dir / "source_inventory.json", inventory)
    preparation = {
        "schema_version": "source-audited-graph.preparation.v1",
        "case_id": result["case_id"],
        "paragraph_count": len(paragraphs),
        "source_count": len(sources),
        "uncertainty": uncertainty,
        "contract_fields": contract_fields(case),
    }
    write_json(work_dir / "preparation.json", preparation)
    result["sources"] = sources
    result["uncertainty"] = uncertainty + ["Graph extraction and queries await agent work/graph.json and work/queries.json."]
    result["change_records"] = [
        "Partial output_contract skeleton written before material scanning.",
        "Scanned %d input files; extracted %d unique paragraphs from %d sources." % (len(input_files), len(paragraphs), len(sources)),
    ]
    write_json(output_dir / "result.json", result)
    print("prepare: %d paragraphs, %d sources; result.json remains partial" % (len(paragraphs), len(sources)))
    return 0


def load_work_graph(work_dir, errors):
    path = work_dir / "graph.json"
    try:
        graph = read_json(path)
        if not isinstance(graph, dict):
            raise ValueError("graph root must be an object")
    except Exception as exc:
        errors.append({"code": "graph_load", "message": "Cannot load work/graph.json: %s" % exc})
        graph = {}
    for key in ("nodes", "edges", "alignment_decisions", "conflicts"):
        if not isinstance(graph.get(key), list):
            errors.append({"code": "graph_schema", "message": "%s must be a list." % key})
            graph[key] = []
    if not isinstance(graph.get("result_overrides"), dict):
        errors.append({"code": "graph_schema", "message": "result_overrides must be an object (use {} when no overrides are needed)."})
        graph["result_overrides"] = {}
    if not isinstance(graph.get("uncertainty", []), list):
        errors.append({"code": "graph_schema", "message": "uncertainty must be a list when present."})
        graph["uncertainty"] = []
    return graph


def load_paragraphs(work_dir, errors):
    rows = []
    path = work_dir / "paragraphs.jsonl"
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if line.strip():
                    row = json.loads(line)
                    row["_line"] = line_number
                    rows.append(row)
    except Exception as exc:
        errors.append({"code": "preparation_missing", "message": "Cannot load paragraphs.jsonl; run prepare first: %s" % exc})
    lookup = {}
    for row in rows:
        lookup.setdefault((row.get("source_id"), row.get("paragraph_id")), []).append(row)
    return rows, lookup


def validate_evidence(owner_id, items, lookup, errors, require_mode=None):
    if not isinstance(items, list) or not items:
        errors.append({"code": "evidence_missing", "owner": owner_id, "message": "Every substantive node/edge needs at least one evidence item."})
        return
    for index, evidence in enumerate(items):
        label = "%s evidence[%d]" % (owner_id, index)
        if not isinstance(evidence, dict):
            errors.append({"code": "evidence_schema", "owner": owner_id, "message": label + " must be an object."})
            continue
        source_id = evidence.get("source_id")
        paragraph_id = evidence.get("paragraph_id")
        quote = evidence.get("quote")
        mode = evidence.get("evidence_mode", require_mode)
        if mode not in EVIDENCE_MODES:
            errors.append({"code": "evidence_mode", "owner": owner_id, "message": label + " has invalid evidence_mode %r." % mode})
        if require_mode and evidence.get("evidence_mode", require_mode) != require_mode:
            errors.append({"code": "evidence_mode_mismatch", "owner": owner_id, "message": label + " must match edge evidence_mode %s." % require_mode})
        if not isinstance(quote, str) or not quote.strip() or len(quote) > 600:
            errors.append({"code": "quote_length", "owner": owner_id, "message": label + " quote must be 1-600 characters."})
            continue
        matches = lookup.get((source_id, paragraph_id), [])
        if not matches:
            errors.append({"code": "evidence_locator", "owner": owner_id, "message": label + " has unknown source_id+paragraph_id %r/%r." % (source_id, paragraph_id)})
            continue
        if len({row.get("text") for row in matches}) > 1:
            errors.append({"code": "evidence_ambiguous", "owner": owner_id, "message": label + " points to conflicting duplicate paragraphs."})
            continue
        if not any(quote in row.get("text", "") for row in matches):
            errors.append({"code": "bad_quote", "owner": owner_id, "message": label + " quote is not an exact substring of the cited paragraph."})


def validate_graph(graph, paragraph_lookup, source_count, errors, warnings):
    nodes = graph["nodes"]
    edges = graph["edges"]
    if not nodes:
        errors.append({"code": "graph_empty", "message": "At least one substantive node is required."})
    if not edges:
        errors.append({"code": "graph_empty", "message": "At least one substantive edge is required."})
    if source_count < 2:
        errors.append({"code": "sources_insufficient", "message": "The dual-paper task has fewer than two extracted source_ids; status must remain partial."})
    node_by_id = {}
    all_ids = set()
    for index, node in enumerate(nodes):
        owner = "nodes[%d]" % index
        if not isinstance(node, dict):
            errors.append({"code": "node_schema", "owner": owner, "message": "Node must be an object."})
            continue
        node_id = node.get("id")
        owner = str(node_id or owner)
        if not isinstance(node_id, str) or not node_id.strip():
            errors.append({"code": "node_id", "owner": owner, "message": "Node id must be a non-empty string."})
        elif node_id in all_ids:
            errors.append({"code": "duplicate_id", "owner": owner, "message": "Duplicate graph object id."})
        else:
            node_by_id[node_id] = node
            all_ids.add(node_id)
        if not clean_text(node.get("label")) or not clean_text(node.get("type")):
            errors.append({"code": "node_schema", "owner": owner, "message": "Node label and type are required."})
        if "aliases" in node and not isinstance(node["aliases"], list):
            errors.append({"code": "node_schema", "owner": owner, "message": "aliases must be a list."})
        validate_evidence(owner, node.get("evidence"), paragraph_lookup, errors)

    edge_by_id = {}
    for index, edge in enumerate(edges):
        owner = "edges[%d]" % index
        if not isinstance(edge, dict):
            errors.append({"code": "edge_schema", "owner": owner, "message": "Edge must be an object."})
            continue
        edge_id = edge.get("id")
        owner = str(edge_id or owner)
        if not isinstance(edge_id, str) or not edge_id.strip():
            errors.append({"code": "edge_id", "owner": owner, "message": "Edge id must be a non-empty string."})
        elif edge_id in all_ids:
            errors.append({"code": "duplicate_id", "owner": owner, "message": "Duplicate graph object id."})
        else:
            edge_by_id[edge_id] = edge
            all_ids.add(edge_id)
        if edge.get("source") not in node_by_id or edge.get("target") not in node_by_id:
            errors.append({"code": "dangling_edge", "owner": owner, "message": "Edge source and target must reference declared nodes."})
        if not clean_text(edge.get("type")):
            errors.append({"code": "edge_type", "owner": owner, "message": "Edge type is required."})
        if edge.get("direction") not in {"directed", "undirected"}:
            errors.append({"code": "edge_direction", "owner": owner, "message": "direction must be directed or undirected; directed means source->target as written."})
        if "conditions" not in edge or edge.get("conditions") is None:
            errors.append({"code": "edge_conditions", "owner": owner, "message": "conditions is required; use [] or 'not reported' when the evidence does not state conditions."})
        mode = edge.get("evidence_mode")
        claim = edge.get("claim_type")
        if mode not in EVIDENCE_MODES:
            errors.append({"code": "evidence_mode", "owner": owner, "message": "Invalid edge evidence_mode %r." % mode})
        if claim not in CLAIM_TYPES:
            errors.append({"code": "claim_type", "owner": owner, "message": "Invalid or missing claim_type; cooccurrence and hypothesis cannot be direct_fact."})
        elif mode and CLAIM_MODE[claim] != mode:
            errors.append({"code": "claim_evidence_mismatch", "owner": owner, "message": "claim_type %s requires evidence_mode %s, not %s." % (claim, CLAIM_MODE[claim], mode)})
        if claim == "prior_work" and not clean_text(edge.get("attribution")):
            errors.append({"code": "attribution_missing", "owner": owner, "message": "reported_prior_work requires attribution naming the cited actors as stated in text."})
        validate_evidence(owner, edge.get("evidence"), paragraph_lookup, errors, mode if mode in EVIDENCE_MODES else None)

    for index, decision in enumerate(graph["alignment_decisions"]):
        owner = "alignment_decisions[%d]" % index
        if not isinstance(decision, dict):
            errors.append({"code": "alignment_schema", "owner": owner, "message": "Alignment decision must be an object."})
            continue
        kind = decision.get("decision")
        if kind not in {"merge", "keep_distinct", "uncertain"}:
            errors.append({"code": "alignment_decision", "owner": owner, "message": "decision must be merge, keep_distinct, or uncertain."})
        if not clean_text(decision.get("rationale")):
            errors.append({"code": "alignment_rationale", "owner": owner, "message": "Every merge/keep_distinct/uncertain decision needs an explicit rationale."})
        if kind == "merge":
            canonical = node_by_id.get(decision.get("canonical_node_id"))
            if canonical is None:
                errors.append({"code": "alignment_canonical", "owner": owner, "message": "merge canonical_node_id must reference an existing node."})
            else:
                canonical_evidence = canonical.get("evidence") if isinstance(canonical.get("evidence"), list) else []
                canonical_sources = {e.get("source_id") for e in canonical_evidence if isinstance(e, dict)}
                if len(canonical_sources) < 2:
                    errors.append({"code": "alignment_node_provenance", "owner": owner, "message": "The canonical node itself must retain exact evidence from both merged source_ids."})
            if not isinstance(decision.get("candidate_labels"), list) or len(decision["candidate_labels"]) < 2:
                errors.append({"code": "alignment_candidates", "owner": owner, "message": "merge needs at least two compared candidate_labels."})
            validate_evidence(owner, decision.get("evidence"), paragraph_lookup, errors)
            decision_evidence = decision.get("evidence") if isinstance(decision.get("evidence"), list) else []
            evidence_sources = {e.get("source_id") for e in decision_evidence if isinstance(e, dict)}
            if len(evidence_sources) < 2:
                errors.append({"code": "alignment_cross_source", "owner": owner, "message": "A merge decision needs exact evidence from at least two source_ids."})
        else:
            ids = decision.get("node_ids")
            if not isinstance(ids, list) or len(ids) < 2 or any(x not in node_by_id for x in ids):
                errors.append({"code": "alignment_nodes", "owner": owner, "message": "keep_distinct/uncertain needs at least two existing node_ids."})
    if source_count >= 2:
        cross_source = False
        for decision in graph["alignment_decisions"]:
            if not isinstance(decision, dict):
                continue
            if decision.get("decision") == "merge":
                cross_source = True
            ids = decision.get("node_ids", [])
            sources = set()
            for node_id in ids if isinstance(ids, list) else []:
                node_evidence = node_by_id.get(node_id, {}).get("evidence", [])
                if not isinstance(node_evidence, list):
                    node_evidence = []
                for ev in node_evidence:
                    if isinstance(ev, dict):
                        sources.add(ev.get("source_id"))
            if len(sources) >= 2:
                cross_source = True
        if not cross_source:
            errors.append({"code": "alignment_missing", "message": "Dual-source graph needs at least one explicit cross-source alignment decision."})

    for index, conflict in enumerate(graph["conflicts"]):
        owner = "conflicts[%d]" % index
        if not isinstance(conflict, dict):
            errors.append({"code": "conflict_schema", "owner": owner, "message": "Conflict must be an object."})
            continue
        ids = conflict.get("item_ids")
        if not clean_text(conflict.get("description")) or conflict.get("status") not in {"retained", "uncertain", "resolved"}:
            errors.append({"code": "conflict_schema", "owner": owner, "message": "Conflict needs description and status retained/uncertain/resolved."})
        if not isinstance(ids, list) or len(ids) < 2 or any(x not in all_ids for x in ids):
            errors.append({"code": "conflict_items", "owner": owner, "message": "Conflict must retain/reference at least two existing node or edge item_ids."})
        if conflict.get("status") == "resolved" and not clean_text(conflict.get("resolution_reason")):
            errors.append({"code": "conflict_resolution", "owner": owner, "message": "Resolved conflict needs resolution_reason; otherwise retain it as retained/uncertain."})
    return node_by_id, edge_by_id


def resolve_node(query, key, node_by_id):
    explicit = query.get(key)
    if explicit in node_by_id:
        return node_by_id[explicit]
    term = clean_text(query.get(key + "_q", query.get("q"))).casefold()
    if not term:
        return None
    exact = []
    partial = []
    for node in node_by_id.values():
        labels = [node.get("id", ""), node.get("label", "")] + node.get("aliases", [])
        folded = [clean_text(x).casefold() for x in labels]
        if term in folded:
            exact.append(node)
        elif any(term in label for label in folded):
            partial.append(node)
    matches = exact or partial
    return matches[0] if len(matches) == 1 else None


def query_evidence(nodes, edges, inventory_by_source):
    output = []
    seen = set()
    for owner_kind, owner in ([('node', n) for n in nodes] + [('edge', e) for e in edges]):
        if not isinstance(owner, dict):
            continue
        owner_evidence = owner.get("evidence") if isinstance(owner.get("evidence"), list) else []
        for evidence in owner_evidence:
            if not isinstance(evidence, dict):
                continue
            key = (owner_kind, owner.get("id"), evidence.get("source_id"), evidence.get("paragraph_id"), evidence.get("quote"))
            if key in seen:
                continue
            seen.add(key)
            item = {
                "owner_kind": owner_kind,
                "owner_id": owner.get("id"),
                "source_id": evidence.get("source_id"),
                "paragraph_id": evidence.get("paragraph_id"),
                "quote": evidence.get("quote"),
                "evidence_mode": evidence.get("evidence_mode", owner.get("evidence_mode")),
                "locator": {"kind": "jats_paragraph", "pdf_page": None},
            }
            source = inventory_by_source.get(evidence.get("source_id"), {})
            metadata = source.get("metadata", {})
            item["source"] = {"doi": metadata.get("doi"), "title": metadata.get("title"), "authors": metadata.get("authors")}
            output.append(item)
    return output


def empty_query_result(query, explanation):
    return {
        "id": query.get("id"),
        "mode": query.get("mode"),
        "query": query,
        "status": "empty",
        "matches": [],
        "subgraph": {"nodes": [], "edges": []},
        "evidence": [],
        "unknowns": [explanation],
        "explanation": explanation,
    }


def hit_query_result(query, nodes, edges, inventory_by_source, matches=None, explanation=""):
    node_map = {node.get("id"): node for node in nodes}
    edge_map = {edge.get("id"): edge for edge in edges}
    nodes = list(node_map.values())
    edges = list(edge_map.values())
    return {
        "id": query.get("id"),
        "mode": query.get("mode"),
        "query": query,
        "status": "hit",
        "matches": matches if matches is not None else [n.get("id") for n in nodes],
        "subgraph": {"nodes": nodes, "edges": edges},
        "evidence": query_evidence(nodes, edges, inventory_by_source),
        "unknowns": [],
        "explanation": explanation or "Executed against the finalized graph; evidence is bound to exact JATS paragraph quotes.",
    }


def execute_query(query, node_by_id, edge_by_id, inventory_by_source):
    if not isinstance(query, dict) or query.get("mode") not in SUPPORTED_QUERY_MODES:
        return empty_query_result(query if isinstance(query, dict) else {}, "Unsupported query mode or non-object query; use find, neighbors, path, or evidence.")
    mode = query["mode"]
    nodes = list(node_by_id.values())
    edges = list(edge_by_id.values())
    if mode == "find":
        term = clean_text(query.get("q", query.get("term", query.get("text")))).casefold()
        type_filter = query.get("node_type")
        matched = []
        for node in nodes:
            labels = [node.get("id", ""), node.get("label", "")] + node.get("aliases", [])
            if term and any(term in clean_text(label).casefold() for label in labels):
                if type_filter is None or node.get("type") == type_filter:
                    matched.append(node)
        if not matched:
            return empty_query_result(query, "No node label, alias, or id matched the find query; this is unknown, not a negated scientific claim.")
        matched_ids = {n["id"] for n in matched}
        related_edges = [e for e in edges if e.get("source") in matched_ids or e.get("target") in matched_ids]
        related_nodes = {n["id"]: n for n in matched}
        for edge in related_edges:
            for key in ("source", "target"):
                if edge.get(key) in node_by_id:
                    related_nodes[edge[key]] = node_by_id[edge[key]]
        return hit_query_result(query, list(related_nodes.values()), related_edges, inventory_by_source, [n["id"] for n in matched])

    if mode == "neighbors":
        start = resolve_node(query, "node_id", node_by_id)
        if not start:
            return empty_query_result(query, "The neighbors start node is absent or ambiguous; no neighborhood can be established.")
        depth = query.get("depth", 1)
        if not isinstance(depth, int) or isinstance(depth, bool) or not 1 <= depth <= 3:
            return empty_query_result(query, "neighbors depth must be an integer from 1 to 3.")
        direction = query.get("direction", "both")
        if direction not in {"both", "in", "out"}:
            return empty_query_result(query, "neighbors direction must be both, in, or out.")
        visited = {start["id"]}
        selected_edges = {}
        frontier = {start["id"]}
        for _ in range(depth):
            next_frontier = set()
            for edge in edges:
                source, target = edge.get("source"), edge.get("target")
                forward = source in frontier and (direction in {"both", "out"} or edge.get("direction") == "undirected")
                backward = target in frontier and (direction in {"both", "in"} or edge.get("direction") == "undirected")
                if forward or backward:
                    selected_edges[edge["id"]] = edge
                    for node_id in (source, target):
                        if node_id not in visited:
                            visited.add(node_id)
                            next_frontier.add(node_id)
            frontier = next_frontier
            if not frontier:
                break
        related_nodes = [node_by_id[x] for x in visited if x in node_by_id]
        return hit_query_result(query, related_nodes, list(selected_edges.values()), inventory_by_source, [start["id"]])

    if mode == "path":
        start = resolve_node(query, "from", node_by_id)
        end = resolve_node(query, "to", node_by_id)
        if not start or not end:
            return empty_query_result(query, "Path endpoints are absent or ambiguous; use from/to ids or unambiguous from_q/to_q labels.")
        respect = query.get("respect_direction", True)
        queue = deque([start["id"]])
        previous = {start["id"]: None}
        previous_edge = {}
        while queue:
            current = queue.popleft()
            if current == end["id"]:
                break
            for edge in edges:
                candidates = []
                if edge.get("source") == current:
                    candidates.append(edge.get("target"))
                if edge.get("target") == current and (not respect or edge.get("direction") == "undirected"):
                    candidates.append(edge.get("source"))
                for nxt in candidates:
                    if nxt not in previous:
                        previous[nxt] = current
                        previous_edge[nxt] = edge["id"]
                        queue.append(nxt)
        if end["id"] not in previous:
            return empty_query_result(query, "No path exists under the requested direction semantics; this does not prove scientific unrelatedness.")
        path_nodes = []
        path_edges = []
        current = end["id"]
        while current is not None:
            path_nodes.append(node_by_id[current])
            if current in previous_edge:
                path_edges.append(edge_by_id[previous_edge[current]])
            current = previous[current]
        path_nodes.reverse()
        path_edges.reverse()
        return hit_query_result(query, path_nodes, path_edges, inventory_by_source, [n["id"] for n in path_nodes], "One shortest directed path (or undirected path when respect_direction=false).")

    # evidence mode: select by owner id or by exact paragraph locator.
    selected_nodes = []
    selected_edges = []
    if query.get("node_id") in node_by_id:
        selected_nodes = [node_by_id[query["node_id"]]]
    elif query.get("edge_id") in edge_by_id:
        edge = edge_by_id[query["edge_id"]]
        selected_edges = [edge]
        selected_nodes = [node_by_id[x] for x in (edge.get("source"), edge.get("target")) if x in node_by_id]
    elif query.get("source_id") and query.get("paragraph_id"):
        source_id, paragraph_id = query["source_id"], query["paragraph_id"]
        selected_nodes = [n for n in nodes if any(e.get("source_id") == source_id and e.get("paragraph_id") == paragraph_id for e in n.get("evidence", []) if isinstance(e, dict))]
        selected_edges = [e for e in edges if any(x.get("source_id") == source_id and x.get("paragraph_id") == paragraph_id for x in e.get("evidence", []) if isinstance(x, dict))]
    if not selected_nodes and not selected_edges:
        return empty_query_result(query, "No graph object carries the requested evidence owner or source_id+paragraph_id locator.")
    return hit_query_result(query, selected_nodes, selected_edges, inventory_by_source)


def markdown_escape(value):
    return clean_text(value).replace("|", "\\|")


def build_evidence_report(graph, inventory, query_results, validation):
    lines = [
        "# Evidence report",
        "",
        "Status: **%s**. Locators are JATS paragraph IDs, not PDF pages. Quotes are checked as exact substrings by `evidence_graph.py`." % validation["status"],
        "",
        "## Source inventory and authenticity",
        "",
        "| source_id | DOI | title | paragraphs | input SHA256 |",
        "|---|---|---|---:|---|",
    ]
    for source in inventory.get("sources", []):
        if not isinstance(source, dict):
            continue
        meta = source.get("metadata", {})
        hashes = "<br>".join("%s: `%s`" % (x["path"], x["sha256"]) for x in source.get("input_files", []))
        lines.append("| %s | %s | %s | %d | %s |" % (
            markdown_escape(source.get("source_id")), markdown_escape(meta.get("doi")),
            markdown_escape(meta.get("title")), source.get("paragraph_count", 0), hashes,
        ))
    lines.extend(["", "## Nodes and exact evidence", ""])
    for node in graph.get("nodes", []):
        if not isinstance(node, dict):
            lines.append("- Invalid non-object node retained in graph.json; see validation errors.")
            continue
        lines.append("### Node `%s`: %s" % (node.get("id"), markdown_escape(node.get("label"))))
        node_evidence = node.get("evidence") if isinstance(node.get("evidence"), list) else []
        for ev in node_evidence:
            if isinstance(ev, dict):
                lines.append("- `%s` / `%s` / %s: “%s”" % (ev.get("source_id"), ev.get("paragraph_id"), ev.get("evidence_mode"), markdown_escape(ev.get("quote"))))
        lines.append("")
    lines.extend(["## Edges, semantics, and exact evidence", ""])
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            lines.append("- Invalid non-object edge retained in graph.json; see validation errors.")
            continue
        lines.append("### Edge `%s`: %s —%s→ %s" % (edge.get("id"), edge.get("source"), edge.get("type"), edge.get("target")))
        lines.append("- direction: `%s`; claim_type: `%s`; evidence_mode: `%s`; conditions: `%s`" % (
            edge.get("direction"), edge.get("claim_type"), edge.get("evidence_mode"), markdown_escape(json.dumps(edge.get("conditions"), ensure_ascii=False)),
        ))
        if edge.get("attribution"):
            lines.append("- prior-work attribution: %s" % markdown_escape(edge.get("attribution")))
        edge_evidence = edge.get("evidence") if isinstance(edge.get("evidence"), list) else []
        for ev in edge_evidence:
            if isinstance(ev, dict):
                lines.append("- `%s` / `%s`: “%s”" % (ev.get("source_id"), ev.get("paragraph_id"), markdown_escape(ev.get("quote"))))
        lines.append("")
    lines.extend(["## Alignment decisions", ""])
    if not graph.get("alignment_decisions"):
        lines.append("None recorded.")
    for decision in graph.get("alignment_decisions", []):
        if isinstance(decision, dict):
            lines.append("- **%s** — %s" % (decision.get("decision"), markdown_escape(decision.get("rationale"))))
    lines.extend(["", "## Conflicts retained", ""])
    if not graph.get("conflicts"):
        lines.append("No conflicts were asserted by the agent. This is not proof that none exist.")
    for conflict in graph.get("conflicts", []):
        if isinstance(conflict, dict):
            lines.append("- `%s` (%s): %s" % (markdown_escape(conflict.get("id")), conflict.get("status"), markdown_escape(conflict.get("description"))))
    lines.extend(["", "## Executed queries", ""])
    for result in query_results:
        lines.append("- `%s` / `%s`: **%s**; %d nodes, %d edges, %d evidence bindings. %s" % (
            result.get("id"), result.get("mode"), result.get("status"), len(result.get("subgraph", {}).get("nodes", [])),
            len(result.get("subgraph", {}).get("edges", [])), len(result.get("evidence", [])), markdown_escape(result.get("explanation")),
        ))
    lines.extend(["", "## Validation and uncertainty", ""])
    for error in validation.get("errors", []):
        lines.append("- ERROR `%s`: %s" % (error.get("code"), markdown_escape(error.get("message"))))
    for item in inventory.get("uncertainty", []) + graph.get("uncertainty", []):
        lines.append("- UNCERTAINTY: %s" % markdown_escape(item))
    lines.append("")
    return "\n".join(lines)


def finalize(args):
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    errors = []
    warnings = []
    try:
        case = read_json(input_dir / "case.json")
        if not isinstance(case, dict):
            case = {}
    except Exception:
        case = {}
    try:
        result = read_json(output_dir / "result.json")
        if not isinstance(result, dict) or result.get("case_id") != case.get("case_id"):
            result = initial_result(case)
    except Exception:
        result = initial_result(case)
    result["case_id"] = case.get("case_id")
    result["status"] = "partial"
    # Preserve a partial contract even if every subsequent read fails.
    write_json(output_dir / "result.json", result)

    graph = load_work_graph(work_dir, errors)
    rows, paragraph_lookup = load_paragraphs(work_dir, errors)
    try:
        inventory = read_json(work_dir / "source_inventory.json")
        if not isinstance(inventory, dict):
            raise ValueError("inventory root must be an object")
    except Exception as exc:
        errors.append({"code": "preparation_missing", "message": "Cannot load source_inventory.json; run prepare first: %s" % exc})
        inventory = {"sources": [], "uncertainty": []}
    inventory_by_source = {s.get("source_id"): s for s in inventory.get("sources", []) if isinstance(s, dict)}
    for source_id, source in inventory_by_source.items():
        metadata = source.get("metadata", {})
        declared_hash = metadata.get("source_sha256", metadata.get("sha256"))
        declared_file = clean_text(metadata.get("file", metadata.get("path")))
        if declared_hash:
            candidates = [x for x in source.get("input_files", []) if not declared_file or x.get("path") == declared_file]
            actual = candidates[0] if len(candidates) == 1 else None
            check = {
                "declared_file": declared_file or None,
                "declared_sha256": declared_hash,
                "actual_sha256": actual.get("sha256") if actual else None,
                "match": bool(actual and actual.get("sha256") == declared_hash),
            }
            source["declared_hash_check"] = check
            if not check["match"]:
                errors.append({"code": "source_hash_mismatch", "owner": str(source_id), "message": "Manifest source hash does not match one unambiguous actual input file."})
    node_by_id, edge_by_id = validate_graph(graph, paragraph_lookup, len(inventory_by_source), errors, warnings)

    try:
        queries_data = read_json(work_dir / "queries.json")
        queries = queries_data.get("queries") if isinstance(queries_data, dict) else queries_data
        if not isinstance(queries, list):
            raise ValueError("queries root must be a list or an object containing a queries list")
    except Exception as exc:
        errors.append({"code": "queries_load", "message": "Cannot load work/queries.json: %s" % exc})
        queries = []
    if len(queries) < 3:
        errors.append({"code": "queries_insufficient", "message": "At least three actual queries are required for complete; found %d." % len(queries)})
    query_results = []
    for index, query in enumerate(queries):
        if not isinstance(query, dict):
            errors.append({"code": "query_schema", "owner": "queries[%d]" % index, "message": "Query must be an object."})
            query_results.append(empty_query_result({}, "Non-object query cannot be executed."))
            continue
        query = copy.deepcopy(query)
        query.setdefault("id", "q%02d" % (index + 1))
        if query.get("mode") not in SUPPORTED_QUERY_MODES:
            errors.append({"code": "query_mode", "owner": str(query.get("id")), "message": "Unsupported mode; use find, neighbors, path, or evidence."})
        try:
            outcome = execute_query(query, node_by_id, edge_by_id, inventory_by_source)
        except Exception as exc:
            errors.append({"code": "query_execution", "owner": str(query.get("id")), "message": "Query failed safely: %s" % exc})
            outcome = empty_query_result(query, "Query execution failed; see validation.json.")
        if outcome["status"] == "empty":
            warnings.append({"code": "query_empty", "owner": str(query.get("id")), "message": outcome["explanation"]})
        query_results.append(outcome)

    checks = [
        {"id": "source_count", "status": "pass" if len(inventory_by_source) >= 2 else "fail", "value": len(inventory_by_source)},
        {"id": "paragraphs", "status": "pass" if rows else "fail", "value": len(rows)},
        {"id": "queries", "status": "pass" if len(queries) >= 3 else "fail", "value": len(queries)},
        {"id": "evidence_and_graph", "status": "fail" if any(e["code"] not in {"queries_load", "queries_insufficient", "query_mode", "query_schema", "query_execution", "sources_insufficient", "preparation_missing"} for e in errors) else "pass"},
    ]
    validation = {
        "schema_version": "source-audited-graph.validation.v1",
        "status": "partial" if errors else "complete",
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "counts": {
            "sources": len(inventory_by_source), "paragraphs": len(rows), "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]), "alignment_decisions": len(graph["alignment_decisions"]),
            "conflicts": len(graph["conflicts"]), "queries": len(query_results),
            "nonempty_queries": sum(1 for x in query_results if x["status"] == "hit"),
        },
        "exit_policy": "0 only when complete; 2 when any validation error is present; artifacts are retained in both cases",
    }
    graph_output = {
        "schema_version": "source-audited-graph.graph.v1",
        "case_id": case.get("case_id"),
        "status": validation["status"],
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "alignment_decisions": graph["alignment_decisions"],
        "conflicts": graph["conflicts"],
        "uncertainty": graph.get("uncertainty", []),
    }
    write_json(output_dir / "graph.json", graph_output)
    write_json(output_dir / "queries.json", {
        "schema_version": "source-audited-graph.queries.v1",
        "case_id": case.get("case_id"),
        "status": validation["status"],
        "results": query_results,
    })
    write_json(output_dir / "validation.json", validation)
    report = build_evidence_report(graph_output, inventory, query_results, validation)
    write_text(output_dir / "evidence_report.md", report)

    overrides = graph.get("result_overrides", {})
    reserved = {"case_id", "status", "sources", "uncertainty", "change_records", "output_files", "validation_status"}
    for key, value in overrides.items():
        if key in reserved:
            warnings.append({"code": "override_reserved", "message": "Ignored reserved result_overrides key %s." % key})
        else:
            result[key] = copy.deepcopy(value)
    if any(item.get("code") == "override_reserved" for item in warnings):
        write_json(output_dir / "validation.json", validation)
    result["status"] = validation["status"]
    result["sources"] = inventory.get("sources", [])
    result["uncertainty"] = inventory.get("uncertainty", []) + graph.get("uncertainty", [])
    result["uncertainty"] += [x["explanation"] for x in query_results if x["status"] == "empty"]
    if errors:
        result["uncertainty"] += ["Validation failed: " + e["message"] for e in errors]
    result["change_records"] = [
        "prepare wrote a partial output_contract skeleton before scanning materials.",
        "prepare hashed inputs and bound paragraphs to article-local source metadata.",
        "finalize validated graph evidence, alignments, conflicts, and executed %d queries." % len(query_results),
        "finalize retained all five output artifacts with status=%s." % validation["status"],
    ]
    result["validation_status"] = validation["status"]
    result.pop("contract_placeholders", None)
    result["contract_fields_initialized"] = sorted(contract_fields(case))
    result["output_files"] = ["graph.json", "queries.json", "evidence_report.md", "validation.json", "result.json"]
    write_json(output_dir / "result.json", result)
    print("finalize: %s; %d errors, %d queries" % (validation["status"], len(errors), len(query_results)))
    return 0 if not errors else 2


def parser():
    root = argparse.ArgumentParser(description="Prepare and finalize a source-audited literature evidence graph.")
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("prepare", "finalize"):
        command = sub.add_parser(name)
        command.add_argument("--input-dir", default="/input")
        command.add_argument("--work-dir", default="/app/work")
        command.add_argument("--output-dir", default="/app/output")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "prepare":
        return prepare(args)
    if args.command == "finalize":
        return finalize(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
