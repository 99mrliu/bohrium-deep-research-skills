#!/usr/bin/env python3
"""Wholly synthetic regressions for hashed plans, resume, certificates, and undo."""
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
    input_dir, work, output = root / "input", root / "work", root / "output"
    inspected = run_cli(script, "inspect", "--input", str(input_dir), "--work", str(work), "--output", str(output))
    assert inspected.returncode == 0, inspected.stderr
    decisions = root / "decisions.json"
    validated = run_cli(script, "validate", "--input", str(input_dir), "--work", str(work), "--decisions", str(decisions))
    assert validated.returncode == 0, validated.stderr
    return input_dir, work, output, decisions


def common_args(input_dir, work, output, decisions):
    return ("--input", str(input_dir), "--work", str(work), "--output", str(output), "--decisions", str(decisions))


def test_plan_resume_certify_undo(script: Path, fixture_maker: Path, root: Path) -> None:
    input_dir, work, output, decisions = prepare(script, fixture_maker, root)
    common = common_args(input_dir, work, output, decisions)
    interrupted = run_cli(script, "execute", *common, "--stop-after", "1")
    assert interrupted.returncode == 3, (interrupted.stdout, interrupted.stderr)
    execution = json.loads((work / "execution.json").read_text(encoding="utf-8"))
    assert execution["status"] == "interrupted" and len(execution["operations"]) == 1, execution
    plan = json.loads((output / "ops_plan.json").read_text(encoding="utf-8"))
    assert len(plan["plan_hash"]) == 64 and len(plan["operations"]) == 3, plan
    assert (output / "operations.jsonl").is_file()

    resumed = run_cli(script, "execute", *common)
    assert resumed.returncode == 0, resumed.stderr
    execution = json.loads((work / "execution.json").read_text(encoding="utf-8"))
    assert [op["status"] for op in execution["operations"]] == ["verified_skip", "completed", "completed"], execution

    uncertified = run_cli(script, "finalize", *common)
    assert uncertified.returncode != 0, uncertified.stdout
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and any("certificate" in error.lower() for error in result["errors"]), result

    certified = run_cli(script, "certify", *common)
    assert certified.returncode == 0, certified.stderr
    certificate = json.loads((output / "idempotency_certificate.json").read_text(encoding="utf-8"))
    assert certificate["granted"] is True and certificate["second_run_new_executions"] == 0, certificate
    assert certificate["first_run"] == certificate["second_run"], certificate
    finalized = run_cli(script, "finalize", *common)
    assert finalized.returncode == 0, finalized.stdout
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "complete", result
    assert result["adjudication"]["idempotency_certificate"]["granted"] is True, result

    created = [output / "recovered/published.txt", output / "organized/draft-copy.txt", output / "index.json"]
    assert all(path.is_file() for path in created)
    undone = run_cli(script, "undo", "--work", str(work), "--output", str(output))
    assert undone.returncode == 0, undone.stderr
    undo_log = json.loads((output / "undo_log.json").read_text(encoding="utf-8"))
    assert undo_log["rolled_back"] is True and not undo_log["modified_preserved"], undo_log
    assert all(not path.exists() for path in created)
    assert (output / "result.json").is_file() and (output / "ops_plan.json").is_file()

    rebuilt = run_cli(script, "execute", *common)
    assert rebuilt.returncode == 0, rebuilt.stderr
    assert all(path.is_file() for path in created)
    assert run_cli(script, "certify", *common).returncode == 0
    assert run_cli(script, "finalize", *common).returncode == 0


def test_conflict_rename(script: Path, root: Path) -> None:
    input_dir = root / "input"
    input_dir.mkdir(parents=True)
    write_json(input_dir / "case.json", {"case_id": "synthetic-conflict", "output_contract": {}})
    (input_dir / "task.md").write_text("Wholly synthetic conflict rename test.\n", encoding="utf-8")
    output = root / "output"
    output.mkdir()
    original = b"pre-existing content must survive\n"
    (output / "blocked.txt").write_bytes(original)
    work = root / "work"
    assert run_cli(script, "inspect", "--input", str(input_dir), "--work", str(work), "--output", str(output)).returncode == 0
    decisions = root / "decisions.json"
    write_json(decisions, {
        "output": {}, "evidence": [], "observations": [], "relations": [], "contradictions": [],
        "operations": [{"op": "write_text", "destination": "blocked.txt", "text": "new non-overwriting content\n", "on_conflict": "rename"}],
    })
    common = common_args(input_dir, work, output, decisions)
    assert run_cli(script, "validate", "--input", str(input_dir), "--work", str(work), "--decisions", str(decisions)).returncode == 0
    executed = run_cli(script, "execute", *common)
    assert executed.returncode == 0, executed.stderr
    execution = json.loads((work / "execution.json").read_text(encoding="utf-8"))
    receipt = execution["operations"][0]
    assert receipt["status"] == "conflict_renamed" and receipt["actual_destination"] == "blocked-2.txt", receipt
    assert (output / "blocked.txt").read_bytes() == original
    assert (output / "blocked-2.txt").read_text(encoding="utf-8") == "new non-overwriting content\n"
    assert run_cli(script, "certify", *common).returncode == 0
    assert run_cli(script, "finalize", *common).returncode == 0
    assert run_cli(script, "undo", "--work", str(work), "--output", str(output)).returncode == 0
    assert (output / "blocked.txt").read_bytes() == original and not (output / "blocked-2.txt").exists()


def test_certificate_detects_tampering(script: Path, fixture_maker: Path, root: Path) -> None:
    input_dir, work, output, decisions = prepare(script, fixture_maker, root)
    common = common_args(input_dir, work, output, decisions)
    assert run_cli(script, "execute", *common).returncode == 0
    target = output / "organized/draft-copy.txt"
    original = target.read_bytes()
    target.write_bytes(b"synthetic tampering\n")
    certified = run_cli(script, "certify", *common)
    assert certified.returncode != 0, certified.stdout
    certificate = json.loads((output / "idempotency_certificate.json").read_text(encoding="utf-8"))
    assert certificate["granted"] is False and certificate["first_run"] != certificate["second_run"], certificate
    assert target.read_bytes() == b"synthetic tampering\n"
    assert run_cli(script, "finalize", *common).returncode != 0
    target.write_bytes(original)
    assert run_cli(script, "execute", *common).returncode == 0
    assert run_cli(script, "certify", *common).returncode == 0
    assert run_cli(script, "finalize", *common).returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--fixture-maker", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    script = args.script.resolve()
    fixture_maker = args.fixture_maker.resolve()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    tests = [
        ("plan_resume_certify_undo", lambda: test_plan_resume_certify_undo(script, fixture_maker, root / "resume")),
        ("conflict_rename", lambda: test_conflict_rename(script, root / "conflict")),
        ("certificate_detects_tampering", lambda: test_certificate_detects_tampering(script, fixture_maker, root / "tamper")),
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
    print(json.dumps({"synthetic_transaction_regressions": "passed" if not failures else "failed", "failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
