#!/usr/bin/env python3
"""Create an honest partial result before scientific reading begins."""

import argparse
import sys
from pathlib import Path

from common import JsonInputError, atomic_write_text, discover_sources, load_json, scaffold_result, write_json


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, task.md, figure, and tables")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--force", action="store_true", help="Replace existing scaffold destinations")
    return parser.parse_args()


def main():
    args = parse_args()
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    draft_path = work_dir / "result.draft.json"
    result_path = output_dir / "result.json"
    for path in (draft_path, result_path):
        if path.exists() and not args.force:
            print("REFUSED: %s exists; use --force to replace it" % path, file=sys.stderr)
            return 2

    case = None
    errors = []
    try:
        case = load_json(input_dir / "case.json")
        if not isinstance(case, dict):
            raise JsonInputError("case.json must contain an object")
    except JsonInputError as exc:
        errors.append({"code": "invalid_case", "message": str(exc)})
    if not (input_dir / "task.md").is_file():
        errors.append({"code": "missing_task", "message": "task.md is required"})

    sources = []
    if case is not None:
        try:
            sources = discover_sources(input_dir)
        except OSError as exc:
            errors.append({"code": "inventory_failed", "message": str(exc)})
        figures = [source for source in sources if source["kind"] == "original_figure"]
        if len(figures) != 1:
            errors.append({
                "code": "figure_count",
                "message": "Expected exactly one supplied original image; found %d. Caption-only figures must be recorded as gaps, not invented." % len(figures),
            })
        if not isinstance(case.get("case_id"), str) or not case.get("case_id"):
            errors.append({"code": "case_id", "message": "case.json requires a non-empty case_id"})
        if "output_contract" not in case:
            errors.append({"code": "output_contract", "message": "case.json requires output_contract"})

    if case is None:
        result = {
            "schema_version": "chart-evidence-result/1.0",
            "case_id": None,
            "status": "input_error",
            "status_reason": "Cannot read the original case; no scientific values were inferred.",
            "output_contract": None,
            "required_elements": [],
            "element_dispositions": [],
            "sources": [],
            "observations": [],
            "claims": [],
            "uncertainties": [],
            "conflicts": [],
            "gaps": [],
            "pending_work": [],
            "input_errors": errors,
            "change_records": [{
                "record_id": "change-0001",
                "sequence": 1,
                "action": "input_error",
                "details": "Stopped before material interpretation because case.json was unavailable or invalid.",
            }],
        }
    else:
        result = scaffold_result(case, sources)
        if errors:
            result["status"] = "input_error"
            result["status_reason"] = "Input contract or supplied-material inventory is invalid; no scientific reading was forced."
            result["input_errors"] = errors
            result["pending_work"] = []
            result["change_records"][0]["action"] = "input_error"
            result["change_records"][0]["details"] = "Created an input_error scaffold; inspect input_errors before further work."

    write_json(draft_path, result)
    write_json(result_path, result)
    atomic_write_text(output_dir / "audit.md", "# Chart-evidence audit\n\nStatus: **%s**. This is a scaffold, not a completed scientific review. See `result.json` for pending work or input errors. No values have been inferred from absent material.\n" % result["status"])
    print("WROTE %s" % draft_path)
    print("WROTE %s" % result_path)
    print("STATUS %s" % result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
