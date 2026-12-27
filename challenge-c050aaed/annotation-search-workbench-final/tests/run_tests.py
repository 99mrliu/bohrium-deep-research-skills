#!/usr/bin/env python3
"""End-to-end and failure tests for the synthetic example; stdlib only.

Usage: PYTHONDONTWRITEBYTECODE=1 python3 tests/run_tests.py --temp-dir /writable/inbox
No network, official input, SQLite, or third-party package is used.
"""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


class ExternalResourceAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.errors = []
        self.data_script = ""

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script":
            if values.get("src"):
                self.errors.append("external script src")
            if values.get("type") == "application/json" and values.get("id") == "workbench-data":
                self.data_script = "pending"
        if tag in {"link", "img", "iframe", "audio", "video", "source", "embed", "object"}:
            for attr in ("src", "href", "data", "poster"):
                if values.get(attr):
                    self.errors.append(f"external-capable {tag}[{attr}]={values[attr]}")

    def handle_data(self, data):
        if self.data_script == "pending":
            self.data_script = data

    def handle_endtag(self, tag):
        # HTMLParser reports the JSON content through handle_data; no action needed.
        pass


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(command, expected=0):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, check=False)
    if completed.returncode != expected:
        raise AssertionError(
            f"Expected exit {expected}, got {completed.returncode}\nCOMMAND: {command}\nSTDOUT: {completed.stdout}\nSTDERR: {completed.stderr}"
        )
    return completed


def assert_contract(contract, result, path="result"):
    if isinstance(contract, dict):
        assert isinstance(result, dict), f"{path} is not an object"
        for key, value in contract.items():
            assert key in result, f"Missing contract field {path}.{key}"
            if isinstance(value, dict):
                assert_contract(value, result[key], f"{path}.{key}")
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                assert item in result, f"Missing list-contract field {item}"
            elif isinstance(item, dict) and item.get("field", item.get("name")):
                key = item.get("field", item.get("name"))
                assert key in result, f"Missing object-list-contract field {key}"


def source_snapshot(root: Path):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def output_snapshot(root: Path):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--temp-dir", required=True, help="Writable scratch parent; all temporary files stay below it")
    args = parser.parse_args()
    skill = Path(__file__).resolve().parents[1]
    examples = skill / "examples"
    script = skill / "scripts" / "workbench.py"
    scratch_parent = Path(args.temp_dir).resolve()
    scratch_parent.mkdir(parents=True, exist_ok=True)
    checks = []

    def passed(name):
        checks.append(name)
        print(f"PASS {name}")

    original_sources = source_snapshot(examples)
    with tempfile.TemporaryDirectory(prefix="workbench-tests-", dir=scratch_parent) as temporary:
        temp = Path(temporary)
        first = temp / "first-run"
        first_work = temp / "first-work"
        env = dict(os.environ, OUT_DIR=str(first), WORK_DIR=str(first_work), PYTHONDONTWRITEBYTECODE="1")
        completed = subprocess.run(["bash", str(examples / "run_example.sh")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, check=False)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        passed("synthetic run_example build+finalize exits zero with honest partial")

        required = {"workbench.html", "documents.jsonl", "annotations.jsonl", "knowledge_cards.jsonl", "index.json", "index_manifest.json", "search_report.json", "change_records.jsonl", "result.json"}
        assert required == {p.name for p in first.iterdir() if p.is_file()}
        result = load(first / "result.json")
        report = load(first / "search_report.json")
        manifest = load(first / "index_manifest.json")
        case = load(examples / "case.json")
        assert_contract(case["output_contract"], result)
        assert result["case_id"] == "SYNTHETIC-LOCAL-001" and result["status"] == "partial"
        assert result["review"]["reviewer_note"] == "Synthetic draft value retained verbatim during contract assembly."
        assert result["extra_draft_field"] == " retained as an explicit non-contract draft value "
        assert report["synthetic_example"] is True and report["partial"] is True
        passed("result parses, full nested contract/case_id/draft values are preserved")

        questions = {q["question_id"]: q for q in report["questions"]}
        assert len(questions) == 6
        color = questions["q-color-en"]
        assert color["hits"][0]["path"] == "notes_v2.md"
        assert color["hits"][0]["duplicate_of"] is None
        assert {reason for h in color["suppressed_hits"] for reason in h["suppressed_reasons"]} == {"duplicate", "superseded"}
        randomized = questions["q-randomization"]
        assert randomized["hits"][0]["path"] == "methods.json"
        assert any(x["from"] == "randomized" and x["to"] == "randomised" for x in randomized["query_plan"]["expansions"])
        assert questions["q-cjk"]["hits"][0]["path"] == "cjk-annotation.txt"
        old = questions["q-old-version"]
        assert old["filters"]["include_superseded"] is True and old["hits"][0]["path"] == "notes_v1.md"
        zero = questions["q-zero"]
        assert zero["retrieval_status"] == "zero_hits" and zero["hits"] == []
        assert zero["tried_forms"] and zero["broadening"]
        assert questions["q-scan"]["status"] == "unanswered" and questions["q-scan"]["evidence"] == []
        assert [q["status"] for q in report["questions"]].count("supported") == 4
        assert [q["status"] for q in report["questions"]].count("unanswered") == 2
        for question in report["questions"]:
            hit_ids = {hit["snippet_id"] for hit in question["hits"]}
            for evidence in question["evidence"]:
                assert evidence["snippet_id"] in hit_ids
                assert evidence["sha256"] and evidence["path"] and evidence["snippet"]
        passed("English/synonym/CJK/version retrieval and honest zero/irrelevant-hit answers")

        annotations = {row["annotation_id"]: row for row in jsonl(first / "annotations.jsonl")}
        cards = {row["card_id"]: row for row in jsonl(first / "knowledge_cards.jsonl")}
        assert len(annotations) == 4 and len(cards) == 4
        method = annotations["ann-method-allocation"]
        assert method["locator"]["status"] == "located" and method["source_hash_status"] == "verified"
        assert method["locator"]["json_pointers"] == ["$.note"]
        assert method["locator"]["raw_character_start"] >= 0 and method["locator"]["line_start"] == 1
        cjk = annotations["ann-cjk-reuse"]
        assert cjk["locator"]["status"] == "located" and cjk["locator"]["line_start"] == 3
        stale = annotations["ann-stale-version"]
        assert stale["source_hash_status"] == "mismatch" and stale["verification"]["status"] == "needs_review"
        manual = annotations["ann-manual-page"]
        assert manual["locator"]["status"] == "unresolved" and manual["locator"]["declared"]["page"] == 2
        assert cards["card_f66ae2eb2d3ade91"]["annotation_id"] == "ann-method-allocation"
        assert "card_f66ae2eb2d3ade91" in questions["q-randomization"]["hits"][0]["knowledge_card_ids"]
        method_evidence = next(q for q in report["questions"] if q["question_id"] == "q-randomization")["evidence"][0]
        assert "ann-method-allocation" in method_evidence["annotation_ids"]
        passed("permissive annotation offsets/JSON pointers, stale and unresolved cards retained with backlinks")

        orphan_root = temp / "orphan-annotation-input"
        orphan_materials = orphan_root / "materials"
        orphan_materials.mkdir(parents=True)
        orphan_note = orphan_materials / "note.txt"
        orphan_note.write_text("Present source text for an annotation.\n", encoding="utf-8")
        (orphan_root / "case.json").write_text(json.dumps({
            "case_id": "ORPHAN-ANNOTATION", "questions": ["Present source text"],
            "annotations": "annotations.json",
        }), encoding="utf-8")
        (orphan_root / "annotations.json").write_text(json.dumps({"annotations": [
            {
                "annotation_id": "ann-orphan-pdf", "path": "scan.pdf", "quote": "Visible only on the page",
                "note": "Retain this card although scan.pdf was not extracted.", "type": "highlight",
                "locator": {"page": 4, "section": "figure margin"},
            },
            {
                "annotation_id": "ann-present-note", "path": "note.txt", "quote": "Present source text",
                "note": "This note does resolve to the extracted source.", "type": "margin_note",
                "source_sha256": "sha256:" + digest(orphan_note).upper(),
            },
        ]}), encoding="utf-8")
        orphan_out = temp / "orphan-annotation-run"
        run(["python3", str(script), "build", "--input-dir", str(orphan_root), "--output-dir", str(orphan_out), "--work-dir", str(temp / "orphan-annotation-work")])
        orphan_report = load(orphan_out / "search_report.json")
        orphan_annotations = {row["annotation_id"]: row for row in jsonl(orphan_out / "annotations.jsonl")}
        orphan_cards = {row["annotation_id"]: row for row in jsonl(orphan_out / "knowledge_cards.jsonl")}
        assert set(orphan_annotations) == {"ann-orphan-pdf", "ann-present-note"}
        assert set(orphan_cards) == {"ann-orphan-pdf", "ann-present-note"}
        assert orphan_annotations["ann-orphan-pdf"]["locator"]["status"] == "unresolved"
        assert orphan_annotations["ann-orphan-pdf"]["source_document"] is None
        assert orphan_annotations["ann-orphan-pdf"]["locator"]["declared"]["page"] == 4
        assert orphan_annotations["ann-present-note"]["locator"]["status"] == "located"
        assert orphan_annotations["ann-present-note"]["source_hash_status"] == "verified"
        assert any(row["reason"] == "source_not_extracted" for row in orphan_report["annotation_issues"])
        assert orphan_report["partial"] is True
        passed("unextracted-source annotations retain cards as needs_review warnings without blocking valid sources")

        docs = jsonl(first / "documents.jsonl")
        by_path = {doc["path"]: doc for doc in docs}
        assert by_path["copy/notes_v2_duplicate.md"]["duplicate_of"] == by_path["notes_v2.md"]["document_id"]
        assert by_path["notes_v2.md"]["duplicate_of"] is None
        assert by_path["notes_v1.md"]["superseded_by"] == by_path["notes_v2.md"]["document_id"]
        assert len(manifest["duplicate_groups"]) == 1 and len(manifest["version_relations"]) == 1
        assert manifest["duplicate_groups"][0]["duplicates"] == ["copy/notes_v2_duplicate.md"]
        assert manifest["documents_sha256"] == digest(first / "documents.jsonl")
        assert manifest["index_sha256"] == digest(first / "index.json")
        index = load(first / "index.json")
        assert "randomised" in index["postings"]["token"]
        assert "复用" in index["postings"]["cjk_bigram"]
        assert manifest["posting_count"] == sum(len(v) for kind in index["postings"].values() for v in kind.values())
        passed("actual postings/manifest hashes and non-self duplicate/version relations")

        html_text = (first / "workbench.html").read_text(encoding="utf-8")
        audit = ExternalResourceAudit()
        audit.feed(html_text)
        assert not audit.errors, audit.errors
        assert "http://" not in html_text and "https://" not in html_text
        assert '<script>alert("x")</script>' not in html_text
        assert "\\u003cscript\\u003ealert(\\\"x\\\")\\u003c/script\\u003e" in html_text
        assert "innerHTML" not in html_text and "textContent" in html_text
        assert "connect-src 'none'" in html_text and 'role="status"' in html_text
        assert "this script must not be indexed" not in json.dumps([d["fields"] for d in docs])
        assert "\\u003c" in html_text and "\\u0026" in html_text
        assert "原文偏移" in html_text and "needs_review" in html_text and "card_f66ae2eb2d3ade91" in html_text
        passed("HTML is standalone, accessible-labelled, escaped, and has no external resources")

        second = temp / "second-run"
        second_work = temp / "second-work"
        env = dict(os.environ, OUT_DIR=str(second), WORK_DIR=str(second_work), PYTHONDONTWRITEBYTECODE="1")
        completed = subprocess.run(["bash", str(examples / "run_example.sh")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, check=False)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert output_snapshot(first) == output_snapshot(second), "Repeated output bytes differ"
        assert output_snapshot(first_work) == output_snapshot(second_work), "Repeated work inspection bytes differ"
        assert source_snapshot(examples) == original_sources, "Example sources changed"
        passed("repeat runs are byte-stable and all example source hashes remain unchanged")

        finalized_snapshot = output_snapshot(first)
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--result-draft", str(examples / "result_draft.json"), "--output-dir", str(first)])
        assert output_snapshot(first) == finalized_snapshot, "Repeated finalize is not byte-stable"
        records = jsonl(first / "change_records.jsonl")
        assert sum(row["action"] == "agent_answer_finalize" for row in records) == 1
        previous = ""
        for sequence, row in enumerate(records, start=1):
            assert row["sequence"] == sequence and row["previous_hash"] == previous
            unsigned = {key: value for key, value in row.items() if key not in {"sequence", "previous_hash", "event_hash"}}
            unsigned["sequence"] = sequence
            unsigned["previous_hash"] = previous
            expected = hashlib.sha256(json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            assert row["event_hash"] == expected
            previous = expected
        assert records[-1]["event_hash"] == previous
        assert load(first / "result.json")["change_records"] == records
        passed("finalize is byte-idempotent and change records form a valid deterministic hash chain")

        query_library = temp / "query-library"
        shutil.copytree(first, query_library)
        library_snapshot = output_snapshot(query_library)
        query_output = temp / "query-result.json"
        run(["python3", str(script), "query", "--library-dir", str(query_library), "--query", "opaque envelopes", "--tag", "methods", "--since", "2025-01-01", "--until", "2025-12-31", "--output", str(query_output)])
        query = load(query_output)
        assert [hit["path"] for hit in query["result"]["hits"]] == ["methods.json"]
        assert "card_f66ae2eb2d3ade91" in query["result"]["hits"][0]["knowledge_card_ids"]
        assert query["change_record"]["action"] == "library_query" and query["change_record"]["event_hash"]
        library_records = jsonl(query_library / "change_records.jsonl")
        library_head = library_records[-1]["event_hash"]
        assert query["change_record_integrity"]["valid"] is True
        assert query["change_record"]["sequence"] == len(library_records) + 1
        assert query["change_record"]["previous_hash"] == library_head
        assert output_snapshot(query_library) == library_snapshot
        negative = run(["python3", str(script), "query", "--library-dir", str(query_library), "--query", "opaque envelopes", "--tag", "not-a-real-tag"])
        assert json.loads(negative.stdout)["result"]["retrieval_status"] == "zero_hits"
        run(["python3", str(script), "query", "--library-dir", str(query_library), "--query", "opaque envelopes", "--output", str(query_library / "forbidden.json")], expected=2)
        assert output_snapshot(query_library) == library_snapshot
        passed("saved-library tag/entity/date/path query is read-only, hash-verified and returns card backlinks")

        bad_answers = temp / "bad-answers.json"
        bad_answers.write_text(json.dumps({"answers": [{"question_id": "q-color-en", "status": "supported", "answer": "fabricated", "evidence": ["snp_does_not_exist"]}]}), encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(bad_answers), "--output-dir", str(first)], expected=2)
        passed("finalize rejects fabricated/non-retrieved snippet citations with nonzero exit")

        tampered = temp / "tampered-run"
        shutil.copytree(first, tampered)
        (tampered / "index.json").write_text("{}", encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(tampered)], expected=2)
        passed("finalize rejects index hash tampering")

        card_tampered = temp / "card-tampered-run"
        shutil.copytree(first, card_tampered)
        (card_tampered / "knowledge_cards.jsonl").write_text("{}\n", encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(card_tampered)], expected=2)
        passed("finalize rejects knowledge-card artifact hash tampering without re-gating unresolved annotations")

        # Keep the submitted bundle free of PDF-named artifacts. Create the
        # invalid PDF only in this disposable copy to exercise honest failure.
        pdf_examples = temp / "pdf-examples"
        shutil.copytree(examples, pdf_examples)
        (pdf_examples / "materials" / "scan.pdf").write_text(
            "Synthetic invalid PDF placeholder; no extracted handwriting is claimed.\n",
            encoding="utf-8",
        )
        pdf_run = temp / "pdf-failure-run"
        pdf_work = temp / "pdf-failure-work"
        run(["python3", str(script), "build", "--input-dir", str(pdf_examples), "--materials-dir", str(pdf_examples / "materials"), "--case-file", str(pdf_examples / "case.json"), "--output-dir", str(pdf_run), "--work-dir", str(pdf_work), "--pdf-mode", "pdftotext", "--pdftotext", "/definitely/missing/pdftotext"])
        pdf_report = load(pdf_run / "search_report.json")
        assert any(row["path"] == "scan.pdf" and row["reason"] == "extraction_failed" for row in pdf_report["failures"])
        assert pdf_report["partial"] is True
        assert "scan.pdf" not in {d["path"] for d in jsonl(pdf_run / "documents.jsonl")}
        passed("explicit unavailable pdftotext records failure/partial without claiming extraction")

        malformed_root = temp / "malformed-input"
        malformed_materials = malformed_root / "materials"
        malformed_materials.mkdir(parents=True)
        (malformed_materials / "good.txt").write_text("A unique recoverable token remains searchable.", encoding="utf-8")
        (malformed_materials / "bad.json").write_text("{not valid json", encoding="utf-8")
        (malformed_root / "case.json").write_text(json.dumps({"case_id": "MALFORMED", "questions": ["recoverable token"]}), encoding="utf-8")
        malformed_out = temp / "malformed-run"
        run(["python3", str(script), "build", "--input-dir", str(malformed_root), "--output-dir", str(malformed_out), "--work-dir", str(temp / "malformed-work")])
        malformed_report = load(malformed_out / "search_report.json")
        assert malformed_report["questions"][0]["hits"][0]["path"] == "good.txt"
        assert any(row["path"] == "bad.json" for row in malformed_report["failures"])
        passed("one malformed JSON is partial while valid material is still searched")

        empty_root = temp / "empty-input"
        (empty_root / "materials").mkdir(parents=True)
        empty_out = temp / "empty-run"
        run(["python3", str(script), "build", "--input-dir", str(empty_root), "--output-dir", str(empty_out), "--work-dir", str(temp / "empty-work")], expected=2)
        empty_result = load(empty_out / "result.json")
        assert empty_result["status"] == "partial" and empty_result["limits"]
        run(["python3", str(script), "inspect", "--input-dir", str(temp / "missing-input"), "--output-dir", str(temp / "missing-work")], expected=2)
        passed("empty corpus and missing input fail nonzero while preserving honest partial where possible")

        list_case = dict(case)
        list_case["output_contract"] = ["case_id", "status", "results", "coverage_matrix", "uncertainties", {"field": "custom", "value": {"nested": "string"}}]
        list_case_path = temp / "list-case.json"
        list_case_path.write_text(json.dumps(list_case), encoding="utf-8")
        list_out = temp / "list-run"
        run(["python3", str(script), "build", "--input-dir", str(examples), "--materials-dir", str(examples / "materials"), "--case-file", str(list_case_path), "--questions", str(examples / "questions.json"), "--synonyms", str(examples / "synonyms.json"), "--relations", str(examples / "relations.json"), "--output-dir", str(list_out), "--work-dir", str(temp / "list-work")])
        run(["python3", str(script), "finalize", "--case-file", str(list_case_path), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(list_out)])
        list_result = load(list_out / "result.json")
        assert_contract(list_case["output_contract"], list_result)
        assert list_result["custom"] == {"nested": None}
        assert list_result["case_id"] == case["case_id"] and len(list_result["results"]) == 6
        passed("list and object-list output_contract forms assemble dynamically")

        root_input = temp / "root-config-input"
        root_input.mkdir()
        (root_input / "note.txt").write_text("Only this real material contains a recoverable token.", encoding="utf-8")
        (root_input / "task.md").write_text("- What must never become an evidence document?", encoding="utf-8")
        (root_input / "agent_answers.json").write_text('{"answers":[]}', encoding="utf-8")
        hostile_case_id = "__DATA__</title><script>alert(1)</script>"
        (root_input / "case.json").write_text(json.dumps({"case_id": hostile_case_id, "questions": ["recoverable token"]}), encoding="utf-8")
        root_out = temp / "root-config-run"
        run(["python3", str(script), "build", "--input-dir", str(root_input), "--output-dir", str(root_out), "--work-dir", str(temp / "root-config-work")])
        root_docs = jsonl(root_out / "documents.jsonl")
        assert [d["path"] for d in root_docs] == ["note.txt"]
        root_report = load(root_out / "search_report.json")
        assert set(root_report["configuration_files_excluded_from_evidence"]) == {"case.json", "task.md", "agent_answers.json"}
        root_html = (root_out / "workbench.html").read_text(encoding="utf-8")
        assert "</title><script>alert(1)</script>" not in root_html
        assert "\\u003c/title\\u003e\\u003cscript\\u003e" in root_html
        passed("root config is not evidence and hostile case_id cannot break HTML/data placeholders")

        same_root = temp / "same-version-input"
        same_materials = same_root / "materials"
        same_materials.mkdir(parents=True)
        same_text = "Identical version bytes with a distinctive sharedstatement.\n"
        (same_materials / "record_v1.md").write_text(same_text, encoding="utf-8")
        (same_materials / "record_v2.md").write_text(same_text, encoding="utf-8")
        (same_root / "case.json").write_text(json.dumps({"case_id": "SAME-VERSIONS", "questions": ["sharedstatement"]}), encoding="utf-8")
        (same_root / "relations.json").write_text(json.dumps({"versions": [{"paths": ["record_v1.md", "record_v2.md"], "current": "record_v2.md"}]}), encoding="utf-8")
        same_out = temp / "same-version-run"
        run(["python3", str(script), "build", "--input-dir", str(same_root), "--output-dir", str(same_out), "--work-dir", str(temp / "same-version-work")])
        same_docs = {d["path"]: d for d in jsonl(same_out / "documents.jsonl")}
        assert same_docs["record_v2.md"]["visible_default"] is True and same_docs["record_v2.md"]["duplicate_of"] is None
        assert same_docs["record_v1.md"]["visible_default"] is False
        same_report = load(same_out / "search_report.json")
        assert [h["path"] for h in same_report["questions"][0]["hits"]] == ["record_v2.md"]
        passed("identical old/current bytes retain a visible current canonical")

        bundle_files = [p for p in skill.rglob("*") if p.is_file()]
        assert len(bundle_files) <= 50
        assert sum(p.stat().st_size for p in bundle_files) <= 2_000_000
        for path in bundle_files:
            assert not path.is_symlink()
            assert path.stat().st_size <= 500_000
            path.read_text(encoding="utf-8")
            assert "__pycache__" not in path.parts
        passed(f"bundle constraints: {len(bundle_files)} UTF-8 files, no symlinks/cache, size limits")

    print(f"\n{len(checks)} test groups passed. Synthetic local evidence only; no official score claimed.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FAIL {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
