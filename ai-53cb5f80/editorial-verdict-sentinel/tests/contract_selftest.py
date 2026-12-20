#!/usr/bin/env python3
"""Contract assertions for generated examples and isolated scaffold/failure runs."""

import copy
import hashlib
import importlib.util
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


def main():
    assert_final_contract()
    assert_scaffold_and_missing_contract()
    print("PASS: all contract assertions; temporary test files removed")


if __name__ == "__main__":
    main()
