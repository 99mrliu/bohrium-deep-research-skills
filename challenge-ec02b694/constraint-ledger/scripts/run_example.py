#!/usr/bin/env python3
"""Run the full synthetic example plus deliberate failure and missing-spec tests."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    skill = Path(__file__).resolve().parents[1]
    examples = skill / "examples"
    output = examples / "output"
    ledger = skill / "scripts" / "ledger.py"
    report = {"synthetic": True, "warning": "纯合成运行记录，不是正式案例答案或测评分数。", "runs": []}
    with tempfile.TemporaryDirectory(prefix=".constraint-ledger-example-", dir=examples) as temporary:
        temp = Path(temporary)

        def run(command, expected, output_dir, label):
            proc = subprocess.run([sys.executable, str(ledger)] + command, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            def portable_log(text):
                return text.strip().replace(str(temp), "<TEMP>").replace(str(skill), "<SKILL_DIR>")

            report["runs"].append({"label": label, "exit_code": proc.returncode,
                                   "expected_exit": expected, "stdout": portable_log(proc.stdout),
                                   "stderr": portable_log(proc.stderr)})
            if proc.returncode != expected:
                dump(output / "run_report.json", report)
                raise RuntimeError(label + ": expected " + str(expected) + ", got " + str(proc.returncode))
            result_path = output_dir / "result.json"
            if not result_path.is_file():
                raise RuntimeError(label + ": result.json missing")
            return load(result_path)

        pos_work = temp / "positive-work"
        pos_out = output
        run(["bootstrap", "--input", str(examples / "input"), "--work", str(pos_work), "--output", str(pos_out)],
            0, pos_out, "positive-bootstrap")
        positive = run(["verify", "--input", str(examples / "input"), "--work", str(pos_work),
                        "--output", str(pos_out), "--spec", str(examples / "evidence_spec.json")],
                       0, pos_out, "positive-complete")
        assert positive["status"] == "complete"
        assert positive["case_id"] == "SYNTHETIC-EC02B694-001"
        assert "audit_note" in positive
        assert positive["validation"]["verified_supported_claims"] == 2
        assert positive["validation"]["scientific_validation"] == "not_performed"
        assert (pos_out / "feasibility.svg").is_file()
        assert (pos_out / "evidence_ledger.json").is_file()
        assert any(item["plan_id"] == "S-A" and item["feasible"] for item in positive["candidate_assessment"])
        assert any(item["plan_id"] == "S-B" and not item["feasible"] for item in positive["candidate_assessment"])
        revised = next(item for item in positive["candidate_assessment"] if item["plan_id"] == "revised_plan")
        assert revised["feasible"] and revised["total_cost"] == "170"
        bad_candidates = {item["plan_id"]: item for item in positive["candidate_assessment"]}
        assert any(check["id"] == "S-B.cost.total" and check["status"] == "fail" for check in bad_candidates["S-B"]["checks"])
        assert any(check["id"] == "S-C.budget" and check["status"] == "fail" for check in bad_candidates["S-C"]["checks"])
        assert any(check["id"] == "S-C.deadline" and check["status"] == "fail" for check in bad_candidates["S-C"]["checks"])

        # Keep the shipped three-candidate fixture unchanged; exercise organizer-style version-only identity in isolation.
        version_input = temp / "version-only-input"
        shutil.copytree(examples / "input", version_input)
        version_case = load(version_input / "case.json")
        del version_case["candidate_plans"][0]["candidate_id"]
        version_case["candidate_plans"][0]["version"] = "C1"
        dump(version_input / "case.json", version_case)
        version_spec = load(examples / "evidence_spec.json")
        version_spec["candidate_revisions"][0]["base_candidate_id"] = "C1"
        version_spec["candidate_revisions"][0]["version_from"] = "C1"
        version_spec["revised_plan"]["base_candidate_id"] = "C1"
        version_spec_path = temp / "version-only-evidence-spec.json"
        dump(version_spec_path, version_spec)
        version_work = temp / "version-only-work"
        version_out = temp / "version-only-output"
        run(["bootstrap", "--input", str(version_input), "--work", str(version_work), "--output", str(version_out)],
            0, version_out, "version-only-bootstrap")
        version_only = run(["verify", "--input", str(version_input), "--work", str(version_work),
                            "--output", str(version_out), "--spec", str(version_spec_path)],
                           0, version_out, "version-only-base-reference")
        assert version_only["status"] == "complete"
        version_candidate = next(item for item in version_only["candidate_assessment"] if item["plan_id"] == "C1")
        assert version_candidate["candidate_id"] == "C1"
        assert version_candidate["version"] == "C1" and version_candidate["feasible"]
        assert not any(item["id"] == "revised_plan.base_candidate_id" and item["status"] == "fail"
                       for item in version_only["validation"]["checks"])

        duplicate_input = temp / "duplicate-identity-input"
        shutil.copytree(examples / "input", duplicate_input)
        duplicate_case = load(duplicate_input / "case.json")
        duplicate_case["candidate_plans"][1]["candidate_id"] = "S-A"
        dump(duplicate_input / "case.json", duplicate_case)
        duplicate_work = temp / "duplicate-identity-work"
        duplicate_out = temp / "duplicate-identity-output"
        run(["bootstrap", "--input", str(duplicate_input), "--work", str(duplicate_work), "--output", str(duplicate_out)],
            0, duplicate_out, "duplicate-identity-bootstrap")
        duplicate = run(["verify", "--input", str(duplicate_input), "--work", str(duplicate_work),
                         "--output", str(duplicate_out), "--spec", str(examples / "evidence_spec.json")],
                        4, duplicate_out, "duplicate-identity-rejected")
        assert duplicate["status"] == "partial"
        duplicate_blockers = {item["id"] for item in duplicate["validation"]["blockers"]}
        assert "candidate_plans[0].identity.unique" in duplicate_blockers
        assert "candidate_plans[1].identity.unique" in duplicate_blockers
        assert "revised_plan.base_candidate_id" in duplicate_blockers
        duplicate_assessments = [item for item in duplicate["candidate_assessment"] if item["plan_id"] == "S-A"]
        assert len(duplicate_assessments) == 2 and all(not item["feasible"] for item in duplicate_assessments)
        assert all(any("identity.unique" in error for error in item["errors"]) for item in duplicate_assessments)

        neg_work = temp / "negative-work"
        neg_out = output / "negative"
        run(["bootstrap", "--input", str(examples / "input"), "--work", str(neg_work), "--output", str(neg_out)],
            0, neg_out, "negative-bootstrap")
        spec = load(examples / "evidence_spec.json")
        spec["revised_plan"]["total_cost"] = "171"
        spec["scientific_claims"][0]["evidence"][0]["quote"] = "这句话故意不存在，用于失败定位。"
        neg_spec = temp / "negative-evidence-spec.json"
        dump(neg_spec, spec)
        negative = run(["verify", "--input", str(examples / "input"), "--work", str(neg_work),
                        "--output", str(neg_out), "--spec", str(neg_spec)],
                       4, neg_out, "negative-arithmetic-and-provenance")
        assert negative["status"] == "partial"
        assert negative["case_id"] == positive["case_id"]
        assert "audit_note" in negative
        blocker_ids = {item["id"] for item in negative["validation"]["blockers"]}
        assert "revised_plan.cost.total" in blocker_ids
        assert any(item.startswith("C-SCOPE.evidence[") for item in blocker_ids)
        assert (neg_out / "feasibility.svg").is_file()

        early_work = temp / "early-work"
        early_out = output / "early-partial"
        run(["bootstrap", "--input", str(examples / "input"), "--work", str(early_work), "--output", str(early_out)],
            0, early_out, "early-bootstrap")
        early = run(["verify", "--input", str(examples / "input"), "--work", str(early_work), "--output", str(early_out)],
                    2, early_out, "missing-spec-remains-partial")
        assert early["status"] == "partial"
        assert early["validation"]["failure_category"] == "missing_material"
        assert early["audit_note"]["status"] == "partial"

        report["assertions"] = {
            "positive_complete": True, "negative_rejected": True, "missing_spec_partial": True,
            "version_only_base_reference": True, "duplicate_identity_rejected": True,
            "dynamic_required_fields_preserved": True, "svg_generated": True,
            "exact_revised_total": "170"
        }
        report["artifact_set"] = ["result.json", "revised_plan.json", "plan.md", "validation.json",
                                  "evidence_ledger.json", "sources.json", "feasibility.svg"]
        dump(output / "run_report.json", report)
        invocation = {"synthetic": True, "skill_relative_invocation": "sh examples/invoke.sh",
                      "manual_equivalent": [
                          "python3 scripts/ledger.py bootstrap --input examples/input --work WORK --output examples/output",
                          "cp examples/evidence_spec.json WORK/evidence_spec.json",
                          "python3 scripts/ledger.py verify --input examples/input --work WORK --output examples/output"
                      ],
                      "actual_runner": "scripts/run_example.py", "positive_exit": 0,
                      "version_only_exit": 0, "duplicate_identity_exit": 4,
                      "negative_exit": 4, "missing_spec_exit": 2}
        dump(output / "invocation.json", invocation)
    print("PASS: positive complete; version-only base authorized; duplicate identity rejected; negative arithmetic/provenance rejected; missing-spec early partial preserved")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("EXAMPLE TEST FAILED: " + str(exc), file=sys.stderr)
        sys.exit(1)
