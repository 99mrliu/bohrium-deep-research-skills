#!/usr/bin/env python3
"""End-to-end synthetic integration, failure, regression and determinism checks (offline)."""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ROOT = SKILL.parent
CONTROLLER = SKILL / "scripts" / "controller.py"
OUTPUT = ROOT / "outputs" / "final" / "synthetic-example"
FIXED_TIME = "2026-01-01T00:00:00Z"
EVENT_FILES = [
    "01-local-success.json", "02-cross-success.json", "03-trend-rate-limited.json",
    "04-trend-retry-success.json", "05-cache-hit.json", "06-constraint-success.json",
]
CONTRACT_FILES = ("result.json", "run_report.md", "audit.json", "reproducibility.json")


def utc_now(offset=0):
    base = dt.datetime.fromisoformat(FIXED_TIME.replace("Z", "+00:00"))
    return (base + dt.timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")


def invoke(arguments, expect=0, fixed=False):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("RRC_FIXED_TIME", None)
    if fixed:
        env["RRC_FIXED_TIME"] = FIXED_TIME
    process = subprocess.run([sys.executable, "-B", str(CONTROLLER)] + [str(item) for item in arguments],
                             text=True, capture_output=True, env=env)
    if process.returncode != expect:
        raise AssertionError("controller exit %s (expected %s)\nSTDOUT:\n%s\nSTDERR:\n%s" %
                             (process.returncode, expect, process.stdout, process.stderr))
    return process


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def artifact(work, event):
    result = event["result"]
    if event["status"] == "cache_hit":
        original = event["reused_event_id"]
        assert original == "evt-001-local"
        path = work / result["artifact_path"]
        result["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return
    if result["artifact_path"] is None:
        return
    path = work / result["artifact_path"]
    dump(path, {"synthetic": True, "action_id": event["action_id"],
                "records": event.get("eligible_records", []),
                "screened_out_records": event.get("screened_out_records", [])})
    result["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()


def run_pipeline(base, fixed=False):
    inputs, work, output = base / "input", base / "work", base / "output"
    inputs.mkdir(parents=True)
    for name in ("case.json", "task.md", "catalog.json"):
        shutil.copyfile(HERE / name, inputs / name)
    invoke(["init", "--input-dir", inputs, "--work", work, "--output", output], fixed=fixed)
    early = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert early["status"] == "partial" and early["case_id"] == "synthetic-rrc-001"
    assert set(early["output_contract"]) <= set(early)
    shutil.copyfile(HERE / "plan.json", work / "plan.json")
    invoke(["validate", "--work", work], fixed=fixed)
    observed = {}
    for index, name in enumerate(EVENT_FILES):
        event = json.loads((HERE / "events" / name).read_text(encoding="utf-8"))
        event["occurred_at"] = utc_now(index * 2) if fixed else dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
        artifact(work, event)
        if event["status"] == "cache_hit":
            state = json.loads(invoke(["status", "--work", work], fixed=fixed).stdout)
            ready = {item["action_id"]: item for item in state["next_actions"]}
            assert ready["a-reuse"]["cache_available"]["event_id"] == "evt-001-local"
            assert ready["a-reuse"]["cache_key"] == observed["evt-001-local"]
        dump(work / "incoming-event.json", event)
        response = json.loads(invoke(["record", "--work", work, "--event", work / "incoming-event.json"], fixed=fixed).stdout)
        observed[event["event_id"]] = response["cache_key"]
        if event["status"] == "rate_limited":
            failed = json.loads(invoke(["status", "--work", work], fixed=fixed).stdout)
            assert failed["metrics"]["failures"] == 1
            assert failed["unresolved_failures"][0]["action_id"] == "a-trend"
    assert observed["evt-005-cache-hit"] == observed["evt-001-local"]
    (work / "checkpoint.json").unlink()
    status = json.loads(invoke(["status", "--work", work], fixed=fixed).stdout)
    expected = {"calls": 5, "unique_queries": 4, "cache_hits": 1, "new_eligible": 2, "failures": 1}
    assert status["metrics"] == expected, status["metrics"]
    assert status["all_subquestions_saturated"] is True and not status["unresolved_failures"]
    checkpoint = json.loads((work / "checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["event_count"] == 6 and checkpoint["last_event_id"] == "evt-006-constraint"
    answer = json.loads((HERE / "answer.json").read_text(encoding="utf-8"))
    answer["change_records"][0]["timestamp"] = utc_now(12) if fixed else dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    dump(work / "answer.json", answer)
    invoke(["finalize", "--input-dir", inputs, "--work", work, "--output", output], fixed=fixed)
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    case = json.loads((HERE / "case.json").read_text(encoding="utf-8"))
    assert result["status"] == "success" and result["case_id"] == case["case_id"]
    assert set(case["output_contract"]) <= set(result)
    assert all(key in result and result[key] is not None for key in case["output_contract"])
    assert result["run_metrics"] == expected
    assert result["answer_audit"]["valid"] is True
    assert result["answer_audit"]["counts"]["claims"] == 4
    assert result["answer_audit"]["counts"]["conflicts"] == 1
    assert result["input_fingerprint"]["matches"] is True
    reproducibility = json.loads((output / "reproducibility.json").read_text(encoding="utf-8"))
    bound = {item["path"]: item["sha256"] for item in reproducibility["files"]}
    assert {"materials.json", "plan.json", "answer.json", "events.jsonl"} <= set(bound)
    for item in reproducibility["files"]:
        path = work / item["path"]
        assert path.stat().st_size == item["bytes"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    assert reproducibility["answer_present"] is True
    assert result["reproducibility"]["sha256"] == hashlib.sha256((output / "reproducibility.json").read_bytes()).hexdigest()
    assert "拟" in result["research_output"]["protocol_or_recommendations"][0]["statement"]
    return result


def negative_validation(root):
    base = root / "validation"
    inputs, work, output = base / "input", base / "work", base / "output"
    inputs.mkdir(parents=True)
    for name in ("case.json", "task.md"):
        shutil.copyfile(HERE / name, inputs / name)
    invoke(["init", "--input-dir", inputs, "--work", work, "--output", output], fixed=True)
    bad = json.loads((HERE / "plan.json").read_text(encoding="utf-8"))
    bad["subquestions"][0]["depends_on"] = ["sq-comparison"]
    bad["actions"][1]["depends_on"] = ["missing-action"]
    dump(work / "plan.json", bad)
    report = json.loads(invoke(["validate", "--work", work], expect=2, fixed=True).stdout)
    codes = {item["code"] for item in report["errors"]}
    assert "DAG_CYCLE" in codes and "MISSING_DEPENDENCY" in codes
    assert json.loads((output / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
    return {"exit_code": 2, "codes": sorted(codes), "partial_preserved": True}


def finalize_failure(root, name, mutate, expected_fragment):
    base = root / name
    run_pipeline(base, fixed=True)
    work, inputs, output = base / "work", base / "input", base / "output"
    mutate(work, inputs)
    process = invoke(["finalize", "--input-dir", inputs, "--work", work, "--output", output], expect=2, fixed=True)
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    audit = json.loads((output / "audit.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and audit["valid"] is False
    rendered = json.dumps(audit, ensure_ascii=False) + json.dumps(result["uncertainty"], ensure_ascii=False)
    assert expected_fragment in rendered, rendered
    assert "nonzero_existing_artifacts_preserved" in process.stderr
    return {"exit_code": 2, "status": result["status"], "expected_diagnostic": expected_fragment,
            "partial_and_audit_preserved": True}


def edit_answer(work, function):
    path = work / "answer.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    function(value)
    dump(path, value)


def restrict_constraint_event_sq(work):
    path = work / "events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for event in events:
        if event["event_id"] == "evt-006-constraint":
            event["sq_ids"] = ["sq-comparison"]
    path.write_text("".join(json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                            for event in events), encoding="utf-8")


def negative_failures(root):
    results = {}
    results["invalid_plan"] = negative_validation(root)
    results["dangling_claim"] = finalize_failure(
        root, "dangling-claim",
        lambda work, inputs: edit_answer(work, lambda answer: answer["research_output"]["synthesis"][0]["evidence_refs"][0].update(record_id="R999")),
        "dangling evidence_ref")
    results["missing_conflict_dimension"] = finalize_failure(
        root, "missing-conflict-dimension",
        lambda work, inputs: edit_answer(work, lambda answer: answer["research_output"]["conflicts"][0]["dimensions"].pop("method")),
        "requires comparability/comparison for method")
    results["omitted_excluded_record"] = finalize_failure(
        root, "omitted-excluded-record",
        lambda work, inputs: edit_answer(work, lambda answer: answer["research_output"].update(
            evidence_matrix=[row for row in answer["research_output"]["evidence_matrix"] if row["record_id"] != "R3"])),
        "ledger record not accounted for")
    results["tampered_artifact"] = finalize_failure(
        root, "tampered-artifact",
        lambda work, inputs: (work / "artifacts" / "a-local.json").write_text('{"tampered":true}\n', encoding="utf-8"),
        "artifact_errors")
    results["missing_answer"] = finalize_failure(
        root, "missing-answer",
        lambda work, inputs: (work / "answer.json").unlink(),
        "research_output must be an object")
    results["changed_input"] = finalize_failure(
        root, "changed-input",
        lambda work, inputs: (inputs / "catalog.json").write_text('{"changed":true}\n', encoding="utf-8"),
        "输入 case/task/materials 指纹")
    results["fabricated_gap_basis"] = finalize_failure(
        root, "fabricated-gap-basis",
        lambda work, inputs: edit_answer(work, lambda answer: answer["research_output"]["research_gaps"][0].update(
            basis_refs=[{"kind": "record", "record_id": "R999", "locator": "catalog.json#records/999"}])),
        "dangling basis record")
    results["missing_gap_basis_refs"] = finalize_failure(
        root, "missing-gap-basis-refs",
        lambda work, inputs: edit_answer(work, lambda answer: answer["research_output"]["research_gaps"][0].pop("basis_refs")),
        "requires non-empty basis_refs")
    results["gap_event_wrong_sq"] = finalize_failure(
        root, "gap-event-wrong-sq",
        lambda work, inputs: (restrict_constraint_event_sq(work),
                              edit_answer(work, lambda answer: answer["research_output"]["research_gaps"][1].update(
                                  sq_id="sq-baseline"))),
        "basis event is not mapped to gap sq_id")
    return results


def determinism_check(root):
    a, b = root / "determinism-a", root / "determinism-b"
    run_pipeline(a, fixed=True)
    run_pipeline(b, fixed=True)
    comparisons = {}
    for name in CONTRACT_FILES:
        left, right = (a / "output" / name).read_bytes(), (b / "output" / name).read_bytes()
        assert left == right, "non-deterministic output: " + name
        comparisons[name] = {"byte_identical": True, "sha256": hashlib.sha256(left).hexdigest()}
    ledger_left, ledger_right = (a / "work" / "events.jsonl").read_bytes(), (b / "work" / "events.jsonl").read_bytes()
    assert ledger_left == ledger_right
    comparisons["work/events.jsonl"] = {"byte_identical": True, "sha256": hashlib.sha256(ledger_left).hexdigest()}
    return comparisons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--negative-root", help="temporary negative/determinism parent; always cleaned")
    args = parser.parse_args()
    if OUTPUT.exists():
        assert OUTPUT.name == "synthetic-example" and OUTPUT.parent == ROOT / "outputs" / "final"
        shutil.rmtree(OUTPUT)
    result = run_pipeline(OUTPUT, fixed=False)
    parent = Path(args.negative_root) if args.negative_root else ROOT / "outputs" / "final"
    with tempfile.TemporaryDirectory(prefix="rrc-tests-", dir=str(parent)) as temporary:
        root = Path(temporary)
        negatives = negative_failures(root)
        deterministic = determinism_check(root)
    summary = {"synthetic": True, "network_used": False, "status": result["status"],
               "case_id": result["case_id"],
               "contract_fields_preserved": sorted(result["output_contract"]),
               "flow": ["init:partial", "validate", "record:success", "record:success",
                        "record:rate_limited", "status:backoff", "record:retry_success",
                        "record:cache_hit", "record:success", "status:ledger_replay",
                        "finalize:closure_audit"],
               "metrics": result["run_metrics"], "answer_audit": result["answer_audit"],
               "negative_tests": negatives, "determinism": deterministic,
               "temporary_directory_cleaned": True,
               "note": "仅本合成例实测；无平台基线、正式案例或效率提升声明。"}
    dump(OUTPUT / "verification.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
