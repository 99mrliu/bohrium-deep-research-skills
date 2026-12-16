#!/usr/bin/env python3
"""Evidence-span compiler and runtime CLI for slide-source-provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
REQUIRED = ("case_id", "status", "summary", "artifacts", "evidence_map", "sources", "uncertainty", "change_log")
NUMBER_RE = re.compile(r"[+\-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][+\-]?\d+)?\s*%?")
REF_RE = re.compile(r"\b(fig(?:ure)?|table)\s*\.?\s*([ivxlcdm]+|[0-9]+[a-z]?)|(?<![\w])(图|表)\s*([ivxlcdm]+|[0-9]+[a-z]?)", re.I)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text))).strip()


def canon_number(token: str) -> str:
    return norm(token).replace(",", "").replace(" ", "").replace("−", "-").replace("–", "-")


def numbers(text: str) -> list[str]:
    return [canon_number(m.group(0)) for m in NUMBER_RE.finditer(norm(text))]


def refs(text: str) -> list[tuple[str, str]]:
    out = []
    for match in REF_RE.finditer(norm(text)):
        raw_kind = match.group(1) or match.group(3)
        ident = match.group(2) or match.group(4)
        kind = "table" if raw_kind.lower() in {"table", "表"} else "figure"
        out.append((kind, ("Table " if kind == "table" else "Figure ") + ident.upper()))
    return out


def safe_relative(value: str) -> str:
    p = Path(value)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError("source paths must be relative to the input directory and may not contain '..'")
    return p.as_posix()


def declarations(case: dict[str, Any]) -> list[dict[str, Any]]:
    contract = case.get("output_contract") or {}
    fields = contract.get("fields", []) if isinstance(contract, dict) else []
    if isinstance(fields, dict):
        fields = [dict(v, name=k) if isinstance(v, dict) else {"name": k, "type": v} for k, v in fields.items()]
    result = []
    if isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                result.append({"name": item, "type": "string"})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("key") or item.get("id") or item.get("field")
                if name:
                    result.append(dict(item, name=str(name)))
    return result


def placeholder(field: dict[str, Any]) -> Any:
    if "default" in field:
        return field["default"]
    typ = str(field.get("type", "string")).lower()
    if typ in {"array", "list"}:
        return []
    if typ in {"object", "dict"}:
        return {}
    if typ in {"number", "integer", "boolean", "null"}:
        return None
    return "PENDING: finish has not produced this contract field"


def base_result(case: dict[str, Any], status: str, summary: str) -> dict[str, Any]:
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    result: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "summary": summary,
        "artifacts": [],
        "evidence_map": {},
        "sources": [],
        "uncertainty": [],
        "change_log": [],
    }
    for field in declarations(case):
        result.setdefault(field["name"], placeholder(field))
    return result


def artifact(path: Path, output: Path, name: str | None = None) -> dict[str, Any]:
    return {
        "name": name or path.name,
        "path": path.relative_to(output).as_posix(),
        "sha256": sha256(path),
        "bytes": path.stat().st_size,
    }


def add_artifacts(result: dict[str, Any], output: Path, paths: list[Path]) -> None:
    existing = {a.get("path") for a in result["artifacts"] if isinstance(a, dict)}
    for path in paths:
        if path.exists() and path.is_file():
            a = artifact(path, output)
            if a["path"] not in existing:
                result["artifacts"].append(a)
                existing.add(a["path"])


def source_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix in {".pptx", ".potx"}:
        return "pptx"
    if suffix in {".csv", ".tsv"}:
        return "csv"
    if suffix in TEXT_SUFFIXES:
        return "text"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    return "other"


def extract_pages(path: Path, kind: str) -> list[str]:
    if kind == "pdf":
        import fitz
        with fitz.open(path) as doc:
            return [page.get_text("text") for page in doc]
    if kind == "pptx":
        from pptx import Presentation
        prs = Presentation(str(path))
        pages = []
        for slide in prs.slides:
            chunks = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    chunks.append(shape.text)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        chunks.extend(cell.text for cell in row.cells)
            pages.append("\n".join(chunks))
        return pages
    if kind in {"text", "csv"}:
        return [path.read_text(encoding="utf-8-sig")]
    if kind == "image":
        return [""]
    return []


def prepare(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    case = load_json(case_path)
    result = base_result(case, "partial", "Source index written; deck_spec.json and final deck are pending.")
    if result["case_id"] == "unknown-case":
        result["uncertainty"].append("case.json had neither case_id nor id; the explicit fallback 'unknown-case' is used.")
    result["change_log"].append({"sequence": 1, "action": "prepare", "status": "started", "details": "Indexing actual input bytes; no content claims created."})
    # Persist the contract-complete partial before any expensive or fallible extraction.
    write_json(output / "result.json", result)
    records = []
    page_dir = work / "pages"
    page_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(p for p in input_dir.rglob("*") if p.is_file() and not p.is_symlink()):
        rel = path.relative_to(input_dir).as_posix()
        kind = source_kind(path)
        record: dict[str, Any] = {
            "source_path": rel,
            "sha256": sha256(path),
            "bytes": path.stat().st_size,
            "kind": kind,
            "role": "task" if rel in {"case.json", "task.md"} else ("template" if path.suffix.lower() in {".pptx", ".potx"} else "material"),
            "indexed": False,
            "pages": 0,
        }
        try:
            pages = extract_pages(path, kind)
            record["pages"] = len(pages)
            record["characters"] = sum(len(p) for p in pages)
            record["indexed"] = kind in {"pdf", "pptx", "text", "csv"}
            if pages:
                page_file = page_dir / (record["sha256"][:20] + ".json")
                write_json(page_file, {"source_path": rel, "sha256": record["sha256"], "pages": pages})
                record["page_index"] = page_file.relative_to(work).as_posix()
            if kind == "image":
                from PIL import Image
                with Image.open(path) as im:
                    record["pixel_size"] = list(im.size)
        except Exception as exc:
            record["index_error"] = f"{type(exc).__name__}: {exc}"
            result["uncertainty"].append(f"Could not index {rel}: {record['index_error']}")
        records.append(record)
    synthetic = bool(case.get("synthetic") or case.get("metadata", {}).get("synthetic"))
    inventory = {
        "schema_version": "1.0",
        "synthetic": synthetic,
        "hash_algorithm": "SHA256",
        "path_base": "input directory; all source_path values are relative",
        "sources": records,
    }
    inventory_path = output / "source_inventory.json"
    write_json(inventory_path, inventory)
    result["sources"] = [{k: r[k] for k in ("source_path", "sha256", "kind", "pages", "indexed")} for r in records]
    result["artifacts"] = [artifact(inventory_path, output)]
    templates = [r["source_path"] for r in records if r["role"] == "template" and not r.get("index_error")]
    spec_template = {
        "case_id": result["case_id"],
        "synthetic": synthetic,
        "template_path": templates[0] if len(templates) == 1 else "CHOOSE_AN_INPUT_TEMPLATE.pptx",
        "slides": [],
        "_instructions": "Copy this file to deck_spec.json. Follow references/deck_spec.schema.json and evidence_contract.md; every factual title/assertion needs exact page-local evidence."
    }
    write_json(work / "deck_spec.template.json", spec_template)
    state = {"input_dir": str(input_dir), "output_dir": str(output), "case_path": str(case_path), "inventory": inventory}
    write_json(work / "prepare_state.json", state)
    result["summary"] = f"Indexed {len(records)} input files. Write {work / 'deck_spec.json'}, then run finish."
    result["change_log"].append({"sequence": 2, "action": "prepare", "status": "completed", "details": f"Indexed {len(records)} files; source_inventory.json and early partial result.json saved."})
    write_json(output / "result.json", result)
    print(json.dumps({"status": "partial", "sources": len(records), "work": str(work), "output": str(output)}, ensure_ascii=False))
    return 0


class Validator:
    def __init__(self, work: Path, inventory: dict[str, Any]):
        self.work = work
        self.records = {r["source_path"]: r for r in inventory["sources"]}
        self.page_cache: dict[str, list[str]] = {}
        self.issues: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []
        self.evidence_map: dict[str, list[dict[str, Any]]] = {}
        self.has_unverified = False

    def error(self, claim_id: str, code: str, message: str) -> None:
        self.issues.append({"claim_id": claim_id, "code": code, "message": message})

    def pages(self, source_path: str) -> list[str]:
        if source_path not in self.page_cache:
            record = self.records[source_path]
            index = record.get("page_index")
            self.page_cache[source_path] = load_json(self.work / index)["pages"] if index else []
        return self.page_cache[source_path]

    def check_evidence(self, claim_id: str, evidence: Any) -> dict[str, Any] | None:
        if not isinstance(evidence, dict):
            self.error(claim_id, "EVIDENCE_SHAPE", "evidence entries must be objects")
            return None
        try:
            source_path = safe_relative(str(evidence.get("source_path", "")))
        except ValueError as exc:
            self.error(claim_id, "SOURCE_PATH", str(exc))
            return None
        if source_path not in self.records:
            self.error(claim_id, "SOURCE_MISSING", f"source is not in the actual input inventory: {source_path}")
            return None
        try:
            page = int(evidence.get("page"))
        except (TypeError, ValueError):
            self.error(claim_id, "PAGE_TYPE", "page must be a 1-based integer")
            return None
        pages = self.pages(source_path)
        if page < 1 or page > len(pages):
            self.error(claim_id, "PAGE_RANGE", f"page {page} is outside 1..{len(pages)} for {source_path}")
            return None
        quote = evidence.get("quote")
        if not isinstance(quote, str) or not norm(quote):
            self.error(claim_id, "QUOTE_EMPTY", "an exact non-empty quote is required")
            return None
        if norm(quote) not in norm(pages[page - 1]):
            self.error(claim_id, "QUOTE_MISMATCH", f"quote is not an exact normalized-whitespace span of {source_path} page {page}")
            return None
        clean = dict(evidence)
        clean.update({"source_path": source_path, "page": page, "quote": quote})
        clean.setdefault("kind", "text")
        return clean

    def check_claim(self, slide_id: str, claim: dict[str, Any], implicit_title: bool = False) -> None:
        claim_id = str(claim.get("id") or f"{slide_id}::title")
        text = claim.get("text", "")
        if not isinstance(text, str) or not norm(text):
            self.error(claim_id, "CLAIM_TEXT", "claim text must be non-empty")
            return
        status = str(claim.get("verification", "verified"))
        if status not in {"verified", "unverified"}:
            self.error(claim_id, "VERIFICATION_VALUE", "verification must be verified or unverified")
            status = "unverified"
        excluded = bool(claim.get("exclude", False))
        structural = bool(claim.get("structural", False))
        if structural:
            if numbers(text) or refs(text):
                self.error(claim_id, "STRUCTURAL_FACT", "a structural title cannot contain numbers or figure/table references")
            self.claims.append({"id": claim_id, "slide_id": slide_id, "text": text, "status": "structural", "evidence": [], "implicit_title": implicit_title})
            return
        if excluded:
            self.claims.append({"id": claim_id, "slide_id": slide_id, "text": text, "status": "excluded", "reason": claim.get("reason", "excluded by deck spec"), "evidence": []})
            return
        if status == "unverified":
            self.has_unverified = True
            if not norm(claim.get("reason", "")):
                self.error(claim_id, "UNVERIFIED_REASON", "unverified claims require an explicit reason")
        raw_evidence = claim.get("evidence", [])
        if not isinstance(raw_evidence, list):
            self.error(claim_id, "EVIDENCE_LIST", "evidence must be a list")
            raw_evidence = []
        if status == "verified" and not raw_evidence:
            self.error(claim_id, "EVIDENCE_REQUIRED", "verified content assertions require at least one evidence object")
        checked = [e for e in (self.check_evidence(claim_id, item) for item in raw_evidence) if e]
        own_numbers = set(numbers(" ".join(e["quote"] for e in checked)))
        if status == "verified":
            for token in numbers(text):
                if token not in own_numbers:
                    self.error(claim_id, "NUMERIC_NOT_IN_OWN_QUOTE", f"numeric token '{token}' is absent from this assertion's own supporting quote(s)")
            for kind, ref in refs(text):
                if not any(e.get("kind") == kind and norm(e.get("ref", "")).casefold() == ref.casefold() for e in checked):
                    self.error(claim_id, "REFERENCE_EVIDENCE", f"{ref} needs same-claim evidence with kind '{kind}' and ref '{ref}'")
        kind = str(claim.get("kind", "content"))
        if status == "verified" and kind in {"figure", "table"} and not any(e.get("kind") == kind for e in checked):
            self.error(claim_id, "KIND_EVIDENCE", f"a {kind} assertion requires evidence of kind {kind}")
        entry = {
            "id": claim_id,
            "slide_id": slide_id,
            "text": text,
            "kind": kind,
            "status": status,
            "reason": claim.get("reason") if status == "unverified" else None,
            "evidence": checked,
            "numeric_tokens": numbers(text),
            "references": [r[1] for r in refs(text)],
            "implicit_title": implicit_title,
        }
        self.claims.append(entry)
        self.evidence_map.setdefault(slide_id, []).append({
            "claim_id": claim_id,
            "status": status,
            "evidence": [{"source_path": e["source_path"], "page": e["page"], "quote": e["quote"], "kind": e.get("kind"), "ref": e.get("ref")} for e in checked],
        })

    def validate(self, spec: dict[str, Any]) -> None:
        slides = spec.get("slides")
        if not isinstance(slides, list) or not slides:
            self.error("deck", "SLIDES_REQUIRED", "deck_spec.json must contain a non-empty slides list")
            return
        seen: set[str] = set()
        for slide_no, slide in enumerate(slides, 1):
            if not isinstance(slide, dict):
                self.error(f"slide-{slide_no}", "SLIDE_SHAPE", "slide must be an object")
                continue
            slide_id = str(slide.get("slide_id") or f"s{slide_no:02d}")
            title = slide.get("title")
            if not isinstance(title, str) or not norm(title):
                self.error(slide_id, "TITLE_REQUIRED", "each slide needs a title")
                title = "Untitled"
            title_claim = {
                "id": f"{slide_id}::title",
                "text": title,
                "evidence": slide.get("title_evidence", []),
                "verification": slide.get("title_verification", "verified"),
                "reason": slide.get("title_unverified_reason"),
                "structural": slide.get("title_kind", "content") == "structural",
            }
            self.check_claim(slide_id, title_claim, True)
            assertions = slide.get("assertions", [])
            if not isinstance(assertions, list):
                self.error(slide_id, "ASSERTION_LIST", "assertions must be a list")
                assertions = []
            for index, claim in enumerate(assertions, 1):
                if not isinstance(claim, dict):
                    self.error(slide_id, "ASSERTION_SHAPE", "assertions must be objects")
                    continue
                claim = dict(claim)
                claim.setdefault("id", f"{slide_id}::a{index}")
                claim_id = str(claim["id"])
                if claim_id in seen:
                    self.error(claim_id, "DUPLICATE_CLAIM", "claim ids must be unique across the deck")
                seen.add(claim_id)
                self.check_claim(slide_id, claim)
            claim_by_id = {c["id"]: c for c in self.claims}
            figures = slide.get("figures", [])
            if not isinstance(figures, list):
                self.error(slide_id, "FIGURE_LIST", "figures must be a list")
                figures = []
            for figure in figures:
                if not isinstance(figure, dict):
                    self.error(slide_id, "FIGURE_SHAPE", "figures must be objects")
                    continue
                claim_id = str(figure.get("assertion_id", ""))
                claim = claim_by_id.get(claim_id)
                if not claim or claim.get("slide_id") != slide_id or claim.get("kind") != "figure":
                    self.error(claim_id or slide_id, "FIGURE_ASSERTION", "each inserted figure must reference a same-slide figure assertion")
                    continue
                if claim["status"] == "excluded":
                    # Exclusion removes both the assertion and any figure that uses it.
                    continue
                if claim["status"] != "verified":
                    self.error(claim_id, "FIGURE_UNVERIFIED", "an inserted figure needs a verified figure assertion; exclude it instead")
                    continue
                try:
                    fp = safe_relative(str(figure.get("source_path", "")))
                    fpage = int(figure.get("page"))
                except (ValueError, TypeError) as exc:
                    self.error(claim_id, "FIGURE_LOCATOR", str(exc))
                    continue
                if not any(e["source_path"] == fp and e["page"] == fpage and e.get("kind") == "figure" for e in claim["evidence"]):
                    self.error(claim_id, "FIGURE_EVIDENCE_MISMATCH", "inserted figure source/page must match its own figure evidence")
                if figure.get("asset_path"):
                    try:
                        asset_path = safe_relative(str(figure["asset_path"]))
                        if asset_path not in self.records or self.records[asset_path]["kind"] != "image":
                            self.error(claim_id, "FIGURE_ASSET", "asset_path must identify an actual inventoried image input")
                    except ValueError as exc:
                        self.error(claim_id, "FIGURE_ASSET", str(exc))


def graph_and_ledger(validator: Validator, spec: dict[str, Any], output: Path, synthetic: bool) -> None:
    nodes = []
    edges = []
    for claim in validator.claims:
        nodes.append({"id": "claim:" + claim["id"], "type": "claim", "slide_id": claim["slide_id"], "text": claim["text"], "status": claim["status"]})
        for index, e in enumerate(claim["evidence"], 1):
            eid = f"evidence:{claim['id']}:{index}"
            nodes.append({"id": eid, "type": "evidence", **e})
            edges.append({"from": eid, "to": "claim:" + claim["id"], "relation": "supports"})
    graph = {
        "schema_version": "1.0",
        "synthetic": synthetic,
        "case_id": spec.get("case_id"),
        "validation": {"valid": not validator.issues, "issues": validator.issues, "has_unverified": validator.has_unverified},
        "nodes": nodes,
        "edges": edges,
    }
    write_json(output / "claim_evidence_graph.json", graph)
    lines = ["# Evidence ledger", "", f"Synthetic example: {str(synthetic).lower()}", "", "Quotes are exact after NFKC normalization and whitespace collapse; page numbers are 1-based.", ""]
    for slide_id in dict.fromkeys(c["slide_id"] for c in validator.claims):
        lines.extend([f"## {slide_id}", ""])
        for claim in (c for c in validator.claims if c["slide_id"] == slide_id):
            lines.append(f"- **{claim['id']}** — {claim['status']}: {claim['text']}")
            if claim.get("reason"):
                lines.append(f"  - Reason/limit: {claim['reason']}")
            for e in claim["evidence"]:
                ref = f"; {e.get('ref')}" if e.get("ref") else ""
                lines.append(f"  - `{e['source_path']}` p. {e['page']}{ref}: “{e['quote']}”")
            if not claim["evidence"] and claim["status"] not in {"structural", "excluded"}:
                lines.append("  - No verified evidence; this cannot contribute to a success status.")
        lines.append("")
    if validator.issues:
        lines.extend(["## Validation failures", ""])
        for issue in validator.issues:
            lines.append(f"- `{issue['code']}` ({issue['claim_id']}): {issue['message']}")
    (output / "evidence_ledger.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_dynamic_fields(result: dict[str, Any], case: dict[str, Any], output: Path) -> None:
    values = {
        "pptx": "presentation.pptx", "pptx_path": "presentation.pptx", "presentation": "presentation.pptx",
        "editable_presentation": "presentation.pptx", "pdf": "presentation.pdf", "pdf_path": "presentation.pdf",
        "evidence_ledger": "evidence_ledger.md", "source_inventory": "source_inventory.json",
        "claim_evidence_graph": "claim_evidence_graph.json", "render_status": "render_status.json",
        "previews": "previews", "preview_dir": "previews", "layout_report": "layout_report.json",
    }
    for field in declarations(case):
        name = field["name"]
        if name in REQUIRED:
            continue
        key = name.lower()
        if key in values and (output / values[key]).exists():
            result[name] = values[key]
        else:
            if str(result.get(name, "")).startswith("PENDING:"):
                result[name] = None
            result["uncertainty"].append(f"Dynamic contract field '{name}' has no declared producer in this generic Skill; its type-preserving placeholder/null is retained rather than fabricated.")


def finish(args: argparse.Namespace) -> int:
    work = Path(args.work).resolve()
    output = Path(args.output).resolve()
    state = load_json(work / "prepare_state.json")
    case = load_json(Path(state["case_path"]))
    spec_path = Path(args.spec).resolve() if args.spec else work / "deck_spec.json"
    result = base_result(case, "failed", "Evidence validation did not complete successfully.")
    result["sources"] = [{k: r[k] for k in ("source_path", "sha256", "kind", "pages", "indexed")} for r in state["inventory"]["sources"]]
    result["change_log"] = [
        {"sequence": 1, "action": "prepare", "status": "completed", "details": "Actual input inventory and page indexes were saved."},
        {"sequence": 2, "action": "finish", "status": "started", "details": "Compiling claim evidence spans before constructing the deck."},
    ]
    add_artifacts(result, output, [output / "source_inventory.json"])
    if not spec_path.exists():
        result["summary"] = f"Missing {spec_path}; no deck was built. The early source inventory remains valid."
        result["uncertainty"].append("No deck_spec.json was supplied, so no scientific content was validated.")
        result["change_log"].append({"sequence": 3, "action": "finish", "status": "failed", "details": result["summary"]})
        apply_dynamic_fields(result, case, output)
        write_json(output / "result.json", result)
        print(result["summary"], file=sys.stderr)
        return 2
    try:
        spec = load_json(spec_path)
    except Exception as exc:
        result["summary"] = f"Could not parse deck_spec.json: {type(exc).__name__}: {exc}"
        result["change_log"].append({"sequence": 3, "action": "finish", "status": "failed", "details": result["summary"]})
        write_json(output / "result.json", result)
        print(result["summary"], file=sys.stderr)
        return 2
    synthetic = bool(case.get("synthetic") or case.get("metadata", {}).get("synthetic") or spec.get("synthetic"))
    validator = Validator(work, state["inventory"])
    if str(spec.get("case_id", "")) != result["case_id"]:
        validator.error("deck", "CASE_ID_MISMATCH", f"spec case_id must equal actual input case_id '{result['case_id']}'")
    validator.validate(spec)
    result["evidence_map"] = validator.evidence_map
    graph_and_ledger(validator, spec, output, synthetic)
    add_artifacts(result, output, [output / "claim_evidence_graph.json", output / "evidence_ledger.md"])
    if validator.issues:
        result["status"] = "failed"
        result["summary"] = f"Evidence validation failed with {len(validator.issues)} issue(s); PPTX construction was blocked."
        result["uncertainty"].append("Invalid or unverified claims were not promoted into a successful deck. See evidence_ledger.md and claim_evidence_graph.json.")
        result["change_log"].append({"sequence": 3, "action": "validate", "status": "failed", "details": validator.issues})
        apply_dynamic_fields(result, case, output)
        write_json(output / "result.json", result)
        print(json.dumps({"status": "failed", "issues": validator.issues}, ensure_ascii=False), file=sys.stderr)
        return 2
    try:
        from deck import build_deck, render_deck
        template_path = Path(state["input_dir"]) / safe_relative(spec["template_path"])
        build = build_deck(spec, template_path, Path(state["input_dir"]), work, output, validator.claims, synthetic)
        render = render_deck(output / "presentation.pptx", spec, work, output)
        write_json(output / "render_status.json", render)
        add_artifacts(result, output, [output / "presentation.pptx", output / "layout_report.json", output / "render_status.json"])
        if (output / "presentation.pdf").exists():
            add_artifacts(result, output, [output / "presentation.pdf"])
        add_artifacts(result, output, sorted((output / "previews").glob("*.png")))
        authoritative = bool(render.get("authoritative_pptx_export") and render.get("page_parity") and render.get("png_page_parity"))
        result["status"] = "success" if authoritative and not validator.has_unverified else "partial"
        reasons = []
        if validator.has_unverified:
            reasons.append("one or more claims are explicitly marked UNVERIFIED")
            result["uncertainty"].append("The deck contains visibly marked unverified claims; success is blocked even though their limitations are disclosed.")
        if not authoritative:
            reasons.append("an authoritative, page-parity LibreOffice export with PNG parity was not available")
            result["uncertainty"].append("PDF/PNG status is limited by the discovered renderer; inspect render_status.json. Fallback previews are not represented as PPTX renders.")
        result["summary"] = "Built editable template-inherited PPTX and compiled the claim-evidence graph; " + ("all claims verified and authoritative export passed." if result["status"] == "success" else "partial because " + " and ".join(reasons) + ".")
        result["change_log"].extend([
            {"sequence": 3, "action": "validate", "status": "completed", "details": f"Validated {len(validator.claims)} claims against their cited pages and own quotes."},
            {"sequence": 4, "action": "build", "status": "completed", "details": build},
            {"sequence": 5, "action": "render", "status": "completed" if authoritative else "degraded", "details": render},
        ])
        apply_dynamic_fields(result, case, output)
        write_json(output / "result.json", result)
        print(json.dumps({"status": result["status"], "claims": len(validator.claims), "render": render.get("backend")}, ensure_ascii=False))
        return 0
    except Exception as exc:
        result["status"] = "failed"
        result["summary"] = f"Deck construction or rendering failed after evidence validation: {type(exc).__name__}: {exc}"
        result["uncertainty"].append("A validated evidence graph exists, but final presentation artifacts are incomplete; inspect the exception in change_log.")
        result["change_log"].append({"sequence": 3, "action": "build_or_render", "status": "failed", "details": result["summary"]})
        apply_dynamic_fields(result, case, output)
        write_json(output / "result.json", result)
        print(result["summary"], file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "finish"):
        p = sub.add_parser(name)
        p.add_argument("--work", required=True)
        p.add_argument("--output", required=True)
        if name == "prepare":
            p.add_argument("--input", required=True)
        else:
            p.add_argument("--spec")
    args = parser.parse_args()
    return prepare(args) if args.command == "prepare" else finish(args)


if __name__ == "__main__":
    raise SystemExit(main())
