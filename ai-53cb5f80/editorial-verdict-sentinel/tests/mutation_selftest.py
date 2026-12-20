#!/usr/bin/env python3
"""In-memory negative checks for the deterministic lint; writes no artifacts."""

import copy
import importlib.util
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_ROOT / "scripts" / "verdict_audit.py"
SPEC = importlib.util.spec_from_file_location("verdict_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

CASE, SOURCES, CANDIDATES = MODULE.validate_input(
    MODULE.read_json(SKILL_ROOT / "examples" / "normalized_case.json")
)
BASE = MODULE.read_json(SKILL_ROOT / "examples" / "manual_verdicts.json")


def codes_for(mutate):
    data = copy.deepcopy(BASE)
    mutate(data)
    report = MODULE.audit(CASE, SOURCES, CANDIDATES, data, False)
    return {(check["candidate_id"], check["code"]) for check in report["checks"]}


def main():
    checks = [
        (
            "locked",
            ("SYN-002", "E_LOCKED_RANGE"),
            lambda data: data["judgments"][1].update(verdict="应修改"),
        ),
        (
            "quote",
            ("SYN-001", "E_EVIDENCE_QUOTE_MISMATCH"),
            lambda data: data["judgments"][0]["evidence"][0].update(quote="不存在的逐字引文"),
        ),
        (
            "rewrite",
            ("SYN-006", "E_REWRITE_DRAFT"),
            lambda data: data["judgments"][5].update(handling_direction="改为：“这是重要结果。”"),
        ),
        (
            "scope",
            ("SYN-004", "E_SCOPE"),
            lambda data: data["judgments"][3].update(scope_candidate_ids=["SYN-004", "SYN-005"]),
        ),
        (
            "third_verdict",
            ("SYN-005", "E_VERDICT_BINARY"),
            lambda data: data["judgments"][4].update(verdict="uncertain"),
        ),
        (
            "english_verdict",
            ("SYN-005", "E_VERDICT_BINARY"),
            lambda data: data["judgments"][4].update(verdict="keep"),
        ),
        (
            "old_feature_field",
            ("SYN-001", "E_MISSING_FIELD"),
            lambda data: data["judgments"][0].update(
                observed_features=data["judgments"][0].pop("observed_feature")
            ),
        ),
        (
            "coverage",
            ("SYN-011", "E_MISSING_CANDIDATE"),
            lambda data: data["judgments"].pop(),
        ),
        (
            "generic",
            ("SYN-001", "W_GENERIC_REASON"),
            lambda data: data["judgments"][0].update(deletion_loss="这里只是有 AI 味，需要保留。"),
        ),
        (
            "missing_extra_contract_value",
            (None, "E_CONTRACT_VALUE_MISSING"),
            lambda data: None,
        ),
    ]
    for name, expected, mutate in checks:
        if name == "missing_extra_contract_value":
            case = copy.deepcopy(CASE)
            case["contract_values"] = {}
            report = MODULE.audit(case, SOURCES, CANDIDATES, copy.deepcopy(BASE), False)
            codes = {(check["candidate_id"], check["code"]) for check in report["checks"]}
        else:
            codes = codes_for(mutate)
        assert expected in codes, (name, expected, sorted(codes))
        print(f"PASS mutation: {name} {expected[1]}")
    print(f"PASS: {len(checks)} mutation checks; no files written")


if __name__ == "__main__":
    main()
