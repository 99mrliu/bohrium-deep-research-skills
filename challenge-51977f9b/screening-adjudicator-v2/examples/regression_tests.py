#!/usr/bin/env python3
"""合成负例：最终校验必须拒绝来源与重算结果不一致的 complete。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("positive_dir", help="已成功完成的合成 positive 输出目录")
    parser.add_argument("output_dir", help="负例副本与检查报告的写入目录")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    finalizer = here.parent / "scripts" / "finalize_result.py"
    positive = Path(args.positive_dir).resolve()
    root = Path(args.output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    checks = []

    def prepare(name):
        target = root / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(positive, target)
        return target

    def run_case(name, expected_error, extra=()):
        target = root / name
        command = [sys.executable, str(finalizer), "--case", str(here / "case.json"),
                   "--output-dir", str(target), *map(str, extra)]
        completed = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
        (target / "regression.stdout.log").write_text(completed.stdout, encoding="utf-8")
        (target / "regression.stderr.log").write_text(completed.stderr, encoding="utf-8")
        result = read_json(target / "result.json")
        errors = result.get("validation_errors", [])
        synthesis_path = target / "synthesis.md"
        synthesis = synthesis_path.read_text(encoding="utf-8") if synthesis_path.is_file() else ""
        partial_report = "运行状态：**partial**" in synthesis
        passed = (completed.returncode != 0 and result.get("status") == "partial"
                  and any(expected_error in str(error) for error in errors) and partial_report)
        checks.append({
            "case": name,
            "expected": f"nonzero, partial, error containing {expected_error}",
            "actual_exit_code": completed.returncode,
            "actual_status": result.get("status"),
            "synthesis_marked_partial": partial_report,
            "validation_errors": errors,
            "status": "passed" if passed else "failed",
        })

    target = prepare("missing_sources")
    write_json(target / "missing-sources.values.json", {"sources": []})
    run_case(target.name, "sources", ("--values", target / "missing-sources.values.json"))

    target = prepare("unknown_evidence_source")
    evidence = read_json(target / "result.json")["evidence_matrix"]
    for row in evidence:
        row["source_id"] = "UNREGISTERED-SYNTHETIC-SOURCE"
    evidence_path = target / "unknown-source.evidence.jsonl"
    evidence_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in evidence),
                             encoding="utf-8")
    run_case(target.name, "source_id", ("--evidence-matrix", evidence_path))

    target = prepare("included_ids_mismatch")
    flow = read_json(target / "flow.json")
    flow["included_record_ids"] = ["R01"]
    write_json(target / "flow.json", flow)
    run_case(target.name, "included_record_ids")

    target = prepare("kappa_mismatch")
    metrics = read_json(target / "agreement_metrics.json")
    metrics["stages"][0]["kappa"] = 0.0
    write_json(target / "agreement_metrics.json", metrics)
    run_case(target.name, "kappa")

    target = prepare("malformed_rows")
    write_json(target / "malformed-rows.values.json", {
        "sources": ["not an object"],
        "search_strategy": {"searches": ["not an object"]},
        "quality_assessments": ["not an object"],
        "evidence_matrix": ["not an object"],
        "claims": ["not an object"]
    })
    run_case(target.name, "sources[0]", ("--values", target / "malformed-rows.values.json"))

    report = {
        "synthetic_notice": "合成示例 / synthetic, illustrative；仅测试校验器，不代表真实研究结论。",
        "checks": checks,
        "overall_status": "passed" if all(row["status"] == "passed" for row in checks) else "failed",
    }
    write_json(root / "results.json", report)
    print(json.dumps({"overall_status": report["overall_status"], "results": str(root / "results.json")},
                     ensure_ascii=False))
    return 0 if report["overall_status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
