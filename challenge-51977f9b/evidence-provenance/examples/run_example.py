#!/usr/bin/env python3
"""合成示例 / synthetic, illustrative：运行真实正负例并保存命令与退出码。"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, help="运行产物目录；由调用者指定，不写入 bundle")
    args = parser.parse_args(argv)
    examples = Path(__file__).resolve().parent
    scripts = examples.parent / "scripts"
    out = Path(args.output_dir).resolve()
    positive = out / "positive"
    negative = out / "negative"
    positive.mkdir(parents=True, exist_ok=True)
    negative.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    records = []

    def run(name, command, expected=0, nonzero=False):
        completed = subprocess.run(
            [str(part) for part in command], cwd=str(examples), env=env,
            text=True, encoding="utf-8", capture_output=True, check=False,
        )
        assertion = completed.returncode != 0 if nonzero else completed.returncode == expected
        records.append({
            "name": name,
            "command": [str(part) for part in command],
            "cwd": str(examples),
            "returncode": completed.returncode,
            "expected_returncode": "nonzero" if nonzero else expected,
            "assertion_passed": assertion,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        })
        return assertion

    py = sys.executable
    checks = []
    checks.append(run("positive_01_init_partial", [py, scripts / "result_tool.py", "init", "--case", examples / "case.json", "--output", positive / "result.json", "--force"]))
    checks.append(run("positive_02_identity_audit", [py, scripts / "identity_audit.py", "--records", examples / "records.json", "--output", positive / "identity_audit.json"]))
    checks.append(run("positive_03_verify_evidence", [py, scripts / "evidence_verify.py", "--sources", examples / "sources.json", "--evidence", examples / "evidence_input.json", "--output", positive / "evidence_verified.json"]))
    checks.append(run("positive_04_build_review", [py, scripts / "build_review.py", "--case", examples / "case.json", "--review-input", examples / "review_input.json", "--sources", examples / "sources.json", "--identity-audit", positive / "identity_audit.json", "--evidence", positive / "evidence_verified.json", "--result", positive / "result.json", "--patch", examples / "result_patch.json", "--review", positive / "review.md"]))
    checks.append(run("positive_05_validate_and_promote", [py, scripts / "result_tool.py", "validate", "--case", examples / "case.json", "--result", positive / "result.json", "--evidence", positive / "evidence_verified.json", "--identity-audit", positive / "identity_audit.json", "--review", positive / "review.md", "--checks-output", positive / "final_checks.json", "--promote"]))
    checks.append(run("negative_01_wrong_quote_must_fail", [py, scripts / "evidence_verify.py", "--sources", examples / "sources.json", "--evidence", examples / "negative_evidence_input.json", "--output", negative / "evidence_verified.json"], nonzero=True))
    checks.append(run("negative_02_identity_conflicts_must_fail", [py, scripts / "identity_audit.py", "--records", examples / "identity_conflicts_input.json", "--output", negative / "identity_audit.json"], nonzero=True))

    structural = {}
    try:
        result = json.loads((positive / "result.json").read_text(encoding="utf-8"))
        final_checks = json.loads((positive / "final_checks.json").read_text(encoding="utf-8"))
        negative_report = json.loads((negative / "evidence_verified.json").read_text(encoding="utf-8"))
        conflict_report = json.loads((negative / "identity_audit.json").read_text(encoding="utf-8"))
        conflict_types = {item.get("type") for item in conflict_report.get("conflicts", [])}
        structural = {
            "positive_result_complete": result.get("status") == "complete",
            "positive_all_final_checks_ok": final_checks.get("ok") is True and all(item.get("ok") for item in final_checks.get("checks", [])),
            "custom_contract_field_preserved": isinstance(result.get("custom_provenance_note"), str) and bool(result.get("custom_provenance_note")),
            "negative_report_not_ok": negative_report.get("ok") is False,
            "negative_quote_failed": negative_report.get("evidence", [{}])[0].get("verification_status") == "failed",
            "same_doi_conflict_detected": "same_doi_metadata_conflict" in conflict_types,
            "same_title_different_doi_detected": "same_title_different_or_missing_doi" in conflict_types,
        }
    except (OSError, json.JSONDecodeError, IndexError) as exc:
        structural = {"readable_outputs": False, "error": str(exc)}
    ok = all(checks) and bool(structural) and all(value is True for key, value in structural.items() if key != "error")
    summary = {
        "notice": "合成示例 / synthetic, illustrative；全部内容虚构，不是真实研究结论。",
        "ok": ok,
        "positive_output_dir": str(positive),
        "negative_output_dir": str(negative),
        "command_assertions_all_passed": all(checks),
        "structural_assertions": structural,
        "commands": records,
    }
    (out / "checks.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": ok, "checks": str(out / "checks.json"), "structural_assertions": structural}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
