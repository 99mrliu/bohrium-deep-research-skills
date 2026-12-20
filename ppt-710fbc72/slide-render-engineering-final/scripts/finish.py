#!/usr/bin/env python3
"""Build, export, and audit the deck; return nonzero for overflow or failed checks."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import shutil
import sys
import traceback
from typing import Any

from common import (artifact, empty_for_type, fill_dynamic_fields, initial_result, office_tool, output_fields,
                    pdftoppm_tool, read_json, rel, run_command, unique_artifacts, write_json)


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


NUMBER_TOKEN = re.compile(
    r"(?<![\w.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?(?:\s*(?:%|percent))?(?![\w.])",
    re.IGNORECASE,
)


def numeric_tokens(text: str) -> list[dict[str, str]]:
    """Return normalized numeric tokens; this is an audit aid, not semantic fact checking."""
    records = []
    for match in NUMBER_TOKEN.finditer(text):
        raw = match.group(0)
        has_percent = bool(re.search(r"(?:%|percent)\s*$", raw, re.IGNORECASE))
        number = re.sub(r"(?:%|percent)\s*$", "", raw, flags=re.IGNORECASE).strip()
        try:
            normalized = format(Decimal(number).normalize(), "f")
        except InvalidOperation:
            normalized = number.lower()
        records.append({"raw": raw, "normalized": normalized + ("%" if has_percent else "")})
    return records


def slide_visible_text(slide: dict[str, Any]) -> str:
    values = [slide.get("title"), slide.get("body")]
    bullets = slide.get("bullets")
    if slide.get("body") is None and isinstance(bullets, list):
        values.extend(bullets)
    for shape in slide.get("shapes", []):
        if isinstance(shape, dict) and shape.get("kind", "text") == "text":
            values.append(shape.get("text"))
    return "\n".join(str(value) for value in values if value is not None)


def verify_evidence(spec: dict[str, Any], work: Path) -> tuple[dict[str, Any], list[str]]:
    digest = read_json(work / "source_text.json", {"files": []})
    files = {item.get("path"): item for item in digest.get("files", [])}
    evidence_map: dict[str, Any] = {}
    uncertainties = []
    for number, slide in enumerate(spec.get("slides", []), start=1):
        slide_id = str(slide.get("id", f"slide-{number:02d}"))
        records = []
        for reference in slide.get("evidence", []):
            if not isinstance(reference, dict):
                reference = {"locator": str(reference)}
            item = dict(reference)
            source = reference.get("source")
            quote = reference.get("quote")
            source_record = files.get(source)
            pages = source_record.get("pages", []) if source_record else []
            selected = [page for page in pages if reference.get("page") is None or page.get("page") == reference.get("page")]
            if source_record and quote:
                item["quote_verification"] = "exact_whitespace_normalized_match" if any(compact(str(quote)) in compact(page.get("text", "")) for page in selected) else "not_verified"
            elif quote:
                item["quote_verification"] = "not_verified_source_text_unavailable"
            elif source_record and selected:
                item["quote_verification"] = "locator_verified_source_and_page" if reference.get("page") is not None else "locator_verified_source"
            else:
                item["quote_verification"] = "not_verified_source_or_page_unavailable"
            if str(item["quote_verification"]).startswith("not_verified"):
                uncertainties.append(f"{slide_id}: evidence source/page/quote could not be verified: {source} page {reference.get('page')}")
            records.append(item)
        verified_quotes = [str(record.get("quote", "")) for record in records if record.get("quote_verification") == "exact_whitespace_normalized_match"]
        verified_numbers = {token["normalized"] for quote in verified_quotes for token in numeric_tokens(quote)}
        claims = []
        for token in numeric_tokens(slide_visible_text(slide)):
            claims.append({**token, "supported_by_verified_quote": token["normalized"] in verified_numbers})
        references_valid = bool(records) and all(not str(record.get("quote_verification", "")).startswith("not_verified") for record in records)
        evidence_map[slide_id] = {
            "slide_number": number,
            "references": records,
            "numeric_claims": claims,
            "numeric_audit_status": "unsupported_tokens_present" if any(not claim["supported_by_verified_quote"] for claim in claims) else "all_tokens_matched_or_none_present",
            "evidence_status": "verified" if references_valid else "partial",
            "notes": slide.get("notes", ""),
        }
        if not records:
            uncertainties.append(f"{slide_id}: no source evidence references supplied")
    return evidence_map, uncertainties


def export_pdf(pptx: Path, work: Path, output: Path, commands: list[dict[str, Any]]) -> tuple[Path | None, str | None]:
    destination = output / "presentation.pdf"
    if destination.exists():
        destination.unlink()
    tool = office_tool()
    if not tool:
        return None, "LibreOffice/soffice was not discovered; no PDF was fabricated. Install it externally and rerun finish."
    export_dir = work / "libreoffice-export"
    profile = work / "libreoffice-profile"
    export_dir.mkdir(parents=True, exist_ok=True)
    profile.mkdir(parents=True, exist_ok=True)
    produced = export_dir / (pptx.stem + ".pdf")
    if produced.exists():
        produced.unlink()
    command = [tool, "--headless", f"-env:UserInstallation={profile.resolve().as_uri()}", "--convert-to", "pdf", "--outdir", str(export_dir), str(pptx)]
    record = run_command(command, timeout=240)
    commands.append(record)
    if record["returncode"] != 0 or not produced.is_file() or produced.stat().st_size == 0:
        return None, f"LibreOffice PDF export failed; see render_commands.json: {record['stderr'][-1000:]}"
    destination = output / "presentation.pdf"
    shutil.copy2(produced, destination)
    return destination, None


def export_pngs(pdf: Path, work: Path, output: Path, dpi: int, commands: list[dict[str, Any]]) -> tuple[list[Path], str, str | None]:
    slides_dir = output / "slides"
    slides_dir.mkdir(parents=True, exist_ok=True)
    for stale in slides_dir.glob("slide-*.png"):
        stale.unlink()
    tool = pdftoppm_tool()
    pngs: list[Path] = []
    if tool:
        prefix = work / "poppler-pages" / "page"
        prefix.parent.mkdir(parents=True, exist_ok=True)
        for stale in prefix.parent.glob("page-*.png"):
            stale.unlink()
        record = run_command([tool, "-png", "-r", str(dpi), str(pdf), str(prefix)], timeout=240)
        commands.append(record)
        if record["returncode"] == 0:
            generated = sorted(prefix.parent.glob("page-*.png"), key=lambda path: int(path.stem.split("-")[-1]))
            for index, source in enumerate(generated, start=1):
                target = slides_dir / f"slide-{index:02d}.png"
                shutil.copy2(source, target)
                pngs.append(target)
        if not pngs:
            return [], "pdftoppm", f"pdftoppm failed; see render_commands.json: {record['stderr'][-1000:]}"
        return pngs, "LibreOffice PDF -> pdftoppm PNG", None
    # Explicitly recorded fallback, not a claim that pdftoppm ran.
    import pymupdf
    document = pymupdf.open(str(pdf))
    for index, page in enumerate(document, start=1):
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
        target = slides_dir / f"slide-{index:02d}.png"
        pixmap.save(str(target))
        pngs.append(target)
    document.close()
    return pngs, "LibreOffice PDF -> PyMuPDF PNG fallback", "pdftoppm was not discovered; PNGs use PyMuPDF and independent raster diff is unavailable."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    parser.add_argument("--dpi", type=int, default=120)
    args = parser.parse_args()
    input_root, work, output = args.input.resolve(), args.work.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    case = read_json(input_root / "case.json", {})
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    result = read_json(output / "result.json") or initial_result(case, case_id, "Finish started before prepare; placeholders remain honest.")
    # Ensure fields introduced by a caller's contract are present even without prepare.
    fresh = initial_result(case, case_id, "Finish in progress.")
    for key, value in fresh.items():
        result.setdefault(key, value)
    result.update({"status": "partial", "summary": "Build/export started; audits are not complete."})
    result["artifacts"] = []
    result["evidence_map"] = {}
    result["uncertainty"] = ["Build/export is in progress; prior-run artifact values have been reset."]
    reserved = {"case_id", "status", "summary", "artifacts", "evidence_map", "sources", "uncertainty", "change_log"}
    for field in output_fields(case):
        if field["name"] not in reserved:
            result[field["name"]] = empty_for_type(field.get("type"))
    result.setdefault("change_log", []).append({"event": "finish_started", "utc": datetime.now(timezone.utc).isoformat()})
    write_json(output / "result.json", result)
    commands: list[dict[str, Any]] = []
    for relative_path in ("render_audit.json", "contact_sheet.png", "render_commands.json", "layout_report.json"):
        stale = output / relative_path
        if stale.is_file():
            stale.unlink()
    for directory, pattern in ((output / "diagnostics", "slide-*.json"), (output / "diffs", "slide-*-diff.png")):
        if directory.is_dir():
            for stale in directory.glob(pattern):
                stale.unlink()
    try:
        spec_path = work / "deck_spec.json"
        spec = read_json(spec_path)
        if not isinstance(spec, dict):
            raise ValueError(f"Missing or invalid {spec_path}; prepare first, then write slide content and layout choices")
        from deck_builder import build_deck
        from prepare import resolve_input, declared_template
        template = resolve_input(declared_template(case), input_root)
        if template is None:
            raise ValueError("No PPTX template available")
        pptx_path = output / "presentation.pptx"
        layout_report = build_deck(template, spec, spec_path, input_root, pptx_path, output / "layout_report.json")
        evidence_map, evidence_uncertainty = verify_evidence(spec, work)
        actual_pages = {slide["id"]: slide["slide_number"] for slide in layout_report.get("slides", []) if "spec_index" in slide}
        for slide_id, mapping in evidence_map.items():
            mapping["slide_number"] = actual_pages.get(slide_id, mapping["slide_number"])
        result["evidence_map"] = evidence_map
        result["uncertainty"] = evidence_uncertainty + layout_report.get("warnings", [])
        result["artifacts"] = [artifact(pptx_path, output, "editable_presentation")]
        # Re-introspect actual saved deck relationships, preserving original source-template audit.
        from template_audit import audit_template
        original_audit = read_json(output / "template_audit.json", {})
        generated_audit = audit_template(pptx_path, output)
        original_audit["generated_deck_audit"] = generated_audit
        write_json(output / "template_audit.json", original_audit)
        result["artifacts"].append(artifact(output / "template_audit.json", output, "template_and_relationship_audit"))
        if not generated_audit.get("all_existing_relationships_match", False):
            layout_report.setdefault("errors", []).append("Saved deck has slide-layout relationship mismatch")
            write_json(output / "layout_report.json", layout_report)
        result["artifacts"].append(artifact(output / "layout_report.json", output, "layout_audit"))

        pdf_path, export_error = export_pdf(pptx_path, work, output, commands)
        render_audit = None
        pngs: list[Path] = []
        png_method = "not rendered"
        if pdf_path:
            result["artifacts"].append(artifact(pdf_path, output, "rendered_pdf"))
            pngs, png_method, png_error = export_pngs(pdf_path, work, output, args.dpi, commands)
            if png_error:
                result["uncertainty"].append(png_error)
            if pngs:
                from render_audit import audit_render
                render_audit = audit_render(pptx_path, pdf_path, pngs, layout_report, output, png_method)
                result["artifacts"].append(artifact(output / "render_audit.json", output, "render_audit"))
                if (output / "contact_sheet.png").is_file():
                    result["artifacts"].append(artifact(output / "contact_sheet.png", output, "contact_sheet"))
                result["artifacts"].extend(artifact(path, output, "slide_png") for path in pngs)
            else:
                result["uncertainty"].append("No PNGs were produced, so render_audit.json could not be measured.")
        else:
            result["uncertainty"].append(export_error or "PDF export failed")
        write_json(output / "render_commands.json", {"commands": commands, "office_discovery": "PATH plus platform-standard LibreOffice locations", "pdftoppm_discovery": "PATH", "png_method": png_method})
        result["artifacts"].append(artifact(output / "render_commands.json", output, "render_command_log"))
        layout_errors = layout_report.get("errors", [])
        render_errors = render_audit.get("errors", []) if render_audit else []
        if not pdf_path or not pngs:
            status = "partial"
            summary = "Editable PPTX produced, but complete PDF/PNG rendering or audit is unavailable."
        elif layout_errors or render_errors:
            status = "partial"
            summary = f"Artifacts produced with detected defects: {len(layout_errors)} layout and {len(render_errors)} render audit error(s)."
        elif evidence_uncertainty:
            status = "partial"
            summary = f"Artifacts and rendering completed, but {len(evidence_uncertainty)} evidence limitation(s) prevent success."
        else:
            status = "success"
            summary = "Editable PPTX, PDF, per-slide PNGs, template/layout audit, and measured render audit completed."
        result["status"] = status
        result["summary"] = summary
        if render_audit:
            result["uncertainty"].extend(render_audit.get("limitations", []))
            result["uncertainty"].extend(render_audit.get("warnings", []))
        result["uncertainty"] = list(dict.fromkeys(str(item) for item in result["uncertainty"] if item))
        result["artifacts"] = unique_artifacts(result["artifacts"])
        values = {
            "pptx": rel(pptx_path, output),
            "pdf": rel(pdf_path, output) if pdf_path else None,
            "previews": [rel(path, output) for path in pngs] + (["contact_sheet.png"] if (output / "contact_sheet.png").exists() else []),
            "render_record": {"render_audit": "render_audit.json" if render_audit else None, "commands": "render_commands.json", "template_audit": "template_audit.json", "layout_report": "layout_report.json"},
            "status": status,
        }
        fill_dynamic_fields(result, case, values)
        result["change_log"].append({"event": "finish_complete", "status": status, "layout_error_count": len(layout_errors), "render_error_count": len(render_errors), "pptx": pptx_path.name, "pdf": pdf_path.name if pdf_path else None, "png_count": len(pngs)})
        write_json(output / "result.json", result)
        print(json.dumps({"status": status, "summary": summary, "result": str(output / "result.json")}, ensure_ascii=False))
        return 0 if status == "success" else 2
    except Exception as exc:
        result["status"] = "failed" if not (output / "presentation.pptx").exists() else "partial"
        result["summary"] = f"Finish failed: {type(exc).__name__}: {exc}"
        result.setdefault("uncertainty", []).append(result["summary"])
        result.setdefault("change_log", []).append({"event": "finish_failed", "traceback": traceback.format_exc()[-12000:]})
        write_json(output / "render_commands.json", {"commands": commands})
        write_json(output / "result.json", result)
        print(result["summary"], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
