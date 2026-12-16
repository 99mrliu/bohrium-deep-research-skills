#!/usr/bin/env python3
"""Expected-failure test: a changed numeric token must not borrow evidence from elsewhere."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from synthetic_example import create_case, make_spec


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Caller-owned test directory outside the Skill bundle")
    args = parser.parse_args()
    root = Path(args.output).resolve()
    input_dir, _ = create_case(root)
    work = root / "work"
    output = root / "output"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    spec = make_spec()
    original = spec["slides"][0]["assertions"][0]["text"]
    spec["slides"][0]["assertions"][0]["text"] = original.replace("42", "43")
    # A valid 43 token exists nowhere in this claim's own quote. This must fail even
    # though other pages/files remain indexed and all other assertions stay valid.
    (work / "deck_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cli = Path(__file__).resolve().parent / "provenance.py"
    prepare = [sys.executable, str(cli), "prepare", "--input", str(input_dir), "--work", str(work), "--output", str(output)]
    finish = [sys.executable, str(cli), "finish", "--work", str(work), "--output", str(output)]
    subprocess.run(prepare, check=True)
    completed = subprocess.run(finish, capture_output=True, text=True, check=False)
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    graph = json.loads((output / "claim_evidence_graph.json").read_text(encoding="utf-8"))
    codes = [issue["code"] for issue in graph["validation"]["issues"]]
    checks = {
        "finish_exit_is_2": completed.returncode == 2,
        "result_status_failed": result["status"] == "failed",
        "own_quote_numeric_error_present": "NUMERIC_NOT_IN_OWN_QUOTE" in codes,
        "pptx_construction_blocked": not (output / "presentation.pptx").exists(),
        "changed_token_really_present": "43" in spec["slides"][0]["assertions"][0]["text"],
        "own_quote_still_42": "42" in spec["slides"][0]["assertions"][0]["evidence"][0]["quote"],
    }
    report = {"synthetic": True, "test": "numeric token absent from own supporting quote", "checks": checks, "finish_stderr": completed.stderr, "result_path": str(output / "result.json")}
    (root / "failure_test_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
