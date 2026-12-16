#!/usr/bin/env python3
"""Offline, standard-library evidence explorer renderer and QC gate.

Direction B only: render supplied evidence and audit its provenance.  This program
never searches remote services, establishes paper identity, or deduplicates.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "evidence-render-v1"
DECISIONS = {"include", "exclude", "pending"}
PRIMARY_OUTPUTS = (
    "evidence_explorer.html",
    "evidence_explorer.md",
    "evidence_cards.json",
    "coverage.svg",
    "review_queue.json",
    "process_ledger.json",
)
RESERVED_RESULT_KEYS = {"case_id", "status", "sources", "uncertainty", "change_log", "output_contract"}
RECORD_EXTENSION_KEYS = (
    "references", "reference_assertions", "citation_edges", "ranking", "score", "conflicts",
    "screening_history", "import_status", "import_state", "iterations", "iteration", "change_records",
    "quality", "quality_state", "quality_states",
)
PROCESS_LEDGER_KEYS = {
    "reference_graph": ("reference_graph",),
    "query_ledger": ("query_ledger", "queryLedger", "query_ledger_state", "query_ledger_states"),
    "iterations": ("iteration", "iterations", "iteration_state", "iteration_states", "incremental", "incremental_state", "incremental_states"),
    "quality_states": ("quality", "quality_state", "quality_states"),
    "import_states": ("import_status", "import_state", "import_states"),
}


class ContractFailure(Exception):
    """The input/output contract cannot be executed safely."""


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractFailure(f"Cannot read UTF-8 JSON {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise ContractFailure(f"Cannot hash {path}: {exc}") from exc
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def scalar_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return str(value).strip()
    return ""


def first_text(record: Dict[str, Any], names: Sequence[str]) -> str:
    for name in names:
        value = record.get(name)
        if isinstance(value, list):
            for item in value:
                text = scalar_text(item)
                if text:
                    return text
        else:
            text = scalar_text(value)
            if text:
                return text
    return ""


def normalize_decision(value: Any) -> str:
    text = scalar_text(value).lower().replace("_", "-")
    aliases = {
        "included": "include", "accept": "include", "accepted": "include", "yes": "include",
        "excluded": "exclude", "reject": "exclude", "rejected": "exclude", "no": "exclude",
        "undecided": "pending", "uncertain": "pending", "review": "pending", "todo": "pending",
        "": "pending",
    }
    return aliases.get(text, text if text in DECISIONS else "pending")


def normalize_id(value: Any) -> str:
    return scalar_text(value)


def source_id_from(value: Any) -> str:
    if isinstance(value, dict):
        return first_text(value, ("source_id", "id", "database", "name"))
    return scalar_text(value)


def query_id_from(value: Any) -> str:
    if isinstance(value, dict):
        return first_text(value, ("query_id", "id"))
    return scalar_text(value)


def authors_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        text = scalar_text(value)
        return [text] if text else []
    result: List[str] = []
    for author in value:
        if isinstance(author, dict):
            name = first_text(author, ("name", "fullName", "full_name", "display_name"))
            if not name:
                family = first_text(author, ("family", "lastName", "last_name"))
                given = first_text(author, ("given", "firstName", "first_name"))
                name = " ".join(part for part in (given, family) if part)
        else:
            name = scalar_text(author)
        if name:
            result.append(name)
    return result


def json_pointer(document: Any, pointer: str) -> Any:
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise KeyError("JSON Pointer must be empty or start with '/'")
    current = document
    for raw_part in pointer[1:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if part not in current:
                raise KeyError(part)
            current = current[part]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", part):
                raise KeyError(part)
            index = int(part)
            if index >= len(current):
                raise KeyError(part)
            current = current[index]
        else:
            raise KeyError(part)
    return current


def split_locator(locator: Any, default_file: str = "") -> Tuple[str, Optional[str]]:
    """Return (relative JSON filename, JSON Pointer), without resolving it."""
    if locator is None:
        return "", None
    if isinstance(locator, dict):
        filename = first_text(locator, ("file", "path", "snapshot", "json_file")) or default_file
        pointer_key = next((key for key in ("json_pointer", "pointer", "raw_pointer", "locator") if key in locator), None)
        if pointer_key is None or not isinstance(locator.get(pointer_key), str):
            return filename, None
        return filename, locator[pointer_key]
    text = scalar_text(locator)
    if not text:
        return "", ""
    if "#" in text:
        filename, pointer = text.split("#", 1)
        return filename or default_file, pointer
    if text.startswith("/"):
        return default_file, text
    return text, ""


def contract_fields(contract: Any) -> Tuple[List[Tuple[str, Any]], Dict[str, Any]]:
    """Extract ordered field specifications and an optional inline contract map."""
    inline_map: Dict[str, Any] = {}
    body = contract
    if isinstance(body, dict) and "fields" in body:
        inline_map = body.get("contract_map") or body.get("field_map") or {}
        body = body.get("fields")
    elif isinstance(body, dict) and isinstance(body.get("properties"), dict):
        inline_map = body.get("contract_map") or body.get("field_map") or {}
        body = body.get("properties")
    elif isinstance(body, dict):
        inline_map = body.get("contract_map") or body.get("field_map") or {}
        body = {key: value for key, value in body.items() if key not in {"contract_map", "field_map"}}

    fields: List[Tuple[str, Any]] = []
    if isinstance(body, dict):
        for key, spec in body.items():
            if scalar_text(key):
                fields.append((str(key), spec))
    elif isinstance(body, list):
        for index, item in enumerate(body):
            if isinstance(item, str) and item.strip():
                fields.append((item.strip(), {}))
            elif isinstance(item, dict):
                name = first_text(item, ("name", "field", "key", "id"))
                if not name:
                    raise ContractFailure(f"output_contract item {index} must declare a non-empty name/field/key/id")
                fields.append((name, item))
            else:
                raise ContractFailure(f"output_contract item {index} must be a field name string or an object")
    if not fields or len({name for name, _ in fields}) != len(fields):
        raise ContractFailure("output_contract must declare a non-empty, duplicate-free fields object or list")
    if not isinstance(inline_map, dict):
        raise ContractFailure("contract_map must be an object")
    return fields, inline_map


def unknown_resolution(reason: str) -> Dict[str, Any]:
    return {"status": "unknown", "value": None, "reason": reason, "mapping": None}


def initial_result(case_id: str, fields: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
    resolutions = {name: unknown_resolution("Run initialized; field is not yet resolved.") for name, _ in fields}
    result: Dict[str, Any] = {
        "case_id": case_id or "unknown",
        "status": "partial",
        "contract_status": "initialized",
        "sources": [],
        "uncertainty": ["Partial result written before adaptation and rendering; unresolved fields are explicit."],
        "change_log": [{"sequence": 1, "event": "partial_result_initialized", "detail": "No completion claim yet."}],
        "output_contract": resolutions,
    }
    for name, _ in fields:
        if name not in RESERVED_RESULT_KEYS:
            result[name] = {"status": "unknown", "value": None, "reason": "Not yet resolved."}
    return result


class InputRepository:
    """Discover and minimally adapt local JSON without using the network."""

    def __init__(self, input_path: Path, max_files: int, max_bytes: int):
        self.input_path = input_path.resolve()
        self.case_path = self.input_path / "case.json" if self.input_path.is_dir() else self.input_path
        self.root = self.case_path.parent
        self.max_files = max_files
        self.max_bytes = max_bytes
        self.docs: Dict[str, Any] = {}  # Unmodified disk JSON; private adapter state never enters it.
        self.paths: Dict[str, Path] = {}
        self.case: Dict[str, Any] = {}
        self.merged_files: List[str] = []
        self.candidate_files: List[str] = []
        self.raw_kinds: Dict[str, str] = {}
        self.adapter: Dict[str, Dict[str, Any]] = {}
        self.sources: Dict[str, Dict[str, Any]] = {}
        self.queries: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.registration_issues: List[Dict[str, Any]] = []
        self.selection_issues: List[Dict[str, Any]] = []
        self.active_materials: List[str] = []
        self.requested_materials: List[str] = []
        self.material_selection: Dict[str, Any] = {}
        self.warnings: List[str] = []

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def safe_path(self, filename: str) -> Path:
        if not filename:
            raise ContractFailure("A raw locator has no snapshot filename")
        candidate = Path(filename)
        resolved = (candidate.resolve() if candidate.is_absolute() else (self.root / candidate).resolve())
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise ContractFailure(f"Raw locator escapes input directory: {filename}") from exc
        return resolved

    def load(self) -> None:
        if not self.case_path.is_file():
            raise ContractFailure(f"Missing case input: {self.case_path}")
        paths = sorted(path for path in self.root.rglob("*.json") if path.is_file() and not path.is_symlink())
        if len(paths) > self.max_files:
            raise ContractFailure(f"Input JSON budget exceeded: {len(paths)} > {self.max_files}")
        total = sum(path.stat().st_size for path in paths)
        if total > self.max_bytes:
            raise ContractFailure(f"Input byte budget exceeded: {total} > {self.max_bytes}")
        for path in paths:
            rel = self.relative(path)
            self.paths[rel] = path
            self.docs[rel] = load_json(path)
        if not isinstance(self.docs.get(self.relative(self.case_path)), dict):
            raise ContractFailure("case.json must contain a JSON object")
        self.case = self.docs[self.relative(self.case_path)]
        self.classify()
        self.register_metadata()

    @staticmethod
    def negative_merged_name(filename: str) -> bool:
        return bool(re.search(r"(?:^|[^a-z])(?:unmerged|not[-_ ]merged)(?:[^a-z]|$)", filename.lower()))

    def classify(self) -> None:
        for rel, doc in self.docs.items():
            if not isinstance(doc, dict):
                continue
            fmt = scalar_text(doc.get("format")).lower()
            filename = Path(rel).name.lower()
            tokens = set(re.split(r"[^a-z0-9]+", filename))
            negative_name = self.negative_merged_name(filename)
            # Explicit format/schema outranks filenames. Negated names can never become merged.
            if fmt and (fmt.startswith("evidence-candidates") or "unmerged" in fmt or "not-merged" in fmt):
                self.candidate_files.append(rel)
            elif negative_name and isinstance(doc.get("records"), list) and (not fmt or fmt.startswith("evidence-merged")):
                self.candidate_files.append(rel)
            elif fmt.startswith("evidence-merged"):
                self.merged_files.append(rel)
            elif isinstance(doc.get("candidates"), list):
                self.candidate_files.append(rel)
            elif isinstance(doc.get("identities"), list) and not negative_name:
                self.merged_files.append(rel)
            elif isinstance(doc.get("records"), list) and not fmt and not negative_name and "merged" in tokens:
                self.merged_files.append(rel)
            elif isinstance(doc.get("records"), list) and not fmt and (
                negative_name or "candidate" in tokens or "candidates" in tokens
            ):
                self.candidate_files.append(rel)
            kind = self.detect_raw_kind(doc, rel)
            if kind:
                self.raw_kinds[rel] = kind

    @staticmethod
    def detect_raw_kind(doc: Dict[str, Any], rel: str) -> str:
        response = doc.get("response") if isinstance(doc.get("response"), dict) else doc
        if isinstance(response, dict) and isinstance(response.get("message"), dict) and isinstance(response["message"].get("items"), list):
            return "crossref"
        if isinstance(response, dict) and isinstance(response.get("resultList"), dict) and isinstance(response["resultList"].get("result"), list):
            return "europepmc"
        fmt = scalar_text(doc.get("format")).lower()
        if fmt.startswith("evidence-publisher") or (
            "publisher" in Path(rel).name.lower() and any(isinstance(response.get(key), list) for key in ("records", "articles", "items"))
        ):
            return "publisher"
        return ""

    def add_source(self, source_id: str, name: str = "", origin: str = "", snapshot: str = "",
                   raw_origin: str = "") -> None:
        if not source_id:
            return
        entry = self.sources.setdefault(source_id, {
            "source_id": source_id, "name": name or source_id, "origins": [],
            "snapshots": [], "raw_adapter_origins": [],
        })
        if name and entry.get("name") == source_id:
            entry["name"] = name
        if origin and origin not in entry["origins"]:
            entry["origins"].append(origin)
        if snapshot and snapshot not in entry["snapshots"]:
            entry["snapshots"].append(snapshot)
        if raw_origin and raw_origin not in entry["raw_adapter_origins"]:
            entry["raw_adapter_origins"].append(raw_origin)
        # Backward-compatible singular value is informative, not authoritative.
        associated = entry["snapshots"] + entry["raw_adapter_origins"]
        if associated and not entry.get("snapshot"):
            entry["snapshot"] = associated[0]

    def add_query(self, query_id: str, source_id: str = "", text: str = "", origin: str = "") -> None:
        if not query_id:
            return
        key = (source_id, query_id)
        entry = self.queries.setdefault(key, {"query_id": query_id, "source_id": source_id, "text": text, "origins": []})
        if text and entry.get("text") and entry["text"] != text:
            self.registration_issues.append(issue(
                "query_registration_conflict", "error", None,
                f"Query {query_id!r} for source {source_id!r} has conflicting registered text.",
                source_id=source_id, query_id=query_id,
            ))
        elif text and not entry.get("text"):
            entry["text"] = text
        if origin and origin not in entry["origins"]:
            entry["origins"].append(origin)

    @staticmethod
    def raw_metadata(doc: Dict[str, Any], response: Dict[str, Any]) -> Dict[str, Any]:
        """Read explicit raw metadata without mutating the on-disk document."""
        result: Dict[str, Any] = {}
        for container in (doc.get("metadata"), response.get("metadata"), response, doc):
            if isinstance(container, dict):
                for key in ("source_id", "database", "source_name", "name", "snapshot", "file",
                            "query_id", "query", "search_query", "query_text"):
                    if key in container:
                        result[key] = container[key]
        return result

    def register_metadata(self) -> None:
        for rel, doc in self.docs.items():
            if not isinstance(doc, dict):
                continue
            sources = doc.get("sources")
            if isinstance(sources, dict):
                sources = [dict(value, source_id=key) if isinstance(value, dict) else {"source_id": key, "name": scalar_text(value)}
                           for key, value in sources.items()]
            if isinstance(sources, list):
                for item in sources:
                    sid = source_id_from(item)
                    name = first_text(item, ("name", "database", "label")) if isinstance(item, dict) else sid
                    snapshot = first_text(item, ("snapshot", "file", "path")) if isinstance(item, dict) else ""
                    self.add_source(sid, name, rel, snapshot)
            queries = doc.get("queries")
            if isinstance(queries, dict):
                queries = [dict(value, query_id=key) if isinstance(value, dict) else {"query_id": key, "text": scalar_text(value)}
                           for key, value in queries.items()]
            if isinstance(queries, list):
                for item in queries:
                    qid = query_id_from(item)
                    sid = source_id_from(item.get("source")) if isinstance(item, dict) else ""
                    if isinstance(item, dict):
                        sid = first_text(item, ("source_id", "database")) or sid
                        text = first_text(item, ("text", "query", "search_query", "expression"))
                    else:
                        text = ""
                    self.add_query(qid, sid, text, rel)
            kind = self.raw_kinds.get(rel)
            if kind:
                response = doc.get("response") if isinstance(doc.get("response"), dict) else doc
                metadata = self.raw_metadata(doc, response)
                default_sid = first_text(metadata, ("source_id", "database")) or (
                    "europepmc" if kind == "europepmc" else kind)
                default_name = first_text(metadata, ("source_name", "name")) or default_sid
                snapshot = first_text(metadata, ("snapshot", "file")) or rel
                self.add_source(default_sid, default_name, rel, snapshot, raw_origin=rel)
                qid = first_text(metadata, ("query_id",))
                qtext = first_text(metadata, ("query", "search_query", "query_text"))
                # No global-unique-query guessing: source/query association must be explicit.
                self.add_query(qid, default_sid, qtext, rel)
                self.adapter[rel] = {"source_id": default_sid, "query_id": qid, "response": response}

    def configure_materials(self, cli_materials: Optional[Sequence[str]] = None) -> None:
        requested: List[str] = []
        case_value = self.case.get("active_materials", [])
        if isinstance(case_value, str):
            requested.append(case_value)
        elif isinstance(case_value, list):
            requested.extend(scalar_text(item) for item in case_value if scalar_text(item))
        elif case_value:
            raise ContractFailure("case.active_materials must be a filename string or an array of filenames")
        if cli_materials:
            # Explicit CLI selection replaces, rather than extends, the case selection.
            requested = [scalar_text(item) for item in cli_materials if scalar_text(item)]
        resolved: List[str] = []
        for filename in requested:
            rel = self.relative(self.safe_path(filename))
            if rel not in self.docs:
                raise ContractFailure(f"Active material is not a loaded input JSON: {filename}")
            if rel not in resolved:
                resolved.append(rel)
        self.requested_materials = resolved

    def selected_records(self) -> Tuple[List[Dict[str, Any]], str]:
        records: List[Dict[str, Any]] = []
        merged_files = [rel for rel in self.merged_files if not self.requested_materials or rel in self.requested_materials]
        candidate_files = [rel for rel in self.candidate_files if not self.requested_materials or rel in self.requested_materials]
        raw_files = [rel for rel in self.raw_kinds if not self.requested_materials or rel in self.requested_materials]
        if self.requested_materials:
            self.material_selection = {"status": "explicit", "requested": self.requested_materials,
                                       "policy": "Only explicitly selected materials contribute cards; other snapshots remain available for QC."}
        if merged_files:
            if len(merged_files) > 1 and not self.requested_materials:
                self.selection_issues.append(issue(
                    "ambiguous_active_materials", "error", None,
                    "Multiple merged state files exist and no active_materials/CLI selection was supplied; no active state was invented.",
                    candidates=merged_files,
                ))
                self.material_selection = {"status": "ambiguous_unselected", "candidates": merged_files}
                self.active_materials = []
                return [], "ambiguous_unselected"
            mode = "merged"
            self.active_materials = merged_files
            for rel in merged_files:
                doc = self.docs[rel]
                entries = doc.get("identities") if isinstance(doc.get("identities"), list) else doc.get("records", [])
                key = "identities" if isinstance(doc.get("identities"), list) else "records"
                for index, item in enumerate(entries):
                    if isinstance(item, dict):
                        records.append(self.canonical_record(item, rel, f"/{key}/{index}", True))
            return records, mode
        if candidate_files:
            if len(candidate_files) > 1 and not self.requested_materials:
                self.selection_issues.append(issue(
                    "ambiguous_active_materials", "error", None,
                    "Multiple candidate state files exist and no active_materials/CLI selection was supplied; no active state was invented.",
                    candidates=candidate_files,
                ))
                self.material_selection = {"status": "ambiguous_unselected", "candidates": candidate_files}
                self.active_materials = []
                return [], "ambiguous_unselected"
            mode = "candidates_unmerged"
            self.active_materials = candidate_files
            for rel in candidate_files:
                doc = self.docs[rel]
                entries = doc.get("candidates") if isinstance(doc.get("candidates"), list) else doc.get("records", [])
                key = "candidates" if isinstance(doc.get("candidates"), list) else "records"
                for index, item in enumerate(entries):
                    if isinstance(item, dict):
                        records.append(self.canonical_record(item, rel, f"/{key}/{index}", False))
            return records, mode
        mode = "raw_unmerged"
        self.active_materials = raw_files
        for rel in raw_files:
            records.extend(self.raw_records(rel, self.raw_kinds[rel]))
        if self.requested_materials and not self.active_materials:
            self.selection_issues.append(issue("active_material_has_no_records", "error", None,
                                               "The explicit material selection contains no supported card records."))
        return records, mode

    @staticmethod
    def canonical_record(item: Dict[str, Any], rel: str, pointer: str, merged: bool) -> Dict[str, Any]:
        record = dict(item)
        record["_input_file"] = rel
        record["_input_pointer"] = pointer
        record["_merged"] = merged
        return record

    def raw_records(self, rel: str, kind: str) -> List[Dict[str, Any]]:
        doc = self.docs[rel]
        adapter = self.adapter.get(rel, {})
        response = adapter.get("response", doc)
        sid = adapter.get("source_id", kind)
        qid = adapter.get("query_id", "")
        prefix = "/response" if isinstance(doc.get("response"), dict) else ""
        items: List[Any]
        item_pointer: str
        if kind == "crossref":
            items = response["message"]["items"]
            item_pointer = prefix + "/message/items"
        elif kind == "europepmc":
            items = response["resultList"]["result"]
            item_pointer = prefix + "/resultList/result"
        else:
            key = next((key for key in ("records", "articles", "items") if isinstance(response.get(key), list)), "records")
            items = response.get(key, [])
            item_pointer = prefix + "/" + key
        result = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            if kind == "crossref":
                title = first_text(item, ("title", "container-title"))
                year = ""
                issued = item.get("issued")
                if isinstance(issued, dict) and isinstance(issued.get("date-parts"), list):
                    parts = issued["date-parts"]
                    if parts and isinstance(parts[0], list) and parts[0]:
                        year = scalar_text(parts[0][0])
                normalized = {
                    "title": title,
                    "authors": authors_list(item.get("author")),
                    "year": year,
                    "venue": first_text(item, ("container-title", "publisher")),
                    "doi": first_text(item, ("DOI", "doi")),
                    "url": first_text(item, ("URL", "url")),
                    "type": first_text(item, ("type",)),
                }
            elif kind == "europepmc":
                normalized = {
                    "title": first_text(item, ("title",)),
                    "authors": authors_list(item.get("authorList", {}).get("author") if isinstance(item.get("authorList"), dict) else item.get("author")),
                    "year": first_text(item, ("pubYear", "firstPublicationDate", "journalInfo.year")),
                    "venue": first_text(item, ("journalTitle", "bookOrReportDetails.publisher")),
                    "doi": first_text(item, ("doi", "DOI")),
                    "pmid": first_text(item, ("pmid", "id")),
                    "pmcid": first_text(item, ("pmcid",)),
                    "type": first_text(item, ("pubType",)),
                }
            else:
                normalized = dict(item)
            normalized.update({
                "_input_file": rel,
                "_input_pointer": f"{item_pointer}/{index}",
                "_merged": False,
                "provenance": [{"source_id": sid, "query_id": qid,
                                "raw_locator": {"file": rel, "json_pointer": f"{item_pointer}/{index}"}}],
            })
            result.append(normalized)
        return result

    def input_hashes(self, extra: Optional[Path] = None, extra_label: str = "") -> Dict[str, Dict[str, Any]]:
        result = {rel: {"sha256": sha256_file(path), "bytes": path.stat().st_size} for rel, path in sorted(self.paths.items())}
        task = self.root / "task.md"
        if task.is_file():
            result["task.md"] = {"sha256": sha256_file(task), "bytes": task.stat().st_size}
        if extra and extra.is_file():
            path = extra.resolve()
            try:
                key = self.relative(path)
            except ValueError:
                key = extra_label or f"external/{path.name}"
            result[key] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
        return result

    def source_file_associations(self, source_id: str) -> List[str]:
        entry = self.sources.get(source_id, {})
        result: List[str] = []
        for filename in entry.get("snapshots", []) + entry.get("raw_adapter_origins", []):
            try:
                rel = self.relative(self.safe_path(filename))
            except ContractFailure:
                # A registered snapshot escape is handled when its locator is checked.
                continue
            if rel not in result:
                result.append(rel)
        return result


def normalize_provenance(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = record.get("provenance", record.get("source_refs"))
    entries: List[Any]
    if isinstance(raw, list):
        entries = raw
    elif isinstance(raw, (dict, str)):
        entries = [raw]
    else:
        entries = []
    if not entries and isinstance(record.get("sources"), list):
        entries = record["sources"]
    if not entries and any(key in record for key in ("source", "source_id", "database", "query_id", "raw_locator", "locator")):
        entries = [{}]
    result = []
    for entry in entries:
        if isinstance(entry, str):
            entry = {"source_id": entry}
        if not isinstance(entry, dict):
            entry = {}
        sid = first_text(entry, ("source_id", "database")) or source_id_from(entry.get("source"))
        sid = sid or first_text(record, ("source_id", "database")) or source_id_from(record.get("source"))
        qid = first_text(entry, ("query_id",)) or query_id_from(entry.get("query"))
        qid = qid or first_text(record, ("query_id",)) or query_id_from(record.get("query"))
        locator = entry.get("raw_locator", entry.get("locator", entry.get("json_pointer")))
        if locator is None:
            locator = record.get("raw_locator", record.get("locator"))
        filename, pointer = split_locator(locator, scalar_text(record.get("_input_file")))
        result.append({
            "source_id": sid,
            "query_id": qid,
            "raw_locator": {"file": filename, "json_pointer": pointer},
            "source_status": "unchecked",
            "query_status": "unchecked",
            "locator_status": "unchecked",
        })
    return result


def record_fingerprint_payload(record: Dict[str, Any], title: str, authors: List[str], year: str,
                               venue: str, identifiers: Dict[str, Any],
                               provenance: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Semantic occurrence identity without array pointers, state filename or review history."""
    stable_provenance = [
        {"source_id": item.get("source_id", ""), "query_id": item.get("query_id", ""),
         "file": item.get("raw_locator", {}).get("file", "")}
        for item in provenance
    ]
    stable_provenance = sorted(stable_provenance, key=lambda item: (item["source_id"], item["query_id"], item["file"]))
    return {
        "supplied_record_key": first_text(record, ("record_key",)),
        "identity_id": first_text(record, ("identity_id", "merged_id", "work_id")),
        "title": title, "authors": authors, "year": year, "venue": venue,
        "identifiers": identifiers, "type": first_text(record, ("type",)),
        "provenance": stable_provenance,
    }


def load_id_map(work: Path) -> Dict[str, Any]:
    path = work / "id_map.json"
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "bindings": []}
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("bindings"), list):
        raise ContractFailure("work/id_map.json must be an object with a bindings array")
    bindings = []
    for item in data["bindings"]:
        if (not isinstance(item, dict) or not re.fullmatch(r"E[0-9]{3,}", scalar_text(item.get("evidence_id")))
                or not scalar_text(item.get("fingerprint")) or not scalar_text(item.get("record_key"))):
            raise ContractFailure("work/id_map.json contains an invalid binding")
        bindings.append({"evidence_id": item["evidence_id"], "fingerprint": item["fingerprint"],
                         "record_key": item["record_key"]})
    return {"schema_version": SCHEMA_VERSION, "bindings": bindings}


def persist_id_map(work: Path, cards: List[Dict[str, Any]]) -> None:
    bindings = sorted(({"evidence_id": card["evidence_id"], "fingerprint": card["fingerprint"],
                        "record_key": card["record_key"]} for card in cards),
                      key=lambda item: item["evidence_id"])
    dump_json(work / "id_map.json", {"schema_version": SCHEMA_VERSION, "bindings": bindings})


def normalize_cards(records: List[Dict[str, Any]], merged_mode: bool,
                    previous_id_map: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    cards: List[Dict[str, Any]] = []
    used: set[str] = set()
    previous_bindings = (previous_id_map or {}).get("bindings", [])
    reserved_previous_ids = {item["evidence_id"] for item in previous_bindings}
    next_id = 1
    for record in records:
        requested = first_text(record, ("evidence_id", "eid"))
        match = re.fullmatch(r"E(\d+)", requested)
        evidence_id = f"E{int(match.group(1)):03d}" if match else ""
        duplicate_input_id = ""
        auto_assigned = not bool(evidence_id)
        persisted_match = False
        if evidence_id in used:
            duplicate_input_id = evidence_id
            evidence_id = ""
            auto_assigned = True
        screening = record.get("screening") if isinstance(record.get("screening"), dict) else {}
        raw_decision = record.get("decision", record.get("screening_decision", screening.get("decision")))
        decision = normalize_decision(raw_decision)
        supplied_decision = normalize_id(raw_decision)
        screening_reason = first_text(record, ("screening_reason", "decision_reason", "filter_reason")) or first_text(
            screening, ("reason", "screening_reason"))
        relevance = first_text(record, ("relevance_reason", "relevance_basis", "relevance", "rationale")) or first_text(
            screening, ("relevance_reason", "relevance"))
        title = first_text(record, ("title", "display_title"))
        authors = authors_list(record.get("authors", record.get("author")))
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        year = first_text(record, ("year", "publication_year", "pubYear")) or first_text(metadata, ("year", "publication_year"))
        venue = first_text(record, ("venue", "journal", "container_title")) or first_text(metadata, ("venue", "journal"))
        identifiers = record.get("identifiers") if isinstance(record.get("identifiers"), dict) else {}
        for key in ("doi", "pmid", "pmcid", "url"):
            value = first_text(record, (key, key.upper())) or first_text(metadata, (key, key.upper()))
            if value and not identifiers.get(key):
                identifiers = dict(identifiers)
                identifiers[key] = value
        provenance = normalize_provenance(record)
        payload = record_fingerprint_payload(record, title, authors, year, venue, identifiers, provenance)
        fingerprint = stable_hash(payload)
        record_key = first_text(record, ("record_key",)) or fingerprint
        if not evidence_id:
            reusable = sorted((item for item in previous_bindings
                               if item["fingerprint"] == fingerprint and item["evidence_id"] not in used),
                              key=lambda item: item["evidence_id"])
            if reusable:
                evidence_id = reusable[0]["evidence_id"]
                persisted_match = True
            else:
                while f"E{next_id:03d}" in used or f"E{next_id:03d}" in reserved_previous_ids:
                    next_id += 1
                evidence_id = f"E{next_id:03d}"
                next_id += 1
        used.add(evidence_id)
        merged = bool(record.get("_merged"))
        extensions = {key: record[key] for key in RECORD_EXTENSION_KEYS if key in record}
        card = {
            "evidence_id": evidence_id,
            "record_key": record_key,
            "fingerprint": fingerprint,
            "id_assignment": "automatic_persistent" if auto_assigned else "explicit_input",
            "identity_id": first_text(record, ("identity_id", "merged_id", "work_id")) or None,
            "identity_status": "merged_input" if merged else "unmerged_input",
            "dedup_status": "upstream_merged_identity_accepted_not_recomputed" if merged else "not_performed_no_merged_identity",
            "title": title or "unknown — title not supplied",
            "authors": authors,
            "year": year or "unknown",
            "venue": venue or "unknown",
            "identifiers": identifiers,
            "decision": decision,
            "screening_reason": screening_reason or (
                "Pending: no screening decision was supplied; manual review is required." if decision == "pending"
                else "MISSING — no screening reason supplied."
            ),
            "relevance_reason": relevance or "MISSING — no relevance rationale supplied.",
            "provenance": provenance,
            "extensions": extensions,
            "annotation_applied": False,
            "annotation_index": None,
            "annotation_source": None,
            "qc_issues": [],
            "_input_file": record.get("_input_file"),
            "_input_pointer": record.get("_input_pointer"),
            "_auto_assigned": auto_assigned,
            "_id_persisted": persisted_match,
            "_decision_invalid": bool(supplied_decision and normalize_decision(supplied_decision) == "pending" and supplied_decision.lower() not in {
                "pending", "undecided", "uncertain", "review", "todo"
            }),
            "_duplicate_input_id": duplicate_input_id,
            "_screening_supplied": bool(screening_reason),
            "_relevance_supplied": bool(relevance),
        }
        cards.append(card)
    return cards


def read_annotations(path: Optional[Path]) -> List[Dict[str, Any]]:
    if path is None:
        return []
    data = load_json(path)
    if isinstance(data, dict) and isinstance(data.get("annotations"), list):
        data = data["annotations"]
    if isinstance(data, dict):
        data = [dict(value, evidence_id=key) if isinstance(value, dict) else {"evidence_id": key, "decision": value}
                for key, value in data.items()]
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise ContractFailure("annotations must be a list, an annotations list wrapper, or an object keyed by evidence_id")
    return data


def apply_annotations(cards: List[Dict[str, Any]], annotations: List[Dict[str, Any]],
                      source_label: str = "") -> List[Dict[str, Any]]:
    issues = []
    for index, annotation in enumerate(annotations):
        supplied_keys = [key for key in ("evidence_id", "identity_id", "record_key") if scalar_text(annotation.get(key))]
        targets = cards
        for key in supplied_keys:
            wanted = scalar_text(annotation.get(key))
            targets = [card for card in targets if scalar_text(card.get(key)) == wanted]
        target_description = ", ".join(f"{key}={scalar_text(annotation.get(key))}" for key in supplied_keys)
        if len(targets) != 1:
            issues.append(issue("annotation_target_unresolved", "error", None,
                                f"Annotation {index} must resolve exactly once; {target_description or 'no target'} matched {len(targets)}."))
            continue
        card = targets[0]
        # A current positional E### is not proof of identity for an automatically assigned ID.
        # A persisted fingerprint match or an explicit record_key/identity_id target is required.
        if (card["_auto_assigned"] and supplied_keys == ["evidence_id"] and not card["_id_persisted"]):
            issues.append(issue(
                "annotation_evidence_id_unverified", "error", card["evidence_id"],
                f"Annotation {index} targets automatic {card['evidence_id']} without a persisted fingerprint match; "
                "use record_key or rerun after work/id_map.json has been persisted.", record_key=card["record_key"],
                fingerprint=card["fingerprint"],
            ))
            continue
        if "decision" in annotation:
            raw = scalar_text(annotation.get("decision"))
            decision = normalize_decision(raw)
            if raw.lower() not in DECISIONS and raw.lower() not in {
                "included", "accept", "accepted", "yes", "excluded", "reject", "rejected", "no",
                "undecided", "uncertain", "review", "todo",
            }:
                issues.append(issue("annotation_decision_invalid", "error", card["evidence_id"],
                                    f"Annotation {index} has invalid decision {raw!r}; pending retained."))
            card["decision"] = decision
        for field in ("screening_reason", "relevance_reason"):
            if field in annotation:
                value = scalar_text(annotation.get(field))
                card[field] = value or ("MISSING — annotation supplied an empty reason.")
                card["_" + ("screening_supplied" if field == "screening_reason" else "relevance_supplied")] = bool(value)
        card["annotation_applied"] = True
        card["annotation_index"] = index
        card["annotation_source"] = source_label or None
    return issues


def issue(code: str, severity: str, evidence_id: Optional[str], message: str, **extra: Any) -> Dict[str, Any]:
    result = {"code": code, "severity": severity, "evidence_id": evidence_id, "message": message}
    result.update(extra)
    return result


def run_qc(cards: List[Dict[str, Any]], repo: InputRepository, mode: str) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = list(repo.registration_issues)
    if not cards:
        issues.append(issue("no_evidence_records", "error", None, "No renderable evidence records were found."))
    if mode in {"candidates_unmerged", "raw_unmerged"}:
        issues.append(issue("merged_identity_absent", "warning", None,
                            "No merged identities were supplied. Cards represent unmerged occurrences; no deduplication was performed."))
    for card in cards:
        eid = card["evidence_id"]
        local: List[Dict[str, Any]] = []
        if card.get("_decision_invalid"):
            local.append(issue("screening_decision_invalid", "error", eid, "Unknown screening decision was converted to pending."))
        if card.get("_duplicate_input_id"):
            local.append(issue("duplicate_evidence_id", "error", eid,
                               f"Input evidence_id {card['_duplicate_input_id']!r} was duplicated; a new stable ID was assigned for this run."))
        if not card["_screening_supplied"]:
            severity = "warning" if card["decision"] == "pending" else "error"
            local.append(issue("missing_screening_reason", severity, eid, "Screening reason was not supplied."))
        if not card["_relevance_supplied"]:
            severity = "warning" if card["decision"] == "pending" else "error"
            local.append(issue("missing_relevance_rationale", severity, eid, "Relevance rationale was not supplied."))
        if card["title"].startswith("unknown"):
            local.append(issue("missing_title", "warning", eid, "Title is unknown; no title was invented."))
        provenance = card["provenance"]
        if not provenance:
            local.append(issue("missing_provenance", "error", eid, "No source/query/raw locator provenance was supplied."))
        for pindex, prov in enumerate(provenance):
            sid = prov["source_id"]
            qid = prov["query_id"]
            locator = prov["raw_locator"]
            if not sid:
                prov["source_status"] = "missing"
                local.append(issue("missing_source", "error", eid, f"Provenance {pindex} has no source identifier."))
            elif sid not in repo.sources:
                prov["source_status"] = "dangling"
                local.append(issue("dangling_source", "error", eid, f"Source {sid!r} is not registered.", source_id=sid))
            else:
                prov["source_status"] = "registered"
            if not qid:
                prov["query_status"] = "missing"
                local.append(issue("missing_query", "error", eid, f"Provenance {pindex} has no query identifier.", source_id=sid))
            elif (sid, qid) not in repo.queries:
                other_sources = [key[0] for key in repo.queries if key[1] == qid and key[0] != sid]
                if other_sources:
                    prov["query_status"] = "source_mismatch"
                    local.append(issue("query_source_mismatch", "error", eid,
                                       f"Query {qid!r} is registered for {other_sources!r}, not {sid!r}.",
                                       query_id=qid, source_id=sid))
                else:
                    prov["query_status"] = "dangling"
                    local.append(issue("dangling_query", "error", eid, f"Query {qid!r} is not registered for source {sid!r}.",
                                       query_id=qid, source_id=sid))
            else:
                prov["query_status"] = "registered"
            filename = locator.get("file", "")
            pointer = locator.get("json_pointer", "")
            if not filename or pointer is None:
                prov["locator_status"] = "missing"
                local.append(issue("missing_raw_locator", "error", eid, f"Provenance {pindex} lacks a raw locator."))
            else:
                # Locator escape is an input contract failure (exit 3), not a downgradable QC issue.
                path = repo.safe_path(filename)
                try:
                    rel = repo.relative(path)
                    if rel not in repo.docs:
                        raise KeyError("snapshot not loaded")
                    json_pointer(repo.docs[rel], pointer)
                    associated_files = repo.source_file_associations(sid) if sid in repo.sources else []
                    if rel not in associated_files:
                        prov["locator_status"] = "unverified_source_association"
                        local.append(issue(
                            "source_locator_mismatch", "error", eid,
                            f"Source {sid!r} is not associated with locator file {rel!r}; locator is not verified.",
                            source_id=sid, locator=locator, associated_files=associated_files,
                        ))
                    else:
                        prov["locator_status"] = "verified"
                except ContractFailure:
                    raise
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    prov["locator_status"] = "dangling"
                    local.append(issue("dangling_raw_locator", "error", eid,
                                       f"Raw locator {filename}#{pointer} cannot be resolved: {exc}", locator=locator))
        card["qc_issues"] = local
        issues.extend(local)
    return issues


def counts_for(cards: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    return {decision: sum(1 for card in cards if card["decision"] == decision) for decision in ("include", "exclude", "pending")} | {
        "total": len(cards)
    }


def make_review_queue(cards: List[Dict[str, Any]], global_issues: List[Dict[str, Any]]) -> Dict[str, Any]:
    items = []
    for card in cards:
        reasons = []
        if card["decision"] == "pending":
            reasons.append("Screening decision is pending.")
        reasons.extend(entry["message"] for entry in card["qc_issues"] if entry["severity"] == "error")
        if reasons:
            items.append({"evidence_id": card["evidence_id"], "identity_id": card["identity_id"],
                          "title": card["title"], "reasons": reasons, "deep_link": f"evidence_explorer.html#{card['evidence_id']}"})
    global_items = [entry for entry in global_issues if not entry.get("evidence_id") and entry["severity"] == "error"]
    return {"schema_version": SCHEMA_VERSION, "item_count": len(items) + len(global_items), "items": items,
            "global_qc_items": global_items}


def clean_cards(cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{key: value for key, value in card.items() if not key.startswith("_")} for card in cards]


def source_list(repo: InputRepository) -> List[Dict[str, Any]]:
    result = []
    for sid in sorted(repo.sources):
        entry = dict(repo.sources[sid])
        entry["queries"] = sorted(key[1] for key, query in repo.queries.items() if query.get("source_id") == sid)
        result.append(entry)
    return result


def query_for(repo: InputRepository, sid: str, qid: str) -> Dict[str, Any]:
    return repo.queries.get((sid, qid), {})


def locator_text(locator: Dict[str, Any]) -> str:
    filename = locator.get("file") or "MISSING FILE"
    pointer = locator.get("json_pointer")
    return f"{filename}#{pointer if pointer is not None else 'MISSING POINTER'}"


def pointer_token(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def make_process_ledger(repo: InputRepository, cards: List[Dict[str, Any]],
                        annotation_audit: Dict[str, Any]) -> Dict[str, Any]:
    ledger: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": first_text(repo.case, ("case_id", "id")) or "unknown",
        "material_selection": repo.material_selection or {"status": "implicit_single_or_raw"},
        "active_materials": repo.active_materials,
        "annotation_audit": annotation_audit,
    }
    for section, aliases in PROCESS_LEDGER_KEYS.items():
        entries = []
        for rel, doc in sorted(repo.docs.items()):
            if not isinstance(doc, dict):
                continue
            for key in aliases:
                if key in doc:
                    entries.append({"file": rel, "json_pointer": "/" + pointer_token(key), "value": doc[key]})
        ledger[section] = entries
    ledger["raw_locators"] = [
        {"evidence_id": card["evidence_id"], "identity_id": card.get("identity_id"),
         "record_key": card["record_key"], "source_id": prov.get("source_id"),
         "query_id": prov.get("query_id"), "raw_locator": prov.get("raw_locator"),
         "locator_status": prov.get("locator_status")}
        for card in cards for prov in card.get("provenance", [])
    ]
    ledger["link_policy"] = "Only explicit evidence_id/identity_id values identify cards; no title, DOI or array-order identity inference."
    return ledger


def md_text(value: Any) -> str:
    """Escape untrusted dynamic text for inline Markdown and neutralize raw HTML/line breaks."""
    text = scalar_text(value) if not isinstance(value, (dict, list)) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = "".join(char if (ord(char) >= 32 and char != "\x7f" and char not in {"\u2028", "\u2029"}) else " " for char in text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]{}#+|!])", r"\\\1", text)


def render_markdown(case_id: str, mode: str, cards: List[Dict[str, Any]], repo: InputRepository,
                    counts: Dict[str, int], issues: List[Dict[str, Any]],
                    process_ledger: Dict[str, Any]) -> str:
    lines = [
        f"# Evidence explorer — {md_text(case_id)}", "",
        "> Generated from local JSON by the offline renderer. This is not a remote coverage or novelty claim.", "",
        f"**Input mode:** `{md_text(mode)}`. **Identity policy:** " + (
            "upstream merged identities are displayed as supplied; identity was not recomputed." if mode == "merged"
            else "active state is ambiguous and unselected; no identity state was invented." if mode == "ambiguous_unselected"
            else "no merged identities were supplied or selected; occurrences are not deduplicated."
        ), "",
        f"**Counts:** total {counts['total']}; include {counts['include']}; exclude {counts['exclude']}; pending {counts['pending']}.", "",
        "HTML deep links use the corresponding `evidence_explorer.html#E###` anchors. QC failures remain visible below.", "",
        "## Evidence cards", "",
    ]
    if not cards:
        lines.extend(["No evidence records were available.", ""])
    for card in cards:
        eid = card["evidence_id"]
        lines.extend([
            f"### {md_text(eid)} — {md_text(card['title'])}", "",
            f"[HTML deep link](evidence_explorer.html#{eid}) · **Decision: {md_text(card['decision'].upper())}** · "
            f"**Identity: {md_text(card['identity_status'])}** · **Deduplication: {md_text(card['dedup_status'])}**", "",
            f"- **Screening reason:** {md_text(card['screening_reason'])}",
            f"- **Relevance basis:** {md_text(card['relevance_reason'])}",
            f"- **Authors:** {md_text(', '.join(card['authors']) if card['authors'] else 'unknown')}",
            f"- **Year / venue:** {md_text(card['year'])} / {md_text(card['venue'])}",
            f"- **Identifiers:** {md_text(card['identifiers'])}",
            f"- **Record key / fingerprint:** {md_text(card['record_key'])} / {md_text(card['fingerprint'])}",
            f"- **Annotation:** index {md_text(card.get('annotation_index'))}; source {md_text(card.get('annotation_source') or 'none')}",
            f"- **Process extensions:** {md_text(card.get('extensions', {}))}",
            "- **Source / query / raw locator:**",
        ])
        if not card["provenance"]:
            lines.append("  - MISSING — no provenance supplied.")
        for prov in card["provenance"]:
            sid = prov["source_id"] or "MISSING SOURCE"
            qid = prov["query_id"] or "MISSING QUERY"
            query = query_for(repo, sid, qid)
            query_text = query.get("text") or "query text unknown"
            lines.append(f"  - Source **{md_text(sid)}** ({md_text(prov['source_status'])}); query **{md_text(qid)}** "
                         f"({md_text(prov['query_status'])}): {md_text(query_text)}; raw {md_text(locator_text(prov['raw_locator']))} "
                         f"({md_text(prov['locator_status'])}).")
        if card["qc_issues"]:
            lines.append("- **QC issues:** " + "; ".join(
                f"{md_text(entry['code'])}: {md_text(entry['message'])}" for entry in card["qc_issues"]))
        else:
            lines.append("- **QC issues:** none at card level.")
        lines.append("")
    lines.extend(["## Process ledger", "",
                  f"**Active materials:** {md_text(process_ledger.get('active_materials', []))}", "",
                  f"**Material selection:** {md_text(process_ledger.get('material_selection', {}))}", ""])
    for section in PROCESS_LEDGER_KEYS:
        lines.extend([f"### {section}", "", md_text(process_ledger.get(section, [])), ""])
    lines.extend(["### Raw locators", "", md_text(process_ledger.get("raw_locators", [])), "",
                  "Links and identity are not inferred from titles, DOIs, citations or process ordering.", "",
                  "## QC summary", "", f"Total QC issues: {len(issues)}.", ""])
    for entry in issues:
        lines.append(f"- **{md_text(entry['severity'].upper())} `{md_text(entry['code'])}`** "
                     f"({md_text(entry.get('evidence_id') or 'global')}): {md_text(entry['message'])}")
    lines.append("")
    return "\n".join(lines)


def render_html(case_id: str, mode: str, cards: List[Dict[str, Any]], repo: InputRepository,
                counts: Dict[str, int], issues: List[Dict[str, Any]],
                process_ledger: Dict[str, Any]) -> str:
    esc = lambda value: html.escape(str(value), quote=True)
    requested_lang = first_text(repo.case, ("locale", "language", "lang"))
    document_lang = requested_lang if re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", requested_lang) else "en"
    parts = ["""<!doctype html>
<html lang=\"""" + esc(document_lang) + """\">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Evidence explorer — """ + esc(case_id) + """</title>
<style>
:root{color-scheme:light;--ink:#17202a;--muted:#52606d;--line:#9aa5b1;--paper:#fff;--soft:#f3f5f7;--focus:#174ea6}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:#174ea6;text-decoration-thickness:.1em;text-underline-offset:.15em}a:focus-visible,button:focus-visible,input:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
header,main,footer{max-width:1100px;margin:auto;padding:1rem 1.25rem}.summary{border:1px solid var(--line);padding:1rem;background:var(--soft)}
.controls{display:flex;flex-wrap:wrap;gap:.6rem;align-items:end;margin:1rem 0;padding:1rem;border:1px solid var(--line)}
.controls button{padding:.55rem .8rem;border:1px solid #59636e;background:#fff;color:#17202a;cursor:pointer}.controls button[aria-pressed="true"]{border:3px solid #17202a;font-weight:700}
.search{display:flex;flex-direction:column;gap:.25rem;min-width:min(100%,22rem)}.search input{font:inherit;padding:.5rem;border:1px solid #59636e}
.card{border:2px solid #697680;margin:1.25rem 0;padding:1rem;scroll-margin-top:1rem;break-inside:avoid}.card:target{outline:5px solid #174ea6;outline-offset:3px}
.card h2{margin:.2rem 0;font-size:1.25rem;overflow-wrap:anywhere}.badges{display:flex;gap:.5rem;flex-wrap:wrap}.badge{display:inline-block;padding:.2rem .5rem;border:1px solid currentColor;font-weight:700;background:#fff}
.badge.include{border-left:8px solid #146c2e}.badge.exclude{border-left:8px solid #8a2525}.badge.pending{border-left:8px solid #725400}
.meta{display:grid;grid-template-columns:max-content 1fr;gap:.3rem .8rem}.meta dt{font-weight:700}.meta dd{margin:0;overflow-wrap:anywhere}
.provenance{border-top:1px solid var(--line);padding:.7rem 0}.provenance code{overflow-wrap:anywhere;white-space:normal}.qc{border-left:5px solid #8a2525;padding:.5rem .8rem;background:#fff5f5}.ok{border-left-color:#146c2e;background:#f3faf4}
.small{font-size:.92rem;color:var(--muted)}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:32rem;overflow:auto}[hidden]{display:none!important}.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}.sr-only:focus{position:static;width:auto;height:auto;padding:.5rem;margin:0;overflow:visible;clip:auto;white-space:normal}
@media(max-width:600px){.meta{grid-template-columns:1fr}.meta dt{margin-top:.4rem}}
@media print{body{font-size:11pt;color:#000}header,main,footer{max-width:none;padding:.4rem}.controls,.no-print{display:none!important}.card{page-break-inside:avoid;border:1px solid #000;margin:.7rem 0}.card[hidden]{display:block!important}.card:target{outline:none}.badge{border:1px solid #000;background:#fff}a{color:#000;text-decoration:none}code{white-space:pre-wrap}.summary{background:#fff}}
</style>
</head>
<body>
<a class="sr-only" href="#evidence-list">Skip to evidence cards</a>
<header>
<h1>Evidence explorer</h1>
<p><strong>Case:</strong> """ + esc(case_id) + """</p>
<div class="summary" role="region" aria-label="Evidence summary">
<p id="summary-text">Total <strong>""" + str(counts["total"]) + "</strong>; include <strong>" + str(counts["include"]) +
        "</strong>; exclude <strong>" + str(counts["exclude"]) + "</strong>; pending <strong>" + str(counts["pending"]) + "</strong>.</p>" +
        "<p><strong>Input mode:</strong> " + esc(mode) + ". " +
        ("Upstream merged identities are displayed as supplied; this renderer did not recompute identity." if mode == "merged"
         else "Active state is ambiguous and unselected; no identity state was invented." if mode == "ambiguous_unselected"
         else "No merged identities were supplied. These are unmerged occurrences; no deduplication was performed.") + "</p>"
        + "<p>This offline view makes no accessible-remote coverage, global novelty, or latest-publication claim.</p></div>\n"
        + "<p><a href=\"evidence_explorer.md\">Markdown fallback</a> · <a href=\"evidence_cards.json\">Evidence JSON</a> · "
          "<a href=\"review_queue.json\">Review queue</a> · <a href=\"process_ledger.json\">Process ledger</a> · <a href=\"coverage.svg\">Coverage SVG</a> · "
          "<a href=\"qc_manifest.json\">QC manifest</a></p>\n</header>\n<main>\n"
        + "<noscript><p>JavaScript is unavailable. All cards remain visible and stable E### deep links still work; use the Markdown fallback if needed.</p></noscript>"
        + "<section class=\"controls no-print\" aria-label=\"Evidence filters\"><div role=\"group\" aria-label=\"Filter by decision\">"
    ]
    for decision in ("all", "include", "exclude", "pending"):
        pressed = "true" if decision == "all" else "false"
        label = f"{decision.capitalize()} ({counts['total'] if decision == 'all' else counts[decision]})"
        parts.append(f'<button type="button" data-filter="{decision}" aria-pressed="{pressed}">{label}</button>')
    parts.append("""</div>
<label class="search">Search titles, reasons, identifiers and provenance
<input id="search" type="search" autocomplete="off" placeholder="Type to filter">
</label>
<p id="visible-status" role="status" aria-live="polite">Showing all """ + str(counts["total"]) + """ cards.</p>
</section>
<section id="evidence-list" aria-label="Evidence cards">
""")
    if not cards:
        parts.append("<p>No evidence records were available. See the QC manifest.</p>")
    for card in cards:
        eid = card["evidence_id"]
        decision = card["decision"]
        search_material = json.dumps(card, ensure_ascii=False, sort_keys=True).lower()
        parts.append(f'<article class="card" id="{esc(eid)}" data-decision="{esc(decision)}" data-search="{esc(search_material)}">')
        parts.append(f'<h2><a href="#{esc(eid)}" aria-label="Deep link to evidence {esc(eid)}">{esc(eid)}</a> — {esc(card["title"])}</h2>')
        parts.append(f'<div class="badges"><span class="badge {decision}">Decision: {decision.upper()}</span>'
                     f'<span class="badge">Identity: {esc(card["identity_status"])}</span>'
                     f'<span class="badge">Deduplication: {esc(card["dedup_status"])}</span></div>')
        parts.append('<dl class="meta">')
        rows = [
            ("Screening reason", card["screening_reason"]), ("Relevance basis", card["relevance_reason"]),
            ("Authors", ", ".join(card["authors"]) if card["authors"] else "unknown"),
            ("Year", card["year"]), ("Venue", card["venue"]),
            ("Identifiers", json.dumps(card["identifiers"], ensure_ascii=False, sort_keys=True)),
            ("Record key", card["record_key"]), ("Fingerprint", card["fingerprint"]),
            ("Annotation", (f"index {card.get('annotation_index')}; source {card.get('annotation_source')}"
                            if card["annotation_applied"] else "none")),
            ("Process extensions", json.dumps(card.get("extensions", {}), ensure_ascii=False, sort_keys=True)),
        ]
        for label, value in rows:
            parts.append(f'<dt>{esc(label)}</dt><dd>{esc(value)}</dd>')
        parts.append('</dl><h3>Source, query and raw locator</h3>')
        if not card["provenance"]:
            parts.append('<p class="qc"><strong>MISSING:</strong> no provenance supplied.</p>')
        for prov in card["provenance"]:
            sid = prov["source_id"] or "MISSING SOURCE"
            qid = prov["query_id"] or "MISSING QUERY"
            query = query_for(repo, sid, qid)
            qtext = query.get("text") or "query text unknown"
            parts.append('<div class="provenance">')
            parts.append(f'<p><strong>Source:</strong> {esc(sid)} — <span>{esc(prov["source_status"])}</span><br>'
                         f'<strong>Query:</strong> {esc(qid)} — <span>{esc(prov["query_status"])}</span>; {esc(qtext)}<br>'
                         f'<strong>Raw locator:</strong> <code>{esc(locator_text(prov["raw_locator"]))}</code> — '
                         f'<span>{esc(prov["locator_status"])}</span></p></div>')
        if card["qc_issues"]:
            parts.append('<div class="qc"><strong>QC issues (text):</strong><ul>')
            for entry in card["qc_issues"]:
                parts.append(f'<li>{esc(entry["code"])}: {esc(entry["message"])}</li>')
            parts.append('</ul></div>')
        else:
            parts.append('<div class="qc ok"><strong>Card-level QC:</strong> no issues.</div>')
        parts.append('</article>')
    parts.append("</section>")
    parts.append('<section id="process-ledger" aria-labelledby="process-ledger-title"><h2 id="process-ledger-title">Process ledger</h2>')
    parts.append(f'<p><strong>Active materials:</strong> {esc(json.dumps(process_ledger.get("active_materials", []), ensure_ascii=False))}</p>')
    parts.append(f'<p><strong>Material selection:</strong> {esc(json.dumps(process_ledger.get("material_selection", {}), ensure_ascii=False, sort_keys=True))}</p>')
    for section in PROCESS_LEDGER_KEYS:
        parts.append(f'<h3>{esc(section)}</h3><pre>{esc(json.dumps(process_ledger.get(section, []), ensure_ascii=False, sort_keys=True))}</pre>')
    parts.append(f'<h3>Raw locators</h3><pre>{esc(json.dumps(process_ledger.get("raw_locators", []), ensure_ascii=False, sort_keys=True))}</pre>')
    parts.append('<p>Links and identity are not inferred from titles, DOIs, citations or process ordering; only explicit evidence_id/identity_id values identify cards.</p></section>')
    parts.append("</main><footer><p>Generated entirely from local input and annotation JSON. "
                 "HTML is regenerated by the renderer; do not hand-edit it.</p></footer>")
    parts.append("""
<script>
(function(){
  'use strict';
  var filter='all';
  var cards=Array.prototype.slice.call(document.querySelectorAll('.card'));
  var buttons=Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var search=document.getElementById('search');
  var status=document.getElementById('visible-status');
  function apply(){
    var needle=search.value.trim().toLowerCase(), visible=0;
    cards.forEach(function(card){
      var show=(filter==='all'||card.getAttribute('data-decision')===filter)&&(!needle||card.getAttribute('data-search').indexOf(needle)!==-1);
      card.hidden=!show;if(show){visible+=1;}
    });
    status.textContent='Showing '+visible+' of '+cards.length+' cards; decision filter '+filter+'; text filter '+(needle||'none')+'.';
  }
  buttons.forEach(function(button){button.addEventListener('click',function(){
    filter=button.getAttribute('data-filter');
    buttons.forEach(function(other){other.setAttribute('aria-pressed',other===button?'true':'false');});
    apply();
  });});
  search.addEventListener('input',apply);
  window.addEventListener('hashchange',function(){
    if(window.location.hash){filter='all';search.value='';buttons.forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-filter')==='all'?'true':'false');});apply();}
  });
  apply();
})();
</script>
</body></html>
""")
    return "".join(parts)


def render_coverage_svg(case_id: str, counts: Dict[str, int]) -> str:
    esc = lambda value: html.escape(str(value), quote=True)
    rows = [("include", counts["include"], "#146c2e"), ("exclude", counts["exclude"], "#8a2525"),
            ("pending", counts["pending"], "#725400")]
    maximum = max([counts["total"], 1])
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="760" height="270" viewBox="0 0 760 270" role="img" aria-labelledby="coverage-title coverage-desc">
<title id="coverage-title">Evidence decision counts for {esc(case_id)}</title>
<desc id="coverage-desc">Real rendered counts: total {counts['total']}, include {counts['include']}, exclude {counts['exclude']}, pending {counts['pending']}. Bars and text labels carry the same values; color is not required to interpret the chart.</desc>
<rect width="760" height="270" fill="#ffffff"/>
<text x="24" y="36" font-family="system-ui,sans-serif" font-size="21" font-weight="700" fill="#17202a">Evidence decision counts</text>
<text x="24" y="61" font-family="system-ui,sans-serif" font-size="14" fill="#17202a">Case {esc(case_id)} — total {counts['total']}; offline rendering, not database coverage</text>
''']
    for index, (label, value, color) in enumerate(rows):
        y = 91 + index * 53
        width = int(480 * value / maximum) if value else 0
        parts.append(f'<text x="24" y="{y + 18}" font-family="system-ui,sans-serif" font-size="16" fill="#17202a">{label.upper()}: {value}</text>')
        parts.append(f'<rect x="142" y="{y}" width="480" height="25" fill="#edf0f2" stroke="#697680"/>')
        if width:
            parts.append(f'<rect x="142" y="{y}" width="{width}" height="25" fill="{color}"/>')
        parts.append(f'<text x="640" y="{y + 19}" font-family="system-ui,sans-serif" font-size="16" fill="#17202a">{value} / {counts["total"]}</text>')
    parts.append('<text x="24" y="256" font-family="system-ui,sans-serif" font-size="12" fill="#52606d">Generated from evidence card decisions; accessible title and description included.</text></svg>\n')
    return "\n".join(parts)


def output_hashes(output: Path, names: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    result = {}
    for name in names:
        path = output / name
        result[name] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    return result


def resolve_pointer_or_alias(mapping: Any, context: Dict[str, Any]) -> Tuple[Any, str]:
    if isinstance(mapping, str):
        if mapping in context:
            return context[mapping], mapping
        if mapping.startswith("artifact:"):
            artifact = mapping.split(":", 1)[1]
            if artifact not in PRIMARY_OUTPUTS and artifact not in {"render_manifest.json", "qc_manifest.json"}:
                raise KeyError(f"unknown artifact {artifact}")
            return artifact, mapping
        if mapping.startswith("/"):
            return json_pointer(context, mapping), mapping
        raise KeyError(f"unknown mapping alias {mapping}")
    if isinstance(mapping, dict):
        if "literal" in mapping:
            return mapping["literal"], "literal"
        source = scalar_text(mapping.get("source", mapping.get("artifact")))
        if not source:
            raise KeyError("mapping object needs source, artifact, or literal")
        if source in context:
            base = context[source]
        elif source in {"evidence_cards.json", "review_queue.json", "render_manifest.json", "qc_manifest.json", "process_ledger.json"}:
            aliases = {
                "evidence_cards.json": "evidence_cards_document", "review_queue.json": "review_queue_document",
                "render_manifest.json": "render_manifest_name", "qc_manifest.json": "qc_manifest_name",
                "process_ledger.json": "process_ledger_document",
            }
            base = context[aliases[source]]
        else:
            raise KeyError(f"unknown mapping source {source}")
        pointer = mapping.get("path", mapping.get("pointer", ""))
        value = json_pointer(base, pointer) if pointer else base
        return value, f"{source}#{pointer}"
    raise KeyError("mapping must be a string or object")


def default_mapping(field: str) -> Optional[str]:
    aliases = {
        "case_id": "case_id", "status": "status", "run_status": "status", "sources": "sources", "uncertainty": "uncertainty",
        "change_log": "change_log", "evidence_cards": "evidence_cards", "candidates": "evidence_cards",
        "records": "evidence_cards", "results": "evidence_cards", "papers": "evidence_cards", "literature": "evidence_cards",
        "review_queue": "review_queue", "review_queue_document": "review_queue_document",
        "evidence_cards_document": "evidence_cards_document",
        "coverage": "coverage", "coverage_summary": "coverage",
        "qc_issues": "qc_issues", "quality_issues": "qc_issues", "queries": "queries", "counts": "coverage",
        "render_manifest": "render_manifest_name", "render_manifest_name": "render_manifest_name",
        "qc_manifest": "qc_manifest_name", "qc_manifest_name": "qc_manifest_name",
        "evidence_html": "evidence_html_name", "evidence_html_name": "evidence_html_name",
        "evidence_markdown": "evidence_markdown_name", "evidence_markdown_name": "evidence_markdown_name",
        "process_ledger": "process_ledger_document", "process_ledger_document": "process_ledger_document",
        "process_ledger_name": "process_ledger_name",
    }
    return aliases.get(field)


def mapping_uses_evidence(mapping: Any) -> bool:
    """Determine partial semantics from the parsed mapping source, never the output field name."""
    if isinstance(mapping, str):
        return (mapping in {"evidence_cards", "evidence_cards_document"}
                or mapping == "artifact:evidence_cards.json"
                or mapping.startswith("/evidence_cards/") or mapping.startswith("/evidence_cards_document/")
                or mapping in {"/evidence_cards", "/evidence_cards_document"})
    if isinstance(mapping, dict) and "literal" not in mapping:
        source = scalar_text(mapping.get("source", mapping.get("artifact")))
        return source in {"evidence_cards", "evidence_cards_document", "evidence_cards.json", "artifact:evidence_cards.json"}
    return False


def resolve_contract(fields: List[Tuple[str, Any]], contract_map: Dict[str, Any], context: Dict[str, Any],
                     cards_have_errors: bool) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    resolutions: Dict[str, Dict[str, Any]] = {}
    issues: List[Dict[str, Any]] = []
    for field, spec in fields:
        mapping = contract_map.get(field)
        if mapping is None and isinstance(spec, dict):
            mapping = spec.get("map", spec.get("mapping"))
        if mapping is None:
            mapping = default_mapping(field)
        if mapping is None:
            resolutions[field] = unknown_resolution(f"No contract mapping exists for field {field!r}; it remains explicitly unresolved.")
            issues.append(issue("contract_field_unresolved", "warning", None, resolutions[field]["reason"], field=field))
            continue
        try:
            value, mapping_text = resolve_pointer_or_alias(mapping, context)
            evidence_derived = mapping_uses_evidence(mapping)
            status = "partial" if evidence_derived and cards_have_errors else "resolved"
            reason = None
            if status == "partial":
                reason = "No evidence records were rendered." if not context.get("evidence_cards") else "Mapped evidence source has QC errors."
            resolutions[field] = {"status": status, "value": value, "reason": reason, "mapping": mapping_text}
            if status == "partial":
                issues.append(issue("contract_field_partial", "error", None,
                                    f"Contract field {field!r} is only partially resolved because evidence QC failed.", field=field))
        except (KeyError, TypeError, ValueError) as exc:
            resolutions[field] = unknown_resolution(f"Cannot resolve contract field {field!r}: {exc}")
            issues.append(issue("contract_mapping_unresolved", "error", None, resolutions[field]["reason"], field=field))
    return resolutions, issues


def qc_manifest_document(case_id: str, run_status: str, issues: List[Dict[str, Any]],
                         resolutions: Dict[str, Dict[str, Any]], inputs: Dict[str, Any], outputs: Dict[str, Any]) -> Dict[str, Any]:
    dangling = lambda code: [entry for entry in issues if entry["code"] == code]
    errors = [entry for entry in issues if entry["severity"] == "error"]
    warnings = [entry for entry in issues if entry["severity"] == "warning"]
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "run_status": run_status,
        "qc_status": "fail" if errors else ("pass_with_warnings" if warnings else "pass"),
        "summary": {"errors": len(errors), "warnings": len(warnings), "total": len(issues)},
        "checks": {
            "dangling_query_references": {"status": "fail" if dangling("dangling_query") else "pass", "items": dangling("dangling_query")},
            "dangling_source_references": {"status": "fail" if dangling("dangling_source") else "pass", "items": dangling("dangling_source")},
            "dangling_raw_locators": {"status": "fail" if dangling("dangling_raw_locator") else "pass", "items": dangling("dangling_raw_locator")},
            "source_locator_associations": {"status": "fail" if dangling("source_locator_mismatch") else "pass", "items": dangling("source_locator_mismatch")},
            "missing_provenance": {"status": "fail" if dangling("missing_provenance") else "pass", "items": dangling("missing_provenance")},
            "contract_fields": {"status": "pass" if all(v["status"] == "resolved" for v in resolutions.values()) else "partial",
                                "fields": {key: value["status"] for key, value in resolutions.items()}},
        },
        "issues": issues,
        "input_sha256": inputs,
        "output_sha256": outputs,
        "hash_policy": "SHA-256; result.json and qc_manifest.json are excluded here to avoid recursive self-hashes.",
    }


def write_failure(output: Path, work: Path, result: Dict[str, Any], message: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    result["status"] = "partial"
    result["contract_status"] = "failed"
    result.setdefault("uncertainty", []).append(message)
    result.setdefault("change_log", []).append({"sequence": len(result.get("change_log", [])) + 1,
                                                  "event": "contract_failure", "detail": message})
    dump_json(output / "result.json", result)
    failure_qc = {
        "schema_version": SCHEMA_VERSION, "case_id": result.get("case_id", "unknown"),
        "run_status": "contract_failed", "qc_status": "fail",
        "issues": [issue("contract_failure", "error", None, message)],
        "hash_policy": "Failure manifest; no output completion claim.",
    }
    dump_json(output / "qc_manifest.json", failure_qc)
    dump_json(work / "run_state.json", {"schema_version": SCHEMA_VERSION, "status": "contract_failed", "exit_code": 3,
                                        "error": message, "result_sha256": sha256_file(output / "result.json")})


def render_run(args: argparse.Namespace) -> int:
    input_path = Path(args.input).resolve()
    output = Path(args.output).resolve()
    work = Path(args.work).resolve()
    try:
        output.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
    except OSError:
        # An unwritable output location cannot receive even the failure artifact.
        return 3
    case_path = input_path / "case.json" if input_path.is_dir() else input_path
    case_id = "unknown"
    fields: List[Tuple[str, Any]] = []
    result = initial_result(case_id, fields)
    repo: Optional[InputRepository] = None
    try:
        case = load_json(case_path)
        if not isinstance(case, dict):
            raise ContractFailure("case.json must be an object")
        case_id = first_text(case, ("case_id", "id")) or "unknown"
        result["case_id"] = case_id
        contract = case.get("output_contract")
        root = case_path.parent
        contract_path = root / "output_contract.json"
        if contract is None and contract_path.is_file():
            contract = load_json(contract_path)
        fields, inline_map = contract_fields(contract)
        contract_map = case.get("contract_map", inline_map)
        map_path = Path(args.contract_map).resolve() if args.contract_map else root / "contract_map.json"
        if args.contract_map or map_path.is_file():
            external_map = load_json(map_path)
            if isinstance(external_map, dict) and "contract_map" in external_map:
                external_map = external_map["contract_map"]
            if not isinstance(external_map, dict):
                raise ContractFailure("contract_map.json must contain an object")
            contract_map = external_map
        if not isinstance(contract_map, dict):
            raise ContractFailure("contract_map must be an object")
        result = initial_result(case_id, fields)
        dump_json(output / "result.json", result)  # Required honest partial checkpoint.

        repo = InputRepository(input_path, args.max_input_files, args.max_input_bytes)
        repo.load()
        if repo.case.get("case_id") and repo.case["case_id"] != case_id:
            raise ContractFailure("case identifier changed while loading inputs")
        explicit_annotations = Path(args.annotations).resolve() if args.annotations else None
        work_annotations = work / "annotations.json"
        input_annotations = root / "annotations.json"
        available_annotations = list(dict.fromkeys(path for path in (explicit_annotations, work_annotations, input_annotations)
                                                   if path is not None and path.is_file()))
        annotations_path = explicit_annotations or (work_annotations if work_annotations.is_file() else None)
        if annotations_path is None and input_annotations.is_file():
            annotations_path = input_annotations

        def annotation_label(path: Optional[Path]) -> Optional[str]:
            if path is None:
                return None
            resolved = path.resolve()
            if resolved.is_relative_to(repo.root):
                return repo.relative(resolved)
            if resolved.is_relative_to(work):
                return "/app/work/" + resolved.relative_to(work).as_posix() if work == Path("/app/work") else "work/" + resolved.relative_to(work).as_posix()
            return "external/" + resolved.name

        annotation_source = annotation_label(annotations_path)
        annotation_audit = {
            "selected_path": annotation_source,
            "selected_count": 0,
            "available_paths": [annotation_label(path) for path in available_annotations],
            "priority": "explicit --annotations > work/annotations.json > input annotations.json",
        }
        cli_materials = list(getattr(args, "materials", None) or []) + list(getattr(args, "active_materials", None) or [])
        repo.configure_materials(cli_materials)
        records, mode = repo.selected_records()
        previous_id_map = load_id_map(work)
        cards = normalize_cards(records, mode == "merged", previous_id_map)
        persist_id_map(work, cards)
        annotations = read_annotations(annotations_path)
        annotation_audit["selected_count"] = len(annotations)
        annotation_issues = apply_annotations(cards, annotations, annotation_source or "")
        if len(available_annotations) > 1:
            annotation_issues.insert(0, issue(
                "annotation_sources_coexist", "warning", None,
                "Multiple annotation files exist; only the highest-priority source was applied.",
                selected=annotation_source, available=annotation_audit["available_paths"],
            ))
        issues = repo.selection_issues + annotation_issues + run_qc(cards, repo, mode)
        for card in cards:
            card["qc_issues"].extend(item for item in annotation_issues if item.get("evidence_id") == card["evidence_id"])
        if case_id == "unknown":
            issues.append(issue("case_id_unknown", "warning", None, "case_id was not supplied; 'unknown' is explicit."))
        public_cards = clean_cards(cards)
        counts = counts_for(cards)
        queue = make_review_queue(cards, issues)
        sources = source_list(repo)
        queries = [repo.queries[key] for key in sorted(repo.queries)]
        cards_document = {
            "schema_version": SCHEMA_VERSION, "case_id": case_id, "input_mode": mode,
            "identity_policy": ("Upstream merged identities supplied; renderer did not deduplicate." if mode == "merged"
                                else "Active state is ambiguous and unselected; no identity state was invented." if mode == "ambiguous_unselected"
                                else "No merged identity supplied; cards are unmerged occurrences and were not deduplicated."),
            "counts": counts, "cards": public_cards,
            "active_materials": repo.active_materials, "material_selection": repo.material_selection,
        }
        process_ledger = make_process_ledger(repo, public_cards, annotation_audit)
        inputs = repo.input_hashes(annotations_path, annotation_source or "")
        dump_json(work / "normalized_records.json", cards_document)
        dump_json(work / "qc_precheck.json", {"issues": issues, "mode": mode})

        uncertainty = [entry["message"] for entry in issues]
        if not uncertainty:
            uncertainty = ["No known rendering or provenance uncertainty; scope is limited to the supplied local snapshots."]
        else:
            uncertainty.append("Scope is limited to supplied local snapshots; no remote coverage or global novelty assessment was performed.")
        change_log = [
            {"sequence": 1, "event": "partial_result_initialized", "detail": "Explicit unknown contract fields written before rendering."},
            {"sequence": 2, "event": "input_adapted", "detail": f"mode={mode}; records={len(cards)}; annotations={len(annotations)}; annotation_source={annotation_source or 'none'}"},
            {"sequence": 3, "event": "qc_evaluated", "detail": f"errors={sum(i['severity'] == 'error' for i in issues)}; warnings={sum(i['severity'] == 'warning' for i in issues)}"},
        ]
        context = {
            "case_id": case_id, "status": "partial", "sources": sources, "queries": queries,
            "uncertainty": uncertainty, "change_log": change_log, "evidence_cards": public_cards,
            "evidence_cards_document": cards_document, "review_queue": queue["items"],
            "review_queue_document": queue, "coverage": counts, "qc_issues": issues,
            "render_manifest_name": "render_manifest.json", "qc_manifest_name": "qc_manifest.json",
            "evidence_html_name": "evidence_explorer.html", "evidence_markdown_name": "evidence_explorer.md",
            "process_ledger_document": process_ledger, "process_ledger_name": "process_ledger.json",
        }
        cards_have_errors = (not cards) or any(entry["severity"] == "error" and entry.get("evidence_id") for entry in issues)
        resolutions, contract_issues = resolve_contract(fields, contract_map, context, cards_have_errors)
        issues.extend(contract_issues)
        queue = make_review_queue(cards, issues)
        errors = [entry for entry in issues if entry["severity"] == "error"]
        unresolved = any(value["status"] != "resolved" for value in resolutions.values())
        status = "partial" if errors or unresolved else "complete"
        exit_code = 2 if status == "partial" else 0
        uncertainty = [entry["message"] for entry in issues]
        uncertainty.append("Scope is limited to supplied local snapshots; no remote coverage or global novelty assessment was performed.")
        change_log[2]["detail"] = f"errors={len(errors)}; warnings={sum(i['severity'] == 'warning' for i in issues)}"
        change_log.append({"sequence": 4, "event": "artifacts_rendered", "detail": f"status={status}; exit_code={exit_code}"})
        # Refresh every dynamic mapping after final status, queue, uncertainty and change log are known.
        context.update({"status": status, "uncertainty": uncertainty, "change_log": change_log,
                        "qc_issues": issues, "review_queue": queue["items"], "review_queue_document": queue})
        resolutions, _ = resolve_contract(fields, contract_map, context, cards_have_errors)
        for field in resolutions:
            if resolutions[field].get("mapping") == "status":
                if status == "partial":
                    resolutions[field]["status"] = "partial"
                    resolutions[field]["reason"] = "Run is partial because QC or another contract field is unresolved."

        dump_json(output / "evidence_cards.json", cards_document)
        (output / "evidence_explorer.html").write_text(render_html(case_id, mode, public_cards, repo, counts, issues, process_ledger), encoding="utf-8")
        (output / "evidence_explorer.md").write_text(render_markdown(case_id, mode, public_cards, repo, counts, issues, process_ledger), encoding="utf-8")
        (output / "coverage.svg").write_text(render_coverage_svg(case_id, counts), encoding="utf-8")
        dump_json(output / "review_queue.json", queue)
        dump_json(output / "process_ledger.json", process_ledger)
        primary_hashes = output_hashes(output, PRIMARY_OUTPUTS)
        mapping_manifest = {field: {"mapping": value["mapping"], "status": value["status"], "reason": value["reason"]}
                            for field, value in resolutions.items()}
        render_manifest = {
            "schema_version": SCHEMA_VERSION, "case_id": case_id, "input_mode": mode,
            "generator": "scripts/evidence_render.py (Python 3 standard library; offline)",
            "html_regeneration": "Run the same command; evidence_explorer.html is generated from normalized JSON and annotations, never hand-edited.",
            "input_sha256": inputs, "output_sha256": primary_hashes,
            "contract_fields_mapping": mapping_manifest,
            "hash_policy": "Primary artifacts only; manifests and result.json are excluded to avoid recursive hashes.",
        }
        dump_json(output / "render_manifest.json", render_manifest)
        manifest_hashes = output_hashes(output, list(PRIMARY_OUTPUTS) + ["render_manifest.json"])
        qc_doc = qc_manifest_document(case_id, status, issues, resolutions, inputs, manifest_hashes)
        dump_json(output / "qc_manifest.json", qc_doc)
        artifact_hashes = output_hashes(output, list(PRIMARY_OUTPUTS) + ["render_manifest.json", "qc_manifest.json"])

        result = {"case_id": case_id, "status": status, "contract_status": "satisfied" if status == "complete" else "partial",
                  "sources": sources, "uncertainty": uncertainty, "change_log": change_log,
                  "output_contract": resolutions, "artifacts": artifact_hashes,
                  "qc_summary": qc_doc["summary"], "input_mode": mode,
                  "identity_policy": cards_document["identity_policy"],
                  "process_ledger_name": "process_ledger.json", "material_selection": repo.material_selection,
                  "annotation_audit": annotation_audit}
        for field, resolution in resolutions.items():
            if field not in RESERVED_RESULT_KEYS or field in {"case_id", "status", "sources", "uncertainty", "change_log"}:
                if field not in RESERVED_RESULT_KEYS:
                    result[field] = resolution["value"] if resolution["status"] != "unknown" else {
                        "status": "unknown", "value": None, "reason": resolution["reason"]}
        dump_json(output / "result.json", result)
        dump_json(work / "run_state.json", {
            "schema_version": SCHEMA_VERSION, "case_id": case_id, "status": status, "exit_code": exit_code,
            "records": len(cards), "counts": counts, "issues": qc_doc["summary"],
            "annotations_file": annotation_source, "annotations_count": len(annotations),
            "annotation_sources_available": annotation_audit["available_paths"],
            "id_map_file": "work/id_map.json", "process_ledger_file": "process_ledger.json",
            "result_sha256": sha256_file(output / "result.json"),
        })
        return exit_code
    except ContractFailure as exc:
        if repo is not None and repo.case:
            case_id = first_text(repo.case, ("case_id", "id")) or case_id
            result["case_id"] = case_id
        write_failure(output, work, result, str(exc))
        return 3
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        write_failure(output, work, result, f"Rendering failed without a completion claim: {type(exc).__name__}: {exc}")
        return 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="/input/case.json or a case directory; local JSON only")
    parser.add_argument("--work", required=True, help="Writable intermediate directory, normally /app/work")
    parser.add_argument("--output", required=True, help="Final artifact directory, normally /app/output")
    parser.add_argument("--annotations", help="Optional independent screening annotations JSON")
    parser.add_argument("--contract-map", help="Optional output field mapping JSON")
    parser.add_argument("--material", "--active-material", dest="materials", action="append",
                        help="Explicit active material filename; repeat for intentional multi-file selection")
    parser.add_argument("--active-materials", dest="active_materials", nargs="+",
                        help="Explicit active material filenames (overrides case.active_materials)")
    parser.add_argument("--max-input-files", type=int, default=200, help="Maximum discovered JSON files (default: 200)")
    parser.add_argument("--max-input-bytes", type=int, default=50 * 1024 * 1024, help="Maximum total JSON bytes (default: 50 MiB)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return render_run(args)


if __name__ == "__main__":
    sys.exit(main())
