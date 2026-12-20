#!/usr/bin/env python3
"""Deterministic downstream Nanopublication assembly; Python 3 standard library only.

The scientific reading and canonical packet are intentionally agent-authored. This
program validates structure/source integrity and serializes that packet; it does
not retrieve evidence, judge scientific truth, or perform RDF reasoning.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path, PurePosixPath
from urllib.parse import quote

VERSION = "1.0.0"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"
NP = "http://www.nanopub.org/nschema#"
PROV = "http://www.w3.org/ns/prov#"
DCTERMS = "http://purl.org/dc/terms/"
NRC = "urn:nrc:vocab:"
PREFIXES = {
    "rdf": RDF,
    "rdfs": RDFS,
    "xsd": XSD,
    "np": NP,
    "prov": PROV,
    "dcterms": DCTERMS,
    "nrc": NRC,
}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
LANG_RE = re.compile(r"^[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
GRAPH_RE = re.compile(r"^GRAPH\s+<([^>]+)>\s*\{$", re.MULTILINE)
LOCATORS = ("page", "section", "paragraph", "sentence", "figure", "table", "field", "formula", "line", "fragment")
ARTIFACT_NAMES = ("nanopublications.trig.txt", "nanopublications.json", "reading.html")


class PacketError(Exception):
    def __init__(self, issues):
        self.issues = issues
        super().__init__("; ".join(issue["message"] for issue in issues))


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def pretty_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def read_text(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return handle.read()


def write_text(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def write_json(path, value):
    write_text(path, pretty_json(value))


def issue(code, message, path=None):
    value = {"code": code, "message": message}
    if path is not None:
        value["path"] = path
    return value


def validate_unicode(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            raise ValueError(f"{label} contains an unpaired surrogate")


def safe_iri(value, label="IRI"):
    """Return a legal serialized IRI, percent-encoding Unicode and disallowed bytes."""
    validate_unicode(value, label)
    if not SCHEME_RE.match(value):
        raise ValueError(f"{label} must be absolute or a declared local node key")
    for char in value:
        code = ord(char)
        if code < 0x20 or code == 0x7F or char.isspace():
            raise ValueError(f"{label} contains whitespace or a control character")
    for match in re.finditer("%", value):
        if not re.match(r"^[0-9A-Fa-f]{2}", value[match.start() + 1:match.start() + 3]):
            raise ValueError(f"{label} contains an invalid percent escape")
    # RFC 3987 IRI characters are retained where safe; delimiters forbidden by
    # Turtle's IREF production and non-ASCII code points are percent-encoded.
    return quote(value, safe=":/?#[]@!$&'()*+,;=%._~-", encoding="utf-8", errors="strict")


def local_iri(fingerprint, suffix):
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$", suffix):
        # Suffixes are program-generated from validated IDs plus fixed labels.
        raise ValueError(f"unsafe local identifier suffix: {suffix!r}")
    return f"urn:nrc:local:{fingerprint}:{suffix}"


def resolve_ref(value, fingerprint, label="node reference"):
    validate_unicode(value, label)
    if SCHEME_RE.match(value):
        return safe_iri(value, label)
    if not ID_RE.match(value):
        raise ValueError(f"{label} is not a safe local node key")
    return local_iri(fingerprint, "node:" + value)


def literal(value, datatype=None, language=None):
    if datatype is None:
        if isinstance(value, bool):
            datatype = XSD + "boolean"
        elif isinstance(value, int):
            datatype = XSD + "integer"
        elif isinstance(value, float):
            datatype = XSD + "double"
        else:
            datatype = XSD + "string"
    elif datatype.startswith("xsd:"):
        datatype = XSD + datatype[4:]
    if language is not None and datatype != XSD + "string":
        raise ValueError("a language-tagged literal cannot have a non-string datatype")
    if language is not None and not LANG_RE.match(language):
        raise ValueError("invalid language tag")
    if isinstance(value, bool):
        lexical = "true" if value else "false"
        if datatype not in (XSD + "boolean", XSD + "string"):
            raise ValueError("boolean value has incompatible datatype")
    elif isinstance(value, int) and not isinstance(value, bool):
        lexical = str(value)
        if datatype not in (XSD + "integer", XSD + "decimal", XSD + "double", XSD + "string"):
            raise ValueError("integer value has incompatible datatype")
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("NaN and infinity are not valid literal values")
        lexical = format(Decimal(repr(value)), "f") if datatype == XSD + "decimal" else repr(value)
        if datatype not in (XSD + "decimal", XSD + "double", XSD + "string"):
            raise ValueError("floating value has incompatible datatype")
    elif isinstance(value, str):
        validate_unicode(value, "literal")
        lexical = value
        if datatype in (XSD + "integer", XSD + "decimal", XSD + "double", XSD + "boolean"):
            raise ValueError("numeric/boolean datatypes require JSON scalar values")
    else:
        raise ValueError("literal value must be a JSON string, number, or boolean")
    return {"kind": "literal", "value": value, "lexical": lexical, "datatype": datatype, "language": language}


def normalize_object(value, fingerprint, expected=None):
    if not isinstance(value, dict) or value.get("kind") not in ("literal", "iri"):
        raise ValueError("object must be {'kind':'literal',...} or {'kind':'iri','value':...}")
    if value["kind"] == "iri":
        if expected not in (None, "iri"):
            raise ValueError(f"predicate expects {expected}, not an IRI")
        return {"kind": "iri", "value": resolve_ref(value.get("value"), fingerprint, "object IRI")}
    datatype = value.get("datatype")
    if expected and expected != "iri":
        expected_uri = XSD + expected[4:] if expected.startswith("xsd:") else expected
        if datatype is None:
            datatype = expected_uri
        elif datatype.startswith("xsd:"):
            datatype = XSD + datatype[4:]
        if datatype != expected_uri:
            raise ValueError(f"predicate expects {expected_uri}, got {datatype}")
    normalized = literal(value.get("value"), datatype, value.get("language"))
    if expected == "xsd:string" and normalized["datatype"] != XSD + "string":
        raise ValueError("predicate expects a string")
    return normalized


def iri_object(value):
    return {"kind": "iri", "value": value}


def object_sort_key(value):
    if value["kind"] == "iri":
        return "I" + value["value"]
    return "L" + value["lexical"] + (value.get("datatype") or "") + (value.get("language") or "")


def turtle_literal(value):
    chars = []
    escapes = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
    for char in value["lexical"]:
        if char in escapes:
            chars.append(escapes[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            chars.append(f"\\u{ord(char):04X}")
        else:
            chars.append(char)
    result = '"' + "".join(chars) + '"'
    if value.get("language"):
        result += "@" + value["language"]
    elif value["datatype"] != XSD + "string":
        result += "^^<" + safe_iri(value["datatype"], "datatype IRI") + ">"
    return result


def turtle_object(value):
    if value["kind"] == "iri":
        return "<" + safe_iri(value["value"], "object IRI") + ">"
    return turtle_literal(value)


def jsonld_object(value):
    if value["kind"] == "iri":
        return {"@id": value["value"]}
    result = {"@value": value["lexical"]}
    if value.get("language"):
        result["@language"] = value["language"]
    else:
        result["@type"] = value["datatype"]
    return result


def result_object(value):
    # The JSON-LD value shape is also used in result.json to avoid a second,
    # potentially divergent lexical conversion.
    return jsonld_object(value)


def contract_field_specs(contract):
    """Extract declared field paths from common list/map/JSON-schema shapes."""
    if contract is None:
        return []
    if isinstance(contract, list):
        items = contract
    elif isinstance(contract, dict):
        if isinstance(contract.get("fields"), (list, dict)):
            items = contract["fields"]
        elif isinstance(contract.get("required_fields"), (list, dict)):
            items = contract["required_fields"]
        elif isinstance(contract.get("properties"), dict):
            required = contract.get("required")
            required_names = set(required) if isinstance(required, list) else set(contract["properties"])
            # The challenge requires every declared property, not only required ones.
            items = []
            for name, spec in contract["properties"].items():
                item = dict(spec) if isinstance(spec, dict) else {}
                item["path"] = name
                item["required"] = name in required_names
                items.append(item)
        else:
            # In a direct field map, even names such as title/description/type
            # may be declared outputs. Preserve all keys rather than guessing
            # that they are metadata; schema-shaped maps are handled above.
            items = list(contract)
    else:
        return []
    if isinstance(items, dict):
        items = list(items)
    specs = []
    for item in items:
        if isinstance(item, str) and item:
            specs.append({"path": item, "required": True})
        elif isinstance(item, dict):
            path = next((item.get(key) for key in ("path", "name", "key", "field", "id") if isinstance(item.get(key), str) and item.get(key)), None)
            if path:
                specs.append({"path": path, "required": item.get("required", True) is not False})
    # Preserve declaration order but remove duplicate paths.
    unique = []
    seen = set()
    for spec in specs:
        if spec["path"] not in seen:
            seen.add(spec["path"])
            unique.append(spec)
    return unique


def has_path(value, path):
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


def get_path(value, path):
    current = value
    for part in path.split("."):
        current = current[part]
    return current


def set_path(value, path, item):
    parts = path.split(".")
    current = value
    for part in parts[:-1]:
        existing = current.get(part)
        if not isinstance(existing, dict):
            existing = {}
            current[part] = existing
        current = existing
    current[parts[-1]] = item


def source_inventory(source_root, case_path, task_path):
    root = Path(source_root).resolve()
    if not root.is_dir():
        raise ValueError(f"source root is not a directory: {root}")
    excluded = {Path(case_path).resolve(), Path(task_path).resolve()}
    records = []
    for path in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if not path.is_file() or path.is_symlink() or path.resolve() in excluded:
            continue
        relative = path.relative_to(root).as_posix()
        records.append({"path": relative, "sha256": sha256_file(path), "bytes": path.stat().st_size})
    return records


def validate_packet(packet, predicate_map, source_root):
    errors = []
    if not isinstance(packet, dict):
        raise PacketError([issue("packet_not_object", "Canonical packet must be a JSON object.")])
    if packet.get("schema_version") != "1.0":
        errors.append(issue("schema_version", "packet.schema_version must be '1.0'.", "schema_version"))
    sources = packet.get("sources")
    assertions = packet.get("assertions")
    if not isinstance(sources, list) or not sources:
        errors.append(issue("sources_required", "At least one real supplied source is required.", "sources"))
        sources = []
    if not isinstance(assertions, list) or not assertions:
        errors.append(issue("assertions_required", "At least one atomic assertion is required.", "assertions"))
        assertions = []
    source_ids = set()
    source_paths = {}
    root = Path(source_root).resolve()
    for index, source in enumerate(sources):
        path_label = f"sources[{index}]"
        if not isinstance(source, dict):
            errors.append(issue("source_not_object", "Source must be an object.", path_label))
            continue
        sid = source.get("id")
        if not isinstance(sid, str) or not ID_RE.match(sid):
            errors.append(issue("source_id", "Source id must be a safe unique local key.", path_label + ".id"))
        elif sid in source_ids:
            errors.append(issue("duplicate_source_id", f"Duplicate source id: {sid}", path_label + ".id"))
        else:
            source_ids.add(sid)
        if not isinstance(source.get("title"), str) or not source.get("title", "").strip():
            errors.append(issue("source_title", "Source title must come from the supplied material; unknown optional metadata must be omitted.", path_label + ".title"))
        relative = source.get("path")
        if not isinstance(relative, str) or not relative or PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts:
            errors.append(issue("source_path", "Source path must be a safe relative path beneath source-root.", path_label + ".path"))
            continue
        source_path = (root / Path(PurePosixPath(relative))).resolve()
        try:
            source_path.relative_to(root)
        except ValueError:
            errors.append(issue("source_path_escape", "Source path escapes source-root.", path_label + ".path"))
            continue
        if not source_path.is_file() or source_path.is_symlink():
            errors.append(issue("source_missing", f"Actual source file is missing or is a symlink: {relative}", path_label + ".path"))
            continue
        source_paths[sid] = source_path
        actual_hash = sha256_file(source_path)
        if source.get("sha256") != actual_hash:
            errors.append(issue("source_hash", f"Source sha256 must equal actual file hash {actual_hash}.", path_label + ".sha256"))
        for optional in ("doi", "year", "version", "url", "metadata_notes"):
            if optional in source and source[optional] is not None and not isinstance(source[optional], (str, int)):
                errors.append(issue("source_metadata", f"Optional source {optional} must be a string/number or omitted.", path_label + "." + optional))
        if "authors" in source and source["authors"] is not None:
            if not isinstance(source["authors"], list) or not all(isinstance(author, str) and author.strip() for author in source["authors"]):
                errors.append(issue("source_authors", "Authors must be a list of names transcribed from the material, or omitted.", path_label + ".authors"))
    assertion_ids = set()
    predicates = predicate_map.get("assertion_predicates", {})
    for index, assertion in enumerate(assertions):
        path_label = f"assertions[{index}]"
        if not isinstance(assertion, dict):
            errors.append(issue("assertion_not_object", "Assertion must be an object.", path_label))
            continue
        aid = assertion.get("id")
        if not isinstance(aid, str) or not ID_RE.match(aid):
            errors.append(issue("assertion_id", "Assertion id must be a safe unique local key.", path_label + ".id"))
            aid = f"invalid-{index}"
        elif aid in assertion_ids:
            errors.append(issue("duplicate_assertion_id", f"Duplicate assertion id: {aid}", path_label + ".id"))
        else:
            assertion_ids.add(aid)
        if not isinstance(assertion.get("statement"), str) or not assertion.get("statement", "").strip():
            errors.append(issue("statement", "One human-readable atomic statement is required.", path_label + ".statement"))
        if not isinstance(assertion.get("subject"), str) or not assertion.get("subject"):
            errors.append(issue("subject", "Assertion subject is required.", path_label + ".subject"))
        alias = assertion.get("predicate")
        if alias not in predicates:
            errors.append(issue("predicate", f"Predicate {alias!r} is absent from the controlled mapping.", path_label + ".predicate"))
        evidence_items = assertion.get("evidence")
        if not isinstance(evidence_items, list) or not evidence_items:
            errors.append(issue("evidence_required", "Every assertion needs at least one minimal evidence quote and location.", path_label + ".evidence"))
            evidence_items = []
        for evidence_index, evidence in enumerate(evidence_items):
            evidence_path = f"{path_label}.evidence[{evidence_index}]"
            if not isinstance(evidence, dict):
                errors.append(issue("evidence_not_object", "Evidence must be an object.", evidence_path))
                continue
            sid = evidence.get("source_id")
            if sid not in source_ids:
                errors.append(issue("evidence_source", f"Unknown evidence source id: {sid!r}", evidence_path + ".source_id"))
            quote_text = evidence.get("quote")
            if not isinstance(quote_text, str) or not quote_text.strip():
                errors.append(issue("evidence_quote", "Evidence quote must be a non-empty exact source excerpt.", evidence_path + ".quote"))
            elif sid in source_paths:
                try:
                    source_text = source_paths[sid].read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    source_text = None
                if source_text is not None and quote_text not in source_text:
                    errors.append(issue("quote_mismatch", "Quote is not an exact substring of the UTF-8 source. Transcribe exactly; do not paraphrase.", evidence_path + ".quote"))
            location = evidence.get("location")
            if not isinstance(location, dict) or not any(key in location and location[key] not in (None, "") for key in LOCATORS):
                errors.append(issue("evidence_location", "Evidence location needs at least one page/section/paragraph/sentence/figure/table/field/formula/line/fragment locator.", evidence_path + ".location"))
            if evidence.get("support") not in ("direct", "inferred"):
                errors.append(issue("evidence_support", "Evidence support must be 'direct' or 'inferred'.", evidence_path + ".support"))
            elif evidence.get("support") == "inferred" and not assertion.get("inference_note"):
                errors.append(issue("inference_note", "Inferred evidence requires an assertion-level inference_note; do not present it as a direct quote-level fact.", path_label + ".inference_note"))
        confidence = assertion.get("confidence")
        if not isinstance(confidence, dict) or confidence.get("level") not in ("high", "medium", "low") or not isinstance(confidence.get("basis"), str) or not confidence.get("basis", "").strip():
            errors.append(issue("confidence", "Confidence needs level high/medium/low and an evidence-based basis; it is not an automated truth score.", path_label + ".confidence"))
        if not isinstance(assertion.get("uncertainty", []), list) or not all(isinstance(item, str) for item in assertion.get("uncertainty", [])):
            errors.append(issue("assertion_uncertainty", "Assertion uncertainty must be a list of strings.", path_label + ".uncertainty"))
        if not isinstance(assertion.get("qualifiers", {}), dict):
            errors.append(issue("assertion_qualifiers", "Assertion qualifiers must be an object when present.", path_label + ".qualifiers"))
        # Exercise IRI/literal conversion during validation so bad values are rejected early.
        if not errors or all(not item["path"].startswith(path_label + ".object") for item in errors if "path" in item):
            try:
                fingerprint = "0" * 64
                resolve_ref(assertion.get("subject"), fingerprint, "assertion subject")
                if alias in predicates:
                    normalize_object(assertion.get("object"), fingerprint, predicates[alias].get("object"))
            except (ValueError, TypeError) as exc:
                errors.append(issue("triple_value", str(exc), path_label + ".object"))
    if not isinstance(packet.get("uncertainty", []), list) or not all(isinstance(item, str) for item in packet.get("uncertainty", [])):
        errors.append(issue("packet_uncertainty", "Packet uncertainty must be a list of strings.", "uncertainty"))
    if not isinstance(packet.get("contract_values", {}), dict):
        errors.append(issue("contract_values", "contract_values must be an object keyed by declared output_contract path.", "contract_values"))
    if errors:
        raise PacketError(errors)


def packet_fingerprint(packet):
    semantic = {
        "schema_version": packet["schema_version"],
        "title": packet.get("title", ""),
        "language": packet.get("language", "en"),
        "synthetic": packet.get("synthetic", False),
        "sources": packet["sources"],
        "assertions": packet["assertions"],
        "uncertainty": packet.get("uncertainty", []),
    }
    return sha256_bytes(canonical_json(semantic).encode("utf-8"))


def add(triples, subject, predicate, obj):
    triples.append((subject, predicate, obj))


def add_source_triples(triples, source, source_node):
    add(triples, source_node, RDF + "type", iri_object(PROV + "Entity"))
    add(triples, source_node, DCTERMS + "title", literal(source["title"]))
    add(triples, source_node, NRC + "sourcePath", literal(source["path"]))
    add(triples, source_node, NRC + "sourceSha256", literal(source["sha256"]))
    add(triples, source_node, NRC + "isSynthetic", literal(bool(source.get("synthetic", False))))
    if source.get("doi"):
        add(triples, source_node, DCTERMS + "identifier", literal(str(source["doi"])))
        add(triples, source_node, NRC + "doi", literal(str(source["doi"])))
    for author in source.get("authors") or []:
        add(triples, source_node, DCTERMS + "creator", literal(author))
    if source.get("year") not in (None, ""):
        add(triples, source_node, DCTERMS + "issued", literal(str(source["year"])))
    if source.get("version") not in (None, ""):
        add(triples, source_node, NRC + "sourceVersion", literal(str(source["version"])))
    if source.get("url"):
        add(triples, source_node, DCTERMS + "relation", iri_object(safe_iri(str(source["url"]), "source URL")))
    if source.get("metadata_notes"):
        add(triples, source_node, NRC + "sourceMetadataNote", literal(str(source["metadata_notes"])))


def build_model(packet, predicate_map):
    fingerprint = packet_fingerprint(packet)
    graphs = {}
    records = []
    predicates = predicate_map["assertion_predicates"]
    source_by_id = {source["id"]: source for source in packet["sources"]}
    activity = local_iri(fingerprint, "activity:deterministic-assembly")
    for assertion in sorted(packet["assertions"], key=lambda item: item["id"]):
        aid = assertion["id"]
        nanopub = local_iri(fingerprint, "nanopublication:" + aid)
        head = local_iri(fingerprint, "graph:head:" + aid)
        assertion_graph = local_iri(fingerprint, "graph:assertion:" + aid)
        provenance_graph = local_iri(fingerprint, "graph:provenance:" + aid)
        pubinfo_graph = local_iri(fingerprint, "graph:publication-info:" + aid)
        assertion_node = local_iri(fingerprint, "assertion:" + aid)
        subject = resolve_ref(assertion["subject"], fingerprint, "assertion subject")
        predicate_uri = predicates[assertion["predicate"]]["uri"]
        obj = normalize_object(assertion["object"], fingerprint, predicates[assertion["predicate"]].get("object"))

        head_triples = []
        add(head_triples, nanopub, RDF + "type", iri_object(NP + "Nanopublication"))
        add(head_triples, nanopub, NP + "hasAssertion", iri_object(assertion_graph))
        add(head_triples, nanopub, NP + "hasProvenance", iri_object(provenance_graph))
        add(head_triples, nanopub, NP + "hasPublicationInfo", iri_object(pubinfo_graph))
        graphs[head] = head_triples

        assertion_triples = []
        add(assertion_triples, subject, predicate_uri, obj)
        add(assertion_triples, assertion_node, RDF + "type", iri_object(NRC + "AtomicAssertion"))
        add(assertion_triples, assertion_node, NRC + "assertionKey", literal(aid))
        add(assertion_triples, assertion_node, NRC + "statementText", literal(assertion["statement"]))
        add(assertion_triples, assertion_node, NRC + "assertionSubject", iri_object(subject))
        add(assertion_triples, assertion_node, NRC + "assertionPredicate", iri_object(predicate_uri))
        add(assertion_triples, assertion_node, NRC + "assertionObject", obj)
        evidence_records = []
        provenance_triples = []
        for evidence_index, evidence in enumerate(assertion["evidence"], 1):
            evidence_node = local_iri(fingerprint, f"evidence:{aid}:e{evidence_index:02d}")
            add(assertion_triples, assertion_node, NRC + "hasEvidence", iri_object(evidence_node))
            add(provenance_triples, assertion_node, PROV + "wasDerivedFrom", iri_object(evidence_node))
            add(provenance_triples, evidence_node, RDF + "type", iri_object(PROV + "Entity"))
            add(provenance_triples, evidence_node, RDF + "type", iri_object(NRC + "Evidence"))
            add(provenance_triples, evidence_node, NRC + "evidenceQuote", literal(evidence["quote"]))
            add(provenance_triples, evidence_node, NRC + "evidenceLocation", literal(canonical_json(evidence["location"])))
            add(provenance_triples, evidence_node, NRC + "evidenceSupport", literal(evidence["support"]))
            source = source_by_id[evidence["source_id"]]
            source_node = local_iri(fingerprint, "source:" + source["id"])
            add(provenance_triples, evidence_node, PROV + "hadPrimarySource", iri_object(source_node))
            add_source_triples(provenance_triples, source, source_node)
            evidence_records.append({
                "id": evidence_node,
                "source_id": source["id"],
                "quote": evidence["quote"],
                "location": evidence["location"],
                "support": evidence["support"],
            })
        graphs[assertion_graph] = assertion_triples
        graphs[provenance_graph] = provenance_triples

        pubinfo_triples = []
        add(pubinfo_triples, nanopub, PROV + "wasGeneratedBy", iri_object(activity))
        add(pubinfo_triples, activity, RDF + "type", iri_object(NRC + "DeterministicAssemblyActivity"))
        add(pubinfo_triples, activity, NRC + "generator", literal("nano-reading-composer"))
        add(pubinfo_triples, activity, NRC + "generatorVersion", literal(VERSION))
        add(pubinfo_triples, nanopub, NRC + "identifierScheme", literal("Content-derived local URN; non-resolvable; NOT a Trusty URI."))
        add(pubinfo_triples, nanopub, NRC + "packetFingerprint", literal(fingerprint))
        add(pubinfo_triples, assertion_node, NRC + "confidenceLevel", literal(assertion["confidence"]["level"]))
        add(pubinfo_triples, assertion_node, NRC + "confidenceBasis", literal(assertion["confidence"]["basis"]))
        if assertion.get("qualifiers"):
            add(pubinfo_triples, assertion_node, NRC + "qualifiers", literal(canonical_json(assertion["qualifiers"])))
        if assertion.get("inference_note"):
            add(pubinfo_triples, assertion_node, NRC + "inferenceNote", literal(assertion["inference_note"]))
        for note in assertion.get("uncertainty", []):
            add(pubinfo_triples, assertion_node, NRC + "uncertainty", literal(note))
        for source_id in sorted({item["source_id"] for item in assertion["evidence"]}):
            add(pubinfo_triples, nanopub, DCTERMS + "source", iri_object(local_iri(fingerprint, "source:" + source_id)))
        graphs[pubinfo_graph] = pubinfo_triples
        records.append({
            "id": aid,
            "nanopublication_id": nanopub,
            "identifier_status": "content-derived local, non-resolvable, not a Trusty URI",
            "statement": assertion["statement"],
            "subject": subject,
            "predicate": predicate_uri,
            "predicate_label": predicates[assertion["predicate"]]["label"],
            "object": result_object(obj),
            "evidence": evidence_records,
            "confidence": assertion["confidence"],
            "qualifiers": assertion.get("qualifiers", {}),
            "uncertainty": assertion.get("uncertainty", []),
            "inference_note": assertion.get("inference_note"),
            "graphs": {
                "head": head,
                "assertion": assertion_graph,
                "provenance": provenance_graph,
                "publication_info": pubinfo_graph,
            },
        })
    return fingerprint, graphs, records


def serialize_trig(graphs):
    lines = ["# Deterministic structural export; no Trusty URI or semantic-validity claim."]
    for prefix in sorted(PREFIXES):
        lines.append(f"@prefix {prefix}: <{PREFIXES[prefix]}> .")
    lines.append("")
    for graph_id in sorted(graphs):
        lines.append(f"GRAPH <{safe_iri(graph_id, 'graph IRI')}> {{")
        for subject, predicate, obj in sorted(graphs[graph_id], key=lambda t: (t[0], t[1], object_sort_key(t[2]))):
            lines.append(f"  <{safe_iri(subject, 'subject IRI')}> <{safe_iri(predicate, 'predicate IRI')}> {turtle_object(obj)} .")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def serialize_jsonld(graphs):
    graph_values = []
    for graph_id in sorted(graphs):
        by_subject = {}
        for subject, predicate, obj in graphs[graph_id]:
            by_subject.setdefault(subject, {}).setdefault(predicate, []).append(obj)
        nodes = []
        for subject in sorted(by_subject):
            node = {"@id": subject}
            for predicate in sorted(by_subject[subject]):
                values = sorted(by_subject[subject][predicate], key=object_sort_key)
                if predicate == RDF + "type":
                    node["@type"] = [item["value"] for item in values]
                else:
                    node[predicate] = [jsonld_object(item) for item in values]
            nodes.append(node)
        graph_values.append({"@id": graph_id, "@graph": nodes})
    document = {"@context": {"@version": 1.1, **PREFIXES}, "@graph": graph_values}
    return pretty_json(document)


def format_location(location):
    return "; ".join(f"{key}: {value}" for key, value in location.items() if value not in (None, ""))


def format_object(value):
    if "@id" in value:
        return value["@id"]
    suffix = ""
    if value.get("@language"):
        suffix = "@" + value["@language"]
    elif value.get("@type") and value["@type"] != XSD + "string":
        suffix = " (" + value["@type"] + ")"
    return str(value.get("@value", "")) + suffix


def render_html(packet, records, fingerprint, case_id):
    esc = lambda value: html.escape(str(value), quote=True)
    lang = packet.get("language", "en")
    if not isinstance(lang, str) or not LANG_RE.match(lang):
        lang = "en"
    title = packet.get("title") or "Nanopublication reading view"
    synthetic_notice = ""
    if packet.get("synthetic"):
        synthetic_notice = '<p class="notice"><strong>Synthetic example only:</strong> these assertions are software fixtures, not scientific findings, official answers, or benchmark results.</p>'
    source_by_id = {source["id"]: source for source in packet["sources"]}
    source_sections = []
    for source in sorted(packet["sources"], key=lambda item: item["id"]):
        optional = []
        for key in ("authors", "year", "version", "doi", "url", "metadata_notes"):
            if source.get(key) not in (None, "", []):
                optional.append(f"<dt>{esc(key)}</dt><dd>{esc(source[key])}</dd>")
        source_sections.append(
            f'<section class="source" id="source-{esc(source["id"])}" aria-labelledby="source-title-{esc(source["id"])}">'
            f'<h3 id="source-title-{esc(source["id"])}">{esc(source["title"])}</h3><dl>'
            f'<dt>Local source key</dt><dd>{esc(source["id"])}</dd>'
            f'<dt>Supplied path</dt><dd><code>{esc(source["path"])}</code></dd>'
            f'<dt>SHA-256</dt><dd><code class="wrap">{esc(source["sha256"])}</code></dd>'
            + "".join(optional) + "</dl></section>"
        )
    nav_items = "".join(f'<li><a href="#assertion-{esc(record["id"])}">{esc(record["id"])}: {esc(record["statement"])}</a></li>' for record in records)
    assertion_sections = []
    for record in records:
        evidence_html = []
        for index, evidence in enumerate(record["evidence"], 1):
            source = source_by_id[evidence["source_id"]]
            evidence_html.append(
                f'<li><h4>Evidence {index} ({esc(evidence["support"])})</h4>'
                f'<blockquote><p>{esc(evidence["quote"])}</p></blockquote>'
                f'<p><strong>Location:</strong> {esc(format_location(evidence["location"]))}<br>'
                f'<strong>Source:</strong> <a href="#source-{esc(source["id"])}">{esc(source["title"])}</a></p></li>'
            )
        uncertainty = "".join(f"<li>{esc(item)}</li>" for item in record.get("uncertainty", [])) or "<li>None recorded by the packet author.</li>"
        inference = f'<p><strong>Inference note:</strong> {esc(record["inference_note"])}</p>' if record.get("inference_note") else ""
        graph_items = "".join(f'<dt>{esc(name.replace("_", " "))}</dt><dd><code class="wrap">{esc(value)}</code></dd>' for name, value in record["graphs"].items())
        assertion_sections.append(
            f'<section class="assertion" id="assertion-{esc(record["id"])}" aria-labelledby="title-{esc(record["id"])}">'
            f'<h3 id="title-{esc(record["id"])}">{esc(record["id"])}. {esc(record["statement"])}</h3>'
            f'<dl><dt>Subject</dt><dd><code class="wrap">{esc(record["subject"])}</code></dd>'
            f'<dt>Predicate</dt><dd>{esc(record["predicate_label"])} (<code class="wrap">{esc(record["predicate"])}</code>)</dd>'
            f'<dt>Object</dt><dd>{esc(format_object(record["object"]))}</dd>'
            f'<dt>Qualifiers</dt><dd><code class="wrap">{esc(canonical_json(record["qualifiers"]))}</code></dd>'
            f'<dt>Nanopublication (local, non-resolvable; not Trusty)</dt><dd><code class="wrap">{esc(record["nanopublication_id"])}</code></dd></dl>'
            f'<h4>Minimal evidence</h4><ol>{"".join(evidence_html)}</ol>'
            f'<p><strong>Reading confidence:</strong> {esc(record["confidence"]["level"])} — {esc(record["confidence"]["basis"])}</p>'
            f'{inference}<details><summary>Uncertainty and graph identifiers</summary><ul>{uncertainty}</ul><dl>{graph_items}</dl></details>'
            f'<p><a href="#top">Back to top</a></p></section>'
        )
    global_uncertainty = "".join(f"<li>{esc(item)}</li>" for item in packet.get("uncertainty", [])) or "<li>No packet-level uncertainty recorded.</li>"
    return f'''<!doctype html>
<html lang="{esc(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>
:root {{ color-scheme: light; --ink:#17202a; --muted:#4c5967; --line:#b8c2cc; --paper:#fff; --accent:#075985; --wash:#eef6fa; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; color:var(--ink); background:var(--paper); font:1rem/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }}
a {{ color:var(--accent); text-decoration-thickness:.1em; text-underline-offset:.15em; }}
a:focus {{ outline:3px solid #b45309; outline-offset:3px; }}
.skip {{ position:absolute; left:-10000px; top:auto; }}
.skip:focus {{ left:1rem; top:1rem; z-index:2; background:var(--paper); padding:.6rem; }}
header,main,footer {{ max-width:72rem; margin:auto; padding:1rem 1.25rem; }}
header {{ border-bottom:2px solid var(--line); }}
h1,h2,h3,h4 {{ line-height:1.25; }}
.notice {{ padding:.8rem 1rem; border-left:5px solid #92400e; background:#fff7ed; }}
.assertion,.source {{ margin:1.5rem 0; padding:1rem; border:1px solid var(--line); border-radius:.4rem; }}
.assertion {{ border-left:5px solid var(--accent); }}
blockquote {{ margin:.6rem 0; padding:.6rem 1rem; background:var(--wash); border-left:4px solid var(--accent); }}
dl {{ display:grid; grid-template-columns:minmax(8rem,14rem) minmax(0,1fr); gap:.35rem .8rem; }}
dt {{ font-weight:700; }} dd {{ margin:0; }}
code {{ font-family:ui-monospace,SFMono-Regular,Consolas,monospace; overflow-wrap:anywhere; }}
.wrap {{ overflow-wrap:anywhere; word-break:break-word; }}
.meta {{ color:var(--muted); }}
@media (max-width:38rem) {{ dl {{ grid-template-columns:1fr; }} dd {{ margin-bottom:.5rem; }} }}
@media print {{ .skip,nav,.notice {{ display:none; }} .assertion {{ break-inside:avoid; }} a {{ color:inherit; }} }}
</style>
</head>
<body id="top">
<a class="skip" href="#content">Skip to assertions</a>
<header><h1>{esc(title)}</h1><p class="meta">Case: {esc(case_id)} · {len(records)} atomic assertions · deterministic offline reading view</p>
<p>Identifiers are stable content-derived local URNs. They are <strong>non-resolvable and not Trusty URIs</strong>. This view preserves packet-authored claims and evidence; it does not certify scientific correctness.</p>{synthetic_notice}</header>
<main id="content">
<section aria-labelledby="contents"><h2 id="contents">Assertion index</h2><nav aria-label="Assertions"><ol>{nav_items}</ol></nav></section>
<section aria-labelledby="sources"><h2 id="sources">Sources and actual supplied metadata</h2>{"".join(source_sections)}</section>
<section aria-labelledby="assertions"><h2 id="assertions">Atomic assertions and evidence</h2>{"".join(assertion_sections)}</section>
<section aria-labelledby="limits"><h2 id="limits">Packet-level uncertainty and limits</h2><ul>{global_uncertainty}</ul>
<p>Packet fingerprint: <code class="wrap">{esc(fingerprint)}</code></p></section>
</main>
<footer><p>Generated deterministically by nano-reading-composer {VERSION}. Structural exports only; no full RDF reasoning, evidence retrieval, claim-verdict automation, or resolvable identifier service is claimed.</p></footer>
</body>
</html>
'''


def base_result(case, task_text, packet=None):
    case_id = case.get("case_id") if isinstance(case, dict) else None
    return {
        "case_id": case_id,
        "status": "partial",
        "assertions": [],
        "nanopublications": [],
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "artifacts": {},
        "errors": [],
        "warnings": [],
        "checks": {"file": "checks.json", "scope": "Structural, linkage, source-integrity and determinism checks only; no full RDF reasoning or scientific semantic-correctness judgment."},
        "task_sha256": sha256_bytes(task_text.encode("utf-8")),
        "packet_fingerprint": None,
        "output_contract_coverage": [],
    }


def populate_contract(result, case, packet, known_values):
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is None and isinstance(case, dict) and isinstance(case.get("output"), dict):
        contract = case["output"].get("output_contract")
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            contract = [contract]
    specs = contract_field_specs(contract)
    coverage = []
    contract_values = (packet or {}).get("contract_values", {})
    if not isinstance(contract_values, dict):
        contract_values = {}
    for spec in specs:
        path = spec["path"]
        if path in contract_values:
            value = contract_values[path]
        elif path in known_values:
            value = known_values[path]
        elif has_path(result, path):
            value = get_path(result, path)
        else:
            value = None
        set_path(result, path, value)
        filled = value is not None
        coverage.append({"path": path, "present": True, "filled": filled, "required": spec["required"]})
        if spec["required"] and not filled:
            result.setdefault("warnings", []).append(issue("contract_field_unfilled", f"Declared output_contract field {path!r} is present but unfilled; provide packet.contract_values[{path!r}] if it is a task-specific answer."))
    result["output_contract_coverage"] = coverage
    forced_partial = any(item["required"] and not item["filled"] for item in coverage)
    if forced_partial and result.get("status") != "error":
        result["status"] = "partial"
        # Keep a declared status field synchronized regardless of declaration order.
        if has_path(result, "status"):
            result["status"] = "partial"
    return result


def build_result(case, task_text, packet, records, fingerprint, output_dir):
    result = base_result(case, task_text, packet)
    result["status"] = "success"
    result["assertions"] = records
    result["nanopublications"] = [{"id": record["nanopublication_id"], "assertion_id": record["id"], **record["graphs"]} for record in records]
    result["sources"] = packet["sources"]
    result["uncertainty"] = packet.get("uncertainty", [])
    result["packet_fingerprint"] = fingerprint
    result["identifier_notice"] = "All urn:nrc:local identifiers are content-derived, non-resolvable local identifiers and are NOT Trusty URIs."
    result["change_records"] = [
        {"sequence": 1, "action": "bootstrap", "description": "Read case.json and task.md, inventoried actual supplied sources, and wrote an early partial result.json."},
        {"sequence": 2, "action": "author_semantic_packet", "description": "Accepted the agent-authored canonical packet after structural, exact-text quote, and source-hash validation; scientific truth remains human/agent review work."},
        {"sequence": 3, "action": "assemble_nanopublications", "description": f"Assembled {len(records)} nanopublications with separate head, assertion, provenance, and publication-info named graphs."},
        {"sequence": 4, "action": "export", "description": "Deterministically serialized TriG and JSON-LD and rendered self-contained offline HTML."},
    ]
    result["artifacts"] = {}
    media = {"nanopublications.trig.txt": "application/trig", "nanopublications.json": "application/ld+json", "reading.html": "text/html", "result.json": "application/json", "checks.json": "application/json"}
    for name in ARTIFACT_NAMES:
        path = Path(output_dir) / name
        result["artifacts"][name] = {"path": name, "media_type": media[name], "sha256": sha256_file(path), "bytes": path.stat().st_size}
    for name in ("result.json", "checks.json"):
        result["artifacts"][name] = {"path": name, "media_type": media[name]}
    known = {
        "case_id": result["case_id"], "status": result["status"], "assertions": result["assertions"],
        "nanopublications": result["nanopublications"], "sources": result["sources"],
        "uncertainty": result["uncertainty"], "change_records": result["change_records"],
        "artifacts": result["artifacts"], "errors": result["errors"], "warnings": result["warnings"],
        "result": {"assertions": records, "sources": packet["sources"]},
        "answer": [record["statement"] for record in records],
    }
    populate_contract(result, case, packet, known)
    return result


def bootstrap(case_path, task_path, source_root, work_dir, output_dir):
    case = read_json(case_path)
    task_text = read_text(task_path)
    work = Path(work_dir)
    output = Path(output_dir)
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    inventory = source_inventory(source_root, case_path, task_path)
    write_json(work / "source_inventory.json", {"source_root": str(Path(source_root).resolve()), "files": inventory})
    result = base_result(case, task_text)
    result["sources"] = [{"path": item["path"], "sha256": item["sha256"], "metadata_status": "Awaiting agent-authored packet; no title, author, DOI, or year inferred."} for item in inventory]
    result["uncertainty"] = ["Canonical semantic packet has not yet been validated; scientific content is not ready."]
    result["errors"] = [issue("packet_pending", "Early checkpoint: author /app/work/packet.json from the actual materials, then run compose.")]
    result["change_records"] = [{"sequence": 1, "action": "bootstrap", "description": "Read case/task and actual source inventory; wrote this partial result before semantic assembly."}]
    known = {"case_id": result["case_id"], "status": result["status"], "sources": result["sources"], "uncertainty": result["uncertainty"], "change_records": result["change_records"], "errors": result["errors"]}
    populate_contract(result, case, None, known)
    write_json(output / "result.json", result)
    return case, task_text


def jsonld_graph_map(document):
    values = document.get("@graph")
    if not isinstance(values, list):
        raise ValueError("JSON-LD top-level @graph is not a list")
    result = {}
    duplicates = []
    for graph in values:
        graph_id = graph.get("@id")
        if graph_id in result:
            duplicates.append(graph_id)
        result[graph_id] = graph.get("@graph", [])
    if duplicates:
        raise ValueError("Duplicate JSON-LD graph ids: " + ", ".join(map(str, duplicates)))
    return result


def node_by_id(nodes, node_id):
    for node in nodes:
        if node.get("@id") == node_id:
            return node
    return None


def linked_ids(node, predicate):
    return [value.get("@id") for value in node.get(predicate, []) if isinstance(value, dict)]


def run_checks(packet, predicate_map, case, task_text, source_root, output_dir):
    checks = []

    def record(name, passed, details):
        checks.append({"name": name, "passed": bool(passed), "details": details})

    output = Path(output_dir)
    try:
        validate_packet(packet, predicate_map, source_root)
        record("source_and_evidence_completeness", True, "Source ids/hashes/paths and evidence quote/location/support fields validate; exact quotes match every UTF-8 decodable supplied source.")
    except PacketError as exc:
        record("source_and_evidence_completeness", False, exc.issues)
        return {"scope": "Structural checks only; no full RDF reasoning or semantic-correctness claim.", "passed": False, "checks": checks}
    fingerprint, graphs, records = build_model(packet, predicate_map)
    expected_texts = {
        "nanopublications.trig.txt": serialize_trig(graphs),
        "nanopublications.json": serialize_jsonld(graphs),
        "reading.html": render_html(packet, records, fingerprint, case.get("case_id")),
    }
    for name, text in expected_texts.items():
        path = output / name
        record("artifact_exists:" + name, path.is_file() and path.stat().st_size > 0, f"{name} exists and is non-empty.")
    try:
        document = read_json(output / "nanopublications.json")
        graph_map = jsonld_graph_map(document)
        record("jsonld_parse", True, "JSON-LD parsed as JSON with unique named-graph ids.")
    except Exception as exc:
        record("jsonld_parse", False, str(exc))
        return {"scope": "Structural checks only; no full RDF reasoning or semantic-correctness claim.", "passed": False, "checks": checks}

    expected_graph_ids = set(graphs)
    record("graph_cardinality", set(graph_map) == expected_graph_ids and len(graph_map) == 4 * len(records), f"Expected and observed {4 * len(records)} named graphs: one head plus three required components per assertion.")
    all_links_ok = True
    triple_ok = True
    for record_item in records:
        np_id = record_item["nanopublication_id"]
        graph_ids = record_item["graphs"]
        head_node = node_by_id(graph_map.get(graph_ids["head"], []), np_id)
        if not head_node:
            all_links_ok = False
            continue
        expected_links = {
            NP + "hasAssertion": graph_ids["assertion"],
            NP + "hasProvenance": graph_ids["provenance"],
            NP + "hasPublicationInfo": graph_ids["publication_info"],
        }
        for predicate, target in expected_links.items():
            if linked_ids(head_node, predicate) != [target] or target not in graph_map:
                all_links_ok = False
        assertion_node = node_by_id(graph_map.get(graph_ids["assertion"], []), record_item["subject"])
        if assertion_node is None or record_item["object"] not in assertion_node.get(record_item["predicate"], []):
            triple_ok = False
    record("nanopublication_graph_links", all_links_ok, "Every head links once to its own assertion, provenance, and publication-info graph, and each target exists.")
    record("assertion_triple_preservation", triple_ok, "Every packet subject-predicate-object value is preserved in its assertion graph; this does not judge whether the claim is scientifically correct.")

    trig_text = read_text(output / "nanopublications.trig.txt") if (output / "nanopublications.trig.txt").is_file() else ""
    trig_graph_ids = GRAPH_RE.findall(trig_text)
    record("trig_graph_labels", len(trig_graph_ids) == len(set(trig_graph_ids)) and set(trig_graph_ids) == expected_graph_ids, "TriG contains each expected named graph exactly once. This is a serialization check, not a general TriG parser or reasoner.")

    ids = [item["id"] for item in packet["assertions"]]
    source_ids = [item["id"] for item in packet["sources"]]
    record("duplicate_ids", len(ids) == len(set(ids)) and len(source_ids) == len(set(source_ids)) and len(graph_map) == len(set(graph_map)), "Assertion, source, nanopublication graph, and generated local ids are unique within their scopes.")

    try:
        result = read_json(output / "result.json")
        expected_texts["result.json"] = pretty_json(build_result(case, task_text, packet, records, fingerprint, output))
        coverage_ok = result.get("case_id") == case.get("case_id")
        specs = contract_field_specs(case.get("output_contract"))
        missing = []
        for spec in specs:
            if not has_path(result, spec["path"]):
                missing.append(spec["path"])
                coverage_ok = False
        record("case_and_dynamic_contract_coverage", coverage_ok, "case_id is preserved and every dynamically declared output_contract path exists" + ("; missing: " + ", ".join(missing) if missing else ". Unfilled fields remain explicit nulls and yield partial status."))
    except Exception as exc:
        record("case_and_dynamic_contract_coverage", False, str(exc))

    if (output / "reading.html").is_file():
        html_text = read_text(output / "reading.html")
        section_ids = [f'id="assertion-{item["id"]}"' for item in records]
        html_ok = html_text.startswith("<!doctype html>") and "<script" not in html_text.lower() and all(html_text.count(marker) == 1 for marker in section_ids) and 'src="http' not in html_text.lower()
        record("offline_html_structure", html_ok, "HTML is self-contained UTF-8 with one accessible section per assertion, no scripts, and no external resource dependency. Escaping is applied to all packet-derived text.")
    else:
        record("offline_html_structure", False, "reading.html is missing.")

    deterministic = True
    differences = []
    for name, expected in expected_texts.items():
        path = output / name
        if not path.is_file() or read_text(path) != expected:
            deterministic = False
            differences.append(name)
    record("deterministic_regeneration", deterministic, "Canonical packet rebuild matches every generated byte" + ("; differences: " + ", ".join(differences) if differences else "."))
    return {"scope": "Structural, source-integrity, link, coverage, and deterministic-serialization checks only. No full RDF reasoning, claim-verdict automation, or scientific semantic-correctness certification.", "passed": all(item["passed"] for item in checks), "checks": checks}


def compose(args):
    case, task_text = bootstrap(args.case, args.task, args.source_root, args.work_dir, args.output_dir)
    packet = read_json(args.packet)
    predicate_map = read_json(Path(__file__).resolve().parent.parent / "references" / "predicate_map.json")
    validate_packet(packet, predicate_map, args.source_root)
    fingerprint, graphs, records = build_model(packet, predicate_map)
    output = Path(args.output_dir)
    write_text(output / "nanopublications.trig.txt", serialize_trig(graphs))
    write_text(output / "nanopublications.json", serialize_jsonld(graphs))
    write_text(output / "reading.html", render_html(packet, records, fingerprint, case.get("case_id")))
    result = build_result(case, task_text, packet, records, fingerprint, output)
    write_json(output / "result.json", result)
    checks = run_checks(packet, predicate_map, case, task_text, args.source_root, output)
    write_json(output / "checks.json", checks)
    print(f"composed {len(records)} nanopublications; checks passed={checks['passed']}")
    return 0 if checks["passed"] else 1


def check(args):
    case = read_json(args.case)
    task_text = read_text(args.task)
    packet = read_json(args.packet)
    predicate_map = read_json(Path(__file__).resolve().parent.parent / "references" / "predicate_map.json")
    checks = run_checks(packet, predicate_map, case, task_text, args.source_root, args.output_dir)
    write_json(Path(args.output_dir) / "checks.json", checks)
    print(f"checks passed={checks['passed']}")
    for item in checks["checks"]:
        print(f"{'PASS' if item['passed'] else 'FAIL'} {item['name']}: {item['details']}")
    return 0 if checks["passed"] else 1


def failure_result(args, exc):
    # Best-effort honest error checkpoint while preserving case_id and contract paths.
    try:
        case = read_json(args.case)
        task_text = read_text(args.task)
        result = base_result(case, task_text)
        result["status"] = "error"
        issues = exc.issues if isinstance(exc, PacketError) else [issue("runtime_error", str(exc))]
        result["errors"] = issues
        try:
            inventory = source_inventory(args.source_root, args.case, args.task)
            result["sources"] = [{"path": item["path"], "sha256": item["sha256"], "metadata_status": "Error checkpoint; source file hashed but bibliographic metadata was not validated."} for item in inventory]
        except Exception:
            result["sources"] = []
        result["uncertainty"] = ["Assembly did not complete; no scientific claim should be inferred from this error checkpoint."]
        result["change_records"] = [{"sequence": 1, "action": "error_checkpoint", "description": "Preserved an honest partial/error result after validation or runtime failure."}]
        known = {"case_id": result["case_id"], "status": result["status"], "sources": result["sources"], "errors": result["errors"], "uncertainty": result["uncertainty"], "change_records": result["change_records"]}
        populate_contract(result, case, None, known)
        output = Path(args.output_dir)
        output.mkdir(parents=True, exist_ok=True)
        write_json(output / "result.json", result)
        write_json(output / "checks.json", {"scope": "Validation failure; no semantic correctness claim.", "passed": False, "checks": [{"name": "packet_validation", "passed": False, "details": issues}]})
    except Exception:
        pass


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("bootstrap", "compose", "check"):
        command = sub.add_parser(name)
        command.add_argument("--case", required=True)
        command.add_argument("--task", required=True)
        command.add_argument("--source-root", required=True)
        command.add_argument("--work-dir", required=True)
        command.add_argument("--output-dir", required=True)
        if name in ("compose", "check"):
            command.add_argument("--packet", required=True)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "bootstrap":
            bootstrap(args.case, args.task, args.source_root, args.work_dir, args.output_dir)
            print("early partial result.json written")
            return 0
        if args.command == "compose":
            return compose(args)
        if args.command == "check":
            return check(args)
        return 2
    except Exception as exc:
        failure_result(args, exc)
        if isinstance(exc, PacketError):
            for item in exc.issues:
                print(f"ERROR {item['code']}: {item['message']} ({item.get('path', 'packet')})", file=sys.stderr)
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
