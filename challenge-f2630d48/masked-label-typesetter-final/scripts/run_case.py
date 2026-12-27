#!/usr/bin/env python3
"""Offline deterministic layout/composition/audit pipeline with dynamic result.json."""
from __future__ import annotations

import argparse
import traceback
from pathlib import Path

from audit_labels import audit
from contract import write_result
from label_layout import layout_plan
from mask_compose import composite
from raster_common import PlanError, dump_json, load_json


def run(case_path: str | Path, plan_path: str | Path, output_dir: str | Path, work_dir: str | Path) -> tuple[bool, list[str]]:
    case = load_json(case_path)
    output = Path(output_dir)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, str | Path] = {}
    errors: list[str] = []
    try:
        plan = load_json(plan_path)
        if case.get("case_id") and plan.get("case_id") and case["case_id"] != plan["case_id"]:
            raise PlanError("case_id differs between case.json and plan.json")
        rendered, _, _ = layout_plan(plan, plan_path)
        rendered_path = work / "plan.rendered.json"
        dump_json(rendered_path, rendered)
        artifacts["plan"] = rendered_path
        corrected = work / "corrected.png"
        pretext = work / "pretext.png"
        final, prepared, _, _ = composite(rendered, rendered_path)
        final.save(corrected, format="PNG")
        prepared.save(pretext, format="PNG")
        artifacts["image"] = corrected
        artifacts["pretext"] = pretext
        label_report, pixel_report = audit(rendered, rendered_path, corrected, pretext)
        label_path = work / "label_audit.json"
        pixel_path = work / "pixel_preservation.json"
        dump_json(label_path, label_report)
        dump_json(pixel_path, pixel_report)
        artifacts["label_audit"] = label_path
        artifacts["pixel_preservation"] = pixel_path
        if not label_report["passed"]:
            errors.append("one or more exact-text/layout audits failed")
        if not pixel_report["passed"]:
            errors.append("strict outside-mask pixel preservation failed")
        complete = not errors
        result = write_result(case, output, artifacts, complete, errors)
        result_errors = result.get("errors", [])
        status_values = [value for key, value in result.items() if key in ("status", "state") or key.endswith("_status")]
        status_ok = any(value in ("complete", "success", "completed", "ok") for value in status_values)
        return status_ok and not errors and not result_errors, errors
    except (PlanError, OSError, KeyError, TypeError, ValueError) as error:
        errors.append(f"{type(error).__name__}: {error}")
        write_result(case, output, artifacts, False, errors)
        return False, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--plan", default="/app/work/plan.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--debug-traceback", action="store_true")
    args = parser.parse_args()
    try:
        ok, errors = run(args.case, args.plan, args.output_dir, args.work_dir)
    except Exception as error:  # case.json itself may be unreadable; do not hide that failure.
        if args.debug_traceback:
            traceback.print_exc()
        print(f"RUN ERROR: {type(error).__name__}: {error}")
        return 2
    for error in errors:
        print(f"PARTIAL: {error}")
    print("COMPLETE" if ok else "PARTIAL — inspect result.json and audits")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
