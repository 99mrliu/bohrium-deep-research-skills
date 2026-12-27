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

VERSION = "1.2.1"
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
ARTIFACT_NAMES = ("nanopublications.trig.txt", "nanopublications.json", "reading.html", "quality-review.json")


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


def source_metadata_status(source):
    """Describe supplied metadata without inventing absent bibliographic fields."""
    required = ["title", "path", "sha256"]
    optional = ["authors", "year", "version", "doi", "url"]
    supplied = required + [key for key in optional if source.get(key) not in (None, "", [])]
    missing = [key for key in optional if source.get(key) in (None, "", [])]
    return {
        "status": "required fields supplied" if all(source.get(key) not in (None, "", []) for key in required) else "incomplete",
        "supplied_fields": supplied,
        "not_supplied_fields": missing,
        "notice": "Absent optional bibliographic fields are omitted rather than fabricated.",
    }


def publication_metadata_status(publication):
    required = ["created_at", "agent_label"]
    missing = [key for key in required if not publication.get(key)]
    return {
        "status": "complete" if not missing else "partial",
        "missing_fields": missing,
        "notice": "not supplied; omitted rather than fabricated" if missing else "packet-authored values supplied",
    }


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


def compact_iri(value):
    """Compact only declared prefixes; local content URNs remain absolute."""
    for prefix in sorted(PREFIXES, key=lambda item: len(PREFIXES[item]), reverse=True):
        namespace = PREFIXES[prefix]
        if value.startswith(namespace) and len(value) > len(namespace):
            suffix = value[len(namespace):]
            if re.match(r"^[A-Za-z_][A-Za-z0-9._-]*$", suffix):
                return f"{prefix}:{suffix}"
    return None


def turtle_iri(value, predicate_position=False):
    if predicate_position and value == RDF + "type":
        return "a"
    compact = compact_iri(value)
    return compact if compact else "<" + safe_iri(value) + ">"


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
        result += "^^" + turtle_iri(value["datatype"])
    return result


def turtle_object(value):
    if value["kind"] == "iri":
        return turtle_iri(value["value"])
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


def resolve_contract(case):
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if contract is None and isinstance(case, dict) and isinstance(case.get("output"), dict):
        contract = case["output"].get("output_contract")
    if isinstance(contract, str):
        try:
            return json.loads(contract)
        except json.JSONDecodeError:
            return [contract]
    return contract


def schema_field_items(properties, required=None, prefix=""):
    items = []
    required_names = set(required or properties)
    for name, raw_spec in properties.items():
        path = prefix + name
        spec = dict(raw_spec) if isinstance(raw_spec, dict) else {}
        spec["path"] = path
        spec["required"] = name in required_names
        items.append(spec)
        if isinstance(raw_spec, dict) and isinstance(raw_spec.get("properties"), dict):
            items.extend(schema_field_items(raw_spec["properties"], raw_spec.get("required"), path + "."))
    return items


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
            items = schema_field_items(contract["properties"], contract.get("required"))
        else:
            items = []
            for name, raw_spec in contract.items():
                spec = dict(raw_spec) if isinstance(raw_spec, dict) else {}
                spec["path"] = name
                items.append(spec)
    else:
        return []
    if isinstance(items, dict):
        items = schema_field_items(items)
    specs = []
    for item in items:
        if isinstance(item, str) and item:
            specs.append({"path": item, "required": True})
        elif isinstance(item, dict):
            path = next((item.get(key) for key in ("path", "name", "key", "field", "id") if isinstance(item.get(key), str) and item.get(key)), None)
            if path:
                normalized = dict(item)
                normalized["path"] = path
                normalized["required"] = item.get("required", True) is not False
                specs.append(normalized)
    # Preserve declaration order but remove duplicate paths.
    unique = []
    seen = set()
    for spec in specs:
        if spec["path"] not in seen:
            seen.add(spec["path"])
            unique.append(spec)
    return unique


def value_matches_schema(value, spec):
    expected = spec.get("type") if isinstance(spec, dict) else None
    if expected:
        choices = expected if isinstance(expected, list) else [expected]
        tests = {
            "object": lambda: isinstance(value, dict),
            "array": lambda: isinstance(value, list),
            "string": lambda: isinstance(value, str),
            "number": lambda: isinstance(value, (int, float)) and not isinstance(value, bool),
            "integer": lambda: isinstance(value, int) and not isinstance(value, bool),
            "boolean": lambda: isinstance(value, bool),
            "null": lambda: value is None,
        }
        if not any(tests.get(choice, lambda: True)() for choice in choices):
            return False
    return True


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
        if existing is None:
            existing = {}
            current[part] = existing
        if not isinstance(existing, dict):
            raise ValueError(f"Contract path {path!r} collides with a non-object parent at {part!r}")
        current = existing
    if parts[-1] in current and isinstance(current[parts[-1]], dict) and not isinstance(item, dict):
        raise ValueError(f"Contract path {path!r} would replace an existing object")
    current[parts[-1]] = item


def infer_kind(alias, obj):
    if alias in {"nrc:hasHigherMeanThan", "nrc:hasScoreDifference"}:
        return "comparison"
    if alias in {"nrc:associatedWith", "nrc:correlatesWith"}:
        return "association"
    if alias == "nrc:causes":
        return "causal_interpretation"
    if alias == "nrc:usesMethod":
        return "method"
    if alias == "nrc:hasLimitation":
        return "limitation"
    if alias == "nrc:hasPurpose":
        return "purpose"
    if obj["kind"] == "literal" and obj.get("datatype") in {XSD + "decimal", XSD + "double", XSD + "integer"}:
        return "measurement"
    return "other"


def numeric_value_present(statement, value):
    """Compare numeric lexical forms by value, so 5, 5.0, and 5.00 agree."""
    target = Decimal(str(value))
    number_words = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    for word, number in number_words.items():
        if number == target and re.search(r"\b" + word + r"\b", statement, re.IGNORECASE):
            return True
    for token in re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?!\d|\.\d)", statement):
        try:
            if Decimal(token) == target:
                return True
        except Exception:
            continue
    return False


def compound_statement_findings(statement):
    """Return review candidates, never an automatic scientific verdict."""
    findings = []
    text = statement.strip()
    patterns = [
        ("compound_semicolon", r";", "A semicolon may join independently assessable facts."),
        ("compound_contrast", r"\b(?:whereas|while|but)\b", "A contrast marker may join two clauses that need separate evidence."),
        ("compound_coordinated_clause", r",\s+and\s+[^.!?]*\b(?:has|have|had|was|were|is|are|increases?|increased|decreases?|decreased|contains?|reports?|shows?)\b", "A coordinated clause may contain a second independent fact."),
        ("compound_coordinated_clause_no_comma", r"\b(?:has|have|had|was|were|is|are|increases?|increased|decreases?|decreased|showed|reported)\b[^.!?;]*\s+and\s+(?:[^.!?;]*\s+)?(?:has|have|had|was|were|is|are|increases?|increased|decreases?|decreased|showed|reported)\b", "Two verbal clauses may be independently assessable even without a comma."),
    ]
    for code, pattern, message in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            findings.append({"code": code, "message": message, "matched_text": match.group(0), "suggestion": "Split into separate assertions when each clause is independently assessable; retain shared context in qualifiers."})
    sentences = [item for item in re.split(r"(?<=[.!?])\s+", text) if item.strip()]
    if len(sentences) > 1:
        findings.append({"code": "compound_multiple_sentences", "message": "The statement contains multiple sentences and may bundle facts.", "matched_text": text, "suggestion": "Use one independently assessable statement per assertion."})
    if len(text) > 240:
        findings.append({"code": "statement_breadth_review", "message": "The statement is long enough to warrant an explicit atomicity review.", "matched_text": text[:240], "suggestion": "Check for bundled population, comparator, outcome, or causal clauses."})
    return findings


def quality_review(packet):
    findings = []
    publication = packet.get("publication") if isinstance(packet, dict) else None
    if not isinstance(publication, dict):
        findings.append({"assertion_id": None, "code": "publication_metadata_missing", "severity": "warning", "message": "Optional packet.publication is absent; generation time and reading-agent attribution will be marked not supplied rather than fabricated.", "suggestion": "When known, add publication.created_at (RFC3339) and publication.agent_label."})
    else:
        for key in ("created_at", "agent_label"):
            if not publication.get(key):
                findings.append({"assertion_id": None, "code": "publication_field_missing", "severity": "warning", "message": f"publication.{key} is not supplied.", "suggestion": "Provide the actual value when known; unknown values remain explicitly omitted."})
    seen = {}
    for assertion in packet.get("assertions", []):
        aid = assertion.get("id")
        statement = assertion.get("statement", "")
        for finding in compound_statement_findings(statement):
            findings.append({"assertion_id": aid, "severity": "warning", **finding})
        if not assertion.get("kind"):
            findings.append({"assertion_id": aid, "code": "assertion_kind_missing", "severity": "note", "message": "Assertion kind is not packet-authored; the export records a deterministic inferred kind.", "suggestion": "Add kind when the scientific reading distinguishes measurement, comparison, association, causal interpretation, method, limitation, purpose, or other."})
        if not assertion.get("atomicity_note"):
            findings.append({"assertion_id": aid, "code": "atomicity_note_missing", "severity": "note", "message": "No agent-authored atomicity_note is present.", "suggestion": "Record why the statement is one independently assessable fact; automated lint cannot prove atomicity."})
        for index, evidence in enumerate(assertion.get("evidence", []), 1):
            if not evidence.get("minimality_note"):
                findings.append({"assertion_id": aid, "code": "minimality_note_missing", "severity": "note", "message": f"Evidence {index} has no minimality_note.", "suggestion": "State why this is the smallest sufficient excerpt; automated lint cannot prove evidential sufficiency."})
            if len(evidence.get("quote", "")) > 800:
                findings.append({"assertion_id": aid, "code": "long_evidence_quote", "severity": "warning", "message": f"Evidence {index} exceeds 800 characters and may include unnecessary context.", "suggestion": "Keep the smallest sufficient exact excerpt unless the extra context is claim-defining."})
        obj = assertion.get("object", {})
        if obj.get("kind") == "literal" and obj.get("datatype") in {"xsd:integer", "xsd:decimal", "xsd:double"}:
            if not numeric_value_present(statement, obj.get("value")):
                findings.append({"assertion_id": aid, "code": "statement_numeric_value_review", "severity": "note", "message": "The numeric object value is not visibly present in the statement text.", "suggestion": "Keep statement and triple consistent, or explain a legitimate unit/format conversion in qualifiers and uncertainty."})
        semantic_key = canonical_json({"subject": assertion.get("subject"), "predicate": assertion.get("predicate"), "object": obj})
        if semantic_key in seen:
            findings.append({"assertion_id": aid, "code": "possible_duplicate_triple", "severity": "warning", "message": f"The same subject-predicate-object also appears in assertion {seen[semantic_key]!r}.", "suggestion": "Merge true duplicates or distinguish them with claim-defining qualifiers and evidence."})
        else:
            seen[semantic_key] = aid
    counts = {}
    for finding in findings:
        counts[finding["code"]] = counts.get(finding["code"], 0) + 1
    return {
        "scope": "Conservative automated review candidates plus completeness notes; not a scientific verdict or proof of atomicity/minimality.",
        "finding_count": len(findings),
        "splitting_candidate_count": sum(1 for item in findings if item["code"].startswith("compound_") or item["code"] == "statement_breadth_review"),
        "counts_by_code": counts,
        "findings": findings,
    }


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
    publication = packet.get("publication")
    if publication is not None:
        if not isinstance(publication, dict):
            errors.append(issue("publication_type", "packet.publication must be an object when present.", "publication"))
        else:
            created_at = publication.get("created_at")
            if created_at is not None and (not isinstance(created_at, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$", created_at)):
                errors.append(issue("publication_created_at", "publication.created_at must be an explicit RFC3339 timestamp when present; never substitute a paper year or implicit clock value.", "publication.created_at"))
            for key in ("agent_label", "model_identity"):
                if key in publication and publication[key] is not None and (not isinstance(publication[key], str) or not publication[key].strip()):
                    errors.append(issue("publication_agent", f"publication.{key} must be a nonblank string when present.", "publication." + key))
    nodes = packet.get("nodes")
    if nodes is not None:
        if not isinstance(nodes, dict):
            errors.append(issue("nodes_type", "packet.nodes must map local entity keys to label objects when present.", "nodes"))
        else:
            for key, node in nodes.items():
                if not isinstance(key, str) or not isinstance(node, dict):
                    errors.append(issue("node_label", "Every nodes entry must be an object with an optional nonblank label/description.", f"nodes.{key}"))
                    continue
                for field in ("label", "description"):
                    if field in node and node[field] is not None and (not isinstance(node[field], str) or not node[field].strip()):
                        errors.append(issue("node_label", f"nodes.{key}.{field} must be a nonblank string when present.", f"nodes.{key}.{field}"))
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
        if "kind" in assertion and assertion["kind"] not in ("measurement", "comparison", "association", "causal_interpretation", "method", "limitation", "purpose", "other"):
            errors.append(issue("assertion_kind", "Assertion kind must classify measurement/comparison/association/causal_interpretation/method/limitation/purpose/other when present.", path_label + ".kind"))
        if "atomicity_note" in assertion and (not isinstance(assertion["atomicity_note"], str) or not assertion["atomicity_note"].strip()):
            errors.append(issue("atomicity_note_type", "atomicity_note must be a nonblank string when present.", path_label + ".atomicity_note"))
        if "inference_note" in assertion and assertion["inference_note"] is not None and (not isinstance(assertion["inference_note"], str) or not assertion["inference_note"].strip()):
            errors.append(issue("inference_note_type", "inference_note must be a nonblank string when present.", path_label + ".inference_note"))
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
                    source_text = source_paths[sid].read_bytes().decode("utf-8")
                except UnicodeDecodeError:
                    source_text = None
                if source_text is not None and quote_text not in source_text:
                    errors.append(issue("quote_mismatch", "Quote is not an exact substring of the UTF-8 source. Transcribe exactly; do not paraphrase.", evidence_path + ".quote"))
            location = evidence.get("location")
            if not isinstance(location, dict) or not any(key in location and location[key] not in (None, "") for key in LOCATORS):
                errors.append(issue("evidence_location", "Evidence location needs at least one page/section/paragraph/sentence/figure/table/field/formula/line/fragment locator.", evidence_path + ".location"))
            elif any(isinstance(value, (bool, dict, list)) for value in location.values()) or any(key in ("page", "paragraph", "sentence", "line") and (not isinstance(value, int) or isinstance(value, bool) or value < 1) for key, value in location.items() if key in ("page", "paragraph", "sentence", "line")):
                errors.append(issue("evidence_location_type", "Locators must be strings or positive integers; page/paragraph/sentence/line must be positive integers and booleans are invalid.", evidence_path + ".location"))
            if "minimality_note" in evidence and (not isinstance(evidence["minimality_note"], str) or not evidence["minimality_note"].strip()):
                errors.append(issue("minimality_note_type", "minimality_note must be a nonblank string when present.", evidence_path + ".minimality_note"))
            if evidence.get("support") not in ("direct", "inferred"):
                errors.append(issue("evidence_support", "Evidence support must be 'direct' or 'inferred'.", evidence_path + ".support"))
            elif evidence.get("support") == "inferred" and (not isinstance(assertion.get("inference_note"), str) or not assertion.get("inference_note", "").strip()):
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
    else:
        protected = {"case_id", "status", "assertions", "nanopublications", "sources", "publication", "uncertainty", "change_records", "artifacts", "errors", "warnings", "checks", "packet_fingerprint", "quality_review"}
        for path in packet.get("contract_values", {}):
            if isinstance(path, str) and path.split(".", 1)[0] in protected:
                errors.append(issue("protected_contract_override", f"contract_values cannot replace generated field {path!r}.", "contract_values." + path))
    if errors:
        raise PacketError(errors)


def packet_fingerprint(packet):
    semantic = {
        "schema_version": packet["schema_version"],
        "title": packet.get("title", ""),
        "language": packet.get("language", "en"),
        "synthetic": packet.get("synthetic", False),
        "publication": packet.get("publication"),
        "nodes": packet.get("nodes"),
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
    add(triples, source_node, NRC + "sourceMetadataStatus", literal(canonical_json(source_metadata_status(source))))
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
    review = quality_review(packet)
    predicates = predicate_map["assertion_predicates"]
    source_by_id = {source["id"]: source for source in packet["sources"]}
    activity = local_iri(fingerprint, "activity:deterministic-assembly")
    publication = packet.get("publication") if isinstance(packet.get("publication"), dict) else {}
    nodes = packet.get("nodes") if isinstance(packet.get("nodes"), dict) else {}
    reading_agent = local_iri(fingerprint, "agent:scientific-reader")

    def label_for(raw_key, resolved):
        node = nodes.get(raw_key, {}) if isinstance(raw_key, str) else {}
        if node.get("label"):
            return node["label"], "packet-authored"
        if raw_key and not SCHEME_RE.match(raw_key):
            human = re.sub(r"[-_]+", " ", raw_key).strip()
            return (human[:1].upper() + human[1:]), "derived-from-local-key"
        return resolved, "identifier-only"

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
        subject_label, subject_label_status = label_for(assertion["subject"], subject)
        object_key = assertion["object"].get("value") if obj["kind"] == "iri" else None
        object_label, object_label_status = label_for(object_key, obj["value"]) if obj["kind"] == "iri" else (obj["lexical"], "literal")
        kind = assertion.get("kind") or infer_kind(assertion["predicate"], obj)
        kind_status = "packet-authored" if assertion.get("kind") else "deterministically-inferred"
        assertion_findings = [item for item in review["findings"] if item.get("assertion_id") == aid]
        assertion_review_summary = {
            "finding_count": len(assertion_findings),
            "codes": sorted({item["code"] for item in assertion_findings}),
            "scope": "Automated review candidates only; full details are in result.json and reading.html.",
        }

        head_triples = []
        add(head_triples, nanopub, RDF + "type", iri_object(NP + "Nanopublication"))
        add(head_triples, nanopub, NP + "hasAssertion", iri_object(assertion_graph))
        add(head_triples, nanopub, NP + "hasProvenance", iri_object(provenance_graph))
        add(head_triples, nanopub, NP + "hasPublicationInfo", iri_object(pubinfo_graph))
        graphs[head] = head_triples

        assertion_triples = []
        add(assertion_triples, subject, predicate_uri, obj)
        add(assertion_triples, subject, RDFS + "label", literal(subject_label))
        add(assertion_triples, subject, NRC + "labelStatus", literal(subject_label_status))
        add(assertion_triples, predicate_uri, RDFS + "label", literal(predicates[assertion["predicate"]]["label"]))
        if obj["kind"] == "iri":
            add(assertion_triples, obj["value"], RDFS + "label", literal(object_label))
            add(assertion_triples, obj["value"], NRC + "labelStatus", literal(object_label_status))
        add(assertion_triples, assertion_node, RDF + "type", iri_object(NRC + "AtomicAssertion"))
        add(assertion_triples, assertion_node, NRC + "assertionKey", literal(aid))
        add(assertion_triples, assertion_node, NRC + "assertionKind", literal(kind))
        add(assertion_triples, assertion_node, NRC + "assertionKindStatus", literal(kind_status))
        add(assertion_triples, assertion_node, NRC + "statementText", literal(assertion["statement"]))
        if assertion.get("atomicity_note"):
            add(assertion_triples, assertion_node, NRC + "atomicityReview", literal(assertion["atomicity_note"]))
        add(assertion_triples, assertion_node, NRC + "qualityReview", literal(canonical_json(assertion_review_summary)))
        add(assertion_triples, assertion_node, NRC + "assertionSubject", iri_object(subject))
        add(assertion_triples, assertion_node, NRC + "assertionPredicate", iri_object(predicate_uri))
        add(assertion_triples, assertion_node, NRC + "assertionObject", obj)
        qualifiers = assertion.get("qualifiers", {})
        if qualifiers:
            add(assertion_triples, assertion_node, NRC + "qualifiers", literal(canonical_json(qualifiers)))
            for qualifier_index, (key, value) in enumerate(sorted(qualifiers.items()), 1):
                qualifier_node = local_iri(fingerprint, f"qualifier:{aid}:q{qualifier_index:02d}")
                add(assertion_triples, assertion_node, NRC + "hasQualifier", iri_object(qualifier_node))
                add(assertion_triples, qualifier_node, RDF + "type", iri_object(NRC + "AssertionQualifier"))
                add(assertion_triples, qualifier_node, NRC + "qualifierKey", literal(key))
                add(assertion_triples, qualifier_node, NRC + "qualifierValue", literal(canonical_json(value)))
        evidence_records = []
        provenance_triples = []
        add(provenance_triples, assertion_node, NRC + "confidenceLevel", literal(assertion["confidence"]["level"]))
        add(provenance_triples, assertion_node, NRC + "confidenceBasis", literal(assertion["confidence"]["basis"]))
        if assertion.get("inference_note"):
            add(provenance_triples, assertion_node, NRC + "inferenceNote", literal(assertion["inference_note"]))
        for note in assertion.get("uncertainty", []):
            add(provenance_triples, assertion_node, NRC + "uncertainty", literal(note))
        for evidence_index, evidence in enumerate(assertion["evidence"], 1):
            evidence_node = local_iri(fingerprint, f"evidence:{aid}:e{evidence_index:02d}")
            location_node = local_iri(fingerprint, f"location:{aid}:e{evidence_index:02d}")
            add(assertion_triples, assertion_node, NRC + "hasEvidence", iri_object(evidence_node))
            add(provenance_triples, assertion_graph, PROV + "wasDerivedFrom", iri_object(evidence_node))
            add(provenance_triples, assertion_graph, NRC + "hasEvidence", iri_object(evidence_node))
            add(provenance_triples, evidence_node, RDF + "type", iri_object(PROV + "Entity"))
            add(provenance_triples, evidence_node, RDF + "type", iri_object(NRC + "Evidence"))
            add(provenance_triples, evidence_node, NRC + "evidenceQuote", literal(evidence["quote"]))
            add(provenance_triples, evidence_node, NRC + "hasLocation", iri_object(location_node))
            add(provenance_triples, location_node, RDF + "type", iri_object(NRC + "EvidenceLocation"))
            add(provenance_triples, location_node, NRC + "evidenceLocation", literal(canonical_json(evidence["location"])))
            for key, value in sorted(evidence["location"].items()):
                if key in LOCATORS:
                    add(provenance_triples, location_node, NRC + "location" + key[0].upper() + key[1:], literal(value))
            add(provenance_triples, evidence_node, NRC + "evidenceSupport", literal(evidence["support"]))
            if evidence.get("minimality_note"):
                add(provenance_triples, evidence_node, NRC + "evidenceMinimalityReview", literal(evidence["minimality_note"]))
            source = source_by_id[evidence["source_id"]]
            source_node = local_iri(fingerprint, "source:" + source["id"])
            add(provenance_triples, evidence_node, PROV + "hadPrimarySource", iri_object(source_node))
            add_source_triples(provenance_triples, source, source_node)
            evidence_records.append({
                "id": evidence_node,
                "source_id": source["id"],
                "quote": evidence["quote"],
                "location": evidence["location"],
                "location_node": location_node,
                "support": evidence["support"],
                "minimality_note": evidence.get("minimality_note"),
            })
        graphs[assertion_graph] = assertion_triples
        graphs[provenance_graph] = provenance_triples

        pubinfo_triples = []
        add(pubinfo_triples, nanopub, PROV + "wasGeneratedBy", iri_object(activity))
        add(pubinfo_triples, activity, RDF + "type", iri_object(PROV + "Activity"))
        add(pubinfo_triples, activity, RDF + "type", iri_object(NRC + "DeterministicAssemblyActivity"))
        add(pubinfo_triples, activity, NRC + "generator", literal("nano-reading-composer"))
        add(pubinfo_triples, activity, NRC + "generatorVersion", literal(VERSION))
        add(pubinfo_triples, activity, NRC + "publicationMetadataStatus", literal(canonical_json(publication_metadata_status(publication))))
        add(pubinfo_triples, nanopub, NRC + "publicationMetadataStatus", literal(canonical_json(publication_metadata_status(publication))))
        if publication.get("created_at"):
            created = literal(publication["created_at"], XSD + "dateTime")
            add(pubinfo_triples, nanopub, PROV + "generatedAtTime", created)
            add(pubinfo_triples, nanopub, DCTERMS + "created", created)
        else:
            add(pubinfo_triples, nanopub, NRC + "publicationTimeStatus", literal("not supplied; omitted rather than fabricated"))
        if publication.get("agent_label"):
            add(pubinfo_triples, nanopub, PROV + "wasAttributedTo", iri_object(reading_agent))
            add(pubinfo_triples, activity, PROV + "wasAssociatedWith", iri_object(reading_agent))
            add(pubinfo_triples, reading_agent, RDF + "type", iri_object(PROV + "Agent"))
            add(pubinfo_triples, reading_agent, RDFS + "label", literal(publication["agent_label"]))
            add(pubinfo_triples, reading_agent, NRC + "modelIdentity", literal(publication.get("model_identity", "not supplied")))
        else:
            add(pubinfo_triples, nanopub, NRC + "publicationAgentStatus", literal("not supplied; omitted rather than fabricated"))
        add(pubinfo_triples, nanopub, NRC + "identifierScheme", literal("Content-derived local URN; non-resolvable; NOT a Trusty URI."))
        add(pubinfo_triples, nanopub, NRC + "packetFingerprint", literal(fingerprint))
        for source_id in sorted({item["source_id"] for item in assertion["evidence"]}):
            add(pubinfo_triples, nanopub, DCTERMS + "source", iri_object(local_iri(fingerprint, "source:" + source_id)))
        graphs[pubinfo_graph] = pubinfo_triples
        records.append({
            "id": aid,
            "nanopublication_id": nanopub,
            "identifier_status": "content-derived local, non-resolvable, not a Trusty URI",
            "statement": assertion["statement"],
            "kind": kind,
            "kind_status": kind_status,
            "atomicity_note": assertion.get("atomicity_note"),
            "quality_findings": assertion_findings,
            "subject": subject,
            "subject_key": assertion["subject"],
            "subject_label": subject_label,
            "subject_label_status": subject_label_status,
            "predicate": predicate_uri,
            "predicate_alias": assertion["predicate"],
            "predicate_label": predicates[assertion["predicate"]]["label"],
            "object": result_object(obj),
            "object_key": object_key,
            "object_display": object_label,
            "evidence": evidence_records,
            "confidence": assertion["confidence"],
            "qualifiers": qualifiers,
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
    lines = ["# Deterministic TriG text export; no Trusty URI or semantic-validity claim."]
    for prefix in sorted(PREFIXES):
        lines.append(f"@prefix {prefix}: <{PREFIXES[prefix]}> .")
    lines.append("")
    for graph_id in sorted(graphs):
        component = graph_id.rsplit(":graph:", 1)[-1]
        lines.append(f"# Component {component}")
        lines.append(f"GRAPH <{safe_iri(graph_id, 'graph IRI')}> {{")
        for subject, predicate, obj in sorted(graphs[graph_id], key=lambda t: (t[0], t[1], object_sort_key(t[2]))):
            lines.append(f"  {turtle_iri(subject)} {turtle_iri(predicate, True)} {turtle_object(obj)} .")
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
                    node["@type"] = [compact_iri(item["value"]) or item["value"] for item in values]
                else:
                    node[compact_iri(predicate) or predicate] = [jsonld_object(item) for item in values]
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


def format_qualifiers(qualifiers):
    if not qualifiers:
        return "None recorded"
    return "; ".join(f"{key}: {canonical_json(value)}" for key, value in qualifiers.items())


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
    publication = packet.get("publication") if isinstance(packet.get("publication"), dict) else {}
    publication_status = publication_metadata_status(publication)
    publication_created = publication.get("created_at") or "not supplied; omitted rather than fabricated"
    publication_agent = publication.get("agent_label") or "not supplied; omitted rather than fabricated"
    publication_status_text = publication_status["notice"]
    review = quality_review(packet)
    review_items = "".join(
        f'<li><strong>{esc(item["code"])}</strong>'
        + (f' — assertion {esc(item["assertion_id"])}' if item.get("assertion_id") else "")
        + f': {esc(item["message"])} <span class="meta">Suggestion: {esc(item["suggestion"])}</span></li>'
        for item in review["findings"]
    ) or "<li>No automated review candidates or completeness notes were produced. Agent review is still required.</li>"
    source_sections = []
    for source in sorted(packet["sources"], key=lambda item: item["id"]):
        optional = []
        for key in ("authors", "year", "version", "doi", "url", "metadata_notes"):
            if source.get(key) not in (None, "", []):
                value = "; ".join(source[key]) if key == "authors" and isinstance(source[key], list) else source[key]
                optional.append(f"<dt>{esc(key)}</dt><dd>{esc(value)}</dd>")
        source_sections.append(
            f'<section class="source" id="source-{esc(source["id"])}" aria-labelledby="source-title-{esc(source["id"])}">'
            f'<h3 id="source-title-{esc(source["id"])}">{esc(source["title"])}</h3><dl>'
            f'<dt>Local source key</dt><dd>{esc(source["id"])}</dd>'
            f'<dt>Supplied path</dt><dd><code>{esc(source["path"])}</code></dd>'
            f'<dt>SHA-256</dt><dd><code class="wrap">{esc(source["sha256"])}</code></dd>'
            f'<dt>Metadata completeness</dt><dd>{esc(source_metadata_status(source)["status"])}; not supplied: {esc(", ".join(source_metadata_status(source)["not_supplied_fields"]) or "none")}</dd>'
            + "".join(optional) + "</dl></section>"
        )
    nav_items = "".join(f'<li><a href="#assertion-{esc(record["id"])}">{esc(record["id"])}: {esc(record["statement"])}</a></li>' for record in records)
    assertion_sections = []
    for record in records:
        evidence_html = []
        for index, evidence in enumerate(record["evidence"], 1):
            source = source_by_id[evidence["source_id"]]
            minimality_html = f'<strong>Minimality review:</strong> {esc(evidence["minimality_note"])}<br>' if evidence.get("minimality_note") else ""
            evidence_html.append(
                f'<li><h4>Evidence {index} ({esc(evidence["support"])})</h4>'
                f'<blockquote><p>{esc(evidence["quote"])}</p></blockquote>'
                f'<p><strong>Location:</strong> {esc(format_location(evidence["location"]))}<br>'
                f'{minimality_html}<strong>Source:</strong> <a href="#source-{esc(source["id"])}">{esc(source["title"])}</a></p></li>'
            )
        uncertainty = "".join(f"<li>{esc(item)}</li>" for item in record.get("uncertainty", [])) or "<li>None recorded by the packet author.</li>"
        inference = f'<p><strong>Inference note:</strong> {esc(record["inference_note"])}</p>' if record.get("inference_note") else ""
        graph_items = "".join(f'<dt>{esc(name.replace("_", " "))}</dt><dd><code class="wrap">{esc(value)}</code></dd>' for name, value in record["graphs"].items())
        quality_html = "".join(f'<li>{esc(item["code"])}: {esc(item["message"])}</li>' for item in record["quality_findings"]) or "<li>No automated candidate for this assertion; this is not proof of atomicity.</li>"
        assertion_sections.append(
            f'<section class="assertion" id="assertion-{esc(record["id"])}" aria-labelledby="title-{esc(record["id"])}">'
            f'<h3 id="title-{esc(record["id"])}">{esc(record["id"])}. {esc(record["statement"])}</h3>'
            f'<dl><dt>Assertion kind</dt><dd>{esc(record["kind"])} ({esc(record["kind_status"])})</dd>'
            f'<dt>Subject</dt><dd>{esc(record["subject_label"])} (<code>{esc(record["subject_key"])}</code>)</dd>'
            f'<dt>Predicate</dt><dd>{esc(record["predicate_label"])} (<code>{esc(record["predicate_alias"])}</code>)</dd>'
            f'<dt>Object</dt><dd>{esc(record["object_display"])}</dd>'
            f'<dt>Qualifiers</dt><dd>{esc(format_qualifiers(record["qualifiers"]))}</dd>'
            f'<dt>Atomicity review</dt><dd>{esc(record["atomicity_note"] or "Not packet-authored; inspect the automated review candidates below.")}</dd>'
            f'<dt>Nanopublication (local, non-resolvable; not Trusty)</dt><dd><code class="wrap">{esc(record["nanopublication_id"])}</code></dd></dl>'
            f'<details><summary>Automated quality-review candidates</summary><ul>{quality_html}</ul></details>'
            f'<h4>Evidence excerpts</h4><ol>{"".join(evidence_html)}</ol>'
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
<header><h1>{esc(title)}</h1><p class="meta">Case: {esc(case_id)} · {len(records)} packet-authored assertions · deterministic offline reading view</p>
<p class="meta">Nanopublication creation: {esc(publication_created)} · Reading agent: {esc(publication_agent)} · Publication metadata: {esc(publication_status_text)}</p>
<p>Identifiers are stable content-derived local URNs. They are <strong>non-resolvable and not Trusty URIs</strong>. This view preserves packet-authored claims and evidence; it does not certify scientific correctness.</p>{synthetic_notice}</header>
<main id="content">
<section aria-labelledby="contents"><h2 id="contents">Assertion index</h2><nav aria-label="Assertions"><ol>{nav_items}</ol></nav></section>
<section aria-labelledby="sources"><h2 id="sources">Sources and actual supplied metadata</h2>{"".join(source_sections)}</section>
<section aria-labelledby="review"><h2 id="review">Automated quality review and completeness notes</h2><p>{esc(review["scope"])}</p><ul>{review_items}</ul></section>
<section aria-labelledby="assertions"><h2 id="assertions">Packet-authored assertions and evidence</h2>{"".join(assertion_sections)}</section>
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
        "quality_review": {"scope": "Automated review candidates are generated after packet validation; they are not scientific verdicts.", "finding_count": 0, "counts_by_code": {}, "findings": []},
        "checks": {"file": "checks.json", "scope": "Structural, linkage, source-integrity and determinism checks only; no full RDF reasoning or scientific semantic-correctness judgment."},
        "task_sha256": sha256_bytes(task_text.encode("utf-8")),
        "packet_fingerprint": None,
        "output_contract_coverage": [],
    }


def populate_contract(result, case, packet, known_values):
    specs = contract_field_specs(resolve_contract(case))
    coverage = []
    contract_values = (packet or {}).get("contract_values", {})
    if not isinstance(contract_values, dict):
        contract_values = {}
    for spec in specs:
        path = spec["path"]
        if path in known_values:
            value = known_values[path]
        elif path in contract_values:
            value = contract_values[path]
        elif has_path(result, path):
            value = get_path(result, path)
        else:
            value = None
        set_path(result, path, value)
    for spec in specs:
        path = spec["path"]
        value = get_path(result, path)
        filled = value is not None and (not isinstance(value, str) or bool(value.strip()))
        schema_valid = value_matches_schema(value, spec)
        coverage.append({"path": path, "present": True, "filled": filled, "required": spec["required"], "schema_valid": schema_valid})
        if spec["required"] and not filled:
            result.setdefault("warnings", []).append(issue("contract_field_unfilled", f"Declared output_contract field {path!r} is present but blank/unfilled; provide packet.contract_values[{path!r}] if it is task-specific."))
        if not schema_valid:
            result.setdefault("warnings", []).append(issue("contract_field_type", f"Declared output_contract field {path!r} does not match its basic JSON Schema type {spec.get('type')!r}."))
    result["output_contract_coverage"] = coverage
    forced_partial = any(item["required"] and (not item["filled"] or not item["schema_valid"]) for item in coverage)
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
    publication_value = dict(packet.get("publication")) if isinstance(packet.get("publication"), dict) else {"created_at": None, "agent_label": None}
    publication_value["metadata_status"] = publication_metadata_status(publication_value)
    result["publication"] = publication_value
    result["uncertainty"] = packet.get("uncertainty", [])
    result["quality_review"] = quality_review(packet)
    for finding in result["quality_review"]["findings"]:
        if finding["severity"] == "warning":
            result["warnings"].append(issue(finding["code"], finding["message"], f"assertions.{finding.get('assertion_id')}" if finding.get("assertion_id") else "publication"))
    result["packet_fingerprint"] = fingerprint
    result["identifier_notice"] = "All urn:nrc:local identifiers are content-derived, non-resolvable local identifiers and are NOT Trusty URIs."
    result["change_records"] = [
        {"sequence": 1, "action": "bootstrap", "description": "Read case.json and task.md, inventoried actual supplied sources, and wrote an early partial result.json."},
        {"sequence": 2, "action": "author_semantic_packet", "description": "Accepted the agent-authored canonical packet after structural, exact-text quote, and source-hash validation; scientific truth remains human/agent review work."},
        {"sequence": 3, "action": "assemble_nanopublications", "description": f"Assembled {len(records)} nanopublications with separate head, assertion, provenance, and publication-info named graphs."},
        {"sequence": 4, "action": "quality_review", "description": f"Recorded {result['quality_review']['finding_count']} automated review/completeness findings without treating them as scientific verdicts."},
        {"sequence": 5, "action": "export", "description": "Deterministically serialized readable TriG and JSON-LD and rendered self-contained offline HTML."},
    ]
    result["artifacts"] = {}
    media = {"nanopublications.trig.txt": "application/trig", "nanopublications.json": "application/ld+json", "reading.html": "text/html", "quality-review.json": "application/json", "result.json": "application/json", "checks.json": "application/json"}
    for name in ARTIFACT_NAMES:
        path = Path(output_dir) / name
        result["artifacts"][name] = {"path": name, "media_type": media[name], "sha256": sha256_file(path), "bytes": path.stat().st_size}
    for name in ("result.json", "checks.json"):
        result["artifacts"][name] = {"path": name, "media_type": media[name]}
    known = {
        "case_id": result["case_id"], "status": result["status"], "assertions": result["assertions"],
        "nanopublications": result["nanopublications"], "sources": result["sources"], "publication": result["publication"], "quality_review": result["quality_review"],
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


def predicate_values(node, predicate):
    return node.get(predicate, node.get(compact_iri(predicate) or predicate, []))


def linked_ids(node, predicate):
    return [value.get("@id") for value in predicate_values(node, predicate) if isinstance(value, dict)]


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
        "quality-review.json": pretty_json(quality_review(packet)),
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
    provenance_ok = True
    publication_ok = True
    qualifiers_ok = True
    labels_ok = True
    quality_ok = True
    source_metadata_ok = True
    publication_status_ok = True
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
        assertion_nodes = graph_map.get(graph_ids["assertion"], [])
        assertion_node = node_by_id(assertion_nodes, record_item["subject"])
        if assertion_node is None or record_item["object"] not in predicate_values(assertion_node, record_item["predicate"]):
            triple_ok = False
        if assertion_node is None or not predicate_values(assertion_node, RDFS + "label"):
            labels_ok = False
        provenance_node = node_by_id(graph_map.get(graph_ids["provenance"], []), graph_ids["assertion"])
        if provenance_node is None or not linked_ids(provenance_node, PROV + "wasDerivedFrom"):
            provenance_ok = False
        for evidence in record_item["evidence"]:
            source_node = node_by_id(graph_map.get(graph_ids["provenance"], []), local_iri(fingerprint, "source:" + evidence["source_id"]))
            if source_node is None or not predicate_values(source_node, NRC + "sourceMetadataStatus"):
                source_metadata_ok = False
        publication_node = node_by_id(graph_map.get(graph_ids["publication_info"], []), np_id)
        if publication_node is None:
            publication_ok = False
        else:
            has_time = bool(predicate_values(publication_node, PROV + "generatedAtTime")) or bool(predicate_values(publication_node, NRC + "publicationTimeStatus"))
            has_agent = bool(linked_ids(publication_node, PROV + "wasAttributedTo")) or bool(predicate_values(publication_node, NRC + "publicationAgentStatus"))
            if not has_time or not has_agent:
                publication_ok = False
            if not predicate_values(publication_node, NRC + "publicationMetadataStatus"):
                publication_status_ok = False
        if record_item["qualifiers"]:
            reified = node_by_id(assertion_nodes, graph_ids["assertion"].replace(":graph:assertion:", ":assertion:"))
            if reified is None or not linked_ids(reified, NRC + "hasQualifier") or not predicate_values(reified, NRC + "qualifiers"):
                qualifiers_ok = False
        reified = node_by_id(assertion_nodes, graph_ids["assertion"].replace(":graph:assertion:", ":assertion:"))
        if reified is None or NRC + "qualityReview" not in reified and compact_iri(NRC + "qualityReview") not in reified:
            quality_ok = False
    record("nanopublication_graph_links", all_links_ok, "Every head links once to its own assertion, provenance, and publication-info graph, and each target exists.")
    record("assertion_triple_preservation", triple_ok, "Every packet subject-predicate-object value is preserved in its assertion graph; this does not judge whether the claim is scientifically correct.")
    record("provenance_assertion_graph_derivation", provenance_ok, "Each provenance graph links the assertion graph identifier to its evidence with prov:wasDerivedFrom.")
    record("publication_info_completeness", publication_ok, "Each publication-info graph records generation time and reading-agent attribution, or explicitly marks each unavailable value as not supplied rather than fabricated.")
    record("qualifiers_in_assertion_graph", qualifiers_ok, "Every non-empty qualifier object has canonical and structured qualifier triples in the assertion graph.")
    record("human_readable_entity_labels", labels_ok, "Every assertion subject has an rdfs:label; packet-authored labels are distinguished from deterministic local-key derivations.")
    record("quality_review_exported", quality_ok, "Every assertion graph retains its automated review candidates/completeness notes without treating them as scientific verdicts.")
    record("source_metadata_completeness", source_metadata_ok, "Every referenced source records which bibliographic fields were supplied and which optional fields were not supplied; absent values are never fabricated.")
    record("publication_metadata_status_exported", publication_status_ok, "Every publication-info graph records an explicit complete/partial metadata status in addition to time/agent values or missing-value notices.")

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
        specs = contract_field_specs(resolve_contract(case))
        missing = []
        for spec in specs:
            if not has_path(result, spec["path"]):
                missing.append(spec["path"])
                coverage_ok = False
        coverage_rows = result.get("output_contract_coverage", [])
        invalid_required = [item["path"] for item in coverage_rows if item["required"] and (not item["filled"] or not item.get("schema_valid", True))]
        if invalid_required and result.get("status") != "partial":
            coverage_ok = False
        record("case_and_dynamic_contract_coverage", coverage_ok, "case_id and all dynamic paths are preserved; required blank/type-invalid fields force partial" + ("; missing: " + ", ".join(missing) if missing else "."))
    except Exception as exc:
        record("case_and_dynamic_contract_coverage", False, str(exc))

    if (output / "reading.html").is_file():
        html_text = read_text(output / "reading.html")
        section_ids = [f'id="assertion-{item["id"]}"' for item in records]
        html_ok = html_text.startswith("<!doctype html>") and not re.search(r"<(?:script|img|iframe|link)\b|\bsrc\s*=|\bsrcset\s*=|url\(", html_text, re.IGNORECASE) and all(html_text.count(marker) == 1 for marker in section_ids) and all(html.escape(item["subject_label"], quote=True) in html_text for item in records)
        record("offline_html_structure", html_ok, "HTML is self-contained UTF-8 with one section per assertion, escaped human labels, quality-review notes, and no scripts/external resources. This is not accessibility certification.")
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


def remove_stale_artifacts(output):
    for name in ARTIFACT_NAMES:
        path = Path(output) / name
        if path.is_file():
            path.unlink()


def compose(args):
    case, task_text = bootstrap(args.case, args.task, args.source_root, args.work_dir, args.output_dir)
    remove_stale_artifacts(args.output_dir)
    packet = read_json(args.packet)
    predicate_map = read_json(Path(__file__).resolve().parent.parent / "references" / "predicate_map.json")
    validate_packet(packet, predicate_map, args.source_root)
    fingerprint, graphs, records = build_model(packet, predicate_map)
    output = Path(args.output_dir)
    write_text(output / "nanopublications.trig.txt", serialize_trig(graphs))
    write_text(output / "nanopublications.json", serialize_jsonld(graphs))
    write_text(output / "reading.html", render_html(packet, records, fingerprint, case.get("case_id")))
    write_json(output / "quality-review.json", quality_review(packet))
    result = build_result(case, task_text, packet, records, fingerprint, output)
    write_json(output / "result.json", result)
    checks = run_checks(packet, predicate_map, case, task_text, args.source_root, output)
    if not checks["passed"]:
        write_json(output / "checks.json", checks)
        raise PacketError([issue("post_export_check_failed", "One or more post-export checks failed; rejected artifacts must not be treated as a successful case result.")])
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


def review(args):
    packet = read_json(args.packet)
    predicate_map = read_json(Path(__file__).resolve().parent.parent / "references" / "predicate_map.json")
    validate_packet(packet, predicate_map, args.source_root)
    report = quality_review(packet)
    write_json(Path(args.output_dir) / "quality-review.json", report)
    print(f"quality review findings={report['finding_count']}")
    for finding in report["findings"]:
        print(f"{finding['severity'].upper()} {finding['code']} assertion={finding.get('assertion_id')}: {finding['message']}")
    return 0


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
        remove_stale_artifacts(output)
        write_json(output / "result.json", result)
        write_json(output / "checks.json", {"scope": "Validation failure; no semantic correctness claim.", "passed": False, "checks": [{"name": "packet_validation", "passed": False, "details": issues}]})
    except Exception:
        pass


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    for name in ("bootstrap", "compose", "check", "review"):
        command = sub.add_parser(name)
        command.add_argument("--case", required=True)
        command.add_argument("--task", required=True)
        command.add_argument("--source-root", required=True)
        command.add_argument("--work-dir", required=True)
        command.add_argument("--output-dir", required=True)
        if name in ("compose", "check", "review"):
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
        if args.command == "review":
            return review(args)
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
