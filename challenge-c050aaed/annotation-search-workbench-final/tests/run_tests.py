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

        required = {"workbench.html", "documents.jsonl", "index.json", "index_manifest.json", "search_report.json", "change_records.jsonl", "result.json", "annotations.jsonl", "knowledge_cards.jsonl"}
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
        assert len(questions) == 8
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
        assert questions["q-card"]["hits"][0]["knowledge_card_ids"]
        assert questions["q-filter"]["retrieval_status"] == "zero_hits"
        assert questions["q-filter"]["filters"]["tag"] == "does-not-exist"
        assert [q["status"] for q in report["questions"]].count("supported") == 5
        assert [q["status"] for q in report["questions"]].count("unanswered") == 3
        for question in report["questions"]:
            hit_ids = {hit["snippet_id"] for hit in question["hits"]}
            for evidence in question["evidence"]:
                assert evidence["snippet_id"] in hit_ids
                assert evidence["sha256"] and evidence["path"] and evidence["snippet"]
        passed("English/synonym/CJK/version retrieval and honest zero/irrelevant-hit answers")

        annotations = jsonl(first / "annotations.jsonl")
        cards = jsonl(first / "knowledge_cards.jsonl")
        assert len(annotations) == 1 and len(cards) == 1 and report["annotation_issues"] == []
        card = cards[0]
        source = next(d for d in jsonl(first / "documents.jsonl") if d["document_id"] == card["source_document"])
        exact = " ".join(source["fields"]["body"].split()).lower()
        assert exact[card["locator"]["normalized_character_start"]:card["locator"]["normalized_character_end"]] == card["quote"]
        card_answer = questions["q-card"]["evidence"][0]
        assert card_answer["knowledge_cards"][0]["card_id"] == card["card_id"]
        assert card_answer["annotations"][0]["annotation_id"] == card["annotation_id"]
        assert card["sha256"] == source["sha256"]
        passed("annotation quote slice, source hash, knowledge-card and answer backlinks agree")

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
        assert "知识卡片与原文回链" in html_text and card["card_id"] in html_text
        assert "\\u003c" in html_text and "\\u0026" in html_text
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

        query = json.loads(run(["python3", str(script), "query", "--library-dir", str(first), "--query", "opaque envelopes", "--tag", "methods", "--field", "body"]).stdout)
        assert query["retrieval_status"] == "hits" and query["hits"][0]["path"] == "methods.json"
        assert query["hits"][0]["knowledge_card_ids"] == [card["card_id"]]
        entity_query = json.loads(run(["python3", str(script), "query", "--library-dir", str(first), "--query", "opaque", "--entity", "opaque envelopes", "--since", "2025-01-01", "--until", "2025-12-31"]).stdout)
        assert entity_query["retrieval_status"] == "hits"
        future_query = json.loads(run(["python3", str(script), "query", "--library-dir", str(first), "--query", "opaque", "--since", "2026-01-01"]).stdout)
        assert future_query["hits"] == []
        filtered_query = json.loads(run(["python3", str(script), "query", "--library-dir", str(first), "--query", "amber", "--tag", "does-not-exist"]).stdout)
        assert filtered_query["hits"] == [] and filtered_query["retrieval_status"] == "zero_hits"
        before_query = output_snapshot(first)
        run(["python3", str(script), "query", "--library-dir", str(first), "--query", "opaque"])
        assert output_snapshot(first) == before_query
        passed("saved-library query reuses verified index/cards read-only with tag filters")

        before_refinalize = output_snapshot(first)
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--result-draft", str(examples / "result_draft.json"), "--output-dir", str(first)])
        assert output_snapshot(first) == before_refinalize
        assert len([x for x in jsonl(first / "change_records.jsonl") if x.get("action") == "agent_answer_finalize"]) == 1
        passed("repeated finalize is byte-idempotent and does not duplicate change records")

        bad_answers = temp / "bad-answers.json"
        bad_answers.write_text(json.dumps({"answers": [{"question_id": "q-color-en", "status": "supported", "answer": "fabricated", "evidence": ["snp_does_not_exist"]}]}), encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(bad_answers), "--output-dir", str(first)], expected=2)
        passed("finalize rejects fabricated/non-retrieved snippet citations with nonzero exit")

        tampered = temp / "tampered-run"
        shutil.copytree(first, tampered)
        (tampered / "index.json").write_text("{}", encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(tampered)], expected=2)
        passed("finalize rejects index hash tampering")

        snippet_tampered = temp / "snippet-tampered"
        shutil.copytree(first, snippet_tampered)
        report_path = snippet_tampered / "search_report.json"
        bad_report = load(report_path)
        bad_report["questions"][0]["hits"][0]["snippet"] = "fabricated replacement text"
        report_path.write_text(json.dumps(bad_report), encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(snippet_tampered)], expected=2)
        passed("finalize rejects deterministic snippet/source-slice tampering")

        card_tampered = temp / "card-tampered"
        shutil.copytree(first, card_tampered)
        cards_path = card_tampered / "knowledge_cards.jsonl"
        bad_cards = jsonl(cards_path)
        bad_cards[0]["locator"]["normalized_character_start"] = 0
        cards_path.write_text("\n".join(json.dumps(x) for x in bad_cards) + "\n", encoding="utf-8")
        run(["python3", str(script), "finalize", "--case-file", str(examples / "case.json"), "--answers", str(examples / "agent_answers.json"), "--output-dir", str(card_tampered)], expected=2)
        passed("finalize rejects knowledge-card artifact hash tampering")

        unresolved_root = temp / "unresolved-annotation"
        unresolved_materials = unresolved_root / "materials"
        unresolved_materials.mkdir(parents=True)
        (unresolved_materials / "source.txt").write_text("The real source says green, not amber.", encoding="utf-8")
        (unresolved_materials / "annotations.json").write_text(json.dumps([{"quote": "violet", "note": "unsupported note", "source_document": "source.txt"}]), encoding="utf-8")
        (unresolved_root / "case.json").write_text(json.dumps({"case_id": "UNRESOLVED", "questions": ["green"]}), encoding="utf-8")
        unresolved_out = temp / "unresolved-run"
        run(["python3", str(script), "build", "--input-dir", str(unresolved_root), "--output-dir", str(unresolved_out), "--work-dir", str(temp / "unresolved-work")])
        unresolved_report = load(unresolved_out / "search_report.json")
        assert unresolved_report["annotation_issues"][0]["reason"] == "quote_not_found"
        assert jsonl(unresolved_out / "knowledge_cards.jsonl") == [] and unresolved_report["partial"] is True
        passed("unresolved annotation quote stays partial and never becomes a knowledge card")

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
        assert list_result["case_id"] == case["case_id"] and len(list_result["results"]) == 8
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
