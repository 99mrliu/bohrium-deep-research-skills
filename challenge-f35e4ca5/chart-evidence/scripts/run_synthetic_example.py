#!/usr/bin/env python3
"""Run the entirely synthetic scaffold -> ledger -> finalize -> rejection workflow."""

import argparse
import copy
import subprocess
import sys
from pathlib import Path

from common import JsonInputError, atomic_write_text, load_json, write_json

BUNDLE = Path(__file__).resolve().parents[1]
FIXTURES = BUNDLE / "examples" / "synthetic-case"
SCRIPTS = BUNDLE / "scripts"


def run(command):
    return subprocess.run(command, text=True, capture_output=True, check=False)


def require_success(completed, label):
    if completed.returncode != 0:
        sys.stderr.write("%s failed (exit %d)\n%s%s" % (label, completed.returncode, completed.stdout, completed.stderr))
        raise SystemExit(completed.returncode or 2)
    sys.stdout.write(completed.stdout)
    if completed.stderr:
        sys.stderr.write(completed.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(BUNDLE.parent / "outputs" / "final" / "example-run"))
    args = parser.parse_args()
    output = Path(args.output_dir).resolve()
    work = output / "work"
    negative = output / "negative-control"
    output.mkdir(parents=True, exist_ok=True)
    negative.mkdir(parents=True, exist_ok=True)

    try:
        case_path = FIXTURES / "input" / "case.json"
        case = load_json(case_path)
        valid = load_json(FIXTURES / "valid-result.json")
        registry = load_json(FIXTURES / "source-registry.json")
        observations = load_json(FIXTURES / "observation-ledger.json")
        claims = load_json(FIXTURES / "claim-ledger.json")
        mutation = load_json(FIXTURES / "invalid-mutation.json")
    except JsonInputError as exc:
        print("FIXTURE_ERROR %s" % exc, file=sys.stderr)
        return 2

    if registry.get("sources") != valid.get("sources"):
        print("FIXTURE_ERROR source registry differs from valid result", file=sys.stderr)
        return 2
    if observations.get("observations") != valid.get("observations") or observations.get("uncertainties") != valid.get("uncertainties"):
        print("FIXTURE_ERROR observation ledger differs from valid result", file=sys.stderr)
        return 2
    if claims.get("claims") != valid.get("claims") or claims.get("conflicts") != valid.get("conflicts"):
        print("FIXTURE_ERROR claim ledger differs from valid result", file=sys.stderr)
        return 2

    scaffold = run([
        sys.executable, str(SCRIPTS / "scaffold.py"),
        "--input-dir", str(FIXTURES / "input"),
        "--work-dir", str(work),
        "--output-dir", str(output),
        "--force",
    ])
    require_success(scaffold, "scaffold")
    if load_json(output / "result.json").get("status") != "partial":
        print("SCAFFOLD_GATE_FAILED: early result was not honest partial", file=sys.stderr)
        return 2

    # Simulate the agent's evidence work by installing the standalone valid ledger.
    write_json(work / "result.draft.json", valid)
    finalize = run([
        sys.executable, str(SCRIPTS / "validate_result.py"),
        "--result", str(work / "result.draft.json"),
        "--case", str(case_path),
        "--material-root", str(FIXTURES / "input"),
        "--finalize",
        "--output-dir", str(output),
    ])
    require_success(finalize, "valid finalization")

    if mutation.get("operation") != "remove_element_disposition":
        print("FIXTURE_ERROR unsupported negative-control mutation", file=sys.stderr)
        return 2
    invalid = copy.deepcopy(valid)
    target = mutation["requirement_id"]
    invalid["element_dispositions"] = [item for item in invalid["element_dispositions"] if item.get("requirement_id") != target]
    invalid_path = negative / "invalid-result.json"
    write_json(invalid_path, invalid)
    rejected = run([
        sys.executable, str(SCRIPTS / "validate_result.py"),
        "--result", str(invalid_path),
        "--case", str(case_path),
        "--material-root", str(FIXTURES / "input"),
    ])
    expected = mutation["expected_error_code"]
    report = (
        "NEGATIVE CONTROL: %s\n" % mutation["mutation_id"]
        + "Expected rejection code: %s\n" % expected
        + "Actual exit code: %d\n" % rejected.returncode
        + rejected.stdout
        + rejected.stderr
    )
    atomic_write_text(negative / "validation.txt", report)
    if rejected.returncode == 0 or expected not in rejected.stdout:
        print("NEGATIVE_CONTROL_FAILED\n%s" % report, file=sys.stderr)
        return 2
    print("NEGATIVE_CONTROL_REJECTED %s" % expected)

    # Explicit read-back of all primary deliverables.
    finalized = load_json(output / "result.json")
    audit_text = (output / "audit.md").read_text(encoding="utf-8")
    negative_text = (negative / "validation.txt").read_text(encoding="utf-8")
    if finalized != valid or "Scientific correctness: **not proved by this gate**" not in audit_text or expected not in negative_text:
        print("EXAMPLE_READBACK_FAILED", file=sys.stderr)
        return 2
    summary = (
        "SYNTHETIC EXAMPLE ONLY — no benchmark or real-paper claim.\n"
        "Scaffold early status: partial (PASS)\n"
        "Valid ledger finalization: PASS\n"
        "Source file/hash verification: PASS\n"
        "Negative-control rejection: PASS (%s)\n" % expected
        + "Read-back result.json, audit.md, and negative-control validation.txt: PASS\n"
        "Final status: %s; observations: %d; claims: %d; explicit gaps: %d\n" % (
            finalized["status"], len(finalized["observations"]), len(finalized["claims"]), len(finalized["gaps"]))
    )
    atomic_write_text(output / "run-summary.txt", summary)
    print("READBACK PASS")
    print("EXAMPLE_OUTPUT %s" % output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
