#!/usr/bin/env python3
"""Run real checkpoint/replay/invalidation tests on copied synthetic fixtures."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


EXAMPLES = Path(__file__).resolve().parent
RUNNER = EXAMPLES.parent / "scripts" / "checkpoint_runner.py"
FIXTURE_NAMES = ["case.json", "task.md", "measurements.csv", "plan.json"]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=str(path.parent), prefix=".demo-", text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def atomic_json(path, value):
    atomic_text(path, canonical(value))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fixture_hashes():
    paths = [EXAMPLES / name for name in FIXTURE_NAMES]
    paths.extend(sorted((EXAMPLES / "stages").glob("*.py")))
    return {str(path.relative_to(EXAMPLES)): digest(path) for path in paths}


def copy_scenario(destination):
    """Copy every mutable input/code/plan file; never mutate source fixtures."""

    input_dir = destination / "input"
    plan_dir = destination / "plan"
    (plan_dir / "stages").mkdir(parents=True, exist_ok=False)
    input_dir.mkdir()
    for name in FIXTURE_NAMES:
        target = plan_dir / name if name == "plan.json" else input_dir / name
        shutil.copyfile(EXAMPLES / name, target)
    for source in sorted((EXAMPLES / "stages").glob("*.py")):
        shutil.copyfile(source, plan_dir / "stages" / source.name)
    work = destination / "work"
    output = destination / "output"
    work.mkdir()
    output.mkdir()
    return {
        "case": input_dir / "case.json",
        "input": input_dir,
        "plan": plan_dir / "plan.json",
        "work": work,
        "output": output,
    }


def main():
    parser = argparse.ArgumentParser(description="合成示例，不是正式案例或成绩")
    parser.add_argument("--output", required=True, help="不存在或为空的演示输出目录")
    args = parser.parse_args()
    root = Path(args.output).expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        parser.error("--output 必须不存在或为空；不会清空或覆盖用户文件")
    root.mkdir(parents=True, exist_ok=True)
    before_hashes = fixture_hashes()
    checks = []
    calls = []

    def record_check(name, condition, details):
        checks.append({"name": name, "passed": bool(condition), "details": details})
        if not condition:
            raise AssertionError("%s: %s" % (name, details))

    def invoke(label, scenario, expected, mode="run"):
        command = [
            sys.executable,
            str(RUNNER),
            "--case",
            str(scenario["case"]),
            "--plan",
            str(scenario["plan"]),
            "--work",
            str(scenario["work"]),
            "--output",
            str(scenario["output"]),
            "--input",
            str(scenario["input"]),
            "--mode",
            mode,
            "--budget-seconds",
            "120",
        ]
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=environment,
            check=False,
        )
        try:
            payload = json.loads(completed.stdout) if completed.stdout.strip() else {}
        except json.JSONDecodeError:
            payload = {"unparsed_stdout": completed.stdout}
        call = {
            "label": label,
            "mode": mode,
            "returncode": completed.returncode,
            "expected_returncode": expected,
            "stage_statuses": {
                name: record.get("status")
                for name, record in payload.get("stages", {}).items()
            },
            "stderr": completed.stderr,
        }
        calls.append(call)
        record_check(
            label + ":exit_code",
            completed.returncode == expected,
            {"expected": expected, "actual": completed.returncode, "stderr": completed.stderr},
        )
        return payload

    try:
        main_scenario = copy_scenario(root)
        marker = main_scenario["work"] / "analyze_failure.once"
        atomic_text(marker, "synthetic one-time failure injection\n")

        first = invoke("first_injected_failure", main_scenario, 2)
        first_result = read_json(main_scenario["output"] / "result.json")
        atomic_json(main_scenario["output"] / "first_partial_result.json", first_result)
        expected_first = {"import": "success", "clean": "success", "analyze": "failed", "report": "blocked"}
        actual_first = {name: value.get("status") for name, value in first["stages"].items()}
        record_check("first:partial_and_dependency_block", first_result["status"] == "partial" and actual_first == expected_first, actual_first)
        failure_path = main_scenario["work"] / "failures" / "analyze" / "attempt_0001" / "failure.json"
        failure = read_json(failure_path)
        failure_stderr = (failure_path.parent / "stderr.txt").read_text(encoding="utf-8")
        record_check(
            "first:failure_scene",
            failure["failure"]["exit_code"] == 42 and "intentional" in failure_stderr,
            {"failure": str(failure_path), "exit_code": failure["failure"]["exit_code"]},
        )

        second = invoke("second_resume", main_scenario, 0)
        second_statuses = {name: value.get("status") for name, value in second["stages"].items()}
        record_check(
            "second:skip_upstream_and_finish",
            second_statuses == {"import": "skipped", "clean": "skipped", "analyze": "success", "report": "success"},
            second_statuses,
        )

        third = invoke("third_all_skip", main_scenario, 0)
        third_statuses = {name: value.get("status") for name, value in third["stages"].items()}
        record_check("third:all_skip", set(third_statuses.values()) == {"skipped"}, third_statuses)

        copied_csv = main_scenario["input"] / "measurements.csv"
        with copied_csv.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("S009,treatment,20\n")
        fourth = invoke("fourth_input_change", main_scenario, 0)
        fourth_statuses = {name: value.get("status") for name, value in fourth["stages"].items()}
        record_check(
            "fourth:input_change_invalidates_downstream",
            fourth_statuses == {"import": "success", "clean": "success", "analyze": "success", "report": "success"},
            fourth_statuses,
        )
        record_check(
            "fourth:dependency_rerun_reasons",
            all(fourth["stages"][name]["reason"] == "dependency_rerun" for name in ["clean", "analyze", "report"]),
            {name: fourth["stages"][name]["reason"] for name in ["clean", "analyze", "report"]},
        )

        cleaned_path = main_scenario["output"] / "cleaned.csv"
        with cleaned_path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("S999,control,not-a-number,false,true\n")
        fifth = invoke("fifth_output_tamper", main_scenario, 0)
        record_check(
            "fifth:tampered_output_reruns_and_recovers",
            fifth["stages"]["clean"]["status"] == "success"
            and fifth["stages"]["clean"]["reason"] == "output_changed"
            and fifth["stages"]["import"]["status"] == "skipped"
            and fifth["stages"]["analyze"]["status"] == "success"
            and fifth["stages"]["report"]["status"] == "success",
            {name: value.get("status") for name, value in fifth["stages"].items()},
        )
        verify = invoke("read_only_verify", main_scenario, 0, mode="verify")
        record_check("verify:valid", verify.get("valid") is True, verify.get("problems", []))
        final_stats = read_json(main_scenario["output"] / "statistics.json")
        final_result = read_json(main_scenario["output"] / "result.json")
        final_ledger = read_json(main_scenario["output"] / "run_ledger.json")
        cleaned_header = cleaned_path.read_text(encoding="utf-8").splitlines()[0].split(",")
        report_text = (main_scenario["output"] / "report.md").read_text(encoding="utf-8")
        record_check(
            "artifacts:all_synthetic_markers",
            final_stats.get("synthetic") is True
            and final_result.get("synthetic") is True
            and final_ledger.get("synthetic") is True
            and "synthetic" in cleaned_header,
            {"cleaned_header": cleaned_header, "ledger_synthetic": final_ledger.get("synthetic")},
        )
        record_check(
            "artifacts:synthetic_numeric_backfill",
            final_stats["overall"]["n"] == 9
            and final_stats["groups"]["treatment"]["mean"] == 16.6
            and "合成示例，不是正式案例或成绩" in report_text
            and "| treatment | 5 | 16.6 |" in report_text,
            {"overall_n": final_stats["overall"]["n"], "treatment_mean": final_stats["groups"]["treatment"]["mean"]},
        )

        invalid = copy_scenario(root / "invalid_empty_contract")
        invalid_plan = read_json(invalid["plan"])
        invalid_plan["contract"]["quality_flag"]["value"] = ""
        atomic_json(invalid["plan"], invalid_plan)
        rejected = invoke("invalid_empty_contract", invalid, 2)
        invalid_result = read_json(invalid["output"] / "result.json")
        rejection_codes = [item.get("code") for item in invalid_result.get("exceptions", [])]
        record_check(
            "invalid:empty_contract_cannot_seal_success",
            invalid_result["status"] == "partial"
            and invalid_result["quality_flag"] is None
            and "EMPTY_CONTRACT_VALUE" in rejection_codes
            and all(item.get("status") == "success" for item in rejected["stages"].values()),
            {"status": invalid_result["status"], "codes": rejection_codes},
        )

        record_check("fixtures:unchanged", before_hashes == fixture_hashes(), "source fixture SHA256 before/after")
        required_outputs = [
            main_scenario["output"] / "report.md",
            main_scenario["output"] / "cleaned.csv",
            main_scenario["output"] / "statistics.json",
            main_scenario["output"] / "run_ledger.json",
            main_scenario["output"] / "result.json",
        ]
        record_check("artifacts:required_files", all(path.is_file() for path in required_outputs), [str(path) for path in required_outputs])
        summary = {
            "synthetic": True,
            "disclaimer": "合成示例，不是正式案例或成绩。",
            "status": "success",
            "checks": checks,
            "calls": calls,
            "outputs": {
                "report": str(main_scenario["output"] / "report.md"),
                "cleaned_csv": str(main_scenario["output"] / "cleaned.csv"),
                "statistics_json": str(main_scenario["output"] / "statistics.json"),
                "run_ledger": str(main_scenario["output"] / "run_ledger.json"),
                "result": str(main_scenario["output"] / "result.json"),
                "first_partial_result": str(main_scenario["output"] / "first_partial_result.json"),
                "invalid_contract_result": str(invalid["output"] / "result.json"),
            },
        }
        atomic_json(root / "demo_summary.json", summary)
        print(canonical({"synthetic": True, "status": "success", "checks": len(checks), "summary": str(root / "demo_summary.json")}), end="")
        return 0
    except Exception as exc:
        summary = {
            "synthetic": True,
            "disclaimer": "合成示例，不是正式案例或成绩。",
            "status": "failed",
            "error": "%s: %s" % (type(exc).__name__, exc),
            "checks": checks,
            "calls": calls,
        }
        atomic_json(root / "demo_summary.json", summary)
        print(canonical(summary), end="", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
