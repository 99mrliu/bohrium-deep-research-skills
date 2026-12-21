#!/usr/bin/env python3
"""Two-step scope-preserving scientific claim compiler.

prepare: extract real material and write an early partial result plus ledger template.
finish: validate the Agent-filled atomic ledger, then build and render an editable deck.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import datetime as dt
import json
import os
import shutil
import traceback
from pathlib import Path
from typing import Any

from ledger_lib import (contract_fields, deep_values, read_json, real_case_id, requested_slide_count,
                        sha256, validate_ledger, write_json, write_result)
from deck_lib import build_deck, discover_tools, inspect_pptx, render_deck


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def relative_name(path: Path, input_dir: Path) -> str:
    try:
        return path.resolve().relative_to(input_dir.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def resolve_declared(input_dir: Path, keys: set[str], case: dict[str, Any], suffix: str) -> Path | None:
    for value in deep_values(case, keys):
        values = value if isinstance(value, list) else [value]
        for item in values:
            if not isinstance(item, str) or not item.lower().endswith(suffix):
                continue
            candidate = Path(item)
            if not candidate.is_absolute():
                candidate = input_dir / candidate
            if candidate.is_file():
                return candidate.resolve()
    return None


def find_template(input_dir: Path, case: dict[str, Any], override: str | None) -> Path | None:
    if override:
        path = Path(override).resolve()
        if not path.is_file():
            raise ValueError(f"--template does not exist: {path}")
        return path
    declared = resolve_declared(input_dir, {"template", "template_path", "starting_deck", "starting_deck_path"}, case, ".pptx")
    if declared:
        return declared
    candidates = sorted(input_dir.rglob("*.pptx"))
    return candidates[0].resolve() if candidates else None


def material_paths(input_dir: Path) -> list[Path]:
    paths: list[Path] = []
    for extension in ("*.pdf", "*.txt", "*.md", "*.csv", "*.tsv"):
        for path in input_dir.rglob(extension):
            if path.name == "task.md" or not path.is_file():
                continue
            paths.append(path.resolve())
    return sorted(set(paths), key=lambda p: str(p))


def extract_materials(input_dir: Path, work: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    import pymupdf
    pages: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    uncertainty: list[str] = []
    for path in material_paths(input_dir):
        name = relative_name(path, input_dir)
        kind = path.suffix.lower().lstrip(".")
        source = {"source_path": name, "kind": kind, "sha256": sha256(path), "bytes": path.stat().st_size}
        try:
            if kind == "pdf":
                with pymupdf.open(path) as document:
                    source["page_count"] = len(document)
                    for page_number, page in enumerate(document, 1):
                        text = page.get_text("text", sort=True)
                        pages.append({"source_path": name, "page": page_number, "text": text})
                        if not text.strip():
                            uncertainty.append(f"{name} p.{page_number}: PDF text layer is empty; OCR/manual transcription required before quoting")
            else:
                text = path.read_text(encoding="utf-8")
                chunks = text.split("\f")
                source["page_count"] = len(chunks)
                for page_number, chunk in enumerate(chunks, 1):
                    pages.append({"source_path": name, "page": page_number, "text": chunk})
        except Exception as exc:
            source["extraction_error"] = str(exc)
            uncertainty.append(f"{name}: extraction failed: {exc}")
        sources.append(source)
    write_json(work / "extracted_pages.json", pages)
    write_json(work / "source_manifest.json", sources)
    return pages, sources, uncertainty


def mapped_known(case: dict[str, Any], output: Path, audit: dict[str, Any] | None = None,
                 history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    known: dict[str, Any] = {}
    for field in contract_fields(case):
        name = field["name"]
        lower = name.lower()
        if name in {"case_id", "status", "sources", "uncertainty", "change_log"}:
            continue
        if "editable" in lower or "pptx" in lower or lower in {"presentation", "presentation_file"}:
            known[name] = str(output / "presentation.pptx") if (output / "presentation.pptx").exists() else ""
        elif "export" in lower or "pdf" in lower or "render" in lower:
            known[name] = str(output / "presentation.pdf") if (output / "presentation.pdf").exists() else ""
        elif "evidence" in lower or "content_map" in lower or "claim_map" in lower:
            known[name] = str(output / "evidence_map.json") if (output / "evidence_map.json").exists() else empty_field(field["type"])
        elif "compliance" in lower or "audit" in lower or "check" in lower:
            known[name] = audit if audit is not None else empty_field(field["type"])
        elif "exception" in lower:
            known[name] = []
        elif "version" in lower or "change" in lower:
            known[name] = history or []
    return known


def empty_field(kind: str) -> Any:
    return [] if "array" in kind.lower() or "list" in kind.lower() else {} if "object" in kind.lower() or "dict" in kind.lower() else ""


def append_history(output: Path, event: str, details: dict[str, Any]) -> list[dict[str, Any]]:
    path = output / "version_history.json"
    history = read_json(path) if path.exists() else []
    entry = {"version": len(history) + 1, "timestamp_utc": utc_now(), "event": event, **details}
    history.append(entry)
    write_json(path, history)
    write_json(output / "change_log.json", history)
    return history


def prepare(args: argparse.Namespace) -> int:
    input_dir, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case = read_json(case_path)
    if real_case_id(case) is None:
        raise ValueError(f"{case_path}: case_id (or id) is required")
    task_text = task_path.read_text(encoding="utf-8")
    initial_changes = [{"timestamp_utc": utc_now(), "event": "prepare_started", "detail": "Early partial written before extraction"}]
    write_result(case, output, "partial", [], ["prepare has not finished; no presentation has been validated"], initial_changes)
    tools = discover_tools()
    write_json(work / "tools.json", tools)
    pages, sources, uncertainty = extract_materials(input_dir, work)
    template = find_template(input_dir, case, args.template)
    slide_count = requested_slide_count(case, task_text)
    contract = {
        "case_id": real_case_id(case), "task_path": str(task_path), "case_sha256": sha256(case_path),
        "task_sha256": sha256(task_path), "output_contract_fields": contract_fields(case),
        "requested_slide_count": slide_count,
        "template_path": relative_name(template, input_dir) if template else None,
        "budget": {"model_requests": 64, "seconds": 900, "response_tokens": 16384},
    }
    write_json(work / "contract_snapshot.json", contract)
    skeleton = []
    if slide_count:
        for number in range(1, slide_count + 1):
            skeleton.append({"number": number, "structural": number == 1, "role": "title" if number == 1 else "",
                             "title": "" if number == 1 else None, "title_claim_id": None,
                             "claim_ids": [], "notes_claim_ids": [], "figure_refs": [], "table_refs": [],
                             "visuals": [], "transition": ""})
    ledger_template = {
        "case_id": real_case_id(case),
        "_agent_instructions": [
            "Copy this file to claim_ledger.json. Do not edit extracted_pages.json.",
            "Create atomic claims before ordering slides. Every factual title/body/note statement must be a claim.statement used verbatim by the builder.",
            "For each displayed claim provide continuous verbatim evidence on its own 1-based source page, exact numeric tokens, scope/conditions and explicit required terms.",
            "Use disposition=exclude to omit a claim; unverified claims require a visible reason and force partial.",
            "Fill slides only after claims pass; first structural title slides may have no claim IDs.",
            "Optional slide visuals must name a resolved claim, its declared Figure ref and matching evidence page. Inspect the real PDF to choose rect_pt; crops are never selected automatically.",
        ],
        "claims": [], "slides": skeleton,
    }
    write_json(work / "claim_ledger.template.json", ledger_template)
    if not template:
        uncertainty.append("No PPTX template found; finish requires --template or a real template under /input")
    if not pages:
        uncertainty.append("No extractable source pages found; add real PDF/TXT/MD/CSV/TSV material under /input")
    changes = initial_changes + [{"timestamp_utc": utc_now(), "event": "prepare_completed",
                                  "source_count": len(sources), "page_count": len(pages),
                                  "next": f"cp {work / 'claim_ledger.template.json'} {work / 'claim_ledger.json'} and fill it"}]
    history = append_history(output, "prepare", {"pages": len(pages), "sources": len(sources), "template": contract["template_path"]})
    write_result(case, output, "partial", sources, uncertainty, changes, mapped_known(case, output, history=history))
    print(f"PREPARE partial: {len(sources)} sources, {len(pages)} pages; result={output / 'result.json'}")
    print(f"NEXT: fill {work / 'claim_ledger.json'} using references/ledger-schema.md, then run finish")
    if not pages:
        print(f"ERROR: no source pages; repair materials listed in {work / 'source_manifest.json'}", file=sys.stderr)
        return 2
    return 0


def finish(args: argparse.Namespace) -> int:
    input_dir, work, output = Path(args.input).resolve(), Path(args.work).resolve(), Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    case = read_json(input_dir / "case.json")
    task_text = (input_dir / "task.md").read_text(encoding="utf-8")
    pages = read_json(work / "extracted_pages.json")
    sources = read_json(work / "source_manifest.json")
    ledger_path = work / "claim_ledger.json"
    ledger = read_json(ledger_path)
    expected = requested_slide_count(case, task_text)
    validation, evidence_map = validate_ledger(ledger, pages, real_case_id(case), expected, input_dir)
    if not validation["valid"]:
        audit = {**validation, "status": "partial", "deck_generated": False,
                 "repair": "Fix every reported JSON path in /app/work/claim_ledger.json; finish did not generate a deck"}
        write_json(output / "audit_report.json", audit)
        changes = [{"timestamp_utc": utc_now(), "event": "validation_failed", "ledger": str(ledger_path)}]
        history = append_history(output, "validation_failed", {"ledger_sha256": sha256(ledger_path)})
        write_result(case, output, "partial", sources,
                     ["Claim validation failed; no successful deck was generated in this run"] +
                     [error for check in validation["machine_checks"] for error in check["errors"] if not error.startswith("INFORMATIONAL_")],
                     changes, mapped_known(case, output, audit, history))
        for check in validation["machine_checks"]:
            for error in check["errors"]:
                if not error.startswith("INFORMATIONAL_"):
                    print(f"{check['name']}: {error}", file=sys.stderr)
        print(f"ERROR: claim gate failed; repair {ledger_path}; audit={output / 'audit_report.json'}", file=sys.stderr)
        return 3

    template = find_template(input_dir, case, args.template)
    if template is None:
        raise ValueError("No real PPTX template: add one under /input or pass --template /path/to/template.pptx")
    build = build_deck(ledger, template, output / "presentation.pptx", input_dir, work)
    built_visuals = {(record["slide"], record["visual_id"]): record for record in build["visuals"]}
    for slide_record in evidence_map:
        slide_record["visuals"] = [built_visuals[(slide_record["slide"], visual["visual_id"])]
                                   for visual in slide_record.get("visuals", [])]
    write_json(output / "claim_ledger.json", ledger)
    write_json(output / "evidence_map.json", evidence_map)
    tools = discover_tools()
    render = render_deck(output / "presentation.pptx", output, work, tools)
    write_json(output / "render_report.json", render)
    pptx_inspection = inspect_pptx(output / "presentation.pptx")
    parity = (render.get("status") == "success" and render.get("pdf_page_count") == build["slide_count"]
              and len(render.get("pngs", [])) == build["slide_count"])
    partial_reasons = list(render.get("errors", []))
    if validation["partial_required"]:
        partial_reasons.append("Displayed unverified claims are visibly marked and force status=partial")
    if not parity:
        partial_reasons.append("PDF/PNG page parity is not fully verified; PPTX remains available")
    status = "partial" if partial_reasons else "success"
    audit = {**validation, "status": status, "deck_generated": True, "build": build,
             "pptx_inspection": pptx_inspection, "render": render, "tools": tools,
             "page_parity_passed": parity,
             "visual_review_required": "Inspect every rendered PNG for clipping, font replacement and legibility; machine checks do not certify visual or scientific quality."}
    write_json(output / "audit_report.json", audit)
    event = "finish_partial" if status == "partial" else "finish_success"
    changes = [{"timestamp_utc": utc_now(), "event": event, "slides": build["slide_count"],
                "pptx_sha256": build["pptx_sha256"], "ledger_sha256": sha256(ledger_path)}]
    history = append_history(output, event, changes[0])
    known = mapped_known(case, output, audit, history)
    write_result(case, output, status, sources, partial_reasons, changes, known)
    print(f"FINISH {status}: slides={build['slide_count']} pdf_pages={render.get('pdf_page_count')} pngs={len(render.get('pngs', []))}")
    print(f"OUTPUT: {output / 'presentation.pptx'}; audit={output / 'audit_report.json'}")
    return 0


def check(args: argparse.Namespace) -> int:
    input_dir, work = Path(args.input).resolve(), Path(args.work).resolve()
    case = read_json(input_dir / "case.json")
    task_text = (input_dir / "task.md").read_text(encoding="utf-8")
    pages = read_json(work / "extracted_pages.json")
    ledger = read_json(work / "claim_ledger.json")
    report, _ = validate_ledger(ledger, pages, real_case_id(case), requested_slide_count(case, task_text), input_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 3


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    for name in ("prepare", "finish"):
        child = sub.add_parser(name)
        child.add_argument("--input", default="/input")
        child.add_argument("--work", default="/app/work")
        child.add_argument("--output", default="/app/output")
        child.add_argument("--template", help="Optional real PPTX template override")
        child.set_defaults(function=prepare if name == "prepare" else finish)
    child = sub.add_parser("check", help="Validate only; never builds a deck")
    child.add_argument("--input", default="/input")
    child.add_argument("--work", default="/app/work")
    child.set_defaults(function=check)
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        return args.function(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Repair the named input/ledger path and rerun the same command; no dependency installation was attempted.", file=sys.stderr)
        if os.environ.get("CLAIM_COMPILER_DEBUG") == "1":
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
