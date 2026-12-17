#!/usr/bin/env python3
"""Reproducible SYNTHETIC positive/negative verification for this Skill.

Standard library only. The command creates real minimal OOXML through the
existing fixture generator, executes the actual CLI entry points, retains one
log per case, and writes verification_summary.json. It never uses formal cases.
"""

import argparse
import copy
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MARKER = ".format-native-evidence-selfcheck"
POSITIVE_LABELS = (
    "text",
    "markdown",
    "csv",
    "tsv",
    "json",
    "jsonl",
    "ndjson",
    "docx",
    "xlsx",
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unit_for_label(units, label):
    if label == "ndjson":
        candidates = [unit for unit in units if unit["path"].endswith(".ndjson")]
    elif label == "jsonl":
        candidates = [unit for unit in units if unit["path"].endswith(".jsonl")]
    elif label == "markdown":
        candidates = [
            unit
            for unit in units
            if unit["format"] == "markdown" and "The active release" in unit["text"]
        ]
    elif label == "json":
        candidates = [
            unit
            for unit in units
            if unit["format"] == "json"
            and unit["locator"].get("pointer") == "/administrative_note"
        ]
    elif label == "xlsx":
        candidates = [
            unit
            for unit in units
            if unit["format"] == "xlsx" and unit["locator"].get("cell") == "B2"
        ]
    else:
        candidates = [unit for unit in units if unit["format"] == label]
    candidates = [unit for unit in candidates if unit.get("text", "").strip()]
    require(candidates, "no usable SYNTHETIC unit for " + label)
    return sorted(candidates, key=lambda unit: (unit["path"], unit["evidence_id"]))[0]


def write_minimal_pdf(path):
    """Write a tiny one-page text PDF; no PDF library or formal data is used."""
    stream = b"BT /F1 12 Tf 72 720 Td (SYNTHETIC PDF release-B) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = bytearray(b"%PDF-1.4\n% SYNTHETIC\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(("%d 0 obj\n" % number).encode("ascii"))
        data.extend(body)
        data.extend(b"\nendobj\n")
    xref = len(data)
    data.extend(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    data.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    data.extend(
        (
            "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, xref)
        ).encode("ascii")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class Verification:
    def __init__(self, root, skill_dir):
        self.root = root
        self.skill_dir = skill_dir
        self.logs = root / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.cases = []
        self.started = time.perf_counter()
        self.started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self.main_log = self.logs / "verification.log"
        self.selected_units = {}
        self.pdf_units = []
        self.pdf_tool = shutil.which("pdftotext")

    def relative(self, path):
        try:
            return str(Path(path).relative_to(self.root))
        except ValueError:
            return str(path)

    def record(self, name, command, exit_code, expected, elapsed, log_path, artifacts, detail=None):
        expected_codes = set(expected if isinstance(expected, (tuple, list)) else [expected])
        artifact_state = []
        for artifact in artifacts:
            path = Path(artifact)
            artifact_state.append(
                {
                    "path": self.relative(path),
                    "exists": path.is_file(),
                    "size_bytes": path.stat().st_size if path.is_file() else None,
                }
            )
        ok = exit_code in expected_codes and all(item["exists"] for item in artifact_state)
        case = {
            "name": name,
            "kind": "command" if command else "assertion",
            "command": command,
            "exit_code": exit_code,
            "expected_exit_codes": sorted(expected_codes),
            "elapsed_seconds": round(elapsed, 6),
            "status": "pass" if ok else "fail",
            "log": self.relative(log_path),
            "artifacts": artifact_state,
            "detail": detail,
        }
        self.cases.append(case)
        with open(self.main_log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
        return case

    def run(self, name, arguments, expected=0, artifacts=()):
        command = [str(item) for item in arguments]
        started = time.perf_counter()
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        elapsed = time.perf_counter() - started
        log_path = self.logs / (name + ".log")
        log_path.write_text(
            "$ " + " ".join(command) + "\n[exit code: %d]\n" % completed.returncode
            + completed.stdout,
            encoding="utf-8",
        )
        self.record(name, command, completed.returncode, expected, elapsed, log_path, artifacts)
        return completed

    def check(self, name, callback):
        started = time.perf_counter()
        log_path = self.logs / (name + ".log")
        try:
            detail = callback()
            exit_code = 0
        except (AssertionError, KeyError, TypeError, ValueError, OSError) as exc:
            detail = {"error": "%s: %s" % (type(exc).__name__, str(exc))}
            exit_code = 1
        elapsed = time.perf_counter() - started
        log_path.write_text(
            json.dumps(detail, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        self.record(name, None, exit_code, 0, elapsed, log_path, (), detail)

    def finish(self):
        elapsed = time.perf_counter() - self.started
        main_index = read_json(self.root / "case/work/native_index.json")
        all_audit = read_json(self.root / "case/work/audit_all_formats.json")
        empty_search = read_json(self.root / "case/work/search_empty.json")
        matrix = {}
        for label in POSITIVE_LABELS:
            unit = self.selected_units.get(label)
            matrix[label] = {
                "indexed": unit is not None,
                "citation_validated": unit is not None,
                "native_format": unit.get("format") if unit else None,
                "path": unit.get("path") if unit else None,
                "locator": unit.get("locator") if unit else None,
            }
        matrix["pdf"] = {
            "indexed": bool(self.pdf_units),
            "citation_validated": False,
            "native_format": "pdf",
            "path": "materials/synthetic.pdf" if self.pdf_units else None,
            "locator": self.pdf_units[0]["locator"] if self.pdf_units else None,
            "note": (
                "Text extraction and page/paragraph locator verified; not part of the all-format answer."
                if self.pdf_tool
                else "pdftotext unavailable; tool_unavailable path verified instead."
            ),
        }
        artifacts = {}
        for case in self.cases:
            for item in case["artifacts"]:
                path = self.root / item["path"]
                if path.is_file():
                    artifacts[item["path"]] = {
                        "exists": True,
                        "size_bytes": path.stat().st_size,
                        "sha256": sha256_file(path),
                    }
        failed = [case["name"] for case in self.cases if case["status"] != "pass"]
        summary = {
            "schema_version": "1.0",
            "tool": "format-native-evidence/selfcheck-1.0",
            "synthetic_only": True,
            "status": "pass" if not failed else "fail",
            "started_at": self.started_at,
            "elapsed_seconds": round(elapsed, 6),
            "python": sys.version.split()[0],
            "pdftotext": self.pdf_tool,
            "cases": self.cases,
            "coverage_format_matrix": matrix,
            "metrics": {
                "cases_total": len(self.cases),
                "cases_passed": len(self.cases) - len(failed),
                "cases_failed": len(failed),
                "regular_material_files": main_index["stats"]["regular_material_files"],
                "evidence_units": main_index["stats"]["evidence_units"],
                "index_errors": main_index["stats"]["errors"],
                "duplicate_groups": main_index["stats"]["duplicate_groups"],
                "positive_citation_formats": len(self.selected_units),
                "positive_valid_citations": all_audit["summary"]["valid_citations"],
                "empty_search_status": empty_search["status"],
                "empty_search_results": empty_search["searches"][0]["result_count"],
                "pdf_evidence_units": len(self.pdf_units),
            },
            "artifacts": artifacts,
            "failed_cases": failed,
            "limitations": (
                []
                if self.pdf_tool
                else ["pdftotext was unavailable; PDF positive extraction could not be tested."]
            )
            + [
                "All data and assertions are SYNTHETIC interface checks, not official cases or semantic gold answers.",
                "Mechanical citation checks do not establish semantic entailment or scientific correctness.",
            ],
            "logs": sorted(self.relative(path) for path in self.logs.glob("*.log")),
        }
        output = self.root / "verification_summary.json"
        write_json(output, summary)
        print(
            "selfcheck: status=%s cases=%d failed=%d elapsed=%.3fs summary=%s"
            % (summary["status"], len(self.cases), len(failed), elapsed, output)
        )
        return 0 if not failed else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="dedicated disposable SYNTHETIC verification root")
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser().absolute()
    skill_dir = Path(__file__).resolve().parent.parent
    if root == Path(root.anchor) or root in (Path("/input"), Path("/app/output")):
        parser.error("--root must be a dedicated non-root directory outside formal input/output")
    marker = root / MARKER
    try:
        if root.exists() and any(root.iterdir()):
            if not marker.is_file():
                parser.error("non-empty --root lacks the selfcheck safety marker")
            shutil.rmtree(root)
        root.mkdir(parents=True, exist_ok=True)
        marker.write_text("SYNTHETIC selfcheck root; safe to recreate.\n", encoding="utf-8")
    except OSError as exc:
        print("selfcheck: fatal: " + str(exc), file=sys.stderr)
        return 2

    verification = Verification(root, skill_dir)
    python = sys.executable
    scripts = skill_dir / "scripts"
    examples = skill_dir / "examples"
    case = root / "case"
    fixture = examples / "make_fixture.py"
    indexer = scripts / "native_index.py"
    search = scripts / "evidence_search.py"
    audit = scripts / "evidence_audit.py"

    verification.run("fixture_create", [python, fixture, "--root", case], artifacts=[case / "input/case.json"])
    materials = case / "input/materials"
    (materials / "measurements.tsv").write_text(
        "sample\tresult\nSYNTHETIC-T\trelease-B\n", encoding="utf-8"
    )
    (materials / "extra.ndjson").write_text(
        '{"label":"SYNTHETIC-NDJSON","result":"release-B"}\n', encoding="utf-8"
    )
    shutil.copyfile(materials / "notes.md", materials / "notes-copy.md")

    result_path = case / "output/result.json"
    verification.run(
        "bootstrap",
        [python, audit, "bootstrap", "--case", case / "input/case.json", "--output", result_path,
         "--reason", "SYNTHETIC selfcheck early partial"],
        artifacts=[result_path],
    )
    verification.check(
        "bootstrap_partial_assertion",
        lambda: (
            require(read_json(result_path)["status"] == "partial", "bootstrap did not write partial"),
            {"status": read_json(result_path)["status"]},
        )[1],
    )
    index_path = case / "work/native_index.json"
    verification.run(
        "index_all_formats",
        [python, indexer, "--input", case / "input", "--output", index_path],
        artifacts=[index_path],
    )

    def index_assertions():
        index = read_json(index_path)
        require(index["status"] == "ok", "healthy main fixture has indexing errors")
        require(index["stats"]["duplicate_groups"] == 1, "duplicate copy was not recorded")
        for label in POSITIVE_LABELS:
            verification.selected_units[label] = unit_for_label(index["units"], label)
        return {
            "status": index["status"],
            "files": index["stats"]["regular_material_files"],
            "units": index["stats"]["evidence_units"],
            "positive_formats": list(verification.selected_units),
        }

    verification.check("index_matrix_assertion", index_assertions)
    search_path = case / "work/search_field_aware.json"
    verification.run(
        "search_field_aware",
        [python, search, "--index", index_path, "--query", "administrative_note",
         "--query", "B2", "--query", "The  active release is release-B.", "--output", search_path],
        artifacts=[search_path],
    )

    def search_assertions():
        report = read_json(search_path)
        queries = report["searches"]
        require(all(len(item["tried_forms"]) == 4 for item in queries), "tried_forms missing")
        first = queries[0]["results"][0]
        require(first["locator"]["pointer"] == "/administrative_note", "JSON key did not find its value")
        require(
            any(field["match_type"] == "exact" for field in first["match"]["matched_fields"]),
            "exact JSON field match was not exposed",
        )
        require(queries[1]["results"][0]["locator"].get("cell") == "B2", "XLSX cell lookup failed")
        require(queries[2]["results"], "normalized-whitespace text query failed")
        return {"queries": len(queries), "tried_forms_per_query": 4}

    verification.check("search_field_assertion", search_assertions)
    empty_path = case / "work/search_empty.json"
    verification.run(
        "search_no_hit",
        [python, search, "--index", index_path, "--query", "zxqvnoexisting80dd5ddc",
         "--output", empty_path],
        artifacts=[empty_path],
    )
    verification.check(
        "search_empty_assertion",
        lambda: (
            require(read_json(empty_path)["status"] == "empty", "no-hit status is not empty"),
            require(read_json(empty_path)["searches"][0]["results"] == [], "no-hit results not empty"),
            {"status": "empty", "result_count": 0},
        )[2],
    )

    make_answers = examples / "make_answers.py"
    verification.run(
        "drafts_create",
        [python, make_answers, "--index", index_path,
         "--output", case / "work/draft_valid.json",
         "--invalid-output", case / "work/draft_invalid.json",
         "--gap-output", case / "work/draft_no_evidence.json"],
        artifacts=[case / "work/draft_valid.json", case / "work/draft_invalid.json"],
    )

    def create_all_format_draft():
        index = read_json(index_path)
        answers = []
        for label in POSITIVE_LABELS:
            unit = verification.selected_units[label]
            answers.append(
                {
                    "question": "SYNTHETIC: verify the native citation interface for " + label,
                    "answer": "SYNTHETIC extraction/citation interface assertion for " + label + ".",
                    "citations": [
                        {
                            "evidence_id": unit["evidence_id"],
                            "quote": unit["text"],
                            "locator": unit["locator"],
                        }
                    ],
                }
            )
        draft = {
            "case_id": index["case"]["case_id"],
            "status": "complete",
            "summary": "SYNTHETIC all-format native citation verification.",
            "answers": answers,
            "uncertainty": ["SYNTHETIC interface check only; no semantic claim."],
            "errors": [],
            "change_records": [{"action": "selfcheck", "detail": "quotes copied from actual indexed units"}],
        }
        write_json(case / "work/draft_all_formats.json", draft)
        return {"answers": len(answers), "citations": len(answers)}

    verification.check("draft_all_formats_create", create_all_format_draft)
    all_draft = case / "work/draft_all_formats.json"
    all_audit = case / "work/audit_all_formats.json"
    verification.run(
        "positive_audit_all_formats",
        [python, audit, "audit", "--index", index_path, "--draft", all_draft, "--report", all_audit],
        artifacts=[all_audit],
    )
    all_result = case / "output/all_formats_result.json"
    verification.run(
        "positive_finalize_all_formats",
        [python, audit, "finalize", "--index", index_path, "--draft", all_draft,
         "--output", all_result, "--audit-report", case / "work/audit_all_formats_final.json"],
        artifacts=[all_result],
    )
    verification.check(
        "positive_result_assertion",
        lambda: (
            require(read_json(all_result)["status"] == "complete", "positive result not complete"),
            require(read_json(all_audit)["summary"]["valid_citations"] == len(POSITIVE_LABELS),
                    "not every format citation passed"),
            {"status": "complete", "valid_citations": len(POSITIVE_LABELS)},
        )[2],
    )

    invalid_draft = case / "work/draft_invalid.json"
    verification.run(
        "tampered_audit",
        [python, audit, "audit", "--index", index_path, "--draft", invalid_draft,
         "--report", case / "work/audit_tampered.json"],
        expected=1,
        artifacts=[case / "work/audit_tampered.json"],
    )
    invalid_result = case / "output/tampered_result.json"
    verification.run(
        "tampered_finalize",
        [python, audit, "finalize", "--index", index_path, "--draft", invalid_draft,
         "--output", invalid_result, "--audit-report", case / "work/audit_tampered_final.json"],
        expected=1,
        artifacts=[invalid_result],
    )
    verification.check(
        "tampered_partial_assertion",
        lambda: (
            require(read_json(invalid_result)["status"] == "partial", "tampered result not partial"),
            require(any(error["code"] == "quote_mismatch"
                        for check in read_json(case / "work/audit_tampered.json")["citation_checks"]
                        for error in check["errors"]), "quote_mismatch absent"),
            {"status": "partial", "error": "quote_mismatch"},
        )[2],
    )

    valid_draft = read_json(case / "work/draft_valid.json")
    variants = {
        "blank": " ",
        "case": valid_draft["answers"][0]["citations"][0]["quote"].replace("The", "the", 1),
        "whitespace": valid_draft["answers"][0]["citations"][0]["quote"].replace("The active", "The  active", 1),
    }
    for label, quote in variants.items():
        changed = copy.deepcopy(valid_draft)
        changed["answers"][0]["citations"][0]["quote"] = quote
        draft_path = case / ("work/draft_" + label + ".json")
        report_path = case / ("work/audit_" + label + ".json")
        write_json(draft_path, changed)
        verification.run(
            label + "_quote_audit",
            [python, audit, "audit", "--index", index_path, "--draft", draft_path, "--report", report_path],
            expected=1,
            artifacts=[report_path],
        )
    verification.check(
        "quote_boundary_codes_assertion",
        lambda: (
            require(any(error["code"] == "quote_blank"
                        for check in read_json(case / "work/audit_blank.json")["citation_checks"]
                        for error in check["errors"]), "quote_blank absent"),
            require(all(any(error["code"] == "quote_mismatch"
                            for check in read_json(case / ("work/audit_" + label + ".json"))["citation_checks"]
                            for error in check["errors"]) for label in ("case", "whitespace")),
                    "case/whitespace changes were not exact-match failures"),
            {"blank": "quote_blank", "case": "quote_mismatch", "whitespace": "quote_mismatch"},
        )[2],
    )
    blank_result = case / "output/blank_result.json"
    verification.run(
        "blank_quote_finalize",
        [python, audit, "finalize", "--index", index_path, "--draft", case / "work/draft_blank.json",
         "--output", blank_result],
        expected=1,
        artifacts=[blank_result],
    )

    gap_draft = case / "work/draft_no_evidence.json"
    verification.run(
        "no_evidence_audit",
        [python, audit, "audit", "--index", index_path, "--draft", gap_draft,
         "--report", case / "work/audit_no_evidence.json"],
        artifacts=[case / "work/audit_no_evidence.json"],
    )
    gap_result = case / "output/no_evidence_result.json"
    verification.run(
        "no_evidence_finalize",
        [python, audit, "finalize", "--index", index_path, "--draft", gap_draft,
         "--output", gap_result],
        artifacts=[gap_result],
    )
    verification.check(
        "no_evidence_empty_citations_assertion",
        lambda: (
            require(read_json(gap_result)["status"] == "complete", "valid abstention not complete"),
            require(read_json(gap_result)["answers"][0]["citations"] == [], "abstention has citations"),
            {"status": "complete", "answer_status": "no_evidence", "citations": []},
        )[2],
    )
    bad_gap = read_json(gap_draft)
    bad_gap["answers"][0]["evidence_gap"]["searched"] = ["", "   "]
    write_json(case / "work/draft_blank_gap.json", bad_gap)
    verification.run(
        "blank_search_scope_audit",
        [python, audit, "audit", "--index", index_path, "--draft", case / "work/draft_blank_gap.json",
         "--report", case / "work/audit_blank_gap.json"],
        expected=1,
        artifacts=[case / "work/audit_blank_gap.json"],
    )
    conflicting_gap = read_json(gap_draft)
    conflicting_gap["answers"][0]["citations"] = [
        copy.deepcopy(valid_draft["answers"][0]["citations"][0])
    ]
    write_json(case / "work/draft_conflicting_gap.json", conflicting_gap)
    verification.run(
        "conflicting_no_evidence_audit",
        [python, audit, "audit", "--index", index_path,
         "--draft", case / "work/draft_conflicting_gap.json",
         "--report", case / "work/audit_conflicting_gap.json"],
        expected=1,
        artifacts=[case / "work/audit_conflicting_gap.json"],
    )
    verification.check(
        "gap_structure_codes_assertion",
        lambda: (
            require(any(item["code"] == "missing_search_scope"
                        for item in read_json(case / "work/audit_blank_gap.json")["issues"]),
                    "blank searched entries were accepted"),
            require(any(item["code"] == "conflicting_answer_status"
                        for item in read_json(case / "work/audit_conflicting_gap.json")["issues"]),
                    "no_evidence with citations was accepted"),
            {"blank_scope": "missing_search_scope", "cited_abstention": "conflicting_answer_status"},
        )[2],
    )

    notes = materials / "notes.md"
    original_notes = notes.read_bytes()
    try:
        with open(notes, "ab") as handle:
            handle.write(b"\nSYNTHETIC stale-source mutation.\n")
        verification.run(
            "stale_audit",
            [python, audit, "audit", "--index", index_path, "--draft", case / "work/draft_valid.json",
             "--report", case / "work/audit_stale.json"],
            expected=1,
            artifacts=[case / "work/audit_stale.json"],
        )
        stale_result = case / "output/stale_result.json"
        verification.run(
            "stale_finalize",
            [python, audit, "finalize", "--index", index_path, "--draft", case / "work/draft_valid.json",
             "--output", stale_result],
            expected=1,
            artifacts=[stale_result],
        )
    finally:
        notes.write_bytes(original_notes)
    verification.check(
        "stale_code_assertion",
        lambda: (
            require(any(error["code"] == "stale_evidence"
                        for check in read_json(case / "work/audit_stale.json")["citation_checks"]
                        for error in check["errors"]), "stale_evidence absent"),
            require(read_json(stale_result)["status"] == "partial", "stale result not partial"),
            {"status": "partial", "error": "stale_evidence"},
        )[2],
    )
    verification.run(
        "restored_source_audit",
        [python, audit, "audit", "--index", index_path, "--draft", case / "work/draft_valid.json",
         "--report", case / "work/audit_restored.json"],
        artifacts=[case / "work/audit_restored.json"],
    )

    failure_case = root / "failure-case"
    verification.run("failure_fixture_create", [python, fixture, "--root", failure_case])
    failure_materials = failure_case / "input/materials"
    (failure_materials / "broken.json").write_text('{"broken": ', encoding="utf-8")
    (failure_materials / "broken.jsonl").write_text(
        '{"valid":"SYNTHETIC before"}\n{"broken": }\n{"valid":"SYNTHETIC after"}\n',
        encoding="utf-8",
    )
    failure_index = failure_case / "work/native_index.json"
    verification.run(
        "single_file_failures_index",
        [python, indexer, "--input", failure_case / "input", "--output", failure_index],
        artifacts=[failure_index],
    )

    def failure_assertions():
        index = read_json(failure_index)
        require(index["status"] == "partial", "bad files did not make index partial")
        require(any("The active release" in unit["text"] for unit in index["units"]),
                "unrelated readable Markdown was blocked")
        require(any(unit["path"].endswith("broken.jsonl") and unit["text"] == "SYNTHETIC after"
                    for unit in index["units"]), "JSONL lines after an error were blocked")
        states = {item["path"]: item["extraction_status"] for item in index["inventory"]}
        require(states["materials/broken.json"] == "error", "broken JSON not isolated as error")
        require(states["materials/broken.jsonl"] == "partial", "JSONL partial status missing")
        return {"index_status": "partial", "broken_json": "error", "broken_jsonl": "partial",
                "other_files_continued": True}

    verification.check("single_file_failure_isolation_assertion", failure_assertions)

    pdf_case = root / "pdf-case"
    pdf_input = pdf_case / "input"
    write_json(
        pdf_input / "case.json",
        {"case_id": "synthetic-pdf-selfcheck", "output_contract": {"summary": "SYNTHETIC"}},
    )
    (pdf_input / "task.md").write_text("# SYNTHETIC PDF probe\n", encoding="utf-8")
    write_minimal_pdf(pdf_input / "materials/synthetic.pdf")
    pdf_index = pdf_case / "work/native_index.json"
    verification.run(
        "pdf_index",
        [python, indexer, "--input", pdf_input, "--output", pdf_index],
        artifacts=[pdf_index],
    )

    def pdf_assertions():
        index = read_json(pdf_index)
        verification.pdf_units = [unit for unit in index["units"] if unit["format"] == "pdf"]
        if verification.pdf_tool:
            require(verification.pdf_units, "pdftotext exists but no PDF evidence unit was produced")
            require(verification.pdf_units[0]["locator"]["page"] == 1, "PDF page locator missing")
            return {"tool_available": True, "units": len(verification.pdf_units), "page": 1}
        require(any(error["code"] == "tool_unavailable" for error in index["errors"]),
                "missing pdftotext was not honestly recorded")
        return {"tool_available": False, "error": "tool_unavailable"}

    verification.check("pdf_locator_or_limitation_assertion", pdf_assertions)
    return verification.finish()


if __name__ == "__main__":
    sys.exit(main())
