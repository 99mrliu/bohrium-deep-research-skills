#!/usr/bin/env python3
"""Run the bundled synthetic example and a numeric-evidence rejection test."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from nano_lib import load_json, normalize_contract, paragraphs_for_page, verify_quote, write_json


def run(command: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    completed = subprocess.run(command, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    return completed.returncode, completed.stdout


def main() -> int:
    skill_root = Path(__file__).resolve().parents[1]
    example = skill_root / "examples" / "synthetic"
    generated = example / "generated"
    if generated.exists():
        resolved = generated.resolve()
        if resolved.parent != example.resolve() or resolved.name != "generated":
            raise RuntimeError("Refusing to clean an unexpected generated path")
        shutil.rmtree(resolved)
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    python = sys.executable
    commands: list[dict[str, object]] = []

    def portable(text: str) -> str:
        return text.replace(str(skill_root), "<SKILL_ROOT>").replace(python, "python3")

    def execute(label: str, command: list[str]) -> tuple[int, str]:
        code, output = run(command, skill_root, env)
        commands.append({
            "label": label,
            "command": [portable(part) for part in command],
            "exit_code": code,
            "output": portable(output.strip()),
        })
        return code, output

    prepare_main = [
        python, "-B", str(skill_root / "scripts" / "prepare_case.py"),
        "--input", str(example / "input"), "--work", str(generated / "work"),
        "--output", str(generated / "output"),
    ]
    main_prepare_code, _ = execute("prepare synthetic text case", prepare_main)
    (generated / "work").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(example / "assertions.json", generated / "work" / "assertions.json")
    main_audit_code, _ = execute("audit 22 synthetic assertions", [
        python, "-B", str(skill_root / "scripts" / "audit_assertions.py"),
        "--work", str(generated / "work"), "--output", str(generated / "output"),
    ])

    rejection_prepare_code, _ = execute("prepare rejection case", [
        python, "-B", str(skill_root / "scripts" / "prepare_case.py"),
        "--input", str(example / "input"), "--work", str(generated / "rejection" / "work"),
        "--output", str(generated / "rejection" / "output"),
    ])
    (generated / "rejection" / "work").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(example / "rejection-assertions.json", generated / "rejection" / "work" / "assertions.json")
    rejection_audit_code, _ = execute("reject altered numeric assertion", [
        python, "-B", str(skill_root / "scripts" / "audit_assertions.py"),
        "--work", str(generated / "rejection" / "work"), "--output", str(generated / "rejection" / "output"),
    ])

    checks: dict[str, bool] = {}
    details: dict[str, object] = {}
    try:
        result = load_json(generated / "output" / "result.json")
        assertions = result.get("assertions", [])
        ids = [item.get("assertion_id") for item in assertions]
        checks.update({
            "main_prepare_exit_0": main_prepare_code == 0,
            "main_audit_exit_0": main_audit_code == 0,
            "main_status_success": result.get("status") == "success",
            "case_id_preserved": result.get("case_id") == "synthetic-nano-audit-001",
            "at_least_20_distinct_assertions": len(assertions) >= 20 and len(ids) == len(set(ids)),
            "exactly_22_synthetic_assertions": len(assertions) == 22 and result.get("audit_summary", {}).get("synthetic_example") is True,
            "dynamic_notes_preserved": "SYNTHETIC executable example" in result.get("notes", ""),
            "all_evidence_spans_verified": all(evidence.get("verification", {}).get("verified") for item in assertions for evidence in item.get("evidence", [])),
            "no_main_structural_errors": not result.get("errors"),
            "contract_valid": result.get("contract_validation", {}).get("valid") is True,
            "semantic_proof_not_claimed": result.get("audit_summary", {}).get("semantic_verification") == "not_performed",
        })
        details["main_assertion_count"] = len(assertions)
        details["main_warning_count"] = len(result.get("warnings", []))
    except Exception as exc:
        checks["main_result_readable"] = False
        details["main_read_error"] = f"{type(exc).__name__}: {exc}"

    try:
        rejected = load_json(generated / "rejection" / "output" / "result.json")
        rejected_assertion = rejected["assertions"][0]
        codes = {error.get("code") for error in rejected_assertion["audit"]["errors"]}
        checks.update({
            "rejection_prepare_exit_0": rejection_prepare_code == 0,
            "rejection_audit_exit_2": rejection_audit_code == 2,
            "rejection_status_error": rejected.get("status") == "error",
            "rejection_quote_is_real_but_claim_is_not": rejected_assertion["evidence"][0]["verification"].get("verified") is True,
            "rejection_numeric_mismatch_detected": "numeric_retention_failed" in codes,
            "rejection_required_term_detected": "required_term_missing" in codes,
        })
        details["rejection_error_codes"] = sorted(codes)
    except Exception as exc:
        checks["rejection_result_readable"] = False
        details["rejection_read_error"] = f"{type(exc).__name__}: {exc}"

    list_schema, list_template = normalize_contract(["case_id", "answer", {"name": "items", "type": "array"}])
    dict_schema, dict_template = normalize_contract({"case_id": "string", "answer": {"type": "array"}, "flag": {"default": False}})
    schema_schema, schema_template = normalize_contract({"type": "object", "properties": {"case_id": {"type": "string"}, "custom": {"type": "string", "default": "x"}}})
    checks.update({
        "list_contract_fields_preserved": set(list_template) == {"case_id", "answer", "items"} and list_template["items"] == [],
        "dict_contract_fields_preserved": set(dict_template) == {"case_id", "answer", "flag"} and dict_template["flag"] is False,
        "json_schema_default_preserved": schema_template == {"case_id": None, "custom": "x"},
    })
    paragraph = paragraphs_for_page("src-test", 1, "A line with   spaced text.\n\nNext paragraph.")[0]
    exact, _ = verify_quote({"quote": "line with spaced text", "match_mode": "exact"}, paragraph)
    normalized, _ = verify_quote({"quote": "line with spaced text", "match_mode": "whitespace_normalized"}, paragraph)
    checks.update({
        "exact_mode_does_not_silent_normalize": exact.get("verified") is False,
        "explicit_whitespace_mode_verifies": normalized.get("verified") is True,
    })

    report = {
        "synthetic": True,
        "description": "Actual local execution report for fictional fixtures; not official evaluation and not a benchmark.",
        "commands": commands,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "details": details,
        "benchmark_score": None,
    }
    write_json(generated / "test-report.json", report)
    print(json.dumps({"all_checks_passed": report["all_checks_passed"], "checks": len(checks), "report": str(generated / "test-report.json")}, ensure_ascii=False))
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
