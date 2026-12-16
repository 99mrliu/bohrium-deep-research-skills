#!/usr/bin/env python3
"""Offline, source-bound publication identity and field-provenance auditor.

Python 3 standard library only.  The program never performs network access.
"""
from __future__ import annotations

import argparse
import copy
import datetime as _datetime
import difflib
import hashlib
import html.parser
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict
from itertools import combinations

VERSION = "1.1.0"
CORE_FIELDS = ["case_id", "status", "sources", "uncertainty", "change_log"]
STOPWORDS = {
    "about", "after", "among", "analysis", "and", "article", "based", "between",
    "from", "into", "journal", "study", "that", "the", "their", "this", "using",
    "with", "within", "via", "for", "of", "on", "in", "to", "a", "an",
}
DATE_PATHS = {
    "published-print": "published_print",
    "published-online": "published_online",
    "published": "published",
    "issued": "issued",
    "created": "record_created",
    "deposited": "record_deposited",
    "indexed": "record_indexed",
}
FIELD_ALIASES = {
    "container_title": "journal", "container-title": "journal", "journal_title": "journal",
    "publication_types": "publication_type", "pub_type": "publication_type",
    "pub_types": "publication_type", "type": "publication_type", "page": "pages",
    "first_page": "first_page", "last_page": "last_page", "author": "authors",
}


class ContractWriteError(Exception):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value, length=64):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()[:length]


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_text(path, text):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    except (OSError, UnicodeError) as exc:
        raise ContractWriteError(f"cannot write {path}: {exc}") from exc


def write_json(path, value):
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise ContractWriteError(f"cannot serialize {path}: {exc}") from exc
    atomic_text(path, text)


def write_jsonl(path, rows):
    try:
        text = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n" for row in rows)
    except (TypeError, ValueError) as exc:
        raise ContractWriteError(f"cannot serialize {path}: {exc}") from exc
    atomic_text(path, text)


def read_text(path):
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8")


def pointer_escape(part):
    return str(part).replace("~", "~0").replace("/", "~1")


def join_pointer(base, *parts):
    """Join RFC 6901 tokens; the empty string is the document-root pointer."""
    base = "" if base in (None, "") or base == "/" else base
    return base + "".join("/" + pointer_escape(part) for part in parts)


def safe_id(text):
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(text)).strip("_")
    return cleaned[:80] or "source"


def clean_string(value):
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_doi(value):
    text = clean_string(value)
    if not text:
        return None
    text = re.sub(r"^\s*(?:doi\s*:?\s*)", "", text, flags=re.I)
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.I)
    text = text.strip().strip("<>[]{}()\"'").rstrip(".,;").lower()
    return text if re.match(r"^10\.\d{4,9}/\S+$", text) else None


def normalize_pmid(value):
    text = clean_string(value)
    if not text:
        return None
    text = re.sub(r"^pmid\s*:?\s*", "", text, flags=re.I).strip()
    return text if re.fullmatch(r"\d+", text) else None


def normalize_title(value):
    text = clean_string(value)
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def title_tokens(value):
    return {token for token in normalize_title(value).split() if len(token) >= 3}


def normalize_author(author):
    if isinstance(author, str):
        full = clean_string(author)
        return {"full_name": full, "key": normalize_title(full)} if full else None
    if not isinstance(author, dict):
        return None
    raw_full = clean_string(author.get("fullName") or author.get("full_name") or author.get("name"))
    given = clean_string(author.get("given") or author.get("firstName") or author.get("first_name"))
    family = clean_string(author.get("family") or author.get("lastName") or author.get("last_name"))
    # Structured parts are canonical; an upstream display fullName is evidence, not
    # a competing canonical name. This prevents "Wu D" and "Dee Wu" alternatives.
    full = " ".join(part for part in [given, family] if part) if given or family else raw_full
    if not full and not family:
        return None
    result = {"full_name": full, "given": given, "family": family}
    if raw_full:
        result["raw_full_name"] = raw_full
    orcid = clean_string(author.get("ORCID") or author.get("orcid"))
    if orcid:
        result["orcid"] = orcid
    result["key"] = normalize_title(full or family or raw_full or "")
    return result


def normalize_authors(value):
    if value is None:
        return None
    if isinstance(value, str):
        # A single display string is preserved; it is not split on ambiguous separators.
        author = normalize_author(value)
        return [author] if author else None
    if isinstance(value, dict):
        if isinstance(value.get("author"), list):
            value = value["author"]
        else:
            value = [value]
    if not isinstance(value, list):
        return None
    authors = [normalize_author(item) for item in value]
    return [item for item in authors if item]


def _author_interpretations(author):
    """Return per-author (family, given) interpretations, never a pooled alias set."""
    family = normalize_title(author.get("family"))
    given = normalize_title(author.get("given"))
    if family or given:
        return {(family, given)}
    full = normalize_title(author.get("full_name") or author.get("raw_full_name"))
    tokens = full.split()
    if not tokens:
        return set()
    if len(tokens) == 1:
        return {(tokens[0], "")}
    # Display names are ambiguous: retain both given-family and family-given
    # interpretations for this author only.
    return {(" ".join(tokens[1:]), tokens[0]), (" ".join(tokens[:-1]), tokens[-1])}


def _author_pair_similarity(left, right):
    left_orcid, right_orcid = left.get("orcid"), right.get("orcid")
    if left_orcid and right_orcid and left_orcid == right_orcid:
        return 1.0
    if normalize_title(left.get("full_name")) and normalize_title(left.get("full_name")) == normalize_title(right.get("full_name")):
        return 1.0
    best = 0.0
    for left_family, left_given in _author_interpretations(left):
        for right_family, right_given in _author_interpretations(right):
            if not left_family or not right_family or left_family != right_family:
                continue
            if left_given and right_given:
                if left_given == right_given:
                    best = max(best, 1.0)
                elif left_given[0] == right_given[0]:
                    best = max(best, 0.9)  # Ada/A are compatible, not globally pooled aliases.
            else:
                best = max(best, 0.75)
    return best


def _author_list_similarity(left, right):
    if not left or not right:
        return None
    scored = []
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            score = _author_pair_similarity(a, b)
            if score:
                scored.append((-score, i, j, score))
    used_left, used_right, total = set(), set(), 0.0
    for _, i, j, score in sorted(scored):
        if i not in used_left and j not in used_right:
            used_left.add(i)
            used_right.add(j)
            total += score
    # Compare aligned authors one-by-one. Extra/missing or conflicting authors lower
    # coverage instead of disappearing inside a union-of-all-aliases Jaccard set.
    return total / max(len(left), len(right))


def author_similarity(left, right):
    def names(obs):
        rows = []
        for evidence in obs["fields"].get("authors", []):
            value = evidence.get("normalized_value")
            if isinstance(value, list):
                authors = [author for author in value if isinstance(author, dict)]
                if authors:
                    rows.append(authors)
        return rows
    a_rows, b_rows = names(left), names(right)
    scores = [_author_list_similarity(a, b) for a in a_rows for b in b_rows]
    scores = [score for score in scores if score is not None]
    return max(scores) if scores else None


def parse_date(value):
    raw = value
    if isinstance(value, dict):
        if "date-parts" in value:
            value = value["date-parts"]
        elif "date_parts" in value:
            value = value["date_parts"]
        elif "date" in value:
            value = value["date"]
    if isinstance(value, list) and value and isinstance(value[0], list):
        value = value[0]
    if isinstance(value, list) and value and all(isinstance(x, int) and not isinstance(x, bool) for x in value):
        parts = value[:3]
    else:
        text = clean_string(value)
        if not text:
            return None
        match = re.search(r"(?<!\d)(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?(?!\d)", text)
        if not match:
            return None
        parts = [int(match.group(1))]
        if match.group(2):
            parts.append(int(match.group(2)))
        if match.group(3):
            parts.append(int(match.group(3)))
    year = parts[0]
    if year < 1000 or year > 9999:
        return None
    try:
        if len(parts) >= 3:
            _datetime.date(parts[0], parts[1], parts[2])
            rendered = f"{parts[0]:04d}-{parts[1]:02d}-{parts[2]:02d}"
            precision = "day"
        elif len(parts) == 2:
            _datetime.date(parts[0], parts[1], 1)
            rendered = f"{parts[0]:04d}-{parts[1]:02d}"
            precision = "month"
        else:
            rendered = f"{parts[0]:04d}"
            precision = "year"
    except (ValueError, IndexError):
        return None
    return {"date": rendered, "precision": precision, "year": year, "raw_interpretation": raw}


def scalar(value):
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return value.strip() if isinstance(value, str) else value
    return clean_string(value)


class MetaParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "meta":
            self.meta.append(dict(attrs))


class Auditor:
    def __init__(self, args):
        self.args = args
        self.input_path = Path(args.input).expanduser().resolve()
        self.input_root = self.input_path if self.input_path.is_dir() else self.input_path.parent
        self.work = Path(args.work).expanduser().resolve()
        self.output = Path(args.output).expanduser().resolve()
        self.case = {}
        self.case_id = args.case_id or safe_id(self.input_root.name)
        self.contract = None
        self.contract_fields = list(CORE_FIELDS)
        self.contract_map = {}
        self.contract_map_path = None
        self.issues = []
        self.uncertainty = []
        self.observations = []
        self.sources = []
        self.query_ledger = []
        self.candidates = []
        self.review_queue = []
        self.conflicts = []
        self.records = []
        self.coverage = {}
        self.source_only = []
        self.import_state = {}
        self.change_log = {}
        self.partial_reasons = []
        self.result = {}
        self.candidate_truncated = False
        self.reference_graph = {"nodes": [], "edges": []}
        self.source_files = {}
        self.previous_state = {"records": {}, "sources": {}, "observation_aliases": {}, "identifier_aliases": {}}
        self.previous_state_loaded = False
        self.active_wrapper_pointer = None

    def issue(self, code, message, source=None, severity="error", **extra):
        row = {"code": code, "message": message, "severity": severity}
        if source is not None:
            row["source_id"] = source.get("source_id") if isinstance(source, dict) else source
        row.update(extra)
        self.issues.append(row)
        return row

    def unresolved(self, field, reason):
        return {"status": "unresolved", "field": field, "reason": reason}

    def compute_partial_reasons(self, phase="final"):
        reasons = []
        if phase != "final":
            reasons.append(f"Processing is incomplete at checkpoint {phase}.")
        if any(issue.get("severity") != "warning" for issue in self.issues):
            reasons.append("One or more inputs/contracts could not be fully read or recognized.")
        if phase == "final" and any(isinstance(self.result.get(field), dict) and self.result[field].get("status") == "unresolved"
                                    for field in self.contract_fields):
            reasons.append("One or more output_contract fields are unresolved.")
        if self.review_queue:
            reasons.append("Identity/version/retraction review queue is open; ambiguous records were not force-merged.")
        if self.candidate_truncated:
            reasons.append("Large-input fuzzy candidate blocking was truncated for at least one dense block.")
        return reasons

    def base_result(self, phase):
        result = {
            "case_id": self.case_id,
            "status": "partial",
            "phase": phase,
            "sources": self.sources,
            "uncertainty": self.uncertainty + self.issues,
            "change_log": self.change_log or {"status": "not_computed"},
            "output_contract": {
                "required_fields": self.contract_fields,
                "unresolved_fields": [f for f in self.contract_fields if f not in CORE_FIELDS],
                "contract_map": self.contract_map_path,
            },
            "candidates": {"count": len(self.candidates), "artifact": "candidates.json"},
            "records": {"count": len(self.records), "record_ids": [r.get("record_id") for r in self.records],
                        "artifact": "records.json"},
            "coverage": self.coverage,
            "source_only": self.source_only,
            "conflicts": self.conflicts,
            "review_queue": self.review_queue,
            "query_ledger": self.query_ledger,
            "evidence_observations": {"count": len(self.observations), "artifact": "evidence_observations.jsonl"},
            "reference_graph": {"assertion_count": len(self.reference_graph.get("edges", [])),
                                "unresolved_count": sum(n.get("kind") == "unresolved_reference" for n in self.reference_graph.get("nodes", [])),
                                "artifact": "reference_graph.json"},
            "import_state": {"last_run": self.import_state.get("last_run", {}),
                             "artifact": "import_state.json"},
            "artifacts": self.artifact_map(),
        }
        for field in self.contract_fields:
            if field not in result:
                result[field] = self.unresolved(field, "Processing has not reached contract resolution.")
        self.result = result
        result["partial_reasons"] = self.compute_partial_reasons(phase)
        return result

    def artifact_map(self):
        names = [
            "candidates", "records", "coverage", "source_only", "conflicts", "review_queue",
            "query_ledger", "evidence_observations", "reference_graph", "report", "import_state", "result",
        ]
        answer = {}
        for name in names:
            filename = name + (".jsonl" if name == "evidence_observations" else ".md" if name == "report" else ".json")
            answer[name] = filename
        return answer

    def checkpoint(self, phase):
        self.result = self.base_result(phase)
        write_json(self.output / "result.json", self.result)

    def display_path(self, path):
        path = Path(path).resolve()
        try:
            return str(path.relative_to(self.input_root))
        except ValueError:
            return str(path)

    def load_case_and_contract(self):
        case_path = self.input_path if self.input_path.is_file() else self.input_path / "case.json"
        if case_path.exists():
            try:
                value = json.loads(read_text(case_path))
                if not isinstance(value, dict):
                    raise ValueError("case.json must contain an object")
                self.case = value
                self.case_id = self.args.case_id or clean_string(value.get("case_id") or value.get("id")) or self.case_id
            except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
                self.issue("malformed_case", f"Cannot parse {case_path}: {exc}")
        else:
            self.issue("missing_case", f"No readable case file at {case_path}; using derived case_id.", severity="warning")
        self.contract = self.case.get("output_contract", self.case.get("outputContract"))
        sidecar = self.input_root / "output_contract.json"
        if self.contract is None and sidecar.exists():
            try:
                self.contract = json.loads(read_text(sidecar))
            except Exception as exc:
                self.issue("malformed_output_contract", f"Cannot parse {sidecar}: {exc}")
        self.contract_fields = list(dict.fromkeys(CORE_FIELDS + self.extract_contract_fields(self.contract)))
        map_value = None
        if self.args.contract_map:
            map_path = Path(self.args.contract_map).expanduser().resolve()
            self.contract_map_path = self.display_path(map_path)
            try:
                map_value = json.loads(read_text(map_path))
            except Exception as exc:
                self.issue("malformed_contract_map", f"Cannot parse {map_path}: {exc}")
        else:
            candidate_map = self.case.get("contract_map")
            if isinstance(candidate_map, dict):
                map_value = candidate_map
                self.contract_map_path = "case.json:contract_map"
            elif isinstance(candidate_map, str):
                map_path = (self.input_root / candidate_map).resolve()
                self.contract_map_path = self.display_path(map_path)
                try:
                    map_value = json.loads(read_text(map_path))
                except Exception as exc:
                    self.issue("malformed_contract_map", f"Cannot parse {map_path}: {exc}")
            elif (self.input_root / "contract-map.json").exists():
                map_path = (self.input_root / "contract-map.json").resolve()
                self.contract_map_path = self.display_path(map_path)
                try:
                    map_value = json.loads(read_text(map_path))
                except Exception as exc:
                    self.issue("malformed_contract_map", f"Cannot parse {map_path}: {exc}")
        if map_value is None:
            self.contract_map = {}
        elif isinstance(map_value, dict):
            self.contract_map = map_value
        else:
            self.issue("invalid_contract_map", "Contract map must be a JSON object; all non-core fields remain unresolved.")

    def extract_contract_fields(self, contract):
        if contract is None:
            return []
        if isinstance(contract, list):
            answer = []
            for item in contract:
                if isinstance(item, str):
                    answer.append(item)
                elif isinstance(item, dict):
                    name = item.get("name") or item.get("key") or item.get("field")
                    if isinstance(name, str):
                        answer.append(name)
            return answer
        if not isinstance(contract, dict):
            self.issue("invalid_output_contract", "output_contract must be an object or list; its unknown shape cannot be resolved.")
            return []
        for key in ("properties", "fields"):
            if isinstance(contract.get(key), dict):
                return list(contract[key].keys())
            if isinstance(contract.get(key), list):
                return self.extract_contract_fields(contract[key])
        if isinstance(contract.get("required"), list):
            fields = [x for x in contract["required"] if isinstance(x, str)]
            if isinstance(contract.get("optional"), list):
                fields += [x for x in contract["optional"] if isinstance(x, str)]
            return fields
        metadata = {"$schema", "$id", "title", "description", "type", "additionalProperties", "version"}
        schema_types = {"object", "array", "string", "number", "integer", "boolean", "null"}
        explicit_envelope = "$schema" in contract or (
            isinstance(contract.get("type"), str) and contract.get("type") in schema_types and
            any(key in contract for key in ("$id", "title", "description", "additionalProperties"))
        )
        if not explicit_envelope:
            # A simple field-to-schema object may legitimately define fields named
            # "title" or "type"; those names are metadata only in an explicit envelope.
            return list(contract.keys())
        fields = [key for key in contract if key not in metadata]
        if not fields and contract:
            self.issue("invalid_output_contract", "No fields could be identified in output_contract.")
        return fields

    def source_manifests(self):
        paths = []
        for name in ("sources.json", "source_manifest.json", "sources.jsonl"):
            path = self.input_root / name
            if path.exists():
                paths.append(path)
        return paths

    def manifest_entries(self, path):
        value = None
        if path.suffix == ".jsonl":
            value = []
            for lineno, line in enumerate(read_text(path).splitlines(), 1):
                if line.strip():
                    try:
                        value.append(json.loads(line))
                    except json.JSONDecodeError as exc:
                        self.issue("malformed_source_manifest", f"{path}:{lineno}: {exc}")
        else:
            value = json.loads(read_text(path))
        if isinstance(value, dict):
            for key in ("sources", "snapshots", "source_snapshots"):
                if isinstance(value.get(key), list):
                    return value[key]
            if value.get("path") or value.get("file"):
                return [value]
            raise ValueError("manifest has no sources/snapshots/source_snapshots list")
        if isinstance(value, list):
            return value
        raise ValueError("manifest must be an object or list")

    def case_source_entries(self):
        for key in ("source_snapshots", "snapshots"):
            if isinstance(self.case.get(key), list):
                return self.case[key]
        if isinstance(self.case.get("sources"), list):
            entries = self.case["sources"]
            if any(isinstance(x, dict) and (x.get("path") or x.get("file") or x.get("snapshot_path")) for x in entries):
                return entries
        return []

    def discover_sources(self):
        specs = []
        manifests = self.source_manifests()
        entries = []
        for manifest in manifests:
            try:
                entries.extend((item, manifest.parent) for item in self.manifest_entries(manifest))
            except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
                self.issue("malformed_source_manifest", f"Cannot parse {manifest}: {exc}", source=safe_id(manifest.name))
        entries.extend((item, self.input_root) for item in self.case_source_entries())
        for item, base in entries:
            if isinstance(item, str):
                item = {"path": item}
            if not isinstance(item, dict):
                self.issue("invalid_source_spec", f"Ignored non-object source specification: {item!r}")
                continue
            raw_path = item.get("path") or item.get("file") or item.get("snapshot_path")
            if not raw_path:
                self.issue("invalid_source_spec", f"Source specification lacks path/file/snapshot_path: {canonical(item)[:400]}")
                continue
            if not isinstance(raw_path, str) or not raw_path.strip():
                self.issue("invalid_source_spec", f"Ignored source specification with non-string path: {canonical(item)[:400]}")
                continue
            spec = copy.deepcopy(item)
            path = Path(raw_path).expanduser()
            spec["path"] = str((base / path).resolve() if not path.is_absolute() else path.resolve())
            specs.append(spec)
        for raw in self.args.source or []:
            adapter = None
            raw_path = raw
            if "::" in raw:
                adapter, raw_path = raw.split("::", 1)
            path = Path(raw_path).expanduser()
            specs.append({"path": str(path.resolve()), "adapter": adapter, "source_id": "cli_" + safe_id(path.name)})
        if not specs:
            excluded = {
                "case.json", "task.md", "sources.json", "sources.jsonl", "source_manifest.json",
                "contract-map.json", "output_contract.json", "result.json",
            }
            for path in sorted(self.input_root.rglob("*")):
                if not path.is_file() or path.name in excluded:
                    continue
                if path.name.endswith((".context.json", ".meta.json")):
                    continue
                if path.suffix.lower() in (".json", ".jsonl", ".html", ".htm"):
                    specs.append({"path": str(path.resolve())})
        used = set()
        prepared = []
        default_query = self.case.get("query") or self.case.get("research_question")
        default_request = self.case.get("request") or self.case.get("request_context")
        for index, spec in enumerate(specs):
            path = Path(spec["path"])
            try:
                rel = str(path.relative_to(self.input_root))
                display_path = rel
                path_scope = "relative_to_input_root"
            except ValueError:
                rel = None
                # External runtime inputs remain explicit instead of being disguised
                # by a basename; packaged examples only use input-root-relative paths.
                display_path = str(path)
                path_scope = "external_to_input_root"
            base_id = clean_string(spec.get("source_id") or spec.get("id") or spec.get("name")) or safe_id(rel or path.name)
            source_id = base_id
            suffix = 2
            while source_id in used:
                source_id = f"{base_id}_{suffix}"
                suffix += 1
            used.add(source_id)
            query = spec.get("query", spec.get("query_context", default_query))
            request = spec.get("request", spec.get("request_context", default_request))
            sidecar = Path(str(path) + ".context.json")
            if sidecar.exists() and ("query" not in spec and "query_context" not in spec):
                try:
                    context = json.loads(read_text(sidecar))
                    if isinstance(context, dict):
                        query = context.get("query", context.get("query_context", query))
                        request = context.get("request", context.get("request_context", request))
                        spec.setdefault("snapshot_at", context.get("snapshot_at"))
                except Exception as exc:
                    self.issue("malformed_source_context", f"Cannot parse {sidecar}: {exc}", source=source_id)
            query_id = "q_" + digest({"source_id": source_id, "query": query, "request": request}, 16)
            source = {
                "source_id": source_id,
                "adapter_requested": spec.get("adapter") or spec.get("format") or spec.get("type"),
                "adapter": None,
                "source_path": display_path,
                "input_relative_path": rel,
                "path_scope": path_scope,
                "sha256": None,
                "query_id": query_id,
                "query": query,
                "request_context": request,
                "snapshot_at": spec.get("snapshot_at") or spec.get("retrieved_at"),
                "declared_context": {k: v for k, v in spec.items() if k not in {"path", "query", "query_context", "request", "request_context"}},
                "upstream_identity_status": "declared_by_organizer_input_not_independently_verified",
                "integrity_evidence": "SHA-256 is computed from the exact local bytes; it is not a signature or proof of upstream origin.",
                "adapter_declaration": "declared" if spec.get("adapter") or spec.get("format") or spec.get("type") else "inferred_from_shape",
                "status": "pending",
                "observation_count": 0,
                "errors": [],
            }
            prepared.append(source)
        self.sources = prepared
        self.source_files = {source["source_id"]: Path(spec["path"]) for source, spec in zip(prepared, specs)}
        self.query_ledger = [{
            "query_id": s["query_id"], "source_id": s["source_id"], "source_path": s["source_path"],
            "sha256": None, "query": s["query"], "request_context": s["request_context"],
            "snapshot_at": s["snapshot_at"], "status": "pending", "observation_count": 0,
            "notes": "Offline organizer-provided snapshot; no live request was sent.",
        } for s in self.sources]
        if not self.sources:
            self.issue("no_sources", "No source snapshots were supplied or discovered.")

    def origin(self, source, record_pointer, field_pointer, pointer_syntax="RFC6901", wrapper_pointer=None):
        wrapper_pointer = self.active_wrapper_pointer if wrapper_pointer is None else wrapper_pointer
        row = {
            "source_id": source["source_id"], "adapter": source.get("adapter"),
            "source_path": source["source_path"], "sha256": source["sha256"],
            "record_pointer": record_pointer, "field_pointer": field_pointer,
            "pointer_syntax": pointer_syntax, "query_id": source["query_id"],
            "query": source.get("query"), "request_context": source.get("request_context"),
            "snapshot_at": source.get("snapshot_at"),
        }
        if wrapper_pointer is not None:
            row["wrapper_pointer"] = wrapper_pointer
        return row

    def new_observation(self, source, record_pointer, adapter, pointer_syntax="RFC6901", wrapper_pointer=None):
        self.active_wrapper_pointer = wrapper_pointer
        observation_id = "obs_" + digest([source["source_id"], record_pointer, adapter], 20)
        row = {
            "observation_id": observation_id, "source_id": source["source_id"], "adapter": adapter,
            "source_path": source["source_path"], "sha256": source["sha256"],
            "record_pointer": record_pointer, "pointer_syntax": pointer_syntax,
            "query_id": source["query_id"], "query": source.get("query"),
            "request_context": source.get("request_context"), "snapshot_at": source.get("snapshot_at"),
            "identifiers": {}, "fields": {}, "dates": {}, "citation_counts": [],
            "reference_assertions": [],
            "retraction_assertions": [], "version_evidence": [], "adapter_warnings": [],
        }
        if wrapper_pointer is not None:
            row["wrapper_pointer"] = wrapper_pointer
        return row

    def add_field(self, obs, source, name, raw, normalized, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        if normalized is None or normalized == [] or normalized == "":
            return
        name = FIELD_ALIASES.get(name, name)
        evidence = {
            "raw_value": raw, "normalized_value": normalized,
            "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax),
        }
        obs["fields"].setdefault(name, []).append(evidence)

    def add_identifier(self, obs, source, kind, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        normalizer = normalize_doi if kind == "doi" else normalize_pmid if kind == "pmid" else clean_string
        normalized = normalizer(raw)
        if not normalized:
            if clean_string(raw):
                warning = {"kind": kind, "raw_value": raw, "reason": "invalid_or_unrecognized_identifier",
                           "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax)}
                obs["adapter_warnings"].append(warning)
            return
        if kind == "pmcid":
            normalized = normalized.upper()
            if not normalized.startswith("PMC"):
                normalized = "PMC" + normalized
        evidence = {"raw_value": raw, "normalized_value": normalized,
                    "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax)}
        obs["identifiers"].setdefault(kind, []).append(evidence)
        obs["fields"].setdefault(kind, []).append(copy.deepcopy(evidence))

    def add_date(self, obs, source, semantic, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        normalized = parse_date(raw)
        if not normalized:
            if raw not in (None, "", []):
                obs["adapter_warnings"].append({"kind": "date", "semantic": semantic, "raw_value": raw,
                                                "reason": "unparseable_date"})
            return
        normalized = {k: v for k, v in normalized.items() if k != "raw_interpretation"}
        obs["dates"].setdefault(semantic, []).append({
            "raw_value": raw, "normalized_value": normalized,
            "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax),
        })

    def add_citation(self, obs, source, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        if isinstance(raw, bool):
            return
        try:
            value = int(raw)
            if value < 0 or str(raw).strip() != str(value) and not isinstance(raw, int):
                return
        except (ValueError, TypeError):
            return
        obs["citation_counts"].append({
            "value": value, "raw_value": raw, "source_id": source["source_id"],
            "snapshot_at": source.get("snapshot_at"),
            "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax),
            "aggregation": "source-scoped observation; never summed or maxed across sources",
        })

    def add_reference(self, obs, source, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        targets = {}
        def put(kind, value, normalizer):
            normalized = normalizer(value)
            if normalized:
                if kind == "pmcid":
                    normalized = normalized.upper()
                    if not normalized.startswith("PMC"):
                        normalized = "PMC" + normalized
                targets.setdefault(kind, set()).add(normalized)
        if isinstance(raw, dict):
            put("doi", raw.get("DOI") or raw.get("doi"), normalize_doi)
            put("pmid", raw.get("pmid") or raw.get("PMID"), normalize_pmid)
            if str(raw.get("source", "")).upper() == "MED":
                put("pmid", raw.get("id"), normalize_pmid)
            put("pmcid", raw.get("pmcid") or raw.get("PMCID"), clean_string)
        elif isinstance(raw, str):
            # citation_reference is itself an explicit reference assertion. Extract
            # only explicit identifier tokens; never infer a target from its title.
            doi_match = re.search(r"(?:doi\s*:\s*)?(10\.\d{4,9}/[^\s,;]+)", raw, flags=re.I)
            if doi_match:
                put("doi", doi_match.group(1), normalize_doi)
            pmid_match = re.search(r"\bpmid\s*:\s*(\d+)\b", raw, flags=re.I)
            if pmid_match:
                put("pmid", pmid_match.group(1), normalize_pmid)
            pmcid_match = re.search(r"\bPMC\d+\b", raw, flags=re.I)
            if pmcid_match:
                put("pmcid", pmcid_match.group(0), clean_string)
        assertion = {
            "assertion_id": "ref_" + digest([obs["observation_id"], field_pointer, raw], 20),
            "raw_value": raw,
            "target_identifiers": {kind: sorted(values) for kind, values in sorted(targets.items())},
            "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax),
            "assertion_semantics": "Source-asserted reference only; no independent verification of real citation status.",
        }
        obs["reference_assertions"].append(assertion)

    def malformed_record(self, source, pointer, value, adapter):
        message = f"Ignored non-object {adapter} record at {pointer or '<document root>'}: {canonical(value)[:300]}"
        source["errors"].append(message)
        self.issue("malformed_source_record", message, source, record_pointer=pointer)

    def add_retraction(self, obs, source, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        if isinstance(raw, str):
            value = raw.strip().lower()
            if value in ("true", "yes", "1", "retracted", "withdrawn"):
                status = "retracted"
            elif value in ("false", "no", "0", "not_retracted"):
                status = "not_retracted_reported"
            else:
                return
        elif isinstance(raw, bool):
            status = "retracted" if raw else "not_retracted_reported"
        elif isinstance(raw, dict):
            status = "retracted"
        else:
            return
        obs["retraction_assertions"].append({
            "status": status, "raw_value": raw,
            "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax),
        })

    def add_version(self, obs, source, raw, record_pointer, field_pointer, pointer_syntax="RFC6901"):
        text = normalize_title(raw if not isinstance(raw, (dict, list)) else canonical(raw))
        if not text:
            return
        hint = None
        if re.search(r"\bpreprint\b|\bposted content\b|\bworking paper\b", text):
            hint = "preprint"
        elif re.search(r"\bjournal article\b|\bjournal\b|\bversion of record\b", text):
            hint = "journal"
        if hint:
            obs["version_evidence"].append({"version": hint, "raw_value": raw,
                "origin": self.origin(source, record_pointer, field_pointer, pointer_syntax)})

    def unwrap(self, document, prefix):
        base = "" if prefix == "/" else prefix
        current = document
        virtual = False
        wrapper_pointer = None
        wrapper_base = base
        while isinstance(current, dict) and "response" in current:
            response = current["response"]
            next_wrapper_pointer = join_pointer(wrapper_base, "response")
            wrapper_base = next_wrapper_pointer
            if isinstance(response, str):
                try:
                    current = json.loads(response)
                    virtual = True
                    wrapper_pointer = next_wrapper_pointer
                    # Record/field pointers now address the parsed response root,
                    # while wrapper_pointer separately addresses the original JSON.
                    base = ""
                except json.JSONDecodeError as exc:
                    raise ValueError(f"wrapper.response contains malformed JSON text: {exc}") from exc
            else:
                base = next_wrapper_pointer
                current = response
        return current, base, virtual, wrapper_pointer

    def infer_adapter(self, document, source):
        requested = source.get("adapter_requested")
        if requested:
            value = str(requested).lower().replace("-", "").replace("_", "")
            if value in ("crossref", "crossrefjson"):
                return "crossref"
            if value in ("europepmc", "europepmcjson", "pmc"):
                return "europepmc"
            if value in ("publisher", "publisherhtml", "html", "citationmeta"):
                return "publisher"
            if value in ("observations", "observation", "normalized", "normalizedobservations", "json", "jsonl"):
                return "observations"
            return "unknown"
        path = source["source_path"].lower()
        if path.endswith((".html", ".htm")):
            return "publisher"
        root = document
        if isinstance(root, list) and root:
            root = root[0]
        if isinstance(root, dict) and "response" in root:
            try:
                root, _, _, _ = self.unwrap(root, "")
            except ValueError:
                return "unknown"
        if isinstance(root, dict):
            if "resultList" in root or "hitList" in root or ("request" in root and "resultList" in root):
                return "europepmc"
            if "message" in root and (isinstance(root["message"], (dict, list))):
                return "crossref"
            if "observations" in root or "fields" in root and ("observation_id" in root or "record_pointer" in root):
                return "observations"
            if any(key in root for key in ("DOI", "title", "author", "issued", "container-title")):
                # Raw single-work objects are accepted by their actual shape.
                if "pmid" in root or "pmcid" in root or "journalInfo" in root or "authorString" in root:
                    return "europepmc"
                return "crossref"
        return "unknown"

    def crossref_records(self, root, base, source):
        def rows(values, pointer):
            output = []
            for i, item in enumerate(values):
                ptr = join_pointer(pointer, i)
                if isinstance(item, dict):
                    output.append((item, ptr))
                else:
                    self.malformed_record(source, ptr, item, "Crossref")
            return output
        if isinstance(root, dict) and isinstance(root.get("message"), dict):
            message = root["message"]
            message_base = join_pointer(base, "message")
            if isinstance(message.get("items"), list):
                return rows(message["items"], join_pointer(message_base, "items"))
            if any(k in message for k in ("DOI", "title", "author", "issued")):
                return [(message, message_base)]
        if isinstance(root, dict) and isinstance(root.get("message"), list):
            return rows(root["message"], join_pointer(base, "message"))
        if isinstance(root, dict) and isinstance(root.get("items"), list):
            return rows(root["items"], join_pointer(base, "items"))
        if isinstance(root, list):
            return rows(root, base)
        if isinstance(root, dict) and any(k in root for k in ("DOI", "title", "author", "issued")):
            return [(root, base)]
        return []

    def parse_crossref_document(self, document, prefix, source, virtual):
        root, base, nested_virtual, nested_wrapper = self.unwrap(document, prefix)
        virtual = virtual or nested_virtual
        records = self.crossref_records(root, base, source)
        if not records:
            valid_empty = (root == [] or
                           isinstance(root, dict) and root.get("items") == [] or
                           isinstance(root, dict) and root.get("message") == [] or
                           isinstance(root, dict) and isinstance(root.get("message"), dict) and root["message"].get("items") == [])
            if valid_empty:
                return []
            raise ValueError("recognized Crossref adapter but found no work records")
        syntax = "RFC6901 over parsed wrapper.response JSON text" if virtual else "RFC6901"
        output = []
        for work, ptr in records:
            obs = self.new_observation(source, ptr, "crossref", syntax, nested_wrapper)
            self.add_identifier(obs, source, "doi", work.get("DOI") or work.get("doi"), ptr, join_pointer(ptr, "DOI" if "DOI" in work else "doi"), syntax)
            for kind, keys in (("pmid", ("pmid", "PMID")), ("pmcid", ("pmcid", "PMCID"))):
                for key in keys:
                    if key in work:
                        self.add_identifier(obs, source, kind, work[key], ptr, join_pointer(ptr, key), syntax)
            titles = work.get("title") if isinstance(work.get("title"), list) else [work.get("title")]
            for i, title in enumerate(titles):
                self.add_field(obs, source, "title", title, clean_string(title), ptr, join_pointer(ptr, "title", i) if isinstance(work.get("title"), list) else join_pointer(ptr, "title"), syntax)
            if "author" in work:
                self.add_field(obs, source, "authors", work.get("author"), normalize_authors(work.get("author")), ptr, join_pointer(ptr, "author"), syntax)
            containers = work.get("container-title") if isinstance(work.get("container-title"), list) else [work.get("container-title")]
            for i, title in enumerate(containers):
                self.add_field(obs, source, "journal", title, clean_string(title), ptr, join_pointer(ptr, "container-title", i) if isinstance(work.get("container-title"), list) else join_pointer(ptr, "container-title"), syntax)
            for key, name in (("publisher", "publisher"), ("volume", "volume"), ("issue", "issue"), ("page", "pages"),
                              ("article-number", "article_number"), ("type", "publication_type"), ("language", "language"),
                              ("abstract", "abstract"), ("URL", "url"), ("URL", "url"), ("ISSN", "issn"), ("subject", "subjects")):
                if key in work and name not in obs["fields"]:
                    value = work[key]
                    normalized = value if name in ("issn", "subjects") and isinstance(value, list) else clean_string(value) if not isinstance(value, list) else [clean_string(x) for x in value if clean_string(x)]
                    self.add_field(obs, source, name, value, normalized, ptr, join_pointer(ptr, key), syntax)
            if "type" in work:
                self.add_version(obs, source, work["type"], ptr, join_pointer(ptr, "type"), syntax)
            for key, semantic in DATE_PATHS.items():
                if key in work:
                    self.add_date(obs, source, semantic, work[key], ptr, join_pointer(ptr, key), syntax)
            if "is-referenced-by-count" in work:
                self.add_citation(obs, source, work["is-referenced-by-count"], ptr, join_pointer(ptr, "is-referenced-by-count"), syntax)
            for key in ("update-to", "relation"):
                if key in work:
                    raw = work[key]
                    if key == "update-to" and raw and re.search(r"retract|withdraw", canonical(raw), flags=re.I):
                        self.add_retraction(obs, source, raw, ptr, join_pointer(ptr, key), syntax)
                    self.add_version(obs, source, raw, ptr, join_pointer(ptr, key), syntax)
            if "reference" in work:
                references = work["reference"] if isinstance(work["reference"], list) else [work["reference"]]
                for i, reference in enumerate(references):
                    self.add_reference(obs, source, reference, ptr, join_pointer(ptr, "reference", i) if isinstance(work["reference"], list) else join_pointer(ptr, "reference"), syntax)
            output.append(obs)
        return output

    def europepmc_records(self, root, base, source):
        def rows(values, pointer):
            output = []
            for i, item in enumerate(values):
                ptr = join_pointer(pointer, i)
                if isinstance(item, dict):
                    output.append((item, ptr))
                else:
                    self.malformed_record(source, ptr, item, "EuropePMC")
            return output
        if isinstance(root, dict) and isinstance(root.get("resultList"), dict) and isinstance(root["resultList"].get("result"), list):
            return rows(root["resultList"]["result"], join_pointer(base, "resultList", "result"))
        if isinstance(root, dict) and isinstance(root.get("result"), list):
            return rows(root["result"], join_pointer(base, "result"))
        if isinstance(root, list):
            return rows(root, base)
        if isinstance(root, dict) and any(k in root for k in ("pmid", "pmcid", "authorString", "journalInfo")):
            return [(root, base)]
        return []

    def parse_europepmc_document(self, document, prefix, source, virtual):
        root, base, nested_virtual, nested_wrapper = self.unwrap(document, prefix)
        virtual = virtual or nested_virtual
        records = self.europepmc_records(root, base, source)
        if not records:
            valid_empty = (root == [] or isinstance(root, dict) and root.get("result") == [] or
                           isinstance(root, dict) and isinstance(root.get("resultList"), dict) and root["resultList"].get("result") == [])
            if valid_empty:
                return []
            raise ValueError("recognized EuropePMC adapter but found no result records")
        syntax = "RFC6901 over parsed wrapper.response JSON text" if virtual else "RFC6901"
        output = []
        for work, ptr in records:
            obs = self.new_observation(source, ptr, "europepmc", syntax, nested_wrapper)
            pmid = work.get("pmid")
            if pmid is None and str(work.get("source", "")).upper() == "MED":
                pmid = work.get("id")
            self.add_identifier(obs, source, "pmid", pmid, ptr, join_pointer(ptr, "pmid" if "pmid" in work else "id"), syntax)
            for kind, key in (("doi", "doi"), ("pmcid", "pmcid")):
                self.add_identifier(obs, source, kind, work.get(key), ptr, join_pointer(ptr, key), syntax)
            self.add_field(obs, source, "title", work.get("title"), clean_string(work.get("title")), ptr, join_pointer(ptr, "title"), syntax)
            authors = work.get("authorList") or work.get("authors") or work.get("authorString")
            author_key = "authorList" if "authorList" in work else "authors" if "authors" in work else "authorString"
            self.add_field(obs, source, "authors", authors, normalize_authors(authors), ptr, join_pointer(ptr, author_key), syntax)
            journal_info = work.get("journalInfo") if isinstance(work.get("journalInfo"), dict) else {}
            journal = journal_info.get("journal") if isinstance(journal_info.get("journal"), dict) else {}
            journal_title = journal.get("title") or journal.get("medlineAbbreviation") or work.get("journalTitle")
            if "title" in journal:
                journal_pointer = join_pointer(ptr, "journalInfo", "journal", "title")
            elif "medlineAbbreviation" in journal:
                journal_pointer = join_pointer(ptr, "journalInfo", "journal", "medlineAbbreviation")
            else:
                journal_pointer = join_pointer(ptr, "journalTitle")
            self.add_field(obs, source, "journal", journal_title, clean_string(journal_title), ptr, journal_pointer, syntax)
            for key, name in (("volume", "volume"), ("issue", "issue"), ("pageInfo", "pages"), ("pubType", "publication_type"),
                              ("language", "language"), ("abstractText", "abstract")):
                value = work.get(key, journal_info.get(key))
                if value is not None:
                    self.add_field(obs, source, name, value, clean_string(value) if not isinstance(value, list) else [clean_string(x) for x in value if clean_string(x)], ptr,
                                   join_pointer(ptr, key) if key in work else join_pointer(ptr, "journalInfo", key), syntax)
            if isinstance(work.get("pubTypeList"), dict):
                value = work["pubTypeList"].get("pubType")
                self.add_field(obs, source, "publication_type", value, value, ptr, join_pointer(ptr, "pubTypeList", "pubType"), syntax)
                self.add_version(obs, source, value, ptr, join_pointer(ptr, "pubTypeList", "pubType"), syntax)
            if "pubType" in work:
                self.add_version(obs, source, work["pubType"], ptr, join_pointer(ptr, "pubType"), syntax)
            if str(work.get("source", "")).upper() == "PPR":
                self.add_version(obs, source, "preprint", ptr, join_pointer(ptr, "source"), syntax)
            elif journal_info:
                self.add_version(obs, source, "journal article", ptr, join_pointer(ptr, "journalInfo"), syntax)
            for key, semantic in (("firstPublicationDate", "first_publication"), ("firstIndexDate", "first_indexed"),
                                  ("electronicPublicationDate", "published_online"), ("printPublicationDate", "published_print")):
                value = work.get(key, journal_info.get(key))
                if value is not None:
                    self.add_date(obs, source, semantic, value, ptr, join_pointer(ptr, key) if key in work else join_pointer(ptr, "journalInfo", key), syntax)
            if "pubYear" in work:
                self.add_date(obs, source, "publication_year", work["pubYear"], ptr, join_pointer(ptr, "pubYear"), syntax)
            elif "yearOfPublication" in journal_info:
                self.add_date(obs, source, "publication_year", journal_info["yearOfPublication"], ptr, join_pointer(ptr, "journalInfo", "yearOfPublication"), syntax)
            if "citedByCount" in work:
                self.add_citation(obs, source, work["citedByCount"], ptr, join_pointer(ptr, "citedByCount"), syntax)
            if "isRetracted" in work:
                self.add_retraction(obs, source, work["isRetracted"], ptr, join_pointer(ptr, "isRetracted"), syntax)
            reference_list = work.get("referenceList")
            if isinstance(reference_list, dict):
                for reference_key in ("reference", "references"):
                    if reference_key in reference_list:
                        raw_references = reference_list[reference_key]
                        references = raw_references if isinstance(raw_references, list) else [raw_references]
                        reference_base = join_pointer(ptr, "referenceList", reference_key)
                        for i, reference in enumerate(references):
                            self.add_reference(obs, source, reference, ptr,
                                               join_pointer(reference_base, i) if isinstance(raw_references, list) else reference_base, syntax)
            elif isinstance(reference_list, list):
                for i, reference in enumerate(reference_list):
                    self.add_reference(obs, source, reference, ptr, join_pointer(ptr, "referenceList", i), syntax)
            output.append(obs)
        return output

    def parse_publisher_html(self, text, source):
        parser = MetaParser()
        parser.feed(text)
        ptr = "/html/head"
        obs = self.new_observation(source, ptr, "publisher", "HTML-meta locator (not JSON Pointer)")
        syntax = "HTML-meta locator (not JSON Pointer)"
        meta_by_name = defaultdict(list)
        for i, attrs in enumerate(parser.meta):
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            if name.startswith("citation_") or name.startswith("dc.") or name.startswith("prism."):
                meta_by_name[name].append((i, attrs))
        if not meta_by_name:
            raise ValueError("publisher HTML contains no citation_*, DC.*, or prism.* meta elements")
        def locator(name, indices=None):
            suffix = "" if indices is None else "[" + ",".join(str(i) for i in indices) + "]"
            selected = [a for i, a in meta_by_name.get(name, []) if indices is None or i in indices]
            attribute = "property" if selected and all(a.get("property") and not a.get("name") for a in selected) else "name"
            return f"/html/head/meta[@{attribute}='{name}']{suffix}/@content"
        def values(name):
            return [(i, a.get("content", "")) for i, a in meta_by_name.get(name, [])]
        def one_field(names, field):
            for name in names:
                rows = values(name)
                if rows:
                    raw = [content for _, content in rows]
                    value = raw[0] if len(raw) == 1 else raw
                    normalized = [clean_string(x) for x in raw] if len(raw) > 1 else clean_string(raw[0])
                    self.add_field(obs, source, field, value, normalized, ptr, locator(name, [i for i, _ in rows]), syntax)
                    return True
            return False
        one_field(("citation_title", "dc.title"), "title")
        one_field(("citation_journal_title", "citation_conference_title", "prism.publicationname"), "journal")
        for names, field in (("citation_publisher", "publisher"), ("citation_volume", "volume"),
                             ("citation_issue", "issue"), ("citation_firstpage", "first_page"),
                             ("citation_lastpage", "last_page"), ("citation_abstract", "abstract"),
                             ("citation_language", "language"), ("citation_fulltext_html_url", "url"),
                             ("citation_issn", "issn"), ("citation_keywords", "subjects")):
            one_field((names,), field)
        authors = values("citation_author") or values("dc.creator")
        if authors:
            raw = [content for _, content in authors]
            key = "citation_author" if values("citation_author") else "dc.creator"
            self.add_field(obs, source, "authors", raw, normalize_authors(raw), ptr, locator(key, [i for i, _ in authors]), syntax)
        for kind, names in (("doi", ("citation_doi", "dc.identifier")), ("pmid", ("citation_pmid",)), ("pmcid", ("citation_pmcid",))):
            for name in names:
                rows = values(name)
                for i, content in rows:
                    if kind == "doi" and name == "dc.identifier" and not normalize_doi(content):
                        continue
                    self.add_identifier(obs, source, kind, content, ptr, locator(name, [i]), syntax)
        for i, content in values("citation_reference"):
            self.add_reference(obs, source, content, ptr, locator("citation_reference", [i]), syntax)
        for names, semantic in ((("citation_publication_date", "citation_date", "dc.date"), "published"),
                                (("citation_online_date",), "published_online"),
                                (("citation_cover_date",), "published_print")):
            for name in names:
                rows = values(name)
                for i, content in rows:
                    self.add_date(obs, source, semantic, content, ptr, locator(name, [i]), syntax)
        if meta_by_name.get("citation_journal_title"):
            self.add_version(obs, source, "journal article", ptr, locator("citation_journal_title"), syntax)
        if meta_by_name.get("citation_preprint") or meta_by_name.get("citation_preprint_doi"):
            self.add_version(obs, source, "preprint", ptr, locator("citation_preprint"), syntax)
        return [obs]

    def parse_observations_document(self, document, prefix, source, virtual):
        root, base, nested_virtual, nested_wrapper = self.unwrap(document, prefix)
        virtual = virtual or nested_virtual
        rows = []
        raw_rows = None
        row_base = None
        if isinstance(root, dict) and isinstance(root.get("observations"), list):
            raw_rows, row_base = root["observations"], join_pointer(base, "observations")
        elif isinstance(root, list):
            raw_rows, row_base = root, base
        elif isinstance(root, dict):
            rows = [(root, base)]
        if raw_rows is not None:
            for i, item in enumerate(raw_rows):
                ptr = join_pointer(row_base, i)
                if isinstance(item, dict):
                    rows.append((item, ptr))
                else:
                    self.malformed_record(source, ptr, item, "normalized observations")
        if not rows and not source["errors"]:
            if root == [] or isinstance(root, dict) and root.get("observations") == []:
                return []
            raise ValueError("normalized observations adapter found no observation objects")
        syntax = "RFC6901 over parsed wrapper.response JSON text" if virtual else "RFC6901"
        output = []
        for raw_obs, ptr in rows:
            obs = self.new_observation(source, ptr, "observations", syntax, nested_wrapper)
            obs["declared_observation_id"] = raw_obs.get("observation_id") or raw_obs.get("id")
            identifiers = raw_obs.get("identifiers") if isinstance(raw_obs.get("identifiers"), dict) else {}
            for kind in ("doi", "pmid", "pmcid"):
                values = identifiers.get(kind, raw_obs.get(kind))
                if values is not None:
                    if not isinstance(values, list):
                        values = [values]
                    for i, value in enumerate(values):
                        if isinstance(value, dict) and "raw_value" in value:
                            raw = value["raw_value"]
                        else:
                            raw = value
                        base_key = join_pointer(ptr, "identifiers", kind) if kind in identifiers else join_pointer(ptr, kind)
                        self.add_identifier(obs, source, kind, raw, ptr, join_pointer(base_key, i) if isinstance(identifiers.get(kind, raw_obs.get(kind)), list) else base_key, syntax)
            fields = raw_obs.get("fields") if isinstance(raw_obs.get("fields"), dict) else {}
            combined = dict(fields)
            for key, value in raw_obs.items():
                canonical_key = FIELD_ALIASES.get(key, key)
                if key not in {"fields", "identifiers", "dates", "citation_counts", "retraction_assertions", "retraction_status",
                               "version", "version_evidence", "reference_assertions", "observation_id", "id", "record_pointer", "source_id", "adapter", "doi", "pmid", "pmcid"}:
                    combined.setdefault(canonical_key, value)
            for key, values in combined.items():
                canonical_key = FIELD_ALIASES.get(key, key)
                key_ptr = join_pointer(ptr, "fields", key) if key in fields else join_pointer(ptr, key)
                evidence_list = isinstance(values, list) and bool(values) and all(isinstance(x, dict) and "raw_value" in x for x in values)
                rows = values if evidence_list else [values]
                for i, value in enumerate(rows):
                    if isinstance(value, dict) and "raw_value" in value:
                        raw = value["raw_value"]
                        normalized = value.get("normalized_value")
                        declared_origin = value.get("origin")
                    else:
                        raw = value
                        normalized = None
                        declared_origin = None
                    if canonical_key == "authors":
                        normalized = normalized or normalize_authors(raw)
                    elif canonical_key in ("subjects", "issn", "publication_type") and isinstance(raw, list):
                        normalized = normalized or [clean_string(x) for x in raw if clean_string(x)]
                    else:
                        normalized = normalized or (clean_string(raw) if not isinstance(raw, (dict, list)) else raw)
                    self.add_field(obs, source, canonical_key, raw, normalized, ptr, join_pointer(key_ptr, i) if evidence_list else key_ptr, syntax)
                    if declared_origin:
                        obs["fields"][canonical_key][-1]["declared_origin"] = declared_origin
            dates = raw_obs.get("dates") if isinstance(raw_obs.get("dates"), dict) else {}
            if "year" in raw_obs and "publication_year" not in dates:
                self.add_date(obs, source, "publication_year", raw_obs["year"], ptr, join_pointer(ptr, "year"), syntax)
            for semantic, values in dates.items():
                date_list = isinstance(values, list) and bool(values) and all(isinstance(x, dict) and "raw_value" in x for x in values)
                date_rows = values if date_list else [values]
                for i, value in enumerate(date_rows):
                    raw = value.get("raw_value") if isinstance(value, dict) and "raw_value" in value else value
                    date_pointer = join_pointer(ptr, "dates", semantic)
                    self.add_date(obs, source, semantic, raw, ptr, join_pointer(date_pointer, i) if date_list else date_pointer, syntax)
            citations = raw_obs.get("citation_counts", [])
            citation_list = isinstance(citations, list)
            if not citation_list:
                citations = [citations]
            for i, value in enumerate(citations):
                raw = value.get("raw_value", value.get("value")) if isinstance(value, dict) else value
                citation_pointer = join_pointer(ptr, "citation_counts")
                self.add_citation(obs, source, raw, ptr, join_pointer(citation_pointer, i) if citation_list else citation_pointer, syntax)
            assertions = raw_obs.get("retraction_assertions", [])
            assertion_key = "retraction_assertions"
            if not assertions and "retraction_status" in raw_obs:
                assertions = [raw_obs["retraction_status"]]
                assertion_key = "retraction_status"
            assertion_list = isinstance(assertions, list) and assertion_key == "retraction_assertions"
            if not isinstance(assertions, list):
                assertions = [assertions]
            for i, value in enumerate(assertions):
                raw = value.get("raw_value", value.get("status")) if isinstance(value, dict) else value
                assertion_pointer = join_pointer(ptr, assertion_key)
                self.add_retraction(obs, source, raw, ptr, join_pointer(assertion_pointer, i) if assertion_list else assertion_pointer, syntax)
            version_key = "version_evidence" if "version_evidence" in raw_obs else "version"
            versions = raw_obs.get(version_key, [])
            version_list = isinstance(versions, list)
            if not version_list:
                versions = [versions]
            for i, value in enumerate(versions):
                raw = value.get("raw_value", value.get("version")) if isinstance(value, dict) else value
                version_pointer = join_pointer(ptr, version_key)
                self.add_version(obs, source, raw, ptr, join_pointer(version_pointer, i) if version_list else version_pointer, syntax)
            if "reference_assertions" in raw_obs:
                raw_references = raw_obs["reference_assertions"]
                references = raw_references if isinstance(raw_references, list) else [raw_references]
                for i, value in enumerate(references):
                    raw = value.get("raw_value") if isinstance(value, dict) and "raw_value" in value else value
                    reference_pointer = join_pointer(ptr, "reference_assertions")
                    self.add_reference(obs, source, raw, ptr,
                                       join_pointer(reference_pointer, i) if isinstance(raw_references, list) else reference_pointer, syntax)
            if "publication_type" in obs["fields"]:
                for evidence in obs["fields"]["publication_type"]:
                    self.add_version(obs, source, evidence["raw_value"], ptr, evidence["origin"]["field_pointer"], syntax)
            output.append(obs)
        return output

    def ingest(self):
        for source in self.sources:
            path = self.source_files[source["source_id"]]
            requested_adapter = self.infer_adapter({}, source)
            if requested_adapter != "unknown":
                source["adapter"] = requested_adapter
            ledger = next(q for q in self.query_ledger if q["query_id"] == source["query_id"])
            try:
                source["sha256"] = file_sha256(path)
                ledger["sha256"] = source["sha256"]
                text = read_text(path)
            except (OSError, UnicodeError) as exc:
                message = f"Cannot read/decode snapshot: {exc}"
                source["status"] = "unreadable"
                source["errors"].append(message)
                ledger["status"] = "unreadable"
                self.issue("unreadable_source", message, source)
                continue
            suffix = path.suffix.lower()
            parsed_docs = []
            parse_errors = []
            if suffix in (".html", ".htm"):
                parsed_docs = [(text, "/")]
            elif suffix == ".jsonl":
                for i, line in enumerate(text.splitlines()):
                    if not line.strip():
                        continue
                    try:
                        parsed_docs.append((json.loads(line), f"/{i}"))
                    except json.JSONDecodeError as exc:
                        parse_errors.append(f"JSONL line {i + 1}: {exc}")
            else:
                try:
                    parsed_docs = [(json.loads(text), "/")]
                except json.JSONDecodeError as exc:
                    parse_errors.append(str(exc))
            if parse_errors:
                for error in parse_errors:
                    source["errors"].append(error)
                    self.issue("malformed_source_record", f"{source['source_path']}: {error}", source)
            if not parsed_docs:
                source["status"] = "unreadable" if not source["errors"] else "failed"
                ledger["status"] = source["status"]
                continue
            before = len(self.observations)
            source_failed = False
            for document, prefix in parsed_docs:
                adapter = self.infer_adapter(document, source)
                source["adapter"] = adapter
                try:
                    if adapter == "publisher" and isinstance(document, str):
                        rows = self.parse_publisher_html(document, source)
                    elif adapter == "publisher":
                        rows = self.parse_observations_document(document, prefix, source, False)
                        for row in rows:
                            row["adapter"] = "publisher_observations"
                    elif adapter == "crossref":
                        rows = self.parse_crossref_document(document, prefix, source, False)
                    elif adapter == "europepmc":
                        rows = self.parse_europepmc_document(document, prefix, source, False)
                    elif adapter == "observations":
                        if isinstance(document, str):
                            raise ValueError("normalized observations must be JSON/JSONL, not HTML")
                        rows = self.parse_observations_document(document, prefix, source, False)
                    else:
                        raise ValueError("unrecognized source shape; specify a supported adapter and retain this source as a partial input")
                    self.observations.extend(rows)
                except (ValueError, TypeError, KeyError, IndexError) as exc:
                    source_failed = True
                    message = f"Adapter {adapter} could not extract record at {prefix}: {exc}"
                    source["errors"].append(message)
                    self.issue("adapter_failure" if adapter != "unknown" else "unknown_source", message, source)
            count = len(self.observations) - before
            source["observation_count"] = count
            source["shape_validation"] = "at_least_one_record_parsed" if count else "valid_empty_response" if not source["errors"] else "no_record_parsed"
            ledger["observation_count"] = count
            if source["errors"]:
                source["status"] = "partial" if count else "failed"
            else:
                source["status"] = "recognized" if count else "empty"
            ledger["status"] = source["status"]
            if source_failed and count:
                self.issue("partial_source_recovery", f"Recovered {count} observations despite other adapter failures.", source, severity="warning")
            if not source["errors"] and count == 0:
                self.issue("empty_source", "The recognized snapshot contains zero records; this is an empty supplied result, not proof of database-wide absence.", source, severity="warning")
            warning_count = sum(len(obs.get("adapter_warnings", [])) for obs in self.observations[before:])
            if warning_count:
                self.issue("adapter_field_warning", f"{warning_count} invalid/unparseable field values were retained in observation adapter_warnings and excluded from normalized matching where applicable.", source, severity="warning")
        write_jsonl(self.output / "evidence_observations.jsonl", self.observations)
        write_json(self.output / "query_ledger.json", {"queries": self.query_ledger, "scope": "offline snapshots only"})

    def ids(self, obs, kind):
        return {x["normalized_value"] for x in obs["identifiers"].get(kind, [])}

    def titles(self, obs):
        return {normalize_title(x["normalized_value"]): x["normalized_value"] for x in obs["fields"].get("title", []) if normalize_title(x["normalized_value"])}

    def years(self, obs):
        return {x["normalized_value"]["year"] for values in obs["dates"].values() for x in values if isinstance(x.get("normalized_value"), dict) and x["normalized_value"].get("year")}

    def version(self, obs):
        hints = {x["version"] for x in obs.get("version_evidence", [])}
        if hints == {"preprint"}:
            return "preprint"
        if hints == {"journal"}:
            return "journal"
        if hints:
            return "ambiguous"
        return "unknown"

    def pair_features(self, left, right):
        left_doi, right_doi = self.ids(left, "doi"), self.ids(right, "doi")
        left_pmid, right_pmid = self.ids(left, "pmid"), self.ids(right, "pmid")
        exact = sorted((["doi"] if left_doi & right_doi else []) + (["pmid"] if left_pmid & right_pmid else []))
        contradictions = []
        for kind, a, b in (("doi", left_doi, right_doi), ("pmid", left_pmid, right_pmid)):
            if a and b and a.isdisjoint(b):
                contradictions.append({"kind": kind, "left": sorted(a), "right": sorted(b)})
        lt, rt = self.titles(left), self.titles(right)
        title_score = 0.0
        if lt and rt:
            title_score = max(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() for a in lt for b in rt)
        author_score = author_similarity(left, right)
        ly, ry = self.years(left), self.years(right)
        year_delta = min((abs(a - b) for a in ly for b in ry), default=None)
        year_compatible = None if year_delta is None else year_delta <= 1
        lv, rv = self.version(left), self.version(right)
        version_issue = (lv == "ambiguous" or rv == "ambiguous" or {lv, rv} == {"preprint", "journal"})
        auto_fuzzy = bool(
            lt and rt and title_score >= 0.94 and year_compatible is not False and
            (author_score is None or author_score >= 0.34) and
            (year_delta is not None or author_score is not None)
        )
        confidence = title_score + (0.03 if author_score is not None and author_score >= 0.34 else 0.0) + (0.01 if year_delta == 0 else 0.0)
        confidence = min(1.0, confidence)
        return {
            "exact_identifier_matches": exact, "identifier_contradictions": contradictions,
            "title_similarity": round(title_score, 6), "author_similarity": round(author_score, 6) if author_score is not None else None,
            "years_left": sorted(ly), "years_right": sorted(ry), "year_delta": year_delta,
            "year_compatible": year_compatible, "version_left": lv, "version_right": rv,
            "version_ambiguity": version_issue, "auto_fuzzy": auto_fuzzy,
            "confidence": round(confidence, 6),
        }

    def candidate_pairs(self):
        n = len(self.observations)
        if n <= 1200:
            return list(combinations(range(n), 2)), "all_pairs"
        blocks = defaultdict(set)
        for i, obs in enumerate(self.observations):
            for kind in ("doi", "pmid"):
                for value in self.ids(obs, kind):
                    blocks[f"{kind}:{value}"].add(i)
            tokens = title_tokens(next(iter(self.titles(obs).values()), ""))
            for token in tokens:
                if token not in STOPWORDS and len(token) >= 5:
                    blocks[f"token:{token}"].add(i)
            for year in self.years(obs):
                title = next(iter(self.titles(obs)), "")
                if title:
                    blocks[f"year-prefix:{year}:{title[:24]}"].add(i)
        pairs = set()
        for key, indexes in blocks.items():
            if len(indexes) > 500:
                self.candidate_truncated = True
                continue
            pairs.update(combinations(sorted(indexes), 2))
        return sorted(pairs), "identifier_and_title_token_blocking_for_over_1200_observations"

    def candidate_id(self, left, right):
        return "pair_" + digest(sorted([left["observation_id"], right["observation_id"]]), 20)

    def identity_resolution(self):
        pairs, blocking = self.candidate_pairs()
        candidate_map = {}
        for i, j in pairs:
            left, right = self.observations[i], self.observations[j]
            features = self.pair_features(left, right)
            plausible = features["exact_identifier_matches"] or features["title_similarity"] >= 0.72
            if not plausible:
                continue
            cid = self.candidate_id(left, right)
            candidate = {
                "candidate_id": cid, "left_observation_id": left["observation_id"],
                "right_observation_id": right["observation_id"], **features,
                "decision": None, "decision_reason": None,
            }
            if features["identifier_contradictions"]:
                candidate["decision"] = "review"
                candidate["decision_reason"] = "Contradictory DOI/PMID values prohibit automatic merging."
            elif features["version_ambiguity"]:
                candidate["decision"] = "review"
                candidate["decision_reason"] = "Preprint/journal version ambiguity requires review; no automatic merge."
            elif features["exact_identifier_matches"] or features["auto_fuzzy"]:
                candidate["decision"] = "auto_merge_eligible"
                candidate["decision_reason"] = "Exact identifier agreement." if features["exact_identifier_matches"] else "High-confidence title/author/year match; complete-link cluster check still required."
            else:
                candidate["decision"] = "review" if features["title_similarity"] >= 0.80 else "not_merged"
                candidate["decision_reason"] = "Fuzzy evidence is insufficient for automatic identity resolution."
            self.candidates.append(candidate)
            candidate_map[frozenset((left["observation_id"], right["observation_id"]))] = candidate
        self.candidates.sort(key=lambda c: (c["left_observation_id"], c["right_observation_id"]))
        clusters = [{obs["observation_id"]} for obs in self.observations]
        obs_by_id = {obs["observation_id"]: obs for obs in self.observations}
        def find_cluster(obs_id):
            return next((idx for idx, cluster in enumerate(clusters) if obs_id in cluster), None)
        eligible = sorted((c for c in self.candidates if c["decision"] == "auto_merge_eligible"),
                          key=lambda c: (not bool(c["exact_identifier_matches"]), -c["confidence"], c["candidate_id"]))
        for candidate in eligible:
            li, ri = find_cluster(candidate["left_observation_id"]), find_cluster(candidate["right_observation_id"])
            if li is None or ri is None:
                continue
            if li == ri:
                candidate["decision"] = "auto_merged"
                candidate["decision_reason"] += " Already co-clustered by another validated edge."
                continue
            left_cluster, right_cluster = clusters[li], clusters[ri]
            blocking_reason = None
            blocking_pair = None
            for left_id, right_id in combinations(sorted(left_cluster | right_cluster), 2):
                if (left_id in left_cluster and right_id in left_cluster) or (left_id in right_cluster and right_id in right_cluster):
                    continue
                pair = candidate_map.get(frozenset((left_id, right_id)))
                if pair is None:
                    pair_features = self.pair_features(obs_by_id[left_id], obs_by_id[right_id])
                    allowed = bool((pair_features["exact_identifier_matches"] or pair_features["auto_fuzzy"]) and
                                   not pair_features["identifier_contradictions"] and not pair_features["version_ambiguity"])
                else:
                    allowed = pair["decision"] in ("auto_merge_eligible", "auto_merged")
                if not allowed:
                    blocking_reason = "Complete-link check failed: an indirect/transitive edge or a cross-cluster conflict is not independently mergeable."
                    blocking_pair = [left_id, right_id]
                    break
            if blocking_reason:
                candidate["decision"] = "review"
                candidate["decision_reason"] = blocking_reason
                self.add_review("transitive_chain_risk", candidate, blocking_reason, {"blocking_pair": blocking_pair})
                continue
            clusters[li] = left_cluster | right_cluster
            del clusters[ri]
            candidate["decision"] = "auto_merged"
            candidate["decision_reason"] += " Complete-link cluster check passed."
        for candidate in self.candidates:
            if candidate["decision"] != "review":
                continue
            if candidate["identifier_contradictions"]:
                self.add_review("identifier_conflict", candidate, candidate["decision_reason"])
                self.conflicts.append({
                    "conflict_id": "conf_" + digest(["identifier", candidate["candidate_id"]], 20),
                    "kind": "identifier_conflict", "candidate_id": candidate["candidate_id"],
                    "observation_ids": [candidate["left_observation_id"], candidate["right_observation_id"]],
                    "values": candidate["identifier_contradictions"], "resolution": "not_auto_merged",
                })
            elif candidate["version_ambiguity"]:
                self.add_review("version_ambiguity", candidate, candidate["decision_reason"])
            elif candidate["decision_reason"] and not any(q.get("candidate_id") == candidate["candidate_id"] for q in self.review_queue):
                self.add_review("identity_ambiguous", candidate, candidate["decision_reason"])
        self.identity_clusters = clusters
        self.candidate_method = {
            "blocking": blocking, "pair_count_examined": len(pairs),
            "candidate_count": len(self.candidates),
            "large_input_blocking_truncated": self.candidate_truncated,
            "auto_merge_policy": "DOI/PMID exact or high-confidence fuzzy, then complete-link validation of every cross-cluster pair.",
        }
        if self.candidate_truncated:
            self.uncertainty.append({"code": "candidate_blocking_limit", "message": "A token block over 500 observations was not exhaustively compared; fuzzy candidate recall is incomplete for that block."})
        write_json(self.output / "candidates.json", {"identity_candidates": self.candidates, "method": self.candidate_method})
        write_json(self.output / "conflicts.json", {"conflicts": self.conflicts})
        write_json(self.output / "review_queue.json", {"review_queue": self.review_queue})

    def add_review(self, kind, candidate, reason, extra=None):
        if any(q.get("candidate_id") == candidate.get("candidate_id") and q.get("kind") == kind for q in self.review_queue):
            return
        row = {
            "review_id": "rev_" + digest([kind, candidate["candidate_id"]], 20), "kind": kind,
            "candidate_id": candidate["candidate_id"],
            "observation_ids": [candidate["left_observation_id"], candidate["right_observation_id"]],
            "reason": reason, "status": "open", "required_action": "Human/source-owner adjudication; preserve both identities meanwhile.",
        }
        if extra:
            row.update(extra)
        self.review_queue.append(row)

    def merge_alternatives(self, evidence_rows, field):
        groups = {}
        for obs, evidence in evidence_rows:
            normalized = evidence.get("normalized_value")
            key = canonical(normalized)
            group = groups.setdefault(key, {"normalized_value": normalized, "raw_values": [], "origins": [],
                                            "observation_ids": [], "source_ids": []})
            group["raw_values"].append({"raw_value": evidence.get("raw_value"), "observation_id": obs["observation_id"],
                                        "origin": evidence.get("origin")})
            group["origins"].append(evidence.get("origin"))
            group["observation_ids"].append(obs["observation_id"])
            group["source_ids"].append(obs["source_id"])
        alternatives = list(groups.values())
        source_rank = {"publisher": 3, "publisher_observations": 3, "crossref": 2, "observations": 2, "europepmc": 1}
        for alt in alternatives:
            alt["observation_ids"] = sorted(set(alt["observation_ids"]))
            alt["source_ids"] = sorted(set(alt["source_ids"]))
            alt["support_count"] = len(alt["observation_ids"])
            alt["selection_sort_key"] = None
        def rank(alt):
            best_source = max((source_rank.get(next((o["adapter"] for o in self.observations if o["observation_id"] == obs_id), ""), 0)
                               for obs_id in alt["observation_ids"]), default=0)
            completeness = len(canonical(alt["normalized_value"]))
            return (-alt["support_count"], -best_source, -completeness, canonical(alt["normalized_value"]))
        alternatives.sort(key=rank)
        for alt in alternatives:
            alt.pop("selection_sort_key", None)
        return alternatives

    def load_previous_state(self):
        if self.previous_state_loaded:
            return
        self.previous_state_loaded = True
        state_path = self.work / "import_state.json"
        if not state_path.exists():
            return
        try:
            loaded = json.loads(read_text(state_path))
            if isinstance(loaded, dict):
                for key in ("records", "sources", "observation_aliases", "identifier_aliases"):
                    value = loaded.get(key, {})
                    self.previous_state[key] = value if isinstance(value, dict) else {}
        except Exception as exc:
            self.issue("unreadable_import_state", f"Prior state ignored without claiming deletions: {exc}", severity="warning")

    def choose_record_id(self, observations, all_dois, all_pmids, all_pmcids):
        identity_key = "doi:" + all_dois[0] if all_dois else "pmid:" + all_pmids[0] if all_pmids else "observation:" + observations[0]["observation_id"]
        provisional = "rec_" + digest(identity_key, 20)
        observation_aliases = self.previous_state.get("observation_aliases", {})
        identifier_aliases = self.previous_state.get("identifier_aliases", {})
        obs_matches = sorted({observation_aliases[o["observation_id"]] for o in observations
                              if isinstance(observation_aliases.get(o["observation_id"]), str)})
        identifiers = ["doi:" + value for value in all_dois] + ["pmid:" + value for value in all_pmids] + ["pmcid:" + value for value in all_pmcids]
        id_matches = sorted({identifier_aliases[key] for key in identifiers if isinstance(identifier_aliases.get(key), str)})
        if len(obs_matches) == 1:
            return obs_matches[0], "inherited_observation_alias"
        if len(obs_matches) > 1 or len(id_matches) > 1:
            self.issue("record_id_alias_conflict", "Multiple historical record aliases matched; provisional ID retained for explicit review.")
            return provisional, "alias_conflict_provisional_identifier"
        if len(id_matches) == 1:
            return id_matches[0], "inherited_identifier_alias"
        return provisional, "preferred_identifier_or_first_observation"

    def merge_records(self):
        obs_by_id = {obs["observation_id"]: obs for obs in self.observations}
        records = []
        for cluster in sorted(self.identity_clusters, key=lambda c: sorted(c)):
            observations = sorted((obs_by_id[x] for x in cluster), key=lambda o: o["observation_id"])
            all_dois = sorted(set().union(*(self.ids(o, "doi") for o in observations)))
            all_pmids = sorted(set().union(*(self.ids(o, "pmid") for o in observations)))
            all_pmcids = sorted(set().union(*(self.ids(o, "pmcid") for o in observations)))
            record_id, _record_id_basis = self.choose_record_id(observations, all_dois, all_pmids, all_pmcids)
            field_rows = defaultdict(list)
            date_rows = defaultdict(list)
            for obs in observations:
                for field, rows in obs["fields"].items():
                    field_rows[field].extend((obs, row) for row in rows)
                for semantic, rows in obs["dates"].items():
                    date_rows[semantic].extend((obs, row) for row in rows)
            fields = {}
            for field, rows in sorted(field_rows.items()):
                alternatives = self.merge_alternatives(rows, field)
                fields[field] = {
                    "selected_value": alternatives[0]["normalized_value"] if alternatives else None,
                    "selection_meaning": "Deterministic display value, not adjudicated truth; every alternative remains authoritative evidence.",
                    "alternatives": alternatives,
                }
                normalized_keys = {normalize_title(canonical(a["normalized_value"])) for a in alternatives}
                if len(alternatives) > 1:
                    kind = "formatting_variant" if len(normalized_keys) == 1 else "field_value_conflict"
                    self.conflicts.append({
                        "conflict_id": "conf_" + digest([record_id, field, sorted(normalized_keys)], 20),
                        "kind": kind, "record_id": record_id, "field": field,
                        "alternative_count": len(alternatives),
                        "observation_ids": sorted({o["observation_id"] for o, _ in rows}),
                        "resolution": "display_value_selected_all_alternatives_retained",
                    })
            dates = {}
            for semantic, rows in sorted(date_rows.items()):
                alternatives = self.merge_alternatives(rows, "date." + semantic)
                dates[semantic] = {"selected_value": alternatives[0]["normalized_value"] if alternatives else None,
                                   "alternatives": alternatives}
            citations = []
            references = []
            retractions = []
            versions = []
            for obs in observations:
                citations.extend(copy.deepcopy(obs["citation_counts"]))
                references.extend(copy.deepcopy(obs.get("reference_assertions", [])))
                retractions.extend(copy.deepcopy(obs["retraction_assertions"]))
                versions.extend(copy.deepcopy(obs["version_evidence"]))
            retraction_values = {x["status"] for x in retractions}
            if "retracted" in retraction_values:
                retraction_status = "retracted_reported"
            elif retraction_values == {"not_retracted_reported"}:
                retraction_status = "not_retracted_reported_by_all_asserting_sources"
            else:
                retraction_status = "unknown"
            if len(retraction_values) > 1:
                self.conflicts.append({"conflict_id": "conf_" + digest([record_id, "retraction"], 20),
                                       "kind": "retraction_conflict", "record_id": record_id,
                                       "assertions": retractions, "resolution": "retracted_reported_preserved_for_review"})
                self.review_queue.append({"review_id": "rev_" + digest([record_id, "retraction"], 20),
                                          "kind": "retraction_conflict", "record_id": record_id, "status": "open",
                                          "reason": "Sources disagree about retraction assertions.",
                                          "required_action": "Check source-specific updates; do not convert unknown to false."})
            record = {
                "record_id": record_id,
                "identity": {"doi": all_dois, "pmid": all_pmids,
                             "pmcid": all_pmcids,
                             "identity_basis": "Exact DOI/PMID and/or reviewed high-confidence fuzzy complete-link cluster; see candidates.json."},
                "observation_ids": [o["observation_id"] for o in observations],
                "source_ids": sorted({o["source_id"] for o in observations}),
                "source_locators": [{"source_id": o["source_id"], "source_path": o["source_path"], "sha256": o["sha256"],
                                     "record_pointer": o["record_pointer"], "query_id": o["query_id"]} for o in observations],
                "fields": fields, "dates_semantic": dates,
                "citation_counts": citations,
                "reference_assertions": references,
                "citation_aggregation": None,
                "citation_policy": "No cross-source sum, maximum, or unified citation count is calculated.",
                "retraction_status": retraction_status,
                "retraction_assertions": retractions,
                "version_evidence": versions,
                "identity_candidate_ids": sorted(c["candidate_id"] for c in self.candidates if c["left_observation_id"] in cluster or c["right_observation_id"] in cluster),
                "query_ids": sorted({o["query_id"] for o in observations}),
                "screening_scope": "Candidate observed in supplied snapshots; query association is provenance, not a fabricated relevance judgement.",
            }
            record["content_hash"] = digest(record)
            records.append(record)
        records.sort(key=lambda r: (r["identity"]["doi"] or [""], r["identity"]["pmid"] or [""], r["record_id"]))
        self.records = records
        self.source_only = [{"record_id": r["record_id"], "source_id": r["source_ids"][0],
                             "observation_ids": r["observation_ids"],
                             "reason": "Only this supplied source occurs in the merged identity cluster; this is not a global uniqueness claim."}
                            for r in records if len(r["source_ids"]) == 1]
        self.coverage = self.build_coverage()
        self.build_reference_graph()
        write_json(self.output / "records.json", {"records": records, "record_count": len(records),
                 "selection_policy": "Display selection only; alternatives and raw provenance are normative."})
        write_json(self.output / "source_only.json", {"source_only": self.source_only, "scope": "supplied snapshots only"})
        write_json(self.output / "coverage.json", self.coverage)
        write_json(self.output / "conflicts.json", {"conflicts": self.conflicts})
        write_json(self.output / "review_queue.json", {"review_queue": self.review_queue})

    def build_reference_graph(self):
        assertion_observation = {assertion["assertion_id"]: obs["observation_id"] for obs in self.observations
                                 for assertion in obs.get("reference_assertions", [])}
        identifier_index = defaultdict(lambda: defaultdict(set))
        for record in self.records:
            for kind in ("doi", "pmid", "pmcid"):
                for value in record["identity"].get(kind, []):
                    identifier_index[kind][value].add(record["record_id"])
        nodes = [{"node_id": record["record_id"], "kind": "record",
                  "record_id": record["record_id"], "content_hash": record["content_hash"],
                  "identifiers": {kind: record["identity"].get(kind, []) for kind in ("doi", "pmid", "pmcid")}}
                 for record in self.records]
        edges = []
        unresolved_nodes = []
        for record in self.records:
            for assertion in sorted(record.get("reference_assertions", []), key=lambda row: row["assertion_id"]):
                targets = assertion.get("target_identifiers", {})
                matched_records = set()
                matched_identifiers = []
                for kind in ("doi", "pmid", "pmcid"):
                    for value in targets.get(kind, []):
                        matches = sorted(identifier_index[kind].get(value, set()))
                        if matches:
                            matched_identifiers.append({"kind": kind, "value": value, "record_ids": matches})
                            matched_records.update(matches)
                unresolved_reason = None
                if len(matched_records) == 1:
                    target_id = next(iter(matched_records))
                    target_node_id = target_id
                    resolution = "resolved_by_explicit_identifier"
                else:
                    target_node_id = "unresolved_" + assertion["assertion_id"]
                    target_id = None
                    resolution = "unresolved"
                    unresolved_reason = "ambiguous_explicit_identifier" if matched_records else "no_known_record_or_no_explicit_identifier"
                    unresolved_nodes.append({
                        "node_id": target_node_id, "kind": "unresolved_reference",
                        "assertion_id": assertion["assertion_id"], "target_identifiers": targets,
                        "candidate_record_ids": sorted(matched_records), "reason": unresolved_reason,
                        "raw_value": assertion.get("raw_value"),
                    })
                edges.append({
                    "edge_id": "refedge_" + digest([record["record_id"], assertion["assertion_id"], target_node_id], 20),
                    "source_record_id": record["record_id"],
                    "source_record_content_hash": record["content_hash"],
                    "source_observation_id": assertion_observation.get(assertion["assertion_id"]),
                    "assertion_id": assertion["assertion_id"], "target_node_id": target_node_id,
                    "target_record_id": target_id, "target_identifiers": targets,
                    "matched_identifiers": matched_identifiers, "resolution": resolution,
                    "unresolved_reason": unresolved_reason, "raw_value": assertion.get("raw_value"),
                    "origin": assertion.get("origin"),
                    "citation_status": "unverified_source_assertion",
                })
        nodes.extend(unresolved_nodes)
        nodes.sort(key=lambda node: node["node_id"])
        edges.sort(key=lambda edge: edge["edge_id"])
        self.reference_graph = {
            "graph_type": "directed_source_asserted_reference_graph",
            "semantics": "Edges preserve assertions in supplied snapshots only; they do not establish real citation status. Unknown or ambiguous targets stay unresolved.",
            "record_content_hashes": {record["record_id"]: record["content_hash"] for record in self.records},
            "nodes": nodes, "edges": edges,
            "summary": {"record_nodes": len(self.records), "unresolved_nodes": len(unresolved_nodes),
                        "assertion_edges": len(edges), "resolved_edges": len(edges) - len(unresolved_nodes),
                        "unresolved_edges": len(unresolved_nodes)},
        }
        write_json(self.output / "reference_graph.json", self.reference_graph)

    def build_coverage(self):
        canonical_fields = sorted({field for obs in self.observations for field in obs["fields"]})
        per_source = {}
        for source in self.sources:
            rows = [obs for obs in self.observations if obs["source_id"] == source["source_id"]]
            fields = {}
            for field in canonical_fields:
                present = sum(bool(obs["fields"].get(field)) for obs in rows)
                fields[field] = {"present_observations": present, "missing_observations": len(rows) - present,
                                 "denominator": len(rows), "meaning": "observed field presence in this snapshot, not database-wide coverage"}
            per_source[source["source_id"]] = {"observation_count": len(rows), "adapter": source.get("adapter"),
                                               "status": source["status"], "fields": fields}
        merged_fields = {}
        for field in canonical_fields:
            present = sum(field in record["fields"] for record in self.records)
            merged_fields[field] = {"present_records": present, "missing_records": len(self.records) - present,
                                    "denominator": len(self.records)}
        return {"scope": "Supplied offline snapshots only; no live coverage, recall, global novelty, or latest-publication estimate.",
                "per_source": per_source, "merged_record_field_presence": merged_fields}

    def incremental_import(self):
        self.load_previous_state()
        previous = self.previous_state
        state_path = self.work / "import_state.json"
        old_records = previous["records"]
        current_ids = {r["record_id"] for r in self.records}
        added, changed, unchanged = [], [], []
        state_records = copy.deepcopy(old_records)
        observation_aliases = copy.deepcopy(previous.get("observation_aliases", {}))
        identifier_aliases = copy.deepcopy(previous.get("identifier_aliases", {}))
        for record in self.records:
            rid, content_hash = record["record_id"], record["content_hash"]
            old = old_records.get(rid)
            status = "added" if not old else "changed" if old.get("content_hash") != content_hash else "unchanged"
            {"added": added, "changed": changed, "unchanged": unchanged}[status].append(rid)
            state_records[rid] = {"content_hash": content_hash, "last_status": status, "record_snapshot": record}
            for observation_id in record["observation_ids"]:
                observation_aliases[observation_id] = rid
            for kind in ("doi", "pmid", "pmcid"):
                for value in record["identity"].get(kind, []):
                    identifier_aliases[kind + ":" + value] = rid
        not_observed = sorted(set(old_records) - current_ids)
        for rid in not_observed:
            state_records[rid]["last_status"] = "not_observed_in_current_input"
        old_sources = previous["sources"]
        source_states = copy.deepcopy(old_sources)
        source_changes = {"added": [], "changed": [], "unchanged": [], "not_observed_in_current_input": []}
        current_source_ids = set()
        for source in self.sources:
            sid = source["source_id"]
            current_source_ids.add(sid)
            content_hash = source.get("sha256") or digest({"path": source["source_path"], "errors": source["errors"]})
            old = old_sources.get(sid)
            status = "added" if not old else "changed" if old.get("content_hash") != content_hash else "unchanged"
            source_changes[status].append(sid)
            source_states[sid] = {"content_hash": content_hash, "source_path": source["source_path"], "last_status": status}
        missing_sources = sorted(set(old_sources) - current_source_ids)
        source_changes["not_observed_in_current_input"] = missing_sources
        for sid in missing_sources:
            source_states[sid]["last_status"] = "not_observed_in_current_input"
        self.import_state = {
            "schema_version": 2,
            "method": "SHA-256 over canonical merged record content; raw source SHA-256 for source state. Observation and identifier aliases keep record IDs stable when preferred identifiers change.",
            "records": state_records, "sources": source_states,
            "observation_aliases": observation_aliases, "identifier_aliases": identifier_aliases,
            "last_run": {"records": {"added": sorted(added), "changed": sorted(changed), "unchanged": sorted(unchanged),
                                     "not_observed_in_current_input": not_observed},
                         "sources": {key: sorted(value) for key, value in source_changes.items()},
                         "deletion_policy": "Absence is reported as not_observed_in_current_input; no deletion is inferred or fabricated."},
        }
        self.change_log = {"records": self.import_state["last_run"]["records"], "sources": self.import_state["last_run"]["sources"],
                           "deleted": [], "deletion_policy": self.import_state["last_run"]["deletion_policy"]}
        write_json(state_path, self.import_state)
        write_json(self.output / "import_state.json", self.import_state)

    def resolve_mapping(self, expression, context, field):
        try:
            if isinstance(expression, str):
                value = context
                for part in expression.split("."):
                    if not isinstance(value, dict) or part not in value:
                        raise KeyError(part)
                    value = value[part]
                return copy.deepcopy(value)
            if not isinstance(expression, dict):
                raise ValueError("mapping must be a dotted output path string or object")
            if expression.get("unresolved"):
                raise ValueError(str(expression["unresolved"]))
            if "literal" in expression:
                return copy.deepcopy(expression["literal"])
            base = expression.get("from")
            if not isinstance(base, str):
                raise ValueError("mapping object requires from, literal, or unresolved")
            value = self.resolve_mapping(base, context, field)
            if "field" in expression:
                key = expression["field"]
                if isinstance(value, list):
                    if any(not isinstance(item, dict) for item in value):
                        raise ValueError("field selector requires every list item to be an object")
                    value = [item[key] for item in value]
                elif isinstance(value, dict):
                    value = value[key]
                else:
                    raise ValueError("field selector requires object or list of objects")
            if isinstance(expression.get("select"), list):
                keys = expression["select"]
                if isinstance(value, dict) and "records" in value:
                    value = value["records"]
                if not isinstance(value, list):
                    raise ValueError("select requires a list")
                if any(not isinstance(item, dict) for item in value):
                    raise ValueError("select requires every list item to be an object")
                if any(not isinstance(key, str) for key in keys):
                    raise ValueError("select keys must be strings")
                value = [{key: item[key] for key in keys} for item in value]
            if expression.get("count"):
                if isinstance(value, dict) and "records" in value:
                    value = value["records"]
                value = len(value)
            if "limit" in expression:
                if not isinstance(value, list) or not isinstance(expression["limit"], int) or expression["limit"] < 0:
                    raise ValueError("limit requires a list and a nonnegative integer")
                value = value[:expression["limit"]]
            return value
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            return self.unresolved(field, f"Contract map {canonical(expression)} failed: {exc}")

    def finalize_contract(self):
        context = {
            "candidates": self.candidates, "identity_candidates": self.candidates, "records": self.records,
            "sources": self.sources, "coverage": self.coverage, "source_only": self.source_only,
            "conflicts": self.conflicts, "review_queue": self.review_queue, "query_ledger": self.query_ledger,
            "evidence_observations": self.observations, "reference_graph": self.reference_graph,
            "import_state": self.import_state,
            "change_log": self.change_log, "uncertainty": self.uncertainty + self.issues,
            "record_count": len(self.records), "observation_count": len(self.observations),
            "reference_count": len(self.reference_graph.get("edges", [])),
            "artifacts": self.artifact_map(), "report": "report.md",
            "case_id": self.case_id,
        }
        result = self.base_result("final")
        unresolved = []
        for field in self.contract_fields:
            if field in CORE_FIELDS or field == "output_contract":
                continue
            if field not in self.contract_map:
                if field in context:
                    result[field] = copy.deepcopy(context[field])
                else:
                    result[field] = self.unresolved(field, "No built-in value or agent contract-map entry; not guessed.")
                    unresolved.append(field)
            else:
                result[field] = self.resolve_mapping(self.contract_map[field], context, field)
                if isinstance(result[field], dict) and result[field].get("status") == "unresolved":
                    unresolved.append(field)
        result["output_contract"] = {"required_fields": self.contract_fields, "unresolved_fields": sorted(unresolved),
                                     "contract_map": self.contract_map_path,
                                     "resolution_rule": "Core fields are reserved; known outputs use built-ins; unknown fields require explicit map or remain unresolved."}
        blocking_issues = [issue for issue in self.issues if issue.get("severity") != "warning"]
        self.partial_reasons = []
        if blocking_issues:
            self.partial_reasons.append("One or more inputs/contracts could not be fully read or recognized.")
        if unresolved:
            self.partial_reasons.append("One or more output_contract fields are unresolved.")
        if self.review_queue:
            self.partial_reasons.append("Identity/version/retraction review queue is open; ambiguous records were not force-merged.")
        if self.candidate_truncated:
            self.partial_reasons.append("Large-input fuzzy candidate blocking was truncated for at least one dense block.")
        result["status"] = "partial" if self.partial_reasons else "complete"
        result["partial_reasons"] = self.partial_reasons
        result["uncertainty"] = self.uncertainty + self.issues + ([{"code": "open_review_queue", "open_items": len(self.review_queue)}] if self.review_queue else [])
        result["change_log"] = self.change_log
        result["summary"] = {"observation_count": len(self.observations), "record_count": len(self.records),
                             "candidate_pair_count": len(self.candidates), "conflict_count": len(self.conflicts),
                             "open_review_count": len(self.review_queue), "source_only_count": len(self.source_only),
                              "reference_assertion_count": len(self.reference_graph.get("edges", [])),
                              "unresolved_reference_count": self.reference_graph.get("summary", {}).get("unresolved_edges", 0)}
        self.result = result

    def report_text(self):
        status = self.result.get("status", "partial")
        lines = [
            "# 多源文献身份与字段证据审计报告", "",
            f"- case_id：`{self.case_id}`", f"- 状态：**{status}**",
            f"- 输入观察：{len(self.observations)}；合并记录：{len(self.records)}；身份候选对：{len(self.candidates)}",
            f"- 有向 reference assertions：{len(self.reference_graph.get('edges', []))}；unresolved targets：{self.reference_graph.get('summary', {}).get('unresolved_edges', 0)}（见 `reference_graph.json`；不代表已验证真实引用）。",
            "- 范围：仅处理组织方提供的离线快照；未发送实时请求，不声明数据库实时覆盖、召回率、全球新颖性或最新发表。",
            "- 来源真实性：SHA-256 固定本地原始字节，adapter 解析验证结构；上游服务器身份仍为组织方声明，未被伪装成密码学认证。",
            "- 字段 `selected_value` 只是稳定展示值，不是已裁决事实；规范证据为 alternatives、raw_values 和 origins。", "",
            "## 来源与查询台账", "",
            "| source_id | adapter | 状态 | observations | sha256 | source_path |", "|---|---|---:|---:|---|---|",
        ]
        for source in self.sources:
            lines.append(f"| {source['source_id']} | {source.get('adapter')} | {source['status']} | {source['observation_count']} | `{source.get('sha256')}` | `{source['source_path']}` |")
        lines += ["", "## 合并记录", ""]
        if not self.records:
            lines.append("没有可识别的文献观察；请查看 unknown/malformed source 问题，空结果不等于数据库无结果。")
        for record in self.records:
            title = record["fields"].get("title", {}).get("selected_value") or "[title unknown]"
            lines += [f"### {record['record_id']} — {title}", "",
                      f"- DOI：{record['identity']['doi'] or 'unknown'}；PMID：{record['identity']['pmid'] or 'unknown'}",
                      f"- 来源：{', '.join(record['source_ids'])}",
                      f"- observations：{', '.join(record['observation_ids'])}",
                      f"- citation counts：{len(record['citation_counts'])} 条按来源保留的观察；不跨源求和或取最大。",
                      f"- retraction_status：`{record['retraction_status']}`（unknown 不是 false）。",
                      f"- content_hash：`{record['content_hash']}`", ""]
        lines += ["## 冲突与 review queue", ""]
        if not self.conflicts and not self.review_queue:
            lines.append("无记录的冲突或开放身份复核项。")
        for conflict in self.conflicts:
            lines.append(f"- `{conflict['conflict_id']}`：{conflict['kind']}；处理：{conflict.get('resolution')}。")
        for review in self.review_queue:
            lines.append(f"- `{review['review_id']}`：{review['kind']}；{review['reason']}；状态：{review['status']}。")
        lines += ["", "## 失败与不确定性", ""]
        all_uncertainty = self.uncertainty + self.issues
        if not all_uncertainty:
            lines.append("没有解析或契约错误；仍受输入快照范围限制。")
        for item in all_uncertainty:
            lines.append(f"- `{item.get('code', 'uncertainty')}`：{item.get('message', canonical(item))}")
        lines += ["", "## 增量导入", "", "```json", json.dumps(self.change_log, ensure_ascii=False, indent=2, sort_keys=True), "```", "",
                  "缺失的历史记录仅标为 `not_observed_in_current_input`，不推断删除。", "",
                  "## 复核入口", "",
                  "1. 在 `records.json` 选择 record_id，沿 observation_ids 找到 `evidence_observations.jsonl`。",
                  "2. 用 source_path、sha256、record_pointer 和字段 field_pointer 核对原始快照。",
                  "3. 在 `query_ledger.json` 核对 query/request context；在 `candidates.json` 核对身份决策。",
                  "4. 对 `review_queue.json` 的开放项人工裁决；工具不会把版本疑义或矛盾标识符强行合并。",
                   "5. 在 `reference_graph.json` 沿有向 assertion edge 核对 target identifier、record content hash 或 unresolved 原因；这些边不证明真实引用状态。", ""]
        return "\n".join(lines)

    def run(self):
        try:
            self.work.mkdir(parents=True, exist_ok=True)
            self.output.mkdir(parents=True, exist_ok=True)
            self.load_case_and_contract()
            # Fail-safe contract exists before any adapter or merge work.
            self.checkpoint("initialized_partial")
        except (OSError, ContractWriteError) as exc:
            raise ContractWriteError(f"Unable to write initial partial result contract: {exc}") from exc
        self.discover_sources()
        self.load_previous_state()
        self.ingest()
        self.checkpoint("ingested_partial")
        self.identity_resolution()
        self.merge_records()
        self.checkpoint("merged_partial")
        self.incremental_import()
        self.finalize_contract()
        atomic_text(self.output / "report.md", self.report_text())
        write_json(self.output / "result.json", self.result)
        return 2 if self.result["status"] == "partial" else 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Audit offline Crossref/EuropePMC/publisher snapshots into an identity and field evidence graph.")
    parser.add_argument("--input", default="/input", help="Input directory or case.json (default: /input)")
    parser.add_argument("--work", default="/app/work", help="Persistent work directory (default: /app/work)")
    parser.add_argument("--output", default="/app/output", help="Result directory (default: /app/output)")
    parser.add_argument("--source", action="append", help="Additional snapshot path, optionally ADAPTER::PATH; repeatable")
    parser.add_argument("--contract-map", help="JSON map for original output_contract fields")
    parser.add_argument("--case-id", help="Override case_id without changing input data")
    parser.add_argument("--version", action="version", version=VERSION)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    auditor = Auditor(args)
    try:
        code = auditor.run()
    except ContractWriteError as exc:
        print(f"CONTRACT_WRITE_FAILURE: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        # A last-resort honest partial is preferable to a traceback-only failure.
        try:
            auditor.issue("internal_failure", f"{type(exc).__name__}: {exc}")
            auditor.uncertainty.append({"code": "internal_failure", "message": "Processing stopped; outputs are incomplete."})
            auditor.change_log = auditor.change_log or {"status": "not_computed"}
            auditor.checkpoint("failed_partial")
        except Exception as write_exc:
            print(f"CONTRACT_WRITE_FAILURE after {type(exc).__name__}: {exc}; {write_exc}", file=sys.stderr)
            return 3
        print(f"HONEST_PARTIAL after {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"case_id": auditor.case_id, "status": auditor.result.get("status"),
                      "records": len(auditor.records), "observations": len(auditor.observations),
                      "review_queue": len(auditor.review_queue), "exit_code": code}, ensure_ascii=False, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
