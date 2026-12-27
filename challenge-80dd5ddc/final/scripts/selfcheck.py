#!/usr/bin/env python3
"""Reproducible positive/negative regression for format-native-evidence.

All inputs are SYNTHETIC. The runner invokes the real CLIs, preserves logs and
artifact hashes, and refuses an unmarked non-empty root.
"""

import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MARKER = ".format-native-evidence-selfcheck"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_pdf(path):
    """Create a real one-page text PDF without third-party dependencies."""
    stream = b"BT /F1 12 Tf 72 720 Td (SYNTHETIC PDF release-B page one) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(str(index).encode() + b" 0 obj\n" + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(("%010d 00000 n \n" % offset).encode())
    data.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class Runner:
    def __init__(self, root, skill):
        self.root = root
        self.skill = skill
        self.logs = root / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.cases = []

    def run(self, name, arguments, expected=0):
        started = time.monotonic()
        completed = subprocess.run(
            [str(item) for item in arguments], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, check=False,
        )
        elapsed = time.monotonic() - started
        log = self.logs / (name + ".log")
        log.write_text(
            "COMMAND: " + json.dumps([str(item) for item in arguments], ensure_ascii=False)
            + "\nEXPECTED_EXIT: " + str(expected) + "\nACTUAL_EXIT: " + str(completed.returncode)
            + "\n--- STDOUT ---\n" + completed.stdout + "\n--- STDERR ---\n" + completed.stderr,
            encoding="utf-8",
        )
        self.cases.append({
            "name": name, "expected_exit": expected, "actual_exit": completed.returncode,
            "passed": completed.returncode == expected, "elapsed_seconds": round(elapsed, 6),
            "log": str(log), "log_sha256": sha256(log),
        })
        return completed

    def check(self, name, condition, detail):
        self.cases.append({"name": name, "passed": bool(condition), "detail": detail})
        if not condition:
            print("FAIL: " + name + ": " + str(detail), file=sys.stderr)


def audit(runner, name, index, draft, expected):
    report = runner.root / "work" / (name + ".json")
    result = runner.run(name, [sys.executable, runner.skill / "scripts/evidence_audit.py", "audit", "--index", index, "--draft", draft, "--report", report], expected)
    return load(report) if report.exists() else {"status": "missing", "issues": []}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="dedicated selfcheck root")
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser().absolute()
    if root == Path(root.anchor):
        parser.error("--root must not be a filesystem root")
    marker = root / MARKER
    if root.exists() and any(root.iterdir()) and not marker.is_file():
        parser.error("non-empty --root lacks the selfcheck safety marker")
    root.mkdir(parents=True, exist_ok=True)
    marker.write_text("SYNTHETIC selfcheck root; scripts may recreate marked child fixtures.\n", encoding="utf-8")
    skill = Path(__file__).resolve().parents[1]
    runner = Runner(root, skill)
    (root / "work").mkdir(exist_ok=True)
    demo = root / "demo"
    regression = root / "regression"

    completed = runner.run("synthetic_end_to_end", ["sh", skill / "examples/run_example.sh", demo], 0)
    if completed.returncode != 0:
        write_json(root / "verification_summary.json", {"status": "fail", "cases": runner.cases})
        return 1
    tracked = [
        demo / "work/native_index.json", demo / "output/result.json",
        demo / "output/conflict_result.json", demo / "output/invalid_result.json",
    ]
    first_hashes = {str(path.relative_to(demo)): sha256(path) for path in tracked}
    completed = runner.run("synthetic_end_to_end_repeat", ["sh", skill / "examples/run_example.sh", demo], 0)
    second_hashes = {str(path.relative_to(demo)): sha256(path) for path in tracked} if completed.returncode == 0 else {}
    runner.check("deterministic_synthetic_outputs", first_hashes == second_hashes, {"first": first_hashes, "second": second_hashes})

    demo_index = demo / "work/native_index.json"
    valid_draft = demo / "work/draft_valid.json"
    valid = audit(runner, "audit_valid_claims", demo_index, valid_draft, 0)
    runner.check("claim_backlinks_present", valid.get("status") == "pass" and len(valid.get("claim_source_links", [])) == 2, valid.get("summary"))
    runner.check("case_metadata_backlink", valid.get("status") == "pass" and len(valid.get("case_metadata_ref_report", [])) == 1 and valid["case_metadata_ref_report"][0]["valid"], valid.get("case_metadata_ref_report"))
    runner.check("quote_character_spans", all(check.get("char_start") is not None and check.get("char_end", 0) > check["char_start"] for check in valid.get("citation_checks", [])), valid.get("citation_checks"))
    result_path = demo / "output/result.json"
    completed = runner.run("finalize_valid_claims", [sys.executable, skill / "scripts/evidence_audit.py", "finalize", "--index", demo_index, "--draft", valid_draft, "--output", result_path], 0)
    runner.check("finalize_complete_with_claims", completed.returncode == 0 and load(result_path).get("status") == "complete", load(result_path).get("finalization_issues"))

    blank = copy.deepcopy(load(valid_draft))
    blank["answers"][0]["citations"][0]["quote"] = " "
    blank_path = root / "work/draft_blank_quote.json"
    write_json(blank_path, blank)
    report = audit(runner, "audit_blank_quote", demo_index, blank_path, 1)
    runner.check("blank_quote_rejected", any(error["code"] == "quote_blank" for check in report.get("citation_checks", []) for error in check["errors"]), report.get("issues"))

    gap = load(demo / "work/draft_no_evidence.json")
    gap["answers"][0]["evidence_gap"]["searched"] = ["   "]
    gap_path = root / "work/draft_blank_search_scope.json"
    write_json(gap_path, gap)
    report = audit(runner, "audit_blank_search_scope", demo_index, gap_path, 1)
    runner.check("blank_search_scope_rejected", any(error["code"] == "missing_search_scope" for error in report.get("issues", [])), report.get("issues"))

    contradiction = copy.deepcopy(gap)
    contradiction["answers"][0]["evidence_gap"]["searched"] = ["actual query"]
    contradiction["answers"][0]["citations"] = [load(valid_draft)["answers"][0]["citations"][0]]
    contradiction_path = root / "work/draft_no_evidence_with_citation.json"
    write_json(contradiction_path, contradiction)
    report = audit(runner, "audit_conflicting_answer_status", demo_index, contradiction_path, 1)
    runner.check("no_evidence_with_citation_rejected", any(error["code"] == "conflicting_answer_status" for error in report.get("issues", [])), report.get("issues"))

    span = copy.deepcopy(load(valid_draft))
    span["answers"][0]["citations"][0]["char_start"] = 999
    span_path = root / "work/draft_bad_span.json"
    write_json(span_path, span)
    report = audit(runner, "audit_bad_quote_span", demo_index, span_path, 1)
    runner.check("quote_span_mismatch_rejected", any(error["code"] == "quote_span_mismatch" for check in report.get("citation_checks", []) for error in check["errors"]), report.get("issues"))

    mapping = copy.deepcopy(load(valid_draft))
    mapping["answers"][0]["claims"][0]["citation_indices"] = [1]
    mapping_path = root / "work/draft_bad_claim_mapping.json"
    write_json(mapping_path, mapping)
    report = audit(runner, "audit_bad_claim_mapping", demo_index, mapping_path, 1)
    runner.check("claim_mapping_mismatch_rejected", any(error["code"] == "claim_citation_mapping_mismatch" for error in report.get("issues", [])), report.get("issues"))

    metadata_bad = copy.deepcopy(load(valid_draft))
    metadata_bad["case_metadata_refs"][0]["quote"] = "SYNTHETIC fabricated metadata authority"
    metadata_bad_path = root / "work/draft_bad_metadata_ref.json"
    write_json(metadata_bad_path, metadata_bad)
    report = audit(runner, "audit_bad_metadata_ref", demo_index, metadata_bad_path, 1)
    runner.check("metadata_quote_mismatch_rejected", any(error["code"] == "case_metadata_ref_quote_mismatch" for error in report.get("issues", [])), report.get("issues"))

    conflict = audit(runner, "audit_unresolved_conflict", demo_index, demo / "work/draft_conflict.json", 0)
    runner.check("unresolved_conflict_retains_both_sides", conflict.get("status") == "pass" and conflict.get("summary", {}).get("unresolved_conflicts") == 1 and len(conflict.get("conflict_report", [{}])[0].get("sides", [])) == 2, conflict.get("summary"))

    resolved = load(demo / "work/draft_conflict.json")
    resolved["answers"][0]["status"] = "complete"
    resolved["answers"][0]["conflicts"][0]["resolution"] = {
        "status": "resolved", "rule": "SYNTHETIC explicit administrative authority selects side-b.",
        "selected_side_id": "side-b", "rule_citation_indices": [0],
    }
    resolved["answers"][0].pop("uncertainty", None)
    resolved["uncertainty"] = ["SYNTHETIC interface test only; semantic authority is not evaluated."]
    resolved_path = root / "work/draft_resolved_conflict.json"
    write_json(resolved_path, resolved)
    report = audit(runner, "audit_resolved_conflict", demo_index, resolved_path, 0)
    runner.check("resolved_conflict_has_rule_source", report.get("status") == "pass" and report.get("conflict_report", [{}])[0].get("rule_sources"), report.get("issues"))
    resolved_bad = copy.deepcopy(resolved)
    resolved_bad["answers"][0]["conflicts"][0]["resolution"].pop("rule_citation_indices")
    resolved_bad_path = root / "work/draft_resolved_conflict_no_rule_source.json"
    write_json(resolved_bad_path, resolved_bad)
    report = audit(runner, "audit_resolved_conflict_without_rule_source", demo_index, resolved_bad_path, 1)
    runner.check("resolved_conflict_rule_source_required", any(error["code"] == "conflict_resolution_rule_citations_invalid" for error in report.get("issues", [])), report.get("issues"))

    source = demo / "input/materials/notes.md"
    original_bytes = source.read_bytes()
    try:
        source.write_bytes(original_bytes + b"\nSYNTHETIC external mutation after indexing.\n")
        report = audit(runner, "audit_stale_source", demo_index, valid_draft, 1)
        runner.check("stale_source_rejected", any(error["code"] == "stale_evidence" for check in report.get("citation_checks", []) for error in check["errors"]), report.get("issues"))
    finally:
        source.write_bytes(original_bytes)
    report = audit(runner, "audit_restored_source", demo_index, valid_draft, 0)
    runner.check("source_restore_recovers", report.get("status") == "pass", report.get("issues"))

    runner.run("make_regression_fixture", [sys.executable, skill / "examples/make_fixture.py", "--root", regression], 0)
    materials = regression / "input/materials"
    shutil.copyfile(materials / "notes.md", materials / "notes-copy.md")
    (materials / "extra.tsv").write_text("label\tvalue\nSYNTHETIC\t42\n", encoding="utf-8")
    (materials / "bad.json").write_text("{not-json\n", encoding="utf-8")
    (materials / "bad.jsonl").write_text('{"ok":"SYNTHETIC first"}\n{bad-line\n{"ok":"SYNTHETIC last"}\n', encoding="utf-8")
    secret = materials / "secret.txt"
    secret.write_text("SYNTHETIC permission test\n", encoding="utf-8")
    secret.chmod(0)
    write_pdf(materials / "paper.pdf")
    regression_index = regression / "work/native_index.json"
    runner.run("index_partial_failure_isolation", [sys.executable, skill / "scripts/native_index.py", "--input", regression / "input", "--output", regression_index], 0)
    index = load(regression_index)
    runner.check("index_honestly_partial", index.get("status") == "partial" and index.get("errors"), index.get("stats"))
    runner.check("duplicate_group_detected", any(set(group.get("paths", [])) == {"materials/notes.md", "materials/notes-copy.md"} for group in index.get("duplicates", [])), index.get("duplicates"))
    runner.check("bad_json_and_jsonl_isolated", index["stats"]["evidence_units"] > 0 and any(item["path"].endswith("bad.json") and item["extraction_status"] == "error" for item in index["inventory"]) and any(item["path"].endswith("bad.jsonl") and item["extraction_status"] == "partial" for item in index["inventory"]), index["stats"])
    runner.check("tsv_indexed", any(unit["format"] == "tsv" and unit["text"] == "42" for unit in index["units"]), [unit["format"] for unit in index["units"]])
    if os.geteuid() != 0:
        runner.check("permission_denied_recorded", any(item["path"].endswith("secret.txt") and item["read_status"] == "permission_denied" for item in index["inventory"]), [item for item in index["inventory"] if item["path"].endswith("secret.txt")])
    else:
        runner.cases.append({"name": "permission_denied_recorded", "passed": True, "skipped": "process runs as root"})
    pdf_tool = shutil.which("pdftotext")
    if pdf_tool:
        runner.check("pdf_text_coordinate", any(unit["format"] == "pdf" and unit["locator"].get("page") == 1 for unit in index["units"]), [unit["locator"] for unit in index["units"] if unit["format"] == "pdf"])
    else:
        runner.check("pdf_tool_absence_recorded", any(item["path"].endswith("paper.pdf") and item["extraction_status"] == "error" for item in index["inventory"]), "pdftotext unavailable")
    secret.chmod(0o600)

    runner.run("search_field_recall", [sys.executable, skill / "scripts/evidence_search.py", "--index", demo_index, "--query", "administrative_note", "--output", root / "work/search-field.json"], 0)
    field = load(root / "work/search-field.json")
    runner.check("json_field_recall", any(item["locator"].get("pointer") == "/administrative_note" for item in field["searches"][0]["results"]), field["searches"][0]["results"])
    runner.run("search_cjk_recall", [sys.executable, skill / "scripts/evidence_search.py", "--index", demo_index, "--query", "当前版本", "--output", root / "work/search-cjk.json"], 0)
    cjk = load(root / "work/search-cjk.json")
    runner.check("cjk_bigram_recall", cjk["status"] == "ok" and any(item["path"].endswith("readme.txt") for item in cjk["searches"][0]["results"]), cjk["searches"][0]["results"])
    runner.run("search_all_and_exclude", [sys.executable, skill / "scripts/evidence_search.py", "--index", demo_index, "--query", "active release", "--match", "all", "--exclude-path", "old-copy.txt", "--output", root / "work/search-all.json"], 0)
    all_hits = load(root / "work/search-all.json")
    runner.check("all_terms_and_exclusion", all_hits["status"] == "ok" and all(not item["path"].endswith("old-copy.txt") for item in all_hits["searches"][0]["results"]), all_hits["searches"][0]["results"])

    runner.run("search_per_path_limit", [sys.executable, skill / "scripts/evidence_search.py", "--index", demo_index, "--query", "release", "--per-path-limit", "1", "--limit", "20", "--output", root / "work/search-diverse.json"], 0)
    diverse = load(root / "work/search-diverse.json")["searches"][0]
    returned_paths = [item["path"] for item in diverse["results"]]
    runner.check("per_path_limit_prevents_crowding", len(returned_paths) == len(set(returned_paths)) and diverse["scope"]["per_path_limit"] == 1, diverse["selection"])

    recall_input = root / "recall-input"
    recall_input.mkdir(exist_ok=True)
    write_json(recall_input / "case.json", {"case_id": "synthetic-cjk-ranking", "output_contract": {"answers": "test"}})
    (recall_input / "task.md").write_text("SYNTHETIC non-literal Chinese ranking test\n", encoding="utf-8")
    (recall_input / "a-noise.txt").write_text("前；版；本；当；前；版；本；当\n", encoding="utf-8")
    (recall_input / "z-relevant.txt").write_text("当前采用乙版本；前版为甲版本。\n", encoding="utf-8")
    recall_index = root / "work/recall-index.json"
    runner.run("index_cjk_recall_fixture", [sys.executable, skill / "scripts/native_index.py", "--input", recall_input, "--output", recall_index], 0)
    runner.run("search_cjk_bigram_ranking", [sys.executable, skill / "scripts/evidence_search.py", "--index", recall_index, "--query", "当前版本", "--match", "all", "--output", root / "work/search-cjk-ranking.json"], 0)
    cjk_ranked = load(root / "work/search-cjk-ranking.json")["searches"][0]
    runner.check("cjk_bigrams_rank_nonliteral_source", cjk_ranked["status"] == "ok" and cjk_ranked["results"][0]["path"] == "z-relevant.txt" and "当前" in cjk_ranked["results"][0]["match"]["matched_cjk_bigrams"], cjk_ranked["results"])

    runner.check("directory_inventory_present", load(demo_index)["stats"].get("directories", 0) >= 1 and any(item.get("kind") == "directory" and item.get("path") == "materials" for item in load(demo_index)["inventory"]), [item for item in load(demo_index)["inventory"] if item.get("kind") == "directory"])

    question_index = copy.deepcopy(load(demo_index))
    question_index["case"]["metadata"]["questions"] = [
        {"id": "q-release", "question": "Which release is active?"},
        {"id": "q-alpha", "question": "What is alpha?"},
    ]
    question_index_path = root / "work/questions-index.json"
    write_json(question_index_path, question_index)
    question_draft = copy.deepcopy(load(valid_draft))
    question_draft["answers"][0]["question_ids"] = ["q-release", "q-alpha"]
    question_draft_path = root / "work/draft_questions_complete.json"
    write_json(question_draft_path, question_draft)
    report = audit(runner, "audit_questions_complete", question_index_path, question_draft_path, 0)
    coverage = report.get("coverage_report", {})
    runner.check(
        "declared_questions_all_answered",
        report.get("question_coverage_report", {}).get("answered_question_count") == 2
        and coverage.get("answer_count") == 1
        and coverage.get("answers") == 1
        and coverage.get("answer_coverage", [{}])[0].get("claims_with_valid_source") == 2,
        {"question_coverage": report.get("question_coverage_report"), "coverage": coverage},
    )

    question_missing = copy.deepcopy(question_draft)
    question_missing["answers"][0]["question_ids"] = ["q-release"]
    question_missing["answers"][0]["question"] = "Which release is active?"
    question_missing_path = root / "work/draft_questions_missing.json"
    write_json(question_missing_path, question_missing)
    report = audit(runner, "audit_questions_missing", question_index_path, question_missing_path, 1)
    runner.check("declared_question_omission_rejected", any(error["code"] == "requested_question_missing" and error.get("question_id") == "q-alpha" for error in report.get("issues", [])), report.get("issues"))

    question_unknown = copy.deepcopy(question_draft)
    question_unknown["answers"][0]["question_ids"].append("q-unknown")
    question_unknown_path = root / "work/draft_questions_unknown.json"
    write_json(question_unknown_path, question_unknown)
    report = audit(runner, "audit_questions_unknown", question_index_path, question_unknown_path, 1)
    runner.check("unknown_question_id_rejected", any(error["code"] == "answer_question_id_unknown" for error in report.get("issues", [])), report.get("issues"))

    answer_missing = copy.deepcopy(load(valid_draft))
    answer_missing["answers"][0].pop("question", None)
    answer_missing["answers"][0].pop("answer", None)
    answer_missing_path = root / "work/draft_answer_text_missing.json"
    write_json(answer_missing_path, answer_missing)
    report = audit(runner, "audit_answer_text_missing", demo_index, answer_missing_path, 1)
    runner.check("answer_question_and_text_required", {"answer_question_missing", "answer_text_missing"} <= {error["code"] for error in report.get("issues", [])}, report.get("issues"))

    claims_missing = copy.deepcopy(load(valid_draft))
    claims_missing["answers"][0].pop("claims", None)
    for citation in claims_missing["answers"][0]["citations"]:
        citation.pop("claim_ids", None)
    claims_missing_path = root / "work/draft_claims_missing.json"
    write_json(claims_missing_path, claims_missing)
    report = audit(runner, "audit_claims_missing", demo_index, claims_missing_path, 1)
    runner.check("evidence_answer_requires_claims", any(error["code"] == "answer_claims_missing" for error in report.get("issues", [])), report.get("issues"))

    conflict_vague = copy.deepcopy(load(demo / "work/draft_conflict.json"))
    conflict_vague["answers"][0]["conflicts"][0]["resolution"].pop("reason", None)
    conflict_vague["answers"][0].pop("uncertainty", None)
    conflict_vague["uncertainty"] = ["SYNTHETIC unrelated global limitation."]
    conflict_vague_path = root / "work/draft_conflict_vague.json"
    write_json(conflict_vague_path, conflict_vague)
    report = audit(runner, "audit_conflict_vague_uncertainty", demo_index, conflict_vague_path, 1)
    runner.check("unresolved_conflict_requires_specific_reason", any(error["code"] == "unresolved_conflict_reason_missing" for error in report.get("issues", [])), report.get("issues"))

    runner.run("index_determinism_repeat", [sys.executable, skill / "scripts/native_index.py", "--input", demo / "input", "--output", root / "work/native_index_repeat.json"], 0)
    runner.check("deterministic_index_bytes", sha256(demo_index) == sha256(root / "work/native_index_repeat.json"), {"first": sha256(demo_index), "second": sha256(root / "work/native_index_repeat.json")})

    failed = [case for case in runner.cases if not case.get("passed")]
    summary = {
        "status": "pass" if not failed else "fail",
        "synthetic_only": True,
        "case_count": len(runner.cases),
        "failed_count": len(failed),
        "elapsed_seconds": round(sum(case.get("elapsed_seconds", 0) for case in runner.cases), 6),
        "metrics": {
            "demo_files": load(demo_index)["stats"]["regular_material_files"],
            "demo_units": load(demo_index)["stats"]["evidence_units"],
            "regression_files": index["stats"]["regular_material_files"],
            "regression_units": index["stats"]["evidence_units"],
            "regression_errors": index["stats"]["errors"],
            "claim_links": len(valid.get("claim_source_links", [])),
            "unresolved_conflicts": conflict.get("summary", {}).get("unresolved_conflicts"),
            "pdf_checked": bool(pdf_tool),
        },
        "limitations": [
            "Mechanical retrieval/quote/locator/hash checks do not prove semantic entailment.",
            "All fixtures are SYNTHETIC; this is not an official case or score.",
        ],
        "cases": runner.cases,
        "artifact_sha256": {
            "demo_index": sha256(demo_index),
            "demo_result": sha256(result_path),
            "regression_index": sha256(regression_index),
        },
    }
    write_json(root / "verification_summary.json", summary)
    print(json.dumps({"status": summary["status"], "case_count": summary["case_count"], "failed_count": failed and len(failed) or 0, "metrics": summary["metrics"]}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
