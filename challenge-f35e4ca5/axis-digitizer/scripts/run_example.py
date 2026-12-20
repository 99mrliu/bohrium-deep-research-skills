#!/usr/bin/env python3
"""Run the synthetic example end to end and verify positive and negative behavior."""

import argparse
import json
import math
from pathlib import Path
import shlex
import subprocess
import sys


SCRIPTS = Path(__file__).resolve().parent


def execute(command, log_path):
    completed = subprocess.run([str(part) for part in command], text=True, capture_output=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("$ " + shlex.join(str(part) for part in command) + "\n" +
                        f"exit_code={completed.returncode}\n--- stdout ---\n{completed.stdout}" +
                        f"--- stderr ---\n{completed.stderr}", encoding="utf-8")
    return {
        "command": [str(part) for part in command],
        "exit_code": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
        "log": str(log_path),
    }


def require_success(record):
    if record["exit_code"] != 0:
        raise RuntimeError(f"command failed; see {record['log']}: {record['stderr']}")


def require_failure(record, expected_phrase):
    if record["exit_code"] == 0:
        raise RuntimeError(f"negative case unexpectedly succeeded; see {record['log']}")
    combined = record["stdout"] + record["stderr"]
    if expected_phrase not in combined:
        raise RuntimeError(f"negative case did not report {expected_phrase!r}; see {record['log']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path,
                        help="Runtime artifact directory; must be outside the text-only skill bundle")
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    records = []
    try:
        generate = [sys.executable, SCRIPTS / "generate_example.py", "--output-dir", output]
        record = execute(generate, output / "logs" / "01-generate.log")
        records.append(record)
        require_success(record)

        early = [sys.executable, SCRIPTS / "finalize_result.py", "--case", output / "case.json",
                 "--output", output / "early-result.json", "--status", "partial",
                 "--note", "Early scaffold before digitization; contract fields remain honestly null."]
        record = execute(early, output / "logs" / "02-early-partial.log")
        records.append(record)
        require_success(record)
        early_result = json.loads((output / "early-result.json").read_text(encoding="utf-8"))
        if set(early_result["unfilled_output_contract_fields"]) != {"points", "axis_summary", "missing_figures"}:
            raise RuntimeError("early partial result did not preserve all three contract fields")

        digitize = [sys.executable, SCRIPTS / "digitize.py", "--plan", output / "plan.json",
                    "--output-dir", output / "digitized"]
        record = execute(digitize, output / "logs" / "03-digitize.log")
        records.append(record)
        require_success(record)
        digitized = json.loads((output / "digitized" / "digitized.json").read_text(encoding="utf-8"))
        truth = json.loads((output / "truth.json").read_text(encoding="utf-8"))
        series_by_id = {series["id"]: series for series in digitized["series"]}
        errors = {}
        for series_id in ("synthetic_linear", "synthetic_log"):
            series = series_by_id[series_id]
            if series["summary"]["observed_columns"] < truth["acceptance"]["minimum_observed_columns_per_series"]:
                raise RuntimeError(f"too few observed columns for {series_id}")
            absolute_errors = []
            relative_errors = []
            for point in series["points"]:
                if point["y_value"] is None:
                    continue
                x = point["x_value"]
                expected = (70 + 2 * x + 3 * math.sin(0.9 * x) if series_id == "synthetic_linear"
                            else 2 * 10 ** (0.17 * x))
                absolute_errors.append(abs(point["y_value"] - expected))
                relative_errors.append(abs(point["y_value"] - expected) / expected)
            if series_id == "synthetic_linear":
                if max(absolute_errors) > truth["acceptance"]["primary_max_abs_error_au"]:
                    raise RuntimeError("primary curve error exceeded synthetic acceptance threshold")
                errors[series_id] = {"max_absolute_error_au": max(absolute_errors)}
            else:
                if max(relative_errors) > truth["acceptance"]["secondary_max_relative_error"]:
                    raise RuntimeError("secondary curve error exceeded synthetic acceptance threshold")
                errors[series_id] = {"max_relative_error": max(relative_errors)}
        red_gap = [point for point in series_by_id["synthetic_linear"]["points"]
                   if point["x_pixel"] in truth["intentional_red_gap_pixels"]]
        if len(red_gap) != 2 or any(point["status"] != "interpolated" for point in red_gap):
            raise RuntimeError("intentional two-column gap was not explicitly interpolated")
        for calibration in digitized["calibration"].values():
            if calibration["max_abs_residual_px"] > calibration["residual_max_px"]:
                raise RuntimeError("accepted calibration exceeded its residual limit")

        points_field = {
            "csv": "digitized/points.csv",
            "json": "digitized/digitized.json",
            "overlay_for_visual_qa": "digitized/overlay.png",
            "series": {series["id"]: series["summary"] for series in digitized["series"]},
        }
        axis_field = {
            name: {"scale": calibration["scale"], "unit": calibration["unit"],
                   "max_abs_residual_px": calibration["max_abs_residual_px"]}
            for name, calibration in digitized["calibration"].items()
        }
        (output / "points-field.json").write_text(json.dumps(points_field, indent=2, sort_keys=True) + "\n",
                                                  encoding="utf-8")
        (output / "axis-field.json").write_text(json.dumps(axis_field, indent=2, sort_keys=True) + "\n",
                                                encoding="utf-8")
        finalize = [sys.executable, SCRIPTS / "finalize_result.py", "--case", output / "case.json",
                    "--output", output / "result.json", "--status", "success",
                    "--digitized", output / "digitized" / "digitized.json",
                    "--field-json", f"points={output / 'points-field.json'}",
                    "--field-json", f"axis_summary={output / 'axis-field.json'}",
                    "--field-json", f"missing_figures={output / 'missing_figures.json'}",
                    "--source", str(output / "synthetic_dual_axis.png"),
                    "--note", "Synthetic-only functional test; not an official case or benchmark."]
        record = execute(finalize, output / "logs" / "04-finalize.log")
        records.append(record)
        require_success(record)
        final_result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        original_case = json.loads((output / "case.json").read_text(encoding="utf-8"))
        if final_result["case_id"] != original_case["case_id"]:
            raise RuntimeError("final result did not preserve original case_id")
        if any(final_result.get(name) is None for name in original_case["output_contract"]):
            raise RuntimeError("final result left a contract field null despite success")
        if final_result["missing_figures"][0]["status"] != "missing_pixels":
            raise RuntimeError("missing caption-mentioned figure was not explicit")

        invalid_log_plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        invalid_log_plan["axes"]["y2"]["anchors"][1]["value"] = 0
        invalid_log_path = output / "negative-invalid-log-plan.json"
        invalid_log_path.write_text(json.dumps(invalid_log_plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        negative_log = [sys.executable, SCRIPTS / "digitize.py", "--plan", invalid_log_path,
                        "--output-dir", output / "negative-invalid-log-output"]
        record = execute(negative_log, output / "logs" / "05-negative-invalid-log.log")
        records.append(record)
        require_failure(record, "log10 tick values must be > 0")

        bad_calibration_plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        bad_calibration_plan["axes"]["x"]["anchors"][1]["value"] = 6.5
        bad_calibration_path = output / "negative-bad-calibration-plan.json"
        bad_calibration_path.write_text(json.dumps(bad_calibration_plan, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
        negative_calibration = [sys.executable, SCRIPTS / "digitize.py", "--plan", bad_calibration_path,
                                "--output-dir", output / "negative-bad-calibration-output"]
        record = execute(negative_calibration, output / "logs" / "06-negative-bad-calibration.log")
        records.append(record)
        require_failure(record, "calibration max residual")

        case_id_override = [sys.executable, SCRIPTS / "finalize_result.py", "--case", output / "case.json",
                            "--output", output / "negative-case-id-result.json", "--status", "partial",
                            "--field-json", f"case_id={output / 'case.json'}"]
        record = execute(case_id_override, output / "logs" / "07-negative-case-id-override.log")
        records.append(record)
        require_failure(record, "case_id is always copied from the original case")

        run_record = {
            "schema_version": "axis-digitizer-example-run-v1",
            "synthetic_only": True,
            "official_cases_run": False,
            "baseline_agent_comparison": False,
            "benchmark_score_claimed": False,
            "status": "passed",
            "commands": records,
            "positive_checks": {
                "case_id_preserved": True,
                "all_output_contract_fields_filled": True,
                "early_partial_scaffold_verified": True,
                "missing_pixels_listed_not_constructed": True,
                "raw_calibration_residuals_within_limits": True,
                "intentional_gap_marked_interpolated": True,
                "series_errors_against_generation_formulas": errors,
                "series_summaries": {series["id"]: series["summary"] for series in digitized["series"]},
            },
            "negative_checks": {
                "zero_log_tick_rejected_nonzero": True,
                "bad_calibration_residual_rejected_nonzero": True,
                "original_case_id_override_rejected_nonzero": True,
            },
            "interpretation": "Functional synthetic evidence only; no scientific accuracy or official-case gain is claimed.",
        }
        (output / "run-record.json").write_text(json.dumps(run_record, indent=2, sort_keys=True,
                                                             allow_nan=False) + "\n", encoding="utf-8")
    except (RuntimeError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"run example: ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": "passed", "synthetic_only": True,
                      "run_record": str(output / "run-record.json")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
