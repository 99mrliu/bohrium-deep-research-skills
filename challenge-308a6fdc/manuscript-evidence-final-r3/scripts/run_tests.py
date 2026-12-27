#!/usr/bin/env python3
"""End-to-end, failure, regression and determinism tests for the synthetic example."""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def edit_json(path: Path, operation: Callable[[Any], None]) -> None:
    value = load(path)
    operation(value)
    save(path, value)


def replace(path: Path, old: str, new: str, count: int = -1) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"fixture text not found in {path}: {old!r}")
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def run_case(root: Path, script: Path) -> tuple[subprocess.CompletedProcess[str], dict[str, Any], dict[str, Any]]:
    command = [
        sys.executable, "-B", str(script),
        "--case", "case.json", "--claims", "claims.json", "--manuscript", "manuscript.md",
        "--structure", "structure.json", "--fields", "result_fields.json",
        "--materials-root", ".", "--out-dir", "out",
        "--artifact-field", "manuscript_path", "--artifact-field", "evidence_ledger_path",
        "--artifact-field", "structure_contract_path", "--strict",
    ]
    completed = subprocess.run(command, cwd=root, text=True, capture_output=True, check=False)
    audit = load(root / "out/audit.json") if (root / "out/audit.json").is_file() else {}
    result = load(root / "out/result.json") if (root / "out/result.json").is_file() else {}
    return completed, audit, result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", help="optional JSON report path")
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parents[1]
    source = bundle / "examples"
    script = bundle / "scripts/audit_evidence.py"
    tests: list[dict[str, Any]] = []

    def record(name: str, condition: bool, evidence: dict[str, Any]) -> None:
        tests.append({"name": name, "passed": bool(condition), "evidence": evidence})

    with tempfile.TemporaryDirectory(prefix="evidence-ledger-tests-") as temporary:
        temp = Path(temporary)

        def fixture(name: str) -> Path:
            target = temp / name
            target.mkdir()
            for filename in ("case.json", "claims.json", "manuscript.md", "structure.json", "result_fields.json"):
                shutil.copy2(source / filename, target / filename)
            edit_json(target / "result_fields.json", lambda value: value.update({
                "manuscript_path": "manuscript.md", "evidence_ledger_path": "claims.json",
                "structure_contract_path": "structure.json", "audit_markdown_path": "out/audit.md",
                "audit_json_path": "out/audit.json",
            }))
            shutil.copytree(source / "materials", target / "materials")
            return target

        # Full success path, including a real editable manuscript and all contract keys.
        root = fixture("success")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("synthetic_end_to_end", completed.returncode == 0 and audit["summary"]["claims_passed"] == 6
               and audit["summary"]["required_sections"] == 7 and result["status"] == "complete"
               and not result["partial"] and len(result["change_records"]) == 2
               and any(item.get("id") == "U-SAMPLE-SIZE" for item in result["uncertainty"]),
               {"exit": completed.returncode, "summary": audit["summary"], "codes": codes, "status": result["status"]})

        # Regression: direct values must be found in the audited claim, not borrowed from Abstract.
        root = fixture("claim_local_numeric")
        replace(root / "manuscript.md", "[C-METHOD] The synthetic log records Group A before=16.0 mg/L and after=18.0 mg/L.",
                "[C-METHOD] The synthetic log records Group A before=16.0 mg/L and a post-period value.")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("regression_claim_local_numeric", completed.returncode == 2 and "MANUSCRIPT_NUMERIC_NOT_FOUND" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        root = fixture("derived_mismatch")
        edit_json(root / "claims.json", lambda value: value["claims"][3]["derivation"].update(expression="(after - before) / before * 1000"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_derived_mismatch", completed.returncode == 2 and "DERIVED_MISMATCH" in codes and result["_audit"]["status"] == "fail",
               {"exit": completed.returncode, "codes": codes})

        root = fixture("unsafe_expression")
        edit_json(root / "claims.json", lambda value: value["claims"][3]["derivation"].update(expression="__import__('os').system('true')"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_unsafe_expression", completed.returncode == 2 and "UNSAFE_EXPRESSION" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("causal_overstatement")
        replace(root / "manuscript.md", "Higher temperature was associated with higher response in this synthetic observational log; this wording does not assert causation.",
                "Higher temperature causes a higher response in this synthetic observational log.")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_causal_overstatement", completed.returncode == 2 and "CAUSAL_OVERSTATEMENT" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        root = fixture("missing_section")
        replace(root / "manuscript.md", "## Methods", "## Approach")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_missing_section", completed.returncode == 2 and "SECTION_HEADING_COUNT" in codes and "MANUSCRIPT_SECTION_MISSING" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("citation_not_in_claim")
        replace(root / "manuscript.md", "together [R1].", "together.")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_citation_claim_mismatch", completed.returncode == 2 and "CITATION_NOT_IN_CLAIM" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("unregistered_citation")
        replace(root / "manuscript.md", "[C-DIRECT] Group A after was 18.0 mg/L in the synthetic log.",
                "[C-DIRECT] Group A after was 18.0 mg/L in the synthetic log [R2].")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_unregistered_citation", completed.returncode == 2 and "CITATION_UNREGISTERED" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("change_record")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(claim_ids=["C-NOPE"]))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_change_record_claim", completed.returncode == 2 and "CHANGE_RECORD_CLAIMS" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("missing_contract_field")
        edit_json(root / "result_fields.json", lambda value: value.pop("audit_json_path"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_missing_contract_field", completed.returncode == 2 and result["audit_json_path"] == "PENDING"
               and "RESULT_FIELD_MISSING" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes, "pending": result["audit_json_path"]})

        root = fixture("missing_alignment")
        edit_json(root / "claims.json", lambda value: value["claims"][2].pop("alignment"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_missing_alignment", completed.returncode == 2 and "ALIGNMENT_MISSING" in codes,
                {"exit": completed.returncode, "codes": codes})

        root = fixture("alignment_type_conflict")
        edit_json(root / "claims.json", lambda value: value["claims"][2]["alignment"].update(inference="design_based_limitation"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_alignment_type_conflict", completed.returncode == 2 and "ALIGNMENT_TYPE_CONFLICT" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        root = fixture("section_mismatch")
        replace(root / "manuscript.md", "[C-DIRECT] Group A after was 18.0 mg/L in the synthetic log.",
                "Group A after was 18.0 mg/L in the synthetic log.")
        replace(root / "manuscript.md", "## Data availability\n", "## Data availability\n\n[C-DIRECT] Audit-placement sentinel outside Results.\n")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_claim_section_mismatch", completed.returncode == 2 and "MANUSCRIPT_SECTION_MISMATCH" in codes,
               {"exit": completed.returncode, "codes": codes})

        root = fixture("unresolved_citation")
        edit_json(root / "structure.json", lambda value: value["citations"]["R1"].update(verification="unresolved"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_unresolved_citation", completed.returncode == 2 and "CITATION_UNRESOLVED" in codes and result["partial"]
                and any(item.get("type") == "citation_unresolved" for item in result["uncertainty"]),
                {"exit": completed.returncode, "codes": codes})

        # Reference keys alone are insufficient: the entry must carry the registered metadata.
        root = fixture("citation_metadata_mismatch")
        replace(root / "manuscript.md", "Observational temperature-response measurements: a fabricated methods example.",
                "An unrelated fabricated title.")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_citation_metadata_mismatch", completed.returncode == 2 and "REFERENCE_METADATA_MISMATCH" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        # Coverage must count claim markers actually present in each section, not locator declarations.
        root = fixture("section_actual_coverage")
        edit_json(root / "structure.json", lambda value: next(item for item in value["required_sections"] if item["heading"] == "Results").update(min_claims=3))
        replace(root / "manuscript.md", "[C-INTERP] Higher temperature was associated with higher response in this synthetic observational log; this wording does not assert causation.\n\n", "")
        replace(root / "manuscript.md", "## Data availability\n", "## Data availability\n\n[C-INTERP] Misplaced claim marker.\n")
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_section_actual_coverage", completed.returncode == 2 and "SECTION_CLAIM_COVERAGE" in codes
               and "MANUSCRIPT_SECTION_MISMATCH" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        # A change record must describe a real change, not identical before/after text.
        root = fixture("change_record_noop")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(after=value["change_records"][0]["before"]))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_change_record_noop", completed.returncode == 2 and "CHANGE_RECORD_NOOP" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        # Related claims must belong to the recorded manuscript location.
        root = fixture("change_record_location_mismatch")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(claim_ids=["C-METHOD"]))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_change_record_location_mismatch", completed.returncode == 2 and "CHANGE_RECORD_LOCATION" in codes and result["partial"],
               {"exit": completed.returncode, "codes": codes})

        root = fixture("change_record_type")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(change_type="minor_edit"))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit["issues"]]
        record("failure_change_record_type", completed.returncode == 2 and "CHANGE_RECORD_TYPE" in codes and result["partial"],
                {"exit": completed.returncode, "codes": codes})

        # The recorded final wording must actually occur in the declared manuscript section.
        root = fixture("change_record_after_missing")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(
            after="This revised sentence is absent from the manuscript."))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit.get("issues", [])]
        record("failure_change_record_after_missing", completed.returncode == 2 and "CHANGE_RECORD_AFTER_NOT_FOUND" in codes
               and result.get("partial") is True,
               {"exit": completed.returncode, "codes": codes})

        # Malformed claim references must become audit errors, not an uncaught TypeError.
        root = fixture("change_record_unhashable_claim")
        edit_json(root / "result_fields.json", lambda value: value["change_records"][0].update(claim_ids=[{"id": "C-INTERP"}]))
        completed, audit, result = run_case(root, script)
        codes = [item["code"] for item in audit.get("issues", [])]
        record("failure_change_record_unhashable_claim", completed.returncode == 2 and "CHANGE_RECORD_CLAIMS" in codes
               and result.get("partial") is True and not completed.stderr.strip(),
               {"exit": completed.returncode, "codes": codes, "stderr": completed.stderr.strip()})

        # Determinism: identical inputs and paths must yield byte-identical audit artifacts.
        root = fixture("determinism")
        completed, _, _ = run_case(root, script)
        names = ("audit.json", "audit.md", "result.json")
        first = {name: (root / "out" / name).read_bytes() for name in names}
        completed_again, _, _ = run_case(root, script)
        second = {name: (root / "out" / name).read_bytes() for name in names}
        record("determinism_byte_identical", completed.returncode == completed_again.returncode == 0 and first == second,
               {"artifacts": list(names), "first_sha256": __import__("hashlib").sha256(b"".join(first.values())).hexdigest(),
                "second_sha256": __import__("hashlib").sha256(b"".join(second.values())).hexdigest()})

    passed = sum(item["passed"] for item in tests)
    report = {"suite": "synthetic-evidence-ledger-regression", "passed": passed, "total": len(tests), "status": "pass" if passed == len(tests) else "fail", "tests": tests}
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
