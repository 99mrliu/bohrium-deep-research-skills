#!/usr/bin/env python3
"""Prepare inputs and write the required honest partial result.json early."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import traceback

from common import artifact, initial_result, read_json, rel, sha256, write_json


def declared_template(case: dict) -> str | None:
    keys = ("template", "template_path", "template_file", "pptx", "starting_deck", "deck_path")
    def visit(value):
        if isinstance(value, dict):
            for key in keys:
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.lower().endswith(".pptx"):
                    return candidate
            for child in value.values():
                found = visit(child)
                if found:
                    return found
        elif isinstance(value, list):
            for child in value:
                found = visit(child)
                if found:
                    return found
        return None
    return visit(case)


def resolve_input(raw: str | None, input_root: Path) -> Path | None:
    if raw:
        path = Path(raw)
        for candidate in ([path] if path.is_absolute() else [input_root / path, input_root / "materials" / path]):
            if candidate.is_file():
                return candidate.resolve()
        return None  # A missing declared template is an error, never silent substitution.
    templates = sorted(path for path in input_root.rglob("*.pptx") if path.is_file())
    return templates[0].resolve() if templates else None


def inventory_sources(input_root: Path, work: Path, template: Path | None) -> tuple[list[dict], dict]:
    import pymupdf
    sources = []
    digest: dict = {"extraction": "PyMuPDF page text; no OCR", "files": []}
    for path in sorted(item for item in input_root.rglob("*") if item.is_file()):
        if path.name in {"case.json", "task.md", "deck_spec.json"} or path.suffix.lower() == ".pptx":
            continue
        record = {"path": rel(path, input_root), "sha256": sha256(path), "bytes": path.stat().st_size, "kind": path.suffix.lower().lstrip(".") or "file"}
        if path.suffix.lower() == ".pdf":
            try:
                document = pymupdf.open(str(path))
                pages = []
                for page_number, page in enumerate(document, start=1):
                    text = page.get_text("text")
                    pages.append({"page": page_number, "text": text})
                record["page_count"] = len(document)
                record["text_extraction"] = "measured"
                digest["files"].append({"path": record["path"], "sha256": record["sha256"], "pages": pages})
                document.close()
            except Exception as exc:
                record["text_extraction"] = f"failed: {type(exc).__name__}: {exc}"
        elif path.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
            try:
                text = path.read_text(encoding="utf-8")
                digest["files"].append({"path": record["path"], "sha256": record["sha256"], "pages": [{"page": None, "text": text}]})
                record["text_extraction"] = "UTF-8 full text"
            except UnicodeError as exc:
                record["text_extraction"] = f"not UTF-8: {exc}"
        sources.append(record)
    write_json(work / "source_text.json", digest)
    return sources, {"file_count": len(sources), "digest_path": str(work / "source_text.json"), "template": rel(template, input_root) if template else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args()
    input_root, work, output = args.input.resolve(), args.work.resolve(), args.output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path = input_root / "case.json"
    case_error = None
    try:
        case = read_json(case_path, {})
        if not isinstance(case, dict):
            raise ValueError("case.json must contain a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        case, case_error = {}, f"Invalid case.json: {exc}"
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    result = initial_result(case, case_id, "Preparation started; final artifacts have not yet been produced.")
    result["change_log"][0]["utc"] = datetime.now(timezone.utc).isoformat()
    write_json(output / "result.json", result)  # Early, before template/PDF/tool operations.
    try:
        if case_error:
            raise ValueError(case_error)
        if not case_path.is_file():
            raise FileNotFoundError(f"Missing {case_path}")
        from template_audit import audit_template
        template = resolve_input(declared_template(case), input_root)
        audit = audit_template(template, input_root)
        write_json(output / "template_audit.json", audit)
        sources, inventory = inventory_sources(input_root, work, template)
        write_json(work / "source_inventory.json", inventory)
        spec_path = work / "deck_spec.json"
        if not spec_path.exists():
            layouts = [layout["name"] for master in audit.get("masters", []) for layout in master.get("layouts", [])]
            spec = {
                "spec_version": 1,
                "template_mode": "replace",
                "safe_in": [0.2, 0.2, *( [value - 0.4 for value in audit.get("slide_size_in", [13.333, 7.5])] )],
                "defaults": {"font_family": "Arial", "font_size_pt": 18, "font_floor_pt": 12, "line_spacing": 1.15, "autofit": False},
                "slides": [],
                "agent_instructions": "Populate slides after reading source_text.json and template_audit.json. Choose actual layout names; use evidence entries with source, page, exact quote/section. Do not invent facts."
            }
            if layouts:
                spec["available_layouts"] = layouts
            write_json(spec_path, spec)
        result.update({
            "status": "partial",
            "summary": "Inputs inventoried and template introspected. Agent must now write /app/work/deck_spec.json, then run finish.py.",
            "sources": sources,
            "uncertainty": ["No presentation has been built yet.", "PDF text extraction does not include OCR; image-only evidence requires visual inspection."],
            "artifacts": [artifact(output / "template_audit.json", output, "template_audit")],
        })
        if audit.get("errors"):
            result["uncertainty"].extend(audit["errors"])
        result["change_log"].append({"event": "prepare_complete", "template": audit.get("template"), "source_count": len(sources), "deck_spec": str(spec_path)})
        write_json(output / "result.json", result)
        print(json.dumps({"status": result["status"], "deck_spec": str(spec_path), "template_audit": str(output / "template_audit.json"), "source_text": str(work / "source_text.json")}, ensure_ascii=False))
        return 2 if audit.get("status") == "failed" else 0
    except Exception as exc:
        result.update({"status": "failed", "summary": f"Preparation failed: {type(exc).__name__}: {exc}"})
        result["uncertainty"] = [result["summary"]]
        result["change_log"].append({"event": "prepare_failed", "traceback": traceback.format_exc()[-12000:]})
        write_json(output / "result.json", result)
        print(result["summary"], file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
