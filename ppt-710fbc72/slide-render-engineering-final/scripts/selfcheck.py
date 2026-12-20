#!/usr/bin/env python3
"""Reproducible SYNTHETIC positive/negative checks and a blank-template control."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback
from typing import Any, Callable

from common import fill_dynamic_fields, initial_result, office_tool, pdftoppm_tool, rel, write_json

BUNDLE = Path(__file__).resolve().parents[1]
SCRIPTS = BUNDLE / "scripts"
EXAMPLES = BUNDLE / "examples"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def run_logged(command: list[str], log_path: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    completed = subprocess.run(command, capture_output=True, text=True, check=False, env=env)
    duration = round(time.perf_counter() - started, 3)
    record = {
        "command": command,
        "exit_code": completed.returncode,
        "duration_seconds": duration,
        "log": rel(log_path, log_path.parents[1]),
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        "$ " + " ".join(command) + "\n"
        + f"exit_code={completed.returncode} duration_seconds={duration}\n"
        + "--- stdout ---\n" + completed.stdout
        + "--- stderr ---\n" + completed.stderr,
        encoding="utf-8",
    )
    return record


def output_metrics(output: Path) -> dict[str, Any]:
    result = load_json(output / "result.json")
    layout = load_json(output / "layout_report.json")
    render = load_json(output / "render_audit.json")
    evidence = result.get("evidence_map", {}) if isinstance(result.get("evidence_map"), dict) else {}
    overflow = [
        {"slide_number": slide.get("slide_number"), "element_id": element.get("id"), "overflow_in": element.get("measurement", {}).get("overflow_in")}
        for slide in layout.get("slides", [])
        for element in slide.get("elements", [])
        if element.get("measurement", {}).get("overflow")
    ]
    missing_evidence = [slide_id for slide_id, item in evidence.items() if not item.get("references")]
    unsupported = [
        {"slide_id": slide_id, "claim": claim.get("raw")}
        for slide_id, item in evidence.items()
        for claim in item.get("numeric_claims", [])
        if not claim.get("supported_by_verified_quote")
    ]
    artifacts = {}
    for name in ("presentation.pptx", "presentation.pdf", "template_audit.json", "layout_report.json", "render_audit.json", "render_commands.json", "result.json", "contact_sheet.png"):
        path = output / name
        artifacts[name] = {"exists": path.is_file(), "bytes": path.stat().st_size if path.is_file() else 0}
    return {
        "result_status": result.get("status"),
        "case_id": result.get("case_id"),
        "layout_error_count": len(layout.get("errors", [])),
        "render_error_count": len(render.get("errors", [])),
        "overflow_elements": overflow,
        "pptx_slide_count": render.get("pptx_slide_count"),
        "pdf_page_count": render.get("pdf_page_count"),
        "png_page_count": render.get("png_page_count"),
        "page_parity": render.get("page_parity"),
        "png_file_count": len(list((output / "slides").glob("slide-*.png"))),
        "diagnostic_file_count": len(list((output / "diagnostics").glob("slide-*.json"))),
        "missing_evidence_slides": missing_evidence,
        "partial_evidence_slides": [
            slide_id for slide_id, item in evidence.items()
            if item.get("evidence_status", "verified" if item.get("references") and all(
                ref.get("quote_verification") == "exact_whitespace_normalized_match" for ref in item.get("references", [])
            ) else "partial") != "verified"
        ],
        "unsupported_numeric_claims": unsupported,
        "artifact_paths": sorted(item.get("path") for item in result.get("artifacts", []) if item.get("path")),
        "artifacts": artifacts,
    }


def all_artifacts_exist(metrics: dict[str, Any]) -> bool:
    return all(item["exists"] and item["bytes"] > 0 for item in metrics["artifacts"].values())


def contract_type_check() -> dict[str, Any]:
    """SYNTHETIC mixed-type declarations must retain their declared JSON types."""
    case = {
        "case_id": "SYNTHETIC-CONTRACT-001",
        "output_contract": {"fields": [
            "editable_presentation",
            {"name": "deck_files", "type": "array"},
            {"name": "pdf_paths", "type": "array"},
            {"name": "preview_manifest", "type": "object"},
            {"name": "render_status", "type": "string"},
            {"name": "render_record", "type": "object"},
            {"name": "unmeasured_count", "type": "number"},
            {"name": "status", "type": "string"},
            {"name": "case_id", "type": "string"},
        ]},
    }
    result = initial_result(case, "SYNTHETIC-CONTRACT-001", "Synthetic contract test")
    fill_dynamic_fields(result, case, {
        "pptx": "presentation.pptx",
        "pdf": "presentation.pdf",
        "previews": ["slides/slide-01.png", "contact_sheet.png"],
        "render_record": {"render_audit": "render_audit.json"},
        "status": "success",
    })
    checks = {
        "string_presentation": result.get("editable_presentation") == "presentation.pptx",
        "array_presentation": result.get("deck_files") == ["presentation.pptx"],
        "array_pdf": result.get("pdf_paths") == ["presentation.pdf"],
        "object_previews": result.get("preview_manifest") == {"items": ["slides/slide-01.png", "contact_sheet.png"]},
        "string_render_status": result.get("render_status") == "success",
        "object_render_record": result.get("render_record") == {"render_audit": "render_audit.json"},
        "unknown_number_not_fabricated": result.get("unmeasured_count") is None,
        "reserved_status_preserved": result.get("status") == "partial",
        "reserved_case_id_preserved": result.get("case_id") == "SYNTHETIC-CONTRACT-001",
    }
    return {"synthetic": True, "checks": checks, "result": result, "passed": all(checks.values())}


def missing_template_check(output: Path) -> dict[str, Any]:
    """A declared but absent template must not silently select another PPTX."""
    case_output = output / "missing-declared-template"
    runtime = case_output / "synthetic-runtime"
    step = run_logged([sys.executable, str(EXAMPLES / "generate_synthetic.py"), "--root", str(runtime)], case_output / "logs" / "generate.log")
    case_path = runtime / "input" / "case.json"
    case = load_json(case_path)
    case["template"] = "materials/deliberately-absent.pptx"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    prepare = run_logged([sys.executable, str(SCRIPTS / "prepare.py"), "--input", str(runtime / "input"), "--work", str(case_output / "work"), "--output", str(case_output)], case_output / "logs" / "prepare.log") if step["exit_code"] == 0 else None
    audit = load_json(case_output / "template_audit.json")
    checks = {
        "generator_succeeded": step["exit_code"] == 0,
        "prepare_rejected_missing_declaration": bool(prepare and prepare["exit_code"] != 0),
        "failed_template_audit": audit.get("status") == "failed",
        "no_silent_substitute": audit.get("template") is None,
    }
    return {"synthetic": True, "generate_step": step, "prepare_step": prepare, "checks": checks, "passed": all(checks.values())}


def run_case(output: Path, name: str, mutate: Callable[[dict[str, Any]], None] | None, dpi: int) -> dict[str, Any]:
    case_output = output / name
    runtime = case_output / "synthetic-runtime"
    work = case_output / "work"
    case_output.mkdir(parents=True, exist_ok=True)
    steps = []
    steps.append(run_logged([sys.executable, str(EXAMPLES / "generate_synthetic.py"), "--root", str(runtime)], case_output / "logs" / "generate.log"))
    prepare_code = 1
    finish_code = None
    if steps[-1]["exit_code"] == 0:
        steps.append(run_logged([sys.executable, str(SCRIPTS / "prepare.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(case_output)], case_output / "logs" / "prepare.log"))
        prepare_code = steps[-1]["exit_code"]
    if prepare_code == 0:
        spec = load_json(runtime / "synthetic_deck_spec.json")
        if mutate:
            mutate(spec)
        (work / "deck_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        steps.append(run_logged([sys.executable, str(SCRIPTS / "finish.py"), "--input", str(runtime / "input"), "--work", str(work), "--output", str(case_output), "--dpi", str(dpi)], case_output / "logs" / "finish.log"))
        finish_code = steps[-1]["exit_code"]
    return {"name": name, "synthetic": True, "steps": steps, "prepare_exit_code": prepare_code, "finish_exit_code": finish_code, "metrics": output_metrics(case_output)}


def add_text(slide: Any, text: str, box: list[float], size: float) -> None:
    from pptx.util import Inches, Pt
    shape = slide.shapes.add_textbox(*(Inches(value) for value in box))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.06)
    frame.margin_top = frame.margin_bottom = Inches(0.06)
    for index, line in enumerate(text.split("\n")):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = line
        run.font.name = "Arial"
        run.font.size = Pt(size)


def build_blank_control(spec: dict[str, Any], input_root: Path, output: Path) -> None:
    """Direct python-pptx authoring on a default blank layout; no custom template or solver."""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    safe = spec.get("safe_in", [0.35, 0.3, 12.633333, 6.8])
    for slide_spec in spec.get("slides", []):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        title = slide_spec.get("title")
        if title:
            add_text(slide, str(title), [safe[0], safe[1], safe[2], 0.65], 28)
        body = slide_spec.get("body")
        bullets = slide_spec.get("bullets")
        if body is None and isinstance(bullets, list):
            body = "\n".join(f"• {item}" for item in bullets)
        if body:
            add_text(slide, str(body), [safe[0], safe[1] + 0.9, safe[2], max(0.5, safe[3] - 0.9)], 18)
        for shape_spec in slide_spec.get("shapes", []):
            box = shape_spec.get("box_in")
            if not box:
                continue
            if shape_spec.get("kind", "text") == "text":
                add_text(slide, str(shape_spec.get("text", "")), box, float(shape_spec.get("font_size_pt", 18)))
            elif shape_spec.get("kind") == "image":
                source = input_root / str(shape_spec.get("path", ""))
                # Common direct-authoring behavior: fill the container rather than aspect-fit it.
                slide.shapes.add_picture(str(source), *(Inches(value) for value in box))
        if slide_spec.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(slide_spec["notes"])
    output.mkdir(parents=True, exist_ok=True)
    prs.save(str(output / "presentation.pptx"))


def layout_retention(spec: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any]:
    generated = audit.get("generated_deck_audit", audit)
    actual = [item.get("actual_layout_name") for item in generated.get("existing_slide_layout_relationships", [])]
    expected = [slide.get("layout") for slide in spec.get("slides", [])]
    matches = [index < len(actual) and actual[index] == wanted for index, wanted in enumerate(expected)]
    return {
        "required_layout_names": expected,
        "actual_slide_layout_names": actual,
        "per_slide_match": matches,
        "ratio": round(sum(matches) / max(1, len(matches)), 6),
    }


def run_blank_control(output: Path, positive_output: Path, dpi: int) -> dict[str, Any]:
    from finish import export_pdf, export_pngs
    from render_audit import audit_render
    from template_audit import audit_template
    started = time.perf_counter()
    control_output = output / "blank-control"
    work = control_output / "work"
    work.mkdir(parents=True, exist_ok=True)
    spec = load_json(positive_output / "work" / "deck_spec.json")
    input_root = positive_output / "synthetic-runtime" / "input"
    build_blank_control(spec, input_root, control_output)
    commands = []
    pdf, export_error = export_pdf(control_output / "presentation.pptx", work, control_output, commands)
    pngs: list[Path] = []
    png_method = "not rendered"
    png_error = None
    if pdf:
        pngs, png_method, png_error = export_pngs(pdf, work, control_output, dpi, commands)
    render = {}
    if pdf and pngs:
        render = audit_render(control_output / "presentation.pptx", pdf, pngs, {"slides": []}, control_output, png_method)
    write_json(control_output / "render_commands.json", {"commands": commands, "png_method": png_method, "export_error": export_error, "png_error": png_error})
    source_audit = load_json(positive_output / "template_audit.json")
    skill_retention = layout_retention(spec, source_audit)
    control_audit = audit_template(control_output / "presentation.pptx", control_output)
    control_retention = layout_retention(spec, control_audit)
    write_json(control_output / "template_audit.json", control_audit)
    positive_metrics = output_metrics(positive_output)
    comparison = {
        "synthetic": True,
        "not_an_official_baseline": True,
        "methodology": "Default python-pptx blank layout with direct text boxes and container-filling images, versus the same synthetic content through the Skill with the supplied custom template. Both PDF/PNG exports use the same discovered tools. The control has no fixed-box solver, so its overflow count is null rather than zero.",
        "metrics": {
            "required_layout_relationship_retention": {"blank_control": control_retention, "skill": skill_retention},
            "layout_overflow_element_count": {"blank_control": None, "skill": len(positive_metrics["overflow_elements"])},
            "page_parity": {"blank_control": render.get("page_parity"), "skill": positive_metrics["page_parity"]},
            "pptx_slide_count": {"blank_control": render.get("pptx_slide_count"), "skill": positive_metrics["pptx_slide_count"]},
            "pdf_page_count": {"blank_control": render.get("pdf_page_count"), "skill": positive_metrics["pdf_page_count"]},
            "png_page_count": {"blank_control": render.get("png_page_count"), "skill": positive_metrics["png_page_count"]},
            "render_error_count": {"blank_control": len(render.get("errors", [])), "skill": positive_metrics["render_error_count"]},
        },
        "limitations": [
            "This synthetic control isolates custom-layout inheritance and export parity; it is not an organizer baseline or a visual-quality score.",
            "The blank control does not run layout solving or expected-content geometry checks; absent measurements are null.",
            "Container-filling images in the control are documented direct-authoring behavior, not a claim about all blank-deck workflows.",
        ],
        "duration_seconds": round(time.perf_counter() - started, 3),
    }
    write_json(output / "baseline_comparison.json", comparison)
    comparison["passed"] = bool(
        not export_error and not png_error and render.get("page_parity")
        and control_retention["ratio"] == 0 and skill_retention["ratio"] == 1
    )
    write_json(output / "baseline_comparison.json", comparison)
    return comparison


def probe_version(command: list[str]) -> dict[str, Any]:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
        return {"command": command, "exit_code": completed.returncode, "output": (completed.stdout + completed.stderr).strip()[:1000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "exit_code": None, "output": f"{type(exc).__name__}: {exc}"}


def environment_record() -> dict[str, Any]:
    packages = {}
    for name in ("python-pptx", "pymupdf", "Pillow"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    office = office_tool()
    poppler = pdftoppm_tool()
    return {
        "python": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": packages,
        "soffice": office,
        "pdftoppm": poppler,
        "soffice_version": probe_version([office, "--version"]) if office else None,
        "pdftoppm_version": probe_version([poppler, "-v"]) if poppler else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/tmp/slide-render-selfcheck"))
    parser.add_argument("--dpi", type=int, default=96)
    args = parser.parse_args()
    output = args.output.resolve()
    if output == BUNDLE or BUNDLE in output.parents:
        raise SystemExit("Refusing to write into the reusable Skill bundle; choose an external output directory")
    output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    summary: dict[str, Any] = {
        "schema_version": 1,
        "synthetic": True,
        "started_utc": utc_now(),
        "environment": environment_record(),
        "cases": [],
        "overall_passed": False,
    }
    try:
        summary["contract_types"] = contract_type_check()
        summary["missing_declared_template"] = missing_template_check(output)
        positive = run_case(output, "positive", None, args.dpi)
        metrics = positive["metrics"]
        positive["checks"] = {
            "expected_exit_codes": positive["prepare_exit_code"] == 0 and positive["finish_exit_code"] == 0,
            "success_status": metrics["result_status"] == "success",
            "all_artifacts_exist": all_artifacts_exist(metrics),
            "three_page_parity": metrics["page_parity"] is True and metrics["pptx_slide_count"] == metrics["pdf_page_count"] == metrics["png_page_count"] == 3,
            "no_overflow_or_evidence_defect": not metrics["overflow_elements"] and not metrics["partial_evidence_slides"],
        }
        positive["passed"] = all(positive["checks"].values())
        summary["cases"].append(positive)

        if positive["passed"]:
            baseline = run_blank_control(output, output / "positive", args.dpi)
            summary["baseline_comparison"] = {key: value for key, value in baseline.items() if key != "metrics"}
            summary["baseline_comparison"]["metrics"] = baseline["metrics"]
        else:
            summary["baseline_comparison"] = {"passed": False, "limitation": "Skipped because the positive pipeline did not pass."}

        # A same-directory rerun with fewer pages must remove stale page-level artifacts.
        positive_output = output / "positive"
        repeat_spec = load_json(positive_output / "work" / "deck_spec.json")
        repeat_spec["slides"] = repeat_spec.get("slides", [])[:2]
        (positive_output / "work" / "deck_spec.json").write_text(json.dumps(repeat_spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        repeat_step = run_logged([sys.executable, str(SCRIPTS / "finish.py"), "--input", str(positive_output / "synthetic-runtime" / "input"), "--work", str(positive_output / "work"), "--output", str(positive_output), "--dpi", str(args.dpi)], positive_output / "logs" / "finish-repeat-two-pages.log")
        repeat_metrics = output_metrics(positive_output)
        repeat_checks = {
            "expected_exit_code": repeat_step["exit_code"] == 0,
            "two_page_parity": repeat_metrics["page_parity"] is True and repeat_metrics["pptx_slide_count"] == repeat_metrics["pdf_page_count"] == repeat_metrics["png_page_count"] == 2,
            "no_stale_third_page": repeat_metrics["png_file_count"] == 2 and repeat_metrics["diagnostic_file_count"] == 2 and not (positive_output / "slides" / "slide-03.png").exists() and not (positive_output / "diagnostics" / "slide-03.json").exists(),
            "artifact_list_has_no_stale_paths": all("slide-03" not in path for path in repeat_metrics["artifact_paths"]),
        }
        summary["rerun_idempotence"] = {"step": repeat_step, "metrics": repeat_metrics, "checks": repeat_checks, "passed": all(repeat_checks.values())}

        def missing_evidence(spec: dict[str, Any]) -> None:
            spec["slides"][0]["evidence"] = []

        def numeric_mismatch(spec: dict[str, Any]) -> None:
            for shape in spec["slides"][1]["shapes"]:
                if shape.get("id") == "caption":
                    shape["text"] = str(shape["text"]).replace("Two equal bars", "3 equal bars")

        def invalid_locator(spec: dict[str, Any]) -> None:
            spec["slides"][0]["evidence"] = [{"source": "materials/deliberately-absent.pdf", "page": 99}]

        negative_specs = [
            ("overflow", lambda spec: spec["slides"][0].update({"body": "\n".join(["DELIBERATE SYNTHETIC OVERFLOW — this sentence must not be hidden by shrinking."] * 48), "bullets": None, "body_style": {"font_size_pt": 18, "font_floor_pt": 12, "autofit": True}}), "overflow"),
            ("missing-evidence", missing_evidence, "missing"),
            ("invalid-locator", invalid_locator, "locator"),
            ("numeric-mismatch", numeric_mismatch, "numeric"),
        ]
        for name, mutation, kind in negative_specs:
            case = run_case(output, name, mutation, args.dpi)
            metrics = case["metrics"]
            audit_only_numeric = kind == "numeric"
            checks = {
                "expected_exit_codes": case["prepare_exit_code"] == 0 and case["finish_exit_code"] == (0 if audit_only_numeric else 2),
                "honest_status": metrics["result_status"] == ("success" if audit_only_numeric else "partial"),
                "real_artifacts_retained": all_artifacts_exist(metrics),
            }
            if kind == "overflow":
                checks["deliberate_overflow_detected"] = len(metrics["overflow_elements"]) >= 1
            elif kind == "missing":
                checks["missing_evidence_detected"] = len(metrics["missing_evidence_slides"]) >= 1
            elif kind == "locator":
                checks["invalid_locator_is_partial"] = len(metrics["partial_evidence_slides"]) >= 1
            else:
                checks["unsupported_numeric_claim_detected"] = len(metrics["unsupported_numeric_claims"]) >= 1
                checks["numeric_mismatch_is_not_quote_syntax_failure"] = all(item.get("references") for item in load_json(output / name / "result.json").get("evidence_map", {}).values())
            case["checks"] = checks
            case["passed"] = all(checks.values())
            summary["cases"].append(case)
    except Exception as exc:
        summary["harness_error"] = f"{type(exc).__name__}: {exc}"
        summary["traceback"] = traceback.format_exc()[-12000:]
    summary["completed_utc"] = utc_now()
    summary["duration_seconds"] = round(time.perf_counter() - started, 3)
    summary["overall_passed"] = bool(
        not summary.get("harness_error")
        and summary.get("cases")
        and all(case.get("passed") for case in summary["cases"])
        and summary.get("baseline_comparison", {}).get("passed")
        and summary.get("rerun_idempotence", {}).get("passed")
        and summary.get("contract_types", {}).get("passed")
        and summary.get("missing_declared_template", {}).get("passed")
    )
    write_json(output / "verification_summary.json", summary)
    print(json.dumps({"overall_passed": summary["overall_passed"], "case_count": len(summary["cases"]), "duration_seconds": summary["duration_seconds"], "summary": str(output / "verification_summary.json")}, ensure_ascii=False))
    return 0 if summary["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
