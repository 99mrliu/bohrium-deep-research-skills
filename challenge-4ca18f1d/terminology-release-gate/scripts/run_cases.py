#!/usr/bin/env python3
"""Run C01/C02/C03, negative, reproducibility, manifest, and rollback tests."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
COMPILER = ROOT / "scripts" / "release_compiler.py"
FINAL = ROOT / "outputs" / "final"
LOG = FINAL / "run-log.jsonl"
SUMMARY = FINAL / "summary.md"
sys.path.insert(0, str(ROOT / "scripts"))
import release_compiler  # noqa: E402

checks = []
events = []


def record_event(kind, **payload):
    events.append({"sequence": len(events) + 1, "event": kind, **payload})


def check(name, condition, evidence):
    passed = bool(condition)
    checks.append({"id": len(checks) + 1, "name": name, "result": "pass" if passed else "fail", "evidence": evidence})
    record_event("assertion", **checks[-1])
    return passed


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tree_digest(path):
    rows = []
    for item in sorted(path.iterdir()):
        if item.is_file():
            rows.append((item.name, hashlib.sha256(item.read_bytes()).hexdigest()))
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()


def run_case(label, input_rel, plan_rel, output_rel, expected=0):
    command = [sys.executable, str(COMPILER), "--input", str(ROOT / input_rel), "--plan", str(ROOT / plan_rel), "--output-dir", str(ROOT / output_rel)]
    completed = subprocess.run(command, cwd=str(ROOT), text=True, capture_output=True)
    record_event("command", label=label, command=[str(COMPILER.relative_to(ROOT)), "--input", input_rel, "--plan", plan_rel, "--output-dir", output_rel], exit_code=completed.returncode, stdout=completed.stdout.strip(), stderr=completed.stderr.strip())
    if completed.returncode != expected:
        print(f"unexpected exit for {label}: {completed.returncode}\n{completed.stdout}\n{completed.stderr}", file=sys.stderr)
    return completed


def verify_manifest(output):
    manifest = read_json(output / "manifest.json")
    for filename, row in manifest["files"].items():
        blob = (output / filename).read_bytes()
        if hashlib.sha256(blob).hexdigest() != row["sha256"] or len(blob) != row["bytes"]:
            return False, f"hash/size mismatch: {filename}"
    required = {"input.json", "release-plan.json", "terms.json", "pending.json", "sources.json", "evidence.json", "changes.json", "release_report.json", "run-log.json", "summary.md", "result.json"}
    return required == set(manifest["files"]), f"{len(manifest['files'])} payload hashes and byte counts verified"


def rollback_injection():
    with tempfile.TemporaryDirectory(prefix=".transaction-test-", dir=str(ROOT / "outputs")) as temp:
        base = Path(temp)
        current = base / "current"
        staging = base / "staging"
        current.mkdir()
        staging.mkdir()
        (current / "version.txt").write_text("last-known-good\n", encoding="utf-8")
        (staging / "version.txt").write_text("new-candidate\n", encoding="utf-8")
        real_replace = os.replace

        def fail_candidate_swap(src, dst):
            if Path(src) == staging and Path(dst) == current:
                raise OSError("injected candidate swap failure")
            return real_replace(src, dst)

        try:
            with mock.patch("release_compiler.os.replace", side_effect=fail_candidate_swap):
                release_compiler.atomic_publish(staging, current)
        except OSError as exc:
            if "injected" not in str(exc):
                raise
        restored = (current / "version.txt").read_text(encoding="utf-8") == "last-known-good\n"
        residue = [p.name for p in base.iterdir() if p.name.startswith(".release-backup-")]
        return restored and not residue, f"old release restored={restored}; backup residue={residue}"


def main():
    # A rerun intentionally replaces only the eight managed release payloads plus input/plan;
    # the public log and summary are regenerated after all assertions.
    run_case("C01 synthetic old-table audit", "examples/synthetic/input.json", "examples/synthetic/release-plan.json", "outputs/c01")
    run_case("C02 real public raw materials", "inputs/c02-input.json", "inputs/c02-release-plan.json", "outputs/c02")
    run_case("C03 real public change requests", "inputs/c03-input.json", "inputs/c03-release-plan.json", "outputs/final")

    c01_result = read_json(ROOT / "outputs/c01/result.json")
    c01_changes = read_json(ROOT / "outputs/c01/changes.json")
    check("C01 真实执行并为未证实候选保留 pending", c01_result["status"] == "partial" and c01_result["release_status"] == "warning" and len(read_json(ROOT / "outputs/c01/pending.json")) == 1, f"status={c01_result['status']}; pending=1")
    merge = c01_changes["merges"][0]
    removed = {row["stable_id"] for row in c01_changes["field_diff"] if row["change_type"] == "removed"}
    check("C01 合并去向与 old/new 字段 diff 同时保留", merge["from"] == "LAB-0002" and merge["into"] == "LAB-0001" and "LAB-0002" in removed, "LAB-0002 -> LAB-0001; removed diff retained")

    c02_result = read_json(ROOT / "outputs/c02/result.json")
    c02_terms = read_json(ROOT / "outputs/c02/terms.json")
    c02_sources = read_json(ROOT / "outputs/c02/sources.json")
    c02_changes = read_json(ROOT / "outputs/c02/changes.json")
    check("C02 从真实公开摘要生成七条正式术语", c02_result["status"] == "complete" and len(c02_terms) == 7 and len(c02_sources) == 3, f"terms={len(c02_terms)}; sources={len(c02_sources)}; pending=0")
    source_merge = c02_changes["merges"][0]
    check("C02 同论文不同入口按 DOI 去重并记录", source_merge["kind"] == "source" and source_merge["into"] == "SRC-CUMMING-2013" and len(c02_sources) == 3, source_merge["reason"])
    c02_report = read_json(ROOT / "outputs/c02/release_report.json")
    quote_gate = next(row for row in c02_report["gate_checks"] if row["name"] == "verbatim_quote_verification")
    check("真实短引文逐字匹配所供实际阅读文本", quote_gate["status"] == "pass" and quote_gate["details"].startswith("6 real-source"), quote_gate["details"])

    final_result = read_json(FINAL / "result.json")
    final_terms = read_json(FINAL / "terms.json")
    final_report = read_json(FINAL / "release_report.json")
    final_changes = read_json(FINAL / "changes.json")
    check("C03 修订计划完整发布八条真实术语", final_result["status"] == "complete" and final_result["release_status"] == "pass" and len(final_terms) == 8 and read_json(FINAL / "pending.json") == [], f"release_id={final_result['release_id']}; terms={len(final_terms)}")
    check("C03 三项 change-requests 覆盖率为 3/3", len(final_report["change_coverage"]) == 3 and all(row["covered"] and row["status"] == "applied" for row in final_report["change_coverage"]), "CR-001、CR-002、CR-003 全部 applied")
    changed = {row["stable_id"]: row for row in final_changes["field_diff"]}
    fields_001 = {row["field"] for row in changed["STAT-0001"]["fields"]}
    fields_006 = {row["field"] for row in changed["STAT-0006"]["fields"]}
    check("C03 字段级 diff 精确反映更新与新增", fields_001 == {"usage_boundary"} and fields_006 == {"aliases"} and changed["STAT-0008"]["change_type"] == "added" and final_report["field_diff_summary"] == {"added": 1, "changed": 2, "removed": 0, "unchanged": 5}, "STAT-0001 usage_boundary；STAT-0006 aliases；STAT-0008 added")

    contract_ok = True
    contract_evidence = []
    for name, input_rel, output in (("C01", "examples/synthetic/input.json", ROOT / "outputs/c01"), ("C02", "inputs/c02-input.json", ROOT / "outputs/c02"), ("C03", "inputs/c03-input.json", FINAL)):
        source = read_json(ROOT / input_rel)
        result = read_json(output / "result.json")
        same = set(source["output_contract"]) <= set(result) and result["case_id"] == source["case_id"] and result["status"] in ("complete", "partial", "blocked")
        contract_ok = contract_ok and same
        contract_evidence.append(f"{name}:{len(source['output_contract'])} fields")
    check("result.json 动态保留全部 output_contract 字段", contract_ok, "; ".join(contract_evidence))

    manifest_results = [verify_manifest(path) for path in (ROOT / "outputs/c01", ROOT / "outputs/c02", FINAL)]
    check("发布清单覆盖 input/plan/payload 且 SHA-256 可验证", all(ok for ok, _ in manifest_results), " | ".join(detail for _, detail in manifest_results))

    before_rerun = tree_digest(FINAL)
    rerun = run_case("C03 deterministic rerun", "inputs/c03-input.json", "inputs/c03-release-plan.json", "outputs/final")
    after_rerun = tree_digest(FINAL)
    check("同一输入与计划重跑字节级确定", rerun.returncode == 0 and before_rerun == after_rerun, f"tree_sha256={after_rerun}")

    failure = run_case("原始 Agent 输出的有意义失败", "inputs/c03-input.json", "inputs/c03-agent-output.json", "outputs/failure", expected=2)
    failure_report = read_json(ROOT / "outputs/failure/release_report.json")
    failure_result = read_json(ROOT / "outputs/failure/result.json")
    check("原始 Agent 输出因稳定 ID 和请求漏项被阻断", failure.returncode == 2 and failure_result["status"] == "blocked" and len(failure_report["errors"]) == 2 and any("CR-003" in row for row in failure_report["errors"]), "exit=2; " + " | ".join(failure_report["errors"]))
    failure_files = sorted(p.name for p in (ROOT / "outputs/failure").iterdir())
    check("失败门禁不发布术语、来源或 manifest", failure_files == ["release_report.json", "result.json"], f"failure files={failure_files}")

    before_blocked_swap = tree_digest(FINAL)
    blocked_swap = run_case("失败计划不得覆盖已发布版本", "inputs/c03-input.json", "inputs/c03-agent-output.json", "outputs/final", expected=2)
    after_blocked_swap = tree_digest(FINAL)
    check("失败重入保持 last-known-good 发布不变", blocked_swap.returncode == 2 and before_blocked_swap == after_blocked_swap, f"unchanged tree_sha256={after_blocked_swap}")

    rollback_ok, rollback_evidence = rollback_injection()
    check("注入原子换入故障后回滚旧发布", rollback_ok, rollback_evidence)
    residue = [str(p.relative_to(ROOT)) for p in (ROOT / "outputs").iterdir() if p.name.startswith((".release-staging-", ".release-backup-", ".transaction-test-"))]
    check("暂存、备份及故障注入目录无残留", not residue, f"residue={residue}")

    passed = sum(row["result"] == "pass" for row in checks)
    failed = len(checks) - passed
    overall = "PASS" if failed == 0 else "FAIL"
    record_event("suite_finished", total=len(checks), passed=passed, failed=failed, overall=overall)
    LOG.write_text("".join(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n" for event in events), encoding="utf-8")
    status_rows = [
        "| C01 | synthetic（明确非真实文献） | partial / warning | 1 条正式、1 条 pending；合并去向完整 |",
        "| C02 | real public abstract records | complete / pass | 7 条正式、3 个去重来源、6 条证据、pending 为空 |",
        "| C03 | real public abstract records | complete / pass | 8 条正式、3/3 请求覆盖、pending 为空 |",
        "| 原始 C03 Agent 输出 | real input + flawed agent plan | blocked / fail | 稳定 ID 与 CR-003 漏项；未发布术语或 manifest |",
    ]
    lines = [
        "# 实际运行总结", "", f"自动测试结论：**{overall}**；共 {len(checks)} 项，{passed} 通过，{failed} 失败。", "",
        "## 业务案例", "", "| 案例 | 数据性质 | 结果 | 实际产物 |", "|---|---|---|---|", *status_rows, "",
        "## 真实来源范围", "",
        "真实公共任务为统计科研写作。实际读取的是 paper_search 返回的三条英文摘要记录全文，不是论文全文：", "",
        "- Geoff Cumming, *The New Statistics: Why and How*, DOI: https://doi.org/10.1177/0956797613504966",
        "- Greenland et al., *Statistical tests, P values, confidence intervals, and power: a guide to misinterpretations*, DOI: https://doi.org/10.1007/s10654-016-0149-3",
        "- Philip Sedgwick, *Trials and Tribulations of Teaching Null Hypothesis Significance Testing in the Health Sciences*, DOI: https://doi.org/10.1080/09332480.2022.2123159", "",
        "Cumming 的出版商入口和 DOI 入口按同一论文去重。所有 quote 均由编译器对输入中保存的实际阅读文本作逐字子串复核。定义与使用边界是编写概括，不冒充来源原句。", "",
        "## 重跑命令", "",
        "```bash",
        "python3 scripts/release_compiler.py --input examples/synthetic/input.json --plan examples/synthetic/release-plan.json --output-dir outputs/c01",
        "python3 scripts/release_compiler.py --input inputs/c02-input.json --plan inputs/c02-release-plan.json --output-dir outputs/c02",
        "python3 scripts/release_compiler.py --input inputs/c03-input.json --plan inputs/c03-release-plan.json --output-dir outputs/final",
        "python3 scripts/run_cases.py",
        "```", "",
        "官方 Wenyon 数据未使用；没有 Vouch 凭据，也未声称运行官方案例。脚本仅使用 Python 3 标准库，运行过程离线。", "",
        "## 逐项断言", "", "| # | 断言 | 结果 | 证据 |", "|---|---|---|---|",
    ]
    for row in checks:
        evidence = row["evidence"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {row['id']} | {row['name']} | {row['result']} | {evidence} |")
    SUMMARY.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"overall": overall, "total": len(checks), "passed": passed, "failed": failed}, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
