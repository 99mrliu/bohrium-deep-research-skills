#!/usr/bin/env python3
"""Wholly synthetic regressions for verification, input coverage, and planned skips."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_cli(script: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *arguments], capture_output=True, text=True, check=False)


def prepare(script: Path, fixture_maker: Path, root: Path):
    made = subprocess.run([sys.executable, str(fixture_maker), str(root)], capture_output=True, text=True, check=False)
    assert made.returncode == 0, made.stderr
    input_dir, work, output, decisions = root / "input", root / "work", root / "output", root / "decisions.json"
    assert run_cli(script, "inspect", "--input", str(input_dir), "--work", str(work), "--output", str(output)).returncode == 0
    assert run_cli(script, "validate", "--input", str(input_dir), "--work", str(work), "--decisions", str(decisions)).returncode == 0
    return input_dir, work, output, decisions


def common(input_dir, work, output, decisions):
    return ("--input", str(input_dir), "--work", str(work), "--output", str(output), "--decisions", str(decisions))


def revalidate(script, input_dir, work, decisions):
    return run_cli(script, "validate", "--input", str(input_dir), "--work", str(work), "--decisions", str(decisions))


def test_verify_and_tamper(script: Path, fixture_maker: Path, root: Path) -> None:
    input_dir, work, output, decisions = prepare(script, fixture_maker, root)
    args = common(input_dir, work, output, decisions)
    assert run_cli(script, "execute", *args).returncode == 0
    premature = run_cli(script, "finalize", *args)
    assert premature.returncode != 0
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert any("verify" in error.lower() for error in result["errors"]), result

    verified = run_cli(script, "verify", *args)
    assert verified.returncode == 0, verified.stderr
    report = json.loads((output / "verify_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True and report["checked_operations"] == 3, report
    assert report["input_library_files"] == 4 and report["unaccounted_library_files"] == [], report
    assert set(report["reviewed_only"]) == {"library/admin_notes.txt", "library/draft.txt"}, report

    target = output / "organized/draft-copy.txt"
    target.write_bytes(b"synthetic external edit\n")
    failed = run_cli(script, "verify", *args)
    assert failed.returncode != 0
    report = json.loads((output / "verify_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is False and any("hash mismatch" in problem for problem in report["problems"]), report
    assert run_cli(script, "certify", *args).returncode != 0
    assert run_cli(script, "finalize", *args).returncode != 0


def test_unaccounted_and_planned_skip(script: Path, fixture_maker: Path, root: Path) -> None:
    input_dir, work, output, decisions_path = prepare(script, fixture_maker, root)
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
    decisions["relations"] = []
    write_json(decisions_path, decisions)
    assert revalidate(script, input_dir, work, decisions_path).returncode == 0
    args = common(input_dir, work, output, decisions_path)
    assert run_cli(script, "execute", *args).returncode == 0
    failed = run_cli(script, "verify", *args)
    assert failed.returncode != 0
    report = json.loads((output / "verify_report.json").read_text(encoding="utf-8"))
    assert report["unaccounted_library_files"] == ["library/draft.txt"], report
    assert run_cli(script, "certify", *args).returncode != 0

    decisions["planned_skipped"] = [{
        "source_path": "library/draft.txt",
        "reason": "Synthetic variant intentionally omits this source from output and review.",
        "recovery": "Add an evidence-backed relation or output assignment, then rerun the plan.",
    }]
    write_json(decisions_path, decisions)
    assert revalidate(script, input_dir, work, decisions_path).returncode == 0
    assert run_cli(script, "execute", *args).returncode == 0
    plan = json.loads((output / "ops_plan.json").read_text(encoding="utf-8"))
    assert plan["planned_skipped"][0]["source_path"] == "library/draft.txt", plan
    verified = run_cli(script, "verify", *args)
    assert verified.returncode == 0, verified.stderr
    report = json.loads((output / "verify_report.json").read_text(encoding="utf-8"))
    assert report["ok"] is True and report["unaccounted_library_files"] == [], report
    assert run_cli(script, "certify", *args).returncode == 0
    finalized = run_cli(script, "finalize", *args)
    assert finalized.returncode == 0, finalized.stdout
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["partial"] is True, result
    assert any("planned skip" in item.lower() for item in result["uncertainties"]), result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--fixture-maker", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    tests = [
        ("verify_and_tamper", lambda: test_verify_and_tamper(args.script.resolve(), args.fixture_maker.resolve(), root / "verify")),
        ("unaccounted_and_planned_skip", lambda: test_unaccounted_and_planned_skip(args.script.resolve(), args.fixture_maker.resolve(), root / "coverage")),
    ]
    failures = []
    for name, test in tests:
        try:
            test()
        except Exception as exc:
            failures.append({"test": name, "error": str(exc)})
            print(json.dumps({"test": name, "passed": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(json.dumps({"test": name, "passed": True}, ensure_ascii=False))
    print(json.dumps({"synthetic_verification_regressions": "passed" if not failures else "failed", "failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
