#!/usr/bin/env python3
"""Audit Agent-authored semantics against prepared source text and emit results.

This program deliberately performs no semantic extraction, numerical pooling,
unit conversion, or automatic reconciliation of noncomparable values.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

FIELDS = (
    "research_object",
    "data_source",
    "method",
    "conditions",
    "metrics",
    "conclusions",
    "limitations",
)
IDENTITIES = ("title", "doi", "version_relation")
DIMENSIONS = ("task", "metric", "units", "material", "pollutant", "budget")
RELATIONS = {
    "consistent",
    "partially_consistent",
    "conflicting",
    "not_comparable",
    "insufficient_evidence",
}
COMPARABILITY = {
    "comparable",
    "partially_comparable",
    "not_comparable",
    "insufficient_evidence",
}
KNOWN_KEYS = {
    "caseid": "case_id",
    "status": "status",
    "state": "status",
    "runstatus": "status",
    "resultstatus": "status",
    "sources": "sources",
    "source": "sources",
    "sourcelist": "sources",
    "references": "sources",
    "documents": "sources",
    "uncertainty": "uncertainty",
    "uncertainties": "uncertainty",
    "uncertaintynotes": "uncertainty",
    "unknowns": "uncertainty",
    "changerecords": "change_records",
    "changerecord": "change_records",
    "changes": "change_records",
    "changelog": "change_records",
    "matrix": "matrix",
    "comparisonmatrix": "matrix",
    "comparisontable": "matrix",
    "answer": "matrix",
    "report": "matrix",
    "comparisonreport": "matrix",
    "synthesis": "matrix",
    "mainresult": "matrix",
    "evidence": "evidence",
    "evidenceledger": "evidence",
    "evidenceindex": "evidence",
    "sourceaudit": "source_audit",
    "comparability": "comparability",
    "comparabilitymatrix": "comparability",
    "comparabilityresults": "comparability",
    "conflicts": "conflicts",
    "conflict": "conflicts",
    "contradictions": "conflicts",
    "artifacts": "artifacts",
    "outputfiles": "artifacts",
}


def known_key(key: str) -> str | None:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return KNOWN_KEYS.get(normalized)


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return bool(value)
    return True


def compact(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def md(value: Any) -> str:
    return compact(value).replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def short(value: Any, limit: int = 180) -> str:
    text = compact(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Audit:
    def __init__(self, case_path: Path, workorder_path: Path, corpus_path: Path, ledger_path: Path):
        self.errors: list[dict[str, str]] = []
        self.extra_uncertainty: list[dict[str, Any]] = []
        self.case = self.read(case_path, "case")
        self.workorder = self.read(workorder_path, "workorder")
        self.corpus = self.read(corpus_path, "corpus")
        self.ledger = self.read(ledger_path, "ledger")
        if not isinstance(self.case, dict):
            self.case = {}
            self.error("case_not_object", "case", "case.json must contain an object")
        if not isinstance(self.corpus, dict):
            self.corpus = {}
            self.error("corpus_not_object", "corpus", "prepared-sources.json must contain an object")
        if not isinstance(self.ledger, dict):
            self.ledger = {}
            self.error("ledger_not_object", "ledger", "Agent semantic ledger must contain an object")
        self.case_id = self.case.get("case_id")
        if not isinstance(self.case_id, str) or not self.case_id:
            self.error("missing_case_id", "case.case_id", "A non-empty exact case_id is required")
            self.case_id = ""
        self.corpus_docs = self.corpus.get("documents", [])
        if not isinstance(self.corpus_docs, list):
            self.corpus_docs = []
            self.error("corpus_documents_not_list", "corpus.documents", "Expected a list")
        self.doc_by_id: dict[str, dict[str, Any]] = {}
        self.paragraphs: dict[tuple[str, str], str] = {}
        for index, doc in enumerate(self.corpus_docs):
            path = f"corpus.documents[{index}]"
            if not isinstance(doc, dict):
                self.error("invalid_corpus_document", path, "Expected an object")
                continue
            source_id = doc.get("source_document_id")
            if not isinstance(source_id, str) or not source_id:
                self.error("missing_source_document_id", path, "Exact source_document_id is required")
                continue
            if source_id in self.doc_by_id:
                self.error("duplicate_corpus_source_id", path, source_id)
                continue
            self.doc_by_id[source_id] = doc
            paragraphs = doc.get("paragraphs", [])
            if not isinstance(paragraphs, list):
                self.error("paragraphs_not_list", path + ".paragraphs", "Expected a list")
                continue
            for p_index, paragraph in enumerate(paragraphs):
                if not isinstance(paragraph, dict):
                    continue
                paragraph_id = paragraph.get("paragraph_id")
                text = paragraph.get("text")
                key = (source_id, paragraph_id) if isinstance(paragraph_id, str) else None
                if key is None or not isinstance(text, str):
                    self.error(
                        "invalid_paragraph",
                        f"{path}.paragraphs[{p_index}]",
                        "paragraph_id and text are required",
                    )
                    continue
                if key in self.paragraphs:
                    self.error("duplicate_paragraph_id", path, paragraph_id)
                self.paragraphs[key] = text
            if doc.get("status") != "extracted":
                self.error(
                    "source_extraction_incomplete",
                    path,
                    f"{source_id}: {doc.get('errors', 'not extracted')}",
                )
        for index, message in enumerate(self.corpus.get("errors", [])):
            self.error("prepare_reported_error", f"corpus.errors[{index}]", str(message))
        if not self.doc_by_id:
            self.error("no_sources", "corpus.documents", "No declared source documents available")

    def read(self, path: Path, label: str) -> Any:
        try:
            return load_json(path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.error(f"{label}_read_failed", label, f"{type(exc).__name__}: {exc}")
            return {}

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def validate_quote(self, evidence: Any, path: str, expected_source: str | None = None, allowed_sources: set[str] | None = None) -> str | None:
        if not isinstance(evidence, dict):
            self.error("evidence_not_object", path, "Evidence must be an object")
            return None
        source_id = evidence.get("source_document_id")
        paragraph_id = evidence.get("paragraph_id")
        quote = evidence.get("quote")
        if source_id not in self.doc_by_id:
            self.error("unknown_evidence_source", path + ".source_document_id", short(source_id))
            return None
        if expected_source is not None and source_id != expected_source:
            self.error(
                "source_mismatch",
                path + ".source_document_id",
                f"Expected {expected_source}, got {source_id}",
            )
        if allowed_sources is not None and source_id not in allowed_sources:
            self.error(
                "relation_source_mismatch",
                path + ".source_document_id",
                f"{source_id} is not in the declared relation/comparability set",
            )
        if not isinstance(paragraph_id, str) or not paragraph_id:
            self.error("missing_paragraph_id", path + ".paragraph_id", "Required")
            return source_id
        text = self.paragraphs.get((source_id, paragraph_id))
        if text is None:
            self.error(
                "paragraph_not_found",
                path + ".paragraph_id",
                f"{paragraph_id} does not belong to {source_id}",
            )
            return source_id
        if not isinstance(quote, str) or not quote.strip():
            self.error("missing_quote", path + ".quote", "A non-empty exact continuous quote is required")
            return source_id
        if quote not in text and normalized_text(quote) not in normalized_text(text):
            self.error(
                "quote_mismatch",
                path + ".quote",
                "Quote must be a continuous substring of the cited paragraph (only whitespace may be normalized): "
                + short(quote),
            )
        return source_id

    def validate_evidence_list(
        self,
        value: Any,
        path: str,
        expected_source: str | None = None,
        allowed_sources: set[str] | None = None,
        require: bool = True,
    ) -> list[str]:
        if not isinstance(value, list):
            if require or value is not None:
                self.error("evidence_not_list", path, "Expected a list of evidence objects")
            return []
        if require and not value:
            self.error("missing_evidence", path, "At least one exact quote is required")
        sources: list[str] = []
        for index, evidence in enumerate(value):
            source_id = self.validate_quote(
                evidence, f"{path}[{index}]", expected_source, allowed_sources
            )
            if source_id is not None:
                sources.append(source_id)
        return sources

    def validate_search_scope(self, item: dict[str, Any], path: str) -> None:
        if not isinstance(item.get("search_scope"), str) or not item.get("search_scope", "").strip():
            self.error(
                "missing_search_scope",
                path + ".search_scope",
                "not_reported/unknown/insufficient_evidence requires the sections, pages, tables or paragraphs searched",
            )

    def validate_common_field(self, item: Any, source_id: str, path: str) -> None:
        if not isinstance(item, dict):
            self.error("field_not_object", path, "Expected a field object")
            return
        status = item.get("status")
        if status == "reported":
            if not nonempty(item.get("value")):
                self.error("missing_reported_value", path + ".value", "reported requires a non-empty value")
            self.validate_evidence_list(item.get("evidence"), path + ".evidence", expected_source=source_id)
        elif status == "not_reported":
            if item.get("value") is not None:
                self.error("not_reported_has_value", path + ".value", "not_reported value must be null")
            self.validate_search_scope(item, path)
            if "evidence" in item:
                self.validate_evidence_list(item.get("evidence"), path + ".evidence", expected_source=source_id, require=False)
        else:
            self.error("invalid_field_status", path + ".status", "Use reported or not_reported")

    def validate_identity(self, item: Any, source_id: str, kind: str, path: str) -> None:
        if not isinstance(item, dict):
            self.error("identity_not_object", path, "Expected an identity object")
            return
        status = item.get("status")
        if status == "unknown":
            if item.get("value") is not None:
                self.error("unknown_has_value", path + ".value", "unknown value must be null")
            self.validate_search_scope(item, path)
            return
        if status != "reported":
            self.error("invalid_identity_status", path + ".status", "Use reported or unknown")
            return
        if not nonempty(item.get("value")):
            self.error("missing_identity_value", path + ".value", "reported requires a value")
        if kind in {"title", "doi"}:
            self.validate_evidence_list(item.get("evidence"), path + ".evidence", expected_source=source_id)
        else:
            sources = self.validate_evidence_list(item.get("evidence"), path + ".evidence")
            if source_id not in sources:
                self.error(
                    "version_relation_missing_own_evidence",
                    path + ".evidence",
                    "A reported version relation needs at least one quote from its own document; other versions may also be cited",
                )

    def validate_documents(self) -> list[dict[str, Any]]:
        documents = self.ledger.get("documents")
        if not isinstance(documents, list):
            self.error("ledger_documents_not_list", "ledger.documents", "Expected a list")
            return []
        ledger_by_id: dict[str, dict[str, Any]] = {}
        for index, doc in enumerate(documents):
            path = f"ledger.documents[{index}]"
            if not isinstance(doc, dict):
                self.error("ledger_document_not_object", path, "Expected an object")
                continue
            source_id = doc.get("source_document_id")
            if not isinstance(source_id, str) or source_id not in self.doc_by_id:
                self.error("unknown_ledger_source", path + ".source_document_id", short(source_id))
                continue
            if source_id in ledger_by_id:
                self.error("duplicate_ledger_source", path, source_id)
                continue
            ledger_by_id[source_id] = doc
            identity = doc.get("identity")
            if not isinstance(identity, dict):
                self.error("missing_identity", path + ".identity", "title, doi and version_relation are required")
                identity = {}
            for kind in IDENTITIES:
                self.validate_identity(identity.get(kind), source_id, kind, f"{path}.identity.{kind}")
            fields = doc.get("fields")
            if not isinstance(fields, dict):
                self.error("missing_fields", path + ".fields", "All seven common fields are required")
                fields = {}
            for field in FIELDS:
                if field not in fields:
                    self.error("missing_field", f"{path}.fields.{field}", "Required common field is absent")
                    continue
                self.validate_common_field(fields[field], source_id, f"{path}.fields.{field}")
        for source_id in sorted(set(self.doc_by_id) - set(ledger_by_id)):
            self.error("missing_ledger_document", "ledger.documents", f"No semantic record for {source_id}")
        return documents

    def validate_relation_set(self, relations: Any) -> None:
        if not isinstance(relations, list):
            self.error("relations_not_list", "ledger.relations", "Expected a list (empty is allowed only if no relation claim is made)")
            return
        for index, relation in enumerate(relations):
            path = f"ledger.relations[{index}]"
            if not isinstance(relation, dict):
                self.error("relation_not_object", path, "Expected an object")
                continue
            source_ids = relation.get("source_document_ids")
            if (
                not isinstance(source_ids, list)
                or len(source_ids) < 2
                or any(not isinstance(source_id, str) for source_id in source_ids)
                or len(set(source_ids)) != len(source_ids)
                or any(source_id not in self.doc_by_id for source_id in source_ids)
            ):
                self.error("invalid_relation_sources", path + ".source_document_ids", "Use at least two distinct declared source_document_id values")
                source_ids = []
            relation_kind = relation.get("relation")
            if relation_kind not in RELATIONS:
                self.error("invalid_relation", path + ".relation", f"Allowed: {sorted(RELATIONS)}")
            if not nonempty(relation.get("statement")):
                self.error("missing_relation_statement", path + ".statement", "Required")
            allowed = set(source_ids)
            evidence_sources = self.validate_evidence_list(
                relation.get("evidence"), path + ".evidence", allowed_sources=allowed, require=relation_kind != "insufficient_evidence"
            )
            if relation_kind == "insufficient_evidence":
                self.validate_search_scope(relation, path)
            else:
                for source_id in source_ids:
                    if source_id not in evidence_sources:
                        self.error("relation_source_not_evidenced", path + ".evidence", f"Missing quote for {source_id}")

    def validate_comparability(self) -> None:
        comparability = self.ledger.get("comparability")
        if not isinstance(comparability, dict):
            self.error("missing_comparability", "ledger.comparability", "All six dimensions are required")
            return
        all_sources = set(self.doc_by_id)
        for extra_dimension in sorted(set(comparability) - set(DIMENSIONS)):
            self.error(
                "extra_comparability_dimension",
                f"ledger.comparability.{extra_dimension}",
                "Only task, metric, units, material, pollutant and budget are permitted comparison gates",
            )
        for dimension in DIMENSIONS:
            path = f"ledger.comparability.{dimension}"
            item = comparability.get(dimension)
            if not isinstance(item, dict):
                self.error("missing_comparability_dimension", path, "Required")
                continue
            status = item.get("status")
            if status not in COMPARABILITY:
                self.error("invalid_comparability_status", path + ".status", f"Allowed: {sorted(COMPARABILITY)}")
            if not nonempty(item.get("rationale")):
                self.error("missing_comparability_rationale", path + ".rationale", "Required")
            source_ids = item.get("source_document_ids")
            if (
                not isinstance(source_ids, list)
                or any(not isinstance(source_id, str) for source_id in source_ids)
                or set(source_ids) != all_sources
                or len(source_ids) != len(all_sources)
            ):
                self.error("comparability_scope_mismatch", path + ".source_document_ids", "Must explicitly cover every declared document exactly once")
                source_ids = []
            evidence_sources = self.validate_evidence_list(
                item.get("evidence"), path + ".evidence", allowed_sources=set(source_ids), require=status != "insufficient_evidence"
            )
            if status == "insufficient_evidence":
                self.validate_search_scope(item, path)
            else:
                for source_id in source_ids:
                    if source_id not in evidence_sources:
                        self.error("comparability_source_not_evidenced", path + ".evidence", f"Missing quote for {source_id}")

    def run(self) -> None:
        if self.ledger.get("case_id") != self.case_id:
            self.error("ledger_case_id_mismatch", "ledger.case_id", f"Expected exact case_id {self.case_id!r}")
        self.validate_documents()
        self.validate_relation_set(self.ledger.get("relations"))
        self.validate_comparability()
        if "output_contract" not in self.case:
            self.error("missing_output_contract", "case.output_contract", "Original output_contract is required")

    def uncertainty(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for doc in self.ledger.get("documents", []) if isinstance(self.ledger.get("documents"), list) else []:
            if not isinstance(doc, dict):
                continue
            source_id = doc.get("source_document_id")
            fields = doc.get("fields", {}) if isinstance(doc.get("fields"), dict) else {}
            for field in FIELDS:
                item = fields.get(field)
                if isinstance(item, dict) and item.get("status") == "not_reported":
                    items.append({
                        "kind": "not_reported",
                        "source_document_id": source_id,
                        "field": field,
                        "message": item.get("search_scope", "Search scope missing"),
                    })
            identity = doc.get("identity", {}) if isinstance(doc.get("identity"), dict) else {}
            for kind in IDENTITIES:
                item = identity.get(kind)
                if isinstance(item, dict) and item.get("status") == "unknown":
                    items.append({
                        "kind": "identity_unknown",
                        "source_document_id": source_id,
                        "field": kind,
                        "message": item.get("search_scope", "Search scope missing"),
                    })
        comparability = self.ledger.get("comparability", {})
        if isinstance(comparability, dict):
            for dimension in DIMENSIONS:
                item = comparability.get(dimension)
                if isinstance(item, dict) and item.get("status") == "insufficient_evidence":
                    items.append({"kind": "insufficient_evidence", "field": dimension, "message": item.get("rationale", "")})
        for relation in self.ledger.get("relations", []) if isinstance(self.ledger.get("relations"), list) else []:
            if isinstance(relation, dict) and relation.get("relation") == "insufficient_evidence":
                items.append({"kind": "insufficient_evidence", "field": relation.get("topic", "relation"), "message": relation.get("statement", "")})
        for source_id, doc in self.doc_by_id.items():
            recovery = doc.get("recovery")
            if isinstance(recovery, dict):
                items.append({
                    "kind": "source_recovered",
                    "source_document_id": source_id,
                    "message": "Quotations come from an Agent OCR/render transcript; check them against the original pages. "
                    + str(recovery.get("note", "")),
                })
        for error in self.errors:
            items.append({"kind": "validation_error", "field": error["path"], "message": f"{error['code']}: {error['message']}"})
        items.extend(self.extra_uncertainty)
        return items

    def sources(self) -> list[dict[str, Any]]:
        ledger_docs = {
            doc.get("source_document_id"): doc
            for doc in self.ledger.get("documents", [])
            if isinstance(doc, dict) and isinstance(doc.get("source_document_id"), str)
        } if isinstance(self.ledger.get("documents"), list) else {}
        result = []
        for source_id, doc in self.doc_by_id.items():
            result.append({
                "source_document_id": source_id,
                "source_path": doc.get("source_path"),
                "sha256": doc.get("sha256"),
                "extraction_status": doc.get("status"),
                "paragraph_count": len(doc.get("paragraphs", [])) if isinstance(doc.get("paragraphs"), list) else 0,
                "recovery": doc.get("recovery"),
                "identity": ledger_docs.get(source_id, {}).get("identity", {}),
            })
        return result

    def flattened_evidence(self) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []

        def add(evidence: Any, location: str, source_hint: str | None = None) -> None:
            if not isinstance(evidence, list):
                return
            for item in evidence:
                if isinstance(item, dict):
                    output.append({
                        "location": location,
                        "source_document_id": item.get("source_document_id", source_hint),
                        "paragraph_id": item.get("paragraph_id"),
                        "quote": item.get("quote"),
                    })

        documents = self.ledger.get("documents", []) if isinstance(self.ledger.get("documents"), list) else []
        for index, doc in enumerate(documents):
            if not isinstance(doc, dict):
                continue
            source_id = doc.get("source_document_id")
            fields = doc.get("fields", {}) if isinstance(doc.get("fields"), dict) else {}
            for field in FIELDS:
                item = fields.get(field)
                if isinstance(item, dict):
                    add(item.get("evidence"), f"documents[{index}].fields.{field}", source_id)
            identity = doc.get("identity", {}) if isinstance(doc.get("identity"), dict) else {}
            for kind in IDENTITIES:
                item = identity.get(kind)
                if isinstance(item, dict):
                    add(item.get("evidence"), f"documents[{index}].identity.{kind}", source_id)
        relations = self.ledger.get("relations", []) if isinstance(self.ledger.get("relations"), list) else []
        for index, relation in enumerate(relations):
            if isinstance(relation, dict):
                add(relation.get("evidence"), f"relations[{index}]")
        comparability = self.ledger.get("comparability", {})
        if isinstance(comparability, dict):
            for dimension in DIMENSIONS:
                item = comparability.get(dimension)
                if isinstance(item, dict):
                    add(item.get("evidence"), f"comparability.{dimension}")
        return output

    def canonical(self) -> dict[str, Any]:
        documents = self.ledger.get("documents", []) if isinstance(self.ledger.get("documents"), list) else []
        relations = self.ledger.get("relations", []) if isinstance(self.ledger.get("relations"), list) else []
        raw_comparability = self.ledger.get("comparability", {}) if isinstance(self.ledger.get("comparability"), dict) else {}
        comparability = {dimension: raw_comparability.get(dimension) for dimension in DIMENSIONS}
        matrix = {"documents": documents, "relations": relations}
        conflicts: list[dict[str, Any]] = []
        for index, relation in enumerate(relations):
            if isinstance(relation, dict) and relation.get("relation") == "conflicting":
                conflicts.append({"kind": "relation", "index": index, "detail": relation})
        for dimension in DIMENSIONS:
            item = comparability.get(dimension)
            if isinstance(item, dict) and item.get("status") == "not_comparable":
                conflicts.append({"kind": "comparability", "dimension": dimension, "detail": item})
        return {
            "case_id": self.case_id,
            "status": "partial" if self.errors or self.extra_uncertainty else "success",
            "sources": self.sources(),
            "uncertainty": self.uncertainty(),
            "change_records": [
                {"sequence": 1, "action": "source_manifest_loaded", "detail": "Used declared IDs, SHA256 values and prepared paragraph anchors; did not infer identities from filenames."},
                {"sequence": 2, "action": "agent_semantics_audited", "detail": "Checked seven fields, identities, relations, six comparability dimensions and every supplied quote."},
                {"sequence": 3, "action": "artifacts_rendered", "detail": "Wrote comparison-matrix.md, source-audit.md, evidence-ledger.json and result.json without numerical pooling."},
            ],
            "matrix": matrix,
            "evidence": self.flattened_evidence(),
            "source_audit": "source-audit.md",
            "comparability": comparability,
            "conflicts": conflicts,
            "artifacts": [
                "comparison-matrix.md",
                "source-audit.md",
                "evidence-ledger.json",
                "result.json",
            ],
        }


def template_type(template: Any) -> Any:
    if isinstance(template, dict) and "type" in template and set(template).intersection({"type", "properties", "items", "required"}):
        return template.get("type")
    if isinstance(template, str):
        return "string"
    if isinstance(template, list):
        return "array"
    if isinstance(template, dict):
        return "object"
    if isinstance(template, bool):
        return "boolean"
    if isinstance(template, (int, float)):
        return "number"
    return "null"


def empty_for(template: Any) -> Any:
    kind = template_type(template)
    return {
        "string": "",
        "array": [],
        "object": {},
        "boolean": False,
        "number": None,
        "integer": None,
        "null": None,
    }.get(kind, None)


def coerce(value: Any, template: Any) -> Any:
    kind = template_type(template)
    if kind == "string" and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if kind == "array" and not isinstance(value, list):
        return [value]
    if kind == "object" and not isinstance(value, dict):
        return {"items": value}
    if kind in {"number", "integer"} and not isinstance(value, (int, float)):
        return None
    if kind == "boolean" and not isinstance(value, bool):
        return bool(value)
    if kind == "null":
        return value
    return value


def contract_items(contract: Any) -> tuple[list[tuple[str, Any]], bool]:
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict) and (
        contract.get("type") == "object" or "required" in contract
    ):
        return list(contract["properties"].items()), True
    if isinstance(contract, dict):
        return list(contract.items()), False
    if isinstance(contract, list) and all(isinstance(item, str) for item in contract):
        return [(item, None) for item in contract], False
    return [], False


def build_result(audit: Audit) -> dict[str, Any]:
    contract = audit.case.get("output_contract")
    items, _ = contract_items(contract)
    if not items:
        audit.error("invalid_output_contract", "case.output_contract", "Expected a key/template object, JSON-schema object, or list of keys")
    canonical = audit.canonical()
    # Unknown keys are honest blanks and make the result partial, but are not evidence-validation failures.
    unknown = [key for key, _ in items if known_key(key) is None]
    if unknown:
        audit.extra_uncertainty.append({
            "kind": "unmapped_output_contract_keys",
            "field": ",".join(unknown),
            "message": "No defensible mapping; values left empty according to their template types. Extend the explicit mapping only with evidence.",
        })
        canonical = audit.canonical()
    result: dict[str, Any] = dict(canonical)
    artifact_strings = {
        "matrix": "comparison-matrix.md",
        "evidence": "evidence-ledger.json",
        "source_audit": "source-audit.md",
        "comparability": "comparison-matrix.md",
        "conflicts": "comparison-matrix.md",
    }
    for key, template in items:
        canonical_key = known_key(key)
        if canonical_key is None:
            result[key] = empty_for(template)
        elif template_type(template) == "string" and canonical_key in artifact_strings:
            result[key] = artifact_strings[canonical_key]
        else:
            result[key] = coerce(canonical[canonical_key], template)
    if "case_id" not in result:
        result["case_id"] = audit.case_id
    return result


def render_matrix(audit: Audit) -> str:
    documents = [doc for doc in audit.ledger.get("documents", []) if isinstance(doc, dict)] if isinstance(audit.ledger.get("documents"), list) else []
    ids = [doc.get("source_document_id", "<missing>") for doc in documents]
    lines = [
        "# Common-field comparison matrix",
        "",
        f"Case: `{audit.case_id}`",
        "",
        "Values are Agent-authored semantic readings audited against exact paragraph quotes. No pooled or converted quantitative result is calculated.",
        "",
        "## Source identity",
        "",
        "| Identity | " + " | ".join(md(value) for value in ids) + " |",
        "|---|" + "---|" * len(ids),
    ]
    for kind in IDENTITIES:
        cells = []
        for doc in documents:
            item = doc.get("identity", {}).get(kind, {}) if isinstance(doc.get("identity"), dict) else {}
            cells.append(f"{item.get('status', 'missing')}: {compact(item.get('value'))}")
        lines.append(f"| {kind} | " + " | ".join(md(cell) for cell in cells) + " |")
    lines.extend(["", "## Seven common fields", "", "| Field | " + " | ".join(md(value) for value in ids) + " |", "|---|" + "---|" * len(ids)])
    for field in FIELDS:
        cells = []
        for doc in documents:
            fields = doc.get("fields", {}) if isinstance(doc.get("fields"), dict) else {}
            item = fields.get(field, {})
            if not isinstance(item, dict):
                cells.append("missing")
                continue
            refs = []
            for evidence in item.get("evidence", []) if isinstance(item.get("evidence"), list) else []:
                if isinstance(evidence, dict):
                    refs.append(f"{evidence.get('source_document_id')}@{evidence.get('paragraph_id')}")
            text = f"{item.get('status', 'missing')}: {compact(item.get('value'))}"
            if refs:
                text += " [" + "; ".join(refs) + "]"
            if item.get("status") == "not_reported":
                text += "; search_scope: " + str(item.get("search_scope", ""))
            cells.append(text)
        lines.append(f"| {field} | " + " | ".join(md(cell) for cell in cells) + " |")
    lines.extend(["", "## Cross-document relations", "", "| Topic | Sources | Relation | Statement |", "|---|---|---|---|"])
    relations = audit.ledger.get("relations", []) if isinstance(audit.ledger.get("relations"), list) else []
    for relation in relations:
        if isinstance(relation, dict):
            lines.append(f"| {md(relation.get('topic'))} | {md(relation.get('source_document_ids'))} | {md(relation.get('relation'))} | {md(relation.get('statement'))} |")
    lines.extend(["", "## Six comparability dimensions (independent; never collapsed into a score)", "", "| Dimension | Status | Rationale |", "|---|---|---|"])
    comparability = audit.ledger.get("comparability", {}) if isinstance(audit.ledger.get("comparability"), dict) else {}
    for dimension in DIMENSIONS:
        item = comparability.get(dimension, {})
        lines.append(f"| {dimension} | {md(item.get('status') if isinstance(item, dict) else 'missing')} | {md(item.get('rationale') if isinstance(item, dict) else '')} |")
    return "\n".join(lines) + "\n"


def render_source_audit(audit: Audit) -> str:
    status = "failed" if audit.errors else "passed"
    lines = [
        "# Source and evidence audit",
        "",
        f"Case: `{audit.case_id}`  ",
        f"Validation: **{status}**  ",
        f"Errors: **{len(audit.errors)}**",
        "",
        "## Declared sources",
        "",
        "| source_document_id | source_path | SHA256 | Extraction | Paragraphs |",
        "|---|---|---|---|---:|",
    ]
    for source_id, doc in audit.doc_by_id.items():
        paragraphs = doc.get("paragraphs", []) if isinstance(doc.get("paragraphs"), list) else []
        lines.append(f"| {md(source_id)} | {md(doc.get('source_path'))} | `{md(doc.get('sha256'))}` | {md(doc.get('status'))} | {len(paragraphs)} |")
        if isinstance(doc.get("recovery"), dict):
            lines.append(f"| {md(source_id)} recovery | Agent OCR/render transcript | original SHA256 retained | recovered; original-page check required | {len(paragraphs)} |")
    lines.extend(["", "## Preparation diagnostics", ""])
    for key in ("errors", "unbound_files", "missing_declared_files", "unsupported_files"):
        lines.append(f"- `{key}`: {md(audit.corpus.get(key, []))}")
    lines.extend(["", "## Validation findings", ""])
    if audit.errors:
        for error in audit.errors:
            lines.append(f"- **{md(error['code'])}** at `{md(error['path'])}`: {md(error['message'])}")
    else:
        lines.append("- No validation errors. Every required reported value has a continuous quote in its declared source paragraph.")
    lines.extend([
        "",
        "## Handoff boundary",
        "",
        "The official DeepSeek Harness Agent, not these scripts, performs semantic reading and writes the semantic ledger. Failures above identify the exact ledger path to repair. A partial result is emitted even when validation fails.",
        "",
    ])
    return "\n".join(lines)


def emit(audit: Audit, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    result = build_result(audit)
    # build_result can add contract errors; regenerate once so status/uncertainty include them.
    if result.get("status") == "success" and audit.errors:
        result["status"] = "partial"
    validation_status = "failed" if audit.errors else ("passed_with_uncertainty" if audit.extra_uncertainty else "passed")
    ledger_output = {
        "schema_version": "evidence-integrity-ledger-v1",
        "case_id": audit.case_id,
        "validation": {"status": validation_status, "errors": audit.errors},
        "source_integrity": audit.sources(),
        "documents": audit.ledger.get("documents", []),
        "relations": audit.ledger.get("relations", []),
        "comparability": {
            dimension: audit.ledger.get("comparability", {}).get(dimension)
            if isinstance(audit.ledger.get("comparability"), dict) else None
            for dimension in DIMENSIONS
        },
    }
    dump_json(output_dir / "evidence-ledger.json", ledger_output)
    dump_json(output_dir / "result.json", result)
    (output_dir / "comparison-matrix.md").write_text(render_matrix(audit), encoding="utf-8")
    (output_dir / "source-audit.md").write_text(render_source_audit(audit), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--workorder", required=True, type=Path)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        audit = Audit(args.case, args.workorder, args.corpus, args.ledger)
        audit.run()
        result = emit(audit, args.output_dir)
    except Exception as exc:
        # Last-resort handoff: preserve the exact case_id when it can still be read.
        case_id = ""
        contract: Any = {}
        try:
            case = load_json(args.case)
            if isinstance(case, dict):
                case_id = case.get("case_id", "") if isinstance(case.get("case_id", ""), str) else ""
                contract = case.get("output_contract", {})
        except Exception:
            pass
        diagnostic = {"code": "audit_unhandled_error", "path": "audit", "message": f"{type(exc).__name__}: {exc}"}
        result = {
            "case_id": case_id,
            "status": "partial",
            "sources": [],
            "uncertainty": [{"kind": "validation_error", "field": "audit", "message": diagnostic["message"]}],
            "change_records": [],
            "matrix": {},
            "evidence": [],
            "comparability": {},
            "conflicts": [],
        }
        for key, template in contract_items(contract)[0]:
            if key not in result:
                result[key] = empty_for(template)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        dump_json(args.output_dir / "result.json", result)
        dump_json(args.output_dir / "evidence-ledger.json", {"schema_version": "evidence-integrity-ledger-v1", "case_id": case_id, "validation": {"status": "failed", "errors": [diagnostic]}, "documents": [], "relations": [], "comparability": {}})
        (args.output_dir / "comparison-matrix.md").write_text(f"# Comparison unavailable\n\nCase: `{case_id}`\n\nValidation failed before matrix rendering; see source-audit.md.\n", encoding="utf-8")
        (args.output_dir / "source-audit.md").write_text(f"# Source audit failed\n\n- **{diagnostic['code']}**: {diagnostic['message']}\n", encoding="utf-8")
        print(f"ERROR: {diagnostic['message']}", file=sys.stderr)
        return 2
    print(f"audit status={result.get('status')} validation_errors={len(audit.errors)} output={args.output_dir}")
    for error in audit.errors:
        print(f"ERROR: {error['code']} at {error['path']}: {error['message']}", file=sys.stderr)
    return 2 if audit.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
