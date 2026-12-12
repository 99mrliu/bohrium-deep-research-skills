#!/usr/bin/env python3
"""Self-contained synthetic integration test; no network and no real-world claims."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ROOT = SKILL.parent
CONTROLLER = SKILL / "scripts" / "controller.py"
OUTPUT = ROOT / "outputs" / "final" / "synthetic-example"
EVENT_FILES = [
    "01-local-success.json", "02-cross-success.json", "03-trend-rate-limited.json",
    "04-trend-retry-success.json", "05-cache-hit.json", "06-constraint-success.json",
]


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def invoke(arguments, expect=0):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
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
                "records": event.get("eligible_records", [])})
    result["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()


def negative_test(examples, negative_root, output):
    negative_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rrc-negative-", dir=str(negative_root)) as temporary:
        base = Path(temporary)
        inputs, work, partial = base / "input", base / "work", base / "output"
        inputs.mkdir()
        for name in ("case.json", "task.md"):
            shutil.copyfile(examples / name, inputs / name)
        invoke(["init", "--input-dir", inputs, "--work", work, "--output", partial])
        bad = json.loads((examples / "plan.json").read_text(encoding="utf-8"))
        bad["subquestions"][0]["depends_on"] = ["sq-comparison"]
        bad["actions"][1]["depends_on"] = ["missing-action"]
        dump(work / "plan.json", bad)
        process = invoke(["validate", "--work", work], expect=2)
        report = json.loads(process.stdout)
        codes = {item["code"] for item in report["errors"]}
        assert "DAG_CYCLE" in codes and "MISSING_DEPENDENCY" in codes, report
        assert (work / "validation.json").is_file()
        assert json.loads((partial / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
        dump(output / "negative-validation.json", report)
        return sorted(codes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--negative-root", help="temporary negative-test parent; always cleaned")
    args = parser.parse_args()
    if OUTPUT.exists():
        # Fixed, verified synthetic output only; never delete a caller-provided path.
        assert OUTPUT.name == "synthetic-example" and OUTPUT.parent == ROOT / "outputs" / "final"
        shutil.rmtree(OUTPUT)
    work = OUTPUT / "work"
    inputs = OUTPUT / "input"
    inputs.mkdir(parents=True)
    for name in ("case.json", "task.md", "catalog.json"):
        shutil.copyfile(HERE / name, inputs / name)
    invoke(["init", "--input-dir", inputs, "--work", work, "--output", OUTPUT])
    early = json.loads((OUTPUT / "result.json").read_text(encoding="utf-8"))
    assert early["status"] == "partial" and early["case_id"] == "synthetic-rrc-001"
    assert set(early["output_contract"]) <= set(early)
    shutil.copyfile(HERE / "plan.json", work / "plan.json")
    invoke(["validate", "--work", work])

    observed = {}
    for name in EVENT_FILES:
        event = json.loads((HERE / "events" / name).read_text(encoding="utf-8"))
        event["occurred_at"] = utc_now()
        artifact(work, event)
        if event["status"] == "cache_hit":
            state = json.loads(invoke(["status", "--work", work]).stdout)
            ready = {item["action_id"]: item for item in state["next_actions"]}
            assert ready["a-reuse"]["cache_available"]["event_id"] == "evt-001-local"
            assert ready["a-reuse"]["cache_key"] == observed["evt-001-local"]
        dump(work / "incoming-event.json", event)
        response = json.loads(invoke(["record", "--work", work, "--event", work / "incoming-event.json"]).stdout)
        observed[event["event_id"]] = response["cache_key"]
        if event["status"] == "rate_limited":
            failed = json.loads(invoke(["status", "--work", work]).stdout)
            assert failed["metrics"]["failures"] == 1
            assert failed["unresolved_failures"][0]["action_id"] == "a-trend"
            time.sleep(0.02)
    assert observed["evt-005-cache-hit"] == observed["evt-001-local"]

    # Prove recovery derives state from the ledger rather than a stale checkpoint.
    (work / "checkpoint.json").unlink()
    final_status = json.loads(invoke(["status", "--work", work]).stdout)
    expected = {"calls": 5, "unique_queries": 4, "cache_hits": 1, "new_eligible": 2, "failures": 1}
    assert final_status["metrics"] == expected, final_status["metrics"]
    assert final_status["all_subquestions_saturated"] is True
    assert not final_status["unresolved_failures"]
    checkpoint = json.loads((work / "checkpoint.json").read_text(encoding="utf-8"))
    assert checkpoint["event_count"] == 6 and checkpoint["last_event_id"] == "evt-006-constraint"

    answer = json.loads((HERE / "answer.json").read_text(encoding="utf-8"))
    answer["change_records"][0]["timestamp"] = utc_now()
    dump(work / "answer.json", answer)
    invoke(["finalize", "--input-dir", inputs, "--work", work, "--output", OUTPUT])
    result = json.loads((OUTPUT / "result.json").read_text(encoding="utf-8"))
    case = json.loads((HERE / "case.json").read_text(encoding="utf-8"))
    assert result["status"] == "success" and result["case_id"] == case["case_id"]
    assert set(case["output_contract"]) <= set(result)
    assert all(key in result and result[key] is not None for key in case["output_contract"])
    assert result["run_metrics"] == expected
    assert "拟" in result["research_output"]["protocol_or_recommendations"][0]["statement"]
    assert (OUTPUT / "run_report.md").is_file()

    negative_codes = negative_test(HERE, Path(args.negative_root) if args.negative_root else ROOT / "outputs" / "final", OUTPUT)
    summary = {"synthetic": True, "network_used": False, "status": result["status"],
               "case_id": result["case_id"], "contract_fields_preserved": sorted(case["output_contract"]),
               "flow": ["init", "validate", "record:success", "record:success", "record:rate_limited",
                        "status:backoff", "record:retry_success", "record:cache_hit", "record:success",
                        "status:ledger_replay", "finalize"],
               "metrics": expected, "negative_test": {"exit_code": 2, "codes": negative_codes,
               "temporary_directory_cleaned": True},
               "note": "仅本合成例实测，无平台基线或效率提升声明。"}
    dump(OUTPUT / "verification.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
