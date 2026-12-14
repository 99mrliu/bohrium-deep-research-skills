#!/usr/bin/env python3
"""Run and verify the SYNTHETIC example through real subprocess calls."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def call(command, cwd):
    return subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-root", required=True, help="isolated directory for all intermediate test artifacts")
    parser.add_argument("--sync-expected", action="store_true", help="after passing, refresh examples/expected text outputs")
    args = parser.parse_args()
    skill_dir = Path(__file__).resolve().parent.parent
    examples = skill_dir / "examples"
    main_script = skill_dir / "scripts/cleaning_accountability.py"
    test_root = Path(args.test_root).expanduser().resolve()
    test_root.mkdir(parents=True, exist_ok=True)
    if any(test_root.iterdir()):
        raise SystemExit("test root must be empty: " + str(test_root))
    success_output = test_root / "success"
    failure_output = test_root / "failure"
    work_dir = test_root / "work"
    restored = test_root / "restored.csv"
    common = [sys.executable, str(main_script)]
    success = call(common + [
        "run", "--case", "examples/SYNTHETIC_case.json",
        "--task", "examples/SYNTHETIC_task.md",
        "--config", "examples/SYNTHETIC_config.json",
        "--work-dir", str(work_dir), "--output-dir", str(success_output),
    ], skill_dir)
    if success.returncode != 0:
        print(success.stdout)
        print(success.stderr, file=sys.stderr)
    require(success.returncode == 0, "success branch returned nonzero")
    result = read_json(success_output / "result.json")
    require(result["case_id"] == "SYNTHETIC-CLEANING-001", "case_id changed")
    require(result["status"] == "success", "success result is not success")
    require(not result["unpopulated_contract_fields"], "contract fields left unpopulated")
    stats = read_json(success_output / "statistics.json")
    require((stats["input_rows"], stats["kept_rows"], stats["dropped_rows"]) == (12, 8, 4), "row totals differ")
    require(stats["row_accounting"]["all_rule_identities_hold"], "row identities failed")
    require(stats["row_accounting"]["rule_chain_holds"], "ordered rule chain failed")
    expected_counts = [
        ("normalize_group", 12, 12, 1, 0, 1),
        ("deduplicate_measurement", 12, 10, 2, 2, 0),
        ("drop_missing_value", 10, 8, 2, 2, 0),
        ("clip_declared_range", 8, 8, 2, 0, 2),
    ]
    actual_counts = [tuple(rule[key] for key in ("id", "rows_in", "rows_out", "affected", "dropped", "cells_changed")) for rule in stats["rules"]]
    require(actual_counts == expected_counts, "ordered rule accounting differs: %r" % (actual_counts,))
    with (success_output / "audit/row_fate.csv").open(encoding="utf-8", newline="") as handle:
        fates = list(csv.DictReader(handle))
    require(len(fates) == 12, "row_fate must have one row per input")
    require(sum(row["final_fate"] == "dropped" for row in fates) == 4, "fate drop count differs")
    require([row["row_id"] for row in fates if row["final_fate"] == "dropped"] == ["r00000003", "r00000004", "r00000008", "r00000011"], "wrong row fates")
    with (success_output / "audit/cell_changes.csv").open(encoding="utf-8", newline="") as handle:
        changes = list(csv.DictReader(handle))
    require(len(changes) == 3, "expected three cell changes")
    require([(row["row_id"], row["column"], row["old_value_json"], row["new_value_json"]) for row in changes] == [
        ("r00000001", "group", '" control "', '"control"'),
        ("r00000007", "value", '"999.0"', "100.0"),
        ("r00000009", "value", '"-5.0"', "0.0"),
    ], "typed old/new changes differ")
    verify = call(common + ["verify", "--run-dir", str(success_output)], skill_dir)
    require(verify.returncode == 0, "verify branch failed: " + verify.stderr)
    restore = call(common + [
        "restore", "--run-dir", str(success_output), "--output", str(restored),
    ], skill_dir)
    require(restore.returncode == 0, "restore branch failed: " + restore.stderr)
    require(restored.read_bytes() == (examples / "SYNTHETIC_data.csv").read_bytes(), "restored CSV is not byte-identical")
    failure = call(common + [
        "run", "--case", "examples/SYNTHETIC_case.json",
        "--task", "examples/SYNTHETIC_task.md",
        "--config", "examples/SYNTHETIC_failure_config.json",
        "--work-dir", str(test_root / "failure_work"), "--output-dir", str(failure_output),
    ], skill_dir)
    require(failure.returncode == 65, "unsafe config did not return exit 65")
    failure_result = read_json(failure_output / "result.json")
    require(failure_result["status"] == "failed", "failure result status is not failed")
    require(failure_result["error"]["code"] == "RULE_PROVENANCE_REQUIRED", "wrong refusal code")
    require(failure_result["case_id"] == "SYNTHETIC-CLEANING-001", "failure lost case_id")
    require(set(read_json(examples / "SYNTHETIC_case.json")["output_contract"]).issubset(failure_result), "failure lost contract fields")
    nested_case = test_root / "nested_contract_case.json"
    write_text(nested_case, json.dumps({
        "case_id": "SYNTHETIC-CONTRACT-001",
        "output_contract": {"fields": [
            {"name": "cleaned_data"}, {"name": "statistics"}, {"name": "figures"},
            {"name": "report"}, {"name": "quality_evidence"}, {"name": "exceptions"},
        ]},
    }, ensure_ascii=False, indent=2) + "\n")
    nested_output = test_root / "nested_contract"
    nested = call(common + [
        "run", "--case", str(nested_case), "--task", "examples/SYNTHETIC_task.md",
        "--config", "examples/SYNTHETIC_config.json", "--work-dir", str(test_root / "nested_work"),
        "--output-dir", str(nested_output),
    ], skill_dir)
    require(nested.returncode == 0, "nested fields contract run failed: " + nested.stderr)
    nested_result = read_json(nested_output / "result.json")
    expected_nested_fields = {"cleaned_data", "statistics", "figures", "report", "quality_evidence", "exceptions"}
    require(expected_nested_fields.issubset(nested_result), "nested output_contract fields were not mirrored")
    require(nested_result["status"] == "success", "nested output_contract fields were not populated")
    require(nested_result["output_contract"]["fields"][0]["name"] == "cleaned_data", "original contract was not preserved")
    tampered = test_root / "tampered"
    shutil.copytree(success_output, tampered)
    with (tampered / "cleaned.csv").open("a", encoding="utf-8", newline="") as handle:
        handle.write("TAMPERED,control,9,1,mg,no\n")
    tamper = call(common + ["verify", "--run-dir", str(tampered)], skill_dir)
    require(tamper.returncode == 65, "tampered core output was not rejected")
    summary = {
        "label": "SYNTHETIC / 合成示例",
        "main_script_sha256": digest(main_script),
        "success_exit": success.returncode,
        "verify_exit": verify.returncode,
        "restore_exit": restore.returncode,
        "unsafe_config_exit": failure.returncode,
        "tampered_verify_exit": tamper.returncode,
        "nested_contract_exit": nested.returncode,
        "assertions": [
            "12 input rows = 8 kept + 4 dropped",
            "ordered rows_in/rows_out/affected/dropped/cells_changed match expected values",
            "12 row-fate records and 3 typed cell changes",
            "restored CSV is byte-identical to the synthetic input",
            "core hashes and reverse replay verify",
            "missing rule provenance is refused with exit 65",
            "tampered cleaned.csv is refused with exit 65",
            "nested output_contract.fields objects are preserved and mirrored at top level",
        ],
    }
    write_text(test_root / "test_summary.json", json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    if args.sync_expected:
        expected = examples / "expected"
        for name in ("success", "failure"):
            target = expected / name
            if target.exists():
                shutil.rmtree(target)
            source = success_output if name == "success" else failure_output
            shutil.copytree(source, target)
        shutil.copyfile(restored, expected / "restored.csv")
        shutil.copyfile(test_root / "test_summary.json", expected / "test_summary.json")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


def write_text(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(main())
