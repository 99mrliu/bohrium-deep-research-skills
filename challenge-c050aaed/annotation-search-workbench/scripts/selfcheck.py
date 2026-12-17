#!/usr/bin/env python3
"""Repeatable synthetic verification for annotation-search-workbench.

Runs real CLI subprocesses, persists every log, and writes verification_summary.json.
Only Python 3.9+ stdlib is used. No official input, network, or PDF text is claimed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import unicodedata

REQUIRED_ARTIFACTS = (
    "workbench.html", "documents.jsonl", "index.json", "index_manifest.json",
    "search_report.json", "change_records.jsonl", "result.json",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normalized(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or "")).casefold()).strip()


def source_snapshot(root: Path) -> Dict[str, str]:
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def artifact_inventory(root: Path) -> Dict[str, Any]:
    result = {}
    for name in REQUIRED_ARTIFACTS:
        path = root / name
        result[name] = {
            "exists": path.is_file(),
            "bytes": path.stat().st_size if path.is_file() else 0,
            "sha256": digest(path) if path.is_file() else None,
        }
    return result


class Selfcheck:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.logs_dir = output_dir / "logs"
        self.work_dir = output_dir / "work"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        if self.work_dir.exists():
            # This is a dedicated child of the explicitly selected selfcheck output.
            shutil.rmtree(self.work_dir)
        self.work_dir.mkdir(parents=True)
        self.script = Path(__file__).resolve().with_name("workbench.py")
        self.cases: List[Dict[str, Any]] = []
        self.current: Optional[Dict[str, Any]] = None

    def begin(self, name: str, description: str) -> None:
        self.current = {
            "name": name, "description": description, "status": "running",
            "commands": [], "artifacts": {}, "metrics": {}, "started_at": datetime.now(timezone.utc).isoformat(),
        }
        self.cases.append(self.current)

    def finish(self, metrics: Optional[Dict[str, Any]] = None, artifacts: Optional[Dict[str, Any]] = None) -> None:
        assert self.current is not None
        self.current["status"] = "passed"
        self.current["metrics"] = metrics or {}
        self.current["artifacts"] = artifacts or {}

    def run(self, label: str, command: List[str], expected_exit: int) -> subprocess.CompletedProcess:
        assert self.current is not None
        started = time.perf_counter()
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, check=False)
        elapsed = time.perf_counter() - started
        log_name = f"{self.current['name']}--{label}.log"
        log_path = self.logs_dir / log_name
        log_text = (
            f"command: {json.dumps(command, ensure_ascii=False)}\n"
            f"expected_exit_code: {expected_exit}\nactual_exit_code: {completed.returncode}\n"
            f"elapsed_seconds: {elapsed:.6f}\n--- stdout ---\n{completed.stdout}"
            f"--- stderr ---\n{completed.stderr}"
        )
        log_path.write_text(log_text, encoding="utf-8")
        row = {
            "label": label, "command": command, "expected_exit_code": expected_exit,
            "actual_exit_code": completed.returncode, "exit_code_matches": completed.returncode == expected_exit,
            "elapsed_seconds": round(elapsed, 6), "log": str(log_path.relative_to(self.output_dir)),
        }
        self.current["commands"].append(row)
        if completed.returncode != expected_exit:
            raise AssertionError(f"{label}: expected exit {expected_exit}, got {completed.returncode}; see {log_path}")
        return completed

    def build(self, label: str, root: Path, out: Path, work: Path, pdf: bool = False) -> None:
        command = [
            sys.executable, str(self.script), "build", "--input-dir", str(root),
            "--materials-dir", str(root / "materials"), "--case-file", str(root / "case.json"),
            "--output-dir", str(out), "--work-dir", str(work),
        ]
        if pdf:
            command.extend(["--pdf-mode", "pdftotext", "--pdftotext", "/definitely/missing/pdftotext"])
        else:
            command.extend(["--pdf-mode", "skip"])
        self.run(label, command, 0)

    def finalize(self, label: str, root: Path, answers: Path, out: Path, expected: int = 0) -> None:
        self.run(label, [
            sys.executable, str(self.script), "finalize", "--case-file", str(root / "case.json"),
            "--answers", str(answers), "--output-dir", str(out),
        ], expected)


def make_positive_fixture(root: Path) -> None:
    materials = root / "materials"
    (materials / "copy").mkdir(parents=True)
    old_text = (
        "# Synthetic notes\n\nAmber highlighting marks caution about sample handling.\n"
        "Pilot record: the pilot cohort enrolled 18 participants.\n"
    )
    current_text = (
        "# Synthetic notes\n\nAmber highlighting marks caution about sample handling.\n"
        "Confirmatory record: the confirmatory cohort enrolled 24 participants.\n"
    )
    (materials / "notes_v1.md").write_text(old_text, encoding="utf-8")
    (materials / "notes_v2.md").write_text(current_text, encoding="utf-8")
    (materials / "copy" / "notes_v2_duplicate.md").write_bytes(current_text.encode("utf-8"))
    write_json(materials / "methods.json", {
        "title": "Synthetic allocation methods",
        "note": "Participants were randomised using sealed opaque envelopes.",
        "tags": ["methods", "allocation"],
    })
    (materials / "cjk.txt").write_text("绿色批注用于记录可复用方法。\n蓝色下划线表示需要复核的定义。\n", encoding="utf-8")
    write_json(root / "questions.json", {"questions": [
        {"question_id": "q-en", "query": "Which color marks caution about sample handling?"},
        {"question_id": "q-en-variant", "query": "How were participants randomized?", "fields": ["body", "title", "tags"]},
        {"question_id": "q-cjk", "query": "什么颜色用于可复用方法？", "fields": ["body", "title"]},
        {"question_id": "q-old", "query": "How many participants were in the pilot cohort?", "fields": ["body"], "include_superseded": True},
        {"question_id": "q-zero", "query": "Which nebula telescope observed exoplanet rainfall?"},
    ]})
    write_json(root / "synonyms.json", {"synonyms": [["randomized", "randomised"], ["color", "colour"]]})
    write_json(root / "relations.json", {"versions": [{
        "group": "synthetic-notes", "paths": ["notes_v1.md", "notes_v2.md"], "current": "notes_v2.md",
    }]})
    write_json(root / "case.json", {
        "case_id": "SELFCHECK-SYNTHETIC-001", "synthetic_example": True,
        "questions": "questions.json",
        "output_contract": {
            "case_id": "string", "status": "string", "results": [], "sources": [],
            "coverage_matrix": [], "failures": [], "skipped": [], "uncertainties": [],
            "index_manifest": "path", "search_report": "path",
        },
    })


def positive_case(check: Selfcheck) -> Dict[str, Any]:
    check.begin("positive-retrieval", "Chinese/English/synonym retrieval, duplicate/version policy, zero hits, explainable scores, and source-hash preservation")
    root = check.work_dir / "positive-input"
    out = check.work_dir / "positive-output"
    make_positive_fixture(root)
    before = source_snapshot(root / "materials")
    check.build("build", root, out, check.work_dir / "positive-inspection")
    report = load_json(out / "search_report.json")
    questions = {q["question_id"]: q for q in report["questions"]}
    expected_paths = {"q-en": "notes_v2.md", "q-en-variant": "methods.json", "q-cjk": "cjk.txt", "q-old": "notes_v1.md"}
    for qid, path in expected_paths.items():
        assert questions[qid]["hits"], f"{qid} has no visible hit"
        assert questions[qid]["hits"][0]["path"] == path, f"{qid} returned wrong top hit"
    assert any(x["from"] == "randomized" and x["to"] == "randomised" for x in questions["q-en-variant"]["query_plan"]["expansions"])
    assert questions["q-zero"]["retrieval_status"] == "zero_hits"
    assert questions["q-zero"]["tried_forms"] and questions["q-zero"]["broadening"]
    suppressed_reasons = {reason for hit in questions["q-en"]["suppressed_hits"] for reason in hit["suppressed_reasons"]}
    assert suppressed_reasons == {"duplicate", "superseded"}

    documents = {d["document_id"]: d for d in load_jsonl(out / "documents.jsonl")}
    explained = 0
    for question in report["questions"]:
        for hit in question["hits"] + question["suppressed_hits"]:
            explanation = hit["score_explanation"]
            assert explanation["field_contributions"] and explanation["total_score"] == hit["score"]
            assert all(row["field_weight"] > 0 and row["contributions"] for row in explanation["field_contributions"])
            explained += 1
        for hit in question["hits"]:
            doc = documents[hit["document_id"]]
            source = normalized(doc["fields"][hit["field"]])
            start = hit["locator"]["normalized_character_start"]
            end = hit["locator"]["normalized_character_end"]
            expected = ("…" if start else "") + source[start:end] + ("…" if end < len(source) else "")
            assert hit["snippet"] == expected
            assert hit["matched_terms"] and all(":" in term for term in hit["matched_terms"])

    answers = []
    fixed_answers = {
        "q-en": "The synthetic current notes say amber highlighting marks caution.",
        "q-en-variant": "The synthetic methods record says sealed opaque envelopes were used.",
        "q-cjk": "合成材料写明绿色批注用于记录可复用方法。",
        "q-old": "The explicitly included superseded snippet states 18 participants.",
    }
    for qid, answer in fixed_answers.items():
        answers.append({"question_id": qid, "status": "supported", "answer": answer, "evidence": [questions[qid]["hits"][0]["snippet_id"]]})
    answers.append({
        "question_id": "q-zero", "status": "unanswered",
        "answer": "No retrieved snippet supports an answer; tried forms and broadening are retained.", "evidence": [],
    })
    answers_path = check.work_dir / "positive-answers.json"
    write_json(answers_path, {"attestation": "Synthetic test fixture only; IDs were copied from actual visible hits after build.", "answers": answers})
    check.finalize("finalize", root, answers_path, out)
    final_report = load_json(out / "search_report.json")
    result = load_json(out / "result.json")
    assert result["status"] == "partial" and result["case_id"] == "SELFCHECK-SYNTHETIC-001"
    assert source_snapshot(root / "materials") == before
    manifest = load_json(out / "index_manifest.json")
    assert manifest["search_report_sha256"] == digest(out / "search_report.json")
    metrics = {
        "documents": len(documents), "questions": len(final_report["questions"]),
        "supported": sum(q["status"] == "supported" for q in final_report["questions"]),
        "unanswered": sum(q["status"] != "supported" for q in final_report["questions"]),
        "zero_hit_questions": sum(q["retrieval_status"] == "zero_hits" for q in final_report["questions"]),
        "explained_visible_and_suppressed_hits": explained,
        "duplicate_groups": len(manifest["duplicate_groups"]), "version_relations": len(manifest["version_relations"]),
        "source_hashes_unchanged": True, "snippet_source_slices_verified": True,
    }
    artifacts = artifact_inventory(out)
    assert all(row["exists"] for row in artifacts.values())
    check.finish(metrics, artifacts)
    return {"root": root, "out": out, "answers": answers_path, "report_sha256_before_negative": digest(out / "search_report.json")}


def forged_id_case(check: Selfcheck, context: Dict[str, Any]) -> None:
    check.begin("negative-forged-id", "A snippet ID absent from the question's visible hits must make finalize exit nonzero")
    bad = check.work_dir / "forged-id-answers.json"
    write_json(bad, {"answers": [{
        "question_id": "q-en", "status": "supported", "answer": "fabricated", "evidence": ["snp_not_returned"],
    }]})
    check.finalize("reject-forged-id", context["root"], bad, context["out"], expected=2)
    assert digest(context["out"] / "search_report.json") == context["report_sha256_before_negative"]
    check.finish({"rejected": True, "report_unchanged_after_rejection": True})


def forged_snippet_case(check: Selfcheck, context: Dict[str, Any]) -> None:
    check.begin("negative-forged-snippet", "A real snippet ID with forged body text must fail exact certified-source verification even if the report hash is updated")
    tampered = check.work_dir / "forged-snippet-output"
    shutil.copytree(context["out"], tampered)
    report_path = tampered / "search_report.json"
    report = load_json(report_path)
    report["questions"][0]["hits"][0]["snippet"] = "fabricated text absent from the certified source"
    write_json(report_path, report)
    manifest_path = tampered / "index_manifest.json"
    manifest = load_json(manifest_path)
    manifest["artifacts"]["search_report.json"] = digest(report_path)
    manifest["search_report_sha256"] = manifest["artifacts"]["search_report.json"]
    write_json(manifest_path, manifest)
    check.finalize("reject-forged-snippet", context["root"], context["answers"], tampered, expected=2)
    log_path = check.logs_dir / "negative-forged-snippet--reject-forged-snippet.log"
    assert "does not match its certified source slice" in log_path.read_text(encoding="utf-8")
    check.finish({"rejected": True, "manifest_hash_bypass_also_rejected": True})


def pdf_failure_case(check: Selfcheck) -> None:
    check.begin("negative-pdf-failure", "Explicit unavailable pdftotext must record failures/partial and must not create a PDF evidence document")
    root = check.work_dir / "pdf-input"
    materials = root / "materials"
    materials.mkdir(parents=True)
    (materials / "good.txt").write_text("A unique recoverable token remains searchable.\n", encoding="utf-8")
    (materials / "scan.pdf").write_text("Synthetic invalid PDF; no handwriting or body text is claimed.\n", encoding="utf-8")
    write_json(root / "case.json", {"case_id": "SELFCHECK-PDF-FAILURE", "questions": ["recoverable token"]})
    out = check.work_dir / "pdf-output"
    check.build("build-with-missing-pdftotext", root, out, check.work_dir / "pdf-inspection", pdf=True)
    report = load_json(out / "search_report.json")
    documents = load_jsonl(out / "documents.jsonl")
    assert any(row["path"] == "scan.pdf" and row["reason"] == "extraction_failed" for row in report["failures"])
    assert "scan.pdf" not in {doc["path"] for doc in documents}
    assert report["partial"] is True and load_json(out / "result.json")["status"] == "partial"
    assert report["questions"][0]["hits"][0]["path"] == "good.txt"
    metrics = {
        "pdf_failure_recorded": True, "pdf_document_fabricated": False,
        "other_text_still_searchable": True, "overall_status": "partial",
    }
    artifacts = artifact_inventory(out)
    assert all(row["exists"] for row in artifacts.values())
    check.finish(metrics, artifacts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", default=str(Path(tempfile.gettempdir()) / "annotation-search-workbench-selfcheck"),
        help="Dedicated directory for verification_summary.json, persistent logs, and synthetic scratch inputs",
    )
    args = parser.parse_args()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    check = Selfcheck(output_dir)
    started = time.perf_counter()
    started_at = datetime.now(timezone.utc).isoformat()
    error = None
    context = None
    try:
        context = positive_case(check)
        forged_id_case(check, context)
        forged_snippet_case(check, context)
        pdf_failure_case(check)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        if check.current is not None and check.current["status"] == "running":
            check.current["status"] = "failed"
            check.current["error"] = error
    for case in check.cases:
        case["elapsed_seconds"] = round(sum(row["elapsed_seconds"] for row in case["commands"]), 6)
        case.pop("started_at", None)
    summary = {
        "schema_version": "1.0", "status": "failed" if error else "passed",
        "synthetic_only": True, "official_score_claimed": False,
        "started_at": started_at, "elapsed_seconds": round(time.perf_counter() - started, 6),
        "python_version": sys.version.split()[0], "workbench_script": str(check.script),
        "output_dir": str(output_dir), "error": error,
        "totals": {
            "cases": len(check.cases), "passed": sum(c["status"] == "passed" for c in check.cases),
            "failed": sum(c["status"] == "failed" for c in check.cases),
            "commands": sum(len(c["commands"]) for c in check.cases),
        },
        "cases": check.cases,
    }
    write_json(output_dir / "verification_summary.json", summary)
    print(json.dumps({
        "status": summary["status"], "cases": summary["totals"],
        "summary": str(output_dir / "verification_summary.json"), "error": error,
    }, ensure_ascii=False, sort_keys=True))
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
