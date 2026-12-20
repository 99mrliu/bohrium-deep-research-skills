#!/usr/bin/env python3
"""Contract assertions for generated examples and isolated scaffold/failure runs."""

import contextlib
import copy
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "verdict_audit.py"
SPEC = importlib.util.spec_from_file_location("verdict_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
CASE_PATH = SKILL_ROOT / "examples" / "normalized_case.json"
CASE = MODULE.read_json(CASE_PATH)
BASE_FIELDS = {"case_id", "result", "evidence", "status", "uncertainties"}
EXTRA_PATH = "result.editorial_note"
TOP_EXTRA_PATH = "delivery_note"


def nested_value(data, dotted_path):
    value = data
    for part in dotted_path.split("."):
        value = value[part]
    return value


def assert_final_contract():
    final = MODULE.read_json(SKILL_ROOT / "examples" / "result.json")
    assert BASE_FIELDS <= set(final), set(final)
    assert set(final) == BASE_FIELDS | {TOP_EXTRA_PATH}, set(final)
    assert "input" not in final and "output_contract" not in final
    assert "candidates" not in final, "final must not copy the complete candidate input"
    assert "judgments" in final["result"]
    assert "verdicts" not in final["result"]
    judgments = final["result"]["judgments"]
    assert len(judgments) == len(CASE["candidates"])
    assert all(item["verdict"] in {"应保留", "应修改"} for item in judgments)
    required = {
        "candidate_id", "observed_feature", "verdict", "contextual_function",
        "evidence", "handling_direction",
    }
    assert all(required <= set(item) for item in judgments)
    assert all("observed_features" not in item for item in judgments)
    assert nested_value(final, EXTRA_PATH) == CASE["contract_values"][EXTRA_PATH]
    assert final[TOP_EXTRA_PATH] == CASE["contract_values"][TOP_EXTRA_PATH]
    for document in final["evidence"]["source_documents"]:
        assert "sections" not in document and "text" not in document
        assert document["locators"]
    normalized = final["evidence"]["normalized_case"]
    assert normalized["candidate_count"] == len(CASE["candidates"])
    assert normalized["sha256"] == hashlib.sha256(CASE_PATH.read_bytes()).hexdigest()
    assert final["status"]["state"] == "success"
    print("PASS final: five base fields, result.judgments, Chinese verdicts")
    print("PASS final: no complete input copy; hashes/locators/candidate count only")
    print(f"PASS final: additional required path preserved: {EXTRA_PATH}")


def assert_scaffold_and_missing_contract():
    with tempfile.TemporaryDirectory(prefix="verdict-contract-") as temporary:
        work = Path(temporary)
        partial_work = work / "judgments.partial.json"
        official = work / "output" / "result.json"
        rc = MODULE.main([
            "scaffold", "--input", str(CASE_PATH), "--output", str(partial_work),
            "--result-output", str(official),
        ])
        assert rc == 0
        partial = MODULE.read_json(official)
        assert BASE_FIELDS <= set(partial)
        assert set(partial) == BASE_FIELDS | {TOP_EXTRA_PATH}
        assert partial["status"]["state"] == "partial"
        assert partial["result"]["judgments"]
        assert all(item["verdict"] is None for item in partial["result"]["judgments"])
        assert "incomplete" in partial["status"]["reason"] or "scaffold only" in partial["status"]["reason"]
        assert partial["uncertainties"]
        assert nested_value(partial, EXTRA_PATH) == CASE["contract_values"][EXTRA_PATH]
        assert partial[TOP_EXTRA_PATH] == CASE["contract_values"][TOP_EXTRA_PATH]
        print("PASS scaffold: --result-output is an honest partial with null verdicts")

        missing_case = copy.deepcopy(CASE)
        missing_case["contract_values"] = {}
        missing_input = work / "normalized_missing_contract.json"
        MODULE.write_json(missing_input, missing_case)
        missing_work = work / "missing.partial.json"
        missing_result = work / "missing.result.json"
        assert MODULE.main([
            "scaffold", "--input", str(missing_input), "--output", str(missing_work),
            "--result-output", str(missing_result),
        ]) == 0
        before = missing_result.read_bytes()
        missing_audit = work / "missing.audit.json"
        rc = MODULE.main([
            "finalize", "--input", str(missing_input),
            "--judgments", str(SKILL_ROOT / "examples" / "manual_verdicts.json"),
            "--audit-output", str(missing_audit), "--output", str(missing_result),
        ])
        assert rc == 1
        assert missing_result.read_bytes() == before, "failed finalize overwrote partial"
        assert MODULE.read_json(missing_result)["status"]["state"] == "partial"
        report = MODULE.read_json(missing_audit)
        assert any(check["code"] == "E_CONTRACT_VALUE_MISSING" for check in report["checks"])
        print("PASS contract failure: missing extra value errors and preserves partial")


def assert_audit_checkpoints_and_strict_regression():
    complete = MODULE.read_json(SKILL_ROOT / "examples" / "manual_verdicts.json")
    with tempfile.TemporaryDirectory(prefix="verdict-checkpoint-") as temporary:
        work = Path(temporary)
        current = MODULE.read_json(SKILL_ROOT / "examples" / "verdicts.partial.json")
        current["judgments"][:4] = copy.deepcopy(complete["judgments"][:4])
        current_path = work / "judgments.checkpoint.json"
        MODULE.write_json(current_path, current)

        # (a) Four completed items plus seven null verdicts are saved verbatim.
        audit_path = work / "checkpoint.audit.json"
        result_path = work / "output" / "result.json"
        rc = MODULE.main([
            "audit", "--input", str(CASE_PATH), "--judgments", str(current_path),
            "--output", str(audit_path), "--allow-partial",
            "--result-output", str(result_path),
        ])
        assert rc == 0
        report = MODULE.read_json(audit_path)
        checkpoint = MODULE.read_json(result_path)
        assert report["summary"]["state"] == "partial"
        assert report["summary"]["binary_complete_percent"] == round(100.0 * 4 / 11, 2)
        assert report["summary"]["error_count"] == 0
        assert checkpoint["status"]["state"] == "partial"
        assert checkpoint["status"]["audit_summary"] == report["summary"]
        assert checkpoint["result"]["judgments"] == current["judgments"]
        assert all(item["verdict"] in {"应保留", "应修改"} for item in checkpoint["result"]["judgments"][:4])
        assert all(item["verdict"] is None for item in checkpoint["result"]["judgments"][4:])
        incomplete = next(
            item for item in checkpoint["uncertainties"]
            if item["uncertainty_id"] == "UNC-CHECKPOINT-INCOMPLETE"
        )
        assert incomplete["candidate_ids"] == [f"SYN-{index:03d}" for index in range(5, 12)]
        assert nested_value(checkpoint, EXTRA_PATH) == CASE["contract_values"][EXTRA_PATH]
        assert checkpoint[TOP_EXTRA_PATH] == CASE["contract_values"][TOP_EXTRA_PATH]
        print("PASS audit checkpoint: 4 complete + 7 null saved as honest partial")

        missing_case = copy.deepcopy(CASE)
        missing_case["contract_values"] = {}
        missing_input = work / "normalized_missing_contract.json"
        MODULE.write_json(missing_input, missing_case)
        missing_audit = work / "checkpoint_missing.audit.json"
        missing_result = work / "output" / "checkpoint_missing.result.json"
        rc = MODULE.main([
            "audit", "--input", str(missing_input), "--judgments", str(current_path),
            "--output", str(missing_audit), "--allow-partial",
            "--result-output", str(missing_result),
        ])
        assert rc == 1
        missing_checkpoint = MODULE.read_json(missing_result)
        assert missing_checkpoint["status"]["state"] == "partial"
        missing_note = next(
            item for item in missing_checkpoint["uncertainties"]
            if item["uncertainty_id"] == "UNC-CONTRACT-VALUES-MISSING"
        )
        assert missing_note["paths"] == [EXTRA_PATH, TOP_EXTRA_PATH]
        print("PASS audit checkpoint: missing extra contract values remain explicit")

        # (b) Audit errors still produce a partial first, then return 1 with codes/IDs.
        broken = copy.deepcopy(current)
        broken["judgments"][0]["deletion_loss"] = ""
        broken_path = work / "judgments.broken.json"
        MODULE.write_json(broken_path, broken)
        broken_audit = work / "broken.audit.json"
        broken_result = work / "output" / "broken.result.json"
        rc = MODULE.main([
            "audit", "--input", str(CASE_PATH), "--judgments", str(broken_path),
            "--output", str(broken_audit), "--allow-partial",
            "--result-output", str(broken_result),
        ])
        assert rc == 1
        report = MODULE.read_json(broken_audit)
        checkpoint = MODULE.read_json(broken_result)
        assert report["summary"]["state"] == "fail"
        assert report["summary"]["error_count"] >= 1
        assert checkpoint["status"]["state"] == "partial"
        assert checkpoint["status"]["state"] != "success"
        assert checkpoint["status"]["audit_summary"] == report["summary"]
        assert checkpoint["result"]["judgments"] == broken["judgments"]
        error_note = next(
            item for item in checkpoint["uncertainties"]
            if item["uncertainty_id"] == "UNC-AUDIT-CHECKPOINT-ERRORS"
        )
        expected_error = {"code": "E_REQUIRED_EMPTY", "candidate_id": "SYN-001"}
        assert expected_error in error_note["errors"]
        assert "SYN-001" in error_note["candidate_ids"]
        print("PASS audit checkpoint: errors write partial, return 1, expose code and candidate ID")

        checkpoint_bytes = broken_result.read_bytes()
        failed_strict_audit = work / "failed_strict.audit.json"
        assert MODULE.main([
            "audit", "--input", str(CASE_PATH), "--judgments", str(broken_path),
            "--output", str(failed_strict_audit),
        ]) == 1
        assert broken_result.read_bytes() == checkpoint_bytes
        assert MODULE.main([
            "finalize", "--input", str(CASE_PATH), "--judgments", str(broken_path),
            "--audit-output", str(failed_strict_audit), "--output", str(broken_result),
        ]) == 1
        assert broken_result.read_bytes() == checkpoint_bytes
        print("PASS failure preservation: failed strict audit/finalize retain last checkpoint")

        # (c) --result-output is a usage error without --allow-partial.
        usage_audit = work / "usage.audit.json"
        usage_result = work / "output" / "usage.result.json"
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = MODULE.main([
                "audit", "--input", str(CASE_PATH), "--judgments", str(current_path),
                "--output", str(usage_audit), "--result-output", str(usage_result),
            ])
        assert rc == 2
        assert "audit --result-output requires --allow-partial" in stderr.getvalue()
        assert not usage_audit.exists() and not usage_result.exists()
        print("PASS audit checkpoint: --result-output without --allow-partial returns usage error 2")

        # (d) Existing strict 11-item report and final result remain unchanged.
        strict_audit = work / "strict.audit.json"
        rc = MODULE.main([
            "audit", "--input", str(CASE_PATH),
            "--judgments", str(SKILL_ROOT / "examples" / "manual_verdicts.json"),
            "--output", str(strict_audit),
        ])
        assert rc == 0
        strict_report = MODULE.read_json(strict_audit)
        assert strict_report["summary"]["candidate_total"] == 11
        assert strict_report["summary"]["error_count"] == 0
        assert strict_report["summary"]["warning_count"] == 0
        assert strict_report == MODULE.read_json(SKILL_ROOT / "examples" / "audit.json")

        final_path = work / "output" / "strict.result.json"
        rc = MODULE.main([
            "finalize", "--input", str(CASE_PATH),
            "--judgments", str(SKILL_ROOT / "examples" / "manual_verdicts.json"),
            "--audit-output", str(strict_audit), "--output", str(final_path),
        ])
        assert rc == 0
        actual = MODULE.read_json(final_path)
        expected = MODULE.read_json(SKILL_ROOT / "examples" / "result.json")
        actual["evidence"]["audit_report"] = expected["evidence"]["audit_report"]
        actual["evidence"]["normalized_case"]["path"] = expected["evidence"]["normalized_case"]["path"]
        actual["result"]["run_metadata"]["python_version"] = expected["result"]["run_metadata"]["python_version"]
        assert actual == expected
        print("PASS strict regression: 11 items, 0 errors/warnings, finalize content unchanged")


def main():
    assert_final_contract()
    assert_scaffold_and_missing_contract()
    assert_audit_checkpoints_and_strict_regression()
    print("PASS: all contract assertions; temporary test files removed")


if __name__ == "__main__":
    main()
